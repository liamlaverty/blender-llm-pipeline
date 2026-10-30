"""Brief format, parser, check command and the training/held-out split."""

import io
import json
import shutil
from pathlib import Path

import pytest

from research import briefs, split_briefs

VALID = """\
# Water well
Tier: medium

A stone well with a wooden roof frame.

Size: about 2 m across, 3 m tall.

Must include:
- a stone wall
- a bucket

Must not include:
- ground plane larger than 4 m
"""


def _write(directory, name, text):
    path = Path(directory) / name
    path.write_text(text)
    return path


def _problems(tmp_path, text, name="brief.md"):
    with pytest.raises(briefs.BriefError) as excinfo:
        briefs.parse(_write(tmp_path, name, text))
    return excinfo.value.problems


# ---------------------------------------------------------------------------
# Valid briefs.
# ---------------------------------------------------------------------------

def test_valid_brief_parses_every_field(tmp_path):
    brief = briefs.parse(_write(tmp_path, "water_well.md", VALID))
    assert brief.id == "water_well"
    assert brief.title == "Water well"
    assert brief.tier == "medium"
    assert brief.description == "A stone well with a wooden roof frame."
    assert brief.size == "about 2 m across, 3 m tall."
    assert brief.must_include == ("a stone wall", "a bucket")
    assert brief.must_not_include == ("ground plane larger than 4 m",)


@pytest.mark.parametrize("path", briefs.brief_paths(), ids=lambda path: Path(path).name)
def test_shipped_briefs_are_valid(path):
    briefs.parse(path)


def test_template_parses_once_copied(tmp_path):
    copy = shutil.copy(Path(briefs.BRIEFS_DIR) / "_template.md", tmp_path / "my_asset.md")
    brief = briefs.parse(copy)
    assert len(brief.must_include) == 2
    assert "TITLE" not in brief.description, "comments must be stripped"


def test_template_is_not_a_brief():
    assert all(not Path(path).name.startswith("_") for path in briefs.brief_paths())


def test_must_not_include_is_optional(tmp_path):
    text = VALID.split("\nMust not include:")[0] + "\n"
    assert briefs.parse(_write(tmp_path, "well.md", text)).must_not_include == ()


def test_comments_keep_line_numbers(tmp_path):
    text = VALID.replace("Tier: medium", "<!--\none\ntwo\n-->\nTier: medium").replace("- a bucket\n", "")
    problems = _problems(tmp_path, text)
    assert problems == ["brief.md:12: Must include: has 1 item(s); needs 2–8 atomic, visible criteria"]


def test_description_keeps_paragraphs_and_continuations_join(tmp_path):
    text = VALID.replace(
        "A stone well with a wooden roof frame.\n",
        "A stone well\nwith a roof.\n\nFor a village.\n",
    ).replace("- a bucket\n", "- a bucket hanging\n  from a rope\n")
    brief = briefs.parse(_write(tmp_path, "well.md", text))
    assert brief.description == "A stone well with a roof.\n\nFor a village."
    assert brief.must_include[-1] == "a bucket hanging from a rope"


def test_markdown_omits_the_tier(tmp_path):
    markdown = briefs.parse(_write(tmp_path, "well.md", VALID)).markdown()
    assert "Tier" not in markdown and "medium" not in markdown
    assert markdown.startswith("# Water well\n") and "- a bucket\n" in markdown


# ---------------------------------------------------------------------------
# Broken briefs: one per rule, each naming the line and field.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        (VALID.replace("Tier: medium\n", ""), "brief.md:3: Tier: expected `Tier: easy|medium|hard|stress`"),
        (VALID.replace("Tier: medium", "Tier: tricky"), "brief.md:2: Tier: 'tricky' is not a tier"),
        (VALID.replace("about 2 m across, 3 m tall.", "medium-sized."), "brief.md:6: Size: needs at least one number"),
        (VALID.replace("2 m across, 3 m tall", "2 across"), "brief.md:6: Size: needs at least one number"),
        (VALID.replace("- a bucket\n", ""), "brief.md:8: Must include: has 1 item(s); needs 2–8"),
        (
            VALID.replace("- a bucket\n", "".join("- item {}\n".format(i) for i in range(8))),
            "Must include: has 9 item(s); needs 2–8",
        ),
        (VALID + "".join("- extra {}\n".format(i) for i in range(4)), "Must not include: has 5 item(s); at most 4"),
        ("Water well\n" + VALID.split("\n", 1)[1], "brief.md:1: title: the first line must be the title"),
        ("", "brief.md:1: title: the file is empty"),
        (VALID.replace("\nSize: about 2 m across, 3 m tall.\n", ""), "brief.md:"),
        (VALID.replace("A stone well with a wooden roof frame.\n", ""), "brief.md:5: description: missing"),
        (VALID.replace("Must include:", "Must includes:"), "brief.md:8: Must include: expected `Must include:`"),
        (VALID.replace("- a bucket", "a bucket"), "brief.md:10: Must include: expected a `- item` line"),
        (VALID.replace("Tier: medium", "Tier: medium\n<!-- never closed"), "comment: `<!--` is never closed"),
    ],
    ids=[
        "missing-tier", "unknown-tier", "size-no-number", "size-no-unit", "one-must-include",
        "nine-must-include", "five-must-not-include", "no-title", "empty", "missing-size",
        "missing-description", "misspelt-heading", "not-a-bullet", "unclosed-comment",
    ],
)
def test_broken_brief_names_line_and_field(tmp_path, text, expected):
    problems = _problems(tmp_path, text)
    assert any(expected in problem for problem in problems), problems


def test_missing_size_is_reported_as_size(tmp_path):
    problems = _problems(tmp_path, VALID.replace("\nSize: about 2 m across, 3 m tall.\n", ""))
    assert any(": Size: missing" in problem or "Must include: out of order" in problem for problem in problems)


def test_file_name_must_be_snake_case(tmp_path):
    problems = _problems(tmp_path, VALID, name="Water-Well.md")
    assert problems == ["Water-Well.md:1: file name: 'Water-Well' must be snake_case (a–z, 0–9, _), "
                        "e.g. water_well.md; it becomes the loop's asset file name"]


def test_every_problem_is_reported(tmp_path):
    text = VALID.replace("Tier: medium", "Tier: tricky").replace("3 m tall", "tall").replace("2 m across", "wide")
    assert len(_problems(tmp_path, text)) == 2


# ---------------------------------------------------------------------------
# The check command.
# ---------------------------------------------------------------------------

def test_check_counts_failures_and_tiers(tmp_path):
    good = _write(tmp_path, "well.md", VALID)
    bad = _write(tmp_path, "bad.md", VALID.replace("Tier: medium", "Tier: tricky"))
    out = io.StringIO()
    assert briefs.check([good, bad], out=out) == 1
    report = out.getvalue()
    assert "error  bad.md:2: Tier:" in report
    assert "1 brief(s) valid, 1 invalid. By tier: easy 0, medium 1, hard 0, stress 0" in report
    assert "warning  tier 'easy' has 0 brief(s)" in report


def test_balance_warnings():
    def brief(tier, i):
        return briefs.Brief("b{}{}".format(tier, i), "", "", tier, "", "", (), ())

    balanced = [brief(tier, i) for tier in briefs.TIERS for i in range(5)]
    assert briefs.balance_warnings(balanced) == []
    lopsided = balanced + [brief("easy", i) for i in range(5, 15)]
    assert briefs.balance_warnings(lopsided) == ["tier 'easy' is 50% of the set; keep each tier under 40%"]


def test_main_checks_the_shipped_briefs(capsys):
    assert briefs.main(["check"]) == 0
    assert "invalid" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The split.
# ---------------------------------------------------------------------------

def _set(counts):
    return [
        briefs.Brief("{}_{:02d}".format(tier, i), "", "", tier, "", "", (), ())
        for tier, count in counts.items()
        for i in range(count)
    ]


def test_split_is_stratified_and_rounds_up():
    split = split_briefs.make_split(_set({"easy": 6, "medium": 7, "hard": 5, "stress": 4}))
    held_out = split["held_out"]
    assert [sum(i.startswith(tier) for i in held_out) for tier in briefs.TIERS] == [2, 3, 2, 2]
    assert not set(held_out) & set(split["training"])
    assert len(held_out) + len(split["training"]) == 22


def test_split_is_deterministic_for_a_seed():
    brief_set = _set({"easy": 6, "medium": 6, "hard": 6, "stress": 6})
    assert split_briefs.make_split(brief_set, 1) == split_briefs.make_split(list(reversed(brief_set)), 1)
    assert split_briefs.make_split(brief_set, 1) != split_briefs.make_split(brief_set, 2)


def test_split_refuses_to_overwrite(tmp_path):
    path = tmp_path / "split.json"
    split = split_briefs.make_split(_set({"easy": 3}))
    split_briefs.write_split(split, path)
    with pytest.raises(FileExistsError):
        split_briefs.write_split(split, path)
    split_briefs.write_split(split, path, force=True)
    assert json.loads(path.read_text())["held_out"] == split["held_out"]


@pytest.fixture
def isolated_split(tmp_path, monkeypatch):
    """Point the split command at a throwaway split.json, so tests never write the real one."""
    path = tmp_path / "split.json"
    monkeypatch.setattr(briefs, "SPLIT_PATH", str(path))
    return path


def test_split_refuses_a_small_set(capsys, monkeypatch, isolated_split):
    monkeypatch.setattr(briefs, "load_all", lambda: _set({"easy": 5}))
    assert split_briefs.main([]) == 1
    assert "before splitting" in capsys.readouterr().out
    assert not isolated_split.exists()


def test_split_command_writes_once(capsys, monkeypatch, isolated_split):
    monkeypatch.setattr(briefs, "load_all", lambda: _set({tier: 6 for tier in briefs.TIERS}))
    assert split_briefs.main([]) == 0
    assert len(json.loads(isolated_split.read_text())["held_out"]) == 8
    assert split_briefs.main([]) == 1, "an existing split is never replaced without --force"
    assert "already exists" in capsys.readouterr().out


def test_new_briefs_count_as_training():
    brief_set = _set({"easy": 3})
    split = {"training": ["easy_00"], "held_out": ["easy_01"]}
    assert [b.id for b in briefs.training(brief_set, split)] == ["easy_00", "easy_02"]
    assert [b.id for b in briefs.held_out(brief_set, split)] == ["easy_01"]
    assert briefs.split_warnings(brief_set, split) == ["easy_02 is not in split.json, so it counts as training"]


# ---------------------------------------------------------------------------
# The Plot: field.
# ---------------------------------------------------------------------------

def _with_plot(line):
    return VALID.replace("Size: about 2 m across, 3 m tall.\n", "Size: about 2 m across, 3 m tall.\n" + line + "\n")


@pytest.mark.parametrize("line, plot", [
    ("Plot: 16 m × 16 m", (16.0, 16.0)),
    ("Plot: 32 m x 16 m", (32.0, 16.0)),
    ("Plot: 4.5m × 4m.", (4.5, 4.0)),
])
def test_plot_parses(tmp_path, line, plot):
    assert briefs.parse(_write(tmp_path, "well.md", _with_plot(line))).plot == plot


def test_plot_is_optional(tmp_path):
    assert briefs.parse(_write(tmp_path, "well.md", VALID)).plot is None


@pytest.mark.parametrize("line", ["Plot: a medium plot", "Plot: 16 m", "Plot: 0 m × 16 m", "Plot: 16 × 16"])
def test_malformed_plot_names_its_line(tmp_path, line):
    problems = _problems(tmp_path, _with_plot(line))
    assert any(problem.startswith("brief.md:7: Plot: expected `Plot: <X> m × <Y> m`") for problem in problems), problems


def test_plot_must_follow_size(tmp_path):
    text = VALID.replace("Tier: medium\n", "Tier: medium\nPlot: 16 m × 16 m\n")
    assert any("Plot: out of order" in problem for problem in _problems(tmp_path, text))


def test_markdown_includes_the_plot(tmp_path):
    markdown = briefs.parse(_write(tmp_path, "well.md", _with_plot("Plot: 32 m x 16 m"))).markdown()
    assert "Size: about 2 m across, 3 m tall.\nPlot: 32 m × 16 m\n\nMust include:" in markdown


def test_check_warns_about_plot_limits_in_must_not_include(tmp_path):
    text = VALID.replace("- ground plane larger than 4 m", "- any part outside the 16 m × 16 m plot")
    out = io.StringIO()
    assert briefs.check([_write(tmp_path, "well.md", text)], out=out) == 0
    assert "warning  well.md: 'any part outside the 16 m × 16 m plot': plot limits belong in a `Plot:` line" in out.getvalue()


# -- brief sets with rules (_set.json) ------------------------------------------------------------

TILED = VALID.replace("Size: about 2 m across, 3 m tall.\n",
                      "Size: a 16 m × 16 m ground tile; the well about 2 m across, 3 m tall.\nPlot: 16 m × 16 m\n")


def _set_rules(directory, **rules):
    (Path(directory) / briefs.SET_FILE).write_text(json.dumps(rules))


def test_a_tile_limit_in_must_not_include_is_measurable():
    assert briefs.plot_from_item("any part outside the 16 m × 16 m tile") == (16.0, 16.0)


def test_set_rules_apply_to_every_brief_in_the_set(tmp_path):
    _set_rules(tmp_path, tile_m=8, max_height_m=20, measured_size=["height"])
    brief = briefs.parse(_write(tmp_path, "well.md", TILED))
    assert brief.measured_size == ("height",) and briefs.footprint(brief) == (16.0, 16.0)
    (tmp_path / "other").mkdir()
    outside = briefs.parse(_write(tmp_path / "other", "well.md", TILED))
    assert outside.measured_size == ("width", "height"), "briefs outside the set are unchanged"


@pytest.mark.parametrize("change, message", [
    (("Plot: 16 m × 16 m\n", ""), "Plot: missing"),
    (("Plot: 16 m × 16 m", "Plot: 16 m × 24 m"), "isn't a square"),
    (("Plot: 16 m × 16 m", "Plot: 12 m × 12 m"), "isn't a square of whole 8 m tiles"),
    (("3 m tall", "30 m tall"), "30 m tall is over this set's 20 m"),
])
def test_set_rules_are_errors(tmp_path, change, message):
    _set_rules(tmp_path, tile_m=8, max_height_m=20)
    with pytest.raises(briefs.BriefError, match=message):
        briefs.parse(_write(tmp_path, "well.md", TILED.replace(*change)))


def test_unknown_set_rules_are_refused(tmp_path):
    _set_rules(tmp_path, tile_size=8)
    with pytest.raises(ValueError, match="unknown rule"):
        briefs.parse(_write(tmp_path, "well.md", TILED))


def test_check_reports_footprints_and_can_skip_tier_balance(tmp_path):
    _set_rules(tmp_path, tile_m=8, tier_balance=False)
    text = TILED.replace("- ground plane larger than 4 m", "- any part outside the 16 m × 16 m tile")
    out = io.StringIO()
    assert briefs.check([_write(tmp_path, "well.md", text)], out=out) == 0
    report = out.getvalue()
    assert "Footprints in tiles: 2 × 2: 1" in report
    assert "tier" not in report.split("\n", 1)[1], "no tier-balance warnings"
    assert "plot limits belong" not in report, "an item repeating the Plot: line isn't warned about"
