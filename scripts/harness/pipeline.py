"""Asset rendering pipeline: build → render → stitch → blend → GLB.

Pipeline order is a safety property — do not rearrange.  The asset's
build() runs before the camera and lights exist, so it cannot clobber them.
"""

import os

import bpy

from common import camera as camera_utils
from common import imaging, materials, render, scene
from harness import metrics as measure
from harness import framing, glb, runs, settings

PROJECTION_DEFAULT = "dimetric"
AZIMUTH_OFFSET_DEFAULT = 45.0
QUALITY_DEFAULT = "final"

VIEW_ORDER = ("north", "east", "south", "west")


class BuildError(Exception):
    """The asset's build() raised, or built more than the renderer can handle in reasonable time."""


def run(module, config, output_dir, metrics, projection=PROJECTION_DEFAULT,
        samples=settings.QUALITY_SAMPLES[QUALITY_DEFAULT], azimuth_offset=AZIMUTH_OFFSET_DEFAULT,
        auto_frame=False):
    """Render one asset through the full pipeline and return its outputs, relative to output_dir.

    ``metrics`` is filled in as each measurement becomes available, so a run that fails part-way
    still reports what was measured before the failure.

    With ``auto_frame``, ``ortho_scale`` and ``focus_height`` come from the measured bounds
    (``framing.frame_for_bounds``), not the asset's ``CONFIG``. ``config`` is updated in place with
    the frame used, and the asset's own values are kept under ``config["requested"]``.
    """
    # 1–3. Clear the scene, make the materials and run build().
    built = build_scene(module, metrics)
    if auto_frame and metrics["bounds"]:
        config["requested"] = {"ortho_scale": config["ortho_scale"], "focus_height": config["focus_height"]}
        config["ortho_scale"], config["focus_height"] = framing.frame_for_bounds(metrics["bounds"])

    # 4. Focus empty.
    bpy.ops.object.empty_add(location=(0.0, 0.0, config["focus_height"]))
    focus = bpy.context.active_object
    focus.name = "Focus"

    # 5. Camera, far enough back that the whole asset is in front of it.
    distance, clip_end = framing.camera_range(metrics["bounds"], config["focus_height"])
    camera = camera_utils.add_camera(projection, ortho_scale=config["ortho_scale"], clip_end=clip_end)

    # 6. Lights and ambient.
    light_rig = scene.add_lights()
    scene.set_ambient(0.5)

    # 7. Render settings.
    render.configure_render(samples)
    render.enable_outlines(config["line_thickness"])

    # 8. Cardinal views.
    rendered = render.render_cardinal_views(
        camera, focus, light_rig, projection, azimuth_offset, output_dir, distance
    )

    # 9. Contact sheet.
    sheet_path = os.path.join(output_dir, runs.SHEET_FILENAME)
    imaging.stitch_grid([rendered[name] for name in VIEW_ORDER], sheet_path, name="AllDirections")
    metrics["alpha_coverage"] = measure.alpha_coverage(sheet_path)
    # An empty scene can't touch the edge; null keeps "nothing rendered" apart from "not clipped".
    metrics["clipped"] = measure.edge_contact(rendered.values()) if built else None

    # 10. Save blend.
    render.save_blend(output_dir, runs.BLEND_FILENAME)

    # 11. The model as GLB, last, so its glTF materials never reach a render or the blend.
    model = glb.try_export(built, os.path.join(output_dir, runs.GLB_FILENAME))

    return {
        "sheet": runs.SHEET_FILENAME,
        "views": [os.path.relpath(rendered[name], output_dir) for name in VIEW_ORDER],
        "blend": runs.BLEND_FILENAME,
        **model,
    }


def build_scene(module, metrics):
    """Clear the scene, turn ``PALETTE`` into materials, run ``build()``; return the objects built.

    Shared by the research render and the export render. ``metrics`` gets the object count, size,
    bounds and polygon count. Raises BuildError if build() raises or builds too much.
    """
    scene.clear_scene()
    palette = {
        name: materials.make_toon_material(name, colour)
        for name, colour in module.PALETTE.items()
    }
    # Camera and lights do not exist yet, so the asset cannot touch them.
    try:
        module.build(palette)
    except BaseException as exc:  # including SystemExit from a stray exit() call
        raise BuildError("build() raised {}: {}".format(type(exc).__name__, exc)) from exc
    built = list(bpy.context.scene.objects)
    metrics["object_count"], metrics["bbox"], metrics["bounds"] = measure.scene_extent(built)
    metrics["polygon_count"] = measure.polygon_count(built)
    if metrics["polygon_count"] > settings.MAX_POLYGONS:
        raise BuildError(
            "build() created {:,} polygons; the limit is {:,}. Outline rendering slows sharply "
            "with edge count, so use fewer or simpler objects (spheres and cylinders are the "
            "costliest).".format(metrics["polygon_count"], settings.MAX_POLYGONS)
        )
    return built
