"""Exactly one 8 m tile: its sprite must cover the tile's diamond."""

from assetkit import add_box

PALETTE = {
    "Slab": (0.85, 0.85, 0.85, 1.0),
}


def build(palette):
    add_box("Slab", (0.0, 0.0, 0.04 / 2), (8, 8, 0.04), palette["Slab"])
