from __future__ import annotations

import time

from onyx.jobs import JobManager


class _FakeResult:
    def __init__(self, text, stopped="done", error=""):
        self.text = text
        self.stopped = stopped
        self.error = error


class _FakeAgent:
    def __init__(self, text="done work", stopped="done"):
        self._text = text
        self._stopped = stopped
        self.messages = []

    def run_turn(self, task):
        self.messages = [{"role": "user", "content": task}]
        return _FakeResult(self._text, self._stopped)


def test_job_runs_and_completes():
    mgr = JobManager()
    job = mgr.start(lambda: _FakeAgent("built it"), "do the thing")
    done = mgr.wait(job.id, timeout=5)
    assert done.status == "done"
    assert done.result == "built it"
    assert done.finished > 0


def test_job_error_is_captured():
    class Boom:
        messages = []

        def run_turn(self, task):
            raise RuntimeError("kaboom")

    mgr = JobManager()
    job = mgr.start(lambda: Boom(), "explode")
    done = mgr.wait(job.id, timeout=5)
    assert done.status == "error"
    assert "kaboom" in done.error


def test_prefix_lookup_and_list():
    mgr = JobManager()
    job = mgr.start(lambda: _FakeAgent(), "task")
    mgr.wait(job.id, timeout=5)
    assert mgr.get(job.id[:4]) is not None
    assert any(j.id == job.id for j in mgr.list())
