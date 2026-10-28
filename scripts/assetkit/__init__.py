"""Stable facade for asset files.

Asset files must import only from here, never from ``common`` directly.
Internals of ``common`` can be reorganised freely without invalidating
any asset file that sticks to this surface.

Rotation arguments at the assetkit boundary are expressed in **degrees**
and converted to radians internally, because generated code gets radians
wrong constantly.
"""

import math

from common.geometry import (
    add_cone as _add_cone,
    add_cylinder as _add_cylinder,
    add_sphere as _add_sphere,
    duplicate as _duplicate,
    make_mesh,
    mesh_from_polygons,
    set_face_materials,
)
from common.geometry import add_box as _add_box
from common.materials import make_toon_material

__all__ = [
    "add_box",
    "add_cone",
    "add_cylinder",
    "add_sphere",
    "duplicate",
    "make_mesh",
    "make_toon_material",
    "mesh_from_polygons",
    "radians",
    "set_face_materials",
]

#: Convenience re-export so asset files never need ``import math``.
radians = math.radians


def add_box(name, location, dimensions, material, rotation_z=0.0):
    """Create a box primitive.  ``rotation_z`` is in degrees."""
    return _add_box(name, location, dimensions, material, math.radians(rotation_z))


def add_cylinder(name, location, radius, depth, material, rotation_z=0.0):
    """Create a cylinder primitive.  ``rotation_z`` is in degrees."""
    return _add_cylinder(name, location, radius, depth, material, math.radians(rotation_z))


def add_cone(name, location, radius1, radius2, depth, material, rotation_z=0.0):
    """Create a cone primitive.  ``rotation_z`` is in degrees."""
    return _add_cone(name, location, radius1, radius2, depth, material, math.radians(rotation_z))


def add_sphere(name, location, radius, material):
    """Create a UV-sphere primitive."""
    return _add_sphere(name, location, radius, material)


def duplicate(obj_or_mesh, location, rotation_z=0.0):
    """Linked duplicate sharing mesh data.  ``rotation_z`` is in degrees."""
    return _duplicate(obj_or_mesh, location, math.radians(rotation_z))
