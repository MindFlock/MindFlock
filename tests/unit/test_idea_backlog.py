"""The idea backlog (core.idea_backlog + routes/ideas.py): the store, the
PURE pick decision, reconcile, Start now and the routes. No tmux, no network:
the capacity probe and the usage reading are injected or stubbed, and the
store lives under tmp_path (conftest's MINDFLOCK_IDEAS_FILE)."""

from __future__ import annotations

import asyncio
import json
import os

import pytest

from backend.web.core import idea_backlog as ib

NOW = 1_800_000_000.0
OK_USAGE = {"session": {"percent_used": 10.0}, "weekly": {"percent_used": 20.0}}
ROOM = {"room": 3, "level": "ok"}
S = dict(ib.DEFAULT_SETTINGS)


def _idea(i, status="waiting", order=None, **kw):
    out = {
        "id": "x%d" % i,
        "text": "idea %d" % i,
        "status": status,
        "order": i if order is None else order,
        "created": NOW - 100 + i,
        "tried_at": 0,
    }
    out.update(kw)
    return out


def pick(
    ideas=None,
    usage=OK_USAGE,
    cap=ROOM,
    running=0,
    limited=False,
    settings=S,
    now=NOW,
    **kw,
):
    ideas = [_idea(1), _idea(2)] if ideas is None else ideas
    return ib.plan_tick(ideas, usage, cap, running, limited, settings, now, **kw)


# --------------------------------------------------------------------------- #
# plan_tick (pure)
# --------------------------------------------------------------------------- #
class TestPlanTick:
    def test_starts_the_top_waiting_idea_by_order(self):
        ideas = [
            _idea(1, order=5),
            _idea(2, order=0),
            _idea(3, status="started", order=-1),
        ]
        got, why = pick(ideas)
        assert got == "x2"
        assert why == "Starting the next idea now."

    def test_auto_off(self):
        got, why = pick(settings=dict(S, auto=False))
        assert got is None and why.startswith("Off:")

    def test_nothing_waiting(self):
        got, why = pick([_idea(1, status="done"), _idea(2, status="started")])
        assert got is None and why.startswith("Nothing waiting")

    def test_five_hour_window_over_the_limit(self):
        got, why = pick(
            usage={"session": {"percent_used": 72.4}, "weekly": {"percent_used": 1}}
        )
        assert got is None
        assert why == "Waiting: the 5-hour window is 72% used (limit 60%)."

    def test_exactly_at_the_limit_waits(self):
        got, _ = pick(usage={"session": {"percent_used": 60}, "weekly": None})
        assert got is None

    def test_weekly_over_the_limit(self):
        got, why = pick(
            usage={"session": {"percent_used": 5}, "weekly": {"percent_used": 85}}
        )
        assert got is None
        assert why == "Waiting: this week is 85% used (limit 80%)."

    def test_custom_thresholds(self):
        u = {"session": {"percent_used": 72}, "weekly": {"percent_used": 85}}
        assert (
            pick(usage=u, settings=dict(S, session_limit=90, weekly_limit=90))[0]
            == "x1"
        )

    def test_weekly_only_plan_reads_the_week(self):
        assert pick(usage={"session": None, "weekly": {"percent_used": 10}})[0] == "x1"
        got, why = pick(usage={"session": None, "weekly": {"percent_used": 95}})
        assert got is None and "week" in why

    @pytest.mark.parametrize(
        "usage",
        [None, {}, {"session": None, "weekly": None}, {"session": {}, "weekly": {}}],
    )
    def test_unknown_usage_starts_nothing(self, usage):
        got, why = pick(usage=usage)
        assert got is None
        assert why == "Waiting: Claude usage can't be read right now."

    def test_no_room(self):
        got, why = pick(cap={"room": 0, "level": "ok"})
        assert got is None and why == "Waiting: no room for another session right now."

    def test_memory_critical(self):
        got, why = pick(cap={"room": None, "level": "critical"})
        assert got is None and "memory" in why

    def test_room_unknown_is_not_a_hold(self):
        assert pick(cap={"room": None, "level": "unknown"})[0] == "x1"
        assert pick(cap=None)[0] == "x1"

    def test_max_running(self):
        got, why = pick(running=1)
        assert got is None and why == "Waiting: 1 idea is already running (max 1)."
        got, why = pick(running=2, settings=dict(S, max_running=2))
        assert got is None and why == "Waiting: 2 ideas are already running (max 2)."
        assert pick(running=1, settings=dict(S, max_running=2))[0] == "x1"

    def test_a_usage_limited_session_holds(self):
        got, why = pick(limited=True)
        assert got is None and "usage limit" in why

    def test_other_device_runs_automation(self):
        got, why = pick(here=False, elsewhere="mac-mini")
        assert got is None and why == "Waiting: ideas are started on mac-mini."

    def test_recent_failure_is_skipped_for_a_while(self):
        ideas = [_idea(1, tried_at=NOW - 60), _idea(2)]
        assert pick(ideas)[0] == "x2"
        got, why = pick([_idea(1, tried_at=NOW - 60)])
        assert got is None and "failed" in why
        assert pick([_idea(1, tried_at=NOW - ib.RETRY_AFTER_S - 1)])[0] == "x1"

    def test_check_order_running_before_usage(self):
        # Two reasons at once: the cheaper, more useful one wins (and the
        # unknown meter is not blamed while an idea is running).
        got, why = pick(running=1, usage=None)
        assert "already running" in why

    def test_bad_settings_fall_back_to_defaults(self):
        got, why = pick(
            usage={"session": {"percent_used": 70}},
            settings={"session_limit": "lots", "auto": "yes"},
        )
        assert got is None and "(limit 60%)" in why

    def test_idle_line_names_the_thresholds(self):
        line = ib.idle_line(dict(S, session_limit=50))
        assert "under 50%" in line and "under 80%" in line and "room" in line


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
@pytest.fixture
def events(monkeypatch):
    seen = []
    from backend.web.core import events as _events

    unsub = _events.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    unsub()


class TestStore:
    def test_path_is_the_test_file(self, tmp_path):
        assert ib.ideas_path() == str(tmp_path / "mindflock" / "ideas.json")

    def test_add_list_and_order(self, events):
        a = ib.add("Build a dark mode")
        b, c = ib.add_many(["Speed up tests", "  Docs pass  "], repo="~/r")
        assert [i["id"] for i in ib.list_ideas()] == [a["id"], b["id"], c["id"]]
        assert c["text"] == "Docs pass" and c["repo"] == os.path.expanduser("~/r")
        assert a["status"] == "waiting" and a["source"] == "person"
        assert any(
            e["event"] == "ideas.changed" and e["data"]["what"] == "added"
            for e in events
        )
        with open(ib.ideas_path()) as f:
            assert len(json.load(f)["ideas"]) == 3

    def test_empty_text_refused(self):
        with pytest.raises(ib.IdeaError):
            ib.add("   ")
        with pytest.raises(ib.IdeaError):
            ib.add_many([])

    def test_reorder(self):
        a, b, c = ib.add_many(["a", "b", "c"])
        ib.reorder([c["id"], a["id"]])
        assert [i["text"] for i in ib.list_ideas()] == ["c", "a", "b"]
        with pytest.raises(ib.IdeaError):
            ib.reorder(["nope"])

    def test_update_and_back_in_line(self):
        a, b = ib.add_many(["a", "b"])
        ib.update(a["id"], status="done")
        got = ib.get(a["id"])
        assert got["status"] == "done" and got["ended_at"] > 0
        ib.update(a["id"], status="waiting", text="a again")
        got = ib.get(a["id"])
        assert got["status"] == "waiting" and got["text"] == "a again"
        # Back in line = at the bottom.
        assert [i["id"] for i in ib.list_ideas()] == [b["id"], a["id"]]
        with pytest.raises(ib.IdeaError):
            ib.update(a["id"], status="started")
        with pytest.raises(ib.NotFound):
            ib.update("nope", text="x")

    def test_mark_done_is_idempotent(self):
        a = ib.add("a")
        first = ib.mark_done(a["id"], note="by hand")
        again = ib.mark_done(a["id"], note="later")
        assert again["ended_at"] == first["ended_at"] and again["note"] == "by hand"

    def test_delete(self):
        a = ib.add("a")
        ib.delete(a["id"])
        assert ib.list_ideas() == []
        with pytest.raises(ib.NotFound):
            ib.delete(a["id"])

    def test_settings(self):
        assert ib.get_settings() == ib.DEFAULT_SETTINGS
        got = ib.put_settings({"auto": False, "session_limit": 40})
        assert (
            got["auto"] is False
            and got["session_limit"] == 40
            and got["weekly_limit"] == 80
        )
        for bad in (
            {"auto": 1},
            {"session_limit": 0},
            {"max_running": 11},
            {"x": 1},
            {"weekly_limit": True},
        ):
            with pytest.raises(ib.IdeaError):
                ib.put_settings(bad)

    def test_corrupt_file_reads_empty(self):
        os.makedirs(os.path.dirname(ib.ideas_path()), exist_ok=True)
        with open(ib.ideas_path(), "w") as f:
            f.write("{nope")
        assert ib.list_ideas() == [] and ib.get_settings()["auto"] is True


# --------------------------------------------------------------------------- #
# running_count / reconcile
# --------------------------------------------------------------------------- #
class TestRunning:
    def test_counts_busy_grace_and_gate(self):
        ideas = [
            _idea(1, "started", session="a", started_at=NOW - 1000),  # working
            _idea(2, "started", session="b", started_at=NOW - 1000),  # idle
            _idea(3, "started", session="c", started_at=NOW - 10),  # just started
            _idea(4, "started", session="d", started_at=NOW - 1000),  # in the gate
            _idea(5, "done", session="e"),
        ]
        rows = {
            "a": {"activity": "working"},
            "b": {"activity": "idle"},
            "e": {"activity": "working"},
        }
        assert ib.running_count(ideas, rows, lambda t: t == "d", NOW) == 3


class TestReconcile:
    def _started(self, title, at):
        a = ib.add("idea for %s" % title)
        ib._claim(a["id"], at)
        if title:
            ib._set_session(a["id"], title)
        return a["id"]

    def test_gone_session_marks_done_once(self, events):
        old = self._started("s1", NOW - 1000)
        kept = self._started("s2", NOW - 1000)
        assert ib.reconcile({"s2"}, lambda t: False, NOW) == [old]
        got = ib.get(old)
        assert got["status"] == "done" and "s1" in got["note"]
        assert ib.get(kept)["status"] == "started"
        assert ib.reconcile({"s2"}, lambda t: False, NOW) == []  # idempotent

    def test_grace_gate_and_unreadable_engine(self):
        fresh = self._started("s1", NOW - 5)
        gated = self._started("s2", NOW - 1000)
        assert ib.reconcile(set(), lambda t: t == "s2", NOW) == []
        assert ib.reconcile(None, lambda t: False, NOW + 9999) == []
        assert (
            ib.get(fresh)["status"] == "started"
            and ib.get(gated)["status"] == "started"
        )

    def test_a_rename_is_not_a_close(self):
        from backend.web.core import rename, rename_stores

        rename_stores.install()
        assert "ideas.json" in rename.registered_files()
        kept = self._started("old-name", NOW - 1000)
        assert ib.rename_session("old-name", "new-name") is True
        assert ib.get(kept)["session"] == "new-name"
        assert ib.reconcile({"new-name"}, lambda t: False, NOW) == []
        assert ib.rename_session("nobody", "x") is False

    def test_claim_without_a_session_goes_back_in_line(self):
        orphan = self._started("", NOW - 1000)
        assert ib.reconcile(set(), lambda t: False, NOW) == [orphan]
        assert ib.get(orphan)["status"] == "waiting"


# --------------------------------------------------------------------------- #
# start_idea (the create is faked)
# --------------------------------------------------------------------------- #
@pytest.fixture
def placed(monkeypatch):
    monkeypatch.setattr(ib, "_place", lambda idea: {"repo_path": "/r"})
    monkeypatch.setattr(ib, "_free_title", lambda base: base)


class TestStart:
    def test_success_names_the_session(self, placed):
        a = ib.add("Add a dark mode to settings")
        sent = []

        async def create(payload, auto):
            sent.append((payload, auto))
            return 202, {"title": payload["title"]}

        status, body = asyncio.run(ib.start_idea(a["id"], auto=True, create=create))
        assert status == 202 and body["session"]
        payload, auto = sent[0]
        assert auto is True and payload["repo_path"] == "/r"
        assert payload["prompt"].startswith(ib.PREAMBLE)
        assert payload["prompt"].endswith("Add a dark mode to settings")
        assert "dark-mode" in payload["title"]
        got = ib.get(a["id"])
        assert got["status"] == "started" and got["session"] == payload["title"]
        # A second start of the same idea is refused.
        status, _ = asyncio.run(ib.start_idea(a["id"], create=create))
        assert status == 409

    def test_a_start_by_itself_says_so_with_its_words(self, placed, events):
        """The bell's "Started from Ideas: …" row (SPEC §8.4.3, no toast)
        reads ``auto`` and ``text`` off the started event; a person's own
        Start now carries neither."""

        async def create(payload, auto):
            return 202, {"title": payload["title"]}

        a = ib.add("Add a dark mode to settings")
        asyncio.run(ib.start_idea(a["id"], auto=True, create=create))
        b = ib.add("Fix the login page")
        asyncio.run(ib.start_idea(b["id"], create=create))
        started = [
            e["data"]
            for e in events
            if e["event"] == "ideas.changed"
            and e["data"].get("what") == "started"
            and e["data"].get("session")
        ]
        by_id = {d["id"]: d for d in started}
        assert by_id[a["id"]]["auto"] is True
        assert by_id[a["id"]]["text"] == "Add a dark mode to settings"
        assert "auto" not in by_id[b["id"]] and "text" not in by_id[b["id"]]

    def test_failure_puts_it_back_and_holds_auto_retries(self, placed):
        a = ib.add("broken")

        async def create(payload, auto):
            return 400, {"error": "no such folder"}

        status, body = asyncio.run(
            ib.start_idea(a["id"], auto=True, create=create, now=NOW)
        )
        assert status == 400 and body["error"] == "no such folder"
        got = ib.get(a["id"])
        assert got["status"] == "waiting" and got["tried_at"] == NOW
        assert "no such folder" in got["note"]
        # A person's Start now failing does not hold the picker back.
        b = ib.add("also broken")
        asyncio.run(ib.start_idea(b["id"], auto=False, create=create, now=NOW))
        assert ib.get(b["id"])["tried_at"] == 0

    def test_create_raising_never_leaves_a_claim(self, placed):
        a = ib.add("boom")

        async def create(payload, auto):
            raise RuntimeError("kaboom")

        status, _ = asyncio.run(ib.start_idea(a["id"], create=create))
        assert status == 500 and ib.get(a["id"])["status"] == "waiting"

    def test_unknown_id(self):
        assert asyncio.run(ib.start_idea("nope"))[0] == 404

    def test_tick_starts_one_when_there_is_room(self, placed, monkeypatch):
        ib.add_many(["first", "second"])
        monkeypatch.setattr(ib, "_live_titles", lambda: set())
        monkeypatch.setattr(ib, "_usage_now", lambda: OK_USAGE)
        monkeypatch.setattr(ib, "_capacity_now", lambda: ROOM)
        monkeypatch.setattr(ib, "_rows", lambda: {})
        monkeypatch.setattr(ib, "_where", lambda: (True, ""))
        calls = []

        async def create(payload, auto):
            calls.append(payload["title"])
            return 202, {"title": payload["title"]}

        monkeypatch.setattr(ib, "_default_create", create)
        started = asyncio.run(ib.tick())
        assert started and len(calls) == 1 and calls[0].startswith("first")
        # The next pass sees one running (inside its start grace): no second.
        assert asyncio.run(ib.tick()) is None
        assert ib._LAST["reason"].startswith("Waiting: 1 idea is already running")


def test_usage_reading_never_fetches(monkeypatch):
    """The picker reads the cached meter only: no network call of its own."""
    from backend.providers import claude_usage_api as api

    def boom():
        raise AssertionError("the picker fetched the usage endpoint")

    monkeypatch.setattr(api, "_fetch_raw", boom)
    ib._usage_now()  # None or a cached reading — never a fetch


# --------------------------------------------------------------------------- #
# Routes
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch, placed):
    from fastapi.testclient import TestClient

    from backend.web import server

    monkeypatch.setattr(
        ib, "_usage_now", lambda: {"session": {"percent_used": 72}, "weekly": None}
    )
    monkeypatch.setattr(ib, "_capacity_now", lambda: ROOM)
    monkeypatch.setattr(ib, "_rows", lambda: {})
    monkeypatch.setattr(ib, "_where", lambda: (True, ""))
    return TestClient(server.app)


class TestRoutes:
    def test_round_trip(self, client):
        r = client.post("/api/ideas", json={"texts": ["one", "two", "three"]})
        assert r.status_code == 201
        ids = [i["id"] for i in r.json()["ideas"]]
        body = client.get("/api/ideas").json()
        assert [i["text"] for i in body["ideas"]] == ["one", "two", "three"]
        assert (
            body["status_line"] == "Waiting: the 5-hour window is 72% used (limit 60%)."
        )
        assert body["settings"]["auto"] is True and body["usage"]["five_hour"] == 72
        assert "under 60%" in body["rule"]

        r = client.post("/api/ideas/reorder", json={"ids": [ids[2]]})
        assert [i["text"] for i in r.json()["ideas"]] == ["three", "one", "two"]
        r = client.patch("/api/ideas/" + ids[0], json={"text": "uno"})
        assert r.json()["idea"]["text"] == "uno"
        assert (
            client.patch("/api/ideas/" + ids[0], json={"order": 1}).status_code == 400
        )
        assert client.patch("/api/ideas/nope", json={"text": "x"}).status_code == 404
        assert client.delete("/api/ideas/" + ids[1]).json() == {"ok": True}
        assert client.delete("/api/ideas/" + ids[1]).status_code == 404
        r = client.post("/api/ideas/%s/done" % ids[2])
        assert r.json()["idea"]["status"] == "done"

    def test_add_one_and_bad_bodies(self, client):
        r = client.post(
            "/api/ideas", json={"text": "solo", "session": "worker-1", "repo": "/r"}
        )
        assert r.status_code == 201
        idea = r.json()["ideas"][0]
        assert idea["source"] == "worker-1" and idea["repo"] == "/r"
        assert client.post("/api/ideas", json={"text": ""}).status_code == 400
        assert client.post("/api/ideas", json={}).status_code == 400

    def test_settings_and_ready_line(self, client, monkeypatch):
        assert client.get("/api/ideas/settings").json()["max_running"] == 1
        r = client.put("/api/ideas/settings", json={"session_limit": 80})
        assert r.json()["session_limit"] == 80
        assert (
            client.put("/api/ideas/settings", json={"session_limit": 500}).status_code
            == 400
        )
        client.post("/api/ideas", json={"text": "go"})
        body = client.get("/api/ideas").json()
        assert body["ready"] is True and body["status_line"].startswith("Ready")

    def test_start_now(self, client, monkeypatch):
        async def create(payload, auto):
            assert auto is False  # a person's start is not queued
            return 202, {"title": payload["title"]}

        monkeypatch.setattr(ib, "_default_create", create)
        idea = client.post("/api/ideas", json={"text": "Try the new parser"}).json()[
            "ideas"
        ][0]
        r = client.post("/api/ideas/%s/start" % idea["id"])
        assert r.status_code == 202 and r.json()["session"].startswith("try-new-parser")
        assert client.post("/api/ideas/%s/start" % idea["id"]).status_code == 409
        row = client.get("/api/ideas").json()["ideas"][0]
        assert row["status"] == "started" and row["session_open"] is False


# --------------------------------------------------------------------------- #
# MCP add_idea (over a stubbed POST /api/ideas)
# --------------------------------------------------------------------------- #
class TestMcpAddIdea:
    def _box(self, monkeypatch, answer=None, error=None):
        from backend import client as _client
        from tests.unit._mcp_fakes import FakeCtx, make_box, row

        box, api, clock = make_box(
            [row("orch"), row("w1", parent="orch", spawned=True)], me="w1"
        )
        sent = []

        def post(path, body=None, **kw):
            sent.append((path, body))
            if error is not None:
                raise _client.ApiError(*error)
            return answer

        monkeypatch.setattr(api, "post", post)
        return box, FakeCtx(clock), sent

    def test_posts_the_idea_stamped_with_the_session(self, monkeypatch):
        answer = {"ideas": [{"id": "idea_1", "status": "waiting", "repo": "/r"}]}
        box, ctx, sent = self._box(monkeypatch, answer=answer)
        out = box.add_idea({"text": "  Try a faster parser  ", "repo": "/r"}, ctx)
        assert sent == [
            (
                "/api/ideas",
                {"text": "Try a faster parser", "repo": "/r", "session": "w1"},
            )
        ]
        assert (
            out["id"] == "idea_1"
            and out["status"] == "waiting"
            and out["session"] == "w1"
        )

    def test_errors(self, monkeypatch):
        from backend.mcp.protocol import ToolError

        box, ctx, _ = self._box(monkeypatch, error=(404, "Not Found"))
        with pytest.raises(ToolError, match="no idea backlog"):
            box.add_idea({"text": "x"}, ctx)
        box, ctx, _ = self._box(monkeypatch, error=(400, "an idea needs some text"))
        with pytest.raises(ToolError, match="needs some text"):
            box.add_idea({"text": "x"}, ctx)
        with pytest.raises(ToolError):
            box.add_idea({"text": "   "}, ctx)

    def test_registered_with_its_schema_and_not_in_peer_mode(self):
        from backend.mcp import playbooks
        from backend.mcp.peer_tools import PEER_TOOL_NAMES
        from backend.mcp.protocol import SchemaError, validate
        from backend.mcp.tools import INSTRUCTIONS, build_tools
        from tests.unit._mcp_fakes import make_box

        box, _, _ = make_box([])
        tool = {t.name: t for t in build_tools(box)}["add_idea"]
        assert tool.annotations["readOnlyHint"] is False
        assert "add_idea" in INSTRUCTIONS and "add_idea" in playbooks.TOOL_NAMES
        assert "add_idea" not in PEER_TOOL_NAMES
        validate({"text": "x"}, tool.input_schema)
        with pytest.raises(SchemaError):
            validate({"repo": "/r"}, tool.input_schema)
