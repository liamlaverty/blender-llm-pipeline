# The pack format

A pack is what this pipeline hands to the game: approved buildings as dimetric sprites, in four
rotations and three zooms, with a `manifest.json` that says how to draw them. It's built by
`research.export.pack` from a person's approvals (see [README.md](README.md), "From review to a
pack"). This document is the contract with the game; the game repo can rely on everything here.

## Layout

```
export/<pack version>/
  manifest.json
  <asset id>/r<rotation>_z<tile px>.png      12 sprites: rotations 0–3 × tile widths 32, 64, 128
  <asset id>/model.glb                       the asset as a 3D model
```

- **Sprites:** RGBA PNGs with straight (not premultiplied) alpha, in sRGB.
- **Content names:** the path without `.png`, for example `artisans_cottage_row/r0_z64`. They use
  only lower-case letters, digits, `_` and `/`, so MonoGame's content pipeline takes them as they
  are.
- **`model.glb`:** a plain file, not a content name, since the content pipeline doesn't import glTF
  by default.
- **Packs are never overwritten.** A new pack gets a new version, and the version is the folder
  name.

## `manifest.json`, top level

| Key | Example | Meaning |
| --- | --- | --- |
| `schema_version` | `1` | The manifest's format version. Refuse a version you don't know |
| `pack_version` | `"2026-11-02-scotcity-02"` | The pack's name and folder name |
| `created` | `"2026-11-02T14:21:46+00:00"` | When it was built (UTC) |
| `spec` | see "The spec" | The rendering conditions every sprite in the pack was made under |
| `spec_hash` | `"f4c404a7254bff45"` | A short hash of `spec`. Check it matches the spec the game expects, and refuse sprites made for another camera, scale or lighting |
| `rotations` | `[{"index": 0, "view": "looking-north"}, …]` | Rotation index to camera direction. 0 looks north, 1 east, 2 south, 3 west; each step turns the camera 90° clockwise, seen from above |
| `frames` | see "Frames" | The canvas size and anchor pixel for each footprint size and zoom |
| `assets` | a list | One entry per approved asset |

### The spec

| Key | Example | Meaning |
| --- | --- | --- |
| `tile_m` | `8` | One grid tile is 8 m square |
| `elevation_deg`, `azimuth_offset_deg` | `30`, `45` | The camera: 30° above the horizon (2:1 tiles), turned 45° from the compass direction, so tiles are diamonds |
| `rotations` | `["north", "east", "south", "west"]` | The four camera directions, in rotation order |
| `zooms` | `[{"tile_px": 32, "outline_px": 1.0}, …]` | Each zoom's tile width in pixels (a tile is `tile_px` × `tile_px / 2`) and outline width |
| `max_height_m` | `20` | No asset is taller; every canvas has headroom for it |
| `view_transform`, `samples`, `light_rig`, `blender` | `"Filmic"`, `32`, `2`, `"5.2.3"` | Rendering conditions. They decide how sprites look, so they're in the hash: two packs with the same hash look alike |

### Frames

`frames[n][tile_px]`, for example `frames["2"]["64"]`:

| Key | Example | Meaning |
| --- | --- | --- |
| `canvas` | `[136, 170]` | The sprite's size in pixels (width, height). It's the same for every asset with this footprint and zoom |
| `anchor` | `[68, 134]` | The pixel that marks **the centre of the footprint at ground level**. Every diamond corner, and this anchor, is a whole pixel |
| `ppm` | `5.657` | Pixels per metre: `tile_px / (tile_m × √2)`. Useful for placing effects or labels in metres |

`frames` lists only the footprint sizes the pack's assets use.

## Each asset

| Key | Example | Meaning |
| --- | --- | --- |
| `id` | `"artisans_cottage_row"` | The asset's name (from its brief) and its folder |
| `title` | `"Artisans' cottage row"` | A human-readable name |
| `footprint` | `2` | It covers **n × n tiles**, here 2 × 2 (16 m square). It picks which `frames[n]` entry applies |
| `height_m` | `7.7` | Measured height, at most `spec.max_height_m` |
| `sprites` | `sprites["0"]["64"]` = `"artisans_cottage_row/r0_z64"` | Rotation (as a string) → tile width (as a string) → content name |
| `model` | `{"file": "artisans_cottage_row/model.glb", "sha256": "…", "axes": "…"}` | The 3D model, its SHA-256, and its axes: glTF's +Y up and −Z north, in metres, with the origin at the footprint's ground centre, the same point as the sprite's anchor |
| `provenance` | `builder`, `model`, `experiment`, `loop`, `iteration`, `run_dir`, `asset_sha256`, `blender_version`, `samples`, `view_transform` | Where it came from. `asset_sha256` identifies the exact code that was approved |
| `approval` | `approver`, `time`, `note`, `judged` | The person's decision. `judged` gives each judge's score then, for example `{"Qwen": {"passed": 15, "total": 15, "prompt_version": "v5"}}` |

## Drawing an asset

At camera rotation `R` and zoom `Z` (a tile width in pixels):

1. Load `sprites[R][Z]`.
2. Look up `frames[footprint][Z]`.
3. Draw the sprite so its `anchor` pixel lands on the screen position of the centre of the
   asset's n × n tiles, at ground level.

Every sprite for the same footprint and zoom shares one canvas and anchor, so they line up the same
way and can be swapped freely.

A footprint's tiles are its n × n grid cells, centred on the asset. Rotation 0 shows the building's
south face, its front, where the brief puts the main entrance.

## Example

From `export/2026-11-02-scotcity-02/manifest.json`, with one asset shown and some lists shortened:

```json
{
  "schema_version": 1,
  "pack_version": "2026-11-02-scotcity-02",
  "created": "2026-11-02T14:21:46+00:00",
  "spec": {"tile_m": 8, "elevation_deg": 30, "azimuth_offset_deg": 45, "max_height_m": 20,
           "rotations": ["north", "east", "south", "west"],
           "zooms": [{"tile_px": 32, "outline_px": 1.0}, {"tile_px": 64, "outline_px": 1.0}, {"tile_px": 128, "outline_px": 1.0}],
           "view_transform": "Filmic", "samples": 32, "light_rig": 2, "blender": "5.2.3"},
  "spec_hash": "f4c404a7254bff45",
  "rotations": [{"index": 0, "view": "looking-north"}, {"index": 1, "view": "looking-east"},
                {"index": 2, "view": "looking-south"}, {"index": 3, "view": "looking-west"}],
  "frames": {"2": {"64": {"canvas": [136, 170], "anchor": [68, 134], "ppm": 5.65685424949238}, "…": "…"}, "…": "…"},
  "assets": [{
    "id": "artisans_cottage_row",
    "title": "Artisans' cottage row",
    "footprint": 2,
    "height_m": 7.7,
    "sprites": {"0": {"32": "artisans_cottage_row/r0_z32", "64": "artisans_cottage_row/r0_z64", "128": "artisans_cottage_row/r0_z128"}, "…": "…"},
    "model": {"file": "artisans_cottage_row/model.glb", "sha256": "5cbdf6b6…",
              "axes": "glTF: +Y up, -Z north, metres, origin at the footprint's ground centre"},
    "provenance": {"builder": "Gemma", "model": "google/gemma-4-26b-a4b-qat",
                   "experiment": "local-gemma-scotcity-02-georgian", "loop": "B/rep-2/artisans_cottage_row",
                   "iteration": 3, "run_dir": "runs/local-gemma-scotcity-02-georgian/B/rep-2/…",
                   "asset_sha256": "c920d918…", "blender_version": "5.2.3 LTS", "samples": 32,
                   "view_transform": "Filmic"},
    "approval": {"approver": "owner", "time": "2026-11-02T14:09:31.351Z", "note": "",
                 "judged": {"Qwen": {"passed": 15, "total": 15, "prompt_version": "v5"}}}
  }]
}
```

## Changing the format

- **A new optional key** keeps `schema_version` 1.
- **A change that breaks readers** (renamed or removed keys, or changed meanings) bumps
  `schema_version` and is noted here.
- A change to the rendering conditions, such as the light rig or the Blender version, changes
  `spec` and so `spec_hash`. The manifest's format is unchanged, but the game should treat the
  sprites as a new set.
