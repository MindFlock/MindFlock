"""The independent read of the relay hardening (THIRD-READ-RELAY-587.md): one
or more tests per finding (h1 … h7, the three minors, the test notes). Each
fails on the code before its fix (80f862182): run there, it fails for want of
the behaviour or of the name that carries it (CONTRACT.md §2.7, §4, §4.1,
§4.2, §6; DECISIONS.md D37, D40, D44–D50).
"""

from __future__ import annotations

import asyncio
import os
import random
import sqlite3
import threading
import time

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from mindflock_relay import e2e
from mindflock_relay.__main__ import main
from mindflock_relay.apns import BREAKER_SECONDS, TOKEN_RENEW_AFTER, ApnsPush
from mindflock_relay.apns import ApnsResult, HttpApns
from mindflock_relay.app import BUSY_RETRY_AFTER, create_app, maintenance_loop
from mindflock_relay.client import (
    DAILY_TRY,
    HELD,
    OFF,
    PROVE_RETRY,
    Answer,
    ComputerClient,
    PhoneClient,
    Result,
    answer,
    new_activity_id,
)
from mindflock_relay.config import Config, Limits
from mindflock_relay.store import BUSY_TIMEOUT, CLI_BUSY_TIMEOUT, Store

from .conftest import (
    BASE,
    COMPUTER_IP,
    DEVICE,
    DEVICE_2,
    START,
    TOPIC,
    Clock,
    Recorder,
    auth,
    pair,
)


def make_app(apple, store, clock, monotonic=None, **cfg):
    limits = cfg.pop("limits", Limits())
    return create_app(
        Config(topic=TOPIC, fake_apple=True, limits=limits, **cfg),
        apple,
        store=store,
        clock=clock,
        monotonic=monotonic or clock,
        maintain_every=None,
    )


def client(app, host=COMPUTER_IP):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(host, 1)), base_url=BASE
    )


class Computer:
    """The computer's own API as the phone reaches it (T-153)."""

    def __init__(self, client: ComputerClient) -> None:
        self.client, self.reachable, self.told = client, True, []

    async def tell(self, proven: bool) -> bool:
        if not self.reachable:
            raise ConnectionError("the computer cannot be reached")
        self.told.append(proven)
        try:  # the computer has the word; its own clear may still fail
            await self.client.phone_registered(proven)
        except ConnectionError:
            pass
        return True


def both_ends(app, clock, keys, post=None, is_on=lambda: True):
    recorder = Recorder(app)
    computer = ComputerClient(BASE, keys[0], post or recorder, is_on, clock=clock)
    api = Computer(computer)
    phone = PhoneClient(BASE, keys[1], recorder, tell=api.tell)
    return recorder, computer, api, phone


def row(app, keys):
    return app.state.relay.store.get(e2e.token_hash(keys[1].sender_token))


# --- h1: a deleted address leaves the database file -------------------------------


def _many_rows(tmp_path, seed, n=2000, kept_at=10**9):
    """A file database with ``n`` registrations of mixed shapes (push
    addresses of 32, 64 or 100 bytes, some with a start address, some with
    Live Activities), about half of them unproven and old. Seeded, so the
    pages come out the same on every run: seeds 1, 4 and 5 left deleted
    addresses in the file before the fix, by both paths (measured)."""
    rnd = random.Random(seed)

    def b(k):
        return bytes(rnd.getrandbits(8) for _ in range(k))

    db = str(tmp_path / "relay.db")
    store = Store(db)
    store._db.execute("PRAGMA synchronous = OFF")  # speed only: same pages
    rows = []
    store._db.execute("BEGIN")
    for _ in range(n):
        key, dev = b(32), b(rnd.choice([32, 32, 64, 100])).hex()
        start = b(32).hex() if rnd.random() < 0.5 else None
        old = rnd.random() < 0.5
        store._db.execute(
            "INSERT INTO registrations VALUES (?, 'production', ?, ?, 1, ?)",
            (key, dev, start, 0 if old else kept_at),
        )
        acts = []
        for _ in range(rnd.choice([0, 0, 1, 2])):
            acts.append(b(32).hex())
            store._db.execute(
                "INSERT INTO activities VALUES (?, ?, ?, ?)",
                (key, b(16).hex(), acts[-1], 1 if old else kept_at),
            )
        rows.append((key, dev, start, old, acts))
    store._db.execute("COMMIT")
    return store, db, rows


def _left(db, rows):
    data = open(db, "rb").read()
    hits = []
    for key, dev, start, old, acts in rows:
        if old:
            needles = [key, dev.encode()] + [a.encode() for a in acts]
            needles += [start.encode()] if start else []
            hits += [n[:6] for n in needles if n in data]
    return hits


@pytest.mark.parametrize("seed", [1, 4, 5])
@pytest.mark.parametrize("how", ["purge", "single_deletes"])
async def test_h1_thousands_of_rows_half_deleted_leave_nothing_in_the_file(
    tmp_path, apple, how, seed
):
    store, db, rows = _many_rows(tmp_path, seed)
    app = make_app(apple, store, Clock(10**9), db_path=db)
    relay = app.state.relay
    assert len(_left(db, rows)) > 1000  # positive control: all on disk
    if how == "purge":
        assert relay.maintain() == sum(r[3] for r in rows)  # purge, then VACUUM
    else:
        for key, _dev, _start, old, _acts in rows:
            if old:
                store.delete(key)  # unregister's own store call
        assert store.dirty
        assert await relay.vacuum_async()  # what the next minute's tick runs
    assert not store.dirty
    assert _left(db, rows) == []
    store.close()
    assert _left(db, rows) == []


async def test_h1_the_minute_tick_vacuums_after_a_single_delete(apple, store, clock):
    app = make_app(apple, store, clock)
    relay = app.state.relay
    loop = asyncio.create_task(maintenance_loop(relay, 3600, 0.01))
    await asyncio.sleep(0.05)  # the first pass, the hourly purge, is over
    store.upsert(b"k" * 32, "production", DEVICE, None, 1)
    store.delete(b"k" * 32)
    assert store.dirty
    try:
        for _ in range(200):  # a minute's tick, not the hourly purge
            await asyncio.sleep(0.01)
            if not store.dirty:
                break
    finally:
        loop.cancel()
    assert not store.dirty


def test_h1_only_a_write_that_removes_or_replaces_marks_the_file():
    store = Store(":memory:")
    key = b"k" * 32
    store.upsert(key, "production", DEVICE, START, 1)
    store.put_activity(key, "a" * 32, DEVICE_2, 1)
    store.touch(key, DEVICE, "production", 2)
    store.upsert(key, "production", DEVICE, START, 3)  # the same again
    store.put_activity(key, "a" * 32, DEVICE_2, 4)  # the same again
    store.touch_activity(key, "a" * 32, DEVICE_2, 5)
    assert not store.dirty
    for change in (
        lambda: store.upsert(key, "production", DEVICE, None, 6),  # start gone
        lambda: store.put_activity(key, "a" * 32, "e5" * 32, 7),  # replaced
        lambda: store.upsert(key, "production", DEVICE_2, None, 8),  # moved
        lambda: store.delete(key),
    ):
        store.dirty = False
        change()
        assert store.dirty
    store.dirty = False
    assert not store.delete(key) and not store.dirty  # nothing to remove


async def test_h1_requests_wait_for_a_vacuum_without_blocking_the_loop(
    tmp_path, apple, clock
):
    store = Store(str(tmp_path / "relay.db"))
    app = make_app(apple, store, clock)
    relay = app.state.relay
    store.upsert(b"k" * 32, "production", DEVICE, None, 1)
    store.delete(b"k" * 32)
    real, started, release = store.vacuum, threading.Event(), threading.Event()

    def gated():
        started.set()
        assert release.wait(5)
        return real()

    store.vacuum = gated
    keys = pair()
    http = client(app)
    vacuum = asyncio.create_task(relay.vacuum_async())
    while not started.is_set():
        await asyncio.sleep(0.005)
    assert (await asyncio.wait_for(http.get("/v1/health"), 1)).status_code == 200
    register = asyncio.create_task(
        http.post(
            "/v1/register",
            headers=auth(keys[1].sender_token),
            json={"env": "production", "device_token": DEVICE},
        )
    )
    while relay._waiting == 0:
        await asyncio.sleep(0.005)
    assert not register.done()
    release.set()
    assert await asyncio.wait_for(vacuum, 5)
    assert (await asyncio.wait_for(register, 2)).status_code == 200


@pytest.mark.parametrize("command", ["purge", "forget"])
def test_h1_the_operators_purge_and_forget_vacuum_before_they_return(
    tmp_path, monkeypatch, command
):
    # Kept rows were used "now", so the real clock's purge keeps them.
    store, db, rows = _many_rows(tmp_path, 4, kept_at=int(time.time()) + 10**6)
    store.close()
    monkeypatch.setenv("MFR_DB", db)
    gone = [r for r in rows if r[3]]
    umask = os.umask(0o022)
    try:
        if command == "purge":
            assert main(["purge"]) == 0
        else:
            for key, *_ in gone[:10]:
                assert main(["forget", "--push-id", key.hex()[:16]]) == 0
            gone = gone[:10]
    finally:
        os.umask(umask)
    assert _left(db, gone) == []


# --- h2: the proof is owed until a /v1/send is answered 202 ------------------------


async def test_h2_the_register_answer_says_whether_the_row_is_proven(http, keys, apple):
    h = auth(keys[1].sender_token)
    body = {"env": "production", "device_token": DEVICE}
    r = await http.post("/v1/register", json=body, headers=h)
    assert r.json() == {"ok": True, "proven": False}
    blob = e2e.seal(keys[0], e2e.aad_notify("clear"), {"v": 3}, e2e.NOTIFY_SIZES)
    send = {"kind": "clear", "c": blob}
    assert (await http.post("/v1/send", json=send, headers=h)).status_code == 202
    r = await http.post("/v1/register", json=body, headers=h)
    assert r.json() == {"ok": True, "proven": True}
    moved = {"env": "production", "device_token": DEVICE_2}
    r = await http.post("/v1/register", json=moved, headers=h)
    assert r.json() == {"ok": True, "proven": False}


async def test_h2_switching_off_then_on_proves_the_new_row(app, apple, clock, keys):
    """The phone unregisters and registers the same address again: the
    relay's answer says not proven, so the computer sends the clear (before,
    nothing was "fresh" or "missing" and the row died a day later)."""
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    assert row(app, keys).used_at > 0
    assert await phone.relay_off() == 200 and row(app, keys) is None
    clock.advance(60)
    assert await phone.relay_on(DEVICE) == 200
    assert api.told == [False, False]
    assert row(app, keys).used_at > 0 and not computer.unproven


async def test_h2_two_computers_both_prove_after_one_computers_410(apple, store, clock):
    """Computer 1's 410 deletes both pairings' rows (one phone). Computer 2
    saw no 404 or 410; the phone's word with ``proven: false`` makes it
    send its clear too."""
    app = make_app(apple, store, clock)
    ends = [both_ends(app, clock, pair()) for _ in range(2)]
    keys = [(e[1].keys, e[3].keys) for e in ends]
    for _, _, _, phone in ends:
        assert await phone.register(DEVICE) == 200
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await ends[0][1].send_card("k-review", {}) == Result.GONE
    assert row(app, keys[0]) is None and row(app, keys[1]) is None
    del apple.answers[DEVICE]
    clock.advance(600)
    for _, _, _, phone in ends:  # the next launch
        await phone.launch(DEVICE)
    assert ends[1][2].told == [False, False]
    assert row(app, keys[0]).used_at > 0 and row(app, keys[1]).used_at > 0
    clock.advance(Limits().unproven_ttl + 1)
    app.state.relay.maintain()
    assert row(app, keys[1]) is not None  # proven, so not purged


class Flaky:
    """A ``post`` that fails the first ``n`` calls one way, then passes."""

    def __init__(self, real, how: str, n: int = 1) -> None:
        self.real, self.how, self.n, self.calls = real, how, n, 0

    async def __call__(self, url, headers, body):
        self.calls += 1
        if self.calls <= self.n:
            if self.how == "network":
                raise ConnectionError("no route")
            status, code, retry = {
                "502": (502, "apple", None),
                "429": (429, "rate_limited", "900"),
                "503": (503, "busy", str(BUSY_RETRY_AFTER)),
            }[self.how]
            head = {"retry-after": retry} if retry else {}
            return status, head, ('{"error":"%s"}' % code).encode()
        return await self.real(url, headers, body)


@pytest.mark.parametrize("how", ["502", "429", "503", "network", "off"])
async def test_h2_a_failed_proving_clear_is_retried_until_202(
    app, apple, clock, keys, how
):
    switch = {"on": how != "off"}
    recorder = Recorder(app)
    flaky = Flaky(recorder, "502" if how == "off" else how, 0 if how == "off" else 1)
    _, computer, api, phone = both_ends(
        app, clock, keys, post=flaky, is_on=lambda: switch["on"]
    )
    assert await phone.register(DEVICE) == 200
    assert api.told == [False] and phone.owed_tell is None  # the word landed
    assert computer.unproven and row(app, keys).used_at == 0  # owed, on disk
    assert await computer.tick() is None  # not due at once: no loop
    wait = 900 if how == "429" else PROVE_RETRY
    clock.advance(wait - 1)
    assert await computer.tick() is None
    switch["on"] = True
    clock.advance(1)
    assert await computer.tick() == Result.SENT
    assert not computer.unproven and row(app, keys).used_at > 0


async def test_h2_a_live_activity_202_proves_nothing_and_ends_no_hold(
    app, apple, clock, keys
):
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE, la_start_token=START) == 200
    computer.unproven = True  # as after a 404 whose daily clear is pending
    computer.tried_at, computer.retry_in = clock(), DAILY_TRY
    aid = new_activity_id()
    assert await computer.activity("start", aid, {"x": 1}) == Result.SENT
    assert computer.unproven and computer.tried_at == clock()
    computer.gone = True
    assert await computer.activity("start", new_activity_id(), {}) == HELD


# --- h3: the daily clear always finds a registration made since the last try -------


def _register_times():
    day = DAILY_TRY
    fixed = [0, 1, 59, 600, 3599, 3600, 6 * 3600, day - 1, day, day + 1]
    fixed += [day + 600, 2 * day - 1, 2 * day, 2 * day + 1, 3 * day - 7]
    rnd = random.Random(587)
    return fixed + [rnd.randrange(0, 3 * day) for _ in range(15)]


@pytest.mark.parametrize("offset", _register_times())
async def test_h3_a_daily_clear_finds_any_row_registered_since_the_last_try(
    apple, store, keys, offset
):
    """A 410 at t0; the phone registers again at t0 + ``offset`` and its word
    is lost (and registers again at a few later launches, which does not
    restart the row's day). The relay purges at every step, before the
    computer's timer, the worst order. The computer's clears go at exactly
    t0 + k days, and the first one after the register proves the row before
    the relay would delete it."""
    clock = Clock(1_800_000_000.0)
    app = make_app(apple, store, clock)
    relay = app.state.relay
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    t0 = clock()
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(t0 * 1000))
    assert await computer.send_card("k-review", {}) == Result.GONE
    del apple.answers[DEVICE]
    api.reachable = False

    registered = t0 + offset
    launches = [registered, registered + 3600, registered + 20 * 3600]
    tries = [t0 + k * DAILY_TRY for k in range(1, 6)]
    expiry = registered + Limits().unproven_ttl + 1  # first second it may go
    events = sorted(set(launches + tries + [expiry]))
    sent_at = []
    for at in events:
        clock.t = at
        relay.maintain()  # the purge first, then the try, then the register:
        before = len(recorder.requests)  # the worst order in one second
        await computer.tick()
        if len(recorder.requests) > before:
            sent_at.append(at)
        if not computer.held():
            break
        if at in launches:
            assert await phone.register(DEVICE) == 200
    assert not computer.held() and not computer.unproven
    reg = row(app, keys)
    assert reg is not None and reg.used_at > 0
    proof = sent_at[-1]
    assert proof - registered <= DAILY_TRY  # within the row's one day
    assert all((t - t0) % DAILY_TRY == 0 for t in sent_at)  # exactly daily


# --- h4: every case of the pair response ------------------------------------------


PID = bytes(range(16))  # this phone's id (CONTRACT.md §2.9)


def _qr():
    return e2e.new_push_secret()


def test_h4_typed_code_has_no_push_fields_and_no_version_message():
    private, request = e2e.phone_request(None, PID)
    assert private is None and request == {"phone_uid": PID.hex()}  # no push field
    c = e2e.computer_pair(None, request)
    assert (c.outcome, c.answer, c.message, c.keys) == ("no_push", {}, None, None)
    p = e2e.phone_pair(None, None, c.answer)
    assert (p.outcome, p.message, p.tell_computer) == ("no_push", None, False)
    # Checked before the version: a typed-code phone ignores any push field.
    p = e2e.phone_pair(None, None, {"push_contract": 2, "push_public_key": "00"})
    assert (p.outcome, p.message) == ("no_push", None)


def test_h4_a_computer_without_the_secret_answers_no_push_never_update():
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    c = e2e.computer_pair(None, request)  # the QR screen closed meanwhile
    assert c.outcome == "no_push" and c.private is None
    assert c.answer == {"push_contract": 3, "push": "none"} and c.message is None
    p = e2e.phone_pair(secret, private, c.answer)
    assert (p.outcome, p.message, p.tell_computer) == (
        "no_push",
        e2e.MSG_NOT_SET_UP,
        False,
    )


def test_h4_a_request_without_push_fields_gets_none_back():
    c = e2e.computer_pair(_qr(), {})
    assert (c.outcome, c.answer, c.message) == ("no_push", {}, None)


@pytest.mark.parametrize("theirs", [None, 2, 4, "3"])
def test_h4_only_the_computer_sees_a_version_mismatch(theirs):
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    if theirs is None:
        del request["push_contract"]  # a version 2 phone, or removed in transit
    else:
        request["push_contract"] = theirs
    c = e2e.computer_pair(secret, request)
    assert (c.outcome, c.message, c.private) == ("no_push", e2e.MSG_VERSION, None)
    assert c.answer == {"push_contract": 3, "push": "none"}
    # This phone sent 3: it reads the explicit "no push", never a forgery.
    p = e2e.phone_pair(secret, private, c.answer)
    assert (p.outcome, p.message, p.tell_computer, p.keys) == (
        "no_push",
        e2e.MSG_NOT_SET_UP,
        False,
        None,
    )


@pytest.mark.parametrize("theirs", [None, 2, 4])
def test_h4_only_the_phone_sees_a_version_mismatch_and_tells_the_computer(theirs):
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    c = e2e.computer_pair(secret, request)
    assert c.outcome == "push" and c.keys is not None  # the computer made a key
    answer_ = dict(c.answer)
    if theirs is None:
        del answer_["push_contract"]
    else:
        answer_["push_contract"] = theirs
    p = e2e.phone_pair(secret, private, answer_)
    assert (p.outcome, p.message, p.tell_computer, p.keys) == (
        "no_push",
        e2e.MSG_VERSION,
        True,  # the computer must hear "no push" and delete its key
        None,
    )


def test_h4_both_see_a_version_mismatch():
    secret = _qr()
    private, _ = e2e.phone_request(secret, PID)
    # A computer of another version that saw this phone's 3 as foreign.
    p = e2e.phone_pair(secret, private, {"push_contract": 4, "push": "none"})
    assert (p.outcome, p.message, p.tell_computer) == (
        "no_push",
        e2e.MSG_VERSION,
        False,  # it made no key: nothing to tell
    )


def test_h4_no_push_wins_over_a_key_beside_it():
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    full = e2e.computer_pair(secret, request).answer
    p = e2e.phone_pair(secret, private, {**full, "push": "none"})
    assert (p.outcome, p.keys) == ("no_push", None)
    assert p.tell_computer  # a key beside it: the computer may hold one


def test_h4_a_bad_proof_at_the_computer_refuses_the_whole_pairing():
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    c = e2e.computer_pair(_qr(), request)  # proof made with another secret
    assert (c.outcome, c.status, c.answer, c.private, c.message) == (
        "refuse",
        403,
        {"error": "pair_refused"},
        None,
        e2e.MSG_REFUSED,
    )


@pytest.mark.parametrize(
    "spoil",
    ["proof", "key", "missing_key", "missing_proof"],
)
def test_h4_a_bad_or_partial_answer_at_the_phone_refuses_the_pairing(spoil):
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    answer_ = dict(e2e.computer_pair(secret, request).answer)
    if spoil == "proof":
        answer_["push_key_proof"] = "00" * 32
    elif spoil == "key":
        answer_["push_public_key"] = e2e.public_bytes(
            e2e.X25519PrivateKey.generate()
        ).hex()
    else:
        del answer_[
            {"missing_key": "push_public_key", "missing_proof": "push_key_proof"}[spoil]
        ]
    p = e2e.phone_pair(secret, private, answer_)
    assert (p.outcome, p.message, p.keys) == ("refuse", e2e.MSG_REFUSED_PHONE, None)


def test_h4_a_good_pairing_gives_both_ends_the_same_keys():
    secret = _qr()
    private, request = e2e.phone_request(secret, PID)
    c = e2e.computer_pair(secret, request)
    p = e2e.phone_pair(secret, private, c.answer)
    assert c.outcome == p.outcome == "push" and p.message is None
    assert c.keys == p.keys and not p.tell_computer


# --- h5: an owed unregister and switching the relay on again ----------------------


async def _phone_with_limited_unregister(apple, store, clock):
    app = make_app(apple, store, clock, limits=Limits(source_burst=2, source_rate=0.1))
    keys = pair()
    phone = PhoneClient(BASE, keys[1], Recorder(app))
    return app, keys, phone


async def test_h5_switching_on_again_cancels_an_unregister_owed_for_off(
    apple, store, clock
):
    app, keys, phone = await _phone_with_limited_unregister(apple, store, clock)
    assert await phone.register(DEVICE) == 200
    assert await phone.relay_off() == 200
    assert await phone.relay_off() == 429 and phone.unregister_owed
    assert await phone.register(DEVICE) == 0  # off: never registers
    clock.advance(30)
    assert await phone.relay_on(DEVICE) == 200 and not phone.unregister_owed
    clock.advance(30)
    await phone.launch(DEVICE)  # before: the owed unregister deleted the row
    assert row(app, keys) is not None


async def test_h5_removing_a_computer_is_final(apple, store, clock):
    app, keys, phone = await _phone_with_limited_unregister(apple, store, clock)
    assert await phone.register(DEVICE) == 200
    assert await phone.register(DEVICE) == 200
    assert await phone.remove() == 429 and phone.unregister_owed
    assert await phone.relay_on(DEVICE) == 0 and phone.unregister_owed
    assert await phone.register(DEVICE) == 0
    assert row(app, keys) is not None
    clock.advance(30)
    await phone.launch(DEVICE)
    assert not phone.unregister_owed and row(app, keys) is None
    clock.advance(30)
    await phone.launch(DEVICE)
    assert row(app, keys) is None  # never registers again


# --- h6: another process holding the database -------------------------------------


def _file_app(tmp_path, apple, clock):
    db = str(tmp_path / "relay.db")
    store = Store(db)
    return db, store, make_app(apple, store, clock, db_path=db)


async def test_h6_a_locked_database_answers_503_busy_at_once(tmp_path, apple, clock):
    db, store, app = _file_app(tmp_path, apple, clock)
    keys = pair()
    other = sqlite3.connect(db, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")  # an operator's shell, a backup tool
    try:
        started = time.monotonic()
        r = await client(app).post(
            "/v1/register",
            headers=auth(keys[1].sender_token),
            json={"env": "production", "device_token": DEVICE},
        )
        took = time.monotonic() - started
    finally:
        other.execute("ROLLBACK")
        other.close()
    assert r.status_code == 503 and r.json() == {"error": "busy"}
    assert r.headers["retry-after"] == str(BUSY_RETRY_AFTER)
    # Its 0.2 s busy wait, not the 5 s one a CLI waits (as before): the
    # bound sits half way, room both for a busy runner and from the fault.
    assert took < (BUSY_TIMEOUT + CLI_BUSY_TIMEOUT) / 2  # before: 5 s, then 500
    got = answer(r.status_code, r.headers, r.content)
    assert got == Answer(Result.BUSY, 503, "busy", BUSY_RETRY_AFTER)


async def test_h6_a_delivered_push_is_202_and_its_proof_is_written_later(
    tmp_path, apple, clock
):
    db, store, app = _file_app(tmp_path, apple, clock)
    relay = app.state.relay
    keys = pair()
    h = auth(keys[1].sender_token)
    http = client(app)
    body = {"env": "production", "device_token": DEVICE}
    assert (await http.post("/v1/register", json=body, headers=h)).status_code == 200
    reader = sqlite3.connect(db, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT COUNT(*) FROM registrations").fetchone()  # SHARED lock
    try:
        blob = e2e.seal(keys[0], e2e.aad_notify("clear"), {"v": 3}, e2e.NOTIFY_SIZES)
        r = await http.post("/v1/send", json={"kind": "clear", "c": blob}, headers=h)
        assert r.status_code == 202 and len(apple.sent) == 1  # Apple took it
        assert relay.owed  # the proof waits for the database
        relay.write_owed()
        assert relay.owed  # still held by the reader
    finally:
        reader.execute("COMMIT")
        reader.close()
    relay.write_owed()  # the next minute's tick
    assert not relay.owed and store.get(e2e.token_hash(keys[1].sender_token)).used_at
    store.close()


# --- h7: the 403 breaker and the token's age run on the monotonic clock -----------


def _apns(answers, wall, mono):
    seen = []

    def apple(request):
        seen.append(request)
        status, body = answers.pop(0) if answers else (200, {})
        return httpx.Response(status, json=body)

    sender = HttpApns(
        httpx.AsyncClient(transport=httpx.MockTransport(apple)),
        ec.generate_private_key(ec.SECP256R1()),  # throwaway, this run only
        "KEYID12345",
        "TEAMID1234",
        clock=wall,
        monotonic=mono,
    )
    return sender, seen


PUSH = ApnsPush("production", DEVICE, "alert", TOPIC, 10, 1, b"{}")


async def test_h7_a_wall_clock_step_back_does_not_stretch_the_403_breaker():
    wall, mono = Clock(), Clock(500.0)
    sender, seen = _apns([(403, {"reason": "InvalidProviderToken"})], wall, mono)
    assert (await sender.send(PUSH)).status == 403
    wall.advance(-7200)  # the host's clock steps back two hours
    mono.advance(BREAKER_SECONDS)
    assert (await sender.send(PUSH)).status == 200 and len(seen) == 2


async def test_h7_token_age_is_monotonic_and_iat_is_wall_time():
    import base64
    import json

    wall, mono = Clock(1_800_000_000.0), Clock(500.0)
    sender, seen = _apns([], wall, mono)
    await sender.send(PUSH)
    wall.advance(-7200)  # a step back must not keep the token past its hour
    mono.advance(TOKEN_RENEW_AFTER)
    await sender.send(PUSH)

    def iat(request):
        claims = request.headers["authorization"].split()[1].split(".")[1]
        return json.loads(base64.urlsafe_b64decode(claims + "=="))["iat"]

    assert iat(seen[0]) == 1_800_000_000
    assert iat(seen[1]) == 1_800_000_000 - 7200  # renewed, with the wall time


# --- the minors -------------------------------------------------------------------


async def test_h_minor_a_daily_try_with_no_answer_is_tried_once_later(
    app, apple, clock, keys
):
    """Before, a network error left the hold's day where it was, so every
    card tried again, and two cards at once both went."""
    recorder = Recorder(app)
    flaky = Flaky(recorder, "network", n=1)
    _, computer, api, phone = both_ends(app, clock, keys, post=flaky)
    computer.gone = computer.unproven = True  # after a 410, a day ago
    computer.tried_at, computer.retry_in = clock() - DAILY_TRY, DAILY_TRY
    with pytest.raises(ConnectionError):
        await computer.tick()
    assert flaky.calls == 1
    assert await computer.send_card("k-review", {}) == HELD
    assert await computer.tick() is None and flaky.calls == 1
    clock.advance(PROVE_RETRY)
    results = await asyncio.gather(computer.tick(), computer.tick())
    assert flaky.calls == 2 and results.count(None) == 1  # one went
    assert Result.NOT_REGISTERED in results and computer.held()


def test_h_minor_a_wal_database_held_open_elsewhere_gives_the_plain_error(tmp_path):
    db = str(tmp_path / "relay.db")
    old = sqlite3.connect(db, isolation_level=None)
    assert old.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
    old.execute("CREATE TABLE t (x)")
    old.execute("BEGIN")
    old.execute("SELECT * FROM t").fetchall()
    try:
        with pytest.raises(RuntimeError, match="could not leave WAL mode"):
            Store(db)
    finally:
        old.execute("COMMIT")
        old.close()


async def test_h_minor_an_unregister_that_matches_nothing_writes_nothing(
    tmp_path, apple, clock
):
    db, store, app = _file_app(tmp_path, apple, clock)
    store.upsert(b"k" * 32, "production", DEVICE, None, 1)
    assert store.vacuum()  # the start's VACUUM (a file database starts dirty)
    before = open(db, "rb").read()
    r = await client(app).post("/v1/unregister", headers=auth(os.urandom(32).hex()))
    assert r.status_code == 200
    after = open(db, "rb").read()
    assert after[24:28] == before[24:28]  # SQLite's file change counter
    assert after == before and not store.dirty
    assert not os.path.exists(db + "-journal")
    store.close()


def test_h_minor_off_returns_before_any_proving_state_changes(keys):
    """The switch off: a proving clear makes no request and stays owed."""
    calls = []

    async def post(*a):
        calls.append(a)
        return 202, {}, b"{}"

    computer = ComputerClient(BASE, keys[0], post, lambda: False, clock=Clock())
    assert asyncio.run(computer.phone_registered(False)) == OFF
    assert calls == [] and computer.unproven and computer.tried_at is not None


async def test_h6_a_busy_database_gives_back_the_sources_day_token(
    tmp_path, apple, clock
):
    db, store, app = _file_app(tmp_path, apple, clock)
    relay = app.state.relay
    source = relay.source_key(COMPUTER_IP)
    keys = pair()
    real, calls = store.upsert, []
    busy_error = sqlite3.OperationalError("database is locked")
    busy_error.sqlite_errorcode = sqlite3.SQLITE_BUSY

    def locked_upsert(*args):
        calls.append(args)
        raise busy_error

    store.upsert = locked_upsert
    assert relay.per_source_new.take(source) is None  # an entry to watch
    level = relay.per_source_new._b[source][0]
    r = await client(app).post(
        "/v1/register",
        headers=auth(keys[1].sender_token),
        json={"env": "production", "device_token": DEVICE},
    )
    assert r.status_code == 503 and r.json() == {"error": "busy"} and calls
    assert relay.per_source_new._b[source][0] == level  # given back
    store.upsert = real
    store.close()


def test_h2_a_proof_owed_but_never_scheduled_is_due_at_once(keys):
    computer = ComputerClient(BASE, keys[0], None, lambda: True, clock=Clock())
    computer.unproven = True  # as loaded from disk without a schedule
    assert computer.due()
