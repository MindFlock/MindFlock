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
    # The process's own sender (a sign-out makes it) is a server more, which
    # would take the lease when the switch changes: none from an earlier
    # test, and none left for the next.
    monkeypatch.setattr(ps, "_SENDER", None)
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


_LATE = dict(
    pr_checks=dict(
        merge_state={
            "checks": "failed",
            "number": 7,
            "head": "abc",
            "url": "https://x/pull/7",
        },
        pr_url="https://x/pull/7",
    ),
    branch_moved=dict(behind=2, branch="feat"),
    budget=dict(budget={"locked": True, "cost": 5, "limit": 5}),
    ready_for_pr=dict(stage="pushed"),
)


@pytest.mark.parametrize("kind", sorted(_LATE))
def test_a_card_first_listed_after_on_goes_whatever_its_since(kind):
    """F1: for these kinds ``since`` is when the agent went idle, not when
    the card opened: off overnight, on in the morning, the card that opens
    an hour later goes (real build())."""
    rig = Rig(phones=("p1",))
    idle_since = rig.sender.clock() - 3600  # idle since the middle of the night
    rig.switch.on = False
    rig.cards = D.build(
        [_row("api", activity="idle", activity_since=idle_since)],
        [],
        now=idle_since + 3700,
    )
    rig.look()
    rig.switch.on = True
    rig.look()
    assert rig.sent() == [] and rig.cards == []
    row = _row("api", activity="idle", activity_since=idle_since, **_LATE[kind])
    rig.cards = D.build([row], [], now=idle_since + 3700)
    assert [c["kind"] for c in rig.cards] == [kind] and rig.cards[0]["since"]
    assert rig.cards[0]["since"] <= idle_since
    rig.look()
    assert [a for k, a, _q in _ids(rig) if k != "clear"] == [CA.answer_id(rig.cards[0])]


def test_a_card_first_listed_while_off_is_never_pushed_whatever_its_since():
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    c = card(1, since=rig.sender.clock() + 3600)  # a since after the switch-on
    rig.cards = [c]
    rig.look()
    rig.switch.on = True
    for _ in range(5):
        rig.mono.t += 600
        rig.look()
    assert rig.sent() == []


def test_a_card_on_the_phone_stamped_anew_by_a_restart_while_off_stays_on_it():
    """A restart while off stamps the card the phone shows under a new id:
    it is the question the phone has, not backlog. On again, the phone
    keeps it (under its new id)."""
    rig = Rig(phones=("p1",))
    a = card(1, since=100.0)
    rig.cards = [a]
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(a)]
    rig.switch.on = False
    rig.look()
    rig.channel = rig.new_channel()  # the restart
    a2 = card(1, since=200.0)  # the same card, its since stamped anew
    rig.cards = [a2]
    rig.look()
    assert pp.get("p1").backlog == {}
    rig.switch.on = True
    rig.look()
    rig.mono.t += 60
    rig.look()
    got = {(m["kind"], m["card"]["id"]) for _, m in rig.sent()}
    assert ("k-permission", CA.answer_id(a2)) in got


def test_the_same_question_asked_again_while_on_after_a_backlog_card_goes():
    """One process: a backlog card answered at the desk, the same question
    asked again a second later while on: a new card, pushed (never taken
    for the backlog card under a new id)."""
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    b = card(1, since=100.0)
    rig.cards = [b]
    rig.look()
    rig.switch.on = True
    rig.look()
    assert rig.sent() == []
    b2 = card(1, since=101.0)  # asked again: same question, new since
    rig.cards = [b2]
    rig.look(settle=False)
    rig.mono.t += 60
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent() if m["kind"] != "clear"] == [
        CA.answer_id(b2)
    ]


def test_asked_again_while_off_then_a_restart_keeps_the_newest_place():
    """Listed while on (seen), asked again while off (backlog), then a
    restart stamps it anew: the restamp takes the newest note, backlog."""
    rig = Rig(phones=("p1",))
    rig.cards = [card(1, since=100.0)]
    rig.look()
    rig.sent()
    rig.switch.on = False
    rig.cards = [card(1, since=200.0)]  # asked again, while off
    rig.look(settle=False)  # (the first one not surely gone yet)
    rig.channel = rig.new_channel()  # the restart
    c = card(1, since=300.0)
    rig.cards = [c]
    rig.look(settle=False)
    assert CA.answer_id(c) in pp.get("p1").backlog
    rig.switch.on = True
    rig.mono.t += 600
    rig.look()
    assert [m for _, m in rig.sent() if m["kind"] != "clear"] == []


def test_a_wall_clock_set_back_never_holds_a_return():
    """Leaves stamped "in the future" (the wall clock was set back since)
    hold no return back: a card that flapped its three returns an hour
    comes back at once once the clock went back two hours."""
    rig = Rig(phones=("p1",))
    c = card(1)
    for _ in range(NA.RETURNS_PER_HOUR + 1):
        rig.cards = [c]
        rig.look()
        rig.cards = []
        rig.look()
        rig.mono.t += 60
        rig.sender.clock.advance(60)
    rig.sent()
    rig.cards = [c]
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == []  # held: 4 leaves an hour
    rig.sender.clock.advance(-7200)
    rig.mono.t += 60
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(c)]


def test_a_switch_off_during_a_batch_loses_none_of_it():
    """F3: a push that left no request (the switch went off under it) is
    not recorded as tried: all ten go once the switch is on again."""
    rig = Rig(phones=("p1",))
    real, n = rig.script, [0]

    def post(url, headers, body):
        n[0] += 1
        if n[0] == 1:
            rig.switch.on = False
        return real(url, headers, body)

    rig.sender._post = post
    rig.cards = [card(i, title="s%d" % i) for i in range(10)]
    rig.look()
    assert len(_ids(rig)) == 1
    assert len(pp.get("p1").cards) == 1  # the nine never sent are not recorded
    rig.mono.t += 3
    rig.switch.on = True
    rig.look()
    got = [a for k, a, _q in _ids(rig) if k != "clear"]
    assert sorted(got) == sorted(CA.answer_id(c) for c in rig.cards[1:])
    rig.mono.t += 600
    rig.look()
    assert rig.sent() == []


@pytest.mark.parametrize("what", ["paired", "pause", "held"])
def test_a_push_with_no_request_is_tried_again_unless_the_contract_drops_it(what):
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    real = rig.sender._paired
    if what == "paired":
        rig.sender._paired = lambda: None  # phones.json can't be read once
    elif what == "pause":
        pp.update("p1", lambda r: setattr(r, "quiet_until", rig.sender.clock() + 60))
    else:
        pp.update("p1", lambda r: setattr(r, "gone", True))
    rig.look()
    assert rig.script.requests == []
    rig.sender._paired = real
    rig.sender.clock.advance(61)
    pp.update("p1", lambda r: setattr(r, "gone", False))
    for _ in range(3):
        rig.mono.t += NA.RECHECK_S
        rig.look(settle=False)
    got = [a for k, a, _q in _ids(rig) if k != "clear"]
    assert got == ([CA.answer_id(c)] if what == "paired" else [])  # §4, §4.6


def test_one_failed_read_of_settings_right_after_a_save_heals_at_the_next_recheck(
    monkeypatch,
):
    """F4: the read that failed is read again at each recheck, not kept
    until the next save."""
    from backend.config import settings as ST

    path = ST.settings_path()
    doc = {"notifications": {"app_push": True, "app_push_relay": kit.RELAY}}
    path.write_text(json.dumps(doc))
    ST.invalidate()
    ps.SWITCH.forget()
    assert ps.switch_on()
    real, n = ST.load_settings_strict, [0]

    def once():
        n[0] += 1
        if n[0] == 1:
            raise ST.SettingsUnreadable("EMFILE")
        return real()

    monkeypatch.setattr(ST, "load_settings_strict", once)
    doc["x"] = 1
    path.write_text(json.dumps(doc))  # a save, and its first read fails
    assert ps.SWITCH.read(fresh=True)[1:] == ("", ps.UNREADABLE)
    assert ps.SWITCH.read(fresh=True) == (True, kit.RELAY, "")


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
        assert rec.off_seen is False and rec.backlog == {}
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
        assert rec.off_seen is False and rec.backlog == {}  # nothing marked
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


# --- a turn of the agent is not a new question --------------------------------------


_STAYS_LISTED = {
    "budget": {"budget": {"locked": True, "cost": 12.0, "limit": 10.0}},
    "branch_moved": {"branch": "me/api", "behind": 3},
    "pr_checks": {"merge_state": {"checks": "failed", "number": 7, "head": "abc"}},
    "checks": {"stage": "interrupt", "failed_step": "ruff", "failed_at": 1000.0},
}


@pytest.mark.parametrize("kind", sorted(_STAYS_LISTED))
def test_a_card_that_stays_while_the_agent_works_rings_once(kind):
    """These cards stay listed while the agent works. Its start and its stop
    move ``activity_since``, not the question: one push, no clear, and an off
    period with a turn in it takes nothing off the phone."""
    rig = Rig(phones=("p1",))
    now = rig.sender.clock()

    def built(i):
        row = _row(
            "api",
            activity="working" if i % 2 else "idle",
            activity_since=now + i,
            **_STAYS_LISTED[kind],
        )
        (c,) = [c for c in D.build([row], [], now=now) if c["kind"] == kind]
        return c

    first = built(0)
    rig.cards = [first]
    rig.look()
    assert [m["kind"] for _, m in rig.sent()] == [CA.relay_kind(first)]
    for i in range(1, 11):
        rig.switch.on = i not in (5, 6)
        rig.mono.t += 60
        rig.cards = [built(i)]
        rig.look()
        assert CA.answer_id(rig.cards[0]) == CA.answer_id(first)
    assert rig.sent() == []
    assert list(pp.get("p1").cards.values()) == [CA.answer_id(first)]


def _spent(cost):
    row = _row("api", budget={"locked": True, "cost": cost, "limit": 5.0})
    return D.build([row], [], now=1000.0)[0]


def _helper(minutes, mb):
    """The real words of a helper that is over its allowance during a call."""
    from backend.web.core import self_watch as SW

    c = {"id": "mcp", "kind": "mcp", "label": "The MCP bridge", "mb": mb}
    c.update(budget_mb=512, why="holding %d MB" % mb)
    ask = SW._busy_ask(c, 900.0)
    ask["reason"] += " (running for %d min)" % minutes
    w = {
        "kind": "helper",
        "key": ask["key"],
        "since": ask["since"],
        "reason": ask["reason"],
        "helper": ask,
        "actions": ask["actions"],
    }
    return D._helper_card(D._Ctx({}, {}, {}, "plain", 1000.0), w)


def _move(slept):
    c = card(9, kind="memory_move", since=900.0)
    return dict(c, headline="Memory is tight: put %d to sleep so far." % slept)


@pytest.mark.parametrize(
    "built",
    [
        lambda i: _spent(5.10 + i * 0.05),
        lambda i: _helper(i, 900 + i),
        lambda i: _move(i),
    ],
    ids=["budget", "memory", "memory_move"],
)
def test_a_number_that_counts_in_the_headline_is_no_new_question(built):
    rig = Rig(phones=("p1",))
    rig.cards = [built(0)]
    rig.look()
    assert len(rig.sent()) == 1
    for i in range(1, 7):
        rig.mono.t += 60
        rig.cards = [built(i)]
        assert rig.cards[0]["headline"] != built(0)["headline"]
        rig.look()
    assert rig.sent() == []


def test_a_budget_whose_yes_names_a_new_limit_is_replaced_without_a_sound():
    """Yes never approves more than the phone showed: past the next half
    dollar the note is replaced, quietly, and the old Yes answers nothing."""
    rig = Rig(phones=("p1",))
    rig.cards = [_spent(5.2)]
    rig.look()
    old = CA.answer_id(rig.cards[0])
    ((_, first),) = rig.sent()
    assert not first.get("quiet")
    for cost in (6.2, 7.2, 8.2):
        rig.mono.t += 3600
        rig.cards = [_spent(cost)]
        rig.look()
        rig.mono.t += 3600
        rig.look()
        new = CA.answer_id(rig.cards[0])
        assert new != old
        pushed = [m for _, m in rig.sent() if m["kind"] != "clear"]
        assert [(m["card"]["id"], m.get("quiet")) for m in pushed] == [(new, True)]


# The same fault at its source: each card built twice and more from its real
# store, with only times, costs and counts moved on.


def _rings(steps):
    """Every push a phone gets while ``steps`` (functions giving the card
    list) follow each other a minute apart."""
    rig = Rig(phones=("p1",))
    out = []
    for step in steps:
        rig.mono.t += 60
        rig.cards = step()
        assert rig.cards
        rig.look()
        out += [m for _, m in rig.sent()]
    return out


def test_a_team_run_at_its_budget_rings_once_while_its_workers_finish(
    tmp_path, monkeypatch
):
    from backend.web.core import outbox, team_runs

    monkeypatch.setattr(team_runs, "runs_dir", lambda: str(tmp_path / "runs"))
    task = {"id": "t1", "title": "w1", "text": "x", "kind": "text"}
    run = team_runs.create(
        {
            "name": "big run",
            "budget_usd": 5.0,
            "paused": True,
            "pause_reason": "budget",
            "tasks": [dict(task, state="working", cost_usd=5.01)],
        },
        now=1000.0,
    )

    def step(cost):
        def cards():
            with team_runs.edit(run["id"]) as r:
                r["tasks"][0]["cost_usd"] = cost
            got = outbox.build(
                [], [team_runs.load(run["id"])], {}, now=2000.0, today_start=0.0
            )
            return D.build([], got["groups"]["waiting"], now=2000.0)

        return cards

    assert len(_rings([step(5.1 + i / 10) for i in range(5)])) == 1
    # Raised, then at its budget again: a new question.
    before = team_runs.load(run["id"])
    with team_runs.edit(run["id"]) as r:
        r["paused"] = False
    with team_runs.edit(run["id"]) as r:
        r["paused"] = True
    after = team_runs.load(run["id"])
    assert after["asked_at"] > before["asked_at"]


def test_a_run_saved_before_the_ask_was_dated_keeps_its_time(tmp_path, monkeypatch):
    from backend.web.core import team_runs

    monkeypatch.setattr(team_runs, "runs_dir", lambda: str(tmp_path / "runs"))
    run = team_runs.create({"name": "r", "paused": True}, now=1000.0)
    path = tmp_path / "runs" / (run["id"] + ".json")
    old = json.loads(path.read_text())
    del old["ask_mark"], old["asked_at"]
    path.write_text(json.dumps(dict(old, rev=4)))
    shown = team_runs.asked_since(team_runs.load(run["id"]))
    assert shown == 1000.0
    team_runs.save(team_runs.load(run["id"]), now=9000.0)
    assert team_runs.asked_since(team_runs.load(run["id"])) == shown


def test_an_agent_that_tries_one_file_again_and_again_asks_once():
    from backend.web.core import red_zone_monitor as rzm

    ss: dict = {}

    def step(at):
        def cards():
            deny = {"path": "src/db.py", "reason": "r"}
            rzm._note_scope_request(ss, deny, at, at)
            zone = {"mode": "green", "scope_requests": list(ss["scope_reqs"].values())}
            return D.build([_row("api", redzone=zone)], [], now=at)

        return cards

    assert len(_rings([step(1000.0 + 300 * i) for i in range(12)])) == 1
    # Still wanted an hour after the first try: asked anew, so a No does not
    # hide it for as long as the agent goes on trying.
    again = 1000.0 + rzm.SCOPE_SAME_ASK_S
    assert len(_rings([step(again)])) == 1
    assert ss["scope_reqs"]["src/db.py"]["ts"] == again


def test_a_verify_does_not_ring_as_its_steps_are_ticked():
    def step(left, state="needs_you"):
        steps = [{"id": "s%d" % i, "text": "try %d" % i} for i in range(left)]
        v = {"plan": "pl", "state": state, "at": 900.0, "human_steps": steps}
        v["detail"] = "%d steps need you" % left
        return lambda: D.build([_row("api", verify=v)], [], now=1000.0)

    assert len(_rings([step(4), step(3), step(2)])) == 1
    # One that failed for another reason is news.
    assert len(_rings([step(4, "failed"), step(3, "failed")])) > 1


def test_an_account_reset_said_another_way_makes_no_second_sound():
    a = card(1, kind="account_switch")
    b = dict(a, no=dict(a["no"], effect="Waits until 3:00 am"))
    got = _rings([lambda: [a], lambda: [b]])
    assert [bool(m.get("quiet")) for m in got if m["kind"] != "clear"] == [False, True]


def test_a_helper_over_again_after_a_restart_rings():
    """Off the phone for a while, then asked again with a new time: a new
    question, with its sound."""
    rig = Rig(phones=("p1",))
    a = card(1, kind="memory", since=1.0)
    rig.cards = [a]
    rig.look()
    rig.cards = []
    _gone(rig)
    rig.sent()
    rig.sender.clock.advance(1800)
    rig.mono.t += 1800
    rig.cards = [dict(a, since=1700.0)]
    rig.look()
    assert [bool(m.get("quiet")) for _, m in rig.sent()] == [False]


def test_switched_on_while_the_list_is_read_loses_no_card():
    """A card in a list that was still being read when the switch went on is
    not from before it."""
    rig = Rig(phones=("p1",))
    rig.switch.on = False
    c = card(1)

    def reading():
        rig.switch.on = True
        return [c], []

    rig.channel._cards = reading
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(c)]


def test_the_yes_button_never_loses_how_far_the_work_goes():
    from backend.web.core import carry

    for word in ("Looks good", "Looks great", "Ship it"):
        for failed in (False, True):
            for far, steps in carry.FAR_WORDS.items():
                label = carry.label(far, word, failed)
                c = dict(card(1, kind="review"), yes={"label": label, "op": "yes"})
                shown = NA._yes_label(c)
                assert len(shown) <= NA.YES_MAX and "…" not in shown, label
                assert shown.endswith(steps.rsplit(", ", 1)[-1]), label
    # Another card's own words are cut as before.
    c = dict(card(1), yes={"label": "Run: " + "a, " * 30, "op": "yes"})
    assert NA._yes_label(c).endswith("…")
