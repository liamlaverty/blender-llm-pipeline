# Blender LLM Autoresearch Pipeline

An [autoresearch](https://github.com/karpathy/autoresearch)-inspired pipeline to produce 3d and 2d assets for videogames, using Blender and Local LLMs via LMStudio (or anything that conforms to the Anthropic API). The application currently produceds 2D-from-3D cel-shaded dimetric sprites for a City Builder type game (think a cartoon SimCity 2000). Though it'll do cel-shaded/dimetric just now, it can be adapted without too much effort to produce styles and themes for other games if you need.

Here's the pipeline using Google's Gemma-4 (quantised) to produce a newspaper office.

![](README-sample-images/newspaper-office-iterations.png)

Here's a petrol station produced from the pipeline:

![A cel-shaded petrol station rendered by Qwen/Gemma](README-sample-images/petrol-station.png "A petrol station, cel-shaded, rendered by the pipeline")

And here's a full dimetric city render of assets produced in the pipeline:

![A cel-shaded city rendered in monogame](README-sample-images/full-city-render.png "A full city rendered with the assets from the pipelin")

The pipeline is adaptable, and can do more than just buildings. Here's a dimetric Rook, themed after Scottish Baronial architecture.

![A cel-shaded city rendered in monogame](README-sample-images/baronial-rook-all-directions.png "A full city rendered with the assets from the pipelin")

And here's a city built entirely with chess pieces:

![Cel-shaded dimetric chess-piece city](README-sample-images/chess-city.png "A city rendered entirely with chess pieces")


AI was used in the production of the code and assets in this repository. This readme intro was human written, but you can reasonably assume that if you're looking at a code file, it was produced by a language model (a mix of varying tiers of Claude, GLM, and Kimi).

---

## Running the pipeline end-to-end

- **[human] Write the briefs:** follow `research/briefs/_template.md`, putting one `.md` per object in a set folder under `research/briefs/<set>/`, with a `_set.json` holding the game rules.
- **Check the briefs:** `python -m research.briefs check research/briefs/<set>`.
- **[human] Queue:** add a config to `research/configs/` (copy a `local-gemma-scotcity-*` one and change `id` and `brief_dir`).
- **Build:** `research.experiment run <config> --rewriter research.rewriter:make`. LLM writes an asset file which is rendered by Blender in Docker. Runs two reps of three iterations for each brief. 
- **Select:** `research.score experiments/<id> --config
  research/configs/judging/local-gemma-select-qwen-judge.json --stage select`. LLM picks the best accepted run per loop.
- **Judge:** `research.score experiments/<id> --config
  research/configs/judging/local-gemma-select-qwen-judge.json --stage judge`. LLM gives pass/fail verdicts per brief item plus 6 fixed criteria.
- **Prepare the review:** `research.export.candidates experiments/<id> --set <name>` & `research.export.stage`. Prepares assets for review
- **[human] Review:** `python -m http.server 8000` to serve the review site, open
  `research/export/review.html?set=<name>`, approve or reject each brief with notes, then export `approvals-<name>.jsonl` into `export/staging/<name>/`.
- **Pack:** `research.export.pack --set <name> --approvals export/staging/<name>/approvals-<name>.jsonl --version <date-name>`. This writes `export/<version>/` (sprites, `model.glb`, `manifest.json`); the format is in [research/export/PACK.md](research/export/PACK.md).
- **[human] Copy to monogame:** copy `export/<version>/` into the MonoGame project.
- **[human] Improve:** turn review notes into brief fixes, re-runs of near misses, or prompt and assetkit changes, each as a new version.

---

## Requirements

- **Docker Desktop**, with the pinned **Blender 5.2.3** image built (see
  [Running in Docker](#running-in-docker)). Every render runs in it: the harness, the export, the
  tests. A Blender installed on the Mac isn't used.
- **Python 3.9+ on the host** with `pytest`, `numpy` and `Pillow` — only needed to run the tests.
  The harness and asset files use Blender's bundled Python and need nothing installed.

Check the version:

```sh
scripts/blender-docker --version
```

---

## Rendering an asset

Each asset is one Python file in [workspace/](workspace/) that describes only *what the thing is*
(see [Writing an asset](#writing-an-asset)). The harness does everything else: camera, lights,
render settings, outlines, the four views, the contact sheet and the `.blend`.

Render one with the launcher. It runs in your normal Python, starts a fresh headless Blender, and
writes everything into a new run directory under `runs/`:

```sh
python scripts/harness/runner.py --asset workspace/toon_house.py --quality fast
# ok  5.26s  coverage=0.2657 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/20261028T150149Z-000
```

It takes `--quality`, `--samples`, `--projection`, `--azimuth-offset` and `--auto-frame` (below), plus `--runs-root` to put runs
somewhere other than `runs/`. It renders in the container (`scripts/blender-docker`); `BLENDER`
overrides the binary, for experiments only. The exit code is 0 when the run's status is `ok`, otherwise 1, and the
traceback is printed.

The launcher applies Blender's flags itself and runs the harness entrypoint inside Blender. You can
also call that entrypoint directly, which is what the launcher does underneath. The `--` separator
is required: Blender consumes everything before it, and the harness parses everything after it.

```sh
scripts/blender-docker \
  --background --factory-startup \
  --python scripts/harness/run_asset.py -- --asset workspace/toon_house.py --out "$TMPDIR/try"
```

Flag-by-flag:

| Flag | Why |
| --- | --- |
| `--background` | Run headless, no window |
| `--factory-startup` | Ignore local preferences so renders are reproducible |
| `--python scripts/harness/run_asset.py` | The harness entrypoint, the same for every asset |
| `-- <args>` | Arguments for the harness |

Called directly, there is no `blender.log` (only the launcher can capture Blender's own output), and
`--out` must not already hold a `result.json`.

### The assets

| Asset file | Produces |
| --- | --- |
| [workspace/toon_cube.py](workspace/toon_cube.py) | Cube with a different colour per face |
| [workspace/toon_house.py](workspace/toon_house.py) | Cartoon house: gable roof, door, windows, chimney, grass, gravel path, picket fence |

### Harness arguments

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | Path to the asset file |
| `--out` | *(required, `run_asset.py` only)* | Run directory to write into. Refused if it already holds a `result.json` |
| `--projection` | `dimetric` | `dimetric` (2:1, ~26.57° elevation), `isometric` (true 35.26°), or `perspective` |
| `--quality` | `final` | `fast` (16 samples) for iterating, `final` (128) for results worth keeping. Only the sample count differs, with the same seed and resolution, so a fast render is a faithful preview |
| `--samples` | *(from `--quality`)* | Exact Cycles sample count, overriding `--quality` |
| `--azimuth-offset` | `45` | Degrees added to each cardinal angle. `0` looks straight down an axis and shows only two faces; `45` gives the three-quarter view |
| `--auto-frame` | off | Frame from the asset's measured size (the framing rule, `framing.frame_for_bounds`), not its `CONFIG` `ortho_scale` and `focus_height`. `result.json` records the frame used, and the asset's own under `config.requested`. Research experiments always use it |

Outline width and framing are not flags. They belong to the asset, in its `CONFIG`.

Examples:

```sh
# Fast preview
python scripts/harness/runner.py --asset workspace/toon_house.py --samples 16

# True isometric
python scripts/harness/runner.py --asset workspace/toon_cube.py --projection isometric

# Flat-on cardinal views instead of three-quarter
python scripts/harness/runner.py --asset workspace/toon_house.py --azimuth-offset 0
```

---

## Writing an asset

An asset file is one Python module: a docstring, `from assetkit import …`, an optional `CONFIG`,
a `PALETTE` and a `build(palette)` function. **The rules are in
[docs/asset-rules.md](docs/asset-rules.md)**, with the `assetkit` API and an example. Its
`assetkit` reference is generated from the docstrings: after changing `assetkit`, run
`python tools/gen_asset_rules.py --write docs/asset-rules.md`. They are
the whole contract, written so they can be pasted into a prompt as they are. The harness enforces
every one, and reports a violation in the run's `result.json` with its line number.

The source guard catches accidents, not determined misuse. Real isolation comes from running Blender
in the container (see [Running in Docker](#running-in-docker)): no network, a read-only filesystem,
and only the repo and temp directory visible.

---

## Output

Every render gets its own directory, and nothing changes it once `result.json` is written. `runs/`
is git-ignored and grows with every render; delete old runs whenever you like.

```
runs/toon-house/20261028T150149Z-000/      UTC start time, then a counter for same-second runs
  asset.py                       byte-exact copy of the source that was rendered
  looking-north/dimetric.png     camera south of the subject, pointing north
  looking-east/dimetric.png
  looking-south/dimetric.png
  looking-west/dimetric.png
  all-directions.png             2x2 contact sheet
  asset.blend                    the rendered scene
  asset.glb                      the asset's meshes and flat colours as glTF (+Y up, -Z north, metres)
  result.json                    what happened (below)
  blender.log                    Blender's full stdout and stderr
```

`result.json` is written even when the run fails. Every field is always present, and is `null` when
unknown. Paths are relative to the run directory.

`asset.glb` (`scripts/harness/glb.py`) holds only the objects `build()` made, each material a plain
colour named after its `PALETTE` key. It's written after the blend, and a failure to write it
leaves the run `ok`, with `model` null and the reason in `model_error`. Runs from before it existed
get one from their blend with `research.export.backfill_glb`.

```json
{
  "status": "ok",
  "asset": "toon-house",
  "iteration": null,
  "duration_s": 4.59,
  "traceback": null,
  "blender_version": "5.2.3 LTS",
  "render": { "quality": "fast", "projection": "dimetric", "samples": 16, "azimuth_offset": 45.0 },
  "config": { "ortho_scale": 11.8, "focus_height": 1.95, "line_thickness": 3.0 },
  "outputs": { "sheet": "all-directions.png", "views": ["looking-north/dimetric.png", "..."], "blend": "asset.blend",
               "model": "asset.glb", "model_exporter": "5.2.41", "model_error": null },
  "metrics": { "alpha_coverage": 0.2657, "object_count": 62, "polygon_count": 412, "bbox": [6.7, 6.7, 3.9],
               "bounds": [[-3.35, -3.35, 0.0], [3.35, 3.35, 3.9]], "clipped": false }
}
```

| `status` | Meaning |
| --- | --- |
| `ok` | Rendered |
| `contract_error` | The file failed to load or broke the contract. `config`, `outputs` and `metrics` are `null` |
| `build_error` | `build()` raised, tried to exit, or created more than 250,000 polygons |
| `render_error` | Anything after `build()` failed, or Blender died without reporting |
| `timeout` | Reserved for the loop driver (Phase 6) |

`traceback` is the verbatim Python traceback whenever the status isn't `ok`. The metrics are cheap
checks for degenerate results:
- `alpha_coverage` is the fraction of non-transparent pixels in the contact sheet. Near 0 means
  nothing is in frame; near 1 means the asset overflows it.
- `object_count` is the number of objects `build()` created, and `polygon_count` their total faces.
- `bbox` is their combined size in metres, and `bounds` the same box as `[min_xyz, max_xyz]` in
  world space, so you can see where the asset stands. Both are `null` if there are no objects.
- `clipped` is true when any view has a non-transparent pixel on its outermost row or column: the
  asset runs off the edge of the frame. Coverage alone misses this. `null` when nothing rendered.

Notes on conventions:

- **+Y is north.** Directory names describe where the camera *points*, not where it sits.
- PNGs are RGBA with a **transparent background** (`film_transparent`), ready to drop into a game.
- Blender's own `.blend1` backup is disabled; run directories already keep the history.

---

## Running the loop

[scripts/harness/loop.py](scripts/harness/loop.py) repeats *rewrite → render → read the result*. It
starts a fresh Blender process for every iteration:

```sh
python scripts/harness/loop.py --asset toon-house --iterations 10
# [1/10] ok  5.26s  coverage=0.2657 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-000
# [final] ok  17.1s  coverage=0.2666 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-001
# toon-house: 1 iteration(s), stopped on accepted (1 ok)
# accepted: iteration 1  runs/toon-house/…-000
# final: ok  runs/toon-house/…-001
# published: assets/toon-house
```

Each iteration hands the current `workspace/<asset>.py`, and the previous iteration, to a
**rewriter**. The rewriter returns new source, which is written back over the workspace file and
rendered into a new run directory. The loop stops at the first of:
- the first **accepted** run: status `ok`, `0.05 < alpha_coverage < 0.9`, and not `clipped`;
- **`--max-failures`** runs in a row that didn't render;
- the end of the **iteration budget**.

Iterations render at the `fast` preset. The accepted run's exact source is then re-rendered once
at the `final` preset into a run of its own. If that render is accepted too, it is **published**:
- it's copied into `assets/<asset>/`, minus `blender.log`;
- a `published.json` is added, naming the run it came from;
- republishing removes only the files the previous publish wrote, so anything else you keep in that
  folder is left alone.

The exit code is 0 when a run was accepted and published (or `--no-publish` was given), otherwise 1.

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | `toon-house`, `toon_house` or a path to the asset file |
| `--iterations` | *(required)* | Iteration budget |
| `--samples` | `16` (`fast`) | Cycles samples per iteration |
| `--timeout` | `300` | Seconds per iteration render before Blender is killed and the run recorded as `timeout` |
| `--final-samples` | `128` (`final`) | Samples for the final re-render |
| `--final-timeout` | `900` | Seconds allowed for the final re-render |
| `--no-final` | off | Publish the winning fast render as it is |
| `--max-failures` | `3` | Stop after this many failed renders in a row |
| `--keep-going` | off | Use the whole budget; the latest accepted run wins |
| `--rewriter` | `noop` | `noop`, or `package.module:callable` |
| `--rewriter-config` | — | A JSON file; `--rewriter` then names a factory, called with the parsed config, that returns the rewriter |
| `--runs-root`, `--assets-root` | `runs/`, `assets/` | Where run directories and published assets go |
| `--no-publish` | off | Don't copy the winner into `assets/` |

**The rewriter** is the one place a language model (or anything else) plugs in. It's any callable
`rewrite(source, previous) -> str`:
- `previous` is `None` on the first iteration. After that it's the last iteration's
  `(index, run_dir, result)`, so a rewriter can read the traceback, the metrics and the renders
  themselves.
- Returning `None` keeps the source unchanged.
- The built-in `noop` rewriter never changes anything, which is useful for re-rendering. Nothing in
  `scripts/harness/` imports a model client or touches the network, and a test enforces that.

Called as a library, `run_loop` takes two more hooks, used by the experiments in `research/`:
- `observe(iteration)` is called after each iteration's result is read. It, or the rewriter, may
  raise `StopLoop(reason)` to end the loop at once; `reason` becomes the stop reason, and nothing is
  published.
- `select_winner(history)` picks the run to publish. The default is the latest accepted run.
- `max_consecutive_failures=None` turns off the stop on failed renders.

Before rendering generated code, `contract.check_static(source)` runs the same checks as the
runtime contract (the source guard, `PALETTE`, `CONFIG`, `build`'s signature) from the syntax tree
alone, **without importing or executing the file**, so it's safe on the host. Values it can't know
without running the file are skipped and named in its return value; the container still checks
them.

> **The loop overwrites `workspace/<asset>.py`.** An interrupted loop leaves the last attempt
> there. Every attempt's exact source is still in its run directory as `asset.py`.

---

## Opening a result in the Blender GUI

Open the `.blend`, then:

1. <kbd>Numpad 0</kbd> — look through the saved dimetric camera.
2. <kbd>F12</kbd> — render. This is the **only** way to see the Freestyle outlines; they are a
   render-time pass and never appear in the viewport.

For viewport shading, press <kbd>Z</kbd> → **Rendered** (or the rightmost sphere icon, top-right of
the viewport). Do not use **Material Preview**: it runs EEVEE, and the Toon BSDF is Cycles-only, so
materials fall back to grey.

---

## Code layout

```
workspace/            asset files: CONFIG, PALETTE, build(palette). The only files meant to be rewritten
scripts/
  assetkit/           the only API an asset file may import (angles in degrees)
    __init__.py       the shapes, copies and layout helpers; bpy is imported inside functions only
    _meshgen.py       pure-Python mesh generators behind them, tested on the host
  harness/            loads, validates and renders any asset file
    loop.py           the rewrite → render → inspect loop, stop conditions, publishing
    runner.py         host-side launcher: allocates a run dir, runs Blender, captures blender.log
    run_asset.py      Blender entrypoint: --asset <file> --out <run dir>; always writes result.json
    contract.py       source guard (check_source), load_asset, validate, CONFIG_SCHEMA
    pipeline.py       clear → materials → build() → focus → camera → lights → render → sheet → blend → GLB
    glb.py            the asset as asset.glb: its built objects, materials as flat colours
    glb_backfill.py   Blender entrypoint: asset.glb for older runs, from their saved blends
    metrics.py        alpha_coverage, edge_contact (clipped), scene_extent (object count, bbox, bounds)
    framing.py        the framing rule: suggested ortho_scale and focus_height for a W × D × H asset; no bpy
    runs.py           run-dir naming and result.json; no bpy, so shared by host and Blender
    settings.py       quality presets, polygon ceiling and timeouts, with the timings behind them
  common/             render internals behind the harness and assetkit
    camera.py         PROJECTIONS, CARDINAL_VIEWS, add_camera, aim_camera
    cli.py            script_argv (handles the "--" split)
    imaging.py        load_pixels, stitch_grid (numpy, via Blender image datablocks)
    materials.py      make_toon_material
    paths.py          REPO_ROOT, ASSETS_DIR, RUNS_DIR
    render.py         configure_render, enable_outlines, render_cardinal_views, save_blend
    scene.py          clear_scene, add_lights, set_ambient
  blender-docker      runs Blender in the pinned container (see Running in Docker)
  claude-sandbox/     runs model calls as sandboxed `claude -p` agents (see SANDBOX.md)
docker/blender/       Dockerfile for that container
tools/
  gen_asset_rules.py  writes the assetkit reference in docs/asset-rules.md from the docstrings (--check)
tests/                pytest suite, fixtures and per-environment visual baselines
runs/                 one directory per render (git-ignored)
```

`runner.py` and `run_asset.py` put `scripts/` on `sys.path`, so `harness`, `common` and `assetkit`
resolve both in the host Python and via `blender --python`. Asset files are loaded by path and their directory is never added to
`sys.path`.

### How the rendering works

- **Engine is Cycles on CPU.** EEVEE cannot render the Toon BSDF.
- **Cel shading** comes from a Toon BSDF per material with `Smooth = 0`, giving a hard terminator
  between lit and shadow bands.
- **Outlines** come from Freestyle (silhouette + border + crease). The crease angle is `135°`
  because Freestyle treats an edge as a crease when the angle between its faces is *below* the
  threshold — a 90° cube corner needs a threshold above 90 to be detected.
- **Lights are parented to a pivot** that rotates with the camera, so all four directions are lit
  identically. A white world at low strength fills the unlit faces.
- Thin geometry disappears under thick outlines. If something renders solid black, it is narrower
  than roughly twice `CONFIG["line_thickness"]` in screen pixels; make it wider or reduce the thickness.

---

## Tests

```sh
python -m pytest
```

The suite renders every `workspace/` asset through the harness at `--samples 8` into temporary
directories, so `assets/` and `runs/` are never touched. It asserts each asset exits cleanly, writes
four cardinal PNGs plus its contact sheet and `.blend`, and leaves no `.blend1` behind. It also
covers:
- the contract and the `assetkit` surface: every `_meshgen` shape closed and outward-facing, the
  reference in `docs/asset-rules.md` current (`python tools/gen_asset_rules.py --check
  docs/asset-rules.md`), and every `assetkit` function run inside Blender
  (`tests/blender_smoke_assetkit.py`)
- run directories: naming, immutability, `result.json` and metrics
- how broken assets are recorded, using the fixtures in `tests/fixtures/`
- the loop: stop conditions, timeouts, the final re-render and publishing
- the guardrails: one test per source-guard rule, `CONFIG` checks, and the polygon ceiling

If Blender is not at the default macOS path, point the suite at it:

```sh
BLENDER=/path/to/blender python -m pytest
```

### Visual regression

[tests/test_visual_regression.py](tests/test_visual_regression.py) compares fresh renders against a
recorded baseline in `tests/references/<set>/`, failing if the mean per-channel difference exceeds
`1.0/255`. Cycles is near-deterministic for a fixed seed: identical runs differ by at most a
few pixels at 1/255, so anything above the threshold is a genuine change.

The baseline is **not** in version control (`.gitignore` excludes `*.png`) and is only valid for the
same Blender build on the same machine. Record it once before making changes:

```sh
python tests/capture_references.py              # all assets
python tests/capture_references.py toon-house   # just one
```

Without it the regression tests skip rather than fail. Re-run the capture whenever a visual change
is intentional.

There is one baseline set, `docker-linux-amd64`, because every render runs in the Docker image.
Override it with `BLENDER_REFERENCE_SET=<name>`.

---

## Running in Docker

The pinned Blender 5.2.3 (5.2 LTS) runs headless in a container, with no network access and as your
own user. It's the only Blender the pipeline uses (`scripts/harness/settings.py` `BLENDER_VERSION`).
Blender publishes no Linux arm64 build for 5.2.x, so on Apple Silicon the image is
`linux/amd64` and needs Docker Desktop's Rosetta emulation. QEMU is far too slow, and Blender hangs
under it.

One-off setup:

1. Docker Desktop → **Settings → General**: select the **Apple Virtualization framework** and turn
   on **Use Rosetta for x86_64/amd64 emulation on Apple Silicon**.
2. Build the image (about a minute; it downloads and checksum-verifies Blender):

   ```sh
   docker build --platform linux/amd64 -t blender-llm-pipeline/blender:5.2.3 docker/blender
   docker run --rm --platform linux/amd64 blender-llm-pipeline/blender:5.2.3 --version
   ```

   The 3.6.5 image is kept for finishing or reproducing older runs:
   `BLENDER_DOCKER_IMAGE=blender-llm-pipeline/blender:3.6.5 scripts/blender-docker …`. An experiment
   refuses to mix Blender versions across its runs (`--allow-mixed-blender` overrides).

[scripts/blender-docker](scripts/blender-docker) is a drop-in replacement for the Blender binary.
It takes the same arguments and returns the same exit code and output. It mounts the repo and your
temp directory at their host paths, so absolute paths need no translating:

```sh
# Tests, against tests/references/docker-linux-amd64/
python -m pytest
python tests/capture_references.py   # record that baseline

# A render into runs/
python scripts/harness/runner.py --asset workspace/toon_house.py
```

Only the repo and `$TMPDIR` are visible inside the container, and its root filesystem is read-only.
Run directories must be under one of them (`runs/` is); anything else fails with "Read-only file system" rather than
silently disappearing with the container.
