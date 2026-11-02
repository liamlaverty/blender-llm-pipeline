"""The GLB every render writes (harness.glb): what's in it, where it sits, and the back-fill from a blend."""

import json
import struct
from pathlib import Path

import pytest

from conftest import FIXTURES_DIR, REPO_ROOT, SMOKE_SAMPLES, runner, runs
from harness import glb, settings
from test_export import export

BACKFILL_SCRIPT = REPO_ROOT / "scripts" / "harness" / "glb_backfill.py"
PALETTE = {"Body": (0.30, 0.47, 0.80, 1.0), "Top": (0.85, 0.72, 0.25, 1.0)}  # tests/fixtures/minimal_asset.py


def _rotate(q, v):
    """Rotate ``v`` by the unit quaternion ``q`` (x, y, z, w)."""
    x, y, z, w = q
    tx, ty, tz = 2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx)


def blender_bounds(document):
    """The scene's bounds in Blender's axes (+Z up, +Y north), from each mesh node's TRS and POSITION."""
    lows, highs = [], []
    for node in document["nodes"]:
        if "mesh" not in node:
            continue
        for primitive in document["meshes"][node["mesh"]]["primitives"]:
            accessor = document["accessors"][primitive["attributes"]["POSITION"]]
            for corner in [(a, b, c) for a in (accessor["min"][0], accessor["max"][0])
                           for b in (accessor["min"][1], accessor["max"][1]) for c in (accessor["min"][2], accessor["max"][2])]:
                scaled = [c * s for c, s in zip(corner, node.get("scale", (1, 1, 1)))]
                x, y, z = [c + t for c, t in zip(_rotate(node.get("rotation", (0, 0, 0, 1)), scaled), node.get("translation", (0, 0, 0)))]
                point = (x, -z, y)  # glTF (+Y up, -Z north) back to Blender
                lows.append(point)
                highs.append(point)
    return [[min(p[i] for p in lows) for i in range(3)], [max(p[i] for p in highs) for i in range(3)]]


@pytest.fixture(scope="module")
def minimal_run(blender_path, tmp_path_factory):
    run_dir = tmp_path_factory.mktemp("glb-run")
    runner.launch(FIXTURES_DIR / "minimal_asset.py", run_dir, samples=SMOKE_SAMPLES, timeout=1800)
    return run_dir


def test_every_render_writes_the_asset_as_a_glb(minimal_run):
    result = runs.read_result(minimal_run)
    assert result["status"] == "ok"
    outputs = result["outputs"]
    assert outputs["model"] == runs.GLB_FILENAME and outputs["model_error"] is None
    assert outputs["model_exporter"].startswith(settings.BLENDER_VERSION.rsplit(".", 1)[0])  # the bundled exporter
    document = glb.read_json(minimal_run / runs.GLB_FILENAME)
    meshes = [node for node in document["nodes"] if "mesh" in node]
    assert sorted(node["name"] for node in meshes) == ["Body", "Top"], "the built objects, nothing else"
    assert len(document["nodes"]) == len(meshes), "no camera, light or focus empty"
    assert "cameras" not in document and "KHR_lights_punctual" not in document.get("extensionsUsed", [])
    colours = {m["name"]: m["pbrMetallicRoughness"]["baseColorFactor"] for m in document["materials"]}
    assert colours.keys() == PALETTE.keys(), "materials named after their palette keys"
    for name, colour in PALETTE.items():
        assert colours[name] == pytest.approx(list(colour), abs=1e-6)
    bounds = blender_bounds(document)
    for got, measured in zip(sum(bounds, []), sum(result["metrics"]["bounds"], [])):
        assert got == pytest.approx(measured, abs=1e-3), (bounds, result["metrics"]["bounds"])


def test_the_blend_keeps_its_toon_materials(minimal_run, blender_path, tmp_path):
    """The GLB is written last, and its glTF materials are undone: the saved blend never sees them."""
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import bpy\n"
        "bpy.ops.wm.open_mainfile(filepath={!r})\n"
        "for m in bpy.data.materials:\n"
        "    if m.users and m.node_tree:\n"
        "        print('MATERIAL', m.name, sorted(n.type for n in m.node_tree.nodes))\n".format(str(minimal_run / runs.BLEND_FILENAME)))
    _, output, _, _, _ = runner.run_blender(str(probe), [], str(tmp_path / "probe.log"), timeout=600)
    lines = sorted(line for line in output.splitlines() if line.startswith("MATERIAL"))
    assert lines == ["MATERIAL ToonBody ['BSDF_TOON', 'OUTPUT_MATERIAL']",
                     "MATERIAL ToonTop ['BSDF_TOON', 'OUTPUT_MATERIAL']"]


def test_an_asset_with_nothing_to_export_still_renders(blender_path, tmp_path):
    runner.launch(FIXTURES_DIR / "empty_asset.py", tmp_path, samples=SMOKE_SAMPLES, timeout=1800)
    result = runs.read_result(tmp_path)
    assert result["status"] == "ok", "a GLB failure never fails the run"
    assert result["outputs"]["model"] is None and "built nothing" in result["outputs"]["model_error"]
    assert not (tmp_path / runs.GLB_FILENAME).exists() and not list(tmp_path.glob("*.partial.glb"))


def test_the_export_render_writes_one_too(blender_path, tmp_path):
    record = export("export_slab_16m.py", 2, tmp_path / "export")
    assert record["status"] == "ok" and record["model"] == runs.GLB_FILENAME
    document = glb.read_json(tmp_path / "export" / runs.GLB_FILENAME)
    assert blender_bounds(document) == [pytest.approx([-8, -8, 0], abs=1e-3), pytest.approx([8, 8, 0.04], abs=1e-3)]


def test_the_backfill_rebuilds_the_same_glb_from_the_blend(minimal_run, blender_path, tmp_path):
    original = (minimal_run / runs.GLB_FILENAME).read_bytes()
    copy = tmp_path / "old-run"
    copy.mkdir()
    (copy / runs.BLEND_FILENAME).write_bytes((minimal_run / runs.BLEND_FILENAME).read_bytes())
    listing = tmp_path / "runs.txt"
    listing.write_text("{}\n{}\n".format(copy, tmp_path / "missing"))
    _, output, _, _, _ = runner.run_blender(str(BACKFILL_SCRIPT), ["--list", str(listing)], str(tmp_path / "backfill.log"),
                                            timeout=600)
    reports = [line for line in output.splitlines() if line.startswith("GLB ")]
    assert reports[0].startswith("GLB ok {}".format(copy)), output[-2000:]
    assert reports[1].startswith("GLB failed {} no asset.blend".format(tmp_path / "missing"))
    rebuilt = (copy / runs.GLB_FILENAME).read_bytes()
    assert glb.read_json(copy / runs.GLB_FILENAME) == glb.read_json(minimal_run / runs.GLB_FILENAME)
    assert rebuilt == original, "the same scene gives the same bytes"
