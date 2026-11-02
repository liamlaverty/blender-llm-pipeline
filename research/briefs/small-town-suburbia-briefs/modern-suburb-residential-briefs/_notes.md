# Modern British suburb: set notes

Theme: a present-day British housing estate of the 2000s–2020s, as built by volume housebuilders and smaller design-led developers. Buff and red brick, cream render, dark grey roofs, timber and anthracite cladding, solar panels and heat pumps, cul-de-sacs, play areas and drainage ponds.

All briefs are 1 × 1 tile (8 m × 8 m plot). Each asset builds its own ground tile. The main front faces south. The tallest asset (four-storey apartment block) is about 13 m, well under the 20 m limit.

Suggested `_set.json`: {"tile_m": 8, "max_height_m": 20, "measured_size": ["height"], "tier_balance": false}

## Tier balance (weighted towards medium and hard, on request)

| Tier | Count | Briefs |
|---|---|---|
| easy | 7 | new_build_detached_house, red_brick_starter_home, detached_garage, rendered_bungalow, electricity_substation, bin_and_bike_store, white_cube_house |
| medium | 12 | three_storey_townhouse, solar_eco_house, larch_clad_house, chalet_bungalow, bay_fronted_family_house, corner_convenience_store, play_area, bus_stop_corner, ev_charging_bay, pocket_park, house_with_carport, coach_house |
| hard | 7 | four_storey_apartment_block, gabled_maisonette_block, cantilevered_contemporary_house, navy_barn_house, mixed_use_corner_block, townhouse_with_roof_terrace, l_shaped_detached_house |
| stress | 1 | sustainable_drainage_pond |

## Palette (cel-shaded, cartoon)

Saturated, cartoon versions of real British materials, so each building still reads as a suburban house:

- Walls: bright brick-red, warm golden-yellow brick, pale butter-yellow brick, soft lilac-grey brick, bright white render, pale mint-green render, bright orange timber, bright teal or deep indigo/navy cladding
- Roofs: deep slate-blue (most), bright terracotta-orange, deep cobalt-blue, lime green (sedum, play frame)
- Doors: glossy cherry-red, bright teal, sunshine-yellow, cornflower-blue (garages)
- Frames: white on warm walls; deep navy-blue on white or pale walls
- Glass and solar: bright sky-blue windows, bright cobalt-blue solar panels
- Ground: bright grass-green lawn, warm sandy-beige paving, mid blue-grey tarmac, sandy-yellow gravel

No black or near-black fills: in a cel-shaded render with black outlines, they merge with the outline and lose their shape. The barn house was renamed from "Black" to "Navy" for this reason.

## Known risks

- An 8 m tile with a 1 m margin leaves a 6 m × 6 m build area, so houses are narrower than real ones (typically 7–10 m wide). Windows are limited to two per storey to keep them at least 1 m wide.
- Balconies and roof terraces use solid panels, because thin railings render as black lines.
- The cantilevered house and the mixed-use block's curved corner are the most likely to fail the "structurally plausible" check.
