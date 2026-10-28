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

The `--` separator is required: Blender consumes everything before it, and the harness parses
everything after it.

```sh
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup --gpu-backend opengl \
  --python scripts/harness/run_asset.py -- --asset workspace/toon_house.py --out assets/toon-house
```

Flag-by-flag:

| Flag | Why |
| --- | --- |
| `--background` | Run headless, no window |
| `--factory-startup` | Ignore local preferences so renders are reproducible |
| `--gpu-backend opengl` | **Required on macOS.** Blender 3.6.5 crashes at startup during Metal backend detection; forcing OpenGL avoids it |
| `--python scripts/harness/run_asset.py` | The harness entrypoint, the same for every asset |
| `-- <args>` | Arguments for the harness |

### The assets

| Asset file | Produces |
| --- | --- |
| [workspace/toon_cube.py](workspace/toon_cube.py) | Cube with a different colour per face |
| [workspace/toon_house.py](workspace/toon_house.py) | Cartoon house: gable roof, door, windows, chimney, grass, gravel path, picket fence |

### Harness arguments

| Argument | Default | Meaning |
| --- | --- | --- |
| `--asset` | *(required)* | Path to the asset file |
| `--out` | *(required)* | Directory to write results into |
| `--projection` | `dimetric` | `dimetric` (2:1, ~26.57° elevation), `isometric` (true 35.26°), or `perspective` |
| `--samples` | `128` | Cycles sample count. Use 8–16 for quick iteration |
| `--azimuth-offset` | `45` | Degrees added to each cardinal angle. `0` looks straight down an axis and shows only two faces; `45` gives the three-quarter view |

Outline width and framing are not flags. They belong to the asset, in its `CONFIG`.

The exit code is 0 on success and 1 on any failure. A contract violation or an exception raised in
`build()` prints a traceback.

Examples:

```sh
# Fast preview
... -- --asset workspace/toon_house.py --out "$TMPDIR/try" --samples 16

# True isometric
... -- --asset workspace/toon_cube.py --out "$TMPDIR/try" --projection isometric

# Flat-on cardinal views instead of three-quarter
... -- --asset workspace/toon_house.py --out "$TMPDIR/try" --azimuth-offset 0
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

```
<out>/
  looking-north/dimetric.png     camera south of the subject, pointing north
  looking-east/dimetric.png
  looking-south/dimetric.png
  looking-west/dimetric.png
  all-directions.png             2x2 contact sheet
  toon_house.blend               the scene as last rendered, named after the asset file
  toon_house-001.blend           previous run in the same directory, incrementing
```

Notes on conventions:

- **+Y is north.** Directory names describe where the camera *points*, not where it sits.
- PNGs are RGBA with a **transparent background** (`film_transparent`), ready to drop into a game.
- Re-rendering into the same `--out` renames the existing `.blend` to the next free `-001`, `-002`,
  … and writes a fresh one. Blender's own backup (which would append a digit to the extension,
  `.blend1`) is disabled.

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
    run_asset.py      Blender entrypoint: --asset <file> --out <dir>
    contract.py       load_asset, validate, CONFIG_SCHEMA, ContractError
    pipeline.py       clear → materials → build() → focus → camera → lights → render → sheet → blend
  common/             render internals behind the harness and assetkit
    camera.py         PROJECTIONS, CARDINAL_VIEWS, add_camera, aim_camera
    cli.py            script_argv (handles the "--" split)
    geometry.py       add_box, make_mesh, mesh_from_polygons, duplicate, set_face_materials, primitives
    imaging.py        load_pixels, stitch_grid (numpy, via Blender image datablocks)
    materials.py      make_toon_material
    paths.py          REPO_ROOT, ASSETS_DIR
    render.py         configure_render, enable_outlines, render_cardinal_views, save_blend
    scene.py          clear_scene, add_lights, set_ambient
  blender-docker      runs Blender in the pinned container (see Running in Docker)
docker/blender/       Dockerfile for that container
tests/                pytest suite, fixtures and per-environment visual baselines
```

`run_asset.py` puts `scripts/` on `sys.path`, so `harness`, `common` and `assetkit` resolve when run
via `blender --python`. Asset files are loaded by path and their directory is never added to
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
directories, so `assets/` is never touched. It asserts each asset exits cleanly, writes four cardinal
PNGs plus its contact sheet and `.blend`, and leaves no `.blend1` behind. It also covers the
contract, the `assetkit` surface, and the runner's handling of broken assets
(`tests/fixtures/`).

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

# A one-off render
scripts/blender-docker --background --factory-startup --gpu-backend opengl \
  --python scripts/harness/run_asset.py -- --asset tests/fixtures/minimal_asset.py --out "$TMPDIR/run"
```

Only the repo and `$TMPDIR` are visible inside the container, and its root filesystem is read-only.
Pass an `--out` under one of them; anything else fails with "Read-only file system" rather than
silently disappearing with the container.
