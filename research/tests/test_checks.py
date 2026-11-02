"""Programmatic checks: the plot check and the overall-size check."""

import dataclasses
import os

import pytest

from research import briefs, checks


def _brief(plot=(16.0, 16.0)):
    return briefs.Brief("b", "/x/b.md", "B", "easy", "", "", ("a", "b"), (), plot)


def _result(low, high):
    return {"metrics": {"bounds": [list(low), list(high)]}}


def test_inside_the_plot_passes():
    verdict = checks.plot_check(_brief(), _result((-8.0, -7.0, 0.0), (8.0, 7.5, 12.0)))
    assert verdict == {
        "criterion": "within plot",
        "verdict": "pass",
        "evidence": "x -8…8 (limit ±8); y -7…7.5 (limit ±8); lowest point z 0 (limit ≥ 0)",
    }


@pytest.mark.parametrize(
    "low, high, evidence",
    [
        ((-8.5, -7.0, 0.0), (7.0, 7.0, 3.0), "x -8.5…7 (limit ±8)"),
        ((-7.0, -7.0, 0.0), (8.5, 7.0, 3.0), "x -7…8.5 (limit ±8)"),
        ((-7.0, -8.5, 0.0), (7.0, 7.0, 3.0), "y -8.5…7 (limit ±8)"),
        ((-7.0, -7.0, 0.0), (7.0, 8.5, 3.0), "y -7…8.5 (limit ±8)"),
        ((-7.0, -7.0, -0.5), (7.0, 7.0, 3.0), "lowest point z -0.5 (limit ≥ 0)"),
    ],
    ids=["west", "east", "south", "north", "below-ground"],
)
def test_outside_the_plot_fails(low, high, evidence):
    verdict = checks.plot_check(_brief(), _result(low, high))
    assert verdict["verdict"] == "fail"
    assert evidence in verdict["evidence"]


def test_plot_is_x_then_y():
    long_east_west = _brief(plot=(32.0, 16.0))
    assert checks.plot_check(long_east_west, _result((-15, -7, 0), (15, 7, 5)))["verdict"] == "pass"
    assert checks.plot_check(long_east_west, _result((-7, -15, 0), (7, 15, 5)))["verdict"] == "fail"


def test_tolerance_absorbs_float_noise():
    assert checks.plot_check(_brief(), _result((-8.005, -8, 0), (8, 8.005, 1)))["verdict"] == "pass"


def test_unsure_without_a_plot_or_bounds():
    assert checks.plot_check(_brief(plot=None), _result((0, 0, 0), (1, 1, 1))) == {
        "criterion": "within plot", "verdict": "unsure", "evidence": "the brief sets no plot"}
    no_bounds = checks.plot_check(_brief(), {"metrics": None})
    assert no_bounds["verdict"] == "unsure" and "built nothing" in no_bounds["evidence"]


# ---------------------------------------------------------------------------
# Overall size, against the brief's Size: line
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("size, expected", [
    ("about 20 m wide, 16 m deep, 8 m tall, with a hose tower 16 m tall.", (20.0, 16.0)),
    ("about 12 m wide, 28 m long, 14 m tall to the ridge, 36 m to the top of the steeple.", (28.0, 36.0)),
    ("about 60 m tall to the hub, with blades about 35 m long.", (35.0, 60.0)),
    ("about 0.5 m across, 3.5 m tall.", (0.5, 3.5)),
    ("about 30 m tall, with guy wires anchored 12 m from the base.", (None, 30.0)),
    ("small", (None, None)),
])
def test_stated_size(size, expected):
    assert briefs.stated_size(size) == expected


def test_every_brief_states_a_height():
    for brief in briefs.load_all():
        assert briefs.stated_size(brief.size)[1] is not None, brief.id


def _sized(size):
    return dataclasses.replace(_brief(), size=size)


def _bbox(width, depth, height):
    return {"metrics": {"bbox": [width, depth, height]}}


def test_the_right_size_passes():
    verdict = checks.size_check(_sized("about 9 m wide, 8 m deep, 8 m tall."), _bbox(6.7, 6.7, 9.5))
    assert verdict["criterion"] == "overall size" and verdict["verdict"] == "pass"
    assert "height 9.5 m against about 8 m" in verdict["evidence"]


@pytest.mark.parametrize("bbox", [(67, 67, 39), (0.7, 0.7, 3.0), (9, 8, 3.9), (19, 8, 8)])
def test_more_than_twice_or_half_the_size_fails(bbox):
    assert checks.size_check(_sized("about 9 m wide, 8 m deep, 8 m tall."), _bbox(*bbox))["verdict"] == "fail"


def test_only_stated_dimensions_are_checked():
    mast = _sized("about 30 m tall, with guy wires anchored 12 m from the base.")
    verdict = checks.size_check(mast, _bbox(40, 40, 31))
    assert verdict["verdict"] == "pass" and "widest" not in verdict["evidence"]
    assert checks.size_check(_sized("small"), _bbox(1, 1, 1))["verdict"] == "unsure"
    assert checks.size_check(mast, {"metrics": None})["verdict"] == "unsure"


def test_size_check_can_measure_height_only():
    import dataclasses
    tiled = dataclasses.replace(_sized("a 24 m × 24 m ground tile; the station about 12 m wide, 8 m tall."),
                                measured_size=("height",))
    verdict = checks.size_check(tiled, _bbox(24, 24, 8.2))
    assert verdict["verdict"] == "pass" and "widest" not in verdict["evidence"]
    assert checks.size_check(tiled, _bbox(24, 24, 30))["verdict"] == "fail"



def _tall(top):
    return {"status": "ok", "metrics": {"alpha_coverage": 0.3, "clipped": False, "bbox": [8.0, 8.0, top],
                                        "bounds": [[-4.0, -4.0, 0.0], [4.0, 4.0, top]]}}


def test_a_run_over_its_sets_height_limit_is_rejected():
    from research import REPO_ROOT, feedback
    brief = briefs.parse(os.path.join(REPO_ROOT, "research", "briefs", "road-tiles", "road_straight.md"))
    assert brief.max_height == 20 and "Height limit: 20 m" in brief.markdown()
    assert checks.accepted(_tall(20.0), brief) and checks.height_check(brief, _tall(20.0))["verdict"] == "pass"
    assert checks.rejection(_tall(26.4), brief) == "too_tall" and not checks.accepted(_tall(26.4), brief)
    text = feedback.describe_result(_tall(26.4), brief)
    assert "6.4 m over its 20 m height limit, so it would be rejected" in text
    assert "- height limit 20 m: fail (top at z 26.4 (limit 20 m))" in text
    assert feedback.summary_line(1, _tall(26.4), brief=brief).startswith("1: ok — rendered, not accepted: over the height limit")
    unlimited = dataclasses.replace(brief, max_height=None)
    assert checks.accepted(_tall(26.4), unlimited), "no limit, no height check"
    assert "Height limit" not in unlimited.markdown()
