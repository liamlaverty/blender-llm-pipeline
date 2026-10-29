"""The experiment seed: a valid, brief-neutral file every loop starts from."""

import ast
from pathlib import Path

from harness import runner, runs
from harness.contract import CONFIG_DEFAULTS, check_source

from research import SEED_PATH

SEED_SOURCE = Path(SEED_PATH).read_text()


def _literal(name):
    for node in ast.parse(SEED_SOURCE).body:
        if isinstance(node, ast.Assign) and [target.id for target in node.targets] == [name]:
            return ast.literal_eval(node.value)
    raise AssertionError("{} not found".format(name))


def test_seed_passes_the_source_guard():
    check_source(SEED_SOURCE, "stub.py")


def test_seed_uses_default_config_and_one_colour():
    assert _literal("CONFIG") == CONFIG_DEFAULTS
    assert list(_literal("PALETTE")) == ["Body"]


def test_seed_builds_one_box():
    build = [node for node in ast.parse(SEED_SOURCE).body if isinstance(node, ast.FunctionDef)]
    assert [function.name for function in build] == ["build"]
    assert [arg.arg for arg in build[0].args.args] == ["palette"]
    calls = [node.func.id for node in ast.walk(build[0]) if isinstance(node, ast.Call)]
    assert calls == ["add_box"]


def test_seed_renders(blender_path, tmp_path):
    completed = runner.launch(SEED_PATH, tmp_path, samples=8, timeout=600)
    result = runs.read_result(tmp_path)
    assert result["status"] == "ok", completed.stdout[-4000:]
    assert result["metrics"]["object_count"] == 1
    assert 0.0 < result["metrics"]["alpha_coverage"] < 0.9
