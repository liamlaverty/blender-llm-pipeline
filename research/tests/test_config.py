"""Experiment config: validation, brief resolution and freezing."""

import json
import os
import shutil
from pathlib import Path

import pytest

from research import briefs as briefs_module
from research import config as config_module
from research.config import ConfigError

BASE = {"id": "exp", "variants": ["A-prime", "B"], "repetitions": 2, "briefs": ["water_well"],
        "iterations": 8, "budget_usd": 40}


def _config(**changes):
    raw = dict(BASE)
    raw.update(changes)
    return raw


def test_defaults_are_filled_in():
    config = config_module.validate(_config())
    assert config["search_policy"] == "revert_on_regression"
    assert config["seed"] == "research/seeds/stub.py"
    assert config["samples"] is None and config["prices"] == {}


def test_unknown_key_suggests_the_right_one():
    with pytest.raises(ConfigError, match="unknown key 'iteratons'. Did you mean 'iterations'?"):
        config_module.validate(_config(iteratons=8))


def test_missing_keys_are_named():
    raw = _config()
    del raw["budget_usd"]
    with pytest.raises(ConfigError, match=r"missing required key\(s\): \['budget_usd'\]"):
        config_module.validate(raw)


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"id": "Pilot 13"}, "id:"),
        ({"variants": ["A"]}, "'A' is not a variant"),
        ({"variants": ["B", "B"]}, "without repeats"),
        ({"repetitions": 0}, "repetitions: must be a positive integer"),
        ({"iterations": True}, "iterations: must be a positive integer"),
        ({"budget_usd": -1}, "budget_usd"),
        ({"briefs": "some"}, "briefs:"),
        ({"briefs": []}, "briefs:"),
        ({"search_policy": "greedy"}, "search_policy"),
        ({"seed": "research/seeds/missing.py"}, "seed:"),
        ({"prices": {"m": {"input": 1}}}, "prices:"),
        ({"samples": 0}, "samples:"),
        ({"timeout": -5}, "timeout:"),
    ],
)
def test_bad_values_are_rejected(changes, message):
    with pytest.raises(ConfigError, match=message):
        config_module.validate(_config(**changes))


def test_resolve_named_briefs():
    briefs = config_module.resolve_briefs(config_module.validate(_config(briefs=["water_well", "market_crate"])))
    assert [brief.id for brief in briefs] == ["water_well", "market_crate"]
    with pytest.raises(ConfigError, match="no such brief"):
        config_module.resolve_briefs(config_module.validate(_config(briefs=["no_such_brief"])))


def test_brief_dir_runs_only_that_directorys_briefs():
    assert config_module.validate(_config())["brief_dir"] is None  # existing frozen configs still match
    config = config_module.validate(_config(briefs="all", brief_dir="research/briefs/edinburgh-briefs"))
    paths = {os.path.dirname(brief.path) for brief in config_module.resolve_briefs(config)}
    assert paths == {os.path.join(briefs_module.BRIEFS_DIR, "edinburgh-briefs")}
    top_level = config_module.resolve_briefs(config_module.validate(_config(briefs="all")), directory=None)
    assert all(os.path.dirname(brief.path) == briefs_module.BRIEFS_DIR for brief in top_level)
    with pytest.raises(ConfigError, match="no such brief"):
        config_module.resolve_briefs(config_module.validate(_config(brief_dir="research/briefs/edinburgh-briefs")))
    with pytest.raises(ConfigError, match="brief_dir"):
        config_module.validate(_config(brief_dir="research/briefs/no-such-set"))


def test_named_sets_need_a_split(tmp_path):
    for name in ("water_well", "market_crate"):
        shutil.copy(Path(briefs_module.BRIEFS_DIR) / (name + ".md"), tmp_path)
    config = config_module.validate(_config(briefs="training"))
    with pytest.raises(ConfigError, match="split_briefs"):
        config_module.resolve_briefs(config, directory=str(tmp_path))
    (tmp_path / "split.json").write_text(json.dumps({"training": ["water_well"], "held_out": ["market_crate"]}))
    assert [b.id for b in config_module.resolve_briefs(config, directory=str(tmp_path))] == ["water_well"]
    held_out = config_module.validate(_config(briefs="held_out"))
    assert [b.id for b in config_module.resolve_briefs(held_out, directory=str(tmp_path))] == ["market_crate"]
    every = config_module.validate(_config(briefs="all"))
    assert len(config_module.resolve_briefs(every, directory=str(tmp_path))) == 2


def test_frozen_difference_ignores_only_the_budget():
    saved = config_module.validate(_config())
    assert config_module.frozen_difference(saved, config_module.validate(_config(budget_usd=80))) == []
    assert config_module.frozen_difference(saved, config_module.validate(_config(iterations=4))) == ["iterations"]


def test_provider_and_max_tokens():
    config = config_module.validate(_config(provider={"base_url": "http://127.0.0.1:1234"}, max_tokens=6000))
    assert config["provider"] == {"base_url": "http://127.0.0.1:1234"} and config["max_tokens"] == 6000
    with pytest.raises(ConfigError, match="provider"):
        config_module.validate(_config(provider={"url": "x"}))
    with pytest.raises(ConfigError, match="timeout_s"):
        config_module.validate(_config(provider={"timeout_s": 0}))
    assert config_module.validate(_config(provider={"timeout_s": 3600}))["provider"] == {"timeout_s": 3600}
    with pytest.raises(ConfigError, match="max_tokens"):
        config_module.validate(_config(max_tokens=0))
