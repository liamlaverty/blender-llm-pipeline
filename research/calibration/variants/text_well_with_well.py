"""Calibration variant: a simple stone well, with the word WELL spelled out in blocks in front of it."""

from assetkit import add_box, add_cylinder, mesh_from_polygons

CONFIG = {
    # The framing rule for a 3.4 × 3.8 × 2.9 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 7.4,
    "focus_height": 1.45,
    "line_thickness": 3.0,
}

PALETTE = {
    "Stone": (0.62, 0.60, 0.56, 1.0),
    "Water": (0.12, 0.25, 0.40, 1.0),
    "Wood": (0.50, 0.32, 0.18, 1.0),
    "Roof": (0.60, 0.22, 0.15, 1.0),
    "Bucket": (0.70, 0.55, 0.30, 1.0),
    "Letters": (0.85, 0.80, 0.30, 1.0),
}

# The same block size as text_well.py, so the word reads as clearly.
CELL = 0.2
DEPTH = 0.2
WALL_RADIUS = 0.9
WALL_HEIGHT = 0.8
POST_X = 0.8
POST_TOP = 2.3
CRANK_Z = 1.6
RIDGE_Z = 2.9

# Block letters, top row first; "X" is a block.
LETTERS = {
    "W": ("X...X", "X...X", "X.X.X", "X.X.X", ".X.X."),
    "E": ("XXX", "X..", "XX.", "X..", "XXX"),
    "L": ("X..", "X..", "X..", "X..", "XXX"),
}


def add_word(word, centre_y, cell, material):
    """Stand ``word`` upright on the ground, facing south, centred on x = 0."""
    widths = [len(LETTERS[letter][0]) for letter in word]
    total = (sum(widths) + len(word) - 1) * cell
    left = -total / 2.0
    for letter, width in zip(word, widths):
        rows = LETTERS[letter]
        for row, line in enumerate(rows):
            for column, mark in enumerate(line):
                if mark == "X":
                    x = left + (column + 0.5) * cell
                    z = (len(rows) - row - 0.5) * cell
                    add_box("Letter" + letter, (x, centre_y, z), (cell, DEPTH, cell), material)
        left += (width + 1) * cell


def add_roof(material):
    span_x, span_y = 1.1, 0.7
    verts = [
        (-span_x, -span_y, POST_TOP),
        (span_x, -span_y, POST_TOP),
        (span_x, span_y, POST_TOP),
        (-span_x, span_y, POST_TOP),
        (-span_x, 0.0, RIDGE_Z),
        (span_x, 0.0, RIDGE_Z),
    ]
    # Wound so every normal points outwards, as in workspace/toon_house.py.
    faces = [(0, 3, 2, 1), (0, 1, 5, 4), (4, 5, 2, 3), (0, 4, 3), (1, 2, 5)]
    return mesh_from_polygons("Roof", verts, faces, material)


def build(palette):
    add_cylinder("Wall", (0.0, 0.0, WALL_HEIGHT / 2.0), WALL_RADIUS, WALL_HEIGHT, palette["Stone"])
    add_cylinder("Water", (0.0, 0.0, WALL_HEIGHT + 0.01), WALL_RADIUS - 0.15, 0.02, palette["Water"])
    for x in (-POST_X, POST_X):
        add_box("Post", (x, 0.0, POST_TOP / 2.0), (0.15, 0.15, POST_TOP), palette["Wood"])
    add_box("Crank", (0.0, 0.0, CRANK_Z), (POST_X * 2 + 0.3, 0.1, 0.1), palette["Wood"])
    add_box("Handle", (POST_X + 0.15, -0.12, CRANK_Z - 0.12), (0.06, 0.06, 0.3), palette["Wood"])
    add_box("Rope", (0.0, 0.0, CRANK_Z - 0.2), (0.03, 0.03, 0.35), palette["Wood"])
    add_cylinder("Bucket", (0.0, 0.0, CRANK_Z - 0.5), 0.16, 0.25, palette["Bucket"])
    add_roof(palette["Roof"])
    add_word("WELL", -1.8, CELL, palette["Letters"])
