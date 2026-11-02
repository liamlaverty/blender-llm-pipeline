"""The experiment ledger: one JSON object per line, append-only, the source of truth for cost.

Every model call is recorded *before* its result is acted on, so a crash never loses a paid call.
Rows with role ``event`` record what isn't a call: loops starting and finishing, each iteration's
result, the budget cap, loops not run.
"""

import datetime
import json
import os
import threading

ROLES = ("rewriter", "repair", "critic", "selector", "judge", "event")
OUTCOMES = ("ok", "rewriter_failure", "judge_failure", "infra_error", "client_error")

FIELDS = (
    "time",
    "loop",            # <variant>/<slot>/<brief_id>
    "iteration",       # loop iteration, or None for post-hoc calls
    "role",
    "run_dir",         # relative to the repo, or None
    "model_requested",
    "model_served",    # differs from model_requested after a fallback
    "usage",           # input, output, cache-read and cache-write tokens
    "cost_usd",
    "stop_reason",     # the API's stop_reason, or None
    "retries",         # transient retries before this call succeeded
    "outcome",
    "transcript",      # path under transcripts/, or None
    "event",           # for role "event": loop_started, loop_finished, iteration, not_run, …
    "detail",          # for role "event": a small dict
)

# Usage keys as the API reports them, and the price-table key each is charged at.
_PRICED_USAGE = {
    "input_tokens": "input",
    "output_tokens": "output",
    "cache_read_input_tokens": "cache_read",
    "cache_creation_input_tokens": "cache_write",
}


def cost_usd(usage, price):
    """Dollars for ``usage`` at ``price`` (dollars per million tokens, keyed as in config.json)."""
    return sum((usage.get(key) or 0) * price[rate] for key, rate in _PRICED_USAGE.items()) / 1_000_000


# One lock per ledger file, shared by every Ledger object for it: concurrent loops and judge calls
# (``concurrency`` in the configs) append to the same file from several threads.
_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(path):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(os.path.abspath(path), threading.Lock())


class Ledger:
    def __init__(self, path):
        self.path = str(path)
        self._lock = _lock_for(self.path)

    def record(self, **fields):
        unknown = set(fields) - set(FIELDS)
        if unknown:
            raise ValueError("Unknown ledger field(s): {}".format(sorted(unknown)))
        if fields.get("role") not in ROLES:
            raise ValueError("role must be one of {}, got {!r}".format(ROLES, fields.get("role")))
        if fields.get("outcome") is not None and fields["outcome"] not in OUTCOMES:
            raise ValueError("outcome must be one of {}, got {!r}".format(OUTCOMES, fields["outcome"]))
        row = {field: fields.get(field) for field in FIELDS}
        row["time"] = row["time"] or datetime.datetime.now(datetime.timezone.utc).isoformat()
        line = json.dumps(row, sort_keys=True) + "\n"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self._lock, open(self.path, "a", encoding="utf-8") as handle:
            handle.write(line)
            handle.flush()
            os.fsync(handle.fileno())
        return row

    def event(self, loop_key, event, iteration=None, run_dir=None, **detail):
        return self.record(role="event", loop=loop_key, event=event, iteration=iteration,
                           run_dir=run_dir, detail=detail or None)

    def rows(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]

    def total_cost(self):
        return total_cost(self.rows())


def total_cost(rows):
    return sum(row.get("cost_usd") or 0.0 for row in rows)


def failed_iterations(rows, loop_key):
    """Iterations of one loop whose rewriter call ended as a rewriter failure."""
    return {
        row["iteration"]
        for row in rows
        if row["loop"] == loop_key and row["role"] == "rewriter" and row["outcome"] == "rewriter_failure"
    }
