"""One quiet notice per memory episode (T-108; SPEC §13.1 "One bell entry per
easing episode"; core.memory_episode).

When this computer runs short of memory MindFlock takes several steps in a
row (idle sessions sleep, one moves to another computer, a new start waits,
a move fails). Pinned here: those steps, read off the event bus, become ONE
``system.memory_eased`` per episode with one plain sentence; the sentence
for each mix; two episodes are two notices; a restart mid-episode neither
loses nor doubles it; the Ask-me card in ``GET /api/decisions`` and what
each of its answers does.

Fake clock, fake events, tmp_path stores; nothing here sleeps, moves or
closes a session (the proposal's accept and dismiss are fakes).
"""

from __future__ import annotations

import json

import pytest

from backend.web.core import memory_episode as E

T0 = 1_000_000.0


def _make(tmp_path, name="episodes.json", here="studio-laptop"):
    sent = []
    ep = E.Episodes(
        str(tmp_path / name),
        emit=lambda event, **kw: sent.append((event, kw)),
        here=lambda: here,
    )
    return ep, sent


def _env(event, data=None, ts=T0, **kw):
    out = {"event": event, "session": "", "old": None, "new": None, "ts": ts}
    out.update(kw)
    out["data"] = data or {}
    return out


def slept(titles, ts=T0):
    return _env(
        "system.sessions_slept",
        {"count": len(titles), "titles": list(titles), "reason": "memory"},
        ts=ts,
        new=str(len(titles)),
    )


def moved(title, device="mini", label="mac-mini", auto=True, mid="m1", ts=T0, **kw):
    data = {
        "id": mid,
        "title": title,
        "device": device,
        "label": label,
        "remote_title": title,
        "auto": auto,
        "reason": kw.pop(
            "reason", "this computer is short on memory; mac-mini has room"
        ),
        "left_out": [],
    }
    data.update(kw)
    return _env("placement.moved", data, ts=ts, session=title)


def decision(kind, title, device="mini", auto=True, reason="it went offline", ts=T0):
    row = {
        "at": ts,
        "kind": kind,
        "session": title,
        "device": device,
        "reason": reason,
        "auto": auto,
    }
    return _env("placement.decision", row, ts=ts, session=title)


def level(old, new, ts=T0):
    return _env("system.memory_changed", {"message": ""}, ts=ts, old=old, new=new)


def eased(sent):
    return [kw for ev, kw in sent if ev == E.EVENT]


def _run_episode(ep, events, start=T0):
    """Tight at ``start``, the steps, then ok until it eases."""
    ep.observe("low", start)
    for e in events:
        ep.on_event(e)
    ep.observe("ok", start + 100)
    ep.observe("ok", start + 100 + E.EASE_SECONDS)


# --------------------------------------------------------------------------- #
# The forced episode: two sleeps and one move → one notice
# --------------------------------------------------------------------------- #
class TestOneNotice:
    def test_two_sleeps_and_a_move_are_one_bell_entry(self, tmp_path):
        ep, sent = _make(tmp_path)
        _run_episode(
            ep,
            [
                slept(["docs-a"], ts=T0 + 10),
                moved("search-index", ts=T0 + 20),
                slept(["docs-b"], ts=T0 + 30),
            ],
        )
        # The collector says nothing else: one event in all, the eased one.
        assert [ev for ev, _ in sent] == [E.EVENT]
        data = sent[0][1]["data"]
        assert data["detail"] == (
            "Memory was tight: moved search-index to mac-mini and put 2 idle "
            "sessions to sleep"
        )
        assert data["bell"] is True
        assert data["slept"] == ["docs-a", "docs-b"]
        assert [m["title"] for m in data["moved"]] == ["search-index"]
        assert data["undo"] == [{"title": "search-index", "id": "m1"}]
        assert sent[0][1]["new"] == data["id"]

    def test_on_the_real_bus_from_the_real_emitters(self, tmp_path, monkeypatch):
        """The shield's own sleep notice and the sleep sweep's go through
        the process bus; the collector folds them with a move into one."""
        from backend import memory_pressure
        from backend.web.core import events as _events
        from backend.web.core import memory_shield as shield
        from backend.web.core import sleep as _sleep

        monkeypatch.setattr(
            memory_pressure, "snapshot", lambda: {"level": "low", "why": []}
        )
        ep, sent = _make(tmp_path)
        unsub = _events.BUS.subscribe(ep.on_event)
        try:
            snap = {"level": "critical", "why": ["test"]}
            shield.tick(snap=snap, now=T0, episodes=ep)
            shield._announce(["docs-a"], snap)
            _sleep.announce_memory_sleep(["docs-b"])
            _events.BUS.emit(
                "placement.moved",
                session="search-index",
                data=moved("search-index")["data"],
            )
            shield.tick(snap={"level": "ok"}, now=T0 + 100, episodes=ep)
            assert eased(sent) == []  # not eased yet: ok for less than a minute
            shield.tick(snap={"level": "ok"}, now=T0 + 100 + 60, episodes=ep)
        finally:
            unsub()
        got = eased(sent)
        assert len(got) == 1
        assert got[0]["data"]["detail"] == (
            "Memory was tight: moved search-index to mac-mini and put 2 idle "
            "sessions to sleep"
        )
        assert got[0]["data"]["peak"] == "critical"

    def test_the_level_events_alone_open_and_close_it(self, tmp_path):
        ep, sent = _make(tmp_path)
        ep.on_event(level("ok", "low", ts=T0))
        ep.on_event(slept(["a"], ts=T0 + 5))
        ep.on_event(level("low", "ok", ts=T0 + 50))
        ep.observe("ok", T0 + 50 + E.EASE_SECONDS)
        assert [k["data"]["detail"] for k in eased(sent)] == [
            "Memory was tight: put 1 idle session to sleep"
        ]

    def test_a_flap_inside_the_ease_window_is_one_episode(self, tmp_path):
        ep, sent = _make(tmp_path)
        ep.observe("low", T0)
        ep.on_event(slept(["a"], ts=T0 + 1))
        ep.observe("ok", T0 + 10)
        ep.observe("low", T0 + 30)  # tight again before a minute of ok
        ep.on_event(slept(["b"], ts=T0 + 31))
        ep.observe("ok", T0 + 40)
        ep.observe("ok", T0 + 80)
        assert eased(sent) == []
        ep.observe("ok", T0 + 40 + E.EASE_SECONDS)
        got = eased(sent)
        assert len(got) == 1 and got[0]["data"]["slept"] == ["a", "b"]

    def test_two_episodes_are_two_entries(self, tmp_path):
        ep, sent = _make(tmp_path)
        _run_episode(ep, [slept(["a"], ts=T0 + 1)], start=T0)
        _run_episode(ep, [moved("b", ts=T0 + 1001)], start=T0 + 1000)
        got = eased(sent)
        assert [g["data"]["detail"] for g in got] == [
            "Memory was tight: put 1 idle session to sleep",
            "Memory was tight: moved b to mac-mini",
        ]
        assert got[0]["data"]["id"] != got[1]["data"]["id"]
        # Ticking on while calm says nothing more.
        ep.observe("ok", T0 + 5000)
        assert len(eased(sent)) == 2

    def test_nothing_done_is_no_bell_entry(self, tmp_path):
        ep, sent = _make(tmp_path)
        _run_episode(ep, [])
        got = eased(sent)
        assert len(got) == 1
        assert got[0]["data"]["bell"] is False
        assert got[0]["data"]["detail"] == "Memory was tight and eased by itself"


# --------------------------------------------------------------------------- #
# The sentence for each mix
# --------------------------------------------------------------------------- #
def _m(title, label="mac-mini"):
    return {"title": title, "device": label, "label": label}


@pytest.mark.parametrize(
    "ep, want",
    [
        ({"slept": ["a"]}, "Memory was tight: put 1 idle session to sleep"),
        ({"slept": ["a", "b", "c"]}, "Memory was tight: put 3 idle sessions to sleep"),
        ({"moved": [_m("a")]}, "Memory was tight: moved a to mac-mini"),
        (
            {"moved": [_m("a"), _m("b")]},
            "Memory was tight: moved a and b to mac-mini",
        ),
        (
            {"moved": [_m("a"), _m("b", "work-pc")]},
            "Memory was tight: moved a to mac-mini and b to work-pc",
        ),
        (
            {"moved": [_m("a"), _m("b"), _m("c"), _m("d")]},
            "Memory was tight: moved 4 sessions to mac-mini",
        ),
        ({"held": ["n"]}, "Memory was tight: kept 1 new start waiting"),
        ({"held": ["n", "o"]}, "Memory was tight: kept 2 new starts waiting"),
        ({"paused": ["a"]}, "Memory was tight: paused new turns in 1 session"),
        (
            {"paused": ["a", "b"]},
            "Memory was tight: paused new turns in 2 sessions",
        ),
        (
            {"slept": ["x"], "held": ["n"], "paused": ["a", "b"]},
            "Memory was tight: put 1 idle session to sleep, kept 1 new start "
            "waiting and paused new turns in 2 sessions",
        ),
        ({"failed": [_m("a")]}, "Memory was tight: couldn't move a to mac-mini"),
        (
            {"failed": [_m("a"), _m("b")]},
            "Memory was tight: couldn't move a and b to mac-mini",
        ),
        (
            {"moved": [_m("search-index")], "slept": ["x", "y"]},
            "Memory was tight: moved search-index to mac-mini and put 2 idle "
            "sessions to sleep",
        ),
        (
            {
                "moved": [_m("a")],
                "slept": ["x", "y"],
                "held": ["n"],
                "failed": [_m("b", "work-pc")],
            },
            "Memory was tight: moved a to mac-mini, put 2 idle sessions to "
            "sleep, kept 1 new start waiting and couldn't move b to work-pc",
        ),
        ({}, "Memory was tight and eased by itself"),
    ],
)
def test_the_sentence_for_each_mix(ep, want):
    assert E.sentence(ep) == want


def test_the_present_tense_while_it_lasts():
    assert E.present_sentence({}) == "Memory is tight."
    assert (
        E.present_sentence({"slept": ["a", "b"]})
        == "Memory is tight: put 2 idle sessions to sleep so far."
    )
    assert E.present_sentence(
        {"slept": ["a"]}, {"title": "docs-refresh", "label": "mac-mini"}
    ) == (
        "Memory is tight: put 1 idle session to sleep so far. docs-refresh can "
        "move to mac-mini."
    )


def test_the_pane_line():
    assert E.pane_line({"label": "mac-mini"}) == "Moved to mac-mini to free memory."
    assert E.pane_line(
        {
            "label": "mac-mini",
            "branch": "feat/redis-queue",
            "changed": 2,
            "conversation": True,
        },
        "studio-laptop",
    ) == (
        "Moved to mac-mini to free memory on studio-laptop, with "
        "feat/redis-queue, 2 uncommitted files and the conversation."
    )
    assert (
        E.pane_line({"label": "mac-mini", "changed": 1}, "pc")
        == "Moved to mac-mini to free memory on pc, with 1 uncommitted file."
    )


def test_the_moved_session_gets_its_pane_line(tmp_path):
    ep, sent = _make(tmp_path)
    _run_episode(ep, [moved("search-index", branch="feat/x", changed=["a.py"])])
    data = eased(sent)[0]["data"]
    line = "Moved to mac-mini to free memory on studio-laptop, with feat/x and 1 uncommitted file."
    assert data["lines"] == {"search-index": line}
    assert data["moved"][0]["line"] == line
    assert ep.lines() == {"search-index": line}


# --------------------------------------------------------------------------- #
# What counts
# --------------------------------------------------------------------------- #
class TestWhatCounts:
    def test_held_starts_are_the_ones_waiting_for_memory(self, tmp_path):
        ep, sent = _make(tmp_path)
        gate = {
            "queued": [
                {"title": "new-1", "why": "memory"},
                {"title": "new-2", "why": "spacing"},
            ]
        }
        gate_env = _env(
            "system.memory_changed",
            {"cause": "launch_gate", "gate": gate},
            old="low",
            new="low",
        )
        ep.on_event(gate_env)  # no episode open: not counted
        assert ep.open is None
        _run_episode(ep, [gate_env, gate_env])
        assert eased(sent)[0]["data"]["held"] == ["new-1"]
        assert (
            eased(sent)[0]["data"]["detail"]
            == "Memory was tight: kept 1 new start waiting"
        )

    def test_a_failed_move_and_a_later_success(self, tmp_path):
        ep, sent = _make(tmp_path)
        _run_episode(
            ep,
            [
                decision("move.rolled_back", "a"),
                decision("move.refused", "b", device="pc"),
                moved("a", mid="m2"),
            ],
        )
        data = eased(sent)[0]["data"]
        assert [m["title"] for m in data["moved"]] == ["a"]
        assert [f["title"] for f in data["failed"]] == ["b"]
        assert data["detail"] == (
            "Memory was tight: moved a to mac-mini and couldn't move b to pc"
        )

    def test_an_accepted_proposal_counts_and_a_by_hand_move_does_not(self, tmp_path):
        ep, sent = _make(tmp_path)
        proposal = _env(
            "placement.move_proposed",
            {
                "id": "p1",
                "title": "docs-refresh",
                "device": "mini",
                "label": "mac-mini",
                "reason": "this computer is short on memory; mac-mini has room",
                "at": T0,
            },
            session="docs-refresh",
        )
        _run_episode(
            ep,
            [
                proposal,
                # The person said Move it: not automatic, reason "(you confirmed)".
                moved("docs-refresh", auto=False, reason="(you confirmed)"),
                # Someone moved another session by hand meanwhile.
                moved("other", auto=False, reason="moved by hand", mid="m9"),
            ],
        )
        assert eased(sent)[0]["data"]["detail"] == (
            "Memory was tight: moved docs-refresh to mac-mini"
        )

    def test_steps_that_are_not_for_memory_are_left_out(self, tmp_path):
        ep, sent = _make(tmp_path)
        # Calm: a CPU move and a sleep for another reason open nothing.
        ep.on_event(moved("cpu-hog", reason="this machine is overloaded"))
        ep.on_event(_env("system.sessions_slept", {"titles": ["z"], "reason": "idle"}))
        assert ep.open is None
        ep.observe("ok", T0 + 500)
        assert sent == []

    def test_a_memory_step_with_no_episode_open_opens_one(self, tmp_path):
        ep, sent = _make(tmp_path)
        ep.on_event(slept(["a"], ts=T0))
        assert ep.open is not None
        ep.observe("ok", T0 + 1)
        ep.observe("ok", T0 + 1 + E.EASE_SECONDS)
        assert len(eased(sent)) == 1


# --------------------------------------------------------------------------- #
# Restarts
# --------------------------------------------------------------------------- #
class TestRestart:
    def test_an_open_episode_survives_a_restart_once(self, tmp_path):
        first, sent1 = _make(tmp_path)
        first.observe("critical", T0)
        first.on_event(slept(["a", "b"], ts=T0 + 5))
        # The server restarts: a new collector on the same file.
        second, sent2 = _make(tmp_path)
        second.on_event(moved("search-index", ts=T0 + 200))
        second.observe("ok", T0 + 300)
        second.observe("ok", T0 + 300 + E.EASE_SECONDS)
        assert sent1 == []
        got = eased(sent2)
        assert len(got) == 1
        assert got[0]["data"]["detail"] == (
            "Memory was tight: moved search-index to mac-mini and put 2 idle "
            "sessions to sleep"
        )
        assert got[0]["data"]["peak"] == "critical"
        # Another restart later: nothing is said again.
        third, sent3 = _make(tmp_path)
        third.load()
        third.observe("ok", T0 + 5000)
        assert sent3 == []
        assert [e["id"] for e in third.status()["recent"]] == [got[0]["data"]["id"]]

    def test_the_ease_clock_survives_a_restart(self, tmp_path):
        first, _ = _make(tmp_path)
        first.observe("low", T0)
        first.on_event(slept(["a"], ts=T0 + 1))
        first.observe("ok", T0 + 10)
        second, sent = _make(tmp_path)
        second.observe("ok", T0 + 10 + E.EASE_SECONDS)
        assert len(eased(sent)) == 1

    def test_closed_but_not_announced_is_announced_once_on_load(self, tmp_path):
        p = tmp_path / "episodes.json"
        p.write_text(
            json.dumps(
                {
                    "open": None,
                    "closed": [
                        {
                            "id": "e1",
                            "started": T0,
                            "ended": T0 + 100,
                            "slept": ["a"],
                            "detail": "Memory was tight: put 1 idle session to sleep",
                            "announced": False,
                        },
                        {"id": "e0", "started": T0 - 900, "announced": True},
                    ],
                }
            ),
            encoding="utf-8",
        )
        a, sent_a = _make(tmp_path)
        a.load()
        assert [k["new"] for k in eased(sent_a)] == ["e1"]
        b, sent_b = _make(tmp_path)
        b.load()
        assert sent_b == []

    def test_a_bad_file_reads_as_empty(self, tmp_path):
        (tmp_path / "episodes.json").write_text("{not json", encoding="utf-8")
        ep, sent = _make(tmp_path)
        _run_episode(ep, [slept(["a"])])
        assert len(eased(sent)) == 1

    def test_only_the_newest_are_kept(self, tmp_path):
        ep, _ = _make(tmp_path)
        for i in range(E.KEEP + 5):
            _run_episode(ep, [slept(["s%d" % i], ts=T0 + i * 1000 + 1)], T0 + i * 1000)
        doc = json.loads((tmp_path / "episodes.json").read_text("utf-8"))
        assert len(doc["closed"]) == E.KEEP
        assert doc["closed"][-1]["slept"] == ["s%d" % (E.KEEP + 4)]


# --------------------------------------------------------------------------- #
# The shield feeds it; its status carries it
# --------------------------------------------------------------------------- #
def test_the_shield_status_carries_the_open_episode(monkeypatch, tmp_path):
    from backend.web.core import memory_shield as shield

    ep, _ = _make(tmp_path)
    monkeypatch.setattr(E, "EPISODES", ep)
    monkeypatch.setattr(E, "_proposals", lambda: [])
    shield.tick(snap={"level": "low", "why": []}, now=T0, episodes=ep)
    ep.on_event(slept(["a", "b"], ts=T0 + 1))
    st = shield.status()["episode"]
    assert st["open"]["slept"] == ["a", "b"]
    assert st["sentence"] == "Memory is tight: put 2 idle sessions to sleep so far."
    assert st["recent"] == []


def test_under_pytest_the_shield_feeds_no_real_collector(tmp_path):
    from backend.web.core import memory_shield as shield

    shield.tick(snap={"level": "critical", "why": []}, now=T0)
    assert E.EPISODES.open is None


# --------------------------------------------------------------------------- #
# Ask me: one card, two one-click answers
# --------------------------------------------------------------------------- #
PROPOSAL = {
    "id": "p1",
    "title": "docs-refresh",
    "device": "mini",
    "label": "mac-mini",
    "reason": "this computer is short on memory; mac-mini has room",
    "at": T0 + 20,
}


def _open_with_proposal(ep):
    ep.observe("low", T0)
    ep.on_event(slept(["a", "b"], ts=T0 + 5))
    ep.on_event(
        _env(
            "placement.move_proposed",
            dict(PROPOSAL),
            ts=T0 + 20,
            session="docs-refresh",
        )
    )


class TestAskCard:
    def test_ask_mode_shows_one_card_with_two_answers(self, tmp_path):
        from backend.web.core import decisions as D

        ep, _ = _make(tmp_path)
        _open_with_proposal(ep)
        cards = ep.cards([PROPOSAL], "ask", now=T0 + 80)
        assert len(cards) == 1
        c = cards[0]
        assert c["kind"] == "memory_move" and c["band"] in D.BANDS
        assert c["headline"] == (
            "Memory is tight: put 2 idle sessions to sleep so far. docs-refresh "
            "can move to mac-mini."
        )
        assert c["yes"]["label"] == "Move it"
        assert c["yes"]["effect"] == "docs-refresh moves to mac-mini at its next pause"
        assert c["no"]["label"] == "Don't move it"
        assert c["no"]["note_required"] is False
        assert D.acts(c, "yes") == [
            {
                "method": "POST",
                "path": "/api/placement/proposals/p1/accept",
                "json": {},
                "if_note": False,
            }
        ]
        assert D.acts(c, "no")[0]["path"] == "/api/placement/proposals/p1/dismiss"
        built = D.build([], [], now=T0 + 80, cards_in=cards)
        assert [x["id"] for x in built] == [c["id"]]
        assert "_acts" not in D.public(built[0])
        # Stable for the life of the ask.
        assert ep.cards([PROPOSAL], "ask", now=T0 + 500)[0]["id"] == c["id"]

    def test_no_card_outside_ask_mode_or_without_a_proposal(self, tmp_path):
        ep, _ = _make(tmp_path)
        assert ep.cards([PROPOSAL], "ask") == []  # no episode open
        _open_with_proposal(ep)
        assert ep.cards([PROPOSAL], "on") == []
        assert ep.cards([PROPOSAL], "off") == []
        assert ep.cards([], "ask") == []  # the proposal was handled elsewhere
        cpu = dict(PROPOSAL, id="p9", reason="this machine is overloaded")
        assert ep.cards([cpu], "ask") == []
        # Memory eased: the card goes.
        ep.observe("ok", T0 + 100)
        ep.observe("ok", T0 + 100 + E.EASE_SECONDS)
        assert ep.cards([PROPOSAL], "ask") == []


@pytest.fixture
def ask_app(monkeypatch, tmp_path):
    """The real app's decisions list and routes, with an open episode, a
    memory proposal in Ask-me mode, and the proposal's accept/dismiss
    faked (nothing moves)."""
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.core import decisions as D
    from backend.web.core import placement_offload as O
    from backend.web.core import placement_store as S

    ep, _ = _make(tmp_path)
    _open_with_proposal(ep)
    monkeypatch.setattr(E, "EPISODES", ep)
    state = {"proposals": [dict(PROPOSAL)], "accepted": [], "dismissed": []}
    monkeypatch.setattr(O, "proposals", lambda: list(state["proposals"]))

    def accept(pid, *, unchecked_ok=False):
        state["accepted"].append(pid)
        state["proposals"] = [p for p in state["proposals"] if p["id"] != pid]
        return {"title": "docs-refresh", "device": "mini", "state": "running"}

    def dismiss(pid):
        state["dismissed"].append(pid)
        state["proposals"] = [p for p in state["proposals"] if p["id"] != pid]
        return True

    monkeypatch.setattr(O, "accept", accept)
    monkeypatch.setattr(O, "dismiss", dismiss)
    real_load = S.load
    monkeypatch.setattr(S, "load", lambda: dict(real_load(), auto_move="ask"))
    monkeypatch.setattr(D, "poke", lambda: None)
    return TestClient(server.app), state, monkeypatch, S, real_load


def _card(client):
    body = client.get("/api/decisions").json()
    return [c for c in body["cards"] if c["kind"] == "memory_move"]


def test_the_card_is_in_get_decisions_in_ask_mode(ask_app):
    client, _state, mp, S, real_load = ask_app
    got = _card(client)
    assert len(got) == 1 and got[0]["yes"]["label"] == "Move it"
    assert "_acts" not in got[0]
    mp.setattr(S, "load", lambda: dict(real_load(), auto_move="on"))
    assert _card(client) == []


def test_move_it_accepts_the_proposal(ask_app):
    client, state, *_ = ask_app
    cid = _card(client)[0]["id"]
    r = client.post("/api/decisions/%s/yes" % cid, json={})
    assert r.status_code == 200, r.text
    assert r.json()["effect"] == "docs-refresh moves to mac-mini at its next pause"
    assert state["accepted"] == ["p1"] and state["dismissed"] == []
    assert _card(client) == []  # answered: the card is gone


def test_dont_move_it_dismisses_the_proposal(ask_app):
    client, state, *_ = ask_app
    cid = _card(client)[0]["id"]
    r = client.post("/api/decisions/%s/no" % cid, json={})
    assert r.status_code == 200, r.text
    assert state["dismissed"] == ["p1"] and state["accepted"] == []
    assert _card(client) == []
    # Answered once: the same card can't be answered again.
    assert client.post("/api/decisions/%s/no" % cid, json={}).status_code == 404
