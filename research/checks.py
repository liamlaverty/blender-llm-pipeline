"""Programmatic checks: criteria decided by measuring the run, before any judge is asked.

Each check returns a verdict in the judge's format, ``{criterion, verdict, evidence}`` with
``verdict`` one of ``pass``, ``fail`` or ``unsure``, so the report can treat both alike. A measured
verdict always wins over a judged one: the judge's rubric drops any criterion a check decides.
"""

import dataclasses

from harness.loop import default_accept

from research.briefs import footprint, stated_size

# Floating-point slack, in metres, on every measured limit.
TOLERANCE = 0.01
# Briefs give sizes as "about …". Within this factor either way counts as the right size; the
# size-wrong calibration assets are off by 6 to 37 times.
SIZE_FACTOR = 2.0


def _verdict(criterion, verdict, evidence):
    return {"criterion": criterion, "verdict": verdict, "evidence": evidence}


def plot_check(brief, result):
    """Does the asset stay inside its plot (centred on the origin) and above the ground?"""
    criterion = "within plot"
    if brief.plot is None:
        return _verdict(criterion, "unsure", "the brief sets no plot")
    bounds = (result.get("metrics") or {}).get("bounds")
    if bounds is None:
        return _verdict(criterion, "unsure", "no measured bounds: the run built nothing")

    (min_x, min_y, min_z), (max_x, max_y, _) = bounds
    half_x, half_y = brief.plot[0] / 2, brief.plot[1] / 2
    checks = [
        ("x", min_x, max_x, half_x, min_x >= -half_x - TOLERANCE and max_x <= half_x + TOLERANCE),
        ("y", min_y, max_y, half_y, min_y >= -half_y - TOLERANCE and max_y <= half_y + TOLERANCE),
    ]
    evidence = ["{} {:g}…{:g} (limit ±{:g})".format(axis, low, high, half) for axis, low, high, half, _ in checks]
    above_ground = min_z >= -TOLERANCE
    evidence.append("lowest point z {:g} (limit ≥ 0)".format(min_z))
    inside = all(ok for *_, ok in checks) and above_ground
    return _verdict(criterion, "pass" if inside else "fail", "; ".join(evidence))


def height_check(brief, result):
    """Is every part at or below the brief's height limit (its set's ``max_height_m``)?"""
    criterion = "within height limit"
    if brief.max_height is None:
        return _verdict(criterion, "unsure", "the brief sets no height limit")
    bounds = (result.get("metrics") or {}).get("bounds")
    if bounds is None:
        return _verdict(criterion, "unsure", "no measured bounds: the run built nothing")
    top = bounds[1][2]
    ok = top <= brief.max_height + TOLERANCE
    return _verdict(criterion, "pass" if ok else "fail", "top at z {:g} (limit {:g} m)".format(round(top, 2), brief.max_height))


def height_overflow(brief, bounds):
    """How far the measured top is over the brief's height limit, in metres, or None if it isn't."""
    if brief.max_height is None or not bounds:
        return None
    over = bounds[1][2] - brief.max_height
    return over if over > TOLERANCE else None


def rejection(result, brief):
    """Why a rendered run isn't accepted: ``"framing"``, ``"outside_plot"``, ``"too_tall"``, or None if it is.

    An asset outside its plot is a rejected run, however good it looks (owner, 30 Oct 2026); so is
    one taller than its set allows (owner, 2 Nov 2026: the game can't take it). The plot is the
    brief's ``Plot:`` line or a measurable "any part outside …" item; a brief with neither is
    judged on framing alone, and one with no height limit isn't measured for height.
    """
    if not default_accept(result):
        return "framing"
    plot = footprint(brief)
    if plot is not None and plot_check(dataclasses.replace(brief, plot=plot), result)["verdict"] != "pass":
        return "outside_plot"
    if height_check(brief, result)["verdict"] == "fail":
        return "too_tall"
    return None


def accepted(result, brief):
    """Is this run accepted: rendered and framed (``default_accept``), inside its brief's plot, and
    no taller than its height limit? See ``rejection``."""
    return rejection(result, brief) is None


def _compare(name, measured, stated):
    """``(ok, evidence)`` for one dimension, or None when the brief doesn't state it."""
    if stated is None:
        return None
    ratio = measured / stated if stated else float("inf")
    ok = 1 / SIZE_FACTOR <= ratio <= SIZE_FACTOR
    return ok, "{} {:g} m against about {:g} m ({:.2g}×)".format(name, round(measured, 2), stated, ratio)


def size_check(brief, result):
    """Is the asset's overall size within SIZE_FACTOR of the brief's ``Size:`` line?

    Compares the widest horizontal measurement with the brief's widest length, and the height with
    its tallest. Overall size can't be judged from the images, since every asset frames itself, so
    it's measured instead; the rubric's "proportions" covers how the parts relate to each other.
    """
    criterion = "overall size"
    bbox = (result.get("metrics") or {}).get("bbox")
    if not bbox:
        return _verdict(criterion, "unsure", "no measured size: the run built nothing")
    widest, tallest = stated_size(brief.size)
    # A set may measure height only: when the asset includes its own ground tile, the tile is the
    # widest thing, and the plot check covers the width.
    if "width" not in brief.measured_size:
        widest = None
    if "height" not in brief.measured_size:
        tallest = None
    compared = [item for item in (_compare("widest", max(bbox[0], bbox[1]), widest),
                                  _compare("height", bbox[2], tallest)) if item]
    if not compared:
        return _verdict(criterion, "unsure", "the brief's Size: line gives no width or height")
    verdict = "pass" if all(ok for ok, _ in compared) else "fail"
    evidence = "; ".join(text for _, text in compared) + " (limit {:g}× either way)".format(SIZE_FACTOR)
    return _verdict(criterion, verdict, evidence)
