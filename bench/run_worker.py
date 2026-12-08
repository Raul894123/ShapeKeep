import json, subprocess, sys, os, time
HERE = os.path.dirname(os.path.abspath(__file__)); B = os.environ.get("BLENDER", r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
name, mode, tris = sys.argv[1:4]; out = os.path.join(HERE, "out"); stem = os.path.join(out, f"{name}_{mode}")
job = {"input": os.path.join(HERE, "models", name + ".glb"), "output": os.path.join(out, "fbx", name + ".fbx") if "--fbx" in sys.argv else stem + ".glb", "preview": stem + ".png", "report": stem + "_report.json", "mode": mode, "target_tris": int(tris), "texture_size": 2048}
json.dump(job, open(stem + "_job.json", "w", encoding="utf-8"))
if os.path.exists(job["report"]): os.remove(job["report"])
p = subprocess.run([B, "--background", "--factory-startup", "--python", os.path.join(HERE, "..", "addon", "shapekeep", "worker.py"), "--", stem + "_job.json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=500)
if not os.path.exists(job["report"]): print("NO REPORT", p.returncode, (p.stdout + p.stderr)[-1500:]); sys.exit(1)
a = json.load(open(job["report"], encoding="utf-8"))
if not a["ok"]: print(a["trace"]); sys.exit(1)
r = a["report"]; s = r["shape"]; f, b = s["original_to_result"], s["result_to_original"]
print(name, mode, "passed", r["passed"], r["strategy"], "in", r["input"]["tris"], "out", s["topology"], f"o>r p95={f['p95']*100:.3f}% max={f['max']*100:.2f}% lost={f['lost_pct']:.2f}% r>o p95={b['p95']*100:.3f}% lost={b['lost_pct']:.2f}%")
print("  cleaning", {k: v for k, v in r["cleaning"].items() if k != "shape"})
for x in r["attempts"]: print("  try", x["strategy"], x["passed"], x.get("error") or (f"tris={x['shape']['topology']['tris']} p95={x['shape']['worst_p95']*100:.3f}% max={x['shape']['worst_max']*100:.2f}% region={x['shape']['worst_region']['mean']*100:.3f}% problems={[q['problem'] for q in x['problems']]} {x['seconds']}s"))
print("  bake", r.get("bake"), "warnings", r["warnings"], "total", r["total_seconds"], "s; glb KB", os.path.getsize(job["output"]) // 1024)
