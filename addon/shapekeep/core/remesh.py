"""Mesh reduction building blocks. Every function edits the object it is given."""
import bpy


class RemeshError(RuntimeError):
    pass


def activate(obj):
    # Without this, objects removed earlier still show up in the list as None.
    bpy.context.view_layer.update()
    for other in bpy.context.view_layer.objects:
        other.select_set(False)
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def duplicate(obj, name):
    copy = obj.copy()
    copy.data = obj.data.copy()
    copy.name = name
    bpy.context.collection.objects.link(copy)
    return copy


def tri_count(obj):
    return sum(p.loop_total - 2 for p in obj.data.polygons)


def _apply(obj, modifier):
    activate(obj)
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def decimate(obj, target_tris):
    current = tri_count(obj)
    if current <= target_tris:
        return
    mod = obj.modifiers.new("Decimate", "DECIMATE")
    mod.ratio = target_tris / current
    mod.use_collapse_triangulate = True
    _apply(obj, mod)


def voxel(obj, voxel_size):
    activate(obj)
    obj.data.remesh_voxel_size = voxel_size
    obj.data.remesh_voxel_adaptivity = 0.0
    if "FINISHED" not in bpy.ops.object.voxel_remesh():
        raise RemeshError("voxel remesh failed")


def quadriflow(obj, target_faces, sharp=False, seed=0):
    activate(obj)
    before = len(obj.data.polygons)
    try:
        status = bpy.ops.object.quadriflow_remesh(
            mode="FACES", target_faces=target_faces, seed=seed,
            use_preserve_sharp=sharp, use_preserve_boundary=False,
            use_mesh_symmetry=False, smooth_normals=False)
    except RuntimeError as exc:
        raise RemeshError(f"QuadriFlow: {exc}") from exc
    if "FINISHED" not in status or len(obj.data.polygons) == before:
        raise RemeshError("QuadriFlow rejected the mesh (usually non-manifold input)")


def project_back(obj, original):
    """Pull vertices onto the original surface."""
    mod = obj.modifiers.new("Project", "SHRINKWRAP")
    mod.target = original
    mod.wrap_method = "NEAREST_SURFACEPOINT"
    mod.wrap_mode = "ON_SURFACE"
    _apply(obj, mod)


def join_to_quads(obj, max_angle=0.7):
    """Pair triangles into quads without moving any vertex, so the shape does not change."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.join_triangles(bm, faces=bm.faces[:], angle_face_threshold=max_angle, angle_shape_threshold=max_angle)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
