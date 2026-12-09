import bpy, sys
p = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
(bpy.ops.import_scene.fbx if p.lower().endswith("fbx") else bpy.ops.import_scene.gltf)(filepath=p)
for o in bpy.data.objects:
    print("OUT", o.type, o.name, "parent", o.parent.name if o.parent else None, "mods", [(m.type, m.object.name if getattr(m, "object", None) else None) for m in o.modifiers],
          "groups", len(o.vertex_groups), "bones", len(o.data.bones) if o.type == "ARMATURE" else "", "faces", len(o.data.polygons) if o.type == "MESH" else "",
          "keys", [k.name for k in o.data.shape_keys.key_blocks] if o.type == "MESH" and o.data.shape_keys else None)
