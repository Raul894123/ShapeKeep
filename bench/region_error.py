"""blender -b --factory-startup --python region_error.py -- original.glb result.glb ...: error inside the painted face box and outside."""
import bpy, sys, os, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from shapekeep.core import files, metrics
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
o, _ = files.load(a[0]); diag = metrics.bbox_diagonal(o)
pts, nrm = metrics.sample_surface(o, 60000, 9)
face = (pts[:, 2] > 0.68) & (pts[:, 2] < 0.9) & (np.abs(pts[:, 0]) < 0.08) & (pts[:, 1] < -0.02)
for f in a[1:]:
    r, _ = files.load(f)
    d, ang = metrics._distances(pts, nrm, r, r.matrix_world.inverted() @ o.matrix_world); d /= diag
    print("REG", os.path.basename(f), "face p95%", round(np.percentile(d[face], 95) * 100, 4), "face normal", round(ang[face].mean(), 2), "| rest p95%", round(np.percentile(d[~face], 95) * 100, 4), "normal", round(ang[~face].mean(), 2))
    bpy.data.objects.remove(r)
