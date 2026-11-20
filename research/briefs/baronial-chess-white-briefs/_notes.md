# Baronial chess set (white pieces)

Theme: a chess set in which every piece is a miniature Scottish Baronial building of the High-Victorian era (about 1850–1890, the period of Balmoral). The style uses white harled walls, corbelled parapets, round turrets with conical caps, crow-stepped gables, sandstone dressings and blank heraldic panels. Each piece's outline still reads as its standard chess piece. The pieces are rendered in the same cel-shaded engine as the suburb sets, in the same bright cartoon style.

Only white pieces are briefed. The black set is made by shifting this palette automatically.

## Conventions

- Plot: 8 m × 8 m (one tile). The pieces are free-standing, with no ground tile, so the board supplies the squares. Each piece stands on its own round stepped plinth, which is at most 6 m across, so at least 1 m of plot shows on every side.
- Height: true chess proportions under the 20 m limit: king 17 m, queen 15 m, bishop 13 m, knight 11 m, rook 10 m, pawn 8.5 m.
- Front: the main door faces south. The knight's head juts out to the west, so the south view shows its profile.
- Tiers: low = easy, medium = medium, high = hard. Each step adds ornament (corbel rings, windows, bartizans, crow-steps, a tartan band on the plinth) but keeps the same basic shape. All three versions of a piece therefore share one outline and one plinth, and can be swapped for each other.

Suggested `_set.json`: {"tile_m": 8, "max_height_m": 20, "tier_balance": false}. Leave `measured_size` at its default, ["width", "height"], because the pieces have no ground tile.

## Palette (white set)

| Part | Colour |
|---|---|
| Walls | bright white harl |
| Stone dressings (corbels, collars, copes, crow-steps, surrounds) | warm golden-yellow sandstone |
| Roofs, caps and domes | bright cobalt blue |
| Accent bands, bishop's cleft, heraldic panels, knight's bridle | bright scarlet red |
| Finials, queen's points, king's cross | shining gold |
| Doors | emerald green |
| Windows | bright sky blue |
| High-tier plinth band | alternating scarlet and emerald squares (a stand-in for tartan) |

## How each piece reads

| Piece | Baronial form | What identifies the piece |
|---|---|---|
| Pawn | round doocot tower | base, collar and a round dome head |
| Rook | round tower | a flat, battlemented top (no spire) |
| Bishop | slender stair turret | a mitre-shaped cap with a slanting scarlet cleft and a ball finial |
| Knight | square tower with a jettied upper storey | a head and muzzle jutting west, a roof sloping down to the nose, ear turrets and a crow-stepped mane |
| Queen | waisted tower | a flared crown with a ring of points or turrets, and a dome or crown spire with a ball (no cross) |
| King | square tower house | corner turrets and a tall central roof or lantern carrying a gold cross |

## Known risks

- The knight is the hardest piece to recognise as architecture. If it fails "recognisable", increase the jut of the head and the slope of the roof before adding more detail.
- The bishop's cleft is a coloured band, not a cut, because the engine cannot cut into shapes. It may read only as decoration.
- The king's cross and the queen's crown ribs are slim parts. They are kept at least 0.4 m thick.
