"""Host-side tests for assetkit. No Blender needed.

Run: pytest tests/test_assetkit_meshgen.py
"""

import importlib
import inspect
import math
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from assetkit import _meshgen as mg  # noqa: E402


# --------------------------------------------------------------------------- #
# Mesh checks
# --------------------------------------------------------------------------- #

def assert_closed_and_outward(mesh, name=""):
    verts, faces = mesh
    assert faces, f"{name}: no faces"
    edges = Counter()
    for f in faces:
        assert len(f) >= 3, f"{name}: face {f} has fewer than 3 vertices"
        assert len(set(f)) == len(f), f"{name}: face {f} repeats a vertex"
        for i in range(len(f)):
            edges[(f[i], f[(i + 1) % len(f)])] += 1
    for (a, b), n in edges.items():
        assert n == 1, f"{name}: edge {a}->{b} is used {n} times in the same direction (inconsistent winding)"
        assert edges.get((b, a)) == 1, f"{name}: edge {a}-{b} has no opposite (mesh not closed)"
    assert mg.signed_volume(verts, faces) > 0, f"{name}: normals point inwards"
    for f in faces:
        n = mg.face_normal(verts, f)
        assert math.sqrt(sum(c * c for c in n)) > 1e-9, f"{name}: face {f} has no area"


def bbox(mesh):
    verts = mesh[0]
    lo = [min(v[i] for v in verts) for i in range(3)]
    hi = [max(v[i] for v in verts) for i in range(3)]
    return [h - l for l, h in zip(lo, hi)], lo, hi


SHAPES = {
    "box": lambda: mg.box(2, 1, 0.5),
    "box_bevel": lambda: mg.box(2, 1, 0.5, bevel=0.1),
    "cylinder_8": lambda: mg.cylinder(0.5, 2, 8),
    "cylinder_3": lambda: mg.cylinder(0.5, 2, 3),
    "cone": lambda: mg.cone(0.5, 1, 8),
    "frustum": lambda: mg.frustum(0.3, 0.5, 1, 10),
    "frustum_inverted_cone": lambda: mg.frustum(0.0, 0.5, 1, 6),
    "sphere": lambda: mg.sphere(1, 8, 5),
    "sphere_min": lambda: mg.sphere(1, 3, 2),
    "ring": lambda: mg.ring(1, 0.75, 0.9, 12),
    "gable_roof": lambda: mg.gable_roof(3, 2.4, 1.3, 0.2),
    "gable_roof_y": lambda: mg.rotate_z(mg.gable_roof(3, 2.4, 1.3), math.pi / 2),
    "extrude_y": lambda: mg.extrude([(0, 0), (1, 0), (1, 1), (0.5, 0.4), (0, 1)], 0.2, "Y"),
    "extrude_x": lambda: mg.extrude([(0, 0), (1, 0), (1, 1)], 0.2, "X"),
    "extrude_z_clockwise": lambda: mg.extrude([(0, 0), (0, 1), (1, 1), (1, 0)], 0.2, "Z"),
    "arch": lambda: mg.extrude(mg.arch_outline(2.4, 3, 0.5, 8), 0.8, "Y"),
    "arch_flat_spring": lambda: mg.extrude(mg.arch_outline(2, 1, 0.3, 6), 0.5, "X"),
    "revolve_barrel": lambda: mg.revolve([(0.3, 0), (0.38, 0.4), (0.3, 0.8)], 12),
    "revolve_poles": lambda: mg.revolve([(0, 0), (0.4, 0.2), (0.2, 1), (0, 1.3)], 8),
    "revolve_downwards": lambda: mg.revolve([(0.3, 1), (0.5, 0.5), (0.2, 0)], 8),
    "rock_0": lambda: mg.rock((1, 1, 1), seed=1, detail=0),
    "rock_1": lambda: mg.rock((1.2, 1, 0.8), seed=3, detail=1),
    "rock_2": lambda: mg.rock((1, 1, 1), seed=7, roughness=0.6, detail=2),
    "extrude_taper_z": lambda: mg.extrude([(-1, -1), (1, -1), (0.6, 0.1), (-0.6, 0.1)], 0.6, "Z", taper=0.5),
    "extrude_taper_y": lambda: mg.extrude([(0, 0), (1, 0), (1, 1), (0, 1)], 0.3, "Y", taper=0.4),
    "extrude_point_z": lambda: mg.extrude([(-1, -1), (1, -1), (1, 0), (-1, 0)], 0.6, "Z", taper=0),
    "extrude_point_y": lambda: mg.extrude([(-1, 0), (1, 0), (0, 1)], 0.5, "Y", taper=0),
    "extrude_point_x": lambda: mg.extrude([(-1, 0), (1, 0), (0, 1)], 0.5, "X", taper=0),
    "gable_end": lambda: mg.extrude(mg.gable_end_outline(4, 1.6), 0.3, "X"),
    "gable_end_wall": lambda: mg.extrude(mg.gable_end_outline(4, 1.6, 3), 0.3, "X"),
    "crow_gable": lambda: mg.extrude(mg.crow_gable_outline(8, 4, 5), 0.5, "X"),
    "crow_gable_default": lambda: mg.extrude(mg.crow_gable_outline(6, 3, wall_height=2), 0.5, "Y"),
    "crow_gable_one_step": lambda: mg.extrude(mg.crow_gable_outline(3, 2, 1, rise=0), 0.4, "Y"),
    "arched_panel": lambda: mg.extrude(mg.arched_panel_outline(1.2, 2.4), 0.1, "Y"),
    "arched_panel_semicircle": lambda: mg.extrude(mg.arched_panel_outline(2, 1, 6), 0.1, "X"),
    "hip_roof": lambda: mg.hip_roof(6, 4, 1.5),
    "hip_roof_pyramid": lambda: mg.hip_roof(3, 3, 1.2, 0),
    "hip_roof_narrow_long": lambda: mg.hip_roof(2, 3, 1.0),
    "arc_panel": lambda: mg.arc_panel(1.5, 1.6, -0.3, 0.3, 1.0, 3),
    "arc_panel_one": lambda: mg.arc_panel(1.0, 1.2, 2.0, 2.5, 0.5, 1),
}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_every_shape_is_closed_and_points_outwards(name):
    assert_closed_and_outward(SHAPES[name](), name)


@pytest.mark.parametrize("axis", ["X", "Y", "Z", "x"])
def test_along_axis_keeps_winding_and_turns_the_long_side(axis):
    mesh = mg.along_axis(mg.cylinder(0.2, 3, 8), axis)
    assert_closed_and_outward(mesh, f"cylinder along {axis}")
    size = bbox(mesh)[0]
    assert max(range(3), key=lambda i: size[i]) == "XYZ".index(axis.upper())


def test_beam_runs_between_its_end_points():
    (verts, faces), mid = mg.beam((0, 0, 0), (2, 0, 2), 0.1, 0.1)
    assert_closed_and_outward((verts, faces), "beam")
    assert mid == (1.0, 0.0, 1.0)
    length = max(math.dist(a, b) for a in verts for b in verts)
    assert length == pytest.approx(math.sqrt(8 + 0.02), rel=1e-6)


def test_vertical_beam_works():
    (verts, faces), _ = mg.beam((0, 0, 0), (0, 0, 2), 0.1, 0.2, roll=0.3)
    assert_closed_and_outward((verts, faces), "vertical beam")


def test_gable_roof_size():
    size, lo, hi = bbox(mg.gable_roof(3, 2.4, 1.3, 0.2))
    assert size == pytest.approx([3.4, 2.8, 1.3])
    assert lo[2] == 0 and hi[2] == pytest.approx(1.3)


def test_extrude_front_view_maps_v_to_z():
    size, lo, _ = bbox(mg.extrude([(0, 0), (1, 0), (1, 2), (0, 2)], 0.1, "Y"))
    assert size == pytest.approx([1, 0.1, 2])
    assert lo[2] == 0


def test_crow_gable_steps_clear_the_roof_line():
    W, H, rise = 8.0, 4.0, 0.3
    pts = mg.crow_gable_outline(W, H, 5, rise)
    assert max(v for _u, v in pts) == pytest.approx(H + rise)
    assert min(u for u, _v in pts) == pytest.approx(-W / 2) and max(u for u, _v in pts) == pytest.approx(W / 2)
    for u, v in pts:
        if v > 0:
            roof = H * (1 - abs(u) / (W / 2))
            assert v >= roof + rise - 1e-9 or abs(u) == pytest.approx(W / 2)
    assert mg.crow_steps_for(8.0) == 6 and mg.crow_steps_for(2.0) == 2


def test_taper_to_a_point_puts_the_apex_at_the_plus_axis_end():
    for axis, index, sign in (("Z", 2, 1), ("Y", 1, 1), ("X", 0, 1)):
        verts, _ = mg.extrude([(-1, 0.2), (1, 0.2), (0, 1)], 0.6, axis, taper=0)
        apex = verts[-1]
        assert apex[index] == pytest.approx(sign * 0.3), axis


def test_hip_roof_ridge_and_pitch():
    verts, _ = mg.hip_roof(6, 4, 1.5, 0)
    ridge = sorted(v for v in verts if v[2] == 1.5)
    assert ridge == [(-1.0, 0.0, 1.5), (1.0, 0.0, 1.5)]


def test_surface_z_reads_a_roof_slope():
    verts, faces = mg.gable_roof(4, 4, 2, 0)
    tris = [(verts[f[0]], verts[f[k]], verts[f[k + 1]]) for f in faces for k in range(1, len(f) - 1)]
    assert mg.surface_z(tris, 0, 0) == pytest.approx(2)
    assert mg.surface_z(tris, 0, 1) == pytest.approx(1)
    assert mg.surface_z(tris, 0, 5) is None


def test_arch_has_an_opening():
    pts = mg.arch_outline(2.4, 3, 0.5, 8)
    assert min(v for _, v in pts) == 0 and max(v for _, v in pts) == pytest.approx(3)
    assert (0.0, 0.0) not in pts


def test_polygon_counts():
    assert len(mg.box(1, 1, 1)[1]) == 6
    assert len(mg.box(1, 1, 1, bevel=0.1)[1]) == 26
    assert len(mg.cylinder(1, 1, 8)[1]) == 10
    assert len(mg.sphere(1, 8, 5)[1]) == 40
    assert len(mg.ring(1, 0.5, 1, 12)[1]) == 48
    assert [len(mg.rock((1, 1, 1), detail=d)[1]) for d in (0, 1, 2)] == [20, 80, 320]


def test_rock_is_deterministic():
    assert mg.rock((1, 1, 1), seed=5) == mg.rock((1, 1, 1), seed=5)
    assert mg.rock((1, 1, 1), seed=5)[0] != mg.rock((1, 1, 1), seed=6)[0]


@pytest.mark.parametrize("call, words", [
    (lambda: mg.box(1, 1, 1, bevel=0.6), "too large"),
    (lambda: mg.box(1, 0, 1), "greater than 0"),
    (lambda: mg.cylinder(1, 1, 2), "segments must be between 3"),
    (lambda: mg.sphere(1, 8, 1), "rings must be between 2"),
    (lambda: mg.ring(0.5, 0.6, 1), "smaller than radius_outer"),
    (lambda: mg.along_axis(mg.cylinder(1, 1), "W"), 'axis must be "X", "Y" or "Z"'),
    (lambda: mg.extrude([(0, 0), (1, 1), (1, 0), (0, 1)], 0.1), "crosses itself"),
    (lambda: mg.extrude([(0, 0), (1, 0)], 0.1), "at least 3 points"),
    (lambda: mg.extrude([(0, 0), (1, 0), (2, 0)], 0.1), "no area"),
    (lambda: mg.arch_outline(2, 3, 1.2), "less than half the width"),
    (lambda: mg.arch_outline(2, 0.5, 0.3), "at least half the width"),
    (lambda: mg.revolve([(0, 0), (0, 1)]), "both have radius 0"),
    (lambda: mg.beam((1, 1, 1), (1, 1, 1), 0.1, 0.1), "same point"),
    (lambda: mg.rock((1, 1, 1), roughness=0.9), "roughness must be between"),
    (lambda: mg.extrude([(0, 0), (1, 0), (0, 1)], 0.1, taper=1.5), "taper must be between"),
    (lambda: mg.crow_gable_outline(4, 2, 0), "steps must be between"),
    (lambda: mg.arched_panel_outline(2, 0.5), "at least half the width"),
    (lambda: mg.arc_panel(1.2, 1.0, 0, 1, 1), "must be smaller than the outer radius"),
])
def test_errors_tell_the_model_what_to_change(call, words):
    with pytest.raises(ValueError, match=words):
        call()


# --------------------------------------------------------------------------- #
# Public API surface
# --------------------------------------------------------------------------- #

def test_assetkit_imports_without_blender():
    sys.modules.pop("bpy", None)
    ak = importlib.import_module("assetkit")
    assert "bpy" not in sys.modules
    for name in ak.__all__:
        assert hasattr(ak, name), f"__all__ lists {name}, which does not exist"
        assert inspect.getdoc(getattr(ak, name)), f"{name} has no docstring for the rules file"
    assert "radians" not in ak.__all__, "every angle is in degrees, so there is nothing to convert"


def test_angles_are_degrees_at_the_boundary():
    ak = importlib.import_module("assetkit")
    assert ak._rotation(None, 90) == pytest.approx((0.0, 0.0, math.pi / 2))
    assert ak._rotation((90, 0, 180), 0) == pytest.approx((math.pi / 2, 0.0, math.pi))
    with pytest.raises(ValueError, match="not both"):
        ak._rotation((0, 0, 90), 45)


def test_rules_file_reference_is_current():
    import subprocess
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, str(root / "tools" / "gen_asset_rules.py"), "--check",
                        str(root / "docs" / "asset-rules.md")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


EXAMPLE = "hay_cart.py"


def test_rules_example_is_the_workspace_file():
    root = Path(__file__).resolve().parents[1]
    rules = (root / "docs" / "asset-rules.md").read_text()
    example = rules.split("## Example: a hay cart", 1)[1].split("```python\n", 1)[1].split("```", 1)[0]
    assert example == (root / "workspace" / EXAMPLE).read_text()


def test_example_asset_passes_the_import_rule():
    import ast
    root = Path(__file__).resolve().parents[1]
    tree = ast.parse((root / "workspace" / EXAMPLE).read_text())
    import assetkit
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            pytest.fail(f"line {node.lineno}: plain import in an asset file")
        if isinstance(node, ast.ImportFrom):
            assert node.module == "assetkit", f"line {node.lineno}: imports from {node.module}"
            for alias in node.names:
                assert alias.name in assetkit.__all__, f"{alias.name} is not in assetkit.__all__"
