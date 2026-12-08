import bpy, os, sys
o = next(o for o in bpy.data.objects if o.type == "MESH"); bpy.context.view_layer.objects.active = o; o.select_set(True)
o.data.remesh_voxel_size = float(sys.argv[sys.argv.index("--") + 2]); bpy.ops.object.voxel_remesh()
tex = bpy.data.textures.new("n", "CLOUDS"); tex.noise_scale = 0.03
m = o.modifiers.new("d", "DISPLACE"); m.texture = tex; m.strength = 0.006; bpy.ops.object.modifier_apply(modifier=m.name)
m = o.modifiers.new("t", "TRIANGULATE"); bpy.ops.object.modifier_apply(modifier=m.name)
print("HEAVY", len(o.data.polygons)); bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--") + 1])
