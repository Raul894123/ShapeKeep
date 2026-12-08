"""python trace_bake.py model TRIS TEX out.fbx: runs the worker with a log of every slow step and its memory."""
import json, os, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
B = os.environ.get("BLENDER", r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
if "--" in sys.argv:
    import ctypes, functools
    sys.path.insert(0, os.path.join(HERE, "..", "addon"))
    from shapekeep import worker
    from shapekeep.core import bake, files, pipeline, preview, unwrap
    start = time.time()
    class M(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "commit", "peak_commit")]
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    def mem():
        m = M(); m.cb = ctypes.sizeof(m)
        ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(ctypes.windll.kernel32.GetCurrentProcess()), ctypes.byref(m), m.cb)
        return f"ws {m.ws / 2**30:.1f} commit {m.commit / 2**30:.1f} peak {m.peak_commit / 2**30:.1f} GB"
    def wrap(mod, name):
        f = getattr(mod, name)
        @functools.wraps(f)
        def g(*a, **k):
            t = time.time(); print(f"STEP {t - start:6.0f}s > {name} {[x for x in a if isinstance(x, (str, int, float))]}", mem(), flush=True)
            r = f(*a, **k); print(f"STEP {time.time() - start:6.0f}s < {name} {time.time() - t:.1f}s", mem(), flush=True); return r
        setattr(mod, name, g)
    for mod, names in ((unwrap, ["unwrap", "charts"]),
                       (bake, ["_bake", "_spread", "_store", "_collect", "_collect_tile"]), (files, ["load", "save"]), (pipeline, ["process"]), (preview, ["render"])):
        for n in names: wrap(mod, n)
    worker.main()
else:
    src, tris, tex, out = sys.argv[1:5]; out = os.path.abspath(out); stem = os.path.splitext(out)[0]
    for p in (out, stem + "_report.json"):
        if os.path.exists(p): os.remove(p)
    json.dump({"input": os.path.abspath(src), "output": out, "preview": stem + ".png", "report": stem + "_report.json", "mode": "TRIS", "target_tris": int(tris), "texture_size": int(tex)}, open(stem + "_job.json", "w", encoding="utf-8"))
    with open(stem + "_log.txt", "wb") as log:
        print("exit", subprocess.run([B, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python", os.path.abspath(__file__), "--", stem + "_job.json"], stdout=log, stderr=log).returncode)
