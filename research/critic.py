"""The critic: in variant D, short notes on what most needs to change in the previous run's render.

It sees what the judge sees (the brief, the four views and the small copy, and the scale
paragraph) and nothing else: never the source, the metrics or the attempt log. Its prompt asks for
at most 5 actionable notes, most important first, and no score. Keep it that way: a critic that
grades against the rubric would make D "the judge in the loop".

**The critic is never used for selection or scoring.** Its notes go only into the rewriter's turn,
the ledger and the transcripts.

Settings come from the experiment config: ``models.critic`` (``model``, ``thinking``,
``max_tokens``, ``image_scale``), ``prompts.critic`` and ``prices``.

    python -m research.critic check research/configs/<experiment>.json

runs the sanity check on the calibration set: the critic's notes on every render a person labelled
as failing something, beside those failures, for a spot-check that the top note names one of them
on at least 70% of renders. It reports; it doesn't gate.
"""

import argparse
import json
import os
import re
import sys

from research import images
from research.judge import JudgeFailure, VisionModel
from research.ledger import Ledger
from research.rewriter import load_prompt
from research.scale import describe_scale

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_NOTES = 5
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"notes": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_NOTES}},
    "required": ["notes"],
    "additionalProperties": False,
}

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def parse_notes(text):
    """The notes from the critic's reply, at most MAX_NOTES non-empty strings, or raise ValueError."""
    text = _THINK.sub("", text).strip()
    decoder = json.JSONDecoder()
    for start in (match.start() for match in re.finditer(r"\{", text)):
        try:
            candidate = decoder.raw_decode(text, start)[0]
        except ValueError:
            continue
        if isinstance(candidate, dict) and isinstance(candidate.get("notes"), list):
            notes = [" ".join(str(note).split()) for note in candidate["notes"] if str(note).strip()]
            if len(notes) > MAX_NOTES:
                raise ValueError("{} notes; at most {}".format(len(notes), MAX_NOTES))
            return notes
    raise ValueError("no {\"notes\": [...]} object in the reply")


class Critic:
    def __init__(self, config, ledger, experiment_dir, client=None):
        self.vision = VisionModel(config, "critic", ledger, experiment_dir, client=client, default_model=DEFAULT_MODEL)
        self.model = self.vision.model
        self.prompt_version = self.vision.prompt_version
        self.system = load_prompt("critic-system", self.prompt_version).substitute()
        self.turn = load_prompt("critic-turn", self.prompt_version)

    def critique(self, run_dir, result, brief, loop_key, iteration=None):
        """``{model, prompt_version, notes, attempts, errors, transcripts}`` for one rendered run.

        Raises JudgeFailure when both attempts give an unusable reply. API errors propagate.
        """
        text = self.turn.substitute(brief=brief.markdown().rstrip(), scale=describe_scale(result) or "")
        content = [{"type": "text", "text": text}] + images.view_blocks(run_dir, self.vision.image_scale)
        request = self.vision.request(self.system, content, OUTPUT_SCHEMA)
        notes, transcripts, errors = self.vision.ask(request, parse_notes, loop_key, run_dir, iteration=iteration)
        return {"model": self.model, "prompt_version": self.prompt_version, "notes": notes,
                "attempts": len(transcripts), "errors": errors, "transcripts": transcripts}


# -- the sanity check on the calibration set ----------------------------------------------

def failed_criteria(record):
    """The criteria a person labelled as clearly failing; for "Must not include", the thing is there."""
    return [item["criterion"] for item in record["criteria"] if item["verdict"] == "fail" and item["clear_cut"]]


def check(config, out_dir, critic=None, labeller="owner", log=print):
    """Critique every failing calibration render not yet critiqued, write ``report.md``, return its path."""
    from research.calibration import build_set, labels as labels_module, report

    manifest = labels_module.load_manifest()
    records = {record["render_id"]: record for _, record in labels_module.load(labels_module.LABELS_PATH)
               if record["labeller"] == labeller and not record.get("example")}
    os.makedirs(out_dir, exist_ok=True)
    critic = critic or Critic(config, Ledger(os.path.join(out_dir, "ledger.jsonl")), out_dir)
    notes_path = os.path.join(out_dir, "notes.jsonl")
    saved = {row["render_id"]: row for row in report._read(notes_path)
             if row["model"] == critic.model and row["prompt_version"] == critic.prompt_version}

    rows = []
    for render_id, entry in manifest.items():
        record = records.get(render_id)
        if render_id in report.EXCLUDED or not record or not failed_criteria(record):
            continue
        result = report._result(render_id)
        if result.get("status") != "ok":
            continue  # the critic is only ever shown a render
        row = saved.get(render_id)
        if row is None or row["asset_sha256"] != entry["asset_sha256"]:
            try:
                critique = critic.critique(os.path.join(build_set.SET_DIR, render_id), result,
                                           report._brief(entry), "critic-check/" + render_id)
            except JudgeFailure as exc:
                log("{}: critic failed: {}".format(render_id, exc))
                continue
            row = {"render_id": render_id, "asset_sha256": entry["asset_sha256"], **critique}
            with open(notes_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, sort_keys=True) + "\n")
            log("{}: {} note(s)".format(render_id, len(row["notes"])))
        rows.append((row, failed_criteria(record)))

    path = os.path.join(out_dir, "report.md")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(render_check(critic, rows))
    return path


def _cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


def render_check(critic, rows):
    lines = [
        "# Critic sanity check: {} ({})".format(critic.model, critic.prompt_version), "",
        "Every calibration render a person labelled as clearly failing something, with the critic's notes. "
        "Spot-check: does the top note name one of the failures? The aim is at least 70% of renders. "
        "A sanity check, not a calibration gate.", "",
        "| Render | Labelled as failing | Critic's notes, most important first | Top note names one? |",
        "| --- | --- | --- | --- |",
    ]
    for row, failures in rows:
        notes = "<br>".join("{}. {}".format(number, _cell(note)) for number, note in enumerate(row["notes"], 1))
        lines.append("| {} | {} | {} |  |".format(row["render_id"], "<br>".join(_cell(f) for f in failures),
                                                  notes or "(none)"))
    lines += ["", "{} render(s).".format(len(rows))]
    return "\n".join(lines) + "\n"


def main(argv=None):
    from research import config as config_module
    from research.layout import EXPERIMENTS_ROOT

    parser = argparse.ArgumentParser(prog="python -m research.critic", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="Critique the failing calibration renders for a spot-check.")
    check_parser.add_argument("config", help="an experiment config with models.critic, e.g. research/configs/local-qwen-smoke-12.json")
    check_parser.add_argument("--out", help="output directory (default experiments/critic-check-<id>-<version>)")
    args = parser.parse_args(argv)
    config = config_module.load(args.config)
    version = (config["prompts"] or {}).get("critic", "v1")
    out_dir = args.out or os.path.join(EXPERIMENTS_ROOT, "critic-check-{}-{}".format(config["id"], version))
    print("Report: {}".format(os.path.relpath(check(config, out_dir), os.getcwd())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
