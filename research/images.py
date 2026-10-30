"""Images for the judge and selector: the four views on mid-grey, each labelled, plus a small copy.

Renders have transparent backgrounds. Every model sees them composited onto the same mid-grey as
the labelling page, so black outlines and pale walls both stand out. The views go as separate
image blocks, each preceded by a text label, then the quarter-size copy of the south view, as a
player would see it in a game.

Two layouts hold views: a run directory (``looking-<direction>/<projection>.png``) and the
calibration set (``set/<id>/looking-<direction>.png``). ``view_paths`` finds either.
"""

import base64
import glob
import hashlib
import io
import os

from PIL import Image

GREY = (128, 128, 128)
DIRECTIONS = ("north", "east", "south", "west")
SMALL_DIRECTION = "south"
SMALL_FACTOR = 0.25
MEDIA_TYPE = "image/png"


def view_paths(directory):
    """``{direction: path}`` for the four views in a run directory or a calibration set entry."""
    paths = {}
    for direction in DIRECTIONS:
        flat = os.path.join(directory, "looking-{}.png".format(direction))
        nested = sorted(glob.glob(os.path.join(directory, "looking-{}".format(direction), "*.png")))
        if os.path.exists(flat):
            paths[direction] = flat
        elif len(nested) == 1:
            paths[direction] = nested[0]
        else:
            raise FileNotFoundError("no single looking-{} view in {}".format(direction, directory))
    return paths


def on_grey(path, scale=1.0):
    """The image at ``path`` composited onto mid-grey and resized by ``scale``, as PNG bytes."""
    with Image.open(path) as image:
        image = image.convert("RGBA")
        background = Image.new("RGBA", image.size, GREY + (255,))
        background.alpha_composite(image)
        flat = background.convert("RGB")
    if scale != 1.0:
        size = (max(1, round(flat.width * scale)), max(1, round(flat.height * scale)))
        flat = flat.resize(size, Image.LANCZOS)
    buffer = io.BytesIO()
    flat.save(buffer, "PNG")
    return buffer.getvalue()


def image_block(png):
    return {"type": "image", "source": {"type": "base64", "media_type": MEDIA_TYPE,
                                        "data": base64.b64encode(png).decode("ascii")}}


def view_blocks(directory, scale=1.0, caption=""):
    """Content blocks: a label and an image per view, then the small copy. ``caption`` prefixes labels."""
    paths = view_paths(directory)
    blocks = []
    for direction in DIRECTIONS:
        blocks.append({"type": "text", "text": "{}Looking {}:".format(caption, direction)})
        blocks.append(image_block(on_grey(paths[direction], scale)))
    blocks.append({"type": "text", "text": "{}The looking-{} view at a quarter of the size, as it would "
                                           "appear in a game:".format(caption, SMALL_DIRECTION)})
    blocks.append(image_block(on_grey(paths[SMALL_DIRECTION], SMALL_FACTOR)))
    return blocks


def paired_view_blocks(directory_a, directory_b, scale=1.0):
    """Content blocks for a comparison: each view of A beside the same view of B, then both small copies."""
    paths = {"A": view_paths(directory_a), "B": view_paths(directory_b)}
    blocks = []
    for direction in DIRECTIONS:
        for name in ("A", "B"):
            blocks.append({"type": "text", "text": "Looking {}, asset {}:".format(direction, name)})
            blocks.append(image_block(on_grey(paths[name][direction], scale)))
    for name in ("A", "B"):
        blocks.append({"type": "text", "text": "Asset {} at a quarter of the size, looking {}, as it would appear "
                                               "in a game:".format(name, SMALL_DIRECTION)})
        blocks.append(image_block(on_grey(paths[name][SMALL_DIRECTION], SMALL_FACTOR)))
    return blocks


def redact(value):
    """A copy of a request with each image's data replaced by its SHA-256 and size, for transcripts."""
    if isinstance(value, list):
        return [redact(item) for item in value]
    if not isinstance(value, dict):
        return value
    source = value.get("source")
    if value.get("type") == "image" and isinstance(source, dict) and "data" in source:
        raw = base64.b64decode(source["data"])
        return {"type": "image", "source": {"type": source.get("type"), "media_type": source.get("media_type"),
                                            "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}
    return {key: redact(item) for key, item in value.items()}
