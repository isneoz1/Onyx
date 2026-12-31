from __future__ import annotations

from onyx.messages import user
from onyx.session import Session, SessionStore


def test_save_and_load(tmp_path):
    store = SessionStore(tmp_path)
    s = Session(model="m", provider="offline")
    s.messages = [user("hello world")]
    path = store.save(s)
    assert path.is_file()
    loaded = store.load(s.id)
    assert loaded is not None
    assert loaded.messages[0]["content"] == "hello world"


def test_title_is_derived_from_first_user_message(tmp_path):
    store = SessionStore(tmp_path)
    s = Session()
    s.messages = [user("fix the flaky test in the parser")]
    store.save(s)
    loaded = store.load(s.id)
    assert "fix the flaky test" in loaded.title


def test_list_is_sorted_recent_first(tmp_path):
    store = SessionStore(tmp_path)
    a = Session(title="a")
    a.updated = 100
    b = Session(title="b")
    b.updated = 200
    store.save(a)
    store.save(b)
    rows = store.list()
    assert rows[0]["title"] == "b"


def test_prefix_load(tmp_path):
    store = SessionStore(tmp_path)
    s = Session()
    store.save(s)
    assert store.load(s.id[:6]) is not None


def test_latest(tmp_path):
    store = SessionStore(tmp_path)
    s = Session(title="only")
    store.save(s)
    assert store.latest().id == s.id
