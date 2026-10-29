"""Programmatic checks: criteria decided by measuring the run, before any judge is asked.

Each check returns a verdict in the judge's format, ``{criterion, verdict, evidence}`` with
``verdict`` one of ``pass``, ``fail`` or ``unsure``, so the report can treat both alike. A measured
verdict always wins over a judged one: the judge's rubric drops any criterion a check decides.
"""

# Floating-point slack, in metres, on every measured limit.
TOLERANCE = 0.01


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
