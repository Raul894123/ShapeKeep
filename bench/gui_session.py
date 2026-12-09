"""Open-Blender side of the end-to-end test: load a model, switch the bridge on, screenshot on request, quit."""
import bpy, os, sys
model, flag = sys.argv[sys.argv.index("--") + 1:][:2]
bpy.context.preferences.view.show_splash = False
bpy.context.preferences.view.language = "ru_RU"; bpy.context.preferences.view.use_translate_interface = True
def setup():
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    bpy.ops.import_scene.gltf(filepath=model)
    bpy.ops.shapekeep.bridge()
    win = bpy.context.window_manager.windows[0]; area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    area.spaces.active.show_region_ui = True; area.spaces.active.shading.type = "MATERIAL"
    with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == "WINDOW")): bpy.ops.view3d.view_all()
    open(flag + ".ready", "w").close()
def watch():
    if not os.path.exists(flag + ".shot"): return 0.5
    win = bpy.context.window_manager.windows[0]; area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
    try: next(r for r in area.regions if r.type == "UI").active_panel_category = "ShapeKeep"
    except Exception as e: print("CATEGORY", e)
    try:
        with bpy.context.temp_override(window=win, area=area): bpy.ops.screen.region_toggle(region_type="UI") if not area.spaces.active.show_region_ui else None
        bpy.context.scene.shapekeep.folder = os.path.dirname(model); bpy.context.scene.shapekeep.lods = 2; bpy.context.scene.shapekeep.engine = "UNREAL"
    except Exception as e: print("PANEL", e)
    area.tag_redraw(); bpy.app.timers.register(shoot, first_interval=4)
def shoot():
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]): bpy.ops.screen.screenshot(filepath=flag + ".png")
    for o in bpy.data.objects: print("OBJ", o.name, o.type, "hidden" if o.hide_get() else "visible", "parent", o.parent.name if o.parent else None, [(m.type, m.object.name if getattr(m, "object", None) else None) for m in o.modifiers], "groups", len(o.vertex_groups), "keys", [k.name for k in o.data.shape_keys.key_blocks] if o.type == "MESH" and o.data.shape_keys else None)
    bpy.ops.wm.quit_blender()
bpy.app.timers.register(setup, first_interval=2); bpy.app.timers.register(watch, first_interval=3)
