import bpy, sys, os
bpy.ops.wm.read_factory_settings(use_empty=True); path = sys.argv[sys.argv.index("--") + 1]
bpy.ops.import_scene.fbx(filepath=path)
for o in bpy.data.objects:
    if o.type != "MESH": continue
    print("FBX", o.name, "faces", len(o.data.polygons), "uv", len(o.data.uv_layers), "dims", [round(x, 2) for x in o.dimensions])
    for m in o.data.materials:
        for l in m.node_tree.links:
            if l.to_node.type == "BSDF_PRINCIPLED": print("FBX   input", l.to_socket.name, "<-", l.from_node.type)
for i in bpy.data.images: print("FBX   image", i.name, tuple(i.size), "embedded" if i.packed_file else "external", i.filepath[-50:])
