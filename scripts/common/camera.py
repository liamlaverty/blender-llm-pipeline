"""Axonometric camera rig."""

import math

import bpy
from mathutils import Euler, Vector

# Elevation above the horizon for each axonometric camera setup.
# Dimetric 2:1 is the classic game "isometric" look: one screen pixel down per two across.
PROJECTIONS = {
    "dimetric": math.degrees(math.atan(0.5)),
    "isometric": math.degrees(math.atan(1.0 / math.sqrt(2.0))),
    "perspective": 35.0,
    # The game's 2:1 tiles (the export render): a ground square turned 45° is 1 / sin(elevation)
    # times wider than tall, so 2:1 needs 30°. "dimetric" above is the research renders' angle.
    "game": 30.0,
}

# Camera azimuth paired with the compass direction the camera is pointing (+Y is north).
CARDINAL_VIEWS = (
    ("north", 0),
    ("west", 90),
    ("south", 180),
    ("east", 270),
)


def add_camera(projection, ortho_scale=5.0, clip_end=100.0):
    bpy.ops.object.camera_add()
    camera = bpy.context.active_object
    bpy.context.scene.camera = camera
    camera.data.clip_end = clip_end

    if projection == "perspective":
        camera.data.type = "PERSP"
    else:
        camera.data.type = "ORTHO"
        camera.data.ortho_scale = ortho_scale
    return camera


def aim_camera(camera, target, projection, azimuth, distance=15.0):
    elevation = PROJECTIONS[projection]
    # Blender cameras look down local -Z, so tilt up from straight-down then spin around Z.
    rotation = Euler((math.radians(90.0 - elevation), 0.0, math.radians(azimuth)), "XYZ")
    camera.rotation_euler = rotation
    camera.location = target.location + (rotation.to_matrix() @ Vector((0.0, 0.0, 1.0))) * distance
