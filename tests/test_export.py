"""The export render in Blender: sprites sit exactly on the game's 2:1 tiles, and misfits are rejected."""

import json
import math
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from conftest import FIXTURES_DIR, REPO_ROOT, runner

EXPORT_SCRIPT = REPO_ROOT / "scripts" / "harness" / "export.py"
SPEC = REPO_ROOT / "research" / "export" / "game-spec.json"
SAMPLES = 8


def export(fixture, n, out):
    out.mkdir()
    runner.run_blender(str(EXPORT_SCRIPT), ["--asset", str(FIXTURES_DIR / fixture), "--out", str(out),
                                            "--spec", str(SPEC), "--n", str(n), "--samples", str(SAMPLES)],
                       str(out / "blender.log"), timeout=600)
    return json.loads((out / "export.json").read_text())


@pytest.mark.parametrize("fixture, n", [("export_slab_8m.py", 1), ("export_slab_16m.py", 2)])
def test_a_slab_covering_its_footprint_sits_exactly_on_its_tiles(blender_path, tmp_path, fixture, n):
    record = export(fixture, n, tmp_path / "export")
    assert record["status"] == "ok", record
    assert len(record["sprites"]) == 4 * 3, "four rotations at three zooms"
    frames = {frame["tile_px"]: frame for frame in record["frames"]}
    for sprite in record["sprites"]:
        frame = frames[sprite["tile_px"]]
        alpha = np.array(Image.open(tmp_path / "export" / sprite["file"]))[..., 3] > 0
        assert list(alpha.shape) == frame["canvas"][::-1]
        ys, xs = np.nonzero(alpha)
        (anchor_x, anchor_y), (diamond_w, diamond_h) = frame["anchor"], frame["diamond"]
        reach = math.ceil(frame["outline_px"]) + 1  # the outline and pixel filter past the silhouette
        name = sprite["file"]
        # The opaque area is the footprint's diamond plus the outline, centred on the anchor.
        assert abs(xs.min() - (anchor_x - diamond_w / 2)) <= reach, name
        assert abs(xs.max() + 1 - (anchor_x + diamond_w / 2)) <= reach, name
        assert abs(ys.min() - (anchor_y - diamond_h / 2)) <= reach, name
        assert abs(ys.max() + 1 - (anchor_y + diamond_h / 2)) <= reach, name
        assert abs((xs.min() + xs.max() + 1) / 2 - anchor_x) <= 1, name
        assert abs((ys.min() + ys.max() + 1) / 2 - anchor_y) <= 1, name
        # 2:1: the slab's width through the anchor is twice its height, outline aside.
        row, column = np.nonzero(alpha[anchor_y])[0], np.nonzero(alpha[:, anchor_x])[0]
        width = row.max() + 1 - row.min() - 2 * frame["outline_px"]
        height = column.max() + 1 - column.min() - 2 * frame["outline_px"]
        assert width / height == pytest.approx(2.0, abs=0.1), name


@pytest.mark.parametrize("fixture, words", [
    ("export_slab_9m.py", "0.5 m past the east edge"),
    ("export_tall.py", "25 m tall, over the 20 m limit"),
])
def test_an_asset_that_doesnt_fit_is_rejected_unrendered(blender_path, tmp_path, fixture, words):
    record = export(fixture, 1, tmp_path / "export")
    assert record["status"] == "rejected"
    assert any(words in problem for problem in record["problems"]), record["problems"]
    assert record["sprites"] == [] and not list((tmp_path / "export").glob("r*_z*.png"))
