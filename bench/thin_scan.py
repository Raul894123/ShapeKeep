"""blender -b base.blend --factory-startup --python thin_scan.py -- result.glb ...
Calibrates metrics.thin_damage on known good and known bad meshes."""
import sys, os, time, bpy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from shapekeep.core import metrics, clean
files = sys.argv[sys.argv.index("--") + 1:]
base = max((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: len(o.data.polygons))
diag = metrics.bbox_diagonal(base)
for f in files:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(f))
    o = next(o for o in bpy.data.objects if o not in before and o.type == "MESH")
    o.data.transform(o.matrix_world); o.matrix_world.identity(); clean.weld(o, diag * 1e-6)
    print("FILE", os.path.basename(f), metrics.topology(o)["tris"])
    for floor in (.0004, .0006, .001):
        for part in (.1, .2):
            t = time.time(); r, _ = metrics.thin_damage(base, o, floor=floor, part=part)
            print("  floor", floor, "part", part, "regions", r["regions"], "area%", round(r["area_pct"], 3), "hands", sum(abs(p[0]) > .65 for p in r["places"]), round(time.time() - t, 1), "s")
