"""The app channel's rules (addons/notify_app's module docs), one by one.

The reproductions of the third independent read (N1 to N8) are here, each
against the rule that decides it. No network, no real settings or home: the
relay is scripted (tests/unit/push_sender_kit.py), the card list is given.
"""

from __future__ import annotations

import json

import pytest

from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import phone_follow as PF
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps

from . import push_sender_kit as kit
from .test_decisions import _row
from .test_push_channel import Rig, card


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    """Own phone files and own settings.json: nothing real is read or written."""
    from backend.config import settings as ST

    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    ST.invalidate()
    ps.SWITCH.forget()
    yield tmp_path
    ST.invalidate()
    ps.SWITCH.forget()


def _ids(rig):
    return [(m["kind"], m["card"]["id"], bool(m.get("quiet"))) for _, m in rig.sent()]


def _gone(rig):
    """The list lacks it for two looks, CLEAR_AFTER_S apart (rule 4)."""
    rig.look(settle=False)
    rig.mono.t += NA.CLEAR_AFTER_S
    rig.look(settle=False)


# --- rule 2 (N1): backlog by time --------------------------------------------------


def test_a_card_that_opens_just_after_switching_on_is_pushed():
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    rig.channel.look()  # the switch is seen off
    rig.sender.clock.advance(30)
    rig.switch.on = True
    on = rig.sender.clock()
    rig.sender.clock.advance(20)
    c = card(1, since=on + 20)  # opened 20 s after on: its event is the first look
    rig.cards = [c]
    rig.channel.on_event({})
    assert rig.sender.wait_idle()
    rig.mono.t += NA.SETTLE_S
    rig.look(settle=False)
    assert _ids(rig) == [("k-permission", CA.answer_id(c), False)]


@pytest.mark.parametrize("why", ["settling", "viewed", "source"])
def test_a_card_that_waited_while_on_is_still_owed_after_off_and_on(why):
    """Found by the random test: a card opened while on, still waiting when
    the switch went off, is no backlog when it goes on again (rule 1)."""
    rig = Rig(phones=("p1",))
    rig.look()  # seen on
    rig.sender.clock.advance(10)
    c = card(1, since=rig.sender.clock())
    rig.cards = [c]
    if why == "viewed":
        rig.quiet.looking = {"api"}
    if why == "source":
        rig.gaps = ["waiting"]
        rig.cards = []
    rig.look(settle=why != "settling")
    assert rig.sent() == []
    rig.sender.clock.advance(10)
    rig.switch.on = False
    rig.look()
    rig.sender.clock.advance(60)
    rig.switch.on = True
    rig.quiet.looking, rig.gaps, rig.cards = set(), [], [c]
    rig.look()
    assert [a for k, a, _q in _ids(rig) if k == "k-permission"] == [CA.answer_id(c)]


def test_a_look_follows_switching_on_at_once(monkeypatch):
    rig = Rig(phones=("p1",))
    looks = []
    rig.channel.look = lambda cards=None: looks.append(1)
    monkeypatch.setattr(ps, "ON_SWITCH", [])
    rig.channel.watch()
    try:
        ps._switch_changed()
        assert rig.sender.wait_idle() and looks == [1]
    finally:
        rig.channel.unwatch()
    assert ps.ON_SWITCH == [] and rig.channel.answered not in CA.ON_ANSWERED


# --- rule 3 and 4 (N2): a card that leaves for a moment ------------------------------


def test_a_card_missing_from_one_look_is_neither_cleared_nor_pushed_again():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []
    rig.look(settle=False)  # one unparsed read, say
    rig.mono.t += 60
    rig.cards = [c]
    rig.look()
    assert rig.sent() == [] and pp.get("p1").clears == {}


def _real(prompt):
    """The real build(): one card per session, so a prompt hides a review."""
    row = _row("api", activity="clarify" if prompt else "idle", activity_since=50.0)
    review = {
        "id": "c1",
        "session": "api",
        "finished_at": 10.0,
        "summary": "Did it",
        "live": True,
        "verdict": {"state": "open"},
    }
    waiting = []
    if prompt:
        dialog = {
            "kind": "dialog",
            "parsed": True,
            "id": "d1",
            "question": "Run npm test?",
            "command": "npm test",
            "options": [
                {"key": "1", "keys": ["1"], "label": "Yes", "kind": "yes"},
                {"key": "2", "keys": ["2"], "label": "No", "kind": "no"},
            ],
        }
        row["asking"] = {
            "kind": "dialog",
            "ts": 50.0,
            "seq": 7,
            "dialog": dialog,
            "text": "Run npm test?",
        }
        waiting = [{"kind": "prompt", "title": "api", "since": 50.0}]
    return D.build([row], waiting, now=100.0, reviews=[review])


def test_a_review_hidden_by_a_prompt_comes_back_to_the_phone_quietly():
    rig = Rig(phones=("p1",))
    rig.cards = _real(False)
    review = CA.answer_id(rig.cards[0])
    rig.look()
    assert _ids(rig) == [("k-review", review, False)]
    rig.mono.t += 60
    rig.cards = _real(True)  # the same session asks: the list shows the prompt
    perm = CA.answer_id(rig.cards[0])
    rig.look()
    assert sorted(_ids(rig)) == [
        ("clear", review, False),
        ("k-permission", perm, False),
    ]
    rig.mono.t += 60
    rig.cards = _real(False)  # answered: the review is back, unchanged
    rig.look()
    assert sorted(_ids(rig)) == [("clear", perm, False), ("k-review", review, True)]
    for _ in range(10):
        rig.mono.t += 60
        rig.look()
    assert rig.sent() == []


def test_a_flapping_card_comes_back_at_most_three_times_an_hour():
    rig = Rig(phones=("p1",))
    c = card(1)
    aid = CA.answer_id(c)
    rig.cards = [c]
    rig.look()
    assert _ids(rig) == [("k-permission", aid, False)]
    pushes = []
    for _ in range(5):
        rig.cards = []
        _gone(rig)
        rig.cards = [c]
        rig.look()
        pushes.append([q for k, a, q in _ids(rig) if k == "k-permission"])
        rig.mono.t += 60
        rig.sender.clock.advance(70)
    assert pushes == [[True], [True], [True], [], []]
    rig.sender.clock.advance(3600)
    rig.look()
    assert _ids(rig) == [("k-permission", aid, True)]  # the hour passed: it goes


def test_a_card_answered_from_the_phone_is_cleared_at_the_first_look_it_misses():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.channel.answered(CA.answer_id(c))
    assert rig.sender.wait_idle()
    rig.sent()  # the look the answer asked for found it still listed: nothing
    rig.cards = []
    rig.look(settle=False)
    assert _ids(rig) == [("clear", CA.answer_id(c), False)]


def test_a_card_still_listed_is_never_cleared_even_when_answered():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.channel.answered(CA.answer_id(c))
    for _ in range(5):
        rig.mono.t += 30
        rig.look()
    assert rig.sent() == []


def test_the_phone_route_tells_the_channel_what_was_answered(monkeypatch):
    import asyncio

    from backend.web.routes import decisions as R

    got = []
    monkeypatch.setattr(CA, "ON_ANSWERED", [got.append])

    async def carry_out(request, cid, op, payload, *, find, vet):
        return 200, {"ok": True, "effect": "done"}

    monkeypatch.setattr(R, "carry_out", carry_out)
    status, _ = asyncio.run(CA.answer(None, "permission-1.abcd0123", "k-x", "yes"))
    assert status == 200 and got == ["permission-1.abcd0123"]


# --- rule 5 (N3): gaps per source ---------------------------------------------------------


def test_a_source_that_keeps_failing_never_stops_the_channel():
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    rig.look()
    rig.sender.clock.advance(30)
    rig.switch.on = True
    rig.gaps = ["overlap"]  # fails for the next three hours
    pushed = 0
    for i in range(20):
        rig.cards.append(card(i, title="s%d" % i, since=rig.sender.clock()))
        rig.look()
        pushed += len([1 for k, _a, _q in _ids(rig) if k == "k-permission"])
        rig.mono.t += 600
        rig.sender.clock.advance(600)
    assert pushed == 20


def test_after_its_first_minutes_a_failing_source_holds_back_only_its_own_kinds():
    rig = Rig(phones=("p1",))
    rig.gaps = ["overlap"]
    kinds = []
    for i in range(80):
        rig.cards = [card(i, title="s%d" % i)]  # each answered before the next
        rig.look()
        kinds += [k for k, _a, _q in _ids(rig)]
        rig.mono.t += 600
    assert kinds.count("k-permission") == 80
    assert kinds.count("clear") == 79  # the first one's came due while young
    assert len(pp.get("p1").cards) == 1


def test_a_young_gap_holds_back_every_clear_but_no_new_card():
    rig = Rig(phones=("p1",))
    a = card(1)
    rig.cards = [a]
    rig.look()
    rig.sent()
    rig.gaps = ["autopilot"]  # makes no card: holds only for its first minutes
    rig.mono.t += NA.LOUD_EVERY
    b = card(2, title="web")
    rig.cards = [b]
    rig.look()
    assert _ids(rig) == [("k-permission", CA.answer_id(b), False)]
    rig.mono.t += NA.GAP_GRACE_S
    rig.look()
    assert _ids(rig) == [("clear", CA.answer_id(a), False)]


def test_full_counts_only_the_cards_still_listed():
    rig = Rig(phones=("p1",))
    rig.gaps = ["waiting"]  # the permissions' source: their clears wait
    rig.cards = [card(i, title="s%d" % i) for i in range(pp.MAX_CARDS)]
    rig.look()
    assert len(rig.sent()) == pp.MAX_CARDS
    rig.mono.t += NA.LOUD_EVERY
    rig.cards = [card(999, title="new")]  # all answered; the clears can't go
    rig.look()
    assert _ids(rig) == [("k-permission", CA.answer_id(card(999, title="new")), False)]


# --- rule 6 (N4, N7): marks about the switch ---------------------------------------------


def test_a_server_without_the_relay_address_marks_nothing_for_the_one_with_it():
    holder, other = ps.Lease(), ps.Lease()
    rig = Rig(phones=("p1",))
    rig.sender._lease = holder.held
    blind = kit.sender(rig.script, switch=kit.Switch(True, ""), lease=other.held)
    ch = NA.AppChannel(
        blind,
        cards=lambda: ([], []),
        quiet=rig.quiet,
        computer=lambda: "x",
        answer_only=lambda pid: False,
        monotonic=rig.mono,
    )
    try:
        rig.sender.tick()
        assert rig.sender.wait_idle()
        rig.sent()  # the first proof
        pushes = 0
        for i in range(10):
            blind.tick()
            ch.look()
            assert blind.wait_idle()
            rig.sender.tick()
            rig.cards.append(card(i, title="s%d" % i, since=rig.sender.clock()))
            rig.look()
            got = _ids(rig)
            pushes += len([1 for k, _a, _q in got if k == "k-permission"])
            assert not [1 for k, _a, _q in got if k == "clear"]  # no new proof
            rig.mono.t += 60
            rig.sender.clock.advance(60)
        assert pushes == 10
        rec = pp.get("p1")
        assert rec.off_seen is False and rec.windows == []
    finally:
        holder.release()
        other.release()


def test_settings_that_cant_be_parsed_for_one_look_lose_no_card(monkeypatch):
    from backend.config import settings as ST

    path = ST.settings_path()
    good = json.dumps(
        {"notifications": {"app_push": True, "app_push_relay": kit.RELAY}}
    )
    path.write_text(good)
    ST.invalidate()
    ps.SWITCH.forget()
    try:
        rig = Rig(phones=("p1",))
        rig.sender._switch = None  # the real switch, over the scratch settings
        rig.quiet.desktop = True
        c = card(1)
        rig.cards = [c]
        rig.look()
        assert rig.sender.is_on()
        path.write_text("{")
        rig.channel.look()
        assert not rig.sender.is_on()
        rec = pp.get("p1")
        assert rec.off_seen is False and rec.windows == []  # nothing marked
        path.write_text(good)
        rig.quiet.desktop = False
        rig.mono.t += 60
        rig.look(settle=False)
        assert _ids(rig) == [("k-permission", CA.answer_id(c), False)]
    finally:
        ps.SWITCH.forget()
        ST.invalidate()


# --- rule 7 (N5): a follow stopped without the lease ------------------------------------------


def test_a_follow_stopped_by_the_server_without_the_lease_is_ended_by_the_holder():
    from .test_phone_follow import Rig as FollowRig

    holder, other = ps.Lease(), ps.Lease()
    rig = FollowRig()
    rig.sender._lease = holder.held
    try:
        assert rig.follows.follow("p1", "api", True)[0] == 200
        rig.sent()
        blind = kit.sender(rig.script, switch=rig.switch, lease=other.held)
        f2 = PF.Follows(
            blind,
            rows=lambda: list(rig.rows),
            published=lambda: True,
            computer=lambda: "x",
            monotonic=rig.mono,
            live=lambda: None,
            resolve=lambda t: t,
        )
        assert f2.follow("p1", "api", False)[0] == 200
        assert blind.wait_idle()
        (f,) = pp.get("p1").follows.values()
        assert f["end"] == "0"  # owed, on disk, for the holder
        assert rig.sent() == []
        rig.mono.t += 60
        rig.look()
        assert [b["event"] for b, _s, _a in rig.sent()] == ["end"]
        assert pp.get("p1").follows == {}
    finally:
        holder.release()
        other.release()


# --- rule 8 (N8): the sound of a burst -----------------------------------------------------


def test_a_burst_whose_first_push_fails_still_has_its_sound():
    rig = Rig(phones=("p1",))
    rig.script.answers = [503]
    rig.cards = [card(i, title="s%d" % i) for i in range(4)]
    rig.look()
    assert [q for _k, _a, q in _ids(rig)] == [False, False, True, True]


def test_the_sound_comes_back_after_loud_every():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    rig.look()
    rig.sent()
    rig.mono.t += NA.LOUD_EVERY
    rig.cards.append(card(2, title="web"))
    rig.look()
    assert [q for _k, _a, q in _ids(rig)] == [False]


@pytest.mark.parametrize("n", [1, 3])
def test_a_restart_keeps_a_card_on_the_phone_once(n):
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    for _ in range(n):
        pp._CACHE.update({"path": None, "sig": None, "phones": {}})
        rig.channel = rig.new_channel()
        rig.look()
    assert rig.sent() == []


def test_a_card_back_before_its_clear_went_is_on_the_phone_again_with_no_call():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    pp.update("p1", lambda r: setattr(r, "quiet_until", rig.sender.clock() + 900))
    rig.cards = []
    rig.look()  # gone: its clear is owed, but the relay asked for a pause
    assert rig.sent() == [] and pp.get("p1").clears == {CA.answer_id(c): 0}
    rig.sender.clock.advance(901)
    rig.cards = [c]  # back before the clear went: the phone still shows it
    rig.look()
    assert rig.sent() == []
    rec = pp.get("p1")
    assert rec.clears == {} and rec.cards == {c["id"]: CA.answer_id(c)}
