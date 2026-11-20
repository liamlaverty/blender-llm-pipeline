"""Swatch asset for tools/palette/measure.py: one 1.6 m cube per test colour, in a grid.

Rendered by the normal harness, so the colours come out exactly as an asset's would.
"""

from assetkit import add_box

GREYS = [0.03, 0.08, 0.15, 0.25, 0.4, 0.55, 0.7, 0.85, 0.95]
HUES = {
    "red": (0.75, 0.15, 0.12), "orange": (0.85, 0.45, 0.12), "sand": (0.85, 0.75, 0.50),
    "green": (0.22, 0.55, 0.20), "teal": (0.15, 0.50, 0.50), "blue": (0.20, 0.35, 0.70),
    "purple": (0.45, 0.25, 0.60), "brown": (0.45, 0.28, 0.15), "slate": (0.30, 0.34, 0.40),
}
SHADES = {"dark": 0.45, "mid": 1.0, "light": None}     # light: half way to white


def _shade(rgb, shade):
    if shade == "light":
        return tuple(round(c + (1 - c) * 0.5, 3) for c in rgb)
    return tuple(round(c * SHADES[shade], 3) for c in rgb)


SWATCHES = [("grey %.2f" % g, (g, g, g)) for g in GREYS]
SWATCHES += [("%s %s" % (shade, hue), _shade(rgb, shade)) for hue, rgb in HUES.items() for shade in SHADES]

PALETTE = {"S%02d" % i: (r, g, b, 1.0) for i, (_label, (r, g, b)) in enumerate(SWATCHES)}

CONFIG = {}

COLUMNS = 6
PITCH = 3.0
SIZE = 1.6


def build(palette):
    rows = (len(SWATCHES) + COLUMNS - 1) // COLUMNS
    for i in range(len(SWATCHES)):
        col, row = i % COLUMNS, i // COLUMNS
        x = (col - (COLUMNS - 1) / 2) * PITCH
        y = ((rows - 1) / 2 - row) * PITCH
        add_box("S%02d" % i, (x, y, SIZE / 2), (SIZE, SIZE, SIZE), palette["S%02d" % i])
