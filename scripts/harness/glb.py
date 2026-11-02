"""The asset as a GLB file: its meshes and flat colours, for 3D viewers and the game's pack.

Written after every render (``pipeline.run``, ``export.py``) and by the back-fill for older runs
(``glb_backfill.py``). Only the objects the asset built go in: never the camera, lights or focus.

The toon material is a Toon BSDF, which glTF has no equivalent for, so each material is given a
Principled BSDF in its palette colour for the export, and named after its ``PALETTE`` key. The
toon nodes are put back afterwards; the blend is saved before this runs in any case.

Axes are glTF's: +Y up and −Z north (Blender's +Z and +Y), in metres, with the origin at the
footprint's ground centre. Importing bpy is deferred, so the host can use ``read_json``.
"""

import contextlib
import json
import os
import struct

AXES = "glTF: +Y up, -Z north, metres, origin at the footprint's ground centre"
EXPORTED_TYPES = ("MESH", "CURVE", "SURFACE", "FONT", "META")
_MATERIAL_PREFIX = "Toon"  # common.materials.make_toon_material names materials "Toon<key>"


def exporter_version():
    import io_scene_gltf2
    return ".".join(str(part) for part in io_scene_gltf2.bl_info["version"])


def asset_objects(objects=None):
    """The objects that go in the GLB: of ``objects`` (default: the scene), the drawable ones."""
    import bpy
    objects = bpy.context.scene.objects if objects is None else objects
    return [obj for obj in objects if obj.type in EXPORTED_TYPES]


@contextlib.contextmanager
def _gltf_materials(objects):
    """Give each toon material a Principled BSDF in its colour, named after its palette key."""
    changed = []
    materials = {slot.material for obj in objects for slot in obj.material_slots if slot.material}
    for material in sorted(materials, key=lambda m: m.name):
        tree = material.node_tree if material.use_nodes else None
        toon = next((node for node in tree.nodes if node.type == "BSDF_TOON"), None) if tree else None
        output = next((node for node in tree.nodes if node.type == "OUTPUT_MATERIAL"), None) if tree else None
        if toon is None or output is None:
            continue
        principled = tree.nodes.new("ShaderNodeBsdfPrincipled")
        principled.inputs["Base Color"].default_value = toon.inputs["Color"].default_value
        principled.inputs["Roughness"].default_value = 1.0
        principled.inputs["Metallic"].default_value = 0.0
        tree.links.new(principled.outputs["BSDF"], output.inputs["Surface"])
        name = material.name
        if name.startswith(_MATERIAL_PREFIX) and len(name) > len(_MATERIAL_PREFIX):
            material.name = name[len(_MATERIAL_PREFIX):]
        changed.append((material, name, tree, toon, principled, output))
    try:
        yield
    finally:
        for material, name, tree, toon, principled, output in changed:
            tree.links.new(toon.outputs["BSDF"], output.inputs["Surface"])
            tree.nodes.remove(principled)
            material.name = name


def export_glb(objects, path):
    """Write ``objects`` (the drawable ones) to ``path`` as a binary glTF. Raises on failure."""
    import bpy
    objects = asset_objects(objects)
    if not objects:
        raise ValueError("the asset built nothing to export")
    for obj in bpy.context.scene.objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    partial = path + ".partial.glb"
    with _gltf_materials(objects):
        bpy.ops.export_scene.gltf(
            filepath=partial, check_existing=False, export_format="GLB", use_selection=True,
            export_apply=True, export_yup=True, export_cameras=False, export_lights=False,
            export_animations=False, export_normals=True, export_texcoords=False, export_tangents=False,
            export_vertex_color="NONE", export_materials="EXPORT", export_extras=False,
            export_draco_mesh_compression_enable=False)
    os.replace(partial, path)
    return path


def try_export(objects, path):
    """``export_glb``, but a failure is recorded, not raised: the render is still the result.

    Returns the keys ``result.json`` outputs (and ``export.json``) gain: ``model`` (the file name,
    or None), ``model_exporter`` and ``model_error``.
    """
    record = {"model": None, "model_exporter": None, "model_error": None}
    try:
        record["model_exporter"] = exporter_version()
        export_glb(objects, path)
        record["model"] = os.path.basename(path)
        print("Model saved to: {}".format(path))
    except Exception as exc:  # noqa: BLE001 - any failure here must leave the run intact
        record["model_error"] = "{}: {}".format(type(exc).__name__, exc)
        print("Model export failed: {}".format(record["model_error"]))
        with contextlib.suppress(OSError):
            os.remove(path + ".partial.glb")
    return record


def read_json(path):
    """The JSON chunk of a GLB file, as a dict. Raises ValueError if it isn't one."""
    with open(path, "rb") as handle:
        header = handle.read(12)
        if len(header) < 12 or header[:4] != b"glTF":
            raise ValueError("{} is not a GLB file".format(path))
        length, kind = struct.unpack("<II", handle.read(8))
        if kind != 0x4E4F534A:  # "JSON"
            raise ValueError("{}: the first chunk isn't JSON".format(path))
        return json.loads(handle.read(length).decode("utf-8"))
