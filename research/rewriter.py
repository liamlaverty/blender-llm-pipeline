"""The Claude rewriter: ``make(config)`` returns ``rewrite(source, previous)`` for one loop.

Modes, from the loop's variant:

- **A-prime**: every attempt edits the seed and sees only the brief, never an earlier attempt;
- **B**: harness feedback. It edits the source the search policy picks, and sees the previous
  run's status, traceback, metrics, plot check and framing hints, plus an attempt log.

Each iteration is one stateless request. The system prompt (the asset rules, the two workspace
examples, style and output contract) is byte-identical across calls, so it's cached.

Before returning, the source is pre-checked on the host with the source guard and the AST-only
static check. It is never imported or executed here; the container does that. A failure gets
one repair request inside the same iteration, recorded separately so first-attempt validity
isn't inflated.
"""

import json
import os
import string

from harness import contract
from harness.loop import NO_CHANGE, StopLoop, default_accept

from research import REPO_ROOT, RESEARCH_DIR
from research import briefs as briefs_module
from research import feedback
from research.client import ModelClient
from research.ledger import Ledger

PROMPTS_DIR = os.path.join(RESEARCH_DIR, "prompts")
EXAMPLES = ("toon_house", "toon_cube")
MODES = ("A-prime", "B")
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "high"
MAX_TOKENS = 64000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
CONSECUTIVE_FAILURE_LIMIT = 2

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {"plan": {"type": "string"}, "source": {"type": "string"}},
    "required": ["plan", "source"],
    "additionalProperties": False,
}


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def load_prompt(name, version):
    return string.Template(_read(os.path.join(PROMPTS_DIR, "{}.{}.md".format(name, version))))


def system_prompt(version):
    """The cached system prompt. Must not vary between calls, or the cache never hits."""
    examples = {name: _read(os.path.join(REPO_ROOT, "workspace", name + ".py")).rstrip() for name in EXAMPLES}
    return load_prompt("rewriter-system", version).substitute(
        asset_rules=_read(os.path.join(REPO_ROOT, "docs", "asset-rules.md")).rstrip(), **examples)


class RewriterFailure(Exception):
    """The model's response can't be used: a refusal, a max_tokens stop, or unparseable output."""


class Rewriter:
    def __init__(self, config, client=None):
        loop = config["loop"]
        self.mode = loop["variant"]
        if self.mode not in MODES:
            raise ValueError("variant {!r} is not implemented yet; the rewriter supports {}".format(self.mode, MODES))
        self.loop_key = loop["key"]
        self.brief = briefs_module.parse(loop["brief_path"])
        self.seed = _read(loop["seed_path"])
        self.search_policy = config["search_policy"]
        self.budget_usd = config["budget_usd"]
        settings = config["models"].get("rewriter", {})
        self.model = settings.get("model", DEFAULT_MODEL)
        self.effort = settings.get("effort", DEFAULT_EFFORT)
        self.prompt_version = config["prompts"].get("rewriter", "v1")
        if self.model not in config["prices"]:
            raise ValueError("config.prices has no entry for {!r}; the budget cap needs it".format(self.model))
        self.ledger = Ledger(loop["ledger_path"])
        self.client = client or ModelClient(self.ledger, loop["experiment_dir"], config["prices"])
        self.system = system_prompt(self.prompt_version)
        self.turn_template = load_prompt("rewriter-turn", self.prompt_version)
        self.history = []        # every Iteration the loop has shown us, in order
        self.plans = {}          # iteration index -> the model's plan for it
        self.failures = 0        # consecutive rewriter failures

    # -- the loop's interface -------------------------------------------------------------

    def __call__(self, source, previous):
        if previous is not None:
            self.history.append(previous)
        index = len(self.history) + 1
        to_edit, reverted_from = self._source_to_edit(source)
        request = self._request(self._turn(to_edit, reverted_from))
        try:
            plan, new_source = self._ask(request, index, "rewriter")
        except RewriterFailure:
            self.failures += 1
            if self.failures >= CONSECUTIVE_FAILURE_LIMIT:
                raise StopLoop("rewriter_failures")
            return NO_CHANGE
        self.failures = 0
        self.plans[index] = plan
        return self._precheck_and_repair(new_source, index)

    # -- which source, and what to say ----------------------------------------------------

    def _source_to_edit(self, source):
        """``(source, reverted_from)``; ``reverted_from`` is the accepted iteration reverted to, if any."""
        if self.mode == "A-prime":
            return self.seed, None
        if self.search_policy == "revert_on_regression" and self.history and not default_accept(self.history[-1].result):
            accepted = [item for item in self.history if default_accept(item.result)]
            if accepted:
                best = accepted[-1]
                return _read(os.path.join(best.run_dir, "asset.py")), best
        return source, None

    def _turn(self, to_edit, reverted_from):
        first = self.mode == "A-prime" or not self.history
        if first:
            note = "A neutral starting file: one grey box. Replace whatever you need to."
        elif reverted_from:
            note = ("The last good version, from iteration {}. The latest attempt was rejected (see below), "
                    "so you are editing this one instead.".format(reverted_from.index))
        else:
            note = "The file as it was rendered in iteration {}.".format(self.history[-1].index)

        result_section = rejected_section = log_section = ""
        if not first:
            latest = self.history[-1]
            if reverted_from:
                rejected_section = "\n<rejected_attempt iteration=\"{}\">\n{}\n</rejected_attempt>\n".format(
                    latest.index, feedback.describe_result(latest.result, self.brief))
                result_section = "\n<result_of_file_to_edit iteration=\"{}\">\n{}\n</result_of_file_to_edit>\n".format(
                    reverted_from.index, feedback.describe_result(reverted_from.result, self.brief))
            else:
                result_section = "\n<result iteration=\"{}\">\n{}\n</result>\n".format(
                    latest.index, feedback.describe_result(latest.result, self.brief))
            log = [feedback.summary_line(item.index, item.result, self.plans.get(item.index)) for item in self.history]
            log_section = "\n<attempt_log>\n{}\n</attempt_log>\n".format("\n".join(log))

        instruction = ("Write an asset file that satisfies the brief." if first else
                       "Change what's needed to satisfy the brief and fix any problem above; keep what works.")
        instruction += " Return the complete file."
        return self.turn_template.substitute(
            brief=self.brief.markdown().rstrip(), file_note=note, source=to_edit.rstrip(),
            result_section=result_section, rejected_section=rejected_section, log_section=log_section,
            instruction=instruction)

    def _request(self, turn):
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": turn}],
            "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": self.effort, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }

    # -- calling the model ----------------------------------------------------------------

    def _check_budget(self, index):
        if self.ledger.total_cost() >= self.budget_usd:
            self.ledger.event(self.loop_key, "budget_cap", iteration=index, spent_usd=self.ledger.total_cost())
            raise StopLoop("budget_cap")

    def _ask(self, request, index, role):
        """``(plan, source)`` from one call, or RewriterFailure. API errors propagate from the client."""
        self._check_budget(index)
        call = self.client.call(request, role=role, loop=self.loop_key, iteration=index)
        if call.failed:
            raise RewriterFailure(call.stop_reason)
        try:
            parsed = json.loads(call.text)
            return str(parsed["plan"]), str(parsed["source"])
        except (ValueError, KeyError, TypeError) as exc:
            # Structured output should make this impossible, so it's logged loudly.
            self.ledger.event(self.loop_key, "unparseable_output", iteration=index, error=str(exc)[:300])
            raise RewriterFailure("unparseable output") from exc

    def _precheck(self, source):
        """None if the source passes the host-side checks, else the message. Never executes it."""
        try:
            contract.check_static(source)
        except contract.ContractError as exc:
            return str(exc)
        return None

    def _precheck_and_repair(self, source, index):
        problem = self._precheck(source)
        repaired = False
        if problem:
            turn = self.turn_template.substitute(
                brief=self.brief.markdown().rstrip(),
                file_note="The file you just returned. It failed the pre-check before rendering.",
                source=source.rstrip(), result_section="\n<precheck_error>\n{}\n</precheck_error>\n".format(problem),
                rejected_section="", log_section="",
                instruction="Fix the pre-check error without changing anything else. Return the complete file.")
            try:
                _, fixed = self._ask(self._request(turn), index, "repair")
            except RewriterFailure:
                fixed = None
            if fixed is not None:
                repaired = self._precheck(fixed) is None
                source = fixed
        self.ledger.event(self.loop_key, "precheck", iteration=index, passed_first=problem is None,
                          repaired=repaired, first_problem=(problem or "")[:300] or None)
        return source


def make(config, client=None):
    return Rewriter(config, client=client)
