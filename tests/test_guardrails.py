"""Guardrails against generated asset code: the source guard, CONFIG checks and the polygon ceiling."""

import types
from pathlib import Path

import pytest

from conftest import FIXTURES_DIR, SMOKE_SAMPLES, WORKSPACE_DIR, runner, runs
from harness import settings
from harness.contract import ContractError, check_source, load_asset, validate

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
        "from assetkit import add_box, radians\n"
        "__doc__\n"
        "def build(palette):\n"
        "    for i in range(3):\n"
        "        add_box('B', (i, 0, 0), (1, 1, 1), palette['Body'], rotation_z=radians(45))\n"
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
