"""Briefs: the tasks the experiment runs on, one markdown file each in research/briefs/.

    python -m research.briefs check [paths or directories...]

A subdirectory, such as research/briefs/edinburgh-briefs/, holds a separate set: an experiment
uses it through its config's ``brief_dir``, and runs only that directory's briefs.

A brief describes an object, never the code. Its "Must include" items become the judge's rubric
criteria, so the parser is strict on purpose: a vague or missing field becomes an unscoreable
criterion later. The format is documented, field by field, in research/briefs/_template.md.

Files whose names start with ``_`` (the template) are not briefs.
"""

import argparse
import collections
import dataclasses
import json
import os
import re
import sys

from research import RESEARCH_DIR

BRIEFS_DIR = os.path.join(RESEARCH_DIR, "briefs")
SPLIT_PATH = os.path.join(BRIEFS_DIR, "split.json")

TIERS = ("easy", "medium", "hard", "stress")
MUST_INCLUDE_RANGE = (2, 8)
MUST_NOT_INCLUDE_MAX = 4

# Tier balance, checked across the whole set: warnings only, because a set being written is
# always unbalanced.
MIN_PER_TIER = 4
MAX_TIER_SHARE = 0.4

_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_FIELD = re.compile(r"^(tier|size|plot|must include|must not include)\s*:\s*(.*)$", re.IGNORECASE)
_BULLET = re.compile(r"^[-*]\s+(.*)$")
_SIZE_WITH_UNIT = re.compile(r"\d+(?:\.\d+)?\s*(?:mm|cm|m|metres?|meters?)\b", re.IGNORECASE)
_PLOT = re.compile(r"^(\d+(?:\.\d+)?)\s*m\s*[×x]\s*(\d+(?:\.\d+)?)\s*m\.?$", re.IGNORECASE)
# "Must not include" wording that describes a plot limit, which the Plot: line measures instead.
_PLOT_WORDS = re.compile(r"\bplot\b|\bsquare\b|outside the", re.IGNORECASE)
# The plot limit as most briefs still write it, in "Must not include": measurable as it stands.
_PLOT_ITEM = re.compile(r"^any part outside (?:the|an?) (\d+(?:\.\d+)?)\s*m\s*[×x]\s*(\d+(?:\.\d+)?)\s*m "
                        r"(?:plot|square|strip)$", re.IGNORECASE)
# "12 m wide", "8 m tall to the ridge", "36 m to the top of the steeple": a length and what it measures.
_SIZE_PART = re.compile(r"(\d+(?:\.\d+)?)\s*m\b\s*(across|wide|long|deep|tall|to the)?", re.IGNORECASE)
_HORIZONTAL_WORDS = ("across", "wide", "long", "deep")


@dataclasses.dataclass(frozen=True)
class Brief:
    id: str
    path: str
    title: str
    tier: str
    description: str
    size: str
    must_include: tuple
    must_not_include: tuple
    plot: tuple = None  # (x, y) in metres, centred on the origin; None when the brief sets no plot

    def markdown(self):
        """The brief as the rewriter and judge see it: comments stripped, fields in a fixed order.

        The tier is left out. It is experiment metadata, and would only invite the model to
        grade its own difficulty.
        """
        lines = ["# " + self.title, "", self.description, "", "Size: " + self.size]
        if self.plot:
            lines.append("Plot: {:g} m × {:g} m".format(*self.plot))
        lines += ["", "Must include:"]
        lines += ["- " + item for item in self.must_include]
        if self.must_not_include:
            lines += ["", "Must not include:"]
            lines += ["- " + item for item in self.must_not_include]
        return "\n".join(lines) + "\n"


class BriefError(Exception):
    """A brief that breaks the format. ``problems`` holds one message per broken rule."""

    def __init__(self, path, problems):
        self.path = path
        self.problems = problems
        super().__init__("\n".join(problems))


def brief_id(path):
    return os.path.splitext(os.path.basename(path))[0]


def parse(path):
    """Parse one brief, or raise BriefError listing every problem as ``file:line: field: message``."""
    with open(path, encoding="utf-8") as handle:
        return parse_text(handle.read(), path)


def parse_text(text, path):
    name = os.path.basename(path)
    problems = []

    def problem(line, field, message):
        problems.append("{}:{}: {}: {}".format(name, line, field, message))

    identifier = brief_id(path)
    if not _ID_PATTERN.match(identifier):
        problem(1, "file name", "{!r} must be snake_case (a–z, 0–9, _), e.g. water_well.md; "
                "it becomes the loop's asset file name".format(identifier))

    if text.count("<!--") != len(_COMMENT.findall(text)):
        problem(text[: text.rfind("<!--")].count("\n") + 1, "comment", "`<!--` is never closed")
    # Blank out comments but keep their newlines, so line numbers still match the file.
    text = _COMMENT.sub(lambda match: "\n" * match.group(0).count("\n"), text)
    lines = [(number, line.rstrip()) for number, line in enumerate(text.splitlines(), start=1)]
    content = [(number, line) for number, line in lines if line.strip()]

    title = tier = size = plot = None
    description = []  # paragraphs, each a list of lines
    must_include, must_not_include = [], []
    section = "title"  # title → tier → description → size → [plot] → must include → must not include
    headings = {}  # section → line number of its heading, for problems about the whole list
    last_line = lines[-1][0] if lines else 1

    for number, line in content:
        stripped = line.strip()
        field = _FIELD.match(stripped)
        key = field.group(1).lower() if field else None
        value = field.group(2).strip() if field else None

        if section == "title":
            if not stripped.startswith("# ") or not stripped[2:].strip():
                problem(number, "title", "the first line must be the title, e.g. `# Water well`")
                return _fail(path, problems)
            title = stripped[2:].strip()
            section = "tier"
        elif section == "tier":
            if key != "tier":
                problem(number, "Tier", "expected `Tier: easy|medium|hard|stress` straight after the title")
                return _fail(path, problems)
            if value.lower() not in TIERS:
                problem(number, "Tier", "{!r} is not a tier; use one of {}".format(value, ", ".join(TIERS)))
            tier = value.lower()
            section = "description"
        elif section == "description":
            if key == "size":
                if not description:
                    problem(number, "description", "missing: describe the object before `Size:`")
                if not _SIZE_WITH_UNIT.search(value):
                    problem(number, "Size", "needs at least one number with a unit, e.g. `about 2 m across`")
                size = value
                section = "size"
            elif key is not None:
                problem(number, key.capitalize(), "out of order; expected `Size:` after the description")
            elif description and lines[number - 2][1].strip():
                description[-1].append(stripped)  # the line above isn't blank: same paragraph
            else:
                description.append([stripped])
        elif section == "size" and key == "plot":
            match = _PLOT.match(value)
            if not match or not all(float(n) > 0 for n in match.groups()):
                problem(number, "Plot", "expected `Plot: <X> m × <Y> m` with two positive sizes, "
                        "e.g. `Plot: 16 m × 16 m`; got {!r}".format(value))
            else:
                plot = (float(match.group(1)), float(match.group(2)))
            section = "plot"
        elif section in ("size", "plot"):
            if key == "must include":
                if value:
                    problem(number, "Must include", "put items on their own `- ` lines below the heading")
                section = "must include"
                headings[section] = number
            else:
                problem(number, "Must include", "expected `Must include:` (or one `Plot:` line) after "
                        "`Size:`; Size is one line")
                return _fail(path, problems)
        elif section in ("must include", "must not include"):
            bullet = _BULLET.match(stripped)
            items = must_include if section == "must include" else must_not_include
            if bullet and bullet.group(1).strip():
                items.append(bullet.group(1).strip())
            elif line[:1].isspace() and items:
                items[-1] = items[-1] + " " + stripped  # an indented continuation of the last item
            elif key == "must not include" and section == "must include":
                if value:
                    problem(number, "Must not include", "put items on their own `- ` lines below the heading")
                section = "must not include"
                headings[section] = number
            else:
                label = "Must include" if section == "must include" else "Must not include"
                problem(number, label, "expected a `- item` line, got {!r}".format(stripped))

    if section == "title":
        problem(last_line, "title", "the file is empty")
    elif section == "tier":
        problem(last_line, "Tier", "missing")
    elif section == "description":
        problem(last_line, "Size", "missing")
    elif section in ("size", "plot"):
        problem(last_line, "Must include", "missing")

    if section in ("must include", "must not include"):
        low, high = MUST_INCLUDE_RANGE
        if not low <= len(must_include) <= high:
            problem(headings["must include"], "Must include", "has {} item(s); needs {}–{} atomic, visible "
                    "criteria".format(len(must_include), low, high))
        if len(must_not_include) > MUST_NOT_INCLUDE_MAX:
            problem(headings["must not include"], "Must not include", "has {} item(s); at most {}".format(
                len(must_not_include), MUST_NOT_INCLUDE_MAX))

    if problems:
        return _fail(path, problems)
    return Brief(
        id=identifier,
        path=os.path.abspath(path),
        title=title,
        tier=tier,
        description="\n\n".join(" ".join(paragraph) for paragraph in description),
        size=size,
        must_include=tuple(must_include),
        must_not_include=tuple(must_not_include),
        plot=plot,
    )


def _fail(path, problems):
    raise BriefError(path, problems)


def brief_paths(directory=BRIEFS_DIR):
    return sorted(
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if name.endswith(".md") and not name.startswith("_")
    )


def load_all(directory=BRIEFS_DIR):
    """Every brief in ``directory``, sorted by id. Raises BriefError on the first invalid file."""
    return [parse(path) for path in brief_paths(directory)]


def load_split(path=SPLIT_PATH):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def held_out_ids(split):
    return set(split["held_out"])


def training(briefs, split):
    """Briefs not held out. Briefs added after the split land here, by design."""
    held_out = held_out_ids(split)
    return [brief for brief in briefs if brief.id not in held_out]


def held_out(briefs, split):
    held_out = held_out_ids(split)
    return [brief for brief in briefs if brief.id in held_out]


def balance_warnings(briefs):
    counts = collections.Counter(brief.tier for brief in briefs)
    warnings = []
    for tier in TIERS:
        if counts[tier] < MIN_PER_TIER:
            warnings.append("tier {!r} has {} brief(s); aim for at least {}".format(
                tier, counts[tier], MIN_PER_TIER))
        if briefs and counts[tier] / len(briefs) > MAX_TIER_SHARE:
            warnings.append("tier {!r} is {:.0%} of the set; keep each tier under {:.0%}".format(
                tier, counts[tier] / len(briefs), MAX_TIER_SHARE))
    return warnings


def plot_warnings(brief):
    """A plot limit written as a "Must not include" item can't be graded from an image; Plot: is measured."""
    name = os.path.basename(brief.path)
    return [
        "{}: {!r}: plot limits belong in a `Plot:` line, where they are measured".format(name, item)
        for item in brief.must_not_include
        if _PLOT_WORDS.search(item)
    ]


def plot_from_item(item):
    """``(x, y)`` in metres from an "any part outside the X m × Y m plot" (or "a/an … square/strip") item, or None."""
    match = _PLOT_ITEM.match(item.strip())
    return (float(match.group(1)), float(match.group(2))) if match else None


def stated_size(size):
    """``(widest, tallest)`` in metres from a ``Size:`` line; either is None if the line doesn't say.

    ``widest`` is the largest of the "across", "wide", "long" and "deep" lengths. ``tallest`` is
    the largest of the "tall" and "to the top of …" lengths. A length that measures something else,
    such as "anchored 12 m from the base", is ignored.
    """
    widest = tallest = None
    for number, word in _SIZE_PART.findall(size):
        word = word.lower()
        if word in _HORIZONTAL_WORDS:
            widest = max(widest or 0.0, float(number))
        elif word in ("tall", "to the"):
            tallest = max(tallest or 0.0, float(number))
    return widest, tallest


def size_warnings(brief):
    """The overall size is measured from the Size: line, so it must give a width and a height."""
    widest, tallest = stated_size(brief.size)
    missing = [name for name, value in (("a width (across, wide, long or deep)", widest),
                                        ("a height (tall)", tallest)) if value is None]
    if not missing:
        return []
    return ["{}: Size: doesn't give {}, so that part of the size can't be checked".format(
        os.path.basename(brief.path), " or ".join(missing))]


def split_warnings(briefs, split):
    ids = {brief.id for brief in briefs}
    listed = set(split["training"]) | set(split["held_out"])
    warnings = ["{} is not in split.json, so it counts as training".format(brief_id)
                for brief_id in sorted(ids - listed)]
    warnings += ["split.json lists {}, but there is no such brief".format(brief_id)
                 for brief_id in sorted(listed - ids)]
    return warnings


def check(paths, out=None):
    """Parse each path, print problems and a summary; return the number of invalid files."""
    out = out or sys.stdout
    briefs, failures = [], 0
    for path in paths:
        try:
            briefs.append(parse(path))
        except BriefError as exc:
            failures += 1
            for message in exc.problems:
                print("error  " + message, file=out)

    counts = collections.Counter(brief.tier for brief in briefs)
    print("{} brief(s) valid, {} invalid. By tier: {}".format(
        len(briefs), failures, ", ".join("{} {}".format(tier, counts[tier]) for tier in TIERS)), file=out)

    warnings = balance_warnings(briefs)
    for brief in briefs:
        warnings += plot_warnings(brief)
        warnings += size_warnings(brief)
    # split.json covers the top-level briefs only; a subdirectory's set isn't split.
    top_level = [brief for brief in briefs if os.path.dirname(brief.path) == os.path.abspath(BRIEFS_DIR)]
    if top_level and os.path.exists(SPLIT_PATH):
        warnings += split_warnings(top_level, load_split())
    for warning in warnings:
        print("warning  " + warning, file=out)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.briefs", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="Validate briefs (default: every brief in research/briefs/).")
    check_parser.add_argument("paths", nargs="*", help="brief files, or directories to check every brief in")
    args = parser.parse_args(argv)

    paths = [found for path in args.paths
             for found in (brief_paths(path) if os.path.isdir(path) else [path])] if args.paths else brief_paths()
    if not paths:
        print("No briefs found in {}".format(BRIEFS_DIR))
        return 1
    return 1 if check(paths) else 0


if __name__ == "__main__":
    sys.exit(main())
