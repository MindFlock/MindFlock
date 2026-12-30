"""The phone page's requests per minute (docs/qa/1.0-performance.md).

The page reads ``GET /api/instances?marks=1`` every 4 s; its answer's
``X-MindFlock-Marks`` header (backend/web/core/phone_marks.py) says which of
the other reads moved, and the page reads a part only then (or once a
minute). Counted on a fake clock by ``phone_requests_harness.js``, which runs
the page's own code against a fake server: 0.24 asked 36 times a minute, 1.0
before this 58.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
HARNESS = Path(__file__).with_name("phone_requests_harness.js")
MOBILE = (STATIC / "mobile.js").read_text(encoding="utf-8")

node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")

#: 0.24's phone page, the budget (docs/qa/1.0-performance.md).
BUDGET_PER_MIN = 36
#: How long after it changed each part was read at the latest before the
#: marks (the 4 s poll and each part's own clock): nothing may arrive later.
BEFORE_MS = {
    "fleet": 4000,
    "decisions": 8000,
    "outbox": 12000,
    "review": 16000,
    "todo": 16000,
}


def _run(scenario: str) -> dict:
    out = subprocess.run(
        [shutil.which("node"), str(HARNESS), str(STATIC), scenario],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


# --------------------------------------------------------------------------- #
# the page, on a fake clock
# --------------------------------------------------------------------------- #
@node
def test_an_idle_phone_asks_no_more_than_0_24_did():
    got = _run("idle")
    assert got["total"] <= BUDGET_PER_MIN, got
    # The list stays at 4 s; every other part is read about once a minute
    # (the safety read) while nothing changes.
    assert got["paths"]["/api/instances"] == 15, got
    for p in (
        "/api/fleet",
        "/api/decisions",
        "/api/outbox",
        "/api/todo",
        "/api/todo/review",
    ):
        assert got["paths"].get(p, 0) <= 2, (p, got)


@node
def test_a_server_without_marks_keeps_each_parts_clock():
    """A new page against an older server: no header, the clocks as before."""
    got = _run("idle_old_server")
    assert got["paths"]["/api/instances"] == 15, got
    assert got["paths"]["/api/fleet"] >= 14, got
    assert got["paths"]["/api/decisions"] >= 6, got


@node
def test_a_hidden_page_asks_nothing_and_reads_once_when_it_returns():
    got = _run("hidden")
    assert got["hidden"]["total"] == 0, got
    # Back: the list at once, then each part once.
    assert got["back"]["paths"] == {"/api/instances": 1}, got
    assert got["firstTick"]["paths"]["/api/instances"] == 1, got
    assert all(n == 1 for n in got["firstTick"]["paths"].values()), got


@node
def test_a_hidden_page_with_its_notifications_on_reads_only_the_list():
    got = _run("hidden_notify")
    assert set(got["paths"]) == {"/api/instances"}, got
    assert got["paths"]["/api/instances"] <= 6, got


@node
def test_something_new_is_read_no_later_than_before():
    got = _run("new_card")
    for part, before in BEFORE_MS.items():
        assert got[part] <= before, (part, got)
    # The card list (decisions) and the join requests: within one poll.
    assert got["decisions"] <= 4000 and got["fleet"] <= 4000, got


@node
def test_the_page_recovers_by_itself_when_the_server_comes_back():
    got = _run("restart")
    # Down for 30 s: it keeps asking for the list, nothing else.
    assert got["down"]["paths"] == {"/api/instances": got["down"]["total"]}, got
    assert got["down"]["total"] >= 7, got
    # Back (a restart: every mark new): the list and each part within a poll.
    assert got["back"]["paths"]["/api/instances"] == 1, got
    assert got["decisions"] is not None and got["decisions"] <= 4000, got


def test_the_harness_stands_in_for_what_flockhome_and_the_page_do():
    """The harness replaces flockHome and the page's boot by the calls they
    make; these are those calls."""
    home = MOBILE[MOBILE.index("  function flockHome(force) {") :]
    home = home[: home.index("\n  }\n")]
    assert "flockSideReads();" in home
    # poll(): Home's reads, then the session page's (mobile-work.js tick).
    poll = MOBILE[MOBILE.index("  function poll() {") :]
    poll = poll[: poll.index("\n  }\n")]
    assert "        flockHome();\n        workSync();" in poll
    # (past its first line, the press gate's)
    paint = MOBILE[MOBILE.index("  function v1Paint(") :][:400]
    assert "H.refresh();" in paint
    assert re.search(
        r"schedulePoll\(\);\n  document\.addEventListener\(\"visibilitychange\", function \(\) \{\n"
        r"    if \(!document\.hidden\) poll\(\);\n    schedulePoll\(\);\n  \}\);",
        MOBILE,
    )
    assert 'fetch("/api/instances?marks=1")' in MOBILE
    assert "if (Array.isArray(list) && M) M.take(r);" in MOBILE
    work = (STATIC / "mobile-work.js").read_text(encoding="utf-8")
    assert "if (!S.mounted || document.hidden) return;" in work


# --------------------------------------------------------------------------- #
# the server
# --------------------------------------------------------------------------- #
@pytest.fixture
def marks(monkeypatch):
    from backend.web.core import phone_marks

    state = {"fleet": [1], "decisions": [2], "outbox": [3], "todo": [4], "review": [5]}
    monkeypatch.setattr(
        phone_marks,
        "PARTS",
        [(k, (lambda k=k: state[k])) for k in state],
    )
    phone_marks.reset()
    yield state
    phone_marks.reset()


def _header(client, url="/api/instances?marks=1"):
    r = client.get(url)
    assert r.status_code == 200
    return r, dict(
        kv.split("=", 1)
        for kv in (r.headers.get("x-mindflock-marks") or "").split(",")
        if kv
    )


def test_the_list_carries_the_marks_only_when_asked(marks):
    from backend.web import server

    client = TestClient(server.app)
    asked, got = _header(client)
    assert set(got) == {"fleet", "decisions", "outbox", "todo", "review"}
    assert all(re.fullmatch(r"[0-9a-f]{8}", v) for v in got.values())
    # An older page asks without: no header, the same list.
    plain = client.get("/api/instances")
    assert "x-mindflock-marks" not in plain.headers
    assert plain.json() == asked.json()


def test_a_mark_moves_when_its_part_does_and_only_then(marks):
    from backend.web import server
    from backend.web.core import phone_marks

    client = TestClient(server.app)
    _, one = _header(client)
    phone_marks.reset()
    _, same = _header(client)
    assert same == one
    marks["decisions"].append("a new card")
    phone_marks.reset()
    _, two = _header(client)
    assert two["decisions"] != one["decisions"]
    assert {k: v for k, v in two.items() if k != "decisions"} == {
        k: v for k, v in one.items() if k != "decisions"
    }


def test_a_part_that_fails_is_left_out(marks, monkeypatch):
    from backend.web.core import phone_marks

    def boom():
        raise RuntimeError("addon off")

    monkeypatch.setattr(
        phone_marks,
        "PARTS",
        [("todo", boom)] + [p for p in phone_marks.PARTS if p[0] != "todo"],
    )
    assert "todo=" not in phone_marks.compute()
    assert "fleet=" in phone_marks.compute()


def test_the_marks_are_worked_out_once_for_every_phone_within_the_ttl(
    marks, monkeypatch
):
    from backend.web.core import phone_marks

    calls = []
    monkeypatch.setattr(
        phone_marks, "compute", lambda: calls.append(1) or "fleet=00000000"
    )
    assert phone_marks.current(1000.0) == "fleet=00000000"
    assert phone_marks.current(1000.0 + phone_marks.TTL_S / 2) == "fleet=00000000"
    assert len(calls) == 1
    phone_marks.current(1000.0 + phone_marks.TTL_S + 0.1)
    assert len(calls) == 2


def test_the_real_parts_answer_on_a_bare_server():
    """Each real source runs here (no part raises on an empty home)."""
    from backend.web.core import phone_marks

    phone_marks.reset()
    names = [kv.split("=")[0] for kv in phone_marks.compute().split(",") if kv]
    assert {"fleet", "decisions", "outbox"} <= set(names), names


def test_decisions_mark_ignores_the_age_line(monkeypatch):
    """ "3 min ago" moves by itself; the Home does not show it."""
    from backend.web.core import decisions, phone_marks

    card = {"id": "c1", "headline": "Allow?", "age_text": "just now"}
    monkeypatch.setattr(decisions, "decisions", lambda *a, **k: [dict(card)])
    monkeypatch.setattr(decisions, "public", lambda c: dict(c))
    monkeypatch.setattr(decisions, "summary", lambda cards: {"count": len(cards)})
    one = phone_marks.mark_of(phone_marks._decisions())
    card["age_text"] = "3 min ago"
    assert phone_marks.mark_of(phone_marks._decisions()) == one
    card["headline"] = "Allow this?"
    assert phone_marks.mark_of(phone_marks._decisions()) != one
