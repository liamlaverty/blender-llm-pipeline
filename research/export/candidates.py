"""Gather finished experiments into one file for the review page: every run of every brief, side by side.

    python -m research.export.candidates experiments/local-qwen-game-small-town experiments/local-gemma-game-small-town

Writes ``export/staging/candidates.json``, which ``research/export/review.html`` reads; with
``--set <name>``, ``export/staging/<name>/candidates.json``, which the page opens with
``?set=<name>``, so each brief set keeps its own review data and approvals. Only the briefs the
experiments ran are listed: every brief in the directory, unless each config names its briefs. For
each brief, and each experiment (named after its rewriter model, plus its variants, then
"thinking", then its iterations per loop, as far as that's needed to tell experiments apart), it
records:
- every iteration's run: its status (accepted, outside the plot, framing, or the build error), its
  four views and the sheet of all four (the page's thumbnail), its measured size and the SHA-256 of
  its ``asset.py``. A slot a retry replaced is
  listed apart, as e.g. "rep-1 (abandoned)";
- which run the selector chose in each repetition;
- every judge's verdicts on the runs that were judged, and its answer to "would you accept this as
  finished?" where its prompt asked (v6 on);
- the run's game-scale export, if ``research.export.stage`` made one (``exports.json``).
- the run's ``asset.glb``, if it has one, for the page's 3D view.

Images aren't copied: the page loads them from ``runs/`` through the same local server, so
start it from the repo root (``python -m http.server 8000``). The experiments must use the same
brief directory.
"""

import argparse
import collections
import hashlib
import json
import os
import re
import sys

from harness import runs

from research import REPO_ROOT, briefs as briefs_module, checks, config as config_module, feedback, images, rubric
from research.ledger import Ledger

STAGING_DIR = os.path.join(REPO_ROOT, "export", "staging")
CANDIDATES_FILE = "candidates.json"
EXPORTS_FILE = "exports.json"  # run_dir -> its staged export (research.export.stage)
SET_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
RESERVED_SET_NAMES = {"renders"}  # research.export.stage's renders sit beside the default set's data


def staging_dir(set_name=None):
    """``export/staging/``, or ``export/staging/<set_name>/`` for a named set (``--set``, the page's ``?set=``)."""
    if set_name is None:
        return STAGING_DIR
    if not SET_NAME.match(set_name) or set_name in RESERVED_SET_NAMES:
        raise ValueError("a set name is lower-case letters, digits, '-' and '_', and not {}: {!r}".format(
            " or ".join(sorted(RESERVED_SET_NAMES)), set_name))
    return os.path.join(STAGING_DIR, set_name)


def review_url(set_name=None):
    return "http://localhost:8000/research/export/review.html" + ("?set=" + set_name if set_name else "")


def add_set_argument(parser):
    parser.add_argument("--set", dest="set_name", metavar="NAME",
                        help="keep this set's review data in export/staging/NAME/ (the page's ?set=NAME)")


def model_name(model):
    """``qwen/qwen3.8-27b`` → ``Qwen``: a short label for the page."""
    return model.split("/")[-1].split("-")[0].split(".")[0].rstrip("0123456789").capitalize()


def _relative(path):
    return os.path.relpath(os.path.abspath(path), REPO_ROOT)


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def run_status(result, brief):
    """``(status, reason)``: accepted, outside_plot, too_tall, framing, or the harness status for a failed render."""
    if result.get("status") != "ok":
        lines = (result.get("traceback") or "").strip().splitlines()
        return result.get("status") or "unknown", lines[-1][:240] if lines else ""
    reason = checks.rejection(result, brief)
    metrics = result.get("metrics") or {}
    if reason == "framing":
        return "framing", "coverage {}, clipped {}".format(metrics.get("alpha_coverage"), metrics.get("clipped"))
    if reason == "outside_plot":
        plot = briefs_module.footprint(brief)
        return "outside_plot", "; ".join(feedback.plot_overflow(plot, metrics.get("bounds")))
    if reason == "too_tall":
        return "too_tall", "{:.2g} m over the {:g} m height limit".format(
            checks.height_overflow(brief, metrics.get("bounds")), brief.max_height)
    return "accepted", ""


def asset_sha256(run_dir):
    """SHA-256 of a run's ``asset.py``: what an approval is tied to, so a changed file can't ship."""
    with open(os.path.join(REPO_ROOT, run_dir, runs.SOURCE_FILENAME), "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def load_exports(staging_dir=STAGING_DIR):
    path = os.path.join(staging_dir, EXPORTS_FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _views(run_dir):
    try:
        paths = images.view_paths(os.path.join(REPO_ROOT, run_dir))
    except FileNotFoundError:
        return {}
    return {direction: _relative(path) for direction, path in paths.items()}


def _overview(run_dir):
    """The run's four views on one sheet (``all-directions.png``), if it has one: the page's thumbnail."""
    path = os.path.join(run_dir, runs.SHEET_FILENAME)
    return path if os.path.exists(os.path.join(REPO_ROOT, path)) else None


def _model(run_dir):
    """The run's GLB, if it has one (every render since export-18.0, or ``backfill_glb``)."""
    path = os.path.join(run_dir, runs.GLB_FILENAME)
    return path if os.path.exists(os.path.join(REPO_ROOT, path)) else None


def experiment_entries(experiment_dir, brief_dir, exports=None):
    """``(builder, {brief_id: {rep: [run, …]}})`` for one experiment."""
    exports = exports or {}
    with open(os.path.join(experiment_dir, "config.json"), encoding="utf-8") as handle:
        config = json.load(handle)
    builder_model = config["models"]["rewriter"]["model"]
    briefs = {brief.id: brief for brief in briefs_module.load_all(brief_dir)}
    # The selector of a mirrored run is the builder's own model; otherwise take the latest selection.
    selections = {}
    for row in _read_jsonl(os.path.join(experiment_dir, "selections.jsonl")):
        if row["loop"] not in selections or row["model"] == builder_model:
            selections[row["loop"]] = row
    judged = collections.defaultdict(dict)  # run_dir -> judge -> judgement
    for row in _read_jsonl(os.path.join(experiment_dir, "judgements", "absolute.jsonl")):
        judged[row["run_dir"]][model_name(row["model"])] = {
            "prompt_version": row["prompt_version"], "roles": row.get("roles", []),
            "verdicts": [{"criterion": v["criterion"], "verdict": v["verdict"], "evidence": v["evidence"],
                          "measured": v.get("source") == "measured"} for v in row["verdicts"]],
            "accept": row.get("accept")}  # from judge prompt v6: would it accept the run as finished

    loops = collections.defaultdict(lambda: collections.defaultdict(list))
    rows = Ledger(os.path.join(experiment_dir, "ledger.jsonl")).rows()
    abandoned = _abandoned_loops(rows)
    for row in rows:
        if row.get("event") != "iteration" or not row.get("run_dir"):
            continue
        brief_id = row["loop"].split("/")[-1]
        rep = row["loop"].split("/")[1].split("-retry")[0] + (" (abandoned)" if row["loop"] in abandoned else "")
        result = runs.read_result(os.path.join(REPO_ROOT, row["run_dir"]))
        status, reason = run_status(result, briefs[brief_id])
        selection = selections.get(row["loop"]) or {}
        loops[brief_id][rep].append({
            "loop": row["loop"],
            "iteration": row["iteration"],
            "run_dir": row["run_dir"],
            "status": status,
            "reason": reason,
            "selected": selection.get("selected_run") == row["run_dir"],
            "size": (result.get("metrics") or {}).get("bbox"),
            "views": _views(row["run_dir"]) if result.get("status") == "ok" else {},
            "overview": _overview(row["run_dir"]) if result.get("status") == "ok" else None,
            "judgements": judged.get(row["run_dir"], {}),
            "asset_sha256": asset_sha256(row["run_dir"]),
            "export": exports.get(row["run_dir"]),
            "model": _model(row["run_dir"]),
        })
    return {"experiment": os.path.basename(os.path.normpath(experiment_dir)), "model": builder_model,
            "builder": model_name(builder_model)}, loops


def _abandoned_loops(rows):
    """Loop keys a retry replaced: only a cell's latest slot counts (``research.experiment``)."""
    latest, cells = {}, {}
    for row in rows:
        cell = (row.get("detail") or {}).get("cell")
        if row.get("event") == "loop_started" and cell:
            latest[cell] = row["loop"]
            cells[row["loop"]] = cell
    return {loop for loop, cell in cells.items() if latest[cell] != loop}


def _briefs_run(configs):
    """The brief ids the experiments ran, or None when any of them ran a whole set ("all" or a split)."""
    named = set()
    for config in configs:
        if not isinstance(config.get("briefs"), list):
            return None
        named.update(config["briefs"])
    return named


def _distinguish(builders, configs):
    """Tell apart experiments with the same rewriter model: by variants ("Gemma D", "Gemma B"), then by
    thinking, then by iterations per loop ("Gemma D thinking 60 it")."""
    def thinking(config):
        return ((config.get("models") or {}).get("rewriter") or {}).get("thinking") == "adaptive"

    for suffix in (lambda config: " " + "/".join(config["variants"]) if config.get("variants") else "",
                   lambda config: " thinking" if thinking(config) else "",
                   lambda config: " {} it".format(config["iterations"]) if config.get("iterations") else ""):
        labels = collections.Counter(builder["builder"] for builder in builders)
        for builder, config in zip(builders, configs):
            if labels[builder["builder"]] > 1:
                builder["builder"] += suffix(config)


def build(experiment_dirs, out_dir=STAGING_DIR):
    """Write ``candidates.json`` for these experiments; return its path."""
    configs = []
    for experiment_dir in experiment_dirs:
        with open(os.path.join(experiment_dir, "config.json"), encoding="utf-8") as handle:
            configs.append(json.load(handle))
    brief_dirs = {config_module.brief_dir(config) for config in configs}
    if len(brief_dirs) != 1:
        raise ValueError("the experiments use different brief directories: {}".format(sorted(brief_dirs)))
    brief_dir = brief_dirs.pop()
    set_rules = briefs_module.load_set_rules(brief_dir)

    builders, by_builder = [], []
    exports = load_exports(out_dir)
    for experiment_dir in experiment_dirs:
        builder, loops = experiment_entries(experiment_dir, brief_dir, exports)
        builders.append(builder)
        by_builder.append(loops)
    _distinguish(builders, configs)

    briefs = []
    named = _briefs_run(configs)
    for brief in briefs_module.load_all(brief_dir):
        if named is not None and brief.id not in named:
            continue
        plot = briefs_module.footprint(brief)
        tile = set_rules.get("tile_m")
        briefs.append({
            "id": brief.id,
            "title": brief.title,
            "tier": brief.tier,
            "markdown": brief.markdown(),
            "plot": list(plot) if plot else None,
            "footprint_tiles": int(plot[0] // tile) if plot and tile and plot[0] == plot[1] else None,
            "criteria": [{"key": c.key, "kind": c.kind, "question": c.question} for c in rubric.criteria(brief)],
            "builders": [{"reps": {rep: runs_ for rep, runs_ in sorted(loops[brief.id].items())}} for loops in by_builder],
        })
    data = {"brief_dir": _relative(brief_dir), "experiments": [_relative(e) for e in experiment_dirs],
            "builders": builders, "briefs": briefs}
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, CANDIDATES_FILE)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, ensure_ascii=False)
        handle.write("\n")
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.export.candidates", description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir", nargs="+")
    add_set_argument(parser)
    args = parser.parse_args(argv)
    path = build(args.experiment_dir, staging_dir(args.set_name))
    print("{} (open {} with `python -m http.server 8000` running from the repo root)".format(
        os.path.relpath(path, os.getcwd()), review_url(args.set_name)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
