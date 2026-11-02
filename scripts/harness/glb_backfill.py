"""Blender entrypoint: write ``asset.glb`` for runs rendered before GLBs, from their saved blends.

    blender --background --factory-startup --gpu-backend opengl \\
        --python scripts/harness/glb_backfill.py -- --list <run dirs, one per line> [--force]

Opens each run's ``asset.blend`` and exports its drawable objects with ``harness.glb``, the same
way a new run does. A blend holds the built objects, so this works even for runs whose
``asset.py`` the current assetkit can't rebuild. ``result.json`` is left alone (it's immutable);
the GLB's presence is what counts. Prints one ``GLB <status> <run dir> <detail>`` line per run.
"""

import argparse
import os
import sys

import bpy

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common import cli
from harness import glb, runs


def main():
    parser = argparse.ArgumentParser(description="Write asset.glb for existing runs from their blends.")
    parser.add_argument("--list", required=True, help="A file of run directories, one per line.")
    parser.add_argument("--force", action="store_true", help="Replace existing GLBs.")
    args = parser.parse_args(cli.script_argv())
    with open(args.list, encoding="utf-8") as handle:
        run_dirs = [line.strip() for line in handle if line.strip()]
    for run_dir in run_dirs:
        blend, target = os.path.join(run_dir, runs.BLEND_FILENAME), os.path.join(run_dir, runs.GLB_FILENAME)
        if os.path.exists(target) and not args.force:
            print("GLB skipped {} already has one".format(run_dir))
            continue
        if not os.path.exists(blend):
            print("GLB failed {} no {}".format(run_dir, runs.BLEND_FILENAME))
            continue
        try:
            bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
        except Exception as exc:  # noqa: BLE001 - report it and go on to the next run
            print("GLB failed {} couldn't open the blend: {}".format(run_dir, exc))
            continue
        record = glb.try_export(None, target)
        if record["model"]:
            print("GLB ok {} {}".format(run_dir, record["model_exporter"]))
        else:
            print("GLB failed {} {}".format(run_dir, record["model_error"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
