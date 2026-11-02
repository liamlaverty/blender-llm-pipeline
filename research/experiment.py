"""Run a matrix of loops (variants × repetitions × briefs) for one experiment.

    python -m research.experiment run CONFIG --rewriter module:factory [--dry-run]
    python -m research.experiment status CONFIG

Each loop gets its own asset file and run tree (``research.layout``), starts from the seed, and uses
exactly ``iterations`` rewriter calls: it never stops early on acceptance or on failures, so every
loop has the same budget. Nothing is published.

The rewriter factory is called once per loop with that loop's config: the experiment config plus a
``loop`` entry naming the variant, slot, brief, and the paths it needs (brief, seed, ledger,
experiment directory).

An experiment runs on one Blender version. Before running, the version ``blender --version``
reports is compared with the ``blender_version`` of the experiment's runs so far: a different one
is refused (``MixedBlenderError``) unless ``allow_mixed_blender`` is set (``--allow-mixed-blender``)
or every loop has already finished (nothing would render), because a set's runs are compared with
each other. Each ``loop_started`` event records the version.

Loops run in the order repetition → brief → variant, ``concurrency`` of them at once (default 1:
one after another), so a budget cap stops the matrix evenly rather than leaving whole variants
unrun. Resuming is safe: finished loops are
skipped, and a loop that was interrupted or stopped by ``infra_aborted`` or ``budget_cap`` is
restarted from a fresh seed copy in a new retry slot. Only a cell's latest slot counts.
"""

import argparse
import concurrent.futures
import functools
import importlib
import json
import os
import sys

from harness import loop as harness_loop
from harness import runner, runs, settings

from research import REPO_ROOT, checks, config as config_module, layout
from research.ledger import Ledger

# A loop that ended for one of these reasons didn't get its full budget, so it is run again.
INCOMPLETE = ("infra_aborted", "budget_cap")

# --dry-run's only source: the seed scaled up so it's framed and accepted. Later iterations
# return NO_CHANGE, so the loop re-renders it.
DRY_SOURCE = '''"""Dry-run asset: one 3 m box."""

from assetkit import add_box

CONFIG = {"ortho_scale": 6.0, "focus_height": 1.5}

PALETTE = {"Body": (0.6, 0.6, 0.6, 1.0)}


def build(palette):
    add_box("Body", (0.0, 0.0, 1.5), (3.0, 3.0, 3.0), palette["Body"])
'''


def dry_factory(loop_config):
    return harness_loop.ScriptedRewriter([DRY_SOURCE])


def _relative(path):
    return os.path.relpath(path, REPO_ROOT)


def cell_states(rows):
    """Map each matrix cell to ``(state, slots used)``: state is finished, incomplete or None."""
    states = {}
    for row in rows:
        if row["role"] != "event" or row["event"] not in ("loop_started", "loop_finished"):
            continue
        cell, slots = row["detail"]["cell"], states.get(row["detail"]["cell"], (None, 0))[1]
        if row["event"] == "loop_started":
            states[cell] = ("incomplete", slots + 1)
        else:
            reason = row["detail"]["stop_reason"]
            states[cell] = ("incomplete" if reason in INCOMPLETE else "finished", slots)
    return states


def freeze_config(config, experiment_dir):
    """Save the config on the first run; on a resume, refuse any change except the ``UNFROZEN`` keys."""
    path = os.path.join(experiment_dir, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
        changed = config_module.frozen_difference(saved, config)
        if changed:
            raise config_module.ConfigError(
                "{} is frozen once loops have started; changed: {}. Start a new experiment id "
                "instead.".format(_relative(path), changed))
        if all(saved.get(key, config_module.SCHEMA[key][1]) == config[key] for key in config_module.UNFROZEN):
            return path
    os.makedirs(experiment_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)
        handle.write("\n")
    return path


def matrix(config, brief_list):
    for rep in range(1, config["repetitions"] + 1):
        for brief in brief_list:
            for variant in config["variants"]:
                yield variant, rep, brief


class MixedBlenderError(Exception):
    pass


def blender_versions_used(ledger):
    """The Blender versions the experiment's rendered runs so far recorded, sorted."""
    found = set()
    for row in ledger.rows():
        if row.get("event") != "iteration" or not row.get("run_dir"):
            continue
        try:
            version = runs.read_result(os.path.join(REPO_ROOT, row["run_dir"])).get("blender_version")
        except (OSError, ValueError):
            continue
        if version:
            found.add(version.split()[0])
    return sorted(found)


def check_blender(ledger, blender=None, allow_mixed=False, log=print):
    """The version this run will render with; raises MixedBlenderError if the experiment used another."""
    current = runner.blender_version(blender)
    used = blender_versions_used(ledger)
    if current is None:
        log("warning: couldn't read the Blender version; not checking it against earlier runs")
    elif used and used != [current]:
        message = "this experiment's runs so far used Blender {}, and this one would use {}".format(
            ", ".join(used), current)
        if not allow_mixed:
            raise MixedBlenderError(message + ". Start a new experiment id, run it with the old image "
                                    "(BLENDER_DOCKER_IMAGE), or pass --allow-mixed-blender.")
        log("warning: " + message)
    return current


def run_experiment(config, factory, experiments_root=None, runs_root=None, blender=None, log=print,
                   allow_mixed_blender=False):
    """Run every unfinished cell. Returns ``{cell: stop_reason or "not_run"}`` for this invocation."""
    experiments_root = experiments_root or layout.EXPERIMENTS_ROOT
    runs_root = runs_root or layout.RUNS_ROOT
    experiment_dir = os.path.join(experiments_root, config["id"])
    brief_list = config_module.resolve_briefs(config)
    seed = config_module.seed_path(config)
    ledger = Ledger(os.path.join(experiment_dir, "ledger.jsonl"))
    states = cell_states(ledger.rows())
    unfinished = [b for v, r, b in matrix(config, brief_list)
                  if states.get(layout.Loop(config["id"], v, r, b.id).cell, (None, 0))[0] != "finished"]
    # Only an experiment with loops still to render can mix versions.
    blender_version = check_blender(ledger, blender, allow_mixed_blender, log) if unfinished else None
    freeze_config(config, experiment_dir)
    budget = config["budget_usd"]
    outcomes = {}

    def run_cell(variant, rep, brief):
        """Run one cell's loop; return ``(cell, stop reason or "not_run")``, or None if it's already finished."""
        state, slots = cell_states(ledger.rows()).get(
            layout.Loop(config["id"], variant, rep, brief.id).cell, (None, 0))
        if state == "finished":
            return None
        current = layout.Loop(config["id"], variant, rep, brief.id, retry=slots,
                              experiments_root=experiments_root, runs_root_base=runs_root)
        spent = ledger.total_cost()
        if spent >= budget:
            ledger.event(current.key, "not_run", cell=current.cell, reason="budget", spent_usd=spent)
            return current.cell, "not_run"

        layout.prepare(current, seed)
        ledger.event(current.key, "loop_started", cell=current.cell, slot=current.slot, blender_version=blender_version)
        log("[{}] {}".format(config["id"], current.key))

        def observe(iteration, current=current):
            ledger.event(current.key, "iteration", iteration=iteration.index,
                         run_dir=_relative(iteration.run_dir), status=iteration.result["status"])
            if ledger.total_cost() >= budget:
                ledger.event(current.key, "budget_cap", iteration=iteration.index, spent_usd=ledger.total_cost())
                raise harness_loop.StopLoop("budget_cap")

        loop_config = dict(config, loop={
            "variant": variant,
            "rep": rep,
            "slot": current.slot,
            "key": current.key,
            "brief_id": brief.id,
            "brief_path": brief.path,
            "seed_path": seed,
            "ledger_path": ledger.path,
            "experiment_dir": experiment_dir,
        })
        outcome = harness_loop.run_loop(
            current.asset_path,
            config["iterations"],
            rewrite=factory(loop_config),
            accept=functools.partial(checks.accepted, brief=brief),
            # Frame from the measured size: the model's own CONFIG frame was the main cause of
            # rejected runs in every local run before export-17.0.
            auto_frame=True,
            stop_on_accept=False,
            max_consecutive_failures=None,
            runs_root=current.runs_root,
            publish_winner=False,
            final=False,
            samples=config["samples"],
            timeout=config["timeout"] or settings.ITERATION_TIMEOUT,
            blender=blender,
            log=log,
            observe=observe,
        )
        ledger.event(current.key, "loop_finished", cell=current.cell, stop_reason=outcome.stop_reason,
                     iterations=len(outcome.iterations))
        return current.cell, outcome.stop_reason

    cells = list(matrix(config, brief_list))
    if config["concurrency"] == 1:
        done = (run_cell(*cell) for cell in cells)
        for result in done:
            if result:
                outcomes[result[0]] = result[1]
        return outcomes
    # Several loops at once: each has its own asset file, runs, rewriter and Blender container, and the
    # ledger is thread-safe, so while one loop renders, another's model call runs. Cells are submitted
    # in matrix order, so a budget stop still leaves the matrix nearly even (give or take the loops in
    # flight; the budget can overshoot by as many).
    with concurrent.futures.ThreadPoolExecutor(max_workers=config["concurrency"]) as pool:
        futures = [pool.submit(run_cell, *cell) for cell in cells]
        try:
            for future in concurrent.futures.as_completed(futures):
                result = future.result()
                if result:
                    outcomes[result[0]] = result[1]
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    return outcomes


def status(config, experiments_root=None):
    experiment_dir = os.path.join(experiments_root or layout.EXPERIMENTS_ROOT, config["id"])
    ledger = Ledger(os.path.join(experiment_dir, "ledger.jsonl"))
    rows = ledger.rows()
    states = cell_states(rows)
    cells = [layout.Loop(config["id"], v, r, b.id).cell
             for v, r, b in matrix(config, config_module.resolve_briefs(config))]
    finished = sum(states.get(cell, (None, 0))[0] == "finished" for cell in cells)
    return "{}: {}/{} loops finished, ${:.2f} of ${:.2f} spent".format(
        config["id"], finished, len(cells), ledger.total_cost(), config["budget_usd"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.experiment", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="Run every unfinished loop in the matrix.")
    run_parser.add_argument("config")
    rewriter = run_parser.add_mutually_exclusive_group(required=True)
    rewriter.add_argument("--rewriter", help="module:factory, called with each loop's config.")
    rewriter.add_argument("--dry-run", action="store_true", help="A scripted rewriter: no model, no cost.")
    run_parser.add_argument("--allow-mixed-blender", action="store_true",
                            help="resume even if earlier runs used another Blender version")
    status_parser = commands.add_parser("status", help="Loops finished and money spent so far.")
    status_parser.add_argument("config")
    args = parser.parse_args(argv)

    config = config_module.load(args.config)
    if args.command == "status":
        print(status(config))
        return 0
    if args.dry_run:
        factory = dry_factory
    else:
        module_name, _, attribute = args.rewriter.partition(":")
        if not attribute:
            parser.error("--rewriter must be module:factory, got {!r}".format(args.rewriter))
        factory = getattr(importlib.import_module(module_name), attribute)
    try:
        outcomes = run_experiment(config, factory, allow_mixed_blender=args.allow_mixed_blender)
    except MixedBlenderError as exc:
        print("refused: {}".format(exc))
        return 2
    print(status(config))
    return 0 if all(reason != "not_run" for reason in outcomes.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
