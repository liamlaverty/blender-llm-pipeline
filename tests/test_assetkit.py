"""Guard the assetkit public surface and verify primitive wrappers run in Blender."""

import ast
import subprocess
import textwrap
from pathlib import Path

import pytest

from conftest import SCRIPTS_DIR, blender_executable

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_ALL = frozenset([
    "add_box",
    "add_cone",
    "add_cylinder",
    "add_sphere",
    "duplicate",
    "make_cube",
    "make_toon_material",
    "mesh_from_polygons",
    "radians",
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


# ---------------------------------------------------------------------------
# Blender subprocess: exercise each wrapper to catch context / import bugs.
# ---------------------------------------------------------------------------

_EXERCISE_SCRIPT = textwrap.dedent("""\
    import sys, bpy
    sys.path.insert(0, {scripts_dir!r})

    from assetkit import (
        add_box, add_cone, add_cylinder, add_sphere,
        duplicate, make_cube, make_toon_material, mesh_from_polygons, radians,
    )

    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()

    mat = make_toon_material('Red', (1.0, 0.0, 0.0, 1.0))

    add_box('Box', (0, 0, 0), (1, 1, 1), mat)
    add_cylinder('Cyl', (3, 0, 0), radius=0.5, depth=1.0, material=mat)
    add_cone('Cone', (6, 0, 0), radius1=0.5, radius2=0.0, depth=1.0, material=mat)
    add_sphere('Sphere', (9, 0, 0), radius=0.5, material=mat)

    verts = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    faces = [(0, 1, 2, 3)]
    mesh_from_polygons('Poly', verts, faces, mat)

    src = add_box('Src', (0, 5, 0), (1, 1, 1), mat)
    duplicate(src, (3, 5, 0), rotation_z=45.0)

    make_cube(material_factory=make_toon_material)

    # Verify rotation_z=45 was converted from degrees, not left as radians.
    dup = bpy.data.objects['Src.001'] if 'Src.001' in bpy.data.objects else None
    if dup is None:
        # Blender may name it differently; search by location.
        dup = next((o for o in bpy.data.objects if abs(o.location.x - 3) < 0.01), None)
    assert dup is not None, 'duplicate object not found'
    import math
    assert abs(dup.rotation_euler[2] - math.radians(45.0)) < 1e-5, (
        'rotation_z not converted from degrees: got ' + str(dup.rotation_euler[2])
    )

    print('ASSETKIT_EXERCISE_OK')
""")


def test_assetkit_primitives(blender_path, tmp_path):
    """Every assetkit wrapper must execute without error inside Blender."""
    script = tmp_path / "exercise_assetkit.py"
    script.write_text(_EXERCISE_SCRIPT.format(scripts_dir=str(SCRIPTS_DIR)))

    result = subprocess.run(
        [
            blender_path,
            "--background",
            "--factory-startup",
            "--gpu-backend",
            "opengl",
            "--python",
            str(script),
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert "Traceback" not in result.stdout, "Traceback in output:\n" + result.stdout[-4000:]
    assert result.returncode == 0, "Blender exit {}: {}".format(
        result.returncode, result.stdout[-4000:]
    )
    assert "ASSETKIT_EXERCISE_OK" in result.stdout, (
        "Exercise script did not reach end:\n" + result.stdout[-4000:]
    )
