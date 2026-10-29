"""Cheap measurements that catch degenerate runs without a human looking at the renders.

An empty scene or an off-camera asset shows as near-zero alpha coverage; an asset overflowing the
frame shows as coverage near one. An asset running off the edge of the frame is ``clipped``, which
coverage alone misses: a cut-off asset can still cover half the image.
"""

import bpy
from mathutils import Vector

from common import imaging

# Cycles leaves empty film at exactly zero alpha; this floor only absorbs float noise.
_ALPHA_FLOOR = 0.5 / 255.0


def scene_extent(objects):
    """Return ``(object_count, bbox, bounds)``, or None for both when nothing has extent.

    ``bbox`` is the combined world-space dimensions; ``bounds`` is ``[min_xyz, max_xyz]``.
    """
    objects = list(objects)
    # matrix_world is stale until the depsgraph re-evaluates objects placed by build().
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    if not corners:
        return len(objects), None, None
    low = [min(c[axis] for c in corners) for axis in range(3)]
    high = [max(c[axis] for c in corners) for axis in range(3)]
    dimensions = [h - l for l, h in zip(low, high)]
    bounds = [[round(v, 4) for v in low], [round(v, 4) for v in high]]
    return len(objects), [round(d, 4) for d in dimensions], bounds


def polygon_count(objects):
    """Faces across all mesh objects, counting each linked duplicate separately as Freestyle does."""
    return sum(len(obj.data.polygons) for obj in objects if obj.type == "MESH")


def alpha_coverage(image_path):
    """Fraction of pixels in the image that are not fully transparent."""
    pixels = imaging.load_pixels(image_path)
    return round(float((pixels[..., 3] > _ALPHA_FLOOR).mean()), 4)


def edge_contact(image_paths):
    """True if any image has a non-transparent pixel in its outermost row or column."""
    for path in image_paths:
        alpha = imaging.load_pixels(path)[..., 3] > _ALPHA_FLOOR
        if alpha[0].any() or alpha[-1].any() or alpha[:, 0].any() or alpha[:, -1].any():
            return True
    return False
