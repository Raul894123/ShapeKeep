"""Keep shape keys (facial expressions, corrective shapes): each key's movement is read on the original
and carried to the result through the nearest point of the original surface."""
import bpy
import numpy as np
from mathutils import Vector

from . import metrics

PREFIX = "sk_key_"
_stored = {}  # object name -> {"names": [...], "ranges": {...}, "moves": {name: (n, 3) array}}


def capture(meshes):
    """Before the meshes are cleared, transformed and joined: keep every key's movement, in world space, as a
    point attribute, so it stays with its vertices through the join. Returns the key names."""
    names, ranges = [], {}
    for obj in meshes:
        keys = obj.data.shape_keys
        if not keys:
            continue
        reference = keys.reference_key
        basis = _co(reference.data, len(obj.data.vertices))
        linear = np.array(obj.matrix_world.to_3x3(), dtype=np.float64)
        for block in keys.key_blocks:
            if block == reference:
                continue
            if block.name not in names:
                names.append(block.name)
                ranges[block.name] = (block.slider_min, block.slider_max)
            move = (_co(block.data, len(basis)) - basis) @ linear.T
            attribute = obj.data.attributes.new(PREFIX + str(names.index(block.name)), "FLOAT_VECTOR", "POINT")
            attribute.data.foreach_set("vector", move.astype(np.float32).ravel())
    return names, ranges


def collect(obj, names, ranges):
    """After the join: move the attributes into memory and off the mesh."""
    moves = {}
    for i, name in enumerate(names):
        attribute = obj.data.attributes.get(PREFIX + str(i))
        if attribute is None:
            continue
        values = np.empty(len(obj.data.vertices) * 3, np.float32)
        attribute.data.foreach_get("vector", values)
        obj.data.attributes.remove(attribute)
        moves[name] = values.reshape(-1, 3)
    if moves:
        _stored[obj.name] = {"names": [n for n in names if n in moves], "ranges": ranges, "moves": moves}


def stored(obj):
    return _stored.get(obj.name)


def _co(data, count):
    co = np.empty(count * 3, np.float32)
    data.foreach_get("co", co)
    return co.reshape(-1, 3).astype(np.float64)


def _anchors(original, result):
    """For each result vertex: the original triangle under it and the barycentric weights of the point there.
    The nearest point is not used when it faces the other way, as on a closed mouth or eyelid, where the
    nearest surface belongs to the other lip; a ray along the vertex normal finds the right one."""
    tree = metrics._tree(original)
    co, tris = metrics._geometry(original)
    co = co.astype(np.float64)
    tri_normals = np.cross(co[tris[:, 1]] - co[tris[:, 0]], co[tris[:, 2]] - co[tris[:, 0]])
    tri_normals /= np.maximum(np.linalg.norm(tri_normals, axis=1), 1e-30)[:, None]
    mesh = result.data
    points = _co(mesh.vertices, len(mesh.vertices))
    normals = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("normal", normals)
    normals = normals.reshape(-1, 3)
    found = np.empty(len(points), np.int64)
    where = np.empty_like(points)
    for i, (p, n) in enumerate(zip(points, normals)):
        location, _, index, distance = tree.find_nearest(Vector(p))
        if index is None:
            found[i], where[i] = 0, co[tris[0, 0]]
            continue
        if tri_normals[index] @ n < 0.2:
            reach = distance * 3 + 1e-9
            for direction in (-n, n):
                hit, _, hit_index, hit_distance = tree.ray_cast(Vector(p), Vector(direction), reach)
                if hit is not None and tri_normals[hit_index] @ n > 0.2:
                    location, index, reach = hit, hit_index, hit_distance
        found[i], where[i] = index, location
    a, b, c = (co[tris[found, k]] for k in range(3))
    v0, v1, v2 = b - a, c - a, where - a
    d00, d01, d11 = (v0 * v0).sum(1), (v0 * v1).sum(1), (v1 * v1).sum(1)
    d20, d21 = (v2 * v0).sum(1), (v2 * v1).sum(1)
    denominator = np.where(np.abs(d00 * d11 - d01 * d01) < 1e-30, 1e-30, d00 * d11 - d01 * d01)
    w1 = np.clip((d11 * d20 - d01 * d21) / denominator, 0, 1)
    w2 = np.clip((d00 * d21 - d01 * d20) / denominator, 0, 1 - w1)
    weights = np.stack([1 - w1 - w2, w1, w2], axis=1)
    return tris[found], weights


def transfer(original, results):
    """Give every result the shape keys stored for original. Returns a report, or None when there are none."""
    keys = stored(original)
    if not keys:
        return None
    for result in results:
        corners, weights = _anchors(original, result)
        basis = _co(result.data.vertices, len(result.data.vertices))
        if result.data.shape_keys is None:
            result.shape_key_add(name="Basis", from_mix=False)
        for name in keys["names"]:
            move = (keys["moves"][name][corners] * weights[:, :, None]).sum(1)
            block = result.shape_key_add(name=name, from_mix=False)
            block.data.foreach_set("co", (basis + move).astype(np.float32).ravel())
            block.slider_min, block.slider_max = keys["ranges"][name]
            block.value = 0.0
    return {"keys": len(keys["names"])}


def check(original, result, compare, most=3):
    """Apply the keys that move the most, one at a time, on both, and measure how far the result's shape is
    from the original's. Returns the worst."""
    keys = stored(original)
    biggest = sorted(keys["names"], key=lambda n: -float(np.abs(keys["moves"][n]).max()))[:most]
    co = _co(original.data.vertices, len(original.data.vertices))
    worst = {"worst_p95": 0.0, "worst_region": 0.0, "key": None}
    for name in biggest:
        moved = original.data.copy()
        moved.vertices.foreach_set("co", (co + keys["moves"][name]).astype(np.float32).ravel())
        moved.update()
        a = bpy.data.objects.new("SK_key_a", moved)
        b = bpy.data.objects.new("SK_key_b", result.data.copy())
        bpy.context.collection.objects.link(a)
        bpy.context.collection.objects.link(b)
        shaped = _co(b.data.shape_keys.key_blocks[name].data, len(b.data.vertices))
        b.shape_key_clear()
        b.data.vertices.foreach_set("co", shaped.astype(np.float32).ravel())
        b.data.update()
        try:
            shape = compare(a, b, 20_000)
        finally:
            for obj in (a, b):
                data = obj.data
                bpy.data.objects.remove(obj)
                bpy.data.meshes.remove(data)
        if shape["worst_region"]["mean"] >= worst["worst_region"]:
            worst = {"worst_p95": shape["worst_p95"], "worst_region": shape["worst_region"]["mean"], "key": name}
    return worst
