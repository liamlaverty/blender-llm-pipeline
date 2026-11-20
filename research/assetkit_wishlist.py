"""Merge an experiment's per-call assetkit wishlists into one document for the owner to read.

    python -m research.assetkit_wishlist experiments/<id>

Reads ``experiments/<id>/assetkit-wishlist/<variant>/<slot>/<brief>/<iteration>-<role>.md`` (written by
``research.claude_code`` after each builder call) and writes ``experiments/<id>/assetkit-wishlist.md``:
the function names asked for most often first (any ``name(`` in a wishlist counts once per file),
then every wishlist, grouped by brief and in iteration order. The wishlists are the agents' own
text: they're shown, never run, and nothing feeds them back into a run.
"""

import argparse
import collections
import os
import re
import sys

_CALL = re.compile(r"`?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_IGNORED = {"print", "range", "len", "min", "max", "abs", "int", "float", "str", "list", "dict", "tuple"}


def collect(experiment_dir):
    """``{brief path: [(file name, text), …]}``, in iteration order."""
    root = os.path.join(experiment_dir, "assetkit-wishlist")
    found = collections.OrderedDict()
    for directory, _, files in sorted(os.walk(root)):
        for name in sorted(f for f in files if f.endswith(".md")):
            with open(os.path.join(directory, name), encoding="utf-8", errors="replace") as handle:
                found.setdefault(os.path.relpath(directory, root), []).append((name, handle.read().strip()))
    return found


def merge(experiment_dir):
    found = collect(experiment_dir)
    counts = collections.Counter()
    for entries in found.values():
        for _, text in entries:
            counts.update({name for name in _CALL.findall(text) if name not in _IGNORED})
    lines = ["# Assetkit wishlist: {}".format(os.path.basename(os.path.normpath(experiment_dir))), "",
             "Merged from {} wishlists across {} loops. The agents' own words, unedited.".format(
                 sum(len(e) for e in found.values()), len(found)), ""]
    if counts:
        lines += ["## Most requested", "", "| Function or parameter | Wishlists naming it |", "|---|---|"]
        lines += ["| `{}` | {} |".format(name, count) for name, count in counts.most_common(25)]
        lines.append("")
    for loop, entries in found.items():
        lines += ["## {}".format(loop), ""]
        for name, text in entries:
            lines += ["### {}".format(name[:-3]), "", text, ""]
    path = os.path.join(experiment_dir, "assetkit-wishlist.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.assetkit_wishlist", description=__doc__.splitlines()[0])
    parser.add_argument("experiment_dir")
    args = parser.parse_args(argv)
    print(merge(args.experiment_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
