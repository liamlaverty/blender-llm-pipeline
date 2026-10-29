"""The framing rule in docs/asset-rules.md: brief-sized boxes are framed, and half the frame clips."""

import pytest

from conftest import SMOKE_SAMPLES, runner, runs
from harness import framing, loop

# Width (X), depth (Y), height, in metres: the largest research briefs.
SHAPES = {
    "stadium": (140, 110, 25),
    "skyscraper": (24, 24, 110),
    "wind-turbine": (70, 5, 95),
}

BOX_ASSET = '''"""Framing probe: one box standing on the ground."""

from assetkit import add_box

CONFIG = {{"ortho_scale": {ortho}, "focus_height": {focus}}}

PALETTE = {{"Body": (0.6, 0.6, 0.6, 1.0)}}


def build(palette):
    add_box("Body", (0.0, 0.0, {centre}), ({width}, {depth}, {height}), palette["Body"])
'''


def _render_box(tmp_path, width, depth, height, ortho, focus):
    asset = tmp_path / "probe_box.py"
    asset.write_text(BOX_ASSET.format(ortho=ortho, focus=focus, centre=height / 2,
                                      width=width, depth=depth, height=height))
    out = tmp_path / "run"
    out.mkdir()
    runner.launch(asset, out, samples=SMOKE_SAMPLES, timeout=600)
    return runs.read_result(out)


def test_suggested_frame():
    assert framing.suggested_frame(10, 10, 10) == (23.0, 5.0)
    assert framing.suggested_frame(140, 110, 25) == (200.0, 12.5)
    assert framing.smallest_visible_part(200, 3.0) == pytest.approx(1.25)


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_rule_frames_the_largest_briefs(blender_path, tmp_path, shape):
    width, depth, height = SHAPES[shape]
    ortho, focus = framing.suggested_frame(width, depth, height)
    result = _render_box(tmp_path, width, depth, height, ortho, focus)
    assert result["status"] == "ok", result["traceback"]
    assert result["metrics"]["clipped"] is False
    assert loop.default_accept(result), result["metrics"]


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_half_the_frame_clips_and_is_rejected(blender_path, tmp_path, shape):
    width, depth, height = SHAPES[shape]
    ortho, focus = framing.suggested_frame(width, depth, height)
    result = _render_box(tmp_path, width, depth, height, ortho / 2, focus)
    assert result["status"] == "ok", result["traceback"]
    assert result["metrics"]["clipped"] is True
    assert not loop.default_accept(result)
