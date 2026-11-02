"""Run directories and result.json, shared by the in-Blender entrypoint and the host launcher.

Every render gets its own directory under ``<runs_root>/<asset>/<UTC timestamp>-<nnn>/``. Once its
result.json is written, nothing may change it. This module never imports bpy.
"""

import datetime
import json
import os

SOURCE_FILENAME = "asset.py"
BLEND_FILENAME = "asset.blend"
GLB_FILENAME = "asset.glb"
SHEET_FILENAME = "all-directions.png"
RESULT_FILENAME = "result.json"
LOG_FILENAME = "blender.log"

# "timeout" is written by the host-side loop driver, since a killed process cannot write its own.
STATUSES = ("ok", "contract_error", "build_error", "render_error", "timeout")


def asset_name(asset_path):
    """Name an asset after its file: ``workspace/toon_house.py`` -> ``toon-house``."""
    stem = os.path.splitext(os.path.basename(str(asset_path)))[0]
    return stem.replace("_", "-")


def new_run_dir(runs_root, asset, now=None):
    """Create and return a fresh run directory. Names sort chronologically as plain strings."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    # UTC so runs never sort out of order across a DST change.
    stamp = now.astimezone(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    parent = os.path.join(str(runs_root), asset)
    os.makedirs(parent, exist_ok=True)

    # The counter separates runs started within the same second; mkdir claims a name atomically.
    for counter in range(1000):
        path = os.path.join(parent, "{}-{:03d}".format(stamp, counter))
        try:
            os.mkdir(path)
        except FileExistsError:
            continue
        return path
    raise RuntimeError("More than 1000 runs of {!r} started in one second".format(asset))


def new_result(asset):
    """A result with every field present. Unknown or failed fields stay None (null), never absent."""
    return {
        "status": None,
        "asset": asset,
        "iteration": None,
        "duration_s": None,
        "traceback": None,
        "blender_version": None,
        "render": None,
        "config": None,
        "outputs": None,
        "metrics": None,
    }


def result_path(run_dir):
    return os.path.join(str(run_dir), RESULT_FILENAME)


def write_result(run_dir, result):
    # Exclusive create: a run's result is written once and never replaced.
    with open(result_path(run_dir), "x") as handle:
        json.dump(result, handle, indent=2)
        handle.write("\n")


def read_result(run_dir):
    with open(result_path(run_dir)) as handle:
        return json.load(handle)
