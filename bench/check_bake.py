"""Compare baked base colour with the original's at matching surface points."""
import bpy, sys, os, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files, metrics
from mathutils import Vector
from mathutils.interpolate import poly_3d_calc
src, dst = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
a, _ = files.load(src); b, _ = files.load(dst)
def sampler(o, sock):
    sh = next(n for n in o.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED"); n = sh.inputs[sock].links[0].from_node
    ch = None
    while n.type != "TEX_IMAGE":
        if n.type in ("SEPARATE_COLOR", "SEPRGB"): ch = 1
        n = next(i for i in n.inputs if i.is_linked).links[0].from_node
    im = n.image; w, h = im.size; px = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(px); px = px.reshape(h, w, 4)
    uvl = o.data.uv_layers.active.data
    def at(p):
        ok, loc, _, i = o.closest_point_on_mesh(p); f = o.data.polygons[i]
        wt = poly_3d_calc([o.data.vertices[v].co for v in f.vertices], loc)
        u = sum((Vector(uvl[l].uv) * k for l, k in zip(f.loop_indices, wt)), Vector((0, 0)))
        return px[int(u.y % 1 * h) % h, int(u.x % 1 * w) % w, :3]
    print("CHECK", sock, im.name, "mean", px[..., :3].mean((0, 1)).round(3)); return at
pts, _ = metrics.sample_surface(b, 6000)
for sock in ("Base Color", "Roughness"):
    fa, fb = sampler(a, sock), sampler(b, sock)
    A = np.array([fa(Vector(p)) for p in pts]); B = np.array([fb(Vector(p)) for p in pts]); c = slice(0, 3) if sock == "Base Color" else slice(1, 2)
    d = np.abs(A[:, c] - B[:, c]).mean(1)
    print(f"CHECK {sock}: median diff {np.median(d):.3f}, share off by >0.15: {(d > 0.15).mean()*100:.1f}%, black in result: {(B.max(1) < 0.02).mean()*100:.2f}%")
