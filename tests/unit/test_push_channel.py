"""The ``app`` notify channel: which cards are pushed to the iPhone app, and when (T-153 H).

addons/notify_app.py ``AppChannel`` over a scripted relay transport, a
scratch push store and a fake clock: one push per card per phone, the note's
contents (opened as the phone opens it), the settle time, clears, a restart,
the delivery switches, a burst, the rules' ``app`` switches, the relay
switch. No network, no real settings, no real home.
"""

from __future__ import annotations

import json

import pytest

from backend.config import settings as settings_store
from backend.web.addons import notify
from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from tests.unit.test_decisions import _seven

from . import push_sender_kit as kit


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PHONES_FILE", str(tmp_path / "phones.json"))
    monkeypatch.delenv("MINDFLOCK_PHONE_PUSH_FILE", raising=False)
    monkeypatch.delenv(ps.ENV_RELAY, raising=False)
    monkeypatch.setattr(pp, "_CACHE", {"path": None, "sig": None, "phones": {}})
    settings_store.invalidate()
    ps.SWITCH.forget()
    yield tmp_path


class Mono:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class Quiet:
    """The delivery switches, set by the test."""

    def __init__(self) -> None:
        self.looking: set = set()
        self.desktop = False
        self.off_rules: set = set()
        self.max_hold = 3600.0

    def viewing(self, session, now):
        return session in self.looking

    def away_hold(self, now):
        return self.desktop

    def rule_on(self, rule):
        return rule not in self.off_rules

    def hold_max(self):
        return self.max_hold


class Rig:
    """Two phones with keys, a scripted relay, a channel over ``cards``."""

    def __init__(self, phones=("p1", "p2"), answer_only=()):
        self.script = kit.Script()
        self.switch = kit.Switch()
        self.sender = kit.sender(self.script, switch=self.switch)
        self.keys = {pid: kit.pair(pid)[1] for pid in phones}
        self.cards: list = []
        self.gaps: list = []  # the parts of the list that could not be read
        self.quiet = Quiet()
        self.mono = Mono()
        self.answer_only = set(answer_only)
        self.looked = 0
        self.channel = self.new_channel()

    def new_channel(self):
        def cards():
            self.looked += 1
            return list(self.cards), list(self.gaps)

        return NA.AppChannel(
            self.sender,
            cards=cards,
            quiet=self.quiet,
            computer=lambda: "studio-laptop",
            answer_only=lambda pid: pid in self.answer_only,
            monotonic=self.mono,
        )

    def look(self, settle=True):
        if settle:
            self.channel.look()
            self.mono.t += NA.SETTLE_S
        n = self.channel.look()
        assert self.sender.wait_idle()
        return n

    def sent(self):
        """[(phone id, opened note)] of every /v1/send, then forgotten."""
        out = []
        tokens = {k.sender_token: pid for pid, k in self.keys.items()}
        for url, headers, body in self.script.requests:
            if not url.endswith("/v1/send"):
                continue
            pid = tokens[headers["Authorization"].split()[-1]]
            out.append((pid, kit.opened(self.keys[pid], body)))
        self.script.requests.clear()
        return out


def card(i, kind="permission", title="api", headline="Run the tests?", since=1.0):
    return {
        "id": "%s-%012x" % (kind, i),
        "kind": kind,
        "band": "blocked",
        "session": {"title": title} if title else None,
        "subject": title or "MindFlock",
        "since": since,
        "headline": headline,
        "look_at": None,
        "yes": {"label": "Sure", "op": "yes", "effect": "e"},
        "no": {"label": "No thanks…", "op": "no", "effect": "n", "note_required": True},
        "extras": [],
        "_acts": {
            "yes": [{"method": "POST", "path": "/y"}],
            "no": [{"method": "POST", "path": "/n"}],
        },
    }


# --- which rule governs a kind ------------------------------------------------------


def test_every_pushed_kind_names_its_rule_and_every_rule_is_real():
    assert set(NA.RULE_OF) == set(CA.RELAY_KIND)
    ids = {r["id"] for r in notify.NOTIFY_RULES}
    named = {r for r in NA.RULE_OF.values() if r is not None}
    assert named <= ids, named - ids
    uncovered = {k for k, r in NA.RULE_OF.items() if r is None}
    assert uncovered == {
        "setup",
        "ship",
        "finished",
        "ready_for_pr",
        "branch_moved",
        "checks",
        "pr_checks",
        "share_history",
        "memory_move",
        "device_takes",
        "finish_line",
    }


def test_the_app_is_a_channel_of_every_rule():
    assert "app" in notify.CHANNELS
    rules = notify._rules_with_state()
    assert all(isinstance(r["app"], bool) for r in rules)


# --- one push per card per phone ----------------------------------------------------------


def test_a_card_that_opens_gives_one_push_per_phone_after_it_settles():
    rig = Rig()
    rig.cards = [card(1)]
    assert rig.look(settle=False) == 0  # just seen: settling
    assert rig.sent() == []
    rig.mono.t += NA.SETTLE_S - 0.1
    rig.look(settle=False)
    assert rig.sent() == []
    rig.mono.t += 0.1
    rig.look(settle=False)
    got = rig.sent()
    assert sorted(pid for pid, _ in got) == ["p1", "p2"]
    assert all(m["kind"] == "k-permission" for _, m in got)
    # Seen again, and again: nothing more.
    for _ in range(3):
        rig.mono.t += 30
        assert rig.look(settle=False) == 0
    assert rig.sent() == []
    assert pp.get("p1").cards == {card(1)["id"]: CA.answer_id(card(1))}


def test_a_card_that_opens_and_closes_within_the_settle_time_gives_nothing():
    rig = Rig()
    rig.cards = [card(1)]
    rig.channel.look()
    rig.mono.t += NA.SETTLE_S / 2
    rig.cards = []
    rig.channel.look()
    rig.mono.t += 60
    rig.look()
    assert rig.script.requests == []


def test_a_card_never_pushed_or_with_no_rule_and_a_rule_switched_off():
    rig = Rig(phones=("p1",))
    choice = dict(card(1, kind="choice"))
    setup = card(2, kind="setup")  # no rule: the app switch alone
    perm = card(3)
    rig.cards = [choice, setup, perm]
    rig.quiet.off_rules = {"needs_input"}
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(setup)]
    rig.quiet.off_rules = set()
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(perm)]


# --- the note --------------------------------------------------------------------------


def test_the_note_holds_what_the_card_shows_and_nothing_readable_outside_it(
    monkeypatch,
):
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    cards = [c for c in _seven() if CA.relay_kind(c)]
    rig = Rig(phones=("p1",))
    rig.cards = cards
    rig.look()
    sent = {m["card"]["id"]: m for _, m in rig.sent()}
    assert len(sent) == len(cards) == 6
    badge = D.summary(cards)["count"]
    for c in cards:
        m = sent[CA.answer_id(c)]
        note = m["card"]
        assert m["kind"] == CA.relay_kind(c) and m["badge"] == badge
        assert m.get("thread") == ((c.get("session") or {}).get("title") or None)
        assert note["headline"] == c["headline"]
        assert note["computer"] == "studio-laptop"
        if CA.plain_op(c, "yes"):
            assert note["yes"] == c["yes"]["label"]
        else:
            assert "yes" not in note
        if CA.plain_op(c, "no"):
            assert note["no"] == c["no"]["label"]
            assert note["no_note"] is bool(c["no"].get("note_required"))
        # Only fields the card shows; nothing of its plan.
        assert set(note) <= {
            "id",
            "session",
            "computer",
            "headline",
            "look",
            "yes",
            "no",
            "no_note",
            "face_id",
            "outward",
            "careful",
        }
    perm = next(c for c in cards if c["kind"] == "permission")
    assert sent[CA.answer_id(perm)]["card"]["face_id"] is True
    # The relay sees the kind and a padded blob: no word of any card.
    rig.cards = []
    rig.look()
    for url, _, body in rig.script.requests:
        for c in cards:
            assert c["headline"].encode() not in body


def test_face_id_for_a_yes_that_grants_ships_or_pushes_not_for_all_good():
    ship = card(1, kind="ready_for_pr")
    ship["yes"] = dict(ship["yes"], outward=True)
    stop = card(2, kind="stop")
    pushes = card(3, kind="review")
    pushes["yes"] = dict(pushes["yes"], outward=True)
    plain_review = card(4, kind="review")
    budget = card(5, kind="budget")
    budget["yes"] = dict(budget["yes"], careful=True)
    want = {1: True, 2: False, 3: True, 4: False, 5: True}
    for i, c in zip(want, (ship, stop, pushes, plain_review, budget)):
        note = NA.note_card(c, answer_only=False, computer="c")
        assert note["face_id"] is want[i], c["kind"]
    perm = NA.note_card(card(6), answer_only=False, computer="c")
    assert perm["face_id"] is True


def test_an_answer_only_phone_gets_no_yes_it_may_not_press_and_no_note_form():
    rig = Rig(answer_only=("p2",))
    scope = card(1, kind="scope")  # widening a fence: not from such a phone
    perm = card(2)
    rig.cards = [scope, perm]
    rig.look()
    notes = {(pid, m["card"]["id"]): m["card"] for pid, m in rig.sent()}
    full = notes[("p1", CA.answer_id(scope))]
    narrow = notes[("p2", CA.answer_id(scope))]
    assert full["yes"] == "Sure" and full["face_id"] is True
    assert "yes" not in narrow and "face_id" not in narrow
    assert narrow["no"] == "No thanks…" and narrow["no_note"] is False
    assert full["no_note"] is True
    # A card it may answer whole keeps its Yes.
    assert notes[("p2", CA.answer_id(perm))]["yes"] == "Sure"


def test_held_back_code_has_no_yes_on_any_phones_notification():
    """Its exact text is read first (core.setup_trust): the notification
    offers No alone, also on a phone that may answer everything."""
    rig = Rig(phones=("p1",))
    rig.cards = [card(1, kind="setup")]
    rig.look()
    ((_pid, m),) = rig.sent()
    assert "yes" not in m["card"] and "face_id" not in m["card"]
    assert m["card"]["no"] == "No thanks…"


def test_a_note_too_long_is_cut_to_fit():
    rig = Rig(phones=("p1",))
    big = card(1, headline="word " * 2000)
    big["look_at"] = {"text": "look " * 500}
    rig.cards = [big]
    rig.look()
    ((pid, m),) = rig.sent()
    assert m["card"]["headline"].endswith("…")
    assert len(m["card"]["headline"]) <= NA.HEADLINE_MAX


# --- clears -----------------------------------------------------------------------------------


def test_a_card_that_leaves_gets_a_clear_for_its_old_id_on_every_phone():
    rig = Rig()
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []
    rig.look(settle=False)
    assert rig.sent() == []  # missing from one look: not known gone (rule 4)
    rig.mono.t += NA.CLEAR_AFTER_S
    rig.look(settle=False)
    got = rig.sent()
    assert sorted((p, m["kind"], m["card"]) for p, m in got) == [
        ("p1", "clear", {"id": CA.answer_id(c)}),
        ("p2", "clear", {"id": CA.answer_id(c)}),
    ]
    assert pp.get("p1").cards == {} and pp.get("p2").cards == {}
    rig.look()
    assert rig.sent() == []


def test_a_card_whose_question_changed_clears_the_old_id_and_pushes_the_new():
    rig = Rig(phones=("p1",))
    old = card(1, since=1.0)
    rig.cards = [old]
    rig.look()
    rig.sent()
    new = card(1, since=50.0)  # the same card id, asked again
    assert new["id"] == old["id"] and CA.answer_id(new) != CA.answer_id(old)
    rig.cards = [new]
    rig.channel.look()
    assert rig.sender.wait_idle()
    assert rig.sent() == []  # the new one settles; the old is missing once
    rig.mono.t += NA.SETTLE_S
    rig.look(settle=False)
    assert [(m["kind"], m["card"]["id"]) for _, m in rig.sent()] == [
        ("clear", CA.answer_id(old)),
        ("k-permission", CA.answer_id(new)),
    ]


# --- a restart --------------------------------------------------------------------------------


def test_after_a_restart_nothing_is_pushed_twice_and_what_was_answered_is_cleared():
    rig = Rig()
    a, b = card(1), card(2)
    rig.cards = [a, b]
    rig.look()
    assert len(rig.sent()) == 4
    # The server stops; meanwhile b is answered at the desk. A new process:
    # a new channel and a fresh view of the store, the memory gone.
    pp._CACHE.update({"path": None, "sig": None, "phones": {}})
    rig.channel = rig.new_channel()
    rig.cards = [a]
    rig.look()
    got = rig.sent()
    assert sorted((p, m["kind"], m["card"]["id"]) for p, m in got) == [
        ("p1", "clear", CA.answer_id(b)),
        ("p2", "clear", CA.answer_id(b)),
    ]


def test_an_incomplete_list_clears_nothing_and_forgets_nothing():
    rig = Rig()
    a, b = card(1), card(2, kind="review", title="web")
    rig.cards = [a, b]
    rig.look()
    rig.sent()
    # The source of b can't be read: b is not in the list, nor known answered.
    rig.cards, rig.gaps = [a], ["reviews"]
    rig.mono.t += 60
    rig.channel._wake_at = float("inf")
    assert rig.look() == 0
    assert rig.sent() == []
    assert pp.get("p1").cards == {a["id"]: CA.answer_id(a), b["id"]: CA.answer_id(b)}
    assert rig.channel._wake_at <= rig.mono.t + NA.RECHECK_S  # read again soon
    # For its first minutes a gap holds back every clear, never a new card
    # (it goes with no badge: the count is not known).
    a2, c = card(1, headline="Allow rm?"), card(3, title="docs")
    rig.cards = [a2, c]
    rig.look()
    got = sorted((p, m["kind"], m["card"]["id"], m.get("badge")) for p, m in rig.sent())
    assert got == [
        ("p1", "k-permission", CA.answer_id(a2), None),
        ("p1", "k-permission", CA.answer_id(c), None),
        ("p2", "k-permission", CA.answer_id(a2), None),
        ("p2", "k-permission", CA.answer_id(c), None),
    ]
    # Then only the clears of the kinds that source makes: a's goes, b's not.
    rig.mono.t += NA.GAP_GRACE_S
    rig.look()
    got = sorted((p, m["kind"], m["card"]["id"]) for p, m in rig.sent())
    assert got == [("p1", "clear", CA.answer_id(a)), ("p2", "clear", CA.answer_id(a))]
    # Whole again, b still absent: now it is answered, and cleared.
    rig.gaps = []
    rig.look()
    got = [(p, m["kind"], m["card"]["id"]) for p, m in rig.sent()]
    assert ("p1", "clear", CA.answer_id(b)) in got
    assert ("p2", "clear", CA.answer_id(b)) in got


def test_a_restart_before_the_rows_are_published_clears_nothing():
    rig = Rig(phones=("p1",))
    a = card(1)
    rig.cards = [a]
    rig.look()
    rig.sent()
    pp._CACHE.update({"path": None, "sig": None, "phones": {}})
    rig.channel = rig.new_channel()
    rig.cards, rig.gaps = [], ["sessions"]  # the first tick has not run
    rig.look()
    assert rig.sent() == [] and pp.get("p1").cards == {a["id"]: CA.answer_id(a)}
    rig.cards, rig.gaps = [a], []  # it has: a is still asked
    rig.look()
    assert rig.sent() == []  # and was pushed already


# --- quiet as ntfy is ---------------------------------------------------------------------------


def test_a_card_about_a_session_you_are_looking_at_waits_while_you_look():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1, title="api"), card(2, title="")]  # the second: no session
    rig.quiet.looking = {"api"}
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(card(2, title=""))]
    rig.mono.t += 600
    rig.look()
    assert rig.sent() == []
    assert rig.channel._wake_at <= rig.mono.t + NA.HOLD_RECHECK_S
    rig.quiet.looking = set()  # looked away, still not answered: it goes (rule 1)
    rig.mono.t += 60
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(card(1))]


def test_a_desktop_in_use_holds_a_card_until_it_goes_idle_or_too_long():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    rig.quiet.desktop = True
    rig.look()
    assert rig.sent() == []
    rig.mono.t += 600
    rig.look(settle=False)
    assert rig.sent() == []
    rig.quiet.desktop = False
    rig.look(settle=False)
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(card(1))]
    # Held as long as notify holds at most: it goes then (rule 1).
    rig.cards.append(card(2))
    rig.quiet.desktop = True
    rig.look()
    assert rig.sent() == []
    rig.mono.t += rig.quiet.max_hold + 1
    rig.look(settle=False)
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(card(2))]


# --- a burst ---------------------------------------------------------------------------------


def test_twenty_cards_at_once_are_twenty_notes_and_one_sound():
    rig = Rig(phones=("p1",))
    rig.cards = [card(i, title="s%d" % i) for i in range(20)]
    rig.look()
    got = [m for _, m in rig.sent()]
    assert len(got) == 20
    assert sum(1 for m in got if not m.get("quiet")) == 1
    # Another card a minute later rings again.
    rig.cards.append(card(99))
    rig.mono.t += NA.LOUD_EVERY
    rig.look()
    (m,) = [m for _, m in rig.sent()]
    assert "quiet" not in m


# --- the switch and the relay's answers ---------------------------------------------------------


def test_switch_off_nothing_is_sealed_and_on_again_only_new_cards_go():
    rig = Rig(phones=("p1",))
    a = card(1)
    rig.cards = [a]
    rig.look()
    rig.sent()
    rig.switch.on = False
    b = card(2, since=None)
    rig.cards = [b]  # a answered, b listed, while off
    rig.look()
    assert rig.script.requests == []  # nothing sealed or sent
    rec = pp.get("p1")
    assert rec.off_seen is True and rec.backlog == {CA.answer_id(b): NA.question(b)}
    rig.switch.on = True
    rig.look()
    # a's notification is cleared; b, listed while off, is never pushed (§6.3).
    got = sorted((m["kind"], m["card"]["id"]) for _, m in rig.sent())
    assert got == [("clear", CA.answer_id(a))]
    rig.mono.t += 600
    rig.look()
    assert rig.sent() == []
    c = card(3, since=1.0)  # first listed after it went on: it goes, whatever since
    rig.cards = [b, c]
    rig.look()
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(c)]
    rig.cards = [c]  # b leaves the list: it leaves the note
    rig.look()
    assert pp.get("p1").backlog == {}


def test_no_phone_with_keys_costs_nothing():
    rig = Rig(phones=())
    rig.cards = [card(1)]
    assert rig.look() == 0 and rig.looked == 0


@pytest.mark.parametrize(
    "said",
    [
        TimeoutError("read"),
        OSError("down"),
        502,
        503,
        500,
        408,
        (404, b'{"error":"not_registered"}'),
        (429, b'{"error":"rate_limited"}', {"Retry-After": "60"}),
        202,
    ],
)
def test_a_card_is_pushed_once_whatever_the_answer(said):
    rig = Rig(phones=("p1",))
    rig.script.answers = [said] * 100
    rig.cards = [card(1)]
    rig.look()
    for _ in range(60):  # an hour of looks
        rig.mono.t += 60
        rig.look(settle=False)
    assert len(rig.sent()) == 1  # recorded before the call: dropped, never again
    assert pp.get("p1").cards == {card(1)["id"]: CA.answer_id(card(1))}


def test_a_card_whose_record_cant_be_saved_is_not_sent(monkeypatch):
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]

    def full(_phones):
        raise OSError(28, "No space left")

    with monkeypatch.context() as m:
        m.setattr(pp, "_write", full)
        rig.look()
        for _ in range(10):
            rig.mono.t += 60
            rig.look(settle=False)
        assert rig.sent() == []
    rig.mono.t += 60
    rig.look(settle=False)  # the disk has room again: once
    assert len(rig.sent()) == 1
    rig.mono.t += 60
    rig.look(settle=False)
    assert rig.sent() == []


def test_a_clear_is_tried_at_most_three_times_spaced():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []
    rig.script.answers = [OSError("down")] * 10
    tries = []
    for _ in range(40):  # 20 minutes of looks, every 30 s
        rig.look(settle=False)
        tries += [rig.mono.t for _ in rig.sent()]
        rig.mono.t += 30
    t0 = tries[0]
    assert [t - t0 for t in tries] == [0, NA.CLEAR_SPACING[0], 360]
    assert pp.get("p1").clears == {}  # given up
    assert pp.get("p1").cards == {}


def test_a_429_pause_spends_no_clear_try():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    pp.update("p1", lambda r: setattr(r, "quiet_until", rig.sender.clock() + 900))
    rig.cards = []
    for _ in range(30):  # 15 minutes inside the pause
        rig.look(settle=False)
        assert rig.sent() == []
        rig.mono.t += 30
    assert pp.get("p1").clears == {CA.answer_id(c): 0}  # owed, no try spent
    rig.sender.clock.advance(901)
    rig.look(settle=False)
    assert [m["card"] for _, m in rig.sent()] == [{"id": CA.answer_id(c)}]
    assert pp.get("p1").clears == {}


def test_a_clear_answered_is_done_and_one_with_no_answer_goes_again_later():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []
    rig.script.answers = [OSError("down")]
    rig.look()
    assert [m["card"] for _, m in rig.sent()] == [{"id": CA.answer_id(c)}]
    assert pp.get("p1").clears == {CA.answer_id(c): 1}  # still owed
    rig.look(settle=False)
    assert rig.sent() == []  # not yet: spaced
    rig.mono.t += NA.CLEAR_SPACING[0]
    rig.look(settle=False)
    assert [m["card"] for _, m in rig.sent()] == [{"id": CA.answer_id(c)}]
    assert pp.get("p1").clears == {}
    rig.mono.t += 600
    rig.look(settle=False)
    assert rig.sent() == []


def test_the_event_hands_off_and_never_looks_on_the_emitting_thread():
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    seen = []
    rig.channel.look = lambda cards=None: seen.append("look")
    rig.channel.on_event({"event": D.EVENT})
    assert rig.sender.wait_idle()
    assert seen == ["look"]


def test_the_timer_looks_while_a_card_settles(monkeypatch):
    rig = Rig(phones=("p1",))
    rig.cards = [card(1)]
    rig.channel.look()
    assert rig.channel._wake_at < float("inf")
    looks = []
    rig.channel.poke = lambda: looks.append(1)
    rig.mono.t += NA.SETTLE_S
    rig.channel.start(every=0.01)
    try:
        import time

        end = time.time() + 2
        while not looks and time.time() < end:
            time.sleep(0.01)
    finally:
        rig.channel.stop()
    assert looks


def test_a_store_that_cant_be_read_sends_nothing_and_forgets_nothing(monkeypatch):
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look()
    rig.sent()
    rig.cards = []  # answered: a clear is owed

    def boom(_p):
        raise PermissionError("denied")

    with monkeypatch.context() as m:
        m.setattr(pp, "_read", boom)
        pp._CACHE["sig"] = None
        assert rig.look(settle=False) == 0
        assert rig.script.requests == []
    pp._CACHE["sig"] = None
    assert pp.get("p1").cards == {c["id"]: CA.answer_id(c)}  # still owed
    rig.look()
    assert [m["card"] for _, m in rig.sent()] == [{"id": CA.answer_id(c)}]


def test_a_phone_no_longer_paired_is_sent_nothing():
    rig = Rig(phones=("p1",))
    rig.sender._paired = lambda: ()
    rig.cards = [card(1)]
    rig.look()
    assert rig.script.requests == []


def test_a_card_settling_is_not_forgotten_while_the_list_is_incomplete():
    rig = Rig(phones=("p1",))
    c = card(1)
    rig.cards = [c]
    rig.look(settle=False)  # first seen now
    rig.mono.t += 3
    rig.cards, rig.gaps = [], ["waiting"]
    rig.look(settle=False)
    rig.mono.t += 3  # 6 s since it was first seen
    rig.cards, rig.gaps = [c], []
    rig.look(settle=False)
    assert [m["card"]["id"] for _, m in rig.sent()] == [CA.answer_id(c)]
