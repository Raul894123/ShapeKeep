import bpy, sys, os, json
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import pipeline, preview, remesh
src = next(o for o in bpy.data.objects if o.type == "MESH")
out = os.path.join(HERE, "out"); shown = [src]
def line(tag, s, extra=""):
    f, b, t = s["original_to_result"], s["result_to_original"], s["topology"]
    print(f"PIPE {src.name:11} {tag:28} tris={t['tris']} quad={t['quad_pct']:.0f}% o>r p95={f['p95']*100:.3f}% max={f['max']*100:.2f}% lost={f['lost_pct']:.2f}% | r>o p95={b['p95']*100:.3f}% lost={b['lost_pct']:.2f}% open={t['open_edges']} nm={t['nonmanifold_edges']} {extra}")
for mode in ("QUADS", "TRIS"):
    obj, rep = pipeline.process(src, 10000, mode)
    if mode == "QUADS": line("after cleaning", rep["cleaning"]["shape"])
    for a in rep["attempts"]:
        if "error" in a: print("PIPE", src.name, a)
        else: line(f"{mode}/{a['strategy']}", a["shape"], f"passed={a['passed']} {a['seconds']}s")
    print("PIPE", src.name, mode, "chosen:", rep["strategy"], "passed:", rep["passed"], rep["seconds"], "s")
    json.dump(rep, open(os.path.join(out, f"{src.name}_{mode}.json"), "w"), indent=1); shown.append(obj)
base = remesh.duplicate(src, "qf"); from shapekeep.core import clean, metrics
d = metrics.bbox_diagonal(src); clean.weld(base, d * 1e-6); remesh.decimate(base, 150000); clean.repair(base, d)
try: remesh.quadriflow(base, 5000); shown.insert(1, base)
except remesh.RemeshError as e: print("PIPE", e)
preview.render(shown, os.path.join(out, f"{src.name}.png"), width=520, height=640)
