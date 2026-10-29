"""Split the briefs into training and held-out sets, once, before any prompt is tuned.

    python -m research.split_briefs [--seed 20261029] [--force]

A third of each tier, rounded up, is held out by a seeded random draw: never a hand pick. Held-out
briefs are never used to tune prompts. Re-splitting after tuning would leak them into training, so
an existing split.json is only replaced with --force. Briefs added later count as training.
"""

import argparse
import datetime
import json
import math
import random
import sys

from research import briefs as briefs_module

DEFAULT_SEED = 20261029
HELD_OUT_FRACTION = 1 / 3
# Below this the split is too small to mean anything; see the plan's noise floor.
MIN_BRIEFS = 20


def make_split(briefs, seed=DEFAULT_SEED):
    """Return ``{"seed", "training", "held_out"}``. Deterministic for a given seed and brief set."""
    rng = random.Random(seed)
    held_out = []
    for tier in briefs_module.TIERS:
        ids = sorted(brief.id for brief in briefs if brief.tier == tier)
        held_out += rng.sample(ids, math.ceil(len(ids) * HELD_OUT_FRACTION))
    held_out = sorted(held_out)
    training = sorted(brief.id for brief in briefs if brief.id not in set(held_out))
    return {"seed": seed, "training": training, "held_out": held_out}


def write_split(split, path, force=False, now=None):
    """Write ``split`` to ``path``, refusing to replace an existing file unless ``force``."""
    record = dict(split, created=(now or datetime.datetime.now(datetime.timezone.utc)).isoformat())
    with open(path, "w" if force else "x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.split_briefs", description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--force", action="store_true", help="Replace an existing split.json.")
    parser.add_argument("--min-briefs", type=int, default=MIN_BRIEFS)
    args = parser.parse_args(argv)

    briefs = briefs_module.load_all()
    if len(briefs) < args.min_briefs:
        print("Only {} brief(s); write at least {} before splitting (or pass --min-briefs).".format(
            len(briefs), args.min_briefs))
        return 1
    if args.force:
        print("warning: replacing split.json. If any prompt has been tuned since the last split, "
              "held-out briefs have leaked into training.")
    split = make_split(briefs, args.seed)
    try:
        write_split(split, briefs_module.SPLIT_PATH, force=args.force)
    except FileExistsError:
        print("{} already exists. Splitting again would leak held-out briefs; pass --force only "
              "if no prompt has been tuned yet.".format(briefs_module.SPLIT_PATH))
        return 1
    print("Wrote {}: {} training, {} held out.".format(
        briefs_module.SPLIT_PATH, len(split["training"]), len(split["held_out"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
