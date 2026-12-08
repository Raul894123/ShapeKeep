"""Run the pipeline on the character for several settings; render one hand up close."""
import bpy, sys, os, bmesh, json
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import pipeline, preview, remesh, metrics
src = next(o for o in bpy.data.objects if o.type == "MESH"); d = metrics.bbox_diagonal(src); print("CLOSE diag", round(d, 3), "finger radius %", round(0.0085 / d * 100, 2), "in", len(src.data.polygons))
def crop(o):
    c = remesh.duplicate(o, "crop"); bm = bmesh.new(); bm.from_mesh(c.data)
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.x < 0.6], context="VERTS"); bm.to_mesh(c.data); bm.free(); return c
shown = [crop(src)]
for tris, mode in ((5000, "QUADS"), (20000, "QUADS"), (5000, "TRIS")):
    o, r = pipeline.process(src, tris, mode)
    for a in r["attempts"]:
        s = a.get("shape")
        print("CLOSE", tris, mode, a["strategy"], "passed", a["passed"], a.get("error") or f"p95={s['worst_p95']*100:.3f}% max={s['worst_max']*100:.2f}% lost={s['original_to_result']['lost_pct']:.3f}% nrm={s['original_to_result']['normal_deg']:.1f} region={s.get('worst_region', {}).get('mean', 0)*100:.3f}% at {s.get('worst_region', {}).get('center')}")
    print("CLOSE ->", r["strategy"], "passed", r["passed"], "tris", r["shape"]["topology"]["tris"]); shown.append(crop(o))
preview.render(shown, os.path.join(HERE, "out", sys.argv[-1]), width=480, height=480, direction=(0.0, -0.25, 1.0))
