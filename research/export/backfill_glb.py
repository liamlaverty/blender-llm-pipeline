"""Write ``asset.glb`` for runs rendered before every render wrote one, from their saved blends.

    BLENDER=scripts/blender-docker python -m research.export.backfill_glb runs/<id> [runs/<id> …] [--force]

Each argument is a run directory or any directory above some (``runs/``, ``runs/<experiment>``).
Every run with an ``asset.blend`` and no ``asset.glb`` (or every one, with ``--force``) is
exported by ``scripts/harness/glb_backfill.py``, many runs per Blender process, since starting
Blender is most of the cost. It's resumable: a second pass skips what's done.
"""

import argparse
import os
import sys
import tempfile
import time

from harness import runner, runs

from research import REPO_ROOT

SCRIPT = os.path.join(REPO_ROOT, "scripts", "harness", "glb_backfill.py")
BATCH = 40
TIMEOUT_S = 1800


def find_runs(paths, force=False):
    """Run directories under ``paths`` with a blend, and without a GLB unless ``force``; sorted."""
    found = set()
    for path in paths:
        for directory, subdirs, files in os.walk(os.path.abspath(path)):
            subdirs.sort()
            if runs.BLEND_FILENAME in files and (force or runs.GLB_FILENAME not in files):
                found.add(directory)
    return sorted(found)


def export_from_blends(run_dirs, force=False, blender=None, log=print):
    """Export each run's GLB from its blend; return ``{run_dir: (status, detail)}``."""
    outcome = {}
    with tempfile.TemporaryDirectory() as scratch:
        for start in range(0, len(run_dirs), BATCH):
            batch = run_dirs[start:start + BATCH]
            listing = os.path.join(scratch, "batch-{}.txt".format(start))
            with open(listing, "w", encoding="utf-8") as handle:
                handle.write("".join(path + "\n" for path in batch))
            args = ["--list", listing] + (["--force"] if force else [])
            _, output, timed_out, duration, _ = runner.run_blender(
                SCRIPT, args, os.path.join(scratch, "batch-{}.log".format(start)), blender=blender, timeout=TIMEOUT_S)
            for line in output.splitlines():
                if line.startswith("GLB "):
                    _, status, rest = line.split(" ", 2)
                    run_dir, _, detail = rest.partition(" ")
                    outcome[run_dir] = (status, detail)
            for run_dir in batch:
                outcome.setdefault(run_dir, ("failed", "timed out" if timed_out else "no report from Blender"))
            done = sum(outcome[r][0] == "ok" for r in batch)
            log("[{}/{}] {} exported in {:.0f} s".format(min(start + BATCH, len(run_dirs)), len(run_dirs), done, duration))
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.export.backfill_glb", description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="+", help="run directories, or directories above them")
    parser.add_argument("--force", action="store_true", help="replace existing GLBs")
    args = parser.parse_args(argv)
    run_dirs = find_runs(args.path, args.force)
    if not run_dirs:
        print("nothing to do: every run found already has a GLB")
        return 0
    started = time.monotonic()
    outcome = export_from_blends(run_dirs, args.force)
    failed = {r: detail for r, (status, detail) in outcome.items() if status == "failed"}
    for run_dir, detail in sorted(failed.items()):
        print("failed  {}: {}".format(os.path.relpath(run_dir, os.getcwd()), detail))
    print("{} runs: {} exported, {} failed, in {:.0f} min".format(
        len(run_dirs), sum(s == "ok" for s, _ in outcome.values()), len(failed), (time.monotonic() - started) / 60))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
