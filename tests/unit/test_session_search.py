"""core.session_search: the opt-in FTS5 index of past conversations —
incremental cursor, rewrite detection, queries, the switch, the routes."""

from __future__ import annotations

import json
import os

import pytest
from fastapi.testclient import TestClient

from backend.web.core import session_search as ss


def _line(obj) -> str:
    return json.dumps(obj, separators=(",", ":")) + "\n"


def _user(text, ts="2026-12-01T10:00:00Z"):
    return _line({"type": "user", "timestamp": ts, "message": {"content": text}})


def _assistant(text, ts="2026-12-01T10:01:00Z"):
    return _line(
        {
            "type": "assistant",
            "timestamp": ts,
            "message": {"content": [{"type": "text", "text": text}]},
        }
    )


def _tool_result(text):
    return _line(
        {
            "type": "user",
            "toolUseResult": {"stdout": text},
            "message": {
                "content": [
                    {"type": "tool_result", "tool_use_id": "t", "content": text}
                ]
            },
        }
    )


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SESSION_SEARCH_DIR", str(tmp_path / "idx"))
    monkeypatch.setattr(ss, "_live_and_closed", lambda: ({"live-one"}, {}))
    monkeypatch.setattr(ss, "kick", lambda: None)  # no background thread in tests
    ss.set_enabled(True)
    return tmp_path


def _src(path, title="live-one", provider="claude", **kw):
    return {
        "path": str(path),
        "provider": provider,
        "conversation_id": os.path.basename(str(path)).replace(".jsonl", ""),
        "title": title,
        "repo": "/repos/shop",
        "folder": "/wt/" + title,
        "branch": "fix/" + title,
        "program": provider,
        "in_place": False,
        **kw,
    }


def test_fts5_is_available_here():
    assert ss.fts5_available() is True


def test_off_by_default_and_off_deletes_the_index(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SESSION_SEARCH_DIR", str(tmp_path / "idx"))
    monkeypatch.setattr(ss, "kick", lambda: None)
    assert ss.enabled() is False
    assert ss.search("anything")["results"] == []
    assert ss.search("anything")["status"]["enabled"] is False
    ss.set_enabled(True)
    t = tmp_path / "a.jsonl"
    t.write_text(_user("hello world"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    assert os.path.exists(ss.db_path())
    ss.set_enabled(False)
    assert not os.path.exists(ss.db_path())


def test_switch_is_a_device_local_setting(tmp_path, monkeypatch):
    """The switch is ``general.session_search`` in settings.json: off by
    default, written by set_enabled, round-trips, and never synced."""
    import json as _json

    from backend.config import settings as settings_store
    from backend.web.core import settings_sync

    monkeypatch.setenv("MINDFLOCK_SESSION_SEARCH_DIR", str(tmp_path / "idx"))
    monkeypatch.setattr(ss, "kick", lambda: None)
    assert settings_store.load_settings().general.session_search is False
    assert "session_search" not in settings_store.GeneralSettings().to_dict()
    ss.set_enabled(True)
    doc = _json.loads(settings_store.settings_path().read_text())
    assert doc["general"]["session_search"] is True
    assert ss.enabled() is True
    g = settings_store.GeneralSettings.from_dict({"session_search": "yes"})
    assert g.session_search is False  # only a real true turns it on
    assert "session_search" in settings_sync.LOCAL["general"]
    assert not os.path.exists(tmp_path / "idx" / "prefs.json")


def test_turned_off_by_a_plain_settings_save_still_deletes_the_index(
    store, monkeypatch
):
    """Off through any route (a settings save, a hand edit): the next
    background step deletes the copy, and a pass never rebuilds it."""
    from backend.config import settings as settings_store

    t = store / "c0.jsonl"
    t.write_text(_user("keep this private"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    assert os.path.exists(ss.db_path())
    settings_store.update_settings(general={"session_search": False})
    assert ss.refresh([_src(t)], sleep=lambda s: None)["files"] == 0
    assert ss._step() == ss.INTERVAL_S
    assert not os.path.exists(ss.db_path())
    kicked = []
    monkeypatch.setattr(ss, "kick", lambda: kicked.append(1))
    ss.ensure_running()  # nothing left to delete: no thread wanted
    assert kicked == []


def test_indexes_user_and_assistant_only_and_finds_with_snippet(store):
    t = store / "c1.jsonl"
    t.write_text(
        _user("The checkout page double-charges cards")
        + _assistant("Found it: retry_payment() runs twice in checkout.py")
        + _tool_result("SECRET_TOKEN=abc123 in env dump")
    )
    ss.refresh([_src(t)], sleep=lambda s: None)
    got = ss.search("retry_payment")
    assert len(got["results"]) == 1
    r = got["results"][0]
    assert (
        r["title"] == "live-one"
        and r["repo"] == "shop"
        and r["branch"] == "fix/live-one"
    )
    assert r["role"] == "assistant"
    assert "retry_payment()" in r["snippet"]
    s, e = r["marks"][0]
    assert r["snippet"][s:e] == "retry_payment"
    assert r["open"] == {"kind": "select", "title": "live-one"}
    assert r["first_prompt"] == "The checkout page double-charges cards"
    assert r["updated_at"].startswith("2026-12-01")
    # Tool output is never indexed.
    assert ss.search("SECRET_TOKEN")["results"] == []
    # Paths ride along locally, not over the device link.
    assert r["transcript"] == str(t)
    far = ss.search("retry_payment", path_ok=False)["results"][0]
    assert "transcript" not in far and "folder" not in far


def test_append_only_file_is_read_from_the_cursor(store, monkeypatch):
    t = store / "c2.jsonl"
    t.write_text(_user("first message about kittens"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    size1 = os.path.getsize(t)
    starts = []
    real = ss.tb.iter_records

    def spy(path, start=0, *a, **kw):
        starts.append(start)
        return real(path, start, *a, **kw)

    monkeypatch.setattr(ss.tb, "iter_records", spy)
    with open(t, "a") as f:
        f.write(_assistant("second message about puppies"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    assert starts == [size1]  # never re-read the indexed prefix
    assert ss.search("kittens")["results"] and ss.search("puppies")["results"]
    assert ss.status()["messages"] == 2
    # Unchanged file: not opened at all.
    starts.clear()
    ss.refresh([_src(t)], sleep=lambda s: None)
    assert starts == []


def test_rewritten_file_is_reindexed(store):
    t = store / "c3.jsonl"
    t.write_text(_user("original words alpha") + _assistant("beta reply"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    t.write_text(
        _user("replaced words gamma") + _assistant("delta reply longer than before")
    )
    ss.refresh([_src(t)], sleep=lambda s: None)
    assert ss.search("alpha")["results"] == []
    assert ss.search("gamma")["results"]
    assert ss.status()["messages"] == 2


def test_vanished_file_is_dropped(store):
    t = store / "c4.jsonl"
    t.write_text(_user("ephemeral zebra"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    t.unlink()
    ss.refresh([], sleep=lambda s: None)
    assert ss.search("zebra")["results"] == []
    assert ss.status()["sessions"] == 0


def test_byte_budget_spreads_a_big_first_index(store):
    t = store / "c5.jsonl"
    t.write_text("".join(_user("line %d needle" % i) for i in range(50)))
    first = ss.refresh([_src(t)], budget=200, sleep=lambda s: None)
    assert 0 < first["bytes"] < os.path.getsize(t)
    for _ in range(100):
        if ss.refresh([_src(t)], budget=200, sleep=lambda s: None)["bytes"] == 0:
            break
    assert ss.status()["messages"] == 50


def test_query_stages_filters_and_sort(store):
    a = store / "a.jsonl"
    a.write_text(
        _user("deploy the payment service to staging", ts="2026-11-01T10:00:00Z")
    )
    b = store / "b.jsonl"
    b.write_text(
        _user("payment bugs and the staging deploy later", ts="2026-12-01T10:00:00Z")
    )
    c = store / "c.jsonl"
    c.write_text(_user("only payment here", ts="2026-12-05T10:00:00Z"))
    ss.refresh(
        [
            _src(a, "one"),
            _src(b, "two", provider="claude"),
            _src(c, "three", repo="/repos/other"),
        ],
        sleep=lambda s: None,
    )
    titles = [r["title"] for r in ss.search("payment service")["results"]]
    assert titles[0] == "one"  # the phrase match ranks first
    assert set(titles) == {"one", "two", "three"}  # then any word
    assert [r["title"] for r in ss.search("payment repo:other")["results"]] == ["three"]
    assert [r["title"] for r in ss.search("payment title:tw")["results"]] == ["two"]
    newest = [r["title"] for r in ss.search("payment", sort="newest")["results"]]
    assert newest == ["three", "two", "one"]
    # Prefix match keeps identifiers whole but finds their start.
    assert ss.search("stag")["results"]
    # Junk FTS syntax is quoted, not an error.
    assert ss.search('pay"ment AND (')["results"] is not None
    assert ss.parse_query('fix "two words" agent:codex x:y') == {
        "words": ["fix", "x:y"],
        "phrases": ["two words"],
        "agent": "codex",
    }


def test_open_hints_for_closed_and_gone(store, monkeypatch):
    t = store / "z.jsonl"
    t.write_text(_user("walrus migration"))
    ss.refresh([_src(t, "old-one")], sleep=lambda s: None)
    entry = {
        "id": "old-one-1",
        "title": "old-one",
        "folder": "/wt/old-one",
        "closed_at": "x",
    }
    monkeypatch.setattr(ss, "_live_and_closed", lambda: (set(), {"old-one": entry}))
    r = ss.search("walrus")["results"][0]
    assert r["state"] == "closed"
    assert r["open"] == {
        "kind": "reopen",
        "closed_id": "old-one-1",
        "title": "old-one",
        "exists": False,
    }
    monkeypatch.setattr(ss, "_live_and_closed", lambda: (set(), {}))
    r = ss.search("walrus")["results"][0]
    assert r["state"] == "gone" and r["open"]["kind"] == "resume"
    assert r["open"]["folder"] == "/wt/old-one"


def test_resume_command_comes_from_the_provider_config():
    assert ss.resume_command("codex", "0193-ab") == "codex resume 0193-ab"
    assert ss.resume_command("codex", "") == ""


def test_gather_sources_reads_live_and_closed_sessions(tmp_path, monkeypatch):
    from backend.web import server
    from tests.unit.test_mailbox_routes import _mk_inst

    monkeypatch.setattr(server.ENGINE, "instances", {})
    server.ENGINE.instances["live"] = _mk_inst("live", str(tmp_path / "wt-live"))
    closed = [
        {
            "id": "gone-1",
            "title": "gone",
            "folder": str(tmp_path / "wt-gone"),
            "branch": "b2",
            "data": {"path": "/repos/r", "program": "codex"},
        }
    ]
    monkeypatch.setattr(server, "_load_recently_closed", lambda: closed)
    files = {
        "live": [str(tmp_path / "L1.jsonl")],
        "gone": [
            str(
                tmp_path
                / "rollout-2026-01-01T00-00-00-11111111-2222-3333-4444-555555555555.jsonl"
            )
        ],
    }

    def fake_window(program, folder, name):
        return files["live"] if name.endswith("live") else files["gone"]

    monkeypatch.setattr(ss.tb, "window_transcripts", fake_window)
    got = {s["title"]: s for s in ss.gather_sources()}
    assert (
        got["live"]["provider"] == "claude" and got["live"]["conversation_id"] == "L1"
    )
    assert got["gone"]["provider"] == "codex"
    assert got["gone"]["conversation_id"] == "11111111-2222-3333-4444-555555555555"
    assert got["gone"]["repo"] == "/repos/r" and got["gone"]["branch"] == "b2"


def test_routes(store, monkeypatch):
    from backend.web import server

    t = store / "r.jsonl"
    t.write_text(_user("octopus routing table"))
    ss.refresh([_src(t)], sleep=lambda s: None)
    c = TestClient(server.app)
    r = c.get("/api/session-search", params={"q": "octopus"}).json()
    assert r["results"][0]["title"] == "live-one"
    st = c.get("/api/session-search/settings").json()
    assert st["enabled"] is True and st["available"] is True and st["messages"] == 1
    assert (
        c.put("/api/session-search/settings", json={"enabled": "yes"}).status_code
        == 400
    )
    off = c.put("/api/session-search/settings", json={"enabled": False}).json()
    assert off["enabled"] is False and not os.path.exists(ss.db_path())
    assert c.get("/api/session-search", params={"q": "octopus"}).json()["results"] == []


def test_only_the_owner_can_flip_the_switch(monkeypatch):
    """The switch is a setting: someone who may not configure gets 403 and
    nothing changes."""
    import asyncio

    from backend.web import server
    from backend.web.core import session_search as ss

    async def no(_scope):
        return False

    monkeypatch.setattr(server._auth, "may_configure", no)
    called = []
    monkeypatch.setattr(ss, "set_enabled", lambda v: called.append(v))

    class Req:
        scope = {}

    resp = asyncio.run(server.session_search_set({"enabled": True}, Req()))
    assert resp.status_code == 403 and called == []
