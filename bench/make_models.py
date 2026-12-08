"""Synthetic stand-ins for AI-generated meshes: dense, evenly tessellated, sometimes broken."""
import bpy, math, os, sys
from mathutils import Vector
OUT = sys.argv[sys.argv.index("--") + 1]

def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def cyl(a, b, r):
    a, b = Vector(a), Vector(b)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=1, location=(a + b) / 2)
    o = bpy.context.object
    o.scale = (r, r, (b - a).length / 2 + r)
    o.rotation_euler = (b - a).to_track_quat("Z", "Y").to_euler()
    return o

def join(objs, name):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1: bpy.ops.object.join()
    o = bpy.context.object
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    o.name = name
    return o

def densify(o, voxel, noise):
    o.data.remesh_voxel_size = voxel
    bpy.ops.object.voxel_remesh()
    if noise:
        tex = bpy.data.textures.new("n", "CLOUDS"); tex.noise_scale = 0.12
        m = o.modifiers.new("d", "DISPLACE"); m.texture = tex; m.strength = noise; m.mid_level = 0.5
        bpy.ops.object.modifier_apply(modifier=m.name)
    m = o.modifiers.new("t", "TRIANGULATE"); bpy.ops.object.modifier_apply(modifier=m.name)

def save(o):
    path = os.path.join(OUT, o.name + ".blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    print("MODEL", o.name, len(o.data.polygons))

# 1. Hand: thin fingers with narrow gaps.
clear()
parts = [cyl((0, 0, 0), (0, 0, 0.7), 0.42)]
parts[0].scale.y *= 0.45
for i, (x, l) in enumerate([(-0.33, .75), (-0.11, .95), (0.11, .9), (0.33, .65)]):
    parts.append(cyl((x, 0, 0.8), (x * 1.15, 0.05, 0.9 + l), 0.085))
parts.append(cyl((0.35, 0, 0.2), (0.85, 0.05, 0.75), 0.095))
o = join(parts, "hand"); densify(o, 0.0065, 0.015); save(o)

# 2. Hard surface: bevelled box, cut-outs, pipe, thin fins.
clear()
bpy.ops.mesh.primitive_cube_add(size=1); body = bpy.context.object; body.scale = (1.6, 0.7, 0.6)
bpy.ops.object.transform_apply(scale=True)
for loc, sc in [((0.4, -0.35, 0.1), (0.5, 0.2, 0.25)), ((-0.45, 0, 0.3), (0.35, 0.4, 0.2))]:
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc); c = bpy.context.object; c.scale = sc
    bpy.context.view_layer.objects.active = body
    m = body.modifiers.new("b", "BOOLEAN"); m.object = c; m.operation = "DIFFERENCE"
    bpy.ops.object.modifier_apply(modifier=m.name); bpy.data.objects.remove(c)
m = body.modifiers.new("bv", "BEVEL"); m.width = 0.015; m.segments = 2
bpy.context.view_layer.objects.active = body; bpy.ops.object.modifier_apply(modifier=m.name)
parts = [body]
bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.12, depth=1.1, location=(1.1, 0, 0), rotation=(0, math.pi / 2, 0)); parts.append(bpy.context.object)
for i in range(5):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(-0.1 + i * 0.12, 0.1, 0.36)); f = bpy.context.object; f.scale = (0.025, 0.4, 0.16); parts.append(f)
o = join(parts, "hardsurface"); densify(o, 0.006, 0); save(o)

# 3. Messy: body with strap, thin strands, floating specks, open and non-manifold geometry.
clear()
bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.6); parts = [bpy.context.object]
bpy.ops.mesh.primitive_torus_add(major_radius=0.64, minor_radius=0.025, major_segments=96, minor_segments=16, rotation=(0.6, 0.3, 0)); parts.append(bpy.context.object)
for i in range(14):
    a = i / 14 * math.tau
    parts.append(cyl((0.3 * math.cos(a), 0.3 * math.sin(a), 0.5), (0.75 * math.cos(a), 0.75 * math.sin(a), 1.0), 0.018))
o = join(parts, "messy"); densify(o, 0.006, 0.01)
junk = []
for i in range(25):
    a = i * 2.4
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=0.006, location=(0.9 * math.cos(a), 0.9 * math.sin(a), -0.5 + i * 0.05)); junk.append(bpy.context.object)
o = join([o] + junk, "messy")
import bmesh
bm = bmesh.new(); bm.from_mesh(o.data); bm.faces.ensure_lookup_table()
n = len(bm.faces)
bmesh.ops.delete(bm, geom=[bm.faces[i] for i in range(1000, n // 2, 9973)], context="FACES_ONLY")
bm.edges.ensure_lookup_table()
for e in [bm.edges[i] for i in range(500, len(bm.edges) // 2, 20011)]:
    v = bm.verts.new(e.verts[0].co + Vector((0, 0, 0.01))); bm.faces.new((e.verts[0], e.verts[1], v))
bm.to_mesh(o.data); bm.free(); save(o)
