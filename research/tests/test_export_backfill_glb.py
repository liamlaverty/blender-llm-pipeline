"""The GLB back-fill's host side: which runs it picks, batching, and reading Blender's report. No Blender."""

import os

from research.export import backfill_glb


def _run(root, name, blend=True, glb=False):
    run_dir = root / name
    run_dir.mkdir(parents=True)
    if blend:
        (run_dir / "asset.blend").write_bytes(b"blend")
    if glb:
        (run_dir / "asset.glb").write_bytes(b"glTF")
    return str(run_dir)


def test_it_finds_runs_with_a_blend_and_no_glb(tmp_path):
    todo = _run(tmp_path, "exp/a/1")
    done = _run(tmp_path, "exp/a/2", glb=True)
    _run(tmp_path, "exp/b/1", blend=False)  # a failed run: nothing to export from
    assert backfill_glb.find_runs([tmp_path]) == [todo]
    assert backfill_glb.find_runs([tmp_path / "exp"], force=True) == [todo, done]


def test_it_batches_runs_and_reads_each_ones_outcome(tmp_path, monkeypatch):
    run_dirs = [_run(tmp_path, "r{:02d}".format(i)) for i in range(backfill_glb.BATCH + 3)]
    batches = []

    def fake_run_blender(script, args, log_path, blender=None, timeout=None):
        assert script == backfill_glb.SCRIPT and args[0] == "--list"
        listed = open(args[1], encoding="utf-8").read().split()
        batches.append(listed)
        lines = ["Blender 3.6.5", "GLB ok {} 3.6.28".format(listed[0])]
        lines += ["GLB failed {} couldn't open the blend: bad file".format(listed[1])]
        return None, "\n".join(lines), False, 1.0, []

    monkeypatch.setattr(backfill_glb.runner, "run_blender", fake_run_blender)
    outcome = backfill_glb.export_from_blends(run_dirs, log=lambda *a: None)
    assert [len(b) for b in batches] == [backfill_glb.BATCH, 3]
    assert outcome[run_dirs[0]] == ("ok", "3.6.28")
    assert outcome[run_dirs[1]] == ("failed", "couldn't open the blend: bad file")
    assert outcome[run_dirs[2]] == ("failed", "no report from Blender"), "a silent run counts as failed"
    assert os.path.basename(run_dirs[-1]) == "r{:02d}".format(backfill_glb.BATCH + 2)
