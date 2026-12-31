"""Home's "talking to" target (routes.dispatch ``_target``, ``_to_target``,
``GET``/``POST /api/dispatch/target``): a line that names nothing goes to
the session Home talks to, never anywhere else; one that names another
session, new work or a reminder goes by its words; the target lapses to
Best place after a quiet time.

The bar (the lead): on an invented follow-up-heavy corpus with the kinds of
line the owner's replayed prompts were asked about, never wrong, and asked
at most 1 time in 10; a third of it held out.
"""

from __future__ import annotations

import datetime as _dt
import time
import types

import pytest
from fastapi.testclient import TestClient

from backend.web.core import message_kind as _mk

from . import router_seamless_corpus as C
from . import router_target_corpus as T


@pytest.fixture(autouse=True)
def _daytime(monkeypatch):
    """A clock at 10:00 for the words about when ("at 4pm")."""
    at = _dt.datetime(2026, 12, 29, 10, 0).timestamp()
    monkeypatch.setattr(_mk, "time", types.SimpleNamespace(time=lambda: at))


@pytest.fixture
def fleet(monkeypatch):
    from backend.web import server

    got = C.install(monkeypatch)
    got["client"] = TestClient(server.app)
    return got


def test_the_corpus_is_follow_up_heavy_with_a_third_held_out():
    lines = T.lines()
    assert len(lines) >= 300
    tags, second = {}, {}
    for l in lines:
        got = second if l["thread"].startswith("b2-") else tags
        got[l["tag"]] = got.get(l["tag"], 0) + 1
    # Round 2: names talked to and only mentioned, another session's file,
    # and cue words further into a line.
    for kind, least in (("mention", 10), ("named", 8), ("midcue", 5), ("path", 2)):
        assert second.get(kind, 0) >= least, (kind, second)
    lines = [l for l in lines if not l["thread"].startswith("b2-")]
    # The kinds the replay asked about, most of the corpus.
    asked_kinds = sum(
        tags.get(k, 0)
        for k in ("note", "short", "work", "open", "one", "project", "help")
    )
    assert asked_kinds >= 0.85 * len(lines), tags
    assert tags["note"] >= 100 and tags["short"] >= 100 and tags["work"] >= 50, tags
    # And those that must go by their words all the same.
    for kind in ("named", "new", "remind", "press", "lapsed"):
        assert tags.get(kind, 0) >= 4, (kind, tags)
    parts = T.split()
    held = sum(len(t["lines"]) for t in parts["holdout"])
    assert len(parts["holdout"]) * 3 >= len(T.THREADS) - 2
    assert 0.3 <= held / len(T.lines()) <= 0.4, held
    assert not {t["id"] for t in parts["holdout"]} & {t["id"] for t in parts["tune"]}


def _report(name: str, res: dict) -> str:
    c = res["counts"]
    head = "%s: %d lines, asked %d (1 in %s), %s" % (
        name,
        res["n"],
        res["asked"],
        ("%.1f" % (res["n"] / res["asked"])) if res["asked"] else "never",
        ", ".join("%s %d" % (k, v) for k, v in c.items() if v),
    )
    tags = "; ".join(
        "%s %d/%d right, %d asked" % (k, v["right"], v["n"], v["asked"])
        for k, v in sorted(res["by_tag"].items())
    )
    misses = "\n".join("  %r" % (m,) for m in res["misses"])
    return "%s\n  by kind: %s\n%s" % (head, tags, misses)


def test_measure(fleet):
    # The bar: never the wrong place; asked at most 1 time in 10. Reported
    # per part: the tuning part and the third held out; see docs/web-ui.md
    # "Talking to a session".
    parts = T.split()
    for name in ("tune", "holdout"):
        res = T.run(fleet["client"], parts[name])
        print("\n" + _report(name, res))
        c = res["counts"]
        for k in (
            "wrong_session",
            "wrong_computer",
            "needless_new",
            "wrong_project",
            "other",
        ):
            assert c[k] == 0, (name, k, _report(name, res))
        assert res["asked"] * 10 <= res["n"], _report(name, res)


def test_without_a_target_the_same_lines_are_asked_often(fleet):
    # The same corpus typed with nothing shown (no target, nothing on
    # screen, as the replay did): what the target saves.
    from backend.web.core import prompt_router as pr

    asked, n, kinds = 0, 0, {}
    for t in T.THREADS:
        for line in t["lines"]:
            pr.clear()
            r = fleet["client"].post(
                "/api/dispatch/preview", json={"text": line["text"]}
            )
            held = [
                p
                for p in r.json()["pieces"]
                if p.get("to") is None and not p.get("look") and p.get("ask") is None
            ]
            n += 1
            asked += bool(held)
            for p in held:
                ks = sorted({c.get("kind") for c in p.get("choices") or []})
                k = "+".join(ks) or "no-choices"
                kinds[k] = kinds.get(k, 0) + 1
    print(
        "\nno target: %d lines, asked %d; kinds %s"
        % (n, asked, sorted(kinds.items(), key=lambda kv: -kv[1]))
    )
    assert asked * 4 >= n  # a quarter of them at least: the target is the fix


# --------------------------------------------------------------------------- #
# The target itself
# --------------------------------------------------------------------------- #
def _send(
    title: str,
    ago: float,
    person: str = "",
    status: str = "sent",
    acted_ago: float | None = None,
) -> None:
    """A line in the send history that landed ``ago`` seconds back; sent by
    the person ``acted_ago`` seconds back (default: when it landed)."""
    from backend.web.core import prompt_router as pr

    entry = {
        "text": "x",
        "target": title,
        "how": "dispatch",
        "status": status,
        "person": person,
    }
    if acted_ago is not None:
        entry["acted"] = time.time() - acted_ago
    pr.record(entry, now=time.time() - ago)


def test_the_last_send_or_answer_sets_it_and_quiet_ends_it(fleet):
    from backend.web.routes import dispatch as rt

    rows = fleet["rows"]
    idle = "coupon-codes"  # idle for 2 hours: only the send keeps it going
    _send(idle, 60)
    got = rt._target({}, rows, "")
    assert got["title"] == idle and got["how"] == "sent"
    assert abs(got["lapses_at"] - (time.time() - 60 + rt.TARGET_QUIET_S)) < 5
    # An answer to a session's question counts as a send.
    _send("export-csv", 30, status="answered")
    assert rt._target({}, rows, "")["title"] == "export-csv"
    # Quiet for longer than the quiet time: Best place. (A fresh history:
    # an older line appended later is older attention, not newer.)
    from backend.web.core import prompt_router as pr

    pr.clear()
    _send(idle, rt.TARGET_QUIET_S + 60)
    assert rt._target({}, rows, "") == {}


def test_the_target_follows_when_people_acted_not_when_lines_landed(fleet):
    """Sent to coupon-codes (busy: it waits on its queue), then to
    export-csv: export-csv's line lands first, coupon-codes' after it.
    The person's last attention is export-csv."""
    from backend.web.routes import dispatch as rt

    rows = fleet["rows"]
    _send("export-csv", 5, acted_ago=10)
    _send("coupon-codes", 1, acted_ago=20)  # landed last, sent first
    got = rt._target({}, rows, "")
    assert got["title"] == "export-csv", got
    assert abs(got["since"] - (time.time() - 10)) < 5
    # The other order: what was sent last wins, whenever it landed.
    _send("coupon-codes", 0, acted_ago=2)
    assert rt._target({}, rows, "")["title"] == "coupon-codes"


def test_best_place_wins_over_a_line_that_lands_after_it(fleet):
    """× (Best place) at T; a line sent before T still in its Undo grace or
    on a busy session's queue lands after T: it keeps its own destination,
    and the target stays Best place. A line sent after × sets it again."""
    from backend.web.routes import dispatch as rt

    client, rows = fleet["client"], fleet["rows"]
    _send("coupon-codes", 30)
    assert (
        client.post("/api/dispatch/target", json={"title": ""}).json()["target"] is None
    )
    _send("coupon-codes", 0, acted_ago=4)  # sent before ×, landed after
    assert rt._target({}, rows, "") == {}
    assert client.get("/api/dispatch/target").json()["target"] is None
    time.sleep(0.01)
    _send("export-csv", 0, acted_ago=0)
    assert rt._target({}, rows, "")["title"] == "export-csv"


def test_a_landing_records_when_its_batch_was_sent(fleet, monkeypatch):
    """The history line carries the batch's send time (``acted``), which is
    what the target is ordered by, not the landing time."""
    from backend.web.core import prompt_router as pr
    from backend.web.routes import dispatch as rt

    sent = time.time() - 7
    token = rt._ACTED.set(sent)
    try:
        rt._record({"text": "also cover the empty case"}, "export-csv", False, "sent")
    finally:
        rt._ACTED.reset(token)
    it = pr.state()["items"][-1]
    assert it["target"] == "export-csv" and abs(it["acted"] - sent) < 0.01
    assert it["at"] > it["acted"]
    # Unknown (no batch): no "acted"; the landing time stands in.
    rt._record({"text": "x"}, "export-csv", False, "sent")
    assert "acted" not in pr.state()["items"][-1]


def test_an_agents_reply_keeps_the_conversation_going(fleet):
    from backend.web.routes import dispatch as rt

    rows = [dict(r) for r in fleet["rows"]]
    title = "cart-badge"
    _send(title, 3 * 3600)
    assert rt._target({}, rows, "") == {}
    row = next(r for r in rows if r["title"] == title)
    row["activity_since"] = time.time() - 120  # its agent just answered
    assert rt._target({}, rows, "")["title"] == title


def test_a_closed_session_or_another_persons_send_is_no_target(fleet):
    from backend.web.routes import dispatch as rt

    rows = fleet["rows"]
    _send("login-limit", 30)  # closed
    assert rt._target({}, rows, "") == {}
    _send("coupon-codes", 20, person="sam")
    assert rt._target({}, rows, "") == {}
    assert rt._target({}, rows, "sam")["title"] == "coupon-codes"


def test_one_press_changes_it_and_best_place_clears_it(fleet):
    client = fleet["client"]
    _send("coupon-codes", 60)
    assert (
        client.get("/api/dispatch/target").json()["target"]["title"] == "coupon-codes"
    )
    got = client.post("/api/dispatch/target", json={"title": "export-csv"}).json()
    assert got["target"]["title"] == "export-csv" and got["target"]["how"] == "picked"
    assert (
        client.post("/api/dispatch/target", json={"title": ""}).json()["target"] is None
    )
    assert client.get("/api/dispatch/target").json()["target"] is None
    # The next send sets it again.
    _send("refund-api", 0)
    assert client.get("/api/dispatch/target").json()["target"]["title"] == "refund-api"
    r = client.post("/api/dispatch/target", json={"title": "no-such-session"})
    assert r.status_code == 400


def test_the_field_shows_what_is_used(fleet):
    client = fleet["client"]
    # What the field shows wins over the history: "" is Best place.
    _send("coupon-codes", 60)
    r = client.post(
        "/api/dispatch/preview", json={"text": "make it bold", "target": "cart-badge"}
    )
    p = r.json()["pieces"][0]
    assert p["to"]["kind"] == "session" and p["to"]["title"] == "cart-badge"
    assert p["how"] == "target"
    assert p["why"].startswith("Talking to cart-badge")
    r = client.post(
        "/api/dispatch/preview", json={"text": "make it bold", "target": ""}
    )
    assert r.json()["pieces"][0].get("how") != "target"
    # The preview says who Home is talking to, for the field to show.
    r = client.post("/api/dispatch/preview", json={"text": "make it bold"})
    assert r.json()["target"]["title"] == "coupon-codes"


def test_the_top_box_is_unchanged_without_a_target(fleet):
    # No "target" in the payload (the top box, the phone): no target rule.
    client = fleet["client"]
    _send("coupon-codes", 600)
    r = client.post("/api/dispatch/preview", json={"text": "make it bold"})
    assert all(p.get("how") != "target" for p in r.json()["pieces"])


def test_a_name_a_cue_or_another_sessions_clear_work_still_goes_by_its_words(fleet):
    client = fleet["client"]

    def one(text):
        r = client.post(
            "/api/dispatch/preview", json={"text": text, "target": "cart-badge"}
        )
        return r.json()["pieces"][0]

    assert one("tell refund-api to log each refund")["to"]["title"] == "refund-api"
    assert one("remind me at 4pm to check the deploy")["to"]["kind"] == "remind"
    assert one("idea: a referral program")["to"]["kind"] == "idea"
    # Named: that session, opened or sent to (as without a target).
    p = one("open checkout-tax")
    assert p.get("look") == "checkout-tax" or p["to"]["title"] == "checkout-tax"
    # A question that names no session is for the one talked to.
    p = one("why did the ci fail")
    assert p["to"]["title"] == "cart-badge" and not p.get("look")


def _talking(client, text, target="cart-badge"):
    r = client.post("/api/dispatch/preview", json={"text": text, "target": target})
    assert r.status_code == 200, r.text
    return r.json()["pieces"]


def test_another_session_talked_to_by_name_leaves_the_target(fleet):
    c = fleet["client"]
    for text in (
        "tell refund-api to log each refund",
        "@refund-api log each refund",
        "refund-api: log each refund",
        "refund-api, log each refund",
        "refund-api should log each refund",
        "send this to refund-api: log each refund",
    ):
        (p,) = _talking(c, text)
        assert p["to"] and p["to"]["title"] == "refund-api", (text, p)


def test_another_session_only_mentioned_stays_with_the_target(fleet):
    c = fleet["client"]
    for text in (
        "the badge counter looks off on refund-api too",
        "the refund-api session counts the same way, copy it",
        "same as refund-api does",
        # One of its files pasted.
        "the totals come from /Users/me/code/ledger-api/app/api/refunds.py, reuse that",
    ):
        (p,) = _talking(c, text)
        assert p["to"]["title"] == "cart-badge" and p["how"] == "target", (text, p)
        assert p["why"] == "Talking to cart-badge.", p
    # A clear lead in the same piece still leaves: new work asked for.
    (p,) = _talking(c, "new session: copy what refund-api does for the badge")
    assert p["to"]["kind"] == "new", p


def test_cue_words_further_into_a_line_are_the_works_own(fleet):
    c = fleet["client"]
    for text in (
        "the new session button should stay pinned at the top",
        "a new session should not be needed for this",
        "add a reminder line under the badge",
    ):
        for p in _talking(c, text):
            assert (p["to"] or {}).get("title") == "cart-badge", (text, p)
    # At the start they ask for what they say.
    (p,) = _talking(c, "new session: write the migration guide")
    assert p["to"]["kind"] == "new", p
    (p,) = _talking(c, "remind me at 4pm to check the deploy")
    assert p["to"]["kind"] == "remind", p


def test_each_piece_says_the_rule_that_placed_it(fleet):
    from backend.web.routes import dispatch as dp

    got = []
    tok = dp._RULES.set(got)
    try:
        pieces = dp._to_target(
            [
                {
                    "quote": "tell refund-api to log it",
                    "text": "tell refund-api to log it",
                    "to": None,
                    "how": "words",
                    "choices": [],
                },
                {
                    "quote": "and the empty case",
                    "text": "and the empty case",
                    "to": None,
                    "how": "words",
                    "choices": [],
                },
                {
                    "quote": "same as refund-api does",
                    "text": "same as refund-api does",
                    "to": None,
                    "how": "words",
                    "choices": [],
                },
            ],
            {"title": "cart-badge"},
            [dict(r) for r in fleet["rows"]],
            "tell refund-api to log it. and the empty case. same as refund-api does",
        )
    finally:
        dp._RULES.reset(tok)
    assert got == [
        "talked to by name",
        "the session talked to",
        "a name mentioned: the session talked to",
    ], got
    assert [((p["to"] or {}).get("title"), p["how"]) for p in pieces] == [
        ("refund-api", "name"),
        ("cart-badge", "target"),
        ("cart-badge", "target"),
    ]
