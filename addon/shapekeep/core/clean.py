"""Repairs that make a generated mesh safe to remesh. Edits the object it is given."""
import bmesh
import bpy
from mathutils import Vector

from . import remesh

MAX_PASSES = 8


def weld(obj, distance):
    """Importers split vertices along UV seams; decimating without welding tears the mesh there."""
    before = len(obj.data.vertices)
    mod = obj.modifiers.new("Weld", "WELD")
    mod.merge_threshold = distance
    remesh.activate(obj)
    bpy.ops.object.modifier_apply(modifier=mod.name)
    return before - len(obj.data.vertices)


def _components(bm):
    seen = set()
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        stack, part = [start], []
        while stack:
            face = stack.pop()
            part.append(face)
            for edge in face.edges:
                for other in edge.link_faces:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
        yield part


def _extent(faces):
    cos = [v.co for f in faces for v in f.verts]
    lo = Vector(min(c[i] for c in cos) for i in range(3))
    hi = Vector(max(c[i] for c in cos) for i in range(3))
    return (hi - lo).length


def _remove_specks(bm, min_extent):
    """Returns (count, share of the surface in percent)."""
    specks = [p for p in _components(bm) if _extent(p) < min_extent]
    faces = [f for p in specks for f in p]
    total = sum(f.calc_area() for f in bm.faces) or 1.0
    share = sum(f.calc_area() for f in faces) / total * 100
    bmesh.ops.delete(bm, geom=faces, context="FACES")
    return len(specks), share


def _bad_faces(bm):
    """Faces to drop so that every edge has at most two faces and every vertex one fan."""
    bad = set()
    for edge in bm.edges:
        if len(edge.link_faces) > 2:
            fins = [f for f in edge.link_faces if any(len(e.link_faces) == 1 for e in f.edges)]
            bad.update(fins or edge.link_faces)
    if not bad:
        for vert in bm.verts:
            if vert.link_faces and not vert.is_manifold:
                boundary = sum(len(e.link_faces) == 1 for e in vert.link_edges)
                fan = _fan(vert)
                if len(fan) < len(vert.link_faces) or boundary > 2:
                    bad.update(vert.link_faces)
    return bad


def _fan(vert):
    """Faces around vert reachable from the first one through shared edges."""
    seen, stack = {vert.link_faces[0]}, [vert.link_faces[0]]
    while stack:
        for edge in stack.pop().edges:
            if vert in edge.verts:
                for other in edge.link_faces:
                    if other not in seen:
                        seen.add(other)
                        stack.append(other)
    return seen


def defects(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    out = {
        "over_shared_edges": sum(len(e.link_faces) > 2 for e in bm.edges),
        "open_edges": sum(len(e.link_faces) == 1 for e in bm.edges),
        "loose_edges": sum(not e.link_faces for e in bm.edges),
        "flipped_edges": sum(len(e.link_faces) == 2 and not e.is_contiguous for e in bm.edges),
        "zero_edges": sum(e.calc_length() == 0.0 for e in bm.edges),
        "zero_faces": sum(f.calc_area() == 0.0 for f in bm.faces),
        "pinched_verts": sum(bool(v.link_faces) and len(_fan(v)) < len(v.link_faces) for v in bm.verts),
    }
    bm.free()
    return out


def _fan_fill(bm, most_sides):
    """Close simple holes that holes_fill skips, with a fan around a new vertex. Returns the number of faces."""
    made, used = 0, set()
    for start in [e for e in bm.edges if e.is_boundary]:
        if start in used:
            continue
        loop = start.link_loops[0]
        first, vert, edge, rim = loop.vert, loop.link_loop_next.vert, start, [(loop.link_loop_next.vert, loop.vert)]
        used.add(start)
        while vert is not first:
            onward = [e for e in vert.link_edges if e.is_boundary and e is not edge]
            if len(onward) != 1 or onward[0] in used:
                break
            edge = onward[0]
            used.add(edge)
            rim.append((edge.other_vert(vert), vert))
            vert = edge.other_vert(vert)
        if vert is not first or len(rim) < 3 or (most_sides and len(rim) > most_sides):
            continue
        center = bm.verts.new(sum((a.co for a, _ in rim), Vector()) / len(rim))
        for a, b in rim:  # against the direction of the face on the other side, so normals agree
            bm.faces.new((a, b, center))
        made += len(rim)
    return made


def repair(obj, diagonal, speck_size=0.015, hole_sides=64):
    """Returns what was changed. Holes with more than hole_sides edges are left open on purpose."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    specks, speck_share = _remove_specks(bm, diagonal * speck_size)
    report = {"specks_removed": specks, "speck_surface_pct": speck_share, "bad_faces_removed": 0, "hole_faces_added": 0}
    for _ in range(MAX_PASSES):
        bmesh.ops.dissolve_degenerate(bm, dist=diagonal * 1e-6, edges=bm.edges[:])
        bad = _bad_faces(bm)
        report["bad_faces_removed"] += len(bad)
        bmesh.ops.delete(bm, geom=list(bad), context="FACES")
        bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_edges], context="VERTS")
        open_edges = [e for e in bm.edges if e.is_boundary]
        filled = bmesh.ops.holes_fill(bm, edges=open_edges, sides=hole_sides)["faces"] if open_edges else []
        report["hole_faces_added"] += len(filled)
        # A fan around a new centre adds no edge between old vertices, so it cannot clash with faces already there.
        wide = [f for f in filled if len(f.verts) > 4]
        if wide:
            bmesh.ops.poke(bm, faces=wide)
        fanned = 0 if bad or filled else _fan_fill(bm, hole_sides)
        report["hole_faces_added"] += fanned
        if not bad and not filled and not fanned:
            break
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return report
