"""What the rewriter is told about a run: its result, plain-language framing hints and the attempt log.

Built from ``result.json`` and the brief alone. No judge is involved, so variant B's feedback is
purely the harness's own signals.
"""

from harness import framing
from harness.loop import default_accept

from research import checks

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
    ortho, focus = framing.suggested_frame(*_measured_extent(metrics["bounds"]))
    suggestion = "For the asset's measured size, about ortho_scale {:g} and focus_height {:g}.".format(ortho, focus)
    if metrics.get("clipped"):
        return "The asset runs off the edge of the frame in at least one view. " + suggestion
    if coverage <= 0.05:
        return "The asset covers only {:.1%} of the image: it is too small in the frame. {}".format(coverage, suggestion)
    if coverage >= 0.9:
        return "The asset covers {:.0%} of the image: it overflows the frame. {}".format(coverage, suggestion)
    return "Framing is fine (coverage {:.0%}, nothing clipped).".format(coverage)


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
    if brief.plot:
        check = checks.plot_check(brief, result)
        lines.append("- plot {:g} m × {:g} m: {} ({})".format(*brief.plot, check["verdict"], check["evidence"]))
    if metrics.get("bbox"):
        check = checks.size_check(brief, result)
        lines.append("- overall size against the brief: {} ({})".format(check["verdict"], check["evidence"]))
    hint = framing_hint(result)
    if hint:
        lines += ["", hint]
    return "\n".join(lines)


def summary_line(index, result, plan=None):
    """One attempt-log line, e.g. ``3: build_error — AttributeError: … | plan: add a roof``."""
    status = result.get("status")
    metrics = result.get("metrics") or {}
    if status == "ok":
        detail = "accepted" if default_accept(result) else "rendered, not accepted"
        detail += " (coverage {}{})".format(metrics.get("alpha_coverage"), ", clipped" if metrics.get("clipped") else "")
    else:
        last = (result.get("traceback") or "").strip().splitlines()
        detail = last[-1][:160] if last else "no traceback"
    line = "{}: {} — {}".format(index, status, detail)
    if plan:
        line += " | plan: {}".format(" ".join(plan.split())[:160])
    return line
