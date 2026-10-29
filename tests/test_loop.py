"""The loop driver: iteration, the rewriter seam, stop conditions, timeouts and publishing."""

import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import FIXTURES_DIR, SCRIPTS_DIR, SMOKE_SAMPLES, VIEWS, blender_executable, runs
from harness import loop
from test_visual_regression import MAX_MEAN_DIFFERENCE, mean_difference

MINIMAL = (FIXTURES_DIR / "minimal_asset.py").read_text()
BUILD_ERROR = (FIXTURES_DIR / "build_error_asset.py").read_text()
SLOW = (FIXTURES_DIR / "slow_asset.py").read_text()

IN_DOCKER = Path(blender_executable()).name == "blender-docker"
# Long enough for a normal small render to finish; the slow fixture never does. A render in the
# container takes about 18 s including start-up, against about 3 s natively.
SHORT_TIMEOUT = 60.0 if IN_DOCKER else 15.0


@pytest.fixture
def workspace(tmp_path):
    """A throwaway workspace file, runs root and assets root, so the real ones are never touched."""
    asset = tmp_path / "workspace" / "probe_asset.py"
    asset.parent.mkdir()
    asset.write_text(MINIMAL)
    return asset, tmp_path / "runs", tmp_path / "assets"


def _loop(workspace, iterations, **kwargs):
    asset, runs_root, assets_root = workspace
    kwargs.setdefault("samples", SMOKE_SAMPLES)
    kwargs.setdefault("final_samples", SMOKE_SAMPLES)
    kwargs.setdefault("log", lambda line: None)
    return loop.run_loop(asset, iterations, runs_root=runs_root, assets_root=assets_root, **kwargs)


def _statuses(outcome):
    return [item.result["status"] for item in outcome.iterations]


# ---------------------------------------------------------------------------
# Pure Python: no Blender needed.
# ---------------------------------------------------------------------------

def test_resolve_asset_by_name_or_path():
    expected = str(Path(loop.WORKSPACE_DIR) / "toon_house.py")
    assert loop.resolve_asset("toon-house") == expected
    assert loop.resolve_asset("toon_house") == expected
    assert loop.resolve_asset(expected) == expected
    with pytest.raises(FileNotFoundError):
        loop.resolve_asset("no-such-asset")


def test_load_rewriter():
    assert loop.load_rewriter("noop") is loop.noop_rewriter
    assert loop.load_rewriter("harness.loop:noop_rewriter") is loop.noop_rewriter
    with pytest.raises(ValueError):
        loop.load_rewriter("harness.loop")


def test_load_rewriter_calls_a_factory_with_its_config():
    rewriter = loop.load_rewriter("harness.loop:ScriptedRewriter", ["new source"])
    assert isinstance(rewriter, loop.ScriptedRewriter)
    assert rewriter("old source", None) == "new source"
    with pytest.raises(ValueError, match="no config"):
        loop.load_rewriter("noop", {})


# A Blender that exits at once without a result: every iteration is a quick render_error.
NO_BLENDER = shutil.which("false")


def _raise_stop(reason):
    def stop(*args):
        raise loop.StopLoop(reason)

    return stop


def test_stop_loop_from_the_rewriter_ends_the_loop(workspace):
    calls = []

    def rewrite(source, previous):
        calls.append(previous)
        if len(calls) == 3:
            raise loop.StopLoop("infra_aborted")
        return loop.NO_CHANGE

    outcome = _loop(workspace, 5, rewrite=rewrite, blender=NO_BLENDER, max_consecutive_failures=5)
    assert outcome.stop_reason == "infra_aborted"
    assert len(outcome.iterations) == 2, "the iteration that raised never rendered"
    assert outcome.published is None


def test_observe_sees_each_iteration_and_can_stop_the_loop(workspace):
    seen = []

    def observe(iteration):
        seen.append(iteration)
        if iteration.index == 2:
            raise loop.StopLoop("budget_cap")

    outcome = _loop(workspace, 5, observe=observe, blender=NO_BLENDER, max_consecutive_failures=5)
    assert outcome.stop_reason == "budget_cap"
    assert [item.index for item in seen] == [1, 2]
    assert outcome.iterations == seen, "observe is called after the iteration joins the history"


def test_no_failure_limit_uses_the_whole_budget(workspace):
    outcome = _loop(workspace, 3, blender=NO_BLENDER, max_consecutive_failures=None)
    assert _statuses(outcome) == ["render_error"] * 3
    assert outcome.stop_reason == "budget"


def test_other_exceptions_still_propagate(workspace):
    def rewrite(source, previous):
        raise RuntimeError("bug")

    with pytest.raises(RuntimeError, match="bug"):
        _loop(workspace, 2, rewrite=rewrite, blender=NO_BLENDER)


def test_select_winner_is_given_the_history(workspace):
    histories = []

    def select_winner(history):
        histories.append(list(history))
        return history[0]

    outcome = _loop(workspace, 3, select_winner=select_winner, blender=NO_BLENDER,
                    max_consecutive_failures=3, publish_winner=False)
    assert len(histories) == 1 and histories[0] == outcome.iterations
    assert outcome.winner is outcome.iterations[0]


def test_latest_accepted():
    def item(index, coverage):
        return loop.Iteration(index, "run", {"status": "ok", "metrics": {"alpha_coverage": coverage}})

    history = [item(1, 0.4), item(2, 0.4), item(3, 0.01)]
    assert loop.latest_accepted(history).index == 2
    assert loop.latest_accepted(history[2:]) is None


def test_default_accept():
    ok = {"status": "ok", "metrics": {"alpha_coverage": 0.4}}
    assert loop.default_accept(ok)
    assert not loop.default_accept({"status": "ok", "metrics": {"alpha_coverage": 0.01}})
    assert not loop.default_accept({"status": "ok", "metrics": {"alpha_coverage": 0.95}})
    assert not loop.default_accept({"status": "build_error", "metrics": None})
    clipped = {"status": "ok", "metrics": {"alpha_coverage": 0.4, "clipped": True}}
    assert not loop.default_accept(clipped), "an asset running off the edge is not framed"


def _fake_run(directory, label):
    directory.mkdir(parents=True)
    (directory / "looking-north").mkdir()
    (directory / "looking-north" / "dimetric.png").write_text(label)
    (directory / runs.SOURCE_FILENAME).write_text(label)
    (directory / runs.LOG_FILENAME).write_text("log")
    return directory


def test_publish_replaces_only_what_it_published(tmp_path):
    assets_root = tmp_path / "assets"
    target = assets_root / "probe"
    target.mkdir(parents=True)
    (target / "hand-edited.blend").write_text("keep me")

    first = _fake_run(tmp_path / "runs" / "first", "first")
    loop.publish(first, assets_root, "probe")
    second = _fake_run(tmp_path / "runs" / "second", "second")
    # The second run has no asset.py, so the first one's copy must not linger.
    (second / runs.SOURCE_FILENAME).unlink()
    loop.publish(second, assets_root, "probe")

    assert (target / "looking-north" / "dimetric.png").read_text() == "second"
    assert not (target / runs.SOURCE_FILENAME).exists(), "files from the previous publish are removed"
    assert (target / "hand-edited.blend").read_text() == "keep me", "other files are left alone"
    assert not (target / runs.LOG_FILENAME).exists(), "the log is not part of the asset"

    manifest = json.loads((target / loop.PUBLISHED_MANIFEST).read_text())
    assert manifest["files"] == ["looking-north/dimetric.png"]
    assert (target / manifest["run"]).resolve() == second.resolve()


def test_harness_makes_no_network_or_model_imports():
    banned = {"socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "anthropic", "openai",
              "research"}
    for path in sorted((SCRIPTS_DIR / "harness").glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            else:
                continue
            for name in names:
                assert name.split(".")[0] not in banned, "{} imports {}".format(path.name, name)


# ---------------------------------------------------------------------------
# Blender.
# ---------------------------------------------------------------------------

def test_noop_loop_uses_whole_budget_and_renders_consistently(blender_path, workspace):
    asset, runs_root, assets_root = workspace
    outcome = _loop(workspace, 3, stop_on_accept=False, final=False)

    assert _statuses(outcome) == ["ok", "ok", "ok"]
    assert outcome.stop_reason == "budget"
    run_dirs = [Path(item.run_dir) for item in outcome.iterations]
    assert len(set(run_dirs)) == 3
    assert [p.parent for p in run_dirs] == [runs_root / "probe-asset"] * 3
    assert [item.result["iteration"] for item in outcome.iterations] == [1, 2, 3]
    assert asset.read_text() == MINIMAL, "the no-op rewriter must not touch the file"

    # Not byte-identical (see Phase 6 notes), but well within the regression threshold.
    for view in VIEWS:
        relative = Path("looking-{}".format(view)) / "dimetric.png"
        assert mean_difference(run_dirs[0] / relative, run_dirs[1] / relative) <= MAX_MEAN_DIFFERENCE

    assert outcome.winner.index == 3, "the latest accepted run wins"
    assert outcome.final is None
    assert Path(outcome.published) == assets_root / "probe-asset"
    assert (assets_root / "probe-asset" / runs.SHEET_FILENAME).is_file()


def test_winner_is_rerendered_at_final_quality_before_publishing(blender_path, workspace):
    _, runs_root, assets_root = workspace
    final_samples = SMOKE_SAMPLES + 4
    outcome = _loop(workspace, 3, final_samples=final_samples)

    final = outcome.final
    assert final.run_dir != outcome.winner.run_dir
    assert Path(final.run_dir).parent == runs_root / "probe-asset", "named after the asset, not asset.py"
    assert final.result["status"] == "ok"
    assert final.result["iteration"] == outcome.winner.index
    assert final.result["render"]["samples"] == final_samples
    assert outcome.winner.result["render"]["samples"] == SMOKE_SAMPLES
    assert Path(final.run_dir, runs.SOURCE_FILENAME).read_bytes() == Path(
        outcome.winner.run_dir, runs.SOURCE_FILENAME
    ).read_bytes()

    published = assets_root / "probe-asset"
    manifest = json.loads((published / loop.PUBLISHED_MANIFEST).read_text())
    assert (published / manifest["run"]).resolve() == Path(final.run_dir).resolve()
    assert runs.read_result(published)["render"]["samples"] == final_samples


def test_loop_stops_at_first_accepted_run(blender_path, workspace):
    outcome = _loop(workspace, 5, publish_winner=False)
    assert len(outcome.iterations) == 1
    assert outcome.stop_reason == "accepted"
    assert outcome.winner.index == 1
    assert outcome.published is None


def test_scripted_failure_is_recorded_and_loop_continues(blender_path, workspace):
    asset, _, _ = workspace
    rewriter = loop.ScriptedRewriter([MINIMAL, BUILD_ERROR, MINIMAL])
    outcome = _loop(workspace, 3, rewrite=rewriter, stop_on_accept=False)

    assert _statuses(outcome) == ["ok", "build_error", "ok"]
    assert "intentionally failed" in outcome.iterations[1].result["traceback"]
    assert asset.read_text() == MINIMAL

    # The rewriter sees the previous iteration, including the failed one, with its run directory.
    assert rewriter.calls[0][1] is None
    previous = rewriter.calls[2][1]
    assert previous.index == 2 and previous.result["status"] == "build_error"
    assert Path(previous.run_dir, runs.SOURCE_FILENAME).read_text() == BUILD_ERROR


def test_nothing_is_published_after_stop_loop(blender_path, workspace):
    _, _, assets_root = workspace
    outcome = _loop(workspace, 3, stop_on_accept=False, observe=_raise_stop("budget_cap"))
    assert outcome.stop_reason == "budget_cap"
    assert outcome.winner is not None, "the accepted run is still reported"
    assert outcome.final is None and outcome.published is None
    assert not assets_root.exists()


def test_consecutive_failures_stop_the_loop(blender_path, workspace):
    _, _, assets_root = workspace
    rewriter = loop.ScriptedRewriter([BUILD_ERROR])
    outcome = _loop(workspace, 5, rewrite=rewriter, max_consecutive_failures=2)

    assert _statuses(outcome) == ["build_error", "build_error"]
    assert outcome.stop_reason == "failures"
    assert outcome.winner is None and outcome.published is None
    assert not assets_root.exists(), "nothing is published without an accepted run"


def test_timeout_is_recorded_and_loop_continues(blender_path, workspace):
    rewriter = loop.ScriptedRewriter([SLOW, MINIMAL])
    outcome = _loop(workspace, 2, rewrite=rewriter, stop_on_accept=False, timeout=SHORT_TIMEOUT)

    assert _statuses(outcome) == ["timeout", "ok"]
    timed_out = outcome.iterations[0]
    assert timed_out.result["duration_s"] >= SHORT_TIMEOUT
    assert "timeout" in timed_out.result["traceback"]
    assert Path(timed_out.run_dir, runs.LOG_FILENAME).is_file(), "partial output is still logged"

    if IN_DOCKER:
        leftover = subprocess.run(
            ["docker", "ps", "-q", "--filter", "name=blender-llm-"], capture_output=True, text=True
        )
        assert leftover.stdout.strip() == "", "the timed-out container must be removed"
