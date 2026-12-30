"""Projects: people (from a ticket, a prompt or typed) and Tell: what
changed since a person was told, a draft to copy, told with Undo
(design §4; ``core.projects`` through ``routes/project_board.py``). All
names and data invented."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import projects as P
from backend.web.core import projects_words as W
from tests.unit.test_projects_store import row

AGENT = {"X-MindFlock-Agent": "session"}


@pytest.fixture
def c(monkeypatch):
    box: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    client = TestClient(server.app)
    client.rows = box
    return client


def _sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s])


# --------------------------------------------------------------------------- #
# People from words
# --------------------------------------------------------------------------- #
def test_people_come_only_from_plain_forms():
    assert W.people_from("Fix the CSV export. Tell Sam when it ships.") == [
        {"name": "Sam"}
    ]
    assert W.people_from("Requested by Priya Nair (support): add PDF export") == [
        {"name": "Priya Nair", "role": "support"}
    ]
    assert W.people_from("Add retries because Omar asked for them") == [
        {"name": "Omar"}
    ]
    # a weekday, a verb or a team is not a person; nor is a sentence's start
    assert W.people_from("Ship it by Friday. Update Support docs.") == []
    assert W.people_from("Fix the login redirect on mobile") == []


def test_a_project_made_from_a_prompt_keeps_who_waits(c):
    c.rows += [row("l1", "alpha", task="Add PDF export. Tell Sam when it is live.")]
    pid = P.make(sessions=["l1"])
    page = c.get("/api/project/%s" % pid).json()
    assert [(x["name"], x["from"], x["told_at"]) for x in page["people"]] == [
        ("Sam", "prompt", None)
    ]


def test_a_started_session_brings_its_tickets_people(c):
    c.rows += [row("l1", "alpha", task="Invoice export to CSV")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    c.rows += [row("l2", "beta")]
    joined = P.on_session_created(
        "l2",
        prompt="Invoice export: requested by Lena (finance)",
        project=pid,
        ticket=True,
    )
    assert joined == pid
    people = P.projects()[pid]["people"]
    assert [(x["name"], x["from"], x.get("role")) for x in people] == [
        ("Lena", "ticket", "finance")
    ]


# --------------------------------------------------------------------------- #
# Tell and told
# --------------------------------------------------------------------------- #
def _project_with_sam(c, merged=True):
    c.rows += [row("l1", "alpha", pr_merged=merged)]
    pid = P.make(name="Invoice export", sessions=["l1"])
    P.edit_statements(
        pid,
        {"edit": [{"text": "Invoices download as CSV", "proof_kinds": ["merged"]}]},
        person=True,
    )
    P.set_people(pid, [{"name": "Sam", "role": "support"}])
    return pid


def test_tell_lists_what_became_true_with_proof_and_a_short_draft(c):
    pid = _project_with_sam(c)
    body = c.get("/api/project/%s/tell" % pid, params={"person": "Sam"}).json()
    assert body["person"] == "Sam" and body["told_at"] is None
    [item] = [i for i in body["items"] if i.get("statement")]
    assert item["text"] == "Invoices download as CSV"
    assert item["new"] is True and item["on"] is True
    assert item["proof"]["kind"] == "merged"
    draft = body["draft"]
    assert draft.startswith("Hi Sam, a quick update on Invoice export.")
    assert "Invoices download as CSV" in draft
    assert 2 <= _sentences(draft) <= 4


def test_told_then_nothing_new_then_undo_puts_it_back(c):
    pid = _project_with_sam(c)
    # MindFlock sees the merge (its time is when it was first seen) before
    # Sam is told
    c.get("/api/project/%s" % pid)
    r = c.post("/api/project/%s/told" % pid, json={"person": "Sam"}).json()
    assert r["told_at"] and r["undo"]["person"] == "Sam"
    assert r["undo"]["told_at"] is None
    body = c.get("/api/project/%s/tell" % pid, params={"person": "Sam"}).json()
    assert body["told_at"] == r["told_at"]
    assert all(i["new"] is False for i in body["items"])
    assert "Nothing new is finished since my last update." in body["draft"]
    assert 2 <= _sentences(body["draft"]) <= 4
    back = c.post(
        "/api/project/%s/told" % pid, json={"person": "Sam", "undo": r["undo"]}
    ).json()
    assert back == {"told_at": None, "undo": None}
    page = c.get("/api/project/%s" % pid).json()
    assert page["people"][0]["told_at"] is None


def test_an_undo_after_another_told_changes_nothing(c):
    pid = _project_with_sam(c)
    first = c.post("/api/project/%s/told" % pid, json={"person": "Sam"}).json()
    second = c.post("/api/project/%s/told" % pid, json={"person": "Sam"}).json()
    r = c.post(
        "/api/project/%s/told" % pid, json={"person": "Sam", "undo": first["undo"]}
    )
    assert r.status_code == 409 and r.json()["code"] == "moved_on"
    assert P.projects()[pid]["people"][0]["told_at"] == second["told_at"]


def test_tell_is_a_persons_and_names_someone_on_the_project(c):
    pid = _project_with_sam(c)
    r = c.get("/api/project/%s/tell" % pid, params={"person": "Nobody"})
    assert r.status_code == 404 and r.json()["code"] == "no_person"
    r = c.get("/api/project/%s/tell" % pid, params={"person": "Sam"}, headers=AGENT)
    assert r.status_code == 403
    r = c.post("/api/project/%s/told" % pid, json={"person": "Sam"}, headers=AGENT)
    assert r.status_code == 403


def test_the_drafts_stay_between_two_and_four_sentences():
    for args in [
        ("Sam", "Billing", [], [], (0, 3, True), "", False),
        (
            "Sam",
            "Billing",
            ["A", "B", "C", "D"],
            ["it waits on one decision from me"],
            (2, 3, False),
            "C",
            True,
        ),
        ("Sam", "Billing", ["A"], [], (3, 3, False), "", True),
        (
            "Sam Lee",
            "Billing",
            [],
            ["it is stuck right now"],
            (1, 3, False),
            "B",
            True,
        ),
    ]:
        text = W.tell_draft(*args)
        assert 2 <= _sentences(text) <= 4, text
        assert text.startswith("Hi Sam, ")
        assert "Your move" not in text and "In the way: In the way" not in text
    # what is in the way, said to the person who waits
    assert W.told_way({"word": "you"}) == "it waits on one decision from me"
    assert W.told_way({"word": "other", "whose_move": {"who": "Omar"}}) == (
        "it waits on Omar"
    )


# --------------------------------------------------------------------------- #
# Age words, from the server's clock
# --------------------------------------------------------------------------- #
def test_rows_and_the_page_carry_their_age_words(c):
    pid = _project_with_sam(c)
    listed = c.get("/api/projects").json()["projects"][0]
    assert listed["touched_words"] in ("just now",) or listed["touched_words"].endswith(
        " ago"
    )
    page = c.get("/api/project/%s" % pid).json()
    assert page["lede"]["foot"].startswith("Written from ")
    assert "touched_words" in page
    assert W.age_words(1000.0, 1000.0 + 7300) == "2 h ago"
    assert W.age_words(1000.0, 1000.0 + 3 * 86400 + 5) == "3 d ago"
    assert W.lede_foot(11, 1e9, 7300, []).endswith(" · nothing older than 2 h")
    assert W.lede_foot(
        1,
        1e9,
        0,
        [{"quiet": True, "heard_at": 1e9 - 3 * 3600, "device_label": "studio-mini"}],
    ).endswith("· as of 3 h ago (studio-mini is off)")
