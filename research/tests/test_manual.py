"""Hand-written assets (research/manual.py): the rewriter hands each brief's file back once, and the road tiles are complete."""

import glob
import os
import sys
import types

import pytest

from harness import contract
from harness.loop import NO_CHANGE

from research import REPO_ROOT, briefs as briefs_module, config as config_module, manual

ROADS = os.path.join(REPO_ROOT, "research", "briefs", "road-tiles")
ROAD_FILES = sorted(glob.glob(os.path.join(manual.MANUAL_DIR, "road-tiles", "*.py")))


def _loop_config(brief_id, brief_dir="research/briefs/road-tiles"):
    return {"brief_dir": brief_dir, "loop": {"brief_id": brief_id}}


def test_the_rewriter_hands_back_the_briefs_file_once():
    rewrite = manual.make(_loop_config("road_straight"))
    with open(os.path.join(manual.MANUAL_DIR, "road-tiles", "road_straight.py"), encoding="utf-8") as handle:
        assert rewrite("seed", None) == handle.read()
    assert rewrite("anything", None) is NO_CHANGE


def test_a_brief_without_a_file_refuses_to_run():
    with pytest.raises(FileNotFoundError, match="research/manual/road-tiles/town_hall.py"):
        manual.make(_loop_config("town_hall"))


def test_the_road_experiment_config_is_valid():
    config = config_module.load(os.path.join(REPO_ROOT, "research", "configs", "manual-road-tiles.json"))
    assert config["variants"] == ["manual"] and config["iterations"] == 1
    assert [b.id for b in config_module.resolve_briefs(config)] == sorted(
        os.path.splitext(os.path.basename(p))[0] for p in ROAD_FILES)


def test_every_road_brief_has_a_file_and_every_file_a_brief():
    briefs = sorted(brief.id for brief in briefs_module.load_all(ROADS))
    assert briefs == [os.path.splitext(os.path.basename(path))[0] for path in ROAD_FILES]
    assert len(briefs) == 7


@pytest.mark.parametrize("path", ROAD_FILES, ids=os.path.basename)
def test_each_road_tile_passes_the_contract_and_exactly_covers_its_tile(path, monkeypatch):
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    contract.check_source(source, os.path.basename(path))
    contract.check_static(source, os.path.basename(path))
    # Run build() against a stand-in assetkit that records each plan-view prism.
    parts = []
    fake = types.ModuleType("assetkit")
    fake.extrude_outline = lambda name, outline, depth, material, **kw: parts.append((outline, depth, kw))
    monkeypatch.setitem(sys.modules, "assetkit", fake)
    namespace = {}
    exec(compile(source, path, "exec"), namespace)
    namespace["build"](dict.fromkeys(namespace["PALETTE"]))
    area = 0.0
    for outline, depth, kw in parts:
        assert kw["axis"] == "Z" and kw["location"] == (0, 0, depth / 2), "a prism standing on the ground"
        assert depth in (0.2, 0.35)
        assert all(-4 - 1e-9 <= x <= 4 + 1e-9 and -4 - 1e-9 <= y <= 4 + 1e-9 for x, y in outline), "inside the 8 m tile"
        area += abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(outline, outline[1:] + outline[:1]))) / 2
    assert area == pytest.approx(64.0), "the parts cover the tile exactly once"
