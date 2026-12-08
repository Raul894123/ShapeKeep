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
    from shapekeep.core import bake, files, metrics, pipeline, preview
else:
    from .core import bake, files, metrics, pipeline, preview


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


def run(job):
    started = time.time()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.use_persistent_data = True  # several bakes look at the same heavy mesh
    original, warnings = files.load(job["input"])
    if job.get("action") == "analyze":
        report = {"topology": metrics.topology(original), "materials": len([m for m in original.data.materials if m])}
    else:
        result, report = pipeline.process(original, int(job["target_tris"]), job["mode"])
        if job.get("texture_size"):
            t = time.time()
            bpy.context.scene.render.engine = "CYCLES"
            device = _use_gpu()
            worst = report["shape"]["result_to_original"]["max"]
            report["bake"] = bake.transfer(original, result, int(job["texture_size"]), worst)
            report["bake"].update(device=device, seconds=round(time.time() - t, 1))
        files.save(result, job["output"])
        report["output"] = job["output"]
        if job["output"].lower().endswith(".fbx") and job.get("texture_size"):
            warnings.append("The normal map is in OpenGL format. In Unreal Engine, tick Flip Green Channel on it.")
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
