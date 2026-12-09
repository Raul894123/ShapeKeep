"""Drive the installed MCP server exactly like an AI client would."""
import json, subprocess, sys, os, time, base64
HERE = os.path.dirname(os.path.abspath(__file__)); B = r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"
out = os.path.join(HERE, "out"); prof = os.path.join(HERE, "profile"); flag = os.path.join(out, "gui")
for e in (".ready", ".shot", ".png"):
    if os.path.exists(flag + e): os.remove(flag + e)
env = dict(os.environ, BLENDER_USER_RESOURCES=prof); zipf = [os.path.join(HERE, "..", "dist", f) for f in os.listdir(os.path.join(HERE, "..", "dist")) if f.endswith(".zip")][0]
r = subprocess.run([B, "--command", "extension", "install-file", "-r", "user_default", "--enable", os.path.abspath(zipf)], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace"); print("install", r.returncode, r.stdout.strip()[-200:])
server = os.path.join(prof, "extensions", "user_default", "shapekeep", "mcp_server.py"); print("server installed", os.path.exists(server))
srv = subprocess.Popen([sys.executable, server], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"); n = 0
def rpc(method, **params):
    global n; n += 1; srv.stdin.write(json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}) + "\n"); srv.stdin.flush(); return json.loads(srv.stdout.readline())["result"]
def call(name, **a):
    r = rpc("tools/call", name=name, arguments=a); c = r["content"]
    if r.get("isError"): return "TOOL ERROR: " + c[0]["text"]
    return c if c[0]["type"] == "image" else json.loads(c[0]["text"])
def wait(job):
    while True:
        r = call("get_report", job_id=job, wait_seconds=40)
        if isinstance(r, str) or r["state"] != "running": return r
print("init", rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "0"})["serverInfo"], [t["name"] for t in rpc("tools/list")["tools"]])
print("no scene ->", call("list_scene_objects"))
src = os.path.join(HERE, "models", "hardsurface.glb"); print("analyze", call("analyze_model", path=src))
print("overwrite ->", call("process_model", path=src, output=src))
print("unknown ->", call("process_model", path=src, output=src + "x.glb", polycount=5))
print("bad symmetry ->", call("process_model", path=src, output=src + "x.glb", symmetry="left"))
dst = os.path.join(out, "mcp_result.glb")
if os.path.exists(dst): os.remove(dst)
j = call("process_model", path=src, output=dst, target_tris=8000, mode="TRIS", texture_size=1024, symmetry="AUTO"); print("start", j, "| second ->", call("process_model", path=src, output=dst + ".glb"))
r = wait(j["job_id"]); print("file job", r["state"], r.get("error") or (r["report"]["passed"], r["report"]["strategy"], r["report"]["shape"]["topology"]["tris"], r["report"]["total_seconds"], r["report"].get("symmetry")), os.path.exists(dst))
import shutil, tempfile
fin, fout = tempfile.mkdtemp(), tempfile.mkdtemp()
for name in ("hardsurface.glb", "messy.glb"): shutil.copy(os.path.join(HERE, "models", name), fin)
print("folder same ->", call("process_folder", folder=fin, output_folder=fin))
b = call("process_folder", folder=fin, output_folder=fout, output_format="fbx", target_polygons=2500, mode="QUADS", texture_size=1024, engine="UNREAL", lod_tris=[2000, 900]); print("folder start", b)
r = wait(b["job_id"]); print("folder job", r["state"], r["done"], "/", r["total"], "passed", r["passed"], sorted(os.listdir(fout)))
print("folder sizes", [(x.get("faces"), x.get("tris"), x.get("lod_tris"), x.get("strategy")) for x in r["results"]])
shutil.rmtree(fin); shutil.rmtree(fout)
p = call("get_preview", job_id=j["job_id"]); print("previews", len(p), [len(base64.b64decode(i["data"])) // 1024 for i in p], "KB")
log = open(flag + ".log", "w", encoding="utf-8")
gui = subprocess.Popen([B, "--window-geometry", "60", "60", "1400", "860", "--python", os.path.join(HERE, "gui_session.py"), "--", os.environ.get("E2E_SCENE", os.path.join(HERE, "models", "messy.glb")), flag], env=env, stdout=log, stderr=log)
t = time.time()
while not os.path.exists(flag + ".ready") and time.time() - t < 120 and gui.poll() is None: time.sleep(1)
objs = call("list_scene_objects"); print("scene", objs)
try:
    print("start scene", call("process_scene_object", object=objs[0]["name"], target_polygons=6000, mode="QUADS", texture_size=1024, lods=1, engine="UNITY")); r = wait("scene")
    print("scene job", r if isinstance(r, str) else (r["state"], r["result_object"], r["error"] or (r["report"]["passed"], r["report"]["strategy"], r["report"]["total_seconds"])))
    print("after", call("list_scene_objects"))
finally:
    open(flag + ".shot", "w").close()
    try: print("gui exit", gui.wait(60))
    except subprocess.TimeoutExpired: gui.kill(); print("gui killed")
    srv.stdin.close(); srv.wait(20); print("state file left:", os.path.exists(os.path.expanduser("~/.shapekeep/bridge.json")))
print(open(flag + ".log", encoding="utf-8", errors="replace").read()[-1500:])
