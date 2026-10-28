"""Blender entrypoint for the render harness.

Usage (note --gpu-backend opengl required for Blender 3.6.x on macOS):
    blender --background --factory-startup --gpu-backend opengl \\
        --python scripts/harness/run_asset.py -- \\
        --asset <path/to/asset.py> --out <output_dir> [--samples N] [--projection P]

Exit code 0 on success, non-zero on any failure.
"""

import argparse
import os
import sys
import traceback

# Ensure scripts/ is on sys.path before any harness/common imports.
_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from harness.contract import ContractError, load_and_validate
from harness.pipeline import AZIMUTH_OFFSET_DEFAULT, PROJECTION_DEFAULT, SAMPLES_DEFAULT, run
from common import camera as camera_utils


def _parse_args():
    parser = argparse.ArgumentParser(
        description="Load an asset module and render it through the frozen pipeline."
    )
    parser.add_argument("--asset", required=True, help="Path to the asset .py file.")
    parser.add_argument("--out", required=True, help="Output directory for renders.")
    parser.add_argument("--samples", type=int, default=SAMPLES_DEFAULT)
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
    # Blender swallows its own argv; only the arguments after "--" belong to this script.
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)


def main():
    args = _parse_args()

    try:
        module, config = load_and_validate(args.asset)
    except ContractError as exc:
        print("ContractError: {}".format(exc))
        traceback.print_exc()
        sys.exit(1)
    except Exception as exc:
        print("Unexpected error loading asset {!r}: {}".format(args.asset, exc))
        traceback.print_exc()
        sys.exit(1)

    try:
        result = run(
            module,
            config,
            args.out,
            projection=args.projection,
            samples=args.samples,
            azimuth_offset=args.azimuth_offset,
        )
    except Exception as exc:
        print("Pipeline error: {}".format(exc))
        traceback.print_exc()
        sys.exit(1)

    print("run_asset: success, output in {!r}".format(result["blend"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
