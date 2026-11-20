"""Blender-side smoke test for assetkit.

tests/test_assetkit.py runs it in the pinned Blender (``BLENDER=scripts/blender-docker`` for the
container). By hand:
    blender --background --factory-startup --python tests/blender_smoke_assetkit.py
It exits non-zero if any check fails. It needs no render, so it takes about a second.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import bpy  # noqa: E402  (import bpy before bmesh)
import bmesh  # noqa: E402

import assetkit as ak  # noqa: E402

FAILS = []


def check(cond, msg):
    if not cond:
        FAILS.append(msg)
        print("FAIL:", msg)


def close(a, b, tol=1e-4):
    return all(abs(x - y) <= tol for x, y in zip(a, b)) if isinstance(a, (tuple, list)) else abs(a - b) <= tol


def solid_ok(obj):
    """Closed, consistently wound, outward-facing, and a proper (non-mirroring) transform."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    manifold = all(e.is_manifold for e in bm.edges)
    contiguous = all(e.is_contiguous for e in bm.edges)
    vol = bm.calc_volume(signed=True)
    bm.free()
    return manifold and contiguous and vol > 0 and obj.matrix_basis.determinant() > 0


for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
mat = bpy.data.materials.new("Test")

# -- every shape builds, is closed and points outwards ------------------------------------
shapes = {
    "box": ak.add_box("Box", (0, 0, 1), (2, 2, 2), mat),
    "box_bevel_rot": ak.add_box("BoxB", (3, 0, 0.5), (1, 1, 1), mat, rotation=(12, 17, 23), bevel=0.05),
    "beam": ak.add_beam("Beam", (0, 0, 0), (2, 1, 2), (0.1, 0.2), mat, roll=23),
    "cyl_x": ak.add_cylinder("CylX", (0, 3, 1), 0.4, 2, mat, axis="X"),
    "cone": ak.add_cone("Cone", (0, 5, 1), 0.5, 1, mat),
    "frustum_y": ak.add_frustum("Fr", (2, 5, 1), 0.2, 0.4, 1, mat, axis="Y"),
    "sphere": ak.add_sphere("Sph", (4, 5, 1), 0.5, mat),
    "ring": ak.add_ring("Ring", (6, 5, 0.5), 1, 0.7, 1, mat),
    "roof_y": ak.add_gable_roof("RoofY", (0, -4, 2), (3, 2.4), 1.2, mat, ridge_axis="Y"),
    "arch": ak.add_arch("Arch", (4, -4, 0), 2.4, 3, 0.8, 0.5, mat),
    "outline": ak.extrude_outline("Sign", [(-0.5, 0), (0.5, 0), (0.6, 0.4), (-0.6, 0.4)], 0.05, mat, location=(0, -8, 1)),
    "revolve": ak.revolve("Barrel", [(0.3, 0), (0.38, 0.4), (0.3, 0.8)], mat, location=(2, -8, 0)),
    "rock": ak.add_rock("Rock", (4, -8, 0.4), (1.2, 1, 0.8), mat, seed=3),
    "poly": ak.mesh_from_polygons("Tri", [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)],
                                  [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)], mat),
}
for name, obj in shapes.items():
    check(solid_ok(obj), f"{name}: not a closed, outward-facing solid")
    check(len(obj.data.materials) == 1 and obj.data.materials[0] is mat, f"{name}: material not assigned")

# -- placement ------------------------------------------------------------------------------
b = ak.bounds(shapes["box"])
check(close(b.min, (-1, -1, 0)) and close(b.max, (1, 1, 2)), f"bounds(box) wrong: {b}")
check(close(b.top, 2) and close(b.size, (2, 2, 2)) and close(b.centre, (0, 0, 1)), "Bounds helpers wrong")

beam_b = ak.bounds(shapes["beam"])
check(beam_b.min[0] < 0.05 and beam_b.max[0] > 1.95 and beam_b.max[2] > 1.95, f"beam does not reach its end points: {beam_b}")

roof = shapes["roof_y"]
roof_b = ak.bounds(roof)
check(close(roof_b.size, (3.4, 2.8, 1.2)), f"roof over 3 x 2.4 m walls should be 3.4 x 2.8 m: {roof_b.size}")
ridge = [roof.matrix_basis @ v.co for v in roof.data.vertices if v.co.z > 1.1]
check(len(ridge) == 2 and all(abs(p.x) < 1e-5 for p in ridge), "ridge_axis='Y' ridge does not run north-south")

chimney = ak.add_box("Chimney", (5, 5, 10), (0.4, 0.4, 1), mat)
ak.place_on(chimney, shapes["box"], gap=-0.2)
check(close(ak.bounds(chimney).bottom, 1.8), f"place_on with gap: bottom {ak.bounds(chimney).bottom}")
ak.place_on(chimney)
check(close(ak.bounds(chimney).bottom, 0.0), "place_on(ground) failed")

arch_b = ak.bounds(shapes["arch"])
check(close(arch_b.bottom, 0.0) and close(arch_b.top, 3.0) and close(arch_b.size[1], 0.8), f"arch bounds: {arch_b}")

# -- copies ---------------------------------------------------------------------------------
post = ak.add_box("Post", (-2.6, -2.25, 0.31), (0.12, 0.12, 0.62), mat)
row = ak.array(post, 9, (0.65, 0, 0))
check(len(row) == 9 and close(row[-1].location.x, -2.6 + 8 * 0.65), "array spacing wrong")
check(all(o.data is post.data for o in row), "array copies are not linked duplicates")

sail = ak.add_box("Sail", (0, -1.2, 6.5), (0.4, 0.1, 2.5), mat)
sails = ak.radial_array(sail, 4, centre=(0, -1.2, 5), axis="Y")
tops = sorted(round(ak.bounds(s).centre[2], 3) for s in sails)
check(len(sails) == 4 and close(tops, [3.5, 5.0, 5.0, 6.5], 1e-3), f"radial_array positions wrong: {tops}")

dup = ak.duplicate(post, (1, 1, 0.31), rotation=(0, 0, 90))
check(close(dup.rotation_euler[2], math.pi / 2), "duplicate rotation not converted from degrees")
dup_z = ak.duplicate(post, (1, 2, 0.31), 45)
check(close(dup_z.rotation_euler[2], math.pi / 4), "duplicate rotation_z not converted from degrees")

# -- every angle is in degrees ----------------------------------------------------------------
turned = ak.add_box("Turned", (20, 0, 0.5), (2, 1, 1), mat, rotation_z=90)
check(close(turned.rotation_euler[2], math.pi / 2), "add_box rotation_z not converted from degrees")
check(close(ak.bounds(turned).size, (1, 2, 1), 1e-4), f"a 90 degree turn should swap x and y: {ak.bounds(turned).size}")
tilted = ak.add_cylinder("Tilted", (20, 3, 1), 0.3, 1, mat, rotation=(90, 0, 0))
check(close(tilted.rotation_euler[0], math.pi / 2), "add_cylinder rotation not converted from degrees")
rolled = ak.add_beam("Rolled", (20, 6, 0), (20, 6, 2), (0.4, 0.1), mat, roll=90)
rolled_size = ak.bounds(rolled).size
check(close(sorted(rolled_size[:2]), [0.1, 0.4], 1e-4), f"beam roll: {rolled_size}")

cart = ak.group(ak.add_box("Body", (10, 0, 0.6), (2, 1, 0.5), mat),
                [ak.add_cylinder("Wheel", (10, y, 0.4), 0.4, 0.1, mat, axis="Y") for y in (-0.55, 0.55)])
check(len(cart) == 3, "group did not flatten")
before = ak.bounds(cart)
ak.transform(cart, offset=(0, 5, 0), rotation=(0, 0, 90))
after = ak.bounds(cart)
check(close(after.size[0], before.size[1], 1e-3) and close(after.size[1], before.size[0], 1e-3), "transform did not rotate about Z")
check(close(after.bottom, before.bottom), "transform pivot moved the base")
copies = ak.copy_parts(cart, offset=(3, 0, 0))
check(len(copies) == 3 and close(ak.bounds(copies).min[0], after.min[0] + 3, 1e-3), "copy_parts offset wrong")

wing = ak.add_box("Wing", (2, 0, 1), (1, 0.5, 0.5), mat, rotation=(0, 0, 17), bevel=0.05)
(m,) = ak.mirror(wing, axis="X", centre=0.5)
wb, mb = ak.bounds(wing), ak.bounds(m)
check(close(mb.min[0], 1.0 - wb.max[0], 1e-4) and close(mb.max[0], 1.0 - wb.min[0], 1e-4), f"mirror position wrong: {wb} {mb}")
check(solid_ok(m), "mirrored copy is inside out or uses a mirroring transform")

# -- additions from the Sonnet wishlists (20 Nov 2026) ----------------------------------------
base_x = 40
main = ak.add_gable_roof("MainRoof", (base_x, 0, 6), (10, 8), 4, mat, overhang=0, ridge_axis="X")
check(close(ak.surface_height(main, base_x, 0), 10.0, 1e-4), "surface_height at the ridge")
check(close(ak.surface_height(main, base_x, 2), 8.0, 1e-4), "surface_height half way down the slope")
check(ak.surface_height(main, base_x + 50, 0) is None, "surface_height off the roof should be None")

gable = ak.add_crow_gable("CrowGable", (base_x - 5, 0, 6), 8, 4, mat, steps=5, axis="X")
gb = ak.bounds(gable)
check(close(gb.size[1], 8, 1e-4) and close(gb.top, 10.3, 1e-4) and close(gb.size[0], 0.5, 1e-4), f"crow gable bounds: {gb}")
check(solid_ok(gable), "crow gable is not a clean solid")
end = ak.add_gable_end("GableEnd", (base_x + 5, 0, 6), 8, 4, mat, axis="X", wall_height=6)
check(close(ak.bounds(end).bottom, 0, 1e-4) and close(ak.bounds(end).top, 10, 1e-4), f"gable end bounds: {ak.bounds(end)}")

wing = ak.add_cross_gable_roof("WingRoof", main, (base_x, -6, 6), (3, 4), 2.5, mat, overhang=0, ridge_axis="Y")
wb = ak.bounds(wing)
check(close(wb.min[1], -8, 1e-4), f"cross gable kept its outer end: {wb}")
check(wb.max[1] > -1.6 and wb.max[1] < 0, f"cross gable should reach the main slope near y = -1.5: {wb}")

hip = ak.add_hip_roof("Hip", (base_x, 20, 3), (6, 4), 1.5, mat, overhang=0)
check(close(ak.bounds(hip).size, (6, 4, 1.5), 1e-4), f"hip roof bounds: {ak.bounds(hip)}")
check(solid_ok(hip), "hip roof is not a clean solid")
pyramid = ak.add_hip_roof("Pyramid", (base_x, 30, 3), (3, 3), 1.2, mat, ridge_axis="Y")
check(len(pyramid.data.vertices) == 5, "a square hip roof should be a pyramid")

door = ak.add_arched_panel("ArchedDoor", (base_x, -10, 0), 1.2, 2.4, 0.12, mat)
db = ak.bounds(door)
check(close(db.size, (1.2, 0.12, 2.4), 1e-3), f"arched panel bounds: {db}")

drum_r = 1.5
pane = ak.add_curved_panel("CurvedPane", (base_x, 40, 5), drum_r, 270, 0.8, 1.0, mat, thickness=0.1)
pb = ak.bounds(pane)
check(close(pb.min[1], 40 - drum_r - 0.1, 1e-4) and pb.max[1] < 40 - drum_r + 0.1 and close(pb.centre[0], base_x, 1e-4), f"curved panel on the south side: {pb}")
check(solid_ok(pane), "curved panel is not a clean solid")
px, py, pz = ak.point_on_circle((1, 2, 3), 2, 90)
check(close((px, py, pz), (1, 4, 3), 1e-6), "point_on_circle 90 degrees is north")

turret = ak.add_corbelled_turret("Turret", (base_x, 50, 6), 1.2, 3.5, mat, roof_material=mat)
tb = ak.bounds(turret)
check(len(turret) == 3 and close(tb.bottom, 6, 1e-4) and close(tb.top, 6 + 1.2 + 3.5 + 2.64, 1e-3), f"turret: {tb}")

walls = ak.add_box("GridWall", (base_x, 60, 4), (10, 0.6, 8), mat)
grid = ak.add_window_grid("Grid", walls, 2, 4, 0.8, 1.2, mat, frame_material=mat, z_range=(2, 8))
check(len(grid) == 2 * 4 * 5, f"window grid part count: {len(grid)}")
gridb = ak.bounds(grid)
check(close(gridb.max[1], 60 - 0.3 + 0.02, 1e-4) and close(gridb.min[1], 60 - 0.3 - 0.12, 1e-4), f"window grid sits proud of the south face: {gridb}")
check(close(gridb.min[0], base_x - 5 + 1.25 - 0.5, 1e-4), f"window grid columns spread across the face: {gridb}")
east = ak.add_window("EastWin", (base_x + 5, 60, 4), 0.8, 1.2, mat, facing="+X")
check(close(ak.bounds(east).min[0], base_x + 5 - 0.02, 1e-4) and close(ak.bounds(east).size[1], 0.8, 1e-4), f"east window: {ak.bounds(east)}")

bay = ak.add_canted_bay("Bay", (base_x, 70, 0), 3.0, 1.0, 3.2, mat, glass_material=mat, roof_material=mat)
bb = ak.bounds(bay)
check(len(bay) == 5 and close(bb.min[1], 70 - 1.15, 1e-3) and close(bb.top, 3.8, 1e-3), f"canted bay: {bb}")
check(all(solid_ok(p) for p in bay), "canted bay parts are not clean solids")
bay_e = ak.add_canted_bay("BayEast", (base_x, 80, 0), 3.0, 1.0, 3.2, mat, roof_material=mat, facing="+X")
check(close(ak.bounds(bay_e).max[0], base_x + 1.15, 1e-3), f"east-facing bay projects east: {ak.bounds(bay_e)}")

spill = ak.group(ak.add_box("Spill", (11.5, 0, 0.5), (2, 2, 1), mat))
ak.clamp_to_plot(spill, 24, 24)
check(close(ak.bounds(spill).max[0], 12, 1e-4), "clamp_to_plot should pull the part back to x = 12")
ak.set_outline(door, 0.5)
check(door["outline_scale"] == 0.5, "set_outline should tag the part")

# -- errors aimed at the model ----------------------------------------------------------------
def raises(fn, exc, words):
    try:
        fn()
    except exc as e:
        check(words in str(e), f"message for {exc.__name__} lacks {words!r}: {e}")
        return
    check(False, f"expected {exc.__name__} containing {words!r}")


raises(lambda: ak.add_box("Bad", (0, 0, 0), (1, 1, 1), (0.9, 0.1, 0.1, 1.0)), TypeError, "palette entry")
raises(lambda: ak.add_box("Bad", (0, 0, 0), (1, 1, 1), mat, 0.5, rotation=(0, 0, 1)), ValueError, "not both")
raises(lambda: ak.add_box("Bad", (0, 0), (1, 1, 1), mat), ValueError, "three numbers")
raises(lambda: ak.duplicate([post, sail], (0, 0, 0)), ValueError, "copy_parts")
raises(lambda: ak.add_arch("Bad", (0, 0, 0), 2, 3, 1, 0.3, mat, axis="Z"), ValueError, "stands upright")
raises(lambda: ak.add_gable_roof("Bad", (0, 0, 2), (3, 2), 1, mat, ridge_axis="Z"), ValueError, "ridge_axis")
raises(lambda: ak.clamp_to_plot(walls, 4, 4), ValueError, "make them")
raises(lambda: ak.add_canted_bay("Bad", (0, 0, 0), 2, 1, 3, mat), ValueError, "front_width")
raises(lambda: ak.add_window("Bad", (0, 0, 0), 1, 1, mat, facing="up"), ValueError, "facing must be")
raises(lambda: ak.set_outline(door, 5), ValueError, "between 0 and 3")

print(f"assetkit smoke test: {len(bpy.data.objects)} objects built, {len(FAILS)} failures, Blender {bpy.app.version_string}")
sys.exit(1 if FAILS else 0)
