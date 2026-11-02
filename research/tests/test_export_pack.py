"""The pack builder: approvals in, sprites and manifest.json out, and every refusal. A fake export stands in for Blender."""

import hashlib
import json
import os
from pathlib import Path

import pytest
from PIL import Image

from harness import export_frame

from research.export import candidates, pack
from research.export.render import SPEC_PATH
from research.tests.test_export_candidates import GEMMA, QWEN, _brief_dir, _experiment

SPEC = export_frame.load_spec(SPEC_PATH)


def fake_export(calls):
    """An ``export`` that writes what the real one would: export.json and every sprite."""
    def export(asset_path, n, name, out_root, spec_path=None):
        calls.append((asset_path, n))
        out_dir = Path(out_root) / name / "x"
        out_dir.mkdir(parents=True)
        sprites = []
        for zoom in SPEC["zooms"]:
            for rotation in range(4):
                file = export_frame.sprite_name(rotation, zoom["tile_px"])
                Image.new("RGBA", (4, 4)).save(out_dir / file)
                sprites.append({"rotation": rotation, "tile_px": zoom["tile_px"], "file": file})
        (out_dir / "export.json").write_text(json.dumps({
            "status": "ok", "spec_hash": export_frame.spec_hash(SPEC), "sprites": sprites, "problems": [],
            "metrics": {"bounds": [[-8, -8, 0], [8, 8, 7.23]]}, "blender_version": "3.6.5", "samples": 32,
            "view_transform": "Filmic"}))
        return str(out_dir)
    return export


@pytest.fixture
def staged(tmp_path):
    brief_dir = _brief_dir(tmp_path)
    qwen, qwen_runs = _experiment(tmp_path, "qwen-exp", QWEN, brief_dir)
    gemma, _ = _experiment(tmp_path, "gemma-exp", GEMMA, brief_dir)
    staging = tmp_path / "staging"
    candidates.build([str(qwen), str(gemma)], str(staging))
    return staging, qwen_runs


def _approvals(tmp_path, *records):
    path = tmp_path / "approvals.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records))
    return str(path)


def _approve(run_dir, **changes):
    record = {"brief_id": "art_deco_house", "decision": "approve", "run_dir": run_dir, "builder": "Qwen",
              "asset_sha256": candidates.asset_sha256(run_dir), "note": "good", "approver": "owner",
              "time": "2026-11-01T10:00:00Z"}
    record.update(changes)
    return record


def fake_models(made, works=True):
    """An ``export_models`` that writes a GLB for each run, as the back-fill would from its blend."""
    def export_models(run_dirs, log=None):
        made.extend(run_dirs)
        if works:
            for run_dir in run_dirs:
                Path(run_dir, "asset.glb").write_bytes(b"glTF from the blend")
        return {run_dir: ("ok", "") if works else ("failed", "couldn't open the blend") for run_dir in run_dirs}
    return export_models


def _build(tmp_path, staging, approvals, calls=None, version="v1", models=None):
    return pack.build(approvals, version, staging_dir=str(staging), packs_dir=str(tmp_path / "packs"),
                      export=fake_export([] if calls is None else calls), log=lambda *a: None,
                      export_models=models or fake_models([]))


def test_a_pack_has_every_sprite_and_a_manifest(tmp_path, staged):
    staging, qwen_runs = staged
    calls = []
    out = Path(_build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0])), calls))
    assert calls and calls[0][1] == 2, "rendered at the brief's 2 × 2 footprint"
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["schema_version"] == 1 and manifest["pack_version"] == "v1"
    assert manifest["spec_hash"] == export_frame.spec_hash(SPEC)
    assert [r["view"] for r in manifest["rotations"]] == ["looking-north", "looking-east", "looking-south", "looking-west"]
    assert manifest["frames"]["2"]["64"]["anchor"] == export_frame.frame(2, SPEC["zooms"][1], SPEC)["anchor"]
    (asset,) = manifest["assets"]
    assert asset["id"] == "art_deco_house" and asset["footprint"] == 2 and asset["height_m"] == 7.23
    names = [name for zooms in asset["sprites"].values() for name in zooms.values()]
    assert len(names) == 12 and all(pack.CONTENT_NAME.match(name) for name in names)
    assert all((out / (name + ".png")).exists() for name in names)
    assert asset["sprites"]["0"]["64"] == "art_deco_house/r0_z64"
    assert asset["provenance"]["run_dir"] == qwen_runs[0] and asset["provenance"]["builder"] == "Qwen"
    assert asset["approval"]["approver"] == "owner" and asset["approval"]["judged"]["Gemma"]["passed"] > 0
    assert not (out / "_renders").exists() and not Path(str(out) + ".building").exists()
    glb = (out / "art_deco_house" / "model.glb").read_bytes()
    assert glb == Path(candidates.REPO_ROOT, qwen_runs[0], "asset.glb").read_bytes(), "the approved run's own GLB"
    assert asset["model"] == {"file": "art_deco_house/model.glb", "sha256": hashlib.sha256(glb).hexdigest(),
                              "axes": "glTF: +Y up, -Z north, metres, origin at the footprint's ground centre"}


def test_a_run_without_a_glb_gets_one_from_its_blend(tmp_path, staged):
    staging, qwen_runs = staged
    Path(candidates.REPO_ROOT, qwen_runs[0], "asset.glb").unlink()
    made = []
    out = Path(_build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0])), models=fake_models(made)))
    assert made == [os.path.join(candidates.REPO_ROOT, qwen_runs[0])]
    assert (out / "art_deco_house" / "model.glb").read_bytes() == b"glTF from the blend"


def test_a_run_whose_glb_cant_be_made_is_refused(tmp_path, staged):
    staging, qwen_runs = staged
    Path(candidates.REPO_ROOT, qwen_runs[0], "asset.glb").unlink()
    with pytest.raises(pack.PackError, match="no GLB, and none could be made from its blend"):
        _build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0])), models=fake_models([], works=False))
    assert not (tmp_path / "packs" / "v1").exists()


def test_a_rejected_brief_ships_nothing(tmp_path, staged):
    staging, _ = staged
    rejected = {"brief_id": "art_deco_house", "decision": "reject", "run_dir": None, "approver": "owner"}
    with pytest.raises(pack.PackError, match="no approved runs"):
        _build(tmp_path, staging, _approvals(tmp_path, rejected))


@pytest.mark.parametrize("change, words", [
    ({"asset_sha256": "0" * 64}, "has changed since it was approved"),
    ({"brief_id": "town_hall"}, "not a brief in the staged review data"),
])
def test_bad_approvals_are_refused_and_leave_nothing(tmp_path, staged, change, words):
    staging, qwen_runs = staged
    with pytest.raises(pack.PackError, match=words):
        _build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0], **change)))
    assert not (tmp_path / "packs" / "v1").exists() and not (tmp_path / "packs" / "v1.building").exists()


def test_only_accepted_runs_and_one_decision_per_brief(tmp_path, staged):
    staging, qwen_runs = staged
    with pytest.raises(pack.PackError, match="wasn't accepted"):
        _build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[1])))
    with pytest.raises(pack.PackError, match="decided more than once"):
        _build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0]), _approve(qwen_runs[0])), version="v2")


def test_a_changed_asset_after_approval_is_refused(tmp_path, staged):
    staging, qwen_runs = staged
    approvals = _approvals(tmp_path, _approve(qwen_runs[0]))
    with open(os.path.join(candidates.REPO_ROOT, qwen_runs[0], "asset.py"), "a") as handle:
        handle.write("# edited after approval\n")
    with pytest.raises(pack.PackError, match="has changed since it was approved"):
        _build(tmp_path, staging, approvals)


def test_a_staged_export_is_reused(tmp_path, staged):
    staging, qwen_runs = staged
    staged_dir = fake_export([])(None, 2, "staged", str(tmp_path / "staged-renders"))
    exports = {qwen_runs[0]: {"dir": os.path.relpath(staged_dir, candidates.REPO_ROOT), "status": "ok",
                              "spec_hash": export_frame.spec_hash(SPEC), "asset_sha256": candidates.asset_sha256(qwen_runs[0]),
                              "n": 2, "problems": [], "preview": None}}
    (staging / candidates.EXPORTS_FILE).write_text(json.dumps(exports))
    calls = []
    _build(tmp_path, staging, _approvals(tmp_path, _approve(qwen_runs[0])), calls)
    assert calls == [], "nothing re-rendered"


def test_a_pack_is_never_overwritten(tmp_path, staged):
    staging, qwen_runs = staged
    approvals = _approvals(tmp_path, _approve(qwen_runs[0]))
    _build(tmp_path, staging, approvals)
    with pytest.raises(pack.PackError, match="never overwritten"):
        _build(tmp_path, staging, approvals)
