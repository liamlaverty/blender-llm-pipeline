"""The API client: retries, error classes, the ledger and transcripts. Fake SDK, no network."""

import json

import pytest

from harness.loop import StopLoop

from research.client import ClientError, ModelClient, classify
from research.ledger import Ledger
from research.tests.fakes import (APIConnectionError, APIStatusError, APITimeoutError, FakeSDK, RemoteProtocolError,
                                  message)

PRICES = {"claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.2, "cache_write": 5.0},
          "claude-opus-5": {"input": 5.0, "output": 25.0, "cache_read": 0.5, "cache_write": 6.25}}
REQUEST = {"model": "claude-opus-5-5", "max_tokens": 100, "messages": [{"role": "user", "content": "hi"}]}


class Clock:
    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def _client(tmp_path, script, retry_limit_s=900.0):
    clock = Clock()
    ledger = Ledger(tmp_path / "ledger.jsonl")
    client = ModelClient(ledger, str(tmp_path), PRICES, sdk=FakeSDK(script), retry_limit_s=retry_limit_s,
                         sleep=clock.sleep, clock=clock)
    return client, ledger, clock


@pytest.mark.parametrize("exc, kind", [
    (APIStatusError(529), "transient"), (APIStatusError(429), "transient"), (APIStatusError(500), "transient"),
    (APIStatusError(408), "transient"), (APIConnectionError(), "transient"), (APITimeoutError(), "transient"),
    (RemoteProtocolError(), "transient"),
    (APIStatusError(200, error_type="api_error"), "transient"),  # "Model unloaded." mid-stream
    (APIStatusError(200, error_type="overloaded_error"), "transient"),
    (APIStatusError(200, error_type="invalid_request_error"), "client"),
    (APIStatusError(400), "client"), (APIStatusError(401), "client"), (APIStatusError(404), "client"),
    (APIStatusError(413), "client"), (ValueError("bug"), None),
])
def test_classify(exc, kind):
    assert classify(exc) == kind


def test_a_transient_error_is_retried_and_counted(tmp_path):
    client, ledger, clock = _client(tmp_path, [APIStatusError(529), APITimeoutError(), message(source="x")])
    call = client.call(REQUEST, role="rewriter", loop="B/rep-1/well", iteration=3)
    assert call.retries == 2 and not call.failed
    assert len(clock.sleeps) == 2 and 1.0 <= clock.sleeps[0] < 3.0 and 2.0 <= clock.sleeps[1] < 6.0
    (row,) = ledger.rows()
    assert row["retries"] == 2 and row["outcome"] == "ok" and row["iteration"] == 3


def test_retry_after_is_honoured(tmp_path):
    client, _, clock = _client(tmp_path, [APIStatusError(429, {"retry-after": "7"}), message(source="x")])
    client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    assert clock.sleeps == [7.0]


def test_retries_past_the_limit_abort_the_loop(tmp_path):
    client, ledger, _ = _client(tmp_path, [APIStatusError(529)] * 20, retry_limit_s=100.0)
    with pytest.raises(StopLoop) as excinfo:
        client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    assert excinfo.value.reason == "infra_aborted"
    (row,) = ledger.rows()
    assert row["outcome"] == "infra_error" and row["retries"] > 0 and row["cost_usd"] is None


def test_a_client_error_stops_the_experiment(tmp_path):
    client, ledger, clock = _client(tmp_path, [APIStatusError(400)])
    with pytest.raises(ClientError, match="400"):
        client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    assert clock.sleeps == [], "a 400 is never retried"
    assert ledger.rows()[0]["outcome"] == "client_error"


def test_other_exceptions_propagate_unrecorded(tmp_path):
    client, ledger, _ = _client(tmp_path, [ValueError("bug")])
    with pytest.raises(ValueError):
        client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    assert ledger.rows() == []


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_refusal_and_max_tokens_are_rewriter_failures(tmp_path, stop):
    client, ledger, _ = _client(tmp_path, [message(stop_reason=stop, text="")])
    call = client.call(REQUEST, role="rewriter", loop="L", iteration=2)
    assert call.failed
    assert ledger.rows()[0]["outcome"] == "rewriter_failure"


def test_cost_uses_the_model_that_served(tmp_path):
    served_by_fallback = message(source="x", model="claude-opus-5", input_tokens=1_000_000, output_tokens=0)
    client, ledger, _ = _client(tmp_path, [served_by_fallback])
    call = client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    assert call.model_served == "claude-opus-5" and call.cost_usd == pytest.approx(5.0)
    row = ledger.rows()[0]
    assert row["model_requested"] == "claude-opus-5-5" and row["model_served"] == "claude-opus-5"


def test_transcripts_are_written_per_call(tmp_path):
    client, ledger, _ = _client(tmp_path, [message(source="one"), message(source="two")])
    first = client.call(REQUEST, role="rewriter", loop="B/rep-1/well", iteration=1)
    second = client.call(REQUEST, role="rewriter", loop="B/rep-1/well", iteration=1)
    assert first.transcript == "transcripts/B/rep-1/well/1-rewriter.json"
    assert second.transcript == "transcripts/B/rep-1/well/1-rewriter-2.json"
    saved = json.loads((tmp_path / first.transcript).read_text())
    assert saved["request"] == REQUEST
    assert saved["response"]["content"][0] == {"type": "thinking", "thinking": "summary of thinking"}
    assert [row["transcript"] for row in ledger.rows()] == [first.transcript, second.transcript]


def test_the_api_key_is_never_written(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-secret-value")
    client, _, _ = _client(tmp_path, [APIStatusError(529), message(source="x")])
    client.call(REQUEST, role="rewriter", loop="L", iteration=1)
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert "sk-ant-test-secret-value" not in path.read_text()
