"""blender -b --factory-startup --python sym_halves.py -- model TRIS|QUADS tris: both mirrored halves, fully checked."""
import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files, metrics, remesh, symmetry, clean, pipeline, quads
args = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
o, _ = files.load(args[0]); diag = metrics.bbox_diagonal(o); tris = int(args[2])
base = remesh.duplicate(o, "b"); clean.weld(base, diag * 1e-6); remesh.decimate(base, max(pipeline.WORKING_TRIS, tris * 4)); clean.repair(base, diag)
plane = symmetry.find_plane(base, "X")
r0 = pipeline._triangles(base, tris) if args[1] == "TRIS" else pipeline._quad_dominant(base, tris)
lim = pipeline.Limits()
for side in (1, -1):
    r = remesh.duplicate(r0, "r"); symmetry.make(r, base, plane, diag, side)
    shape = metrics.compare(base, r, 40000); gaps = metrics.filled_gaps(base, r, 40000); folds = metrics.folds(base, r)
    print("HALF", side, "p95", round(shape["worst_p95"] * 100, 4), "region", round(shape["worst_region"]["mean"] * 100, 3),
          "problems", [(p["problem"], round(p["value"], 3)) for p in lim.problems(shape, gaps, folds)])
    bpy.data.objects.remove(r)
