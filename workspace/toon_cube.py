"""Cell-shaded blue cube with a gold cap, outlined in black."""

from assetkit import add_box, place_on

CONFIG = {
    # Tight framing, aimed at the middle of the 2 × 2 × 2.6 m asset.
    "ortho_scale": 5.0,
    "focus_height": 1.3,
    "line_thickness": 3.0,
}

PALETTE = {
    "Body": (0.10, 0.30, 0.90, 1.0),
    "Cap": (1.00, 0.85, 0.10, 1.0),
}


def build(palette):
    cube = add_box("ToonCube", (0.0, 0.0, 1.0), (2.0, 2.0, 2.0), palette["Body"], bevel=0.05)
    cap = add_box("Cap", (0.0, 0.0, 0.0), (1.2, 1.2, 0.6), palette["Cap"], bevel=0.05)
    place_on(cap, cube)
