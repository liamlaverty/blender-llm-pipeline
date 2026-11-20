"""The review data (research/export/candidates.py) and the review page's helpers. No Blender, no models."""

import json
import math
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from research import REPO_ROOT, RESEARCH_DIR, briefs as briefs_module, rubric
from research.export import candidates
from research.ledger import Ledger

BRIEFS = Path(REPO_ROOT) / "research" / "briefs" / "small-town-briefs"
QWEN, GEMMA = "qwen/qwen3.8-27b", "google/gemma-4-26b-a4b-qat"
INSIDE = [[-8.0, -8.0, 0.0], [8.0, 8.0, 7.2]]
OUTSIDE = [[-8.0, -8.5, 0.0], [8.0, 8.0, 7.2]]


def _brief_dir(tmp_path):
    directory = tmp_path / "briefs"
    directory.mkdir()
    shutil.copy(BRIEFS / "art_deco_house.md", directory)
    shutil.copy(BRIEFS / "_set.json", directory)
    return directory


def _run(tmp_path, name, status, bounds=INSIDE, coverage=0.3):
    run_dir = tmp_path / "runs" / name
    run_dir.mkdir(parents=True)
    result = {"status": status, "traceback": None if status == "ok" else "Traceback\nValueError: bevel too large",
              "metrics": None if status != "ok" else {"alpha_coverage": coverage, "clipped": False,
                                                        "bbox": [16.0, 16.0, 7.2], "bounds": bounds}}
    (run_dir / "result.json").write_text(json.dumps(result))
    (run_dir / "asset.py").write_text("# {}\n".format(name))
    if status == "ok":
        for direction in ("north", "east", "south", "west"):
            (run_dir / "looking-{}".format(direction)).mkdir()
            Image.new("RGBA", (4, 3)).save(run_dir / "looking-{}".format(direction) / "dimetric.png")
        (run_dir / "asset.glb").write_bytes(b"glTF " + name.encode())
        Image.new("RGBA", (8, 6)).save(run_dir / "all-directions.png")
    return os.path.relpath(run_dir, REPO_ROOT)


def _experiment(tmp_path, name, builder, brief_dir, **config):
    """One loop of art_deco_house: an accepted run, a run outside the plot, and a build error."""
    experiment = tmp_path / name
    (experiment / "judgements").mkdir(parents=True)
    (experiment / "config.json").write_text(json.dumps(
        {"models": {"rewriter": {"model": builder}}, "brief_dir": str(brief_dir), **config}))
    ledger = Ledger(experiment / "ledger.jsonl")
    loop = "B/rep-1/art_deco_house"
    statuses = [("ok", INSIDE), ("ok", OUTSIDE), ("build_error", None)]
    run_dirs = [_run(tmp_path, "{}-{}".format(name, i), status, bounds or INSIDE) for i, (status, bounds) in enumerate(statuses, 1)]
    ledger.event(loop, "loop_started")
    for index, (run_dir, (status, _)) in enumerate(zip(run_dirs, statuses), 1):
        ledger.event(loop, "iteration", iteration=index, run_dir=run_dir, status=status)
    ledger.event(loop, "loop_finished")
    (experiment / "selections.jsonl").write_text(json.dumps({"loop": loop, "model": builder, "prompt_version": "v2",
                                                             "selected_run": run_dirs[0]}) + "\n")
    criteria = rubric.criteria(briefs_module.parse(str(brief_dir / "art_deco_house.md")))
    rows = []
    for judge, verdict in ((GEMMA, "pass"), (QWEN, "fail")):
        rows.append({"run_dir": run_dirs[0], "model": judge, "prompt_version": "v5", "roles": ["selected"],
                     "verdicts": [{"criterion": c.key, "verdict": verdict, "evidence": "e", "source": judge} for c in criteria]})
    rows[0].update(prompt_version="v6", accept={"verdict": "yes", "reason": "finished", "source": GEMMA})
    (experiment / "judgements" / "absolute.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return experiment, run_dirs


def test_candidates_gather_both_builders_runs_statuses_and_judgements(tmp_path):
    brief_dir = _brief_dir(tmp_path)
    qwen, qwen_runs = _experiment(tmp_path, "qwen-exp", QWEN, brief_dir)
    gemma, _ = _experiment(tmp_path, "gemma-exp", GEMMA, brief_dir)
    data = json.loads(Path(candidates.build([str(qwen), str(gemma)], str(tmp_path / "staging"))).read_text())
    assert [b["builder"] for b in data["builders"]] == ["Qwen", "Gemma"]
    (brief,) = data["briefs"]
    assert brief["id"] == "art_deco_house" and brief["footprint_tiles"] == 2 and brief["plot"] == [16.0, 16.0]
    runs = brief["builders"][0]["reps"]["rep-1"]
    assert [r["status"] for r in runs] == ["accepted", "outside_plot", "build_error"]
    assert runs[1]["reason"] == "0.5 m past the south edge"
    assert runs[2]["reason"] == "ValueError: bevel too large" and runs[2]["views"] == {}
    assert [r["selected"] for r in runs] == [True, False, False]
    assert runs[0]["views"]["south"] == os.path.join(qwen_runs[0], "looking-south", "dimetric.png")
    assert runs[0]["overview"] == os.path.join(qwen_runs[0], "all-directions.png") and runs[2]["overview"] is None
    assert sorted(runs[0]["judgements"]) == ["Gemma", "Qwen"] and runs[1]["judgements"] == {}
    assert len(runs[0]["asset_sha256"]) == 64 and runs[0]["export"] is None
    assert runs[0]["model"] == os.path.join(qwen_runs[0], "asset.glb") and runs[2]["model"] is None


def test_experiments_with_one_model_are_told_apart_and_only_their_briefs_are_listed(tmp_path):
    brief_dir = _brief_dir(tmp_path)
    shutil.copy(BRIEFS / "brick_warehouse.md", brief_dir)
    critic, _ = _experiment(tmp_path, "critic-exp", GEMMA, brief_dir, variants=["D"], briefs=["art_deco_house"])
    control, _ = _experiment(tmp_path, "control-exp", GEMMA, brief_dir, variants=["B"], briefs=["art_deco_house"])
    data = json.loads(Path(candidates.build([str(critic), str(control)], str(tmp_path / "staging"))).read_text())
    assert [b["builder"] for b in data["builders"]] == ["Gemma D", "Gemma B"]
    assert [b["id"] for b in data["briefs"]] == ["art_deco_house"], "brick_warehouse wasn't run"

    thinking, _ = _experiment(tmp_path, "thinking-exp", GEMMA, brief_dir, variants=["D"], briefs=["art_deco_house"],
                              models={"rewriter": {"model": GEMMA, "thinking": "adaptive"}})
    data = json.loads(Path(candidates.build([str(critic), str(control), str(thinking)],
                                            str(tmp_path / "staging"))).read_text())
    assert [b["builder"] for b in data["builders"]] == ["Gemma D", "Gemma B", "Gemma D thinking"]

    longer, _ = _experiment(tmp_path, "longer-exp", GEMMA, brief_dir, variants=["D"], briefs=["art_deco_house"],
                            iterations=60, models={"rewriter": {"model": GEMMA, "thinking": "adaptive"}})
    (thinking / "config.json").write_text(json.dumps(dict(json.loads((thinking / "config.json").read_text()), iterations=10)))
    data = json.loads(Path(candidates.build([str(thinking), str(longer)], str(tmp_path / "staging"))).read_text())
    assert [b["builder"] for b in data["builders"]] == ["Gemma D thinking 10 it", "Gemma D thinking 60 it"]

    whole_set, _ = _experiment(tmp_path, "whole-set-exp", QWEN, brief_dir, variants=["B"], briefs="all")
    data = json.loads(Path(candidates.build([str(critic), str(whole_set)], str(tmp_path / "staging"))).read_text())
    assert [b["builder"] for b in data["builders"]] == ["Gemma", "Qwen"], "different models keep their plain names"
    assert [b["id"] for b in data["briefs"]] == ["art_deco_house", "brick_warehouse"]


def test_a_slot_a_retry_replaced_is_listed_apart(tmp_path):
    experiment, first_runs = _experiment(tmp_path, "gemma-exp", GEMMA, _brief_dir(tmp_path))
    ledger = Ledger(experiment / "ledger.jsonl")
    cell, retry = "B/rep-1/art_deco_house", "B/rep-1-retry-1/art_deco_house"
    retry_run = _run(tmp_path, "gemma-exp-retry", "ok")
    ledger.event(cell, "loop_started", cell=cell, slot="rep-1")
    ledger.event(retry, "loop_started", cell=cell, slot="rep-1-retry-1")
    ledger.event(retry, "iteration", iteration=1, run_dir=retry_run, status="ok")
    data = json.loads(Path(candidates.build([str(experiment)], str(tmp_path / "staging"))).read_text())
    reps = data["briefs"][0]["builders"][0]["reps"]
    assert [r["run_dir"] for r in reps["rep-1"]] == [retry_run]
    assert [r["run_dir"] for r in reps["rep-1 (abandoned)"]] == first_runs


def test_candidates_refuse_experiments_on_different_brief_sets(tmp_path):
    qwen, _ = _experiment(tmp_path, "qwen-exp", QWEN, _brief_dir(tmp_path))
    other = tmp_path / "other"
    shutil.copytree(tmp_path / "briefs", other)
    gemma, _ = _experiment(tmp_path, "gemma-exp", GEMMA, other)
    with pytest.raises(ValueError, match="different brief directories"):
        candidates.build([str(qwen), str(gemma)], str(tmp_path / "staging"))


def test_each_named_set_has_its_own_staging_directory(tmp_path, monkeypatch):
    assert candidates.staging_dir() == candidates.STAGING_DIR, "no set keeps the original place"
    assert candidates.staging_dir("scotcity-01") == os.path.join(candidates.STAGING_DIR, "scotcity-01")
    for bad in ("renders", "../elsewhere", "Scotcity", "a/b", ""):
        with pytest.raises(ValueError):
            candidates.staging_dir(bad)
    assert candidates.review_url("scotcity-01").endswith("review.html?set=scotcity-01")

    brief_dir = _brief_dir(tmp_path)
    qwen, _ = _experiment(tmp_path, "qwen-exp", QWEN, brief_dir)
    monkeypatch.setattr(candidates, "STAGING_DIR", str(tmp_path / "staging"))
    assert candidates.main([str(qwen), "--set", "old-town"]) == 0
    assert (tmp_path / "staging" / "old-town" / candidates.CANDIDATES_FILE).exists()
    assert not (tmp_path / "staging" / candidates.CANDIDATES_FILE).exists()


def test_model_names():
    assert candidates.model_name(QWEN) == "Qwen" and candidates.model_name(GEMMA) == "Gemma"
    assert candidates.model_name("claude-opus-5-5") == "Claude"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run review.js")
def test_the_review_pages_helpers(tmp_path):
    brief_dir = _brief_dir(tmp_path)
    qwen, qwen_runs = _experiment(tmp_path, "qwen-exp", QWEN, brief_dir)
    gemma, _ = _experiment(tmp_path, "gemma-exp", GEMMA, brief_dir)
    data = Path(candidates.build([str(qwen), str(gemma)], str(tmp_path / "staging"))).read_text()
    output = subprocess.run(["node", os.path.join(RESEARCH_DIR, "tests", "review_js_check.mjs"), data],
                            capture_output=True, text=True, check=True).stdout
    result = json.loads(output)
    assert result["judges"] == ["Gemma", "Qwen"]
    assert result["groups"] == ["accepted", "outside_plot", "too_tall", "framing", "error", "error"]
    assert result["stats"][0] == {"runs": 3, "accepted": 1, "outside": 1, "tall": 0, "framing": 0, "errors": 1, "selected": 1}
    assert result["focus"][0] == qwen_runs[0], "the selected run is in view first"
    assert result["columns"] == [[0, "Gemma"], [0, "Qwen"], [1, "Gemma"], [1, "Qwen"]]
    assert result["first_row"] == ["pass", "fail", "pass", "fail"]
    total = len(json.loads(data)["briefs"][0]["criteria"])
    assert result["totals"] == [{"passed": total, "total": total}, {"passed": 0, "total": total}] * 2
    accept = {"verdict": "yes", "reason": "finished", "source": GEMMA}
    assert result["accepts"] == [accept, None, accept, None], "Gemma's v6 judgement answered; Qwen's v5 one didn't"
    assert result["pass_count"] == {"passed": 1, "total": 2}
    (approval,) = [json.loads(line) for line in result["exported"].splitlines()]
    assert approval == {"brief_id": "art_deco_house", "decision": "approve", "run_dir": qwen_runs[0], "builder": "Qwen",
                        "experiment": "qwen-exp", "loop": "B/rep-1/art_deco_house", "iteration": 1,
                        "asset_sha256": candidates.asset_sha256(qwen_runs[0]), "note": "chunky and clear",
                        "time": "2026-11-01T10:00:00.000Z", "approver": "owner"}
    assert result["counts"] == {"imported": 1, "skipped": 2} and result["reloaded_export"] == result["exported"]
    assert json.loads(result["rejected"])["decision"] == "reject" and json.loads(result["rejected"])["run_dir"] is None
    assert result["can_approve"] == [True, False, False], "only accepted runs whose export isn't rejected"
    assert result["show"] == ["views", "game", "model"]
    assert result["styles"] == ["all", "north", "east", "south", "west"]
    assert result["thumbs"] == [{"path": "o.png", "alt": "all four views"}, {"path": "e.png", "alt": "looking east"},
                                {"path": "s.png", "alt": "looking south"}, None, None], \
        "the sheet, else south for older data; nothing for a view that wasn't rendered"
    viewer = result["viewer"]
    spec = json.loads((Path(REPO_ROOT) / "research" / "export" / "game-spec.json").read_text())
    e = math.radians(spec["elevation_deg"])
    for rotation, (name, camera) in enumerate(zip(spec["rotations"], viewer["camera"])):
        # As harness/export.py aims it, in Blender axes, then to glTF's (x, z, -y).
        a = math.radians({"north": 0, "west": 90, "south": 180, "east": 270}[name] + spec["azimuth_offset_deg"])
        blender = (math.cos(e) * math.sin(a), -math.cos(e) * math.cos(a), math.sin(e))
        assert camera == pytest.approx([blender[0], blender[2], -blender[1]], abs=1e-9), rotation
    assert viewer["camera"][0][2] > 0, "rotation 0 looks north, from the south (glTF +Z)"
    assert viewer["axes"] == [1, 3, -2]
    assert viewer["cells"] == [4, 3], "the footprint and a ring of neighbours"
    xs = sorted({line[0][0] for line in viewer["grid"] if line[0][0] == line[1][0]})
    assert xs == [-16, -8, 0, 8, 16] and len(viewer["grid"]) == 10
    assert viewer["south"] == [0, 0, 12], "half a tile south of a 2 × 2 footprint's edge"
    assert viewer["texels"] == [115, 255] and viewer["ortho"] == pytest.approx([10 * 4 / 3, 10])
    assert result["sets"] == {
        "default": [None, "/export/staging/candidates.json", "builder-review.v1", "approvals.jsonl"],
        "named": ["old-town", "/export/staging/old-town/candidates.json", "builder-review.v1:old-town",
                  "approvals-old-town.jsonl"],
        "bad": [True, True, True]}
