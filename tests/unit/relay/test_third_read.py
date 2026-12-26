"""The independent reviewer's read of the relay hardening
(SECOND-READ-RELAY-HARDENING.md): one or more tests per finding (f1 … f13),
and the tests that replace ones that could not fail (a stubbed purge, the
in-flight count only on the happy path).

Each finding's test fails on the code before its fix (DECISIONS.md D13, D17,
D26, D31–D34; CONTRACT.md §2.7, §4).
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import threading

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from mindflock_relay import e2e
from mindflock_relay.apns import ApnsPush, ApnsResult
from mindflock_relay.app import create_app
from mindflock_relay.client import (
    Answer,
    ComputerClient,
    PhoneClient,
    Result,
    new_activity_id,
)
from mindflock_relay.config import Config, Limits
from mindflock_relay.store import Store

from .conftest import (
    ACTIVITY_TOKEN,
    BASE,
    DEVICE,
    DEVICE_2,
    START,
    TOPIC,
    Clock,
    Recorder,
    auth,
    pair,
)


def make_app(apple, store, clock, **cfg):
    limits = cfg.pop("limits", Limits())
    return create_app(
        Config(topic=TOPIC, fake_apple=True, limits=limits, **cfg),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )


def client(app, host):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(host, 1)), base_url=BASE
    )


def token() -> str:
    return os.urandom(32).hex()


class GatedApple:
    """Apple that holds each push until the test lets it through."""

    def __init__(self) -> None:
        self.sent: list = []
        self.answers: dict = {}
        self.arrived = asyncio.Event()
        self.release = asyncio.Event()
        self.gated = False

    async def send(self, push: ApnsPush) -> ApnsResult:
        self.sent.append(push)
        if self.gated:
            self.arrived.set()
            await self.release.wait()
        return self.answers.get((push.env, push.token), ApnsResult(200))

    async def aclose(self) -> None:
        return None


# --- f1: a few sources cannot hold sign-up shut -------------------------------------


async def test_f1_sixty_sources_cannot_drain_sign_up_for_everyone(apple, store, clock):
    """The reviewer's attack: 60 sources, each registering new tokens as fast
    as its register limit allows (a burst of 20), against the default global
    bucket of 1000. Before the per-source bucket they took 1200 and an honest
    phone got 429; now each source gets 10 and the phone gets in."""
    app = make_app(apple, store, clock)
    relay = app.state.relay
    lim = relay.cfg.limits
    taken = []
    for i in range(60):
        http = client(app, f"198.51.100.{i + 1}")
        codes = [
            (
                await http.post(
                    "/v1/register",
                    headers=auth(token()),
                    json={"env": "production", "device_token": token()},
                )
            ).status_code
            for _ in range(int(lim.register_burst))
        ]
        taken.append(codes.count(200))
    assert taken == [lim.source_new_registration_burst] * 60
    honest = client(app, "203.0.113.50")
    r = await honest.post(
        "/v1/register",
        headers=auth(token()),
        json={"env": "production", "device_token": DEVICE},
    )
    assert r.status_code == 200


async def test_f1_a_sources_entry_is_kept_until_its_bucket_is_full_again(
    apple, store, clock
):
    """Forgotten after an hour, the bucket would hand a fresh burst of 10 to a
    source every idle hour: 240 a day instead of 10."""
    app = make_app(apple, store, clock)
    relay = app.state.relay
    lim = relay.cfg.limits
    assert relay.per_source_new.forget_after == 86400  # 10 / (10 per day)
    http = client(app, "198.51.100.9")

    async def register():
        return (
            await http.post(
                "/v1/register",
                headers=auth(token()),
                json={"env": "production", "device_token": token()},
            )
        ).status_code

    assert [await register() for _ in range(10)] == [200] * 10
    clock.advance(2 * 3600)  # the hourly tables have forgotten this source
    relay.maintain()
    assert len(relay.per_source) == 0 and len(relay.per_source_register) == 0
    assert len(relay.per_source_new) == 1
    # Two hours refilled 10/day x 2 h = 0.83 of a token: still refused.
    assert await register() == 429
    clock.advance(86400)
    relay.maintain()
    assert len(relay.per_source_new) == 0  # gone a day after its last use
    assert [await register() for _ in range(10)] == [200] * 10
    assert lim.source_new_registration_rate * 86400 == 10


# --- f3: a moved registration is not told it is gone --------------------------------


async def test_f3_bad_device_token_for_a_moved_registration_answers_apple(store, clock):
    apple = GatedApple()
    app = make_app(apple, store, clock)
    rec = Recorder(app)
    keys = pair()
    phone = PhoneClient(BASE, keys[1], rec)
    computer = ComputerClient(BASE, keys[0], rec, lambda: True)
    assert await phone.register(DEVICE) == 200
    apple.gated = True
    send = asyncio.create_task(computer.send_card("k-review", {}))
    await asyncio.wait_for(apple.arrived.wait(), 2)
    assert await phone.register(DEVICE_2) == 200  # Apple gave the phone a new one
    apple.answers[("production", DEVICE)] = ApnsResult(400, "BadDeviceToken")
    apple.release.set()
    got = await asyncio.wait_for(send, 2)
    assert got == Answer(Result.FAILED, 502, "apple")  # keep sending: not gone
    assert store.get(e2e.token_hash(keys[0].sender_token)).device_token == DEVICE_2
    apple.gated = False
    assert await computer.send_card("k-review", {}) == Result.SENT


async def test_f3_gone_still_means_the_registration_was_deleted(
    phone, computer, apple, store, clock
):
    await phone.register(DEVICE)
    clock.advance(10)
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert await computer.send_card("k-review", {}) == Answer(Result.GONE, 410, "gone")
    assert store.count() == 0


# --- f4: strangers who hold a push address cannot shut out its real computer --------


async def test_f4_a_flooded_push_address_still_takes_its_real_computers_notes(
    store, clock
):
    lim = Limits(address_send_burst=4, address_send_rate=1e-9)
    apple = GatedApple()
    app = make_app(apple, store, clock, limits=lim)
    victim, attacker = pair(), pair()
    v_rec, a_rec = Recorder(app, "198.51.100.1"), Recorder(app, "198.51.100.2")
    assert await PhoneClient(BASE, victim[1], v_rec).register(DEVICE) == 200
    assert await PhoneClient(BASE, attacker[1], a_rec).register(DEVICE) == 200
    real = ComputerClient(BASE, victim[0], v_rec, lambda: True)
    spam = ComputerClient(BASE, attacker[0], a_rec, lambda: True)
    results = [await spam.send_card("k-review", {}) for _ in range(40)]
    # The address's 4, then the attacker's own reserve of 10, then nothing.
    assert results.count(Result.SENT) == 4 + lim.address_reserve_burst
    assert results[-1] == Result.RATE_LIMITED and results[-1].retry_after
    # The real computer is not shut out by the stranger's sends.
    assert await real.send_card("k-permission", {}) == Result.SENT
    assert len(apple.sent) == 4 + lim.address_reserve_burst + 1


async def test_f4_spam_to_one_address_is_bounded_by_the_reserves(store, clock):
    """32 registrations may hold one address (D13); together they get the
    address's bucket plus one small reserve each, not 32 send buckets."""
    lim = Limits(
        address_send_burst=4,
        address_send_rate=1e-9,
        address_reserve_burst=2,
        address_reserve_rate=1e-9,
    )
    apple = GatedApple()
    app = make_app(apple, store, clock, limits=lim)
    senders = []
    for n in range(5):
        keys = pair()
        rec = Recorder(app, f"198.51.100.{n + 1}")
        assert await PhoneClient(BASE, keys[1], rec).register(DEVICE) == 200
        senders.append(ComputerClient(BASE, keys[0], rec, lambda: True))
    for _ in range(10):
        for s in senders:
            await s.send_card("k-review", {})
    assert len(apple.sent) == 4 + 5 * 2


# --- f5: Live Activity rows follow the registration and the address -----------------


async def test_f5_moving_a_registration_drops_its_live_activities(
    phone, store, keys, apple
):
    key = e2e.token_hash(keys[0].sender_token)
    await phone.register(DEVICE, la_start_token=START)
    aid = new_activity_id()
    await phone.activity_token(aid, ACTIVITY_TOKEN)
    await phone.register(DEVICE, la_start_token=START)  # the same: kept
    assert store.get_activity(key, aid) == ACTIVITY_TOKEN
    await phone.register(DEVICE_2, la_start_token=START)  # a new address: dropped
    assert store.get_activity(key, aid) is None


async def test_f5_an_activity_address_dies_only_in_its_environment():
    store = Store(":memory:")
    key = b"k" * 32
    store.upsert(key, "production", DEVICE, None, 1)
    store.put_activity(key, "a" * 32, ACTIVITY_TOKEN, 1)
    store.gone_activity_token(key, ACTIVITY_TOKEN, "development")
    assert store.get_activity(key, "a" * 32) == ACTIVITY_TOKEN
    store.gone_activity_token(key, ACTIVITY_TOKEN, "production")
    assert store.get_activity(key, "a" * 32) is None


@pytest.mark.parametrize("event", ["end", "update"])
async def test_f5_a_push_to_an_old_activity_address_leaves_the_new_one(
    store, clock, event
):
    """The phone sends a new address for the activity while the computer's
    push to the old one is with Apple: the new one must stay, unchanged."""
    apple = GatedApple()
    app = make_app(apple, store, clock)
    rec = Recorder(app)
    keys = pair()
    key = e2e.token_hash(keys[0].sender_token)
    phone = PhoneClient(BASE, keys[1], rec)
    computer = ComputerClient(BASE, keys[0], rec, lambda: True)
    await phone.register(DEVICE, la_start_token=START)
    aid = new_activity_id()
    await phone.activity_token(aid, ACTIVITY_TOKEN)
    computer.seqs[aid] = 0
    apple.gated = True
    task = asyncio.create_task(computer.activity(event, aid, {}))
    await asyncio.wait_for(apple.arrived.wait(), 2)
    newer = "e6" * 32
    assert await phone.activity_token(aid, newer) == 200
    stamped = store._x(
        "SELECT updated_at FROM activities WHERE reg_key = ?", (key,)
    ).fetchone()[0]
    clock.advance(60)
    apple.release.set()
    assert await asyncio.wait_for(task, 2) == Result.SENT
    assert store.get_activity(key, aid) == newer
    assert (
        store._x(
            "SELECT updated_at FROM activities WHERE reg_key = ?", (key,)
        ).fetchone()[0]
        == stamped
    )


# --- f6: stated, not changed --------------------------------------------------------


async def test_f6_an_unproven_row_registered_again_after_apples_410_still_goes(
    phone, computer, apple, store, clock
):
    """D17: an unproven row's ``updated_at`` is its first register and never
    moves, so registering again after Apple's 410 does not save it. The phone's
    next register makes it anew."""
    await phone.register(DEVICE)
    dead_at = clock()
    clock.advance(60)
    await phone.register(DEVICE)  # after Apple found it dead
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(dead_at * 1000) + 1000)
    assert await computer.send_card("k-review", {}) == Result.GONE
    assert store.count() == 0
    del apple.answers[DEVICE]
    assert await phone.register(DEVICE) == 200 and store.count() == 1


# --- f8: what the docs say about uvicorn's forwarded address -------------------------


async def test_f8_uvicorn_believes_the_first_untrusted_entry_from_the_right():
    """D26's reason, run against the uvicorn in this environment (the app's
    lock: 0.51.0; the image's 0.58.0 was read, the same code): the address is
    the first untrusted one from the right, so a caller inside a trusted range
    chooses its own; with ``*`` the leftmost is taken."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    async def seen(trusted, peer, xff):
        got = {}

        async def app(scope, receive, send):
            got["client"] = scope["client"][0]

        scope = {
            "type": "http",
            "client": (peer, 1),
            "headers": [(b"x-forwarded-for", xff.encode())],
        }
        await ProxyHeadersMiddleware(app, trusted)(scope, None, None)
        return got["client"]

    # A proxy that appends: "<what the caller sent>, <the caller's address>".
    assert await seen("10.0.0.0/8", "10.0.0.2", "6.6.6.6, 203.0.113.9") == "203.0.113.9"
    assert await seen("10.0.0.0/8", "10.0.0.2", "6.6.6.6, 10.0.0.7") == "6.6.6.6"
    assert await seen("*", "198.51.100.1", "6.6.6.6, 203.0.113.9") == "6.6.6.6"


# --- f9: version 2 and version 3 ends do not pair silently ---------------------------


def _ends():
    c, p = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    return e2e.new_push_secret(), e2e.public_bytes(c), e2e.public_bytes(p)


def test_f9_two_version_3_ends_pair():
    secret, c_pub, p_pub = _ends()
    request = e2e.pair_request_fields(secret, p_pub, bytes(16))
    assert request[e2e.CONTRACT_FIELD] == 3
    assert e2e.accept_pair_request(secret, request) == p_pub
    response = e2e.pair_response_fields(secret, c_pub, p_pub)
    assert e2e.accept_pair_response(secret, p_pub, response) == c_pub


@pytest.mark.parametrize("theirs", [None, 2, 4, True, "3", 3.0])
def test_f9_another_version_is_refused_with_a_plain_reason(theirs):
    """A version 2 end sends no ``push_contract`` and the same proofs, which
    pass; without the field the two ends pair and then silently get nothing."""
    secret, c_pub, p_pub = _ends()
    request = e2e.pair_request_fields(secret, p_pub, bytes(16))
    response = e2e.pair_response_fields(secret, c_pub, p_pub)
    for fields in (request, response):
        if theirs is None:
            del fields[e2e.CONTRACT_FIELD]
        else:
            fields[e2e.CONTRACT_FIELD] = theirs
    e2e.check_phone_key(
        secret, p_pub, bytes(16), bytes.fromhex(request["push_key_proof"])
    )
    with pytest.raises(e2e.E2EError, match="different versions.*update the older"):
        e2e.accept_pair_request(secret, request)
    with pytest.raises(e2e.E2EError, match="different versions"):
        e2e.accept_pair_response(secret, p_pub, response)


def test_f9_the_version_is_checked_before_the_keys():
    secret, _, p_pub = _ends()
    with pytest.raises(e2e.E2EError, match="different versions"):
        e2e.accept_pair_request(secret, {"push_public_key": "zz"})
    fields = e2e.pair_request_fields(secret, p_pub, bytes(16))
    fields["push_key_proof"] = "00" * 32
    with pytest.raises(e2e.E2EError, match="does not match the QR"):
        e2e.accept_pair_request(secret, fields)


# --- f12: the reference client returns what the caller must act on -------------------


@pytest.mark.parametrize(
    "status,headers,body,result",
    [
        (202, {}, b'{"ok":true}', Result.SENT),
        (404, {}, b'{"error":"not_registered"}', Result.NOT_REGISTERED),
        (404, {}, b'{"error":"no_activity"}', Result.NO_ACTIVITY),
        (408, {}, b'{"error":"timeout"}', Result.TIMEOUT),
        (409, {}, b'{"error":"no_start_address"}', Result.NO_LIVE_ACTIVITY),
        (409, {}, b'{"error":"too_many_activities"}', Result.NO_LIVE_ACTIVITY),
        (410, {}, b'{"error":"gone"}', Result.GONE),
        (413, {}, b'{"error":"too_large"}', Result.INVALID),
        (400, {}, b'{"error":"bad_blob"}', Result.INVALID),
        (401, {}, b'{"error":"unauthorized"}', Result.INVALID),
        (502, {}, b'{"error":"apple"}', Result.FAILED),
        (503, {}, b"Service Unavailable", Result.BUSY),  # uvicorn's own answer
        (500, {}, b'{"error":"internal"}', Result.FAILED),
    ],
)
async def test_f12_each_answer_keeps_what_the_contract_asks_of_the_computer(
    keys, status, headers, body, result
):
    async def post(url, h, b):
        return status, headers, body

    got = await ComputerClient(BASE, keys[0], post, lambda: True).send_card(
        "k-review", {}
    )
    assert got.result is result and got.status == status
    assert got.retry_after is None


async def test_f12_retry_after_reaches_the_caller(phone, computer, relay):
    await phone.register(DEVICE)
    burst = int(relay.cfg.limits.send_burst)
    answers = [await computer.send_card("k-review", {}) for _ in range(burst + 1)]
    last = answers[-1]
    assert last == Result.RATE_LIMITED and last.code == "rate_limited"
    assert last.retry_after == 3  # 1 token at 0.5/s: 2 s, rounded up, plus one


# --- f13: requests run between purge batches; the real purge on a file -------------


async def test_f13_requests_run_between_purge_batches_on_a_file_database(tmp_path):
    """The real purge, through ``maintain_async``, in its worker thread, on a
    file database: a register that arrives during the first batch has run
    before the second batch starts, and health answers during a batch."""
    clock = Clock()
    store = Store(str(tmp_path / "relay.db"))
    lim = Limits(purge_batch=100)
    app = make_app(GatedApple(), store, clock, limits=lim)
    relay = app.state.relay
    old = int(clock()) - 2 * 86400
    for i in range(250):  # unproven and two days old: all go
        store.upsert(i.to_bytes(32, "big"), "production", token(), None, old)
    real = store.purge_batch
    started, release = threading.Event(), threading.Event()
    seen: list = []
    keys = pair()
    key = e2e.token_hash(keys[0].sender_token)

    def batch(*args):
        n = len(seen)
        seen.append(store.get(key) is not None)  # in the worker thread
        if n == 0:
            started.set()
            assert release.wait(5)
        return real(*args)

    store.purge_batch = batch
    http = client(app, "203.0.113.7")
    maintain = asyncio.create_task(relay.maintain_async())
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
    while relay._waiting == 0:  # it waits for the batch, without blocking
        await asyncio.sleep(0.005)
    release.set()
    assert await asyncio.wait_for(maintain, 5) == 250
    assert (await asyncio.wait_for(register, 2)).status_code == 200
    assert seen == [False, True, True]  # three batches; it ran after the first
    assert store.count() == 1
    store.close()


def test_f13_each_batch_is_one_short_set_based_transaction():
    store = Store(":memory:")
    for i in range(300):
        store.upsert(i.to_bytes(32, "big"), "production", DEVICE, None, 1000)
        store.put_activity(i.to_bytes(32, "big"), f"{i:032x}", DEVICE_2, 1000)
    store.upsert(b"k" * 32, "production", DEVICE_2, None, 10**9)  # stays
    statements: list = []
    store._db.set_trace_callback(statements.append)
    removed = store.purge(10**9, 30 * 86400, 86400, 86400, batch=100)
    store._db.set_trace_callback(None)
    assert removed == 300 and store.count() == 1
    assert store._x("SELECT COUNT(*) FROM activities").fetchone()[0] == 0
    words = [s.split()[0].upper() for s in statements]
    assert words.count("BEGIN") == words.count("COMMIT") == 4  # 100, 100, 100, 0
    tx, current = [], []
    for w in words:
        current.append(w)
        if w == "COMMIT":
            tx.append(current)
            current = []
    for one in tx:  # never a statement per row
        assert len(one) <= 6, one


# --- the in-flight count is released however a request ends (D32) ------------------


async def test_in_flight_is_released_after_a_handler_error(http, relay, keys):
    def broken(*args):
        raise RuntimeError("boom")

    relay.store.delete = broken
    r = await http.post("/v1/unregister", headers=auth(keys[0].sender_token))
    assert r.status_code == 500 and r.json() == {"error": "internal"}
    assert relay.in_flight == {}


async def test_in_flight_is_released_when_the_request_is_cancelled(app, relay, keys):
    gate = asyncio.Event()

    async def slow():
        yield b'{"env":"production",'
        await gate.wait()
        yield b"}"

    http = client(app, "203.0.113.30")
    task = asyncio.create_task(
        http.post("/v1/register", headers=auth(keys[1].sender_token), content=slow())
    )
    while sum(relay.in_flight.values()) == 0:
        await asyncio.sleep(0.005)
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    assert relay.in_flight == {}


async def test_in_flight_is_released_when_the_client_disconnects(app, relay, keys):
    sent: list = []
    messages = [
        {"type": "http.request", "body": b'{"env":"prod', "more_body": True},
        {"type": "http.disconnect"},
    ]

    async def receive():
        return messages.pop(0) if messages else {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/v1/register",
        "raw_path": b"/v1/register",
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"authorization", f"Bearer {keys[1].sender_token}".encode()),
            (b"content-type", b"application/json"),
        ],
        "client": ("203.0.113.31", 1),
        "server": ("relay.test", 443),
        "app": app,
    }
    await app(scope, receive, send)
    assert relay.in_flight == {}
