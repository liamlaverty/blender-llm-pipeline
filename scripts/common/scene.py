"""Scene setup: clearing, lighting and world ambience."""

import bpy


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def add_lights():
    # Parented to a pivot so every cardinal view is lit identically.
    bpy.ops.object.empty_add(location=(0, 0, 0))
    rig = bpy.context.active_object
    rig.name = "LightRig"

    bpy.ops.object.light_add(type="SUN", location=(4.0, -4.0, 8.0))
    key = bpy.context.active_object
    key.data.energy = 4.0
    key.parent = rig

    bpy.ops.object.light_add(type="AREA", location=(-5.0, 3.0, 3.0))
    fill = bpy.context.active_object
    fill.data.energy = 300.0
    fill.data.size = 5.0
    fill.parent = rig
    return rig


def set_ambient(strength=1.2):
    world = bpy.context.scene.world or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes["Background"]
    background.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    background.inputs["Strength"].default_value = strength
