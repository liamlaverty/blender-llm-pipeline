"""Quality presets and limits, shared by the host-side loop and the in-Blender pipeline. No bpy.

Timings measured on an M3 Max with Blender 3.6.5 (Docker under Rosetta is about 3.7× slower):

    scene                   faces    16 samples   128 samples
    toon_house              ~400       ~5 s         21 s
    400 UV spheres         ~205k       20 s         41 s
    1600 UV spheres        ~820k      131 s          —

Freestyle's cost grows faster than linearly with edge count, so a polygon ceiling is checked straight
after build(). It turns a runaway asset into a fast, explained failure instead of a long timeout.
"""

# Only the sample count differs between the two, so a fast render is a faithful preview.
QUALITY_SAMPLES = {"fast": 16, "final": 128}

# About 25 s per fast render natively at the ceiling, about 90 s in Docker.
MAX_POLYGONS = 250_000

# Seconds before a render is killed: a fast iteration, and the one-off final re-render.
ITERATION_TIMEOUT = 300.0
FINAL_TIMEOUT = 900.0
