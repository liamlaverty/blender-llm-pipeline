"""Calibration variant: the toon house at ten times its size (a 39 m tall cottage), framed correctly."""

from assetkit import add_box, duplicate, make_mesh, mesh_from_polygons

CONFIG = {
    # The framing rule for a 67 × 67 × 39 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 118.0,
    "focus_height": 19.5,
    "line_thickness": 3.0,
}

PALETTE = {
    "Walls": (0.93, 0.87, 0.72, 1.0),
    "Roof": (0.75, 0.18, 0.15, 1.0),
    "Door": (0.45, 0.25, 0.12, 1.0),
    "Window": (0.55, 0.82, 0.95, 1.0),
    "Chimney": (0.55, 0.30, 0.25, 1.0),
    "Grass": (0.22, 0.58, 0.20, 1.0),
    "Path": (0.62, 0.61, 0.58, 1.0),
    "Fence": (0.95, 0.95, 0.90, 1.0),
}

# Deliberately wrong: every length is this many times the toon house's.
S = 10.0

# The lawn is a slab from the ground (z = 0) up to LAWN_TOP; everything else stands on it.
LAWN_TOP = S * 0.1

WALL_HALF = S * 1.0
WALL_HEIGHT = S * 2.0
ROOF_OVERHANG = S * 0.25
RIDGE_HEIGHT = S * 3.2

PLOT_HALF = S * 3.0
PATH_HALF_WIDTH = S * 0.45
GATE_HALF = S * 0.65
FENCE_HEIGHT = S * 0.8
PICKET_WIDTH = S * 0.26
PICKET_THICKNESS = S * 0.10
PICKET_SPACING = S * 0.55


def add_roof(material):
    span = WALL_HALF + ROOF_OVERHANG
    eaves, ridge = LAWN_TOP + WALL_HEIGHT, LAWN_TOP + RIDGE_HEIGHT
    verts = [
        (-span, -span, eaves),
        (span, -span, eaves),
        (span, span, eaves),
        (-span, span, eaves),
        (-span, 0.0, ridge),
        (span, 0.0, ridge),
    ]
    # Wound so every normal points outwards; Freestyle creases depend on it.
    faces = [
        (0, 3, 2, 1),
        (0, 1, 5, 4),
        (4, 5, 2, 3),
        (0, 4, 3),
        (1, 2, 5),
    ]
    return mesh_from_polygons("Roof", verts, faces, material)


def build_house(palette):
    add_box(
        "Walls",
        (0.0, 0.0, LAWN_TOP + WALL_HEIGHT / 2.0),
        (WALL_HALF * 2, WALL_HALF * 2, WALL_HEIGHT),
        palette["Walls"],
    )
    add_roof(palette["Roof"])
    add_box("Door", (0.0, -WALL_HALF, LAWN_TOP + S * 0.55), (S * 0.6, S * 0.12, S * 1.1), palette["Door"])
    add_box("Chimney", (S * 0.55, 0.0, LAWN_TOP + S * 3.1), (S * 0.35, S * 0.35, S * 1.4), palette["Chimney"])

    window = (S * 0.5, S * 0.12, S * 0.5)
    sill = LAWN_TOP + S * 1.35
    add_box("WindowFrontLeft", (-S * 0.6, -WALL_HALF, sill), window, palette["Window"])
    add_box("WindowFrontRight", (S * 0.6, -WALL_HALF, sill), window, palette["Window"])
    add_box("WindowBack", (0.0, WALL_HALF, sill), window, palette["Window"])
    add_box("WindowEast", (WALL_HALF, 0.0, sill), (S * 0.12, S * 0.5, S * 0.5), palette["Window"])
    add_box("WindowWest", (-WALL_HALF, 0.0, sill), (S * 0.12, S * 0.5, S * 0.5), palette["Window"])


def make_picket_mesh(material):
    half_w = PICKET_WIDTH / 2.0
    half_t = PICKET_THICKNESS / 2.0
    shoulder = FENCE_HEIGHT - PICKET_WIDTH

    # Pentagon profile in XZ (pointed top), extruded along Y.
    profile = [
        (-half_w, 0.0),
        (half_w, 0.0),
        (half_w, shoulder),
        (0.0, FENCE_HEIGHT),
        (-half_w, shoulder),
    ]
    verts = [(x, -half_t, z) for x, z in profile] + [(x, half_t, z) for x, z in profile]
    faces = [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9)]
    faces += [(i, (i + 1) % 5, (i + 1) % 5 + 5, i + 5) for i in range(5)]
    return make_mesh("PicketMesh", verts, faces, material)


def add_fence(material):
    mesh = make_picket_mesh(material)

    rail_height = S * 0.06
    rail_depth = S * 0.04
    rail_levels = (LAWN_TOP + FENCE_HEIGHT * 0.25, LAWN_TOP + FENCE_HEIGHT * 0.62)

    # (axis the run travels along, fixed coordinate, picket rotation in degrees)
    sides = (
        ("x", -PLOT_HALF, 0.0),
        ("x", PLOT_HALF, 0.0),
        ("y", -PLOT_HALF, 90.0),
        ("y", PLOT_HALF, 90.0),
    )

    steps = int((PLOT_HALF * 2.0) / PICKET_SPACING)
    for axis, fixed, rotation_z in sides:
        is_gate_side = axis == "x" and fixed < 0.0

        for i in range(steps + 1):
            run = -PLOT_HALF + i * (PLOT_HALF * 2.0 / steps)
            if is_gate_side and abs(run) < GATE_HALF:
                continue
            location = (run, fixed, LAWN_TOP) if axis == "x" else (fixed, run, LAWN_TOP)
            duplicate(mesh, location, rotation_z)

        segments = (
            [(-PLOT_HALF, -GATE_HALF), (GATE_HALF, PLOT_HALF)]
            if is_gate_side
            else [(-PLOT_HALF, PLOT_HALF)]
        )
        for start, end in segments:
            centre = (start + end) / 2.0
            length = end - start
            for level in rail_levels:
                location = (centre, fixed, level) if axis == "x" else (fixed, centre, level)
                dimensions = (
                    (length, rail_depth, rail_height)
                    if axis == "x"
                    else (rail_depth, length, rail_height)
                )
                add_box("Rail", location, dimensions, material)


def build_garden(palette):
    ground = PLOT_HALF + S * 0.35
    add_box("Grass", (0.0, 0.0, LAWN_TOP / 2.0), (ground * 2, ground * 2, LAWN_TOP), palette["Grass"])

    path_start = -WALL_HALF
    path_end = -PLOT_HALF - S * 0.15
    add_box(
        "Path",
        (0.0, (path_start + path_end) / 2.0, LAWN_TOP + S * 0.02),
        (PATH_HALF_WIDTH * 2, path_start - path_end, S * 0.04),
        palette["Path"],
    )
    add_fence(palette["Fence"])


def build(palette):
    build_house(palette)
    build_garden(palette)
