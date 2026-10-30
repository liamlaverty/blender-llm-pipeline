"""A 9 m slab, 0.5 m past every edge of one 8 m tile: the export must reject it."""

from assetkit import add_box

PALETTE = {
    "Slab": (0.85, 0.85, 0.85, 1.0),
}


def build(palette):
    add_box("Slab", (0.0, 0.0, 0.04 / 2), (9, 9, 0.04), palette["Slab"])
