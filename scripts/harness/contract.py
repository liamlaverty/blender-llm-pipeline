"""Asset module contract: the source guard, loading, validation, and CONFIG defaults.

Threat model: the source guard catches accidents and drift in generated asset files, such as an
asset reaching for ``bpy`` or the filesystem. It is not a sandbox, and does not stop a hostile
author; anyone who wants to escape it can. The real isolation boundary is the container
(``scripts/blender-docker``: no network, read-only root, only the repo and temp dir mounted).
Resist growing this into a longer blocklist; if the threat model changes, the answer is the
container.
"""

import ast
import difflib
import importlib.util
import inspect
import os
import sys

# Fixed name keeps repeated in-process loads from colliding in sys.modules.
_ASSET_MODULE_NAME = "_harness_asset"

# CONFIG_SCHEMA: key -> (default, min, max)
# Unknown keys and out-of-range values are rejected, never clamped: a silently-ignored or silently
# adjusted knob is the worst failure mode for an iterating model. Ranges reviewed 28 Oct 2026: they
# cover both workspace assets (ortho 5–9.5, focus 0–1.6, line 3) with room to explore.
CONFIG_SCHEMA = {
    "ortho_scale":    (9.5,  1.0,  30.0),
    "focus_height":   (1.6,  0.0,  20.0),
    "line_thickness": (3.0,  0.5,  20.0),
}

CONFIG_DEFAULTS = {key: default for key, (default, _lo, _hi) in CONFIG_SCHEMA.items()}

ALLOWED_IMPORT = "assetkit"

# Names an asset file may not mention at all, with the reason given in the error message.
_BANNED_NAMES = {
    "open": "file access",
    "exec": "running code from strings",
    "eval": "running code from strings",
    "compile": "running code from strings",
    "__import__": "importing modules",
    "exit": "exiting Blender",
    "quit": "exiting Blender",
    "breakpoint": "it would hang a headless run",
    "input": "it would hang a headless run",
}
_ATTRIBUTE_FUNCTIONS = {"getattr", "setattr", "delattr", "hasattr"}
# Dunder names an asset may still use; everything else of the form __x__ is Python internals.
_ALLOWED_DUNDERS = {"__name__", "__doc__"}


class ContractError(Exception):
    """Raised when an asset module violates the expected contract."""


def _is_dunder(name):
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def check_source(source, filename="asset.py"):
    """Reject asset source that imports or calls what asset files may not, before it runs.

    Every violation is reported, one per line, each naming its line number and the symbol.
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        raise ContractError("Line {}: syntax error: {}.".format(exc.lineno, exc.msg)) from exc

    problems = []

    def reject(node, message):
        problems.append((node.lineno, "Line {}: {}".format(node.lineno, message)))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                reject(
                    node,
                    "`import {}` is not permitted; asset files may only use "
                    "`from {} import …`.".format(alias.name, ALLOWED_IMPORT),
                )
        elif isinstance(node, ast.ImportFrom):
            module = "." * node.level + (node.module or "")
            if module != ALLOWED_IMPORT:
                reject(
                    node,
                    "`from {} import …` is not permitted; asset files may only import from "
                    "`{}`.".format(module, ALLOWED_IMPORT),
                )
        elif isinstance(node, ast.Name):
            if node.id in _BANNED_NAMES:
                reject(
                    node,
                    "`{}` is not permitted in asset files ({}).".format(
                        node.id, _BANNED_NAMES[node.id]
                    ),
                )
            elif _is_dunder(node.id) and node.id not in _ALLOWED_DUNDERS:
                reject(node, "`{}` is not permitted; asset files may not reach into Python "
                             "internals.".format(node.id))
        elif isinstance(node, ast.Attribute) and _is_dunder(node.attr):
            reject(node, "`.{}` is not permitted; asset files may not reach into Python "
                         "internals.".format(node.attr))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _ATTRIBUTE_FUNCTIONS
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
            and _is_dunder(node.args[1].value)
        ):
            reject(node, "`{}(…, {!r})` is not permitted; asset files may not reach into Python "
                         "internals.".format(node.func.id, node.args[1].value))

    if problems:
        raise ContractError("\n".join(message for _, message in sorted(problems)))


def load_asset(path):
    """Check an asset file's source, then load it without adding its directory to sys.path.

    Raises ContractError if the file is missing, fails the source guard, or raises on import.
    """
    if not os.path.isfile(path):
        raise ContractError("Asset file not found: {}".format(path))
    with open(path) as handle:
        check_source(handle.read(), os.path.basename(path))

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


def _is_number(value):
    # bool is an int subclass, but True as a colour component or knob is always a mistake.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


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
        if not _is_number(c):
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
            close = difflib.get_close_matches(str(key), CONFIG_SCHEMA, n=1)
            raise ContractError(
                "CONFIG contains unknown key {!r}.{} Allowed keys: {}.".format(
                    key,
                    " Did you mean {!r}?".format(close[0]) if close else "",
                    sorted(CONFIG_SCHEMA),
                )
            )
        default, _lo, _hi = CONFIG_SCHEMA[key]
        if not _is_number(value):
            raise ContractError(
                "CONFIG[{!r}] must be a number, got {!r}.".format(key, type(value).__name__)
            )
        if not (_lo <= float(value) <= _hi):
            raise ContractError(
                "CONFIG[{!r}] = {} is outside the allowed range {} – {} (default {}).".format(
                    key, value, _lo, _hi, default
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
