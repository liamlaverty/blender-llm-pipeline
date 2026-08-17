"""Cycles render settings, Freestyle outlines and the cardinal render loop."""

import math
import os

import bpy

from . import camera as camera_utils


def configure_render(samples, resolution=(960, 720)):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x, scene.render.resolution_y = resolution


def enable_outlines(thickness, crease_angle=135.0):
    scene = bpy.context.scene
    scene.render.use_freestyle = True
    scene.render.line_thickness_mode = "ABSOLUTE"
    scene.render.line_thickness = thickness

    view_layer = bpy.context.view_layer
    view_layer.use_freestyle = True
    settings = view_layer.freestyle_settings
    # Freestyle marks an edge as a crease when its face angle is below this, so it must exceed 90.
    settings.crease_angle = math.radians(crease_angle)

    lineset = settings.linesets.new("Outlines") if not settings.linesets else settings.linesets[0]
    lineset.select_silhouette = True
    lineset.select_border = True
    lineset.select_crease = True
    lineset.select_edge_mark = False
    lineset.linestyle.color = (0.0, 0.0, 0.0)
    lineset.linestyle.thickness = thickness


def render_to(output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    bpy.context.scene.render.filepath = output_path
    bpy.ops.render.render(write_still=True)


def render_cardinal_views(camera, target, light_rig, projection, azimuth_offset, output_dir):
    rendered = {}
    for name, azimuth in camera_utils.CARDINAL_VIEWS:
        angle = azimuth + azimuth_offset
        camera_utils.aim_camera(camera, target, projection, angle)
        light_rig.rotation_euler[2] = math.radians(angle)

        output_path = os.path.join(
            output_dir, "looking-{}".format(name), "{}.png".format(projection)
        )
        render_to(output_path)
        rendered[name] = output_path
        print("Rendered image saved to: {}".format(output_path))
    return rendered


def next_version_path(blend_path):
    stem, extension = os.path.splitext(blend_path)
    index = 1
    while os.path.exists("{}-{:03d}{}".format(stem, index, extension)):
        index += 1
    return "{}-{:03d}{}".format(stem, index, extension)


def save_blend(output_dir, filename):
    os.makedirs(output_dir, exist_ok=True)
    blend_path = os.path.join(output_dir, filename)

    # Blender's own backup would append a digit to the extension (.blend1), so keep prior
    # saves as <name>-001.blend instead.
    bpy.context.preferences.filepaths.save_version = 0
    if os.path.exists(blend_path):
        previous_path = next_version_path(blend_path)
        os.rename(blend_path, previous_path)
        print("Previous blend file kept as: {}".format(previous_path))

    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("Blend file saved to: {}".format(blend_path))
    return blend_path
