"""Run one method on one model in its own Blender process; prints a RESULT json line."""
import bpy, sys, os, json, time, ctypes
from ctypes import wintypes
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "addon"))
from shapekeep.core import metrics, remesh

def peak_mb():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in
            ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile")]
    pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
    k = ctypes.WinDLL("kernel32"); k.GetCurrentProcess.restype = wintypes.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return round(pmc.peak_pagefile / 2**20)

method, tris, out = sys.argv[sys.argv.index("--") + 1:][:3]
tris = int(tris)
src = next(o for o in bpy.data.objects if o.type == "MESH")
rec = {"model": src.name, "method": method, "in_tris": len(src.data.polygons)}
work = remesh.duplicate(src, "work")
t = time.time()
try:
    steps = method.split("+")
    if steps[0] == "dec":
        remesh.decimate(work, tris)
    else:
        if steps[0] == "dec_qf": remesh.decimate(work, 150000)
        elif steps[0] == "vox_qf": remesh.voxel(work, metrics.bbox_diagonal(src) / 300)
        remesh.quadriflow(work, tris // 2, sharp="sharp" in steps)
    if "proj" in steps: remesh.project_back(work, src)
    rec["sec"] = round(time.time() - t, 1); rec["peak_mb"] = peak_mb()
    rec["report"] = metrics.compare(src, work)
    bpy.data.objects.remove(src)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, f"{rec['model']}__{method}.blend"))
except remesh.RemeshError as e:
    rec["sec"] = round(time.time() - t, 1); rec["error"] = str(e).strip()
print("RESULT " + json.dumps(rec))
