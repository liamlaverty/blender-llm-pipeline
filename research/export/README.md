# Export to the game

Renders assets at the MonoGame city builder's spec: 2:1 dimetric tiles of 8 m, three zooms, four
rotations, a fixed canvas per footprint size, and the footprint's ground centre on a known pixel.
The plan is `_notes/autoresearch-impl-plan.data-export.md`. The approval page and the pack come
later (export-18).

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
| `preview.png` | With `--preview`: every sprite on a drawn tile grid, the footprint shaded |

## The spec (`game-spec.json`)

| Key | Value | Why |
| --- | --- | --- |
| `tile_m` | 8 | Owner's choice: houses and shops are 1 × 1 to 2 × 2, civic buildings 3 × 3 to 4 × 4 |
| `elevation_deg` | 30 | 2:1 tiles need 30°. The research renders' atan(0.5) ≈ 26.57° gives 2.24:1 |
| `zooms` | 32, 64 and 128 px tiles, all with a 1 px outline | Owner: thicker outlines swamped small parts |
| `view_transform` | Filmic | Like the research renders. The lights were tuned under Filmic, and Standard washes pale colours out to white |
| `rotations` | north, east, south, west | Rotation 0 is looking north (owner). Each step turns the camera 90° clockwise, seen from above |
| `max_height_m` | 20 | Buildings are 2–4 storeys; it sets every canvas's headroom |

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
