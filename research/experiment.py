"""Run a matrix of loops (variants × repetitions × briefs) for one experiment.

    python -m research.experiment run CONFIG --rewriter module:factory [--dry-run]
    python -m research.experiment status CONFIG

Each loop gets its own asset file and run tree (``research.layout``), starts from the seed, and uses
exactly ``iterations`` rewriter calls: it never stops early on acceptance or on failures, so every
loop has the same budget. Nothing is published.

The rewriter factory is called once per loop with that loop's config: the experiment config plus a
``loop`` entry naming the variant, slot, brief, and the paths it needs (brief, seed, ledger,
experiment directory).

Loops run one after another, in the order repetition → brief → variant, so a budget cap stops the
matrix evenly rather than leaving whole variants unrun. Resuming is safe: finished loops are
skipped, and a loop that was interrupted or stopped by ``infra_aborted`` or ``budget_cap`` is
restarted from a fresh seed copy in a new retry slot. Only a cell's latest slot counts.
"""

import argparse
import functools
import importlib
import json
import os
import sys

from harness import loop as harness_loop
from harness import settings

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
    """Save the config on the first run; on a resume, refuse any change except ``budget_usd``."""
    path = os.path.join(experiment_dir, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            saved = json.load(handle)
        changed = config_module.frozen_difference(saved, config)
        if changed:
            raise config_module.ConfigError(
                "{} is frozen once loops have started; changed: {}. Start a new experiment id "
                "instead.".format(_relative(path), changed))
        if saved["budget_usd"] == config["budget_usd"]:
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


def run_experiment(config, factory, experiments_root=None, runs_root=None, blender=None, log=print):
    """Run every unfinished cell. Returns ``{cell: stop_reason or "not_run"}`` for this invocation."""
    experiments_root = experiments_root or layout.EXPERIMENTS_ROOT
    runs_root = runs_root or layout.RUNS_ROOT
    experiment_dir = os.path.join(experiments_root, config["id"])
    brief_list = config_module.resolve_briefs(config)
    seed = config_module.seed_path(config)
    freeze_config(config, experiment_dir)
    ledger = Ledger(os.path.join(experiment_dir, "ledger.jsonl"))
    budget = config["budget_usd"]
    outcomes = {}

    for variant, rep, brief in matrix(config, brief_list):
        state, slots = cell_states(ledger.rows()).get(
            layout.Loop(config["id"], variant, rep, brief.id).cell, (None, 0))
        if state == "finished":
            continue
        current = layout.Loop(config["id"], variant, rep, brief.id, retry=slots,
                              experiments_root=experiments_root, runs_root_base=runs_root)
        spent = ledger.total_cost()
        if spent >= budget:
            ledger.event(current.key, "not_run", cell=current.cell, reason="budget", spent_usd=spent)
            outcomes[current.cell] = "not_run"
            continue

        layout.prepare(current, seed)
        ledger.event(current.key, "loop_started", cell=current.cell, slot=current.slot)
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
        outcomes[current.cell] = outcome.stop_reason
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
    outcomes = run_experiment(config, factory)
    print(status(config))
    return 0 if all(reason != "not_run" for reason in outcomes.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
