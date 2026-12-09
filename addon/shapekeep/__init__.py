"""ShapeKeep: turn huge generated models into light ones without losing shape."""


def _tick():
    import bpy
    from . import bridge, scene_jobs
    bridge.tick()
    job = scene_jobs.current
    batch = scene_jobs.batch
    if job and job.state == "running" or batch and not batch.finished:
        if job and job.state == "running":
            try:
                job.update()
            except Exception as exc:
                job.state, job.error = "error", str(exc)
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    return 0.5


def register():
    import bpy
    from . import ui
    for cls in ui.CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.shapekeep = bpy.props.PointerProperty(type=ui.ShapeKeepSettings)
    bpy.app.translations.register(__package__, ui.TRANSLATIONS)
    bpy.app.timers.register(_tick, persistent=True)


def unregister():
    import bpy
    from . import bridge, scene_jobs, ui
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
    bridge.stop()
    scene_jobs.discard()
    scene_jobs.discard_batch()
    bpy.app.translations.unregister(__package__)
    del bpy.types.Scene.shapekeep
    for cls in reversed(ui.CLASSES):
        bpy.utils.unregister_class(cls)
