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
python scripts/harness/runner.py --asset workspace/toon_house.py --samples 16
# ok  4.59s  coverage=0.4027 objects=62 bbox=[6.7, 6.7, 3.9]  runs/toon-house/20261028T150149Z-000
```

It takes `--projection`, `--samples` and `--azimuth-offset` (below), plus `--runs-root` to put runs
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
| `--samples` | `128` | Cycles sample count. Use 8–16 for quick iteration |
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

An asset file is a plain module: a docstring, imports from `assetkit`, an optional `CONFIG`, a
`PALETTE`, and a `build(palette)` function. Nothing else: no `main()`, no argument parsing.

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

- **Import only from `assetkit`.** Not `bpy`, `os`, `sys` or `math` (use `assetkit.radians`), and
  nothing from `common` or `harness`. For now this is a convention; Phase 7 of the plan enforces it.
- **`PALETTE`** maps a name to an RGBA tuple with every component in `0.0`–`1.0`. The harness turns
  each entry into a toon material. Assets choose colours, not shaders.
- **`build(palette)`** receives a dict with the same keys as `PALETTE`, whose values are those
  materials. It runs in an empty scene, before the camera and lights exist. Build at the origin, with
  +Y north and +Z up. The return value is ignored.
- **`CONFIG`** is optional. Unknown keys and out-of-range values are errors, not silently ignored:

  | Key | Default | Range | Meaning |
  | --- | --- | --- | --- |
  | `ortho_scale` | `9.5` | 1–30 | Orthographic framing width |
  | `focus_height` | `1.6` | 0–20 | Height of the point the camera aims at |
  | `line_thickness` | `3.0` | 0.5–20 | Freestyle outline width in pixels |

`assetkit` is the whole modelling API. Rotations are in **degrees**. Helpers that create an object
take `name` first and return the object.

| Function | Creates |
| --- | --- |
| `add_box(name, location, dimensions, material, rotation_z=0)` | A box |
| `add_cylinder(name, location, radius, depth, material, rotation_z=0)` | A cylinder |
| `add_cone(name, location, radius1, radius2, depth, material, rotation_z=0)` | A cone or truncated cone |
| `add_sphere(name, location, radius, material)` | A UV sphere |
| `mesh_from_polygons(name, verts, faces, material)` | An object from vertex/face lists. Wind faces so normals point outwards; Freestyle creases depend on it |
| `make_mesh(name, verts, faces, material)` | Mesh data only, not placed in the scene. Place copies with `duplicate` |
| `duplicate(obj_or_mesh, location, rotation_z=0)` | A linked copy sharing the mesh |
| `set_face_materials(obj, {"north": material, …})` | Per-face materials by facing direction: `north`, `south`, `east`, `west`, `top`, `bottom` |
| `make_toon_material(name, colour)` | An extra material, when `PALETTE` isn't enough |
| `radians(degrees)` | Conversion, so asset files never import `math` |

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
  "render": { "projection": "dimetric", "samples": 8, "azimuth_offset": 45.0 },
  "config": { "ortho_scale": 9.5, "focus_height": 1.6, "line_thickness": 3.0 },
  "outputs": { "sheet": "all-directions.png", "views": ["looking-north/dimetric.png", "..."], "blend": "asset.blend" },
  "metrics": { "alpha_coverage": 0.4027, "object_count": 62, "bbox": [6.7, 6.7, 3.9] }
}
```

| `status` | Meaning |
| --- | --- |
| `ok` | Rendered |
| `contract_error` | The file failed to load or broke the contract. `config`, `outputs` and `metrics` are `null` |
| `build_error` | `build()` raised (or tried to exit) |
| `render_error` | Anything after `build()` failed, or Blender died without reporting |
| `timeout` | Reserved for the loop driver (Phase 6) |

`traceback` is the verbatim Python traceback whenever the status isn't `ok`. The metrics are cheap
checks for degenerate results:
- `alpha_coverage` is the fraction of non-transparent pixels in the contact sheet. Near 0 means
  nothing is in frame; near 1 means the asset overflows it.
- `object_count` is the number of objects `build()` created.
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
# [1/10] ok  4.74s  coverage=0.4027 objects=62 bbox=[6.7, 6.7, 3.9]  runs/toon-house/20261028T153150Z-000
# toon-house: 1 iteration(s), stopped on accepted (1 ok)
# accepted: iteration 1  runs/toon-house/20261028T153150Z-000
# published: assets/toon-house
```

Each iteration hands the current `workspace/<asset>.py`, and the previous iteration, to a
**rewriter**. The rewriter returns new source, which is written back over the workspace file and
rendered into a new run directory. The loop stops at the first of:
- the first **accepted** run: status `ok` and `0.05 < alpha_coverage < 0.9`;
- **`--max-failures`** runs in a row that didn't render;
- the end of the **iteration budget**.

The accepted run is then **published**: copied into `assets/<asset>/`, minus `blender.log`, with a
`published.json` naming the run it came from. Republishing removes only the files the previous
publish wrote, so anything else you keep in that folder is left alone. The exit code is 0 if a run
was accepted, otherwise 1.

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | `toon-house`, `toon_house` or a path to the asset file |
| `--iterations` | *(required)* | Iteration budget |
| `--samples` | `16` | Cycles samples per iteration |
| `--timeout` | `300` | Seconds per render before Blender is killed and the run recorded as `timeout` |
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
    contract.py       load_asset, validate, CONFIG_SCHEMA, ContractError
    pipeline.py       clear → materials → build() → focus → camera → lights → render → sheet → blend
    metrics.py        alpha_coverage, scene_extent (object count, bbox)
    runs.py           run-dir naming and result.json; no bpy, so shared by host and Blender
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
