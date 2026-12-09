"""Runs one job in a background Blender: blender -b --factory-startup --python worker.py -- job.json

The panel and the MCP server both use this, so a hang or crash never touches the user's open scene.
"""
import json
import os
import sys
import time
import traceback

import bpy

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from shapekeep.core import bake, files, lods, metrics, pipeline, preview, remesh, rig, shapes
else:
    from .core import bake, files, lods, metrics, pipeline, preview, remesh, rig, shapes


def _use_gpu():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        found = [d for d in prefs.devices if d.type == kind]
        if found:
            for device in prefs.devices:
                device.use = device.type == kind
            bpy.context.scene.cycles.device = "GPU"
            return kind
    return "CPU"


POSED_LIMIT = 0.006  # of the diagonal, mean in the worst small area, with every bone bent


def _posed(original, result, skeleton):
    """Bend the rig and compare: weights copied wrongly show up only when the model moves."""
    mod = original.modifiers.new("SK_pose", "ARMATURE")
    mod.object = skeleton
    try:
        posed = rig.pose_check(original, result, skeleton, metrics.compare)
    finally:
        original.modifiers.remove(mod)
    posed["posed_passed"] = posed["worst_region"] <= POSED_LIMIT
    return posed


def run(job):
    started = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.use_persistent_data = True  # several bakes look at the same heavy mesh
    original, warnings = files.load(job["input"])
    if job.get("action") == "analyze":
        report = {"topology": metrics.topology(original), "materials": len([m for m in original.data.materials if m])}
    else:
        if job.get("detail_spheres"):
            remesh.paint_spheres(original, job["detail_spheres"])
        result, report = pipeline.process(original, int(job["target_tris"]), job["mode"],
                                          detail_density=float(job.get("detail_density", remesh.DETAIL_DENSITY)),
                                          mirror=job.get("symmetry", "OFF"))
        if job.get("texture_size"):
            t = time.time()
            bpy.context.scene.render.engine = "CYCLES"
            device = _use_gpu()
            worst = report["shape"]["result_to_original"]["max"]
            report["bake"] = bake.transfer(original, result, int(job["texture_size"]), worst, job.get("engine", "GLTF"))
            report["bake"].update(device=device, seconds=round(time.time() - t, 1))
        objects = [result]
        lod_tris = job.get("lod_tris") or lods.budgets(int(job["target_tris"]), int(job.get("lods", 0)))
        if lod_tris:
            mirror = report.get("symmetry") if (report.get("symmetry") or {}).get("applied") else None
            extra, report["lods"] = lods.make(original, result, int(job["target_tris"]), lod_tris, pipeline.Limits(), mirror=mirror)
            # Unity groups meshes that end in _LOD0, _LOD1 and so on.
            result.name = f"{result.name}_LOD0"
            objects += extra
        skeleton = files.armature(original)
        if rig.deform_groups(original, skeleton):
            report["rig"] = rig.transfer(original, result, skeleton)
            for lod in objects[1:]:
                rig.transfer(original, lod, skeleton)
            if skeleton:
                report["rig"].update(_posed(original, result, skeleton))
                objects.append(skeleton)
        meshes = [o for o in objects if o.type == "MESH"]
        report["shape_keys"] = shapes.transfer(original, meshes)
        if report["shape_keys"]:
            report["shape_keys"].update(shapes.check(original, result, metrics.compare))
            report["shape_keys"]["passed"] = report["shape_keys"]["worst_region"] <= POSED_LIMIT
        files.save(objects, job["output"])
        report["output"] = job["output"]
        if job.get("texture_size"):
            report["texture_files"] = files.save_textures(report["bake"]["images"], job["output"], job.get("engine", "GLTF"))
        if job.get("preview"):
            stem = os.path.splitext(job["preview"])[0]
            report["previews"] = [preview.render([original, result], stem + "_shape.png")]
            if job.get("texture_size"):
                report["previews"].append(preview.render([original, result], stem + "_textured.png", wire=False, textured=True))
    report["warnings"] = warnings
    report["total_seconds"] = round(time.time() - started, 1)
    return report


def main():
    with open(sys.argv[sys.argv.index("--") + 1], encoding="utf-8") as handle:
        job = json.load(handle)
    try:
        answer = {"ok": True, "report": run(job)}
    except Exception as exc:
        answer = {"ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
    with open(job["report"], "w", encoding="utf-8") as handle:
        json.dump(answer, handle, indent=1)


if __name__ == "__main__":
    main()
