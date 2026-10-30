"""assetkit: the only module an asset file may import.

Coordinates and units
    Metres. +X is east, +Y is north, +Z is up. The ground is z = 0.
    Angles are in degrees, everywhere: ``rotation_z=90`` is a quarter turn. Generated code gets
    radians wrong constantly, so they're converted here, never by the asset.
    Unless a function says otherwise, ``location`` is the centre of the shape.

Return values
    Every ``add_*`` function returns the new object. Group helpers return a list.
    Pass these results to ``duplicate``, ``array``, ``place_on``, ``transform`` and ``mirror``.

Materials
    ``material`` is always a value from the ``palette`` dict that ``build(palette)`` receives,
    for example ``palette["Walls"]``. Never a colour tuple.

Polygon budget
    Round shapes default to few segments (8 to 12). This keeps the polygon count inside
    the harness limit and suits the faceted toon style. With 8 or more segments, Freestyle's
    default crease angle (about 134 degrees) does not draw a line along every facet.

Implementation notes (not for the prompt)
    * Geometry comes from ``_meshgen``, which is pure Python and tested on the host. Its angles
      are radians; the conversion from degrees happens only in this module.
    * ``bpy`` and ``mathutils`` are imported inside functions, so ``import assetkit`` works on
      the host. ``contract.py`` reads ``__all__`` from this file's syntax tree, without importing it.
    * Objects are never parented. ``bounds`` and ``place_on`` read ``matrix_basis`` directly,
      so they need no depsgraph update.
"""

from __future__ import annotations

import math
from typing import Iterable, NamedTuple, Sequence, Union

from . import _meshgen as _mg

__all__ = [
    # shapes
    "add_box", "add_beam", "add_cylinder", "add_cone", "add_frustum", "add_sphere", "add_ring",
    "add_gable_roof", "add_arch", "add_rock", "extrude_outline", "revolve", "mesh_from_polygons",
    # copies and layout
    "duplicate", "array", "radial_array", "mirror", "copy_parts", "group", "transform",
    "bounds", "place_on",
    # helpers
    "Bounds",
]

Vec3 = Sequence[float]
Parts = Union[object, Sequence[object]]


# --------------------------------------------------------------------------- #
# Internal helpers
# --------------------------------------------------------------------------- #

def _bpy():
    import bpy  # Blender only
    return bpy


def _mathutils():
    import mathutils  # Blender only
    return mathutils


def _collection():
    # The harness builds into a cleared scene with no collection of its own (common.scene).
    return _bpy().context.scene.collection


def _vec3(name: str, value) -> tuple[float, float, float]:
    try:
        x, y, z = value
        return float(x), float(y), float(z)
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be three numbers (x, y, z), not {value!r}") from None


def _rotation(rotation, rotation_z) -> tuple[float, float, float]:
    """An Euler rotation in radians, from ``rotation`` (rx, ry, rz) or ``rotation_z``, both in degrees."""
    if rotation is None:
        return 0.0, 0.0, math.radians(float(rotation_z))
    if rotation_z:
        raise ValueError("pass either rotation=(rx, ry, rz) or rotation_z, not both")
    return tuple(math.radians(angle) for angle in _vec3("rotation", rotation))


def _check_material(material):
    bpy = _bpy()
    if not isinstance(material, bpy.types.Material):
        raise TypeError(
            f"material must be a palette entry such as palette[\"Walls\"], not {type(material).__name__}. "
            "Add the colour to PALETTE and pass palette[name]."
        )
    return material


def _new_object(name: str, mesh, material, location, rotation):
    bpy = _bpy()
    if not isinstance(name, str) or not name:
        raise ValueError(f"name must be a non-empty string, not {name!r}")
    _check_material(material)
    verts, faces = mesh
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    me.update()
    me.materials.append(material)
    obj = bpy.data.objects.new(name, me)
    _collection().objects.link(obj)
    obj.location = _vec3("location", location)
    obj.rotation_euler = rotation
    return obj


def _flatten(parts) -> list:
    if isinstance(parts, (list, tuple)):
        out = []
        for p in parts:
            out.extend(_flatten(p))
        return out
    if parts is None:
        return []
    if not hasattr(parts, "matrix_basis"):
        raise TypeError(f"expected an object returned by assetkit, or a list of them, not {type(parts).__name__}")
    return [parts]


def _linked_copy(obj):
    new = obj.copy()           # shares obj.data, so it is a linked duplicate
    _collection().objects.link(new)
    return new


# --------------------------------------------------------------------------- #
# Shapes
# --------------------------------------------------------------------------- #

def add_box(name: str, location: Vec3, dimensions: Vec3, material, rotation_z: float = 0.0, *,
            rotation: Vec3 | None = None, bevel: float = 0.0):
    """Box with its centre at location; dimensions are full sizes (x, y, z) in metres.

    bevel chamfers every edge by that many metres (one segment). Keep it small, about 0.02 to 0.08:
    each bevel adds edges that Freestyle may outline.
    Example: add_box("Crate", (0, 0, 0.3), (0.6, 0.6, 0.6), palette["Wood"], bevel=0.04)
    """
    # TODO(regression): when bevel == 0 and rotation is None, the old path through
    # common.geometry.add_box can be kept so the Phase 1 reference images match byte for byte.
    mesh = _mg.box(*_vec3("dimensions", dimensions), bevel=bevel)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_beam(name: str, start: Vec3, end: Vec3, thickness, material, *, roll: float = 0.0):
    """Square or rectangular beam from point start to point end. Use it for posts, rafters, cranks and braces.

    thickness is one number (square section) or (width, height) in metres.
    roll turns the beam about its own length, in degrees.
    Example: add_beam("Brace", (-1, 0, 0), (0, 0, 1.5), 0.1, palette["Wood"])
    """
    w, h = (thickness, thickness) if isinstance(thickness, (int, float)) else tuple(thickness)
    mesh, mid = _mg.beam(_vec3("start", start), _vec3("end", end), w, h, math.radians(float(roll)))
    return _new_object(name, mesh, material, mid, (0.0, 0.0, 0.0))


def add_cylinder(name: str, location: Vec3, radius: float, depth: float, material, *,
                 segments: int = 8, axis: str = "Z", rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Cylinder centred on location. depth is its length along axis ("X", "Y" or "Z").

    Use axis="X" or "Y" for wheels, logs and cranks instead of working out a rotation.
    Example: add_cylinder("Wheel", (0, -0.6, 0.4), 0.4, 0.1, palette["Wood"], axis="Y", segments=12)
    """
    mesh = _mg.along_axis(_mg.cylinder(radius, depth, segments), axis)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_cone(name: str, location: Vec3, radius: float, depth: float, material, *,
             segments: int = 8, axis: str = "Z", rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Cone centred on location, pointing towards +axis. radius is at the base.

    Example: add_cone("Spire", (0, 0, 6), 1.2, 2.5, palette["Roof"])
    """
    mesh = _mg.along_axis(_mg.cone(radius, depth, segments), axis)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_frustum(name: str, location: Vec3, radius_bottom: float, radius_top: float, depth: float, material, *,
                segments: int = 8, axis: str = "Z", rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Tapered cylinder centred on location. radius_bottom is at -axis, radius_top at +axis.

    Use it for buckets, tree trunks, tapered towers and lamp shades.
    Example: add_frustum("Bucket", (0, 0, 0.15), 0.12, 0.16, 0.3, palette["Wood"])
    """
    mesh = _mg.along_axis(_mg.frustum(radius_bottom, radius_top, depth, segments), axis)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_sphere(name: str, location: Vec3, radius: float, material, *,
               segments: int = 8, rings: int = 5, rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Low-poly sphere centred on location. It has segments x rings faces (40 by default).

    Example: add_sphere("Canopy", (0, 0, 2.6), 1.1, palette["Leaves"])
    """
    mesh = _mg.sphere(radius, segments, rings)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_ring(name: str, location: Vec3, radius_outer: float, radius_inner: float, depth: float, material, *,
             segments: int = 12, axis: str = "Z", rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Hollow cylinder (a tube) centred on location. Use it for well walls, wheel rims and barrel hoops.

    Example: add_ring("WellWall", (0, 0, 0.45), 1.0, 0.75, 0.9, palette["Stone"])
    """
    mesh = _mg.along_axis(_mg.ring(radius_outer, radius_inner, depth, segments), axis)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_gable_roof(name: str, location: Vec3, footprint: Vec3 | Sequence[float], height: float, material, *,
                   overhang: float = 0.2, ridge_axis: str = "X"):
    """Pitched roof. location is the centre of the eaves: (x, y, height of the wall tops).

    footprint is the (x, y) size of the walls it covers. overhang extends it on every side.
    height is from the eaves to the ridge. ridge_axis is "X" (east-west) or "Y" (north-south).
    Example: add_gable_roof("Roof", (0, 0, 2), (3, 2.4), 1.3, palette["Roof"])
    """
    fx, fy = (float(v) for v in tuple(footprint)[:2])
    axis = str(ridge_axis).upper()
    if axis == "X":
        mesh = _mg.gable_roof(fx, fy, height, overhang)
    elif axis == "Y":
        mesh = _mg.rotate_z(_mg.gable_roof(fy, fx, height, overhang), math.pi / 2)
    else:
        raise ValueError(f'ridge_axis must be "X" or "Y", not {ridge_axis!r}')
    return _new_object(name, mesh, material, location, (0.0, 0.0, 0.0))


def add_arch(name: str, location: Vec3, width: float, height: float, depth: float, thickness: float, material, *,
             segments: int = 8, axis: str = "Y", rotation_z: float = 0.0):
    """Round-topped arch. location is the centre of its base, on the ground or on the deck below it.

    width and height are outer sizes. thickness is the width of the legs and of the curved band.
    depth runs along axis: "Y" means the opening faces north and south; "X" means east and west.
    Example: add_arch("Gate", (0, -2, 0), 2.4, 3.0, 0.8, 0.5, palette["Stone"])
    """
    if str(axis).upper() not in ("X", "Y"):
        raise ValueError(f'an arch stands upright, so axis must be "X" or "Y", not {axis!r}')
    outline = _mg.arch_outline(width, height, thickness, segments)
    mesh = _mg.extrude(outline, depth, axis)
    return _new_object(name, mesh, material, location, _rotation(None, rotation_z))


def extrude_outline(name: str, outline: Sequence[Sequence[float]], depth: float, material, *,
                    location: Vec3 = (0, 0, 0), axis: str = "Y",
                    rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Flat shape from a 2D outline, given depth along axis. The outline must not cross itself.

    The outline's (u, v) points are drawn in the plane across axis:
      axis="Y": (u, v) is (x, z), a front view. Use it for signs, gable ends and sails.
      axis="X": (u, v) is (y, z), a side view.
      axis="Z": (u, v) is (x, y), a plan view. Use it for floors and paths.
    The outline's (0, 0) lands on location; the depth is centred on it.
    Example: extrude_outline("Sign", [(-0.5, 0), (0.5, 0), (0.6, 0.4), (-0.6, 0.4)], 0.05, palette["Wood"], location=(0, 0, 1.2))
    """
    mesh = _mg.extrude(outline, depth, axis)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def revolve(name: str, profile: Sequence[Sequence[float]], material, *, location: Vec3 = (0, 0, 0),
            segments: int = 12, rotation: Vec3 | None = None, rotation_z: float = 0.0):
    """Round object from a side profile. profile is a list of (radius, z) points, turned about the vertical axis.

    z is measured from location. A radius of 0 closes the shape to a point.
    Use it for barrels, bottles, bells, columns and vases.
    Example: revolve("Barrel", [(0.3, 0), (0.38, 0.4), (0.3, 0.8)], palette["Wood"], location=(1, 0, 0))
    """
    mesh = _mg.revolve(profile, segments)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_rock(name: str, location: Vec3, size, material, *, seed: int = 0, roughness: float = 0.25,
             detail: int = 1, rotation_z: float = 0.0):
    """Lumpy rock, bush or canopy that fits roughly inside size: one number or (x, y, z) in metres.

    The same seed always gives the same shape; change seed for variety.
    roughness is 0 (smooth) to 0.6 (very lumpy). detail is 0 (20 faces), 1 (80) or 2 (320).
    Use place_on(rock, gap=-0.1) to sink it a little into the ground.
    Example: add_rock("Boulder", (1.5, 0, 0.4), (1.2, 1.0, 0.8), palette["Stone"], seed=3)
    """
    sz = (size, size, size) if isinstance(size, (int, float)) else _vec3("size", size)
    mesh = _mg.rock(sz, seed, roughness, detail)
    return _new_object(name, mesh, material, location, _rotation(None, rotation_z))


def mesh_from_polygons(name: str, verts: Sequence[Vec3], faces: Sequence[Sequence[int]], material):
    """Any shape from a vertex list and a face list. Prefer a named shape above when one fits.

    verts are (x, y, z) world positions. Each face lists vertex indices counter-clockwise
    when seen from outside.
    """
    # Same behaviour as the current function: vertices in world space, origin at (0, 0, 0).
    vs = [_vec3(f"verts[{i}]", v) for i, v in enumerate(verts)]
    fs = []
    for i, f in enumerate(faces):
        f = tuple(int(k) for k in f)
        if len(f) < 3 or any(k < 0 or k >= len(vs) for k in f):
            raise ValueError(f"faces[{i}] = {f} must have 3 or more indices between 0 and {len(vs) - 1}")
        fs.append(f)
    return _new_object(name, (vs, fs), material, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


# --------------------------------------------------------------------------- #
# Copies and layout
# --------------------------------------------------------------------------- #

class Bounds(NamedTuple):
    """World-space bounding box. Use .top to stack parts and .size to check proportions."""
    min: tuple[float, float, float]
    max: tuple[float, float, float]

    @property
    def size(self):
        return tuple(b - a for a, b in zip(self.min, self.max))

    @property
    def centre(self):
        return tuple((a + b) / 2 for a, b in zip(self.min, self.max))

    @property
    def top(self) -> float:
        return self.max[2]

    @property
    def bottom(self) -> float:
        return self.min[2]


def bounds(parts) -> Bounds:
    """Bounding box of an object or a list of objects, in world space.

    Example: roof_z = bounds(walls).top
    """
    objs = _flatten(parts)
    if not objs:
        raise ValueError("bounds() needs at least one object")
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    for obj in objs:
        m = obj.matrix_basis
        for v in obj.data.vertices:
            w = m @ v.co
            for i in range(3):
                lo[i] = min(lo[i], w[i])
                hi[i] = max(hi[i], w[i])
    return Bounds(tuple(lo), tuple(hi))


def place_on(parts, target=None, *, gap: float = 0.0):
    """Move parts up or down so their lowest point rests on top of target, or on the ground if target is None.

    gap leaves space (positive) or sinks the parts in (negative). Only z changes.
    Example: place_on(chimney, roof, gap=-0.3)
    """
    objs = _flatten(parts)
    surface = 0.0 if target is None else bounds(target).top
    dz = surface + float(gap) - bounds(objs).bottom
    for obj in objs:
        obj.location.z += dz
    return parts


def duplicate(obj, location: Vec3, rotation_z: float = 0.0, *, rotation: Vec3 | None = None):
    """Linked copy of one object at location, turned rotation_z degrees. Copies share their mesh.

    Example: duplicate(post, (1.2, -2, 0.3), 90)
    """
    objs = _flatten(obj)
    if len(objs) != 1:
        raise ValueError(f"duplicate() copies one object, but got {len(objs)}. Use copy_parts() for a list.")
    new = _linked_copy(objs[0])
    new.location = _vec3("location", location)
    new.rotation_euler = _rotation(rotation, rotation_z)
    return new


def array(parts, count: int, offset: Vec3) -> list:
    """Row of count copies, each offset (dx, dy, dz) from the one before. Returns all of them, originals first.

    Example: planks = array(plank, 6, (0.25, 0, 0))
    """
    n = int(count)
    if n < 1:
        raise ValueError(f"count must be 1 or more, not {count}")
    objs = _flatten(parts)
    step = _vec3("offset", offset)
    out = list(objs)
    for k in range(1, n):
        for obj in objs:
            new = _linked_copy(obj)
            new.location = tuple(obj.location[i] + step[i] * k for i in range(3))
            out.append(new)
    return out


def _rotation_matrix(axis: str, angle: float):
    mu = _mathutils()
    a = str(axis).upper()
    if a not in ("X", "Y", "Z"):
        raise ValueError(f'axis must be "X", "Y" or "Z", not {axis!r}')
    return mu.Matrix.Rotation(angle, 4, a)


def radial_array(parts, count: int, *, centre: Vec3 = (0, 0, 0), axis: str = "Z") -> list:
    """count copies spaced evenly around a full turn about axis through centre. Returns all, originals first.

    Example: sails = radial_array(sail, 4, centre=(0, -1.2, 5), axis="Y")
    """
    mu = _mathutils()
    n = int(count)
    if n < 1:
        raise ValueError(f"count must be 1 or more, not {count}")
    objs = _flatten(parts)
    c = mu.Vector(_vec3("centre", centre))
    to_c, from_c = mu.Matrix.Translation(c), mu.Matrix.Translation(-c)
    out = list(objs)
    for k in range(1, n):
        m = to_c @ _rotation_matrix(axis, 2 * math.pi * k / n) @ from_c
        for obj in objs:
            new = _linked_copy(obj)
            new.matrix_basis = m @ obj.matrix_basis
            out.append(new)
    return out


def group(*parts) -> list:
    """Collect objects and lists into one flat list, so you can move or copy them together.

    Example: cart = group(body, wheels, shafts)
    """
    return _flatten(list(parts))


def transform(parts, *, offset: Vec3 = (0, 0, 0), rotation: Vec3 = (0, 0, 0), pivot: Vec3 | None = None):
    """Rotate parts about pivot (rotation in degrees), then move them by offset. pivot defaults to the centre of their base.

    Example: transform(cart, offset=(2, 0, 0), rotation=(0, 0, 30))
    """
    mu = _mathutils()
    objs = _flatten(parts)
    if pivot is None:
        b = bounds(objs)
        pivot = (b.centre[0], b.centre[1], b.bottom)
    p = mu.Vector(_vec3("pivot", pivot))
    rx, ry, rz = (math.radians(angle) for angle in _vec3("rotation", rotation))
    rot = mu.Euler((rx, ry, rz), "XYZ").to_matrix().to_4x4()
    m = mu.Matrix.Translation(mu.Vector(_vec3("offset", offset))) @ mu.Matrix.Translation(p) @ rot @ mu.Matrix.Translation(-p)
    for obj in objs:
        obj.matrix_basis = m @ obj.matrix_basis
    return parts


def copy_parts(parts, *, offset: Vec3 = (0, 0, 0), rotation: Vec3 = (0, 0, 0), pivot: Vec3 | None = None) -> list:
    """Linked copies of parts, rotated about pivot (degrees) and moved by offset. Returns the new objects.

    Example: second_cart = copy_parts(cart, offset=(0, 3, 0), rotation=(0, 0, 180))
    """
    objs = _flatten(parts)
    if pivot is None and objs:
        b = bounds(objs)
        pivot = (b.centre[0], b.centre[1], b.bottom)
    new = [_linked_copy(o) for o in objs]
    for src, dst in zip(objs, new):
        dst.matrix_basis = src.matrix_basis.copy()
    transform(new, offset=offset, rotation=rotation, pivot=pivot)
    return new


def mirror(parts, *, axis: str = "X", centre: float = 0.0) -> list:
    """Mirrored copies of parts across the plane axis = centre. Returns the new objects.

    Example: right_wing = mirror(left_wing, axis="X", centre=0)
    """
    import bmesh  # Blender only
    bpy, mu = _bpy(), _mathutils()
    a = str(axis).upper()
    if a not in ("X", "Y", "Z"):
        raise ValueError(f'axis must be "X", "Y" or "Z", not {axis!r}')
    i = "XYZ".index(a)
    diag = [1.0, 1.0, 1.0, 1.0]
    diag[i] = -1.0
    s = mu.Matrix.Diagonal(diag)
    c = mu.Vector([float(centre) if k == i else 0.0 for k in range(3)])
    world_flip = mu.Matrix.Translation(c) @ s @ mu.Matrix.Translation(-c)
    out = []
    for obj in _flatten(parts):
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        for v in bm.verts:
            v.co[i] = -v.co[i]
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        me = bpy.data.meshes.new(obj.data.name + ".mirror")
        bm.to_mesh(me)
        bm.free()
        for mat in obj.data.materials:
            me.materials.append(mat)
        new = bpy.data.objects.new(obj.name + ".mirror", me)
        _collection().objects.link(new)
        new.matrix_basis = world_flip @ obj.matrix_basis @ s
        out.append(new)
    return out
