"""``GET /api/mobile/summary`` (T-153): core/phone_summary.py.

One small JSON for the iPhone app's widgets and Siri: the one count, the top
card, the usage line from cached readings only, the computers. The phone
signs in through the real gate (the fixtures of test_mobile_pair point the
phone store at ``tmp_path``); the card list is a fake.
"""

from __future__ import annotations

import asyncio
import json
import socket
import time

import pytest
from fastapi.testclient import TestClient

from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import phone_summary as S
from backend.web.core import remote
from backend.web.server import app
from tests.unit.test_decisions import _seven
from tests.unit.test_mobile_pair import (  # noqa: F401 — fixtures and helpers
    BROWSER,
    OWNER,
    _owner,
    gate,
    store,
)
from tests.unit.test_phone_gate import _answer_only_phone, _typing_phone

URL = "/api/mobile/summary"
#: The real parts the ``quiet`` fixture switches off.
REAL_ROUTES, REAL_INCOMING = S._routes, S._incoming


@pytest.fixture
def seven(monkeypatch):
    cards = _seven()
    monkeypatch.setattr(D, "decisions", lambda session="": cards)
    return cards


@pytest.fixture
def quiet(monkeypatch, tmp_path):
    """No computers but this one, no usage cached: the parts under test are
    switched on one by one."""
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(tmp_path / "run"))
    monkeypatch.setattr(
        remote, "self_identity", lambda: {"key": "box", "host": "studio-laptop"}
    )
    monkeypatch.setattr(remote, "devices_json", lambda: {"devices": []})
    monkeypatch.setattr(S, "_usage_providers", lambda: [])
    monkeypatch.setattr(S, "_routes", lambda: 0)
    monkeypatch.setattr(S, "_incoming", lambda: None)


def test_the_shape_the_count_and_the_top_card(seven, quiet):
    doc = S.summary()
    assert set(doc) == {
        "v",
        "at",
        "computer",
        "count",
        "counts",
        "top",
        "usage",
        "computers",
    }
    assert doc["v"] == 1 and abs(doc["at"] - time.time()) < 5
    assert doc["computer"] == {"name": "studio-laptop"}
    # THE count, the very one GET /api/decisions answers.
    want = D.summary(seven)
    assert doc["count"] == want["count"] == 7
    # the four groups, and the widgets' keys beside them for one version
    assert doc["counts"] == dict(want["counts"], needs=7, routes=0)
    top = seven[0]
    assert doc["top"] == {
        "id": CA.answer_id(top),
        "kind": CA.relay_kind(top),
        "headline": top["headline"],
    }
    assert doc["usage"] == ""
    assert doc["computers"] == [{"name": "studio-laptop", "state": "on"}]


def test_the_headline_is_the_cards_own_words_cut_to_120(monkeypatch, quiet):
    card = dict(_seven()[0], headline="Wants to run " + "a very long command " * 20)
    monkeypatch.setattr(D, "decisions", lambda session="": [card])
    head = S.summary()["top"]["headline"]
    assert len(head) <= 120 and head.endswith("…")
    assert card["headline"].startswith(head[:-1])
    short = dict(card, headline="Wants to run  npm\ntest")
    monkeypatch.setattr(D, "decisions", lambda session="": [short])
    assert S.summary()["top"]["headline"] == "Wants to run npm test"


def test_nothing_waiting(monkeypatch, quiet):
    monkeypatch.setattr(D, "decisions", lambda session="": [])
    doc = S.summary()
    assert doc["count"] == 0 and doc["top"] is None
    assert doc["counts"] == {
        "blocked": 0,
        "trouble": 0,
        "to_check": 0,
        "yours": 0,
        "needs": 0,
        "routes": 0,
    }


def test_the_widgets_keys_need_routes_and_incoming(monkeypatch, quiet, seven):
    """The iPhone widgets read counts.needs / routes / incoming (Summary.swift):
    sent beside the four groups for one version."""
    from backend.web import server as srv
    from backend.web.core import unattended as U

    monkeypatch.setattr(S, "_routes", REAL_ROUTES)
    monkeypatch.setattr(S, "_incoming", REAL_INCOMING)
    rows = [
        {"group": "route", "state": U.RUNNING},
        {"group": "route", "state": "stopped"},
        {"group": "route", "state": "stopped", "finishing": True},
        {"group": "working", "state": U.RUNNING},
    ]
    monkeypatch.setattr(U, "running_rows", lambda: rows)
    for name in ("_ASSIGNED_TICKETS_CACHE", "_OPEN_PRS_CACHE", "_OPEN_ISSUES_CACHE"):
        monkeypatch.setattr(srv, name, {})
    counts = S.summary()["counts"]
    assert counts["needs"] == 7 and counts["routes"] == 2
    assert "incoming" not in counts  # never read here: no number, not 0
    srv._ASSIGNED_TICKETS_CACHE["v"] = (
        0.0,
        {
            "tickets": [
                {"id": "T-1"},
                {"id": "T-2", "bucket": "Done"},
                {"id": "T-3", "session": "t-3-work"},
            ],
            "done_buckets": ["Done"],
        },
    )
    srv._OPEN_PRS_CACHE["v"] = (0.0, {"prs": [{"number": 7}]})
    monkeypatch.setattr(srv.ENGINE, "instances", {"t-3-work": object()})
    assert S.summary()["counts"]["incoming"] == 2  # T-1 and the PR


def test_a_top_card_that_is_never_pushed_has_no_kind(monkeypatch, quiet):
    approval = next(c for c in _seven() if c["kind"] == "approval")
    monkeypatch.setattr(D, "decisions", lambda session="": [approval])
    top = S.summary()["top"]
    assert top["kind"] is None and top["id"] == CA.answer_id(approval)


# --------------------------------------------------------------------------- #
# Usage: the phone page's line, from cached readings only
# --------------------------------------------------------------------------- #
def test_usage_top_is_the_phone_pages_rule():
    """static/mobile-flock.js usageTop + statusLine: the windowed agent with
    the most used meter, its 5-hour meter first, else its own, else its week."""
    ps = [
        {"name": "claude", "label": "Claude Code", "mode": "windowed",
         "window": {"session": {"percent_used": 41.6}, "percent_used": 90}},
        {"name": "codex", "label": "Codex CLI", "mode": "windowed",
         "window": {"weekly": {"percent_used": 12}}},
        {"name": "aider", "label": "Aider", "mode": "metered",
         "window": {"percent_used": 99}},
        {"name": "x", "label": "X", "mode": "windowed", "window": None},
    ]  # fmt: skip
    assert S.usage_top(ps) == {"name": "Claude", "pct": 42}
    assert S.usage_line(S.usage_top(ps)) == "Claude 42% used"
    ps[1]["window"] = {"percent_used": 77}
    assert S.usage_line(S.usage_top(ps)) == "Codex 77% used"
    assert S.usage_line(S.usage_top([])) == "" and S.usage_line(None) == ""
    nan = [{"name": "c", "label": "C", "mode": "windowed",
            "window": {"percent_used": float("nan")}}]  # fmt: skip
    assert S.usage_top(nan) is None


def test_usage_reads_what_is_cached_and_never_asks_a_provider(
    monkeypatch, tmp_path, seven
):
    from backend.providers import claude_usage_api as cu
    from backend.providers import codex_usage_api as cx

    run = tmp_path / "run"
    run.mkdir()
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(run))
    monkeypatch.setattr(
        remote, "self_identity", lambda: {"key": "box", "host": "studio-laptop"}
    )
    monkeypatch.setattr(remote, "devices_json", lambda: {"devices": []})

    asked = []

    def no(*a, **k):
        asked.append(a)
        raise AssertionError("asked a provider")

    monkeypatch.setattr(cu, "_fetch_raw", no)
    monkeypatch.setattr(cx, "_fetch", no)
    monkeypatch.setattr(socket.socket, "connect", no)
    monkeypatch.setattr(socket, "create_connection", no)
    monkeypatch.setattr(cx, "_cache", {"at": 0.0, "good_at": 0.0, "good": None})
    # A scratch Codex login on a plan (never the real ~/.codex).
    codex_home = tmp_path / "codex"
    codex_home.mkdir()
    (codex_home / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt"}))
    monkeypatch.setattr(cx, "_codex_home", lambda: codex_home)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    # Nothing cached: no line (never a made-up 0%).
    assert S.summary()["usage"] == ""
    # Claude's machine-wide reading, as the meter wrote it.
    now = time.time()
    (run / "claude_usage.json").write_text(
        json.dumps(
            {
                "reading": {
                    "window_kind": "session",
                    "percent_used": 42.0,
                    "session": {"percent_used": 42.0, "end": now + 3600},
                    "weekly": {"percent_used": 10.0, "end": now + 86400},
                },
                # Past the meter's TTL: a read that refreshes would fetch now.
                "fetched_at": now - cu._TTL - 60,
            }
        )
    )
    assert S.summary()["usage"] == "Claude 42% used"
    # Codex's last good reading in this process, while it is within its grace.
    monkeypatch.setattr(
        cx,
        "_cache",
        {"at": now, "good_at": now - 5, "good": {"session": {"percent_used": 63}}},
    )
    assert S.summary()["usage"] == "Codex 63% used"
    cx._cache["good_at"] = now - cx._GRACE - 1
    assert S.summary()["usage"] == "Claude 42% used"
    assert asked == []


# --------------------------------------------------------------------------- #
# The computers
# --------------------------------------------------------------------------- #
def test_each_computer_with_a_plain_state(monkeypatch, quiet, seven):
    def dev(host, **kw):
        base = {
            "device": host,
            "host": host,
            "reachable": True,
            "connected": True,
            "member": True,
            "has_token": False,
        }
        base.update(kw)
        return base

    monkeypatch.setattr(
        remote,
        "devices_json",
        lambda: {
            "devices": [
                dev("mac-mini"),
                dev("old-pc", reachable=False, connected=False),
                dev("work-box", connected=False),
                dev("tokened", member=False, has_token=True),
                dev("strangers-tv", member=False, has_token=False),
            ]
        },
    )
    assert S.summary()["computers"] == [
        {"name": "studio-laptop", "state": "on"},
        {"name": "mac-mini", "state": "on"},
        {"name": "old-pc", "state": "off"},
        {"name": "work-box", "state": "no_access"},
        {"name": "tokened", "state": "on"},
    ]
    assert {c["state"] for c in S.summary()["computers"]} <= set(S.STATES)


# --------------------------------------------------------------------------- #
# Small, and never a 500
# --------------------------------------------------------------------------- #
def test_it_stays_under_4_kb(monkeypatch, quiet):
    card = dict(_seven()[0], headline="é" * 500)
    monkeypatch.setattr(D, "decisions", lambda session="": [card] * 300)
    monkeypatch.setattr(
        remote,
        "self_identity",
        lambda: {"key": "box", "host": "ü" * 300},
    )
    monkeypatch.setattr(
        remote,
        "devices_json",
        lambda: {
            "devices": [
                {"host": "😀" * 200 + str(i), "member": True, "reachable": True}
                for i in range(500)
            ]
        },
    )
    monkeypatch.setattr(S, "_usage", lambda: "Claude " + "9" * 5000 + "%")
    doc = S.summary()
    assert len(json.dumps(doc, ensure_ascii=False).encode("utf-8")) < S.MAX_BYTES
    assert len(json.dumps(doc).encode("utf-8")) < 2 * S.MAX_BYTES
    assert doc["count"] == 300 and doc["top"]["headline"]
    assert len(doc["computers"]) <= S.MAX_COMPUTERS
    # And fit() itself cuts down whatever it is given.
    big = dict(doc, computers=[{"name": "x" * 40, "state": "on"}] * 400)
    assert len(json.dumps(S.fit(big), ensure_ascii=False).encode()) < S.MAX_BYTES


def test_a_failing_part_is_empty_never_an_error(monkeypatch, quiet):
    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(D, "decisions", boom)
    monkeypatch.setattr(remote, "self_identity", boom)
    monkeypatch.setattr(remote, "devices_json", boom)
    monkeypatch.setattr(S, "_usage_providers", boom)
    doc = S.summary()
    assert doc["count"] == 0 and not any(doc["counts"].values())
    assert doc["top"] is None
    assert doc["usage"] == "" and doc["computers"] == []
    assert doc["computer"] == {"name": ""}


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #
def test_a_paired_phone_reads_it_off_the_event_loop(gate, seven, quiet, monkeypatch):
    real = S.summary
    where = []

    def watched():
        try:
            asyncio.get_running_loop()
            where.append("loop")
        except RuntimeError:
            where.append("thread")
        return real()

    monkeypatch.setattr(S, "summary", watched)
    phone, _ = _typing_phone(_owner())
    r = phone.get(URL, headers=BROWSER)
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 7 and where == ["thread"]
    # An answer-only phone may read it too.
    only, _ = _answer_only_phone(_owner())
    r = only.get(URL, headers=BROWSER)
    assert r.status_code == 200 and r.json()["count"] == 7


def test_only_a_paired_phone_reads_it(gate, seven, quiet):
    r = _owner().get(URL, headers=BROWSER)
    assert r.status_code == 403 and r.json()["code"] == "not_a_phone"
    r = TestClient(app).get(URL, headers={"authorization": "Bearer " + OWNER})
    assert r.status_code == 403 and r.json()["code"] == "not_a_phone"
    assert TestClient(app).get(URL).status_code in (401, 403)
