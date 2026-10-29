"""The ledger: append-only rows, validated fields, and cost."""

import json

import pytest

from research import ledger as ledger_module
from research.ledger import Ledger

PRICE = {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 8.0}


def test_record_fills_every_field_and_appends(tmp_path):
    ledger = Ledger(tmp_path / "exp" / "ledger.jsonl")
    ledger.record(role="rewriter", loop="B/rep-1/well", iteration=1, cost_usd=0.5, outcome="ok")
    ledger.event("B/rep-1/well", "loop_finished", stop_reason="budget")
    rows = ledger.rows()
    assert [row["role"] for row in rows] == ["rewriter", "event"]
    assert all(set(row) == set(ledger_module.FIELDS) for row in rows)
    assert rows[0]["time"] and rows[0]["retries"] is None
    assert rows[1]["detail"] == {"stop_reason": "budget"}
    assert len((tmp_path / "exp" / "ledger.jsonl").read_text().splitlines()) == 2
    assert json.loads((tmp_path / "exp" / "ledger.jsonl").read_text().splitlines()[0])["cost_usd"] == 0.5


@pytest.mark.parametrize(
    "fields, message",
    [
        ({"role": "rewriter", "colour": "red"}, "Unknown ledger field"),
        ({"role": "poet"}, "role must be one of"),
        ({"role": "judge", "outcome": "great"}, "outcome must be one of"),
    ],
)
def test_record_rejects_bad_rows(tmp_path, fields, message):
    with pytest.raises(ValueError, match=message):
        Ledger(tmp_path / "ledger.jsonl").record(**fields)


def test_cost():
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 500_000,
             "cache_creation_input_tokens": None}
    assert ledger_module.cost_usd(usage, PRICE) == pytest.approx(4.0 + 2.0 + 0.1)


def test_total_cost_and_failed_iterations(tmp_path):
    ledger = Ledger(tmp_path / "ledger.jsonl")
    assert ledger.total_cost() == 0
    ledger.record(role="rewriter", loop="L", iteration=1, cost_usd=0.25, outcome="ok")
    ledger.record(role="rewriter", loop="L", iteration=2, cost_usd=0.5, outcome="rewriter_failure")
    ledger.record(role="rewriter", loop="M", iteration=1, cost_usd=1.0, outcome="rewriter_failure")
    assert ledger.total_cost() == pytest.approx(1.75)
    assert ledger_module.failed_iterations(ledger.rows(), "L") == {2}
