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
    "add_hip_roof", "add_cross_gable_roof", "add_gable_end", "add_crow_gable", "add_arched_panel",
    "add_curved_panel",
    # building parts
    "add_window", "add_window_grid", "add_canted_bay", "add_corbelled_turret",
    # copies and layout
    "duplicate", "array", "radial_array", "mirror", "copy_parts", "group", "transform",
    "bounds", "place_on", "surface_height", "point_on_circle", "clamp_to_plot", "set_outline",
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


def _upright(axis: str) -> str:
    a = str(axis).upper()
    if a not in ("X", "Y"):
        raise ValueError(f'this shape stands upright, so axis must be "X" or "Y", not {axis!r}')
    return a


def _world_triangles(objs) -> list:
    """Every face of objs as world-space triangles (fans), for surface_height."""
    tris = []
    for obj in objs:
        m = obj.matrix_basis
        world = [tuple(m @ v.co) for v in obj.data.vertices]
        for poly in obj.data.polygons:
            idx = list(poly.vertices)
            for k in range(1, len(idx) - 1):
                tris.append((world[idx[0]], world[idx[k]], world[idx[k + 1]]))
    return tris


# Which way a part on a wall faces: (outward x, outward y, rotation_z of a part built facing -Y).
_FACINGS = {"-Y": (0.0, -1.0, 0.0), "+X": (1.0, 0.0, 90.0), "+Y": (0.0, 1.0, 180.0), "-X": (-1.0, 0.0, 270.0)}


def _facing(facing: str):
    f = str(facing).upper()
    if f in ("X", "Y"):
        f = "+" + f
    if f not in _FACINGS:
        raise ValueError(f'facing must be "-Y" (south), "+Y" (north), "+X" (east) or "-X" (west), not {facing!r}')
    return _FACINGS[f]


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
                    rotation: Vec3 | None = None, rotation_z: float = 0.0, taper: float = 1.0):
    """Flat shape from a 2D outline, given depth along axis. The outline must not cross itself.

    The outline's (u, v) points are drawn in the plane across axis:
      axis="Y": (u, v) is (x, z), a front view. Use it for signs, gable ends and sails.
      axis="X": (u, v) is (y, z), a side view.
      axis="Z": (u, v) is (x, y), a plan view. Use it for floors and paths.
    The outline's (0, 0) lands on location; the depth is centred on it.
    taper shrinks the outline towards its (0, 0) at the +axis end (axis="Z": the top): 1 is a
    straight prism, 0.5 half size, 0 a point. With axis="Z" and taper=0, a plan outline becomes a
    pyramid roof of any shape; put (0, 0) where the apex should be.
    Example: extrude_outline("Sign", [(-0.5, 0), (0.5, 0), (0.6, 0.4), (-0.6, 0.4)], 0.05, palette["Wood"], location=(0, 0, 1.2))
    """
    mesh = _mg.extrude(outline, depth, axis, taper)
    return _new_object(name, mesh, material, location, _rotation(rotation, rotation_z))


def add_hip_roof(name: str, location: Vec3, footprint: Vec3 | Sequence[float], height: float, material, *,
                 overhang: float = 0.2, ridge_axis: str = "X"):
    """Hipped roof, sloping on all four sides. A square footprint gives a pyramid. location is the centre of the eaves.

    Same arguments as add_gable_roof: footprint is the (x, y) size of the walls, height is from the
    eaves to the ridge. The ridge runs along ridge_axis and is (long side - short side) long, so all
    four sides have the same pitch. Use it for bay-window caps, pavilions, kiosks and tower tops.
    Example: add_hip_roof("BayCap", (0, -4.6, 3.2), (2.2, 1.0), 0.6, palette["Slate"])
    """
    fx, fy = (float(v) for v in tuple(footprint)[:2])
    axis = str(ridge_axis).upper()
    if axis == "X":
        mesh = _mg.hip_roof(fx, fy, height, overhang)
    elif axis == "Y":
        mesh = _mg.rotate_z(_mg.hip_roof(fy, fx, height, overhang), math.pi / 2)
    else:
        raise ValueError(f'ridge_axis must be "X" or "Y", not {ridge_axis!r}')
    return _new_object(name, mesh, material, location, (0.0, 0.0, 0.0))


def add_cross_gable_roof(name: str, main_roof, location: Vec3, footprint: Vec3 | Sequence[float], height: float,
                         material, *, overhang: float = 0.2, ridge_axis: str = "Y"):
    """Gable roof for a wing or gabled bay that runs into main_roof: it is lengthened until its ridge meets that roof.

    Arguments as add_gable_roof, plus main_roof, the roof it joins. Give the wing's own footprint;
    the end nearer main_roof's centre is carried on until the wing's ridge meets main_roof's slope,
    so the two roofs join with no gap. Give the wing's ridge a lower height than the main ridge.
    Example: add_cross_gable_roof("PorchRoof", roof, (0, -4.5, 3.0), (2.4, 2.0), 1.2, palette["Slate"])
    """
    fx, fy = (float(v) for v in tuple(footprint)[:2])
    axis = str(ridge_axis).upper()
    if axis not in ("X", "Y"):
        raise ValueError(f'ridge_axis must be "X" or "Y", not {ridge_axis!r}')
    loc = list(_vec3("location", location))
    i = 0 if axis == "X" else 1
    along, across = (fx, fy) if axis == "X" else (fy, fx)
    o = float(overhang)
    ridge_z = loc[2] + float(height)
    target = bounds(main_roof)
    sign = 1.0 if target.centre[i] >= loc[i] else -1.0
    outer = loc[i] - sign * (along / 2 + o)
    inner = loc[i] + sign * (along / 2 + o)
    tris = _world_triangles(_flatten(main_roof))
    stop = target.centre[i]
    p, step = inner, 0.05
    while (p - stop) * sign < 0:
        point = [loc[0], loc[1]]
        point[i] = p
        z = _mg.surface_z(tris, point[0], point[1])
        if z is not None and z >= ridge_z:
            break
        p += sign * step
    inner = p + sign * step               # a little overlap, so no sliver of sky shows at the join
    total = abs(inner - outer)
    loc[i] = (inner + outer) / 2
    length = max(total - 2 * o, 0.01)
    if axis == "X":
        mesh = _mg.gable_roof(length, across, height, o)
    else:
        mesh = _mg.rotate_z(_mg.gable_roof(length, across, height, o), math.pi / 2)
    return _new_object(name, mesh, material, loc, (0.0, 0.0, 0.0))


def add_gable_end(name: str, location: Vec3, width: float, height: float, material, *,
                  depth: float = 0.3, axis: str = "X", wall_height: float = 0.0):
    """Triangular wall that fills the end of a gable roof. location is the centre of its base, at the eaves.

    width and height match the roof's span and height. axis is the roof's ridge_axis: the gable
    stands across it, with its depth along it. Centre it on the end wall's face, as for
    add_crow_gable, so its face doesn't lie on the roof's end face. wall_height > 0 carries the
    wall down below location by that much, so one piece makes the whole end wall.
    Example: add_gable_end("EastGable", (2.9, 0, 3.0), 4.0, 1.6, palette["Walls"], axis="X")
    """
    outline = _mg.gable_end_outline(width, height, wall_height)
    return _new_object(name, _mg.extrude(outline, depth, _upright(axis)), material, location, (0.0, 0.0, 0.0))


def add_crow_gable(name: str, location: Vec3, width: float, height: float, material, *,
                   steps: int | None = None, depth: float = 0.5, rise: float = 0.3, axis: str = "X",
                   wall_height: float = 0.0):
    """Crow-stepped (corbie-stepped) gable wall with stair-like edges above a pitched roof. location is the centre of its base, at the eaves.

    width and height match the roof it closes (the roof's span across its ridge, and its height);
    give that roof overhang=0. Centre the gable on the end wall's face (x = +-length / 2 for a roof
    along X), so the roof's end is buried inside it: a gable face lying exactly on the roof's end
    face renders as a black patch. axis is the roof's ridge_axis. steps is the number of steps up
    each side (about 0.6 m treads by default); each step stands rise metres above the roof line,
    and a flat block one tread wide crowns the apex. wall_height > 0 carries the wall down below
    location, so one piece makes the whole end wall.
    Example: add_crow_gable("WestGable", (-5.0, 0, 6.0), 8.0, 4.0, palette["Stone"], steps=5)
    """
    outline = _mg.crow_gable_outline(width, height, steps, rise, wall_height)
    return _new_object(name, _mg.extrude(outline, depth, _upright(axis)), material, location, (0.0, 0.0, 0.0))


def add_arched_panel(name: str, location: Vec3, width: float, height: float, depth: float, material, *,
                     segments: int = 8, axis: str = "Y", rotation_z: float = 0.0):
    """Solid round-topped slab: an arched door, a blind arch or a window head. location is the centre of its base.

    Unlike add_arch, which is a hollow band, this is filled. height includes the half circle, so
    it must be at least width / 2. axis is the depth direction, as for add_arch.
    Example: add_arched_panel("Door", (0, -3.05, 0), 1.2, 2.4, 0.12, palette["Door"])
    """
    outline = _mg.arched_panel_outline(width, height, segments)
    return _new_object(name, _mg.extrude(outline, depth, _upright(axis)), material, location,
                       _rotation(None, rotation_z))


def add_curved_panel(name: str, centre: Vec3, radius: float, angle: float, width: float, height: float,
                     material, *, thickness: float = 0.1, segments: int | None = None):
    """Panel curved to sit on the outside of a round wall: a window, door or band on a turret or tower.

    centre is the round wall's axis at the panel's mid height, (x, y, z). The panel's inner face
    lies on radius (the wall's outer radius) and it stands thickness proud of it. angle is the
    compass direction of its middle, in degrees counter-clockwise from east: 0 east, 90 north,
    180 west, 270 south. width is measured along the curve.
    Example: add_curved_panel("TurretWindow", (4, -3, 8), 1.5, 270, 0.6, 1.0, palette["Glass"])
    """
    r = float(radius)
    if r <= 0:
        raise ValueError(f"radius must be greater than 0, not {radius}")
    span = float(width) / r                     # radians
    if not 0 < span < 2 * math.pi:
        raise ValueError(f"width {width} is not between 0 and the wall's circumference ({2 * math.pi * r:.2f} m)")
    n = segments if segments is not None else max(1, int(math.ceil(math.degrees(span) / 20)))
    mid = math.radians(float(angle))
    mesh = _mg.arc_panel(r, r + float(thickness), mid - span / 2, mid + span / 2, height, n)
    return _new_object(name, mesh, material, centre, (0.0, 0.0, 0.0))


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


def surface_height(parts, x: float, y: float):
    """Height of the top surface of parts straight above or below the point (x, y), or None if nothing is there.

    Use it to sit a chimney, dormer, finial or ridge beam on a sloping roof: it reads the slope, so
    you don't work out the pitch. For a roof's ridge, bounds(roof).top is simpler.
    Example: chimney_z = surface_height(roof, 2.0, 1.1)
    """
    return _mg.surface_z(_world_triangles(_flatten(parts)), float(x), float(y))


def point_on_circle(centre: Vec3, radius: float, angle: float) -> tuple[float, float, float]:
    """The point radius metres from centre at compass angle degrees: 0 east (+X), 90 north, 180 west, 270 south.

    There is no math module in an asset file; use this for anything placed round a circle, such as
    turret windows, columns or battlements. z is centre's z. The part's rotation_z to face outwards
    is angle + 90 for a part built facing -Y (south), such as add_window.
    Example: x, y, z = point_on_circle((4, -3, 8), 1.6, 300)
    """
    cx, cy, cz = _vec3("centre", centre)
    a = math.radians(float(angle))
    r = float(radius)
    return cx + r * math.cos(a), cy + r * math.sin(a), cz


def clamp_to_plot(parts, size_x: float, size_y: float):
    """Move parts sideways (x and y only) just far enough that they fit inside a plot centred on the origin.

    size_x and size_y are the plot's full sizes. Parts already inside don't move. If the parts are
    bigger than the plot, it raises an error naming the overflow, since moving can't fix that.
    Example: clamp_to_plot(group(house, bay, porch), 24, 24)
    """
    objs = _flatten(parts)
    b = bounds(objs)
    shift = []
    for i, size in enumerate((float(size_x), float(size_y))):
        half = size / 2
        extent = b.max[i] - b.min[i]
        if extent > size + 1e-6:
            raise ValueError(f"the parts are {extent:.2f} m along {'XY'[i]} but the plot is {size:g} m: make them "
                             f"{extent - size:.2f} m smaller")
        if b.min[i] < -half:
            shift.append(-half - b.min[i])
        elif b.max[i] > half:
            shift.append(half - b.max[i])
        else:
            shift.append(0.0)
    for obj in objs:
        obj.location.x += shift[0]
        obj.location.y += shift[1]
    return parts


def set_outline(parts, scale: float):
    """Change the thickness of the black outline drawn round parts: 0 hides it, 0.5 halves it, 2 doubles it.

    Use a thinner outline for fine parts that would otherwise render as solid black lines, such as
    glazing bars, railings or finials, and 0 for glass you want to read as a flat
    colour. It applies to every view. scale is between 0 and 3.
    Example: set_outline(window_bars, 0.4)
    """
    s = float(scale)
    if not 0 <= s <= 3:
        raise ValueError(f"outline scale must be between 0 and 3, not {scale}")
    for obj in _flatten(parts):
        obj["outline_scale"] = s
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


# --------------------------------------------------------------------------- #
# Building parts. Each returns a list of the objects it made.
# --------------------------------------------------------------------------- #

def add_window(name: str, location: Vec3, width: float, height: float, material, *,
               frame_material=None, frame: float = 0.1, depth: float = 0.12, facing: str = "-Y") -> list:
    """Window for a flat wall: a glass pane, and a frame round it if frame_material is given. Returns a list.

    location is the centre of the window on the wall's surface; give the wall face's own x or y.
    width and height are the glass size; the frame adds frame metres on every side. facing is the
    way the wall faces: "-Y" (south, the front), "+Y" (north), "+X" (east) or "-X" (west). The
    pane stands 0.04 m proud of the wall and the frame depth metres, so neither is hidden in it.
    Example: add_window("Win", (1.5, -3.0, 2.2), 0.8, 1.2, palette["Glass"], frame_material=palette["Trim"])
    """
    ox, oy, rz = _facing(facing)
    ax, ay = -oy, ox                       # along the wall
    cx, cy, cz = _vec3("location", location)
    w, h, f, d = float(width), float(height), float(frame), float(depth)

    def at(u, out, z):
        return (cx + ax * u + ox * out, cy + ay * u + oy * out, cz + z)

    parts = [add_box(name, at(0, 0.01, 0), (w, 0.06, h), material, rz)]
    if frame_material is not None:
        fd = d + 0.02
        parts += [
            add_box(name + "FrameTop", at(0, d / 2 - 0.01, h / 2 + f / 2), (w + 2 * f, fd, f), frame_material, rz),
            add_box(name + "FrameBottom", at(0, d / 2 - 0.01, -h / 2 - f / 2), (w + 2 * f, fd, f), frame_material, rz),
            add_box(name + "FrameLeft", at(-w / 2 - f / 2, d / 2 - 0.01, 0), (f, fd, h), frame_material, rz),
            add_box(name + "FrameRight", at(w / 2 + f / 2, d / 2 - 0.01, 0), (f, fd, h), frame_material, rz),
        ]
    return parts


def add_window_grid(name: str, wall, rows: int, cols: int, width: float, height: float, material, *,
                    facing: str = "-Y", frame_material=None, frame: float = 0.1, depth: float = 0.12,
                    z_range: Sequence[float] | None = None, across: Sequence[float] | None = None) -> list:
    """rows x cols evenly spaced windows on one face of wall (an object or list). Returns every part.

    facing picks the face: "-Y" (south), "+Y" (north), "+X" (east) or "-X" (west). Windows are
    spread evenly across the face, or across across=(low, high) (x for a north or south face, y for
    east or west), and up its height, or up z_range=(low, high), e.g. to skip a shopfront.
    width, height, frame and depth are as for add_window.
    Example: add_window_grid("Upper", walls, 2, 4, 0.8, 1.3, palette["Glass"], z_range=(3.2, 8.5))
    """
    r, c = int(rows), int(cols)
    if r < 1 or c < 1:
        raise ValueError(f"rows and cols must be 1 or more, not {rows} and {cols}")
    ox, oy, _rz = _facing(facing)
    b = bounds(wall)
    i = 0 if ox == 0 else 1                 # the horizontal axis that runs along the face
    lo, hi = (b.min[i], b.max[i]) if across is None else (float(across[0]), float(across[1]))
    zlo, zhi = (b.bottom, b.top) if z_range is None else (float(z_range[0]), float(z_range[1]))
    pitch, rise = (hi - lo) / c, (zhi - zlo) / r
    outer = 2 * float(frame) if frame_material is not None else 0.0
    if pitch < float(width) + outer or rise < float(height) + outer:
        raise ValueError(f"{r} x {c} windows of {width} x {height} m do not fit in a {hi - lo:.2f} x {zhi - zlo:.2f} m "
                         "face: use fewer or smaller windows")
    face = b.min[1] if oy < 0 else b.max[1] if oy > 0 else b.min[0] if ox < 0 else b.max[0]
    first = [lo + pitch / 2, zlo + rise / 2]
    loc = [face, first[0]] if i == 1 else [first[0], face]
    one = add_window(name, (loc[0], loc[1], first[1]), width, height, material, frame_material=frame_material,
                     frame=frame, depth=depth, facing=facing)
    parts = list(one)
    for row in range(r):
        for col in range(c):
            if row == 0 and col == 0:
                continue
            offset = [0.0, 0.0, row * rise]
            offset[i] = col * pitch
            parts += copy_parts(one, offset=offset)
    return parts


def add_canted_bay(name: str, location: Vec3, width: float, depth: float, height: float, material, *,
                   front_width: float | None = None, glass_material=None, roof_material=None,
                   roof_height: float = 0.6, sill: float = 0.6, overhang: float = 0.15, facing: str = "-Y") -> list:
    """Canted (three-sided) bay window: a splayed body, glazing on all three faces and a sloping cap. Returns a list.

    location is the centre of the bay's back edge, on the wall's surface, at the bay's base.
    width is the back edge, along the wall; depth is how far it projects; front_width is the front
    face (default width - 2 * depth, sides at 45 degrees). glass_material adds a pane on each face
    from sill metres up to 0.3 m below the top. roof_material adds a hipped cap, roof_height tall,
    sloping back to the wall. facing is the way the bay projects: "-Y" (south) by default.
    Example: add_canted_bay("Bay", (-3, -4, 0), 3.0, 1.0, 3.2, palette["Stone"], glass_material=palette["Glass"], roof_material=palette["Slate"])
    """
    w, d, h = float(width), float(depth), float(height)
    fw = w - 2 * d if front_width is None else float(front_width)
    if fw < 0.2 or fw > w:
        raise ValueError(f"front_width {fw:.2f} must be between 0.2 and the width ({w:g}); "
                         "give front_width, or make the bay shallower")
    cx, cy, cz = _vec3("location", location)
    back = 0.1                                       # the body runs this far into the wall, so no seam shows
    plan = [(-fw / 2, -d), (fw / 2, -d), (w / 2, back), (-w / 2, back)]
    parts = [extrude_outline(name, plan, h, material, location=(cx, cy, cz + h / 2), axis="Z")]
    if roof_material is not None:
        o = float(overhang)
        cap = [(-fw / 2 - o, -d - o), (fw / 2 + o, -d - o), (w / 2 + o, back), (-w / 2 - o, back)]
        parts.append(extrude_outline(name + "Roof", cap, roof_height, roof_material,
                                     location=(cx, cy, cz + h + float(roof_height) / 2), axis="Z", taper=0.0))
    if glass_material is not None:
        gh = h - 0.3 - float(sill)
        if gh < 0.2:
            raise ValueError(f"the bay is {h:g} m tall, which leaves no room for glass above a {sill:g} m sill")
        gz = cz + float(sill) + gh / 2
        parts.append(add_box(name + "GlassFront", (cx, cy - d - 0.02, gz), (fw * 0.75, 0.06, gh), glass_material))
        sx, sy = (w - fw) / 2, d + back              # each side runs from the front corner to the back corner
        side = math.hypot(sx, sy)
        turn = math.degrees(math.atan2(sy, sx))
        for sgn, label in ((1, "Right"), (-1, "Left")):
            mx, my = sgn * (fw / 2 + sx / 2), -d + sy / 2
            nx, ny = sgn * sy / side, -sx / side    # outward normal of that side
            parts.append(add_box(name + "Glass" + label, (cx + mx + nx * 0.02, cy + my + ny * 0.02, gz),
                                 (side * 0.7, 0.06, gh), glass_material, sgn * turn))
    _ox, _oy, rz = _facing(facing)
    if rz:
        transform(parts, rotation=(0, 0, rz), pivot=(cx, cy, cz))
    return parts


def add_corbelled_turret(name: str, location: Vec3, radius: float, height: float, material, *,
                         roof_material=None, roof_height: float | None = None, corbel_height: float | None = None,
                         overhang: float = 0.15, segments: int = 8) -> list:
    """Round turret on a corbel, with a conical roof: the Scots Baronial and chateau corner turret. Returns a list.

    location is the centre of the turret's lowest point: the tip of the corbel, where it springs
    from the wall. The corbel widens from 0.45 x radius to radius over corbel_height (default
    radius; 0 for a tower that stands on the ground). The drum is height tall above it, and the
    cone roof (roof_material, default material) is roof_height tall (default 2.2 x radius) and
    overhangs the drum by overhang. Put windows on the drum with add_curved_panel.
    Example: add_corbelled_turret("Turret", (4.5, -4.5, 6.0), 1.2, 3.5, palette["Stone"], roof_material=palette["Slate"])
    """
    r, h = float(radius), float(height)
    ch = r if corbel_height is None else float(corbel_height)
    rh = 2.2 * r if roof_height is None else float(roof_height)
    cx, cy, cz = _vec3("location", location)
    parts = []
    if ch > 0:
        parts.append(add_frustum(name + "Corbel", (cx, cy, cz + ch / 2), 0.45 * r, r, ch, material, segments=segments))
    parts.append(add_cylinder(name + "Drum", (cx, cy, cz + ch + h / 2), r, h, material, segments=segments))
    parts.append(add_cone(name + "Roof", (cx, cy, cz + ch + h + rh / 2), r + float(overhang), rh,
                          roof_material if roof_material is not None else material, segments=segments))
    return parts
