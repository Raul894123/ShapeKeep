import sys, os, time, numpy as np, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, quads, metrics, remesh, pipeline
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
b, _ = files.load(os.path.abspath(a[0])); T = int(a[1]); D = metrics.bbox_diagonal(b)
def pieces(o):
    c, e = quads._arrays(o.data); l = np.arange(len(c))
    while True:
        n = l.copy(); np.minimum.at(n, e[:, 0], l[e[:, 1]]); np.minimum.at(n, e[:, 1], l[e[:, 0]]); n = n[n]
        if (n == l).all(): return len(np.unique(l))
        l = n
def euler(o): return len(o.data.vertices) - len(o.data.edges) + len(o.data.polygons)
def rep(tag, x, y):
    s = metrics.compare(x, y, 40000); r = s["worst_region"]
    print(f"DIAG {tag}: region {r['mean']*100:.2f}% at {np.round(r['center'],3)} lost {s['original_to_result']['lost_pct']:.3f}/{s['result_to_original']['lost_pct']:.3f} gaps {metrics.filled_gaps(x,y)['filled_regions']} pieces {pieces(y)} euler {euler(y)} open {s['topology']['open_edges']}", flush=True)
print("DIAG base pieces", pieces(b), "euler", euler(b))
for spec in a[2:]:
    g, sm = spec.split(","); g = float(g); sm = int(sm)
    q = (quads.surface_area(b) / (T / 2)) ** .5; fat = quads.inflate(b, q, g, sm); q2 = (quads.surface_area(fat) / (T / 2)) ** .5
    w = remesh.duplicate(fat, "w")
    try: remesh.quadriflow(w, T // 2)
    except Exception as e: print("DIAG", spec, e); continue
    print(f"DIAG {spec} quad {q:.4f}->{q2:.4f} tris {remesh.tri_count(w)}"); rep("  QF vs fat", fat, w)
    quads.deflate(w, fat, b, q2); rep("  deflated ", b, w)
    quads.fill_holes(w); quads.relax(w, quads.Surface(b), D, 4, .3); rep("  relaxed  ", b, w); quads.fit(w, b, D); rep("  fitted   ", b, w)
    bpy.data.objects.remove(w); bpy.data.objects.remove(fat)
