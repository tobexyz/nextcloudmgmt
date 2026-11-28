"""Run one script at a time in the background and collect its output for the web page."""
import itertools
import subprocess
import sys
import threading
import time

from . import settings as st


class Job:
    def __init__(self, job_id, title, script, args, on_done=None):
        self.id = job_id
        self.title = title
        self.script = script
        self.args = [str(a) for a in args]
        self.on_done = on_done      # callable(job) -> (level, message, link) for the plain result
        self.lines = []
        self.code = None
        self.result = None          # (level, message, link or None)
        self.started = time.time()
        self._lock = threading.Lock()

    @property
    def running(self):
        return self.code is None

    def output(self):
        with self._lock:
            return "".join(self.lines)

    def add(self, line):
        with self._lock:
            self.lines.append(line)


class JobManager:
    def __init__(self, popen=subprocess.Popen):
        self.popen = popen
        self.jobs = {}
        self._ids = itertools.count(1)
        self._lock = threading.Lock()

    def busy(self):
        return any(job.running for job in self.jobs.values())

    def start(self, title, script, args, values, on_done=None, stdin_text=None, extra_env=None):
        """Start a job, or return None if another one is still running."""
        with self._lock:
            if self.busy():
                return None
            job = Job(str(next(self._ids)), title, script, args, on_done)
            self.jobs[job.id] = job
        env = st.script_env(values)
        env.update(extra_env or {})
        cmd = [sys.executable, str(st.ROOT / script), *job.args]
        threading.Thread(target=self._run, args=(job, cmd, env, stdin_text), daemon=True).start()
        return job

    def _run(self, job, cmd, env, stdin_text):
        try:
            proc = self.popen(cmd, cwd=st.ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", bufsize=1)
            try:
                proc.stdin.write(stdin_text or "")
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass
            for line in proc.stdout:
                job.add(line)
            code = proc.wait()
        except Exception as e:  # the script could not be started at all
            job.add(f"{e}\n")
            code = -1
        try:
            job.result = job.on_done(job, code) if job.on_done else None
        except Exception as e:
            job.add(f"{e}\n")
            job.result = None
        job.code = code
