# Hand-written assets

Some assets are better written by hand than by a model: exact, repeating pieces such as road
tiles. They go through the research pipeline as if a model had written them, so they get the same
runs, plot check, review page, staging, approval and pack.

- A brief set: `research/briefs/<set>/`.
- One file per brief: `research/manual/<set>/<brief id>.py`. It follows the asset contract like any
  other (`docs/asset-rules.md`).
- An experiment config with `"variants": ["manual"]`, 1 repetition and 1 iteration, and
  `"models": {"rewriter": {"model": "manual"}}`. The review page shows the builder as "Manual".
- The rewriter `research.manual:make` hands each loop its brief's file. No model is called.

```sh
python -m research.briefs check research/briefs/road-tiles
BLENDER=scripts/blender-docker python -m research.experiment run research/configs/manual-road-tiles.json --rewriter research.manual:make
BLENDER=scripts/blender-docker python -m research.export.stage experiments/manual-road-tiles --set road-tiles
python -m http.server 8000   # http://localhost:8000/research/export/review.html?set=road-tiles
```

An experiment's config freezes once its loops start, and finished loops aren't run again. So
after editing a file, run it under a new experiment id (copy the config as
`manual-road-tiles-2.json`).

## Road tiles (`road-tiles/`)

These are the game's roads. Each piece is one 8 m tile, built once in one orientation; the game's
four camera rotations give the rest.

- The style is Edinburgh-period:
  - a grey stone-sett carriageway, 5 m wide;
  - a raised pale stone pavement, 1.5 m wide on each side;
  - no markings and no street furniture.
- Every part is a prism from the ground up: carriageway and grass 0.2 m tall, pavement 0.35 m.
  The step between them is the kerb.
- Neighbouring tiles meet edge to edge: each piece's cuts are where the next piece expects them.

| Brief | Built as |
| --- | --- |
| `road_straight` | East–west |
| `road_corner` | Joins east and south |
| `road_t_junction` | Joins west, east and south (no north arm) |
| `road_cross` | All four |
| `road_diagonal` | Corner to corner, south-west to north-east |
| `road_diagonal_wedge` | A diagonal's edge in a side cell: road across this cell's north-west corner, grass elsewhere |
| `road_diagonal_transition` | Enters at the west edge, bends 45°, leaves through the north-east corner |

**Diagonals.**
- A diagonal is as wide as a straight road, measured across it, so near each corner its edges
  cross into the two cells beside it.
- Each of those cells takes a wedge, and the rest of the wedge cell is grass. The diagonal's own
  leftover corners are grass too, so the grass meets up.
- A diagonal run is: a transition, then diagonals, then a transition back, with a wedge in every
  cell beside a diagonal or transition corner.
- On screen a diagonal is horizontal at rotations 0 and 2, and vertical at 1 and 3.

### Which sprite to draw

`(left, right, up, down)` in the game's `ROAD_SHAPES` are the west, east, north and south
neighbours.

- Sprite `r` of an asset is rendered from camera rotation `r`: 0 looks north, and each step turns
  the camera 90° clockwise, seen from above.
- A tile that is the asset turned k quarter turns clockwise, seen from camera rotation R, is
  sprite **(R − k) mod 4**.

| Type | Asset | k |
| --- | --- | --- |
| `ROAD_RL` | straight | 0 |
| `ROAD_UD` | straight | 1 |
| `ROAD_CORNER_TL` (E, S) | corner | 0 |
| `ROAD_CORNER_TR` (W, S) | corner | 1 |
| `ROAD_CORNER_BR` (W, N) | corner | 2 |
| `ROAD_CORNER_BL` (E, N) | corner | 3 |
| `ROAD_T_JUNCTION_UP` (W, E, S; no N) | T-junction | 0 |
| `ROAD_T_JUNCTION_RIGHT` (W, N, S; no E) | T-junction | 1 |
| `ROAD_T_JUNCTION_DOWN` (W, E, N; no S) | T-junction | 2 |
| `ROAD_T_JUNCTION_LEFT` (E, N, S; no W) | T-junction | 3 |
| `ROAD_CROSS` | cross | 0 |
| Diagonal SW–NE / NW–SE | diagonal | 0 / 1 |
| Wedge, road in its NW / NE / SE / SW corner | wedge | 0 / 1 / 2 / 3 |
| Transition W→NE / N→SE / E→SW / S→NW | transition | 0 / 1 / 2 / 3 |

**Mirrored transitions** (W→SE and its turns) aren't built. The game draws one by flipping a
transition sprite left to right.

- Each sprite's anchor is on its canvas's vertical centre line, so the flip keeps it in place.
- The flip mirrors the light's side, which doesn't show.

| Mirror type | R = 0 | R = 1 | R = 2 | R = 3 |
| --- | --- | --- | --- | --- |
| Transition W→SE | flip r3 | flip r2 | flip r1 | flip r0 |
| Transition N→SW | flip r0 | flip r3 | flip r2 | flip r1 |
| Transition E→NW | flip r1 | flip r0 | flip r3 | flip r2 |
| Transition S→NE | flip r2 | flip r1 | flip r0 | flip r3 |

Both tables were checked by composing a road network from the staged sprites at all four camera
rotations. The network had corners at every k, both T orientations, and a diagonal run each way,
with mirrored transitions on the second. Every join met.

**Still missing:**
- diagonal-to-diagonal turns, and junctions on diagonals;
- the game's placement rules for diagonals and wedges (`ROAD_SHAPES` has 4-neighbour types
  only).

**Seams:** every tile's top edges get the 1 px outline, so a faint line shows at each cell
boundary along a road, as it does between building tiles.
