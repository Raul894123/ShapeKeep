"""blender -b --factory-startup --python rig_modes.py -- rigged.glb: posed accuracy of each weight mapping."""
import bpy, sys, os
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import files, metrics, pipeline, rig, remesh
src = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
o, _ = files.load(src); sk = files.armature(o)
w = sum(1 for v in o.data.vertices if any(e.weight > 0 for e in v.groups)); print("MODE weighted", w, "of", len(o.data.vertices))
res, rep = pipeline.process(o, 20000, "TRIS")
mod = o.modifiers.new("p", "ARMATURE"); mod.object = sk
for mode in ("POLYINTERP_VNORPROJ", "POLYINTERP_NEAREST", "NEAREST"):
    r = remesh.duplicate(res, "t"); r.modifiers.clear()
    orig = rig.transfer.__globals__
    src_code = rig.transfer
    def patched(original, result, armature, mode=mode):
        names = rig.deform_groups(original, armature)
        for n in names: result.vertex_groups.new(name=n)
        m = result.modifiers.new("w", "DATA_TRANSFER"); m.object = original; m.use_vert_data = True; m.data_types_verts = {"VGROUP_WEIGHTS"}
        m.vert_mapping = mode; m.layers_vgroup_select_src = "ALL"; m.layers_vgroup_select_dst = "NAME"
        remesh.activate(result); bpy.ops.object.modifier_apply(modifier="w")
        bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4); bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
        rig.bind(result, armature)
    patched(o, r, sk)
    for angle in (0.3, 0.6):
        p = rig.pose_check(o, r, sk, metrics.compare, angle)
        print("MODE", mode, "angle", angle, "p95%", round(p["worst_p95"] * 100, 3), "region%", round(p["worst_region"] * 100, 3), [round(c, 2) for c in p["where"]])
    bpy.data.objects.remove(r)
