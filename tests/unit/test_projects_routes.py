"""Projects: the routes, who may call them, the live frame, and how much
they cost (``routes/project_board.py`` over ``core.projects``). All data
invented."""

from __future__ import annotations

import statistics
import time

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import events
from backend.web.core import projects as P
from tests.unit.test_projects_store import row

AGENT = {"X-MindFlock-Agent": "session"}


@pytest.fixture
def c(monkeypatch):
    box: list = []
    cards: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: list(cards))
    monkeypatch.setattr(P, "_work_items", lambda: {})
    client = TestClient(server.app)
    client.rows, client.cards = box, cards
    return client


def _make(c, **body):
    r = c.post("/api/projects/make", json=body)
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# Shapes
# --------------------------------------------------------------------------- #
def test_with_nothing_the_list_is_empty(c):
    r = c.get("/api/projects")
    assert r.status_code == 200
    body = r.json()
    assert body["projects"] == [] and body["offers"] == []  # never offered
    # w200: counted by what the list is grouped by
    assert body["summary"] == {"you": 0, "working": 0, "idle": 0, "done": 0}
    assert body["needs_you"] == 0 and body["done_earlier"] == 0
    # "Waiting on <name>" has no fact to come from yet: no count to promise
    assert body["knows"] == {"waiting_on_people": False}


def test_make_answers_201_with_the_whole_page(c):
    c.rows += [row("l1", "csv-worker", activity="working")]
    p = _make(
        c,
        name="Invoice export",
        sessions=["l1"],
        from_prompt="Fix the invoice CSV export",
    )
    assert p["id"].startswith("p-") and p["name"] == "Invoice export"
    assert p["state"]["word"] == "track" and p["state"]["label"] == "On track"
    assert p["count"] == {"true": 0, "of": 1, "proposed": True}
    assert p["finish_line"]["agreed"] is False
    assert p["statements"][0]["proof_kinds"] == ["merged"]
    assert p["statements"][0]["missing"] == ["merged"]
    assert len(p["lede"]["sentences"]) == 3 and p["lede"]["by"] == "template"
    assert all("since you told" not in s["text"] for s in p["lede"]["sentences"])
    assert p["now"]["sessions"] == ["l1"]
    assert p["decisions"] == []
    assert p["work"][0]["joined"] == "certain"
    assert "Nobody named as waiting for it" in p["unknown"]
    listed = c.get("/api/projects").json()["projects"]
    assert [x["id"] for x in listed] == [p["id"]]
    assert listed[0]["statements_dots"] == ["open"]


def test_an_unknown_or_deleted_project_is_404(c):
    assert c.get("/api/project/p-0000000000").json()["code"] == "no_project"
    p = _make(c, name="Soon gone", sessions=[])
    r = c.post("/api/project/%s/delete" % p["id"], json={})
    assert r.status_code == 200 and r.json()["projects"] == []
    r = c.get("/api/project/%s" % p["id"])
    assert r.status_code == 404 and r.json() == {
        "error": "No such project.",
        "code": "no_project",
    }


def test_statements_agree_and_the_no_proof_kind_refusal(c):
    p = _make(c, name="Invoice export", sessions=[])
    r = c.post(
        "/api/project/%s/statements" % p["id"],
        json={"edit": [{"text": "Works well", "proof_kinds": []}]},
    )
    assert r.status_code == 400 and r.json()["code"] == "no_proof_kind"
    r = c.post(
        "/api/project/%s/statements" % p["id"],
        json={
            "edit": [
                {"text": "One CSV a month", "proof_kinds": ["merged", "checked_live"]}
            ]
        },
    )
    assert r.status_code == 200
    r = c.post("/api/project/%s/statements" % p["id"], json={"agree": True})
    body = r.json()
    assert body["finish_line"]["agreed"] is True and body["count"]["proposed"] is False


def test_move_rename_people(c):
    c.rows += [row("l1", "a"), row("l2", "b")]
    a = _make(c, name="A", sessions=["l1", "l2"])
    b = _make(c, name="B", sessions=[])
    r = c.post(
        "/api/project/%s/move" % a["id"], json={"lineage_id": "l2", "to": b["id"]}
    )
    assert [w["lineage_id"] for w in r.json()["work"]] == ["l1"]
    assert [
        w["lineage_id"] for w in c.get("/api/project/%s" % b["id"]).json()["work"]
    ] == ["l2"]
    r = c.post("/api/project/%s/rename" % a["id"], json={"name": "Invoice export"})
    assert r.json()["name"] == "Invoice export"
    r = c.post(
        "/api/project/%s/people" % a["id"],
        json={"set": [{"name": "Sam", "role": "finance"}]},
    )
    assert r.json()["people"] == [
        {
            "name": "Sam",
            "from": "you",
            "role": "finance",
            "cares": [],
            "told_at": None,
            "told_words": "",
        }
    ]


def test_the_line_for_cards_and_rows(c):
    c.rows += [row("l1", "csv-worker"), row("l2", "other")]
    p = _make(
        c,
        name="Invoice export",
        sessions=["l1"],
        from_prompt="Fix the invoice CSV export",
    )
    c.post("/api/project/%s/people" % p["id"], json={"set": [{"name": "Sam"}]})
    r = c.get("/api/projects/line?for=l1,l2")
    lines = r.json()["lines"]
    assert lines["l2"] is None
    assert lines["l1"]["name"] == "Invoice export"
    assert lines["l1"]["statement"]["n"] == 1 and lines["l1"]["statement"]["of"] == 1
    assert (
        lines["l1"]["behind"] == "The last thing before it is done. Sam waits for it."
    )
    assert lines["l1"]["proposed"] is True
    card = {"id": "c1", "session": {"title": "csv-worker"}}
    assert P.project_line_for(card)["id"] == p["id"]


def test_a_card_makes_it_waiting_on_you(c):
    c.rows += [row("l1", "csv-worker")]
    p = _make(c, name="Invoice export", sessions=["l1"])
    c.cards.append(
        {
            "id": "c1",
            "kind": "choice",
            "since": time.time() - 7200,
            "headline": "A4 or US Letter?",
            "session": {"title": "csv-worker"},
        }
    )
    P._bump()
    v = c.get("/api/project/%s" % p["id"]).json()
    assert v["state"]["word"] == "you" and v["state"]["label"] == "Waiting on you · 2 h"
    assert v["in_the_way"]["card"] == {
        "id": "c1",
        "hash": "#needs-you/csv-worker",
        "if_no_answer": "it waits",
    }


# --------------------------------------------------------------------------- #
# Who may call
# --------------------------------------------------------------------------- #
def test_a_guest_link_is_refused_everywhere(c, monkeypatch):
    from backend.web.core import guests

    p = _make(c, name="A", sessions=[])
    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"label": "Pat"})
    for method, path in (
        ("get", "/api/projects"),
        ("get", "/api/project/%s" % p["id"]),
        ("get", "/api/projects/line?for=l1"),
        ("post", "/api/projects/make"),
        ("post", "/api/project/%s/statements" % p["id"]),
        ("post", "/api/project/%s/delete" % p["id"]),
    ):
        r = getattr(c, method)(path, **({"json": {}} if method == "post" else {}))
        assert r.status_code == 403 and r.json()["code"] == "guest", path


def test_an_answer_only_phone_reads_but_never_posts(c, monkeypatch):
    from backend.web.core import phone_gate

    p = _make(c, name="A", sessions=[])
    monkeypatch.setattr(phone_gate, "is_answer_only", lambda scope: True)
    assert c.get("/api/projects").status_code == 200
    assert c.get("/api/project/%s" % p["id"]).status_code == 200
    for path in (
        "/api/projects/make",
        "/api/projects/not-one",
        "/api/project/%s/move" % p["id"],
        "/api/project/%s/statements" % p["id"],
        "/api/project/%s/rename" % p["id"],
        "/api/project/%s/people" % p["id"],
        "/api/project/%s/delete" % p["id"],
    ):
        r = c.post(path, json={})
        assert r.status_code == 403 and r.json()["code"] == "answer_only", path


def test_an_agent_reads_and_proposes_only_for_its_own_project(c):
    c.rows += [row("l1", "csv-worker"), row("l9", "elsewhere")]
    p = _make(c, name="Invoice export", sessions=["l1"])
    assert c.get("/api/project/%s" % p["id"], headers=AGENT).status_code == 200
    edit = {"edit": [{"text": "One CSV a month", "proof_kinds": ["merged"]}]}
    r = c.post(
        "/api/project/%s/statements" % p["id"],
        json=dict(edit, session="csv-worker"),
        headers=AGENT,
    )
    assert (
        r.status_code == 200 and r.json()["statements"][-1]["text"] == "One CSV a month"
    )
    r = c.post(
        "/api/project/%s/statements" % p["id"],
        json=dict(edit, session="elsewhere"),
        headers=AGENT,
    )
    assert r.status_code == 403 and r.json()["code"] == "person_only"
    r = c.post(
        "/api/project/%s/statements" % p["id"],
        json={"agree": True, "session": "csv-worker"},
        headers=AGENT,
    )
    assert r.status_code == 403 and r.json()["code"] == "person_only"
    for path in (
        "/api/projects/make",
        "/api/project/%s/rename" % p["id"],
        "/api/project/%s/delete" % p["id"],
    ):
        r = c.post(path, json={"name": "x"}, headers=AGENT)
        assert r.status_code == 403 and r.json()["code"] == "person_only", path


def test_text_from_prompts_and_other_computers_is_data(c):
    c.rows += [
        row(
            "l1",
            "<img src=x onerror=alert(1)>",
            device="mini",
            device_label="mac\x07-mini",
        )
    ]
    p = _make(
        c,
        name="<script>x</script>",
        sessions=["l1"],
        from_prompt="../../etc/passwd\x00 please",
    )
    assert p["name"] == "<script>x</script>"  # kept as plain text, never rendered here
    assert p["statements"] == []  # no plain order: asked, never claimed
    assert p["finish_line"]["ask"]["start"] == "../../etc/passwd please"
    assert p["work"][0]["device"] == "mac-mini"
    assert p["work"][0]["title"] == "<img src=x onerror=alert(1)>"  # text, not markup
    for s in p["statements"]:
        assert all(
            set(f["open"]) <= {"hash", "url", "session"}
            for f in [pr["fact"] for pr in s["proof"]]
        )


# --------------------------------------------------------------------------- #
# On events, never a timer; the live frame
# --------------------------------------------------------------------------- #
def test_an_action_announces_the_changed_project(c):
    got = []
    off = events.BUS.subscribe(
        lambda env: got.append(env) if env["event"] == P.EVENT else None
    )
    try:
        p = _make(c, name="A", sessions=[])
        c.post("/api/project/%s/rename" % p["id"], json={"name": "B"})
    finally:
        off()
    assert got and got[-1]["data"] == {"type": "projects", "changed": [p["id"]]}


def test_an_event_recomputes_and_names_only_what_changed(c, monkeypatch):
    c.rows += [row("l1", "csv-worker")]
    p = _make(c, name="A", sessions=["l1"])
    q = _make(c, name="B", sessions=[])
    P.recompute()  # the baseline
    got = []
    off = events.BUS.subscribe(
        lambda env: got.append(env) if env["event"] == P.EVENT else None
    )
    try:
        c.rows[0] = row("l1", "csv-worker", activity="working")
        P._on_event({"event": "session.activity_changed"})
        with P._LOCK:
            t = P._STATE["timer"]
        assert t is not None  # one settle timer per burst …
        t.cancel()
        assert P.recompute() == [p["id"]]  # … and only A changed
    finally:
        off()
    assert (
        got[-1]["data"]["changed"] == [p["id"]]
        and q["id"] not in got[-1]["data"]["changed"]
    )


def test_nothing_measurable_happens_while_nobody_has_a_project(monkeypatch):
    calls = []
    monkeypatch.setattr(P, "_rows", lambda: calls.append("rows") or [])
    monkeypatch.setattr(P, "_cards", lambda: calls.append("cards") or [])
    for _ in range(100):
        P._on_event({"event": "session.turn_ended"})
    assert P._STATE["timer"] is None
    t0 = time.perf_counter()
    for _ in range(1000):
        assert P.project_line_for({"lineage_id": "l1"}) is None
    per = (time.perf_counter() - t0) / 1000
    assert calls == []
    assert per < 0.0002, per
    print("no projects: project_line_for %.1f µs per call" % (per * 1e6))


# --------------------------------------------------------------------------- #
# What it costs: 60 sessions, 20 projects
# --------------------------------------------------------------------------- #
def test_project_line_for_is_under_a_millisecond(c):
    for i in range(60):
        c.rows.append(
            row(
                "l%02d" % i,
                "session-%02d" % i,
                parent="session-%02d" % (i - 1) if i % 3 else "",
                pr_url="https://example.test/pull/%d" % i if i % 2 else "",
                pr_merged=bool(i % 4 == 1),
                activity="working" if i % 5 == 0 else "idle",
            )
        )
    for j in range(20):
        _make(
            c,
            name="Project %d" % j,
            sessions=["l%02d" % (j * 3)],
            from_prompt="Deliver part %d of the invoice export" % j,
        )
    P._bump()
    t0 = time.perf_counter()
    listing = P.board_list()
    build = time.perf_counter() - t0
    assert len(listing["projects"]) == 20
    t0 = time.perf_counter()
    P.board_list()
    cached = time.perf_counter() - t0
    samples = []
    for i in range(60):
        t0 = time.perf_counter()
        line = P.project_line_for({"lineage_id": "l%02d" % i})
        samples.append(time.perf_counter() - t0)
    card_t0 = time.perf_counter()
    P.project_line_for({"id": "c", "session": {"title": "session-07"}})
    card = time.perf_counter() - card_t0
    worst = max(samples)
    med = statistics.median(samples)
    print(
        "60 sessions, 20 projects: board built %.1f ms, list from the built board "
        "%.1f ms, project_line_for median %.1f µs, worst %.1f µs, by card title %.1f µs"
        % (build * 1e3, cached * 1e3, med * 1e6, worst * 1e6, card * 1e6)
    )
    assert line is not None
    assert worst < 0.001, worst
    assert build < 0.5, build


def test_a_card_built_while_the_board_is_never_builds_the_cards_again(c, monkeypatch):
    c.rows += [row("l1", "csv-worker")]
    p = _make(c, name="A", sessions=["l1"])
    built = []

    def cards():  # the cards helper asks for each card's project line
        built.append(1)
        line = P.project_line_for({"id": "c1", "session": {"title": "csv-worker"}})
        assert line is None or line["id"] == p["id"]
        return []

    monkeypatch.setattr(P, "_cards", cards)
    P._bump()
    P.board_list()
    assert built == [1]
