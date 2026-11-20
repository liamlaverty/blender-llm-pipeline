"""Cycles render settings, Freestyle outlines and the cardinal render loop."""

import math
import os

import bpy

from . import camera as camera_utils


def configure_render(samples, resolution=(960, 720), seed=0):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    # Explicit, so renders at different sample counts share a seed by construction.
    scene.cycles.seed = seed
    scene.render.film_transparent = True
    # Set explicitly, though they equal both 3.6's and 5.2's defaults, so an upgrade can't change them quietly.
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_light_tree = True
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.01
    scene.render.filter_size = 1.5
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.resolution_x, scene.render.resolution_y = resolution


def set_view_transform(name):
    """Colour management. Blender 3.6's default, Filmic (still in 5.2), is what the lights were tuned under; with
    them, "Standard" over-exposes pale palette colours to white (export camera check, 30 Oct 2026)."""
    view = bpy.context.scene.view_settings
    view.view_transform = name
    view.look = "None"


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
    _scaled_outlines(settings, lineset, thickness)


OUTLINE_SCALE_PROPERTY = "outline_scale"  # set by assetkit.set_outline


def _scaled_outlines(settings, base, thickness):
    """Draw objects tagged by ``assetkit.set_outline`` with their own lineset, ``scale`` x ``thickness`` thick.

    Does nothing to a scene with no tagged objects, so every other render is unchanged. Safe to call
    again (the export renders once per zoom): the linesets and collections are reused by name.
    """
    groups = {}
    for obj in bpy.context.scene.objects:
        if OUTLINE_SCALE_PROPERTY in obj.keys():
            scale = round(float(obj[OUTLINE_SCALE_PROPERTY]), 3)
            if scale != 1.0:
                groups.setdefault(scale, []).append(obj)
    if not groups:
        return

    def collection(name, objects):
        coll = bpy.data.collections.get(name) or bpy.data.collections.new(name)
        for obj in objects:
            if obj.name not in coll.objects:
                coll.objects.link(obj)
        return coll

    every = collection("OutlineScaled", [obj for objs in groups.values() for obj in objs])
    base.select_by_collection = True
    base.collection = every
    base.collection_negation = "EXCLUSIVE"
    for scale, objects in sorted(groups.items()):
        if scale == 0:
            continue                       # excluded from the base lineset and given none of its own
        name = "Outlines x{:g}".format(scale)
        lineset = settings.linesets.get(name) or settings.linesets.new(name)
        for attr in ("select_silhouette", "select_border", "select_crease"):
            setattr(lineset, attr, True)
        lineset.select_edge_mark = False
        lineset.select_by_collection = True
        lineset.collection = collection("Outline x{:g}".format(scale), objects)
        lineset.collection_negation = "INCLUSIVE"
        lineset.linestyle.color = (0.0, 0.0, 0.0)
        lineset.linestyle.thickness = thickness * scale


def render_to(output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    bpy.context.scene.render.filepath = output_path
    bpy.ops.render.render(write_still=True)


def render_cardinal_views(camera, target, light_rig, projection, azimuth_offset, output_dir,
                          distance=15.0):
    rendered = {}
    for name, azimuth in camera_utils.CARDINAL_VIEWS:
        angle = azimuth + azimuth_offset
        camera_utils.aim_camera(camera, target, projection, angle, distance)
        light_rig.rotation_euler[2] = math.radians(angle)

        output_path = os.path.join(
            output_dir, "looking-{}".format(name), "{}.png".format(projection)
        )
        render_to(output_path)
        rendered[name] = output_path
        print("Rendered image saved to: {}".format(output_path))
    return rendered


def save_blend(output_dir, filename):
    os.makedirs(output_dir, exist_ok=True)
    blend_path = os.path.join(output_dir, filename)

    # Each run has its own directory, so Blender's .blend1 backup would only be clutter.
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("Blend file saved to: {}".format(blend_path))
    return blend_path
