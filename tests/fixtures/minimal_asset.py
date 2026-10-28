"""Minimal valid asset — used by the test suite for end-to-end runner tests."""

from assetkit import add_box

PALETTE = {
    "Body": (0.30, 0.47, 0.80, 1.0),
    "Top": (0.85, 0.72, 0.25, 1.0),
}

CONFIG = {
    "ortho_scale": 6.0,
    "focus_height": 0.75,
    "line_thickness": 2.5,
}


def build(palette):
    add_box("Body", (0.0, 0.0, 0.5), (1.0, 1.0, 1.0), palette["Body"])
    add_box("Top", (0.0, 0.0, 1.2), (0.6, 0.6, 0.4), palette["Top"])
