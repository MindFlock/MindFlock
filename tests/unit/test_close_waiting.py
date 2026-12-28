"""Close on a session that waits for a slot (judge 6 daily 5): "Close
failed: That session is already gone" while the row stayed listed. Close
now takes the start out of the launch gate's queue and removes its row; the
Close's Undo puts both back where they were."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import close_waiting, pending
from backend.web.core import launch_gate as gate

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    gate._reset_for_tests()
    monkeypatch.setattr(gate, "AUTO_DRAIN", False)
    monkeypatch.setattr(server.ENGINE, "instances", {})
    monkeypatch.setattr(server, "_republish_session", lambda title: None)
    close_waiting._ROWS.clear()
    yield
    for t in ("nightly-deps", "w1", "w2"):
        pending.drop(t)
    gate._reset_for_tests()


def _queue_create(title):
    pending.add(title, "new", parent="")
    gate.enqueue(title, lambda: None, kind="spawn", creates=True)


def test_close_on_a_waiting_new_session_removes_it_and_undo_brings_it_back():
    gate.enqueue("w1", lambda: None, kind="spawn", creates=True)
    _queue_create("nightly-deps")
    gate.enqueue("w2", lambda: None, kind="spawn", creates=True)
    r = client.post("/api/instances/nightly-deps/close")
    assert r.status_code == 200
    assert r.json() == {
        "ok": True,
        "title": "nightly-deps",
        "wiped": False,
        "children": [],
        "waiting": True,
    }
    assert gate.waiting("nightly-deps") is None
    assert not pending.has("nightly-deps")
    assert [i["title"] for i in gate.items()] == ["w1", "w2"]
    # Undo: back in its place, with its row.
    r = client.post("/api/launch-gate/nightly-deps/put-back")
    assert r.status_code == 200 and r.json() == {"title": "nightly-deps", "position": 2}
    assert [i["title"] for i in gate.items()] == ["w1", "nightly-deps", "w2"]
    assert pending.has("nightly-deps")
    # Only once.
    assert client.post("/api/launch-gate/nightly-deps/put-back").status_code == 404


def test_a_session_that_is_really_gone_still_says_so():
    r = client.post("/api/instances/ghost/close")
    assert r.status_code == 404
    assert r.json()["detail"] == server.SESSION_GONE_DETAIL


def test_the_undo_lasts_two_minutes():
    _queue_create("nightly-deps")
    assert close_waiting.close("nightly-deps") is not None
    late = gate._CLOSED["nightly-deps"]["at"] + gate.CLOSE_UNDO_SECONDS + 1
    assert gate.put_back("nightly-deps", now=late) is None
    assert gate.items() == []


def test_the_selection_bar_closes_a_waiting_one_with_the_others():
    _queue_create("nightly-deps")
    r = client.post("/api/instances/end", json={"titles": ["nightly-deps", "ghost"]})
    body = r.json()
    assert body["ended"] == [
        {"title": "nightly-deps", "wiped": False, "children": [], "waiting": True}
    ]
    assert body["failed"] == {"ghost": server.SESSION_GONE_DETAIL}
    assert gate.items() == [] and not pending.has("nightly-deps")


def test_delete_never_takes_a_waiting_one():
    _queue_create("nightly-deps")
    r = client.post(
        "/api/instances/end",
        json={"titles": ["nightly-deps"], "wipe": True, "scrub": True},
    )
    assert r.json()["failed"] == {"nightly-deps": server.SESSION_GONE_DETAIL}
    assert gate.waiting("nightly-deps") is not None


def test_the_phone_puts_a_waiting_one_back_on_undo():
    from pathlib import Path

    src = (Path(server.__file__).parent / "static" / "mobile-select.js").read_text()
    assert "if (e.waiting) waited.push(e.title);" in src
    assert 'call("POST", "/api/launch-gate/" + enc(t) + "/put-back", {})' in src
    assert (
        "putBack(closed.filter(function (t) { return waited.indexOf(t) >= 0; }));"
        in src
    )
