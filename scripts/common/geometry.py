"""Primitive mesh builders."""

import bpy

from . import materials

# Face colours keyed by the axis the face normal points along.
FACE_COLOURS = {
    "+X": ("Red", (0.85, 0.10, 0.10, 1.0)),
    "-X": ("Green", (0.10, 0.70, 0.20, 1.0)),
    "+Y": ("Blue", (0.10, 0.30, 0.90, 1.0)),
    "-Y": ("Yellow", (1.00, 0.85, 0.10, 1.0)),
    "+Z": ("Magenta", (0.85, 0.15, 0.75, 1.0)),
    "-Z": ("Cyan", (0.10, 0.80, 0.85, 1.0)),
}


def face_key(normal):
    axis = max(range(3), key=lambda i: abs(normal[i]))
    return "{}{}".format("+" if normal[axis] >= 0 else "-", "XYZ"[axis])


def add_box(name, location, dimensions, material, rotation_z=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=location)
    box = bpy.context.active_object
    box.name = name
    box.scale = dimensions
    box.rotation_euler[2] = rotation_z
    box.data.materials.append(material)
    return box


def make_cube(material_factory=materials.make_material, name="SimpleCube"):
    bpy.ops.mesh.primitive_cube_add(size=2.0, location=(0, 0, 0))
    cube = bpy.context.active_object
    cube.name = name

    slots = {}
    for key, (colour_name, colour) in FACE_COLOURS.items():
        slots[key] = len(cube.data.materials)
        cube.data.materials.append(material_factory(colour_name, colour))

    for polygon in cube.data.polygons:
        polygon.material_index = slots[face_key(polygon.normal)]
    return cube
