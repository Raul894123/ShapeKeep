"""blender -b --factory-startup --python make_showcase.py -- out.blend: a made-up dense model in the style of an
AI generator's output (mushrooms on a mossy stone), for the pictures on the project page. Nothing in it comes from anyone else."""
import bpy, bmesh, sys, os, math
from mathutils import Vector, noise
out = sys.argv[sys.argv.index("--") + 1]
bpy.ops.wm.read_factory_settings(use_empty=True)
parts = []
def add(obj): parts.append(obj); return obj
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=1.0, location=(0, 0, 0.15)); rock = add(bpy.context.object)
rock.scale = (1.35, 1.1, 0.45)
mushrooms = [((0.15, 0.05, 0.45), 0.95, 0.55, 0.0), ((-0.6, 0.25, 0.4), 0.6, 0.36, 0.25), ((0.75, -0.3, 0.35), 0.45, 0.28, -0.3),
             ((-0.25, -0.55, 0.35), 0.32, 0.2, 0.15), ((0.55, 0.55, 0.38), 0.38, 0.22, -0.2)]
shapes = [("stone", Vector((0, 0, 0.15)), None, Vector((1.35, 1.1, 0.45)))]
for (x, y, z), height, cap, tilt in mushrooms:
    bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=cap * 0.32, radius2=cap * 0.22, depth=height, location=(x, y, z + height / 2))
    stem = add(bpy.context.object); stem.rotation_euler = (tilt * 0.3, tilt, 0)
    top = Vector((x, y, z)) + stem.rotation_euler.to_matrix() @ Vector((0, 0, height))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=cap, location=top)
    c = add(bpy.context.object); c.scale = (1, 1, 0.55); c.rotation_euler = stem.rotation_euler
    rot = stem.rotation_euler.to_matrix()
    shapes.append(("stem", Vector((x, y, z)), top, cap * 0.32))
    shapes.append(("cap", top, rot, Vector((cap, cap, cap * 0.55))))
for o in parts:
    o.select_set(True)
bpy.context.view_layer.objects.active = rock
bpy.ops.object.convert(target="MESH"); bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
bpy.ops.object.join()
obj = bpy.context.object
m = obj.modifiers.new("v", "REMESH"); m.mode = "VOXEL"; m.voxel_size = 0.0075
bpy.ops.object.modifier_apply(modifier="v")
def kind(p):
    """0 stone, 1 stem, 2 cap: the part the point is most inside of."""
    best, which = 1e9, 0
    for name, a, b, r in shapes:
        if name == "stone":
            d = Vector(((p - a).x / r.x, (p - a).y / r.y, (p - a).z / r.z)).length - 1
        elif name == "cap":
            q = b.transposed() @ (p - a); d = Vector((q.x / r.x, q.y / r.y, q.z / r.z)).length - 1
        else:
            t = max(0.0, min(1.0, (p - a).dot(b - a) / (b - a).length_squared)); d = (p - (a + (b - a) * t)).length / r - 1
        if d < best:
            best, which = d, {"stone": 0, "stem": 1, "cap": 2}[name]
    return which
bm = bmesh.new(); bm.from_mesh(obj.data)
kinds = []
for v in bm.verts:
    p = v.co.copy(); k = kind(p); kinds.append(k)
    rough = noise.fractal(p * 3.0, 0.6, 2.0, 5) * 0.035 if k == 0 else noise.noise(p * 9.0) * 0.006
    v.co += v.normal * (rough + noise.noise(p * 40.0) * 0.0025)  # bumpy stone, smooth caps, fine grain everywhere
bmesh.ops.triangulate(bm, faces=bm.faces[:])
bm.to_mesh(obj.data); bm.free(); obj.data.update()
attr = obj.data.attributes.new("kind", "FLOAT", "POINT"); attr.data.foreach_set("value", [float(k) for k in kinds])
obj.name = "mushrooms"
# Colour from the part and position, so nothing needs UVs: red caps with pale spots, cream stems, mossy grey stone.
mat = bpy.data.materials.new("mushrooms"); mat.use_nodes = True
nt = mat.node_tree; n = nt.nodes; L = nt.links
bsdf = n["Principled BSDF"]
geo = n.new("ShaderNodeNewGeometry"); at = n.new("ShaderNodeAttribute"); at.attribute_name = "kind"
cap = n.new("ShaderNodeMapRange"); cap.inputs[1].default_value, cap.inputs[2].default_value = 1.4, 1.6; L.new(at.outputs["Fac"], cap.inputs[0])
stone = n.new("ShaderNodeMapRange"); stone.inputs[1].default_value, stone.inputs[2].default_value = 0.4, 0.6; L.new(at.outputs["Fac"], stone.inputs[0])
vor = n.new("ShaderNodeTexVoronoi"); vor.inputs["Scale"].default_value = 9.0; L.new(geo.outputs["Position"], vor.inputs["Vector"])
spot = n.new("ShaderNodeMapRange"); spot.inputs[1].default_value, spot.inputs[2].default_value = 0.12, 0.18; L.new(vor.outputs["Distance"], spot.inputs[0])
moss = n.new("ShaderNodeTexNoise"); moss.inputs["Scale"].default_value = 4.0; L.new(geo.outputs["Position"], moss.inputs["Vector"])
def mix(a, b, f):
    node = n.new("ShaderNodeMix"); node.data_type = "RGBA"
    if isinstance(a, tuple): node.inputs[6].default_value = a
    else: L.new(a, node.inputs[6])
    if isinstance(b, tuple): node.inputs[7].default_value = b
    else: L.new(b, node.inputs[7])
    L.new(f, node.inputs[0]); return node.outputs[2]
rock_col = mix((0.28, 0.29, 0.27, 1), (0.18, 0.32, 0.12, 1), moss.outputs["Fac"])
capcol = mix((0.93, 0.88, 0.78, 1), (0.72, 0.08, 0.05, 1), spot.outputs[0])
col = mix(rock_col, (0.86, 0.80, 0.68, 1), stone.outputs[0])
col = mix(col, capcol, cap.outputs[0])
L.new(col, bsdf.inputs["Base Color"])
bsdf.inputs["Roughness"].default_value = 0.55
obj.data.materials.append(mat)
print("SHOW", len(obj.data.polygons), "triangles")
bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(out))
