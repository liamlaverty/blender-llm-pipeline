"""The judge: scores one render against its brief's rubric, from the images alone.

It sees the brief, the four views and the small copy, and the scale paragraph. Never the source,
any other metric, or the attempt log. Measured checks come first and always win:

- a run that didn't render, or built nothing, isn't sent: must-include and fixed criteria fail,
  must-not-include criteria pass (nothing is there);
- a render failing ``default_accept`` (coverage or clipping) fails "framing" by measurement;
- a "Must not include" plot limit ("any part outside the 16 m × 16 m plot") is measured by
  ``checks.plot_check``, as a ``Plot:`` line would be.

The judge is asked about everything else.

The judge answers by criterion number, so a model never has to copy a long criterion key back.
A reply with missing, extra or invalid entries is rejected and asked again once.

From prompt v6, the judge also answers one question about the whole asset: would it accept it as
finished, as it is (``accept``: yes or no, with a reason). It's recorded beside the verdicts, never
counted as a criterion, so it changes no selection, pass count or calibration figure. A run that
didn't render, or built nothing, is a "no" by measurement.

Settings come from a judging config (``research/configs/judging/*.json``)::

    {"id": …, "provider": {…}, "prices": {model: {…}},
     "models": {"judge": {"model": …, "thinking": "adaptive"|"disabled", "max_tokens": …,
                          "image_scale": 1.0}},
     "prompts": {"judge": "v1"}}

A local model gets the JSON format from the prompt only; Claude also gets it as structured output.
"""

import dataclasses
import json
import random
import re

from harness.loop import default_accept

from research import images, rubric
from research.briefs import plot_from_item
from research.checks import plot_check
from research.client import ModelClient
from research.rewriter import load_prompt
from research.scale import describe_scale

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "high"
MAX_TOKENS = 16000
ATTEMPTS = 2
MEASURED = "measured"

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "evidence": {"type": "string"},
                       "verdict": {"type": "string", "enum": list(rubric.VERDICTS)}},
        "required": ["id", "evidence", "verdict"],
        "additionalProperties": False,
    }}},
    "required": ["verdicts"],
    "additionalProperties": False,
}
ACCEPT_VERDICTS = ("yes", "no")
ACCEPT_SCHEMA = dict(OUTPUT_SCHEMA, properties=dict(OUTPUT_SCHEMA["properties"], accept={
    "type": "object",
    "properties": {"reason": {"type": "string"}, "verdict": {"type": "string", "enum": list(ACCEPT_VERDICTS)}},
    "required": ["reason", "verdict"],
    "additionalProperties": False,
}), required=["verdicts", "accept"])


class JudgeFailure(Exception):
    """The judge's reply couldn't be used after a retry: refusal, max_tokens, or invalid verdicts."""


def load_settings(path):
    with open(path, encoding="utf-8") as handle:
        settings = json.load(handle)
    missing = [key for key in ("id", "models", "prices") if key not in settings]
    if missing:
        raise ValueError("{}: missing key(s) {}".format(path, missing))
    return settings


_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)


def _reply_object(text):
    """The first ``{"verdicts": [...], …}`` object in the reply, or raise ValueError."""
    text = _THINK.sub("", text).strip()
    decoder = json.JSONDecoder()
    for start in (match.start() for match in re.finditer(r"\{", text)):
        try:
            candidate = decoder.raw_decode(text, start)[0]
        except ValueError:
            continue
        if isinstance(candidate, dict) and isinstance(candidate.get("verdicts"), list):
            return candidate
    raise ValueError("no {\"verdicts\": [...]} object in the reply")


def parse_verdicts(text, count):
    """``{id: (verdict, evidence)}`` for criteria 1…count from the reply, or raise ValueError."""
    return _verdicts(_reply_object(text), count)


def parse_judgement(text, count):
    """``(verdicts, accept)``: ``parse_verdicts``'s verdicts, and ``{verdict, reason}`` for the
    acceptance question (v6 on), or raise ValueError."""
    parsed = _reply_object(text)
    accept = parsed.get("accept")
    if not isinstance(accept, dict):
        raise ValueError("no \"accept\" object in the reply")
    verdict = str(accept.get("verdict", "")).strip().lower()
    if verdict not in ACCEPT_VERDICTS:
        raise ValueError("accept verdict {!r} isn't one of {}".format(accept.get("verdict"), ACCEPT_VERDICTS))
    return _verdicts(parsed, count), {"verdict": verdict, "reason": str(accept.get("reason", ""))}


def _verdicts(parsed, count):
    found = {}
    for entry in parsed["verdicts"]:
        if not isinstance(entry, dict):
            raise ValueError("a verdict entry isn't an object")
        number, verdict = entry.get("id"), str(entry.get("verdict", "")).strip().lower()
        if isinstance(number, str) and number.strip().isdigit():
            number = int(number)
        if not isinstance(number, int) or not 1 <= number <= count:
            raise ValueError("verdict id {!r} isn't a criterion number 1–{}".format(number, count))
        if number in found:
            raise ValueError("criterion {} answered twice".format(number))
        if verdict not in rubric.VERDICTS:
            raise ValueError("criterion {}: verdict {!r} isn't one of {}".format(number, verdict, rubric.VERDICTS))
        found[number] = (verdict, str(entry.get("evidence", "")))
    missing = sorted(set(range(1, count + 1)) - set(found))
    if missing:
        raise ValueError("criteria {} not answered".format(missing))
    return found


def _verdict(criterion, verdict, evidence, source):
    return {"criterion": criterion.key, "kind": criterion.kind, "verdict": verdict,
            "evidence": evidence, "source": source}


def measured_verdicts(criteria, result, brief):
    """``(verdicts, to_ask)``: verdicts decided by measurement, and the criteria left for the judge."""
    metrics = result.get("metrics") or {}
    nothing = None
    if result.get("status") != "ok":
        nothing = "the run didn't render: {}".format(result.get("status"))
    elif not metrics.get("bbox"):
        nothing = "nothing was built: the render is empty"
    if nothing:
        verdicts = [_verdict(c, "pass" if c.kind == rubric.MUST_NOT_INCLUDE else "fail", nothing, MEASURED)
                    for c in criteria]
        return verdicts, []
    verdicts, to_ask = [], []
    for criterion in criteria:
        if criterion.key == "framing" and not default_accept(result):
            evidence = "coverage {} (limits 0.05–0.9), clipped {}".format(
                metrics.get("alpha_coverage"), metrics.get("clipped"))
            verdicts.append(_verdict(criterion, "fail", evidence, MEASURED))
            continue
        plot = plot_from_item(criterion.key.split(": ", 1)[1]) if criterion.kind == rubric.MUST_NOT_INCLUDE else None
        if plot:
            check = plot_check(dataclasses.replace(brief, plot=plot), result)
            verdicts.append(_verdict(criterion, check["verdict"], check["evidence"], MEASURED))
        else:
            to_ask.append(criterion)
    return verdicts, to_ask


class VisionModel:
    """One model role (judge, selector or critic) from a config: builds image requests and asks them.

    ``settings`` is a judging config, or an experiment config for the critic: both hold
    ``models``, ``prompts``, ``prices`` and ``provider``.
    """

    def __init__(self, settings, role, ledger, experiment_dir, client=None, default_model=DEFAULT_MODEL):
        model = settings["models"].get(role, {})
        self.role = role
        self.model = model.get("model", default_model)
        self.thinking = model.get("thinking", "adaptive")
        self.effort = model.get("effort", DEFAULT_EFFORT)
        self.max_tokens = model.get("max_tokens", MAX_TOKENS)
        self.image_scale = model.get("image_scale", 1.0)
        self.prompt_version = (settings.get("prompts") or {}).get(role, "v1")
        provider = settings.get("provider") or {}
        # Claude's structured output guarantees the JSON; a local server may not support it, and the
        # claude-code transport (research.claude_code) doesn't pass it through yet.
        self.structured = model.get("structured", "base_url" not in provider and "transport" not in provider)
        if self.model not in settings["prices"]:
            raise ValueError("prices has no entry for {!r}".format(self.model))
        self.client = client or ModelClient(ledger, experiment_dir, settings["prices"], provider=provider or None)

    def request(self, system, content, schema):
        request = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": content}],
            "thinking": {"type": "adaptive"} if self.thinking == "adaptive" else {"type": "disabled"},
        }
        output_config = {}
        if self.structured:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        if self.thinking == "adaptive":
            output_config["effort"] = self.effort
        if output_config:
            request["output_config"] = output_config
        return request

    def ask(self, request, parse, loop_key, run_dir, iteration=None):
        """``(parsed, transcripts, errors)``: asks up to ATTEMPTS times until ``parse`` accepts a reply.

        Raises JudgeFailure when no attempt gives a usable reply. API errors propagate.
        """
        transcripts, errors = [], []
        for _ in range(ATTEMPTS):
            call = self.client.call(request, role=self.role, loop=loop_key, iteration=iteration, run_dir=str(run_dir),
                                    outcome_on_failure="judge_failure")
            transcripts.append(call.transcript)
            if call.failed:
                errors.append("stop_reason {}".format(call.stop_reason))
                continue
            try:
                return parse(call.text), transcripts, errors
            except ValueError as exc:
                errors.append(str(exc))
        raise JudgeFailure("; ".join(errors))

    def score(self, system, turn, run_dir, brief, result, loop_key, accept=False):
        """Absolute verdicts for every rubric criterion: measured ones, then the model's for the rest.

        With ``accept``, the prompt also asks the acceptance question, and the answer is returned as
        ``accept``: ``{verdict, reason, source}``.
        """
        criteria = rubric.criteria(brief)
        measured, to_ask = measured_verdicts(criteria, result, brief)
        asked, transcripts, errors = [], [], []
        accepted = None
        if to_ask:
            listing = "\n".join("{}. {}".format(number, criterion.question)
                                for number, criterion in enumerate(to_ask, 1))
            text = turn.substitute(brief=brief.markdown().rstrip(), scale=describe_scale(result) or "",
                                   criteria=listing)
            request = self.request(system, [{"type": "text", "text": text}]
                                   + images.view_blocks(run_dir, self.image_scale),
                                   ACCEPT_SCHEMA if accept else OUTPUT_SCHEMA)
            if accept:
                parse = lambda text: parse_judgement(text, len(to_ask))
            else:
                parse = lambda text: (parse_verdicts(text, len(to_ask)), None)
            (found, accepted), transcripts, errors = self.ask(request, parse, loop_key, run_dir)
            asked = [_verdict(criterion, *found[number], self.model) for number, criterion in enumerate(to_ask, 1)]
            if accepted:
                accepted["source"] = self.model
        elif accept:
            # Nothing to look at: every verdict was measured, with the reason as evidence.
            accepted = {"verdict": "no", "reason": measured[0]["evidence"], "source": MEASURED}
        by_key = {item["criterion"]: item for item in measured + asked}
        judgement = {
            "model": self.model,
            "prompt_version": self.prompt_version,
            "verdicts": [by_key[criterion.key] for criterion in criteria],
            "attempts": len(transcripts),
            "errors": errors,
            "transcripts": transcripts,
        }
        if accept:
            judgement["accept"] = accepted
        return judgement


WINNERS = ("A", "B", "tie")
PAIRWISE_LAYOUTS = ("grouped", "interleaved")
PAIRWISE_SCHEMA = {
    "type": "object",
    "properties": {"reasons": {"type": "string"}, "winner": {"type": "string", "enum": list(WINNERS)}},
    "required": ["reasons", "winner"],
    "additionalProperties": False,
}


def parse_winner(text):
    """``(winner, reasons)`` from a pairwise reply, ``winner`` one of A, B or tie, or raise ValueError."""
    text = _THINK.sub("", text).strip()
    decoder = json.JSONDecoder()
    for start in (match.start() for match in re.finditer(r"\{", text)):
        try:
            candidate = decoder.raw_decode(text, start)[0]
        except ValueError:
            continue
        if isinstance(candidate, dict) and "winner" in candidate:
            winner = str(candidate["winner"]).strip()
            winner = {"a": "A", "b": "B", "tie": "tie"}.get(winner.lower())
            if winner is None:
                raise ValueError("winner {!r} isn't A, B or tie".format(candidate["winner"]))
            return winner, str(candidate.get("reasons", ""))
    raise ValueError("no {\"winner\": …} object in the reply")


def pairwise_from_absolute(judgement_a, judgement_b):
    """Which of two absolute judgements of the same brief passes more criteria: ``a``, ``b`` or ``tie``.

    The pairwise verdict used for scoring. Gemma's own pairwise calls changed winner on about half
    of all pairs when the order was swapped (Phase 11), and this can't depend on order at all.
    """
    passes_a, passes_b = (sum(v["verdict"] == "pass" for v in j["verdicts"]) for j in (judgement_a, judgement_b))
    winner = "a" if passes_a > passes_b else "b" if passes_b > passes_a else "tie"
    return {"winner": winner, "passes_a": passes_a, "passes_b": passes_b, "method": "from_absolute",
            "model": judgement_a["model"], "prompt_version": judgement_a["prompt_version"]}


class Judge:
    def __init__(self, settings, ledger, experiment_dir, client=None):
        self.vision = VisionModel(settings, "judge", ledger, experiment_dir, client=client)
        self.model = self.vision.model
        self.prompt_version = self.vision.prompt_version
        self.system = load_prompt("judge-absolute-system", self.prompt_version).substitute()
        self.turn = load_prompt("judge-absolute-turn", self.prompt_version)
        # Prompts from v6 ask the acceptance question; earlier ones don't, and their replies have no answer.
        self.asks_accept = "<acceptance>" in self.system
        # Pairwise has its own prompt version (``prompts.pairwise``, default the judge's) and image
        # layout (``models.judge.pairwise_layout``): "grouped" shows all of A then all of B;
        # "interleaved" shows each view of A beside the same view of B.
        self.pairwise_version = settings.get("prompts", {}).get("pairwise", self.prompt_version)
        self.pairwise_layout = settings["models"].get("judge", {}).get("pairwise_layout", "grouped")
        if self.pairwise_layout not in PAIRWISE_LAYOUTS:
            raise ValueError("pairwise_layout must be one of {}".format(PAIRWISE_LAYOUTS))

    def absolute(self, run_dir, brief, result, loop_key):
        """A judgement: ``{model, prompt_version, verdicts, attempts, errors, transcripts}``, plus
        ``accept`` when the prompt asks the acceptance question.

        One verdict per rubric criterion. Raises JudgeFailure when both attempts give an unusable
        reply. API errors propagate.
        """
        return self.vision.score(self.system, self.turn, run_dir, brief, result, loop_key, accept=self.asks_accept)

    def compare(self, first, second, brief, loop_key):
        """One pairwise call with ``first`` shown as A: ``(winner, reasons, transcripts)``, winner A, B or tie.

        ``first`` and ``second`` are ``(run_dir, result)`` pairs.
        """
        # Loaded here, not in __init__: scoring uses pairwise_from_absolute, so most judge versions
        # have no pairwise prompt of their own.
        pairwise_system = load_prompt("judge-pairwise-system", self.pairwise_version).substitute()
        text = load_prompt("judge-pairwise-turn", self.pairwise_version).substitute(
            brief=brief.markdown().rstrip(),
            scale_a=describe_scale(first[1]) or "", scale_b=describe_scale(second[1]) or "")
        if self.pairwise_layout == "interleaved":
            shown = images.paired_view_blocks(first[0], second[0], self.vision.image_scale)
        else:
            shown = (images.view_blocks(first[0], self.vision.image_scale, caption="Asset A. ")
                     + images.view_blocks(second[0], self.vision.image_scale, caption="Asset B. "))
        content = [{"type": "text", "text": text}] + shown
        request = self.vision.request(pairwise_system, content, PAIRWISE_SCHEMA)
        (winner, reasons), transcripts, _ = self.vision.ask(request, parse_winner, loop_key, first[0])
        return winner, reasons, transcripts

    def pairwise(self, a, b, brief, loop_key, seed, both_orders=False):
        """Which of ``a`` and ``b`` (each ``(run_dir, result)``) better satisfies the brief.

        The order shown is drawn from ``random.Random(seed)``, and the seed is recorded. With
        ``both_orders``, it's asked again the other way round; disagreement counts as a tie.
        Returns ``{winner: "a"|"b"|"tie", seed, a_shown_first, orders, ...}``.
        """
        a_first = random.Random(seed).random() < 0.5
        orders = [a_first, not a_first] if both_orders else [a_first]
        verdicts = []
        for shown_a_first in orders:
            first, second = (a, b) if shown_a_first else (b, a)
            winner, reasons, transcripts = self.compare(first, second, brief, loop_key)
            mapped = "tie" if winner == "tie" else ("a" if (winner == "A") == shown_a_first else "b")
            verdicts.append({"a_shown_first": shown_a_first, "winner": mapped, "reasons": reasons,
                             "transcripts": transcripts})
        winners = {verdict["winner"] for verdict in verdicts}
        return {
            "model": self.model,
            "prompt_version": self.pairwise_version,
            "layout": self.pairwise_layout,
            "winner": winners.pop() if len(winners) == 1 else "tie",
            "seed": seed,
            "a_shown_first": a_first,
            "orders": verdicts,
        }
