"""The matrix runner: isolation, the ledger, the budget cap and resuming. No model calls."""

import json
import shutil
from pathlib import Path

import pytest

from harness import loop as harness_loop

from research import REPO_ROOT, config as config_module, experiment, layout
from research.ledger import Ledger

FIXTURES = Path(__file__).resolve().parent / "fixtures"
# A Blender that exits at once without a result: every iteration is a quick render_error.
NO_BLENDER = shutil.which("false")


def _config(**changes):
    raw = json.loads((FIXTURES / "dry.json").read_text())
    raw.update(changes)
    return config_module.validate(raw)


def _run(tmp_path, config, factory, **kwargs):
    kwargs.setdefault("log", lambda line: None)
    return experiment.run_experiment(config, factory, experiments_root=str(tmp_path / "experiments"),
                                     runs_root=str(tmp_path / "runs"), **kwargs)


def _ledger(tmp_path, config):
    return Ledger(tmp_path / "experiments" / config["id"] / "ledger.jsonl")


def _events(tmp_path, config, name):
    return [row for row in _ledger(tmp_path, config).rows() if row["event"] == name]


def _paid_factory(cost):
    """A rewriter that records a paid call in the ledger each iteration, then changes nothing."""
    def factory(loop_config):
        ledger = Ledger(loop_config["loop"]["ledger_path"])
        calls = []

        def rewrite(source, previous):
            calls.append(previous)
            ledger.record(role="rewriter", loop=loop_config["loop"]["key"], iteration=len(calls),
                          cost_usd=cost, outcome="ok")
            return harness_loop.NO_CHANGE

        return rewrite

    return factory


def test_factory_gets_the_loop_config(tmp_path):
    configs = []

    def factory(loop_config):
        configs.append(loop_config)
        return harness_loop.noop_rewriter

    config = _config(briefs=["water_well"], variants=["B"], iterations=1)
    _run(tmp_path, config, factory, blender=NO_BLENDER)
    (loop_config,) = configs
    assert loop_config["iterations"] == 1
    assert loop_config["loop"]["key"] == "B/rep-1/water_well"
    assert loop_config["loop"]["brief_path"].endswith("research/briefs/water_well.md")
    assert Path(loop_config["loop"]["ledger_path"]) == tmp_path / "experiments/dry-9a/ledger.jsonl"


def test_every_loop_uses_its_whole_budget(tmp_path):
    config = _config(briefs=["water_well"], variants=["B"], iterations=3)
    outcomes = _run(tmp_path, config, _paid_factory(0.0), blender=NO_BLENDER)
    assert outcomes == {"B/rep-1/water_well": "budget"}, "failures don't end an experiment loop early"
    assert len(_events(tmp_path, config, "iteration")) == 3


def test_dry_run_loops_are_isolated(blender_path, tmp_path):
    workspace_before = {path: path.read_bytes() for path in (Path(REPO_ROOT) / "workspace").glob("*.py")}
    config = _config(briefs=["water_well"], iterations=2)
    outcomes = _run(tmp_path, config, experiment.dry_factory)

    assert outcomes == {"B/rep-1/water_well": "budget", "C/rep-1/water_well": "budget"}
    trees = [tmp_path / "runs/dry-9a" / variant / "rep-1/water-well" for variant in ("B", "C")]
    assert [len(list(tree.iterdir())) for tree in trees] == [2, 2]
    for variant in ("B", "C"):
        asset = tmp_path / "experiments/dry-9a/workspace" / variant / "rep-1/water_well.py"
        assert asset.read_text() == experiment.DRY_SOURCE
    statuses = [row["detail"]["status"] for row in _events(tmp_path, config, "iteration")]
    assert statuses == ["ok"] * 4
    assert {path: path.read_bytes() for path in workspace_before} == workspace_before


def test_budget_cap_stops_the_matrix_evenly(tmp_path):
    config = _config(budget_usd=1.5, iterations=1, variants=["B", "C"], briefs=["water_well", "market_crate"])
    outcomes = _run(tmp_path, config, _paid_factory(1.0), blender=NO_BLENDER)
    # Order is repetition → brief → variant: B then C of water_well, then market_crate.
    assert outcomes == {
        "B/rep-1/water_well": "budget",
        "C/rep-1/water_well": "budget_cap",
        "B/rep-1/market_crate": "not_run",
        "C/rep-1/market_crate": "not_run",
    }
    assert len(_events(tmp_path, config, "budget_cap")) == 1
    assert len(_events(tmp_path, config, "not_run")) == 2
    assert experiment.status(config, str(tmp_path / "experiments")).startswith("dry-9a: 1/4 loops finished, $2.00")


def test_resume_skips_finished_loops_and_restarts_interrupted_ones(tmp_path):
    config = _config(iterations=1, variants=["B"], briefs=["water_well", "market_crate"])
    calls = []

    def crashing_factory(loop_config):
        calls.append(loop_config["loop"]["key"])
        if loop_config["loop"]["brief_id"] == "market_crate":
            raise RuntimeError("simulated crash")
        return harness_loop.noop_rewriter

    with pytest.raises(RuntimeError):
        _run(tmp_path, config, crashing_factory, blender=NO_BLENDER)

    calls.clear()
    outcomes = _run(tmp_path, config, _recording(calls), blender=NO_BLENDER)
    assert calls == ["B/rep-1-retry-1/market_crate"], "only the interrupted loop runs again"
    assert outcomes == {"B/rep-1/market_crate": "budget"}

    calls.clear()
    assert _run(tmp_path, config, _recording(calls), blender=NO_BLENDER) == {}
    assert calls == []


def _recording(calls):
    def factory(loop_config):
        calls.append(loop_config["loop"]["key"])
        return harness_loop.noop_rewriter

    return factory


def test_budget_capped_loops_rerun_when_the_budget_is_raised(tmp_path):
    config = _config(budget_usd=0.5, iterations=1, variants=["B"], briefs=["water_well"])
    assert _run(tmp_path, config, _paid_factory(1.0), blender=NO_BLENDER) == {"B/rep-1/water_well": "budget_cap"}
    raised = dict(config, budget_usd=5.0)
    assert _run(tmp_path, raised, _paid_factory(1.0), blender=NO_BLENDER) == {"B/rep-1/water_well": "budget"}
    assert (tmp_path / "experiments/dry-9a/workspace/B/rep-1-retry-1/water_well.py").exists()


def test_config_is_frozen_once_loops_start(tmp_path):
    config = _config(iterations=1, variants=["B"], briefs=["water_well"])
    _run(tmp_path, config, _recording([]), blender=NO_BLENDER)
    with pytest.raises(config_module.ConfigError, match=r"frozen.*\['iterations'\]"):
        _run(tmp_path, dict(config, iterations=2), _recording([]), blender=NO_BLENDER)


def test_cli_dry_run_and_status(blender_path, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(layout, "EXPERIMENTS_ROOT", str(tmp_path / "experiments"))
    monkeypatch.setattr(layout, "RUNS_ROOT", str(tmp_path / "runs"))
    raw = json.loads((FIXTURES / "dry.json").read_text())
    raw.update(variants=["B"], briefs=["water_well"], iterations=1)
    path = tmp_path / "dry.json"
    path.write_text(json.dumps(raw))

    assert experiment.main(["run", str(path), "--dry-run"]) == 0
    assert experiment.main(["status", str(path)]) == 0
    assert capsys.readouterr().out.strip().endswith("dry-9a: 1/1 loops finished, $0.00 of $1.00 spent")


def test_experiment_loops_frame_automatically(tmp_path, monkeypatch):
    seen = []
    real = harness_loop.runner.new_run

    def spy(*args, **kwargs):
        seen.append(kwargs.get("auto_frame"))
        return real(*args, **kwargs)
    monkeypatch.setattr(harness_loop.runner, "new_run", spy)
    _run(tmp_path, _config(), experiment.dry_factory, blender=NO_BLENDER)
    assert seen and all(seen), "every research render is framed from its measured size"



def _earlier_run(tmp_path, config, version):
    """A ledger holding one iteration whose run recorded ``version``."""
    run_dir = tmp_path / "old-run"
    run_dir.mkdir()
    (run_dir / "result.json").write_text(json.dumps({"status": "ok", "blender_version": version}))
    _ledger(tmp_path, config).event("B/rep-1/x", "iteration", iteration=1, run_dir=str(run_dir), status="ok")


def test_an_experiment_refuses_to_mix_blender_versions(tmp_path, monkeypatch):
    config = _config()
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "5.2.3")
    _earlier_run(tmp_path, config, "3.6.5")
    with pytest.raises(experiment.MixedBlenderError, match="used Blender 3.6.5, and this one would use 5.2.3"):
        _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER)
    assert not _events(tmp_path, config, "loop_started"), "refused before any loop starts"


def test_mixing_blender_versions_can_be_allowed(tmp_path, monkeypatch):
    config = _config()
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "5.2.3")
    _earlier_run(tmp_path, config, "3.6.5")
    warnings = []
    _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER, allow_mixed_blender=True, log=warnings.append)
    assert any("used Blender 3.6.5" in line for line in warnings)
    assert {row["detail"]["blender_version"] for row in _events(tmp_path, config, "loop_started")} == {"5.2.3"}


def test_a_fresh_experiment_records_its_blender_version(tmp_path, monkeypatch):
    config = _config()
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "5.2.3")
    _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER)
    assert _events(tmp_path, config, "loop_started")[0]["detail"]["blender_version"] == "5.2.3"
    assert experiment.blender_versions_used(_ledger(tmp_path, config)) == [], "the fake Blender rendered nothing"


def test_a_finished_experiment_isnt_refused_on_another_blender(tmp_path, monkeypatch):
    config = _config()
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "3.6.5")
    _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER)  # every loop finishes
    _earlier_run(tmp_path, config, "3.6.5")
    monkeypatch.setattr(experiment.runner, "blender_version", lambda blender=None: "5.2.3")
    assert _run(tmp_path, config, experiment.dry_factory, blender=NO_BLENDER) == {}, "nothing to run, nothing refused"
