"""blender -b --factory-startup --python check_lods.py -- original.glb result.fbx: base colour of every LOD against the original."""
import bpy, sys, os, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files, metrics
from mathutils import Vector
from mathutils.interpolate import poly_3d_calc
src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
a, _ = files.load(src)
before = set(bpy.data.objects); bpy.ops.import_scene.fbx(filepath=dst)
lods = sorted((o for o in bpy.data.objects if o not in before and o.type == "MESH"), key=lambda o: o.name)
def sampler(o):
    sh = next(n for n in o.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED"); im = sh.inputs["Base Color"].links[0].from_node.image
    w, h = im.size; px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px); px = px.reshape(h, w, 4); uvl = o.data.uv_layers.active.data
    o.data.transform(o.matrix_world); o.matrix_world.identity(); bpy.context.view_layer.update()
    def at(p):
        ok, loc, _, i = o.closest_point_on_mesh(p); f = o.data.polygons[i]
        wt = poly_3d_calc([o.data.vertices[v].co for v in f.vertices], loc)
        u = sum((Vector(uvl[l].uv) * k for l, k in zip(f.loop_indices, wt)), Vector((0, 0)))
        return px[int(u.y % 1 * h) % h, int(u.x % 1 * w) % w, :3]
    return at
fa = sampler(a); pts, _ = metrics.sample_surface(a, 6000)
A = np.array([fa(Vector(p)) for p in pts])
for o in lods:
    fb = sampler(o); B = np.array([fb(Vector(p)) for p in pts]); d = np.abs(A - B).mean(1)
    print(f"LOD {o.name} faces {len(o.data.polygons)} median {np.median(d):.3f} off>0.15 {(d > 0.15).mean() * 100:.1f}%")
