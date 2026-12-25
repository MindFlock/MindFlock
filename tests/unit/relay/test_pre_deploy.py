"""The lead's pre-deploy findings on the push relay (LEAD-REPLY-3, "#582").

One or more tests per finding, named after it (pd1 … pd7). Each was run against
the code before its fix and failed there (DECISIONS.md D13, D26, D29, D31–D35).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import subprocess
import threading

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from mindflock_relay import disclosure, e2e
from mindflock_relay.apns import ApnsPush, ApnsResult, HttpApns
from mindflock_relay.app import create_app
from mindflock_relay.client import ComputerClient, PhoneClient, Result
from mindflock_relay.config import Config, Limits, from_env
from mindflock_relay.store import Store

from .conftest import (
    BASE,
    DEVICE,
    DEVICE_2,
    RELAY_DIR,
    TOPIC,
    Clock,
    Recorder,
    auth,
    pair,
)

ROOT = RELAY_DIR.parent


def make_app(apple, store, clock, **cfg):
    limits = cfg.pop("limits", Limits())
    return create_app(
        Config(topic=TOPIC, fake_apple=True, limits=limits, **cfg),
        apple,
        store=store,
        clock=clock,
        maintain_every=None,
    )


class Apple:
    """A fake Apple that knows which push addresses are real phones, and can
    hold a push until the test lets it through (a send "in flight")."""

    def __init__(self, real=(), gated: bool = False) -> None:
        self.real = set(real)
        self.answers: dict = {}
        self.sent: list = []
        self.gated = gated
        self.arrived = asyncio.Event()
        self.release = asyncio.Event()

    async def send(self, push: ApnsPush) -> ApnsResult:
        self.sent.append(push)
        if self.gated:
            self.arrived.set()
            await self.release.wait()
        if (push.env, push.token) in self.answers:
            return self.answers[(push.env, push.token)]
        if push.token in self.real or not self.real:
            return ApnsResult(200)
        return ApnsResult(400, "BadDeviceToken")

    async def aclose(self) -> None:
        return None


def junk_address() -> str:
    return os.urandom(32).hex()


def key_of(keys) -> bytes:
    return e2e.token_hash(keys[0].sender_token)


# --- pd1: junk registrations cannot outlive their day or fill the table -----------


DAYS = 8


async def test_pd1_many_sources_rotating_addresses_stay_under_the_bound():
    """The attack: many sources keep registrations alive past their day by
    registering a new push address for each before it expires, and launder
    some through one real phone they own (register it, get one push accepted,
    move to a junk address). Over eight simulated days, with the hourly
    clean-up, the table never holds more than the stated bound:
    burst + rate x unproven_ttl unproven rows, plus the 32 a real address may
    hold. Per-source and per-send limits are opened wide, so only the rules
    under test stand between the attacker and the table."""
    wide = 1e9
    lim = Limits(
        new_registration_burst=10,
        new_registration_rate=20 / 86400,  # 20 a day
        source_burst=wide,
        source_rate=wide,
        register_burst=wide,
        register_rate=wide,
        send_burst=wide,
        send_rate=wide,
        address_send_burst=wide,
        address_send_rate=wide,
    )
    real = "e5" * 32  # the attacker's own phone: Apple accepts pushes to it
    apple, store, clock = Apple(real=[real]), Store(":memory:"), Clock()
    app = make_app(apple, store, clock, limits=lim)
    relay = app.state.relay
    sources = [Recorder(app, f"198.51.100.{i}") for i in range(1, 31)]
    held: list = []  # (phone, computer) per registration the attacker made
    accepted = 0
    highest = 0
    bound = (
        lim.new_registration_burst
        + lim.new_registration_rate * lim.unproven_ttl
        + lim.max_per_device
    )
    for hour in range(DAYS * 24):
        clock.advance(3600)
        relay.maintain()
        if hour % 6:
            continue
        for i, rec in enumerate(sources):  # every source asks for a new row
            keys = pair()
            if await PhoneClient(BASE, keys[1], rec).register(junk_address()) == 200:
                accepted += 1
                held.append(
                    (
                        PhoneClient(BASE, keys[1], rec),
                        ComputerClient(BASE, keys[0], rec, lambda: True),
                    )
                )
        for n, (phone, computer) in enumerate(held):
            if n % 2:  # launder through the real phone, then move to junk
                await phone.register(real)
                await computer.send_card("k-review", {})
            await phone.register(junk_address())  # a new address before the day ends
        highest = max(highest, store.count())
    # The attacker got every new row the bucket gives (burst + 20 a day, though
    # it sat idle for hours between rounds), more than the bound.
    assert bound < accepted <= lim.new_registration_burst + DAYS * 20
    assert highest <= bound, (highest, bound)


async def test_pd1_a_new_address_does_not_restart_an_unproven_day(
    phone, relay, store, clock
):
    await phone.register(DEVICE)
    clock.advance(relay.cfg.limits.unproven_ttl - 3600)
    await phone.register(DEVICE_2)  # a new address, an hour before the day ends
    clock.advance(3601)
    relay.maintain()
    assert store.count() == 0


async def test_pd1_a_proven_registration_moving_address_takes_a_new_registration_slot():
    apple, store, clock = Apple(), Store(":memory:"), Clock()
    lim = Limits(new_registration_burst=2, new_registration_rate=1e-9)
    app = make_app(apple, store, clock, limits=lim)
    rec = Recorder(app)
    a, b = pair(), pair()
    pa, pb = PhoneClient(BASE, a[1], rec), PhoneClient(BASE, b[1], rec)
    assert await pa.register(DEVICE) == 200  # slot 1
    assert await pb.register(DEVICE) == 200  # slot 2
    assert await pa.register(DEVICE_2) == 200  # unproven: free, keeps its day
    await ComputerClient(BASE, b[0], rec, lambda: True).send_card("k-review", {})
    assert store.get(key_of(b)).used_at > 0
    assert await pb.register(DEVICE) == 200  # proven, same address: free
    assert await pb.register(DEVICE_2) == 429  # proven, new address: a new day
    assert store.get(key_of(b)).device_token == DEVICE


# --- pd2: what Apple answered applies only to the address it was sent to ----------


async def _in_flight(apple, store, clock, answer, then_register, **cfg):
    """Send for one registration; while Apple holds the push, the phone
    registers ``then_register`` (env, address); then Apple answers."""
    app = make_app(apple, store, clock, **cfg)
    rec = Recorder(app)
    keys = pair()
    phone = PhoneClient(BASE, keys[1], rec)
    assert await phone.register(DEVICE) == 200
    computer = ComputerClient(BASE, keys[0], rec, lambda: True)
    task = asyncio.create_task(computer.send_card("k-review", {}))
    await asyncio.wait_for(apple.arrived.wait(), 2)
    env, address = then_register
    assert await phone.register(address, env=env) == 200
    apple.answers[("production", DEVICE)] = answer
    apple.release.set()
    await asyncio.wait_for(task, 2)
    return app, keys


@pytest.mark.parametrize(
    "moved_to", [("production", DEVICE_2), ("development", DEVICE)]
)
async def test_pd2_bad_device_token_for_the_old_address_keeps_the_new_registration(
    store, clock, moved_to
):
    apple = Apple(gated=True)
    _, keys = await _in_flight(
        apple,
        store,
        clock,
        ApnsResult(400, "BadDeviceToken"),
        moved_to,
        allow_development=True,
    )
    reg = store.get(key_of(keys))
    assert reg is not None and (reg.env, reg.device_token) == moved_to


@pytest.mark.parametrize(
    "moved_to", [("production", DEVICE_2), ("development", DEVICE)]
)
async def test_pd2_a_push_accepted_for_the_old_address_does_not_prove_the_new(
    store, clock, moved_to
):
    """Otherwise anyone with one real phone could get a junk row marked proven."""
    apple = Apple(gated=True)
    app, keys = await _in_flight(
        apple, store, clock, ApnsResult(200), moved_to, allow_development=True
    )
    assert store.get(key_of(keys)).used_at == 0
    clock.advance(app.state.relay.cfg.limits.unproven_ttl + 1)
    app.state.relay.maintain()
    assert store.get(key_of(keys)) is None


# --- pd3: the retention purge ----------------------------------------------------------


def test_pd3_the_purge_is_one_set_based_delete_in_one_transaction():
    store = Store(":memory:")
    for i in range(300):
        store.upsert(i.to_bytes(32, "big"), "production", DEVICE, None, 1000)
        store.put_activity(i.to_bytes(32, "big"), f"{i:032x}", DEVICE_2, 1000)
    store.upsert(b"k" * 32, "production", DEVICE_2, None, 10**9)  # stays
    statements: list = []
    store._db.set_trace_callback(statements.append)
    removed = store.purge(10**9, 30 * 86400, 86400, 86400)
    store._db.set_trace_callback(None)
    assert removed == 300 and store.count() == 1
    assert store.activity_count(b"\0" * 32) == 0
    deletes = [s for s in statements if s.lstrip().upper().startswith("DELETE")]
    assert len(deletes) == 2, deletes  # registrations, then activities
    assert [s.split()[0].upper() for s in statements] == [
        "BEGIN",
        "DELETE",
        "DELETE",
        "COMMIT",
    ]


async def test_pd3_the_purge_runs_off_the_event_loop(app, relay, http, keys):
    started, release = threading.Event(), threading.Event()
    threads: list = []

    def slow_purge(*args):
        threads.append(threading.get_ident())
        started.set()
        assert release.wait(5)
        return 0

    relay.store.purge = slow_purge
    maintain = asyncio.create_task(relay.maintain_async())
    while not started.is_set():
        await asyncio.sleep(0.005)
    # The loop still answers while the purge runs...
    r = await asyncio.wait_for(http.get("/v1/health"), 1)
    assert r.status_code == 200
    # ...and a call that needs the database waits for it without blocking.
    register = asyncio.create_task(
        http.post(
            "/v1/register",
            headers=auth(keys[1].sender_token),
            json={"env": "production", "device_token": DEVICE},
        )
    )
    await asyncio.sleep(0.05)
    assert not register.done()
    assert (await asyncio.wait_for(http.get("/v1/health"), 1)).status_code == 200
    release.set()
    assert (await asyncio.wait_for(register, 2)).status_code == 200
    await maintain
    assert threads and threads[0] != threading.get_ident()


# --- pd4: slow bodies --------------------------------------------------------------------


def test_pd4_a_body_has_two_seconds():
    assert Limits().body_timeout == 2.0


async def test_pd4_one_source_holds_only_a_few_request_slots(store, clock, keys):
    lim = Limits(source_in_flight=3, body_timeout=5)
    app = make_app(Apple(), store, clock, limits=lim)
    relay = app.state.relay
    gate = asyncio.Event()

    def client(host):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=(host, 1)), base_url=BASE
        )

    async def slow():
        yield b'{"env":"production",'
        await gate.wait()
        yield b'"device_token":"' + DEVICE.encode() + b'"}'

    near, far = client("203.0.113.20"), client("203.0.113.21")
    headers = auth(keys[1].sender_token)
    held = [
        asyncio.create_task(near.post("/v1/register", headers=headers, content=slow()))
        for _ in range(3)
    ]
    while sum(relay.in_flight.values()) < 3:
        await asyncio.sleep(0.005)
    r = await asyncio.wait_for(near.post("/v1/unregister", headers=headers), 1)
    assert r.status_code == 429 and r.headers["retry-after"] == "1"
    r = await asyncio.wait_for(far.post("/v1/unregister", headers=headers), 1)
    assert r.status_code == 200  # another source is not held up
    gate.set()
    assert [(await t).status_code for t in held] == [200, 200, 200]
    assert relay.in_flight == {}  # nothing is kept per source at rest


def test_pd4_operations_says_the_proxy_buffers_bodies():
    text = (RELAY_DIR / "OPERATIONS.md").read_text()
    assert "request_buffers" in text and "buffer" in text.lower()


# --- pd5: one 403 breaker per environment ------------------------------------------------


async def test_pd5_a_403_from_one_environment_does_not_hold_the_other():
    seen = []

    def apple(request):
        seen.append(request.url.host)
        if request.url.host == "api.sandbox.push.apple.com":
            return httpx.Response(403, json={"reason": "InvalidProviderToken"})
        return httpx.Response(200)

    client = HttpApns(
        httpx.AsyncClient(transport=httpx.MockTransport(apple)),
        ec.generate_private_key(ec.SECP256R1()),  # throwaway, this run only
        "KEYID12345",
        "TEAMID1234",
        clock=Clock(),
    )
    dev = ApnsPush("development", DEVICE, "alert", TOPIC, 10, 1, b"{}")
    prod = ApnsPush("production", DEVICE_2, "alert", TOPIC, 10, 1, b"{}")
    assert (await client.send(dev)).status == 403
    assert (await client.send(dev)).reason == "held"
    assert (await client.send(prod)).status == 200
    assert seen == ["api.sandbox.push.apple.com", "api.push.apple.com"]


# --- pd6: a send limit per push address -----------------------------------------------------


async def test_pd6_registrations_sharing_a_push_address_share_its_send_limit(
    store, clock
):
    lim = Limits(address_send_burst=4, address_send_rate=1e-6)
    apple = Apple()
    app = make_app(apple, store, clock, limits=lim)
    relay = app.state.relay
    pairs = [pair() for _ in range(3)]
    computers = []
    for n, keys in enumerate(pairs):
        rec = Recorder(app, f"198.51.100.{n + 1}")
        address = DEVICE if n < 2 else DEVICE_2
        assert await PhoneClient(BASE, keys[1], rec).register(address) == 200
        computers.append(ComputerClient(BASE, keys[0], rec, lambda: True))
    results = [await computers[n % 2].send_card("k-review", {}) for n in range(6)]
    assert results == [Result.SENT] * 4 + [Result.RATE_LIMITED] * 2
    assert len(apple.sent) == 4
    assert await computers[2].send_card("k-review", {}) is Result.SENT  # other phone
    # The table holds no push address in any form.
    forms = {
        DEVICE.encode(),
        bytes.fromhex(DEVICE),
        hashlib.sha256(DEVICE.encode()).digest(),
        hashlib.sha256(bytes.fromhex(DEVICE)).digest(),
    }
    for key in relay.per_address.keys():
        assert key not in forms and not any(f in key for f in forms)


# --- pd7: the minor ones ------------------------------------------------------------------


@pytest.mark.parametrize(
    "path", ["AuthKey_ABC123DEFG.p8", "relay/relay.db", "relay/relay.db-wal"]
)
def test_pd7_keys_and_databases_are_ignored_by_git(path):
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert "*.p8" in lines and "relay.db*" in lines
    done = subprocess.run(
        ["git", "check-ignore", "-q", "--no-index", path], cwd=ROOT, check=False
    )
    assert done.returncode == 0, path


@pytest.mark.parametrize(
    "value",
    [
        "0.0.0.0/1,128.0.0.0/1",
        "::/1,8000::/1",
        "1.0.0.0/8,2.0.0.0/8",  # two /8s together: more than one /8
        "2.0.0.0/7",
        "2000::/3",
        "2000::/15",
        "::ffff:0:0/96",  # every IPv4 caller, as seen by a dual-stack socket
        "::/64",  # holds ::ffff:0:0/96
        "10.0.0.1/8",  # host bits set: uvicorn would trust nothing, silently
        "proxy.internal",
        "",
        " , ",
    ],
)
def test_pd7_trusted_proxy_lists_that_cover_too_much_are_refused(value):
    with pytest.raises(ValueError, match="MFR_FORWARDED_ALLOW_IPS"):
        from_env({"MFR_FAKE_APPLE": "1", "MFR_FORWARDED_ALLOW_IPS": value})


@pytest.mark.parametrize(
    "value",
    [
        "127.0.0.1",
        "172.17.0.1",
        "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7",  # private: unreachable
        "1.0.0.0/8",  # one /8: the limit
        "173.245.48.0/20,103.21.244.0/22,2400:cb00::/32,2a06:98c0::/29",
        "2001::/16",
    ],
)
def test_pd7_proxy_lists_of_real_size_are_accepted(value):
    from_env({"MFR_FAKE_APPLE": "1", "MFR_FORWARDED_ALLOW_IPS": value})


def test_pd7_a_skipped_key_check_fails_closed():
    """Someone who swaps the phone's key in the pair request knows every public
    key and their own private key, but not the QR's secret. If the computer
    forgets to check the proof, it derives keys with the swapped key; without
    the secret, the swapper still cannot work them out."""
    computer, phone, mallory = (X25519PrivateKey.generate() for _ in range(3))
    c_pub, m_pub = e2e.public_bytes(computer), e2e.public_bytes(mallory)
    secret = e2e.new_push_secret()
    # The computer skipped check_phone_key and paired with Mallory's key.
    victim = e2e.derive(
        computer, m_pub, computer_public=c_pub, phone_public=m_pub, push_secret=secret
    )
    shared = mallory.exchange(computer.public_key())
    for guess in (b"", bytes(32), e2e.new_push_secret()):  # all Mallory can try
        for label, value in (
            (e2e.LABEL_AEAD, victim.aead_key.hex()),
            (e2e.LABEL_SENDER, victim.sender_token),
        ):
            from cryptography.hazmat.primitives import hashes
            from cryptography.hazmat.primitives.kdf.hkdf import HKDF

            got = HKDF(
                algorithm=hashes.SHA256(),
                length=32,
                salt=e2e.SALT,
                info=label + c_pub + m_pub + guess,
            ).derive(shared)
            assert got.hex() != value
    assert e2e.public_bytes(phone) != m_pub


def test_pd7_derive_needs_the_qr_secret():
    c, p = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    c_pub, p_pub = e2e.public_bytes(c), e2e.public_bytes(p)
    for bad in (b"", b"short", bytes(31), bytes(33)):
        with pytest.raises(e2e.E2EError, match="push secret"):
            e2e.derive(
                c, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=bad
            )
    one, two = e2e.new_push_secret(), e2e.new_push_secret()
    k1 = e2e.derive(
        c, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=one
    )
    k2 = e2e.derive(
        c, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=two
    )
    assert k1.aead_key != k2.aead_key and k1.sender_token != k2.sender_token


def test_pd7_contract_version_3_refuses_version_2_messages():
    ck, pk = pair()
    assert e2e.VERSION == 3
    old = {**e2e.new_message({"kind": "k-stop"}, ttl=600), "v": 2}
    blob = e2e.seal(ck, e2e.aad_notify("k-stop"), old, e2e.NOTIFY_SIZES)
    with pytest.raises(e2e.E2EError, match="version"):
        e2e.PhoneInbox(pk).open_notify("k-stop", blob)
    contract = (RELAY_DIR / "CONTRACT.md").read_text()
    assert "**Contract version 3.**" in contract


def test_pd7_the_docs_page_does_not_describe_a_running_service():
    text = (ROOT / "docs" / "push-relay.md").read_text()
    prose = text.replace(disclosure.WHAT_THE_RELAY_SEES, "")
    assert re.search(r"not (been )?deployed", prose, re.IGNORECASE)
    for running in (
        "MindFlock runs",
        "the app does not offer it today",
        "This paragraph is the one the app shows",
    ):
        assert running not in prose, running
