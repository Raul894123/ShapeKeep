"""python run_file.py model.glb MODE TRIS [TEX] [TAG]: run the worker on any file and print a short report."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get("BLENDER", r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
src, mode, tris = sys.argv[1:4]
tex = int(sys.argv[4]) if len(sys.argv) > 4 else 2048
tag = sys.argv[5] if len(sys.argv) > 5 else "run"
out = os.path.join(HERE, "real"); os.makedirs(out, exist_ok=True)
stem = os.path.join(out, f"{tag}_{mode}_{tris}")
job = {"input": os.path.abspath(src), "output": stem + ".glb", "preview": stem + ".png", "report": stem + "_report.json",
       "mode": mode, "target_tris": int(tris), "texture_size": tex}
with open(stem + "_job.json", "w", encoding="utf-8") as f: json.dump(job, f)
if os.path.exists(job["report"]): os.remove(job["report"])
t = time.time()
with open(stem + "_log.txt", "wb") as log:
    p = subprocess.run([BLENDER, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python", os.path.join(HERE, "..", "addon", "shapekeep", "worker.py"), "--", stem + "_job.json"],
                       stdout=log, stderr=subprocess.STDOUT, timeout=1800)
if not os.path.exists(job["report"]):
    print("NO REPORT", p.returncode, open(stem + "_log.txt", encoding="utf-8", errors="replace").read()[-1500:]); sys.exit(1)
a = json.load(open(job["report"], encoding="utf-8"))
if not a["ok"]: print(a["trace"]); sys.exit(1)
r = a["report"]; s = r["shape"]
print(tag, mode, "PASSED" if r["passed"] else "FAILED", r["strategy"], r["input"]["tris"], "->", s["topology"], f"{time.time()-t:.0f}s")
print("  cleaning", {k: v for k, v in r["cleaning"].items() if k != "shape"}, "lost", r["cleaning"]["shape"]["original_to_result"]["lost_pct"])
for x in r["attempts"]:
    if x.get("error"): print("  try", x["strategy"], "ERR", x["error"][:200]); continue
    q = x["shape"]; print(f"  try {x['strategy']} ok={x['passed']} tris={q['topology']['tris']} quads={q['topology']['quad_pct']:.0f}% p95={q['worst_p95']*100:.3f}% max={q['worst_max']*100:.2f}% region={q['worst_region']['mean']*100:.3f}% lost={q['original_to_result']['lost_pct']:.3f}/{q['result_to_original']['lost_pct']:.3f} gaps={x['gaps']['filled_regions']} thin={x['thin']['regions']} folds={x['folds']['area_pct']:.3f}/{x['folds']['thin_pct']:.3f}% open={q['topology']['open_edges']} {x['seconds']}s")
    for pr in x["problems"]: print("      ", pr)
print("  bake", r.get("bake"), "warn", r["warnings"], "out MB", round(os.path.getsize(job["output"]) / 1e6, 1))
