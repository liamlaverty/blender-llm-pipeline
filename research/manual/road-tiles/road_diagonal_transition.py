"""Road bend tile: a straight road from the west edge turns 45 degrees and leaves through the north-east corner.

Hand-written for the road-tiles set (research/manual/README.md). One 8 m tile centred on the
origin, +Y north. Every part is a prism from the ground up, so no two faces overlap: carriageway
and grass 0.2 m tall, pavement 0.35 m (the step is the kerb).
West of the bend it's a straight road's cross-section; past it, the diagonal's (road_diagonal),
so it joins a straight road on one side and a diagonal, with its wedges, on the other. Its mirror
image is drawn by flipping the sprite, not built.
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
    carriageway = [(-HALF, -LANE), (A - LANE, -LANE), (HALF, HALF - A), (HALF, HALF), (HALF - A, HALF), (LANE - A, LANE),
                   (-HALF, LANE)]
    prism("Carriageway", carriageway, ROAD_TOP, palette["Setts"])
    # Outside the bend (south): along the straight, then along the diagonal to the east edge.
    prism("PavementSouth", [(-HALF, -HALF), (B - HALF, -HALF), (HALF, HALF - B), (HALF, HALF - A), (A - LANE, -LANE),
                            (-HALF, -LANE)], KERB_TOP, palette["Pavement"])
    prism("GrassSouthEast", [(B - HALF, -HALF), (HALF, -HALF), (HALF, HALF - B)], ROAD_TOP, palette["Grass"])
    # Inside the bend (north): everything between the carriageway and the north edge.
    prism("PavementNorth", [(-HALF, LANE), (LANE - A, LANE), (HALF - A, HALF), (-HALF, HALF)], KERB_TOP,
          palette["Pavement"])
