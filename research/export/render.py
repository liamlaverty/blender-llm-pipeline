"""Export render from the host: one asset at the game's spec, through Blender in Docker.

    BLENDER=scripts/blender-docker python -m research.export.render <asset.py | run dir> --n 2
    BLENDER=scripts/blender-docker python -m research.export.render <run dir> --brief research/briefs/small-town-briefs/post_office.md --preview

n, the footprint in tiles, comes from ``--n`` or from the brief's plot (``--brief``), which must be
a square of whole tiles. Each export is a fresh directory, ``runs/export/<asset>/<UTC>-<nnn>/``,
holding ``asset.py``, the sprites ``r<rotation>_z<tile px>.png``, ``export.json`` and
``blender.log``. ``--preview`` also composes ``preview.png``: every sprite on a drawn tile grid.
"""

import argparse
import json
import os
import sys

from harness import export_frame, runner, runs

from research import REPO_ROOT
from research import briefs as briefs_module
from research.layout import RUNS_ROOT

SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
EXPORT_SCRIPT = os.path.join(SCRIPTS_DIR, "harness", "export.py")
SPEC_PATH = os.path.join(REPO_ROOT, "research", "export", "game-spec.json")
EXPORT_ROOT = os.path.join(RUNS_ROOT, "export")
EXPORT_FILENAME = "export.json"
TIMEOUT_S = 900
_LOG_TAIL_LINES = 40


def footprint_n(brief, tile_m):
    """n for an n × n footprint from the brief's plot, or raise ValueError saying why it has none."""
    plot = briefs_module.footprint(brief)
    if plot is None:
        raise ValueError("{} has no plot, so its footprint is unknown; pass --n".format(brief.id))
    if plot[0] != plot[1] or plot[0] % tile_m:
        raise ValueError("{}'s plot {:g} m × {:g} m isn't a square of whole {:g} m tiles".format(brief.id, *plot, tile_m))
    return int(plot[0] // tile_m)


def asset_source(path):
    """The asset file to export: ``path`` itself, or a run directory's ``asset.py``."""
    return os.path.join(path, runs.SOURCE_FILENAME) if os.path.isdir(path) else path


def read_export(export_dir):
    with open(os.path.join(export_dir, EXPORT_FILENAME), encoding="utf-8") as handle:
        return json.load(handle)


def export(asset_path, n, name, out_root=EXPORT_ROOT, spec_path=SPEC_PATH, samples=None, view_transform=None,
           blender=None, timeout=TIMEOUT_S):
    """Export one asset into a fresh directory; return the directory. ``export.json`` always exists after."""
    out_dir = runs.new_run_dir(out_root, name)
    args = ["--asset", asset_path, "--out", out_dir, "--spec", spec_path, "--n", str(n), "--name", name]
    if samples:
        args += ["--samples", str(samples)]
    if view_transform:
        args += ["--view-transform", view_transform]
    process, output, timed_out, duration, _ = runner.run_blender(
        EXPORT_SCRIPT, args, os.path.join(out_dir, runs.LOG_FILENAME), blender, timeout)
    if not os.path.exists(os.path.join(out_dir, EXPORT_FILENAME)):
        tail = "\n".join(output.splitlines()[-_LOG_TAIL_LINES:])
        reason = ("Killed after the {}s timeout.".format(timeout) if timed_out else
                  "Blender exited with code {} without writing {}.".format(process.returncode, EXPORT_FILENAME))
        with open(os.path.join(out_dir, EXPORT_FILENAME), "w", encoding="utf-8") as handle:
            json.dump({"asset": name, "status": "timeout" if timed_out else "render_error", "n": n,
                       "duration_s": duration, "traceback": "{} Last lines of {}:\n{}".format(
                           reason, runs.LOG_FILENAME, tail)}, handle, indent=2, sort_keys=True)
            handle.write("\n")
    return out_dir


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m research.export.render", description=__doc__.splitlines()[0])
    parser.add_argument("asset", help="an asset .py file, or a run directory holding asset.py")
    size = parser.add_mutually_exclusive_group(required=True)
    size.add_argument("--n", type=int, help="footprint size in tiles (n × n)")
    size.add_argument("--brief", help="a brief whose plot gives the footprint")
    parser.add_argument("--name", help="asset name (default: the brief's id, or the file's name)")
    parser.add_argument("--spec", default=SPEC_PATH)
    parser.add_argument("--samples", type=int)
    parser.add_argument("--view-transform", dest="view_transform", help="e.g. Filmic, to compare with the spec's")
    parser.add_argument("--preview", action="store_true", help="also compose preview.png on a tile grid")
    args = parser.parse_args(argv)

    spec = export_frame.load_spec(args.spec)
    source = asset_source(args.asset)
    name = args.name
    if args.brief:
        brief = briefs_module.parse(args.brief)
        n = footprint_n(brief, spec["tile_m"])
        name = name or brief.id.replace("_", "-")
    else:
        n = args.n
    if not name:
        # A run directory is runs/…/<asset>/<stamp>/, so its parent names the asset.
        name = (os.path.basename(os.path.dirname(os.path.abspath(args.asset.rstrip("/"))))
                if os.path.isdir(args.asset) else runs.asset_name(source))
    out_dir = export(source, n, name, spec_path=args.spec, samples=args.samples, view_transform=args.view_transform)
    record = read_export(out_dir)
    print("{}: {}{} -> {}".format(name, record["status"],
                                  " ({})".format("; ".join(record.get("problems") or [])) if record.get("problems") else "",
                                  os.path.relpath(out_dir, os.getcwd())))
    if args.preview and record["status"] == "ok":
        from research.export import preview
        print("preview: {}".format(os.path.relpath(preview.compose(out_dir), os.getcwd())))
    return 0 if record["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
