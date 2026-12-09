"""Start and follow worker processes. No bpy here: the MCP server imports this too."""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TIMEOUT = 30 * 60
STATE_FILE = os.path.join(os.path.expanduser("~"), ".shapekeep", "bridge.json")


class Job:
    def __init__(self, blender, spec, folder=None):
        self.folder = folder or tempfile.mkdtemp(prefix="shapekeep_")
        self.spec = dict(spec, report=os.path.join(self.folder, "report.json"))
        self.started = time.time()
        self.answer = None
        job_path = os.path.join(self.folder, "job.json")
        with open(job_path, "w", encoding="utf-8") as handle:
            json.dump(self.spec, handle)
        self.log_path = os.path.join(self.folder, "log.txt")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        with open(self.log_path, "wb") as log:
            self.process = subprocess.Popen(
                [blender, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode", "--python", os.path.join(HERE, "worker.py"), "--", job_path],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)

    @property
    def elapsed(self):
        return time.time() - self.started

    def poll(self):
        """None while running, then {"ok": bool, "report" or "error": ...}."""
        if self.answer:
            return self.answer
        if self.process.poll() is None:
            if self.elapsed > TIMEOUT:
                self.cancel(f"stopped after {TIMEOUT // 60} minutes")
            return self.answer
        try:
            with open(self.spec["report"], encoding="utf-8") as handle:
                self.answer = json.load(handle)
        except (OSError, ValueError):
            with open(self.log_path, encoding="utf-8", errors="replace") as handle:
                tail = handle.read()[-800:]
            self.answer = {"ok": False, "error": f"Blender stopped unexpectedly (code {self.process.returncode}), "
                                                 f"often because memory ran out. Log: {tail}"}
        return self.answer

    def cancel(self, reason="cancelled"):
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait()
        self.answer = self.answer or {"ok": False, "error": reason}

    def discard(self):
        """Stop the job and delete its temporary files."""
        self.cancel()
        shutil.rmtree(self.folder, ignore_errors=True)


def _summary(spec, answer):
    entry = {"input": spec["input"], "output": spec["output"], "ok": bool(answer and answer.get("ok"))}
    if entry["ok"]:
        report = answer["report"]
        entry.update(passed=report["passed"], strategy=report["strategy"], tris=report["shape"]["topology"]["tris"],
                     faces=report["shape"]["topology"]["faces"], lod_tris=[lod["tris"] for lod in report.get("lods", [])],
                     worst_p95=report["shape"]["worst_p95"], seconds=report["total_seconds"], warnings=report["warnings"])
    else:
        entry["error"] = (answer or {}).get("error", "not run")
    return entry


class Batch:
    """Several jobs, one after another: two heavy models at once do not fit in the memory of most computers."""
    def __init__(self, blender, specs):
        self.blender, self.specs = blender, specs
        self.results, self.current, self.stopped, self.finished = [], None, False, False
        self.started = time.time()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        for spec in self.specs:
            if self.stopped:
                break
            job = self.current = Job(self.blender, spec)
            while job.poll() is None and not self.stopped:
                time.sleep(1)
            job.cancel("cancelled")
            self.results.append(_summary(spec, job.answer))
            job.discard()
        self.current, self.finished = None, True

    def poll(self):
        """None while running, else the status."""
        return self.status() if self.finished else None

    def status(self):
        state = "cancelled" if self.stopped else "done" if self.finished else "running"
        return {"state": state, "done": len(self.results), "total": len(self.specs), "seconds": round(time.time() - self.started),
                "passed": sum(1 for r in self.results if r.get("passed")), "results": list(self.results)}

    def cancel(self):
        self.stopped = True
        if self.current:
            self.current.cancel()

    def discard(self):
        """Stop; each finished job has already removed its temporary files."""
        self.cancel()
        self.thread.join(10)
