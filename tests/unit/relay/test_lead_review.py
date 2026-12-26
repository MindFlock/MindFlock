"""The lead's review of the relay hardening (LEAD-REVIEW-587.md): one or more
tests per item (r1 … r10). Each fails on the code before its fix
(CONTRACT.md §2.6, §2.7, §4.1, §4.2; DECISIONS.md D13, D36, D37, D38).
"""

from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
import time

import httpx
import pytest

from mindflock_relay import e2e, logfiles
from mindflock_relay.__main__ import main
from mindflock_relay.apns import ApnsResult
from mindflock_relay.app import create_app
from mindflock_relay.client import (
    DAILY_TRY,
    HELD,
    Answer,
    ComputerClient,
    PhoneClient,
    Result,
    new_activity_id,
)
from mindflock_relay.config import Config, Limits
from mindflock_relay.ratelimit import Buckets
from mindflock_relay.store import Store

from .conftest import (
    BASE,
    COMPUTER_IP,
    DEVICE,
    DEVICE_2,
    RELAY_DIR,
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


def token() -> str:
    return os.urandom(32).hex()


# --- r1: after a 410 nothing stops for good --------------------------------------


class Computer:
    """The computer's own API, as the phone reaches it (T-153): ``tell``
    hands the phone's word to ``ComputerClient.phone_registered``."""

    def __init__(self, client: ComputerClient) -> None:
        self.client, self.reachable, self.told = client, True, []

    async def tell(self, proven: bool) -> bool:
        if not self.reachable:
            raise ConnectionError("the computer cannot be reached")
        self.told.append(proven)
        await self.client.phone_registered(proven)
        return True


def both_ends(app, clock, keys):
    recorder = Recorder(app)
    computer = ComputerClient(BASE, keys[0], recorder, lambda: True, clock=clock)
    api = Computer(computer)
    phone = PhoneClient(BASE, keys[1], recorder, tell=api.tell)
    return recorder, computer, api, phone


async def test_r1_after_a_410_pushes_are_held_but_a_daily_clear_heals_a_lost_word(
    app, apple, clock, keys
):
    """The phone registers again but its word to the computer is lost: the
    computer's timer sends a clear a day after the 410, and every day after,
    and the one that finds the new registration ends the hold by itself."""
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    assert api.told == [False] and len(apple.sent) == 1  # the proving clear
    assert not computer.unproven

    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Answer(Result.GONE, 410, "gone")
    asked = len(recorder.requests)
    clock.advance(DAILY_TRY - 1)
    assert await computer.send_card("k-review", {}) == HELD
    assert await computer.tick() is None  # not due yet
    assert len(recorder.requests) == asked  # held: no request at all

    clock.advance(1)  # a day: the timer's clear, and no registration yet
    assert await computer.send_card("k-review", {}) == HELD  # cards never try
    assert await computer.tick() == Result.NOT_REGISTERED
    assert len(recorder.requests) == asked + 1
    assert await computer.tick() is None and computer.held()  # another day

    # The phone registers again (Apple took the address back), but the
    # computer cannot be reached: the word stays owed.
    del apple.answers[DEVICE]
    api.reachable = False
    clock.advance(3600)
    assert await phone.register(DEVICE) == 200
    assert phone.owed_tell is False and api.told == [False]
    assert await computer.send_card("k-review", {}) == HELD

    clock.advance(DAILY_TRY - 3600)  # the day's clear finds the registration
    assert await computer.tick() == Result.SENT
    assert not computer.held() and not computer.unproven
    assert await computer.send_card("k-review", {}) == Result.SENT  # no hold

    api.reachable = True  # next contact: the owed word arrives, once
    await phone.contact_computer()
    assert phone.owed_tell is None and api.told == [False, False]
    await phone.contact_computer()
    assert api.told == [False, False]


async def test_r1_the_phones_word_ends_the_hold_at_once_and_proves_the_new_row(
    app, apple, clock, keys, relay
):
    """After a 410 the phone registers (a new address, or the same one: the
    relay deleted the row either way) and tells the computer that the answer
    said not proven: sending goes on now, and the computer's clear proves it."""
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Result.GONE
    assert computer.held()

    clock.advance(60)
    del apple.answers[DEVICE]
    assert await phone.register(DEVICE) == 200
    assert api.told == [False, False] and phone.owed_tell is None
    assert not computer.held()
    assert apple.sent[-1].push_type == "background"  # the computer's clear
    reg = relay.store.get(e2e.token_hash(keys[1].sender_token))
    assert reg.used_at > 0  # proven, so not deleted a day from now
    assert await computer.send_card("k-review", {}) == Result.SENT

    # A word that says proven sends nothing.
    sent = len(apple.sent)
    assert await phone.register(DEVICE) == 200
    assert api.told[-1] is True and len(apple.sent) == sent


async def test_r1_an_owed_word_is_the_latest_answer(app, apple, clock, keys):
    recorder, computer, api, phone = both_ends(app, clock, keys)
    api.reachable = False
    assert await phone.register(DEVICE) == 200
    assert phone.owed_tell is False
    assert await phone.register(DEVICE_2) == 200
    assert phone.owed_tell is False
    api.reachable = True
    await phone.contact_computer()
    assert api.told == [False] and phone.owed_tell is None
    assert not computer.unproven  # the clear proved it


async def test_r1_a_clock_step_back_never_holds_longer(apple, store, clock, keys):
    # The relay's limits run on their own monotonic clock (r9), so only the
    # computer's clock steps here.
    app = make_app(apple, store, clock, monotonic=Clock(1000.0))
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Result.GONE
    clock.advance(-3600)  # the computer's clock steps back an hour
    asked = len(recorder.requests)
    assert await computer.tick() == Result.NOT_REGISTERED  # due at once
    assert len(recorder.requests) == asked + 1


async def test_r1_unregister_is_never_held(app, apple, clock, keys):
    recorder, computer, api, phone = both_ends(app, clock, keys)
    assert await phone.register(DEVICE) == 200
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Result.GONE
    assert await computer.unregister() == Result.SENT


# --- r2: a forged key and an old version are told apart ---------------------------


def _pairing():
    secret = e2e.new_push_secret()
    c_pub = e2e.public_bytes(e2e.X25519PrivateKey.generate())
    p_pub = e2e.public_bytes(e2e.X25519PrivateKey.generate())
    return secret, c_pub, p_pub


def test_r2_a_forged_key_refuses_the_pairing_not_only_push():
    secret, c_pub, p_pub = _pairing()
    forged = e2e.public_bytes(e2e.X25519PrivateKey.generate())
    request = e2e.pair_request_fields(secret, p_pub, bytes(16))
    request["push_public_key"] = forged.hex()  # swapped in transit
    with pytest.raises(e2e.E2EError) as caught:
        e2e.accept_pair_request(secret, request)
    assert not isinstance(caught.value, e2e.ContractMismatch)
    response = e2e.pair_response_fields(secret, c_pub, p_pub)
    response["push_public_key"] = forged.hex()
    with pytest.raises(e2e.E2EError) as caught:
        e2e.accept_pair_response(secret, p_pub, response)
    assert not isinstance(caught.value, e2e.ContractMismatch)
    malformed = dict(request, push_key_proof="zz")
    with pytest.raises(e2e.E2EError) as caught:
        e2e.accept_pair_request(secret, malformed)
    assert not isinstance(caught.value, e2e.ContractMismatch)


def test_r2_an_old_version_only_means_no_push():
    secret, c_pub, p_pub = _pairing()
    old_request = e2e.pair_request_fields(secret, p_pub, bytes(16))
    del old_request["push_contract"]
    with pytest.raises(e2e.ContractMismatch):
        e2e.accept_pair_request(secret, old_request)
    newer = dict(e2e.pair_response_fields(secret, c_pub, p_pub), push_contract=4)
    with pytest.raises(e2e.ContractMismatch):
        e2e.accept_pair_response(secret, p_pub, newer)
    assert issubclass(e2e.ContractMismatch, e2e.E2EError)


def test_r2_removing_the_field_in_transit_turns_refusal_into_no_push():
    """What §2.7 and D36 now say: the version is checked before the proof and
    is outside it, so whoever swaps a key and also removes ``push_contract``
    gets "pair without push" instead of "refuse the whole pairing"."""
    secret, c_pub, p_pub = _pairing()
    request = e2e.pair_request_fields(secret, p_pub, bytes(16))
    request["push_public_key"] = e2e.public_bytes(e2e.X25519PrivateKey.generate()).hex()
    del request["push_contract"]
    with pytest.raises(e2e.ContractMismatch):
        e2e.accept_pair_request(secret, request)
    contract = (RELAY_DIR / "CONTRACT.md").read_text()
    decisions = (RELAY_DIR / "DECISIONS.md").read_text()
    assert 'turns "refuse the whole pairing" into "pair without push"' in (
        " ".join(contract.split())
    )
    assert 'turns "refuse the whole pairing" into "pair without push"' in (
        " ".join(decisions.split())
    )


# --- r4: deleted addresses stay in no database file --------------------------------


class FileWorld:
    """A relay on a file database, with one phone registered: its push
    address, start address and one Live Activity address are all unique to
    this run, so finding any of them in a file is a leak."""

    def __init__(self, tmp_path, apple, clock):
        self.dir = tmp_path
        self.db = str(tmp_path / "relay.db")
        self.store = Store(self.db)
        self.app = make_app(apple, self.store, clock, db_path=self.db)
        self.relay = self.app.state.relay
        self.http = client(self.app)
        self.keys = pair()[1]
        self.device, self.start, self.activity = token(), token(), token()
        self.reg_key = e2e.token_hash(self.keys.sender_token)

    async def register(self):
        h = auth(self.keys.sender_token)
        r = await self.http.post(
            "/v1/register",
            json={
                "env": "production",
                "device_token": self.device,
                "la_start_token": self.start,
            },
            headers=h,
        )
        assert r.status_code == 200
        r = await self.http.post(
            "/v1/activity/token",
            json={"activity_id": new_activity_id(), "token": self.activity},
            headers=h,
        )
        assert r.status_code == 200
        assert self.found(), "positive control: the addresses are on disk"

    def files(self):
        names = sorted(n for n in os.listdir(self.dir) if n.startswith("relay.db"))
        assert "relay.db" in names
        return names

    def found(self, needles=None):
        needles = needles or [
            self.device.encode(),
            self.start.encode(),
            self.activity.encode(),
            self.reg_key,
        ]
        hits = []
        for name in self.files():
            data = (self.dir / name).read_bytes()
            hits += [(name, n[:6]) for n in needles if n in data]
        return hits


@pytest.mark.parametrize("how", ["unregister", "purge", "forget", "apple_410"])
async def test_r4_a_deleted_address_is_in_no_file_sqlite_leaves(
    tmp_path, apple, clock, monkeypatch, how
):
    w = FileWorld(tmp_path, apple, clock)
    await w.register()
    if how == "unregister":
        r = await w.http.post("/v1/unregister", headers=auth(w.keys.sender_token))
        assert r.status_code == 200
    elif how == "purge":
        clock.advance(Limits().unproven_ttl + 1)  # never carried a notification
        assert w.relay.maintain() == 1
    elif how == "forget":
        monkeypatch.setenv("MFR_DB", w.db)
        umask = os.umask(0o022)
        try:
            assert main(["forget", "--push-id", w.reg_key.hex()[:16]]) == 0
        finally:
            os.umask(umask)
    else:
        apple.answers[w.device] = ApnsResult(410, "Unregistered", None)
        r = await w.http.post(
            "/v1/send",
            json={
                "kind": "k-review",
                "c": e2e.seal(
                    w.keys,
                    e2e.aad_notify("k-review"),
                    {"v": 3},
                    e2e.NOTIFY_SIZES,
                ),
            },
            headers=auth(w.keys.sender_token),
        )
        assert r.status_code == 410
    assert w.store.get(w.reg_key) is None
    assert w.found() == []  # while the relay still has the file open
    w.store.close()
    assert w.found() == []


async def test_r4_an_old_push_address_replaced_by_a_new_one_is_gone_too(
    tmp_path, apple, clock
):
    w = FileWorld(tmp_path, apple, clock)
    await w.register()
    r = await w.http.post(
        "/v1/register",
        json={"env": "production", "device_token": token()},
        headers=auth(w.keys.sender_token),
    )
    assert r.status_code == 200
    # The move drops the start address and the Live Activities too.
    assert w.found([w.device.encode(), w.start.encode(), w.activity.encode()]) == []


def test_r4_a_reader_cannot_keep_a_deleted_address(tmp_path, apple, clock):
    """With WAL a checkpoint cannot finish while another connection reads, so
    the deleted row stayed in the -wal file. With the rollback journal the
    delete waits for the reader (the relay's short busy timeout, D48), and
    then nothing of the row is left anywhere. A reader that holds on longer
    makes the delete fail instead (``test_hardening_read.py::test_h6_*``)."""
    db = str(tmp_path / "relay.db")
    store = Store(db)
    device = token()
    store.upsert(b"k" * 32, "production", device, None, 1)
    reader = sqlite3.connect(db, isolation_level=None)
    reader.execute("BEGIN")
    assert reader.execute("SELECT COUNT(*) FROM registrations").fetchone() == (1,)
    done = threading.Event()
    worker = threading.Thread(target=lambda: (store.delete(b"k" * 32), done.set()))
    worker.start()
    time.sleep(0.05)  # inside the busy timeout
    reader.execute("COMMIT")
    worker.join(5)
    assert done.is_set()
    reader.close()
    store.vacuum()  # what the relay's next tick does (D37)
    for name in os.listdir(tmp_path):
        assert device.encode() not in (tmp_path / name).read_bytes(), name
    store.close()


def test_r4_freed_pages_inside_the_database_are_zeroed(tmp_path):
    """Hundreds of rows span many pages; deleting them all puts those pages
    on SQLite's free list. secure_delete = ON (not FAST) zeroes them."""
    db = str(tmp_path / "relay.db")
    store = Store(db)
    devices = [token() for _ in range(400)]
    for i, device in enumerate(devices):
        store.upsert(i.to_bytes(32, "big"), "production", device, token(), 1)
    assert os.path.getsize(db) > 20 * 4096
    for i in range(len(devices)):
        store.delete(i.to_bytes(32, "big"))
    store.close()
    data = (tmp_path / "relay.db").read_bytes()
    assert not [d for d in devices if d.encode() in data]


def test_r4_a_database_left_in_wal_mode_is_turned_back(tmp_path):
    """A database a WAL build left behind, with its -wal file still on disk
    (as after a crash): the store folds the WAL in, leaves WAL mode, and the
    -wal file is gone. Before this test was fixed, ``close()`` had already
    removed the -wal file, so its last assertion could not fail."""
    db = tmp_path / "relay.db"
    old = sqlite3.connect(db, isolation_level=None)
    assert old.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
    old.execute("PRAGMA wal_autocheckpoint = 0")  # keep the row in the WAL
    old.execute("CREATE TABLE t (x)")
    old.execute("INSERT INTO t VALUES ('only in the wal')")
    saved = {n: (tmp_path / n).read_bytes() for n in ("relay.db", "relay.db-wal")}
    old.close()  # checkpoints and removes the -wal file
    for name, data in saved.items():  # put back the files a crash leaves
        (tmp_path / name).write_bytes(data)
    assert (tmp_path / "relay.db-wal").exists()
    assert b"only in the wal" not in (tmp_path / "relay.db").read_bytes()

    store = Store(str(db))
    assert store._x("PRAGMA journal_mode").fetchone() == ("delete",)
    assert store._x("SELECT x FROM t").fetchall() == [("only in the wal",)]
    store.close()
    assert not os.path.exists(str(db) + "-wal")


# --- r5: the database files are the relay's own ------------------------------------


def _mode(path) -> int:
    return os.stat(path).st_mode & 0o777


def test_r5_the_database_and_its_journal_are_private_whatever_the_umask(tmp_path):
    umask = os.umask(0o022)
    try:
        db = str(tmp_path / "relay.db")
        store = Store(db)
        assert _mode(db) == 0o600
        store._db.execute("BEGIN IMMEDIATE")
        store._db.execute(
            "INSERT INTO registrations VALUES (?, 'production', ?, NULL, 1, 0)",
            (b"k" * 32, DEVICE),
        )
        assert _mode(db + "-journal") == 0o600  # SQLite copies the db's mode
        store._db.execute("ROLLBACK")
        store.close()

        loose = tmp_path / "old.db"
        loose.write_bytes(b"")
        os.chmod(loose, 0o644)
        Store(str(loose)).close()
        assert _mode(loose) == 0o600
    finally:
        os.umask(umask)


def test_r5_main_sets_a_private_umask_first(tmp_path, monkeypatch):
    monkeypatch.setenv("MFR_DB", str(tmp_path / "relay.db"))
    umask = os.umask(0o022)
    try:
        assert main(["stats"]) == 0
        assert os.umask(0o022) == 0o077
    finally:
        os.umask(umask)
    assert _mode(tmp_path / "relay.db") == 0o600


# --- r6: the documented proxy writes no log -----------------------------------------


def _caddy_blocks(text):
    """The Caddyfile as nested blocks: a list of (words, children), where
    ``children`` is None for a line with no block. Enough of Caddy's syntax for
    the documented file (no quotes, snippets or imports)."""
    tokens = re.findall(r"[{}]|[^\s{}]+|\n", text)
    pos = 0

    def block():
        nonlocal pos
        out, words = [], []
        while pos < len(tokens):
            tok = tokens[pos]
            pos += 1
            if tok == "{":
                out.append((words, block()))
                words = []
            elif tok == "}":
                break
            elif tok == "\n":
                if words:
                    out.append((words, None))
                words = []
            else:
                words.append(tok)
        if words:
            out.append((words, None))
        return out

    return block()


def test_r6_the_documented_caddyfile_discards_caddys_own_log():
    """Static: reads the Caddyfile OPERATIONS.md shows, block by block (Caddy
    is not run here). The global options block, and only it, configures the
    log named ``default`` with ``output discard`` and nothing else; no site
    block has a ``log`` directive, which would start an access log."""
    ops = (RELAY_DIR / "OPERATIONS.md").read_text()
    caddyfile = re.search(r"`/etc/caddy/Caddyfile`:\n\n\s*```\n(.*?)```", ops, re.S)
    assert caddyfile, "OPERATIONS.md shows the Caddyfile"
    blocks = _caddy_blocks(caddyfile.group(1))
    (global_words, global_opts), *sites = blocks
    assert global_words == [], "the file starts with the global options block"
    logs = [(w, c) for w, c in global_opts if w and w[0] == "log"]
    assert logs == [(["log", "default"], [(["output", "discard"], None)])]
    assert sites and all(words and children for words, children in sites)

    def directives(children):
        for words, inner in children or []:
            yield words[0]
            yield from directives(inner)

    for words, children in sites:
        assert "log" not in set(directives(children)), words
    assert "Caddy then keeps no access log." not in ops


# --- r7: unregister always gets through the register limit ---------------------------


async def test_r7_unregister_is_not_held_by_the_register_limit(http, keys, relay):
    h = auth(keys[1].sender_token)
    body = {"env": "production", "device_token": DEVICE}
    for _ in range(int(relay.cfg.limits.register_burst)):
        assert (
            await http.post("/v1/register", json=body, headers=h)
        ).status_code == 200
    assert (await http.post("/v1/register", json=body, headers=h)).status_code == 429
    assert (await http.post("/v1/unregister", headers=h)).status_code == 200
    assert relay.store.get(e2e.token_hash(keys[1].sender_token)) is None
    # Nor does an unregister spend the register limit.
    other = auth(token())
    for _ in range(5):
        assert (await http.post("/v1/unregister", headers=other)).status_code == 200


async def test_r7_the_phone_calls_unregister_again_until_200(apple, store, clock, keys):
    app = make_app(apple, store, clock, limits=Limits(source_burst=2, source_rate=0.1))
    phone = PhoneClient(BASE, keys[1], Recorder(app))
    assert await phone.register(DEVICE) == 200
    assert await phone.unregister() == 200 and not phone.unregister_owed
    assert await phone.register(DEVICE) == 429  # the per-source limit
    assert await phone.unregister() == 429
    assert phone.unregister_owed  # it calls again after Retry-After
    clock.advance(10)
    assert await phone.unregister() == 200
    assert not phone.unregister_owed


# --- r8: a sign-up refused for everyone costs the source nothing ---------------------


async def test_r8_a_global_refusal_refunds_the_sources_day_token_exactly(
    apple, store, clock
):
    limits = Limits(
        source_new_registration_burst=3,
        source_new_registration_rate=1 / 86400,
        new_registration_burst=1,
        new_registration_rate=1 / 100,
    )
    app = make_app(apple, store, clock, limits=limits)
    http = client(app)

    async def sign_up():
        r = await http.post(
            "/v1/register",
            json={"env": "production", "device_token": token()},
            headers=auth(token()),
        )
        return r.status_code

    assert await sign_up() == 200  # source 2 left, global empty
    assert await sign_up() == 429  # global refuses: the source's token back
    assert await sign_up() == 429
    clock.advance(100)
    assert await sign_up() == 200  # source 1
    clock.advance(100)
    assert await sign_up() == 200  # source 0
    clock.advance(100)
    assert await sign_up() == 429  # the source's own allowance: 3, not more
    assert len(store._x("SELECT reg_key FROM registrations").fetchall()) == 3


async def test_r8_full_refunds_the_source_but_not_the_global_token(apple, store, clock):
    app = make_app(apple, store, clock, limits=Limits(max_registrations=1))
    relay, http = app.state.relay, client(app)
    body = lambda: {"env": "production", "device_token": token()}  # noqa: E731
    assert (
        await http.post("/v1/register", json=body(), headers=auth(token()))
    ).status_code == 200
    key = relay.source_key(COMPUTER_IP)
    before = relay.per_source_new._b[key][0]
    global_before = relay.new_registrations._b[b"new"][0]
    r = await http.post("/v1/register", json=body(), headers=auth(token()))
    assert (r.status_code, r.json()) == (503, {"error": "full"})
    assert relay.per_source_new._b[key][0] == before
    assert relay.new_registrations._b[b"new"][0] == global_before - 1


def test_r8_a_refund_never_exceeds_the_burst_or_makes_an_entry():
    clock = Clock()
    b = Buckets(3, 0.0, clock, 3600, 10)
    assert b.take(b"a") is None
    b.refund(b"a")
    b.refund(b"a")  # a second refund for one take adds nothing past burst
    assert b._b[b"a"][0] == 3
    b.refund(b"b")
    assert b"b" not in b._b


# --- r9: the rate limits run on a monotonic clock ------------------------------------


async def test_r9_a_wall_clock_step_back_does_not_block_sign_ups(apple, store):
    wall, mono = Clock(), Clock(1000.0)
    app = make_app(apple, store, wall, monotonic=mono)
    http = client(app)
    h = auth(token())
    body = {"env": "production", "device_token": token()}
    assert (await http.post("/v1/register", json=body, headers=h)).status_code == 200
    wall.advance(-2 * 3600)
    reg = auth(token())
    r = await http.post(
        "/v1/register", json={"env": "production", "device_token": token()}, headers=reg
    )
    assert r.status_code == 200
    # What is stored stays wall clock.
    stored = store.get(e2e.token_hash(reg["authorization"].split()[1]))
    assert stored.updated_at == int(wall())


async def test_r9_a_wall_clock_step_forward_refills_nothing(apple, store):
    wall, mono = Clock(), Clock(1000.0)
    app = make_app(apple, store, wall, monotonic=mono)
    http = client(app)

    async def sign_up():
        r = await http.post(
            "/v1/register",
            json={"env": "production", "device_token": token()},
            headers=auth(token()),
        )
        return r.status_code

    for _ in range(int(Limits().source_new_registration_burst)):
        assert await sign_up() == 200
    assert await sign_up() == 429
    wall.advance(86400)
    assert await sign_up() == 429
    mono.advance(86400)
    assert await sign_up() == 200


def test_r9_the_app_uses_time_monotonic_by_default():
    app = create_app(
        Config(topic=TOPIC, fake_apple=True),
        None,
        store=Store(":memory:"),
        maintain_every=None,
    )
    relay = app.state.relay
    assert relay.clock is time.time
    for table in (relay.per_source, relay.per_source_new, relay.new_registrations):
        assert table.clock is time.monotonic


# --- r10: the small ones --------------------------------------------------------------


def test_r10_gone_device_is_one_transaction(store):
    for i in range(3):
        store.upsert(bytes([i]) * 32, "production", DEVICE, None, 1)
    statements = []
    store._db.set_trace_callback(statements.append)
    assert store.gone_device(DEVICE, "production", None) == 3
    store._db.set_trace_callback(None)
    assert statements[0] == "BEGIN IMMEDIATE" and statements[-1] == "COMMIT"
    assert [s for s in statements if s in ("BEGIN IMMEDIATE", "COMMIT")] == [
        "BEGIN IMMEDIATE",
        "COMMIT",
    ]
    assert store.count() == 0


def test_r10_two_prunes_meeting_do_not_fail(tmp_path, monkeypatch):
    for day in ("2020-01-01", "2020-01-02", "2020-01-03"):
        (tmp_path / f"relay-{day}.log").write_text("x\n")
    real = os.remove
    calls = []

    def remove(path):
        calls.append(path)
        if len(calls) == 1:
            real(path)  # the other prune got there first
            raise FileNotFoundError(path)
        real(path)

    monkeypatch.setattr(logfiles.os, "remove", remove)
    assert logfiles.prune(str(tmp_path), 14, time.time()) == 2
    assert os.listdir(tmp_path) == []


async def test_r10_a_caller_hanging_up_mid_body_is_not_logged_as_a_bug(
    app, relay, keys, caplog
):
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/v1/send",
        "raw_path": b"/v1/send",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"relay.test"),
            (b"authorization", f"Bearer {keys[0].sender_token}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": (COMPUTER_IP, 1),
        "server": ("relay.test", 443),
    }
    messages = [
        {"type": "http.request", "body": b'{"kind": "k-re', "more_body": True},
        {"type": "http.disconnect"},
    ]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        pass

    with caplog.at_level(logging.INFO, logger="mindflock_relay"):
        await app(scope, receive, send)
    lines = [r.getMessage() for r in caplog.records if r.name == "mindflock_relay"]
    assert any(re.search(r"event=send kind=- status=499 ", line) for line in lines)
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert relay.in_flight == {}
