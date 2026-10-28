"""Contract validation unit tests — no Blender required."""

import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"

# Inject scripts/ so harness.contract is importable without bpy.
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harness.contract import CONFIG_SCHEMA, ContractError, load_asset, validate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _module(**attrs):
    """Build a minimal valid mock module then apply overrides/deletions."""
    m = types.SimpleNamespace()
    m.PALETTE = {"Body": (0.5, 0.5, 0.8, 1.0)}
    m.build = lambda palette: None
    for key, value in attrs.items():
        if value is _UNSET:
            if hasattr(m, key):
                delattr(m, key)
        else:
            setattr(m, key, value)
    return m


class _Unset:
    pass


_UNSET = _Unset()


def _missing(*keys):
    """Return kwargs that delete the named attributes from the mock module."""
    return {k: _UNSET for k in keys}


# ---------------------------------------------------------------------------
# Valid module — baseline
# ---------------------------------------------------------------------------

def test_valid_module_passes():
    validate(_module())


def test_valid_module_with_config_passes():
    validate(_module(CONFIG={"ortho_scale": 5.0, "focus_height": 1.0, "line_thickness": 2.0}))


# ---------------------------------------------------------------------------
# build violations
# ---------------------------------------------------------------------------

def test_missing_build_raises():
    with pytest.raises(ContractError, match="'build'.*missing"):
        validate(_module(**_missing("build")))


def test_non_callable_build_raises():
    with pytest.raises(ContractError, match="callable"):
        validate(_module(build="not a function"))


def test_build_no_args_raises():
    with pytest.raises(ContractError, match="exactly one positional argument"):
        validate(_module(build=lambda: None))


def test_build_two_args_raises():
    with pytest.raises(ContractError, match="exactly one positional argument"):
        validate(_module(build=lambda a, b: None))


def test_build_with_optional_extra_arg_passes():
    """Extra *args or **kwargs are fine as long as one required positional exists."""
    validate(_module(build=lambda palette, extra=None: None))


# ---------------------------------------------------------------------------
# PALETTE violations
# ---------------------------------------------------------------------------

def test_missing_palette_raises():
    with pytest.raises(ContractError, match="'PALETTE'.*missing"):
        validate(_module(**_missing("PALETTE")))


def test_palette_not_dict_raises():
    with pytest.raises(ContractError, match="'PALETTE' must be a dict"):
        validate(_module(PALETTE=["red", "green"]))


def test_palette_value_not_iterable_raises():
    with pytest.raises(ContractError, match="not iterable"):
        validate(_module(PALETTE={"Body": 42}))


def test_palette_value_wrong_length_raises():
    with pytest.raises(ContractError, match="component"):
        validate(_module(PALETTE={"Body": (0.5, 0.5, 0.5)}))


def test_palette_value_out_of_range_raises():
    with pytest.raises(ContractError, match="outside 0.0"):
        validate(_module(PALETTE={"Body": (0.5, 1.5, 0.5, 1.0)}))


def test_palette_value_negative_raises():
    with pytest.raises(ContractError, match="outside 0.0"):
        validate(_module(PALETTE={"Body": (-0.1, 0.5, 0.5, 1.0)}))


def test_palette_value_non_numeric_component_raises():
    with pytest.raises(ContractError, match="not a number"):
        validate(_module(PALETTE={"Body": (0.5, "red", 0.5, 1.0)}))


# ---------------------------------------------------------------------------
# CONFIG violations
# ---------------------------------------------------------------------------

def test_config_unknown_key_raises():
    with pytest.raises(ContractError, match="unknown key"):
        validate(_module(CONFIG={"ortho_scael": 5.0}))  # typo


def test_config_value_below_min_raises():
    _lo = CONFIG_SCHEMA["ortho_scale"][1]
    with pytest.raises(ContractError, match="outside the allowed range"):
        validate(_module(CONFIG={"ortho_scale": _lo - 0.1}))


def test_config_value_above_max_raises():
    _hi = CONFIG_SCHEMA["ortho_scale"][2]
    with pytest.raises(ContractError, match="outside the allowed range"):
        validate(_module(CONFIG={"ortho_scale": _hi + 0.1}))


def test_config_non_numeric_value_raises():
    with pytest.raises(ContractError, match="must be a number"):
        validate(_module(CONFIG={"ortho_scale": "wide"}))


def test_config_not_dict_raises():
    with pytest.raises(ContractError, match="'CONFIG' must be a dict"):
        validate(_module(CONFIG=[1, 2, 3]))


# ---------------------------------------------------------------------------
# load_asset — import-time failure
# ---------------------------------------------------------------------------

def test_load_asset_import_error_raises_contract_error():
    fixture = REPO_ROOT / "tests" / "fixtures" / "import_error_asset.py"
    with pytest.raises(ContractError, match="raised on import"):
        load_asset(str(fixture))
