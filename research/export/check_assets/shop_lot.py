"""A two-storey corner shop on a 16 m paved lot: the export camera check's 2 × 2 asset."""

from assetkit import add_box, add_gable_roof, array, bounds, place_on

CONFIG = {
    "ortho_scale": 30.0,
    "focus_height": 4.0,
}

PALETTE = {
    "Paving": (0.78, 0.77, 0.72, 1.0),
    "Walls": (0.80, 0.42, 0.30, 1.0),
    "Roof": (0.32, 0.34, 0.40, 1.0),
    "Glass": (0.55, 0.78, 0.90, 1.0),
    "Door": (0.20, 0.35, 0.25, 1.0),
    "Awning": (0.15, 0.55, 0.45, 1.0),
    "Chimney": (0.55, 0.30, 0.25, 1.0),
}


def build(palette):
    # The lot: a 16 m × 16 m ground tile, 0.2 m thick, its base at ground level.
    lot = add_box("Lot", (0, 0, 0.1), (16, 16, 0.2), palette["Paving"])

    # The shop: 10 m wide, 8 m deep, two storeys, its front facing south.
    shop = add_box("Shop", (0, 0, 0), (10, 8, 6.4), palette["Walls"])
    place_on(shop, lot)
    eaves = bounds(shop).top
    add_gable_roof("Roof", (0, 0, eaves), (10, 8), 2.6, palette["Roof"], overhang=0.3, ridge_axis="X")
    add_box("Chimney", (3.2, 1.5, eaves + 2.2), (0.9, 0.9, 2.2), palette["Chimney"])

    floor = bounds(lot).top
    front = -4.0
    add_box("ShopWindow", (-2.2, front, floor + 1.5), (4.2, 0.2, 2.2), palette["Glass"])
    add_box("Door", (2.6, front, floor + 1.2), (1.4, 0.2, 2.4), palette["Door"])
    add_box("Awning", (-0.6, front - 0.7, floor + 3.0), (8.0, 1.4, 0.3), palette["Awning"])
    window = add_box("Window", (-3.5, front, floor + 4.6), (1.4, 0.2, 1.6), palette["Glass"])
    array(window, 4, (2.3, 0, 0))
