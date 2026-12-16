"""The To-do tools (``add_todo``, ``list_todos``, ``update_todo``) over the
fake ``/api/todo`` store in :mod:`tests.unit._mcp_fakes`."""

from __future__ import annotations

import pytest

from backend import client
from backend.mcp import playbooks
from backend.mcp.protocol import SchemaError, ToolError, validate
from backend.mcp.tools import INSTRUCTIONS, build_tools
from backend.mcp import todos

from tests.unit._mcp_fakes import FakeCtx, make_box, row

NAMES = ("add_todo", "list_todos", "update_todo")


def _tree():
    return [
        row("orch"),
        row("w1", parent="orch", spawned=True),
        row("w1a", parent="w1", spawned=True),
        row("other"),
    ]


def _box(me="w1", scope=None, managed_marker=False):
    box, api, clock = make_box(
        _tree(), me=me, scope=scope, managed_marker=managed_marker
    )
    return box, api, FakeCtx(clock)


def _seed(api, *items):
    for i, it in enumerate(items):
        api.todos.append(dict({"id": "s%d" % i, "done": False}, **it))


def _posts(api):
    return [
        p for (m, path, p) in api.calls if m == "POST" and path == "/api/todo/items"
    ]


# --------------------------------------------------------------------------- #
# Registry, text budgets, peer mode
# --------------------------------------------------------------------------- #
class TestRegistry:
    def test_served_with_annotations(self):
        box, _, _ = _box()
        by = {t.name: t for t in build_tools(box)}
        for n in NAMES:
            assert n in by and n in playbooks.TOOL_NAMES
        assert by["list_todos"].annotations["readOnlyHint"] is True
        for n in ("add_todo", "update_todo"):
            ann = by[n].annotations
            assert ann["readOnlyHint"] is False
            assert ann["destructiveHint"] is False
            assert ann["openWorldHint"] is False

    def test_text_budgets_and_closed_schemas(self):
        box, _, _ = _box()
        by = {t.name: t for t in build_tools(box)}
        assert len(INSTRUCTIONS) <= 2000
        for n in NAMES:
            assert len(by[n].description) <= 1500, n
            assert by[n].input_schema["additionalProperties"] is False
            assert n in INSTRUCTIONS

    def test_add_description_says_when(self):
        d = todos.D_ADD
        for phrase in (
            "manual test",
            "login",
            "decision",
            # A check after a merge is NOT the person's (it waits: when=).
            "after a merge, a deploy or a time",
            "Do not hand it to the person",
            "One item per action",
            "NOT enough",
            '"manual_test"',
            '"needs_you"',
            "copy-paste",
        ):
            assert phrase in d, phrase
        assert "even if said in chat" in INSTRUCTIONS

    def test_never_offered_to_a_peer(self):
        from backend.mcp.peer_tools import (
            PEER_INSTRUCTIONS,
            PEER_TOOL_NAMES,
            PeerClient,
            build_peer_tools,
        )

        assert not set(NAMES) & set(PEER_TOOL_NAMES)
        served = {t.name for t in build_peer_tools(PeerClient(env={}))}
        assert not set(NAMES) & served
        assert "todo" not in PEER_INSTRUCTIONS

    def test_schema_caps_items_at_twenty(self):
        box, _, _ = _box()
        schema = {t.name: t for t in build_tools(box)}["add_todo"].input_schema
        ok = {"items": [{"text": "x%d" % i} for i in range(20)]}
        validate(ok, schema)
        with pytest.raises(SchemaError):
            validate({"items": [{"text": "x"}] * 21}, schema)
        with pytest.raises(SchemaError):
            validate({"kind": "chore", "text": "x"}, schema)
        with pytest.raises(SchemaError):
            validate({"items": [{"details": "no text"}]}, schema)


# --------------------------------------------------------------------------- #
# add_todo
# --------------------------------------------------------------------------- #
class TestAdd:
    def test_one_item_is_stamped_with_session_and_source(self):
        box, api, ctx = _box()
        out = box.add_todo(
            {
                "text": "Log in to staging as admin",
                "details": "open https://staging.example/billing",
                "kind": "manual_test",
                "priority": "high",
                "due": "2026-11-20T09:00",
                "link": "https://staging.example",
            },
            ctx,
        )
        (body,) = _posts(api)
        assert body == {
            "text": "Log in to staging as admin",
            "details": "open https://staging.example/billing",
            "kind": "manual_test",
            "priority": "high",
            "due": "2026-11-20T09:00",
            "link": "https://staging.example",
            "session": "w1",
            "source": "agent",
        }
        assert out["added"] == [{"id": api.todos[0]["id"], "text": body["text"]}]
        assert out["updated"] == []
        assert out["session"] == "w1"
        assert out["counts"]["needs_you"] == 1

    def test_steps_branch_and_pr_url(self):
        box, api, ctx = _box()
        box.add_todo(
            {
                "text": "Check the export",
                "steps": [
                    {"text": " Click  Export ", "expect": "a CSV downloads"},
                    "Open the file",
                ],
                "branch": "mindflock/w1",
                "pr_url": "https://github.com/o/r/pull/5",
            },
            ctx,
        )
        (body,) = _posts(api)
        assert body["steps"] == [
            {"text": "Click Export", "expect": "a CSV downloads"},
            {"text": "Open the file"},
        ]
        assert body["branch"] == "mindflock/w1"
        assert body["pr_url"] == "https://github.com/o/r/pull/5"
        # No link of its own: the PR is where it opens.
        assert body["link"] == "https://github.com/o/r/pull/5"
        by = {t.name: t for t in build_tools(box)}
        validate(
            by["add_todo"].input_schema,
            {"text": "x", "steps": [{"text": "a", "expect": "b"}], "branch": "b"},
        )
        with pytest.raises(ToolError, match="steps"):
            box.add_todo({"text": "x", "steps": [{"expect": "no text"}]}, ctx)

    def test_defaults_are_sent_as_absent(self):
        box, api, ctx = _box()
        box.add_todo(
            {"text": "  Click   Deploy ", "kind": "task", "priority": "normal"}, ctx
        )
        (body,) = _posts(api)
        assert body == {"text": "Click Deploy", "session": "w1", "source": "agent"}

    def test_several_in_one_call(self):
        box, api, ctx = _box()
        out = box.add_todo(
            {
                "items": [
                    {"text": "Step one", "kind": "manual_test"},
                    {"text": "Step two", "kind": "needs_you", "priority": "low"},
                ]
            },
            ctx,
        )
        (body,) = _posts(api)
        assert [i["text"] for i in body["items"]] == ["Step one", "Step two"]
        assert all(
            i["session"] == "w1" and i["source"] == "agent" for i in body["items"]
        )
        assert body["items"][1]["priority"] == "low"
        assert [a["text"] for a in out["added"]] == ["Step one", "Step two"]
        assert len({a["id"] for a in out["added"]}) == 2

    def test_top_level_and_items_together(self):
        box, api, ctx = _box()
        out = box.add_todo({"text": "First", "items": [{"text": "Second"}]}, ctx)
        assert [a["text"] for a in out["added"]] == ["First", "Second"]

    def test_external_client_sends_no_session(self):
        box, api, ctx = _box(me=None)
        out = box.add_todo({"text": "Approve the release"}, ctx)
        (body,) = _posts(api)
        assert body == {"text": "Approve the release", "source": "agent"}
        assert "session" not in out

    @pytest.mark.parametrize("scope", ["readonly", "children", "all"])
    def test_allowed_in_every_scope(self, scope):
        box, api, ctx = _box(scope=scope)
        box.add_todo({"text": "Check the email"}, ctx)
        assert len(api.todos) == 1

    def test_allowed_when_identity_fails_closed_to_readonly(self):
        # MindFlock attached the server but it cannot tell which session it
        # is: readonly, no session stamp — and still allowed to add.
        box, api, ctx = _box(me=None, managed_marker=True)
        assert box.policy.scope(None) == "readonly"
        box.add_todo({"text": "Check the email"}, ctx)
        assert _posts(api) == [{"text": "Check the email", "source": "agent"}]

    def test_updated_in_place_is_reported(self):
        box, api, ctx = _box()
        _seed(api, {"text": "old", "key": "k1"})
        api.todos[0]["key"] = "k1"

        # The tools never send key; a server-side merge still shows up.
        def merge(payload, q):
            return {
                "added": [],
                "updated": [dict(api.todos[0], text=payload["text"])],
                "counts": {"open": 1, "needs_you": 0, "high": 0},
            }

        api.top_routes[("POST", "/api/todo/items")] = merge
        out = box.add_todo({"text": "new"}, ctx)
        assert out["added"] == [] and out["updated"] == [{"id": "s0", "text": "new"}]

    def test_bad_input_is_refused_before_any_call(self):
        box, api, ctx = _box()
        for args in (
            {},
            {"text": "   "},
            {"text": "x", "kind": "chore"},
            {"text": "x", "priority": "urgent"},
            {"text": "x", "due": "tomorrow"},
            {"text": "x" * (todos.MAX_TEXT + 1)},
            {"items": [{"text": "x"}] * (todos.MAX_ADD + 1)},
            {"items": [{"details": "no text"}]},
        ):
            with pytest.raises(ToolError):
                box.add_todo(args, ctx)
        assert _posts(api) == []

    def test_api_error_is_a_tool_error(self):
        box, api, ctx = _box()
        api.errors[("POST", "/api/todo/items")] = client.ApiError(
            400, "text is required"
        )
        with pytest.raises(ToolError, match="add_todo failed: text is required"):
            box.add_todo({"text": "x"}, ctx)

    def test_server_without_the_extension(self):
        box, api, ctx = _box()
        api.todo_route = False
        with pytest.raises(ToolError, match="no To-do list"):
            box.add_todo({"text": "x"}, ctx)


# --------------------------------------------------------------------------- #
# list_todos
# --------------------------------------------------------------------------- #
class TestWhen:
    """add_todo(when=, pr_url=, approve=): the item waits and checks itself."""

    PR = "https://github.com/acme/widgets/pull/3931"

    def test_merged_and_live_send_a_wait_on_the_pr(self):
        box, api, ctx = _box()
        box.add_todo(
            {
                "text": "Confirm the producers fire",
                "when": "merged",
                "pr_url": self.PR,
            },
            ctx,
        )
        box.add_todo(
            {
                "text": "Forget the dropped rows",
                "when": "live",
                "pr_url": self.PR,
                "approve": "forget the dropped rows on production",
            },
            ctx,
        )
        first, second = _posts(api)
        assert first["wait"] == {"on": "pr_merged", "pr_url": self.PR}
        assert "approval" not in first
        assert second["wait"] == {"on": "live", "pr_url": self.PR}
        assert second["approval"] == {"what": "forget the dropped rows on production"}

    def test_a_time(self):
        box, api, ctx = _box()
        box.add_todo(
            {"text": "Look at the nightly run", "when": "2027-01-04T09:00"}, ctx
        )
        (body,) = _posts(api)
        assert body["wait"] == {"on": "time", "at": "2027-01-04T09:00"}

    @pytest.mark.parametrize(
        "args,needle",
        [
            ({"when": "merged"}, "pr_url"),
            ({"when": "live"}, "pr_url"),
            ({"when": "soon"}, "when must be"),
            ({"when": "2027-01-04"}, "when must be"),
            ({"approve": "publish it"}, "approve= goes with when="),
            (
                {"when": "merged", "pr_url": "https://github.com/a/b/issues/7"},
                "pull request link like https://github.com/<owner>/<repo>/pull/",
            ),
            (
                {"when": "live", "pr_url": "https://gitlab.com/a/b/-/merge_requests/7"},
                "pull request link",
            ),
        ],
    )
    def test_refusals_say_what_is_missing(self, args, needle):
        box, api, ctx = _box()
        with pytest.raises(ToolError) as err:
            box.add_todo(dict({"text": "x"}, **args), ctx)
        assert needle in str(err.value)
        assert _posts(api) == []

    def test_list_shows_the_wait(self):
        box, api, ctx = _box()
        _seed(
            api,
            {
                "text": "Confirm the producers fire",
                "session": "w1",
                "wait": {
                    "on": "pr_merged",
                    "state": "waiting",
                    "since": 1.0,
                    "pr_url": self.PR,
                },
            },
        )
        rows = box.list_todos({}, ctx)["todos"]
        assert rows[0]["wait"] == {
            "on": "pr_merged",
            "state": "waiting",
            "pr_url": self.PR,
        }

    def test_guidance_sends_merge_checks_to_when(self):
        assert "after merge/deploy: when=" in INSTRUCTIONS
        assert "add_todo(when=" in todos.D_ADD and "approve=" in todos.D_ADD
        assert '"needs_you" only for what a person must do themselves' in todos.D_ADD


class TestList:
    def _seeded(self, me="w1"):
        box, api, ctx = _box(me=me)
        _seed(
            api,
            {"text": "mine open", "session": "w1", "kind": "manual_test"},
            {"text": "mine done", "session": "w1", "done": True},
            {"text": "child's", "session": "w1a", "priority": "high"},
            {"text": "loose"},
            {
                "text": "long",
                "session": "w1",
                "details": "d" * 1000,
                "due": "2026-12-01",
            },
        )
        return box, api, ctx

    def test_mine_by_default_inside_a_session(self):
        box, _, ctx = self._seeded()
        out = box.list_todos({}, ctx)
        assert out["mine"] is True
        assert [r["text"] for r in out["todos"]] == ["mine open", "long"]
        first = out["todos"][0]
        assert first == {
            "id": "s0",
            "text": "mine open",
            "done": False,
            "kind": "manual_test",
            "priority": "normal",
            "session": "w1",
        }
        assert out["counts"]["open"] == 4

    def test_all_and_done(self):
        box, _, ctx = self._seeded()
        out = box.list_todos({"mine": False, "include_done": True}, ctx)
        assert [r["text"] for r in out["todos"]] == [
            "mine open",
            "mine done",
            "child's",
            "loose",
            "long",
        ]
        assert out["todos"][2]["priority"] == "high"
        assert "session" not in out["todos"][3]

    def test_external_client_sees_everyone(self):
        box, _, ctx = self._seeded(me=None)
        out = box.list_todos({}, ctx)
        assert out["mine"] is False
        assert len(out["todos"]) == 4
        noted = box.list_todos({"mine": True}, ctx)
        assert noted["mine"] is False and "note" in noted

    def test_details_preview_and_full_item(self):
        box, _, ctx = self._seeded()
        long = box.list_todos({}, ctx)["todos"][1]
        assert long["has_more_details"] is True
        assert len(long["details"]) <= todos.DETAILS_PREVIEW + 1
        assert long["due"] == "2026-12-01"
        full = box.list_todos({"id": "s4"}, ctx)["todo"]
        assert full["details"] == "d" * 1000 and full["has_more_details"] is False
        with pytest.raises(ToolError, match="no to-do"):
            box.list_todos({"id": "nope"}, ctx)

    def test_limit(self):
        box, _, ctx = self._seeded()
        out = box.list_todos({"mine": False, "limit": 2}, ctx)
        assert len(out["todos"]) == 2 and out["more"] == 2

    def test_readonly_scope_reads(self):
        box, api, ctx = _box(scope="readonly")
        _seed(api, {"text": "x", "session": "w1"})
        assert box.list_todos({}, ctx)["todos"][0]["text"] == "x"

    def test_api_error_is_a_tool_error(self):
        box, api, ctx = _box()
        api.errors[("GET", "/api/todo")] = client.ApiError(500, "boom")
        with pytest.raises(ToolError, match="reading the To-do list failed: boom"):
            box.list_todos({}, ctx)


# --------------------------------------------------------------------------- #
# update_todo
# --------------------------------------------------------------------------- #
class TestUpdate:
    def _seeded(self, me="w1", scope=None):
        box, api, ctx = _box(me=me, scope=scope)
        _seed(
            api,
            {"text": "mine", "session": "w1"},
            {"text": "child's", "session": "w1a"},
            {"text": "loose"},
            {"text": "parent's", "session": "orch"},
            {"text": "stranger's", "session": "other"},
        )
        return box, api, ctx

    def test_own_child_and_loose_items(self):
        box, api, ctx = self._seeded()
        for tid in ("s0", "s1", "s2"):
            out = box.update_todo({"id": tid, "done": True}, ctx)
            assert out["todo"]["done"] is True
        patches = [(p, b) for (m, p, b) in api.calls if m == "PATCH"]
        assert patches[0] == ("/api/todo/items/s0", {"done": True})

    def test_others_are_refused(self):
        box, api, ctx = self._seeded()
        for tid in ("s3", "s4"):
            with pytest.raises(ToolError, match="belongs to session"):
                box.update_todo({"id": tid, "done": True}, ctx)
        assert not [c for c in api.calls if c[0] == "PATCH"]

    def test_the_person_asked_changes_any(self):
        box, api, ctx = self._seeded()
        out = box.update_todo({"id": "s4", "done": True, "person_asked": True}, ctx)
        assert out["todo"]["done"] is True
        assert ("PATCH", "/api/todo/items/s4", {"done": True}) in api.calls

    def test_due_link_and_remove(self):
        box, api, ctx = self._seeded()
        out = box.update_todo(
            {"id": "s0", "due": "2026-12-01T09:30", "link": "https://x.test/a"}, ctx
        )
        assert out["todo"]["due"] == "2026-12-01T09:30"
        assert api.todos[0]["link"] == "https://x.test/a"
        with pytest.raises(ToolError, match="due must be"):
            box.update_todo({"id": "s0", "due": "tomorrow"}, ctx)
        with pytest.raises(ToolError, match="belongs to session"):
            box.update_todo({"id": "s4", "remove": True}, ctx)
        assert box.update_todo({"id": "s0", "remove": True}, ctx)["removed"] == "s0"
        assert [t["id"] for t in api.todos][0] == "s1"

    def test_scope_all_changes_any(self):
        box, api, ctx = self._seeded(scope="all")
        out = box.update_todo(
            {"id": "s4", "text": "  re  worded ", "priority": "high"}, ctx
        )
        assert out["todo"]["text"] == "re worded"
        assert out["todo"]["priority"] == "high"

    def test_answer_goes_with_the_amend_in_one_patch(self):
        box, api, ctx = self._seeded()
        out = box.update_todo(
            {
                "id": "s0",
                "answer": "Use the admin account from 1Password.",
                "details": "Log in as admin@staging",
            },
            ctx,
        )
        assert out["answered"] is True
        assert (
            "PATCH",
            "/api/todo/items/s0",
            {
                "details": "Log in as admin@staging",
                "answer": "Use the admin account from 1Password.",
                "from": "w1",
            },
        ) in api.calls
        assert api.todos[0]["thread"][-1]["from"] == "w1"
        assert "question" not in out["todo"]

    def test_answer_alone_is_a_change_and_follows_the_owner_rule(self):
        box, api, ctx = self._seeded(scope="readonly")
        assert box.update_todo({"id": "s0", "answer": "Yes."}, ctx)["answered"]
        with pytest.raises(ToolError, match="belongs to session"):
            box.update_todo({"id": "s4", "answer": "Yes."}, ctx)
        with pytest.raises(ToolError, match="don't go together"):
            box.update_todo({"id": "s0", "answer": "x", "remove": True}, ctx)
        with pytest.raises(ToolError, match="limit is"):
            box.update_todo({"id": "s0", "answer": "x" * 4001}, ctx)

    def test_the_description_says_how_to_answer(self):
        assert "answer=" in todos.D_UPDATE
        assert "never answer only in your terminal" in todos.D_UPDATE

    def test_list_shows_the_waiting_question_and_the_full_thread(self):
        box, api, ctx = self._seeded()
        api.todos[0]["thread"] = [
            {"role": "you", "text": "Which account?", "at": 1.0},
        ]
        rows = box.list_todos({}, ctx)["todos"]
        assert rows[0]["question"] == "Which account?"
        full = box.list_todos({"id": "s0"}, ctx)["todo"]
        assert full["thread"] == [{"role": "you", "text": "Which account?", "at": 1.0}]
        api.todos[0]["thread"].append({"role": "agent", "text": "admin", "at": 2.0})
        assert "question" not in box.list_todos({}, ctx)["todos"][0]

    def test_readonly_may_check_off_its_own(self):
        box, api, ctx = self._seeded(scope="readonly")
        assert box.update_todo({"id": "s0", "done": True}, ctx)["todo"]["done"]
        with pytest.raises(ToolError):
            box.update_todo({"id": "s4", "done": True}, ctx)

    def test_external_client(self):
        box, api, ctx = self._seeded(me=None)
        assert box.update_todo({"id": "s2", "done": True}, ctx)["todo"]["done"]
        with pytest.raises(ToolError, match="a session you spawned"):
            box.update_todo({"id": "s0", "done": True}, ctx)
        box.policy.spawned_by_me.add("w1")
        box.update_todo({"id": "s1", "done": True}, ctx)  # w1's descendant

    def test_priority_normal_clears(self):
        box, api, ctx = self._seeded()
        api.todos[0]["priority"] = "high"
        out = box.update_todo({"id": "s0", "priority": "normal"}, ctx)
        assert out["todo"]["priority"] == "normal"
        assert "priority" not in api.todos[0]

    def test_bad_input(self):
        box, api, ctx = self._seeded()
        with pytest.raises(ToolError, match="nothing to change"):
            box.update_todo({"id": "s0"}, ctx)
        with pytest.raises(ToolError, match="no to-do"):
            box.update_todo({"id": "zz", "done": True}, ctx)
        with pytest.raises(ToolError):
            box.update_todo({"id": "s0", "priority": "urgent"}, ctx)

    def test_api_error_is_a_tool_error(self):
        box, api, ctx = self._seeded()
        api.errors[("PATCH", "/api/todo/items/s0")] = client.ApiError(
            400, "priority must be high or low"
        )
        with pytest.raises(ToolError, match=r"update_todo\(s0\) failed: priority"):
            box.update_todo({"id": "s0", "priority": "high"}, ctx)


# --------------------------------------------------------------------------- #
# Agent checks ("Have an agent check"): the checking session reports
# --------------------------------------------------------------------------- #
class TestAgentCheck:
    def _seeded(self):
        box, api, ctx = _box(me="w1")
        _seed(
            api,
            {
                "text": "Check the deploy is green",
                "session": "other",
                "check": {"session": "w1", "state": "working", "at": 1.0},
            },
            {"text": "stranger's", "session": "other"},
        )
        return box, api, ctx

    def test_the_checking_session_may_report_on_another_sessions_todo(self):
        box, api, ctx = self._seeded()
        out = box.update_todo(
            {"id": "s0", "answer": "CI is green: run 812 passed.", "done": True}, ctx
        )
        assert out["answered"] is True
        assert (
            "PATCH",
            "/api/todo/items/s0",
            {"done": True, "answer": "CI is green: run 812 passed.", "from": "w1"},
        ) in api.calls
        with pytest.raises(ToolError, match="belongs to session"):
            box.update_todo({"id": "s1", "answer": "x"}, ctx)

    def test_list_shows_who_checks_it(self):
        box, api, ctx = self._seeded()
        rows = box.list_todos({"mine": False}, ctx)["todos"]
        assert rows[0]["check"] == {"session": "w1", "state": "working"}
        assert "check" not in rows[1]

    def test_the_description_says_how_to_report_a_check(self):
        assert "Agent check of to-do" in todos.D_UPDATE
        assert "done=true only when you verified" in todos.D_UPDATE
