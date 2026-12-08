"""Share of texels whose bake ray misses the original, for several cage distances.
blender -b --python miss_scan.py -- original.glb result.glb"""
import sys, os, time, numpy as np, bpy
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(H, "..", "addon"))
from shapekeep.core import files, metrics, remesh
from shapekeep import worker
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
orig, _ = files.load(os.path.abspath(a[0])); res, _ = files.load(os.path.abspath(a[1])); diag = metrics.bbox_diagonal(orig)
sc = bpy.context.scene; sc.render.engine = "CYCLES"; worker._use_gpu(); sc.cycles.samples = 1
def white(o):
    m = bpy.data.materials.new("w"); m.use_nodes = True; t = m.node_tree
    for n in list(t.nodes): t.nodes.remove(n)
    e = t.nodes.new("ShaderNodeEmission"); e.inputs[0].default_value = (1, 1, 1, 1); out = t.nodes.new("ShaderNodeOutputMaterial"); t.links.new(e.outputs[0], out.inputs[0])
    o.data.materials.clear(); o.data.materials.append(m); return m
white(orig); rm = white(res); S = 2048
img = bpy.data.images.new("i", S, S, alpha=False, float_buffer=False); n = rm.node_tree.nodes.new("ShaderNodeTexImage"); n.image = img; rm.node_tree.nodes.active = n; n.select = True
def get():
    p = np.empty(S * S * 4, np.float32); img.pixels.foreach_get(p); return p.reshape(S, S, 4)[..., 0] > .5
remesh.activate(res); bpy.ops.object.bake(type="EMIT", margin=0, use_clear=True); isl = get()
print("SCAN coverage", round(isl.mean() * 100, 1), "%  islands texels", isl.sum())
for ext, ray in [(.004, .008), (.004, 0), (.002, .004), (.001, .002), (.001, 0), (.0005, .001), (.002, .02), (.01, .02)]:
    remesh.activate(res); orig.hide_render = False; orig.select_set(True); bpy.context.view_layer.objects.active = res
    t = time.time(); bpy.ops.object.bake(type="EMIT", use_selected_to_active=True, cage_extrusion=ext * diag, max_ray_distance=ray * diag, margin=0, use_clear=True)
    h = get(); miss = isl & ~h; print(f"SCAN ext {ext*100:.2f}% ray {ray*100:.2f}%: miss {miss.sum()/isl.sum()*100:.3f}%  {time.time()-t:.1f}s")
