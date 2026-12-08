"""Load any supported model as one mesh in world space, and save results."""
import os

import bpy

from . import remesh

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
    if any(o.type == "ARMATURE" for o in new):
        warnings.append("The rig and skin weights are not kept; rig the result again.")
    if any(o.data.shape_keys for o in meshes):
        warnings.append("Shape keys are not kept.")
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
    for obj in [o for o in bpy.data.objects if o not in before and o is not result]:
        bpy.data.objects.remove(obj)
    result.name = os.path.splitext(os.path.basename(path))[0]
    return result, warnings


def save(obj, path):
    extension = os.path.splitext(path)[1].lower()
    if extension == ".blend":
        bpy.data.libraries.write(path, {obj}, fake_user=False)
        return
    remesh.activate(obj)
    if extension == ".glb":
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_tangents=False)
    elif extension == ".fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=True, path_mode="COPY", embed_textures=True)
    else:
        raise ValueError(f"unsupported output type: {extension}")
