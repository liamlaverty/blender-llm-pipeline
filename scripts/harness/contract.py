"""Asset module contract: the source guard, the host-side static check, loading, validation, and
CONFIG defaults.

Threat model: the source guard catches accidents and drift in generated asset files, such as an
asset reaching for ``bpy`` or the filesystem. It is not a sandbox, and does not stop a hostile
author; anyone who wants to escape it can. The real isolation boundary is the container
(``scripts/blender-docker``: no network, read-only root, only the repo and temp dir mounted).
Resist growing this into a longer blocklist; if the threat model changes, the answer is the
container.
"""

import ast
import collections
import difflib
import importlib.util
import inspect
import os
import sys
import types

# Fixed name keeps repeated in-process loads from colliding in sys.modules.
_ASSET_MODULE_NAME = "_harness_asset"

# CONFIG_SCHEMA: key -> (default, min, max)
# Unknown keys and out-of-range values are rejected, never clamped: a silently-ignored or silently
# adjusted knob is the worst failure mode for an iterating model. Ranges reviewed 29 Oct 2026: the
# research briefs run from a 3.5 m traffic light to a 140 m stadium and a 110 m skyscraper, which
# need frames of about 195 m and focus heights of about 55 m, so the caps are 250 and 80.
CONFIG_SCHEMA = {
    "ortho_scale":    (9.5,  1.0, 250.0),
    "focus_height":   (1.6,  0.0,  80.0),
    "line_thickness": (3.0,  0.5,  20.0),
}

CONFIG_DEFAULTS = {key: default for key, (default, _lo, _hi) in CONFIG_SCHEMA.items()}

ALLOWED_IMPORT = "assetkit"
_ASSETKIT_INIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assetkit", "__init__.py")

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


def assetkit_names():
    """``assetkit.__all__``, read from its source without importing it (it needs ``bpy``)."""
    with open(_ASSETKIT_INIT, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
            return frozenset(ast.literal_eval(node.value))
    raise RuntimeError("assetkit/__init__.py has no __all__")


def _bound_names(tree):
    """Every name the file binds itself: functions, classes, arguments, assignments, loop targets."""
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
    return bound


def check_source(source, filename="asset.py"):
    """Reject asset source that imports or calls what asset files may not, before it runs.

    Every violation is reported, one per line, each naming its line number and the symbol.
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        raise ContractError("Line {}: syntax error: {}.".format(exc.lineno, exc.msg)) from exc

    problems = []
    available = assetkit_names()
    imported = set()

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
                continue
            for alias in node.names:
                if alias.name == "*":
                    reject(node, "`from {} import *` is not permitted; import the names you use.".format(ALLOWED_IMPORT))
                    continue
                if alias.name in available:
                    imported.add(alias.asname or alias.name)
                    continue
                close = difflib.get_close_matches(alias.name, available, n=1)
                reject(node, "`{}` is not in `assetkit`.{} Available: {}.".format(
                    alias.name, " Did you mean `{}`?".format(close[0]) if close else "",
                    ", ".join(sorted(available))))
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

    # An assetkit name used without importing it fails only inside Blender, after the render
    # starts; catch it here, once per name, at its first use.
    bound = _bound_names(tree) | imported
    missing = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in available \
                and node.id not in bound:
            if node.id not in missing or node.lineno < missing[node.id].lineno:
                missing[node.id] = node
    for name, node in missing.items():
        reject(node, "`{0}` is used but not imported; add it to `from {1} import …`.".format(name, ALLOWED_IMPORT))

    if problems:
        raise ContractError("\n".join(message for _, message in sorted(problems)))


def check_static(source, filename="asset.py"):
    """Run the source guard and ``validate``'s checks from the syntax tree alone; return what was skipped.

    For the host, where generated code must never run: the source is parsed, never imported or
    executed. ``PALETTE`` and ``CONFIG`` are read with ``ast.literal_eval`` and ``build``'s parameters
    from its ``def``, then handed to the same validators the runtime uses, so the messages are
    identical. A name whose value can't be known without running the module (a computed
    ``PALETTE``, a ``build`` that is decorated or assigned) is skipped, never executed, and its name
    returned so the container can be relied on to check it.
    """
    check_source(source, filename)
    tree = ast.parse(source, filename=filename)
    bindings = _module_level_bindings(tree)
    stand_in = types.SimpleNamespace()
    skipped = []

    build = _single_binding(bindings, "build")
    if isinstance(build, ast.FunctionDef) and not build.decorator_list:
        stand_in.build = _signature_stand_in(build.args)
    elif isinstance(build, ast.Assign) and _literal(build.value) is not _NOT_LITERAL:
        stand_in.build = _literal(build.value)
    elif "build" in bindings:
        skipped.append("build")
        stand_in.build = lambda palette: None

    for name, required in (("PALETTE", True), ("CONFIG", False)):
        node = _single_binding(bindings, name)
        value = _literal(node.value) if isinstance(node, ast.Assign) else _NOT_LITERAL
        if value is not _NOT_LITERAL:
            setattr(stand_in, name, value)
        elif name in bindings:
            skipped.append(name)
            if required:
                setattr(stand_in, name, {})

    validate(stand_in)
    return skipped


_NOT_LITERAL = object()


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return _NOT_LITERAL


def _module_level_bindings(tree):
    """Map each name bound or mutated at import time to the statements that do it.

    Function and lambda bodies are not entered: they run later, after validation. Anything else that
    could change a name's value at import time counts, so a name with more than one entry, or whose
    one entry isn't a plain assignment, is left to the runtime check.
    """
    bindings = collections.defaultdict(list)

    def base_name(node):
        while isinstance(node, (ast.Subscript, ast.Attribute)):
            node = node.value
        return node.id if isinstance(node, ast.Name) else None

    def visit(node, statement):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bindings[node.name].append(node)
            # Decorators, defaults and class bodies do run at import time.
            run_now = list(node.decorator_list)
            if isinstance(node, ast.ClassDef):
                run_now += node.bases + [keyword.value for keyword in node.keywords] + node.body
            else:
                run_now += node.args.defaults + [d for d in node.args.kw_defaults if d is not None]
            for child in run_now:
                visit(child, child if isinstance(child, ast.stmt) else statement)
            return
        if isinstance(node, ast.Lambda):
            return
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bindings[(alias.asname or alias.name).split(".")[0]].append(node)
        elif isinstance(node, (ast.Name, ast.Subscript, ast.Attribute)) and isinstance(node.ctx, (ast.Store, ast.Del)):
            name = base_name(node)
            if name:
                bindings[name].append(statement)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            # PALETTE.update(...) and friends: a method call may mutate the object it's called on.
            name = base_name(node.func.value)
            if name:
                bindings[name].append(node)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            for name in node.names:
                bindings[name].append(node)
        for child in ast.iter_child_nodes(node):
            visit(child, statement if not isinstance(child, ast.stmt) else child)

    for statement in tree.body:
        visit(statement, statement)
    return bindings


def _single_binding(bindings, name):
    """The one statement binding ``name`` at module level, or None if it's unbound or ambiguous."""
    statements = bindings.get(name, [])
    if len(statements) != 1:
        return None
    statement = statements[0]
    if isinstance(statement, ast.Assign):
        is_plain = len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name)
        return statement if is_plain else None
    return statement if isinstance(statement, ast.FunctionDef) else None


def _signature_stand_in(arguments):
    """A function whose signature ``inspect`` reports as the one written in ``arguments``."""
    kind = inspect.Parameter
    positional = [(arg, kind.POSITIONAL_ONLY) for arg in arguments.posonlyargs]
    positional += [(arg, kind.POSITIONAL_OR_KEYWORD) for arg in arguments.args]
    first_default = len(positional) - len(arguments.defaults)
    parameters = [
        kind(arg.arg, arg_kind, default=None if index >= first_default else kind.empty)
        for index, (arg, arg_kind) in enumerate(positional)
    ]
    if arguments.vararg:
        parameters.append(kind(arguments.vararg.arg, kind.VAR_POSITIONAL))
    for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults):
        parameters.append(kind(arg.arg, kind.KEYWORD_ONLY, default=kind.empty if default is None else None))
    if arguments.kwarg:
        parameters.append(kind(arguments.kwarg.arg, kind.VAR_KEYWORD))

    def stand_in(*args, **kwargs):
        return None

    stand_in.__signature__ = inspect.Signature(parameters)
    return stand_in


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
