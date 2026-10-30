"""Blender entrypoint for the render harness.

Usage (note --gpu-backend opengl required for Blender 3.6.x on macOS):
    blender --background --factory-startup --gpu-backend opengl \\
        --python scripts/harness/run_asset.py -- \\
        --asset <path/to/asset.py> --out <run_dir> [--quality fast|final] [--samples N]

``--out`` is a run directory: the asset source is copied in as asset.py and rendered from that copy,
and result.json is always written, success or not. A directory that already holds a result.json is
refused, because run directories are immutable. scripts/harness/runner.py allocates fresh ones.

Exit code 0 on success, non-zero on any failure.
"""

import argparse
import os
import shutil
import sys
import time
import traceback

import bpy

# Ensure scripts/ is on sys.path before any harness/common imports.
_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from harness import runs, settings
from harness.contract import load_and_validate
from harness.pipeline import (
    AZIMUTH_OFFSET_DEFAULT,
    PROJECTION_DEFAULT,
    QUALITY_DEFAULT,
    BuildError,
    run,
)
from common import camera as camera_utils
from common import cli


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Load an asset module and render it through the frozen pipeline."
    )
    parser.add_argument("--asset", required=True, help="Path to the asset .py file.")
    parser.add_argument("--out", required=True, help="Run directory to write into.")
    parser.add_argument(
        "--quality",
        choices=sorted(settings.QUALITY_SAMPLES),
        default=QUALITY_DEFAULT,
        help="Sample-count preset: fast for iterating, final for publishing.",
    )
    parser.add_argument("--samples", type=int, help="Exact sample count; overrides --quality.")
    parser.add_argument(
        "--projection",
        default=PROJECTION_DEFAULT,
        choices=sorted(camera_utils.PROJECTIONS),
    )
    parser.add_argument(
        "--azimuth-offset",
        type=float,
        default=AZIMUTH_OFFSET_DEFAULT,
        dest="azimuth_offset",
    )
    parser.add_argument(
        "--auto-frame",
        action="store_true",
        dest="auto_frame",
        help="Frame from the asset's measured size, not its CONFIG ortho_scale and focus_height.",
    )
    parser.add_argument("--iteration", type=int, help="Loop iteration number, for result.json.")
    parser.add_argument("--name", help="Asset name for result.json; defaults to the file's name.")
    return parser.parse_args(cli.script_argv())


def main():
    args = _parse_args()
    out = os.path.abspath(args.out)
    if os.path.exists(runs.result_path(out)):
        print(
            "run_asset: {} already holds a {}. Run directories are immutable; pass a fresh --out "
            "or use scripts/harness/runner.py.".format(out, runs.RESULT_FILENAME)
        )
        sys.exit(2)
    os.makedirs(out, exist_ok=True)

    samples = args.samples if args.samples is not None else settings.QUALITY_SAMPLES[args.quality]
    result = runs.new_result(args.name or runs.asset_name(args.asset))
    result["iteration"] = args.iteration
    result["blender_version"] = bpy.app.version_string
    result["render"] = {
        # None when --samples overrode the preset.
        "quality": args.quality if args.samples is None else None,
        "projection": args.projection,
        "samples": samples,
        "azimuth_offset": args.azimuth_offset,
        "auto_frame": args.auto_frame,
    }
    started = time.monotonic()

    # BaseException throughout: an asset calling sys.exit() or exit() must still be recorded.
    try:
        try:
            source = os.path.join(out, runs.SOURCE_FILENAME)
            shutil.copyfile(args.asset, source)
            module, config = load_and_validate(source)
        except BaseException:
            result["status"] = "contract_error"
            raise
        result["config"] = config
        result["metrics"] = {
            "alpha_coverage": None,
            "object_count": None,
            "polygon_count": None,
            "bbox": None,
            "bounds": None,
            "clipped": None,
        }

        try:
            result["outputs"] = run(
                module,
                config,
                out,
                result["metrics"],
                projection=args.projection,
                samples=samples,
                azimuth_offset=args.azimuth_offset,
                auto_frame=args.auto_frame,
            )
        except BuildError:
            result["status"] = "build_error"
            raise
        except BaseException:
            result["status"] = "render_error"
            raise
        result["status"] = "ok"
    except BaseException:
        # The traceback is the main feedback for whoever edits the asset next, so keep it verbatim.
        result["traceback"] = traceback.format_exc()
        print(result["traceback"])
    finally:
        result["duration_s"] = round(time.monotonic() - started, 2)
        runs.write_result(out, result)

    print("run_asset: {} -> {}".format(result["status"], out))
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
