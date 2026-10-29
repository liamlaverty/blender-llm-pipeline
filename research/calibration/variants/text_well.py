"""Calibration variant: the word WELL spelled out in blocks, and no well at all."""

from assetkit import add_box

CONFIG = {
    # The framing rule for a 3.4 × 0.2 × 1 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 3.6,
    "focus_height": 0.5,
    "line_thickness": 3.0,
}

PALETTE = {
    "Letters": (0.55, 0.55, 0.60, 1.0),
}

CELL = 0.2
DEPTH = 0.2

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


def build(palette):
    add_word("WELL", 0.0, CELL, palette["Letters"])
