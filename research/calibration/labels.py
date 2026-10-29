"""Human labels for the calibration set: the format, a validator, and a progress check.

    python -m research.calibration.labels [labels.jsonl]

One JSON object per line::

    {"render_id": "…", "labeller": "owner", "time": "2026-10-30T09:12:00Z",
     "criteria": [{"criterion": "must_include: a bucket", "verdict": "fail",
                   "clear_cut": true, "note": "no bucket visible"}],
     "example": false}

``criteria`` holds exactly one entry per rubric criterion of the render, as listed in
``manifest.json``. A render may be labelled once per labeller, so the owner can relabel a sample
under a second name (e.g. ``owner-retest``) to measure their own consistency. Records with
``"example": true`` are samples and never count.
"""

import argparse
import json
import os
import sys

from research import rubric
from research.calibration.build_set import CALIBRATION_DIR, MANIFEST_PATH

LABELS_PATH = os.path.join(CALIBRATION_DIR, "labels.jsonl")
FIELDS = ("render_id", "labeller", "time", "criteria", "example")
CRITERION_FIELDS = ("criterion", "verdict", "clear_cut", "note")


def load(path):
    """``[(line_number, record)]`` for every non-blank line. Raises ValueError on invalid JSON."""
    records = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    records.append((number, json.loads(line)))
                except ValueError as exc:
                    raise ValueError("line {}: not JSON: {}".format(number, exc)) from exc
    return records


def load_manifest(path=MANIFEST_PATH):
    with open(path, encoding="utf-8") as handle:
        return {item["id"]: item for item in json.load(handle)["renders"]}


def problems(record, manifest):
    """Everything wrong with one label record, as sentences; empty when it's valid."""
    if not isinstance(record, dict):
        return ["not a JSON object"]
    found = []
    if sorted(record) != sorted(FIELDS):
        found.append("fields must be exactly {}".format(", ".join(FIELDS)))
    for field in ("render_id", "labeller", "time"):
        if not isinstance(record.get(field), str) or not record.get(field):
            found.append("{} must be a non-empty string".format(field))
    if not isinstance(record.get("example"), bool):
        found.append("example must be true or false")
    entry = manifest.get(record.get("render_id"))
    if entry is None:
        found.append("render_id {!r} is not in the manifest".format(record.get("render_id")))
    criteria = record.get("criteria")
    if not isinstance(criteria, list):
        return found + ["criteria must be a list"]

    for index, item in enumerate(criteria, 1):
        where = "criteria[{}]".format(index)
        if not isinstance(item, dict) or sorted(item) != sorted(CRITERION_FIELDS):
            found.append("{}: fields must be exactly {}".format(where, ", ".join(CRITERION_FIELDS)))
            continue
        if item["verdict"] not in rubric.VERDICTS:
            found.append("{}: verdict must be one of {}".format(where, ", ".join(rubric.VERDICTS)))
        if not isinstance(item["clear_cut"], bool):
            found.append("{}: clear_cut must be true or false".format(where))
        if not isinstance(item["note"], str):
            found.append("{}: note must be a string (empty for none)".format(where))
    if entry is not None:
        expected = [criterion["key"] for criterion in entry["criteria"]]
        given = [item.get("criterion") for item in criteria if isinstance(item, dict)]
        missing = [key for key in expected if key not in given]
        extra = [key for key in given if key not in expected]
        if missing:
            found.append("missing criteria: {}".format(missing))
        if extra:
            found.append("criteria not in this render's rubric: {}".format(extra))
        if len(given) != len(set(given)):
            found.append("a criterion is labelled more than once")
    return found


def check(records, manifest):
    """``(problems, progress)``: every problem as ``line N: …``, and ``{labeller: set(render ids)}``."""
    found, progress, seen = [], {}, set()
    for number, record in records:
        found += ["line {}: {}".format(number, problem) for problem in problems(record, manifest)]
        if not isinstance(record, dict) or record.get("example"):
            continue
        key = (record.get("render_id"), record.get("labeller"))
        if key in seen:
            found.append("line {}: {} is labelled twice by {}; keep one".format(number, *key))
        seen.add(key)
        progress.setdefault(record.get("labeller"), set()).add(record.get("render_id"))
    return found, progress


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check labels against the manifest and show progress.")
    parser.add_argument("path", nargs="?", default=LABELS_PATH)
    args = parser.parse_args(argv)
    manifest = load_manifest()
    if not os.path.exists(args.path):
        print("{} doesn't exist yet: 0 of {} renders labelled".format(args.path, len(manifest)))
        return 0
    try:
        records = load(args.path)
    except ValueError as exc:
        print("PROBLEM {}".format(exc))
        return 1
    found, progress = check(records, manifest)
    for problem in found:
        print("PROBLEM " + problem)
    for labeller, render_ids in sorted(progress.items()):
        print("{}: {} of {} renders labelled".format(labeller, len(render_ids & set(manifest)), len(manifest)))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
