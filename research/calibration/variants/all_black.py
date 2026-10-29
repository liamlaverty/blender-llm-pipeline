"""Calibration variant: a black box far bigger than the frame, so every view is solid black."""

from assetkit import add_box

CONFIG = {
    # Deliberately far too narrow for the box: it fills every view edge to edge.
    "ortho_scale": 30.0,
    "focus_height": 15.0,
    "line_thickness": 3.0,
}

PALETTE = {
    "Black": (0.0, 0.0, 0.0, 1.0),
}


def build(palette):
    add_box("Block", (0.0, 0.0, 30.0), (80.0, 80.0, 60.0), palette["Black"])
