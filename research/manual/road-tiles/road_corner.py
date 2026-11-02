"""Road corner tile: the carriageway turns from the east edge to the south edge.

Hand-written for the road-tiles set (research/manual/README.md). One 8 m tile centred on the
origin, +Y north. Every part is a prism from the ground up, so no two faces overlap: carriageway
0.2 m tall, pavement 0.35 m (the step is the kerb).

The outside of the turn (north and west) is pavement; a pavement square fills the inside corner.
"""

from assetkit import extrude_outline

PALETTE = {
    "Setts": (0.07, 0.075, 0.09, 1.0),
    "Pavement": (0.40, 0.36, 0.28, 1.0),
}

HALF = 4.0        # half the 8 m tile
LANE = 2.5        # half the carriageway's 5 m width
ROAD_TOP = 0.2    # the tile's thickness: the carriageway's surface
KERB_TOP = 0.35   # the pavement's surface


def prism(name, outline, top, material):
    """A flat shape in plan (x, y), from the ground up to ``top``."""
    return extrude_outline(name, outline, top, material, location=(0, 0, top / 2), axis="Z")


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def build(palette):
    carriageway = [(-LANE, -HALF), (LANE, -HALF), (LANE, -LANE), (HALF, -LANE), (HALF, LANE), (-LANE, LANE)]
    prism("Carriageway", carriageway, ROAD_TOP, palette["Setts"])
    prism("PavementNorth", rect(-HALF, LANE, HALF, HALF), KERB_TOP, palette["Pavement"])
    prism("PavementWest", rect(-HALF, -HALF, -LANE, LANE), KERB_TOP, palette["Pavement"])
    prism("PavementSouthEast", rect(LANE, -HALF, HALF, -LANE), KERB_TOP, palette["Pavement"])
