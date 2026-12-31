"""Background jobs — run agent turns off the main REPL thread.

``/bg <task>`` starts a fresh agent on its own thread (its own provider
instance and a silent UI, so output does not tangle with the foreground).
``/jobs`` lists them, ``/job <id>`` shows the result. This lets Onyx chew on a
long task while you keep working in the foreground.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Job:
    id: str
    task: str
    status: str = "running"   # running | done | error
    result: str = ""
    error: str = ""
    started: float = field(default_factory=time.time)
    finished: float = 0.0
    messages: list = field(default_factory=list)

    @property
    def duration(self) -> float:
        return (self.finished or time.time()) - self.started


class JobManager:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def start(self, make_agent: Callable[[], object], task: str) -> Job:
        job = Job(id=uuid.uuid4().hex[:8], task=task)
        with self._lock:
            self.jobs[job.id] = job

        def _run() -> None:
            try:
                agent = make_agent()
                result = agent.run_turn(task)
                with self._lock:
                    job.result = getattr(result, "text", "") or ""
                    job.messages = list(getattr(agent, "messages", []))
                    job.status = "done" if getattr(result, "stopped", "") != "error" else "error"
                    job.error = getattr(result, "error", "")
            except Exception as exc:  # pragma: no cover - defensive
                with self._lock:
                    job.status = "error"
                    job.error = f"{type(exc).__name__}: {exc}"
            finally:
                with self._lock:
                    job.finished = time.time()

        thread = threading.Thread(target=_run, name=f"onyx-job-{job.id}", daemon=True)
        self._threads[job.id] = thread
        thread.start()
        return job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            if job_id in self.jobs:
                return self.jobs[job_id]
            for jid, job in self.jobs.items():
                if jid.startswith(job_id):
                    return job
        return None

    def list(self) -> list[Job]:
        with self._lock:
            return sorted(self.jobs.values(), key=lambda j: j.started, reverse=True)

    def wait(self, job_id: str, timeout: float = 30.0) -> Job | None:
        job = self.get(job_id)
        if job is None:
            return None
        thread = self._threads.get(job.id)
        if thread is not None:
            thread.join(timeout)
        return job

    def active(self) -> int:
        with self._lock:
            return sum(1 for j in self.jobs.values() if j.status == "running")
