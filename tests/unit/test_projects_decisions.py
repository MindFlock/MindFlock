"""Projects: decisions kept with the project (design §5) and what came
after an answer (``after`` on Your answers). ``core.needs_you`` writes the
answer down, ``core.projects`` keeps it with its project. All names and
data invented."""

from __future__ import annotations

import time

import pytest

from backend.web.core import needs_you as NY
from backend.web.core import projects as P
from tests.unit.test_projects_store import row


@pytest.fixture
def rows(monkeypatch, tmp_path):
    box: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    monkeypatch.setattr(NY, "_ANSWERS", [])
    monkeypatch.setattr(NY, "_LOADED", [None])
    return box


def _card(title, lid, *, kind="question", project=None, **kw):
    c = {
        "id": "%s-1" % kind,
        "kind": kind,
        "session": {"title": title, "lineage_id": lid},
        "subject": title,
        "headline": "Keep the old export button?",
        "yes": {"label": "Keep it", "op": "yes", "effect": ""},
        "no": {"label": "Remove it…", "op": "no", "effect": ""},
    }
    if project:
        c["project"] = project
    c.update(kw)
    return c


def _with_project(rows):
    rows += [row("l1", "alpha")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    P.edit_statements(
        pid,
        {"edit": [{"text": "Invoices download as CSV", "proof_kinds": ["merged"]}]},
        person=True,
    )
    return pid


def test_an_answer_about_a_project_is_kept_with_it(rows):
    pid = _with_project(rows)
    entry = NY.record_card(_card("alpha", "l1"), "no", note="Nobody uses it")
    assert (
        entry["project"]["id"] == pid and entry["project"]["name"] == "Invoice export"
    )
    [d] = P.decisions_of(pid)
    assert d["said"] == "Remove it…" and d["why"] == "Nobody uses it"
    assert d["others"] == ["Keep it"] and d["by"] == "you"
    assert d["asked"] == "Keep the old export button?"
    assert d["statement"] == P.projects()[pid]["finish"]["statements"][0]["id"]
    assert d["at_words"].startswith("today ")
    # on the page too, newest first
    assert [x["id"] for x in P.project_view(pid)["decisions"]] == [d["id"]]


def test_a_permission_for_one_command_is_left_out(rows):
    pid = _with_project(rows)
    NY.record_card(
        _card(
            "alpha",
            "l1",
            kind="permission",
            yes={"label": "Allow", "op": "yes"},
            no={"label": "Don't allow…", "op": "no"},
        ),
        "yes",
    )
    assert P.decisions_of(pid) == []
    NY.record(said="Allow always", kind="permission", session="alpha")
    assert [d["said"] for d in P.decisions_of(pid)] == ["Allow always"]


def test_kept_past_your_answers_30_days_and_synced_one_entry_each(rows):
    pid = _with_project(rows)
    old = time.time() - 40 * 86400
    NY.record(said="Keep it", kind="question", session="alpha", now=old)
    NY.record(said="Ship it", kind="review", session="alpha")
    # Your answers drops what is past 30 days; the project keeps it
    assert [a["said"] for a in NY.answers()] == ["Ship it"]
    assert [d["said"] for d in P.decisions_of(pid)] == ["Ship it", "Keep it"]
    entries = {k: v for k, v in P.sync_list().items() if "~d~" in k}
    assert len(entries) == 2
    # another computer's copy arrives entry by entry
    P._reset_for_tests()
    key, value = next(iter(entries.items()))
    P.sync_delete(key)
    assert len(P.decisions_of(pid)) == 1
    P.sync_write(key, value)
    assert len(P.decisions_of(pid)) == 2


def test_a_taken_back_answer_leaves_the_project(rows):
    pid = _with_project(rows)
    NY.record_card(_card("alpha", "l1"), "yes")
    assert len(P.decisions_of(pid)) == 1
    assert NY.mark_undone("question-1")
    assert P.decisions_of(pid) == []


def test_without_projects_nothing_is_kept_and_nothing_is_read(rows, monkeypatch):
    called = []
    monkeypatch.setattr(P, "_line_index", lambda: called.append(1) or {})
    entry = NY.record_card(_card("alpha", "l1"), "yes")
    assert "project" not in entry and called == []


def test_after_comes_from_the_projects_own_facts_never_guessed(rows):
    pid = _with_project(rows)
    NY.record_card(_card("alpha", "l1"), "yes")
    [a] = NY.answers()
    assert a["project"]["id"] == pid
    assert a["after"] == [{"text": "Merged", "state": "next"}]
    # merged: the fact says so, with its time
    rows[0]["pr_merged"] = True
    P._bump()
    [a] = NY.answers()
    assert a["after"][0]["text"] == "Merged" and a["after"][0]["state"] == "done"
    assert a["after"][0]["at"] > 0
    # a session no project holds and no route flies: no after at all
    NY.record(said="Keep it", kind="question", session="nowhere")
    assert "after" not in NY.answers()[0]


def test_after_comes_from_the_route_when_one_flies(rows, monkeypatch):
    from backend.web.core import flights as FL

    now = time.time()
    flight = {
        "started": now - 60,
        "steps": [
            {"id": "a", "title": "Its tests"},
            {"id": "b", "title": "Open the PR"},
            {"id": "c", "title": "Merge"},
        ],
        "step_states": {
            "a": {"state": "done", "since": now + 1},
            "b": {"state": "running", "since": now + 2},
            "c": {"state": "pending", "since": 0},
        },
    }
    monkeypatch.setattr(FL, "for_session", lambda t, unfinished_only=True: flight)
    NY.record(said="Looks good", kind="review", session="beta", now=now)
    assert NY.answers()[0]["after"] == [
        {"text": "Its tests", "state": "done", "at": now + 1},
        {"text": "Open the PR", "state": "now"},
        {"text": "Merge", "state": "next"},
    ]
