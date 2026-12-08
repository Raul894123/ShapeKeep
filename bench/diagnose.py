import bpy, sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import metrics, remesh, clean
src = next(o for o in bpy.data.objects if o.type == "MESH"); diag = metrics.bbox_diagonal(src)
def attempt(label, prep):
    for fix in (False, True):
        w = remesh.duplicate(src, "w"); prep(w)
        t = time.time(); rep = clean.repair(w, diag) if fix else None; t = time.time() - t
        print("DIAG", src.name, label, "repaired" if fix else "raw", {k: v for k, v in clean.defects(w).items() if v}, rep, f"{t:.1f}s")
        try:
            remesh.quadriflow(w, 5000); r = metrics.compare(src, w, 8000)
            f, b = r["original_to_result"], r["result_to_original"]
            print("DIAG   -> OK", r["topology"], f"o>r p95={f['p95']*100:.3f}% max={f['max']*100:.2f}% lost={f['lost_pct']:.2f}% r>o p95={b['p95']*100:.3f}% max={b['max']*100:.2f}%")
        except remesh.RemeshError as e: print("DIAG   -> FAIL", e)
        bpy.data.objects.remove(w)
def dec(w): clean.weld(w, diag * 1e-6); remesh.decimate(w, 150000)
attempt("dec150k", dec)
attempt("voxel300", lambda w: remesh.voxel(w, diag / 300))
