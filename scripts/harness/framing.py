"""The framing rule: which ``ortho_scale`` and ``focus_height`` fit an asset of a given size. No bpy.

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


def suggested_frame(width, depth, height):
    """Return ``(ortho_scale, focus_height)`` that frames a W × D × H asset standing on z = 0."""
    ortho = max(0.8 * (width + depth), 1.3 * height + 0.5 * (width + depth))
    return round(ortho, 2), round(height / 2, 2)


def smallest_visible_part(ortho_scale, line_thickness):
    """Metres below which a part renders as solid outline: about two outline widths of pixels."""
    return 2 * line_thickness * ortho_scale / RENDER_WIDTH
