"""The fourth read of the relay hardening (FOURTH-READ-RELAY-587.md): one or
more tests per finding (f1 … f5, the three minors). Each fails on the code
before its fix (d82abe449), for want of the behaviour or of the name that
carries it (CONTRACT.md §2.7, §2.9, §4.1, §6; DECISIONS.md D44–D47 as amended,
D51). Run there, one passes by design:
``test_f4_a_due_clear_is_kept_while_off_and_sent_when_on`` (the old code already
kept the clear; only the contract said otherwise). Of
``test_f_minor_a_late_daily_try_*``, the cases whose register came less long
after the last try than the next try was late lose the row there; the others
fail there only on the interval's margin (24 h + 300 s is past the relay's day).
"""

from __future__ import annotations

import asyncio
import random

import pytest

from mindflock_relay import e2e
from mindflock_relay.apns import ApnsResult
from mindflock_relay.app import (
    STOP_VACUUM_MAX,
    VACUUM_GAP_MAX,
    VACUUM_GAP_MIN,
    create_app,
)
from mindflock_relay.client import (
    DAILY_TRY,
    PROVE_RETRY,
    STOP_AFTER,
    TRY_LATE,
    ComputerClient,
    PhoneClient,
    Result,
    phone_paired,
    replace_pairing,
)
from mindflock_relay.config import Config, Limits
from mindflock_relay.store import Store

from .conftest import BASE, DEVICE, START, TOPIC, Clock, Recorder, pair
from .test_hardening_read import _left, _many_rows, both_ends, make_app, row

PID = bytes(range(16))


def clears(recorder):
    return sum(1 for url, _, _ in recorder.requests if url.endswith("/v1/send"))


async def proven_row(app, clock, keys):
    """A pairing whose registration is proven, its computer at rest."""
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200  # its word's clear proves it
    assert not computer.unproven and row(app, keys).used_at > 0
    assert await computer.tick() is None
    return recorder, computer, api, phone


# --- f1: "needs proving" is cleared only by a 202, and set from pairing -----------


def test_f1_proven_true_ends_the_hold_and_nothing_more(keys):
    clock = Clock(1_800_000_000.0)
    computer = ComputerClient(BASE, keys[0], None, lambda: True, clock=clock)
    computer.gone, computer.unproven = True, True
    computer.tried_at, computer.retry_in = clock() - 5, DAILY_TRY
    assert asyncio.run(computer.phone_registered(True)) is None
    assert not computer.held()  # the hold ends
    assert computer.unproven  # "needs proving" stays
    assert (computer.tried_at, computer.retry_in) == (clock() - 5, DAILY_TRY)


async def test_f1_a_stale_proven_true_after_a_410_leaves_the_daily_clear(
    apple, store, keys
):
    """The phone owes ``proven: true``; the computer then gets a 410; the old
    word arrives. The hold ends, but the clear still goes within the day and
    proves the phone's next registration, whose word is lost."""
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    relay = app.state.relay
    recorder, computer, api, phone = await proven_row(app, clock, keys)
    api.reachable = False
    assert await phone.register(DEVICE) == 200  # proven: true, owed
    assert phone.owed_tell is True
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Result.GONE
    del apple.answers[DEVICE]
    api.reachable = True
    await phone.contact_computer()  # the stale word
    assert not computer.held() and computer.unproven
    api.reachable = False
    clock.advance(60)
    assert await phone.register(DEVICE) == 200  # a new row, its word lost
    clock.advance(DAILY_TRY - 60)
    relay.maintain()
    assert await computer.tick() == Result.SENT
    assert not computer.unproven and row(app, keys).used_at > 0


async def test_f1_a_new_pairing_needs_proving_so_a_lost_first_word_is_healed(
    apple, store, keys
):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    relay = app.state.relay
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert computer.unproven and computer.due()  # from the moment of pairing
    assert await computer.tick() == Result.NOT_REGISTERED  # the phone is not yet
    api.reachable = False
    clock.advance(30)
    assert await phone.register(DEVICE) == 200  # proven: false, word lost
    clock.advance(DAILY_TRY - 30 + TRY_LATE)  # the timer, as late as allowed
    relay.maintain()
    assert await computer.tick() == Result.SENT
    clock.advance(2 * 86400)
    relay.maintain()
    assert row(app, keys) is not None  # proven: kept


async def test_f1_switching_on_needs_proving_at_once(apple, store, keys):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    recorder, computer, api, phone = await proven_row(app, clock, keys)
    computer.switched_on()
    assert computer.unproven and computer.due()
    assert await computer.tick() == Result.SENT
    assert not computer.unproven


async def test_f1_tries_stop_after_30_quiet_days_and_start_at_the_next_word(
    apple, store, keys
):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    recorder, computer, api, phone = both_ends(app, clock, keys)
    sent = []
    for _ in range(40):  # the phone is gone for good: every clear gets a 404
        if await computer.tick() is not None:
            sent.append(clock())
        clock.advance(DAILY_TRY)
    start = sent[0]
    assert sent[-1] - start < STOP_AFTER <= sent[-1] - start + DAILY_TRY
    assert not computer.due()
    api.reachable = True
    assert await phone.register(DEVICE) == 200  # the next word
    assert not computer.unproven  # its clear went at once, and proved it


# --- f2: a refused pairing ---------------------------------------------------------


def test_f2_a_refused_pairing_is_403_pair_refused_and_creates_nothing():
    secret = e2e.new_push_secret()
    private, request = e2e.phone_request(secret, PID)
    c = e2e.computer_pair(e2e.new_push_secret(), request)
    assert (c.status, c.answer) == (403, {"error": "pair_refused"})
    assert (c.outcome, c.private, c.keys, c.phone_uid) == ("refuse", None, None, None)
    assert (e2e.PAIR_REFUSED_STATUS, e2e.PAIR_REFUSED) == (403, c.answer)
    p = e2e.phone_pair(secret, private, c.answer, c.status)
    assert (p.outcome, p.message, p.keys) == ("refuse", e2e.MSG_REFUSED, None)


def test_f2_the_phone_reads_the_status_before_any_push_field():
    secret = e2e.new_push_secret()
    private, request = e2e.phone_request(secret, PID)
    good = e2e.computer_pair(secret, request).answer
    p = e2e.phone_pair(secret, private, {**good, **e2e.PAIR_REFUSED}, 403)
    assert (p.outcome, p.keys) == ("refuse", None)
    p = e2e.phone_pair(secret, private, good, 500)  # another failure: not paired
    assert (p.outcome, p.message, p.keys) == ("refuse", None, None)
    p = e2e.phone_pair(secret, private, {"push_contract": 3, "push": "none"}, 403)
    assert (p.outcome, p.message) == ("refuse", None)  # not the fixed body


# --- f3: one pairing per phone uid, and a reinstall --------------------------------


def test_f3_the_phone_uid_is_in_the_request_and_under_the_proof():
    secret = e2e.new_push_secret()
    private, request = e2e.phone_request(secret, PID)
    assert request["phone_uid"] == PID.hex()
    assert e2e.computer_pair(secret, request).phone_uid == PID
    swapped = {**request, "phone_uid": "ff" * 16}  # changed on the way
    c = e2e.computer_pair(secret, swapped)
    assert (c.outcome, c.status) == ("refuse", 403)
    for bad in (None, "", "AB" * 16, "ab" * 15):
        broken = {**request, "phone_uid": bad}
        assert e2e.computer_pair(secret, broken).outcome == "refuse"
    missing = {k: v for k, v in request.items() if k != "phone_uid"}
    assert e2e.computer_pair(secret, missing).outcome == "refuse"
    # A typed code carries the uid alone, unchecked: nothing to replace by.
    _, typed = e2e.phone_request(None, PID)
    assert typed == {"phone_uid": PID.hex()}
    assert e2e.computer_pair(None, typed).phone_uid is None


async def test_f3_a_new_pairing_with_the_same_id_replaces_the_old_one(apple, store):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    old_keys, new_keys, other_keys = pair(), pair(), pair()
    pairings = {}
    for k, pid in ((old_keys, PID), (other_keys, bytes(16))):
        recorder, computer, api, phone = await proven_row(app, clock, k)
        assert await replace_pairing(pairings, _row9(pid), computer) is None
    assert row(app, old_keys) is not None
    recorder, new, api, phone = both_ends(app, clock, new_keys)
    assert await replace_pairing(pairings, _row9(PID), new) == Result.SENT
    assert pairings[PID] is new and len(pairings) == 2
    assert row(app, old_keys) is None  # its unregister went, with its own token
    assert row(app, other_keys) is not None  # another phone: untouched


def _row9(uid):
    """A pairing with push (row 9) for ``uid``, as the computer's code gets it."""
    secret = e2e.new_push_secret()
    _, request = e2e.phone_request(secret, uid)
    result = e2e.computer_pair(secret, request)
    assert (result.outcome, result.phone_uid) == ("push", uid)
    return result


def test_f3_a_first_launch_clears_the_keychain_but_keeps_the_id():
    kept = {"phone_uid": PID, "push_key:abc": b"k" * 32, "pairing:abc": b"{}"}
    assert e2e.phone_first_launch(kept) == {"phone_uid": PID}
    fresh = e2e.phone_first_launch({"push_key:abc": b"k" * 32})
    assert set(fresh) == {"phone_uid"} and len(fresh["phone_uid"]) == 16


# --- f4: the switch is a state -----------------------------------------------------


async def test_f4_a_phone_that_missed_on_registers_at_its_next_contact(
    apple, store, keys
):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    recorder, computer, api, phone = await proven_row(app, clock, keys)
    assert await phone.heard_switch(False, DEVICE) == 200  # off: unregistered
    assert row(app, keys) is None
    assert await phone.heard_switch(False, DEVICE) == 0  # the same: nothing
    # "on" is never sent as an event: the next contact reports the state.
    assert await phone.heard_switch(True, DEVICE) == 200
    assert row(app, keys) is not None and not phone.off
    assert await phone.heard_switch(True, DEVICE) == 0


async def test_f4_a_due_clear_is_kept_while_off_and_sent_when_on(apple, store, keys):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    on = [True]
    recorder, computer, api, phone = both_ends(app, clock, keys, is_on=lambda: on[0])
    assert await phone.register(DEVICE) == 200
    on[0] = False
    computer.unproven, computer.tried_at = True, None
    before = len(recorder.requests)
    assert await computer.tick() == Result.OFF
    assert len(recorder.requests) == before and computer.unproven  # kept
    clock.advance(PROVE_RETRY)
    on[0] = True
    assert await computer.tick() == Result.SENT


# --- f5: a VACUUM owed across a restart -------------------------------------------


async def test_f5_a_restart_vacuums_what_the_last_run_left(tmp_path, apple):
    store, db, rows = _many_rows(tmp_path, 4)
    # What secure_delete misses depends on SQLite's version and page layout
    # (CI's left nothing here), so leave the deleted rows in the file for sure.
    store._db.execute("PRAGMA secure_delete = OFF")
    for key, _dev, _start, old, _acts in rows:
        if old:
            store.delete(key)
    store.close()  # stopped before its tick: nothing on disk says so
    assert _left(db, rows)
    store = Store(db)
    assert store.dirty
    app = make_app(apple, store, Clock(10**9), db_path=db)
    assert await app.state.relay.vacuum_async()  # the first tick
    assert _left(db, rows) == []
    store.close()
    assert not Store(":memory:").dirty  # nothing to leave in memory


def test_f5_a_dead_start_address_marks_the_file():
    store = Store(":memory:")
    key = b"k" * 32
    store.upsert(key, "production", DEVICE, START, 1)
    store.gone_start_token(key, "e5" * 32, "production")  # not this row's
    assert not store.dirty
    store.gone_start_token(key, START, "production")
    assert store.dirty


# --- minors -----------------------------------------------------------------------


def _timed_vacuum(store, mono, took):
    real = store.vacuum

    def vacuum():
        mono.advance(took)
        return real()

    store.vacuum = vacuum


@pytest.mark.parametrize(
    "took, gap",
    [(0.02, VACUUM_GAP_MIN), (4.0, 80.0), (30.0, 600.0), (900.0, VACUUM_GAP_MAX)],
)
async def test_f_minor_vacuums_are_spaced_by_the_last_ones_duration(
    tmp_path, apple, took, gap
):
    mono = Clock(0.0)
    store = Store(str(tmp_path / "relay.db"))
    app = make_app(apple, store, Clock(10**9), monotonic=mono)
    relay = app.state.relay
    _timed_vacuum(store, mono, took)
    assert await relay.vacuum_async()  # the start's
    start = relay.vacuum_started
    store.dirty = True  # an outsider made the relay delete something
    mono.t = start + gap - 0.5
    assert not await relay.vacuum_async() and store.dirty
    mono.t = start + gap
    assert await relay.vacuum_async() and not store.dirty


async def test_f_minor_a_live_activity_churn_cannot_vacuum_more_than_the_gap(
    tmp_path, apple
):
    mono = Clock(0.0)
    store = Store(str(tmp_path / "relay.db"))
    app = make_app(apple, store, Clock(10**9), monotonic=mono)
    relay = app.state.relay
    _timed_vacuum(store, mono, 6.0)  # a large relay: 6 s each, a 120 s gap
    runs = 0
    for minute in range(120):  # a new token every minute, two hours
        store.put_activity(b"k" * 32, "a" * 32, f"{minute:064x}", minute)
        runs += await relay.vacuum_async()
        mono.advance(60)
    assert relay.vacuum_gap() == 120
    assert runs <= mono() / relay.vacuum_gap() + 1  # 1,379 in 1,380 before


@pytest.mark.parametrize("took, runs", [(0.02, True), (STOP_VACUUM_MAX + 1, False)])
async def test_f_minor_a_normal_stop_runs_an_owed_vacuum_that_fits(
    tmp_path, apple, took, runs
):
    store = Store(str(tmp_path / "relay.db"))
    app = create_app(
        Config(topic=TOPIC, fake_apple=True),
        apple,
        store=store,
        maintain_every=None,
    )
    relay = app.state.relay
    relay.vacuum_took = took
    ran = []
    real = store.vacuum
    store.vacuum = lambda: ran.append(1) or real()
    async with app.router.lifespan_context(app):
        assert store.dirty  # at the start
    assert bool(ran) is runs


def _jittered_times():
    rnd = random.Random(5870)
    return [(0, 0), (1, TRY_LATE), (30, TRY_LATE), (59, 60), (61, TRY_LATE)] + [
        (rnd.randrange(0, 600), rnd.randrange(0, TRY_LATE + 1)) for _ in range(10)
    ]


@pytest.mark.parametrize("after, late", _jittered_times())
async def test_f_minor_a_late_daily_try_still_finds_a_row_registered_after_the_last(
    apple, store, keys, after, late
):
    """The case the reader probed: a try, then a register ``after`` seconds
    later with its word lost, then the next try ``late`` seconds after it was
    due, with a purge just before it."""
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    relay = app.state.relay
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await computer.send_card("k-review", {}) == Result.NOT_REGISTERED
    last = clock()  # the last try: a card answered 404 starts the timer
    api.reachable = False
    clock.t = last + after
    assert await phone.register(DEVICE) == 200
    clock.t = last + DAILY_TRY + late
    relay.maintain()  # the purge, just before the try
    assert row(app, keys) is not None
    assert await computer.tick() == Result.SENT
    assert DAILY_TRY + TRY_LATE < Limits().unproven_ttl


def test_f_minor_no_push_beside_a_key_tells_the_computer():
    secret = e2e.new_push_secret()
    private, request = e2e.phone_request(secret, PID)
    full = e2e.computer_pair(secret, request).answer
    p = e2e.phone_pair(secret, private, {**full, "push": "none"})
    assert (p.outcome, p.message, p.tell_computer) == (
        "no_push",
        e2e.MSG_NOT_SET_UP,
        True,
    )
    bare = e2e.phone_pair(secret, private, {"push_contract": 3, "push": "none"})
    assert not bare.tell_computer  # no key: nothing to tell


# --- f6: the last round: the phone drops an old pairing; rows 1-8 replace nothing -


async def test_f6_after_a_re_pair_the_next_launch_does_not_register_the_old_token(
    apple, store
):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    old_keys, new_keys = pair(), pair()
    recorder, computer, api, old = await proven_row(app, clock, old_keys)
    api.reachable = False
    assert await old.register(DEVICE) == 200  # a word owed
    pairings = []
    assert await phone_paired(pairings, "f" * 32, old, identity_proven=True) == []
    new = PhoneClient(BASE, new_keys[1], Recorder(app))
    retired = await phone_paired(pairings, "f" * 32, new, identity_proven=True)
    assert retired == [old]  # the same computer
    assert old.dropped and old.keys is None and old.retired_token is None
    assert (old.owed_tell, old.unregister_owed) == (None, False)
    # Unregistered with the old token: nothing more is pushed to it.
    assert recorder.requests[-1][0].endswith("/v1/unregister")
    assert row(app, old_keys) is None
    before = len(recorder.requests)
    await old.launch(DEVICE)  # registers nothing, tells nothing
    assert await old.register(DEVICE) == 0
    assert await old.heard_switch(False, DEVICE) == 0
    assert await old.unregister() == 0 and not old.unregister_owed
    assert len(recorder.requests) == before
    assert api.told == [False]  # only the word from before the re-pair
    await new.launch(DEVICE)
    assert row(app, new_keys) is not None
    assert pairings == [("f" * 32, new)]
    other = PhoneClient(BASE, pair()[1], Recorder(app))  # another computer
    assert await phone_paired(pairings, "e" * 32, other, identity_proven=True) == []
    assert not new.dropped and len(pairings) == 2


@pytest.mark.parametrize("answer", ["none", 429, 503])
async def test_f6_a_replaced_pairing_owes_its_unregister_until_200(answer):
    calls, answers = [], [answer, answer, 200]

    async def post(url, headers, body):
        calls.append((url, headers["authorization"]))
        now = answers.pop(0)
        if now == "none":
            raise OSError("the relay cannot be reached")
        return now, {}, b"{}"

    keys = pair()[1]
    old = PhoneClient(BASE, keys, post)
    pairings = [("f" * 32, old)]
    new = PhoneClient(BASE, pair()[1], post)
    assert await phone_paired(pairings, "f" * 32, new, identity_proven=True) == [old]
    assert old.dropped and old.keys is None and old.unregister_owed
    assert pairings == [("f" * 32, old), ("f" * 32, new)]  # kept for the call
    await old.launch(DEVICE)
    assert old.unregister_owed and await old.register(DEVICE) == 0
    await old.launch(DEVICE)  # 200
    assert not old.unregister_owed and old.retired_token is None
    await old.launch(DEVICE)
    assert len(calls) == 3 and {url for url, _ in calls} == {BASE + "/v1/unregister"}
    assert all(keys.sender_token in auth for _, auth in calls)


async def test_f6_signed_out_ends_a_replaced_pairings_unregister():
    async def post(url, headers, body):
        return 503, {}, b"{}"

    old = PhoneClient(BASE, pair()[1], post)
    await old.retire()
    assert old.unregister_owed
    old.signed_out()
    assert old.retired_token is None and not old.unregister_owed


async def test_f6_a_fingerprint_without_its_proof_retires_nothing():
    """A made-up QR can carry a real computer's fingerprint: it is public."""
    calls = []

    async def post(url, headers, body):
        calls.append(url)
        return 200, {}, b"{}"

    real = PhoneClient(BASE, pair()[1], post)
    pairings = [("f" * 32, real)]
    made_up = PhoneClient(BASE, pair()[1], post)
    got = await phone_paired(pairings, "f" * 32, made_up, identity_proven=False)
    assert got == [] and calls == []
    assert not real.dropped and real.keys is not None
    assert pairings == [("f" * 32, real), ("f" * 32, made_up)]
    # A later pairing with the proof retires every one before it.
    proven = PhoneClient(BASE, pair()[1], post)
    got = await phone_paired(pairings, "f" * 32, proven, identity_proven=True)
    assert got == [real, made_up] and len(calls) == 2
    assert pairings == [("f" * 32, proven)]


async def test_f6_signed_out_drops_the_pairing(apple, store, keys):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    recorder, computer, api, phone = await proven_row(app, clock, keys)
    phone.unregister_owed, phone.owed_tell = True, False
    phone.signed_out()  # the computer answered "signed_out": true
    before = len(recorder.requests)
    await phone.launch(DEVICE)
    assert len(recorder.requests) == before
    assert phone.dropped and phone.keys is None
    assert (phone.owed_tell, phone.unregister_owed) == (None, False)


def _rows_1_to_4():
    secret = e2e.new_push_secret()
    _, with_push = e2e.phone_request(secret, PID)
    _, typed = e2e.phone_request(None, PID)
    old_version = {**with_push, "push_contract": 2}
    return {
        "1 typed code": (None, typed),
        "2 no secret on the computer": (None, with_push),
        "3 no push fields": (secret, typed),
        "4 version mismatch at the computer": (secret, old_version),
    }


@pytest.mark.parametrize("case", list(_rows_1_to_4()))
async def test_f6_rows_1_to_4_replace_and_revoke_nothing(apple, store, case):
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    old_keys = pair()
    recorder, old, api, phone = await proven_row(app, clock, old_keys)
    pairings = {PID: old}
    secret, request = _rows_1_to_4()[case]
    result = e2e.computer_pair(secret, request)
    assert result.outcome == "no_push" and result.phone_uid is None
    before = len(recorder.requests)
    assert await replace_pairing(pairings, result, None) is None
    assert pairings == {PID: old}  # both pairings stay
    assert len(recorder.requests) == before  # no unregister for the old one
    assert row(app, old_keys) is not None
