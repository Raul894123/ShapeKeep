"""blender -b --factory-startup --python make_detail.py -- model.glb out.blend: the model with its face painted into SK_detail."""
import bpy, sys, os, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
o, _ = files.load(src)
co = np.empty(len(o.data.vertices) * 3, np.float32); o.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
face = (co[:, 2] > 0.68) & (co[:, 2] < 0.9) & (np.abs(co[:, 0]) < 0.08) & (co[:, 1] < -0.02)
g = o.vertex_groups.new(name="SK_detail"); g.add(np.flatnonzero(face).tolist(), 1.0, "REPLACE")
print("PAINTED", face.sum(), "of", len(co))
bpy.data.libraries.write(os.path.abspath(out), {o}, fake_user=False)
