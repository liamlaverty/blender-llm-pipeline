"""Concurrent model calls (phase 18.3): thread-safe ledgers and transcripts, and concurrent scoring and loops."""

import json
import os
import threading
import time

import pytest

from research import config as config_module, experiment, score
from research.client import ClientError
from research.judge import Judge, JudgeFailure
from research.ledger import Ledger
from research.select import Selector
from research.tests.test_experiment import NO_BLENDER, _config, _events, _run
from research.tests.test_judge import SELECT_SETTINGS, AutoSDK, _client, _experiment


class Peak:
    """Counts calls in flight; ``peak`` is the most at once."""

    def __init__(self):
        self.lock, self.now, self.peak = threading.Lock(), 0, 0

    def __enter__(self):
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)

    def __exit__(self, *exc):
        with self.lock:
            self.now -= 1


def test_concurrent_ledger_writes_are_whole_lines(tmp_path):
    path = tmp_path / "ledger.jsonl"

    def write(worker):
        ledger = Ledger(path)  # a separate object per thread, as separate loops have
        for index in range(200):
            ledger.event("L/{}".format(worker), "iteration", iteration=index)

    threads = [threading.Thread(target=write, args=(worker,)) for worker in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 1600
    assert {(row["loop"], row["iteration"]) for row in rows} == {("L/{}".format(w), i) for w in range(8) for i in range(200)}


def test_concurrent_transcripts_never_overwrite_each_other(tmp_path):
    _, client = _client(tmp_path, AutoSDK(), "c")

    class Message:
        stop_reason, model, content = "end_turn", "m", []

    paths = []
    lock = threading.Lock()

    def write():
        path = client._write_transcript("judge", "B/rep-1/x", 1, {"model": "m"}, Message(), {}, 0)
        with lock:
            paths.append(path)

    threads = [threading.Thread(target=write) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(paths)) == 12, "each call gets its own file"


def test_run_all_keeps_to_its_limit_and_reports_failures():
    peak, done, failed = Peak(), [], []

    def work(job):
        with peak:
            time.sleep(0.02)
        if job == 3:
            raise JudgeFailure("unusable")
        return job * 10

    score.run_all(list(range(12)), work, lambda job, r: done.append(r), lambda job, e: failed.append(job), 4)
    assert 1 < peak.peak <= 4
    assert sorted(done) == [j * 10 for j in range(12) if j != 3] and failed == [3]

    order = []
    score.run_all([1, 2, 3], lambda job: job, lambda job, r: order.append(r), None, 1)
    assert order == [1, 2, 3], "one at a time keeps the order"


def test_run_all_stops_on_a_client_error():
    started = []

    def work(job):
        started.append(job)
        time.sleep(0.01)
        if job == 0:
            raise ClientError("bad request")
        return job

    with pytest.raises(ClientError):
        score.run_all(list(range(40)), work, lambda job, r: None, lambda job, e: None, 2)
    assert len(started) < 40, "pending work is cancelled"


def test_workers_reads_the_judging_configs_concurrency():
    assert score.workers({}, "judge") == 1
    assert score.workers({"concurrency": 3}, "select") == 3
    assert score.workers({"concurrency": {"judge": 4}}, "judge") == 4
    assert score.workers({"concurrency": {"judge": 4}}, "select") == 1
    with pytest.raises(ValueError):
        score.workers({"concurrency": 0}, "judge")


class SlowSDK(AutoSDK):
    """AutoSDK that takes a moment per call and records how many were in flight."""

    def __init__(self):
        super().__init__()
        self.inflight = Peak()

    def stream(self, **request):
        with self.inflight:
            time.sleep(0.02)
            return super().stream(**request)


def _three_loop_experiment(tmp_path):
    """Three finished loops, each with its own two rendered runs and a failed one."""
    experiment_dir, _ = _experiment(tmp_path)
    ledger = Ledger(experiment_dir / "ledger.jsonl")
    for rep in (2, 3):
        loop_dir = tmp_path / "rep{}".format(rep)
        loop_dir.mkdir()
        other_dir, other_key = _experiment(loop_dir)
        key = other_key.replace("rep-1", "rep-{}".format(rep))
        for row in Ledger(other_dir / "ledger.jsonl").rows():
            ledger.event(key, row["event"], iteration=row["iteration"], run_dir=row["run_dir"], **(row["detail"] or {}))
    return experiment_dir


def _score(tmp_path, workers):
    tmp_path.mkdir()
    experiment_dir = _three_loop_experiment(tmp_path)
    sdk = SlowSDK()
    ledger, client = _client(tmp_path, sdk, "c")
    settings = dict(SELECT_SETTINGS, concurrency={"select": workers, "judge": workers})
    judge = Judge(settings, ledger, str(tmp_path), client=client)
    selector = Selector(settings, ledger, str(tmp_path), client=client)
    summary = score.score_experiment(str(experiment_dir), settings, judge=judge, selector=selector, log=lambda *a: None)
    read = lambda name: sorted((json.loads(line) for line in open(experiment_dir / name)),
                               key=lambda row: (row["loop"], row.get("run_dir") or row.get("run_b") or ""))
    strip = lambda rows: [{k: v for k, v in row.items() if k not in ("transcripts",)} for row in rows]
    return (summary, strip(read("selections.jsonl")), strip(read("judgements/absolute.jsonl")),
            read("judgements/pairwise.jsonl"), sdk, settings, judge, selector, experiment_dir)


def test_concurrent_scoring_gives_the_same_results_as_one_at_a_time(tmp_path):
    one = _score(tmp_path / "one", 1)
    four = _score(tmp_path / "four", 4)
    assert one[0].keys() == four[0].keys() and len(four[0]) == 3
    assert len(four[1]) == 3 and len(four[2]) == 9, "three loops selected, three runs each judged once"
    assert len(four[3]) == len(one[3]) == 3
    assert one[4].inflight.peak == 1 and 1 < four[4].inflight.peak <= 4
    for a, b in zip(one[2], four[2]):
        assert (a["loop"], a["roles"], [v["verdict"] for v in a["verdicts"]]) == \
               (b["loop"], b["roles"], [v["verdict"] for v in b["verdicts"]])
    for a, b in zip(one[3], four[3]):
        assert (a["loop"], a["a_role"], a["b_role"], a["winner"]) == (b["loop"], b["a_role"], b["b_role"], b["winner"])
    # Resuming finds nothing left to do.
    _, _, _, _, sdk, settings, judge, selector, experiment_dir = four
    calls = len(sdk.requests)
    score.score_experiment(str(experiment_dir), settings, judge=judge, selector=selector, log=lambda *a: None)
    assert len(sdk.requests) == calls


def test_experiment_concurrency_runs_every_loop_once(tmp_path, monkeypatch):
    config = _config(concurrency=3)
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "5.2.3")
    inflight = Peak()
    real = experiment.harness_loop.run_loop

    def run_loop(*args, **kwargs):
        with inflight:
            time.sleep(0.05)
            return real(*args, **kwargs)

    monkeypatch.setattr(experiment.harness_loop, "run_loop", run_loop)
    outcomes = _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER)
    cells = [row["detail"]["cell"] for row in _events(tmp_path, config, "loop_started")]
    finished = [row["detail"]["cell"] for row in _events(tmp_path, config, "loop_finished")]
    assert len(cells) == len(set(cells)) == len(outcomes) and sorted(cells) == sorted(finished)
    assert 1 < inflight.peak <= 3
    assert experiment.status(config, str(tmp_path / "experiments")).split(": ")[1].startswith(
        "{0}/{0} loops finished".format(len(cells)))


def test_concurrency_is_validated_and_never_frozen(tmp_path):
    with pytest.raises(config_module.ConfigError, match="concurrency"):
        _config(concurrency=0)
    saved = dict(_config())
    del saved["concurrency"]  # a config saved before the key existed
    assert config_module.frozen_difference(saved, _config(concurrency=3)) == []
    assert config_module.frozen_difference(saved, _config(iterations=_config()["iterations"] + 1)) == ["iterations"]
