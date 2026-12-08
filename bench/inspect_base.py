"""Connected pieces of the welded mesh, and surface area. blender -b --python inspect_base.py -- a.glb b.glb"""
import sys, os, numpy as np, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, clean, metrics, remesh
for path in sys.argv[sys.argv.index("--") + 1:]:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    o, _ = files.load(os.path.abspath(path)); d = metrics.bbox_diagonal(o); clean.weld(o, d * 1e-6)
    m = o.data; co, tr = metrics._geometry(o); n = len(co)
    e = np.empty(len(m.edges) * 2, np.int32); m.edges.foreach_get("vertices", e); e = e.reshape(-1, 2)
    lab = np.arange(n)
    while True:
        new = lab.copy(); np.minimum.at(new, e[:, 0], lab[e[:, 1]]); np.minimum.at(new, e[:, 1], lab[e[:, 0]]); new = new[new]
        if (new == lab).all(): break
        lab = new
    ar = np.linalg.norm(np.cross(co[tr[:, 1]] - co[tr[:, 0]], co[tr[:, 2]] - co[tr[:, 0]]), axis=1) / 2
    l = lab[tr[:, 0]]; u, i = np.unique(l, return_inverse=True); s = np.bincount(i, ar) / ar.sum() * 100
    print("INSPECT", os.path.basename(path), "diag", round(d, 3), "area", round(float(ar.sum()), 3), "pieces", len(u), "shares", np.round(np.sort(s)[::-1][:12], 2), metrics.topology(o))
