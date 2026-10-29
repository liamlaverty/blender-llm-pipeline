"""Programmatic checks: the plot check."""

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
