"""The one place research code calls the Claude API: streaming, retries, the ledger and transcripts.

Model results and infrastructure errors are kept apart:

- **transient** (connection errors, timeouts, 408, 409, 429, 5xx including 529 overloaded): retried
  here with exponential backoff and jitter, honouring ``retry-after``, for up to ``retry_limit_s``.
  The loop doesn't advance meanwhile, so no iteration is used. Past the limit, the loop is ended
  with ``StopLoop("infra_aborted")`` and re-run later;
- **client errors** (any other 4xx): a bug in our request or set-up. ``ClientError`` stops the whole
  experiment, because every later call would fail the same way;
- **model results**, including ``refusal`` and ``max_tokens`` stops, are returned to the caller.

The SDK's own retries are turned off so every retry is visible and counted. Every call, failed or
not, is written to the ledger before the caller sees its result. The API key comes from
``ANTHROPIC_API_KEY`` in the host environment and is never written anywhere.
"""

import dataclasses
import json
import os
import random
import time

from harness.loop import StopLoop

from research.ledger import cost_usd

TRANSIENT_STATUSES = {408, 409, 429}
FAILURE_STOPS = ("refusal", "max_tokens")
BACKOFF_BASE_S = 2.0
BACKOFF_CAP_S = 60.0


class ClientError(Exception):
    """A non-retryable API error: our request or set-up is wrong. Stops the experiment."""


@dataclasses.dataclass
class Call:
    """One finished API call, reduced to what callers need."""

    text: str                 # the concatenated text blocks
    stop_reason: str
    model_served: str
    usage: dict
    cost_usd: float
    retries: int
    transcript: str           # path relative to the experiment directory

    @property
    def failed(self):
        return self.stop_reason in FAILURE_STOPS


def _status(exc):
    status = getattr(exc, "status_code", None)
    return status if isinstance(status, int) else None


def is_connection_error(exc):
    # APITimeoutError subclasses APIConnectionError. Matched by name so tests need no SDK.
    return any(cls.__name__ == "APIConnectionError" for cls in type(exc).__mro__)


def classify(exc):
    """``transient``, ``client``, or None for an exception that isn't an API error at all."""
    status = _status(exc)
    if status is not None:
        return "transient" if status in TRANSIENT_STATUSES or status >= 500 else "client"
    return "transient" if is_connection_error(exc) else None


def retry_after(exc):
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    try:
        return float(headers.get("retry-after"))
    except (TypeError, ValueError):
        return None


def _usage_dict(usage):
    keys = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return {key: getattr(usage, key, None) or 0 for key in keys}


def _blocks(message):
    """Content blocks as plain dicts, for the transcript."""
    blocks = []
    for block in getattr(message, "content", None) or []:
        kind = getattr(block, "type", None)
        entry = {"type": kind}
        for field in ("text", "thinking"):
            if getattr(block, field, None):
                entry[field] = getattr(block, field)
        blocks.append(entry)
    return blocks


def default_sdk():
    import anthropic  # only live calls need the SDK

    return anthropic.Anthropic(max_retries=0)


class ModelClient:
    """Calls ``sdk.beta.messages.stream(**request)`` with retries, ledger rows and transcripts."""

    def __init__(self, ledger, experiment_dir, prices, sdk=None, retry_limit_s=900.0,
                 sleep=time.sleep, clock=time.monotonic, rng=None):
        self.ledger = ledger
        self.experiment_dir = experiment_dir
        self.prices = prices
        self._sdk = sdk
        self.retry_limit_s = retry_limit_s
        self.sleep = sleep
        self.clock = clock
        self.rng = rng or random.Random()

    @property
    def sdk(self):
        if self._sdk is None:
            self._sdk = default_sdk()
        return self._sdk

    def call(self, request, role, loop, iteration=None, run_dir=None, outcome_on_failure="rewriter_failure"):
        """Make one request; return a ``Call``. Raises ``StopLoop`` or ``ClientError`` on API errors."""
        model = request["model"]
        started = self.clock()
        retries = 0
        while True:
            try:
                with self.sdk.beta.messages.stream(**request) as stream:
                    message = stream.get_final_message()
                break
            except Exception as exc:
                kind = classify(exc)
                if kind is None:
                    raise
                if kind == "client":
                    self._record(role, loop, iteration, run_dir, model, retries, "client_error", exc=exc)
                    raise ClientError("{} from the API: {}".format(_status(exc), exc)) from exc
                if self.clock() - started >= self.retry_limit_s:
                    self._record(role, loop, iteration, run_dir, model, retries, "infra_error", exc=exc)
                    raise StopLoop("infra_aborted") from exc
                delay = retry_after(exc)
                if delay is None:
                    delay = min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** retries) * (0.5 + self.rng.random())
                retries += 1
                self.sleep(delay)

        usage = _usage_dict(message.usage)
        served = getattr(message, "model", None) or model
        price = self.prices.get(served) or self.prices.get(model)
        cost = cost_usd(usage, price) if price else None
        text = "".join(block["text"] for block in _blocks(message) if block["type"] == "text" and "text" in block)
        transcript = self._write_transcript(role, loop, iteration, request, message, usage, retries)
        call = Call(text, message.stop_reason, served, usage, cost, retries, transcript)
        self._record(role, loop, iteration, run_dir, model, retries,
                     outcome_on_failure if call.failed else "ok", call=call)
        return call

    def _record(self, role, loop, iteration, run_dir, model, retries, outcome, call=None, exc=None):
        self.ledger.record(
            role=role, loop=loop, iteration=iteration, run_dir=run_dir, model_requested=model,
            model_served=call.model_served if call else None, usage=call.usage if call else None,
            cost_usd=call.cost_usd if call else None, stop_reason=call.stop_reason if call else None,
            retries=retries, outcome=outcome, transcript=call.transcript if call else None,
            detail={"error": "{}: {}".format(type(exc).__name__, exc)[:500]} if exc else None,
        )

    def _write_transcript(self, role, loop, iteration, request, message, usage, retries):
        directory = os.path.join(self.experiment_dir, "transcripts", *loop.split("/"))
        os.makedirs(directory, exist_ok=True)
        stem = "{}-{}".format(iteration if iteration is not None else "post", role)
        path = os.path.join(directory, stem + ".json")
        counter = 1
        while os.path.exists(path):  # a repair, or a re-run of the same iteration
            counter += 1
            path = os.path.join(directory, "{}-{}.json".format(stem, counter))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({
                "request": request,
                "response": {
                    "model": getattr(message, "model", None),
                    "stop_reason": message.stop_reason,
                    "content": _blocks(message),
                },
                "usage": usage,
                "retries": retries,
            }, handle, indent=2, sort_keys=True, default=str)
            handle.write("\n")
        return os.path.relpath(path, self.experiment_dir)
