"""What the rewriter is told about a run: its result, plain-language framing hints and the attempt log.

Built from ``result.json`` and the brief alone. No judge is involved, so variant B's feedback is
purely the harness's own signals.
"""

import dataclasses

from harness import framing
from harness.loop import default_accept

from research import briefs, checks

# Tracebacks are cut to their last lines: the model needs where it failed, not the harness's stack.
TRACEBACK_LINES = 25


def _measured_extent(bounds):
    """W, D, H of the smallest origin-centred box on the ground that holds ``bounds``."""
    (min_x, min_y, _), (max_x, max_y, max_z) = bounds
    return 2 * max(abs(min_x), abs(max_x)), 2 * max(abs(min_y), abs(max_y)), max(max_z, 0.0)


def framing_hint(result):
    """One or two sentences on framing, or None when the run didn't render."""
    metrics = result.get("metrics") or {}
    coverage = metrics.get("alpha_coverage")
    if result.get("status") != "ok" or coverage is None:
        return None
    if not metrics.get("bounds"):
        return "Nothing was built: the scene is empty."
    if (result.get("render") or {}).get("auto_frame"):
        return _auto_frame_hint(metrics, coverage)
    ortho, focus = framing.suggested_frame(*_measured_extent(metrics["bounds"]))
    suggestion = "For the asset's measured size, about ortho_scale {:g} and focus_height {:g}.".format(ortho, focus)
    if metrics.get("clipped"):
        return "The asset runs off the edge of the frame in at least one view. " + suggestion
    if coverage <= 0.05:
        return "The asset covers only {:.1%} of the image: it is too small in the frame. {}".format(coverage, suggestion)
    if coverage >= 0.9:
        return "The asset covers {:.0%} of the image: it overflows the frame. {}".format(coverage, suggestion)
    return "Framing is fine (coverage {:.0%}, nothing clipped).".format(coverage)


def _auto_frame_hint(metrics, coverage):
    """With the frame set from the measured size, a framing failure is about the asset's shape."""
    if metrics.get("clipped"):
        return ("The asset runs off the edge of the frame even though the frame was set from its measured size. "
                "Look for a part far below the ground or far from the rest.")
    if coverage <= 0.05:
        return ("The frame was set from the asset's measured size, but the asset covers only {:.1%} of it: it's "
                "mostly empty space. Make thin parts chunkier, bring spread-out parts closer together, or remove "
                "a stray part far from the rest, which widens the frame.".format(coverage))
    return "Framing is automatic and fine (coverage {:.0%}, nothing clipped).".format(coverage)


def _traceback_tail(traceback):
    lines = (traceback or "").strip().splitlines()
    tail = lines[-TRACEBACK_LINES:]
    return ("…\n" if len(lines) > len(tail) else "") + "\n".join(tail)


def describe_result(result, brief):
    """The previous run's status, error, metrics, plot check and framing hint, as markdown lines."""
    lines = ["status: {}".format(result.get("status"))]
    if result.get("traceback"):
        lines += ["", "```", _traceback_tail(result["traceback"]), "```"]
    metrics = result.get("metrics") or {}
    if metrics:
        lines += [
            "",
            "- coverage: {}".format(metrics.get("alpha_coverage")),
            "- clipped: {}".format(metrics.get("clipped")),
            "- objects: {}, polygons: {}".format(metrics.get("object_count"), metrics.get("polygon_count")),
            "- measured size (x, y, z), metres: {}".format(metrics.get("bbox")),
            "- bounds [min, max]: {}".format(metrics.get("bounds")),
        ]
    plot = briefs.footprint(brief)
    outside = []
    if plot:
        check = checks.plot_check(dataclasses.replace(brief, plot=plot), result)
        lines.append("- plot {:g} m × {:g} m: {} ({})".format(*plot, check["verdict"], check["evidence"]))
        outside = plot_overflow(plot, metrics.get("bounds"))
    if brief.max_height is not None and metrics.get("bounds"):
        check = checks.height_check(brief, result)
        lines.append("- height limit {:g} m: {} ({})".format(brief.max_height, check["verdict"], check["evidence"]))
    if metrics.get("bbox"):
        check = checks.size_check(brief, result)
        lines.append("- overall size against the brief: {} ({})".format(check["verdict"], check["evidence"]))
    if outside:
        lines += ["", "Part of the asset is outside its {:g} m × {:g} m plot ({}), so it would be rejected, however "
                      "good it looks. Move or shrink those parts until every part fits.".format(
                          *plot, ", ".join(outside))]
    over = checks.height_overflow(brief, metrics.get("bounds"))
    if over:
        lines += ["", "The asset's top is at {:g} m, {:.2g} m over its {:g} m height limit, so it would be rejected, "
                      "however good it looks. Lower or shorten the tallest parts (towers, spires, chimneys, roofs) "
                      "until nothing is higher than {:g} m.".format(
                          round(metrics["bounds"][1][2], 2), over, brief.max_height, brief.max_height)]
    hint = framing_hint(result)
    if hint:
        lines += ["", hint]
    return "\n".join(lines)


def plot_overflow(plot, bounds):
    """Where the measured bounds leave a plot centred on the origin, e.g. ``["0.4 m past the east edge"]``."""
    if not bounds:
        return []
    (min_x, min_y, min_z), (max_x, max_y, _) = bounds
    half_x, half_y = plot[0] / 2, plot[1] / 2
    edges = (("east", max_x - half_x), ("west", -half_x - min_x), ("north", max_y - half_y),
             ("south", -half_y - min_y), ("ground", -min_z))
    return ["{:.2g} m {}".format(by, "below the ground" if edge == "ground" else "past the {} edge".format(edge))
            for edge, by in edges if by > checks.TOLERANCE]


def summary_line(index, result, plan=None, brief=None):
    """One attempt-log line, e.g. ``3: build_error — AttributeError: … | plan: add a roof``."""
    status = result.get("status")
    metrics = result.get("metrics") or {}
    if status == "ok":
        reason = checks.rejection(result, brief) if brief is not None else (None if default_accept(result) else "framing")
        detail = {None: "accepted", "framing": "rendered, not accepted",
                  "outside_plot": "rendered, not accepted: outside the plot",
                  "too_tall": "rendered, not accepted: over the height limit"}[reason]
        detail += " (coverage {}{})".format(metrics.get("alpha_coverage"), ", clipped" if metrics.get("clipped") else "")
    else:
        last = (result.get("traceback") or "").strip().splitlines()
        detail = last[-1][:160] if last else "no traceback"
    line = "{}: {} — {}".format(index, status, detail)
    if plan:
        line += " | plan: {}".format(" ".join(plan.split())[:160])
    return line
