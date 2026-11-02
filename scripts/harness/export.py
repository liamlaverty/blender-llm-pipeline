"""Blender entrypoint for the export render: one asset at the game's spec, every rotation and zoom.

    blender --background --factory-startup --gpu-backend opengl \\
        --python scripts/harness/export.py -- \\
        --asset <asset.py> --out <export dir> --spec research/export/game-spec.json --n 2

The asset is built exactly as the research render builds it (``pipeline.build_scene``), then
rendered with the game's camera instead of its own ``CONFIG`` framing, which is ignored: 30°
elevation for 2:1 tiles, a fixed scale per zoom, a canvas fixed per footprint size n, and the
footprint's ground centre on a known pixel (``export_frame``). Sprites are
``r<rotation>_z<tile px>.png``, straight alpha, sRGB.

Before rendering, the asset must fit its n × n footprint, centred, above the ground and no taller
than the spec allows; otherwise the export is ``rejected``, with the reasons, and nothing is
rendered. A sprite touching its canvas edge is rejected too. ``export.json`` is always written. Whenever the asset builds, rejected or not, it
is also written as ``asset.glb`` (``harness.glb``), after any rendering.

Exit code 0 when the export is ``ok``, non-zero otherwise.
"""

import argparse
import math
import os
import shutil
import sys
import time
import traceback

import bpy

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common import camera as camera_utils
from common import cli, render, scene
from harness import export_frame, framing, glb, runs
from harness import metrics as measure
from harness.contract import load_and_validate
from harness.pipeline import BuildError, build_scene

EXPORT_FILENAME = "export.json"
PROJECTION = "game"


def _parse_args():
    parser = argparse.ArgumentParser(description="Render one asset at the game's export spec.")
    parser.add_argument("--asset", required=True, help="Path to the asset .py file.")
    parser.add_argument("--out", required=True, help="Export directory to write into (must be new).")
    parser.add_argument("--spec", required=True, help="The game spec, e.g. research/export/game-spec.json.")
    parser.add_argument("--n", type=int, required=True, help="Footprint size in tiles (n × n), from the brief's plot.")
    parser.add_argument("--samples", type=int, help="Overrides the spec's sample count.")
    parser.add_argument("--view-transform", dest="view_transform", help="Overrides the spec's, e.g. Filmic.")
    parser.add_argument("--name", help="Asset name for export.json; defaults to the file's name.")
    return parser.parse_args(cli.script_argv())


def _write(out, record):
    import json
    with open(os.path.join(out, EXPORT_FILENAME), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True)
        handle.write("\n")


def render_sprites(spec, n, out, metrics, samples, view_transform):
    """Render every rotation at every zoom; return the frames and the sprite list."""
    azimuths = dict(camera_utils.CARDINAL_VIEWS)
    light_rig = scene.add_lights()
    scene.set_ambient(0.5)
    render.configure_render(samples)
    render.set_view_transform(view_transform)

    frames, sprites = [], []
    for zoom in spec["zooms"]:
        frame = export_frame.frame(n, zoom, spec)
        frames.append(frame)
        canvas_w, canvas_h = frame["canvas"]
        bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = canvas_w, canvas_h
        bpy.context.scene.render.resolution_percentage = 100
        render.enable_outlines(zoom["outline_px"])

        bpy.ops.object.empty_add(location=(0.0, 0.0, frame["focus_height"]))
        focus = bpy.context.active_object
        focus.name = "Focus-z{}".format(zoom["tile_px"])
        distance, clip_end = framing.camera_range(metrics["bounds"], frame["focus_height"])
        camera = camera_utils.add_camera(PROJECTION, ortho_scale=frame["ortho_scale"], clip_end=clip_end)
        # ortho_scale is the canvas width, whatever its shape (the default fit uses the larger side).
        camera.data.sensor_fit = "HORIZONTAL"

        for index, name in enumerate(spec["rotations"]):
            angle = azimuths[name] + spec["azimuth_offset_deg"]
            camera_utils.aim_camera(camera, focus, PROJECTION, angle, distance)
            light_rig.rotation_euler[2] = math.radians(angle)
            filename = export_frame.sprite_name(index, zoom["tile_px"])
            render.render_to(os.path.join(out, filename))
            sprites.append({"rotation": index, "view": "looking-{}".format(name), "tile_px": zoom["tile_px"],
                            "file": filename})
    return frames, sprites


def main():
    args = _parse_args()
    out = os.path.abspath(args.out)
    if os.path.exists(os.path.join(out, EXPORT_FILENAME)):
        print("export: {} already holds an {}; pass a fresh --out.".format(out, EXPORT_FILENAME))
        sys.exit(2)
    os.makedirs(out, exist_ok=True)

    spec = export_frame.load_spec(args.spec)
    samples = args.samples or spec.get("samples", 32)
    view_transform = args.view_transform or spec.get("view_transform", "Standard")
    record = {
        "asset": args.name or runs.asset_name(args.asset),
        "status": None,
        "n": args.n,
        "tile_m": spec["tile_m"],
        "spec_hash": export_frame.spec_hash(spec),
        "spec": spec,
        "samples": samples,
        "view_transform": view_transform,
        "blender_version": bpy.app.version_string,
        "metrics": {"object_count": None, "polygon_count": None, "bbox": None, "bounds": None},
        "problems": [],
        "frames": [],
        "sprites": [],
        "model": None,
        "model_exporter": None,
        "model_error": None,
        "traceback": None,
    }
    started = time.monotonic()
    try:
        try:
            source = os.path.join(out, runs.SOURCE_FILENAME)
            shutil.copyfile(args.asset, source)
            module, _config = load_and_validate(source)  # CONFIG is validated, but its framing isn't used
        except BaseException:
            record["status"] = "contract_error"
            raise
        try:
            built = build_scene(module, record["metrics"])
        except BuildError:
            record["status"] = "build_error"
            raise
        record["problems"] = export_frame.footprint_problems(record["metrics"]["bounds"], args.n, spec)
        if record["problems"]:
            record["status"] = "rejected"
        else:
            try:
                record["frames"], record["sprites"] = render_sprites(
                    spec, args.n, out, record["metrics"], samples, view_transform)
            except BaseException:
                record["status"] = "render_error"
                raise
            clipped = [s["file"] for s in record["sprites"] if measure.edge_contact([os.path.join(out, s["file"])])]
            if clipped:
                record["problems"] = ["touches the canvas edge in {}".format(", ".join(clipped))]
                record["status"] = "rejected"
            else:
                record["status"] = "ok"
        record.update(glb.try_export(built, os.path.join(out, runs.GLB_FILENAME)))
    except BaseException:
        record["traceback"] = traceback.format_exc()
        print(record["traceback"])
    finally:
        record["duration_s"] = round(time.monotonic() - started, 2)
        _write(out, record)

    print("export: {} -> {}{}".format(record["status"], out,
                                      "" if not record["problems"] else " ({})".format("; ".join(record["problems"]))))
    sys.exit(0 if record["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
