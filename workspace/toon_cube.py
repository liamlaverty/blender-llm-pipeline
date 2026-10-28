"""Cell-shaded cube with a different colour on each face, outlined in black."""

from assetkit import add_box, set_face_materials

CONFIG = {
    # Tight framing, aimed at the cube's centre.
    "ortho_scale": 5.0,
    "focus_height": 0.0,
    "line_thickness": 3.0,
}

PALETTE = {
    "Red": (0.85, 0.10, 0.10, 1.0),
    "Green": (0.10, 0.70, 0.20, 1.0),
    "Blue": (0.10, 0.30, 0.90, 1.0),
    "Yellow": (1.00, 0.85, 0.10, 1.0),
    "Magenta": (0.85, 0.15, 0.75, 1.0),
    "Cyan": (0.10, 0.80, 0.85, 1.0),
}


def build(palette):
    cube = add_box("ToonCube", (0.0, 0.0, 0.0), (2.0, 2.0, 2.0), palette["Magenta"])
    set_face_materials(
        cube,
        {
            "east": palette["Red"],
            "west": palette["Green"],
            "north": palette["Blue"],
            "south": palette["Yellow"],
            "top": palette["Magenta"],
            "bottom": palette["Cyan"],
        },
    )
