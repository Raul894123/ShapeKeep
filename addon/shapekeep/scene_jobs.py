"""Run a job for an object in the open scene and bring the result back next to it."""
import os
import shutil

import bpy

from . import jobs, safety

current = None
batch = None


class SceneJob:
    def __init__(self, obj, **settings):
        self.source_name = obj.name
        rigs = [m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object]
        self.armature_name = rigs[0].name if rigs else ""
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
        armature = bpy.data.objects.get(self.armature_name)
        if armature is not None:
            from .core import rig
            for obj in made:
                if obj.vertex_groups:
                    rig.bind(obj, armature)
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
    """Write what the user sees (modifiers applied) in the rest pose, with its weights, without parents or animation.
    Shape keys are kept when the only modifiers are rigs; other modifiers have to be applied, and that drops them."""
    rigs = [m for m in obj.modifiers if m.type == "ARMATURE" and m.show_viewport]
    for mod in rigs:
        mod.show_viewport = False
    try:
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        world = obj.matrix_world.copy()
        copy = obj.copy()
        baked = None
        only_rigs = all(m.type == "ARMATURE" or not m.show_viewport for m in obj.modifiers)
        if obj.data.shape_keys and only_rigs:
            baked = obj.data.copy()  # the copy has its own shape keys, set to the rest shape below
            for block in baked.shape_keys.key_blocks:
                block.value = 0.0
            copy.data = baked
        elif obj.modifiers or obj.data.shape_keys:
            baked = bpy.data.meshes.new_from_object(evaluated)
            copy.data = baked
    finally:
        for mod in rigs:
            mod.show_viewport = True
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
    if obj.mode == "WEIGHT_PAINT":
        bpy.ops.object.mode_set(mode="OBJECT")  # painting detail ends where the job starts
    if obj.mode != "OBJECT":
        raise RuntimeError("leave Edit Mode first")
    discard()
    current = SceneJob(obj, **settings)
    return current


def start_batch(folder, output_folder, extension, **settings):
    """Every model in folder, one after another, into output_folder. Returns the number of files."""
    global batch
    if batch and not batch.finished:
        raise RuntimeError("a folder is still being processed")
    if current and current.state == "running":
        raise RuntimeError("another job is still running")
    inputs = safety.input_folder(folder)
    outputs = safety.batch_outputs(inputs, output_folder, extension, settings["engine"], settings["texture_size"])
    batch = jobs.Batch(bpy.app.binary_path, [dict(settings, input=i, output=o) for i, o in zip(inputs, outputs)])
    return len(inputs)


def discard_batch():
    global batch
    if batch:
        batch.discard()
        batch = None


def discard():
    global current
    if current:
        current.job.cancel()
        shutil.rmtree(current.job.folder, ignore_errors=True)
        current = None
