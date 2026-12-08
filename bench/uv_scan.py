"""UV coverage, island count and stretch for several unwrap recipes. blender -b --python uv_scan.py -- result.glb ..."""
import sys, os, time, math, numpy as np, bpy, bmesh
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, metrics, remesh, clean
def islands(o):
    bm = bmesh.new(); bm.from_mesh(o.data); uv = bm.loops.layers.uv.active; seen = set(); n = 0
    for f in bm.faces:
        if f in seen: continue
        n += 1; st = [f]; seen.add(f)
        while st:
            g = st.pop()
            for l in g.loops:
                m = l.link_loop_radial_next
                if m is l or m.face in seen: continue
                if (l[uv].uv - m.link_loop_next[uv].uv).length < 1e-5 and (l.link_loop_next[uv].uv - m[uv].uv).length < 1e-5: seen.add(m.face); st.append(m.face)
    bm.free(); return n
def stats(o):
    m = o.data; m.calc_loop_triangles(); t = np.empty(len(m.loop_triangles) * 3, np.int32); m.loop_triangles.foreach_get("loops", t); t = t.reshape(-1, 3)
    uv = np.empty(len(m.loops) * 2, np.float32); m.uv_layers.active.data.foreach_get("uv", uv); uv = uv.reshape(-1, 2)
    a, b, c = uv[t[:, 0]], uv[t[:, 1]], uv[t[:, 2]]; s = ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0]) / 2
    co, tr = metrics._geometry(o); A = np.linalg.norm(np.cross(co[tr[:, 1]] - co[tr[:, 0]], co[tr[:, 2]] - co[tr[:, 0]]), axis=1) / 2
    ok = A > 1e-12; r = np.sqrt(np.abs(s[ok]) / A[ok]); w = A[ok] / A[ok].sum(); med = np.average(r, weights=w)
    return f"coverage {np.abs(s).sum()*100:.1f}% flipped {((s<0)&(np.abs(s)>1e-9)).mean()*100:.2f}% density cv {np.sqrt(np.average((r/med-1)**2,weights=w)):.2f}"
def edit(f):
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT"); bpy.ops.uv.select_all(action="SELECT"); f(); bpy.ops.object.mode_set(mode="OBJECT")
M = 4 / 2048
def smart(): bpy.ops.uv.smart_project(angle_limit=1.15, margin_method="FRACTION", island_margin=M)
def pack(**k): bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=M, **k)
def smart_concave(): smart(); bpy.ops.uv.average_islands_scale(); pack(shape_method="CONCAVE")
def smart_wide(): bpy.ops.uv.smart_project(angle_limit=1.4, margin_method="FRACTION", island_margin=M); bpy.ops.uv.average_islands_scale(); pack(shape_method="CONCAVE")
def seams(method, deg):
    def f():
        bpy.ops.mesh.select_all(action="DESELECT"); bpy.ops.mesh.select_mode(type="EDGE"); bpy.ops.mesh.edges_select_sharp(sharpness=math.radians(deg)); bpy.ops.mesh.mark_seam(clear=False)
        bpy.ops.mesh.select_all(action="SELECT"); bpy.ops.uv.unwrap(method=method, margin_method="FRACTION", margin=M); bpy.ops.uv.average_islands_scale(); pack(shape_method="CONCAVE")
    return f
V = {"smart (now)": smart, "smart+concave": smart_concave, "smart 80deg+concave": smart_wide, "sharp60+CONFORMAL": seams("CONFORMAL", 60)}
from shapekeep.core import unwrap
def overlap(o):
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT"); bpy.ops.uv.select_all(action="DESELECT"); bpy.ops.uv.select_overlap()
    bm = bmesh.from_edit_mesh(o.data); l = bm.loops.layers.uv.active; n = sum(f.uv_select if hasattr(f, "uv_select") else all(x[l].select for x in f.loops) for f in bm.faces); bpy.ops.object.mode_set(mode="OBJECT"); return n
only = "charts" in sys.argv
for path in [x for x in sys.argv[sys.argv.index("--") + 1:] if x != "charts"]:
    bpy.ops.wm.read_factory_settings(use_empty=True); o, _ = files.load(os.path.abspath(path)); clean.weld(o, metrics.bbox_diagonal(o) * 1e-6)
    for e in ("smart", "concave"):
        while o.data.uv_layers: o.data.uv_layers.remove(o.data.uv_layers[0])
        o.data.uv_layers.new(name="UVMap"); remesh.activate(o); edit(smart if e == "smart" else smart_concave); print("UV", e, "overlap faces", overlap(o))
    for cone, rnd in [(75, .35), (80, .5)]:
        unwrap.MAX_CONE = math.radians(cone); unwrap.ROUNDNESS = rnd; t = time.time(); r = unwrap.unwrap(o, 2048); t = time.time() - t
        print("UV", os.path.basename(path), "charts", cone, rnd, r, stats(o), "real islands", islands(o), "overlap faces", overlap(o), f"{t:.1f}s", flush=True)
