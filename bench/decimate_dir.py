import bpy, sys, os, numpy as np
src = sys.argv[sys.argv.index("--") + 1]
with bpy.data.libraries.load(src) as (a, b): b.objects = a.objects
o = b.objects[0]; bpy.context.scene.collection.objects.link(o)
def run(invert, factor):
    c = o.copy(); c.data = o.data.copy(); bpy.context.scene.collection.objects.link(c)
    m = c.modifiers.new("d", "DECIMATE"); m.ratio = 20000 / len(c.data.polygons); m.vertex_group = "SK_detail"; m.invert_vertex_group = invert; m.vertex_group_factor = factor
    bpy.context.view_layer.objects.active = c; bpy.ops.object.modifier_apply(modifier="d")
    co = np.empty(len(c.data.vertices) * 3, np.float32); c.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    face = (co[:, 2] > 0.68) & (co[:, 2] < 0.9) & (np.abs(co[:, 0]) < 0.08) & (co[:, 1] < -0.02)
    print("DIR invert", invert, "factor", factor, "verts in face", face.sum(), "total", len(co))

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "addon"))
from shapekeep.core import remesh
for paint in (False, True):
    c = o.copy(); c.data = o.data.copy(); bpy.context.scene.collection.objects.link(c)
    if not paint: c.vertex_groups.clear()
    share = remesh.decimate(c, 20000)
    co = np.empty(len(c.data.vertices) * 3, np.float32); c.data.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    face = (co[:, 2] > 0.68) & (co[:, 2] < 0.9) & (np.abs(co[:, 0]) < 0.08) & (co[:, 1] < -0.02)
    print("DIR ours painted", paint, "share%", round(share, 2), "face verts", face.sum(), "tris", remesh.tri_count(c))
