"""Attempt counting: the seed and NO_CHANGE re-renders after a failure are not attempts."""

from pathlib import Path

from harness import loop, runs

from research import SEED_PATH, attempts

SEED = Path(SEED_PATH).read_bytes()


def test_is_attempt():
    assert not attempts.is_attempt(SEED, SEED)
    assert attempts.is_attempt(b"new", SEED)
    assert attempts.is_attempt(b"same", SEED, previous_source=b"same"), "unchanged without a failure counts"
    assert not attempts.is_attempt(b"same", SEED, previous_source=b"same", rewriter_failed=True)
    assert attempts.is_attempt(b"new", SEED, previous_source=b"old", rewriter_failed=True)


def _history(tmp_path, sources):
    history = []
    for index, source in enumerate(sources, start=1):
        run_dir = tmp_path / "run-{}".format(index)
        run_dir.mkdir()
        (run_dir / runs.SOURCE_FILENAME).write_bytes(source)
        history.append(loop.Iteration(index, str(run_dir), {"status": "ok"}))
    return history


def test_attempts_drops_the_seed_and_no_change_rerenders(tmp_path):
    # 1: refusal on iteration 1, so the seed is rendered; 2: real; 3: refusal, re-render; 4: real.
    history = _history(tmp_path, [SEED, b"first", b"first", b"second"])
    kept = attempts.attempts(history, SEED, failed_iterations={1, 3})
    assert [item.index for item in kept] == [2, 4]
