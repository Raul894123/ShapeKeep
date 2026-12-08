"""blender -b base.blend --factory-startup --python stage_scan.py -- tris
Thin-part damage after each step of even_quads, with variants of the last one."""
import sys, os, time, bpy, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from shapekeep.core import metrics, quads, clean, remesh
tris = int(sys.argv[sys.argv.index("--") + 1])
base = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.polygons))
base = remesh.duplicate(base, "SK_base"); bpy.context.view_layer.update()
diag = metrics.bbox_diagonal(base)
def show(label, o):
    bpy.context.view_layer.update()
    r, pts = metrics.thin_damage(base, o); g = metrics.filled_gaps(base, o); t = metrics.topology(o)
    print("STAGE", label, "regions", r["regions"], "hands", sum(abs(p[0]) > .65 for p in r["places"]), "area%", round(r["area_pct"], 3), "gaps", g["filled_regions"], "p95%", round(metrics.compare(base, o)["worst_p95"] * 100, 3), "tris", t["tris"], "quad%", round(t["quad_pct"], 1), "open", t["open_edges"], flush=True)
    return r, g, pts
places = []
for seed in (0, 1):
    for grow in (0, 1):
        o = quads.even_quads(base, tris, diag, places=quads.merge_places(places, diag * .03), seed=seed) if grow == 0 else keep
        keep = remesh.duplicate(o, "SK_keep")
        r, g, pts = show(f"seed{seed} grow{grow} start", o)
        first = r["places"] + g["places"]
        for k in range(4):
            if not len(pts): break
            quads.refine(o, base, quads.Surface(base), diag, pts, grow); r, g, pts = show(f"  refine {k}", o)
        bpy.ops.object.select_all(action="DESELECT"); o.select_set(True)
        bpy.ops.export_scene.gltf(filepath=os.path.abspath(f"bench/real/r_girl_s{seed}g{grow}.glb"), use_selection=True)
    places = g["places"]
