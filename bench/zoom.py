"""blender -b --factory-startup --python zoom.py -- original.glb result.glb out.png x,y,z size dirx,diry,dirz [wire]
Same close-up of original and result, textured (Cycles) or wire (Workbench)."""
import sys, os, bpy
from mathutils import Vector
a = sys.argv[sys.argv.index("--") + 1:]
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
wire = "wire" in a[6:]
c = Vector(map(float, a[3].split(","))); size = float(a[4]); view = Vector(map(float, a[5].split(","))).normalized()
rot = view.to_track_quat("Z", "Y")
shots = []
sc.render.resolution_x = sc.render.resolution_y = 800
sc.render.image_settings.file_format = "PNG"
sc.view_settings.view_transform = "Standard"
if wire:
    sc.render.engine = "BLENDER_WORKBENCH"; sc.display.shading.light = "STUDIO"; sc.display.shading.color_type = "OBJECT"
else:
    sc.render.engine = "CYCLES"; sc.cycles.samples = 48; sc.cycles.use_denoising = False
    try:
        p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = "OPTIX"; p.get_devices()
        for d in p.devices: d.use = d.type == "OPTIX"
        sc.cycles.device = "GPU"
    except Exception as e: print(e)
w = bpy.data.worlds.new("w"); w.use_nodes = True; sc.world = w
bg = next(n for n in w.node_tree.nodes if n.type == "BACKGROUND"); bg.inputs[0].default_value = (.5, .52, .55, 1); bg.inputs[1].default_value = .7
sun = bpy.data.objects.new("s", bpy.data.lights.new("s", "SUN")); sun.data.energy = 3
sun.rotation_euler = (rot @ Vector((-1, .8, .7)).to_track_quat("Z", "Y")).to_euler(); sc.collection.objects.link(sun)
cd = bpy.data.cameras.new("c"); cd.type = "ORTHO"; cd.ortho_scale = size; cd.clip_end = 100
cam = bpy.data.objects.new("c", cd); cam.location = c + view * 5; cam.rotation_euler = rot.to_euler(); sc.collection.objects.link(cam); sc.camera = cam
for i, f in enumerate(a[:2]):
    before = set(bpy.data.objects)
    (bpy.ops.import_scene.fbx if f.lower().endswith('.fbx') else bpy.ops.import_scene.gltf)(filepath=os.path.abspath(f))
    new = [o for o in bpy.data.objects if o not in before]
    for o in list(new):
        if wire and o.type == "MESH":
            o.color = (.75, .75, .78, 1)
            if len(o.data.polygons) < 100000:
                import bmesh
                l = o.copy(); l.data = o.data.copy(); sc.collection.objects.link(l); l.color = (.02, .05, .12, 1); new.append(l)
                bm = bmesh.new(); bm.from_mesh(l.data); bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6); bm.to_mesh(l.data); bm.free()
                m = l.modifiers.new("w", "WIREFRAME"); m.thickness = size * .003; m.offset = 1; m.use_even_offset = False
    path = os.path.abspath(a[2])[:-4] + f"_{i}.png"; sc.render.filepath = path; bpy.ops.render.render(write_still=True); shots.append(path)
    for o in new: bpy.data.objects.remove(o)
import numpy as np
ims = [bpy.data.images.load(p) for p in shots]; h, wd = ims[0].size[1], ims[0].size[0]
px = [np.array(im.pixels[:], dtype=np.float32).reshape(h, wd, 4) for im in ims]
out = bpy.data.images.new("o", wd * 2, h); out.pixels.foreach_set(np.concatenate(px, 1).ravel()); out.filepath_raw = os.path.abspath(a[2]); out.file_format = "PNG"; out.save()
for p in shots: os.remove(p)
