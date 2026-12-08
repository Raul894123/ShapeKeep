"""Folds and damage after each step of even_quads. blender -b --python fat_diag.py -- base.blend target girth..."""
import sys, os, numpy as np, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, quads, metrics, remesh
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
b, _ = files.load(os.path.abspath(a[0])); T = int(a[1]); D = metrics.bbox_diagonal(b)
def rep(tag, x, y):
    s = metrics.compare(x, y, 30000); f = metrics.folds(x, y); r = s["worst_region"]
    c, e = quads._arrays(y.data); L = np.linalg.norm(c[e[:, 0]] - c[e[:, 1]], axis=1); q = np.median(L)
    far = np.flatnonzero(L > q * 5); where = np.round(c[e[far[np.argsort(-L[far])][:3], 0]], 2).tolist()
    print(f"DIAG {tag}: folds {f['faces']} ({f['area_pct']:.3f}%) at {[np.round(p, 2).tolist() for p in f['places'][:4]]} long edges {len(far)} max {L.max()/q:.0f}x at {where} region {r['mean']*100:.2f}%", flush=True)
for g in map(float, a[2:]):
    q = (quads.surface_area(b) / (T / 2)) ** .5; fat = quads.inflate(b, q, g); q2 = (quads.surface_area(fat) / (T / 2)) ** .5
    w = remesh.duplicate(fat, "w"); remesh.quadriflow(w, T // 2); print("DIAG girth", g, "tris", remesh.tri_count(w)); rep("raw QF vs fat", fat, w)
    quads.deflate(w, fat, b, q2); rep("deflated", b, w); quads.fill_holes(w); S = quads.Surface(b)
    quads.relax(w, S, D, 5, .4); rep("relaxed", b, w); quads.fit(w, b, D); rep("fitted", b, w)
    bpy.data.objects.remove(w); bpy.data.objects.remove(fat)
