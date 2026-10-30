"""The framing rule: which ``ortho_scale`` and ``focus_height`` fit an asset of a given size, and how
far back the camera stands. No bpy.

For an asset W wide (X), D deep (Y) and H tall, seen from the fixed camera (45° azimuth,
atan(0.5) ≈ 26.6° elevation, 4:3 frame), the footprint spans (W + D)/√2 across the image and the
asset spans about 0.894 H + 0.447 (W + D)/√2 up it. With a 10% margin that gives:

    ortho_scale  ≈ max(0.8 (W + D), 1.3 H + 0.5 (W + D))
    focus_height ≈ H / 2

Measured 29 Oct 2026 by bisecting the smallest unclipped frame for boxes from 10 m cubes to a
140 × 110 × 25 m stadium and a 24 × 24 × 110 m tower: the rule came out 8–12% above it every time,
with coverage 0.17–0.45. ``tests/test_framing.py`` keeps it honest.
"""

# Renders are this many pixels across; one pixel is ortho_scale / RENDER_WIDTH metres.
RENDER_WIDTH = 960

# The camera stands this far from the focus point, and sees this far, unless the asset needs more.
# Blender clips everything nearer than the camera, so a fixed 15 m sliced the front off anything
# larger: a flat cut facing the camera, inside the frame, that the ``clipped`` check can't see.
CAMERA_DISTANCE = 15.0
CLIP_END = 100.0
# Room left between the asset and the camera, and beyond the asset's far side.
CAMERA_MARGIN = 5.0


def suggested_frame(width, depth, height):
    """Return ``(ortho_scale, focus_height)`` that frames a W × D × H asset standing on z = 0."""
    ortho = max(0.8 * (width + depth), 1.3 * height + 0.5 * (width + depth))
    return round(ortho, 2), round(height / 2, 2)


def frame_for_bounds(bounds):
    """``(ortho_scale, focus_height)`` from measured bounds: the framing rule, applied automatically.

    The camera orbits the origin, so the rule is applied to the smallest origin-centred box that
    holds the bounds: an off-centre asset gets the wider frame it needs. The height runs from the
    lower of the ground and the asset's lowest point, so a part below ground stays in frame.
    """
    (min_x, min_y, min_z), (max_x, max_y, max_z) = bounds
    width, depth = 2 * max(abs(min_x), abs(max_x)), 2 * max(abs(min_y), abs(max_y))
    low = min(min_z, 0.0)
    ortho, half = suggested_frame(width, depth, max_z - low)
    return ortho, round(low + half, 2)


def camera_range(bounds, focus_height):
    """Return ``(distance, clip_end)`` so the whole asset sits between the camera and its far clip.

    ``bounds`` is ``metrics["bounds"]`` (``[min_xyz, max_xyz]``, or None for an empty scene). The
    camera orbits the focus point at ``(0, 0, focus_height)``, so it must stand further away than
    any corner of the bounds in every direction. Small assets keep the old 15 m and 100 m, so
    their renders don't change: an orthographic image doesn't depend on the distance.
    """
    reach = 0.0
    if bounds:
        low, high = bounds
        reach = max(
            (x * x + y * y + (z - focus_height) ** 2) ** 0.5
            for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])
        )
    distance = max(CAMERA_DISTANCE, reach + CAMERA_MARGIN)
    return round(distance, 2), round(max(CLIP_END, distance + reach + CAMERA_MARGIN), 2)


def smallest_visible_part(ortho_scale, line_thickness):
    """Metres below which a part renders as solid outline: about two outline widths of pixels."""
    return 2 * line_thickness * ortho_scale / RENDER_WIDTH
