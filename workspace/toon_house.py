"""Cell-shaded cartoon house: cube walls, gable roof, door, windows, chimney, garden and fence."""

from assetkit import add_box, add_gable_roof, array, bounds, extrude_outline, place_on

CONFIG = {
    # The framing rule for a 6.7 × 6.7 × 3.9 m asset (docs/asset-rules.md, rule 8).
    "ortho_scale": 11.8,
    "focus_height": 1.95,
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

WALL_HALF = 1.0
WALL_HEIGHT = 2.0

PLOT_HALF = 3.0
GATE_HALF = 0.65
FENCE_HEIGHT = 0.8
PICKET_WIDTH = 0.26
PICKET_THICKNESS = 0.10
PICKET_SPACING = 0.6
PICKETS_PER_SIDE = 11


def build_house(palette, lawn):
    walls = add_box("Walls", (0.0, 0.0, 0.0), (WALL_HALF * 2, WALL_HALF * 2, WALL_HEIGHT), palette["Walls"])
    place_on(walls, lawn)
    eaves = bounds(walls).top
    add_gable_roof("Roof", (0.0, 0.0, eaves), (WALL_HALF * 2, WALL_HALF * 2), 1.2, palette["Roof"],
                   overhang=0.25, ridge_axis="X")
    # The chimney rises through the south slope and stands clear of the ridge.
    add_box("Chimney", (0.55, 0.0, eaves + 1.0), (0.35, 0.35, 1.4), palette["Chimney"])

    floor = bounds(lawn).top
    add_box("Door", (0.0, -WALL_HALF, floor + 0.55), (0.6, 0.12, 1.1), palette["Door"])
    sill = floor + 1.35
    window = (0.5, 0.12, 0.5)
    add_box("WindowFrontLeft", (-0.6, -WALL_HALF, sill), window, palette["Window"])
    add_box("WindowFrontRight", (0.6, -WALL_HALF, sill), window, palette["Window"])
    add_box("WindowBack", (0.0, WALL_HALF, sill), window, palette["Window"])
    add_box("WindowEast", (WALL_HALF, 0.0, sill), (0.12, 0.5, 0.5), palette["Window"])
    add_box("WindowWest", (-WALL_HALF, 0.0, sill), (0.12, 0.5, 0.5), palette["Window"])


def picket(material, location, axis):
    """One pointed picket. axis="Y" faces north-south (the front and back runs), "X" east-west."""
    half = PICKET_WIDTH / 2.0
    shoulder = FENCE_HEIGHT - PICKET_WIDTH
    outline = [(-half, 0.0), (half, 0.0), (half, shoulder), (0.0, FENCE_HEIGHT), (-half, shoulder)]
    return extrude_outline("Picket", outline, PICKET_THICKNESS, material, location=location, axis=axis)


def build_fence(material, floor):
    step = PICKET_SPACING
    # Back, east and west runs: a full row of pickets each.
    array(picket(material, (-PLOT_HALF, PLOT_HALF, floor), "Y"), PICKETS_PER_SIDE, (step, 0, 0))
    for x in (-PLOT_HALF, PLOT_HALF):
        array(picket(material, (x, -PLOT_HALF, floor), "X"), PICKETS_PER_SIDE, (0, step, 0))
    # Front run: two rows, leaving a gate gap over the path.
    per_half = int((PLOT_HALF - GATE_HALF) / step) + 1
    array(picket(material, (-PLOT_HALF, -PLOT_HALF, floor), "Y"), per_half, (step, 0, 0))
    array(picket(material, (PLOT_HALF, -PLOT_HALF, floor), "Y"), per_half, (-step, 0, 0))

    # Two rails along each run; the front rails stop at the gate.
    for level in (floor + FENCE_HEIGHT * 0.25, floor + FENCE_HEIGHT * 0.62):
        add_box("Rail", (0.0, PLOT_HALF, level), (PLOT_HALF * 2, 0.04, 0.06), material)
        for x in (-PLOT_HALF, PLOT_HALF):
            add_box("Rail", (x, 0.0, level), (0.04, PLOT_HALF * 2, 0.06), material)
        length = PLOT_HALF - GATE_HALF
        for sign in (-1, 1):
            add_box("Rail", (sign * (GATE_HALF + length / 2.0), -PLOT_HALF, level), (length, 0.04, 0.06), material)


def build(palette):
    ground = PLOT_HALF + 0.35
    lawn = add_box("Grass", (0.0, 0.0, 0.05), (ground * 2, ground * 2, 0.1), palette["Grass"])
    floor = bounds(lawn).top
    path = add_box("Path", (0.0, -(WALL_HALF + ground) / 2.0, 0.0), (0.9, ground - WALL_HALF, 0.04), palette["Path"])
    place_on(path, lawn)
    build_house(palette, lawn)
    build_fence(palette["Fence"], floor)
