# blender llm pipeline

Headless Blender scripts that render dimetric ("game isometric") game assets as transparent PNGs
from the four cardinal directions, in a cel-shaded style with black outlines.

Everything runs from the terminal. Blender's GUI is never opened, and no interactive Python console
is used.

---

## Requirements

- **Blender 3.6.5.** On macOS the binary lives inside the app bundle and is not on `PATH`:
  `/Applications/Blender.app/Contents/MacOS/Blender`
- **Python 3.9+ on the host** with `pytest`, `numpy` and `Pillow` — only needed to run the tests.
  The harness and asset files use Blender's bundled Python and need nothing installed.

Check your version:

```sh
/Applications/Blender.app/Contents/MacOS/Blender --version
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
# ok  4.59s  coverage=0.4034 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/20261028T150149Z-000
```

It takes `--quality`, `--samples`, `--projection` and `--azimuth-offset` (below), plus `--runs-root` to put runs
somewhere other than `runs/`. Set `BLENDER` to choose the binary; `BLENDER=scripts/blender-docker`
renders in the container. The exit code is 0 when the run's status is `ok`, otherwise 1, and the
traceback is printed.

The launcher applies Blender's flags itself and runs the harness entrypoint inside Blender. You can
also call that entrypoint directly, which is what the launcher does underneath. The `--` separator
is required: Blender consumes everything before it, and the harness parses everything after it.

```sh
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup --gpu-backend opengl \
  --python scripts/harness/run_asset.py -- --asset workspace/toon_house.py --out "$TMPDIR/try"
```

Flag-by-flag:

| Flag | Why |
| --- | --- |
| `--background` | Run headless, no window |
| `--factory-startup` | Ignore local preferences so renders are reproducible |
| `--gpu-backend opengl` | **Required on macOS.** Blender 3.6.5 crashes at startup during Metal backend detection; forcing OpenGL avoids it |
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

The rules below are the whole contract, written so they can be pasted into a prompt as they are.
The harness enforces every one of them. A violation is reported in the run's `result.json` with its
line number, so the next attempt can fix it.

### Rules for asset files

1. **Shape.** An asset file is one Python module containing, in order:
   - a one-line docstring saying what the asset is;
   - `from assetkit import …`;
   - an optional `CONFIG` dict;
   - a `PALETTE` dict;
   - a `build(palette)` function, plus any helper functions and constants it uses.

   Nothing else: no `main()`, no argument parsing, no code that runs at import time beyond defining
   these.
2. **Imports.** The only import allowed is `from assetkit import name, …`. Every other `import` or
   `from … import` is rejected, including `bpy`, `math`, `os`, `sys`, `random` and `import
   assetkit`. Use `assetkit.radians` instead of `math`.
3. **Forbidden names.**
   - Never mention `open`, `exec`, `eval`, `compile`, `__import__`, `exit`, `quit`, `breakpoint` or
     `input`.
   - Never use a double-underscore name such as `__class__`, `__builtins__`, or `getattr(x,
     "__dict__")`. The only exceptions are `__name__` and `__doc__`.
4. **`PALETTE`** maps a name to an RGBA tuple of four numbers, each between `0.0` and `1.0`, e.g.
   `"Roof": (0.75, 0.18, 0.15, 1.0)`. `True`/`False` are not numbers. The harness turns each entry
   into a cel-shaded material; you choose colours, not shaders.
5. **`build(palette)`** takes exactly one argument: a dict with the same keys as `PALETTE`, whose
   values are the materials. Pass those to the `assetkit` functions.
   - It runs in an empty scene, before any camera or light exists.
   - Build around the origin, in metres, with **+Y north**, +X east and **+Z up**. The ground is
     `z = 0`.
   - Its return value is ignored.
6. **`CONFIG`** is optional. Unknown keys, non-numbers and out-of-range values are rejected, never
   ignored or clamped:

   | Key | Default | Range | Meaning |
   | --- | --- | --- | --- |
   | `ortho_scale` | `9.5` | 1–30 | Width of the frame in metres. A square footprint *W* wide, seen at 45°, needs about *1.5 × W* |
   | `focus_height` | `1.6` | 0–20 | Height the camera aims at; roughly half the asset's height centres it |
   | `line_thickness` | `3.0` | 0.5–20 | Outline width in pixels. Parts narrower than about twice this render solid black |

7. **Size limit.** `build()` may create at most **250,000 polygons** in total. Linked duplicates
   count separately. Typical costs: a box is 6, a cylinder 34, a cone 33 (34 if truncated), a
   sphere 512. Outline rendering slows sharply with polygon count, so prefer boxes and few spheres.
8. **Framing.** A render is accepted when the asset covers between 5% and 90% of the image
   (`alpha_coverage`). Below that it is too small or out of frame; above, it overflows. Adjust
   `ortho_scale` and `focus_height` to fix it.
9. **Rotation is in degrees** everywhere in `assetkit`.

### `assetkit`

`assetkit` is the whole modelling API. Helpers that create an object take `name` first and return
the object.

| Function | Creates |
| --- | --- |
| `add_box(name, location, dimensions, material, rotation_z=0)` | A box, `dimensions` = full size along X, Y, Z, centred on `location` |
| `add_cylinder(name, location, radius, depth, material, rotation_z=0)` | An upright cylinder centred on `location` |
| `add_cone(name, location, radius1, radius2, depth, material, rotation_z=0)` | An upright cone or truncated cone; `radius1` at the bottom |
| `add_sphere(name, location, radius, material)` | A UV sphere |
| `mesh_from_polygons(name, verts, faces, material)` | An object from vertex/face lists. Wind faces so normals point outwards; outlines depend on it |
| `make_mesh(name, verts, faces, material)` | Mesh data only, not placed in the scene. Place copies with `duplicate` |
| `duplicate(obj_or_mesh, location, rotation_z=0)` | A linked copy sharing the mesh |
| `set_face_materials(obj, {"north": material, …})` | Per-face materials by facing direction: `north`, `south`, `east`, `west`, `top`, `bottom` |
| `make_toon_material(name, colour)` | An extra material, when `PALETTE` isn't enough |
| `radians(degrees)` | Degrees to radians |

### Example

```python
"""Blue box with a gold cap."""

from assetkit import add_box

CONFIG = {"ortho_scale": 6.0, "focus_height": 0.75}

PALETTE = {
    "Body": (0.30, 0.47, 0.80, 1.0),
    "Top": (0.85, 0.72, 0.25, 1.0),
}


def build(palette):
    add_box("Body", (0.0, 0.0, 0.5), (1.0, 1.0, 1.0), palette["Body"])
    add_box("Top", (0.0, 0.0, 1.2), (0.6, 0.6, 0.4), palette["Top"])
```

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
  result.json                    what happened (below)
  blender.log                    Blender's full stdout and stderr
```

`result.json` is written even when the run fails. Every field is always present, and is `null` when
unknown. Paths are relative to the run directory.

```json
{
  "status": "ok",
  "asset": "toon-house",
  "iteration": null,
  "duration_s": 4.59,
  "traceback": null,
  "blender_version": "3.6.5",
  "render": { "quality": "fast", "projection": "dimetric", "samples": 16, "azimuth_offset": 45.0 },
  "config": { "ortho_scale": 9.5, "focus_height": 1.6, "line_thickness": 3.0 },
  "outputs": { "sheet": "all-directions.png", "views": ["looking-north/dimetric.png", "..."], "blend": "asset.blend" },
  "metrics": { "alpha_coverage": 0.4034, "object_count": 62, "polygon_count": 412, "bbox": [6.7, 6.7, 3.9] }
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
- `bbox` is their combined size in metres, or `null` if there are none.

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
# [1/10] ok  4.74s  coverage=0.4034 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-000
# [final] ok  20.6s  coverage=0.4045 objects=62 polygons=412 bbox=[6.7, 6.7, 3.9]  runs/toon-house/…-001
# toon-house: 1 iteration(s), stopped on accepted (1 ok)
# accepted: iteration 1  runs/toon-house/…-000
# final: ok  runs/toon-house/…-001
# published: assets/toon-house
```

Each iteration hands the current `workspace/<asset>.py`, and the previous iteration, to a
**rewriter**. The rewriter returns new source, which is written back over the workspace file and
rendered into a new run directory. The loop stops at the first of:
- the first **accepted** run: status `ok` and `0.05 < alpha_coverage < 0.9`;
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
  assetkit/           the only API an asset file may import
  harness/            loads, validates and renders any asset file
    loop.py           the rewrite → render → inspect loop, stop conditions, publishing
    runner.py         host-side launcher: allocates a run dir, runs Blender, captures blender.log
    run_asset.py      Blender entrypoint: --asset <file> --out <run dir>; always writes result.json
    contract.py       source guard (check_source), load_asset, validate, CONFIG_SCHEMA
    pipeline.py       clear → materials → build() → focus → camera → lights → render → sheet → blend
    metrics.py        alpha_coverage, scene_extent (object count, bbox)
    runs.py           run-dir naming and result.json; no bpy, so shared by host and Blender
    settings.py       quality presets, polygon ceiling and timeouts, with the timings behind them
  common/             render internals behind the harness and assetkit
    camera.py         PROJECTIONS, CARDINAL_VIEWS, add_camera, aim_camera
    cli.py            script_argv (handles the "--" split)
    geometry.py       add_box, make_mesh, mesh_from_polygons, duplicate, set_face_materials, primitives
    imaging.py        load_pixels, stitch_grid (numpy, via Blender image datablocks)
    materials.py      make_toon_material
    paths.py          REPO_ROOT, ASSETS_DIR, RUNS_DIR
    render.py         configure_render, enable_outlines, render_cardinal_views, save_blend
    scene.py          clear_scene, add_lights, set_ambient
  blender-docker      runs Blender in the pinned container (see Running in Docker)
docker/blender/       Dockerfile for that container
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
- the contract and the `assetkit` surface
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

Each environment keeps its own baseline, because the macOS and Linux builds differ by a few pixels.
`<set>` is `host` for a native Blender and `docker-linux-amd64` when `BLENDER` points at
`scripts/blender-docker` (see below). Override it with `BLENDER_REFERENCE_SET=<name>`.

---

## Running in Docker

The same pinned Blender 3.6.5 runs headless in a container, with no network access and as your
own user. Blender publishes no Linux arm64 build for 3.6.x, so on Apple Silicon the image is
`linux/amd64` and needs Docker Desktop's Rosetta emulation. QEMU is far too slow, and Blender hangs
under it.

One-off setup:

1. Docker Desktop → **Settings → General**: select the **Apple Virtualization framework** and turn
   on **Use Rosetta for x86_64/amd64 emulation on Apple Silicon**.
2. Build the image (about 2½ minutes; it downloads and checksum-verifies Blender):

   ```sh
   docker build --platform linux/amd64 -t blender-llm-pipeline/blender:3.6.5 docker/blender
   docker run --rm --platform linux/amd64 blender-llm-pipeline/blender:3.6.5 --version
   ```

[scripts/blender-docker](scripts/blender-docker) is a drop-in replacement for the Blender binary.
It takes the same arguments and returns the same exit code and output. It mounts the repo and your
temp directory at their host paths, so absolute paths need no translating:

```sh
# Tests, against tests/references/docker-linux-amd64/
BLENDER=scripts/blender-docker python -m pytest
BLENDER=scripts/blender-docker python tests/capture_references.py   # record that baseline

# A render into runs/
BLENDER=scripts/blender-docker python scripts/harness/runner.py --asset workspace/toon_house.py
```

Only the repo and `$TMPDIR` are visible inside the container, and its root filesystem is read-only.
Run directories must be under one of them (`runs/` is); anything else fails with "Read-only file system" rather than
silently disappearing with the container.
