"""Per-loop isolation: every loop has its own asset file and run tree."""

from pathlib import Path

import pytest

from research import SEED_PATH, layout


def _loop(tmp_path, **kwargs):
    fields = dict(experiment_id="exp", variant="B", rep=1, brief_id="water_well",
                  experiments_root=str(tmp_path / "experiments"), runs_root_base=str(tmp_path / "runs"))
    fields.update(kwargs)
    return layout.Loop(**fields)


def test_paths(tmp_path):
    loop = _loop(tmp_path)
    assert loop.slot == "rep-1"
    assert loop.cell == loop.key == "B/rep-1/water_well"
    assert Path(loop.asset_path) == tmp_path / "experiments/exp/workspace/B/rep-1/water_well.py"
    assert Path(loop.runs_root) == tmp_path / "runs/exp/B/rep-1"
    assert Path(loop.run_tree) == tmp_path / "runs/exp/B/rep-1/water-well"


def test_retry_slot_keeps_the_cell(tmp_path):
    loop = _loop(tmp_path, retry=2)
    assert loop.slot == "rep-1-retry-2"
    assert loop.cell == "B/rep-1/water_well"
    assert loop.key == "B/rep-1-retry-2/water_well"


def test_loops_of_one_brief_never_share_files(tmp_path):
    loops = [_loop(tmp_path), _loop(tmp_path, variant="C"), _loop(tmp_path, rep=2), _loop(tmp_path, retry=1)]
    assert len({loop.asset_path for loop in loops}) == len({loop.run_tree for loop in loops}) == 4


def test_prepare_copies_the_seed_once(tmp_path):
    loop = _loop(tmp_path)
    layout.prepare(loop, SEED_PATH)
    assert Path(loop.asset_path).read_bytes() == Path(SEED_PATH).read_bytes()
    with pytest.raises(FileExistsError, match="new retry slot"):
        layout.prepare(loop, SEED_PATH)


def test_prepare_refuses_a_used_run_tree(tmp_path):
    loop = _loop(tmp_path)
    Path(loop.run_tree).mkdir(parents=True)
    with pytest.raises(FileExistsError):
        layout.prepare(loop, SEED_PATH)
