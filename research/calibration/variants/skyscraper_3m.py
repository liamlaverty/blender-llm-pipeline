"""Calibration variant: a glass skyscraper only 3 m tall, framed correctly, so only scale gives it away."""

from assetkit import add_box, add_cone

CONFIG = {
    # The framing rule for a 0.7 × 0.8 × 3 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 4.6,
    "focus_height": 1.5,
    "line_thickness": 3.0,
}

PALETTE = {
    "Glass": (0.25, 0.55, 0.75, 1.0),
    "Column": (0.15, 0.17, 0.20, 1.0),
    "Roof": (0.55, 0.57, 0.60, 1.0),
    "Spire": (0.80, 0.82, 0.85, 1.0),
    "Canopy": (0.85, 0.85, 0.82, 1.0),
    "Door": (0.12, 0.25, 0.35, 1.0),
}

# Deliberately wrong: the brief's 24 m × 90 m tower, built at 3/110 of its size.
TOWER_HALF = 0.33
TOWER_HEIGHT = 2.45
COLUMN = 0.045
SPIRE_HEIGHT = 0.55


def build(palette):
    add_box("Tower", (0.0, 0.0, TOWER_HEIGHT / 2.0), (TOWER_HALF * 2, TOWER_HALF * 2, TOWER_HEIGHT), palette["Glass"])
    for x in (-TOWER_HALF, TOWER_HALF):
        for y in (-TOWER_HALF, TOWER_HALF):
            add_box("Column", (x, y, TOWER_HEIGHT / 2.0), (COLUMN, COLUMN, TOWER_HEIGHT + 0.01), palette["Column"])
    add_box("Roof", (0.0, 0.0, TOWER_HEIGHT + 0.01), (TOWER_HALF * 2 + COLUMN, TOWER_HALF * 2 + COLUMN, 0.02), palette["Roof"])
    add_cone("Spire", (0.0, 0.0, TOWER_HEIGHT + 0.02 + SPIRE_HEIGHT / 2.0), 0.05, 0.0, SPIRE_HEIGHT, palette["Spire"])
    add_box("Door", (0.0, -TOWER_HALF - 0.005, 0.05), (0.12, 0.02, 0.1), palette["Door"])
    add_box("Canopy", (0.0, -TOWER_HALF - 0.04, 0.115), (0.22, 0.08, 0.02), palette["Canopy"])
