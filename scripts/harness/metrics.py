"""Cheap measurements that catch degenerate runs without a human looking at the renders.

An empty scene or an off-camera asset shows as near-zero alpha coverage; an asset overflowing the
frame shows as coverage near one.
"""

import bpy
from mathutils import Vector

from common import imaging

# Cycles leaves empty film at exactly zero alpha; this floor only absorbs float noise.
_ALPHA_FLOOR = 0.5 / 255.0


def scene_extent(objects):
    """Return ``(object_count, bbox)``: bbox is the combined world-space dimensions, or None."""
    objects = list(objects)
    # matrix_world is stale until the depsgraph re-evaluates objects placed by build().
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]
    if not corners:
        return len(objects), None
    dimensions = [max(c[axis] for c in corners) - min(c[axis] for c in corners) for axis in range(3)]
    return len(objects), [round(d, 4) for d in dimensions]


def polygon_count(objects):
    """Faces across all mesh objects, counting each linked duplicate separately as Freestyle does."""
    return sum(len(obj.data.polygons) for obj in objects if obj.type == "MESH")


def alpha_coverage(image_path):
    """Fraction of pixels in the image that are not fully transparent."""
    pixels = imaging.load_pixels(image_path)
    return round(float((pixels[..., 3] > _ALPHA_FLOOR).mean()), 4)
