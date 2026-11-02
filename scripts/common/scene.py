"""Scene setup: clearing, lighting and world ambience."""

import bpy
from mathutils import Vector

# Where the fill shines from, relative to the subject, and its strength (W/m²). The values match
# the area light it replaced at the subject's centre: (-5, 3, 3), about 1 W/m² facing it.
FILL_FROM = (-5.0, 3.0, 3.0)
FILL_STRENGTH = 1.0


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def add_lights():
    # Parented to a pivot so every cardinal view is lit identically.
    bpy.ops.object.empty_add(location=(0, 0, 0))
    rig = bpy.context.active_object
    rig.name = "LightRig"

    # A sun has a direction but no position or falloff: this one shines straight down.
    bpy.ops.object.light_add(type="SUN", location=(4.0, -4.0, 8.0))
    key = bpy.context.active_object
    key.data.energy = 4.0
    key.parent = rig

    # The fill is a sun too, from the left of the view (where an area light 3 m up used to be), so a
    # flat surface gets one even colour: an area light's falloff showed as a sheen across ground tiles.
    bpy.ops.object.light_add(type="SUN", location=FILL_FROM)
    fill = bpy.context.active_object
    fill.data.energy = FILL_STRENGTH
    fill.rotation_euler = Vector(FILL_FROM).to_track_quat("Z", "Y").to_euler()  # light travels along its -Z
    fill.parent = rig
    return rig


def set_ambient(strength=1.2):
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    background.inputs["Strength"].default_value = strength
