"""Open-Blender side of shoot_panel.py: process the showcase model from the panel, then screenshot the window."""
import bpy, os, sys
model, shot = sys.argv[sys.argv.index("--") + 1:][:2]
prefs = bpy.context.preferences.view
prefs.show_splash = False; prefs.language = "ru_RU"; prefs.use_translate_interface = True
def area3d():
    win = bpy.context.window_manager.windows[0]
    return win, next(a for a in win.screen.areas if a.type == "VIEW_3D")
def start():
    win, area = area3d(); space = area.spaces.active
    space.show_region_ui = True; space.shading.type = "SOLID"; space.overlay.show_wireframes = True
    try: next(r for r in area.regions if r.type == "UI").active_panel_category = "ShapeKeep"
    except AttributeError: pass  # read-only in Blender 5.3; the profile remembers the tab
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    with bpy.data.libraries.load(model) as (a, b): b.objects = a.objects
    for o in b.objects: bpy.context.collection.objects.link(o)
    obj = bpy.data.objects["mushrooms"]; bpy.context.view_layer.objects.active = obj; obj.select_set(True)
    s = bpy.context.scene.shapekeep
    s.preset = "GAME"; s.mode = "QUADS"; s.count = 10000; s.engine = "UNREAL"; s.lods = 2
    with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == "WINDOW")):
        bpy.ops.view3d.view_selected(); print("PAGE run", bpy.ops.shapekeep.run())
    return None
def wait():
    scene_jobs = next(m for n, m in sys.modules.items() if n.endswith("shapekeep.scene_jobs"))  # bl_ext.user_default.shapekeep
    job = scene_jobs.current
    if job is None or job.state == "running":
        return 2.0
    print("PAGE job", job.state, job.error)
    for o in bpy.context.view_layer.objects: o.select_set(False)
    win, area = area3d()
    with bpy.context.temp_override(window=win, area=area, region=next(r for r in area.regions if r.type == "WINDOW")):
        bpy.ops.view3d.view_all()
    bpy.app.timers.register(logged(click_tab), first_interval=1)
    return None
def click_tab():
    """The sidebar tab cannot be set from Python in 5.3, so click it (needs --enable-event-simulate)."""
    win, area = area3d()
    ui = next(r for r in area.regions if r.type == "UI")
    x, y = ui.x + ui.width - 12, ui.y + ui.height - 385  # the ShapeKeep tab, below Element, Tool, View and Animation
    for kind, value in (("MOUSEMOVE", "NOTHING"), ("LEFTMOUSE", "PRESS"), ("LEFTMOUSE", "RELEASE")):
        win.event_simulate(type=kind, value=value, x=x, y=y)
    bpy.app.timers.register(logged(shoot), first_interval=3)
    return None
def shoot():
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
        bpy.ops.screen.screenshot(filepath=shot)
    bpy.ops.wm.quit_blender()
def logged(function):
    def run():
        try:
            return function()
        except Exception:
            import traceback; print("PAGE error", traceback.format_exc(), flush=True)
            return None
    return run
def placeholder(): pass
bpy.app.timers.register(logged(start), first_interval=3, persistent=True)
bpy.app.timers.register(logged(wait), first_interval=8, persistent=True)
print("PAGE script loaded", flush=True)
