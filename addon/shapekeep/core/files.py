"""Load any supported model as one mesh in world space, and save results."""
import os

import bpy

from . import remesh, shapes

IMPORTERS = {
    ".glb": lambda p: bpy.ops.import_scene.gltf(filepath=p),
    ".gltf": lambda p: bpy.ops.import_scene.gltf(filepath=p),
    ".fbx": lambda p: bpy.ops.import_scene.fbx(filepath=p),
    ".obj": lambda p: bpy.ops.wm.obj_import(filepath=p),
    ".stl": lambda p: bpy.ops.wm.stl_import(filepath=p),
    ".ply": lambda p: bpy.ops.wm.ply_import(filepath=p),
}


def _append_blend(path):
    with bpy.data.libraries.load(path) as (source, target):
        target.objects = source.objects
    for image in bpy.data.images:
        if image.filepath.startswith("\\\\"):  # a texture on someone's server; loading it would contact them
            image.filepath = ""
    for obj in target.objects:
        if obj:
            bpy.context.collection.objects.link(obj)


def load(path):
    """Returns (object, warnings)."""
    extension = os.path.splitext(path)[1].lower()
    before = set(bpy.data.objects)
    if extension == ".blend":
        _append_blend(path)
    elif extension in IMPORTERS:
        IMPORTERS[extension](path)
    else:
        raise ValueError(f"unsupported file type: {extension}")
    bpy.context.view_layer.update()
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH" and len(o.data.polygons)]
    if not meshes:
        raise ValueError("the file contains no mesh")
    warnings = []
    armatures = [o for o in new if o.type == "ARMATURE"]
    if len(armatures) > 1:
        warnings.append("Only the first of several rigs is kept.")
    for armature in armatures[:1]:
        world = armature.matrix_world.copy()
        armature.parent = None  # its parent, often an empty root node, is removed below
        armature.matrix_world = world
    for obj in meshes:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
    key_names, key_ranges = shapes.capture(meshes)
    for obj in meshes:
        world = obj.matrix_world.copy()
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        if obj.data.shape_keys:
            obj.shape_key_clear()
        obj.modifiers.clear()
        obj.parent = None
        obj.data.transform(world)
        if world.is_negative:
            obj.data.flip_normals()
        obj.matrix_world.identity()
    remesh.activate(meshes[0])
    if len(meshes) > 1:
        for obj in meshes:
            obj.select_set(True)
        bpy.ops.object.join()
    result = bpy.context.view_layer.objects.active
    for obj in [o for o in bpy.data.objects if o not in before and o is not result and o not in armatures[:1]]:
        bpy.data.objects.remove(obj)
    result.name = os.path.splitext(os.path.basename(path))[0]
    result["sk_armature"] = armatures[0].name if armatures else ""
    shapes.collect(result, key_names, key_ranges)
    return result, warnings


def armature(obj):
    """The rig load() kept for obj, or None."""
    found = bpy.data.objects.get(obj.get("sk_armature", ""))
    return found if found and found.type == "ARMATURE" else None


def save_textures(names, output, engine):
    """Write the baked images as PNG files next to output, if this engine wants them. Returns the paths."""
    from .. import safety
    paths = safety.texture_files(output, engine, 1)
    wanted = {os.path.splitext(p)[0].rsplit("_", 1)[1]: p for p in paths}
    written = []
    for name in names:
        path = wanted.get(name.rsplit("_", 1)[1])
        if path:
            bpy.data.images[name].save(filepath=path)
            written.append(path)
    return written


def _direct_normals(obj):
    """The FBX exporter only follows an image linked straight into a Normal Map node, but a DirectX map is shown
    in Blender through nodes that flip green. Link it straight for the export; returns the links to restore."""
    undo = []
    for slot in obj.material_slots:
        tree = slot.material.node_tree if slot.material and slot.material.node_tree else None
        for bump in [n for n in tree.nodes if n.type == "NORMAL_MAP"] if tree else ():
            link = bump.inputs["Color"].links[0] if bump.inputs["Color"].is_linked else None
            if not link or link.from_node.type != "COMBINE_COLOR":
                continue
            images = [n for n in tree.nodes if n.type == "TEX_IMAGE" and any(
                l.to_node.type == "SEPARATE_COLOR" and any(m.to_node == link.from_node for m in l.to_node.outputs[0].links)
                for l in n.outputs["Color"].links)]
            if images:
                undo.append((tree, link.from_socket, bump.inputs["Color"]))
                tree.links.new(images[0].outputs["Color"], bump.inputs["Color"])
    return undo


def save(objects, path):
    """objects: one object or a list; the first is the main one."""
    objects = objects if isinstance(objects, (list, tuple)) else [objects]
    obj = objects[0]
    extension = os.path.splitext(path)[1].lower()
    if extension == ".blend":
        bpy.data.libraries.write(path, set(objects), fake_user=False)
        return
    remesh.activate(obj)
    for other in objects[1:]:
        other.hide_set(False)
        other.select_set(True)
    if extension == ".glb":
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_tangents=False)
    elif extension == ".fbx":
        undo = [link for other in objects for link in _direct_normals(other)]
        try:
            bpy.ops.export_scene.fbx(filepath=path, use_selection=True, path_mode="COPY", embed_textures=True, add_leaf_bones=False)
        finally:
            for tree, source, target in undo:
                tree.links.new(source, target)
    else:
        raise ValueError(f"unsupported output type: {extension}")
