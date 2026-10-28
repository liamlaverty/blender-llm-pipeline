"""Render a multi-coloured cube from the four cardinal directions on a transparent background.

Run headless:
    /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \\
        --gpu-backend opengl --python scripts/simple_cube.py -- --projection dimetric
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from assetkit import make_cube
from common import camera as camera_utils
from common import cli, paths, render, scene


def parse_args():
    parser = cli.base_parser(__doc__, os.path.join(paths.ASSETS_DIR, "simple-cube"))
    return cli.parse_args(parser)


def main():
    args = parse_args()

    scene.clear_scene()
    cube = make_cube()
    camera = camera_utils.add_camera(args.projection)
    light_rig = scene.add_lights()
    scene.set_ambient()
    render.configure_render(args.samples)

    render.render_cardinal_views(
        camera, cube, light_rig, args.projection, args.azimuth_offset, args.output_dir
    )
    render.save_blend(args.output_dir, "simple-cube.blend")


if __name__ == "__main__":
    main()
    sys.exit(0)
