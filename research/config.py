"""Experiment configuration: ``experiments/<id>/config.json``, validated on load.

Unknown keys are rejected with a "did you mean", the same as an asset's CONFIG: a misspelt setting
that silently does nothing would invalidate a whole experiment. Once an experiment's first loop has
started, its config is frozen; only ``budget_usd`` may change on a resume.
"""

import difflib
import json
import numbers
import os
import re

from research import REPO_ROOT, SEED_PATH
from research import briefs as briefs_module

VARIANTS = ("A-prime", "B", "C", "D", "manual")  # manual: hand-written assets (research.manual)
SEARCH_POLICIES = ("revert_on_regression", "always_latest")
BRIEF_SETS = ("all", "training", "held_out")
PRICE_KEYS = ("input", "output", "cache_read", "cache_write")

# key -> (required, default). Types and values are checked in _check below.
SCHEMA = {
    "id": (True, None),
    "variants": (True, None),
    "repetitions": (True, None),
    "briefs": (True, None),
    "brief_dir": (False, None),        # None: research/briefs/; a subdirectory runs only its own briefs
    "iterations": (True, None),        # rewriter calls (each followed by a render) per loop
    "budget_usd": (True, None),
    "search_policy": (False, "revert_on_regression"),
    "seed": (False, os.path.relpath(SEED_PATH, REPO_ROOT)),
    "models": (False, {}),             # role -> {"model": …, "effort": …}
    "prompts": (False, {}),            # role -> prompt version, e.g. "v1"
    "prices": (False, {}),             # model -> dollars per million tokens, keyed as PRICE_KEYS
    "provider": (False, {}),           # {"base_url", "api_key", "timeout_s"} for a local server, or
                                       # {"transport": "claude-code", "timeout_s", "usage_limit_wait_s",
                                       #  "usage_ceiling"}
    "max_tokens": (False, None),       # None: the rewriter's default (64k); local models need less
    "samples": (False, None),          # None: the harness's fast preset
    "timeout": (False, None),          # None: the harness's iteration timeout
    "concurrency": (False, 1),         # loops run at once (research.experiment); speed only, never frozen
}
PROVIDER_KEYS = {"base_url", "api_key", "timeout_s", "transport", "usage_limit_wait_s", "usage_ceiling"}
TRANSPORTS = ("claude-code",)          # research.claude_code: sandboxed `claude -p`
# Keys that may change when an experiment resumes: they affect cost limits or speed, not results.
UNFROZEN = ("budget_usd", "concurrency")

_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


class ConfigError(Exception):
    pass


def load(path):
    with open(path, encoding="utf-8") as handle:
        return validate(json.load(handle))


def validate(raw):
    """Return the config with defaults filled in, or raise ConfigError naming the problem."""
    if not isinstance(raw, dict):
        raise ConfigError("config must be a JSON object")
    for key in raw:
        if key not in SCHEMA:
            close = difflib.get_close_matches(key, SCHEMA, n=1)
            raise ConfigError("unknown key {!r}.{} Allowed keys: {}.".format(
                key, " Did you mean {!r}?".format(close[0]) if close else "", sorted(SCHEMA)))
    missing = sorted(key for key, (required, _) in SCHEMA.items() if required and key not in raw)
    if missing:
        raise ConfigError("missing required key(s): {}".format(missing))
    config = {key: raw.get(key, default) for key, (_, default) in SCHEMA.items()}
    _check(config)
    return config


def _positive_int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _number(value):
    return isinstance(value, numbers.Real) and not isinstance(value, bool)


def _check(config):
    def fail(key, message):
        raise ConfigError("{}: {}".format(key, message))

    if not isinstance(config["id"], str) or not _ID_PATTERN.match(config["id"]):
        fail("id", "must be lower-case letters, digits, '.', '_' or '-', e.g. 'pilot-13'")
    variants = config["variants"]
    if not isinstance(variants, list) or not variants or len(set(variants)) != len(variants):
        fail("variants", "must be a non-empty list without repeats")
    for variant in variants:
        if variant not in VARIANTS:
            fail("variants", "{!r} is not a variant; use {}".format(variant, ", ".join(VARIANTS)))
    for key in ("repetitions", "iterations"):
        if not _positive_int(config[key]):
            fail(key, "must be a positive integer")
    if not _number(config["budget_usd"]) or config["budget_usd"] < 0:
        fail("budget_usd", "must be a number ≥ 0")
    briefs = config["briefs"]
    if isinstance(briefs, str):
        if briefs not in BRIEF_SETS:
            fail("briefs", "must be a list of brief ids or one of {}".format(", ".join(BRIEF_SETS)))
    elif not isinstance(briefs, list) or not briefs or not all(isinstance(b, str) for b in briefs):
        fail("briefs", "must be a non-empty list of brief ids or one of {}".format(", ".join(BRIEF_SETS)))
    if config["brief_dir"] is not None and not (isinstance(config["brief_dir"], str) and os.path.isdir(brief_dir(config))):
        fail("brief_dir", "{!r} is not a directory (give it relative to the repo, e.g. "
             "research/briefs/edinburgh-briefs)".format(config["brief_dir"]))
    if config["search_policy"] not in SEARCH_POLICIES:
        fail("search_policy", "must be one of {}".format(", ".join(SEARCH_POLICIES)))
    if not os.path.isfile(seed_path(config)):
        fail("seed", "{} not found".format(config["seed"]))
    for key in ("models", "prompts", "prices"):
        if not isinstance(config[key], dict):
            fail(key, "must be an object")
    for model, price in config["prices"].items():
        if not isinstance(price, dict) or sorted(price) != sorted(PRICE_KEYS) or not all(
                _number(rate) and rate >= 0 for rate in price.values()):
            fail("prices", "{!r} needs exactly {} as numbers ≥ 0".format(model, ", ".join(PRICE_KEYS)))
    provider = config["provider"]
    if not isinstance(provider, dict) or set(provider) - PROVIDER_KEYS:
        fail("provider", "must be an object with {}, all optional".format(", ".join(sorted(PROVIDER_KEYS))))
    for key in ("base_url", "api_key"):
        if key in provider and not (isinstance(provider[key], str) and provider[key]):
            fail("provider", "{} must be a non-empty string".format(key))
    for key in ("timeout_s", "usage_limit_wait_s"):
        if key in provider and not (_number(provider[key]) and provider[key] > 0):
            fail("provider", "{} must be a positive number of seconds".format(key))
    if "transport" in provider:
        if provider["transport"] not in TRANSPORTS:
            fail("provider", "transport must be one of {}".format(", ".join(TRANSPORTS)))
        if {"base_url", "api_key"} & set(provider):
            fail("provider", "transport {!r} takes no base_url or api_key".format(provider["transport"]))
    elif {"usage_limit_wait_s", "usage_ceiling"} & set(provider):
        fail("provider", "usage_limit_wait_s and usage_ceiling only apply with transport 'claude-code'")
    if "usage_ceiling" in provider and not (_number(provider["usage_ceiling"]) and 0 < provider["usage_ceiling"] <= 1):
        fail("provider", "usage_ceiling must be a fraction of the plan's usage window, above 0 and at most 1")
    if config["max_tokens"] is not None and not _positive_int(config["max_tokens"]):
        fail("max_tokens", "must be a positive integer or null")
    if config["samples"] is not None and not _positive_int(config["samples"]):
        fail("samples", "must be a positive integer or null")
    if config["timeout"] is not None and not (_number(config["timeout"]) and config["timeout"] > 0):
        fail("timeout", "must be a positive number or null")
    if not _positive_int(config["concurrency"]):
        fail("concurrency", "must be a positive integer (loops run at once)")


def seed_path(config):
    return os.path.join(REPO_ROOT, config["seed"])


def brief_dir(config):
    """Where the config's briefs live: research/briefs/ unless ``brief_dir`` names another directory.

    Only that directory's own briefs are used, so a subdirectory such as edinburgh-briefs/ runs
    without the top-level briefs, and the top level never picks up a subdirectory's.
    """
    return os.path.join(REPO_ROOT, config["brief_dir"]) if config.get("brief_dir") else briefs_module.BRIEFS_DIR


def resolve_briefs(config, directory=None):
    """The config's briefs as parsed ``Brief``s, in a fixed order. Named sets need split.json."""
    directory = directory or brief_dir(config)
    selection = config["briefs"]
    if isinstance(selection, list):
        found = {brief_id: os.path.join(directory, brief_id + ".md") for brief_id in selection}
        missing = sorted(brief_id for brief_id, path in found.items() if not os.path.isfile(path))
        if missing:
            raise ConfigError("briefs: no such brief(s): {}".format(missing))
        return [briefs_module.parse(found[brief_id]) for brief_id in selection]
    every = briefs_module.load_all(directory)
    if selection == "all":
        return every
    split_path = os.path.join(directory, os.path.basename(briefs_module.SPLIT_PATH))
    if not os.path.exists(split_path):
        raise ConfigError("briefs: {!r} needs {}; run python -m research.split_briefs".format(selection, split_path))
    split = briefs_module.load_split(split_path)
    chosen = briefs_module.training if selection == "training" else briefs_module.held_out
    return chosen(every, split)


def frozen_difference(saved, config):
    """Keys whose values differ between a saved config and a new one, except the ``UNFROZEN`` ones.

    A key the saved config predates counts as its default, so adding an optional key to the schema
    doesn't stop old experiments resuming.
    """
    return sorted(key for key in SCHEMA if key not in UNFROZEN
                  and saved.get(key, SCHEMA[key][1]) != config.get(key, SCHEMA[key][1]))
