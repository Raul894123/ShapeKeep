"""blender -b --factory-startup --python sym_check.py -- model [AXIS]: find the mirror planes, then mirror a
reduced copy and measure it."""
import bpy, sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files, metrics, remesh, symmetry, clean
args = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
o, _ = files.load(args[0]); diag = metrics.bbox_diagonal(o)
base = remesh.duplicate(o, "b"); clean.weld(base, diag * 1e-6); remesh.decimate(base, 150_000)
t = time.time()
for axis in "XYZ":
    print("SYM", os.path.basename(args[0]), symmetry.find_plane(base, axis), round(time.time() - t, 1), "s")
plane, rep = symmetry.choose(base, args[1] if len(args) > 1 else "AUTO"); print("SYM choose", rep)
if plane:
    r0 = remesh.duplicate(base, "r0"); remesh.decimate(r0, 20000)
    print("SYM plain p95", round(metrics.compare(o, r0, 20000)["worst_p95"] * 100, 4))
    for settle in ((), ("snap",), ("snap", "fit"), ("snap", "relax", "fit")):
        r = remesh.duplicate(r0, "r"); symmetry.make(r, base, plane, diag, settle)
        after = metrics.compare(o, r, 20000)
        print("SYM", settle, "p95", round(after["worst_p95"] * 100, 4), "region", round(after["worst_region"]["mean"] * 100, 3), "open", after["topology"]["open_edges"])
        bpy.data.objects.remove(r)
