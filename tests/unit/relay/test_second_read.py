"""The fixes for the second security read of the relay (T-152, SECOND-READ-RELAY.md).

One test (or a few) per finding, named after it. Each was run against the
code before its fix and failed there.
"""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest

from mindflock_relay import e2e
from mindflock_relay.apns import ApnsResult
from mindflock_relay.app import create_app
from mindflock_relay.client import ComputerClient, PhoneClient, Result
from mindflock_relay.config import Config, Limits, from_env
from mindflock_relay.ratelimit import source_network
from mindflock_relay.store import Store

from .conftest import (
    ACTIVITY_TOKEN,
    BASE,
    DEVICE,
    DEVICE_2,
    START,
    TOPIC,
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


# --- M1, M2: who may set the caller's address ----------------------------------


def test_m2_forwarded_allow_ips_star_is_refused():
    """'*' makes the caller's address the leftmost X-Forwarded-For entry: caller-chosen."""
    for value in ("*", "10.0.0.0/8,*", "0.0.0.0/0", "::/0"):
        with pytest.raises(ValueError, match="MFR_FORWARDED_ALLOW_IPS"):
            from_env({"MFR_FAKE_APPLE": "1", "MFR_FORWARDED_ALLOW_IPS": value})
    cfg = from_env({"MFR_FAKE_APPLE": "1", "MFR_FORWARDED_ALLOW_IPS": "172.17.0.1"})
    assert cfg.forwarded_allow_ips == "172.17.0.1"
    assert from_env({"MFR_FAKE_APPLE": "1"}).forwarded_allow_ips == "127.0.0.1"


def test_m1_serve_options_carry_the_trusted_proxy_and_a_concurrency_cap():
    from mindflock_relay.__main__ import parser, serve_options

    cfg = Config(fake_apple=True, forwarded_allow_ips="172.17.0.1")
    args = parser().parse_args(["serve"])
    opts = serve_options(cfg, args)
    assert opts["forwarded_allow_ips"] == "172.17.0.1"
    assert opts["proxy_headers"] is True and opts["access_log"] is False
    assert opts["limit_concurrency"] == cfg.limits.max_concurrency > 0
    # Plain HTTP is for a proxy on the same machine: listen there by default.
    assert opts["host"] == "127.0.0.1"


async def test_m1_a_private_proxy_that_is_not_trusted_is_reported_once(
    apple, store, clock, caplog
):
    """Behind Docker's bridge the proxy arrives from 172.17.0.1, not 127.0.0.1:
    uvicorn then ignores X-Forwarded-For and every caller shares one bucket."""
    app = make_app(apple, store, clock)
    rec = Recorder(app, "172.17.0.1")
    caplog.set_level(logging.WARNING, logger="mindflock_relay")
    for _ in range(3):
        await rec(BASE + "/v1/unregister", {"x-forwarded-for": "203.0.113.9"}, b"{}")
    warnings = [r.getMessage() for r in caplog.records if "proxy" in r.getMessage()]
    assert len(warnings) == 1, warnings
    assert "MFR_FORWARDED_ALLOW_IPS" in warnings[0]
    assert "172.17.0.1" not in warnings[0] and "203.0.113.9" not in warnings[0]


async def test_m1_no_report_for_a_public_caller_or_a_trusted_proxy(
    apple, store, clock, caplog
):
    app = make_app(apple, store, clock)
    caplog.set_level(logging.WARNING, logger="mindflock_relay")
    # uvicorn already replaced the client with the forwarded one (trusted proxy).
    await Recorder(app, "203.0.113.9")(
        BASE + "/v1/unregister", {"x-forwarded-for": "203.0.113.9"}, b"{}"
    )
    # A private caller with no forwarding header: a local trial, not a proxy.
    await Recorder(app, "10.1.2.3")(BASE + "/v1/unregister", {}, b"{}")
    assert not [r for r in caplog.records if "proxy" in r.getMessage()]


# --- M3: junk registrations ------------------------------------------------------


def test_m3_ipv6_sources_are_cut_to_48():
    assert source_network("2001:db8:1:2::1") == source_network("2001:db8:1:ffff::1")
    assert source_network("2001:db8:1::1") != source_network("2001:db8:2::1")
    assert source_network("203.0.113.7") == "203.0.113.7"
    assert source_network("::ffff:203.0.113.7") == "203.0.113.7"


async def test_m3_registrations_never_sent_to_expire_after_a_day(
    app, phone, computer, relay, store, clock, keys
):
    lim = relay.cfg.limits
    assert lim.unproven_ttl == 86400
    junk = PhoneClient(BASE, pair()[1], Recorder(app, "198.51.100.77"))
    await junk.register(DEVICE_2)
    await phone.register(DEVICE)
    assert await computer.send_card("k-review", {}) == Result.SENT  # proves it
    clock.advance(lim.unproven_ttl - 3600)
    await junk.register(DEVICE_2)  # re-registering does not restart its day
    clock.advance(3601)
    relay.maintain()
    assert store.count() == 1
    assert store.get(e2e.token_hash(keys[0].sender_token)) is not None


async def test_m3_a_phone_that_got_a_push_keeps_30_days(
    phone, computer, relay, store, clock
):
    lim = relay.cfg.limits
    await phone.register(DEVICE)
    await computer.send_card("k-review", {})
    clock.advance(lim.registration_ttl - 10)
    relay.maintain()
    assert store.count() == 1
    clock.advance(20)
    relay.maintain()
    assert store.count() == 0


async def test_m3_a_new_address_is_unproven_again(phone, computer, relay, store, clock):
    await phone.register(DEVICE)
    await computer.send_card("k-review", {})
    await phone.register(DEVICE_2)  # Apple gave the phone a new address
    clock.advance(relay.cfg.limits.unproven_ttl + 1)
    relay.maintain()
    assert store.count() == 0


async def test_m3_only_a_notification_proves_a_registration(
    phone, computer, relay, store, clock
):
    """A Live Activity start reaches the start address, not the device address."""
    from mindflock_relay.client import new_activity_id

    await phone.register(DEVICE, la_start_token=START)
    assert await computer.activity("start", new_activity_id(), {}, {}) == Result.SENT
    clock.advance(relay.cfg.limits.unproven_ttl + 1)
    relay.maintain()
    assert store.count() == 0


async def test_m3_new_registrations_have_a_global_rate_cap(apple, store, clock):
    lim = Limits(new_registration_burst=3, new_registration_rate=0.01)
    app = make_app(apple, store, clock, limits=lim)
    phones = [
        PhoneClient(BASE, pair()[1], Recorder(app, f"198.51.100.{i}")) for i in range(5)
    ]
    codes = [await p.register(DEVICE) for p in phones[:4]]
    assert codes == [200, 200, 200, 429]
    assert await phones[0].register(DEVICE) == 200  # an existing one may refresh
    clock.advance(100)
    assert await phones[4].register(DEVICE) == 200


def test_m3_junk_can_never_fill_the_table():
    """New rows per day times the unproven lifetime stays far under the cap."""
    lim = Limits()
    junk_max = lim.new_registration_rate * lim.unproven_ttl + lim.new_registration_burst
    assert junk_max <= lim.max_registrations * 0.2


async def test_m3_one_push_address_holds_a_bounded_number_of_pairings(
    apple, store, clock
):
    app = make_app(apple, store, clock, limits=Limits(max_per_device=2))
    rec = Recorder(app)
    phones = [PhoneClient(BASE, pair()[1], rec) for _ in range(3)]
    assert [await p.register(DEVICE) for p in phones] == [200, 200, 409]
    assert await phones[2].register(DEVICE_2) == 200


# --- M4: one person cannot delete another's registration -------------------------


def test_m4_development_is_off_by_default():
    assert Config().allow_development is False
    assert from_env({"MFR_FAKE_APPLE": "1"}).allow_development is False
    assert from_env(
        {"MFR_FAKE_APPLE": "1", "MFR_ALLOW_DEVELOPMENT": "1"}
    ).allow_development


async def attacker_and_victim(apple, store, clock):
    app = make_app(apple, store, clock, allow_development=True)
    victim, attacker = pair(), pair()
    await PhoneClient(BASE, victim[1], Recorder(app, "198.51.100.1")).register(DEVICE)
    rec = Recorder(app, "198.51.100.2")
    await PhoneClient(BASE, attacker[1], rec).register(DEVICE, env="development")
    return app, victim, attacker, ComputerClient(BASE, attacker[0], rec, lambda: True)


async def test_m4_bad_device_token_deletes_only_the_sending_registration(
    apple, store, clock
):
    _, victim, attacker, sender = await attacker_and_victim(apple, store, clock)
    apple.answers[("development", DEVICE)] = ApnsResult(400, "BadDeviceToken")
    assert await sender.send_card("k-review", {}) == Result.GONE
    assert store.get(e2e.token_hash(victim[0].sender_token)) is not None
    assert store.get(e2e.token_hash(attacker[0].sender_token)) is None


async def test_m4_unregistered_deletes_only_the_same_environment(apple, store, clock):
    _, victim, _, sender = await attacker_and_victim(apple, store, clock)
    clock.advance(10)
    apple.answers[("development", DEVICE)] = ApnsResult(
        410, "Unregistered", int(clock() * 1000)
    )
    assert await sender.send_card("k-review", {}) == Result.GONE
    assert store.get(e2e.token_hash(victim[0].sender_token)) is not None


async def test_m4_dead_live_activity_addresses_touch_only_the_sender(
    apple, store, clock
):
    from mindflock_relay.client import new_activity_id

    app = make_app(apple, store, clock, allow_development=True)
    victim, attacker = pair(), pair()
    v_rec, a_rec = Recorder(app, "198.51.100.1"), Recorder(app, "198.51.100.2")
    v_phone = PhoneClient(BASE, victim[1], v_rec)
    await v_phone.register(DEVICE, la_start_token=START)
    aid = new_activity_id()
    await v_phone.activity_token(aid, ACTIVITY_TOKEN)
    a_phone = PhoneClient(BASE, attacker[1], a_rec)
    await a_phone.register(DEVICE_2, env="development", la_start_token=START)
    a_aid = new_activity_id()
    await a_phone.activity_token(a_aid, ACTIVITY_TOKEN)
    apple.answers[("development", START)] = ApnsResult(400, "BadDeviceToken")
    apple.answers[("development", ACTIVITY_TOKEN)] = ApnsResult(400, "BadDeviceToken")
    sender = ComputerClient(BASE, attacker[0], a_rec, lambda: True)
    # The attacker's registration survives (only activity addresses died), so
    # it is told 502 apple, not gone.
    assert await sender.activity("start", new_activity_id(), {}, {}) == Result.FAILED
    assert await sender.activity("update", a_aid, {}) == Result.FAILED
    v_key = e2e.token_hash(victim[0].sender_token)
    assert store.get(v_key).la_start_token == START
    assert store.get_activity(v_key, aid) == ACTIVITY_TOKEN


# --- minors ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body,code",
    [
        ({"env": "production", "device_token": DEVICE + "\n"}, "bad_device_token"),
        (
            {
                "env": "production",
                "device_token": DEVICE,
                "la_start_token": START + "\n",
            },
            "bad_start_token",
        ),
    ],
)
async def test_minor_a_trailing_newline_is_not_a_push_address(http, keys, body, code):
    r = await http.post("/v1/register", headers=auth(keys[1].sender_token), json=body)
    assert r.status_code == 400 and r.json() == {"error": code}


async def test_minor_a_trailing_newline_is_not_an_activity_id(http, phone, keys):
    await phone.register(DEVICE)
    r = await http.post(
        "/v1/activity/token",
        headers=auth(keys[1].sender_token),
        json={"activity_id": "a" * 32 + "\n", "token": ACTIVITY_TOKEN},
    )
    assert r.json() == {"error": "bad_activity_id"}


async def test_minor_deeply_nested_json_is_a_bad_request(http, keys):
    """On CPython 3.12 the C decoder parses the deepest body the caps allow
    (about 2000 levels) without RecursionError, so this was never a 500 here;
    the request is refused like any other wrong shape."""
    deep = b'{"a":' + b"[" * 2040 + b"]" * 2040 + b"}"
    r = await http.post("/v1/send", headers=auth(keys[0].sender_token), content=deep)
    assert r.status_code == 400


async def test_minor_a_recursion_error_while_parsing_is_bad_json(
    http, keys, monkeypatch
):
    """A decoder that does recurse (the pure-Python one) answers 400, not 500."""
    from mindflock_relay import app as appmod

    def deep(_raw):
        raise RecursionError("maximum recursion depth exceeded")

    monkeypatch.setattr(appmod.json, "loads", deep)
    r = await http.post("/v1/send", headers=auth(keys[0].sender_token), content=b"{}")
    assert r.status_code == 400 and r.content == b'{"error":"bad_json"}'


async def test_minor_a_slow_body_is_cut_off(apple, store, clock, keys):
    app = make_app(apple, store, clock, limits=Limits(body_timeout=0.05))
    http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("203.0.113.7", 1)),
        base_url=BASE,
    )

    async def slow():
        yield b'{"env":'
        await asyncio.sleep(0.5)
        yield b'"production"}'

    r = await http.post(
        "/v1/register", headers=auth(keys[1].sender_token), content=slow()
    )
    assert r.status_code == 408 and r.json() == {"error": "timeout"}


@pytest.mark.parametrize(
    "path,cap",
    [
        ("/v1/register", 1024),
        ("/v1/unregister", 512),
        ("/v1/activity/token", 512),
        ("/v1/send", 4096),
        ("/v1/activity/send", 4096),
    ],
)
async def test_minor_every_post_route_enforces_its_cap(http, keys, path, cap):
    body = b'{"x":"' + b"a" * (cap - 7) + b'"}'
    assert len(body) == cap + 1
    r = await http.post(path, headers=auth(keys[0].sender_token), content=body)
    assert r.status_code == 413


def test_minor_limits_has_no_unused_body_cap():
    assert not hasattr(Limits(), "max_body")


async def test_minor_the_maintenance_loop_survives_an_error(store, caplog):
    from mindflock_relay.app import maintenance_loop

    calls = []

    class Flaky:
        async def maintain_async(self):  # the loop runs the purge in a thread
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("disk said no: secret-path-4471")

        def sweep(self):
            pass

    caplog.set_level(logging.ERROR, logger="mindflock_relay")
    task = asyncio.create_task(maintenance_loop(Flaky(), 0.01, 0.01))
    await asyncio.sleep(0.1)
    task.cancel()
    assert len(calls) >= 2
    lines = [r.getMessage() for r in caplog.records]
    assert any("RuntimeError" in line for line in lines)
    assert not any("secret-path-4471" in line for line in lines)


async def test_minor_rate_limit_tables_are_swept_every_minute(app, relay, clock):
    """'Forgets it about an hour after the last call': the sweep runs each minute,
    not only with the hourly clean-up or the next call."""
    from mindflock_relay.app import maintenance_loop

    assert relay.cfg.limits.sweep_every <= 60
    relay.limit(relay.per_source, relay.source_key("203.0.113.50"))
    clock.advance(relay.cfg.limits.forget_after + 1)
    calls = []

    async def hourly():  # the hourly part, not run here
        calls.append("purge")

    relay.maintain_async = hourly
    task = asyncio.create_task(maintenance_loop(relay, 3600, 0.01))
    await asyncio.sleep(0.05)
    task.cancel()
    assert len(relay.per_source) == 0


async def test_minor_apple_403_opens_a_short_breaker():
    from cryptography.hazmat.primitives.asymmetric import ec

    from mindflock_relay.apns import BREAKER_SECONDS, ApnsPush, HttpApns

    from .conftest import Clock

    seen = []

    def apple(request):
        seen.append(request)
        return httpx.Response(403, json={"reason": "InvalidProviderToken"})

    clock = Clock()
    client = HttpApns(
        httpx.AsyncClient(transport=httpx.MockTransport(apple)),
        ec.generate_private_key(ec.SECP256R1()),  # throwaway, this run only
        "KEYID12345",
        "TEAMID1234",
        clock=Clock(),
        monotonic=clock,  # the breaker runs on the monotonic clock (D50)
    )
    push = ApnsPush("production", DEVICE, "alert", TOPIC, 10, 1, b"{}")
    assert (await client.send(push)).status == 403
    held = await client.send(push)
    assert held.status == 0 and held.reason == "held" and len(seen) == 1
    clock.advance(BREAKER_SECONDS)
    assert (await client.send(push)).status == 403 and len(seen) == 2


def test_minor_the_apple_key_in_an_environment_variable_is_warned_about():
    from mindflock_relay.__main__ import startup_warnings

    cfg = from_env(
        {
            "MFR_APNS_TOPIC": TOPIC,
            "MFR_APNS_TEAM_ID": "TEAMID1234",
            "MFR_APNS_KEY_ID": "KEYID12345",
            "MFR_APNS_KEY": "not a real key",  # pragma: allowlist secret
        }
    )
    assert any("MFR_APNS_KEY_FILE" in w for w in startup_warnings(cfg))
    assert not startup_warnings(Config(fake_apple=False, key_source="file"))


async def test_minor_clear_carries_only_the_card_id(phone, computer, apple, keys):
    await phone.register(DEVICE)
    assert await computer.send_clear("c_42") == Result.SENT
    payload = json.loads(apple.sent[-1].payload)
    opened = e2e.PhoneInbox(keys[1]).open_notify("clear", payload["c"])
    assert opened["card"] == {"id": "c_42"}


def test_minor_the_seen_set_is_shared_storage_not_one_process():
    """A notification service extension is a new process per push: the seen ids
    live in the app group, so a second inbox over the same storage refuses a replay."""
    ck, pk = pair()
    blob = e2e.seal(
        ck,
        e2e.aad_notify("k-stop"),
        e2e.new_message({"kind": "k-stop"}, ttl=600),
        e2e.NOTIFY_SIZES,
    )
    app_group: dict = {}
    e2e.PhoneInbox(pk, seen=app_group).open_notify("k-stop", blob)
    with pytest.raises(e2e.E2EError, match="seen before"):
        e2e.PhoneInbox(pk, seen=app_group).open_notify("k-stop", blob)


def test_minor_apns_comment_does_not_claim_reasons_are_passed_back():
    from pathlib import Path

    from .conftest import RELAY_DIR

    text = (RELAY_DIR / "mindflock_relay" / "apns.py").read_text()
    assert "passed back" not in text
    assert Path(RELAY_DIR / "APPLE.md").read_text().count("`reason` passed on") == 0
