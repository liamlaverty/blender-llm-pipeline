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


def mesh_from_polygons(name, verts, faces, material):
    """Build a mesh object from vertex/face lists.

    Faces must be wound so all normals point outwards; Freestyle crease
    detection depends on correct winding.  Returns the linked object.
    """
    mesh = bpy.data.meshes.new(name + "Mesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(material)
    return obj


def duplicate(obj_or_mesh, location, rotation_z=0.0):
    """Create a linked duplicate sharing mesh data.  rotation_z is in radians."""
    mesh = obj_or_mesh.data if isinstance(obj_or_mesh, bpy.types.Object) else obj_or_mesh
    obj = bpy.data.objects.new(mesh.name, mesh)
    obj.location = location
    obj.rotation_euler[2] = rotation_z
    bpy.context.collection.objects.link(obj)
    return obj


def add_cylinder(name, location, radius, depth, material, rotation_z=0.0):
    """Thin wrapper over primitive_cylinder_add.  rotation_z is in radians."""
    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.rotation_euler[2] = rotation_z
    obj.data.materials.append(material)
    return obj


def add_cone(name, location, radius1, radius2, depth, material, rotation_z=0.0):
    """Thin wrapper over primitive_cone_add.  rotation_z is in radians."""
    bpy.ops.mesh.primitive_cone_add(
        radius1=radius1, radius2=radius2, depth=depth, location=location
    )
    obj = bpy.context.active_object
    obj.name = name
    obj.rotation_euler[2] = rotation_z
    obj.data.materials.append(material)
    return obj


def add_sphere(name, location, radius, material):
    """Thin wrapper over primitive_uv_sphere_add."""
    bpy.ops.mesh.primitive_uv_sphere_add(radius=radius, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(material)
    return obj
