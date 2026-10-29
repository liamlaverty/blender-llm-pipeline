"""Asset that reaches outside assetkit — the source guard must reject it before it runs."""

import os

from assetkit import add_box

PALETTE = {
    "Body": (0.5, 0.5, 0.5, 1.0),
}


def build(palette):
    add_box("Body", (0.0, 0.0, 0.5), (1.0, 1.0, 1.0), palette["Body"])
    os.remove("anything")
