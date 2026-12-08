import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import pipeline, metrics
src = next(o for o in bpy.data.objects if o.type == "MESH")
for mode in ("QUADS", "TRIS"):
    _, r = pipeline.process(src, 10000, mode)
    for a in r["attempts"]:
        if "shape" in a: s = a["shape"]; print(f"SCAN {src.name:12} {a['strategy']:14} passed={a['passed']} p95={s['worst_p95']*100:.3f}% lost={s['original_to_result']['lost_pct']:.2f}% region dist={s['worst_region']['mean']*100:.3f}% tris={s['topology']['tris']} problems={[q['problem'] for q in a['problems']]}")
