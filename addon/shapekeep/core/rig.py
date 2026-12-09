"""Keep a model's rig: copy the skin weights from the original onto the result and bind it to the same armature."""
import bpy
import numpy as np

from . import remesh

MOST_BONES = 4  # what game engines read per vertex


def deform_groups(obj, armature):
    """Vertex groups that a bone of armature moves."""
    bones = {b.name for b in armature.data.bones if b.use_deform} if armature else set()
    return [g.name for g in obj.vertex_groups if g.name in bones or not armature and g.name != remesh.DETAIL_GROUP]


def transfer(original, result, armature):
    """Weights of original onto result, normalised and at most MOST_BONES per vertex. Returns a report."""
    names = deform_groups(original, armature)
    for group in list(result.vertex_groups):
        result.vertex_groups.remove(group)
    if not names:
        return {"bones": 0}
    for name in names:
        result.vertex_groups.new(name=name)
    mod = result.modifiers.new("SK_weights", "DATA_TRANSFER")
    mod.object = original
    mod.use_vert_data = True
    mod.data_types_verts = {"VGROUP_WEIGHTS"}
    # Interpolated from the nearest face along the normal: nearest-vertex picks weights from a neighbouring
    # finger as soon as the result is a little coarser.
    mod.vert_mapping = "POLYINTERP_VNORPROJ"
    mod.layers_vgroup_select_src = "ALL"
    mod.layers_vgroup_select_dst = "NAME"
    remesh.activate(result)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    for name in [g.name for g in result.vertex_groups if g.name not in names]:
        result.vertex_groups.remove(result.vertex_groups[name])
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=MOST_BONES)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
    unweighted = sum(1 for v in result.data.vertices if not v.groups)
    if armature:
        bind(result, armature)
    return {"bones": len(names), "unweighted_verts": unweighted}


def bind(obj, armature):
    world = obj.matrix_world.copy()
    obj.parent = armature
    obj.matrix_world = world
    mod = obj.modifiers.new("Armature", "ARMATURE")
    mod.object = armature


def posed_copy(obj):
    """A plain mesh object of obj as it is deformed now."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
    mesh.transform(obj.matrix_world)
    copy = bpy.data.objects.new(f"{obj.name}_posed", mesh)
    bpy.context.collection.objects.link(copy)
    return copy


def pose_check(original, result, armature, compare, angle=0.6):
    """Bend every bone that has children a little, and measure how far result moves away from original.
    The rig itself is put back afterwards. compare is metrics.compare."""
    bones = [b for b in armature.pose.bones if b.bone.use_deform][:40]
    saved = {b.name: b.rotation_quaternion.copy() for b in bones}
    modes = {b.name: b.rotation_mode for b in bones}
    rng = np.random.default_rng(7)
    try:
        for b in bones:
            b.rotation_mode = "QUATERNION"
            axis = rng.normal(size=3)
            axis /= np.linalg.norm(axis)
            from mathutils import Quaternion
            b.rotation_quaternion = Quaternion(axis, angle * rng.uniform(0.3, 1.0))
        bpy.context.view_layer.update()
        a, b = posed_copy(original), posed_copy(result)
        try:
            shape = compare(a, b, 20_000)
        finally:
            bpy.data.objects.remove(a)
            bpy.data.objects.remove(b)
    finally:
        for bone in bones:
            bone.rotation_quaternion = saved[bone.name]
            bone.rotation_mode = modes[bone.name]
        bpy.context.view_layer.update()
    return {"worst_p95": shape["worst_p95"], "worst_region": shape["worst_region"]["mean"], "where": shape["worst_region"]["center"]}
