"""Render objects side by side in a throwaway scene.

Workbench shows the wireframe; Cycles shows the final look, because Workbench ignores normal maps.
"""
import bpy
from mathutils import Vector

from . import metrics


def _light(scene, rotation, made):
    """Low side light, so relief from normal maps is visible."""
    device = bpy.context.scene.cycles.device
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples, scene.cycles.use_denoising = device, 32, False
    scene.view_settings.view_transform = "Standard"
    world = bpy.data.worlds.new("SK_world")
    world.use_nodes = True
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.5, 0.52, 0.55, 1)
    background.inputs["Strength"].default_value = 0.6
    scene.world = world
    sun = bpy.data.objects.new("SK_sun", bpy.data.lights.new("SK_sun", "SUN"))
    sun.data.energy = 3.0
    sun.rotation_euler = (rotation @ Vector((-1.0, 0.8, 0.7)).to_track_quat("Z", "Y")).to_euler()
    made.append(sun)


def render(objects, path, wire=True, textured=False, width=700, height=800, direction=(0.5, -1.0, 0.35)):
    scene = bpy.data.scenes.new("SK_preview")
    made = []
    try:
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "TEXTURE" if textured else "OBJECT"
        scene.display.shading.background_type = "VIEWPORT"
        scene.display.shading.background_color = (0.35, 0.37, 0.4)
        scene.display.shading.show_cavity = True
        scene.render.resolution_x, scene.render.resolution_y = width * len(objects), height
        scene.render.filepath = path
        scene.render.image_settings.file_format = "PNG"
        view = Vector(direction).normalized()
        rotation = view.to_track_quat("Z", "Y")
        if textured:
            _light(scene, rotation, made)
        right = rotation @ Vector((1, 0, 0))
        size = metrics.bbox_diagonal(objects[0])
        for i, obj in enumerate(objects):
            shift = right * size * (i - (len(objects) - 1) / 2) - metrics.bbox_center(obj)
            solid = bpy.data.objects.new("SK_p", obj.data)
            solid.location, solid.color = shift, (0.75, 0.75, 0.78, 1)
            made.append(solid)
            if wire and len(obj.data.polygons) < 60_000:
                lines = bpy.data.objects.new("SK_w", obj.data)
                lines.location, lines.color = shift, (0.02, 0.05, 0.12, 1)
                mod = lines.modifiers.new("w", "WIREFRAME")
                mod.thickness, mod.offset, mod.use_even_offset = size * 0.0012, 1.0, False
                made.append(lines)
        cam_data = bpy.data.cameras.new("SK_cam")
        cam_data.type, cam_data.ortho_scale = "ORTHO", size * max(len(objects), height / width)
        cam_data.clip_end = size * 20
        cam = bpy.data.objects.new("SK_cam", cam_data)
        cam.location, cam.rotation_euler = view * size * 5, rotation.to_euler()
        made.append(cam)
        for obj in made:
            scene.collection.objects.link(obj)
        scene.camera = cam
        bpy.ops.render.render(write_still=True, scene=scene.name)
    finally:
        for obj in made:
            bpy.data.objects.remove(obj)
        if scene.world:
            bpy.data.worlds.remove(scene.world)
        bpy.data.scenes.remove(scene)
    return path
