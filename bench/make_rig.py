"""blender -b --factory-startup --python make_rig.py -- girl.glb out.glb: a simple test rig on the T-posed character."""
import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files
src, out = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh, _ = files.load(src)
arm = bpy.data.objects.new("Rig", bpy.data.armatures.new("Rig")); bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm; bpy.ops.object.mode_set(mode="EDIT")
def bone(name, head, tail, parent=None):
    b = arm.data.edit_bones.new(name); b.head, b.tail = head, tail
    if parent: b.parent = arm.data.edit_bones[parent]; b.use_connect = (b.head - b.parent.tail).length < 1e-4
    b.head_radius = b.tail_radius = 0.06; b.envelope_distance = 0.2
bone("hips", (0, 0, -0.02), (0, 0, 0.22)); bone("spine", (0, 0, 0.22), (0, 0, 0.52), "hips"); bone("head", (0, 0, 0.6), (0, 0, 0.95), "spine")
for s in (1, -1):
    x = "L" if s > 0 else "R"
    bone(f"upperarm.{x}", (0.13 * s, 0, 0.5), (0.4 * s, 0, 0.47), "spine"); bone(f"forearm.{x}", (0.4 * s, 0, 0.47), (0.64 * s, 0, 0.45), f"upperarm.{x}")
    bone(f"hand.{x}", (0.64 * s, 0, 0.45), (0.86 * s, 0, 0.43), f"forearm.{x}")
    bone(f"thigh.{x}", (0.09 * s, 0, -0.02), (0.1 * s, 0, -0.45), "hips"); bone(f"shin.{x}", (0.1 * s, 0, -0.45), (0.1 * s, 0, -0.88), f"thigh.{x}")
bpy.ops.object.mode_set(mode="OBJECT")
for o in bpy.context.view_layer.objects: o.select_set(False)
mesh.select_set(True); arm.select_set(True); bpy.context.view_layer.objects.active = arm
r = bpy.ops.object.parent_set(type="ARMATURE_ENVELOPE")
groups = [g for g in mesh.vertex_groups]
weighted = sum(1 for v in mesh.data.vertices if any(e.weight > 0 for e in v.groups))
print("RIG", r, "groups", len(groups), "weighted verts", weighted, "of", len(mesh.data.vertices))
bpy.ops.export_scene.gltf(filepath=os.path.abspath(out), export_format="GLB", use_selection=True)
