"""Run a job for an object in the open scene and bring the result back next to it."""
import os
import shutil

import bpy

from . import jobs

current = None


class SceneJob:
    def __init__(self, obj, **settings):
        self.source_name = obj.name
        self.state = "running"
        self.report = None
        self.error = ""
        self.result_name = ""
        folder = jobs.tempfile.mkdtemp(prefix="shapekeep_")
        source = os.path.join(folder, "input.blend")
        _export(obj, source)
        self.job = jobs.Job(bpy.app.binary_path, {
            "input": source, "output": os.path.join(folder, "result.blend"),
            "preview": os.path.join(folder, "preview.png"),
            **settings}, folder)

    def update(self):
        if self.state != "running":
            return
        answer = self.job.poll()
        if answer is None:
            return
        if not answer["ok"]:
            self.state, self.error = "error", answer["error"]
            return
        self.report = answer["report"]
        self._import_result()
        self.state = "done"

    def _import_result(self):
        with bpy.data.libraries.load(self.job.spec["output"]) as (source, target):
            target.objects = source.objects
        made = sorted(target.objects, key=lambda o: o.name)
        result = next((o for o in made if not o.name[-1].isdigit() or o.name.endswith("_LOD0")), made[0])
        original = bpy.data.objects.get(self.source_name)
        collections = original.users_collection if original else ()
        home = collections[0] if collections else bpy.context.scene.collection
        name = f"{self.source_name}_SK" + ("" if self.report["passed"] else "_CHECK")
        for obj in made:
            home.objects.link(obj)
            if obj is not result:
                obj.name = name + obj.name[obj.name.rfind("_LOD"):]
                obj.hide_set(True)  # the LODs sit in the same place; show them from the outliner
        result.name = name + ("_LOD0" if len(made) > 1 else "")
        self.result_name = result.name
        # A rejected result must not quietly take the original's place.
        if original and self.report["passed"]:
            original.hide_set(True)
            original.select_set(False)
            result.select_set(True)
            bpy.context.view_layer.objects.active = result

    def status(self):
        return {"state": self.state, "object": self.source_name, "result_object": self.result_name,
                "seconds": round(self.job.elapsed), "error": self.error, "report": self.report}


def _export(obj, path):
    """Write what the user sees (modifiers applied), without parents or animation."""
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    world = obj.matrix_world.copy()
    copy = obj.copy()
    baked = None
    if obj.modifiers or obj.data.shape_keys:
        baked = bpy.data.meshes.new_from_object(evaluated)
        copy.data = baked
    copy.parent = None
    copy.modifiers.clear()
    copy.constraints.clear()
    copy.animation_data_clear()
    copy.matrix_world = world
    try:
        bpy.data.libraries.write(path, {copy}, path_remap="ABSOLUTE")
    finally:
        bpy.data.objects.remove(copy)
        if baked:
            bpy.data.meshes.remove(baked)


def start(obj, **settings):
    global current
    if current and current.state == "running":
        raise RuntimeError("another job is still running")
    if obj is None or obj.type != "MESH" or not obj.data.polygons:
        raise RuntimeError("select a mesh object first")
    if obj.mode != "OBJECT":
        raise RuntimeError("leave Edit Mode first")
    discard()
    current = SceneJob(obj, **settings)
    return current


def discard():
    global current
    if current:
        current.job.cancel()
        shutil.rmtree(current.job.folder, ignore_errors=True)
        current = None
