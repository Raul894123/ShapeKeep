"""Two-sided shape comparison between an original mesh and its remeshed result.

Distances are fractions of the original's bounding-box diagonal, so 0.01 means 1%.
"""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

LOST_THRESHOLD = 0.01
REGION_SIZE = 0.015
REGION_MIN_SAMPLES = 8
REGION_LIMIT = 0.003
STRETCHED = 10.0
MAX_PLACES = 40
THIN_CELL = 0.0075
THIN_PART = 0.1
THIN_FLOOR = 0.0006
THIN_SHARE = 0.25
THIN_MIN_HITS = 4


def _geometry(obj):
    mesh = obj.data
    mesh.calc_loop_triangles()
    co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", co)
    tris = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tris)
    return co.reshape(-1, 3), tris.reshape(-1, 3)


def bbox_diagonal(obj):
    co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    return float(np.linalg.norm(co.max(axis=0) - co.min(axis=0)))


def bbox_center(obj):
    """From the mesh itself: obj.bound_box is stale until the next depsgraph update."""
    co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    return Vector((co.max(axis=0) + co.min(axis=0)) / 2)


def sample_surface(obj, count, seed=0):
    """Area-weighted random points on the surface, with face normals (object space)."""
    co, tris = _geometry(obj)
    a = co[tris[:, 0]]
    ab = co[tris[:, 1]] - a
    ac = co[tris[:, 2]] - a
    cross = np.cross(ab, ac)
    length = np.linalg.norm(cross, axis=1)
    cdf = np.cumsum(length, dtype=np.float64)
    rng = np.random.default_rng(seed)
    pick = np.searchsorted(cdf, rng.random(count) * cdf[-1])
    pick = np.minimum(pick, len(tris) - 1)
    u, v = rng.random((2, count, 1), dtype=np.float32)
    flip = (u + v) > 1.0
    u, v = np.where(flip, 1 - u, u), np.where(flip, 1 - v, v)
    points = a[pick] + u * ab[pick] + v * ac[pick]
    normals = cross[pick] / np.maximum(length[pick], 1e-20)[:, None]
    return points, normals


def _distances(points, normals, target, to_target):
    tree = _tree(target)
    dist = np.empty(len(points), dtype=np.float64)
    angle = np.empty(len(points), dtype=np.float64)
    normal_matrix = to_target.to_3x3().inverted_safe().transposed()
    scale = to_target.median_scale or 1.0
    for i, (p, n) in enumerate(zip(points, normals)):
        q = to_target @ Vector(p)
        loc, hit_normal, _, _ = tree.find_nearest(q)
        if loc is None:
            dist[i], angle[i] = np.inf, 90.0
            continue
        dist[i] = (loc - q).length / scale
        # Unsigned: generated meshes often have flipped faces.
        dot = abs((normal_matrix @ Vector(n)).normalized().dot(hit_normal))
        angle[i] = np.degrees(np.arccos(min(1.0, dot)))
    return dist, angle


def _summary(dist, angle):
    return {
        "mean": float(dist.mean()),
        "p95": float(np.percentile(dist, 95)),
        "max": float(dist.max()),
        "lost_pct": float((dist > LOST_THRESHOLD).mean() * 100),
        "normal_deg": float(angle.mean()),
    }


def _worst_regions(points, dist, angle, diag):
    """Whole-model statistics hide a melted hand on a full figure, so judge small cubes one by one.
    Returns the cube with the largest mean distance and the one with the largest mean normal error."""
    cells = np.floor(points / (diag * REGION_SIZE)).astype(np.int64)
    _, index, count = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
    index = index.ravel()
    mean_dist = np.bincount(index, dist) / count
    mean_angle = np.bincount(index, angle) / count
    valid = count >= REGION_MIN_SAMPLES
    if not valid.any():
        valid[:] = True

    def describe(score):
        worst = int(np.argmax(np.where(valid, score, -1.0)))
        center = points[index == worst].mean(axis=0)
        return {"mean": float(mean_dist[worst]), "normal_deg": float(mean_angle[worst]), "center": [float(c) for c in center]}
    bad = np.flatnonzero(valid & (mean_dist > REGION_LIMIT))
    bad = bad[np.argsort(-mean_dist[bad])][:MAX_PLACES]
    return describe(mean_dist), describe(mean_angle), [points[index == i].mean(axis=0).tolist() for i in bad]


def filled_gaps(original, result, samples=40000, seed=2, widest=0.02, narrowest=0.0005):
    """Find narrow gaps in the original (between fingers, straps, fins) and check they are still empty.

    Fused parts move the surface by only half a gap, so distances cannot tell them from a coarse mesh.
    Needs consistent outward normals on both meshes, and both in the same space.
    """
    diag = bbox_diagonal(original)
    points, normals = sample_surface(original, samples, seed)
    source, made = _tree(original), _tree(result)
    middles, filled = [], []
    for p, n in zip(points, normals):
        p, n = Vector(p), Vector(n)
        loc, hit_normal, _, _ = source.ray_cast(p + n * diag * 1e-5, n, diag * widest)
        if loc is None or hit_normal.dot(n) > -0.5 or (loc - p).length < diag * narrowest:
            continue
        middle = (p + loc) / 2
        near, near_normal, _, _ = made.find_nearest(middle)
        middles.append(middle[:])
        filled.append(near is not None and (middle - near).dot(near_normal) < 0)
    report = {"gap_samples": len(middles), "filled_pct": 0.0, "filled_regions": 0, "center": None, "places": []}
    if not middles:
        return report
    middles, filled = np.array(middles), np.array(filled, dtype=np.float64)
    cells = np.floor(middles / (diag * REGION_SIZE)).astype(np.int64)
    _, index, count = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
    index = index.ravel()
    share = np.bincount(index, filled) / count
    closed = (count >= 5) & (share > 0.5)
    report.update(filled_pct=float(filled.mean() * 100), filled_regions=int(closed.sum()))
    if closed.any():
        worst = int(np.argmax(np.where(closed, count * share, -1)))
        report["center"] = [float(c) for c in middles[index == worst].mean(axis=0)]
        report["places"] = [middles[index == i].mean(axis=0).tolist() for i in np.flatnonzero(closed)[:MAX_PLACES]]
    return report


_trees = {}


def _tree(obj):
    """A search tree of the mesh as it is now. Blender's own object queries crash on a mesh changed since the
    last scene update, or after a bake that kept its render data, so these are built from the mesh itself.
    The last few are kept while the mesh is unchanged: the original is searched many times."""
    co, tris = _geometry(obj)
    key = (obj.as_pointer(), len(co), len(tris), co[::max(1, len(co) // 997)].tobytes())
    if key not in _trees:
        if len(_trees) >= 4:
            del _trees[next(iter(_trees))]
        _trees[key] = BVHTree.FromPolygons(co.tolist(), tris.tolist(), all_triangles=True)
    return _trees[key]


def thin_damage(original, result, samples=120_000, seed=3, share=THIN_SHARE, floor=THIN_FLOOR, part=THIN_PART):
    """Places where the surface moved by a visible part of the thickness of what it belongs to.

    A fingertip can lose a quarter of itself while moving less than a thousandth of the figure's height, so limits
    tied to the size of the model miss it. Both directions: what was cut off and what sticks out.
    Needs outward normals on the original, and both meshes in the same space.
    Returns the report and every damaged point."""
    diag = bbox_diagonal(original)
    thickest = diag * 0.04
    source, made = _tree(original), _tree(result)
    places, spots_hit, flagged, total = [], [], 0, 0
    for backward in (False, True):
        points, normals = sample_surface(result if backward else original, samples // 2, seed + backward)
        bad = np.zeros(len(points), bool)
        for i, (p, n) in enumerate(zip(points, normals)):
            p, n = Vector(p), Vector(n)
            loc, normal, _, dist = (source if backward else made).find_nearest(p)
            if loc is None or dist < diag * floor:
                bad[i] = loc is None
                continue
            if backward:
                p, n = loc, normal
            hit = source.ray_cast(p - n * diag * 1e-5, -n, thickest)
            bad[i] = dist > part * (hit[3] if hit[0] is not None else thickest)
        cells = np.floor(points / (diag * THIN_CELL)).astype(np.int64)
        _, index, count = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
        index = index.ravel()
        hits = np.bincount(index, bad)
        spots = np.flatnonzero((hits >= THIN_MIN_HITS) & (hits > count * share))
        places += [(hits[i], points[(index == i) & bad].mean(axis=0).tolist()) for i in spots]
        spots_hit.append(points[np.isin(index, spots) & bad])
        flagged, total = flagged + int(bad.sum()), total + len(bad)
    places.sort(key=lambda p: -p[0])
    report = {"regions": len(places), "area_pct": flagged / total * 100, "places": [p for _, p in places[:MAX_PLACES]]}
    return report, np.concatenate(spots_hit)


def tangled_faces(original, result, even=False):
    """One flag per face of result: it lies on the surface upside down, so the mesh doubles back on itself.
    Distances cannot see this. Needs outward normals on both meshes, and both in the same space.
    even also flags faces many times longer than wide; only for meshes meant to have even faces."""
    mesh = result.data
    count = len(mesh.polygons)
    centers, normals = np.empty(count * 3, np.float32), np.empty(count * 3, np.float32)
    mesh.polygons.foreach_get("center", centers)
    mesh.polygons.foreach_get("normal", normals)
    bad = np.zeros(count, bool)
    source = _tree(original)
    for i, (p, n) in enumerate(zip(centers.reshape(-1, 3), normals.reshape(-1, 3))):
        loc, normal, _, _ = source.find_nearest(Vector(p))
        bad[i] = loc is not None and normal.dot(Vector(n)) < -0.3
    if even and count:
        ends = np.empty(len(mesh.edges) * 2, np.int32)
        mesh.edges.foreach_get("vertices", ends)
        co = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", co)
        length = np.linalg.norm(np.diff(co.reshape(-1, 3)[ends.reshape(-1, 2)], axis=1)[:, 0], axis=1)
        loop_edge, start = np.empty(len(mesh.loops), np.int32), np.empty(count, np.int32)
        mesh.loops.foreach_get("edge_index", loop_edge)
        mesh.polygons.foreach_get("loop_start", start)
        sides = length[loop_edge]
        bad |= np.maximum.reduceat(sides, start) > np.minimum.reduceat(sides, start) * STRETCHED
    return bad


def folds(original, result, solid=None):
    """Share of the surface that is tangled. solid flags the faces of an even mesh on thick parts: there the
    check is strict, while in the thin parts (hair) a few folded faces do not show and are counted apart."""
    diag = bbox_diagonal(original)
    mesh = result.data
    bad = tangled_faces(original, result, even=solid is not None)
    thin = np.zeros(len(bad), bool)
    if solid is not None:
        thin = tangled_faces(original, result) & ~solid
        bad &= solid
    centers, areas = np.empty(len(bad) * 3, np.float32), np.empty(len(bad), np.float32)
    mesh.polygons.foreach_get("center", centers)
    mesh.polygons.foreach_get("area", areas)
    total = max(areas.sum(), 1e-20)
    centers = centers.reshape(-1, 3)[bad | thin]
    report = {"area_pct": float(areas[bad].sum() / total * 100), "thin_pct": float(areas[thin].sum() / total * 100), "places": []}
    if len(centers):
        cells = np.floor(centers / (diag * REGION_SIZE)).astype(np.int64)
        _, index, size = np.unique(cells, axis=0, return_inverse=True, return_counts=True)
        index = index.ravel()
        report["places"] = [centers[index == i].mean(axis=0).tolist() for i in np.argsort(-size)[:MAX_PLACES]]
    return report


def topology(obj):
    mesh = obj.data
    sides = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get("loop_total", sides)
    loop_edges = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.loops.foreach_get("edge_index", loop_edges)
    uses = np.bincount(loop_edges, minlength=len(mesh.edges))
    return {
        "verts": len(mesh.vertices),
        "faces": len(mesh.polygons),
        "tris": int((sides - 2).sum()),
        "quad_pct": float((sides == 4).mean() * 100) if len(sides) else 0.0,
        "open_edges": int((uses == 1).sum()),
        "nonmanifold_edges": int((uses > 2).sum()),
    }


def compare(original, result, samples=40000, seed=0):
    """original_to_result catches parts that vanished or fused;
    result_to_original catches geometry that was invented."""
    diag = bbox_diagonal(original)
    to_result = result.matrix_world.inverted() @ original.matrix_world
    to_original = original.matrix_world.inverted() @ result.matrix_world

    pts, nrm = sample_surface(original, samples, seed)
    d, a = _distances(pts, nrm, result, to_result)
    forward = _summary(d / diag, a)
    regions = [_worst_regions(pts, d / diag, a, diag)]

    pts, nrm = sample_surface(result, samples, seed + 1)
    d, a = _distances(pts, nrm, original, to_original)
    backward = _summary(d / diag, a)
    regions.append(_worst_regions(pts, d / diag, a, diag))
    return {
        "original_to_result": forward,
        "result_to_original": backward,
        "worst_p95": max(forward["p95"], backward["p95"]),
        "worst_max": max(forward["max"], backward["max"]),
        "worst_region": max((r[0] for r in regions), key=lambda r: r["mean"]),
        "worst_region_normals": max((r[1] for r in regions), key=lambda r: r["normal_deg"]),
        "bad_places": regions[0][2] + regions[1][2],
        "topology": topology(result),
    }
