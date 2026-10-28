"""Primitive mesh builders."""

import bpy

# Compass name for the axis each face normal points along; +Y is north.
FACE_DIRECTIONS = {
    "+X": "east",
    "-X": "west",
    "+Y": "north",
    "-Y": "south",
    "+Z": "top",
    "-Z": "bottom",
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


def set_face_materials(obj, materials):
    """Give faces their own material by the direction they face, in the object's own axes.

    ``materials`` maps any of ``FACE_DIRECTIONS``' compass names to a material; faces not named
    keep the object's existing material.  Returns the object.
    """
    unknown = sorted(set(materials) - set(FACE_DIRECTIONS.values()))
    if unknown:
        raise ValueError(
            "Unknown face direction(s) {}; use {}.".format(
                unknown, sorted(FACE_DIRECTIONS.values())
            )
        )

    slots = {}
    for direction, material in materials.items():
        slots[direction] = len(obj.data.materials)
        obj.data.materials.append(material)

    for polygon in obj.data.polygons:
        direction = FACE_DIRECTIONS[face_key(polygon.normal)]
        if direction in slots:
            polygon.material_index = slots[direction]
    return obj


def make_mesh(name, verts, faces, material):
    """Build mesh data from vertex/face lists without placing it in the scene.

    Place copies with ``duplicate``.  Faces must be wound so all normals point outwards; Freestyle
    crease detection depends on correct winding.  Returns the mesh.
    """
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    mesh.materials.append(material)
    return mesh


def mesh_from_polygons(name, verts, faces, material):
    """Build a mesh object from vertex/face lists, wound as for ``make_mesh``.

    Returns the linked object.
    """
    mesh = make_mesh(name + "Mesh", verts, faces, material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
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
