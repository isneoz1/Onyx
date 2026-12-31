from __future__ import annotations

import pytest

from onyx.cli import App
from onyx.commands import dispatch
from onyx.config import Config
from onyx.messages import assistant, user
from onyx.ui import BaseUI


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("ONYX_HOME", str(tmp_path / "home"))
    config = Config.load(overrides={
        "workspace": str(tmp_path), "provider": "offline", "mode": "auto",
    })
    return App(config, BaseUI(), assume_yes=True)


def test_effort_command_sets_level(app):
    dispatch(app, "/effort high")
    assert app.config.effort == "high"
    assert dispatch(app, "/effort bogus") == "continue"  # stays, reports error
    assert app.config.effort == "high"


def test_skills_command_runs(app):
    assert dispatch(app, "/skills") == "continue"


def test_background_job_cycle(app):
    job = app.start_job("do something")
    done = app.jobs.wait(job.id, timeout=10)
    assert done.status == "done"
    assert dispatch(app, "/jobs") == "continue"
    assert dispatch(app, f"/job {job.id}") == "continue"


def test_bg_command_starts_job(app):
    assert dispatch(app, "/bg write a haiku") == "continue"
    assert len(app.jobs.list()) == 1


def test_compact_command(app):
    for i in range(30):
        app.agent.messages.append(user(f"q{i} " + "x" * 60))
        app.agent.messages.append(assistant(f"a{i} " + "y" * 60))
    before = len(app.agent.messages)
    dispatch(app, "/compact")
    assert len(app.agent.messages) < before


def test_web_and_media_tools_registered(app):
    names = set(app.tools.names())
    assert {"web_search", "fetch_url", "browse"} <= names
    assert {"draw_image", "generate_image", "speak", "video_info"} <= names
    assert {"list_skills", "use_skill"} <= names
