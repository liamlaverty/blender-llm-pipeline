"""Cell-shaded cartoon house: cube walls, gable roof, door, windows, chimney, garden and fence.

Run headless:
    /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \\
        --gpu-backend opengl --python scripts/toon_house.py -- --projection dimetric
"""

import math
import os
import sys

import bpy

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from common import camera as camera_utils
from common import cli, imaging, materials, paths, render, scene
from common.geometry import add_box

WALL_HALF = 1.0
WALL_HEIGHT = 2.0
ROOF_OVERHANG = 0.25
RIDGE_HEIGHT = 3.2

PLOT_HALF = 3.0
PATH_HALF_WIDTH = 0.45
GATE_HALF = 0.65
FENCE_HEIGHT = 0.8
PICKET_WIDTH = 0.26
PICKET_THICKNESS = 0.10
PICKET_SPACING = 0.55

COLOURS = {
    "Walls": (0.93, 0.87, 0.72, 1.0),
    "Roof": (0.75, 0.18, 0.15, 1.0),
    "Door": (0.45, 0.25, 0.12, 1.0),
    "Window": (0.55, 0.82, 0.95, 1.0),
    "Chimney": (0.55, 0.30, 0.25, 1.0),
    "Grass": (0.22, 0.58, 0.20, 1.0),
    "Path": (0.62, 0.61, 0.58, 1.0),
    "Fence": (0.95, 0.95, 0.90, 1.0),
}


def add_roof(material):
    span = WALL_HALF + ROOF_OVERHANG
    verts = [
        (-span, -span, WALL_HEIGHT),
        (span, -span, WALL_HEIGHT),
        (span, span, WALL_HEIGHT),
        (-span, span, WALL_HEIGHT),
        (-span, 0.0, RIDGE_HEIGHT),
        (span, 0.0, RIDGE_HEIGHT),
    ]
    # Wound so every normal points outwards; Freestyle creases depend on it.
    faces = [
        (0, 3, 2, 1),
        (0, 1, 5, 4),
        (4, 5, 2, 3),
        (0, 4, 3),
        (1, 2, 5),
    ]

    mesh = bpy.data.meshes.new("RoofMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()

    roof = bpy.data.objects.new("Roof", mesh)
    bpy.context.collection.objects.link(roof)
    roof.data.materials.append(material)
    return roof


def build_house(palette):
    add_box(
        "Walls",
        (0.0, 0.0, WALL_HEIGHT / 2.0),
        (WALL_HALF * 2, WALL_HALF * 2, WALL_HEIGHT),
        palette["Walls"],
    )
    add_roof(palette["Roof"])
    add_box("Door", (0.0, -WALL_HALF, 0.55), (0.6, 0.12, 1.1), palette["Door"])
    add_box("Chimney", (0.55, 0.0, 3.1), (0.35, 0.35, 1.4), palette["Chimney"])

    window = (0.5, 0.12, 0.5)
    add_box("WindowFrontLeft", (-0.6, -WALL_HALF, 1.35), window, palette["Window"])
    add_box("WindowFrontRight", (0.6, -WALL_HALF, 1.35), window, palette["Window"])
    add_box("WindowBack", (0.0, WALL_HALF, 1.35), window, palette["Window"])
    add_box("WindowEast", (WALL_HALF, 0.0, 1.35), (0.12, 0.5, 0.5), palette["Window"])
    add_box("WindowWest", (-WALL_HALF, 0.0, 1.35), (0.12, 0.5, 0.5), palette["Window"])


def make_picket_mesh():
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

    mesh = bpy.data.meshes.new("PicketMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    return mesh


def add_fence(material):
    mesh = make_picket_mesh()
    mesh.materials.append(material)

    rail_height = 0.06
    rail_depth = 0.04
    rail_levels = (FENCE_HEIGHT * 0.25, FENCE_HEIGHT * 0.62)

    # (axis the run travels along, fixed coordinate, picket rotation)
    sides = (
        ("x", -PLOT_HALF, 0.0),
        ("x", PLOT_HALF, 0.0),
        ("y", -PLOT_HALF, math.radians(90.0)),
        ("y", PLOT_HALF, math.radians(90.0)),
    )

    steps = int((PLOT_HALF * 2.0) / PICKET_SPACING)
    for axis, fixed, rotation_z in sides:
        is_gate_side = axis == "x" and fixed < 0.0

        for i in range(steps + 1):
            run = -PLOT_HALF + i * (PLOT_HALF * 2.0 / steps)
            if is_gate_side and abs(run) < GATE_HALF:
                continue
            location = (run, fixed, 0.0) if axis == "x" else (fixed, run, 0.0)
            picket = bpy.data.objects.new("Picket", mesh)
            picket.location = location
            picket.rotation_euler[2] = rotation_z
            bpy.context.collection.objects.link(picket)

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
    ground = PLOT_HALF + 0.35
    add_box("Grass", (0.0, 0.0, -0.05), (ground * 2, ground * 2, 0.1), palette["Grass"])

    path_start = -WALL_HALF
    path_end = -PLOT_HALF - 0.15
    add_box(
        "Path",
        (0.0, (path_start + path_end) / 2.0, 0.02),
        (PATH_HALF_WIDTH * 2, path_start - path_end, 0.04),
        palette["Path"],
    )
    add_fence(palette["Fence"])


def add_focus(height=1.6):
    bpy.ops.object.empty_add(location=(0.0, 0.0, height))
    focus = bpy.context.active_object
    focus.name = "Focus"
    return focus


def parse_args():
    parser = cli.base_parser(
        __doc__, os.path.join(paths.ASSETS_DIR, "toon-house"), azimuth_offset=45.0
    )
    parser.add_argument("--line-thickness", type=float, default=3.0, help="Outline width in pixels.")
    parser.add_argument("--ortho-scale", type=float, default=9.5, help="Orthographic framing width.")
    return cli.parse_args(parser)


def main():
    args = parse_args()

    scene.clear_scene()
    palette = {
        name: materials.make_toon_material(name, colour) for name, colour in COLOURS.items()
    }
    build_house(palette)
    build_garden(palette)
    focus = add_focus()

    camera = camera_utils.add_camera(args.projection, ortho_scale=args.ortho_scale)
    light_rig = scene.add_lights()
    scene.set_ambient(0.5)
    render.configure_render(args.samples)
    render.enable_outlines(args.line_thickness)

    rendered = render.render_cardinal_views(
        camera, focus, light_rig, args.projection, args.azimuth_offset, args.output_dir
    )

    sheet_path = os.path.join(args.output_dir, "all-directions.png")
    imaging.stitch_grid(
        [rendered[name] for name in ("north", "east", "south", "west")],
        sheet_path,
        name="AllDirections",
    )
    print("Contact sheet saved to: {}".format(sheet_path))

    render.save_blend(args.output_dir, "toon-house.blend")


if __name__ == "__main__":
    main()
    sys.exit(0)
