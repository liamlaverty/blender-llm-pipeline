"""A rewriter for hand-written assets: each loop renders the file written for its brief.

    BLENDER=scripts/blender-docker python -m research.experiment run research/configs/manual-road-tiles.json \\
        --rewriter research.manual:make

For a brief set at ``research/briefs/<set>/``, the files are ``research/manual/<set>/<brief id>.py``.
The first call hands back the brief's file, and later calls change nothing, so an experiment with
one iteration renders each file once. The run then goes through the research pipeline like any
model's (plot check, review data, staging, approval, the pack). No model is called, so nothing is
spent. Use the variant ``manual``, so the loops don't read as a model's.
"""

import os

from harness.loop import ScriptedRewriter

from research import REPO_ROOT, config as config_module

MANUAL_DIR = os.path.join(REPO_ROOT, "research", "manual")


def asset_path(loop_config):
    """The hand-written file for this loop's brief."""
    brief_set = os.path.basename(os.path.normpath(config_module.brief_dir(loop_config)))
    return os.path.join(MANUAL_DIR, brief_set, loop_config["loop"]["brief_id"] + ".py")


def make(loop_config):
    path = asset_path(loop_config)
    if not os.path.isfile(path):
        raise FileNotFoundError("no hand-written asset for brief {!r}: expected {}".format(
            loop_config["loop"]["brief_id"], os.path.relpath(path, REPO_ROOT)))
    with open(path, encoding="utf-8") as handle:
        return ScriptedRewriter([handle.read()])
