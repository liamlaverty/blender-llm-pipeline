"""Material factories."""

import bpy


def make_material(name, colour):
    material = bpy.data.materials.new(name=name)
    material.use_nodes = True
    bsdf = material.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = colour
    bsdf.inputs["Roughness"].default_value = 0.4
    return material


def make_toon_material(name, colour):
    material = bpy.data.materials.new(name="Toon{}".format(name))
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.remove(tree.nodes["Principled BSDF"])

    toon = tree.nodes.new("ShaderNodeBsdfToon")
    toon.component = "DIFFUSE"
    toon.inputs["Color"].default_value = colour
    toon.inputs["Size"].default_value = 0.6
    # Zero smoothing is what gives the hard band edge between lit and shadow.
    toon.inputs["Smooth"].default_value = 0.0

    tree.links.new(toon.outputs["BSDF"], tree.nodes["Material Output"].inputs["Surface"])
    return material
