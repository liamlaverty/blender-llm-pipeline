"""Run directories: layout, immutability, result.json and metrics."""

import datetime
import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import FIXTURES_DIR, SMOKE_SAMPLES, VIEWS, runner, runs
from harness import loop, settings

UTC = datetime.timezone.utc


def _snapshot(directory):
    """Map every file under ``directory`` to a hash of its contents."""
    return {
        path.relative_to(directory): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(directory).rglob("*"))
        if path.is_file()
    }


# ---------------------------------------------------------------------------
# Pure Python: no Blender needed.
# ---------------------------------------------------------------------------

def test_asset_name_comes_from_the_file():
    assert runs.asset_name("workspace/toon_house.py") == "toon-house"


def test_run_dirs_sort_chronologically(tmp_path):
    first = datetime.datetime(2026, 10, 28, 9, 59, 59, tzinfo=UTC)
    second = first + datetime.timedelta(seconds=1)
    names = [
        Path(runs.new_run_dir(tmp_path, "cube", now)).name for now in (first, first, second)
    ]
    assert names == ["20261028T095959Z-000", "20261028T095959Z-001", "20261028T100000Z-000"]
    assert names == sorted(names)


def test_run_dir_timestamps_are_utc(tmp_path):
    bst = datetime.timezone(datetime.timedelta(hours=1))
    local = datetime.datetime(2026, 7, 1, 12, 0, 0, tzinfo=bst)
    assert Path(runs.new_run_dir(tmp_path, "cube", local)).name == "20260701T110000Z-000"


def test_result_is_written_once(tmp_path):
    runs.write_result(tmp_path, runs.new_result("cube"))
    with pytest.raises(FileExistsError):
        runs.write_result(tmp_path, runs.new_result("cube"))


def test_launch_refuses_a_finished_run_dir(tmp_path):
    runs.write_result(tmp_path, runs.new_result("cube"))
    with pytest.raises(ValueError, match="immutable"):
        runner.launch(FIXTURES_DIR / "minimal_asset.py", tmp_path)


def test_launch_writes_a_result_when_blender_dies_without_one(tmp_path):
    completed = runner.launch(FIXTURES_DIR / "minimal_asset.py", tmp_path, blender=shutil.which("false"))
    assert completed.returncode != 0

    result = runs.read_result(tmp_path)
    assert result["status"] == "render_error"
    assert result["asset"] == "minimal-asset"
    assert "without writing result.json" in result["traceback"]
    assert (tmp_path / runs.LOG_FILENAME).exists()


# ---------------------------------------------------------------------------
# Blender: successful runs.
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def two_runs(blender_path, tmp_path_factory):
    """Run the minimal fixture twice into one runs root, snapshotting the first in between."""
    runs_root = tmp_path_factory.mktemp("runs")
    source = FIXTURES_DIR / "minimal_asset.py"
    first = Path(runner.new_run(source, runs_root, samples=SMOKE_SAMPLES, timeout=1800))
    first_snapshot = _snapshot(first)
    second = Path(runner.new_run(source, runs_root, samples=SMOKE_SAMPLES, timeout=1800))
    return runs_root, source, first, first_snapshot, second


def test_each_run_gets_its_own_directory(two_runs):
    runs_root, _, first, _, second = two_runs
    assert first != second
    assert first.parent == second.parent == runs_root / "minimal-asset"
    assert first.name < second.name, "run directories must sort chronologically"


def test_earlier_run_is_untouched_by_later_one(two_runs):
    _, _, first, first_snapshot, _ = two_runs
    assert _snapshot(first) == first_snapshot


def test_run_dir_holds_exact_source(two_runs):
    _, source, first, _, _ = two_runs
    assert (first / runs.SOURCE_FILENAME).read_bytes() == source.read_bytes()


def test_run_dir_layout(two_runs):
    _, _, first, _, _ = two_runs
    for view in VIEWS:
        assert (first / "looking-{}".format(view) / "dimetric.png").is_file()
    for name in (runs.SHEET_FILENAME, runs.BLEND_FILENAME, runs.RESULT_FILENAME, runs.LOG_FILENAME):
        assert (first / name).is_file(), "missing {}".format(name)
    assert not list(first.glob("*.blend1"))
    assert not (first / "__pycache__").exists(), "loading the asset must not write bytecode"


def test_result_json_on_success(two_runs):
    _, _, first, _, _ = two_runs
    result = runs.read_result(first)

    assert set(result) == set(runs.new_result("x")), "fields must never be omitted"
    assert result["status"] == "ok"
    assert result["asset"] == "minimal-asset"
    assert result["traceback"] is None
    assert result["duration_s"] > 0
    assert result["blender_version"].startswith(settings.BLENDER_VERSION)
    # quality is None because the tests pass an exact sample count rather than a preset.
    assert result["render"] == {
        "quality": None,
        "projection": "dimetric",
        "samples": SMOKE_SAMPLES,
        "azimuth_offset": 45.0,
        "auto_frame": False,
    }
    assert result["config"] == {"ortho_scale": 6.0, "focus_height": 0.75, "line_thickness": 2.5}

    outputs = result["outputs"]
    paths = [outputs["sheet"], outputs["blend"], *outputs["views"]]
    assert all(not Path(path).is_absolute() for path in paths), "paths must be run-relative"
    assert all((first / path).is_file() for path in paths)


def test_metrics_on_success(two_runs):
    _, _, first, _, _ = two_runs
    metrics = runs.read_result(first)["metrics"]
    assert metrics["object_count"] == 2
    assert metrics["polygon_count"] == 12, "two boxes, six faces each"
    # Body spans z 0–1 and Top z 1.0–1.4, both within one unit square.
    assert metrics["bbox"] == pytest.approx([1.0, 1.0, 1.4])
    assert metrics["bounds"][0] == pytest.approx([-0.5, -0.5, 0.0])
    assert metrics["bounds"][1] == pytest.approx([0.5, 0.5, 1.4])
    assert 0.0 < metrics["alpha_coverage"] < 1.0
    assert metrics["clipped"] is False


def test_log_captures_blender_output(two_runs):
    _, _, first, _, _ = two_runs
    log = (first / runs.LOG_FILENAME).read_text()
    # Blender's own logger, not the harness's prints ("Rendered image saved to"): 5.x logs each saved
    # render as "render | Saved: '<path>'" (3.6 printed "Fra:" progress lines instead).
    assert "| Saved: '" in log, "Blender's own output should be captured"
    assert "run_asset: ok" in log


def test_workspace_assets_report_ok_and_fill_the_frame(rendered_asset):
    asset, output_dir, _ = rendered_asset
    result = runs.read_result(output_dir)
    assert result["status"] == "ok"
    assert result["asset"] == asset
    assert result["metrics"]["alpha_coverage"] > 0.05
    # They are the model's worked examples, so they must follow the rules they teach.
    assert loop.default_accept(result), "workspace assets must be framed and not clipped"
    assert result["metrics"]["bounds"][0][2] >= 0.0, "workspace assets must stand on the ground"


def test_empty_asset_has_near_zero_coverage(blender_path, tmp_path):
    completed = runner.launch(FIXTURES_DIR / "empty_asset.py", tmp_path, samples=SMOKE_SAMPLES)
    assert completed.returncode == 0, completed.stdout[-4000:]
    metrics = runs.read_result(tmp_path)["metrics"]
    assert metrics["alpha_coverage"] < 0.01
    assert metrics["object_count"] == 0
    assert metrics["polygon_count"] == 0
    assert metrics["bbox"] is None and metrics["bounds"] is None
    assert metrics["clipped"] is None, "nothing rendered, so neither clipped nor not"


OFFSET_ASSET = '''"""A box standing 3 m east and 2 m south of the origin."""

from assetkit import add_box

CONFIG = {"ortho_scale": 12.0, "focus_height": 0.5}

PALETTE = {"Body": (0.6, 0.6, 0.6, 1.0)}


def build(palette):
    add_box("Body", (3.0, -2.0, 0.5), (1.0, 1.0, 1.0), palette["Body"])
'''


def test_bounds_show_where_the_asset_stands(blender_path, tmp_path):
    asset = tmp_path / "offset_asset.py"
    asset.write_text(OFFSET_ASSET)
    out = tmp_path / "run"
    out.mkdir()
    runner.launch(asset, out, samples=SMOKE_SAMPLES)
    metrics = runs.read_result(out)["metrics"]
    assert metrics["bbox"] == pytest.approx([1.0, 1.0, 1.0])
    assert metrics["bounds"][0] == pytest.approx([2.5, -2.5, 0.0])
    assert metrics["bounds"][1] == pytest.approx([3.5, -1.5, 1.0])


# ---------------------------------------------------------------------------
# Blender: failures are recorded, never silent.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "fixture, status, message",
    [
        ("contract_error_asset.py", "contract_error", "outside 0.0"),
        ("import_error_asset.py", "contract_error", "intentionally broken at import"),
        ("build_error_asset.py", "build_error", "intentionally failed"),
        ("exit_asset.py", "build_error", "asset tried to exit"),
    ],
)
def test_failed_run_records_status_and_traceback(blender_path, tmp_path, fixture, status, message):
    completed = runner.launch(FIXTURES_DIR / fixture, tmp_path, samples=SMOKE_SAMPLES)
    assert completed.returncode != 0

    result = runs.read_result(tmp_path)
    assert result["status"] == status
    assert message in result["traceback"]
    assert message in completed.stdout, "traceback should also reach stdout"
    assert result["outputs"] is None
    assert not (tmp_path / runs.BLEND_FILENAME).exists(), "no half-written blend"
    assert (tmp_path / runs.SOURCE_FILENAME).exists(), "even failed runs keep their source"
    if status == "contract_error":
        assert result["config"] is None and result["metrics"] is None
    else:
        assert result["config"] is not None
        assert result["metrics"] == {
            "alpha_coverage": None,
            "object_count": None,
            "polygon_count": None,
            "bbox": None,
            "bounds": None,
            "clipped": None,
        }


def test_run_asset_refuses_a_finished_run_dir(blender_path, tmp_path):
    runs.write_result(tmp_path, runs.new_result("cube"))
    before = _snapshot(tmp_path)
    completed = subprocess.run(
        [
            blender_path,
            *runner.BLENDER_FLAGS,
            "--python",
            runner.RUN_ASSET,
            "--",
            "--asset",
            str(FIXTURES_DIR / "minimal_asset.py"),
            "--out",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert completed.returncode == 2
    assert "immutable" in completed.stdout
    assert _snapshot(tmp_path) == before
