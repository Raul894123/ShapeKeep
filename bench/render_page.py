"""blender -b --factory-startup --python render_page.py -- original.blend result.blend out_folder: transparent renders
of the original, the result and its LODs, for the project page. compose_page.py puts them together."""
import bpy, sys, os
from mathutils import Vector
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import metrics
src, res, out = sys.argv[sys.argv.index("--") + 1:][:3]
bpy.ops.wm.read_factory_settings(use_empty=True)
def load(path):
    with bpy.data.libraries.load(path) as (a, b): b.objects = a.objects
    return [o for o in b.objects if o and o.type == "MESH"]
original = load(src)[0]; results = sorted(load(res), key=lambda o: o.name)
scene = bpy.context.scene
scene.render.engine = "CYCLES"; scene.cycles.device = "GPU"
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind; prefs.get_devices(); [setattr(d, "use", True) for d in prefs.devices]; break
    except TypeError: pass
scene.cycles.samples, scene.cycles.use_denoising = 64, True
scene.render.film_transparent = True
scene.view_settings.view_transform, scene.view_settings.look = "AgX", "AgX - Medium High Contrast"
scene.render.resolution_x, scene.render.resolution_y = 900, 720
world = bpy.data.worlds.new("w"); world.use_nodes = True; scene.world = world
bg = world.node_tree.nodes["Background"]; bg.inputs[0].default_value = (0.6, 0.65, 0.75, 1); bg.inputs[1].default_value = 0.25
key = bpy.data.objects.new("key", bpy.data.lights.new("key", "AREA")); key.data.energy, key.data.size = 220, 3
key.location = (2.5, -3.0, 3.2); key.rotation_euler = (Vector((0, 0, 0.4)) - key.location).to_track_quat("-Z", "Y").to_euler()
rim = bpy.data.objects.new("rim", bpy.data.lights.new("rim", "AREA")); rim.data.energy, rim.data.size = 160, 2
rim.location = (-2.5, 3.0, 2.0); rim.rotation_euler = (Vector((0, 0, 0.4)) - rim.location).to_track_quat("-Z", "Y").to_euler()
for o in (key, rim): scene.collection.objects.link(o)
diag = metrics.bbox_diagonal(original); center = metrics.bbox_center(original)
cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); cam.data.lens = 60
view = Vector((0.55, -1.0, 0.42)).normalized(); cam.location = center + view * diag * 1.75
cam.rotation_euler = (-view).to_track_quat("-Z", "Y").to_euler(); scene.collection.objects.link(cam); scene.camera = cam
clay = bpy.data.materials.new("clay"); clay.use_nodes = True
b = clay.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (0.36, 0.38, 0.42, 1); b.inputs["Roughness"].default_value = 0.6
wire_mat = bpy.data.materials.new("wire"); wire_mat.use_nodes = True
w = wire_mat.node_tree.nodes["Principled BSDF"]; w.inputs["Base Color"].default_value = (0.02, 0.2, 0.75, 1)
w.inputs["Emission Color"].default_value = (0.1, 0.45, 1.0, 1); w.inputs["Emission Strength"].default_value = 1.2
def shot(obj, name, wire=False, textured=True):
    made = []
    solid = bpy.data.objects.new("s", obj.data); scene.collection.objects.link(solid); made.append(solid)
    if not textured:
        solid.data = obj.data.copy(); solid.data.materials.clear(); solid.data.materials.append(clay)
    if wire:
        lines = bpy.data.objects.new("w", obj.data.copy()); lines.data.materials.clear(); lines.data.materials.append(wire_mat)
        m = lines.modifiers.new("w", "WIREFRAME"); m.thickness, m.offset, m.use_even_offset = diag * 0.0009, 1.0, False
        scene.collection.objects.link(lines); made.append(lines)
    scene.render.filepath = os.path.join(out, name + ".png"); bpy.ops.render.render(write_still=True)
    for o in made: bpy.data.objects.remove(o)
    print("RENDER", name, len(obj.data.polygons))
os.makedirs(out, exist_ok=True)
shot(original, "original")
shot(original, "original_clay", textured=False)
for i, r in enumerate(results):
    shot(r, f"lod{i}_wire", wire=True, textured=False)
shot(results[0], "result")
