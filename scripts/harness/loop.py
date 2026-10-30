"""The autoresearch loop: rewrite an asset, render it, read the result, repeat.

    python scripts/harness/loop.py --asset toon-house --iterations 10 [--timeout 300]

Runs in the host Python. Each iteration:

1. reads ``workspace/<asset>.py``;
2. asks the rewriter for new source, given the previous iteration (None on the first);
3. writes that source back over ``workspace/<asset>.py``;
4. renders it in a fresh Blender process, into a fresh run directory;
5. reads that run's result.json and decides whether to stop.

The rewriter is the one seam a language-model integration plugs into: any callable
``rewrite(source, previous) -> str``, where ``previous`` is the last ``Iteration`` (its run directory
holds the renders to look at). Returning ``NO_CHANGE`` keeps the source as it is. This module never
imports a model client and makes no network calls.

Two more hooks serve experiments: ``observe(iteration)`` is called after each iteration's result is
read, and either it or the rewriter may raise ``StopLoop(reason)`` to end the loop at once.
``select_winner(history)`` picks the run to publish; by default, the latest accepted one.

The loop overwrites ``workspace/<asset>.py`` in place, so an interrupted loop leaves the last
attempt there. Every attempt's exact source is kept in its run directory as ``asset.py``.
"""

import argparse
import collections
import datetime
import functools
import importlib
import json
import os
import shutil
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common import paths
from harness import runner, runs, settings

WORKSPACE_DIR = os.path.join(paths.REPO_ROOT, "workspace")
PUBLISHED_MANIFEST = "published.json"

MAX_CONSECUTIVE_FAILURES_DEFAULT = 3

NO_CHANGE = None

Iteration = collections.namedtuple("Iteration", "index run_dir result")
Outcome = collections.namedtuple("Outcome", "iterations winner final stop_reason published")


class StopLoop(Exception):
    """Raised by a rewriter or ``observe`` to end the loop now. ``reason`` becomes the stop_reason.

    Nothing is published after a StopLoop: whatever stopped the loop is a reason not to trust it.
    """

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def noop_rewriter(source, previous):
    """Keep the source as it is. Re-renders the same asset, e.g. to check determinism."""
    return NO_CHANGE


class ScriptedRewriter:
    """Hand back a fixed sequence of sources, then stop changing anything. For tests."""

    def __init__(self, sources):
        self._sources = list(sources)
        self.calls = []

    def __call__(self, source, previous):
        self.calls.append((source, previous))
        return self._sources.pop(0) if self._sources else NO_CHANGE


def default_accept(result):
    """Rendered, and the asset neither vanished from the frame, overflowed it, nor ran off its edge."""
    metrics = result.get("metrics") or {}
    coverage = metrics.get("alpha_coverage")
    return (
        result.get("status") == "ok"
        and coverage is not None
        and 0.05 < coverage < 0.9
        and metrics.get("clipped") is not True
    )


def resolve_asset(name_or_path):
    """Accept ``toon-house``, ``toon_house`` or a path to the asset file."""
    if os.path.isfile(name_or_path):
        return os.path.abspath(name_or_path)
    path = os.path.join(WORKSPACE_DIR, name_or_path.replace("-", "_") + ".py")
    if not os.path.isfile(path):
        raise FileNotFoundError("No asset file {} or {}".format(name_or_path, path))
    return path


def latest_accepted(history, accept=default_accept):
    """The default ``select_winner``: the most recent iteration ``accept`` passes, or None."""
    return next((item for item in reversed(history) if accept(item.result)), None)


def load_rewriter(spec, config=None):
    """``noop``, or ``package.module:callable`` for a rewriter that lives outside the harness.

    With a ``config``, the callable is a factory: it is called with the config and must return the
    rewriter. That lets a rewriter get its brief and settings without global state.
    """
    if spec == "noop":
        if config is not None:
            raise ValueError("The noop rewriter takes no config")
        return noop_rewriter
    module_name, _, attribute = spec.partition(":")
    if not attribute:
        raise ValueError("Rewriter must be 'noop' or 'module:callable', got {!r}".format(spec))
    target = getattr(importlib.import_module(module_name), attribute)
    return target(config) if config is not None else target


def run_loop(asset_path, iterations, rewrite=noop_rewriter, accept=default_accept,
             stop_on_accept=True, max_consecutive_failures=MAX_CONSECUTIVE_FAILURES_DEFAULT,
             runs_root=paths.RUNS_DIR, assets_root=paths.ASSETS_DIR, publish_winner=True,
             samples=None, timeout=settings.ITERATION_TIMEOUT, final=True, final_samples=None,
             final_timeout=settings.FINAL_TIMEOUT, blender=None, log=print, observe=None,
             select_winner=None, auto_frame=False):
    """Run up to ``iterations`` rewrite → render cycles and return an ``Outcome``.

    Iterations render at the "fast" preset unless ``samples`` is given. The loop stops early on the
    first accepted run (unless ``stop_on_accept`` is False), after ``max_consecutive_failures``
    runs in a row that did not render (never, if it is None), or when the rewriter or ``observe`` raises ``StopLoop``. The
    winner is ``select_winner(history)``, by default the latest accepted run.

    When publishing, the winner's exact source is first re-rendered once at the "final" preset (or
    ``final_samples``), and that final run is published only if it is accepted too. With ``final``
    False, the winning fast run is published as it is.
    """
    asset_path = os.path.abspath(str(asset_path))
    asset = runs.asset_name(asset_path)
    history = []
    failures = 0
    stop_reason = "budget"
    stopped = False

    try:
        for index in range(1, iterations + 1):
            with open(asset_path) as handle:
                source = handle.read()
            rewritten = rewrite(source, history[-1] if history else None)
            if rewritten is not NO_CHANGE and rewritten != source:
                if not isinstance(rewritten, str):
                    raise TypeError("Rewriter returned {!r}, not source text".format(type(rewritten)))
                with open(asset_path, "w") as handle:
                    handle.write(rewritten)

            run_dir = runner.new_run(
                asset_path,
                runs_root,
                samples=samples,
                quality=None if samples else "fast",
                iteration=index,
                blender=blender,
                timeout=timeout,
                auto_frame=auto_frame,
            )
            result = runs.read_result(run_dir)
            iteration = Iteration(index, run_dir, result)
            history.append(iteration)
            log("[{}/{}] {}".format(index, iterations, runner.summary(run_dir, result)))
            if observe:
                observe(iteration)

            if accept(result) and stop_on_accept:
                stop_reason = "accepted"
                break
            failures = 0 if result["status"] == "ok" else failures + 1
            if max_consecutive_failures is not None and failures >= max_consecutive_failures:
                stop_reason = "failures"
                break
    except StopLoop as stop:
        stop_reason = stop.reason
        stopped = True
        log("stopped: {}".format(stop.reason))

    winner = (select_winner or functools.partial(latest_accepted, accept=accept))(history)
    final_run = None
    published = None
    if winner and publish_winner and not stopped:
        if final:
            final_run = _render_final(winner, asset, runs_root, final_samples, final_timeout, blender, auto_frame)
            log("[final] {}".format(runner.summary(final_run.run_dir, final_run.result)))
            if accept(final_run.result):
                published = publish(final_run.run_dir, assets_root, asset)
        else:
            published = publish(winner.run_dir, assets_root, asset)

    log(_final_summary(asset, history, winner, final_run, stop_reason, published))
    return Outcome(history, winner, final_run, stop_reason, published)


def _render_final(winner, asset, runs_root, samples, timeout, blender, auto_frame=False):
    """Re-render the winner's exact source once at final quality, into a run of its own."""
    run_dir = runner.new_run(
        os.path.join(winner.run_dir, runs.SOURCE_FILENAME),
        runs_root,
        name=asset,
        samples=samples,
        quality=None if samples else "final",
        iteration=winner.index,
        blender=blender,
        timeout=timeout,
        auto_frame=auto_frame,
    )
    return Iteration(winner.index, run_dir, runs.read_result(run_dir))


def publish(run_dir, assets_root, asset):
    """Copy a run's outputs into ``assets_root/<asset>/`` as the current accepted result.

    Only files a previous publish put there (listed in its manifest) are removed first; anything
    else in the directory, such as a hand-edited .blend, is left alone.
    """
    target = os.path.join(str(assets_root), asset)
    os.makedirs(target, exist_ok=True)
    manifest_path = os.path.join(target, PUBLISHED_MANIFEST)

    if os.path.exists(manifest_path):
        with open(manifest_path) as handle:
            previous = json.load(handle)
        for relative in previous["files"]:
            stale = os.path.join(target, relative)
            if os.path.isfile(stale):
                os.remove(stale)

    files = []
    for directory, _, names in os.walk(run_dir):
        for name in sorted(names):
            # The log is the run's diagnostic record, not part of the published asset.
            if name == runs.LOG_FILENAME:
                continue
            source = os.path.join(directory, name)
            relative = os.path.relpath(source, run_dir)
            destination = os.path.join(target, relative)
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            shutil.copyfile(source, destination)
            files.append(relative)

    with open(manifest_path, "w") as handle:
        json.dump(
            {
                "run": _portable_path(run_dir, target),
                "published_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "files": sorted(files),
            },
            handle,
            indent=2,
        )
        handle.write("\n")
    return target


def _portable_path(path, start):
    """Relative to ``start`` when both sit in the repo, so the repo can move; otherwise absolute."""
    path, start = os.path.abspath(str(path)), os.path.abspath(str(start))
    inside = [os.path.commonpath([paths.REPO_ROOT, p]) == paths.REPO_ROOT for p in (path, start)]
    return os.path.relpath(path, start) if all(inside) else path


def _final_summary(asset, history, winner, final_run, stop_reason, published):
    counts = collections.Counter(item.result["status"] for item in history)
    lines = [
        "{}: {} iteration(s), stopped on {} ({})".format(
            asset,
            len(history),
            stop_reason,
            ", ".join("{} {}".format(n, status) for status, n in sorted(counts.items())),
        )
    ]
    if winner:
        lines.append(
            "accepted: iteration {}  {}".format(winner.index, _portable_path(winner.run_dir, os.getcwd()))
        )
    else:
        lines.append("accepted: none")
    if final_run:
        lines.append(
            "final: {}  {}".format(
                final_run.result["status"], _portable_path(final_run.run_dir, os.getcwd())
            )
        )
    if published:
        lines.append("published: {}".format(_portable_path(published, os.getcwd())))
    elif final_run:
        lines.append("published: nothing; the final render was not accepted")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Rewrite → render → inspect, repeated.")
    parser.add_argument("--asset", required=True, help="Asset name (toon-house) or file path.")
    parser.add_argument("--iterations", type=int, required=True, help="Iteration budget.")
    parser.add_argument(
        "--samples",
        type=int,
        help="Samples per iteration (default: the fast preset, {}).".format(
            settings.QUALITY_SAMPLES["fast"]
        ),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=settings.ITERATION_TIMEOUT,
        help="Seconds per iteration render.",
    )
    parser.add_argument(
        "--max-failures",
        type=int,
        default=MAX_CONSECUTIVE_FAILURES_DEFAULT,
        help="Stop after this many failed renders in a row.",
    )
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Use the whole budget instead of stopping at the first accepted run.",
    )
    parser.add_argument("--rewriter", default="noop", help="'noop' or 'package.module:callable'.")
    parser.add_argument(
        "--rewriter-config",
        help="JSON file passed to the rewriter; --rewriter then names a factory taking it.",
    )
    parser.add_argument("--runs-root", default=paths.RUNS_DIR)
    parser.add_argument("--assets-root", default=paths.ASSETS_DIR)
    parser.add_argument("--no-publish", action="store_true", help="Don't copy the winner to assets/.")
    parser.add_argument(
        "--no-final",
        action="store_true",
        help="Publish the winning fast render as it is, without a final-quality re-render.",
    )
    parser.add_argument(
        "--final-samples",
        type=int,
        help="Samples for the final re-render (default: the final preset, {}).".format(
            settings.QUALITY_SAMPLES["final"]
        ),
    )
    parser.add_argument("--final-timeout", type=float, default=settings.FINAL_TIMEOUT)
    args = parser.parse_args()

    config = None
    if args.rewriter_config:
        with open(args.rewriter_config) as handle:
            config = json.load(handle)

    outcome = run_loop(
        resolve_asset(args.asset),
        args.iterations,
        rewrite=load_rewriter(args.rewriter, config),
        stop_on_accept=not args.keep_going,
        max_consecutive_failures=args.max_failures,
        runs_root=args.runs_root,
        assets_root=args.assets_root,
        publish_winner=not args.no_publish,
        samples=args.samples,
        timeout=args.timeout,
        final=not args.no_final,
        final_samples=args.final_samples,
        final_timeout=args.final_timeout,
    )
    succeeded = outcome.winner and (args.no_publish or outcome.published)
    sys.exit(0 if succeeded else 1)


if __name__ == "__main__":
    main()
