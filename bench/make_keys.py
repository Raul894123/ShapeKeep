"""blender -b --factory-startup --python make_keys.py -- in.glb out.glb: three test shape keys (a bulge on the head,
a squash of the whole body, a small dent like an eyelid closing)."""
import bpy, sys, os
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
obj, _ = files.load(src)
n = len(obj.data.vertices)
co = np.empty(n * 3, np.float32); obj.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3).astype(np.float64)
nr = np.empty(n * 3, np.float32); obj.data.vertices.foreach_get("normal", nr); nr = nr.reshape(-1, 3)
diag = np.linalg.norm(co.max(0) - co.min(0)); top = co[:, 2].max(); low = co[:, 2].min()
head = co[:, 2] > top - 0.12 * (top - low)
obj.shape_key_add(name="Basis")
def key(name, moved):
    k = obj.shape_key_add(name=name, from_mix=False); k.data.foreach_set("co", moved.astype(np.float32).ravel())
w = np.clip((co[:, 2] - (top - 0.12 * (top - low))) / (0.06 * (top - low)), 0, 1)
# Moves depend on position only: the file is split at UV seams, and normals there would open cracks.
hc = co[head].mean(0); out_dir = (co - hc) / np.maximum(np.linalg.norm(co - hc, axis=1), 1e-9)[:, None]
key("Bulge", co + out_dir * (w * 0.01 * diag)[:, None])
key("Squash", co * np.array([1.04, 1.04, 0.92]))
face = np.where(head)[0]; front = face[np.argmin(co[face, 1])]; c = co[front]
r = np.linalg.norm(co - c, axis=1); fall = np.clip(1 - r / (0.015 * diag), 0, 1) ** 2
key("Lid", co + np.array([0, 1.0, -0.3]) * (fall * 0.004 * diag)[:, None])
skeleton = files.armature(obj)
if skeleton:
    obj.parent = skeleton; m = obj.modifiers.new("Armature", "ARMATURE"); m.object = skeleton
print("KEYS", n, "dent at", c.round(3))
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out), export_format="GLB", use_selection=False, export_morph=True)
