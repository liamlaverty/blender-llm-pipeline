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
  The scene scripts themselves use Blender's bundled Python and need nothing installed.

Check your version:

```sh
/Applications/Blender.app/Contents/MacOS/Blender --version
```

---

## Running a scene script

All three scripts take the same shape. The `--` separator is required: Blender consumes everything
before it, and the script parses everything after it.

```sh
/Applications/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup --gpu-backend opengl \
  --python scripts/toon_house.py -- --projection dimetric
```

Flag-by-flag:

| Flag | Why |
| --- | --- |
| `--background` | Run headless, no window |
| `--factory-startup` | Ignore local preferences so renders are reproducible |
| `--gpu-backend opengl` | **Required on macOS.** Blender 3.6.5 crashes at startup during Metal backend detection; forcing OpenGL avoids it |
| `--python <script>` | The scene script to execute |
| `-- <args>` | Arguments for the script itself |

### The scripts

| Script | Produces | Output directory |
| --- | --- | --- |
| [scripts/simple_cube.py](scripts/simple_cube.py) | Cube with a different colour per face | `assets/simple-cube/` |
| [scripts/toon_cube.py](scripts/toon_cube.py) | The same cube, cel-shaded with black outlines | `assets/toon-cube/` |
| [scripts/toon_house.py](scripts/toon_house.py) | Cartoon house: gable roof, door, windows, chimney, grass, gravel path, picket fence | `assets/toon-house/` |

### Script arguments

Shared by all three:

| Argument | Default | Meaning |
| --- | --- | --- |
| `--projection` | `dimetric` | `dimetric` (2:1, ~26.57° elevation), `isometric` (true 35.26°), or `perspective` |
| `--samples` | `128` | Cycles sample count. Use 8–16 for quick iteration |
| `--azimuth-offset` | `0` for `simple_cube`, `45` for the toon scripts | Degrees added to each cardinal angle. `0` looks straight down an axis and shows only two faces; `45` gives the three-quarter view |
| `--output-dir` | `assets/<scene-name>` | Where to write results |

Toon scripts add:

| Argument | Default | Meaning |
| --- | --- | --- |
| `--line-thickness` | `3.0` | Freestyle outline width in pixels |
| `--ortho-scale` (house only) | `9.5` | Orthographic framing width; increase to fit more in frame |

Examples:

```sh
# Fast preview
... --python scripts/toon_house.py -- --samples 16

# True isometric, thicker outlines, somewhere else
... --python scripts/toon_cube.py -- --projection isometric --line-thickness 5 --output-dir /tmp/try

# Flat-on cardinal views instead of three-quarter
... --python scripts/toon_house.py -- --azimuth-offset 0
```

---

## Output

```
assets/toon-house/
  looking-north/dimetric.png     camera south of the subject, pointing north
  looking-east/dimetric.png
  looking-south/dimetric.png
  looking-west/dimetric.png
  all-directions.png             2x2 contact sheet (toon_house only)
  toon-house.blend               the scene as last rendered
  toon-house-001.blend           previous run, incrementing
```

Notes on conventions:

- **+Y is north.** Directory names describe where the camera *points*, not where it sits.
- PNGs are RGBA with a **transparent background** (`film_transparent`), ready to drop into a game.
- Re-running renames the existing `.blend` to the next free `-001`, `-002`, … and writes a fresh one.
  Blender's own backup (which would append a digit to the extension, `.blend1`) is disabled.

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
scripts/
  simple_cube.py      scene scripts: geometry + a small main()
  toon_cube.py
  toon_house.py
  common/             shared pipeline, imported by all three
    camera.py         PROJECTIONS, CARDINAL_VIEWS, add_camera, aim_camera
    cli.py            base_parser, parse_args (handles the "--" split)
    geometry.py       FACE_COLOURS, face_key, add_box, make_cube
    imaging.py        load_pixels, stitch_grid (numpy, via Blender image datablocks)
    materials.py      make_material, make_toon_material
    paths.py          REPO_ROOT, ASSETS_DIR
    render.py         configure_render, enable_outlines, render_cardinal_views, save_blend
    scene.py          clear_scene, add_lights, set_ambient
```

Each scene script bootstraps the package with
`sys.path.append(os.path.dirname(os.path.abspath(__file__)))` so `from common import ...` resolves
when run via `blender --python`.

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
  than roughly twice `--line-thickness` in screen pixels; make it wider or reduce the thickness.

---

## Tests

```sh
python -m pytest
```

The suite renders every scene at `--samples 8` into temporary directories, so `assets/` is never
touched. It asserts each script exits cleanly, writes four cardinal PNGs plus its contact sheet and
`.blend`, and leaves no `.blend1` behind.

If Blender is not at the default macOS path, point the suite at it:

```sh
BLENDER=/path/to/blender python -m pytest
```

### Visual regression

[tests/test_visual_regression.py](tests/test_visual_regression.py) compares fresh renders against a
recorded baseline in `tests/references/`, failing if the mean per-channel difference exceeds
`1.0/255`. Cycles is deterministic for a fixed seed, so any real difference is a genuine change.

The baseline is **not** in version control (`.gitignore` excludes `*.png`) and is only valid for the
same Blender build on the same machine. Record it once before making changes:

```sh
python tests/capture_references.py              # all scenes
python tests/capture_references.py toon-house   # just one
```

Without it the regression tests skip rather than fail. Re-run the capture whenever a visual change
is intentional.

---