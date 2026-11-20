"""Guard the assetkit public surface and verify primitive wrappers run in Blender."""

import ast
import subprocess
from pathlib import Path

import pytest

from conftest import SCRIPTS_DIR, runner

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_ALL = frozenset([
    "add_box", "add_beam", "add_cylinder", "add_cone", "add_frustum", "add_sphere", "add_ring",
    "add_gable_roof", "add_arch", "add_rock", "extrude_outline", "revolve", "mesh_from_polygons",
    "duplicate", "array", "radial_array", "mirror", "copy_parts", "group", "transform",
    "bounds", "place_on", "Bounds",
    # 20 Nov 2026, from the Sonnet assetkit wishlists
    "add_hip_roof", "add_cross_gable_roof", "add_gable_end", "add_crow_gable", "add_arched_panel",
    "add_curved_panel", "add_window", "add_window_grid", "add_canted_bay", "add_corbelled_turret",
    "surface_height", "point_on_circle", "clamp_to_plot", "set_outline",
])

# ---------------------------------------------------------------------------
# Pure-Python: validate __all__ without importing bpy.
# ---------------------------------------------------------------------------

def _parse_all(path):
    """Return __all__ from a module source file without executing it."""
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    return frozenset(ast.literal_eval(node.value))
    return None


def test_assetkit_all_exact():
    """assetkit.__all__ must match the expected stable surface exactly."""
    path = SCRIPTS_DIR / "assetkit" / "__init__.py"
    actual = _parse_all(path)
    assert actual is not None, "__all__ not found in assetkit/__init__.py"
    extra = sorted(actual - EXPECTED_ALL)
    missing = sorted(EXPECTED_ALL - actual)
    assert actual == EXPECTED_ALL, "Surface mismatch — extra: {!r}, missing: {!r}".format(
        extra, missing
    )


def test_asset_rules_document_every_export():
    """docs/asset-rules.md is the model's whole view of the API, so it must not fall behind."""
    rules = (REPO_ROOT / "docs" / "asset-rules.md").read_text()
    undocumented = sorted(
        name for name in _parse_all(SCRIPTS_DIR / "assetkit" / "__init__.py")
        if "| `{}` |".format(name) not in rules or "\n{}(".format(name) not in rules
    )
    assert not undocumented, "missing from docs/asset-rules.md: {}".format(undocumented)
    assert "](docs/asset-rules.md)" in (REPO_ROOT / "README.md").read_text()


# ---------------------------------------------------------------------------
# Blender subprocess: exercise each wrapper to catch context / import bugs.
# ---------------------------------------------------------------------------

SMOKE_SCRIPT = Path(__file__).resolve().parent / "blender_smoke_assetkit.py"


def test_assetkit_primitives(blender_path):
    """Every assetkit function runs inside the pinned Blender: shapes, placement, copies, degrees, errors."""
    result = subprocess.run(
        [blender_path, *runner.BLENDER_FLAGS, "--python", str(SMOKE_SCRIPT)],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert "Traceback" not in result.stdout, "Traceback in output:\n" + result.stdout[-4000:]
    assert result.returncode == 0 and " 0 failures" in result.stdout, (
        "Blender exit {}:\n{}".format(result.returncode, result.stdout[-4000:])
    )
