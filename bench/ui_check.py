"""blender -b --factory-startup --python ui_check.py: the panel settings without a window."""
import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
import shapekeep; shapekeep.register()
s = bpy.context.scene.shapekeep
print("UI default", s.preset, s.mode, s.count, s.resolved())
s.preset = "MOBILE"; print("UI mobile", s.count, s.texture_size, s.preset)
s.count = 12000; print("UI typed 12000 quads ->", s.target_tris, s.preset)
s.mode = "TRIS"; print("UI tris mode count", s.count)
s.preset = "CHARACTER"; s.texture_size = "4096"; print("UI texture changed ->", s.preset)
s.lods = 3; print("UI lods halving", s.lod_sizes()); s.lod_step = 30; print("UI lods 30%", s.lod_sizes())
s.lod_custom = True; s.mode = "QUADS"; s.lod1_tris = 9000; s.lod2_tris = 4000; s.lod3_tris = 1000; print("UI custom lods tris", s.lod_sizes(), s.resolved())
from shapekeep import safety
print("UI safety", safety.settings(**s.resolved())["lod_tris"])
