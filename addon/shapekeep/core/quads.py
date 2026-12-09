"""Even, all-quad meshes that keep thin parts.

QuadriFlow spreads equal quads over the whole model, so hair strands and fingers thinner than one quad vanish.
Here it works on a distorted copy: thin parts are fattened, and places that went wrong before are enlarged.
The quads are then carried back to the true shape.
"""
import heapq

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import clean, metrics, remesh


REFINE_ROUNDS = 2  # more rounds add faces without repairing more
REFINE_MOST = 60


class Surface:
    """Nearest-point queries that do not jump to the far side of a thin part."""
    def __init__(self, obj):
        mesh = obj.data
        mesh.calc_loop_triangles()
        co = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", co)
        tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        self.tree = BVHTree.FromPolygons(co.reshape(-1, 3).tolist(), tris.reshape(-1, 3).tolist(), all_triangles=True)

    def snap(self, points, normals, reach):
        """Moves every point to the surface that faces the same way. Points without one stay put."""
        out, found = points.copy(), np.zeros(len(points), bool)
        for i, (p, n) in enumerate(zip(points, normals)):
            p, n = Vector(p), Vector(n)
            loc, normal, _, dist = self.tree.find_nearest(p, reach)
            if loc is None:
                continue
            if normal.dot(n) < 0.2:
                same_side = [h for h in self.tree.find_nearest_range(p, min(reach, dist * 3 + reach * 0.1)) if h[1].dot(n) >= 0.2]
                if not same_side:
                    continue
                loc = min(same_side, key=lambda h: h[3])[0]
            out[i], found[i] = loc, True
        return out, found


def _arrays(mesh):
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    edges = np.empty(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    return co.reshape(-1, 3).astype(np.float64), edges.reshape(-1, 2)


def vertex_normals(mesh):
    normals = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertex_normals.foreach_get("vector", normals)
    return normals.reshape(-1, 3).astype(np.float64)


def relax(obj, surface, diagonal, rounds=6, strength=0.5):
    """Even out the quads by sliding vertices along the surface. Vertices on sharp bends move less."""
    mesh = obj.data
    reach = diagonal * 0.01
    for _ in range(rounds):
        co, edges = _arrays(mesh)
        normals = vertex_normals(mesh)
        count = np.maximum(np.bincount(edges.ravel(), minlength=len(co)), 1)
        total, spread = np.zeros_like(co), np.zeros(len(co))
        agree = (normals[edges[:, 0]] * normals[edges[:, 1]]).sum(1)
        for a, b in ((0, 1), (1, 0)):
            np.add.at(total, edges[:, a], co[edges[:, b]])
            np.add.at(spread, edges[:, a], agree)
        move = total / count[:, None] - co
        move -= (move * normals).sum(1)[:, None] * normals
        freedom = np.clip((spread / count - 0.5) * 2, 0.0, 1.0)
        target = co + move * (strength * freedom)[:, None]
        snapped, found = surface.snap(target, normals, reach)
        co[found] = snapped[found]
        mesh.vertices.foreach_set("co", co.astype(np.float32).ravel())
        mesh.update()


def _smooth_field(values, edges, count, rounds):
    degree = np.maximum(np.bincount(edges.ravel(), minlength=count), 1)
    for _ in range(rounds):
        total = np.bincount(edges[:, 0], values[edges[:, 1]], minlength=count) + np.bincount(edges[:, 1], values[edges[:, 0]], minlength=count)
        values = np.maximum(values * 0.5, 0) + total / degree * 0.5
    return values


def _thickness(surface, co, normals, limit):
    """How thick the model is under every vertex, measured straight inwards; limit where it is thicker."""
    out = np.full(len(co), limit)
    for i, (p, n) in enumerate(zip(co, normals)):
        n = Vector(n)
        hit = surface.tree.ray_cast(Vector(p) - n * limit * 1e-3, -n, limit)
        if hit[0] is not None:
            out[i] = hit[3]
    return out


def inflate(base, quad_size, girth=0.9, rounds=20):
    """A copy whose thin parts are fat enough for several quads around them. Same vertices, same order."""
    co, edges = _arrays(base.data)
    normals = vertex_normals(base.data)
    surface = Surface(base)
    radius = quad_size * girth
    thick = _thickness(surface, co, normals, radius * 2)
    grow = np.maximum(radius - thick / 2, 0.0)
    grow = _smooth_field(grow, edges, len(co), rounds)
    fat = remesh.duplicate(base, "SK_fat")
    fat.data.vertices.foreach_set("co", (co + normals * grow[:, None]).astype(np.float32).ravel())
    fat.data.update()
    return fat


def _places(result, fat, base, quad_size, sheet=1.2):
    """For every vertex of result, the spots on base it may belong to, as (position, distance)."""
    mesh = fat.data
    mesh.calc_loop_triangles()
    tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", tris)
    tris = tris.reshape(-1, 3)
    fat_co, _ = _arrays(mesh)
    base_co, _ = _arrays(base.data)
    tree = BVHTree.FromPolygons(fat_co.tolist(), tris.tolist(), all_triangles=True)
    co, _ = _arrays(result.data)
    out = []
    for p, n in zip(co, vertex_normals(result.data)):
        p, n = Vector(p), Vector(n)
        near = tree.find_nearest(p)
        options = [h for h in tree.find_nearest_range(p, near[3] + quad_size * 0.5) if h[1].dot(n) > 0.2] or [near]
        found = []
        for loc, _, index, dist in sorted(options, key=lambda h: h[3]):
            corners = tris[index]
            spot = _carry(loc, fat_co[corners], base_co[corners])
            # Closer spots are the same piece of surface, and the nearest of them is already in the list.
            if all(np.linalg.norm(spot - other) > quad_size * sheet for other, _ in found):
                found.append((spot, dist))
                if len(found) == 12:
                    break
        out.append(found)
    return out


def deflate(result, fat, base, quad_size, rounds=10):
    """Carry result, which lies on fat, over to base. Where fattened parts run through each other several
    spots match, so start from the vertices with only one spot and let the choice spread along the mesh."""
    places = _places(result, fat, base, quad_size)
    co, edges = _arrays(result.data)
    neighbours = [[] for _ in co]
    for a, b in edges.tolist():
        neighbours[a].append(b)
        neighbours[b].append(a)
    now = np.array([p[0][0] for p in places])
    done = np.array([len(p) == 1 for p in places])

    def choose(i, around):
        options = places[i]
        cost = [np.minimum(np.linalg.norm(around - spot, axis=1), quad_size * 8).mean() + dist * 0.5 for spot, dist in options]
        return options[int(np.argmin(cost))][0]

    if not done.any():
        done[int(np.argmin([p[0][1] for p in places]))] = True
    queue = []

    def wake(i):
        ready = sum(done[j] for j in neighbours[i])
        if ready:
            heapq.heappush(queue, (-ready / len(neighbours[i]), len(places[i]), i))

    for i in np.flatnonzero(~done).tolist():
        wake(i)
    while queue:
        _, _, i = heapq.heappop(queue)
        if done[i]:
            continue
        now[i] = choose(i, now[[j for j in neighbours[i] if done[j]]])
        done[i] = True
        for j in neighbours[i]:
            if not done[j]:
                wake(j)
    for _ in range(rounds):
        changed = 0
        for i, options in enumerate(places):
            if len(options) > 1 and neighbours[i]:
                best = choose(i, now[neighbours[i]])
                if np.abs(best - now[i]).max() > 1e-9:
                    now[i], changed = best, changed + 1
        if not changed:
            break
    result.data.vertices.foreach_set("co", now.astype(np.float32).ravel())
    result.data.update()


def fill_holes(obj, sides=12):
    """QuadriFlow can leave pinholes."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    open_edges = [e for e in bm.edges if e.is_boundary]
    if open_edges:
        faces = bmesh.ops.holes_fill(bm, edges=open_edges, sides=sides)["faces"]
        big = [f for f in faces if len(f.verts) > 4]
        if big:
            made = bmesh.ops.triangulate(bm, faces=big)["faces"]
            bmesh.ops.join_triangles(bm, faces=made, angle_face_threshold=1.0, angle_shape_threshold=3.0)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(obj.data)
        obj.data.update()
    bm.free()


def fit(obj, base, diagonal, rounds=3, stiffness=0.05):
    """Place each vertex where the tangent planes of the surface around it meet, so tips and creases are not cut off."""
    base_co, _ = _arrays(base.data)
    base_normals = vertex_normals(base.data)
    mesh = obj.data
    for _ in range(rounds):
        co, _ = _arrays(mesh)
        normals = vertex_normals(mesh)
        faces = [tuple(p.vertices) for p in mesh.polygons]
        tree = BVHTree.FromPolygons(co.tolist(), faces)
        owner = np.full(len(base_co), -1)
        for i, (p, n) in enumerate(zip(base_co, base_normals)):
            loc, normal, index, _ = tree.find_nearest(Vector(p), diagonal * 0.01)
            if loc is None or normal.dot(Vector(n)) < 0.3:
                continue
            corners = list(faces[index])
            owner[i] = corners[int(np.argmin(((co[corners] - p) ** 2).sum(1)))]
        use = owner >= 0
        own, n, p = owner[use], base_normals[use], base_co[use]
        offset = ((p - co[own]) * n).sum(1)
        count = np.bincount(own, minlength=len(co)).astype(np.float64)
        a = np.zeros((len(co), 3, 3))
        b = np.zeros((len(co), 3))
        for r in range(3):
            b[:, r] = np.bincount(own, n[:, r] * offset, minlength=len(co))
            for c in range(3):
                a[:, r, c] = np.bincount(own, n[:, r] * n[:, c], minlength=len(co))
        seen = count > 2
        a[seen] /= count[seen, None, None]
        b[seen] /= count[seen, None]
        a += np.eye(3) * stiffness
        step = np.linalg.solve(a, b[..., None])[..., 0]
        step[~seen] = 0
        longest = np.linalg.norm(step, axis=1)
        step *= np.minimum(1.0, diagonal * 0.004 / np.maximum(longest, 1e-12))[:, None]
        mesh.vertices.foreach_set("co", (co + step).astype(np.float32).ravel())
        mesh.update()


def _carry(point, source, target):
    """The point of triangle target with the same barycentric weights as point has in source."""
    a, b, c = source
    ab, ac, ap = b - a, c - a, np.array(point) - a
    d00, d01, d11, d20, d21 = ab @ ab, ab @ ac, ac @ ac, ap @ ab, ap @ ac
    scale = d00 * d11 - d01 * d01
    if abs(scale) < 1e-24:
        return target.mean(axis=0)
    v, w = (d11 * d20 - d01 * d21) / scale, (d00 * d21 - d01 * d20) / scale
    return target[0] * (1 - v - w) + target[1] * v + target[2] * w


def surface_area(obj):
    areas = np.empty(len(obj.data.polygons), np.float32)
    obj.data.polygons.foreach_get("area", areas)
    return float(areas.sum())


def _snap_bmesh(verts, surface, reach):
    for v in verts:
        v.normal_update()
        hit = surface.tree.find_nearest(v.co, reach)
        if hit[0] is None:
            continue
        if hit[1].dot(v.normal) < 0:
            same = [h for h in surface.tree.find_nearest_range(v.co, reach * 0.5) if h[1].dot(v.normal) > 0.3]
            if not same:
                continue
            hit = min(same, key=lambda h: h[3])
        v.co = hit[0]


def solid_faces(obj, surface, quad_size):
    """Faces on parts several quads thick; the rest are strands and edges where cutting would do harm."""
    centers = np.empty(len(obj.data.polygons) * 3, np.float32)
    obj.data.polygons.foreach_get("center", centers)
    centers = centers.reshape(-1, 3)
    hits = [surface.tree.find_nearest(Vector(p)) for p in centers]
    points, under = np.array([h[0][:] for h in hits]), np.array([h[1][:] for h in hits])
    return _thickness(surface, points, under, quad_size * 4) > quad_size * 3


def _shape_hole(bm, hole, surface, diagonal):
    """Replace one flat hole face by triangles about as large as those around it, lying on the surface."""
    size = hole.calc_perimeter() / len(hole.verts)
    inside, new = set(bmesh.ops.triangulate(bm, faces=[hole], ngon_method="BEAUTY")["faces"]), []
    for _ in range(6):
        big = [f for f in inside if f.calc_area() > size * size * 0.8]
        if not big:
            break
        poked = bmesh.ops.poke(bm, faces=big)
        new += poked["verts"]
        inside = {f for f in inside if f.is_valid} | set(poked["faces"])
        _snap_bmesh(poked["verts"], surface, diagonal * 0.02)
        for _ in range(2):
            flip = [e for e in {e for f in inside for e in f.edges} if len(e.link_faces) == 2 and all(f in inside for f in e.link_faces)]
            turned = bmesh.ops.beautify_fill(bm, faces=list(inside), edges=flip, method="ANGLE")["geom"]
            inside = {f for f in inside if f.is_valid} | {f for f in turned if isinstance(f, bmesh.types.BMFace) and f.is_valid}
            for v in new:
                v.co = sum((e.other_vert(v).co for e in v.link_edges), Vector()) / len(v.link_edges)
            _snap_bmesh(new, surface, diagonal * 0.02)
    return inside


def patch(obj, base, surface, diagonal, quad_size, grow=1):
    """Cut out tangled spots on solid parts, close the holes and shape the new faces after the base.
    Returns the number of faces replaced."""
    solid = solid_faces(obj, surface, quad_size)
    bad = metrics.tangled_faces(base, obj, even=True) & solid
    if not bad.any():
        return 0
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    remove = {bm.faces[i] for i in np.flatnonzero(bad)}
    for _ in range(grow):
        remove |= {f for face in list(remove) for v in face.verts for f in v.link_faces if solid[f.index]}
    before = len(bm.faces)
    bmesh.ops.delete(bm, geom=list(remove), context="FACES")
    # A vertex that touches the hole from two sides would make the rim cross itself.
    for _ in range(6):
        pinched = [v for v in bm.verts if sum(e.is_boundary for e in v.link_edges) > 2]
        if not pinched:
            break
        bmesh.ops.delete(bm, geom=list({f for v in pinched for f in v.link_faces}), context="FACES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    replaced = before - len(bm.faces)
    rim = [e for e in bm.edges if e.is_boundary]
    made = bmesh.ops.holes_fill(bm, edges=rim, sides=0)["faces"] if rim else []
    inside = [f for hole in made for f in _shape_hole(bm, hole, surface, diagonal)]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.join_triangles(bm, faces=inside, angle_face_threshold=0.8, angle_shape_threshold=1.2)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return replaced


def refine(obj, base, surface, diagonal, points, grow=1):
    """Split the faces at the given points in four and lay them on the surface again. Returns the faces added."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(bm)
    chosen = {bm.faces[tree.find_nearest(Vector(p))[2]] for p in points}
    for _ in range(grow):
        chosen |= {f for face in list(chosen) for v in face.verts for f in v.link_faces}
    before, old = len(bm.faces), set(bm.verts)
    bmesh.ops.subdivide_edges(bm, edges=list({e for f in chosen for e in f.edges}), cuts=1, use_grid_fill=True)
    wide = [f for f in bm.faces if len(f.verts) > 4]
    if wide:
        made = bmesh.ops.triangulate(bm, faces=wide)["faces"]
        bmesh.ops.join_triangles(bm, faces=made, angle_face_threshold=0.8, angle_shape_threshold=1.2)
    _snap_bmesh([v for v in bm.verts if v not in old], surface, diagonal * 0.01)
    added = len(bm.faces) - before
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    relax(obj, surface, diagonal, 2, 0.3)
    fit(obj, base, diagonal)
    return added


def usual_size(obj, target_tris):
    """Side of one quad when target_tris / 2 equal quads cover obj."""
    return (surface_area(obj) / (target_tris / 2)) ** 0.5


def magnify(co, places, size, power):
    """Enlarge the space around the given places, like a lens, so more quads land there.
    size and power are one value or one per place. Everything further away only shifts outwards, so nothing folds or overlaps."""
    places = np.array(places, dtype=np.float64).reshape(-1, 3)
    sizes = np.broadcast_to(np.asarray(size, dtype=np.float64), (len(places),))
    powers = np.broadcast_to(np.asarray(power, dtype=np.float64), (len(places),))
    for i in range(len(places)):
        for points in (co, places):
            away = points - places[i].copy()
            far = np.linalg.norm(away, axis=1)
            scale = 1 + (powers[i] - 1) * -np.expm1(-far / sizes[i]) / np.maximum(far / sizes[i], 1e-9)
            points += away * (scale - 1)[:, None]
    return co


def detail_lenses(obj, diagonal, density=remesh.DETAIL_DENSITY, cell=0.06, most=6):
    """Lenses over the areas painted for more detail: [(center, radius, power)], largest first.
    Enlarging by power in each direction gives power squared times as many quads on the surface."""
    painted = remesh.painted_faces(obj)
    if painted is None:
        return []
    centers = np.empty(len(painted) * 3, np.float32)
    obj.data.polygons.foreach_get("center", centers)
    points = centers.reshape(-1, 3)[painted].astype(np.float64)
    _, index, count = np.unique(np.floor(points / (diagonal * cell)).astype(np.int64), axis=0, return_inverse=True, return_counts=True)
    index = index.ravel()
    lenses = []
    for i in np.argsort(-count)[:most]:
        part = points[index == i]
        center = part.mean(axis=0)
        lenses.append((center, max(diagonal * 0.02, float(np.sqrt(((part - center) ** 2).sum(1).mean()))), float(np.sqrt(density))))
    return lenses


def merge_places(places, size, most=8):
    """Join places closer than size, keeping how many were joined: [(center, weight)] from the largest."""
    groups = []
    for p in np.array(places, dtype=np.float64).reshape(-1, 3):
        for g in groups:
            if np.linalg.norm(g[0] / g[1] - p) < size:
                g[0] += p
                g[1] += 1
                break
        else:
            groups.append([p.copy(), 1])
    return [g[0] / g[1] for g in sorted(groups, key=lambda g: -g[1])[:most]]


def even_quads(base, target_tris, diagonal, girth=0.9, places=(), power=2.0, smooth=5, seed=0, lenses=()):
    """QuadriFlow on a copy where thin parts are fattened, and the given places and painted lenses enlarged,
    carried back to base."""
    fat = remesh.duplicate(base, "SK_lens")
    centers = [c for c, _, _ in lenses] + [p for p in places]
    if centers:
        sizes = [r for _, r, _ in lenses] + [diagonal * 0.02] * len(places)
        powers = [p for _, _, p in lenses] + [power] * len(places)
        co, _ = _arrays(fat.data)
        fat.data.vertices.foreach_set("co", magnify(co, centers, sizes, powers).astype(np.float32).ravel())
        fat.data.update()
    lens = fat
    fat = inflate(lens, usual_size(lens, target_tris), girth)
    bpy.data.objects.remove(lens)
    quad_size = usual_size(fat, target_tris)
    request, work, miss = target_tris // 2, None, None
    for _ in range(3):
        candidate = remesh.duplicate(fat, "SK_even_quads")
        try:
            remesh.quadriflow(candidate, request, seed=seed)
        except remesh.RemeshError:
            bpy.data.objects.remove(candidate)
            if work:
                break
            bpy.data.objects.remove(fat)
            raise
        got = remesh.tri_count(candidate)
        off = abs(got - target_tris) / target_tris
        if work is None or off < miss:
            if work:
                bpy.data.objects.remove(work)
            work, miss = candidate, off
        else:
            bpy.data.objects.remove(candidate)
        if miss < 0.1:
            break
        request = int(request * (target_tris / got) ** 0.8)
    deflate(work, fat, base, quad_size)
    bpy.data.objects.remove(fat)
    fill_holes(work)
    surface = Surface(base)
    relax(work, surface, diagonal, smooth, 0.4)
    for grow in (1, 2, 2, 3):
        if not patch(work, base, surface, diagonal, quad_size, grow):
            break
    clean.repair(work, diagonal, hole_sides=0)
    relax(work, surface, diagonal, 2, 0.3)
    fit(work, base, diagonal)
    for _ in range(REFINE_ROUNDS):
        damage, points = metrics.thin_damage(base, work)
        # Widespread damage cannot be repaired locally, and trying would multiply the triangles.
        if not 0 < damage["regions"] <= REFINE_MOST or remesh.tri_count(work) > target_tris * 1.15:
            break
        refine(work, base, surface, diagonal, points)
    return work

