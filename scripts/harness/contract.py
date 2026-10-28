"""Asset module contract: loading, validation, and CONFIG defaults."""

import importlib.util
import inspect
import sys

# Fixed name keeps repeated in-process loads from colliding in sys.modules.
_ASSET_MODULE_NAME = "_harness_asset"

# CONFIG_SCHEMA: key -> (default, min, max)
# Unknown keys are an error — a silently-ignored typo is the worst failure mode.
CONFIG_SCHEMA = {
    "ortho_scale":    (9.5,  1.0,  30.0),
    "focus_height":   (1.6,  0.0,  20.0),
    "line_thickness": (3.0,  0.5,  20.0),
}

CONFIG_DEFAULTS = {key: default for key, (default, _lo, _hi) in CONFIG_SCHEMA.items()}


class ContractError(Exception):
    """Raised when an asset module violates the expected contract."""


def load_asset(path):
    """Load an asset module by file path without adding its directory to sys.path.

    Raises ContractError if the file cannot be found or raises on import.
    """
    sys.modules.pop(_ASSET_MODULE_NAME, None)
    spec = importlib.util.spec_from_file_location(_ASSET_MODULE_NAME, path)
    if spec is None:
        raise ContractError("Cannot create module spec from path: {!r}".format(path))
    module = importlib.util.module_from_spec(spec)
    # No __pycache__ beside the asset: a run directory should hold only what the run produced.
    write_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        raise ContractError(
            "Asset raised on import: {}: {}".format(type(exc).__name__, exc)
        ) from exc
    finally:
        sys.dont_write_bytecode = write_bytecode
    return module


def validate(module):
    """Validate a loaded asset module. Raises ContractError on the first violation found."""
    _validate_build(module)
    _validate_palette(module)
    if hasattr(module, "CONFIG"):
        _validate_config(module.CONFIG)


def _validate_build(module):
    if not hasattr(module, "build"):
        raise ContractError(
            "Asset module must define 'build(palette)' but 'build' is missing."
        )
    build = module.build
    if not callable(build):
        raise ContractError(
            "'build' must be callable, got {!r}.".format(type(build).__name__)
        )
    try:
        sig = inspect.signature(build)
    except (ValueError, TypeError) as exc:
        raise ContractError("Cannot inspect 'build' signature: {}".format(exc)) from exc

    required = [
        p for p in sig.parameters.values()
        if p.default is inspect.Parameter.empty
        and p.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    if len(required) != 1:
        raise ContractError(
            "'build' must accept exactly one positional argument (palette), "
            "found {} required positional parameter(s).".format(len(required))
        )


def _validate_palette(module):
    if not hasattr(module, "PALETTE"):
        raise ContractError(
            "Asset module must define 'PALETTE' but it is missing."
        )
    palette = module.PALETTE
    if not isinstance(palette, dict):
        raise ContractError(
            "'PALETTE' must be a dict, got {!r}.".format(type(palette).__name__)
        )
    for name, colour in palette.items():
        _validate_colour(name, colour)


def _validate_colour(name, colour):
    try:
        components = tuple(colour)
    except TypeError:
        raise ContractError(
            "PALETTE[{!r}] is not iterable. Expected a 4-tuple of floats in 0.0–1.0.".format(name)
        )
    if len(components) != 4:
        raise ContractError(
            "PALETTE[{!r}] has {} component(s); expected 4 (RGBA).".format(name, len(components))
        )
    for i, c in enumerate(components):
        if not isinstance(c, (int, float)):
            raise ContractError(
                "PALETTE[{!r}] component {} is {!r}, not a number.".format(name, i, c)
            )
        if not (0.0 <= float(c) <= 1.0):
            raise ContractError(
                "PALETTE[{!r}] component {} = {} is outside 0.0–1.0.".format(name, i, c)
            )


def _validate_config(config):
    if not isinstance(config, dict):
        raise ContractError(
            "'CONFIG' must be a dict, got {!r}.".format(type(config).__name__)
        )
    for key, value in config.items():
        if key not in CONFIG_SCHEMA:
            raise ContractError(
                "CONFIG contains unknown key {!r}. "
                "Allowed keys: {}.".format(key, sorted(CONFIG_SCHEMA))
            )
        _lo, _hi = CONFIG_SCHEMA[key][1], CONFIG_SCHEMA[key][2]
        if not isinstance(value, (int, float)):
            raise ContractError(
                "CONFIG[{!r}] must be a number, got {!r}.".format(key, type(value).__name__)
            )
        if not (_lo <= float(value) <= _hi):
            raise ContractError(
                "CONFIG[{!r}] = {} is outside the allowed range {} – {}.".format(
                    key, value, _lo, _hi
                )
            )


def load_and_validate(path):
    """Load and validate in one call. Returns ``(module, merged_config_dict)``."""
    module = load_asset(path)
    validate(module)
    config = dict(CONFIG_DEFAULTS)
    if hasattr(module, "CONFIG"):
        config.update(module.CONFIG)
    return module, config
