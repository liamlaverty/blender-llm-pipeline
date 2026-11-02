"""A preview of an export: every sprite on a drawn 2:1 tile grid, for checking it by eye.

    python -m research.export.preview runs/export/<asset>/<stamp>/

One row per zoom, one column per rotation, on mid-grey. Under each sprite is a grid of
(n + 2) × (n + 2) tiles with the n × n footprint shaded, drawn from the same frame numbers the
sprite was rendered with, so a sprite that's off its tiles shows at once. Writes ``preview.png``
(every zoom) and ``preview_z<tile px>.png`` (one row per zoom, for viewing at full size) into the
export directory, and returns the path of ``preview.png``.
"""

import os
import sys

from PIL import Image, ImageDraw

from research.export.render import read_export

GREY = (128, 128, 128, 255)
FOOTPRINT = (150, 170, 150, 255)
GRID = (90, 90, 90, 255)
LABEL = (20, 20, 20, 255)
PAD = 12


def _diamond(anchor, u, v, tile_px):
    """Corners of the tile whose grid cell is (u, v), counted in tiles from the footprint's centre."""
    ax, ay = anchor
    half_w, half_h = tile_px / 2.0, tile_px / 4.0

    def point(a, b):
        return ax + (a - b) * half_w, ay + (a + b) * half_h
    return [point(u, v), point(u + 1, v), point(u + 1, v + 1), point(u, v + 1)]


def panel(sprite_path, frame):
    """One sprite on its tile grid: an image a tile wider than the canvas on every side."""
    n, tile_px = frame["n"], frame["tile_px"]
    canvas_w, canvas_h = frame["canvas"]
    image = Image.new("RGBA", (canvas_w + 2 * tile_px, canvas_h + 2 * tile_px), GREY)
    anchor = (frame["anchor"][0] + tile_px, frame["anchor"][1] + tile_px)
    draw = ImageDraw.Draw(image)
    low, high = -n / 2.0 - 1, n / 2.0 + 1
    cells = [low + i for i in range(int(high - low))]
    for u in cells:
        for v in cells:
            inside = -n / 2.0 <= u < n / 2.0 and -n / 2.0 <= v < n / 2.0
            draw.polygon(_diamond(anchor, u, v, tile_px), fill=FOOTPRINT if inside else None, outline=GRID)
    with Image.open(sprite_path) as sprite:
        image.alpha_composite(sprite.convert("RGBA"), (tile_px, tile_px))
    return image


def _sheet(rows):
    """The panels laid out one row per zoom, each labelled with its rotation, view and zoom."""
    width = max(sum(image.width for _, image in row) + PAD * (len(row) + 1) for row in rows)
    height = sum(max(image.height for _, image in row) + PAD * 2 for row in rows) + PAD
    sheet = Image.new("RGBA", (width, height), GREY)
    draw = ImageDraw.Draw(sheet)
    y = PAD
    for row in rows:
        x = PAD
        for sprite, image in row:
            draw.text((x, y), "r{} {} z{}".format(sprite["rotation"], sprite["view"], sprite["tile_px"]), fill=LABEL)
            sheet.alpha_composite(image, (x, y + PAD))
            x += image.width + PAD
        y += max(image.height for _, image in row) + PAD * 2
    return sheet.convert("RGB")


def compose(export_dir):
    record = read_export(export_dir)
    frames = {frame["tile_px"]: frame for frame in record["frames"]}
    rows = {}
    for tile_px in sorted(frames):
        sprites = sorted((s for s in record["sprites"] if s["tile_px"] == tile_px), key=lambda s: s["rotation"])
        rows[tile_px] = [(s, panel(os.path.join(export_dir, s["file"]), frames[tile_px])) for s in sprites]
        _sheet([rows[tile_px]]).save(os.path.join(export_dir, "preview_z{}.png".format(tile_px)))
    path = os.path.join(export_dir, "preview.png")
    _sheet(list(rows.values())).save(path)
    return path


if __name__ == "__main__":
    print(compose(sys.argv[1]))
