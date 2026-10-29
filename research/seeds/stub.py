"""Experiment seed: the file every loop starts from. It describes no brief.

A single 1 m box on the ground, with the default CONFIG. It passes the contract, so the first
attempt edits a valid file, but it says nothing about what the asset should be.
"""

from assetkit import add_box

CONFIG = {
    "ortho_scale": 9.5,
    "focus_height": 1.6,
    "line_thickness": 3.0,
}

PALETTE = {
    "Body": (0.6, 0.6, 0.6, 1.0),
}


def build(palette):
    add_box("Body", (0.0, 0.0, 0.5), (1.0, 1.0, 1.0), palette["Body"])
