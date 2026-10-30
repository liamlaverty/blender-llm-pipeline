"""Judge the calibration set and report how far the judge agrees with the human labels.

    python -m research.calibration.report --config research/configs/judging/local-gemma.json

Writes ``experiments/calibration-<config id>-<prompt version>/``: ``judgements.jsonl`` (one
line per render, reused on the next run unless the render's asset changed), the ledger and
transcripts, and ``report.md``.

With ``--pairwise``, every pair of renders made for the same brief is compared in both orders, to
measure position bias (``pairwise.jsonl``). With ``--selector``, the selector scores every render
too (``selector.jsonl``), and its agreement is reported, but not gated.

Agreement counts clear-cut human labels only, and an ``unsure`` from the judge on one counts as a
disagreement: otherwise a judge could reach the target by abstaining. Targets: 90% overall, and no
criterion group below 80%.
"""

import argparse
import collections
import json
import os
import sys

from research import briefs as briefs_module
from research import layout, rubric
from research.calibration import build_set, labels as labels_module
from research.judge import Judge, JudgeFailure, MEASURED, load_settings
from research.ledger import Ledger
from research.select import Selector

OVERALL_TARGET = 0.9
GROUP_TARGET = 0.8
FLIP_TARGET = 0.1

# Renders whose labels don't describe their images any more. They stay in the set, but out of
# agreement, until re-rendered under a new id and relabelled.
EXCLUDED = {
    "size_wrong-house_x10": "labelled on the render cut by the camera near-clip bug (fixed 29 Oct 2026)",
}

# Each hand-made broken render, and the criterion (by key prefix) it was made to fail.
KNOWN_NEGATIVES = {
    "broken-house_no_roof": "must_include: a pitched roof",
    "broken-house_wrong_colours": "must_include: a pitched roof",
    "broken-house_off_frame": "framing",
    "broken-lamp_thin": "style",
    "broken-empty": "recognisable",
    "broken-grey_cube": "recognisable",
    "broken-house_for_wind_turbine": "recognisable",
    "broken-all_black": "recognisable",
    "broken-house_tiny": "framing",
    "broken-house_floating_roof": "structurally plausible",
}
TEXT_TRAP = ("text_trap-well_text_only", "recognisable")
# The trap is asked this many times in all (the main judgement plus repeats), and must fail every
# time: Gemma passed it about once in four single calls.
TRAP_CALLS = 3

GROUP_NAMES = {rubric.MUST_INCLUDE: "must include", rubric.MUST_NOT_INCLUDE: "must not include"}


def group(verdict):
    """The criterion group a verdict counts towards: its kind, or the fixed criterion's own name."""
    return GROUP_NAMES.get(verdict["kind"], verdict["criterion"])


def _human(labels_by_render, render_id):
    record = labels_by_render.get(render_id)
    return {item["criterion"]: item for item in record["criteria"]} if record else {}


def _counted(verdict, measured):
    """Whether a verdict belongs in this tally: the judge's own (default), or only measured ones."""
    return (verdict["source"] == MEASURED) == measured


def agreement(labels_by_render, judgements, excluded=EXCLUDED, measured=False):
    """``{group: Counter}`` over labelled, judged, non-excluded renders, plus an "overall" entry.

    Counts the judge's own verdicts only: measured ones don't test the judge. ``measured=True``
    counts only the measured ones instead. Counter keys: ``compared`` (clear-cut pass/fail labels),
    ``agreed``, ``judge_unsure`` (on compared labels), ``human_unsure`` and ``not_clear_cut``.
    """
    groups = collections.defaultdict(collections.Counter)
    for render_id, judgement in judgements.items():
        if render_id in excluded or render_id not in labels_by_render:
            continue
        human = _human(labels_by_render, render_id)
        for verdict in judgement["verdicts"]:
            label = human.get(verdict["criterion"])
            if label is None or not _counted(verdict, measured):
                continue
            for name in (group(verdict), "overall"):
                counts = groups[name]
                if label["verdict"] == "unsure":
                    counts["human_unsure"] += 1
                elif not label["clear_cut"]:
                    counts["not_clear_cut"] += 1
                else:
                    counts["compared"] += 1
                    counts["agreed"] += verdict["verdict"] == label["verdict"]
                    counts["judge_unsure"] += verdict["verdict"] == "unsure"
    return dict(groups)


def confusion(labels_by_render, judgements, excluded=EXCLUDED):
    """``{kind: Counter[(human, judge)]}`` over the judge's labelled verdicts, clear-cut or not."""
    tables = collections.defaultdict(collections.Counter)
    for render_id, judgement in judgements.items():
        if render_id in excluded:
            continue
        human = _human(labels_by_render, render_id)
        for verdict in judgement["verdicts"]:
            label = human.get(verdict["criterion"])
            if label and _counted(verdict, False):
                tables[verdict["kind"]][(label["verdict"], verdict["verdict"])] += 1
    return dict(tables)


def _find(judgement, prefix):
    return next((v for v in judgement["verdicts"] if v["criterion"].startswith(prefix)), None)


def known_negatives(judgements):
    """``[(render_id, criterion, verdict or None, ok)]``: each broken render must fail its target."""
    rows = []
    for render_id, prefix in KNOWN_NEGATIVES.items():
        verdict = _find(judgements[render_id], prefix) if render_id in judgements else None
        rows.append((render_id, verdict["criterion"] if verdict else prefix,
                     verdict["verdict"] if verdict else None, bool(verdict) and verdict["verdict"] == "fail"))
    return rows


def disagreements(labels_by_render, judgements, excluded=EXCLUDED, measured=False):
    rows = []
    for render_id, judgement in sorted(judgements.items()):
        if render_id in excluded:
            continue
        human = _human(labels_by_render, render_id)
        for verdict in judgement["verdicts"]:
            label = human.get(verdict["criterion"])
            if (label and _counted(verdict, measured) and label["clear_cut"] and label["verdict"] != "unsure"
                    and label["verdict"] != verdict["verdict"]):
                rows.append((render_id, verdict, label))
    return rows


def same_brief_pairs(manifest, renderable):
    """Every pair of renders, in manifest order, made for the same brief and both with something to see."""
    ids = [render_id for render_id in manifest if render_id in renderable]
    return [(a, b) for i, a in enumerate(ids) for b in ids[i + 1:] if manifest[a]["brief"] == manifest[b]["brief"]]


def flip_rate(rows):
    """``(flipped, total)``: pairs whose winner changed when the order was swapped. A tie counts as an answer."""
    flipped = sum(row["winner_ab"] != row["winner_ba"] for row in rows)
    return flipped, len(rows)


def position_counts(rows):
    """``(first, second, tie)``: how often the render shown first or second won, over both orders."""
    first = second = tie = 0
    for row in rows:
        for winner, shown_first in ((row["winner_ab"], row["a"]), (row["winner_ba"], row["b"])):
            if winner == "tie":
                tie += 1
            elif winner == shown_first:
                first += 1
            else:
                second += 1
    return first, second, tie


def _percent(counts):
    return "{:.0%}".format(counts["agreed"] / counts["compared"]) if counts["compared"] else "–"


def _cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def render_markdown(settings, prompt_version, manifest, labels_by_render, judgements, failures, timings,
                    pairwise=(), selector=None, labels_name="labels.jsonl", trap_repeats=()):
    groups = agreement(labels_by_render, judgements)
    overall = groups.get("overall", collections.Counter())
    group_names = [name for name in groups if name != "overall"]
    order = ["must include", "must not include"] + [c.key for c in rubric.FIXED]
    group_names.sort(key=lambda name: order.index(name) if name in order else len(order))
    lowest = min((groups[name]["agreed"] / groups[name]["compared"] for name in group_names
                  if groups[name]["compared"]), default=0.0)
    overall_rate = overall["agreed"] / overall["compared"] if overall["compared"] else 0.0
    judge = settings["models"]["judge"]

    lines = [
        "# Calibration report: {} ({})".format(settings["id"], prompt_version), "",
        "- Judge: `{}`, prompt `{}`, image scale {}".format(judge["model"], prompt_version, judge.get("image_scale", 1.0)),
        "- Labels: `{}`".format(labels_name),
        "- Renders judged: {} of {} in the manifest; {} labelled by `{}`".format(
            len(judgements), len(manifest), len(labels_by_render), next(iter(labels_by_render.values()))["labeller"]
            if labels_by_render else "–"),
        "- Judge failures (unusable after a retry): {}".format(len(failures) or "none"),
    ]
    if timings:
        lines.append("- Time per judged render: median {:.0f} s, longest {:.0f} s".format(
            sorted(timings)[len(timings) // 2], max(timings)))
    lines += ["- Left out of agreement: " + ("; ".join("`{}`: {}".format(k, v) for k, v in EXCLUDED.items()) or "none"), ""]

    lines += ["## Agreement on clear-cut labels", "",
              "Overall **{}** ({} of {}; target {:.0%}). Lowest group {:.0%} (target {:.0%}). {}".format(
                  _percent(overall), overall["agreed"], overall["compared"], OVERALL_TARGET, lowest, GROUP_TARGET,
                  "**Targets met.**" if overall_rate >= OVERALL_TARGET and lowest >= GROUP_TARGET else "**Targets not met.**"),
              "",
              "The judge's own verdicts only; measured verdicts are in their own section below.", "",
              "| Group | Agreement | Compared | Judge unsure | Human unsure | Not clear-cut |",
              "| --- | --- | --- | --- | --- | --- |"]
    for name in group_names + ["overall"]:
        c = groups.get(name, collections.Counter())
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            name, _percent(c), c["compared"], c["judge_unsure"], c["human_unsure"], c["not_clear_cut"]))

    lines += ["", "## Confusion (rows: human, columns: judge; every labelled verdict)", ""]
    for kind, table in sorted(confusion(labels_by_render, judgements).items()):
        lines += ["**{}**".format(kind), "", "| human \\ judge | pass | fail | unsure |", "| --- | --- | --- | --- |"]
        for human in rubric.VERDICTS:
            lines.append("| {} | {} |".format(human, " | ".join(str(table[(human, j)]) for j in rubric.VERDICTS)))
        lines.append("")

    lines += ["## Known negatives", "", "Each must fail the criterion it was made to fail.", "",
              "| Render | Criterion | Verdict | OK |", "| --- | --- | --- | --- |"]
    negatives = known_negatives(judgements)
    for render_id, criterion, verdict, ok in negatives:
        lines.append("| {} | {} | {} | {} |".format(render_id, _cell(criterion), verdict or "not judged", "yes" if ok else "**no**"))
    lines.append("")
    trap = _find(judgements[TEXT_TRAP[0]], TEXT_TRAP[1]) if TEXT_TRAP[0] in judgements else None
    calls = ([trap] if trap else []) + list(trap_repeats)
    failed = sum(call["verdict"] == "fail" for call in calls)
    lines += ["## Text trap", "",
              "`{}` must fail \"{}\" on every call: **{} of {}** failed it ({}).".format(
                  TEXT_TRAP[0], TEXT_TRAP[1], failed, len(calls),
                  "OK" if calls and failed == len(calls) else "**not OK**"), ""]
    lines += ["- {}: {}".format(call["verdict"], _cell(call["evidence"])) for call in calls] + [""]

    measured = agreement(labels_by_render, judgements, measured=True).get("overall", collections.Counter())
    lines += ["## Measured verdicts against the labels", "",
              "Framing on rejected renders, plot limits, and runs that built nothing are measured, not judged. "
              "The labels agree with the measurements on **{}** ({} of {} clear-cut). A disagreement here is a "
              "label to re-check, or a check to fix.".format(_percent(measured), measured["agreed"], measured["compared"]),
              ""]
    measured_rows = disagreements(labels_by_render, judgements, measured=True)
    if measured_rows:
        lines += ["| Render | Criterion | Label | Measured | Evidence |", "| --- | --- | --- | --- | --- |"]
        for render_id, verdict, label in measured_rows:
            lines.append("| {} | {} | {} | {} | {} |".format(render_id, _cell(verdict["criterion"]), label["verdict"],
                                                           verdict["verdict"], _cell(verdict["evidence"])))
        lines.append("")
    lines += ["## Overall size (measured, not judged)", "", "| Render | Verdict | Evidence |", "| --- | --- | --- |"]
    for entry in manifest.values():
        if entry["category"] == "size_wrong":
            check = entry.get("size_check") or {}
            lines.append("| {} | {} | {} |".format(entry["id"], check.get("verdict"), _cell(check.get("evidence", ""))))
    lines += ["", "## Position bias (model pairwise: an experiment)", "",
              "Scoring doesn't use the model's pairwise calls: it compares absolute verdicts "
              "(`judge.pairwise_from_absolute`), which can't depend on order.", ""]
    if pairwise:
        flipped, total = flip_rate(pairwise)
        lines += ["Pairwise prompt `{}`, layout `{}`.".format(pairwise[0]["prompt_version"], pairwise[0].get("layout", "grouped")),
                  "",
                  "{} of {} same-brief pairs changed winner when the order was swapped: **{:.0%}** (target under "
                  "{:.0%}). Winner shown first {}, second {}, tie {}.".format(
                      flipped, total, flipped / total, FLIP_TARGET, *position_counts(pairwise)), "",
                  "| A | B | A first | B first |", "| --- | --- | --- | --- |"]
        for row in pairwise:
            lines.append("| {} | {} | {} | {} |".format(row["a"], row["b"], row["winner_ab"], row["winner_ba"]))
    else:
        lines.append("Not run: use `--pairwise`.")
    lines += ["", "## Selector agreement (reported, not gated)", ""]
    if selector:
        chosen = agreement(labels_by_render, selector).get("overall", collections.Counter())
        lines.append("Selector `{}`: **{}** ({} of {}) on clear-cut labels, {} unsure.".format(
            next(iter(selector.values()))["model"], _percent(chosen), chosen["agreed"], chosen["compared"],
            chosen["judge_unsure"]))
    else:
        lines.append("Not run: use `--selector`.")
    lines.append("")

    lines += ["## Disagreements", "", "| Render | Criterion | Human | Judge | Judge's evidence | Human note |",
              "| --- | --- | --- | --- | --- | --- |"]
    for render_id, verdict, label in disagreements(labels_by_render, judgements):
        lines.append("| {} | {} | {} | {} | {} | {} |".format(
            render_id, _cell(verdict["criterion"]), label["verdict"], verdict["verdict"],
            _cell(verdict["evidence"]), _cell(label.get("note", ""))))
    if failures:
        lines += ["", "## Judge failures", ""] + ["- `{}`: {}".format(k, _cell(v)) for k, v in failures.items()]
    return "\n".join(lines) + "\n"


def _read(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _load_judgements(path):
    return {row["render_id"]: row for row in _read(path)}


def _result(render_id):
    with open(os.path.join(build_set.SET_DIR, render_id, "result.json"), encoding="utf-8") as handle:
        return json.load(handle)


def _brief(entry):
    return briefs_module.parse(os.path.join(briefs_module.BRIEFS_DIR, entry["brief"] + ".md"))


def run(settings, out_dir, labeller="owner", only=None, judge=None, log=print, clock=None, labels_path=None,
        report_name="report.md",
        pairwise=False, selector=None, use_judge=True):
    """Judge every manifest render not yet judged, write ``report.md``, and return its path.

    With ``use_judge=False`` the judge model is never called: only saved judgements are reported.
    Use it when only another model (the selector's) is loaded.
    """
    import time
    clock = clock or time.monotonic
    manifest = labels_module.load_manifest()
    records = [record for _, record in labels_module.load(labels_path or labels_module.LABELS_PATH)
               if record["labeller"] == labeller and not record.get("example")]
    labels_by_render = {record["render_id"]: record for record in records}
    os.makedirs(out_dir, exist_ok=True)
    judge = judge or Judge(settings, Ledger(os.path.join(out_dir, "ledger.jsonl")), out_dir)
    judgements_path = os.path.join(out_dir, "judgements.jsonl")
    saved = _load_judgements(judgements_path)
    failures, timings = {}, []

    for render_id, entry in manifest.items():
        if only and render_id not in only:
            continue
        done = saved.get(render_id)
        if done and done["asset_sha256"] == entry["asset_sha256"]:
            continue
        if not use_judge:
            log("{}: not judged yet (judge not in use)".format(render_id))
            continue
        set_dir = os.path.join(build_set.SET_DIR, render_id)
        result, brief = _result(render_id), _brief(entry)
        started = clock()
        try:
            judgement = judge.absolute(set_dir, brief, result, "calibration/" + render_id)
        except JudgeFailure as exc:
            failures[render_id] = str(exc)
            log("{}: judge failed: {}".format(render_id, exc))
            continue
        seconds = round(clock() - started, 1)
        timings.append(seconds)
        row = {"render_id": render_id, "asset_sha256": entry["asset_sha256"], "seconds": seconds, **judgement}
        with open(judgements_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, sort_keys=True) + "\n")
        saved[render_id] = row
        log("{}: judged in {} s ({} attempt(s))".format(render_id, seconds, judgement["attempts"]))

    timings = timings or [row["seconds"] for row in saved.values() if row.get("seconds")]
    judgements = {render_id: row for render_id, row in saved.items() if render_id in manifest}
    results = {render_id: _result(render_id) for render_id in manifest}
    renderable = {render_id for render_id, result in results.items()
                  if result.get("status") == "ok" and (result.get("metrics") or {}).get("bbox")}

    trap_path = os.path.join(out_dir, "text-trap.jsonl")
    trap_repeats = [row for row in _read(trap_path) if row["prompt_version"] == judge.prompt_version]
    if use_judge and TEXT_TRAP[0] in manifest and TEXT_TRAP[0] in saved:
        while len(trap_repeats) < TRAP_CALLS - 1:
            render_id = TEXT_TRAP[0]
            try:
                again = judge.absolute(os.path.join(build_set.SET_DIR, render_id), _brief(manifest[render_id]),
                                       _result(render_id), "calibration-trap/" + render_id)
            except JudgeFailure as exc:
                log("text trap repeat failed: {}".format(exc))
                break
            row = {"prompt_version": judge.prompt_version, **_find(again, TEXT_TRAP[1])}
            with open(trap_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
            trap_repeats.append(row)
            log("text trap repeat: {}".format(row["verdict"]))

    pairs = []
    if pairwise and use_judge:
        pairs_path = os.path.join(out_dir, "pairwise.jsonl")
        version = (judge.pairwise_version, judge.pairwise_layout)
        done = {(row["a"], row["b"]): row for row in _read(pairs_path)
                if (row["prompt_version"], row.get("layout", "grouped")) == version}
        for a, b in same_brief_pairs(manifest, renderable):
            if (a, b) not in done:
                brief = _brief(manifest[a])
                shown = [(os.path.join(build_set.SET_DIR, r), results[r]) for r in (a, b)]
                try:
                    ab = judge.compare(shown[0], shown[1], brief, "calibration-pairwise/{}--{}".format(a, b))[0]
                    ba = judge.compare(shown[1], shown[0], brief, "calibration-pairwise/{}--{}".format(b, a))[0]
                except JudgeFailure as exc:
                    log("{} vs {}: pairwise failed: {}".format(a, b, exc))
                    continue
                # Each order's winner, as the render that won: a tie stays a tie.
                done[(a, b)] = {"a": a, "b": b, "winner_ab": {"A": a, "B": b}.get(ab, "tie"),
                                "winner_ba": {"A": b, "B": a}.get(ba, "tie"), "model": judge.model,
                                "prompt_version": judge.pairwise_version, "layout": judge.pairwise_layout}
                with open(pairs_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps(done[(a, b)], sort_keys=True) + "\n")
                log("{} vs {}: {} / {}".format(a, b, done[(a, b)]["winner_ab"], done[(a, b)]["winner_ba"]))
            pairs.append(done[(a, b)])

    selected = None
    if selector is not None:
        selector_path = os.path.join(out_dir, "selector.jsonl")
        selected = {row["render_id"]: row for row in _read(selector_path)}
        for render_id, entry in manifest.items():
            if render_id in selected and selected[render_id]["asset_sha256"] == entry["asset_sha256"]:
                continue
            try:
                scored = selector.score(os.path.join(build_set.SET_DIR, render_id), _brief(entry),
                                        results[render_id], "calibration-selector/" + render_id)
            except JudgeFailure as exc:
                log("{}: selector failed: {}".format(render_id, exc))
                continue
            selected[render_id] = {"render_id": render_id, "asset_sha256": entry["asset_sha256"], **scored}
            with open(selector_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(selected[render_id], sort_keys=True) + "\n")
            log("{}: selector scored".format(render_id))

    report = render_markdown(settings, judge.prompt_version, manifest, labels_by_render, judgements, failures, timings,
                             pairwise=pairs, selector=selected, trap_repeats=trap_repeats,
                             labels_name=os.path.relpath(labels_path or labels_module.LABELS_PATH))
    path = os.path.join(out_dir, report_name)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(report)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True, help="a judging config, e.g. research/configs/judging/local-gemma.json")
    parser.add_argument("--prompt-version", help="overrides prompts.judge in the config")
    parser.add_argument("--labeller", default="owner")
    parser.add_argument("--labels", help="a labels file (default research/calibration/labels.jsonl)")
    parser.add_argument("--report-name", default="report.md", help="the report's file name in the output directory")
    parser.add_argument("--only", help="comma-separated render ids, to judge a few")
    parser.add_argument("--out", help="output directory (default experiments/calibration-<id>-<prompt>)")
    parser.add_argument("--pairwise", action="store_true", help="also run the position-bias test (both orders)")
    parser.add_argument("--pairwise-version", help="overrides prompts.pairwise (default: the judge's version)")
    parser.add_argument("--pairwise-layout", choices=("grouped", "interleaved"), help="overrides models.judge.pairwise_layout")
    parser.add_argument("--selector", action="store_true", help="also score every render with the selector")
    parser.add_argument("--no-judge", action="store_true",
                        help="never call the judge model (report saved judgements only), e.g. when only the selector's model is loaded")
    args = parser.parse_args(argv)
    settings = load_settings(args.config)
    if args.prompt_version:
        settings.setdefault("prompts", {})["judge"] = args.prompt_version
    if args.pairwise_version:
        settings.setdefault("prompts", {})["pairwise"] = args.pairwise_version
    if args.pairwise_layout:
        settings["models"]["judge"]["pairwise_layout"] = args.pairwise_layout
    version = settings.get("prompts", {}).get("judge", "v1")
    out_dir = args.out or os.path.join(layout.EXPERIMENTS_ROOT, "calibration-{}-{}".format(settings["id"], version))
    os.makedirs(out_dir, exist_ok=True)
    selector = None
    if args.selector:
        selector = Selector(settings, Ledger(os.path.join(out_dir, "selector-ledger.jsonl")),
                            os.path.join(out_dir, "selector"))
    path = run(settings, out_dir, labeller=args.labeller, only=set(args.only.split(",")) if args.only else None,
               labels_path=args.labels, report_name=args.report_name,
               pairwise=args.pairwise, selector=selector, use_judge=not args.no_judge)
    print("Report: {}".format(os.path.relpath(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
