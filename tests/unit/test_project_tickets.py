"""Projects from a ticket or an epic (w200, ``core.project_tickets``): the
ticket count in the row, a ticket's session joining its project, the menu's
Add a ticket, and the synced field. Every ticket, epic and session is
invented."""

from __future__ import annotations

import asyncio
import time

import pytest

from backend.web.core import project_rows as R
from backend.web.core import project_tickets as T
from backend.web.core import projects as P

NOW = 1_800_000_000.0


def fact(title, **kw):
    base = {
        "lineage_id": "l-" + title,
        "title": title,
        "working": False,
        "card": None,
        "merged_at": 0.0,
        "deployed_at": 0.0,
        "unshipped": False,
        "pr": None,
        "check": None,
        "live": None,
        "branch": "",
    }
    base.update(kw)
    return base


def the_row(facts, tickets, cards=()):
    return R.row(
        "p-0000000001",
        "Billing",
        facts,
        list(cards),
        [],
        NOW - 60,
        NOW,
        kept=True,
        tickets=tickets,
    )


# --------------------------------------------------------------------------- #
# The row counts tickets
# --------------------------------------------------------------------------- #
def test_the_status_sentence_counts_tickets():
    r = the_row(
        [fact("a", working=True), fact("b", merged_at=NOW - 99, unshipped=False)],
        {"done": 3, "of": 7},
    )
    assert r["status"] == "1 working · 3 of 7 tickets done"
    assert r["tickets"] == {"done": 3, "of": 7}
    merged = next(s for s in r["steps"] if s["key"] == "merged")
    assert merged["note"] == "3 of 7 tickets"
    # One session at work keeps the count (it is not the "nothing yet" clause).
    one = the_row([fact("a", working=True)], {"done": 0, "of": 2})
    assert one["status"] == "Working · 0 of 2 tickets done"


def test_every_ticket_done_is_done():
    r = the_row([fact("a")], {"done": 4, "of": 4})
    assert r["status"].startswith("Done: all 4 tickets done")
    assert r["group"] == "done"
    assert next(s for s in r["steps"] if s["key"] == "merged")["state"] == "done"
    single = the_row([], {"done": 1, "of": 1})
    assert single["status"].startswith("Done: its ticket is done")
    # Something still waiting on you is not done, whatever the tickets say.
    card = {
        "id": "c1",
        "hash": "#needs-you/a",
        "kind": "ask",
        "text": "?",
        "since": NOW - 5,
    }
    waits = the_row([fact("a", card=card)], {"done": 4, "of": 4}, [card])
    assert waits["group"] == "you" and not waits["status"].startswith("Done")


def test_what_is_left_names_the_tickets():
    g = R.progress([fact("a")], NOW, {"done": 1, "of": 4})
    assert "Finish its tickets: 3 left" in R.left(g, [])
    g = R.progress([fact("a")], NOW, {"done": 3, "of": 4})
    assert "Finish its last ticket" in R.left(g, [])
    # No tickets: the row is as before.
    assert R.progress([fact("a")], NOW)["tickets"] is None
    assert "tickets" not in the_row([fact("a", working=True)], None)["status"]


def test_a_slug_is_a_whole_token_of_the_branch():
    assert T.in_branch("sc-12", "feature/sc-12/fix-footer")
    assert not T.in_branch("sc-12", "feature/sc-123/fix-footer")
    assert T.in_branch("ENG-42", "eng-42-csv")
    assert not T.in_branch("", "feature/x")
    assert T.norm(
        {"bad slug!": {"name": "x"}, "sc-1": {"name": "Go", "url": "javascript:x"}}
    ) == {"sc-1": {"name": "Go", "url": "", "source": "", "id": "", "done": False}}


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def row(lid, title, **kw):
    base = {
        "title": title,
        "lineage_id": lid,
        "parent": "",
        "branch": "",
        "repo": "acme-app",
        "activity": "idle",
        "created_at": time.time() - 100,
        "task": "",
    }
    base.update(kw)
    return base


@pytest.fixture
def rows(monkeypatch):
    box: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    return box


def test_a_project_from_a_ticket_takes_that_tickets_session(rows):
    pid = T.from_ticket(
        "shortcut",
        "5",
        slug="sc-5",
        name="Export invoices as CSV",
        url="https://app.example.test/story/5",
    )
    # Asked again: the same project, never a second one.
    assert (
        T.from_ticket("shortcut", "5", slug="sc-5", name="Export invoices as CSV")
        == pid
    )
    p = P.projects()[pid]
    assert p["name"] == "Export invoices as CSV"
    assert p["links"]["tickets"] == ["sc-5"]
    assert p["tickets"]["sc-5"]["url"] == "https://app.example.test/story/5"
    # A session started from the ticket works on feature/sc-5/…: it joins.
    rows += [
        row("l1", "sc-5", branch="feature/sc-5/export-csv", activity="working"),
        row("l2", "other", branch="feature/sc-55/x"),
    ]
    r = next(x for x in P.board_list()["projects"] if x["id"] == pid)
    assert r["sessions"] == 1
    assert r["status"] == "Working · 0 of 1 tickets done"
    page = P.project_view(pid)
    assert page["tied_to"]["tickets"] == [
        {
            "id": "sc-5",
            "name": "Export invoices as CSV",
            "url": "https://app.example.test/story/5",
            "done": False,
        }
    ]


def test_add_and_remove_a_ticket_from_the_menu(rows):
    pid = P.make(name="Billing", sessions=[])
    T.add(pid, {"id": "SC-9", "name": "Refund flow"})
    T.add(pid, {"id": "eng-3"})
    p = P.projects()[pid]
    assert sorted(p["tickets"]) == ["eng-3", "sc-9"]
    assert p["tickets"]["eng-3"]["name"] == "eng-3"
    assert {"sc-9", "eng-3"} <= set(p["links"]["tickets"])
    assert P.board_list()["projects"][0]["status"].endswith("0 of 2 tickets done")
    T.remove(pid, "SC-9")
    p = P.projects()[pid]
    assert list(p["tickets"]) == ["eng-3"] and "sc-9" not in p["links"]["tickets"]
    with pytest.raises(T.TicketError):
        T.add(pid, {"id": "   "})
    with pytest.raises(P.ProjectError):
        T.add("p-0000000bad", {"id": "sc-1"})


def test_tickets_sync_as_their_own_field_only_when_there_are_some(rows):
    plain = P.make(name="Plain", sessions=[])
    assert "%s~tickets" % plain not in P.sync_list()
    pid = T.from_ticket("linear", "ENG-7", name="Usage report")
    entries = P.sync_list()
    assert entries["%s~tickets" % pid]["eng-7"]["name"] == "Usage report"
    # Another computer's write lands as it would for any field.
    P.sync_write("%s~tickets" % plain, {"sc-1": {"name": "From the laptop"}})
    assert P.projects()[plain]["tickets"]["sc-1"]["name"] == "From the laptop"


class _Provider:
    def __init__(self, stories):
        self.stories = stories

    def make_slug(self, s):
        return "sc-%s" % s

    async def epic_detail(self, eid):
        return {"name": "Payments revamp", "stories": self.stories}


def test_an_epic_becomes_one_project_whose_tickets_are_its_stories(rows, monkeypatch):
    from backend.web.core import epic_start as E

    stories = [
        {
            "id": "11",
            "slug": "sc-11",
            "name": "Card form",
            "url": "https://app.example.test/story/11",
            "state_type": "done",
        },
        {
            "id": "12",
            "slug": "sc-12",
            "name": "Refunds",
            "url": "",
            "state_type": "started",
        },
        {
            "id": "13",
            "slug": "sc-13",
            "name": "Receipts",
            "url": "",
            "state_type": "unstarted",
        },
    ]
    monkeypatch.setattr(E, "_source", lambda s: (object(), _Provider(stories)))
    pid = asyncio.run(T.from_epic("shortcut", "7"))
    p = P.projects()[pid]
    assert p["name"] == "Payments revamp"
    assert sorted(p["tickets"]) == ["sc-11", "sc-12", "sc-13"]
    # The epic's lead session joins through its own branch.
    assert "sc-epic-7" in p["links"]["tickets"]
    rows += [
        row(
            "l1",
            "sc-epic-7",
            branch="feature/sc-epic-7/payments-revamp",
            activity="working",
        ),
        row("l2", "sc-12", branch="feature/sc-12/refunds"),
    ]
    r = next(x for x in P.board_list()["projects"] if x["id"] == pid)
    assert r["sessions"] == 2
    assert r["status"] == "1 working · 1 of 3 tickets done"
    # The epic's tickets list its open ones first.
    assert [t["id"] for t in P.project_view(pid)["tied_to"]["tickets"]] == [
        "sc-12",
        "sc-13",
        "sc-11",
    ]
    # An epic with nothing in it makes nothing.
    monkeypatch.setattr(E, "_source", lambda s: (object(), _Provider([])))
    with pytest.raises(T.TicketError):
        asyncio.run(T.from_epic("shortcut", "8"))
    monkeypatch.setattr(E, "_source", lambda s: (None, None))
    with pytest.raises(T.TicketError) as err:
        asyncio.run(T.from_epic("nowhere", "8"))
    assert err.value.status == 404


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
def test_the_routes_make_add_and_never_give_a_resume_command_over_the_link(
    rows, monkeypatch
):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import project_board

    app = FastAPI()
    app.include_router(project_board.router)
    c = TestClient(app)
    r = c.post(
        "/api/projects/from-ticket",
        json={"source": "github", "id": "42", "slug": "gh-42", "name": "Fix login"},
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert r.json()["tied_to"]["tickets"][0]["id"] == "gh-42"
    r = c.post("/api/project/%s/tickets" % pid, json={"add": "GH-43"})
    assert r.status_code == 200 and {
        t["id"] for t in r.json()["tied_to"]["tickets"]
    } == {"gh-42", "gh-43"}
    r = c.post("/api/project/%s/tickets" % pid, json={"add": "   "})
    assert r.status_code == 400
    # The resume command: this computer's browser only.
    seen = []
    monkeypatch.setattr(
        project_board, "_resume_into", lambda view: seen.append(view["id"])
    )
    monkeypatch.setattr(project_board._remote_origin, "link_of", lambda req: None)
    c.get("/api/project/%s" % pid)
    monkeypatch.setattr(
        project_board._remote_origin, "link_of", lambda req: {"device": "laptop"}
    )
    c.get("/api/project/%s" % pid)
    assert seen == [pid]


def test_go_to_it_carries_the_resume_command_of_its_session(rows, monkeypatch):
    from backend.web.core import engine as _engine
    from backend.web.routes import project_board

    class Inst:
        Program = "claude"
        lineage_id = "l1"

        def GetWorktreePath(self):
            return "/srv/work/acme-csv"

    class Eng:
        instances = {"csv": Inst()}

    monkeypatch.setattr(_engine, "get_engine", lambda: Eng())
    view = {"id": "p-0000000001", "go": {"lineage_id": "l1", "title": "csv"}}
    project_board._resume_into(view)
    assert view["go"]["resume"] == "cd /srv/work/acme-csv && claude --continue"
    gone = {"id": "p-0000000001", "go": {"lineage_id": "l9", "title": "gone"}}
    project_board._resume_into(gone)
    assert "resume" not in gone["go"]


def test_a_merged_session_does_not_reach_merged_while_tickets_are_open():
    """The sessions' merges said "merged" with 1 of 4 tickets done: with
    tickets, the merged step is every ticket done."""
    r = the_row(
        [fact("a", merged_at=NOW - 50, deployed_at=NOW - 40, live=True)],
        {"done": 1, "of": 4},
    )
    states = {s["key"]: s["state"] for s in r["steps"]}
    assert states["merged"] == "now" and states["shipped"] == "todo"
