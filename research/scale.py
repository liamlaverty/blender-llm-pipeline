"""The scale paragraph: how big the asset is, in words, for anyone judging its images.

Each asset frames itself, so a 4 m bus shelter and a 140 m stadium can fill the frame equally and
the images alone don't show scale. This paragraph states the measured overall size and the width
of each view. The judge, the selector and the human labelling page all show the same text, so
they all see the same facts.

It uses ``metrics.bbox`` and ``config.ortho_scale`` only. No per-object sizes: object names come
from the model's code, and a judge would end up grading the labels instead of the pixels.
"""


def metres(value):
    """A length for reading, e.g. ``110``, ``6.7``, ``0.35``: about two significant figures."""
    if value >= 10:
        return "{:g}".format(round(value))
    if value >= 1:
        return "{:g}".format(round(value, 1))
    return "{:g}".format(round(value, 2))


def describe_scale(result):
    """The paragraph for one run's ``result.json``, or None when the run didn't render."""
    if result.get("status") != "ok":
        return None
    ortho = (result.get("config") or {}).get("ortho_scale")
    bbox = (result.get("metrics") or {}).get("bbox")
    views = ("Each view is {} m across; the small copy shows the same view at a quarter of the "
             "size.".format(metres(ortho)))
    if not bbox:
        return "Nothing was built: the scene is empty. " + views
    width, depth, height = bbox
    return (
        "The asset's measured size is {} m (east–west) × {} m (north–south) × {} m (tall). {} "
        "Overall size is checked separately; use these numbers to judge the size of any part the "
        "brief gives a size for, by comparing it with the whole."
    ).format(metres(width), metres(depth), metres(height), views)
