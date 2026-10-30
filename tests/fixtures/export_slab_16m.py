"""Exactly 2 × 2 tiles of 8 m: its sprite must cover their diamond."""

from assetkit import add_box

PALETTE = {
    "Slab": (0.85, 0.85, 0.85, 1.0),
}


def build(palette):
    add_box("Slab", (0.0, 0.0, 0.04 / 2), (16, 16, 0.04), palette["Slab"])
