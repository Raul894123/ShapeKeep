"""blender -b --factory-startup --python sym_out.py -- result.blend AXIS CENTER: how symmetric the result's vertices are."""
import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import metrics, symmetry
path, axis, center = sys.argv[sys.argv.index("--") + 1:][:3]
with bpy.data.libraries.load(path) as (a, b): b.objects = a.objects
for o in b.objects:
    if o and o.type == "MESH":
        bpy.context.collection.objects.link(o); d = metrics.bbox_diagonal(o); t = metrics.topology(o)
        print("OUTSYM", o.name, "faces", t["faces"], "quads%", round(t["quad_pct"], 1), "open", t["open_edges"],
              "mirrored verts (0.1% of size)", round(symmetry.mirrored_share(o, {"axis": axis, "center": float(center)}, d * 0.001) * 100, 1), "%")
        if os.environ.get("SK_NEAR"):  # x,y,z,r: faces near that point and near its mirror image
            x, y, z, r = map(float, os.environ["SK_NEAR"].split(","))
            import numpy as np
            c = np.array([p.center[:] for p in o.data.polygons])
            print("OUTSYM near", int((np.linalg.norm(c - (x, y, z), axis=1) < r).sum()), "mirror", int((np.linalg.norm(c - (-x, y, z), axis=1) < r).sum()))
