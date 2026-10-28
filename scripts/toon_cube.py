"""Cell-shaded cube with a colour per face: flat colour bands plus black outlines on every edge.

Run headless:
    /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \\
        --gpu-backend opengl --python scripts/toon_cube.py -- --projection dimetric --azimuth-offset 45
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from assetkit import make_cube, make_toon_material
from common import camera as camera_utils
from common import cli, paths, render, scene


def parse_args():
    parser = cli.base_parser(
        __doc__, os.path.join(paths.ASSETS_DIR, "toon-cube"), azimuth_offset=45.0
    )
    parser.add_argument("--line-thickness", type=float, default=3.0, help="Outline width in pixels.")
    return cli.parse_args(parser)


def main():
    args = parse_args()

    scene.clear_scene()
    cube = make_cube(material_factory=make_toon_material, name="ToonCube")
    camera = camera_utils.add_camera(args.projection)
    light_rig = scene.add_lights()
    scene.set_ambient(0.5)
    render.configure_render(args.samples)
    render.enable_outlines(args.line_thickness)

    render.render_cardinal_views(
        camera, cube, light_rig, args.projection, args.azimuth_offset, args.output_dir
    )
    render.save_blend(args.output_dir, "toon-cube.blend")


if __name__ == "__main__":
    main()
    sys.exit(0)
