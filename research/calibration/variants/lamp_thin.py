"""Calibration variant: a street lamp whose post and arm are 1 cm thick, so they render solid black."""

from assetkit import add_cone, add_cylinder, mesh_from_polygons

CONFIG = {
    # The framing rule for a 3.5 × 0.7 × 5.8 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 9.7,
    "focus_height": 2.9,
    "line_thickness": 3.0,
}

PALETTE = {
    "Base": (0.16, 0.18, 0.20, 1.0),
    "Post": (0.30, 0.34, 0.38, 1.0),
    "Lamp": (0.98, 0.90, 0.55, 1.0),
}

S = 1
POST_RADIUS = 0.005  # deliberately far too thin: 1 cm across, about one pixel
ARM_HALF = 0.005

BASE_RADIUS = S * 0.3
BASE_HEIGHT = S * 0.5
POST_TOP = S * 5.2
ARC_RADIUS = S * 0.6
ARM_REACH = S * 1.4
HEAD_RADIUS = S * 0.35

# (cos, sin) every 15 degrees from 0 to 90: assets can't import math.
QUARTER_CIRCLE = (
    (1.0000, 0.0000),
    (0.9659, 0.2588),
    (0.8660, 0.5000),
    (0.7071, 0.7071),
    (0.5000, 0.8660),
    (0.2588, 0.9659),
    (0.0000, 1.0000),
)


def add_arm(material):
    """A square-section arm rising from the post top, curving a quarter turn, then running east."""
    centres = [(ARC_RADIUS - ARC_RADIUS * c, POST_TOP + ARC_RADIUS * s, -c, s) for c, s in QUARTER_CIRCLE]
    centres.append((ARM_REACH, POST_TOP + ARC_RADIUS, 0.0, 1.0))
    verts = []
    for x, z, out_x, out_z in centres:
        outer = (x + ARM_HALF * out_x, z + ARM_HALF * out_z)
        inner = (x - ARM_HALF * out_x, z - ARM_HALF * out_z)
        verts += [(outer[0], -ARM_HALF, outer[1]), (outer[0], ARM_HALF, outer[1]),
                  (inner[0], ARM_HALF, inner[1]), (inner[0], -ARM_HALF, inner[1])]
    faces = [(0, 1, 2, 3)]
    for ring in range(len(centres) - 1):
        a, b = ring * 4, ring * 4 + 4
        faces += [(a + k, b + k, b + (k + 1) % 4, a + (k + 1) % 4) for k in range(4)]
    last = (len(centres) - 1) * 4
    faces.append((last + 3, last + 2, last + 1, last))
    return mesh_from_polygons("Arm", verts, faces, material)


def build(palette):
    add_cylinder("Base", (0.0, 0.0, BASE_HEIGHT / 2.0), BASE_RADIUS, BASE_HEIGHT, palette["Base"])
    add_cylinder("Post", (0.0, 0.0, POST_TOP / 2.0), POST_RADIUS, POST_TOP, palette["Post"])
    add_arm(palette["Post"])
    head_height = S * 0.3
    head_z = POST_TOP + ARC_RADIUS - ARM_HALF - head_height / 2.0
    add_cone("Head", (ARM_REACH, 0.0, head_z), HEAD_RADIUS, HEAD_RADIUS * 0.45, head_height, palette["Lamp"])
