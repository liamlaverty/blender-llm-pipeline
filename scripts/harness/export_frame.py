"""The game's frame for an export render: canvas, scale, anchor and camera, per footprint and zoom.

No ``bpy``: the host tests this, and the export pipeline uses it inside Blender.

The game draws 2:1 dimetric tiles. Seen from an elevation *e*, a ground square turned 45° is
1 / sin *e* times wider than it is tall, so 2:1 needs **e = 30°**, not the research renders'
atan(0.5) ≈ 26.57° (which is the slope of the tile's edges on screen, not the camera's angle).

For a footprint of n × n tiles of ``tile_m`` metres, at a zoom where a tile is ``tile_px`` wide:

- pixels per metre: ``ppm = tile_px / (tile_m × √2)``, so one tile is exactly ``tile_px`` ×
  ``tile_px / 2`` pixels;
- the footprint's diamond is ``n × tile_px`` wide and half that tall;
- headroom above the diamond's back corner holds the tallest allowed building:
  ``ceil(max_height_m × cos e × ppm)``;
- the canvas is the diamond plus the headroom plus a margin for the outline on every side, all in
  whole pixels, and is the same for every asset with the same n and zoom;
- the **anchor** is the footprint's ground centre (the diamond's centre), in canvas pixels from
  the top-left corner. Every diamond corner lands on a pixel edge.

The camera aims at ``(0, 0, focus_height)``. A height h shows ``h × cos e × ppm`` pixels above
the ground origin, so ``focus_height`` puts the origin on the anchor's row without shifting the
camera. ``ortho_scale`` is the canvas width in metres, with the camera's sensor fit horizontal.
"""

import hashlib
import json
import math


def load_spec(path):
    with open(path, encoding="utf-8") as handle:
        spec = json.load(handle)
    missing = sorted({"tile_m", "elevation_deg", "azimuth_offset_deg", "max_height_m", "rotations", "zooms"} - set(spec))
    if missing:
        raise ValueError("{}: missing {}".format(path, missing))
    return spec


def spec_hash(spec):
    """A short, stable hash of the spec, so a game can refuse sprites made for another one."""
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def margin_px(outline_px):
    """Room on every side for the outline. Measured on an 8 m slab, it reaches up to ``outline + 1``
    pixels past the footprint's diamond (the outline and Cycles' pixel filter), so this leaves 2 more."""
    return int(math.ceil(outline_px)) + 3


def frame(n, zoom, spec):
    """The frame for an n × n footprint at one zoom (an entry of ``spec["zooms"]``)."""
    if not (isinstance(n, int) and n >= 1):
        raise ValueError("n must be a whole number of tiles, 1 or more, not {!r}".format(n))
    tile_px = zoom["tile_px"]
    if tile_px % 4:
        raise ValueError("tile_px {} must be a multiple of 4, so every diamond corner is on a pixel edge".format(tile_px))
    elevation = math.radians(spec["elevation_deg"])
    ppm = tile_px / (spec["tile_m"] * math.sqrt(2))
    diamond_w = n * tile_px
    diamond_h = diamond_w // 2
    headroom = int(math.ceil(spec["max_height_m"] * math.cos(elevation) * ppm))
    margin = margin_px(zoom["outline_px"])
    canvas_w = diamond_w + 2 * margin
    canvas_h = diamond_h + headroom + 2 * margin
    anchor = (canvas_w // 2, canvas_h - margin - diamond_h // 2)
    # The anchor sits this many pixels below the canvas centre; a point that high above the
    # origin is what the camera must aim at.
    below_centre = anchor[1] - canvas_h / 2.0
    focus_height = below_centre / (math.cos(elevation) * ppm)
    return {
        "n": n,
        "tile_px": tile_px,
        "outline_px": zoom["outline_px"],
        "ppm": ppm,
        "canvas": [canvas_w, canvas_h],
        "anchor": list(anchor),
        "diamond": [diamond_w, diamond_h],
        "margin": margin,
        "ortho_scale": canvas_w / ppm,
        "focus_height": focus_height,
    }


def footprint_problems(bounds, n, spec):
    """Why an asset with these measured bounds can't be exported at n × n, or an empty list.

    The asset must sit inside its footprint, centred on the origin, above the ground, and no taller
    than ``max_height_m``.
    """
    if not bounds:
        return ["nothing was built"]
    tolerance = 0.01
    half = n * spec["tile_m"] / 2.0
    (min_x, min_y, min_z), (max_x, max_y, max_z) = bounds
    problems = []
    for edge, by in (("east", max_x - half), ("west", -half - min_x), ("north", max_y - half), ("south", -half - min_y)):
        if by > tolerance:
            problems.append("{:.2g} m past the {} edge of the {:g} m × {:g} m footprint".format(by, edge, 2 * half, 2 * half))
    if min_z < -tolerance:
        problems.append("{:.2g} m below the ground".format(-min_z))
    if max_z > spec["max_height_m"] + tolerance:
        problems.append("{:g} m tall, over the {:g} m limit".format(round(max_z, 2), spec["max_height_m"]))
    return problems


def sprite_name(rotation_index, tile_px):
    """``r<i>_z<tile_px>.png``: lower-case letters, digits and underscores, safe as a content name."""
    return "r{}_z{}.png".format(rotation_index, tile_px)
