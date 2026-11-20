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
2. **Imports.** The only import allowed is `from assetkit import name, …`, naming only what
   `assetkit` has (the reference below). Every other `import` or `from … import` is rejected,
   including `bpy`, `math`, `os`, `sys`, `random`, `import assetkit` and `from assetkit import *`,
   and so is an `assetkit` name used without being imported. There is no `math`: angles are in
   degrees (rule 9), and `bounds`, `place_on`, `surface_height`, `point_on_circle`, `array` and
   `radial_array` do the arithmetic.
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

7. **Size limit.** `build()` may create at most **250,000 polygons** in total. Copies count
   separately. Typical costs at the default segments: a box or a beam is 6 (26 bevelled), a
   cylinder or frustum 10, a cone 9, a sphere 40, a ring 48, a roof 5, an arch 24, and a rock 20,
   80 or 320 by `detail`. Outline rendering slows sharply with polygon count.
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
9. **Rotation is in degrees** everywhere in `assetkit`: `rotation_z`, `rotation=(rx, ry, rz)`,
   `roll` and the `rotation` of `transform` and `copy_parts`. `rotation_z=90` is a quarter turn.

## Using assetkit

`assetkit` is the whole modelling API. Every shape function takes `name` first and returns the
object it made; the reference at the end lists them all.

1. **Location** is the centre of the shape, except:
   - `add_gable_roof`: the centre of the eaves, at the height of the wall tops;
   - `add_arch`: the centre of its base;
   - `add_beam`: there is none, it runs from `start` to `end`;
   - `extrude_outline` and `revolve`: the point where the outline's or profile's (0, 0) goes.
2. **Materials:** give each one as `palette["Name"]`, and add every name you use to `PALETTE`
   first. Never pass a colour tuple.
3. **Don't guess heights.** Read them with `bounds(part).top`, or `surface_height(roof, x, y)` on a
   slope, and stack parts with `place_on(part, base)`.
4. **Use a named shape before `mesh_from_polygons`:**
   - a roof: `add_gable_roof`, `add_hip_roof` (four slopes, or a pyramid), or
     `add_cross_gable_roof` for a wing that joins a main roof;
   - the end wall under a gable: `add_gable_end`, or `add_crow_gable` for crow-stepped edges;
   - an arched door or blind arch: `add_arched_panel` (filled); `add_arch` is a hollow band;
   - windows: `add_window` for one, `add_window_grid` for rows of them on a wall;
   - a bay window or a corner turret: `add_canted_bay`, `add_corbelled_turret`, and
     `add_curved_panel` for windows on a round wall;
   - anything that runs between two points (a post, a rafter, a brace, a rope, a spoke):
     `add_beam`;
   - a wheel, a log or a crank: `add_cylinder` with `axis="X"` or `axis="Y"`;
   - a flat shape such as a sign, a sail, a picket or a gable end: `extrude_outline`;
   - a hollow round wall or a rim: `add_ring`;
   - something round with a curved side, such as a barrel or a bell: `revolve`.
5. **Make repeated parts** with `array`, `radial_array`, `duplicate`, `copy_parts` or `mirror`.
   Don't write the same call many times.
6. **Thin parts:** the smallest part that keeps its colour depends on `ortho_scale` (rule 8's
   detail limit). Anything thinner renders as a solid black line.
7. **Segments:** keep the defaults (8 for most round shapes, 12 for rings and `revolve`). Use more
   only for large round parts, and never fewer than 8, so that the outline doesn't draw a line
   along every facet.
8. **Keep the asset inside the size in its brief.** Check it with `bounds` of all the parts.
9. **Keep what you'll reuse.** Every function returns what it made: keep the result in a variable
   when you'll copy, move or stack it. `group` joins parts into one list, so you can move or copy
   them together.

## Example: a hay cart

A two-wheeled cart, about 3.2 m long, 1.9 m wide and 1.3 m tall. One wheel is built and mirrored,
the spokes come from `radial_array`, and the hay is sized from the bed with `bounds`.

```python
"""A two-wheeled wooden hay cart with shafts at the front and a load of hay."""

from assetkit import (add_beam, add_box, add_cylinder, add_ring, add_rock, bounds, group, mirror,
                      place_on, radial_array)

CONFIG = {
    # The framing rule for a 3.2 × 1.9 × 1.3 m asset (rule 8).
    "ortho_scale": 4.6,
    "focus_height": 0.75,
}

PALETTE = {
    "Wood": (0.62, 0.40, 0.20, 1.0),
    "DarkWood": (0.36, 0.22, 0.12, 1.0),
    "Iron": (0.30, 0.30, 0.33, 1.0),
    "Hay": (0.92, 0.78, 0.36, 1.0),
}


def build(palette):
    # The bed: a plank floor with a low board along each side, the north one a mirror of the south.
    bed = add_box("Bed", (-0.4, 0, 0.75), (2.2, 1.3, 0.12), palette["Wood"], bevel=0.02)
    side = add_box("SideBoard", (-0.4, -0.6, 0), (2.2, 0.1, 0.3), palette["DarkWood"])
    place_on(side, bed)
    mirror(side, axis="Y")

    # The south wheel: an iron rim, a hub and six spokes, all facing north-south (axis="Y").
    centre = (-0.4, -0.85, 0.6)
    rim = add_ring("Rim", centre, 0.6, 0.48, 0.1, palette["Iron"], axis="Y")
    hub = add_cylinder("Hub", centre, 0.14, 0.2, palette["DarkWood"], axis="Y")
    spoke = add_beam("Spoke", centre, (-0.4, -0.85, 1.1), 0.1, palette["Wood"])
    spokes = radial_array(spoke, 6, centre=centre, axis="Y")
    # The north wheel is a mirror image of the south one.
    mirror(group(rim, hub, spokes), axis="Y")

    # Two shafts from the front of the bed, sloping down to where the horse would stand.
    shaft = add_beam("Shaft", (0.6, -0.45, 0.72), (1.7, -0.45, 0.45), 0.12, palette["DarkWood"])
    mirror(shaft, axis="Y")

    # The hay is sized from the bed, then rests on it, sunk in a little so it doesn't float.
    length, width, _ = bounds(bed).size
    hay = add_rock("Hay", (-0.4, 0, 0), (length - 0.3, width - 0.3, 0.6), palette["Hay"], seed=4, roughness=0.2)
    place_on(hay, bed, gap=-0.1)
```

<!-- assetkit-reference:begin (generated by tools/gen_asset_rules.py; do not edit) -->

### assetkit reference

| Name | Use it for |
| --- | --- |
| `add_box` | Box with its centre at location; dimensions are full sizes (x, y, z) in metres. |
| `add_beam` | Square or rectangular beam from point start to point end. Use it for posts, rafters, cranks and braces. |
| `add_cylinder` | Cylinder centred on location. depth is its length along axis ("X", "Y" or "Z"). |
| `add_cone` | Cone centred on location, pointing towards +axis. radius is at the base. |
| `add_frustum` | Tapered cylinder centred on location. radius_bottom is at -axis, radius_top at +axis. |
| `add_sphere` | Low-poly sphere centred on location. It has segments x rings faces (40 by default). |
| `add_ring` | Hollow cylinder (a tube) centred on location. Use it for well walls, wheel rims and barrel hoops. |
| `add_gable_roof` | Pitched roof. location is the centre of the eaves: (x, y, height of the wall tops). |
| `add_hip_roof` | Hipped roof, sloping on all four sides. A square footprint gives a pyramid. location is the centre of the eaves. |
| `add_cross_gable_roof` | Gable roof for a wing or gabled bay that runs into main_roof: it is lengthened until its ridge meets that roof. |
| `add_arch` | Round-topped arch. location is the centre of its base, on the ground or on the deck below it. |
| `add_arched_panel` | Solid round-topped slab: an arched door, a blind arch or a window head. location is the centre of its base. |
| `add_gable_end` | Triangular wall that fills the end of a gable roof. location is the centre of its base, at the eaves. |
| `add_crow_gable` | Crow-stepped (corbie-stepped) gable wall with stair-like edges above a pitched roof. location is the centre of its base, at the eaves. |
| `add_curved_panel` | Panel curved to sit on the outside of a round wall: a window, door or band on a turret or tower. |
| `extrude_outline` | Flat shape from a 2D outline, given depth along axis. The outline must not cross itself. |
| `revolve` | Round object from a side profile. profile is a list of (radius, z) points, turned about the vertical axis. |
| `add_rock` | Lumpy rock, bush or canopy that fits roughly inside size: one number or (x, y, z) in metres. |
| `mesh_from_polygons` | Any shape from a vertex list and a face list. Prefer a named shape above when one fits. |
| `add_window` | Window for a flat wall: a glass pane, and a frame round it if frame_material is given. Returns a list. |
| `add_window_grid` | rows x cols evenly spaced windows on one face of wall (an object or list). Returns every part. |
| `add_canted_bay` | Canted (three-sided) bay window: a splayed body, glazing on all three faces and a sloping cap. Returns a list. |
| `add_corbelled_turret` | Round turret on a corbel, with a conical roof: the Scots Baronial and chateau corner turret. Returns a list. |
| `duplicate` | Linked copy of one object at location, turned rotation_z degrees. Copies share their mesh. |
| `array` | Row of count copies, each offset (dx, dy, dz) from the one before. Returns all of them, originals first. |
| `radial_array` | count copies spaced evenly around a full turn about axis through centre. Returns all, originals first. |
| `mirror` | Mirrored copies of parts across the plane axis = centre. Returns the new objects. |
| `group` | Collect objects and lists into one flat list, so you can move or copy them together. |
| `transform` | Rotate parts about pivot (rotation in degrees), then move them by offset. pivot defaults to the centre of their base. |
| `copy_parts` | Linked copies of parts, rotated about pivot (degrees) and moved by offset. Returns the new objects. |
| `bounds` | Bounding box of an object or a list of objects, in world space. |
| `place_on` | Move parts up or down so their lowest point rests on top of target, or on the ground if target is None. |
| `surface_height` | Height of the top surface of parts straight above or below the point (x, y), or None if nothing is there. |
| `point_on_circle` | The point radius metres from centre at compass angle degrees: 0 east (+X), 90 north, 180 west, 270 south. |
| `clamp_to_plot` | Move parts sideways (x and y only) just far enough that they fit inside a plot centred on the origin. |
| `set_outline` | Change the thickness of the black outline drawn round parts: 0 hides it, 0.5 halves it, 2 doubles it. |
| `Bounds` | World-space bounding box. Use .top to stack parts and .size to check proportions. |

#### Shapes

```python
add_box(name, location, dimensions, material, rotation_z=0.0, *, rotation=None, bevel=0.0)
```
Box with its centre at location; dimensions are full sizes (x, y, z) in metres.

bevel chamfers every edge by that many metres (one segment). Keep it small, about 0.02 to 0.08:
each bevel adds edges that Freestyle may outline.
Example: add_box("Crate", (0, 0, 0.3), (0.6, 0.6, 0.6), palette["Wood"], bevel=0.04)

```python
add_beam(name, start, end, thickness, material, *, roll=0.0)
```
Square or rectangular beam from point start to point end. Use it for posts, rafters, cranks and braces.

thickness is one number (square section) or (width, height) in metres.
roll turns the beam about its own length, in degrees.
Example: add_beam("Brace", (-1, 0, 0), (0, 0, 1.5), 0.1, palette["Wood"])

```python
add_cylinder(name, location, radius, depth, material, *, segments=8, axis='Z', rotation=None, rotation_z=0.0)
```
Cylinder centred on location. depth is its length along axis ("X", "Y" or "Z").

Use axis="X" or "Y" for wheels, logs and cranks instead of working out a rotation.
Example: add_cylinder("Wheel", (0, -0.6, 0.4), 0.4, 0.1, palette["Wood"], axis="Y", segments=12)

```python
add_cone(name, location, radius, depth, material, *, segments=8, axis='Z', rotation=None, rotation_z=0.0)
```
Cone centred on location, pointing towards +axis. radius is at the base.

Example: add_cone("Spire", (0, 0, 6), 1.2, 2.5, palette["Roof"])

```python
add_frustum(name, location, radius_bottom, radius_top, depth, material, *, segments=8, axis='Z', rotation=None, rotation_z=0.0)
```
Tapered cylinder centred on location. radius_bottom is at -axis, radius_top at +axis.

Use it for buckets, tree trunks, tapered towers and lamp shades.
Example: add_frustum("Bucket", (0, 0, 0.15), 0.12, 0.16, 0.3, palette["Wood"])

```python
add_sphere(name, location, radius, material, *, segments=8, rings=5, rotation=None, rotation_z=0.0)
```
Low-poly sphere centred on location. It has segments x rings faces (40 by default).

Example: add_sphere("Canopy", (0, 0, 2.6), 1.1, palette["Leaves"])

```python
add_ring(name, location, radius_outer, radius_inner, depth, material, *, segments=12, axis='Z', rotation=None, rotation_z=0.0)
```
Hollow cylinder (a tube) centred on location. Use it for well walls, wheel rims and barrel hoops.

Example: add_ring("WellWall", (0, 0, 0.45), 1.0, 0.75, 0.9, palette["Stone"])

```python
add_gable_roof(name, location, footprint, height, material, *, overhang=0.2, ridge_axis='X')
```
Pitched roof. location is the centre of the eaves: (x, y, height of the wall tops).

footprint is the (x, y) size of the walls it covers. overhang extends it on every side.
height is from the eaves to the ridge. ridge_axis is "X" (east-west) or "Y" (north-south).
Example: add_gable_roof("Roof", (0, 0, 2), (3, 2.4), 1.3, palette["Roof"])

```python
add_hip_roof(name, location, footprint, height, material, *, overhang=0.2, ridge_axis='X')
```
Hipped roof, sloping on all four sides. A square footprint gives a pyramid. location is the centre of the eaves.

Same arguments as add_gable_roof: footprint is the (x, y) size of the walls, height is from the
eaves to the ridge. The ridge runs along ridge_axis and is (long side - short side) long, so all
four sides have the same pitch. Use it for bay-window caps, pavilions, kiosks and tower tops.
Example: add_hip_roof("BayCap", (0, -4.6, 3.2), (2.2, 1.0), 0.6, palette["Slate"])

```python
add_cross_gable_roof(name, main_roof, location, footprint, height, material, *, overhang=0.2, ridge_axis='Y')
```
Gable roof for a wing or gabled bay that runs into main_roof: it is lengthened until its ridge meets that roof.

Arguments as add_gable_roof, plus main_roof, the roof it joins. Give the wing's own footprint;
the end nearer main_roof's centre is carried on until the wing's ridge meets main_roof's slope,
so the two roofs join with no gap. Give the wing's ridge a lower height than the main ridge.
Example: add_cross_gable_roof("PorchRoof", roof, (0, -4.5, 3.0), (2.4, 2.0), 1.2, palette["Slate"])

```python
add_arch(name, location, width, height, depth, thickness, material, *, segments=8, axis='Y', rotation_z=0.0)
```
Round-topped arch. location is the centre of its base, on the ground or on the deck below it.

width and height are outer sizes. thickness is the width of the legs and of the curved band.
depth runs along axis: "Y" means the opening faces north and south; "X" means east and west.
Example: add_arch("Gate", (0, -2, 0), 2.4, 3.0, 0.8, 0.5, palette["Stone"])

```python
add_arched_panel(name, location, width, height, depth, material, *, segments=8, axis='Y', rotation_z=0.0)
```
Solid round-topped slab: an arched door, a blind arch or a window head. location is the centre of its base.

Unlike add_arch, which is a hollow band, this is filled. height includes the half circle, so
it must be at least width / 2. axis is the depth direction, as for add_arch.
Example: add_arched_panel("Door", (0, -3.05, 0), 1.2, 2.4, 0.12, palette["Door"])

```python
add_gable_end(name, location, width, height, material, *, depth=0.3, axis='X', wall_height=0.0)
```
Triangular wall that fills the end of a gable roof. location is the centre of its base, at the eaves.

width and height match the roof's span and height. axis is the roof's ridge_axis: the gable
stands across it, with its depth along it. Centre it on the end wall's face, as for
add_crow_gable, so its face doesn't lie on the roof's end face. wall_height > 0 carries the
wall down below location by that much, so one piece makes the whole end wall.
Example: add_gable_end("EastGable", (2.9, 0, 3.0), 4.0, 1.6, palette["Walls"], axis="X")

```python
add_crow_gable(name, location, width, height, material, *, steps=None, depth=0.5, rise=0.3, axis='X', wall_height=0.0)
```
Crow-stepped (corbie-stepped) gable wall with stair-like edges above a pitched roof. location is the centre of its base, at the eaves.

width and height match the roof it closes (the roof's span across its ridge, and its height);
give that roof overhang=0. Centre the gable on the end wall's face (x = +-length / 2 for a roof
along X), so the roof's end is buried inside it: a gable face lying exactly on the roof's end
face renders as a black patch. axis is the roof's ridge_axis. steps is the number of steps up
each side (about 0.6 m treads by default); each step stands rise metres above the roof line,
and a flat block one tread wide crowns the apex. wall_height > 0 carries the wall down below
location, so one piece makes the whole end wall.
Example: add_crow_gable("WestGable", (-5.0, 0, 6.0), 8.0, 4.0, palette["Stone"], steps=5)

```python
add_curved_panel(name, centre, radius, angle, width, height, material, *, thickness=0.1, segments=None)
```
Panel curved to sit on the outside of a round wall: a window, door or band on a turret or tower.

centre is the round wall's axis at the panel's mid height, (x, y, z). The panel's inner face
lies on radius (the wall's outer radius) and it stands thickness proud of it. angle is the
compass direction of its middle, in degrees counter-clockwise from east: 0 east, 90 north,
180 west, 270 south. width is measured along the curve.
Example: add_curved_panel("TurretWindow", (4, -3, 8), 1.5, 270, 0.6, 1.0, palette["Glass"])

```python
extrude_outline(name, outline, depth, material, *, location=(0, 0, 0), axis='Y', rotation=None, rotation_z=0.0, taper=1.0)
```
Flat shape from a 2D outline, given depth along axis. The outline must not cross itself.

The outline's (u, v) points are drawn in the plane across axis:
  axis="Y": (u, v) is (x, z), a front view. Use it for signs, gable ends and sails.
  axis="X": (u, v) is (y, z), a side view.
  axis="Z": (u, v) is (x, y), a plan view. Use it for floors and paths.
The outline's (0, 0) lands on location; the depth is centred on it.
taper shrinks the outline towards its (0, 0) at the +axis end (axis="Z": the top): 1 is a
straight prism, 0.5 half size, 0 a point. With axis="Z" and taper=0, a plan outline becomes a
pyramid roof of any shape; put (0, 0) where the apex should be.
Example: extrude_outline("Sign", [(-0.5, 0), (0.5, 0), (0.6, 0.4), (-0.6, 0.4)], 0.05, palette["Wood"], location=(0, 0, 1.2))

```python
revolve(name, profile, material, *, location=(0, 0, 0), segments=12, rotation=None, rotation_z=0.0)
```
Round object from a side profile. profile is a list of (radius, z) points, turned about the vertical axis.

z is measured from location. A radius of 0 closes the shape to a point.
Use it for barrels, bottles, bells, columns and vases.
Example: revolve("Barrel", [(0.3, 0), (0.38, 0.4), (0.3, 0.8)], palette["Wood"], location=(1, 0, 0))

```python
add_rock(name, location, size, material, *, seed=0, roughness=0.25, detail=1, rotation_z=0.0)
```
Lumpy rock, bush or canopy that fits roughly inside size: one number or (x, y, z) in metres.

The same seed always gives the same shape; change seed for variety.
roughness is 0 (smooth) to 0.6 (very lumpy). detail is 0 (20 faces), 1 (80) or 2 (320).
Use place_on(rock, gap=-0.1) to sink it a little into the ground.
Example: add_rock("Boulder", (1.5, 0, 0.4), (1.2, 1.0, 0.8), palette["Stone"], seed=3)

```python
mesh_from_polygons(name, verts, faces, material)
```
Any shape from a vertex list and a face list. Prefer a named shape above when one fits.

verts are (x, y, z) world positions. Each face lists vertex indices counter-clockwise
when seen from outside.


#### Building parts

```python
add_window(name, location, width, height, material, *, frame_material=None, frame=0.1, depth=0.12, facing='-Y')
```
Window for a flat wall: a glass pane, and a frame round it if frame_material is given. Returns a list.

location is the centre of the window on the wall's surface; give the wall face's own x or y.
width and height are the glass size; the frame adds frame metres on every side. facing is the
way the wall faces: "-Y" (south, the front), "+Y" (north), "+X" (east) or "-X" (west). The
pane stands 0.04 m proud of the wall and the frame depth metres, so neither is hidden in it.
Example: add_window("Win", (1.5, -3.0, 2.2), 0.8, 1.2, palette["Glass"], frame_material=palette["Trim"])

```python
add_window_grid(name, wall, rows, cols, width, height, material, *, facing='-Y', frame_material=None, frame=0.1, depth=0.12, z_range=None, across=None)
```
rows x cols evenly spaced windows on one face of wall (an object or list). Returns every part.

facing picks the face: "-Y" (south), "+Y" (north), "+X" (east) or "-X" (west). Windows are
spread evenly across the face, or across across=(low, high) (x for a north or south face, y for
east or west), and up its height, or up z_range=(low, high), e.g. to skip a shopfront.
width, height, frame and depth are as for add_window.
Example: add_window_grid("Upper", walls, 2, 4, 0.8, 1.3, palette["Glass"], z_range=(3.2, 8.5))

```python
add_canted_bay(name, location, width, depth, height, material, *, front_width=None, glass_material=None, roof_material=None, roof_height=0.6, sill=0.6, overhang=0.15, facing='-Y')
```
Canted (three-sided) bay window: a splayed body, glazing on all three faces and a sloping cap. Returns a list.

location is the centre of the bay's back edge, on the wall's surface, at the bay's base.
width is the back edge, along the wall; depth is how far it projects; front_width is the front
face (default width - 2 * depth, sides at 45 degrees). glass_material adds a pane on each face
from sill metres up to 0.3 m below the top. roof_material adds a hipped cap, roof_height tall,
sloping back to the wall. facing is the way the bay projects: "-Y" (south) by default.
Example: add_canted_bay("Bay", (-3, -4, 0), 3.0, 1.0, 3.2, palette["Stone"], glass_material=palette["Glass"], roof_material=palette["Slate"])

```python
add_corbelled_turret(name, location, radius, height, material, *, roof_material=None, roof_height=None, corbel_height=None, overhang=0.15, segments=8)
```
Round turret on a corbel, with a conical roof: the Scots Baronial and chateau corner turret. Returns a list.

location is the centre of the turret's lowest point: the tip of the corbel, where it springs
from the wall. The corbel widens from 0.45 x radius to radius over corbel_height (default
radius; 0 for a tower that stands on the ground). The drum is height tall above it, and the
cone roof (roof_material, default material) is roof_height tall (default 2.2 x radius) and
overhangs the drum by overhang. Put windows on the drum with add_curved_panel.
Example: add_corbelled_turret("Turret", (4.5, -4.5, 6.0), 1.2, 3.5, palette["Stone"], roof_material=palette["Slate"])


#### Copies and layout

```python
duplicate(obj, location, rotation_z=0.0, *, rotation=None)
```
Linked copy of one object at location, turned rotation_z degrees. Copies share their mesh.

Example: duplicate(post, (1.2, -2, 0.3), 90)

```python
array(parts, count, offset)
```
Row of count copies, each offset (dx, dy, dz) from the one before. Returns all of them, originals first.

Example: planks = array(plank, 6, (0.25, 0, 0))

```python
radial_array(parts, count, *, centre=(0, 0, 0), axis='Z')
```
count copies spaced evenly around a full turn about axis through centre. Returns all, originals first.

Example: sails = radial_array(sail, 4, centre=(0, -1.2, 5), axis="Y")

```python
mirror(parts, *, axis='X', centre=0.0)
```
Mirrored copies of parts across the plane axis = centre. Returns the new objects.

Example: right_wing = mirror(left_wing, axis="X", centre=0)

```python
group(*parts)
```
Collect objects and lists into one flat list, so you can move or copy them together.

Example: cart = group(body, wheels, shafts)

```python
transform(parts, *, offset=(0, 0, 0), rotation=(0, 0, 0), pivot=None)
```
Rotate parts about pivot (rotation in degrees), then move them by offset. pivot defaults to the centre of their base.

Example: transform(cart, offset=(2, 0, 0), rotation=(0, 0, 30))

```python
copy_parts(parts, *, offset=(0, 0, 0), rotation=(0, 0, 0), pivot=None)
```
Linked copies of parts, rotated about pivot (degrees) and moved by offset. Returns the new objects.

Example: second_cart = copy_parts(cart, offset=(0, 3, 0), rotation=(0, 0, 180))

```python
bounds(parts)
```
Bounding box of an object or a list of objects, in world space.

Example: roof_z = bounds(walls).top

```python
place_on(parts, target=None, *, gap=0.0)
```
Move parts up or down so their lowest point rests on top of target, or on the ground if target is None.

gap leaves space (positive) or sinks the parts in (negative). Only z changes.
Example: place_on(chimney, roof, gap=-0.3)

```python
surface_height(parts, x, y)
```
Height of the top surface of parts straight above or below the point (x, y), or None if nothing is there.

Use it to sit a chimney, dormer, finial or ridge beam on a sloping roof: it reads the slope, so
you don't work out the pitch. For a roof's ridge, bounds(roof).top is simpler.
Example: chimney_z = surface_height(roof, 2.0, 1.1)

```python
point_on_circle(centre, radius, angle)
```
The point radius metres from centre at compass angle degrees: 0 east (+X), 90 north, 180 west, 270 south.

There is no math module in an asset file; use this for anything placed round a circle, such as
turret windows, columns or battlements. z is centre's z. The part's rotation_z to face outwards
is angle + 90 for a part built facing -Y (south), such as add_window.
Example: x, y, z = point_on_circle((4, -3, 8), 1.6, 300)

```python
clamp_to_plot(parts, size_x, size_y)
```
Move parts sideways (x and y only) just far enough that they fit inside a plot centred on the origin.

size_x and size_y are the plot's full sizes. Parts already inside don't move. If the parts are
bigger than the plot, it raises an error naming the overflow, since moving can't fix that.
Example: clamp_to_plot(group(house, bay, porch), 24, 24)

```python
set_outline(parts, scale)
```
Change the thickness of the black outline drawn round parts: 0 hides it, 0.5 halves it, 2 doubles it.

Use a thinner outline for fine parts that would otherwise render as solid black lines, such as
glazing bars, railings or finials, and 0 for glass you want to read as a flat
colour. It applies to every view. scale is between 0 and 3.
Example: set_outline(window_bars, 0.4)

```python
Bounds(min, max)  # .size  .centre  .top  .bottom
```
World-space bounding box. Use .top to stack parts and .size to check proportions.

<!-- assetkit-reference:end -->
