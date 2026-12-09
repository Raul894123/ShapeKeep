"""python run_engine.py model.glb out.(glb|fbx) ENGINE TRIS TEX: one TRIS job with an engine profile, then checks the files."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.environ.get("BLENDER", r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
src, out, engine, tris, tex = sys.argv[1:6]; mode = sys.argv[6] if len(sys.argv) > 6 else "TRIS"; lods = int(sys.argv[7]) if len(sys.argv) > 7 else 0; out = os.path.abspath(out); stem = os.path.splitext(out)[0]
for f in os.listdir(os.path.dirname(out)):
    if f.startswith(os.path.basename(stem)): os.remove(os.path.join(os.path.dirname(out), f))
job = {"input": os.path.abspath(src), "output": out, "preview": stem + ".png", "report": stem + "_report.json", "mode": mode, "lods": lods, "target_tris": int(tris), "texture_size": int(tex), "engine": engine, "detail_density": float(os.environ.get("SK_DENSITY", 4)), "symmetry": os.environ.get("SK_SYM", "OFF"), "detail_spheres": json.loads(os.environ.get("SK_SPHERES", "null"))}
json.dump(job, open(stem + "_job.json", "w", encoding="utf-8")); t = time.time()
with open(stem + "_log.txt", "wb") as log:
    subprocess.run([B, "-b", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python", os.path.join(HERE, "..", "addon", "shapekeep", "worker.py"), "--", stem + "_job.json"], stdout=log, stderr=log)
a = json.load(open(job["report"], encoding="utf-8"))
if not a["ok"]: print(a["trace"]); sys.exit(1)
r = a["report"]; print(engine, os.path.basename(out), "passed", r["passed"], "bake", {k: v for k, v in r.get("bake", {}).items() if k not in ("uv", "images")}, "files", [os.path.basename(p) for p in r.get("texture_files", [])], "warn", r["warnings"], "shape", round(r["shape"]["worst_p95"] * 100, 4), r["shape"]["topology"]["tris"], "painted%", r.get("detail_painted_pct"), "rig", r.get("rig"), "keys", r.get("shape_keys"), "sym", r.get("symmetry"), "attempts", [(a["strategy"], a.get("symmetric"), a["passed"]) for a in r["attempts"]], "lods", [(l["level"], l["tris"], round(l["worst_p95"] * 100, 3), round(l["worst_region"] * 100, 3), l["passed"]) for l in r.get("lods", [])], f"{time.time() - t:.0f}s")
