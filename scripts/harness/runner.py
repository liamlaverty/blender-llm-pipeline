"""Host-side launcher: renders an asset in a fresh Blender process, into its own run directory.

    python scripts/harness/runner.py --asset workspace/toon_house.py [--quality fast]

Runs in the host Python, never inside Blender. It allocates the run directory, applies the Blender
flags itself rather than trusting the caller, and captures Blender's combined output as blender.log.
That includes C-level output and crash messages, which a script inside Blender cannot capture.
If Blender dies without writing result.json, this writes one, so no run is ever invisible.

Blender runs in the pinned container (``scripts/blender-docker``, Blender ``settings.BLENDER_VERSION``)
unless ``BLENDER`` names another binary. The Mac's own Blender.app is not used.
"""

import argparse
import os
import subprocess
import sys
import time
import uuid

_SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from common import paths
from harness import runs, settings

RUN_ASSET = os.path.join(_SCRIPTS_DIR, "harness", "run_asset.py")
DEFAULT_BLENDER = os.path.join(os.path.dirname(_SCRIPTS_DIR), "scripts", "blender-docker")
BLENDER_FLAGS = ("--background", "--factory-startup")

_LOG_TAIL_LINES = 40


def blender_executable():
    return os.environ.get("BLENDER") or DEFAULT_BLENDER


def docker_image():
    """The image scripts/blender-docker runs: ``BLENDER_DOCKER_IMAGE``, or the pinned version's tag."""
    return os.environ.get("BLENDER_DOCKER_IMAGE") or "blender-llm-pipeline/blender:" + settings.BLENDER_VERSION


def blender_version(blender=None):
    """The version ``blender --version`` reports, such as ``"5.2.3"``, or None if it can't be run."""
    try:
        output = subprocess.run([blender or blender_executable(), "--version"], capture_output=True, text=True,
                                timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    for line in output.splitlines():
        if line.startswith("Blender "):
            return line.split()[1]
    return None


def blender_available(blender=None):
    """``(ok, why not)``: the binary exists and, for the Docker wrapper, its image has been built."""
    blender = blender or blender_executable()
    if not os.path.exists(blender):
        return False, "Blender not found at {}; set BLENDER to override".format(blender)
    if os.path.basename(blender) == "blender-docker":
        try:
            missing = subprocess.run(["docker", "image", "inspect", docker_image()], capture_output=True).returncode
        except FileNotFoundError:
            return False, "docker isn't installed"
        if missing:
            return False, "the image {} isn't built: see docker/blender/Dockerfile".format(docker_image())
    return True, ""


def launch(asset_path, run_dir, samples=None, quality=None, projection=None, azimuth_offset=None,
           iteration=None, name=None, blender=None, timeout=None, auto_frame=False):
    """Render ``asset_path`` into the existing, empty ``run_dir``; return the completed process.

    The process's stdout holds stdout and stderr combined, exactly as written to blender.log.
    After ``timeout`` seconds Blender is killed and the run is recorded with status "timeout".
    """
    run_dir = str(run_dir)
    if os.path.exists(runs.result_path(run_dir)):
        raise ValueError("{} already holds a result; run directories are immutable".format(run_dir))

    script_args = ["--asset", str(asset_path), "--out", run_dir]
    for flag, value in (
        ("--quality", quality),
        ("--samples", samples),
        ("--projection", projection),
        ("--azimuth-offset", azimuth_offset),
        ("--iteration", iteration),
        ("--name", name),
    ):
        if value is not None:
            script_args += [flag, str(value)]
    if auto_frame:
        script_args.append("--auto-frame")

    process, output, timed_out, duration, command = run_blender(
        RUN_ASSET, script_args, os.path.join(run_dir, runs.LOG_FILENAME), blender, timeout)

    if not os.path.exists(runs.result_path(run_dir)):
        tail = "\n".join(output.splitlines()[-_LOG_TAIL_LINES:])
        result = runs.new_result(name or runs.asset_name(asset_path))
        result["iteration"] = iteration
        result["duration_s"] = duration
        if timed_out:
            result["status"] = "timeout"
            reason = "Killed after the {}s timeout.".format(timeout)
        else:
            result["status"] = "render_error"
            reason = "Blender exited with code {} without writing {}.".format(
                process.returncode, runs.RESULT_FILENAME
            )
        result["traceback"] = "{} Last lines of {}:\n{}".format(reason, runs.LOG_FILENAME, tail)
        runs.write_result(run_dir, result)
    return subprocess.CompletedProcess(command, process.returncode, output)


def run_blender(script, script_args, log_path, blender=None, timeout=None):
    """Run ``script`` in a fresh Blender with the harness flags; return ``(process, output, timed_out,
    duration, command)``.

    Blender's stdout and stderr, combined, are written to ``log_path`` (which must not exist). After
    ``timeout`` seconds Blender is killed, and its container too when ``blender`` is
    ``scripts/blender-docker``.
    """
    blender = blender or blender_executable()
    env = dict(os.environ)
    container = None
    if os.path.basename(blender) == "blender-docker":
        # Killing the docker CLI leaves its container running, so name it to remove it on timeout.
        container = "blender-llm-{}".format(uuid.uuid4().hex[:12])
        env["BLENDER_DOCKER_NAME"] = container

    command = [blender, *BLENDER_FLAGS, "--python", script, "--", *script_args]
    started = time.monotonic()
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        env=env,
    )
    timed_out = False
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        if container:
            subprocess.run(["docker", "rm", "-f", container], capture_output=True)
        process.kill()
        output, _ = process.communicate()
    duration = round(time.monotonic() - started, 2)

    with open(log_path, "x") as log:
        log.write(output)
    return process, output, timed_out, duration, command


def new_run(asset_path, runs_root=paths.RUNS_DIR, name=None, **launch_kwargs):
    """Allocate a fresh run directory for the asset, render into it, and return the directory.

    ``name`` overrides the asset name taken from the file, e.g. when re-rendering a run's asset.py.
    """
    name = name or runs.asset_name(asset_path)
    run_dir = runs.new_run_dir(runs_root, name)
    launch(asset_path, run_dir, name=name, **launch_kwargs)
    return run_dir


def _display_path(path):
    path = os.path.abspath(str(path))
    relative = os.path.relpath(path)
    return path if relative.startswith(os.pardir) else relative


def summary(run_dir, result):
    """One line per run: status, duration, the cheap metrics and where it lives."""
    metrics = result["metrics"] or {}
    template = "{status}  {duration}s  coverage={coverage}{clipped} objects={objects} polygons={polygons} " \
        "bbox={bbox}  {run_dir}"
    return template.format(
        status=result["status"],
        clipped=" CLIPPED" if metrics.get("clipped") else "",
        duration=result["duration_s"],
        coverage=metrics.get("alpha_coverage"),
        objects=metrics.get("object_count"),
        polygons=metrics.get("polygon_count"),
        bbox=metrics.get("bbox"),
        run_dir=_display_path(run_dir),
    )


def main():
    parser = argparse.ArgumentParser(description="Render an asset into a fresh run directory.")
    parser.add_argument("--asset", required=True, help="Path to the asset .py file.")
    parser.add_argument("--runs-root", default=paths.RUNS_DIR, help="Where run directories go.")
    parser.add_argument("--quality", choices=sorted(settings.QUALITY_SAMPLES))
    parser.add_argument("--samples", type=int, help="Exact sample count; overrides --quality.")
    parser.add_argument("--projection")
    parser.add_argument("--azimuth-offset", type=float, dest="azimuth_offset")
    parser.add_argument("--auto-frame", action="store_true", dest="auto_frame",
                        help="Frame from the asset's measured size, not its CONFIG.")
    args = parser.parse_args()

    run_dir = new_run(
        args.asset,
        args.runs_root,
        samples=args.samples,
        quality=args.quality,
        projection=args.projection,
        azimuth_offset=args.azimuth_offset,
        auto_frame=args.auto_frame,
    )
    result = runs.read_result(run_dir)
    print(summary(run_dir, result))
    if result["traceback"]:
        print(result["traceback"])
    sys.exit(0 if result["status"] == "ok" else 1)


if __name__ == "__main__":
    main()
