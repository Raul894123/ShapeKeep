"""Local-only connection for the MCP server. Fixed commands, no code execution.

Socket threads only queue requests; tick() runs them on Blender's main thread.
"""
import json
import os
import queue
import secrets
import socketserver
import threading

import bpy

from . import jobs, scene_jobs

_requests = queue.Queue()
_server = None
_token = ""


class _Handler(socketserver.StreamRequestHandler):
    timeout = 60

    def handle(self):
        try:
            request = json.loads(self.rfile.readline(65536))
            if not secrets.compare_digest(str(request.get("token", "")), _token):
                return
        except (ValueError, OSError, AttributeError):
            return
        reply = queue.Queue()
        _requests.put((request, reply))
        try:
            answer = reply.get(timeout=50)
        except queue.Empty:
            answer = {"ok": False, "error": "Blender is busy"}
        self.wfile.write(json.dumps(answer).encode() + b"\n")


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True


def _list_objects(_):
    return [{"name": o.name, "faces": len(o.data.polygons), "hidden": o.hide_get(), "active": o == bpy.context.view_layer.objects.active}
            for o in bpy.context.view_layer.objects if o and o.type == "MESH"]


def _start(request):
    obj = bpy.context.view_layer.objects.get(request["object"])
    if obj is None:
        raise RuntimeError(f"no object named {request['object']!r}")
    return scene_jobs.start(obj, int(request["target_tris"]), request["mode"], int(request["texture_size"])).status()


def _status(_):
    if not scene_jobs.current:
        raise RuntimeError("no job has been started")
    scene_jobs.current.update()
    return dict(scene_jobs.current.status())


COMMANDS = {"list_objects": _list_objects, "start": _start, "status": _status}


def tick():
    while not _requests.empty():
        request, reply = _requests.get()
        try:
            reply.put({"ok": True, "data": COMMANDS[request["command"]](request)})
        except KeyError as exc:
            reply.put({"ok": False, "error": f"unknown command or missing field: {exc}"})
        except Exception as exc:
            reply.put({"ok": False, "error": str(exc)})


def running():
    return _server is not None


def start():
    global _server, _token
    if _server:
        return
    _token = secrets.token_hex(24)
    _server = _Server(("127.0.0.1", 0), _Handler)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    os.makedirs(os.path.dirname(jobs.STATE_FILE), exist_ok=True)
    with open(jobs.STATE_FILE, "w", encoding="utf-8") as handle:
        json.dump({"port": _server.server_address[1], "token": _token, "blender": bpy.app.binary_path}, handle)


def stop():
    global _server
    if not _server:
        return
    _server.shutdown()
    _server.server_close()
    _server = None
    try:
        os.remove(jobs.STATE_FILE)
    except OSError:
        pass
