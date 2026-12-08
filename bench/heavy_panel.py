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
        if isinstance(r, str) and "busy" not in r and "did not answer" not in r or not isinstance(r, str) and r["state"] != "running": return r
print("init", rpc("initialize", protocolVersion="2025-06-18", capabilities={}, clientInfo={"name": "t", "version": "0"})["serverInfo"], [t["name"] for t in rpc("tools/list")["tools"]])
log = open(flag + ".log", "w", encoding="utf-8")
gui = subprocess.Popen([B, "--window-geometry", "60", "60", "1400", "860", "--python", os.path.join(HERE, "gui_session.py"), "--", os.path.join(HERE, "models", "hand2m.glb"), flag], env=env, stdout=log, stderr=log)
t = time.time()
while not os.path.exists(flag + ".ready") and time.time() - t < 200 and gui.poll() is None: time.sleep(1)
objs = call("list_scene_objects"); print("scene", objs)
try:
    print("start scene", call("process_scene_object", object=objs[0]["name"], target_tris=20000, mode="QUADS", texture_size=2048)); r = wait("scene")
    print("scene job", r if isinstance(r, str) else (r["state"], r["result_object"], r["error"] or (r["report"]["passed"], r["report"]["strategy"], r["report"]["total_seconds"])))
    print("after", call("list_scene_objects"))
finally:
    open(flag + ".shot", "w").close()
    try: print("gui exit", gui.wait(120))
    except subprocess.TimeoutExpired: gui.kill(); print("gui killed")
    srv.stdin.close(); srv.wait(20); print("state file left:", os.path.exists(os.path.expanduser("~/.shapekeep/bridge.json")))
print(open(flag + ".log", encoding="utf-8", errors="replace").read()[-1500:])
