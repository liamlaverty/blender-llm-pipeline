# Asset file rules

The whole contract for an asset file, written so it can be pasted into a prompt as it is. The
harness enforces every rule. A violation is reported in the run's `result.json` with its line
number, so the next attempt can fix it.

This file is the single copy: the README links here, and the research rewriter's system prompt
loads it verbatim.

## Rules for asset files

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
   | `ortho_scale` | `9.5` | 1–250 | Width of the frame in metres. See rule 8 for the value that fits your asset |
   | `focus_height` | `1.6` | 0–80 | Height the camera aims at; half the asset's height centres it |
   | `line_thickness` | `3.0` | 0.5–20 | Outline width in pixels. Parts narrower than about twice this render solid black (rule 8) |

7. **Size limit.** `build()` may create at most **250,000 polygons** in total. Linked duplicates
   count separately. Typical costs: a box is 6, a cylinder 34, a cone 33 (34 if truncated), a
   sphere 512. Outline rendering slows sharply with polygon count, so prefer boxes and few spheres.
8. **Framing.** A render is accepted when the asset covers between 5% and 90% of the image
   (`alpha_coverage`) **and** no part of it touches the edge of any view (`clipped` is false).
   Below 5% it is too small or out of frame; above 90% it overflows; clipped, it runs off the edge.
   - For an asset *W* wide (along X), *D* deep (along Y) and *H* tall, standing on `z = 0`:

     `ortho_scale` ≈ the larger of **0.8 × (W + D)** and **1.3 × H + 0.5 × (W + D)**,
     and `focus_height` ≈ **H / 2**.

     For example, a 10 m cube needs about 23 and 5; a 24 × 24 × 110 m tower about 167 and 55.
   - **The detail limit.** Every render is 960 pixels wide, so one pixel is `ortho_scale / 960`
     metres, and a part narrower than about `2 × line_thickness` pixels renders as solid outline:

     | `ortho_scale` | One pixel | Smallest part that keeps its colour (outline 3) |
     | --- | --- | --- |
     | 10 | 0.01 m | about 0.06 m |
     | 50 | 0.05 m | about 0.3 m |
     | 200 | 0.21 m | about 1.25 m |

     On a large asset, make small details chunkier, or leave them out.
9. **Rotation is in degrees** everywhere in `assetkit`.

## `assetkit`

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

## Example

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
