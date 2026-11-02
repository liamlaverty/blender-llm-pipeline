# Export to the game

Renders assets at the MonoGame city builder's spec: 2:1 dimetric tiles of 8 m, three zooms, four
rotations, a fixed canvas per footprint size, and the footprint's ground centre on a known pixel.
The plan is `_notes/autoresearch-impl-plan.data-export.md`. Approval and the pack come later
(export-18).

```sh
# One asset, with n × n tiles given directly or taken from a brief's plot; --preview draws it on a tile grid
BLENDER=scripts/blender-docker python -m research.export.render workspace/toon_house.py --n 1 --preview
BLENDER=scripts/blender-docker python -m research.export.render <run dir> --brief research/briefs/small-town-briefs/post_office.md --preview
```

Each export is a new directory, `runs/export/<asset>/<UTC>-<nnn>/`, holding:

| File | What it is |
| --- | --- |
| `r<rotation>_z<tile px>.png` | A sprite: RGBA, straight alpha, sRGB. Rotation 0 is looking north, then east, south, west |
| `export.json` | Status, n, the spec and its hash, measured bounds, each zoom's frame (canvas, anchor, scale), the sprites, and any problems |
| `asset.py`, `blender.log` | The source rendered, and Blender's output |
| `asset.glb` | The asset as glTF, as every research run writes it (`scripts/harness/glb.py`) |
| `preview.png` | With `--preview`: every sprite on a drawn tile grid, the footprint shaded |

## Reviewing builders side by side

```sh
python -m research.export.candidates experiments/local-qwen-game-small-town experiments/local-gemma-game-small-town
python -m http.server 8000      # from the repo root
```

Then open <http://localhost:8000/research/export/review.html>. For each brief, it shows the two
builders in side-by-side columns:
- every run of each repetition as a thumbnail, marked accepted, outside the plot, framing or
  error, and selected;
- the run in view, in its four views, with the reason it was rejected, if it was;
- in the side panel, both judges' verdicts on the two runs in view, criterion by criterion. Click
  a cell for the evidence.

The data is `export/staging/candidates.json` (git-ignored). The images are loaded from `runs/`.

**Show: 3D model** (or `?view=model`) shows each focused run's `asset.glb` in three.js, cel-shaded
with outlines, on the tile grid with the footprint and an arrow marking south. R0–R3 turn it to the
game's four rotations, the same for both builders, and dragging and scrolling turn and zoom it.
It's for inspection, such as checking a front faces south; the sprites are what ship. three.js is
vendored in `vendor/three/` (see its README). The viewer is `viewer.js`, with its arithmetic in
`viewer-math.js`.

Runs rendered before GLBs existed have none. Export them from their blends, then rebuild the
review data:

```sh
BLENDER=scripts/blender-docker python -m research.export.backfill_glb runs/<experiment>   # ~10 runs a second; resumable
```

**One set at a time.** `--set <name>` on `candidates`, `stage` and `pack` keeps a set's data in
`export/staging/<name>/` instead, and the page opens it with `?set=<name>`, for example
<http://localhost:8000/research/export/review.html?set=scotcity-01>. Each set has its own decisions
in the browser and downloads `approvals-<name>.jsonl`. Without `--set`, everything stays in
`export/staging/` (the small-town sets).

```sh
BLENDER=scripts/blender-docker python -m research.export.stage experiments/local-gemma-game-edinburgh-old-town --set scotcity-01
BLENDER=scripts/blender-docker python -m research.export.pack --set scotcity-01 --approvals ~/Downloads/approvals-scotcity-01.jsonl --version 2026-11-03
```

## From review to a pack

```sh
# 1. Stage: export-render every accepted run at game scale (resumable), and rebuild the review data
BLENDER=scripts/blender-docker python -m research.export.stage experiments/<a> experiments/<b>
# 2. Review and approve on the page; then "Export approvals.jsonl"
python -m http.server 8000   # http://localhost:8000/research/export/review.html
# 3. Pack the approved runs
BLENDER=scripts/blender-docker python -m research.export.pack --approvals ~/Downloads/approvals.jsonl --version 2026-11-01
```

- **Stage** renders into `export/staging/renders/` and records each render in
  `export/staging/exports.json`, against the run, its `asset.py` hash and the spec's hash. The
  page's **Show: Game tiles** then shows each run on the game's tile grid at every zoom and
  rotation. `--selected-only` stages just the selector's choices.
- **Approve** is per brief: one accepted run ships, or the brief is rejected, with an optional
  note. Only accepted runs whose export passed can be approved. Decisions are kept in the browser
  until exported; **Import** loads an `approvals.jsonl` back in. Approvals come from a person
  only: nothing in the code writes one.
- **Pack** refuses the whole pack, and leaves nothing behind, if any approved run is missing,
  wasn't accepted, or its `asset.py` has changed since approval (SHA-256), or if a brief is
  decided twice. It reuses a staged render when the asset and spec match, and otherwise renders
  afresh. A pack is never overwritten.

### The pack

```
export/<version>/
  manifest.json
  <asset id>/r<rotation>_z<tile px>.png
  <asset id>/model.glb
```

`manifest.json`:

| Key | What it holds |
| --- | --- |
| `schema_version`, `pack_version`, `created` | 1; the `--version`; when it was built |
| `spec`, `spec_hash` | The game spec the sprites were made for. The game should refuse a pack for another spec |
| `rotations` | `[{index, view}]`: 0 looking north, 1 east, 2 south, 3 west |
| `frames` | Per footprint size n and tile width: `canvas` [w, h], `anchor` [x, y] (the footprint's ground centre), `ppm` |
| `assets` | Per asset: `id`, `title`, `footprint` (n), `height_m`, `sprites` (rotation → tile width → content name, the path without `.png`), `model` (`file`, its `sha256`, and its `axes`: glTF's +Y up and −Z north, in metres, with the origin at the footprint's ground centre), `provenance` (builder model, experiment, loop, run, `asset.py` SHA-256, Blender version, samples, view transform), `approval` (approver, time, note, each judge's passes) |

`model.glb` is the approved run's own `asset.glb`; a run without one gets it from its blend first.
MonoGame's content pipeline doesn't import glTF by default, so it's a plain file, not a content
name.

Content names use only lower-case letters, digits, `_` and `/`, so MonoGame's content pipeline
takes them as they are.

## The spec (`game-spec.json`)

| Key | Value | Why |
| --- | --- | --- |
| `tile_m` | 8 | Owner's choice: houses and shops are 1 × 1 to 2 × 2, civic buildings 3 × 3 to 4 × 4 |
| `elevation_deg` | 30 | 2:1 tiles need 30°. The research renders' atan(0.5) ≈ 26.57° gives 2.24:1 |
| `zooms` | 32, 64 and 128 px tiles, all with a 1 px outline | Owner: thicker outlines swamped small parts |
| `view_transform` | Filmic | Like the research renders. The lights were tuned under Filmic, and Standard washes pale colours out to white |
| `rotations` | north, east, south, west | Rotation 0 is looking north (owner). Each step turns the camera 90° clockwise, seen from above |
| `max_height_m` | 20 | Buildings are 2–4 storeys; it sets every canvas's headroom |
| `blender` | 5.2.3 | The Blender the sprites are rendered in (the Docker image). Changing it re-renders staged sprites, so a pack never mixes versions |
| `light_rig` | 2 | The version of `scripts/common/scene.py`'s lights, so a change re-renders staged sprites instead of mixing lighting in a pack. 2 (2 Nov 2026): the fill became a sun, removing a sheen across flat ground |

The arithmetic is in `scripts/harness/export_frame.py`. A tile of `tile_m` metres is exactly
`tile_px` × `tile_px / 2` pixels. An n × n footprint's diamond sits at the bottom of a canvas that
is the same for every asset with that n and zoom. The anchor, the diamond's centre, is a whole
pixel, and so is every diamond corner.

## Checks

An asset is **rejected**, with the reasons in `export.json` and nothing rendered, if any part is
outside its n × n footprint (centred on the origin), below the ground, or taller than
`max_height_m`. A sprite that touches its canvas edge is rejected too. The asset's own `CONFIG`
framing is ignored: the game's camera replaces it.

Tests:
- `tests/test_export_frame.py` (host): the arithmetic.
- `tests/test_export.py` (Docker): 8 m and 16 m slabs land exactly on their tiles, 2:1, at every
  zoom and rotation, and an overflowing slab and a 25 m column are rejected.

`check_assets/shop_lot.py` is a 2 × 2 paved lot with a two-storey shop, for checking the camera
by eye.
