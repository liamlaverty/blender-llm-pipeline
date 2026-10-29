"""Calibration variant: a plain grey 8 m cube, standing in for any building."""

from assetkit import add_box

CONFIG = {
    # The framing rule for an 8 × 8 × 8 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 18.4,
    "focus_height": 4.0,
    "line_thickness": 3.0,
}

PALETTE = {
    "Grey": (0.6, 0.6, 0.6, 1.0),
}

SIZE = 8.0


def build(palette):
    add_box("Cube", (0.0, 0.0, SIZE / 2.0), (SIZE, SIZE, SIZE), palette["Grey"])
