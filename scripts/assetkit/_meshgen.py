"""Pure-Python mesh generators behind assetkit.

This module must not import bpy. The host runs its tests without Blender.

Every generator returns ``(verts, faces)``:

* ``verts`` is a list of ``(x, y, z)`` tuples relative to the object's origin.
* ``faces`` is a list of vertex-index tuples. Each face is wound
  counter-clockwise when seen from outside, so normals point outwards.

Every mesh is closed: each edge belongs to exactly two faces, used once in each
direction. ``tests/test_assetkit_meshgen.py`` checks this for every shape.
"""

from __future__ import annotations

import math
import random
from typing import Sequence

Vec3 = tuple[float, float, float]
Face = tuple[int, ...]
Mesh = tuple[list[Vec3], list[Face]]

AXES = ("X", "Y", "Z")
MAX_SEGMENTS = 64


# --------------------------------------------------------------------------- #
# Small vector helpers
# --------------------------------------------------------------------------- #

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _length(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _length(a)
    if n == 0:
        raise ValueError("zero-length direction")
    return (a[0] / n, a[1] / n, a[2] / n)


def face_normal(verts: Sequence[Vec3], face: Face) -> Vec3:
    """Newell normal of a planar (possibly concave) polygon. Not normalised."""
    n = [0.0, 0.0, 0.0]
    for i, idx in enumerate(face):
        a = verts[idx]
        b = verts[face[(i + 1) % len(face)]]
        n[0] += (a[1] - b[1]) * (a[2] + b[2])
        n[1] += (a[2] - b[2]) * (a[0] + b[0])
        n[2] += (a[0] - b[0]) * (a[1] + b[1])
    return (n[0], n[1], n[2])


def signed_volume(verts: Sequence[Vec3], faces: Sequence[Face]) -> float:
    """Volume by the divergence theorem. Positive when normals point outwards."""
    vol = 0.0
    for f in faces:
        a = verts[f[0]]
        for i in range(1, len(f) - 1):
            b, c = verts[f[i]], verts[f[i + 1]]
            vol += _dot(a, _cross(b, c))
    return vol / 6.0


def _flip_all(faces: list[Face]) -> list[Face]:
    return [tuple(reversed(f)) for f in faces]


def _outwards(verts: list[Vec3], faces: list[Face]) -> list[Face]:
    """Flip every face if the mesh is inside out. Winding must already be consistent."""
    return _flip_all(faces) if signed_volume(verts, faces) < 0 else faces


def _orient_convex(verts: list[Vec3], faces: list[Face]) -> list[Face]:
    """Make each face of a CONVEX mesh point away from the centroid."""
    c = _mul(tuple(map(sum, zip(*verts))), 1.0 / len(verts))
    out = []
    for f in faces:
        m = _mul(tuple(map(sum, zip(*(verts[i] for i in f)))), 1.0 / len(f))
        out.append(f if _dot(face_normal(verts, f), _sub(m, c)) >= 0 else tuple(reversed(f)))
    return out


# --------------------------------------------------------------------------- #
# Axis remapping. All maps are proper rotations (det +1), so winding survives.
# --------------------------------------------------------------------------- #

def _check_axis(axis: str) -> str:
    a = str(axis).upper()
    if a not in AXES:
        raise ValueError(f'axis must be "X", "Y" or "Z", not {axis!r}')
    return a


def along_axis(mesh: Mesh, axis: str) -> Mesh:
    """Turn a shape built along +Z so that it lies along ``axis``."""
    axis = _check_axis(axis)
    verts, faces = mesh
    if axis == "Z":
        return verts, faces
    if axis == "X":   # rotate +90 degrees about Y: Z -> X
        return [(z, y, -x) for x, y, z in verts], faces
    return [(x, z, -y) for x, y, z in verts], faces   # rotate -90 degrees about X: Z -> Y


def _check_segments(segments: int, minimum: int = 3, name: str = "segments") -> int:
    s = int(segments)
    if s < minimum or s > MAX_SEGMENTS:
        raise ValueError(f"{name} must be between {minimum} and {MAX_SEGMENTS}, not {segments}")
    return s


def _positive(name: str, value: float) -> float:
    v = float(value)
    if not v > 0:
        raise ValueError(f"{name} must be greater than 0, not {value}")
    return v


# --------------------------------------------------------------------------- #
# Boxes
# --------------------------------------------------------------------------- #

_BOX_FACES: list[Face] = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]


def box(dx: float, dy: float, dz: float, bevel: float = 0.0) -> Mesh:
    """Box centred on the origin. ``bevel`` > 0 chamfers every edge once (26 faces)."""
    hx, hy, hz = (_positive("dimensions", d) / 2 for d in (dx, dy, dz))
    b = float(bevel)
    if b < 0:
        raise ValueError(f"bevel must be 0 or more, not {bevel}")
    if b == 0:
        verts = [(sx * hx, sy * hy, sz * hz) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
        return verts, list(_BOX_FACES)
    if b >= 0.45 * 2 * min(hx, hy, hz):
        raise ValueError(f"bevel {b} is too large for a box whose smallest side is {2 * min(hx, hy, hz):g} m; "
                         f"use less than {0.45 * 2 * min(hx, hy, hz):.3f}")
    h = (hx, hy, hz)
    corners = [(sx, sy, sz) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
    verts: list[Vec3] = []
    for s in corners:                      # three vertices per corner, one on each face plane
        for a in range(3):
            verts.append(tuple(s[i] * (h[i] if i == a else h[i] - b) for i in range(3)))

    def vid(corner: Vec3, a: int) -> int:
        return corners.index(corner) * 3 + a

    faces: list[Face] = []
    for a in range(3):                     # six main faces
        for sa in (-1, 1):
            ring = [vid(c, a) for c in corners if c[a] == sa]
            u, w = [i for i in range(3) if i != a]
            ring.sort(key=lambda i: math.atan2(verts[i][w], verts[i][u]))
            faces.append(tuple(ring))
    for p in range(3):                     # twelve edge bevels
        for q in range(p + 1, 3):
            r = 3 - p - q
            for sp in (-1, 1):
                for sq in (-1, 1):
                    lo = tuple(sp if i == p else sq if i == q else -1 for i in range(3))
                    hi = tuple(sp if i == p else sq if i == q else 1 for i in range(3))
                    faces.append((vid(lo, p), vid(hi, p), vid(hi, q), vid(lo, q)))
    for c in corners:                      # eight corner triangles
        faces.append((vid(c, 0), vid(c, 1), vid(c, 2)))
    return verts, _orient_convex(verts, faces)


# --------------------------------------------------------------------------- #
# Round shapes
# --------------------------------------------------------------------------- #

def _ring_points(radius: float, z: float, n: int) -> list[Vec3]:
    off = math.pi / n                      # a flat side faces each axis when n is a multiple of 4
    return [(radius * math.cos(off + 2 * math.pi * i / n), radius * math.sin(off + 2 * math.pi * i / n), z)
            for i in range(n)]


def frustum(radius_bottom: float, radius_top: float, depth: float, segments: int = 8) -> Mesh:
    """Tapered cylinder along Z, centred on the origin. A radius of 0 makes a point (cone)."""
    n = _check_segments(segments)
    d = _positive("depth", depth)
    rb, rt = float(radius_bottom), float(radius_top)
    if rb < 0 or rt < 0 or (rb == 0 and rt == 0):
        raise ValueError("radii must be 0 or more, and at least one must be greater than 0")
    verts: list[Vec3] = []
    faces: list[Face] = []

    def ring_or_pole(r, z):
        start = len(verts)
        if r == 0:
            verts.append((0.0, 0.0, z))
            return [start] * n, True
        verts.extend(_ring_points(r, z, n))
        return list(range(start, start + n)), False

    bot, bot_pole = ring_or_pole(rb, -d / 2)
    top, top_pole = ring_or_pole(rt, d / 2)
    for i in range(n):
        j = (i + 1) % n
        if bot_pole:
            faces.append((bot[0], top[j], top[i]))
        elif top_pole:
            faces.append((bot[i], bot[j], top[0]))
        else:
            faces.append((bot[i], bot[j], top[j], top[i]))
    if not bot_pole:
        faces.append(tuple(reversed(bot)))
    if not top_pole:
        faces.append(tuple(top))
    return verts, faces


def cylinder(radius: float, depth: float, segments: int = 8) -> Mesh:
    r = _positive("radius", radius)
    return frustum(r, r, depth, segments)


def cone(radius: float, depth: float, segments: int = 8) -> Mesh:
    return frustum(_positive("radius", radius), 0.0, depth, segments)


def sphere(radius: float, segments: int = 8, rings: int = 5) -> Mesh:
    """Low-poly UV sphere centred on the origin: segments x rings faces."""
    r = _positive("radius", radius)
    n = _check_segments(segments)
    k = _check_segments(rings, minimum=2, name="rings")
    verts: list[Vec3] = [(0.0, 0.0, r)]
    for j in range(1, k):
        phi = math.pi * j / k
        verts.extend(_ring_points(r * math.sin(phi), r * math.cos(phi), n))
    verts.append((0.0, 0.0, -r))
    south = len(verts) - 1

    def ring(j):           # j = 1 .. k-1
        s = 1 + (j - 1) * n
        return list(range(s, s + n))

    faces: list[Face] = []
    first, last = ring(1), ring(k - 1)
    for i in range(n):
        faces.append((0, first[i], first[(i + 1) % n]))
    for j in range(1, k - 1):
        up, lo = ring(j), ring(j + 1)
        for i in range(n):
            faces.append((up[i], lo[i], lo[(i + 1) % n], up[(i + 1) % n]))
    for i in range(n):
        faces.append((south, last[(i + 1) % n], last[i]))
    return verts, _outwards(verts, faces)


def ring(radius_outer: float, radius_inner: float, depth: float, segments: int = 12) -> Mesh:
    """Hollow cylinder (a tube) along Z, centred on the origin."""
    ro = _positive("radius_outer", radius_outer)
    ri = _positive("radius_inner", radius_inner)
    if ri >= ro:
        raise ValueError(f"radius_inner ({ri:g}) must be smaller than radius_outer ({ro:g})")
    n = _check_segments(segments)
    d = _positive("depth", depth)
    verts = (_ring_points(ro, -d / 2, n) + _ring_points(ro, d / 2, n)
             + _ring_points(ri, -d / 2, n) + _ring_points(ri, d / 2, n))
    ob, ot, ib, it = (list(range(s, s + n)) for s in (0, n, 2 * n, 3 * n))
    faces: list[Face] = []
    for i in range(n):
        j = (i + 1) % n
        faces.append((ob[i], ob[j], ot[j], ot[i]))      # outer wall
        faces.append((ib[j], ib[i], it[i], it[j]))      # inner wall, facing the axis
        faces.append((ot[i], ot[j], it[j], it[i]))      # top
        faces.append((ob[j], ob[i], ib[i], ib[j]))      # bottom
    return verts, _outwards(verts, faces)


# --------------------------------------------------------------------------- #
# Roofs, beams, outlines, arches, lathe shapes, rocks
# --------------------------------------------------------------------------- #

def gable_roof(length: float, width: float, height: float, overhang: float = 0.2) -> Mesh:
    """Pitched roof with its ridge along X. Origin at the centre of the eaves rectangle (z = 0)."""
    L, W, H = _positive("length", length), _positive("width", width), _positive("height", height)
    o = float(overhang)
    if o < 0:
        raise ValueError(f"overhang must be 0 or more, not {overhang}")
    hx, hy = L / 2 + o, W / 2 + o
    verts = [(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0), (-hx, 0.0, H), (hx, 0.0, H)]
    faces = [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (0, 4, 3), (1, 2, 5)]
    return verts, _orient_convex(verts, faces)


def rotate_z(mesh: Mesh, angle: float) -> Mesh:
    c, s = math.cos(angle), math.sin(angle)
    verts, faces = mesh
    return [(x * c - y * s, x * s + y * c, z) for x, y, z in verts], faces


def beam(start: Vec3, end: Vec3, width: float, height: float, roll: float = 0.0) -> tuple[Mesh, Vec3]:
    """Box running from ``start`` to ``end``. Returns (mesh relative to the midpoint, midpoint)."""
    w, h = _positive("thickness", width), _positive("thickness", height)
    s, e = tuple(map(float, start)), tuple(map(float, end))
    d = _sub(e, s)
    if _length(d) < 1e-6:
        raise ValueError("start and end are the same point; a beam needs a length")
    f = _unit(d)
    up = (0.0, 0.0, 1.0) if abs(f[2]) < 0.99 else (0.0, 1.0, 0.0)
    side = _unit(_cross(f, up))
    top = _cross(side, f)
    if roll:
        c, sn = math.cos(roll), math.sin(roll)
        side, top = _add(_mul(side, c), _mul(top, sn)), _add(_mul(top, c), _mul(side, -sn))
    mid = _mul(_add(s, e), 0.5)
    half = _length(d) / 2
    verts = []
    for sz in (-1, 1):
        for sy in (-1, 1):
            for sx in (-1, 1):   # x: along the beam, y: side, z: top
                verts.append(_add(_add(_mul(f, sx * half), _mul(side, sy * w / 2)), _mul(top, sz * h / 2)))
    return (verts, _orient_convex(verts, list(_BOX_FACES))), mid


def _segments_cross(p1, p2, p3, p4) -> bool:
    def orient(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(p1, p2, p3), orient(p1, p2, p4), orient(p3, p4, p1), orient(p3, p4, p2)
    return o1 != o2 and o3 != o4 and 0 not in (o1, o2, o3, o4)


def check_outline(outline: Sequence[Sequence[float]]) -> list[tuple[float, float]]:
    pts = [(float(p[0]), float(p[1])) for p in outline]
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts = pts[:-1]                       # tolerate a closing point
    if len(pts) < 3:
        raise ValueError(f"outline needs at least 3 points, got {len(pts)}")
    for i in range(len(pts)):
        if pts[i] == pts[(i + 1) % len(pts)]:
            raise ValueError(f"outline points {i} and {(i + 1) % len(pts)} are the same")
    n = len(pts)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segments_cross(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                raise ValueError(f"outline crosses itself: the edge from point {i} meets the edge from point {j}")
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2
    if abs(area) < 1e-9:
        raise ValueError("outline has no area")
    return pts if area > 0 else pts[::-1]


def extrude(outline: Sequence[Sequence[float]], depth: float, axis: str = "Y", taper: float = 1.0) -> Mesh:
    """Extrude a 2D outline, centred on the origin along ``axis``.

    The outline's (u, v) coordinates map to the plane across ``axis``:
    Y -> (x, z), a front view; X -> (y, z), a side view; Z -> (x, y), a plan view.
    ``taper`` scales the outline about its (0, 0) at the +axis end: 1 is a straight prism, 0 a point.
    """
    axis = _check_axis(axis)
    pts = check_outline(outline)
    d = _positive("depth", depth)
    k = float(taper)
    if not 0 <= k <= 1:
        raise ValueError(f"taper must be between 0 (a point) and 1 (no taper), not {taper}")
    n = len(pts)
    if k == 1:
        verts = [(u, v, -d / 2) for u, v in pts] + [(u, v, d / 2) for u, v in pts]
        faces: list[Face] = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
        for i in range(n):
            j = (i + 1) % n
            faces.append((i, j, n + j, n + i))
    else:
        # The +axis end is w = +d/2 for X and Z, but w = -d/2 for Y, whose map sends w to -y.
        far = -d / 2 if axis == "Y" else d / 2
        near_ring = [(u, v, -far) for u, v in pts]
        if k == 0:
            verts = near_ring + [(0.0, 0.0, far)]
            apex = n
            faces = [tuple(range(n - 1, -1, -1)) if far > 0 else tuple(range(n))]
            for i in range(n):
                j = (i + 1) % n
                faces.append((i, j, apex) if far > 0 else (j, i, apex))
        else:
            verts = near_ring + [(u * k, v * k, far) for u, v in pts]
            faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))] if far > 0 else \
                    [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
            for i in range(n):
                j = (i + 1) % n
                faces.append((i, j, n + j, n + i) if far > 0 else (j, i, n + i, n + j))
    if axis == "Y":   # (u, v, w) -> (u, -w, v); proper rotation
        verts = [(u, -w, v) for u, v, w in verts]
    elif axis == "X":  # (u, v, w) -> (w, u, v); proper rotation
        verts = [(w, u, v) for u, v, w in verts]
    return verts, faces


def gable_end_outline(width: float, height: float, wall_height: float = 0.0) -> list[tuple[float, float]]:
    """Triangle for the end wall under a gable roof: base on v = 0, apex at (0, height).

    ``wall_height`` > 0 carries the outline down to v = -wall_height, so one piece is the whole end wall.
    """
    a = _positive("width", width) / 2
    H = _positive("height", height)
    w = float(wall_height)
    if w < 0:
        raise ValueError(f"wall_height must be 0 or more, not {wall_height}")
    if w == 0:
        return [(-a, 0.0), (a, 0.0), (0.0, H)]
    return [(-a, -w), (a, -w), (a, 0.0), (0.0, H), (-a, 0.0)]


def crow_steps_for(width: float, tread: float = 0.6) -> int:
    """The default number of steps on each side of a crow-stepped gable: treads of about ``tread`` m."""
    return max(2, int(round(_positive("width", width) / 2 / tread - 0.5)))


def crow_gable_outline(width: float, height: float, steps: int | None = None, rise: float = 0.3,
                       wall_height: float = 0.0) -> list[tuple[float, float]]:
    """Crow-stepped gable: ``steps`` square steps up each side of the roof line, and a flat top block.

    The roof line runs from (-width/2, 0) to (0, height). Every step stands at least ``rise`` above it,
    so a roof of that size, with no overhang along its ridge, stays hidden behind the gable.
    """
    a = _positive("width", width) / 2
    H = _positive("height", height)
    n = crow_steps_for(width) if steps is None else int(steps)
    if n < 1 or n > 20:
        raise ValueError(f"steps must be between 1 and 20, not {steps}")
    r = float(rise)
    if r < 0:
        raise ValueError(f"rise must be 0 or more, not {rise}")
    w = float(wall_height)
    if w < 0:
        raise ValueError(f"wall_height must be 0 or more, not {wall_height}")
    t = a / (n + 0.5)                    # tread; the top block is one tread wide
    left = [(-a, -w)] if w > 0 else [(-a, 0.0)]
    x = -a
    for k in range(n):
        top = H * (k + 1) * t / a + r    # clears the roof line at the step's inner corner
        left += [(x, top), (x + t, top)]
        x += t
    left.append((x, H + r))              # x is now -t/2: the top block
    right = [(-u, v) for u, v in reversed(left)]
    pts = left + right
    return [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]


def arched_panel_outline(width: float, height: float, segments: int = 8) -> list[tuple[float, float]]:
    """Solid round-topped panel (a door or a blind arch): base on v = 0, sides up to the spring, a half circle."""
    W, H = _positive("width", width), _positive("height", height)
    n = _check_segments(segments, minimum=2)
    R = W / 2
    spring = H - R
    if spring < 0:
        raise ValueError(f"height ({H:g}) must be at least half the width ({R:g}) for a round-topped panel")
    pts = [(-R, 0.0), (R, 0.0)]
    if spring > 0:
        pts.append((R, spring))
    pts += [(R * math.cos(math.pi * k / n), spring + R * math.sin(math.pi * k / n)) for k in range(1, n)]
    if spring > 0:
        pts.append((-R, spring))
    return pts


def hip_roof(length: float, width: float, height: float, overhang: float = 0.2) -> Mesh:
    """Hipped roof with its ridge along X, sloping on all four sides. Origin at the centre of the eaves (z = 0).

    The ridge is (length - width) long, so every side has the same pitch. A square footprint gives a pyramid.
    """
    L, W, H = _positive("length", length), _positive("width", width), _positive("height", height)
    o = float(overhang)
    if o < 0:
        raise ValueError(f"overhang must be 0 or more, not {overhang}")
    hx, hy = L / 2 + o, W / 2 + o
    r = max(hx - hy, 0.0)
    base = [(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0)]
    if r < 1e-9:
        verts = base + [(0.0, 0.0, H)]
        faces = [(0, 3, 2, 1), (0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4)]
    else:
        verts = base + [(-r, 0.0, H), (r, 0.0, H)]
        faces = [(0, 3, 2, 1), (0, 1, 5, 4), (2, 3, 4, 5), (3, 0, 4), (1, 2, 5)]
    return verts, _orient_convex(verts, faces)


def arc_panel(radius_inner: float, radius_outer: float, angle_start: float, angle_end: float,
              height: float, segments: int = 2) -> Mesh:
    """Curved slab: the part of a tube between two angles (radians, counter-clockwise from +X), centred on z = 0."""
    ri, ro = _positive("radius", radius_inner), _positive("radius", radius_outer)
    if ri >= ro:
        raise ValueError(f"the inner radius ({ri:g}) must be smaller than the outer radius ({ro:g})")
    a0, a1 = float(angle_start), float(angle_end)
    if not 0 < a1 - a0 < 2 * math.pi:
        raise ValueError("the panel must span more than 0 and less than a full turn")
    n = _check_segments(segments, minimum=1)
    h = _positive("height", height) / 2
    verts: list[Vec3] = []
    for k in range(n + 1):
        a = a0 + (a1 - a0) * k / n
        c, s = math.cos(a), math.sin(a)
        verts += [(ri * c, ri * s, -h), (ro * c, ro * s, -h), (ri * c, ri * s, h), (ro * c, ro * s, h)]

    def ib(k): return 4 * k
    def ob(k): return 4 * k + 1
    def it(k): return 4 * k + 2
    def ot(k): return 4 * k + 3

    faces: list[Face] = []
    for k in range(n):
        faces += [(ob(k), ob(k + 1), ot(k + 1), ot(k)), (ib(k + 1), ib(k), it(k), it(k + 1)),
                  (ot(k), ot(k + 1), it(k + 1), it(k)), (ob(k + 1), ob(k), ib(k), ib(k + 1))]
    faces += [(ib(0), ob(0), ot(0), it(0)), (it(n), ot(n), ob(n), ib(n))]
    return verts, _outwards(verts, faces)


def surface_z(triangles: Sequence[tuple[Vec3, Vec3, Vec3]], x: float, y: float) -> float | None:
    """Highest z at which the vertical line through (x, y) meets any of ``triangles``, or None if it misses."""
    best = None
    for a, b, c in triangles:
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(det) < 1e-12:
            continue                      # a vertical face: the line runs along it, not through it
        l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / det
        l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / det
        l3 = 1 - l1 - l2
        if min(l1, l2, l3) < -1e-9:
            continue
        z = l1 * a[2] + l2 * b[2] + l3 * c[2]
        best = z if best is None else max(best, z)
    return best


def arch_outline(width: float, height: float, thickness: float, segments: int = 8) -> list[tuple[float, float]]:
    """Outline of a round-topped arch: two legs and a half-ring, base at v = 0."""
    W, H, t = _positive("width", width), _positive("height", height), _positive("thickness", thickness)
    n = _check_segments(segments, minimum=2)
    R = W / 2
    r = R - t
    if r <= 0:
        raise ValueError(f"thickness ({t:g}) must be less than half the width ({R:g})")
    spring = H - R
    if spring < 0:
        raise ValueError(f"height ({H:g}) must be at least half the width ({R:g}) for a round arch")
    pts = [(-R, 0.0), (-r, 0.0), (-r, spring)]
    pts += [(r * math.cos(math.pi - math.pi * k / n), spring + r * math.sin(math.pi - math.pi * k / n)) for k in range(1, n)]
    pts += [(r, spring), (r, 0.0), (R, 0.0), (R, spring)]
    pts += [(R * math.cos(math.pi * k / n), spring + R * math.sin(math.pi * k / n)) for k in range(1, n)]
    pts += [(-R, spring)]
    return [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]


def revolve(profile: Sequence[Sequence[float]], segments: int = 12) -> Mesh:
    """Turn a side profile of (radius, z) points about the Z axis. A radius of 0 makes a pole."""
    n = _check_segments(segments)
    prof = [(float(p[0]), float(p[1])) for p in profile]
    if len(prof) < 2:
        raise ValueError("profile needs at least 2 points")
    if any(r < 0 for r, _ in prof):
        raise ValueError("profile radii must be 0 or more")
    for k in range(len(prof) - 1):
        if prof[k][0] == 0 and prof[k + 1][0] == 0:
            raise ValueError(f"profile points {k} and {k + 1} both have radius 0")
        if prof[k] == prof[k + 1]:
            raise ValueError(f"profile points {k} and {k + 1} are the same")
    verts: list[Vec3] = []
    rings: list[list[int]] = []
    for r, z in prof:
        s = len(verts)
        if r == 0:
            verts.append((0.0, 0.0, z))
            rings.append([s] * n)
        else:
            verts.extend(_ring_points(r, z, n))
            rings.append(list(range(s, s + n)))
    faces: list[Face] = []
    for k in range(len(prof) - 1):
        a, b = rings[k], rings[k + 1]
        a_pole, b_pole = prof[k][0] == 0, prof[k + 1][0] == 0
        for i in range(n):
            j = (i + 1) % n
            if a_pole:
                faces.append((a[0], b[j], b[i]))
            elif b_pole:
                faces.append((a[i], a[j], b[0]))
            else:
                faces.append((a[i], a[j], b[j], b[i]))
    if prof[0][0] > 0:
        faces.append(tuple(reversed(rings[0])))
    if prof[-1][0] > 0:
        faces.append(tuple(rings[-1]))
    return verts, _outwards(verts, faces)


def _icosahedron() -> Mesh:
    t = (1 + math.sqrt(5)) / 2
    raw = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t),
           (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    verts = [_unit(v) for v in raw]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2),
             (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5),
             (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    return verts, _orient_convex(verts, faces)


def rock(size: Vec3, seed: int = 0, roughness: float = 0.25, detail: int = 1) -> Mesh:
    """Lumpy closed blob that fits roughly inside ``size``. The same seed always gives the same rock."""
    sx, sy, sz = (_positive("size", s) for s in size)
    rough = float(roughness)
    if not 0 <= rough <= 0.6:
        raise ValueError(f"roughness must be between 0 and 0.6, not {roughness}")
    level = int(detail)
    if level not in (0, 1, 2):
        raise ValueError(f"detail must be 0, 1 or 2, not {detail}")
    verts, faces = _icosahedron()
    for _ in range(level):
        cache: dict[tuple[int, int], int] = {}

        def mid(a, b):
            key = (a, b) if a < b else (b, a)
            if key not in cache:
                cache[key] = len(verts)
                verts.append(_unit(_mul(_add(verts[a], verts[b]), 0.5)))
            return cache[key]

        new: list[Face] = []
        for a, b, c in faces:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            new += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        faces = new
    rnd = random.Random(int(seed))
    bumped = []
    for v in verts:
        k = 1 + rough * rnd.uniform(-1, 1)
        bumped.append((v[0] * k * sx / 2, v[1] * k * sy / 2, v[2] * k * sz / 2))
    return bumped, _outwards(bumped, faces)
