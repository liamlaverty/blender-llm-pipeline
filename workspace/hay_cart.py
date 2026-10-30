"""A two-wheeled wooden hay cart with shafts at the front and a load of hay."""

from assetkit import (add_beam, add_box, add_cylinder, add_ring, add_rock, bounds, group, mirror,
                      place_on, radial_array)

CONFIG = {
    # The framing rule for a 3.2 × 1.9 × 1.3 m asset (rule 8).
    "ortho_scale": 4.6,
    "focus_height": 0.75,
}

PALETTE = {
    "Wood": (0.62, 0.40, 0.20, 1.0),
    "DarkWood": (0.36, 0.22, 0.12, 1.0),
    "Iron": (0.30, 0.30, 0.33, 1.0),
    "Hay": (0.92, 0.78, 0.36, 1.0),
}


def build(palette):
    # The bed: a plank floor with a low board along each side, the north one a mirror of the south.
    bed = add_box("Bed", (-0.4, 0, 0.75), (2.2, 1.3, 0.12), palette["Wood"], bevel=0.02)
    side = add_box("SideBoard", (-0.4, -0.6, 0), (2.2, 0.1, 0.3), palette["DarkWood"])
    place_on(side, bed)
    mirror(side, axis="Y")

    # The south wheel: an iron rim, a hub and six spokes, all facing north-south (axis="Y").
    centre = (-0.4, -0.85, 0.6)
    rim = add_ring("Rim", centre, 0.6, 0.48, 0.1, palette["Iron"], axis="Y")
    hub = add_cylinder("Hub", centre, 0.14, 0.2, palette["DarkWood"], axis="Y")
    spoke = add_beam("Spoke", centre, (-0.4, -0.85, 1.1), 0.1, palette["Wood"])
    spokes = radial_array(spoke, 6, centre=centre, axis="Y")
    # The north wheel is a mirror image of the south one.
    mirror(group(rim, hub, spokes), axis="Y")

    # Two shafts from the front of the bed, sloping down to where the horse would stand.
    shaft = add_beam("Shaft", (0.6, -0.45, 0.72), (1.7, -0.45, 0.45), 0.12, palette["DarkWood"])
    mirror(shaft, axis="Y")

    # The hay is sized from the bed, then rests on it, sunk in a little so it doesn't float.
    length, width, _ = bounds(bed).size
    hay = add_rock("Hay", (-0.4, 0, 0), (length - 0.3, width - 0.3, 0.6), palette["Hay"], seed=4, roughness=0.2)
    place_on(hay, bed, gap=-0.1)
