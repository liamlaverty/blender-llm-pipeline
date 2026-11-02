"""Diagonal road tile: the carriageway runs corner to corner, from the south-west to the north-east.

Hand-written for the road-tiles set (research/manual/README.md). One 8 m tile centred on the
origin, +Y north. Every part is a prism from the ground up, so no two faces overlap: carriageway
and grass 0.2 m tall, pavement 0.35 m (the step is the kerb).

The road is as wide as a straight one, measured across it, so its edges leave the tile beside each
corner: the wedge tile (road_diagonal_wedge) carries them in the side cells. The two corners beyond
the pavements are grass, to meet the wedges' grass.
"""

from assetkit import extrude_outline

PALETTE = {
    "Setts": (0.07, 0.075, 0.09, 1.0),
    "Pavement": (0.40, 0.36, 0.28, 1.0),
    "Grass": (0.10, 0.22, 0.06, 1.0),
}

HALF = 4.0        # half the 8 m tile
LANE = 2.5        # half the carriageway's 5 m width
ROAD_TOP = 0.2    # the tile's thickness: the carriageway's surface
KERB_TOP = 0.35   # the pavement's surface
# The diagonal's cross-section, measured across the road, in terms of x - y: the carriageway is
# |x - y| <= A (2.5 m either side of the centre line) and the pavement reaches |x - y| <= B (4 m).
A = LANE * 2 ** 0.5
B = HALF * 2 ** 0.5


def prism(name, outline, top, material):
    """A flat shape in plan (x, y), from the ground up to ``top``."""
    return extrude_outline(name, outline, top, material, location=(0, 0, top / 2), axis="Z")


def build(palette):
    carriageway = [(-HALF, -HALF), (A - HALF, -HALF), (HALF, HALF - A), (HALF, HALF), (HALF - A, HALF), (-HALF, A - HALF)]
    prism("Carriageway", carriageway, ROAD_TOP, palette["Setts"])
    # South-east of the road (x - y from A to B), then the grass beyond it; the north-west mirrors it.
    prism("PavementSouthEast", [(A - HALF, -HALF), (B - HALF, -HALF), (HALF, HALF - B), (HALF, HALF - A)], KERB_TOP,
          palette["Pavement"])
    prism("GrassSouthEast", [(B - HALF, -HALF), (HALF, -HALF), (HALF, HALF - B)], ROAD_TOP, palette["Grass"])
    prism("PavementNorthWest", [(-HALF, A - HALF), (HALF - A, HALF), (HALF - B, HALF), (-HALF, B - HALF)], KERB_TOP,
          palette["Pavement"])
    prism("GrassNorthWest", [(-HALF, B - HALF), (HALF - B, HALF), (-HALF, HALF)], ROAD_TOP, palette["Grass"])
