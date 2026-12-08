"""Cache a cleaned working mesh. blender -b --python make_base.py -- model tris out.blend"""
import sys, os, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, metrics, remesh, clean
p, t, o = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True); b, _ = files.load(os.path.abspath(p)); d = metrics.bbox_diagonal(b)
clean.weld(b, d * 1e-6); remesh.decimate(b, int(t)); clean.repair(b, d); b.data.materials.clear(); files.save(b, os.path.abspath(o)); print("BASE", remesh.tri_count(b))
