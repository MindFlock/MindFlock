"""Cards to the iPhone app and their answers, end to end, in memory (T-153 H, I).

This computer's real routes, sender and app channel, the real relay app with
its fake Apple, and two reference phones paired through
``POST /api/mobile/pair`` (the rig of test_push_sender_e2e): a permission
card opens → one push reaches each phone → one phone's Yes through
``POST /api/mobile/cards/answer`` makes the very steps the desktop's Yes
makes → the other phone gets a ``clear``. A No without a note is refused. A
restart in the middle, the switch off in the middle, and a followed session.
Every card step is a spy: nothing answers, closes or changes a session.
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as settings_store
from backend.web.addons import notify as notify_addon
from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import phone_follow as PF
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps
from backend.web.routes import decisions as R
from backend.web.server import app
from tests.unit.test_decisions import _row, _seven
from tests.unit.test_push_sender_e2e import (  # noqa: F401 — fixtures and the rig
    BROWSER,
    DEVICE,
    DEVICE_2,
    OWNER,
    Phone,
    clock,
    computer,
    relay,
    restart,
    sender,
    settle,
)

ANSWER = "/api/mobile/cards/answer"


class Mono:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def board(monkeypatch):
    """The card list the server would build, and every step a card makes."""
    state = {"cards": [], "seen": [], "gaps": []}

    def cards(session="", *, gaps=None):
        if gaps is not None:
            gaps.extend(state["gaps"])
        return list(state["cards"])

    # A new install: an update from 0.x keeps "Work ready to check" quiet.
    monkeypatch.setattr(notify_addon, "_home_updated", lambda: False)
    monkeypatch.setattr(D, "decisions", cards)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    monkeypatch.setattr(D, "dismiss", lambda cid, now=None: None)

    async def spy(request, method, path, body):
        state["seen"].append((method, path, body))
        return 200, {"ok": True, "detail": "Done: " + path}

    monkeypatch.setattr(R, "_call", spy)
    R._ANSWERED.clear()
    yield state
    R._ANSWERED.clear()


def _one(kind):
    return next(c for c in _seven() if c["kind"] == kind)


def desk():
    here = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 5))
    here.cookies.set("mf_auth", OWNER)
    return here


def channel(sender, mono):
    return NA.AppChannel(sender, computer=lambda: "studio-laptop", monotonic=mono)


def look(ch, sender, mono, settle_first=True):
    if settle_first:
        ch.look()
        mono.t += NA.SETTLE_S
    ch.look()
    settle(sender)


def notes(relay, device):
    """``[(push type, kind, sealed)]`` Apple was given for ``device``."""
    out = []
    for push in relay.apple.sent:
        if push.token == device:
            p = json.loads(push.payload)
            out.append((push.push_type, p.get("k"), p.get("c")))
    return out


def answer(phone, msg, said, note=None):
    body = {"id": msg["card"]["id"], "kind": msg["kind"], "answer": said}
    if note is not None:
        body["note"] = note
    return TestClient(app).post(ANSWER, json=body, headers=phone._bearer())


def two_phones(relay, sender, clock):
    a, b = Phone(relay, clock), Phone(relay, clock)
    assert a.register(DEVICE) == 200 and b.register(DEVICE_2) == 200
    settle(sender)
    relay.apple.sent.clear()
    return a, b


def test_a_permission_card_one_push_a_yes_like_the_desktops_and_a_clear(
    relay, sender, clock, board, monkeypatch
):
    perm = _one("permission")
    # What the desktop's own Yes does on this card.
    board["cards"] = [perm]
    r = desk().post("/api/decisions/%s/yes" % perm["id"], json={}, headers=BROWSER)
    assert r.status_code == 200, r.text
    by_desk, board["seen"] = list(board["seen"]), []
    R._ANSWERED.clear()

    a, b = two_phones(relay, sender, clock)
    mono = Mono()
    ch = channel(sender, mono)
    monkeypatch.setattr(CA, "ON_ANSWERED", [ch.answered])  # what watch() hooks
    look(ch, sender, mono)
    opened = {}
    for phone, device in ((a, DEVICE), (b, DEVICE_2)):
        ((t, k, c),) = notes(relay, device)  # one push per phone
        msg = opened[device] = phone.open(k, c)
        assert (t, k) == ("alert", "k-permission")
        assert msg["card"]["id"] == CA.answer_id(perm)
        assert msg["card"]["yes"] == perm["yes"]["label"]
        assert msg["card"]["face_id"] is True
        assert msg["badge"] == D.summary([perm])["count"]
        assert msg["thread"] == perm["session"]["title"]
    # Looked at again: nothing more.
    mono.t += 60
    look(ch, sender, mono, settle_first=False)
    assert len(relay.apple.sent) == 2

    # Phone a's Yes, with the id the note carried.
    r = answer(a, opened[DEVICE], "yes")
    assert r.status_code == 200, r.text
    assert board["seen"] == by_desk and by_desk  # the very same steps
    # The card leaves the list: both phones get a clear for its id, at the
    # first look it is missing from (answered from the phone: rule 4).
    board["cards"] = []
    look(ch, sender, mono, settle_first=False)
    for phone, device in ((a, DEVICE), (b, DEVICE_2)):
        t, k, c = notes(relay, device)[-1]
        assert (t, k) == ("background", "clear")
        assert phone.open(k, c)["card"] == {"id": CA.answer_id(perm)}
    # The relay never saw a word of it.
    for push in relay.apple.sent:
        assert perm["headline"].encode() not in push.payload
    # The same answer again does nothing.
    r = answer(a, {"card": {"id": CA.answer_id(perm)}, "kind": "k-permission"}, "yes")
    assert r.status_code == 404 and r.json()["code"] == "gone"


def test_a_no_without_a_note_is_refused_and_with_one_it_goes(
    relay, sender, clock, board
):
    review = _one("review")
    board["cards"] = [review]
    a, _b = two_phones(relay, sender, clock)
    mono = Mono()
    ch = channel(sender, mono)
    look(ch, sender, mono)
    ((_, k, c),) = notes(relay, DEVICE)
    msg = a.open(k, c)
    assert msg["card"]["no_note"] is True
    for note in (None, "", "  "):
        r = answer(a, msg, "no", note)
        assert r.status_code == 400 and r.json()["code"] == "note_required"
    assert board["seen"] == []
    r = answer(a, msg, "no", "use the new header")
    assert r.status_code == 200, r.text
    assert board["seen"] and board["seen"][0][2]["note"] == "use the new header"


def test_a_restart_in_the_middle(relay, sender, clock, board):
    perm, review = _one("permission"), _one("review")
    board["cards"] = [perm, review]
    a, b = two_phones(relay, sender, clock)
    mono = Mono()
    look(channel(sender, mono), sender, mono)
    assert len(relay.apple.sent) == 4
    # The computer goes down; the review is answered at the desk meanwhile.
    board["cards"] = [perm]
    s2 = restart(relay, clock)
    mono2 = Mono()
    ch2 = channel(s2, mono2)
    look(ch2, s2, mono2)
    got = [(t, k) for t, k, _ in notes(relay, DEVICE)[2:]]
    assert got == [("background", "clear")]  # no second push of perm
    _, k, c = notes(relay, DEVICE)[-1]
    assert a.open(k, c)["card"] == {"id": CA.answer_id(review)}
    # The permission's push from before the restart still answers it.
    t, k, c = next(n for n in notes(relay, DEVICE_2) if n[1] == "k-permission")
    r = answer(b, b.open(k, c), "yes")
    assert r.status_code == 200, r.text
    board["cards"] = []
    look(ch2, s2, mono2, settle_first=False)
    assert notes(relay, DEVICE)[-1][1] == "clear"


def test_the_switch_off_in_the_middle(relay, sender, clock, board):
    perm, review = _one("permission"), _one("review")
    board["cards"] = [perm]
    a, _b = two_phones(relay, sender, clock)
    mono = Mono()
    ch = channel(sender, mono)
    look(ch, sender, mono)
    assert len(relay.apple.sent) == 2
    settings_store.update_settings(notifications={"app_push": False})
    calls = len(relay.computer_calls)
    board["cards"] = []  # perm answered at the desk
    look(ch, sender, mono)  # the switch is seen off
    clock.advance(30)
    review = dict(review, since=clock() - 1)
    board["cards"] = [review]  # a review opens while off
    mono.t += 60
    look(ch, sender, mono)
    assert len(relay.computer_calls) == calls  # off: nothing, not a DNS lookup
    settings_store.update_settings(notifications={"app_push": True})
    assert ps.switch_on() is True
    settle(sender)
    mono.t += 60
    look(ch, sender, mono)
    sent = sorted(
        (t, k, a.open(k, c)["card"]["id"]) for t, k, c in notes(relay, DEVICE)[1:]
    )
    # The review opened while off is never pushed (§6.3: only new cards).
    assert sent == [
        ("background", "clear", ""),  # switching on: the proof, at once (§6)
        ("background", "clear", CA.answer_id(perm)),
    ]
    # New since the switch went on (it opened after): it goes.
    later = dict(_one("question"), since=sender.clock() + 1)
    board["cards"] = [review, later]
    mono.t += 60
    look(ch, sender, mono)
    (last,) = notes(relay, DEVICE)[1 + len(sent) :]
    assert last[1] == "k-question" and a.open(last[1], last[2])["card"]["id"] == (
        CA.answer_id(later)
    )


def test_a_followed_session_through_the_route(relay, sender, clock, monkeypatch):
    phone = Phone(relay, clock)
    assert phone.register(DEVICE) == 200
    settle(sender)
    rows = [_row("api", activity="working")]
    mono = Mono()
    follows = PF.Follows(
        sender,
        rows=lambda: list(rows),
        computer=lambda: "c",
        monotonic=mono,
        live=lambda: None,
        resolve=lambda t: t,
    )
    old = PF.set_follows(follows)
    try:
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "api", "on": True},
            headers=phone._bearer(),
        )
        # The relay holds no Live Activity start address for this phone yet.
        assert r.status_code == 409 and r.json()["code"] == "no_start_address"
        relay.run(phone.client.register(DEVICE, la_start_token="c3" * 32))
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "api", "on": True},
            headers=phone._bearer(),
        )
        assert r.status_code == 200, r.text
        aid = r.json()["activity_id"]
        assert pp.get(phone.pid).activities == {aid: 0}
        # Not a phone: refused.
        r = desk().post(
            "/api/mobile/follow", json={"session": "api", "on": True}, headers=BROWSER
        )
        assert r.status_code == 403 and r.json()["code"] == "not_a_phone"
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "nope", "on": True},
            headers=phone._bearer(),
        )
        assert r.status_code == 404
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "api", "on": "yes"},
            headers=phone._bearer(),
        )
        assert r.status_code == 400
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "api", "on": False},
            headers=phone._bearer(),
        )
        assert r.status_code == 200
        settle(sender)
        assert pp.get(phone.pid).follows == {}
        assert relay.computer_calls[-1].endswith("/v1/activity/send")
    finally:
        PF.set_follows(old)


def test_an_answer_only_phone_may_follow(relay, sender, clock):
    phone = Phone(relay, clock)
    assert phone.register(DEVICE) == 200
    settle(sender)
    here = desk()
    r = here.post(
        "/api/mobile/phones/%s/typing" % phone.pid,
        json={"can_type": False},
        headers=BROWSER,
    )
    assert r.status_code == 200, r.text
    follows = PF.Follows(
        sender,
        rows=lambda: [_row("api", activity="working")],
        computer=lambda: "c",
        live=lambda: None,
        resolve=lambda t: t,
    )
    old = PF.set_follows(follows)
    try:
        r = TestClient(app).post(
            "/api/mobile/follow",
            json={"session": "api", "on": True},
            headers=phone._bearer(),
        )
        # Past the gate: the relay's own answer (no start address given).
        assert r.status_code == 409 and r.json()["code"] == "no_start_address"
        r = TestClient(app).get("/api/flights", headers=phone._bearer())
        assert r.status_code == 403  # still answer-only elsewhere
    finally:
        PF.set_follows(old)


def test_an_answer_to_a_card_the_list_may_lack_is_busy_not_gone(
    relay, sender, clock, board
):
    perm = _one("permission")
    board["cards"] = [perm]
    a, _b = two_phones(relay, sender, clock)
    mono = Mono()
    look(channel(sender, mono), sender, mono)
    ((_, k, c),) = notes(relay, DEVICE)
    msg = a.open(k, c)
    # Its source can't be read now: whether it was answered is not known.
    board["cards"], board["gaps"] = [], ["waiting"]
    r = answer(a, msg, "yes")
    assert r.status_code == 503 and r.json()["code"] == "busy"
    assert r.headers["retry-after"] == str(CA.BUSY_RETRY)
    assert board["seen"] == []
    # It answers again: the card is there, and the Yes goes.
    board["cards"] = [perm]
    assert answer(a, msg, "yes").status_code == 200
    r = answer(a, msg, "yes")  # found, but just answered: gone, not busy
    assert r.status_code == 404 and r.json()["code"] == "gone"
    # Complete, and the card is not there: gone.
    board["cards"], board["gaps"] = [], []
    R._ANSWERED.clear()
    r = answer(a, msg, "yes")
    assert r.status_code == 404 and r.json()["code"] == "gone"
