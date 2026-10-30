"""Guardrails against generated asset code: the source guard, CONFIG checks and the polygon ceiling."""

import ast
import inspect
import sys
import types
from pathlib import Path

import pytest

from conftest import FIXTURES_DIR, SMOKE_SAMPLES, WORKSPACE_DIR, runner, runs
from harness import contract, settings
from harness.contract import ContractError, check_source, check_static, load_asset, validate

VALID_FIXTURES = (
    "minimal_asset.py",
    "empty_asset.py",
    "build_error_asset.py",
    "contract_error_asset.py",
    "import_error_asset.py",
    "exit_asset.py",
    "slow_asset.py",
    "heavy_asset.py",
)


def _rejection(source):
    with pytest.raises(ContractError) as excinfo:
        check_source(source)
    return str(excinfo.value)


# ---------------------------------------------------------------------------
# Source guard: one case per rule, each tripping exactly that rule.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "source, symbol",
    [
        ("import os", "import os"),
        ("import sys", "import sys"),
        ("import bpy", "import bpy"),
        ("import subprocess", "import subprocess"),
        ("import importlib", "import importlib"),
        ("import math", "import math"),
        ("import assetkit", "import assetkit"),
        ("from common.geometry import add_box", "from common.geometry import"),
        ("from harness import loop", "from harness import"),
        ("from . import sibling", "from . import"),
        ("x = open('f')", "`open`"),
        ("exec('x = 1')", "`exec`"),
        ("eval('1')", "`eval`"),
        ("compile('1', 'f', 'eval')", "`compile`"),
        ("__import__('os')", "`__import__`"),
        ("exit()", "`exit`"),
        ("quit()", "`quit`"),
        ("breakpoint()", "`breakpoint`"),
        ("input()", "`input`"),
        ("x = __builtins__", "`__builtins__`"),
        ("x = ().__class__", "`.__class__`"),
        ("x = getattr(object, '__subclasses__')", "getattr(…, '__subclasses__')"),
    ],
)
def test_guard_rejects(source, symbol):
    message = _rejection("\n" + source + "\n")
    assert message.startswith("Line 2: "), "messages must name the offending line"
    assert symbol in message
    assert message.count("\n") == 0, "each case should trip exactly one rule"


def test_guard_reports_every_violation_in_line_order():
    message = _rejection("x = open('f')\nimport os\n")
    assert message.splitlines() == [
        "Line 1: `open` is not permitted in asset files (file access).",
        "Line 2: `import os` is not permitted; asset files may only use `from assetkit import …`.",
    ]


def test_guard_reports_syntax_errors_with_line():
    assert _rejection("def build(palette)\n    pass\n").startswith("Line 1: syntax error")


def test_guard_allows_assetkit_imports_and_plain_code():
    check_source(
        "from assetkit import add_box, place_on as rest\n"
        "__doc__\n"
        "def build(palette):\n"
        "    for i in range(3):\n"
        "        rest(add_box('B', (i, 0, 0), (1, 1, 1), palette['Body'], rotation_z=45))\n"
    )


@pytest.mark.parametrize("source, words", [
    ("from assetkit import add_bx", "`add_bx` is not in `assetkit`. Did you mean `add_box`?"),
    ("from assetkit import radians", "`radians` is not in `assetkit`"),
    ("from assetkit import *", "`from assetkit import *` is not permitted"),
    ("from assetkit import add_box\ndef build(palette):\n    duplicate(add_box('B', (0, 0, 0), (1, 1, 1), palette['B']), (1, 0, 0))",
     "`duplicate` is used but not imported"),
])
def test_guard_checks_assetkit_names(source, words):
    message = _rejection(source + "\n")
    assert words in message and message.count("\n") == 0


def test_a_local_name_matching_assetkit_is_not_flagged():
    check_source(
        "from assetkit import add_box\n"
        "def bounds(x):\n"
        "    return x\n"
        "def build(palette):\n"
        "    group = [add_box('B', (0, 0, 0), (1, 1, 1), palette['B'])]\n"
        "    bounds(group)\n"
    )


@pytest.mark.parametrize(
    "path",
    sorted(WORKSPACE_DIR.glob("*.py")) + [FIXTURES_DIR / name for name in VALID_FIXTURES],
    ids=lambda path: path.name,
)
def test_guard_has_no_false_positives(path):
    check_source(path.read_text(), path.name)


def test_rejected_source_never_runs(tmp_path):
    marker = tmp_path / "ran"
    asset = tmp_path / "asset.py"
    asset.write_text("open({!r}, 'w').write('x')\n".format(str(marker)))
    with pytest.raises(ContractError, match="Line 1"):
        load_asset(str(asset))
    assert not marker.exists(), "the guard must reject before executing anything"


def test_missing_asset_file_is_named():
    with pytest.raises(ContractError, match="not found"):
        load_asset("/no/such/asset.py")


# ---------------------------------------------------------------------------
# CONFIG and PALETTE values.
# ---------------------------------------------------------------------------

def _module(**attrs):
    module = types.SimpleNamespace(PALETTE={"Body": (0.5, 0.5, 0.5, 1.0)}, build=lambda palette: None)
    for key, value in attrs.items():
        setattr(module, key, value)
    return module


def test_unknown_config_key_suggests_the_right_one():
    with pytest.raises(ContractError) as excinfo:
        validate(_module(CONFIG={"ortho_scael": 5.0}))
    message = str(excinfo.value)
    assert "unknown key 'ortho_scael'" in message
    assert "Did you mean 'ortho_scale'?" in message


def test_out_of_range_config_names_range_and_default():
    with pytest.raises(ContractError) as excinfo:
        validate(_module(CONFIG={"line_thickness": 50.0}))
    message = str(excinfo.value)
    assert "outside the allowed range 0.5 – 20.0 (default 3.0)" in message
    assert "unknown key" not in message, "out-of-range and unknown keys need distinct messages"


def test_frame_caps_fit_the_largest_briefs():
    validate(_module(CONFIG={"ortho_scale": 250.0, "focus_height": 80.0}))
    for key, value, limit in (("ortho_scale", 250.1, "1.0 – 250.0"), ("focus_height", 80.1, "0.0 – 80.0")):
        with pytest.raises(ContractError, match="outside the allowed range {}".format(limit)):
            validate(_module(CONFIG={key: value}))


@pytest.mark.parametrize("value", [True, False])
def test_bool_is_not_a_number(value):
    with pytest.raises(ContractError, match="must be a number"):
        validate(_module(CONFIG={"focus_height": value}))
    with pytest.raises(ContractError, match="not a number"):
        validate(_module(PALETTE={"Body": (0.5, value, 0.5, 1.0)}))


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_non_finite_config_is_rejected(value):
    with pytest.raises(ContractError, match="outside the allowed range"):
        validate(_module(CONFIG={"ortho_scale": value}))


# ---------------------------------------------------------------------------
# Blender: guard and ceiling, end to end.
# ---------------------------------------------------------------------------

def test_guarded_asset_is_a_contract_error(blender_path, tmp_path):
    completed = runner.launch(FIXTURES_DIR / "guarded_asset.py", tmp_path, samples=SMOKE_SAMPLES)
    assert completed.returncode != 0
    result = runs.read_result(tmp_path)
    assert result["status"] == "contract_error"
    assert "Line 3: `import os` is not permitted" in result["traceback"]


def test_polygon_ceiling_fails_fast_before_rendering(blender_path, tmp_path):
    completed = runner.launch(FIXTURES_DIR / "heavy_asset.py", tmp_path, samples=SMOKE_SAMPLES)
    assert completed.returncode != 0
    result = runs.read_result(tmp_path)
    assert result["status"] == "build_error"
    assert "polygons; the limit is {:,}".format(settings.MAX_POLYGONS) in result["traceback"]
    assert result["metrics"]["polygon_count"] > settings.MAX_POLYGONS
    assert result["metrics"]["alpha_coverage"] is None, "nothing should have been rendered"
    assert not list(Path(tmp_path).glob("looking-*")), "rejected before any view was rendered"


# ---------------------------------------------------------------------------
# The host-side static check: validate's checks without running the source.
# ---------------------------------------------------------------------------

OK_PALETTE = "PALETTE = {'Body': (0.5, 0.5, 0.5, 1.0)}\n"
OK_BUILD = "def build(palette):\n    pass\n"


def _runtime_message(source):
    """What validate says about ``source`` once it has run. The sources here are the tests' own."""
    namespace = {}
    exec(compile(source, "asset.py", "exec"), namespace)
    with pytest.raises(ContractError) as excinfo:
        validate(types.SimpleNamespace(**{k: v for k, v in namespace.items() if not k.startswith("__")}))
    return str(excinfo.value)


@pytest.mark.parametrize(
    "source",
    [
        OK_PALETTE,
        OK_PALETTE + "build = 3\n",
        OK_PALETTE + "def build():\n    pass\n",
        OK_PALETTE + "def build(palette, extra):\n    pass\n",
        OK_PALETTE + "def build(*, palette):\n    pass\n",
        OK_BUILD,
        "PALETTE = [1, 2]\n" + OK_BUILD,
        "PALETTE = {'Body': 5}\n" + OK_BUILD,
        "PALETTE = {'Body': (0.5, 0.5, 0.5)}\n" + OK_BUILD,
        "PALETTE = {'Body': (0.5, 0.5, 1.5, 1.0)}\n" + OK_BUILD,
        "PALETTE = {'Body': (0.5, -0.1, 0.5, 1.0)}\n" + OK_BUILD,
        "PALETTE = {'Body': (0.5, 'x', 0.5, 1.0)}\n" + OK_BUILD,
        "PALETTE = {'Body': (0.5, True, 0.5, 1.0)}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'ortho_scael': 5.0}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'line_thickness': 50.0}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'ortho_scale': 0.5}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'focus_height': 'high'}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'focus_height': False}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = {'ortho_scale': 1e999}\n" + OK_BUILD,
        OK_PALETTE + "CONFIG = [('ortho_scale', 5.0)]\n" + OK_BUILD,
    ],
    ids=[
        "no-build", "build-not-callable", "build-no-args", "build-two-args", "build-keyword-only",
        "no-palette", "palette-not-dict", "colour-not-iterable", "colour-wrong-length",
        "colour-above-range", "colour-below-range", "colour-not-number", "colour-bool",
        "config-unknown-key", "config-above-range", "config-below-range", "config-not-number",
        "config-bool", "config-infinite", "config-not-dict",
    ],
)
def test_static_check_matches_validate_word_for_word(source):
    with pytest.raises(ContractError) as excinfo:
        check_static(source)
    assert str(excinfo.value) == _runtime_message(source)


@pytest.mark.parametrize(
    "path",
    sorted(WORKSPACE_DIR.glob("*.py")) + [FIXTURES_DIR / "minimal_asset.py", FIXTURES_DIR / "heavy_asset.py"],
    ids=lambda path: path.name,
)
def test_static_check_passes_valid_assets_and_skips_nothing(path):
    assert check_static(path.read_text(), path.name) == []


def test_static_check_runs_the_source_guard_first():
    with pytest.raises(ContractError, match="Line 1: `import os`"):
        check_static("import os\nPALETTE = 5\n")


def test_static_check_accepts_optional_build_parameters():
    assert check_static(OK_PALETTE + "def build(palette, scale=1.0, *rest, flag=True, **extra):\n    pass\n") == []


@pytest.mark.parametrize(
    "source, skipped",
    [
        ("PALETTE = {name: (0.5, 0.5, 0.5, 1.0) for name in ('A', 'B')}\n" + OK_BUILD, ["PALETTE"]),
        (OK_PALETTE + "PALETTE['Roof'] = (0.9, 0.1, 0.1, 1.0)\n" + OK_BUILD, ["PALETTE"]),
        (OK_PALETTE + "PALETTE.update({'Roof': (0.9, 0.1, 0.1, 1.0)})\n" + OK_BUILD, ["PALETTE"]),
        (OK_PALETTE + "CONFIG = dict(ortho_scale=5.0)\n" + OK_BUILD, ["CONFIG"]),
        (OK_PALETTE + "def wrap(f):\n    return f\n\n@wrap\n" + OK_BUILD, ["build"]),
        (OK_PALETTE + OK_BUILD + OK_BUILD, ["build"]),
        (OK_PALETTE + "build = lambda palette: None\n", ["build"]),
    ],
    ids=["computed", "subscript-assigned", "updated", "called", "decorated", "defined-twice", "lambda"],
)
def test_static_check_skips_what_it_cannot_know(source, skipped):
    assert check_static(source) == skipped


def test_mutation_inside_build_is_not_a_skip():
    source = OK_PALETTE + "def build(palette):\n    PALETTE['Extra'] = (1.0, 1.0, 1.0, 1.0)\n"
    assert check_static(source) == []


def test_static_check_never_runs_the_source(tmp_path, monkeypatch):
    marker = tmp_path / "ran"
    fake_assetkit = types.ModuleType("assetkit")
    fake_assetkit.group = lambda: marker.write_text("x")
    monkeypatch.setitem(sys.modules, "assetkit", fake_assetkit)
    source = (
        "from assetkit import group\n"
        "group()\n"
        "1 / 0\n"
        "PALETTE = {'Body': (0.5, 0.5, 0.5, 1.0)}\n"
        "def build(palette, extra=group()):\n"
        "    pass\n"
    )
    assert check_static(source) == []
    assert not marker.exists(), "the source must never be imported or executed"


def test_static_check_code_never_executes_or_imports():
    banned = {"exec", "eval", "compile", "importlib", "load_asset", "exec_module", "__import__",
              "spec_from_file_location", "import_module"}
    functions = [contract.check_static, contract._literal, contract._module_level_bindings,
                 contract._single_binding, contract._signature_stand_in, contract.validate,
                 contract.check_source]
    for function in functions:
        tree = ast.parse(inspect.getsource(function))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        names |= {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        assert not names & banned, "{} references {}".format(function.__name__, names & banned)
