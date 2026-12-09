"""Transfer the original's look onto the result with Cycles.

A single ray distance cannot suit a whole model: short rays miss where the result sits inside the original,
long rays start behind a neighbouring hair strand and pick up the wrong surface. So the model is baked with
several distances, and every texel keeps the hit that is nearest to its own position.
"""
import bpy
import numpy as np

from . import metrics, remesh, unwrap

MARGIN = 16
TILE = 2048
AO_SAMPLES = 32
AO_REACH = 0.1  # of the diagonal: creases and contact shadows, not the shade of the whole model
# What each game engine expects: green channel of the normal map, and how roughness, metallic and AO are packed.
ENGINES = {
    "GLTF": {"directx": False, "packing": "ORM"},    # Blender, Godot, three.js and other glTF readers
    "UNREAL": {"directx": True, "packing": "ORM"},
    "UNITY": {"directx": False, "packing": "UNITY"},  # metallic with smoothness in alpha, occlusion apart
}
# Cage distances as multiples of the largest deviation between the two meshes.
PASSES = (0.35, 1.1, 3.0)


def _principled(material):
    if not material or not material.node_tree:
        return None
    return next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def _socket_color(tree, shader, name):
    """A socket that carries one Principled input, whether it is linked or a plain value."""
    source = shader.inputs[name]
    if source.is_linked:
        return source.links[0].from_socket
    node = tree.nodes.new("ShaderNodeRGB")
    value = source.default_value
    node.outputs[0].default_value = tuple(value) if hasattr(value, "__len__") else (value, value, value, 1)
    return node.outputs[0]


def _emission_copy(material, kind):
    """The material, showing plain data as light: 'color', 'surface' (R roughness, G metallic) or 'position'."""
    copy = material.copy() if material else bpy.data.materials.new("SK_empty")
    copy.use_nodes = True
    tree, shader = copy.node_tree, _principled(copy)
    emission = tree.nodes.new("ShaderNodeEmission")
    if kind == "position":
        position = tree.nodes.new("ShaderNodeNewGeometry")
        tree.links.new(position.outputs["Position"], emission.inputs["Color"])
    elif shader is None:
        emission.inputs["Color"].default_value = (0.8, 0.8, 0.8, 1) if kind == "color" else (0.5, 0, 0, 1)
    elif kind == "color":
        tree.links.new(_socket_color(tree, shader, "Base Color"), emission.inputs["Color"])
    else:
        combine = tree.nodes.new("ShaderNodeCombineColor")
        tree.links.new(_socket_color(tree, shader, "Roughness"), combine.inputs[0])
        tree.links.new(_socket_color(tree, shader, "Metallic"), combine.inputs[1])
        tree.links.new(combine.outputs[0], emission.inputs["Color"])
    outputs = [n for n in tree.nodes if n.type == "OUTPUT_MATERIAL"] or [tree.nodes.new("ShaderNodeOutputMaterial")]
    for output in outputs:
        tree.links.new(emission.outputs[0], output.inputs["Surface"])
    return copy


class _Shown:
    """Temporarily replaces an object's materials with emission copies."""
    def __init__(self, obj, kind):
        self.obj, self.kind = obj, kind

    def __enter__(self):
        if not self.obj.material_slots:
            self.obj.data.materials.append(None)
        self.saved = [(slot.link, slot.material) for slot in self.obj.material_slots]
        self.made = [_emission_copy(material, self.kind) for _, material in self.saved]
        for slot, material in zip(self.obj.material_slots, self.made):
            slot.link = "OBJECT"  # overrides the slot without copying a huge mesh
            slot.material = material

    def __exit__(self, *_):
        for slot, (link, material) in zip(self.obj.material_slots, self.saved):
            slot.material = None
            slot.link = link
            slot.material = material
        for material in self.made:
            bpy.data.materials.remove(material)


def _target(obj, image):
    """Every material of obj bakes into image."""
    for slot in obj.material_slots:
        tree = slot.material.node_tree
        for node in tree.nodes:
            node.select = False
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image, node.select = image, True
        tree.nodes.active = node


def _pixels(image, channels):
    raw = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(raw)
    return raw.reshape(-1, 4)[:, :channels].copy()


def _bake(original, result, image, kind, samples, distance=None):
    bpy.context.scene.cycles.samples = samples
    remesh.activate(result)
    original.hide_set(False)
    original.hide_render = False
    if distance is None:
        original.hide_render = True
        bpy.ops.object.bake(type=kind, margin=0, use_clear=True)
        original.hide_render = False
        return
    original.select_set(True)
    bpy.context.view_layer.objects.active = result
    bpy.ops.object.bake(type=kind, use_selected_to_active=True, cage_extrusion=distance, max_ray_distance=0.0,
                        margin=0, use_clear=True)


def _spread(layers, filled, size, steps):
    """Copy known texels outwards into unknown ones, a step at a time, for every layer at once."""
    filled = filled.copy()
    frontier = np.flatnonzero(filled)
    for _ in range(steps):
        y, x = frontier // size, frontier % size
        grown = []
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            ny, nx = y + dy, x + dx
            inside = (ny >= 0) & (ny < size) & (nx >= 0) & (nx < size)
            source, target = frontier[inside], (ny * size + nx)[inside]
            new = ~filled[target]
            source, target = source[new], target[new]
            target, first = np.unique(target, return_index=True)
            for layer in layers:
                layer[target] = layer[source[first]]
            filled[target] = True
            grown.append(target)
        frontier = np.concatenate(grown)
        if not len(frontier):
            break
    return filled


def _store(name, pixels, size, colorspace, filled, alpha=False):
    """A packed PNG image from texel rows of bytes; unused space gets the average so mipmaps do not darken the edges."""
    pixels[~filled] = np.rint(pixels[filled].mean(axis=0)) if filled.any() else 0
    image = bpy.data.images.new(name, size, size, alpha=alpha)
    image.colorspace_settings.name = colorspace
    full = np.ones((size * size, 4), np.float32)
    full[:, :pixels.shape[1]] = pixels / np.float32(255)
    if pixels.shape[1] == 1:
        full[:, 1] = full[:, 2] = full[:, 0]
    image.pixels.foreach_set(full.ravel())
    image.update()
    image.pack()
    # The FBX exporter names embedded textures after this path; without it they get no extension.
    image.filepath_raw = f"//{name}.png"
    return image


class _Tiles:
    """Shows one square of the texture at a time, by enlarging the UVs so that it fills the whole image.
    Baking 4096 at once needs about 10 GB and makes a computer with 8 GB swap for minutes."""
    def __init__(self, obj, size):
        self.layer, self.count, self.size = obj.data.uv_layers.active, max(1, size // TILE), size
        self.uv = np.empty(len(obj.data.loops) * 2, np.float32)
        self.layer.uv.foreach_get("vector", self.uv)
        self.mesh = obj.data

    def _set(self, uv):
        self.layer.uv.foreach_set("vector", uv.ravel())
        self.mesh.update()

    def __iter__(self):
        """Yields the rows and columns of the square. The UVs are right again afterwards, also after an error."""
        side = self.size // self.count
        try:
            for y in range(self.count):
                for x in range(self.count):
                    if self.count > 1:
                        self._set(self.uv.reshape(-1, 2) * self.count - np.array([x, y], np.float32))
                    yield slice(y * side, (y + 1) * side), slice(x * side, (x + 1) * side)
        finally:
            if self.count > 1:
                self._set(self.uv)


def _bytes(image, channels):
    """The images are 8 bits deep, so nothing is lost."""
    return np.rint(_pixels(image, channels) * 255).clip(0, 255).astype(np.uint8)


def _collect_tile(original, result, images, spread):
    """Best colour, surface and normal per texel, the distance of the hit, and the texels that belong to the model."""
    flat, exact, rgb = images
    with _Shown(result, "position"):
        _target(result, exact)
        _bake(original, result, exact, "EMIT", 1)
        own = _pixels(exact, 4)
    inside = own[:, 3] > 0.5
    own = own[:, :3]
    nearest = np.full(len(own), np.inf, np.float32)
    color, surface, normal, ao = (np.zeros((len(own), n), np.uint8) for n in (3, 2, 3, 1))
    for factor in PASSES if inside.any() else ():
        distance = spread * factor
        _target(result, exact)
        with _Shown(original, "position"):
            _bake(original, result, exact, "EMIT", 1, distance)
        hit = _pixels(exact, 4)
        away = np.linalg.norm(hit[:, :3] - own, axis=1)
        away[hit[:, 3] < 0.5] = np.inf
        del hit
        better = inside & (away < nearest * 0.8)
        if not better.any():
            continue
        nearest[better] = away[better]
        for kind, image, store in (("color", rgb, color), ("surface", flat, surface)):
            _target(result, image)
            with _Shown(original, kind):
                _bake(original, result, image, "EMIT", 4, distance)
            store[better] = _bytes(image, store.shape[1])[better]
        _target(result, flat)
        _bake(original, result, flat, "NORMAL", 8, distance)
        normal[better] = _bytes(flat, 3)[better]
        _target(result, flat)
        _bake(original, result, flat, "AO", AO_SAMPLES, distance)
        ao[better] = _bytes(flat, 1)[better]
    return (color, surface, normal, ao), nearest, inside


def _collect(original, result, size, spread):
    """Colour, surface and normal per texel as bytes, the texels that have a source, and the share without one."""
    tiles = _Tiles(result, size)
    side = size // tiles.count
    flat = bpy.data.images.new("SK_bake", side, side, alpha=False)
    flat.colorspace_settings.name = "Non-Color"
    exact = bpy.data.images.new("SK_bake_float", side, side, alpha=True, float_buffer=True)
    exact.colorspace_settings.name = "Non-Color"
    rgb = bpy.data.images.new("SK_bake_rgb", side, side, alpha=False)
    rgb.colorspace_settings.name = "sRGB"
    layers = [np.zeros((size, size, n), np.uint8) for n in (3, 2, 3, 1)]
    good, total = np.zeros((size, size), bool), 0
    try:
        for rows, columns in tiles:
            found, nearest, inside = _collect_tile(original, result, (flat, exact, rgb), spread)
            for layer, part in zip(layers, found):
                layer[rows, columns] = part.reshape(side, side, -1)
            good[rows, columns] = (inside & (nearest < spread * 3.5)).reshape(side, side)
            total += int(inside.sum())
    finally:
        for image in (flat, exact, rgb):
            bpy.data.images.remove(image)
    return [layer.reshape(size * size, -1) for layer in layers], good.ravel(), float(1.0 - good.sum() / max(1, total))


def _result_material(obj):
    material = bpy.data.materials.new(f"{obj.name}_mat")
    material.use_nodes = True
    obj.data.materials.clear()
    obj.data.materials.append(material)
    obj.data.polygons.foreach_set("material_index", np.zeros(len(obj.data.polygons), np.int32))
    return material


def _gltf_output(tree):
    """The node the glTF exporter reads ambient occlusion from."""
    group = bpy.data.node_groups.get("glTF Material Output")
    if group is None:
        group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        group.interface.new_socket("Occlusion", socket_type="NodeSocketFloat")
        group.nodes.new("NodeGroupOutput")
        group.nodes.new("NodeGroupInput")
    node = tree.nodes.new("ShaderNodeGroup")
    node.node_tree = group
    return node


def _maps(color, surface, normal, ao, engine, has_material):
    """{suffix: (pixels, colour space, alpha)} as the engine wants them."""
    if ENGINES[engine]["directx"]:
        normal = normal.copy()
        normal[:, 1] = 255 - normal[:, 1]
    maps = {"normal": (normal, "Non-Color", False)}
    roughness, metallic = (surface[:, 0:1], surface[:, 1:2]) if has_material else (np.full_like(ao, 128), np.zeros_like(ao))
    if has_material:
        maps["basecolor"] = (color, "sRGB", False)
    if ENGINES[engine]["packing"] == "ORM":
        maps["orm"] = (np.concatenate([ao, roughness, metallic], axis=1), "Non-Color", False)
    else:
        maps["metallicsmoothness"] = (np.concatenate([metallic, metallic, metallic, 255 - roughness], axis=1), "Non-Color", True)
        maps["occlusion"] = (ao, "Non-Color", False)
    return maps


def _wire(tree, shader, images, engine):
    """Connect the baked images so that Blender shows the result correctly, whatever the engine packing."""
    def split(image):
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        parts = tree.nodes.new("ShaderNodeSeparateColor")
        tree.links.new(node.outputs["Color"], parts.inputs["Color"])
        return node, parts
    if "basecolor" in images:
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = images["basecolor"]
        tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
        tree.nodes.active = node  # what the viewport shows in texture mode
    bump = tree.nodes.new("ShaderNodeNormalMap")
    if ENGINES[engine]["directx"]:
        node, parts = split(images["normal"])
        flip = tree.nodes.new("ShaderNodeMath")
        flip.operation = "SUBTRACT"
        flip.inputs[0].default_value = 1.0
        tree.links.new(parts.outputs[1], flip.inputs[1])
        join = tree.nodes.new("ShaderNodeCombineColor")
        tree.links.new(parts.outputs[0], join.inputs[0])
        tree.links.new(flip.outputs[0], join.inputs[1])
        tree.links.new(parts.outputs[2], join.inputs[2])
        tree.links.new(join.outputs[0], bump.inputs["Color"])
    else:
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = images["normal"]
        tree.links.new(node.outputs["Color"], bump.inputs["Color"])
    tree.links.new(bump.outputs[0], shader.inputs["Normal"])
    if "orm" in images:
        _, parts = split(images["orm"])
        tree.links.new(parts.outputs[1], shader.inputs["Roughness"])
        tree.links.new(parts.outputs[2], shader.inputs["Metallic"])
        tree.links.new(parts.outputs[0], _gltf_output(tree).inputs["Occlusion"])
    else:
        node, parts = split(images["metallicsmoothness"])
        tree.links.new(parts.outputs[0], shader.inputs["Metallic"])
        rough = tree.nodes.new("ShaderNodeMath")
        rough.operation = "SUBTRACT"
        rough.inputs[0].default_value = 1.0
        tree.links.new(node.outputs["Alpha"], rough.inputs[1])
        tree.links.new(rough.outputs[0], shader.inputs["Roughness"])
        _, parts = split(images["occlusion"])
        tree.links.new(parts.outputs[0], _gltf_output(tree).inputs["Occlusion"])
    if not tree.nodes.active or tree.nodes.active.type != "TEX_IMAGE":
        tree.nodes.active = node


def _ao_world(scene, reach):
    if scene.world is None:
        scene.world = bpy.data.worlds.new("SK_world")
    scene.world.light_settings.distance = reach


def transfer(original, result, texture_size=2048, worst_max=0.005, engine="GLTF"):
    """Unwraps result and bakes normal, base colour, roughness, metallic and ambient occlusion onto it,
    packed for engine. Returns a report; report["images"] names the images made."""
    scene = bpy.context.scene
    render_engine = scene.render.engine
    scene.render.engine = "CYCLES"
    diagonal = metrics.bbox_diagonal(original)
    _ao_world(scene, diagonal * AO_REACH)
    result.data.polygons.foreach_set("use_smooth", np.ones(len(result.data.polygons), bool))
    uv = unwrap.unwrap(result, texture_size)
    material = _result_material(result)
    spread = diagonal * min(0.02, max(0.0008, worst_max))
    has_material = any(slot.material for slot in original.material_slots)
    layers, good, missed = _collect(original, result, texture_size, spread)
    filled = _spread(layers, good, texture_size, MARGIN * texture_size // 2048 + 4)

    tree = material.node_tree
    for node in [n for n in tree.nodes if n.type == "TEX_IMAGE"]:
        tree.nodes.remove(node)
    images = {suffix: _store(f"{result.name}_{suffix}", pixels.copy(), texture_size, colorspace, filled, alpha)
              for suffix, (pixels, colorspace, alpha) in _maps(*layers, engine, has_material).items()}
    _wire(tree, _principled(material), images, engine)
    scene.render.engine = render_engine
    return {"maps": list(images), "engine": engine, "images": [image.name for image in images.values()], "uv": uv,
            "texels_without_source_pct": round(missed * 100, 3)}
