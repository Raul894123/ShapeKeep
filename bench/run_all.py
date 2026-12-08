"""Run every method on every model, one Blender process at a time."""
import subprocess, sys, os, json, glob
HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get("BLENDER", r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
METHODS = ["dec", "dec_qf", "dec_qf+proj", "dec_qf+sharp+proj", "vox_qf", "vox_qf+proj"]
TRIS, TIMEOUT = "10000", 240
out = os.path.join(HERE, "out"); os.makedirs(out, exist_ok=True)
with open(os.path.join(HERE, "results.jsonl"), "w", encoding="utf-8") as log:
    for model in sorted(glob.glob(os.path.join(HERE, "models", "*.blend"))):
        for method in METHODS:
            name = os.path.basename(model)[:-6]
            cmd = [BLENDER, "--background", "--factory-startup", model, "--python-exit-code", "1",
                   "--python", os.path.join(HERE, "run_method.py"), "--", method, TRIS, out]
            try:
                p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT)
                line = next((l[7:] for l in p.stdout.splitlines() if l.startswith("RESULT ")), None)
                rec = json.loads(line) if line else {"model": name, "method": method, "error": f"exit {p.returncode}: " + (p.stdout + p.stderr)[-600:]}
            except subprocess.TimeoutExpired:
                rec = {"model": name, "method": method, "error": f"timeout {TIMEOUT}s"}
            log.write(json.dumps(rec) + "\n"); log.flush()
            if "error" in rec:
                print(f"{name:12} {method:18} ERROR {rec['error']}", flush=True); continue
            r = rec["report"]; f, b, t = r["original_to_result"], r["result_to_original"], r["topology"]
            print(f"{name:12} {method:18} tris={t['tris']:6} quad={t['quad_pct']:5.1f}% "
                  f"o>r p95={f['p95']*100:.3f}% max={f['max']*100:.2f}% lost={f['lost_pct']:.2f}% nrm={f['normal_deg']:.1f} | "
                  f"r>o p95={b['p95']*100:.3f}% max={b['max']*100:.2f}% | open={t['open_edges']} nm={t['nonmanifold_edges']} {rec['sec']}s {rec['peak_mb']}MB", flush=True)
