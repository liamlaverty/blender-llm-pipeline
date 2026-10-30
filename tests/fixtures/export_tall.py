"""A 2 m column 25 m tall, over the game's 20 m height limit: the export must reject it."""

from assetkit import add_box

PALETTE = {
    "Column": (0.6, 0.4, 0.3, 1.0),
}


def build(palette):
    add_box("Column", (0.0, 0.0, 12.5), (2.0, 2.0, 25.0), palette["Column"])
