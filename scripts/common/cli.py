"""Argument parsing shared by the scene scripts."""

import argparse
import sys

from . import camera


def base_parser(description, default_output_dir, azimuth_offset=0.0):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--projection", choices=sorted(camera.PROJECTIONS), default="dimetric")
    parser.add_argument("--samples", type=int, default=128, help="Cycles sample count.")
    parser.add_argument(
        "--azimuth-offset",
        type=float,
        default=azimuth_offset,
        help="Degrees added to each cardinal angle; 45 gives a three-quarter view.",
    )
    parser.add_argument(
        "--output-dir",
        default=default_output_dir,
        help="Directory to write the looking-* subfolders into.",
    )
    return parser


def parse_args(parser):
    # Blender swallows its own argv, so only the arguments after "--" belong to the script.
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(argv)
