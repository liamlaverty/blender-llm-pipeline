"""Stage candidates for review: export-render every accepted run at the game's spec.

    BLENDER=scripts/blender-docker python -m research.export.stage experiments/<a> experiments/<b> [--selected-only] [--set <name>]

Builds the review data (``candidates.py``), then renders each accepted run (or only the selected
ones) with the export render, at the n × n footprint its brief's plot gives, into
``export/staging/renders/``, with a tile-grid ``preview.png``. Each render is recorded in
``export/staging/exports.json`` against its run, the SHA-256 of its ``asset.py`` and the spec's
hash, so a second run skips what's already staged. The review data is rebuilt at the end, so
the page can show the game view. With ``--set <name>``, all of it goes in ``export/staging/<name>/``.
"""

import argparse
import json
import os
import sys

from harness import export_frame

from research import REPO_ROOT
from research.export import candidates, preview
from research.export import render as export_render

RENDERS_DIR = "renders"


def _save(path, exports):
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump(exports, handle, indent=1, sort_keys=True)
        handle.write("\n")
    os.replace(path + ".tmp", path)


def to_stage(data, selected_only=False):
    """``[(brief, builder, run)]``: the accepted runs (or the selected ones) that have a footprint."""
    chosen = []
    for brief in data["briefs"]:
        if not brief["footprint_tiles"]:
            continue
        for builder, entry in zip(data["builders"], brief["builders"]):
            for runs_ in entry["reps"].values():
                for run in runs_:
                    if run["status"] == "accepted" and (run["selected"] or not selected_only):
                        chosen.append((brief, builder, run))
    return chosen


def stage(experiment_dirs, staging_dir=candidates.STAGING_DIR, spec_path=export_render.SPEC_PATH,
          selected_only=False, export=export_render.export, log=print):
    """Export-render what isn't staged yet; return the path of the rebuilt candidates file."""
    data_path = candidates.build(experiment_dirs, staging_dir)
    with open(data_path, encoding="utf-8") as handle:
        data = json.load(handle)
    spec_hash = export_frame.spec_hash(export_frame.load_spec(spec_path))
    exports_path = os.path.join(staging_dir, candidates.EXPORTS_FILE)
    exports = candidates.load_exports(staging_dir)
    todo = to_stage(data, selected_only)
    for number, (brief, builder, run) in enumerate(todo, 1):
        done = exports.get(run["run_dir"])
        if done and done["asset_sha256"] == run["asset_sha256"] and done["spec_hash"] == spec_hash:
            continue
        name = "{}-{}-{}-it{}".format(brief["id"].replace("_", "-"), builder["builder"].lower(), run["loop"].split("/")[1],
                                      run["iteration"])
        out_dir = export(os.path.join(REPO_ROOT, run["run_dir"], "asset.py"), brief["footprint_tiles"], name,
                         out_root=os.path.join(staging_dir, RENDERS_DIR), spec_path=spec_path)
        record = export_render.read_export(out_dir)
        preview_path = preview.compose(out_dir) if record["status"] == "ok" else None
        exports[run["run_dir"]] = {
            "dir": os.path.relpath(out_dir, REPO_ROOT),
            "status": record["status"],
            "problems": record.get("problems") or [],
            "preview": os.path.relpath(preview_path, REPO_ROOT) if preview_path else None,
            "spec_hash": spec_hash,
            "asset_sha256": run["asset_sha256"],
            "n": brief["footprint_tiles"],
        }
        _save(exports_path, exports)
        log("[{}/{}] {}: {}{}".format(number, len(todo), name, record["status"],
                                      " ({})".format("; ".join(record["problems"])) if record.get("problems") else ""))
    return candidates.build(experiment_dirs, staging_dir)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.export.stage", description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir", nargs="+")
    parser.add_argument("--selected-only", action="store_true", help="stage only the selector's choices")
    candidates.add_set_argument(parser)
    args = parser.parse_args(argv)
    path = stage(args.experiment_dir, staging_dir=candidates.staging_dir(args.set_name), selected_only=args.selected_only)
    print("{} rebuilt with the staged exports; open {}".format(os.path.relpath(path, os.getcwd()),
                                                               candidates.review_url(args.set_name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
