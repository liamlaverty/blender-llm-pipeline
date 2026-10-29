"""Calibration variant: builds nothing, so every view is empty."""

from assetkit import add_box

CONFIG = {
    # Framed for the market crate brief (about 1.2 × 1.2 × 1 m), but nothing is there.
    "ortho_scale": 3.2,
    "focus_height": 0.5,
    "line_thickness": 3.0,
}

PALETTE = {
    "Unused": (0.6, 0.6, 0.6, 1.0),
}


def build(palette):
    # Deliberately empty: add_box is imported but never called.
    pass
