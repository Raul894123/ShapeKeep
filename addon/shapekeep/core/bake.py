"""Unwrap the result and transfer the original's look onto it with Cycles."""
import bpy

from . import metrics, remesh

# Principled input -> (image suffix, colour space)
CHANNELS = {
    "Base Color": ("basecolor", "sRGB"),
    "Roughness": ("roughness", "Non-Color"),
    "Metallic": ("metallic", "Non-Color"),
}


def unwrap(obj, texture_size):
    while obj.data.uv_layers:
        obj.data.uv_layers.remove(obj.data.uv_layers[0])
    obj.data.uv_layers.new(name="UVMap")
    remesh.activate(obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=1.15, margin_method="FRACTION", island_margin=4 / texture_size)
    bpy.ops.object.mode_set(mode="OBJECT")


def _principled(material):
    if not material or not material.node_tree:
        return None
    return next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def _emission_copy(material, channel):
    """The material, showing one Principled input as plain light so it bakes unlit."""
    copy = material.copy()
    tree, shader = copy.node_tree, _principled(copy)
    if shader is None:
        return copy
    source = shader.inputs[channel]
    emission = tree.nodes.new("ShaderNodeEmission")
    if source.is_linked:
        tree.links.new(source.links[0].from_socket, emission.inputs["Color"])
    else:
        value = source.default_value
        emission.inputs["Color"].default_value = tuple(value) if channel == "Base Color" else (value, value, value, 1)
    for output in [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"]:
        tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return copy


def _result_material(obj):
    material = bpy.data.materials.new(f"{obj.name}_mat")
    material.use_nodes = True
    obj.data.materials.clear()
    obj.data.materials.append(material)
    for polygon in obj.data.polygons:
        polygon.material_index = 0
    return material


def _image_node(material, name, size, colorspace):
    image = bpy.data.images.new(name, size, size, alpha=False)
    image.colorspace_settings.name = colorspace
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    return node


def _bake(scene, original, result, node, kind, distance, size):
    tree = result.data.materials[0].node_tree
    for other in tree.nodes:
        other.select = False
    node.select = True
    tree.nodes.active = node
    remesh.activate(result)
    original.hide_set(False)
    original.hide_render = False
    original.select_set(True)
    scene.cycles.samples = 8 if kind == "NORMAL" else 4
    bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=distance,
                        max_ray_distance=distance * 2, margin=max(4, size // 128), use_clear=True)
    node.image.pack()
    # The FBX exporter names embedded textures after this path; without it they get no extension.
    node.image.filepath_raw = f"//{node.image.name}.png"


def transfer(original, result, texture_size=2048, worst_max=0.005):
    """Bakes normal, base colour, roughness and metallic. Returns the list of baked maps."""
    scene = bpy.context.scene
    engine = scene.render.engine
    scene.render.engine = "CYCLES"
    distance = metrics.bbox_diagonal(original) * min(0.02, max(0.004, worst_max * 1.5))
    for polygon in result.data.polygons:
        polygon.use_smooth = True
    unwrap(result, texture_size)
    material = _result_material(result)
    tree, shader = material.node_tree, _principled(material)
    baked = []

    node = _image_node(material, f"{result.name}_normal", texture_size, "Non-Color")
    _bake(scene, original, result, node, "NORMAL", distance, texture_size)
    normal_map = tree.nodes.new("ShaderNodeNormalMap")
    links = [(node.outputs["Color"], normal_map.inputs["Color"]), (normal_map.outputs[0], shader.inputs["Normal"])]
    baked.append("normal")

    color_node = node
    saved = [(slot.link, slot.material) for slot in original.material_slots]
    if any(m for _, m in saved):
        for channel, (suffix, colorspace) in CHANNELS.items():
            temporary = []
            for slot, (_, source) in zip(original.material_slots, saved):
                if source:
                    temporary.append(_emission_copy(source, channel))
                    slot.link = "OBJECT"  # overrides the slot without copying a huge mesh
                    slot.material = temporary[-1]
            try:
                node = _image_node(material, f"{result.name}_{suffix}", texture_size, colorspace)
                _bake(scene, original, result, node, "EMIT", distance, texture_size)
            finally:
                for slot, (link, source) in zip(original.material_slots, saved):
                    slot.link = link
                    slot.material = source
                for copy in temporary:
                    bpy.data.materials.remove(copy)
            links.append((node.outputs["Color"], shader.inputs[channel]))
            if channel == "Base Color":
                color_node = node
            baked.append(suffix)
    for a, b in links:
        tree.links.new(a, b)
    tree.nodes.active = color_node  # what the viewport shows in texture mode
    scene.render.engine = engine
    return baked
