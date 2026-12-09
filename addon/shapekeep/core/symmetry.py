"""Mirror-symmetric topology: the same edge loops on the left and the right.

The model is remeshed as usual; then one half of the result is kept and mirrored, and every vertex is placed
back on the real surface. The loops are symmetric even where the model is not quite, as with a head turned a
little or hair parted on one side: there the vertices follow the real shape.
"""
import bmesh
import bpy
import numpy as np
from mathutils import Vector

from . import metrics, quads, remesh

AXES = "XYZ"
MATCH = 0.003  # of the diagonal: a mirrored point this close to the surface counts as symmetric
SNAP_OVER = 0.0003  # of the diagonal: mirrored vertices further than this from the real surface are moved onto it
MOST_ASYMMETRIC = 0.1  # AUTO uses an axis only when at least 90% of the surface has a mirror image


def find_plane(obj, axis, samples=20_000):
    """Where the mirror plane across axis lies, and the share of the surface that has a mirror image there.
    Tried from the middle of the bounding box and from the origin; each guess is improved from the pairs it finds."""
    a = AXES.index(axis)
    diagonal = metrics.bbox_diagonal(obj)
    points, _ = metrics.sample_surface(obj, samples, seed=11)
    points = points.astype(np.float64)
    tree = metrics._tree(obj)
    best = (0.0, 0.0)
    for start in (metrics.bbox_center(obj)[a], 0.0):
        center = float(start)
        for _ in range(4):
            mirrored = points.copy()
            mirrored[:, a] = 2 * center - points[:, a]
            nearest = np.array([tree.find_nearest(Vector(p))[0] for p in mirrored])
            distance = np.linalg.norm(nearest - mirrored, axis=1)
            pairs = distance < diagonal * 0.01
            if pairs.sum() < samples * 0.05:
                break
            center = float(np.median((points[pairs, a] + nearest[pairs, a]) / 2))
        score = float((distance < diagonal * MATCH).mean())
        if score > best[0]:
            best = (score, center)
    return {"axis": axis, "center": best[1], "symmetric_pct": round(best[0] * 100, 1)}


def choose(obj, wanted):
    """wanted: OFF, AUTO, X, Y or Z. Returns the plane to use or None, and a report."""
    if wanted == "OFF":
        return None, None
    found = [find_plane(obj, axis) for axis in (AXES if wanted == "AUTO" else wanted)]
    plane = max(found, key=lambda p: p["symmetric_pct"])
    report = dict(plane, asked=wanted)
    if wanted == "AUTO" and plane["symmetric_pct"] < (1 - MOST_ASYMMETRIC) * 100:
        report["used"] = False
        return None, report
    report["used"] = True
    return plane, report


def mirror_places(places, plane):
    """Places found wrong on either side, on both sides, since both sides share one half."""
    a = AXES.index(plane["axis"])
    places = np.array(places, dtype=np.float64).reshape(-1, 3)
    other = places.copy()
    other[:, a] = 2 * plane["center"] - places[:, a]
    return list(places) + list(other)


def mirror_weights(obj, plane, name):
    """Detail painted on one side, on both: each vertex takes the larger of its weight and its mirror image's.
    Either half may end up kept, and the painted one must not be lost with the other."""
    group = obj.vertex_groups.get(name)
    if group is None:
        return
    from mathutils.kdtree import KDTree
    a = AXES.index(plane["axis"])
    co, _ = quads._arrays(obj.data)
    weights = np.zeros(len(co))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group == group.index:
                weights[v.index] = g.weight
    if not weights.any():
        return
    tree = KDTree(len(co))
    for i, p in enumerate(co):
        tree.insert(Vector(p), i)
    tree.balance()
    reach = metrics.bbox_diagonal(obj) * 0.005
    mirrored = co.copy()
    mirrored[:, a] = 2 * plane["center"] - co[:, a]
    for i, p in enumerate(mirrored):
        _, j, distance = tree.find(Vector(p))
        if distance < reach and weights[j] > weights[i]:
            group.add([i], float(weights[j]), "REPLACE")


def mirror_lenses(lenses, plane):
    """Detail lenses painted on one side, for the other side too (each half may be the one kept)."""
    a = AXES.index(plane["axis"])
    out = []
    for center, radius, power in lenses:
        if abs(center[a] - plane["center"]) > radius:
            other = np.array(center, dtype=np.float64)
            other[a] = 2 * plane["center"] - other[a]
            out.append((other, radius, power))
    return out


def make(result, base, plane, diagonal, side=1, settle=("snap", "fit")):
    """Keep the half of result on the given side of plane (1 or -1), mirror it, and put it back on the surface of base.
    Relaxing is left out: it evens out reduced triangles that were placed where they cut the error."""
    a, center = AXES.index(plane["axis"]), plane["center"]
    bm = bmesh.new()
    bm.from_mesh(result.data)
    open_before = sum(1 for e in bm.edges if e.is_boundary)
    edge = float(np.median([e.calc_length() for e in bm.edges])) if bm.edges else diagonal * 0.01
    # Vertices close to the plane go onto it, so the cut does not leave slivers next to them.
    for v in bm.verts:
        if abs(v.co[a] - center) < edge * 0.2:
            v.co[a] = center
    point = Vector([center if i == a else 0.0 for i in range(3)])
    normal = Vector([float(side) if i == a else 0.0 for i in range(3)])
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=diagonal * 1e-7,
                           plane_co=point, plane_no=normal, clear_inner=True)
    # Faces that came to lie in the plane would be mirrored onto themselves.
    on_plane = diagonal * 1e-6
    flat = [f for f in bm.faces if all(abs(v.co[a] - center) < on_plane for v in f.verts)]
    bmesh.ops.delete(bm, geom=flat, context="FACES_ONLY")
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    # The mirror joins only vertices near the origin's plane, whatever its matrix, so move the plane there.
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=-point)
    bmesh.ops.mirror(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], merge_dist=diagonal * 1e-6, axis=plane["axis"])
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=point)
    # Faces cut by the plane can have five sides, or be triangles that pair up with their mirror image.
    many = [f for f in bm.faces if len(f.verts) > 4]
    if many:
        bmesh.ops.triangulate(bm, faces=many)
    near = [f for f in bm.faces if len(f.verts) == 3 and any(abs(v.co[a] - center) < diagonal * 1e-6 for v in f.verts)]
    bmesh.ops.join_triangles(bm, faces=near, angle_face_threshold=0.7, angle_shape_threshold=0.7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    broken = sum(1 for e in bm.edges if len(e.link_faces) > 2) + max(0, sum(1 for e in bm.edges if e.is_boundary) - 2 * open_before)
    if broken:
        bm.free()
        raise remesh.RemeshError(f"the mirrored halves do not join cleanly ({broken} edges)")
    bm.to_mesh(result.data)
    bm.free()
    result.data.update()
    # The mirrored half stands where the other side would be if the model were exactly symmetric.
    surface = quads.Surface(base)
    if "snap" in settle:
        # Only mirrored vertices that missed the real surface move: reduced meshes place vertices off the
        # surface on purpose, where they cut the error, and snapping those back would undo it.
        co, _ = quads._arrays(result.data)
        tree = metrics._tree(base)
        gap = np.array([tree.find_nearest(Vector(p))[3] for p in co])
        move = ((co[:, a] - center) * side < -diagonal * 1e-6) & (gap > diagonal * SNAP_OVER)
        snapped, found = surface.snap(co[move], quads.vertex_normals(result.data)[move], diagonal * 0.03)
        index = np.flatnonzero(move)[found]
        co[index] = snapped[found]
        result.data.vertices.foreach_set("co", co.astype(np.float32).ravel())
        result.data.update()
    if "fit" in settle:
        quads.fit(result, base, diagonal)
    return result


def mirrored_share(obj, plane, tolerance):
    """Share of vertices whose mirror image is also a vertex, within tolerance: 1.0 for symmetric topology on a
    symmetric shape. Only for tests and reports."""
    a = AXES.index(plane["axis"])
    co, _ = quads._arrays(obj.data)
    from mathutils.kdtree import KDTree
    tree = KDTree(len(co))
    for i, p in enumerate(co):
        tree.insert(Vector(p), i)
    tree.balance()
    mirrored = co.copy()
    mirrored[:, a] = 2 * plane["center"] - co[:, a]
    return float(np.mean([tree.find(Vector(p))[2] < tolerance for p in mirrored]))
