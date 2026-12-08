"""Start and follow worker processes. No bpy here: the MCP server imports this too."""
import json
import os
import shutil
import subprocess
import tempfile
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
