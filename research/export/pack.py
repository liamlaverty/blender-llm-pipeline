"""Build a pack for the game from a person's approvals: separate PNGs and ``manifest.json``.

    BLENDER=scripts/blender-docker python -m research.export.pack --approvals approvals.jsonl [--version 2026-11-01] [--set <name>]

``approvals.jsonl`` comes from the review page's "Export" (``review.html``); nothing else writes
one. Each approved run must still be in the staged review data (``export/staging/``, or
``export/staging/<name>/`` for a set staged with ``--set <name>``), and its
``asset.py`` must be byte-for-byte what was approved (SHA-256), or the pack is refused. Rejected
briefs ship nothing.

Each approved asset is exported at the game's spec, reusing its staged render when the asset and
spec match, and rendering afresh otherwise. The pack is ``export/<version>/``:

    manifest.json
    <asset id>/r<rotation>_z<tile px>.png       e.g. small_fire_station/r0_z64.png
    <asset id>/model.glb                        the approved run's GLB (harness.glb)

Names use lower-case letters, digits, ``_`` and ``/`` only, so they're safe as MonoGame content
names (the path without ``.png``). The pack is built in a temporary directory and renamed into
place only when every asset has exported, so a refused pack leaves nothing behind. A run
rendered before GLBs gets one from its saved blend first (``backfill_glb``).
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sys

from harness import export_frame, glb, runs as harness_runs

from research import REPO_ROOT
from research.export import backfill_glb, candidates
from research.export import render as export_render

PACKS_DIR = os.path.join(REPO_ROOT, "export")
MANIFEST_FILE = "manifest.json"
MODEL_FILE = "model.glb"
SCHEMA_VERSION = 1
CONTENT_NAME = re.compile(r"^[a-z0-9_]+(/[a-z0-9_]+)*$")


class PackError(Exception):
    """The approvals can't be packed as they stand; ``problems`` lists every reason."""

    def __init__(self, problems):
        self.problems = problems
        super().__init__("\n".join(problems))


def read_approvals(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _runs_by_dir(data):
    found = {}
    for brief in data["briefs"]:
        for builder, entry in zip(data["builders"], brief["builders"]):
            for runs_ in entry["reps"].values():
                for run in runs_:
                    found[run["run_dir"]] = (brief, builder, run)
    return found


def plan(approvals, data):
    """``[(record, brief, builder, run)]`` for every approval, or raise PackError naming each problem."""
    runs_ = _runs_by_dir(data)
    briefs = {brief["id"] for brief in data["briefs"]}
    chosen, problems, seen = [], [], set()
    for record in approvals:
        brief_id = record.get("brief_id")
        if brief_id not in briefs:
            problems.append("{}: not a brief in the staged review data".format(brief_id))
            continue
        if brief_id in seen:
            problems.append("{}: decided more than once".format(brief_id))
            continue
        seen.add(brief_id)
        if record.get("decision") != "approve":
            continue
        found = runs_.get(record.get("run_dir"))
        if not found or found[0]["id"] != brief_id:
            problems.append("{}: approved run {} isn't one of its runs".format(brief_id, record.get("run_dir")))
            continue
        brief, builder, run = found
        if run["status"] != "accepted":
            problems.append("{}: approved run {} wasn't accepted ({})".format(brief_id, run["run_dir"], run["status"]))
            continue
        current = candidates.asset_sha256(run["run_dir"])
        if current != record.get("asset_sha256"):
            problems.append("{}: {}/asset.py has changed since it was approved".format(brief_id, run["run_dir"]))
            continue
        if not CONTENT_NAME.match(brief_id):
            problems.append("{}: not a safe content name".format(brief_id))
            continue
        chosen.append((record, brief, builder, run))
    if problems:
        raise PackError(problems)
    return chosen


def _judged(run):
    return {judge: {"passed": sum(v["verdict"] == "pass" for v in j["verdicts"]), "total": len(j["verdicts"]),
                    "prompt_version": j["prompt_version"]} for judge, j in sorted(run["judgements"].items())}


def build(approvals_path, version, staging_dir=candidates.STAGING_DIR, packs_dir=PACKS_DIR,
          spec_path=export_render.SPEC_PATH, export=export_render.export, now=None, log=print,
          export_models=backfill_glb.export_from_blends):
    """Build ``<packs_dir>/<version>/``; return its path. Raises PackError if anything can't ship."""
    out_dir = os.path.join(packs_dir, version)
    if os.path.exists(out_dir):
        raise PackError(["{} already exists: packs are never overwritten; pick a new --version".format(out_dir)])
    with open(os.path.join(staging_dir, candidates.CANDIDATES_FILE), encoding="utf-8") as handle:
        data = json.load(handle)
    chosen = plan(read_approvals(approvals_path), data)
    if not chosen:
        raise PackError(["no approved runs to pack"])
    spec = export_frame.load_spec(spec_path)
    spec_hash = export_frame.spec_hash(spec)
    exports = candidates.load_exports(staging_dir)

    building = out_dir + ".building"
    shutil.rmtree(building, ignore_errors=True)
    os.makedirs(building)
    assets, problems, footprints = [], [], set()
    try:
        for record, brief, builder, run in sorted(chosen, key=lambda item: item[1]["id"]):
            n = brief["footprint_tiles"]
            staged = exports.get(run["run_dir"])
            if (staged and staged["status"] == "ok" and staged["spec_hash"] == spec_hash
                    and staged["asset_sha256"] == run["asset_sha256"] and staged["n"] == n):
                export_dir = os.path.join(REPO_ROOT, staged["dir"])
                how = "staged"
            else:
                export_dir = export(os.path.join(REPO_ROOT, run["run_dir"], "asset.py"), n, brief["id"].replace("_", "-"),
                                    out_root=os.path.join(building, "_renders"), spec_path=spec_path)
                how = "rendered"
            result = export_render.read_export(export_dir)
            if result["status"] != "ok" or result.get("spec_hash") != spec_hash:
                problems.append("{}: export {} ({})".format(brief["id"], result["status"], "; ".join(result.get("problems") or [])))
                continue
            model_source = os.path.join(REPO_ROOT, run["run_dir"], harness_runs.GLB_FILENAME)
            if not os.path.exists(model_source):
                status, detail = export_models([os.path.join(REPO_ROOT, run["run_dir"])], log=log).get(
                    os.path.join(REPO_ROOT, run["run_dir"]), ("failed", "no report"))
                if not os.path.exists(model_source):
                    problems.append("{}: no GLB, and none could be made from its blend ({})".format(brief["id"], detail))
                    continue
            os.makedirs(os.path.join(building, brief["id"]))
            model_path = os.path.join(building, brief["id"], MODEL_FILE)
            shutil.copyfile(model_source, model_path)
            with open(model_path, "rb") as handle:
                model_sha256 = hashlib.sha256(handle.read()).hexdigest()
            sprites = {}
            for sprite in result["sprites"]:
                shutil.copyfile(os.path.join(export_dir, sprite["file"]), os.path.join(building, brief["id"], sprite["file"]))
                name = "{}/{}".format(brief["id"], os.path.splitext(sprite["file"])[0])
                sprites.setdefault(str(sprite["rotation"]), {})[str(sprite["tile_px"])] = name
            footprints.add(n)
            assets.append({
                "id": brief["id"],
                "title": brief["title"],
                "footprint": n,
                "height_m": round(result["metrics"]["bounds"][1][2], 2),
                "sprites": sprites,
                "model": {"file": "{}/{}".format(brief["id"], MODEL_FILE), "sha256": model_sha256, "axes": glb.AXES},
                "provenance": {
                    "builder": builder["builder"], "model": builder["model"], "experiment": builder["experiment"],
                    "loop": run["loop"], "iteration": run["iteration"], "run_dir": run["run_dir"],
                    "asset_sha256": run["asset_sha256"], "blender_version": result["blender_version"],
                    "samples": result["samples"], "view_transform": result["view_transform"],
                },
                "approval": {"approver": record.get("approver"), "time": record.get("time"), "note": record.get("note", ""),
                             "judged": _judged(run)},
            })
            log("{}: {} ({} build, {} it {})".format(brief["id"], how, builder["builder"], run["loop"].split("/")[1], run["iteration"]))
        if problems:
            raise PackError(problems)
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "pack_version": version,
            "created": (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds"),
            "spec": spec,
            "spec_hash": spec_hash,
            "rotations": [{"index": i, "view": "looking-{}".format(name)} for i, name in enumerate(spec["rotations"])],
            "frames": {str(n): {str(zoom["tile_px"]): {k: export_frame.frame(n, zoom, spec)[k] for k in ("canvas", "anchor", "ppm")}
                                for zoom in spec["zooms"]} for n in sorted(footprints)},
            "assets": assets,
        }
        with open(os.path.join(building, MANIFEST_FILE), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, indent=2, sort_keys=True, ensure_ascii=False)
            handle.write("\n")
        shutil.rmtree(os.path.join(building, "_renders"), ignore_errors=True)
        os.replace(building, out_dir)
    except BaseException:
        shutil.rmtree(building, ignore_errors=True)
        raise
    return out_dir


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.export.pack", description=__doc__.splitlines()[0])
    parser.add_argument("--approvals", required=True, help="approvals.jsonl, exported from the review page")
    parser.add_argument("--version", default=datetime.datetime.now().strftime("%Y-%m-%d-%H%M"),
                        help="the pack's version and directory name (default: now)")
    candidates.add_set_argument(parser)
    args = parser.parse_args(argv)
    try:
        path = build(args.approvals, args.version, staging_dir=candidates.staging_dir(args.set_name))
    except PackError as exc:
        for problem in exc.problems:
            print("refused  " + problem)
        return 1
    print("{} ({})".format(os.path.relpath(path, os.getcwd()), MANIFEST_FILE))
    return 0


if __name__ == "__main__":
    sys.exit(main())
