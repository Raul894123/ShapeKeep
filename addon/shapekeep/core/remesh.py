"""Mesh reduction building blocks. Every function edits the object it is given."""
import bpy
import numpy as np
from mathutils import Matrix, Vector


DETAIL_GROUP = "SK_detail"
DETAIL_DENSITY = 4.0  # painted areas get this many times more triangles for the same surface


class RemeshError(RuntimeError):
    pass


def paint_spheres(obj, spheres):
    """Add the vertices inside the given spheres to the detail group. Returns how many were added."""
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    inside = np.zeros(len(co), bool)
    for sphere in spheres:
        inside |= np.linalg.norm(co - np.array(sphere["center"], np.float32), axis=1) <= sphere["radius"]
    if inside.any():
        group = obj.vertex_groups.get(DETAIL_GROUP) or obj.vertex_groups.new(name=DETAIL_GROUP)
        group.add(np.flatnonzero(inside).tolist(), 1.0, "REPLACE")
    return int(inside.sum())


def painted_faces(obj):
    """Faces whose corners all weigh more than half in the detail group, or None when nothing is painted."""
    group = obj.vertex_groups.get(DETAIL_GROUP)
    if group is None:
        return None
    weight = np.zeros(len(obj.data.vertices), np.float32)
    for vertex in obj.data.vertices:
        for element in vertex.groups:
            if element.group == group.index:
                weight[vertex.index] = element.weight
    loops = np.empty(len(obj.data.loops), np.int32)
    obj.data.loops.foreach_get("vertex_index", loops)
    start = np.empty(len(obj.data.polygons), np.int32)
    obj.data.polygons.foreach_get("loop_start", start)
    painted = np.minimum.reduceat(weight[loops], start) > 0.5 if len(start) else np.zeros(0, bool)
    return painted if painted.any() and not painted.all() else None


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


def _collapse(obj, ratio, group=None, keep_group=False, mirror=None):
    """mirror: a plane {"axis", "center"} to collapse both sides alike, or None."""
    mod = obj.modifiers.new("Decimate", "DECIMATE")
    mod.ratio = min(1.0, ratio)
    mod.use_collapse_triangulate = True
    if group:
        # Blender reads the group as a mask: weight 0 is never collapsed. keep_group protects the painted part.
        mod.vertex_group, mod.invert_vertex_group = group, keep_group
    if not mirror:
        _apply(obj, mod)
        return
    # The modifier mirrors across the object's own origin: put the plane there while it works.
    mod.use_symmetry, mod.symmetry_axis = True, mirror["axis"]
    shift = Vector([mirror["center"] if axis == mirror["axis"] else 0.0 for axis in "XYZ"])
    obj.data.transform(Matrix.Translation(-shift))
    try:
        _apply(obj, mod)
    finally:
        obj.data.transform(Matrix.Translation(shift))
        obj.data.update()


def decimate(obj, target_tris, density=DETAIL_DENSITY, mirror=None):
    """Returns the share of the surface painted for more detail, in percent (0 when nothing is painted).
    mirror: a plane to keep both sides alike, used for the LODs of a mirrored result (their UVs stay)."""
    current = tri_count(obj)
    if current <= target_tris:
        return 0.0
    painted = painted_faces(obj)
    if painted is None or mirror:
        _collapse(obj, target_tris / current, mirror=mirror)
        return 0.0
    area = np.empty(len(painted), np.float32)
    obj.data.polygons.foreach_get("area", area)
    sides = np.empty(len(painted), np.int32)
    obj.data.polygons.foreach_get("loop_total", sides)
    share = float(area[painted].sum() / area.sum())
    painted_tris = int((sides[painted] - 2).sum())
    # How many triangles the painted part keeps in a plain reduction; it gets DETAIL_DENSITY times that,
    # but never more than it has or most of the budget.
    trial = duplicate(obj, "SK_trial")
    _collapse(trial, target_tris / current)
    trial_painted = painted_faces(trial)
    usual = int(trial_painted.sum()) if trial_painted is not None else 0
    bpy.data.objects.remove(trial)
    wanted = min(painted_tris, int(usual * density), int(target_tris * 0.6))
    # Reduce the rest first with the painted part held, then the painted part.
    _collapse(obj, (target_tris - wanted + painted_tris) / current, DETAIL_GROUP, keep_group=True)
    _collapse(obj, target_tris / tri_count(obj), DETAIL_GROUP)
    return share * 100


def quadriflow(obj, target_faces, seed=0):
    activate(obj)
    before = len(obj.data.polygons)
    # Blender refuses meshes with edges shorter than 0.0001 units, so work at a large scale.
    size = max(obj.dimensions) or 1.0
    obj.data.transform(Matrix.Scale(1000.0 / size, 4))
    try:
        status = bpy.ops.object.quadriflow_remesh(
            mode="FACES", target_faces=target_faces, seed=seed,
            use_preserve_sharp=False, use_preserve_boundary=False,
            use_mesh_symmetry=False, smooth_normals=False)
    except RuntimeError as exc:
        raise RemeshError(f"QuadriFlow: {exc}") from exc
    finally:
        obj.data.transform(Matrix.Scale(size / 1000.0, 4))
        obj.data.update()
    if "FINISHED" not in status or len(obj.data.polygons) == before:
        raise RemeshError("QuadriFlow rejected the mesh (usually non-manifold input)")
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", co)
    if not np.isfinite(co).all():
        raise RemeshError("QuadriFlow returned broken coordinates")


def join_to_quads(obj, max_angle=0.7):
    """Pair triangles into quads without moving any vertex, so the shape does not change."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.join_triangles(bm, faces=bm.faces[:], angle_face_threshold=max_angle, angle_shape_threshold=max_angle)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
