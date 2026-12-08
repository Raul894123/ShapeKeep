"""Give a bench model UV seams and image textures, like a generator's GLB export."""
import bpy, sys, os, numpy as np
out = sys.argv[sys.argv.index("--") + 1]
o = next(o for o in bpy.data.objects if o.type == "MESH"); me = o.data
co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
co = (co - co.min(0)) / (co.max(0) - co.min(0)).max()
li = np.empty(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", li)
nr = np.empty(len(me.polygons) * 3, np.float32); me.polygons.foreach_get("normal", nr); nr = np.abs(nr.reshape(-1, 3))
ax = np.repeat(nr.argmax(1), 3); p = co[li]
uv = np.where((ax == 0)[:, None], p[:, [1, 2]], np.where((ax == 1)[:, None], p[:, [0, 2]], p[:, [0, 1]])) * 0.48
uv[:, 0] += np.where(ax == 1, 0.5, 0.0); uv[:, 1] += np.where(ax == 2, 0.5, 0.0)
me.uv_layers.new(name="UVMap").data.foreach_set("uv", uv.astype(np.float32).ravel())
N = int(os.environ.get('TEX', 1024)); y, x = np.mgrid[0:N, 0:N]; chk = ((x // (N // 42) + y // (N // 42)) % 2).astype(np.float32)
def img(name, rgb, cs):
    i = bpy.data.images.new(name, N, N); i.colorspace_settings.name = cs
    i.pixels.foreach_set(np.dstack([*rgb, np.ones((N, N))]).astype(np.float32).ravel()); i.pack(); return i
m = bpy.data.materials.new("gen"); m.use_nodes = True; t = m.node_tree; b = t.nodes["Principled BSDF"]
for name, rgb, cs, sock in [("col", (0.2 + 0.7 * chk, 0.3 + 0.3 * x / N, 0.7 - 0.5 * chk), "sRGB", "Base Color"), ("rough", (0.3 + 0.4 * chk,) * 3, "Non-Color", "Roughness")]:
    n = t.nodes.new("ShaderNodeTexImage"); n.image = img(name, rgb, cs); t.links.new(n.outputs[0], b.inputs[sock])
me.materials.clear(); me.materials.append(m)
bpy.ops.export_scene.gltf(filepath=out, export_format="GLB")
