"""The relay's HTTP API with a fake Apple (relay/mindflock_relay/app.py)."""

from __future__ import annotations

import json

import pytest

from mindflock_relay import e2e
from mindflock_relay.apns import ApnsResult
from mindflock_relay.client import Result, new_activity_id
from mindflock_relay.config import Config, Limits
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
from mindflock_relay.app import create_app


def sealed(keys, kind="k-review", size=10):
    msg = e2e.new_message({"kind": kind, "card": {"t": "x" * size}}, ttl=60)
    return e2e.seal(keys, e2e.aad_notify(kind), msg, e2e.NOTIFY_SIZES)


async def test_health(http):
    r = await http.get("/v1/health")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["cache-control"] == "no-store"


async def test_register_send_unregister(phone, computer, apple, store, keys):
    assert await phone.register(DEVICE) == 200
    assert await computer.send_card("k-permission", {"headline": "h"}) == Result.SENT
    [push] = apple.sent
    assert push.env == "production" and push.token == DEVICE
    assert push.push_type == "alert" and push.topic == TOPIC and push.priority == 10
    payload = json.loads(push.payload)
    assert payload["aps"]["category"] == "k-permission"
    assert payload["aps"]["mutable-content"] == 1
    assert payload["k"] == "k-permission"
    # Only the phone can open it.
    opened = e2e.PhoneInbox(keys[1]).open_notify("k-permission", payload["c"])
    assert opened["card"] == {"headline": "h"}
    assert await phone.unregister() == 200
    assert store.get(e2e.token_hash(keys[0].sender_token)) is None
    assert await computer.send_card("k-permission", {}) == Result.NOT_REGISTERED
    assert len(apple.sent) == 1


async def test_computer_can_unregister_too(phone, computer, store, keys):
    await phone.register(DEVICE)
    assert await computer.unregister() == Result.SENT
    assert store.count() == 0


async def test_register_is_an_idempotent_replace(apple, store, clock, keys):
    app = create_app(
        Config(topic=TOPIC, fake_apple=True, allow_development=True),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    from mindflock_relay.client import PhoneClient

    phone = PhoneClient(BASE, keys[1], Recorder(app))
    await phone.register(DEVICE, la_start_token=START)
    await phone.register(DEVICE_2, env="development")
    reg = store.get(e2e.token_hash(keys[1].sender_token))
    assert (reg.device_token, reg.env, reg.la_start_token) == (
        DEVICE_2,
        "development",
        None,
    )
    assert store.count() == 1


async def test_background_kind_is_a_silent_push(phone, computer, apple):
    await phone.register(DEVICE)
    assert await computer.send_card("clear", {"card_id": "c1"}) == Result.SENT
    [push] = apple.sent
    payload = json.loads(push.payload)
    assert push.push_type == "background" and push.priority == 5
    assert payload["aps"] == {"content-available": 1}


@pytest.mark.parametrize(
    "header",
    [
        None,
        "Bearer",
        "Bearer abc",
        "Basic " + "a" * 64,
        "Bearer " + "A" * 64,
        "Bearer " + "g" * 64,
    ],
)
async def test_auth_is_required_and_strict(http, header):
    headers = {"authorization": header} if header else {}
    r = await http.post("/v1/send", headers=headers, json={"kind": "k-review", "c": ""})
    assert r.status_code == 401 and r.json() == {"error": "unauthorized"}


async def test_unknown_or_missing_fields_are_refused(http, phone, keys):
    await phone.register(DEVICE)
    token = keys[0].sender_token
    blob = sealed(keys[0])
    r = await http.post(
        "/v1/send",
        headers=auth(token),
        json={"kind": "k-review", "c": blob, "headline": "x"},
    )
    assert r.json() == {"error": "unknown_field"}
    r = await http.post("/v1/send", headers=auth(token), json={"kind": "k-review"})
    assert r.json() == {"error": "missing_field"}
    r = await http.post(
        "/v1/register",
        headers=auth(token),
        json={"env": "production", "device_token": DEVICE, "name": "x"},
    )
    assert r.json() == {"error": "unknown_field"}


@pytest.mark.parametrize(
    "body,code",
    [
        ({"env": "staging", "device_token": DEVICE}, "bad_env"),
        ({"env": "production", "device_token": "zz" * 32}, "bad_device_token"),
        ({"env": "production", "device_token": "ab" * 10}, "bad_device_token"),
        ({"env": "production", "device_token": "AB" * 32}, "bad_device_token"),
        (
            {"env": "production", "device_token": "abc" * 31},
            "bad_device_token",
        ),  # odd length
        (
            {"env": "production", "device_token": DEVICE, "la_start_token": 5},
            "bad_start_token",
        ),
    ],
)
async def test_register_validates(http, keys, body, code):
    r = await http.post("/v1/register", headers=auth(keys[1].sender_token), json=body)
    assert r.status_code == 400 and r.json() == {"error": code}


async def test_development_can_be_switched_off(apple, store, clock, keys):
    app = create_app(
        Config(topic=TOPIC, fake_apple=True, allow_development=False),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    rec = Recorder(app)
    status, _, body = await rec(
        BASE + "/v1/register",
        auth(keys[1].sender_token),
        json.dumps({"env": "development", "device_token": DEVICE}).encode(),
    )
    assert status == 400 and json.loads(body) == {"error": "bad_env"}


async def test_kind_must_be_on_the_list(http, phone, keys):
    await phone.register(DEVICE)
    for kind in ("k-unknown", "", 7, "my-session-name"):
        r = await http.post(
            "/v1/send",
            headers=auth(keys[0].sender_token),
            json={"kind": kind, "c": sealed(keys[0])},
        )
        assert r.status_code == 400 and r.json() == {"error": "bad_kind"}


async def test_blob_must_be_padded_and_sealed_shape(http, phone, keys):
    await phone.register(DEVICE)
    import base64

    for c in ("hello", base64.b64encode(b"\x01" + b"x" * 100).decode(), None, ["x"]):
        r = await http.post(
            "/v1/send",
            headers=auth(keys[0].sender_token),
            json={"kind": "k-review", "c": c},
        )
        assert r.status_code == 400 and r.json() == {"error": "bad_blob"}


async def test_body_size_limits(http, keys, relay):
    token = keys[0].sender_token
    huge = b'{"kind":"k-review","c":"' + b"A" * 5000 + b'"}'
    r = await http.post("/v1/send", headers=auth(token), content=huge)
    assert r.status_code == 413 and r.json() == {"error": "too_large"}

    async def chunks():  # no Content-Length: the cap still holds while streaming
        for _ in range(10):
            yield b"A" * 1000

    r = await http.post("/v1/register", headers=auth(token), content=chunks())
    assert r.status_code == 413
    r = await http.post("/v1/register", headers=auth(token), content=b"[1,2]")
    assert r.json() == {"error": "bad_json"}
    r = await http.post("/v1/register", headers=auth(token), content=b"\xff\xfe")
    assert r.json() == {"error": "bad_json"}


async def test_largest_allowed_pushes_fit_apples_limit(phone, computer, apple, keys):
    await phone.register(DEVICE, la_start_token=START)
    big_card = {"t": "x" * 1900}
    assert await computer.send_card("k-permission", big_card) == Result.SENT
    big_state = {"t": "y" * 850}  # near the 1024-byte cap for one Live Activity blob
    assert (
        await computer.activity("start", new_activity_id(), big_state, {"t": "z" * 850})
        == Result.SENT
    )
    assert all(len(p.payload) <= 4096 for p in apple.sent)


async def test_rate_limit_per_registration(phone, computer, apple, clock, relay):
    await phone.register(DEVICE)
    burst = int(relay.cfg.limits.send_burst)
    results = [await computer.send_card("k-review", {}) for _ in range(burst + 1)]
    assert results[:burst] == [Result.SENT] * burst
    assert results[-1] == Result.RATE_LIMITED
    clock.advance(1 / relay.cfg.limits.send_rate)
    assert await computer.send_card("k-review", {}) == Result.SENT


async def test_rate_limit_answer_says_when_to_retry(http, phone, keys, relay):
    await phone.register(DEVICE)
    for _ in range(int(relay.cfg.limits.send_burst)):
        await http.post(
            "/v1/send",
            headers=auth(keys[0].sender_token),
            json={"kind": "k-review", "c": sealed(keys[0])},
        )
    r = await http.post(
        "/v1/send",
        headers=auth(keys[0].sender_token),
        json={"kind": "k-review", "c": sealed(keys[0])},
    )
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


async def test_one_registration_cannot_use_up_anothers_limit(app, apple, relay):
    a, b = pair(), pair()
    rec_a, rec_b = Recorder(app, "198.51.100.1"), Recorder(app, "198.51.100.2")
    from mindflock_relay.client import ComputerClient, PhoneClient

    for keys, rec, dev in ((a, rec_a, DEVICE), (b, rec_b, DEVICE_2)):
        await PhoneClient(BASE, keys[1], rec).register(dev)
    ca = ComputerClient(BASE, a[0], rec_a, lambda: True)
    cb = ComputerClient(BASE, b[0], rec_b, lambda: True)
    for _ in range(int(relay.cfg.limits.send_burst) + 3):
        await ca.send_card("k-review", {})
    assert await cb.send_card("k-review", {}) == Result.SENT


async def test_rate_limit_per_source_address(apple, store, clock):
    lim = Limits(source_burst=5, source_rate=0.01)
    app = create_app(
        Config(topic=TOPIC, fake_apple=True, limits=lim),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    near, far = Recorder(app, "192.0.2.10"), Recorder(app, "192.0.2.11")
    statuses = [(await near(BASE + "/v1/register", {}, b"{}"))[0] for _ in range(6)]
    assert statuses[:5] == [401] * 5 and statuses[5] == 429
    assert (await far(BASE + "/v1/register", {}, b"{}"))[0] == 401
    # IPv6: one /64 is one source, whatever the last 64 bits are.
    v6 = [Recorder(app, f"2001:db8:1:2::{i}") for i in range(6)]
    statuses = [(await r(BASE + "/v1/register", {}, b"{}"))[0] for r in v6]
    assert statuses[-1] == 429


async def test_register_calls_have_their_own_tighter_limit(apple, store, clock, keys):
    lim = Limits(register_burst=3, register_rate=0.001)
    app = create_app(
        Config(topic=TOPIC, fake_apple=True, limits=lim),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    rec = Recorder(app)
    from mindflock_relay.client import PhoneClient

    phone = PhoneClient(BASE, keys[1], rec)
    assert [await phone.register(DEVICE) for _ in range(4)] == [200, 200, 200, 429]


async def test_capacity_refuses_new_registrations_only(apple, store, clock):
    app = create_app(
        Config(topic=TOPIC, fake_apple=True, limits=Limits(max_registrations=1)),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    rec = Recorder(app)
    from mindflock_relay.client import PhoneClient

    first, second = PhoneClient(BASE, pair()[1], rec), PhoneClient(BASE, pair()[1], rec)
    assert await first.register(DEVICE) == 200
    assert await second.register(DEVICE_2) == 503
    assert await first.register(DEVICE_2) == 200  # an existing one may refresh


# --- dead addresses ---------------------------------------------------------------


async def test_unregistered_at_apple_deletes_every_registration_with_it(
    app, apple, store, clock
):
    from mindflock_relay.client import ComputerClient, PhoneClient

    rec = Recorder(app)
    one, two, other = pair(), pair(), pair()  # one phone paired with two computers
    for keys, dev in ((one, DEVICE), (two, DEVICE), (other, DEVICE_2)):
        await PhoneClient(BASE, keys[1], rec).register(dev)
    clock.advance(10)
    apple.answers[DEVICE] = ApnsResult(410, "Unregistered", int(clock() * 1000))
    assert (
        await ComputerClient(BASE, one[0], rec, lambda: True).send_card("k-review", {})
        == Result.GONE
    )
    assert store.count() == 1 and store.get(e2e.token_hash(other[0].sender_token))


async def test_a_phone_that_registered_again_after_apple_said_gone_stays(
    phone, computer, apple, store, clock
):
    await phone.register(DEVICE)
    apple.answers[DEVICE] = ApnsResult(410, "ExpiredToken", int((clock() - 5) * 1000))
    # Registered after Apple's timestamp: not deleted, so not "gone" either:
    # the computer must keep sending (502 apple, drop this push).
    assert await computer.send_card("k-review", {}) == Result.FAILED
    assert store.count() == 1


async def test_bad_device_token_is_dead_but_wrong_topic_is_not(
    phone, computer, apple, store
):
    await phone.register(DEVICE)
    apple.answers[DEVICE] = ApnsResult(400, "DeviceTokenNotForTopic")
    assert await computer.send_card("k-review", {}) == Result.FAILED
    assert store.count() == 1  # a relay set up for the wrong app must not wipe everyone
    apple.answers[DEVICE] = ApnsResult(400, "BadDeviceToken")
    assert await computer.send_card("k-review", {}) == Result.GONE
    assert store.count() == 0


async def test_apple_errors_map_to_fixed_answers(http, phone, keys, apple):
    await phone.register(DEVICE)
    for result, status, body in (
        (ApnsResult(429, "TooManyRequests"), 429, {"error": "rate_limited"}),
        (ApnsResult(403, "InvalidProviderToken"), 502, {"error": "apple"}),
        (ApnsResult(0, "network:ConnectError"), 502, {"error": "apple"}),
        (ApnsResult(503, "ServiceUnavailable"), 502, {"error": "apple"}),
    ):
        apple.answers[DEVICE] = result
        r = await http.post(
            "/v1/send",
            headers=auth(keys[0].sender_token),
            json={"kind": "k-review", "c": sealed(keys[0])},
        )
        assert (r.status_code, r.json()) == (status, body)


# --- Live Activities --------------------------------------------------------------


async def test_live_activity_start_update_end(phone, computer, apple, store, keys):
    await phone.register(DEVICE, la_start_token=START)
    aid = new_activity_id()
    assert (
        await computer.activity("start", aid, {"step": 1}, {"title": "t"})
        == Result.SENT
    )
    start = apple.sent[-1]
    p = json.loads(start.payload)["aps"]
    assert start.token == START and start.push_type == "liveactivity"
    assert start.topic == TOPIC + ".push-type.liveactivity" and start.priority == 10
    assert p["event"] == "start" and p["attributes-type"] == "SessionActivityAttributes"
    assert set(p) == {
        "timestamp",
        "event",
        "content-state",
        "attributes-type",
        "attributes",
        "alert",
    }
    view = e2e.ActivityView(keys[1])
    state = view.draw(p["attributes"]["c"], p["content-state"]["c"])
    attrs = e2e.open_sealed(keys[1], e2e.AAD_ACTIVITY_ATTRIBUTES, p["attributes"]["c"])
    assert state["aid"] == attrs["aid"] == aid and attrs["title"] == "t"
    assert (state["event"], state["seq"], state["state"]) == ("start", 0, {"step": 1})

    # The phone reports the started activity's own push address.
    assert await phone.activity_token(aid, ACTIVITY_TOKEN) == 200
    assert await computer.activity("update", aid, {"step": 2}) == Result.SENT
    upd = apple.sent[-1]
    assert upd.token == ACTIVITY_TOKEN and upd.priority == 5
    assert set(json.loads(upd.payload)["aps"]) == {
        "timestamp",
        "event",
        "content-state",
    }
    assert await computer.activity("end", aid, {"step": 3}) == Result.SENT
    assert apple.sent[-1].priority == 10
    reg_key = e2e.token_hash(keys[0].sender_token)
    assert store.get_activity(reg_key, aid) is None  # forgotten once ended
    assert await computer.activity("update", aid, {"step": 4}) == Result.NO_ACTIVITY


async def test_live_activity_start_needs_a_start_address(phone, computer):
    await phone.register(DEVICE)
    assert (
        await computer.activity("start", new_activity_id(), {}, {})
        == Result.NO_LIVE_ACTIVITY
    )


async def test_live_activity_validation(http, phone, keys):
    await phone.register(DEVICE, la_start_token=START)
    t = auth(keys[0].sender_token)
    aad = e2e.aad_activity_state("a" * 32)
    c = e2e.seal(keys[0], aad, {"x": 1}, e2e.ACTIVITY_SIZES)
    big = e2e.seal(keys[0], aad, {"x": "y" * 1500}, e2e.NOTIFY_SIZES)
    for body, code in (
        ({"event": "pause", "c": c}, "bad_event"),
        ({"event": "start", "c": c}, "missing_field"),
        ({"event": "start", "c": c, "a": c, "activity_id": "a" * 32}, "unknown_field"),
        ({"event": "update", "c": c, "activity_id": "session-name"}, "bad_activity_id"),
        ({"event": "update", "c": big, "activity_id": "a" * 32}, "bad_blob"),
    ):
        r = await http.post("/v1/activity/send", headers=t, json=body)
        assert r.json() == {"error": code}, body


async def test_activity_tokens_are_capped_per_registration(phone, relay):
    await phone.register(DEVICE)
    cap = relay.cfg.limits.max_activities
    codes = [
        await phone.activity_token(new_activity_id(), ACTIVITY_TOKEN)
        for _ in range(cap + 1)
    ]
    assert codes[:cap] == [200] * cap and codes[-1] == 409


async def test_dead_activity_address_is_dropped(phone, computer, apple, store, keys):
    await phone.register(DEVICE, la_start_token=START)
    aid = new_activity_id()
    await phone.activity_token(aid, ACTIVITY_TOKEN)
    apple.answers[ACTIVITY_TOKEN] = ApnsResult(410, "Unregistered")
    # Only the Live Activity's address died; the phone's registration stays,
    # so the answer is 502 apple, not gone (the computer keeps sending).
    assert await computer.activity("update", aid, {}) == Result.FAILED
    assert store.get_activity(e2e.token_hash(keys[0].sender_token), aid) is None
    assert await computer.activity("update", aid, {}) == Result.NO_ACTIVITY
    apple.answers[START] = ApnsResult(410, "Unregistered")
    assert await computer.activity("start", new_activity_id(), {}, {}) == Result.FAILED
    assert store.get(e2e.token_hash(keys[0].sender_token)).la_start_token is None
    assert (
        await computer.activity("start", new_activity_id(), {}, {})
        == Result.NO_LIVE_ACTIVITY
    )
    assert await computer.send_card("k-review", {}) == Result.SENT


# --- retention --------------------------------------------------------------------


async def test_retention_deletes_unused_registrations_and_old_activities(
    phone, computer, relay, store, clock, keys
):
    await phone.register(DEVICE)
    aid = new_activity_id()
    await phone.activity_token(aid, ACTIVITY_TOKEN)
    lim = relay.cfg.limits
    clock.advance(lim.activity_ttl + 1)
    await computer.send_card("k-review", {})  # a send counts as use
    relay.maintain()
    reg_key = e2e.token_hash(keys[0].sender_token)
    assert store.get(reg_key) and store.get_activity(reg_key, aid) is None
    clock.advance(lim.registration_ttl - 10)
    relay.maintain()
    assert store.get(reg_key)
    clock.advance(20)
    assert relay.maintain() == 1 and store.count() == 0


def test_operator_forget_by_push_id(tmp_path):
    from mindflock_relay.__main__ import main

    db = tmp_path / "relay.db"
    s = Store(str(db))
    ck, _ = pair()
    key = e2e.token_hash(ck.sender_token)
    s.upsert(key, "production", DEVICE, None, 1)
    s.close()
    import os

    os.environ["MFR_DB"] = str(db)
    try:
        assert main(["forget", "--push-id", "abc"]) == 2  # too short to be safe
        assert main(["forget", "--push-id", key.hex()[:16]]) == 0
    finally:
        del os.environ["MFR_DB"]
    assert Store(str(db)).count() == 0


def test_config_refuses_to_start_half_configured():
    with pytest.raises(ValueError, match="MFR_APNS_TOPIC"):
        Config().check()
    with pytest.raises(ValueError, match="background"):
        Config(fake_apple=True, kinds=frozenset({"k-review"})).check()
    Config(fake_apple=True).check()


def test_forgetting_after_an_hour_loses_no_limit():
    """Every bucket refills completely before it is forgotten."""
    lim = Limits()
    for burst, rate in (
        (lim.send_burst, lim.send_rate),
        (lim.source_burst, lim.source_rate),
        (lim.register_burst, lim.register_rate),
        (lim.new_registration_burst, lim.new_registration_rate),
    ):
        assert burst / rate <= lim.forget_after
