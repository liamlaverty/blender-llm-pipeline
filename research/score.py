"""Select and score an experiment's finished loops after the fact.

    python -m research.score experiments/<id> --config research/configs/judging/local-gemma.json

For each finished loop:

1. the selector picks a run (``research.select``) and the choice goes to ``selections.jsonl``;
2. the judge scores, in fresh calls, the first run that rendered, the selected run and the last
   run (``judgements/absolute.jsonl``);
3. the selected run is compared with the first and with the last (``judgements/pairwise.jsonl``),
   from their absolute judgements: whichever passes more criteria wins
   (``judge.pairwise_from_absolute``). No extra calls, and no order to be biased by.

``--stage select`` runs only step 1 and ``--stage judge`` only steps 2 and 3 (for loops already
selected), so each stage needs only its own model loaded: on a local server, load the selector's
model for the first and the judge's for the second, never both at once.

Runs listed in ``experiments/<id>/rerendered.json`` (``research.rerender``) are selected and
judged from their re-render: the run directories recorded are the re-renders', each row also
naming its ``original_run_dir``.

Every step is skipped when already done for the same run(s), model and prompt version, so an
interrupted scoring run resumes. The selector writes under ``selection/`` and the judge under
``judgements/``; neither reads the other's files. Only this module reads both.
"""

import argparse
import json
import os
import sys

from harness import runs
from harness.loop import Iteration

from research import REPO_ROOT
from research import briefs as briefs_module
from research import config as config_module
from research.judge import Judge, JudgeFailure, load_settings, pairwise_from_absolute
from research.ledger import Ledger, failed_iterations
from research.rerender import load_mapping
from research.select import Selector, candidates

SELECTIONS = "selections.jsonl"
JUDGEMENTS_DIR = "judgements"
SELECTION_DIR = "selection"
STAGES = ("select", "judge")


def _relative(path):
    return os.path.relpath(os.path.abspath(path), REPO_ROOT)


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _append(path, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, sort_keys=True) + "\n")


def finished_loops(rows, rerendered=None):
    """``[(loop_key, brief_id, history)]`` for every finished loop; ``history`` is Iterations in order.

    A run in ``rerendered`` (original → re-render, as from ``rerender.load_mapping``) is replaced
    by its re-render.
    """
    rerendered = rerendered or {}
    iterations = {}
    for row in rows:
        if row["role"] == "event" and row["event"] == "iteration" and row["run_dir"]:
            iterations.setdefault(row["loop"], {})[row["iteration"]] = rerendered.get(row["run_dir"], row["run_dir"])
    loops = []
    for row in rows:
        if row["role"] == "event" and row["event"] == "loop_finished":
            key = row["loop"]
            history = []
            for index, run_dir in sorted(iterations.get(key, {}).items()):
                path = os.path.join(REPO_ROOT, run_dir)
                history.append(Iteration(index, path, runs.read_result(path)))
            loops.append((key, key.split("/")[-1], history))
    return loops


def to_judge(history, selected):
    """``{role: iteration}`` for the first run that rendered, the selected run and the last run."""
    rendered = [item for item in history if item.result.get("status") == "ok"]
    chosen = {}
    if rendered:
        chosen["first_ok"] = rendered[0]
    if selected is not None:
        chosen["selected"] = selected
    if history:
        chosen["last"] = history[-1]
    return chosen


def score_experiment(experiment_dir, settings, judge=None, selector=None, only=None, stages=STAGES, log=print):
    """Select and/or score every finished loop in ``experiment_dir``. Returns ``{loop: selected run}``."""
    rows = Ledger(os.path.join(experiment_dir, "ledger.jsonl")).rows()
    rerendered = load_mapping(experiment_dir)
    original = {new: old for old, new in rerendered.items()}
    with open(os.path.join(experiment_dir, "config.json"), encoding="utf-8") as handle:
        config = json.load(handle)
    with open(os.path.join(REPO_ROOT, config["seed"]), "rb") as handle:
        seed_source = handle.read()

    judgements_dir = os.path.join(experiment_dir, JUDGEMENTS_DIR)
    selection_dir = os.path.join(experiment_dir, SELECTION_DIR)
    judge = judge or Judge(settings, Ledger(os.path.join(judgements_dir, "ledger.jsonl")), judgements_dir)
    selector = selector or Selector(settings, Ledger(os.path.join(selection_dir, "ledger.jsonl")), selection_dir)

    selections_path = os.path.join(experiment_dir, SELECTIONS)
    absolute_path = os.path.join(judgements_dir, "absolute.jsonl")
    pairwise_path = os.path.join(judgements_dir, "pairwise.jsonl")
    selected_by_loop = {(row["loop"], row["model"], row["prompt_version"]): row for row in _read_jsonl(selections_path)}
    judged = {(row["run_dir"], row["model"], row["prompt_version"]): row for row in _read_jsonl(absolute_path)}
    compared = {(row["run_a"], row["run_b"], row["model"], row["prompt_version"]) for row in _read_jsonl(pairwise_path)}

    summary = {}
    for loop_key, brief_id, history in finished_loops(rows, rerendered):
        if only and loop_key not in only:
            continue
        brief = briefs_module.parse(os.path.join(config_module.brief_dir(config), brief_id + ".md"))
        selection = selected_by_loop.get((loop_key, selector.model, selector.prompt_version))
        if selection is None and "select" not in stages:
            log("{}: not selected yet; run the select stage first".format(loop_key))
            continue
        if selection is None:
            choices = candidates(history, seed_source, brief, failed_iterations(rows, loop_key))
            try:
                selection = selector.select(loop_key, choices, brief, relative=_relative)
            except JudgeFailure as exc:
                log("{}: selector failed: {}".format(loop_key, exc))
                continue
            _append(selections_path, selection)
        summary[loop_key] = selection["selected_run"]
        if "judge" not in stages:
            log("{}: selected {}".format(loop_key, selection["selected_run"] or "nothing"))
            continue
        by_run = {_relative(item.run_dir): item for item in history}
        selected = by_run.get(selection["selected_run"])

        chosen = to_judge(history, selected)
        for role, item in chosen.items():
            run = _relative(item.run_dir)
            if (run, judge.model, judge.prompt_version) in judged:
                continue
            try:
                judgement = judge.absolute(item.run_dir, brief, item.result, loop_key)
            except JudgeFailure as exc:
                log("{}: judge failed on {}: {}".format(loop_key, run, exc))
                continue
            row = {"loop": loop_key, "run_dir": run, "original_run_dir": original.get(run, run),
                   "iteration": item.index, "roles": sorted(
                name for name, other in chosen.items() if other is item), **judgement}
            _append(absolute_path, row)
            judged[(run, judge.model, judge.prompt_version)] = row

        if selected is not None:
            for role in ("first_ok", "last"):
                other = chosen.get(role)
                if other is None or other is selected or other.result.get("status") != "ok":
                    continue
                run_a, run_b = _relative(selected.run_dir), _relative(other.run_dir)
                if (run_a, run_b, judge.model, judge.prompt_version) in compared:
                    continue
                pair = [judged.get((run, judge.model, judge.prompt_version)) for run in (run_a, run_b)]
                if None in pair:
                    continue  # one of them failed to judge; logged above
                _append(pairwise_path, {"loop": loop_key, "run_a": run_a, "run_b": run_b,
                                        "a_role": "selected", "b_role": role, **pairwise_from_absolute(*pair)})
                compared.add((run_a, run_b, judge.model, judge.prompt_version))
        log("{}: selected {}, judged".format(loop_key, selection["selected_run"] or "nothing"))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir")
    parser.add_argument("--config", required=True, help="a judging config, e.g. research/configs/judging/local-gemma.json")
    parser.add_argument("--only", help="comma-separated loop keys, e.g. B/rep-1/bank")
    parser.add_argument("--stage", choices=STAGES, help="run one stage only (default: both)")
    args = parser.parse_args(argv)
    score_experiment(args.experiment_dir, load_settings(args.config),
                     only=set(args.only.split(",")) if args.only else None,
                     stages=(args.stage,) if args.stage else STAGES)
    return 0


if __name__ == "__main__":
    sys.exit(main())
