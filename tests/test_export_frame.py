"""The export frame's arithmetic, on the host: 2:1 tiles, whole pixels, the anchor and the camera."""

import json
import math
from pathlib import Path

import pytest

from harness import export_frame

SPEC = export_frame.load_spec(Path(__file__).resolve().parents[1] / "research" / "export" / "game-spec.json")
ZOOMS = SPEC["zooms"]


def test_the_spec_is_the_games():
    assert SPEC["elevation_deg"] == 30 and SPEC["tile_m"] == 8 and SPEC["rotations"][0] == "north"
    # Filmic, like the research renders: the lights were tuned under it, and Standard washes the palette out.
    assert SPEC["view_transform"] == "Filmic" and {zoom["outline_px"] for zoom in ZOOMS} == {1.0}
    assert [zoom["tile_px"] for zoom in ZOOMS] == [32, 64, 128]


@pytest.mark.parametrize("n", [1, 2, 3, 4])
@pytest.mark.parametrize("zoom", ZOOMS, ids=lambda zoom: "z{}".format(zoom["tile_px"]))
def test_frame_is_whole_pixels_and_2_to_1(n, zoom):
    frame = export_frame.frame(n, zoom, SPEC)
    tile_px = zoom["tile_px"]
    assert frame["diamond"] == [n * tile_px, n * tile_px // 2]
    # One tile of tile_m metres is exactly tile_px wide on screen, and half that tall at 30°.
    assert SPEC["tile_m"] * math.sqrt(2) * frame["ppm"] == pytest.approx(tile_px)
    assert SPEC["tile_m"] * math.sqrt(2) * frame["ppm"] * math.sin(math.radians(30)) == pytest.approx(tile_px / 2)
    assert all(isinstance(v, int) for v in frame["canvas"] + frame["anchor"])
    canvas_w, canvas_h = frame["canvas"]
    margin = frame["margin"]
    # The anchor is the diamond's centre, with the diamond's corners on pixel edges inside the margin.
    assert frame["anchor"][0] == margin + n * tile_px // 2
    assert frame["anchor"][1] + n * tile_px // 4 == canvas_h - margin
    # The tallest allowed building at the back corner still fits under the top margin.
    back_corner = frame["anchor"][1] - n * tile_px // 4
    top = back_corner - SPEC["max_height_m"] * math.cos(math.radians(30)) * frame["ppm"]
    assert top >= margin
    assert frame["ortho_scale"] * frame["ppm"] == pytest.approx(canvas_w)


def test_focus_height_puts_the_origin_on_the_anchor():
    frame = export_frame.frame(2, ZOOMS[1], SPEC)
    # The camera aims at (0, 0, focus_height), which lands on the canvas centre; the origin sits
    # focus_height × cos 30° × ppm pixels below it.
    origin_row = frame["canvas"][1] / 2 + frame["focus_height"] * math.cos(math.radians(30)) * frame["ppm"]
    assert origin_row == pytest.approx(frame["anchor"][1])


def test_canvas_is_fixed_per_n_and_zoom():
    assert export_frame.frame(2, ZOOMS[0], SPEC) == export_frame.frame(2, ZOOMS[0], SPEC)
    assert export_frame.frame(1, ZOOMS[0], SPEC)["canvas"] != export_frame.frame(2, ZOOMS[0], SPEC)["canvas"]


def test_bad_frames_are_refused():
    with pytest.raises(ValueError, match="whole number of tiles"):
        export_frame.frame(0, ZOOMS[0], SPEC)
    with pytest.raises(ValueError, match="multiple of 4"):
        export_frame.frame(1, {"tile_px": 30, "outline_px": 1}, SPEC)


@pytest.mark.parametrize("bounds, words", [
    ([[-4.4, -4.0, 0.0], [4.0, 4.0, 3.0]], "0.4 m past the west edge"),
    ([[-4.0, -4.0, 0.0], [4.0, 4.6, 3.0]], "0.6 m past the north edge"),
    ([[-4.0, -4.0, -0.5], [4.0, 4.0, 3.0]], "0.5 m below the ground"),
    ([[-1.0, -1.0, 0.0], [1.0, 1.0, 25.0]], "25 m tall, over the 20 m limit"),
    (None, "nothing was built"),
])
def test_footprint_problems(bounds, words):
    assert any(words in problem for problem in export_frame.footprint_problems(bounds, 1, SPEC))


def test_an_asset_exactly_filling_its_footprint_fits():
    assert export_frame.footprint_problems([[-8.0, -8.0, 0.0], [8.0, 8.0, 12.0]], 2, SPEC) == []


def test_spec_hash_and_names():
    assert export_frame.spec_hash(SPEC) == export_frame.spec_hash(json.loads(json.dumps(SPEC)))
    assert export_frame.spec_hash(dict(SPEC, tile_m=16)) != export_frame.spec_hash(SPEC)
    assert export_frame.sprite_name(3, 128) == "r3_z128.png"
