"""Quality presets and limits, shared by the host-side loop and the in-Blender pipeline. No bpy.

Timings measured on an M3 Max with Blender 3.6.5 natively (Docker under Rosetta was about 3.7× slower).
Blender 5.2.3 in Docker is about 2× slower again than 3.6.5 in Docker (toon_house: 27 s at 16
samples, 52 s at 128, against 13 s and 28 s; 2 Nov 2026). Accepted: model calls dominate a loop's
time, so the limits below are unchanged. Raise ITERATION_TIMEOUT if near-ceiling renders time out.

    scene                   faces    16 samples   128 samples
    toon_house              ~400       ~5 s         21 s
    400 UV spheres         ~205k       20 s         41 s
    1600 UV spheres        ~820k      131 s          —

Freestyle's cost grows faster than linearly with edge count, so a polygon ceiling is checked straight
after build(). It turns a runaway asset into a fast, explained failure instead of a long timeout.
"""

# The Blender every render runs in: the pinned Docker image (docker/blender/Dockerfile). Runs record
# the version they ran on, and an experiment refuses to mix versions (research.experiment).
BLENDER_VERSION = "5.2.3"

# Only the sample count differs between the two, so a fast render is a faithful preview.
QUALITY_SAMPLES = {"fast": 16, "final": 128}

# About 25 s per fast render natively at the ceiling, about 90 s in Docker.
MAX_POLYGONS = 250_000

# Seconds before a render is killed: a fast iteration, and the one-off final re-render.
ITERATION_TIMEOUT = 300.0
FINAL_TIMEOUT = 900.0
