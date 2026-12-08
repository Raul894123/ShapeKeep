"""Try quad strategies on a cached base. blender -b --python quad_try.py -- model.glb target variant..."""
import sys, os, time, numpy as np, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, metrics, remesh, clean, pipeline, quads
a = sys.argv[sys.argv.index("--") + 1:]; path = os.path.abspath(a[0]); T = int(a[1])
cache = os.path.splitext(path)[0] + f"_base{200000}.blend"
bpy.ops.wm.read_factory_settings(use_empty=True)
if not os.path.exists(cache):
    o, _ = files.load(path); d = metrics.bbox_diagonal(o); clean.weld(o, d * 1e-6); remesh.decimate(o, 200000); clean.repair(o, d); o.data.materials.clear(); files.save(o, cache)
bpy.ops.wm.read_factory_settings(use_empty=True)
base, _ = files.load(cache); diag = metrics.bbox_diagonal(base)
def shape_quality(o):
    m = o.data; n = len(m.polygons); s = np.empty(n, np.int32); m.polygons.foreach_get("loop_total", s); ls = np.empty(n, np.int32); m.polygons.foreach_get("loop_start", ls)
    lv = np.empty(len(m.loops), np.int32); m.loops.foreach_get("vertex_index", lv); co = np.empty(len(m.vertices) * 3, np.float32); m.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    q = ls[s == 4]; v = co[lv[q[:, None] + np.arange(4)]]; e = np.roll(v, -1, 1) - v; e /= np.maximum(np.linalg.norm(e, axis=2), 1e-12)[..., None]
    ang = np.degrees(np.arccos(np.clip(-(e * np.roll(e, 1, 1)).sum(2), -1, 1))); dev = np.abs(ang - 90).max(1)
    val = np.bincount(np.array([x for ed in m.edges for x in ed.vertices]), minlength=len(m.vertices))
    return f"worst-corner dev mean {dev.mean():.0f} deg, bad(>60) {(dev>60).mean()*100:.1f}%, valence4 {(val==4).mean()*100:.0f}%"
def oldsharp():
    w = remesh.duplicate(base, "w"); remesh.quadriflow(w, T // 2, sharp=True); remesh.project_back(w, base); return w
V = {f"seed{i}": (lambda i=i: quads.even_quads(base, T, diag, seed=i)) for i in range(8)}
V |= {"even": lambda: pipeline._quads(base, T), "sharp": lambda: pipeline._quads(base, T, sharp=True), "oldsharp": oldsharp, "dominant": lambda: pipeline._quad_dominant(base, T)}
for n in a[2:]:
    t = time.time()
    try: o = V[n]()
    except Exception as e: import traceback; traceback.print_exc(); print("TRY", n, "ERR", e); continue
    t = time.time() - t; s = metrics.compare(base, o, 40000); g = metrics.filled_gaps(base, o, 40000); fo = metrics.folds(base, o, n != 'dominant'); p = pipeline.Limits().problems(s, g, fo)
    print(f"TRY {n}: folds {fo['faces']} ({fo['area_pct']:.3f}%) tris {s['topology']['tris']} quads {s['topology']['quad_pct']:.0f}% p95 {s['worst_p95']*100:.3f}% region {s['worst_region']['mean']*100:.3f}% lost {s['original_to_result']['lost_pct']:.3f}/{s['result_to_original']['lost_pct']:.3f} gaps {g['filled_regions']} open {s['topology']['open_edges']} | {shape_quality(o)} | {t:.0f}s {'PASS' if not p else [x['problem'] for x in p]}", flush=True)
    files.save(o, os.path.join(H, "real", "q_" + os.path.splitext(os.path.basename(path))[0] + "_" + n + ".glb")); o.hide_set(True)
