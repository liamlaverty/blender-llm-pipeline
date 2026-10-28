"""End-to-end runner tests via Blender subprocess."""

from pathlib import Path

import pytest

from conftest import VIEWS, run_harness

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"


# ---------------------------------------------------------------------------
# Successful render
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def minimal_render(blender_path, tmp_path_factory):
    output_dir = tmp_path_factory.mktemp("minimal_asset")
    result = run_harness(FIXTURES_DIR / "minimal_asset.py", output_dir)
    return output_dir, result


def test_runner_exits_cleanly(minimal_render):
    _, result = minimal_render
    assert result.returncode == 0, "run_asset.py failed:\n" + result.stdout[-4000:]
    assert "Traceback" not in result.stdout


def test_runner_produces_cardinal_views(minimal_render):
    output_dir, _ = minimal_render
    for view in VIEWS:
        path = output_dir / "looking-{}".format(view) / "dimetric.png"
        assert path.exists(), "missing {}".format(path)
        assert path.stat().st_size > 0


def test_runner_produces_contact_sheet(minimal_render):
    output_dir, _ = minimal_render
    sheet = output_dir / "all-directions.png"
    assert sheet.exists()
    assert sheet.stat().st_size > 0


def test_runner_produces_blend(minimal_render):
    output_dir, _ = minimal_render
    blends = list(output_dir.glob("*.blend"))
    assert len(blends) == 1, "expected one .blend, found: {}".format(blends)
    assert blends[0].stat().st_size > 0
    assert not list(output_dir.glob("*.blend1")), "backup .blend1 should not exist"


# ---------------------------------------------------------------------------
# build() failure
# ---------------------------------------------------------------------------

def test_build_error_gives_nonzero_exit(blender_path, tmp_path):
    result = run_harness(FIXTURES_DIR / "build_error_asset.py", tmp_path)
    assert result.returncode != 0, "expected non-zero exit for a failing build()"


def test_build_error_prints_traceback(blender_path, tmp_path):
    result = run_harness(FIXTURES_DIR / "build_error_asset.py", tmp_path)
    assert "Traceback" in result.stdout or "RuntimeError" in result.stdout, (
        "expected traceback in stdout:\n" + result.stdout[-4000:]
    )


def test_build_error_leaves_no_blend(blender_path, tmp_path):
    run_harness(FIXTURES_DIR / "build_error_asset.py", tmp_path)
    blends = list(tmp_path.glob("*.blend"))
    assert not blends, "half-written blend should not exist: {}".format(blends)
