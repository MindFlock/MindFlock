"""The Follow-up tools (``add_followup``, ``list_followups``,
``update_followup``, ``report_check``) over a fake ``/api/followups`` store
shaped after docs/followups.md's REST table."""

from __future__ import annotations

import copy
import time
import urllib.parse

import pytest

from backend import client
from backend.mcp import followups, playbooks
from backend.mcp.protocol import SchemaError, ToolError, validate
from backend.mcp.tools import INSTRUCTIONS, build_tools
from backend.providers import mcp_attach

from tests.unit._mcp_fakes import FakeCtx, make_box, row

NAMES = ("add_followup", "list_followups", "update_followup", "report_check")
HOUR = 3600.0


def _tree():
    return [
        row("orch"),
        row("w1", parent="orch", spawned=True),
        row("w1a", parent="w1", spawned=True),
        row("other"),
        # A fresh check session: no parent, read-only.
        row("check-decodo"),
    ]


class FollowupStore:
    """Enough of ``/api/followups`` for the tools: records every request in
    ``api.calls`` (via the wrapped fake) and answers like the spec says."""

    def __init__(self, api, now):
        self.api = api
        self.now = now
        self.items = []
        self.route = True
        self._next = iter("f%07d" % i for i in range(1, 1000))
        inner = api.request

        def request(method, path, payload=None, **kw):
            parsed = urllib.parse.urlsplit(path)
            if not parsed.path.startswith("/api/followups"):
                return inner(method, path, payload, **kw)
            api.calls.append((method, path, copy.deepcopy(payload)))
            key = (method, parsed.path)
            if key in api.errors:
                raise api.errors[key]
            if not self.route:
                raise client.ApiError(404, "Not Found")
            parts = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p]
            q = dict(urllib.parse.parse_qsl(parsed.query))
            return copy.deepcopy(self.handle(method, parts[2:], payload, q))

        api.request = request

    def seed(self, **kw):
        item = {
            "id": kw.pop("id", None) or next(self._next),
            "title": "t",
            "question": "q?",
            "status": "watching",
            "session": "",
            "schedule": {"next_at": self.now + HOUR, "queue": []},
            "checks": [],
            "checking": None,
            "outcome": None,
        }
        item.update(kw)
        self.items.append(item)
        return item

    def _get(self, fid):
        for item in self.items:
            if item["id"] == fid:
                return item
        raise client.ApiError(404, "no such follow-up")

    def handle(self, method, rest, payload, q):
        if not rest:
            if method == "GET":
                items = [
                    i
                    for i in self.items
                    if q.get("closed") == "1" or i["status"] != "closed"
                ]
                return {"followups": items, "counts": {"watching": len(items)}}
            item = self.seed(
                **{k: v for k, v in payload.items() if k not in ("when", "every")}
            )
            return {"followup": item}
        item = self._get(rest[0])
        if len(rest) == 1:
            if method == "GET":
                return {"followup": item}
            if method == "DELETE":
                self.items.remove(item)
                return {"ok": True}
            item.update(payload)
            return {"followup": item}
        action = rest[1]
        if action in ("snooze", "reopen"):
            item.update(status="watching", outcome=None)
            item["schedule"]["next_at"] = self.now + 2 * 86400
        elif action == "close":
            item.update(status="closed", outcome=payload["outcome"])
            item["schedule"]["next_at"] = None
        elif action == "check-now":
            if item["status"] in ("closed", "checking"):
                raise client.ApiError(409, "already %s" % item["status"])
            item.update(status="checking", checking={"via": "origin"})
            item["schedule"]["next_at"] = None
        elif action == "checks":
            item["checks"].append(dict(payload, n=len(item["checks"]) + 1))
            if payload["verdict"] == "not_yet":
                item["status"] = "watching"
            else:
                item.update(status="needs_you", needs_you_reason="it worked")
                item["schedule"]["next_at"] = None
        return {"followup": item}


def _box(me="w1", scope=None):
    box, api, clock = make_box(_tree(), me=me, scope=scope)
    store = FollowupStore(api, clock.time())
    return box, api, store, FakeCtx(clock)


def _sent(api, method, path=None):
    return [
        (p, body)
        for (m, p, body) in api.calls
        if m == method
        and p.startswith("/api/followups")
        and (path is None or urllib.parse.urlsplit(p).path == path)
    ]


# --------------------------------------------------------------------------- #
# Registry, text budgets, attach, peer mode
# --------------------------------------------------------------------------- #
class TestRegistry:
    def test_served_with_annotations(self):
        box, _, _, _ = _box()
        by = {t.name: t for t in build_tools(box)}
        for n in NAMES:
            assert n in by and n in playbooks.TOOL_NAMES
        assert by["list_followups"].annotations["readOnlyHint"] is True
        for n in ("add_followup", "update_followup", "report_check"):
            ann = by[n].annotations
            assert ann["readOnlyHint"] is False
            assert ann["destructiveHint"] is False
            assert ann["openWorldHint"] is False

    def test_text_budgets_and_closed_schemas(self):
        box, _, _, _ = _box()
        by = {t.name: t for t in build_tools(box)}
        assert len(INSTRUCTIONS) <= 2000
        for n in NAMES:
            assert len(by[n].description) <= 1500, n
            assert by[n].input_schema["additionalProperties"] is False
            assert n in INSTRUCTIONS
        assert "baseline now" in INSTRUCTIONS

    def test_add_description_says_when_and_what_makes_a_good_check(self):
        d = followups.D_ADD
        for phrase in (
            "training/eval run",
            "long test",
            "deploy",
            "config",
            "flakiness fix",
            "backfill",
            "let's see if this helps",
            "baseline",
            "NOW",
            "how",
            "One follow-up per question",
            "list_followups",
        ):
            assert phrase in d, phrase
        assert "exactly once" in followups.D_REPORT
        assert "not_yet" in followups.D_REPORT and "next_check" in followups.D_REPORT

    def test_auto_approved_add_list_and_report_but_not_update(self):
        for n in ("add_followup", "list_followups", "report_check"):
            assert n in mcp_attach.AUTO_APPROVED_TOOLS
        assert "update_followup" not in mcp_attach.AUTO_APPROVED_TOOLS

    def test_never_offered_to_a_peer(self):
        from backend.mcp.peer_tools import PEER_TOOL_NAMES, PeerClient, build_peer_tools

        assert not set(NAMES) & set(PEER_TOOL_NAMES)
        served = {t.name for t in build_peer_tools(PeerClient(env={}))}
        assert not set(NAMES) & served

    def test_schemas(self):
        box, _, _, _ = _box()
        by = {t.name: t for t in build_tools(box)}
        validate({"title": "x", "question": "y"}, by["add_followup"].input_schema)
        with pytest.raises(SchemaError):
            validate({"title": "x"}, by["add_followup"].input_schema)
        with pytest.raises(SchemaError):
            validate(
                {"title": "x", "question": "y", "mode": "cron"},
                by["add_followup"].input_schema,
            )
        with pytest.raises(SchemaError):
            validate(
                {"id": "a", "verdict": "stalled", "summary": "s"},
                by["report_check"].input_schema,
            )
        with pytest.raises(SchemaError):
            validate({"id": "a", "close": "done"}, by["update_followup"].input_schema)


# --------------------------------------------------------------------------- #
# when_label
# --------------------------------------------------------------------------- #
class TestWhenLabel:
    def test_readable_local_time_and_relative(self):
        now = time.mktime((2026, 12, 6, 16, 0, 0, 0, 0, -1))
        assert followups.when_label(now + 17 * HOUR, now) == (
            "Mon 2026-12-07 09:00 (in 17h)"
        )
        assert followups.when_label(now - 2 * 86400, now).endswith("(2d ago)")
        assert followups.when_label(now + 30, now).endswith("(now)")
        assert followups.when_label(now + 90 * 60, now).endswith("(in 1h)")

    @pytest.mark.parametrize("bad", [None, 0, "", "x", True, -5])
    def test_none_is_blank(self, bad):
        assert followups.when_label(bad, 1000.0) == ""


# --------------------------------------------------------------------------- #
# add_followup
# --------------------------------------------------------------------------- #
class TestAdd:
    def test_full_body_is_stamped_with_session_and_created_by(self):
        box, api, store, ctx = _box()
        out = box.add_followup(
            {
                "title": "Decodo: halve request rate",
                "question": "Did errors stay flat while traffic halved?",
                "when": "tomorrow 9am, in 1w",
                "every": "1d",
                "max_checks": 5,
                "success": "4xx ≤ last week",
                "baseline": "1.2M req/day, 0.8% 4xx",
                "how": "uv run scripts/decodo_stats.py",
                "links": ["https://grafana/x", "  "],
                "pr_url": "https://github.com/o/r/pull/1",
                "priority": "high",
                "auto_close": True,
            },
            ctx,
        )
        ((path, body),) = _sent(api, "POST", "/api/followups")
        assert body == {
            "title": "Decodo: halve request rate",
            "question": "Did errors stay flat while traffic halved?",
            "when": "tomorrow 9am, in 1w",
            "every": "1d",
            "max_checks": 5,
            "success": "4xx ≤ last week",
            "baseline": "1.2M req/day, 0.8% 4xx",
            "how": "uv run scripts/decodo_stats.py",
            "links": ["https://grafana/x"],
            "pr_url": "https://github.com/o/r/pull/1",
            "priority": "high",
            "auto_close": True,
            "session": "w1",
            "created_by": "agent",
        }
        assert out["id"] == store.items[0]["id"]
        assert out["title"] == "Decodo: halve request rate"
        assert out["status"] == "watching"
        assert out["next_check"].endswith("(in 1h)")
        assert out["session"] == "w1"

    def test_defaults(self):
        box, api, _, ctx = _box()
        box.add_followup({"title": " a  b ", "question": "q?"}, ctx)
        ((_, body),) = _sent(api, "POST")
        assert body == {
            "title": "a b",
            "question": "q?",
            "when": "tomorrow",
            "session": "w1",
            "created_by": "agent",
        }

    def test_external_client_sends_no_session(self):
        box, api, _, ctx = _box(me=None)
        out = box.add_followup({"title": "a", "question": "q"}, ctx)
        ((_, body),) = _sent(api, "POST")
        assert "session" not in body and body["created_by"] == "agent"
        assert "session" not in out

    @pytest.mark.parametrize("scope", ["readonly", "children", "all"])
    def test_allowed_in_every_scope(self, scope):
        box, api, _, ctx = _box(scope=scope)
        box.add_followup({"title": "a", "question": "q"}, ctx)
        assert len(_sent(api, "POST")) == 1

    def test_modes(self):
        box, api, _, ctx = _box()
        box.add_followup(
            {"title": "a", "question": "q", "mode": "command", "command": "make t"},
            ctx,
        )
        box.add_followup({"title": "b", "question": "q", "mode": "you"}, ctx)
        bodies = [b for _, b in _sent(api, "POST")]
        assert bodies[0]["mode"] == "command" and bodies[0]["command"] == "make t"
        assert bodies[1]["mode"] == "you" and "command" not in bodies[1]

    def test_bad_input_is_refused_before_any_call(self):
        box, api, _, ctx = _box()
        for args, match in (
            ({"question": "q"}, "needs title"),
            ({"title": "a", "question": "  "}, "needs question"),
            ({"title": "a", "question": "q", "mode": "command"}, "needs command"),
            (
                {"title": "a", "question": "q", "command": "ls"},
                'only for mode "command"',
            ),
            ({"title": "a", "question": "q", "priority": "urgent"}, "priority"),
            ({"title": "a", "question": "q", "mode": "cron"}, "mode"),
            ({"title": "a", "question": "q" * 2001}, "limit is 2000"),
        ):
            with pytest.raises(ToolError, match=match):
                box.add_followup(args, ctx)
        assert not _sent(api, "POST")

    def test_server_error_is_a_tool_error(self):
        box, api, _, ctx = _box()
        api.errors[("POST", "/api/followups")] = client.ApiError(
            400, "cannot read when text: 'someday'"
        )
        with pytest.raises(ToolError, match="someday"):
            box.add_followup({"title": "a", "question": "q", "when": "someday"}, ctx)

    def test_server_without_followups(self):
        box, _, store, ctx = _box()
        store.route = False
        with pytest.raises(ToolError, match="no follow-ups"):
            box.add_followup({"title": "a", "question": "q"}, ctx)


# --------------------------------------------------------------------------- #
# list_followups
# --------------------------------------------------------------------------- #
class TestList:
    def _seeded(self, me="w1"):
        box, api, store, ctx = _box(me=me)
        store.seed(id="a1", session="w1", question="x" * 300)
        store.seed(
            id="a2",
            session="other",
            status="needs_you",
            needs_you_reason="it worked",
            checks=[{"n": 1, "verdict": "worked", "at": store.now - HOUR}],
            schedule={"next_at": None},
        )
        store.seed(id="a3", session="w1", status="closed", outcome="dropped")
        return box, api, store, ctx

    def test_mine_by_default_inside_a_session(self):
        box, api, _, ctx = self._seeded()
        out = box.list_followups({}, ctx)
        assert out["mine"] is True
        assert [r["id"] for r in out["followups"]] == ["a1"]
        ((path, _),) = _sent(api, "GET")
        assert path == "/api/followups?closed=0"
        (r,) = out["followups"]
        assert r["question"].endswith("…")
        assert len(r["question"]) == followups.QUESTION_PREVIEW + 1
        assert r["session"] == "w1" and r["status"] == "watching"
        assert r["next_check"].endswith("(in 1h)")
        assert out["counts"] == {"watching": 2}

    def test_everyone_and_closed(self):
        box, api, _, ctx = self._seeded()
        out = box.list_followups({"mine": False, "closed": True}, ctx)
        assert [r["id"] for r in out["followups"]] == ["a1", "a2", "a3"]
        a2 = out["followups"][1]
        assert a2["verdict"] == "worked" and a2["checks"] == 1
        assert a2["needs_you_reason"] == "it worked"
        assert "next_check" not in a2
        assert out["followups"][2]["outcome"] == "dropped"
        assert _sent(api, "GET")[0][0] == "/api/followups?closed=1"

    def test_external_client_sees_everyone(self):
        box, _, _, ctx = self._seeded(me=None)
        out = box.list_followups({}, ctx)
        assert out["mine"] is False and len(out["followups"]) == 2
        out = box.list_followups({"mine": True}, ctx)
        assert "note" in out and out["mine"] is False

    def test_limit_is_applied_after_the_mine_filter(self):
        box, api, store, ctx = _box()
        for i in range(5):
            store.seed(session="other")
        for i in range(3):
            store.seed(session="w1")
        out = box.list_followups({"limit": 2}, ctx)
        assert len(out["followups"]) == 2 and out["more"] == 1
        assert "limit" not in _sent(api, "GET")[0][0]

    def test_one_in_full_with_checks(self):
        box, api, _, ctx = self._seeded()
        out = box.list_followups({"id": "a2"}, ctx)
        fu = out["followup"]
        assert fu["id"] == "a2" and fu["needs_you_reason"] == "it worked"
        assert fu["checks"][0]["verdict"] == "worked"
        assert fu["checks"][0]["at_label"].endswith("(1h ago)")
        assert _sent(api, "GET")[0][0] == "/api/followups/a2"
        with pytest.raises(ToolError, match="no follow-up 'zz'"):
            box.list_followups({"id": "zz"}, ctx)

    def test_readonly_scope_reads(self):
        box, api, store, ctx = _box(scope="readonly")
        store.seed(session="w1")
        assert len(box.list_followups({}, ctx)["followups"]) == 1

    def test_api_error_is_a_tool_error(self):
        box, api, _, ctx = _box()
        api.errors[("GET", "/api/followups")] = client.ApiError(500, "boom")
        with pytest.raises(ToolError, match="list_followups failed: boom"):
            box.list_followups({}, ctx)


# --------------------------------------------------------------------------- #
# update_followup
# --------------------------------------------------------------------------- #
class TestUpdate:
    def _seeded(self, me="w1", scope=None):
        box, api, store, ctx = _box(me=me, scope=scope)
        store.seed(id="s0", session="w1")
        store.seed(id="s1", session="w1a")
        store.seed(id="s2", session="")
        store.seed(id="s3", session="other")
        store.seed(id="s4", session="w1", status="closed", outcome="dropped")
        return box, api, store, ctx

    def test_when_snoozes_an_open_one(self):
        box, api, _, ctx = self._seeded()
        out = box.update_followup({"id": "s0", "when": "in 2d"}, ctx)
        ((path, body),) = _sent(api, "POST")
        assert path == "/api/followups/s0/snooze" and body == {"when": "in 2d"}
        assert out["followup"]["next_check"].endswith("(in 2d)")

    def test_when_reopens_a_closed_one(self):
        box, api, _, ctx = self._seeded()
        out = box.update_followup({"id": "s4", "when": "mon 9am"}, ctx)
        ((path, body),) = _sent(api, "POST")
        assert path == "/api/followups/s4/reopen" and body == {"when": "mon 9am"}
        assert out["followup"]["status"] == "watching"

    def test_close_with_note(self):
        box, api, _, ctx = self._seeded()
        out = box.update_followup(
            {"id": "s0", "close": "worked", "note": "  4xx flat  "}, ctx
        )
        ((path, body),) = _sent(api, "POST")
        assert path == "/api/followups/s0/close"
        assert body == {"outcome": "worked", "note": "4xx flat"}
        assert out["followup"]["status"] == "closed"
        assert out["followup"]["outcome"] == "worked"

    def test_check_now(self):
        box, api, _, ctx = self._seeded()
        out = box.update_followup({"id": "s0", "check_now": True}, ctx)
        ((path, body),) = _sent(api, "POST")
        assert path == "/api/followups/s0/check-now" and body == {}
        assert out["followup"]["status"] == "checking"
        with pytest.raises(ToolError, match="already checking"):
            box.update_followup({"id": "s0", "check_now": True}, ctx)

    def test_remove(self):
        box, api, store, ctx = self._seeded()
        out = box.update_followup({"id": "s2", "remove": True}, ctx)
        assert out["removed"] == "s2" and out["followup"]["id"] == "s2"
        assert _sent(api, "DELETE")[0][0] == "/api/followups/s2"
        assert "s2" not in [i["id"] for i in store.items]

    def test_field_edits_patch(self):
        box, api, store, ctx = self._seeded()
        box.update_followup(
            {
                "id": "s0",
                "question": "Q2?",
                "baseline": "now: 3",
                "how": "look",
                "success": "",
                "title": " new   title ",
                "every": "6h",
                "priority": "low",
            },
            ctx,
        )
        ((path, body),) = _sent(api, "PATCH")
        assert path == "/api/followups/s0"
        assert body == {
            "title": "new title",
            "question": "Q2?",
            "success": "",
            "baseline": "now: 3",
            "how": "look",
            "every": "6h",
            "priority": "low",
        }

    @pytest.mark.parametrize(
        "args",
        [
            {"when": "in 1d", "close": "worked"},
            {"check_now": True, "remove": True},
            {"close": "dropped", "question": "q"},
            {"when": "in 1d", "baseline": "b"},
        ],
    )
    def test_one_action_per_call(self, args):
        box, api, _, ctx = self._seeded()
        with pytest.raises(ToolError, match="one action per call"):
            box.update_followup(dict(args, id="s0"), ctx)
        assert not [c for c in api.calls if c[1].startswith("/api/followups")]

    def test_bad_input(self):
        box, api, _, ctx = self._seeded()
        for args, match in (
            ({"id": "s0"}, "nothing to change"),
            ({"id": " "}, "needs id"),
            ({"id": "s0", "note": "x"}, "note goes with close"),
            ({"id": "s0", "close": "done"}, "close must be"),
            ({"id": "s0", "title": "  "}, "title must not be empty"),
            ({"id": "s0", "priority": "urgent"}, "priority"),
            ({"id": "zz", "check_now": True}, "no follow-up 'zz'"),
        ):
            with pytest.raises(ToolError, match=match):
                box.update_followup(args, ctx)

    def test_own_child_and_loose_ones(self):
        box, _, _, ctx = self._seeded()
        for fid in ("s0", "s1", "s2"):
            box.update_followup({"id": fid, "priority": "high"}, ctx)

    def test_others_are_refused(self):
        box, api, _, ctx = self._seeded()
        with pytest.raises(ToolError, match="belongs to session 'other'"):
            box.update_followup({"id": "s3", "close": "dropped"}, ctx)
        assert not _sent(api, "POST")

    def test_the_person_asked_changes_any(self):
        box, api, _, ctx = self._seeded()
        box.update_followup({"id": "s3", "close": "dropped", "person_asked": True}, ctx)
        assert _sent(api, "POST")[0][0] == "/api/followups/s3/close"

    def test_scope_all_changes_any(self):
        box, _, _, ctx = self._seeded(scope="all")
        box.update_followup({"id": "s3", "priority": "low"}, ctx)

    def test_readonly_may_change_its_own(self):
        box, _, _, ctx = self._seeded(scope="readonly")
        box.update_followup({"id": "s0", "when": "in 1d"}, ctx)
        with pytest.raises(ToolError):
            box.update_followup({"id": "s3", "when": "in 1d"}, ctx)

    def test_external_client(self):
        box, _, _, ctx = self._seeded(me=None)
        box.update_followup({"id": "s2", "priority": "low"}, ctx)
        with pytest.raises(ToolError, match="a session you spawned"):
            box.update_followup({"id": "s0", "priority": "low"}, ctx)
        box.policy.spawned_by_me.add("w1")
        box.update_followup({"id": "s1", "priority": "low"}, ctx)


# --------------------------------------------------------------------------- #
# report_check
# --------------------------------------------------------------------------- #
class TestReportCheck:
    def test_from_a_fresh_check_session_without_a_parent(self):
        box, api, store, ctx = _box(me="check-decodo", scope="readonly")
        store.seed(id="d1", session="other")
        out = box.report_check(
            {
                "id": "d1",
                "verdict": "worked",
                "summary": " 4xx 0.7% vs 0.8%; volume 52%. ",
                "evidence": "decodo_stats.py output…",
            },
            ctx,
        )
        ((path, body),) = _sent(api, "POST")
        assert path == "/api/followups/d1/checks"
        assert body == {
            "verdict": "worked",
            "summary": "4xx 0.7% vs 0.8%; volume 52%.",
            "evidence": "decodo_stats.py output…",
            "by": "agent",
            "session": "check-decodo",
        }
        assert out["status"] == "needs_you" and out["verdict"] == "worked"
        assert out["needs_you_reason"] == "it worked"

    def test_not_yet_carries_next_check(self):
        box, api, store, ctx = _box()
        store.seed(id="d1", session="w1")
        out = box.report_check(
            {
                "id": "d1",
                "verdict": "not_yet",
                "summary": "Only 6 h of data.",
                "next_check": "in 6h",
            },
            ctx,
        )
        ((_, body),) = _sent(api, "POST")
        assert body["next_check"] == "in 6h"
        assert out["status"] == "watching" and "next_check" in out

    def test_external_client_sends_no_session(self):
        box, api, store, ctx = _box(me=None)
        store.seed(id="d1")
        box.report_check({"id": "d1", "verdict": "inconclusive", "summary": "s"}, ctx)
        ((_, body),) = _sent(api, "POST")
        assert "session" not in body and body["by"] == "agent"

    def test_bad_input_and_unknown_id(self):
        box, api, _, ctx = _box()
        for args, match in (
            ({"verdict": "worked", "summary": "s"}, "needs id"),
            ({"id": "d1", "verdict": "stalled", "summary": "s"}, "verdict"),
            ({"id": "d1", "verdict": "worked", "summary": " "}, "needs summary"),
        ):
            with pytest.raises(ToolError, match=match):
                box.report_check(args, ctx)
        assert not _sent(api, "POST")
        with pytest.raises(ToolError, match="no follow-up 'd9'"):
            box.report_check({"id": "d9", "verdict": "worked", "summary": "s"}, ctx)

    def test_wrong_state_is_a_tool_error(self):
        box, api, store, ctx = _box()
        store.seed(id="d1")
        api.errors[("POST", "/api/followups/d1/checks")] = client.ApiError(
            409, "follow-up d1 is closed"
        )
        with pytest.raises(ToolError, match="is closed"):
            box.report_check({"id": "d1", "verdict": "worked", "summary": "s"}, ctx)
