"""UV unwrapping with few, large islands.

Neighbouring faces are merged into charts while their normals stay inside one cone, so every chart
can be flattened without folding. Fewer charts means sharper textures and fewer split vertices in a game engine.
"""
import heapq
import math

import bpy
import numpy as np

from . import remesh

MAX_CONE = math.radians(80)
ROUNDNESS = 0.5
MAX_STRETCH = 2.0


def _merge_cones(a, b, limit):
    """Smallest cone around two cones, each (axis, half angle)."""
    (ax, aa), (bx, ba) = a, b
    dot = max(-1.0, min(1.0, ax[0] * bx[0] + ax[1] * bx[1] + ax[2] * bx[2]))
    between = math.acos(dot)
    if between + ba <= aa:
        return a
    if between + aa <= ba:
        return b
    half = (between + aa + ba) / 2
    if half >= limit or between < 1e-6:
        return ax, half
    turn, sine = half - aa, math.sin(between)
    wa, wb = math.sin(between - turn) / sine, math.sin(turn) / sine
    return tuple(wa * p + wb * q for p, q in zip(ax, bx)), half


def _adjacency(mesh):
    """Arrays (face, face, length) for every edge shared by exactly two faces."""
    loop_edge = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("edge_index", loop_edge)
    sides = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_total", sides)
    loop_face = np.repeat(np.arange(len(sides)), sides)
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    ends = np.empty(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", ends)
    ends = ends.reshape(-1, 2)
    length = np.linalg.norm(co[ends[:, 0]] - co[ends[:, 1]], axis=1)
    order = np.argsort(loop_edge, kind="stable")
    edge_sorted, face_sorted = loop_edge[order], loop_face[order]
    start = np.searchsorted(edge_sorted, np.arange(len(mesh.edges)))
    paired = np.bincount(loop_edge, minlength=len(mesh.edges)) == 2
    first = start[paired]
    return face_sorted[first], face_sorted[first + 1], length[paired], np.flatnonzero(paired), length, loop_edge, loop_face


def charts(mesh, limit=None, groups=None):
    """Chart number of every face, and the cone axis of every chart.
    limit is the widest cone per face; faces from different groups are never merged."""
    count = len(mesh.polygons)
    normals = np.empty(count * 3, np.float32)
    mesh.polygons.foreach_get("normal", normals)
    areas = np.empty(count, np.float32)
    mesh.polygons.foreach_get("area", areas)
    left, right, shared, _, length, loop_edge, loop_face = _adjacency(mesh)
    limit = [MAX_CONE] * count if limit is None else limit.tolist()
    if groups is not None:
        together = groups[left] == groups[right]
        left, right, shared = left[together], right[together], shared[together]
    cone = [(tuple(n), 0.0) for n in normals.reshape(-1, 3).tolist()]
    area = areas.astype(np.float64).tolist()
    perimeter = np.bincount(loop_face, length[loop_edge], minlength=count).tolist()
    near = [{} for _ in range(count)]
    for a, b, size in zip(left.tolist(), right.tolist(), shared.tolist()):
        if a != b:
            near[a][b] = near[a].get(b, 0.0) + size
            near[b][a] = near[a][b]
    version, parent = [0] * count, list(range(count))

    def offer(a, b):
        widest = min(limit[a], limit[b])
        merged = _merge_cones(cone[a], cone[b], widest)
        if merged[1] > widest:
            return None
        border = perimeter[a] + perimeter[b] - 2 * near[a][b]
        rough = border / (4 * math.sqrt(area[a] + area[b]) + 1e-12)
        return merged[1] / widest + ROUNDNESS * rough, a, b, version[a], version[b]

    heap = [o for a in range(count) for b in near[a] if a < b and (o := offer(a, b))]
    heapq.heapify(heap)
    while heap:
        _, a, b, va, vb = heapq.heappop(heap)
        if version[a] != va or version[b] != vb:
            continue
        if len(near[a]) < len(near[b]):
            a, b = b, a
        cone[a] = _merge_cones(cone[a], cone[b], min(limit[a], limit[b]))
        perimeter[a] += perimeter[b] - 2 * near[a][b]
        area[a] += area[b]
        parent[b] = a
        version[a] += 1
        version[b] = -1
        del near[a][b]
        for c, size in near[b].items():
            if c == a:
                continue
            near[a][c] = near[a].get(c, 0.0) + size
            near[c][a] = near[a][c]
            del near[c][b]
        near[b] = {}
        for c in near[a]:
            o = offer(a, c)
            if o:
                heapq.heappush(heap, o)

    label = np.empty(count, np.int32)
    for face in range(count):
        root = face
        while parent[root] != root:
            root = parent[root]
        parent[face] = root
        label[face] = root
    roots, label = np.unique(label, return_inverse=True)
    return label.ravel(), np.array([cone[r][0] for r in roots])


def _folded(mesh, label, count):
    """Charts where the flattening flipped or badly stretched something."""
    mesh.calc_loop_triangles()
    tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("loops", tris)
    tris = tris.reshape(-1, 3)
    face = np.empty(len(tris), np.int32)
    mesh.loop_triangles.foreach_get("polygon_index", face)
    area = np.empty(len(tris), np.float32)
    mesh.loop_triangles.foreach_get("area", area)
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2).astype(np.float64)
    a, b, c = uv[tris[:, 0]], uv[tris[:, 1]], uv[tris[:, 2]]
    flat = ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]) / 2
    chart = label[face]
    total = np.maximum(np.bincount(chart, area, minlength=count), 1e-20)
    scale = np.bincount(chart, np.abs(flat), minlength=count) / total
    flipped = np.bincount(chart, np.where(flat < 0, area, 0), minlength=count) / total
    ratio = np.sqrt(np.abs(flat) / np.maximum(area * scale[chart], 1e-20))
    off = (ratio > MAX_STRETCH) | (ratio < 1 / MAX_STRETCH)
    stretched = np.bincount(chart, np.where(off, area, 0), minlength=count) / total
    return (flipped > 1e-3) | (stretched > 0.1) | (scale < 1e-12)


def _project(mesh, label, axes, which):
    """Flatten the given charts straight along their cone axis; cannot fold because the cone is narrow."""
    sides = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_total", sides)
    chart = np.repeat(label, sides)
    verts = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", verts)
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)[verts]
    helper = np.where(np.abs(axes[:, 2:3]) < 0.9, [[0.0, 0.0, 1.0]], [[1.0, 0.0, 0.0]])
    right = np.cross(helper, axes)
    right /= np.linalg.norm(right, axis=1)[:, None]
    up = np.cross(axes, right)
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    layer = mesh.uv_layers.active.data
    layer.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)
    use = which[chart]
    uv[use, 0] = (co[use] * right[chart[use]]).sum(1)
    uv[use, 1] = (co[use] * up[chart[use]]).sum(1)
    layer.foreach_set("uv", uv.ravel())


def _overlapping(obj, label, count):
    """Charts with faces that lie on top of each other. Leaves the UVs packed loosely."""
    import bmesh
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=False, scale=True, shape_method="AABB", margin_method="FRACTION", margin=0.001)
    bpy.ops.uv.select_all(action="DESELECT")
    bpy.ops.uv.select_overlap()
    bm = bmesh.from_edit_mesh(obj.data)
    hit = np.fromiter((face.uv_select for face in bm.faces), bool, len(bm.faces))
    bpy.ops.object.mode_set(mode="OBJECT")
    return np.bincount(label, hit, minlength=count) > 0


def _flatten(obj, label):
    mesh = obj.data
    left, right, _, edges, *_ = _adjacency(mesh)
    seam = np.ones(len(mesh.edges), bool)
    seam[edges[label[left] == label[right]]] = False
    mesh.edges.foreach_set("use_seam", seam)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", margin=0.0)
    bpy.ops.object.mode_set(mode="OBJECT")


def unwrap(obj, texture_size):
    """Replaces all UV maps. Returns the number of islands and the share of the texture in use."""
    mesh = obj.data
    while mesh.uv_layers:
        mesh.uv_layers.remove(mesh.uv_layers[0])
    mesh.uv_layers.new(name="UVMap")
    remesh.activate(obj)
    label, axes = charts(mesh)
    limit = np.full(len(mesh.polygons), MAX_CONE)
    for attempt in range(6):
        _flatten(obj, label)
        _project(mesh, label, axes, _folded(mesh, label, len(axes)))
        bad = _overlapping(obj, label, len(axes))
        if not bad.any():
            break
        if attempt == 5:
            break
        # Cut only the charts that overlap themselves into narrower ones.
        limit[bad[label]] *= 0.6
        keep = np.where(bad[label], -1, label)
        split, _ = charts(mesh, limit, label)
        label = np.unique(np.where(keep < 0, split + len(axes), keep), return_inverse=True)[1].ravel()
        normals = np.empty(len(mesh.polygons) * 3, np.float32)
        mesh.polygons.foreach_get("normal", normals)
        normals = normals.reshape(-1, 3).astype(np.float64)
        axes = np.stack([np.bincount(label, normals[:, k]) for k in range(3)], 1)
        axes /= np.maximum(np.linalg.norm(axes, axis=1), 1e-12)[:, None]
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(rotate=True, scale=True, shape_method="CONCAVE", margin_method="FRACTION",
                            margin=4 / max(texture_size, 512))
    bpy.ops.object.mode_set(mode="OBJECT")
    mesh.calc_loop_triangles()
    tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("loops", tris)
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    uv = uv.reshape(-1, 2)[tris.reshape(-1, 3)]
    ab, ac = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    covered = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]).sum() / 2
    return {"islands": len(axes), "coverage_pct": round(float(covered) * 100, 1), "overlapping": int(bad.sum())}
