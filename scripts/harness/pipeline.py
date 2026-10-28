"""Asset rendering pipeline: build → render → stitch → blend.

Pipeline order is a safety property — do not rearrange.  The asset's
build() runs before the camera and lights exist, so it cannot clobber them.
"""

import os

import bpy

from common import camera as camera_utils
from common import imaging, materials, render, scene

PROJECTION_DEFAULT = "dimetric"
AZIMUTH_OFFSET_DEFAULT = 45.0
SAMPLES_DEFAULT = 128


def run(module, config, output_dir, projection=PROJECTION_DEFAULT,
        samples=SAMPLES_DEFAULT, azimuth_offset=AZIMUTH_OFFSET_DEFAULT):
    """Render one asset through the full pipeline. Returns a result dict.

    The dict is structured from the start so Phase 5 only needs to serialise it.
    """
    # 1. Clear scene.
    scene.clear_scene()

    # 2. Build materials from PALETTE.
    palette = {
        name: materials.make_toon_material(name, colour)
        for name, colour in module.PALETTE.items()
    }

    # 3. Run build() — camera/lights do not exist yet, so the asset cannot touch them.
    try:
        module.build(palette)
    except Exception as exc:
        raise RuntimeError("build() raised an exception: {}: {}".format(
            type(exc).__name__, exc
        )) from exc

    # 4. Focus empty.
    bpy.ops.object.empty_add(location=(0.0, 0.0, config["focus_height"]))
    focus = bpy.context.active_object
    focus.name = "Focus"

    # 5. Camera.
    camera = camera_utils.add_camera(projection, ortho_scale=config["ortho_scale"])

    # 6. Lights and ambient.
    light_rig = scene.add_lights()
    scene.set_ambient(0.5)

    # 7. Render settings.
    render.configure_render(samples)
    render.enable_outlines(config["line_thickness"])

    # 8. Cardinal views.
    rendered = render.render_cardinal_views(
        camera, focus, light_rig, projection, azimuth_offset, output_dir
    )

    # 9. Contact sheet.
    sheet_path = os.path.join(output_dir, "all-directions.png")
    imaging.stitch_grid(
        [rendered[name] for name in ("north", "east", "south", "west")],
        sheet_path,
        name="AllDirections",
    )

    # 10. Save blend.
    asset_stem = os.path.splitext(os.path.basename(getattr(module, "__file__", None) or "asset"))[0]
    blend_filename = "{}.blend".format(asset_stem)
    render.save_blend(output_dir, blend_filename)

    return {
        "asset": getattr(module, "__file__", None),
        "views": rendered,
        "sheet": sheet_path,
        "blend": os.path.join(output_dir, blend_filename),
        "config": config,
        "projection": projection,
        "samples": samples,
    }
