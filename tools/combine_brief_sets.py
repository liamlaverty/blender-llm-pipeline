"""Copy every brief from several brief sets into one new set, each renamed after the folder it came from.

    python tools/combine_brief_sets.py research/briefs/small-town-combined-briefs \\
        research/briefs/small-town-edinburgh-briefs research/briefs/small-town-suburbia-briefs

Each source is a folder of brief sets (e.g. ``small-town-edinburgh-briefs/scotcity-06-interwar-briefs/``)
or a brief set itself. A brief ``<set folder>/<name>.md`` is copied as
``<set folder>_<name>.md``, with the folder's hyphens turned into underscores: brief ids must be
snake_case (``research.briefs``), so ``scotcity-06-interwar-briefs/council_semi.md`` becomes
``scotcity_06_interwar_briefs_council_semi.md``. Files starting with ``_`` (``_set.json``,
``_theme.md``) aren't briefs and aren't copied, except one ``_set.json``: every source set's must be
identical, since the combined set has one set of rules.

The destination must not exist yet, so a combined set is never mixed with an older one.
"""

import argparse
import json
import os
import shutil
import sys

SET_RULES = "_set.json"


def brief_sets(source):
    """The brief-set folders under ``source``: its subfolders holding briefs, or ``source`` itself."""
    def has_briefs(path):
        return any(name.endswith(".md") and not name.startswith("_") for name in os.listdir(path))

    subfolders = sorted(os.path.join(source, name) for name in os.listdir(source)
                        if os.path.isdir(os.path.join(source, name)))
    found = [path for path in subfolders if has_briefs(path)]
    return found or ([source] if has_briefs(source) else [])


def plan(sources):
    """``([(source path, new name)], set rules)``, or raise ValueError naming every problem."""
    copies, rules, problems = [], None, []
    for source in sources:
        sets = brief_sets(source)
        if not sets:
            problems.append("{}: no briefs found".format(source))
        for folder in sets:
            prefix = os.path.basename(os.path.normpath(folder)).replace("-", "_")
            for name in sorted(os.listdir(folder)):
                if name.endswith(".md") and not name.startswith("_"):
                    copies.append((os.path.join(folder, name), "{}_{}".format(prefix, name)))
            rules_path = os.path.join(folder, SET_RULES)
            if os.path.exists(rules_path):
                with open(rules_path, encoding="utf-8") as handle:
                    these = json.load(handle)
                if rules is None:
                    rules = these
                elif these != rules:
                    problems.append("{}: set rules {} differ from {}".format(rules_path, these, rules))
    names = [name for _, name in copies]
    clashes = sorted({name for name in names if names.count(name) > 1})
    if clashes:
        problems.append("two briefs would share a name: {}".format(clashes))
    if problems:
        raise ValueError("\n".join(problems))
    return copies, rules


def combine(destination, sources, log=print):
    if os.path.exists(destination):
        raise ValueError("{} already exists; choose a new folder".format(destination))
    copies, rules = plan(sources)
    os.makedirs(destination)
    for path, name in copies:
        shutil.copyfile(path, os.path.join(destination, name))
    if rules is not None:
        with open(os.path.join(destination, SET_RULES), "w", encoding="utf-8") as handle:
            json.dump(rules, handle)
            handle.write("\n")
    log("copied {} briefs into {}{}".format(len(copies), destination, " with " + SET_RULES if rules else ""))
    return copies


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("destination", help="the new brief-set folder (must not exist)")
    parser.add_argument("sources", nargs="+", help="folders of brief sets, or brief sets")
    args = parser.parse_args(argv)
    try:
        combine(args.destination, args.sources)
    except ValueError as exc:
        print("refused:\n{}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
