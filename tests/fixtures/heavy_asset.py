"""Asset that builds past the polygon ceiling (500 spheres × 512 faces) — rejected before rendering."""

from assetkit import add_sphere

PALETTE = {
    "Body": (0.5, 0.6, 0.8, 1.0),
}


def build(palette):
    for i in range(500):
        add_sphere("Ball", ((i % 25) * 0.5, (i // 25) * 0.5, 0.25), 0.22, palette["Body"], segments=32, rings=16)
