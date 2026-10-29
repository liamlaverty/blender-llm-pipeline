"""Build the calibration set: ``sources.json`` in, ``manifest.json`` and ``set/<render-id>/`` out.

    BLENDER=scripts/blender-docker python -m research.calibration.build_set

``sources.json`` (versioned) lists every render: its id, category, the brief it's judged against,
and where it comes from: an ``asset`` file to render, or an existing ``run`` directory. The builder
renders the assets into ``runs/calibration/``, copies each run's four views, ``asset.py`` and
``result.json`` into ``set/<render-id>/`` (git-ignored), and writes ``manifest.json`` (versioned)
with the images' SHA-256s, the brief text, the rubric criteria and the scale paragraph.

It's idempotent. An entry already in the manifest is never re-rendered: its images are re-copied
from the run directory it records if ``set/`` lost them, and their hashes must still match. So
rerunning never changes an id or a hash, and a label can't silently end up describing a
different image.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys

from research import REPO_ROOT, RESEARCH_DIR
from research import briefs as briefs_module
from research import checks, rubric, scale

CALIBRATION_DIR = os.path.join(RESEARCH_DIR, "calibration")
SOURCES_PATH = os.path.join(CALIBRATION_DIR, "sources.json")
MANIFEST_PATH = os.path.join(CALIBRATION_DIR, "manifest.json")
SET_DIR = os.path.join(CALIBRATION_DIR, "set")
RUNS_ROOT = os.path.join(REPO_ROOT, "runs", "calibration")

CATEGORIES = ("existing", "broken", "text_trap", "size_wrong", "model")
EXPECT_KEYS = ("status", "min_coverage", "max_coverage", "clipped")
SOURCE_KEYS = {"id", "category", "brief", "purpose", "asset", "run", "expect"}
_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_.-]*$")


class BuildError(Exception):
    pass


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 16), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def _repo_path(path):
    return path if os.path.isabs(path) else os.path.join(REPO_ROOT, path)


def _portable(path):
    """``path`` relative to the repo root, with forward slashes, for the versioned manifest."""
    return os.path.relpath(os.path.abspath(path), REPO_ROOT).replace(os.sep, "/")


def load_sources(path=SOURCES_PATH, briefs_dir=briefs_module.BRIEFS_DIR):
    """The entries of ``sources.json``, checked; raise BuildError listing every problem."""
    entries = _read_json(path)["renders"]
    problems, seen = [], set()
    for number, entry in enumerate(entries, 1):
        where = "entry {} ({})".format(number, entry.get("id", "no id"))
        unknown = set(entry) - SOURCE_KEYS
        if unknown:
            problems.append("{}: unknown key(s) {}".format(where, sorted(unknown)))
        if not _ID_PATTERN.match(entry.get("id", "")):
            problems.append("{}: id must be lower-case letters, digits, '_', '.' or '-'".format(where))
        if entry.get("id") in seen:
            problems.append("{}: id repeated".format(where))
        seen.add(entry.get("id"))
        if entry.get("category") not in CATEGORIES:
            problems.append("{}: category must be one of {}".format(where, ", ".join(CATEGORIES)))
        if not os.path.isfile(os.path.join(briefs_dir, "{}.md".format(entry.get("brief")))):
            problems.append("{}: no brief {!r}".format(where, entry.get("brief")))
        if ("asset" in entry) == ("run" in entry):
            problems.append("{}: give exactly one of 'asset' or 'run'".format(where))
        elif "asset" in entry and not os.path.isfile(_repo_path(entry["asset"])):
            problems.append("{}: no asset file {}".format(where, entry["asset"]))
        elif "run" in entry and not os.path.isfile(os.path.join(_repo_path(entry["run"]), "result.json")):
            problems.append("{}: no result.json in {}".format(where, entry["run"]))
        if set(entry.get("expect") or {}) - set(EXPECT_KEYS):
            problems.append("{}: expect takes only {}".format(where, ", ".join(EXPECT_KEYS)))
    if problems:
        raise BuildError("sources.json:\n  " + "\n  ".join(problems))
    return entries


def expectation_problems(expect, result):
    """How ``result`` misses what the entry's ``expect`` says, as sentences; empty when it matches."""
    metrics = result.get("metrics") or {}
    coverage = metrics.get("alpha_coverage")
    problems = []
    if "status" in expect and result.get("status") != expect["status"]:
        problems.append("status is {}, expected {}".format(result.get("status"), expect["status"]))
    if "min_coverage" in expect and (coverage is None or coverage < expect["min_coverage"]):
        problems.append("coverage {} is below {}".format(coverage, expect["min_coverage"]))
    if "max_coverage" in expect and (coverage is None or coverage > expect["max_coverage"]):
        problems.append("coverage {} is above {}".format(coverage, expect["max_coverage"]))
    if "clipped" in expect and metrics.get("clipped") != expect["clipped"]:
        problems.append("clipped is {}, expected {}".format(metrics.get("clipped"), expect["clipped"]))
    return problems


def default_render(asset_path, render_id):
    """Render ``asset_path`` with the harness into ``runs/calibration/``; return the run directory.

    At the "fast" preset, as loop iterations are, so hand-made renders can't be told apart from
    model-written ones by their render quality.
    """
    from harness import runner

    return runner.new_run(asset_path, runs_root=RUNS_ROOT, name=render_id, quality="fast")


def views(result):
    """``{direction: path relative to the run}`` for a run's four views, e.g. ``looking-north``."""
    found = {}
    for relative in (result.get("outputs") or {}).get("views") or []:
        found[relative.replace("\\", "/").split("/")[0]] = relative
    return found


def _copy_run(run_dir, target):
    """Copy a run's views, asset.py and result.json into ``target``; return ``{direction: sha256}``."""
    result = _read_json(os.path.join(run_dir, "result.json"))
    found = views(result)
    if result.get("status") != "ok" or len(found) != 4:
        raise BuildError("{} has status {} and {} view(s); only a rendered run can be labelled".format(
            _portable(run_dir), result.get("status"), len(found)))
    if os.path.isdir(target):
        shutil.rmtree(target)
    os.makedirs(target)
    hashes = {}
    for direction, relative in sorted(found.items()):
        destination = os.path.join(target, direction + ".png")
        shutil.copyfile(os.path.join(run_dir, relative), destination)
        hashes[direction] = sha256(destination)
    for name in ("asset.py", "result.json"):
        shutil.copyfile(os.path.join(run_dir, name), os.path.join(target, name))
    return hashes


def _set_is_intact(target, images):
    return all(os.path.isfile(os.path.join(target, direction + ".png"))
               and sha256(os.path.join(target, direction + ".png")) == digest
               for direction, digest in images.items())


def _same_source(old, entry):
    return old.get("source") == _source(entry) and old.get("brief") == entry["brief"]


def _source(entry):
    return {"asset": entry["asset"]} if "asset" in entry else {"run": entry["run"]}


def build(sources_path=SOURCES_PATH, manifest_path=MANIFEST_PATH, set_dir=SET_DIR,
          briefs_dir=briefs_module.BRIEFS_DIR, render=default_render, out=None):
    """Bring the manifest and ``set/`` up to date with the sources. Returns the problems found."""
    out = out or sys.stdout
    entries = load_sources(sources_path, briefs_dir)
    previous = {}
    if os.path.exists(manifest_path):
        previous = {item["id"]: item for item in _read_json(manifest_path)["renders"]}

    manifest, problems = [], []
    for entry in entries:
        render_id = entry["id"]
        target = os.path.join(set_dir, render_id)
        brief = briefs_module.parse(os.path.join(briefs_dir, entry["brief"] + ".md"))
        old = previous.get(render_id)
        if old and not _same_source(old, entry):
            problems.append("{}: its source or brief changed in sources.json. Give it a new id, so "
                            "labels made for the old one aren't applied to the new one".format(render_id))
            manifest.append(old)
            continue

        if old:
            run_dir = _repo_path(old["run_dir"])
            if not _set_is_intact(target, old["images"]):
                if not os.path.isdir(run_dir):
                    problems.append("{}: set/ lost its images and {} is gone".format(render_id, old["run_dir"]))
                    manifest.append(old)
                    continue
                images = _copy_run(run_dir, target)
                if images != old["images"]:
                    problems.append("{}: the images in {} no longer match the manifest's hashes".format(
                        render_id, old["run_dir"]))
                    manifest.append(old)
                    continue
                print("{}: re-copied from {}".format(render_id, old["run_dir"]), file=out)
            images = old["images"]
        else:
            if "asset" in entry:
                print("{}: rendering {}".format(render_id, entry["asset"]), file=out)
                run_dir = str(render(_repo_path(entry["asset"]), render_id))
            else:
                run_dir = _repo_path(entry["run"])
            images = _copy_run(run_dir, target)
            print("{}: added from {}".format(render_id, _portable(run_dir)), file=out)

        result = _read_json(os.path.join(target, "result.json"))
        missed = expectation_problems(entry.get("expect") or {}, result)
        if missed:
            problems.append("{}: doesn't match its purpose: {}".format(render_id, "; ".join(missed)))
        brief_path = os.path.join(briefs_dir, entry["brief"] + ".md")
        asset_digest = sha256(_repo_path(entry["asset"])) if "asset" in entry else None
        if old and old.get("asset_sha256") != asset_digest:
            problems.append("{}: {} changed since it was rendered. To use the new version, remove the "
                            "entry from manifest.json (if it has no labels yet) or give it a new id".format(
                                render_id, entry["asset"]))
        if old and old.get("brief_sha256") != sha256(brief_path):
            print("{}: brief {} changed since this entry was added; check its labels".format(
                render_id, entry["brief"]), file=out)
        manifest.append({
            "id": render_id,
            "category": entry["category"],
            "purpose": entry.get("purpose"),
            "brief": entry["brief"],
            "source": _source(entry),
            "run_dir": _portable(run_dir),
            "images": images,
            "asset_sha256": asset_digest if not old else old.get("asset_sha256"),
            "brief_sha256": sha256(brief_path),
            "brief_title": brief.title,
            "brief_size": brief.size,
            "brief_text": brief.markdown(),
            "criteria": [criterion.as_dict() for criterion in rubric.criteria(brief)],
            "scale": scale.describe_scale(result),
            "size_check": checks.size_check(brief, result),
        })

    dropped = sorted(set(previous) - {entry["id"] for entry in entries})
    for render_id in dropped:
        print("{}: no longer in sources.json; dropped from the manifest".format(render_id), file=out)
    _write_json(manifest_path, {"renders": manifest})
    counts = {}
    for item in manifest:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    print("{} renders: {}".format(len(manifest), ", ".join(
        "{} {}".format(counts[category], category) for category in CATEGORIES if category in counts)), file=out)
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.parse_args(argv)
    problems = build()
    for problem in problems:
        print("PROBLEM " + problem, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
