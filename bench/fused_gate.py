"""Does the gate reject a result whose fingers were melted together on purpose?"""
import bpy, sys, os, bmesh
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import pipeline, preview, remesh, metrics
src = next(o for o in bpy.data.objects if o.type == "MESH"); d = metrics.bbox_diagonal(src); L = pipeline.Limits()
def crop(o):
    c = remesh.duplicate(o, "crop"); bm = bmesh.new(); bm.from_mesh(c.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.x < 0.6], context="VERTS"); bm.to_mesh(c.data); bm.free(); return c
def show(tag, o):
    import time; t = time.time(); g = metrics.filled_gaps(src, o); print(f"GAPS {tag:26} {g} {time.time()-t:.1f}s")
    s = metrics.compare(src, o); f, b = s["original_to_result"], s["result_to_original"]; w = s.get("worst_region")
    print(f"GATE {tag:26} passed={L.passed(s)} p95={s['worst_p95']*100:.3f}% max={s['worst_max']*100:.2f}% lost={f['lost_pct']:.2f}% " + f"| region dist={w['mean']*100:.3f}% at {[round(x, 2) for x in w['center']]} | region normal={s['worst_region_normals']['normal_deg']:.0f} at {[round(x, 2) for x in s['worst_region_normals']['center']]}")
good = remesh.duplicate(src, "good"); remesh.decimate(good, 10000); show("good (decimated)", good)
for k in (5000, 3000):
    g = remesh.duplicate(src, "g"); remesh.decimate(g, k); show(f"good {k}", g)
# Melt: grow the hand outward, merge with voxels, shrink back. Only gaps between fingers change.
def melt(grow):
    m = remesh.duplicate(src, "melt"); g = m.vertex_groups.new(name="h"); g.add([v.index for v in m.data.vertices if abs(v.co.x) > 0.66], 1, "REPLACE")
    for sign in (1, -1):
        x = m.modifiers.new("d", "DISPLACE"); x.strength = grow * sign; x.mid_level = 0; x.vertex_group = "h" if sign == 1 else ""
        if sign == 1:
            remesh.activate(m); bpy.ops.object.modifier_apply(modifier=x.name); remesh.voxel(m, 0.002)
            m.vertex_groups.clear(); g = m.vertex_groups.new(name="h"); g.add([v.index for v in m.data.vertices if abs(v.co.x) > 0.66], 1, "REPLACE"); 
        else: x.vertex_group = "h"; remesh.activate(m); bpy.ops.object.modifier_apply(modifier=x.name)
    remesh.decimate(m, 10000); return m
a = melt(0.004); show("fingers melted", a)
def shrink(k):
    c = remesh.duplicate(src, "short")
    for v in c.data.vertices:
        if v.co.x > 0.72: v.co.x = 0.72 + (v.co.x - 0.72) * k
    remesh.decimate(c, 10000); return c
b = shrink(0.75); show("one hand: fingers 25% short", b)
n = remesh.duplicate(src, "nose")
for v in n.data.vertices:
    if v.co.z > 1.64 and v.co.y < -0.1: v.co.y = -0.1
remesh.decimate(n, 10000); show("nose flattened", n)
preview.render([crop(src), crop(good), crop(a), crop(b)], os.path.join(HERE, "out", "gate.png"), width=480, height=480, direction=(0.0, -0.25, 1.0))
