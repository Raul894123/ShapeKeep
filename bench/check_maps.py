"""blender -b --factory-startup --python check_maps.py -- stem_of_unreal stem_of_unity: normal flip and packed maps."""
import bpy, sys, numpy as np
a, b = sys.argv[sys.argv.index("--") + 1:][:2]
def px(p):
    i = bpy.data.images.load(p); x = np.empty(len(i.pixels), np.float32); i.pixels.foreach_get(x); return x.reshape(-1, 4)
u, y = px(a + "_normal.png"), px(b + "_normal.png")
print("CHK R same", np.abs(u[:, 0] - y[:, 0]).max(), "G flipped", np.abs(u[:, 1] - (1 - y[:, 1])).max(), "G mean", u[:, 1].mean(), y[:, 1].mean())
o, m, oc = px(a + "_orm.png"), px(b + "_metallicsmoothness.png"), px(b + "_occlusion.png")
print("CHK ao mean", o[:, 0].mean(), "p5", np.percentile(o[:, 0], 5), "rough", o[:, 1].mean(), "metal", o[:, 2].mean(), "| unity metal", m[:, 0].mean(), "smooth", m[:, 3].mean(), "1-rough", 1 - o[:, 1].mean(), "ao", oc[:, 0].mean())
