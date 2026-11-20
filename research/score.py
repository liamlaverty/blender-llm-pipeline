"""Select and score an experiment's finished loops after the fact.

    python -m research.score experiments/<id> --config research/configs/judging/local-gemma.json

For each finished loop:

1. the selector picks a run (``research.select``) and the choice goes to ``selections.jsonl``;
2. the judge scores, in fresh calls, the first run that rendered, the selected run and the last
   run (``judgements/absolute.jsonl``), plus the loop's first and last N runs with
   ``--first-iterations N`` and ``--last-iterations N``. With ``--last-window N``, steps 1 and 2 see
   only each loop's last N runs;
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
interrupted scoring run resumes. The judging config's ``concurrency`` (e.g. ``{"select": 4,
"judge": 4}``) sends that many calls at once, for a server that batches them (LM Studio's
``parallel``); results are then written in the order they finish. The selector writes under ``selection/`` and the judge under
``judgements/``; neither reads the other's files. Only this module reads both.
"""

import argparse
import concurrent.futures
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


def to_judge(history, selected, first=0, last=0):
    """``{role: iteration}`` for the first run that rendered, the selected run and the last run.

    Also the loop's first ``first`` and last ``last`` runs, each as ``it<n>``: where a loop got to an
    acceptable asset, and where it ended up. A run in both, or already chosen, is judged once.
    """
    rendered = [item for item in history if item.result.get("status") == "ok"]
    chosen = {}
    if rendered:
        chosen["first_ok"] = rendered[0]
    if selected is not None:
        chosen["selected"] = selected
    if history:
        chosen["last"] = history[-1]
    for item in history[:first] + (history[-last:] if last else []):
        if not any(item is other for other in chosen.values()):
            chosen["it{}".format(item.index)] = item
    return chosen


def workers(settings, stage):
    """How many ``stage`` calls ("select" or "judge") to have in flight at once: the judging config's
    ``concurrency``, as one number or ``{"select": n, "judge": n}``; 1 when it's not set."""
    value = settings.get("concurrency", 1)
    value = value.get(stage, 1) if isinstance(value, dict) else value
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise ValueError("concurrency for {} must be a positive integer, got {!r}".format(stage, value))
    return value


def run_all(jobs, work, done, failed, max_workers):
    """``work(job)`` for each job, ``max_workers`` at once; ``done(job, result)`` or ``failed(job, exc)``
    (on JudgeFailure) run in this thread, as each finishes. Any other error stops the rest and is raised.

    The server (LM Studio's ``parallel`` slots) batches concurrent requests to one model, so this is
    faster than one at a time; with ``max_workers`` 1 it is exactly one at a time, in order.
    """
    if max_workers == 1:
        for job in jobs:
            try:
                result = work(job)
            except JudgeFailure as exc:
                failed(job, exc)
                continue
            done(job, result)
        return
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(work, job): job for job in jobs}
        try:
            for future in concurrent.futures.as_completed(futures):
                try:
                    result = future.result()
                except JudgeFailure as exc:
                    failed(futures[future], exc)
                    continue
                done(futures[future], result)
        except BaseException:
            for future in futures:
                future.cancel()
            raise


def score_experiment(experiment_dir, settings, judge=None, selector=None, only=None, stages=STAGES, log=print,
                     first=0, last=0, window=0):
    """Select and/or score every finished loop in ``experiment_dir``. Returns ``{loop: selected run}``.

    Three passes: select every loop that needs it, judge every run that needs it (also each loop's
    ``first`` and ``last`` runs; see ``to_judge``), then derive the pairwise comparisons. The first
    two send their calls ``workers(settings, stage)`` at a time.

    With ``window``, only each loop's last ``window`` runs are considered: the selector chooses among
    them, and every one of them is judged. For long loops that settle, where earlier runs don't matter.
    """
    last = max(last, window)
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

    loops = []  # (loop_key, history, brief), in ledger order
    for loop_key, brief_id, history in finished_loops(rows, rerendered):
        if only and loop_key not in only:
            continue
        if window:
            history = history[-window:]
        loops.append((loop_key, history, briefs_module.parse(os.path.join(config_module.brief_dir(config), brief_id + ".md"))))

    # 1. Select.
    selections = {}
    to_select = []
    for loop_key, history, brief in loops:
        selection = selected_by_loop.get((loop_key, selector.model, selector.prompt_version))
        if selection is not None:
            selections[loop_key] = selection
        elif "select" not in stages:
            log("{}: not selected yet; run the select stage first".format(loop_key))
        else:
            to_select.append((loop_key, candidates(history, seed_source, brief, failed_iterations(rows, loop_key)), brief))

    def selected(job, selection):
        _append(selections_path, selection)
        selections[job[0]] = selection
        if "judge" not in stages:
            log("{}: selected {}".format(job[0], selection["selected_run"] or "nothing"))

    run_all(to_select, lambda job: selector.select(job[0], job[1], job[2], relative=_relative), selected,
            lambda job, exc: log("{}: selector failed: {}".format(job[0], exc)), workers(settings, "select"))
    summary = {loop_key: selections[loop_key]["selected_run"] for loop_key, _, _ in loops if loop_key in selections}
    if "judge" not in stages:
        return summary

    # 2. Judge: every run any loop needs, each once with all the roles it has in its loop.
    chosen_by_loop = {}
    to_judge_jobs = []
    queued = set()  # across loops, as one at a time would find a run already judged
    for loop_key, history, brief in loops:
        if loop_key not in selections:
            continue
        by_run = {_relative(item.run_dir): item for item in history}
        chosen = to_judge(history, by_run.get(selections[loop_key]["selected_run"]), first, last)
        chosen_by_loop[loop_key] = (chosen, by_run.get(selections[loop_key]["selected_run"]))
        for item in chosen.values():
            run = _relative(item.run_dir)
            if (run, judge.model, judge.prompt_version) in judged or run in queued:
                continue
            queued.add(run)
            roles = sorted(name for name, other in chosen.items() if other is item)
            to_judge_jobs.append((loop_key, item, brief, roles))

    def judged_one(job, judgement):
        loop_key, item, _, roles = job
        run = _relative(item.run_dir)
        row = {"loop": loop_key, "run_dir": run, "original_run_dir": original.get(run, run),
               "iteration": item.index, "roles": roles, **judgement}
        _append(absolute_path, row)
        judged[(run, judge.model, judge.prompt_version)] = row

    run_all(to_judge_jobs, lambda job: judge.absolute(job[1].run_dir, job[2], job[1].result, job[0]), judged_one,
            lambda job, exc: log("{}: judge failed on {}: {}".format(job[0], _relative(job[1].run_dir), exc)),
            workers(settings, "judge"))

    # 3. Pairwise, from the absolute judgements: arithmetic, no calls.
    for loop_key, _, _ in loops:
        if loop_key not in chosen_by_loop:
            continue
        chosen, selected_item = chosen_by_loop[loop_key]
        if selected_item is not None:
            for role in ("first_ok", "last"):
                other = chosen.get(role)
                if other is None or other is selected_item or other.result.get("status") != "ok":
                    continue
                run_a, run_b = _relative(selected_item.run_dir), _relative(other.run_dir)
                if (run_a, run_b, judge.model, judge.prompt_version) in compared:
                    continue
                pair = [judged.get((run, judge.model, judge.prompt_version)) for run in (run_a, run_b)]
                if None in pair:
                    continue  # one of them failed to judge; logged above
                _append(pairwise_path, {"loop": loop_key, "run_a": run_a, "run_b": run_b,
                                        "a_role": "selected", "b_role": role, **pairwise_from_absolute(*pair)})
                compared.add((run_a, run_b, judge.model, judge.prompt_version))
        log("{}: selected {}, judged".format(loop_key, selections[loop_key]["selected_run"] or "nothing"))
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir")
    parser.add_argument("--config", required=True, help="a judging config, e.g. research/configs/judging/local-gemma.json")
    parser.add_argument("--only", help="comma-separated loop keys, e.g. B/rep-1/bank")
    parser.add_argument("--stage", choices=STAGES, help="run one stage only (default: both)")
    parser.add_argument("--first-iterations", type=int, default=0, metavar="N",
                        help="also judge each loop's first N runs")
    parser.add_argument("--last-iterations", type=int, default=0, metavar="N",
                        help="also judge each loop's last N runs (a run in both is judged once)")
    parser.add_argument("--last-window", type=int, default=0, metavar="N",
                        help="consider only each loop's last N runs: select among them and judge all of them")
    args = parser.parse_args(argv)
    if min(args.first_iterations, args.last_iterations, args.last_window) < 0:
        parser.error("--first-iterations, --last-iterations and --last-window can't be negative")
    score_experiment(args.experiment_dir, load_settings(args.config),
                     only=set(args.only.split(",")) if args.only else None,
                     stages=(args.stage,) if args.stage else STAGES,
                     first=args.first_iterations, last=args.last_iterations, window=args.last_window)
    return 0


if __name__ == "__main__":
    sys.exit(main())
