"""Host-side launcher: renders an asset in a fresh Blender process, into its own run directory.

    python scripts/harness/runner.py --asset workspace/toon_house.py [--samples 16]

Runs in the host Python, never inside Blender. It allocates the run directory, applies the Blender
flags itself rather than trusting the caller, and captures Blender's combined output as blender.log.
That includes C-level output and crash messages, which a script inside Blender cannot capture.
If Blender dies without writing result.json, this writes one, so no run is ever invisible.

``BLENDER`` selects the binary, as in the tests; ``BLENDER=scripts/blender-docker`` renders in the
pinned container.
"""

import argparse
import os
import shutil
import subprocess
import sys

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common import paths
from harness import runs

RUN_ASSET = os.path.join(_SCRIPTS_DIR, "harness", "run_asset.py")
DEFAULT_BLENDER = "/Applications/Blender.app/Contents/MacOS/Blender"
# 3.6.5 crashes during Metal backend detection on macOS, so force OpenGL.
BLENDER_FLAGS = ("--background", "--factory-startup", "--gpu-backend", "opengl")

_LOG_TAIL_LINES = 40


def blender_executable():
    return os.environ.get("BLENDER") or shutil.which("blender") or DEFAULT_BLENDER


def launch(asset_path, run_dir, samples=None, projection=None, azimuth_offset=None,
           iteration=None, blender=None, timeout=None):
    """Render ``asset_path`` into the existing, empty ``run_dir``; return the completed process.

    The process's stdout holds stdout and stderr combined, exactly as written to blender.log.
    """
    run_dir = str(run_dir)
    if os.path.exists(runs.result_path(run_dir)):
        raise ValueError("{} already holds a result; run directories are immutable".format(run_dir))

    command = [
        blender or blender_executable(),
        *BLENDER_FLAGS,
        "--python",
        RUN_ASSET,
        "--",
        "--asset",
        str(asset_path),
        "--out",
        run_dir,
    ]
    for flag, value in (
        ("--samples", samples),
        ("--projection", projection),
        ("--azimuth-offset", azimuth_offset),
        ("--iteration", iteration),
    ):
        if value is not None:
            command += [flag, str(value)]

    completed = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=timeout,
    )
    with open(os.path.join(run_dir, runs.LOG_FILENAME), "x") as log:
        log.write(completed.stdout)

    if not os.path.exists(runs.result_path(run_dir)):
        tail = "\n".join(completed.stdout.splitlines()[-_LOG_TAIL_LINES:])
        result = runs.new_result(runs.asset_name(asset_path))
        result["status"] = "render_error"
        result["iteration"] = iteration
        result["traceback"] = (
            "Blender exited with code {} without writing {}. Last lines of {}:\n{}".format(
                completed.returncode, runs.RESULT_FILENAME, runs.LOG_FILENAME, tail
            )
        )
        runs.write_result(run_dir, result)
    return completed


def new_run(asset_path, runs_root=paths.RUNS_DIR, **launch_kwargs):
    """Allocate a fresh run directory for the asset, render into it, and return the directory."""
    run_dir = runs.new_run_dir(runs_root, runs.asset_name(asset_path))
    launch(asset_path, run_dir, **launch_kwargs)
    return run_dir


def _summary(run_dir, result):
    metrics = result["metrics"] or {}
    return "{status}  {duration}s  coverage={coverage} objects={objects} bbox={bbox}  {run_dir}".format(
        status=result["status"],
        duration=result["duration_s"],
        coverage=metrics.get("alpha_coverage"),
        objects=metrics.get("object_count"),
        bbox=metrics.get("bbox"),
        run_dir=os.path.relpath(run_dir),
    )


def main():
    parser = argparse.ArgumentParser(description="Render an asset into a fresh run directory.")
    parser.add_argument("--asset", required=True, help="Path to the asset .py file.")
    parser.add_argument("--runs-root", default=paths.RUNS_DIR, help="Where run directories go.")
    parser.add_argument("--samples", type=int)
    parser.add_argument("--projection")
    parser.add_argument("--azimuth-offset", type=float, dest="azimuth_offset")
    args = parser.parse_args()

    run_dir = new_run(
        args.asset,
        args.runs_root,
        samples=args.samples,
        projection=args.projection,
        azimuth_offset=args.azimuth_offset,
    )
    result = runs.read_result(run_dir)
    print(_summary(run_dir, result))
    if result["traceback"]:
        print(result["traceback"])
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
