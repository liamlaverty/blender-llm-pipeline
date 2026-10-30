"""Re-render an experiment's runs with the current harness, so they can be selected and judged fairly.

    BLENDER=scripts/blender-docker python -m research.rerender experiments/<id>

Runs rendered before the camera near-clip fix (29 Oct 2026) have the front of any large asset cut
off in their images. The loops themselves stand: the rewriter only ever saw metrics, which the cut
barely changes. So each affected run's saved ``asset.py`` is rendered again, at its original
quality, projection and angle, into ``runs/<id>-rerendered/``. The original run is never touched.

``experiments/<id>/rerendered.json`` maps each original run directory to its re-render, and
``research.score`` uses the re-render's images and result in its place. Resumable: runs already
in the mapping are skipped.
"""

import argparse
import json
import os
import sys

from harness import framing, runner, runs

from research import REPO_ROOT
from research.layout import RUNS_ROOT
from research.ledger import Ledger

MAPPING = "rerendered.json"


def cut_by_old_camera(result):
    """Whether this run's asset reaches nearer the camera than the old fixed 15 m distance allowed."""
    bounds = (result.get("metrics") or {}).get("bounds")
    if result.get("status") != "ok" or not bounds:
        return False
    distance, _ = framing.camera_range(bounds, (result.get("config") or {}).get("focus_height", 0.0))
    return distance > framing.CAMERA_DISTANCE


def load_mapping(experiment_dir):
    """``{original run dir: re-rendered run dir}``, both relative to the repo; empty if none."""
    path = os.path.join(experiment_dir, MAPPING)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)["runs"]


def _save(experiment_dir, mapping):
    path = os.path.join(experiment_dir, MAPPING)
    with open(path + ".tmp", "w", encoding="utf-8") as handle:
        json.dump({"reason": "camera near-clip fix (29 Oct 2026)", "runs": mapping}, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.replace(path + ".tmp", path)


def default_render(asset_path, runs_root, name, result):
    settings = result.get("render") or {}
    return runner.new_run(asset_path, runs_root, name, samples=settings.get("samples"),
                          projection=settings.get("projection"), azimuth_offset=settings.get("azimuth_offset"),
                          iteration=result.get("iteration"), auto_frame=bool(settings.get("auto_frame")))


def rerender_experiment(experiment_dir, render=default_render, runs_root=RUNS_ROOT, log=print):
    """Re-render every run of the experiment cut by the old camera. Returns the mapping."""
    experiment_id = os.path.basename(os.path.normpath(experiment_dir))
    ledger_path = os.path.join(experiment_dir, "ledger.jsonl")
    if not os.path.isfile(ledger_path):
        raise FileNotFoundError("{} has no ledger.jsonl: is it an experiment directory?".format(experiment_dir))
    mapping = load_mapping(experiment_dir)
    rows = Ledger(ledger_path).rows()
    run_dirs = [row["run_dir"] for row in rows if row["role"] == "event" and row["event"] == "iteration" and row["run_dir"]]
    for run_dir in run_dirs:
        if run_dir in mapping:
            continue
        original = os.path.join(REPO_ROOT, run_dir)
        result = runs.read_result(original)
        if not cut_by_old_camera(result):
            continue
        # runs/<id>/<variant>/<slot>/<asset>/<stamp>  ->  runs/<id>-rerendered/<variant>/<slot>/<asset>/<new stamp>
        variant, slot, asset = os.path.relpath(original, os.path.join(runs_root, experiment_id)).split(os.sep)[:3]
        target_root = os.path.join(runs_root, experiment_id + "-rerendered", variant, slot)
        new_dir = render(os.path.join(original, runs.SOURCE_FILENAME), target_root, asset, result)
        new_result = runs.read_result(str(new_dir))
        mapping[run_dir] = os.path.relpath(str(new_dir), REPO_ROOT)
        _save(experiment_dir, mapping)
        before, after = (result.get("metrics") or {}, new_result.get("metrics") or {})
        log("{} -> {}: {}, coverage {} -> {}".format(run_dir, mapping[run_dir], new_result.get("status"),
                                                     before.get("alpha_coverage"), after.get("alpha_coverage")))
    return mapping


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir", nargs="+")
    args = parser.parse_args(argv)
    for experiment_dir in args.experiment_dir:
        mapping = rerender_experiment(experiment_dir)
        print("{}: {} run(s) re-rendered".format(experiment_dir, len(mapping)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
