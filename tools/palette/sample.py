"""Run inside Blender on a rendered swatch run: sample each cube's visible faces in the last view.

    blender --background <run>/asset.blend --python tools/palette/sample.py -- <run> <out.json>

The camera in asset.blend is still aimed for the last cardinal view the harness rendered, so each
cube's face centres are projected through it and read from that view's PNG.
"""

import json
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

run_dir, out_path = sys.argv[sys.argv.index("--") + 1:][:2]
scene = bpy.context.scene
camera = next(o for o in scene.objects if o.type == "CAMERA")
forward = camera.matrix_world.to_quaternion() @ Vector((0, 0, -1))
view = "east"   # common.camera.CARDINAL_VIEWS renders north, west, south, east
image = bpy.data.images.load("{}/looking-{}/dimetric.png".format(run_dir, view))
w, h = image.size
pixels = list(image.pixels)


def sample(point):
    co = world_to_camera_view(scene, camera, point)
    px, py = int(co.x * w), int(co.y * h)
    acc = [0.0, 0.0, 0.0]
    n = 0
    for dx in range(-2, 3):
        for dy in range(-2, 3):
            k = ((py + dy) * w + (px + dx)) * 4
            for c in range(3):
                acc[c] += pixels[k + c]
            n += 1
    return [round(v / n, 3) for v in acc]


faces = {"top": Vector((0, 0, 1)), "+X": Vector((1, 0, 0)), "-X": Vector((-1, 0, 0)),
         "+Y": Vector((0, 1, 0)), "-Y": Vector((0, -1, 0))}
result = {}
for obj in scene.objects:
    if obj.type != "MESH" or not obj.name.startswith("S"):
        continue
    centre = obj.matrix_world.translation
    half = obj.dimensions.x / 2
    seen = {}
    for label, normal in faces.items():
        if normal.dot(-forward) <= 0.05:
            continue
        seen[label] = sample(centre + normal * half)
    result[obj.name] = {"faces": seen, "input": list(obj.data.materials[0].node_tree.nodes["Toon BSDF"].inputs["Color"].default_value)[:3]}
json.dump({"view": view, "forward": list(forward), "swatches": result}, open(out_path, "w"), indent=1)
print("sampled", len(result))
