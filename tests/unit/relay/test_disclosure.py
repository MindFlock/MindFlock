"""Holds the code to the paragraph "What the push relay sees" (disclosure.py).

The ticket's first acceptance line, "a captured relay request contains no
session name, headline or code", is ``test_planted_card_text_appears_nowhere``:
it captures every request the computer and phone send the relay, every request
the relay sends Apple (through the real Apple client and a mock transport),
every response, every log line and the database file, and fails if a planted
session name, headline or piece of code shows up in any of them, raw or
base64-decoded. A positive control proves the phone can still read them.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from mindflock_relay import disclosure, e2e
from mindflock_relay.apns import HttpApns
from mindflock_relay.app import create_app
from mindflock_relay.client import ComputerClient, PhoneClient, Result, new_activity_id
from mindflock_relay.config import DEFAULT_KINDS, Config, Limits
from mindflock_relay.store import Store

from .conftest import (
    ACTIVITY_TOKEN,
    BASE,
    COMPUTER_IP,
    DEVICE,
    RELAY_DIR,
    START,
    TOPIC,
    Clock,
    Recorder,
    pair,
)

ROOT = RELAY_DIR.parent
SESSION = "zebra-csv-export-7781"
HEADLINE = "Wants to run uv add planted-redis-4410"
CODE = "def planted_function_9921(): return 42"
COMPUTER_NAME = "planted-laptop-3307"
NEEDLES = [SESSION, HEADLINE, CODE, COMPUTER_NAME]
PHONE_IP = "198.51.100.23"


def card():
    return {
        "id": "c_1",
        "kind": "k-permission",
        "session": SESSION,
        "computer": COMPUTER_NAME,
        "headline": HEADLINE,
        "look_at": CODE,
        "yes": "Sure, just this once",
        "no": "No thanks…",
    }


class AppleWire:
    """Apple's side of the real HttpApns: keeps each request as sent."""

    def __init__(self):
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield k
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def haystacks(raw: bytes):
    """The bytes themselves, plus every base64-decodable string inside JSON."""
    yield raw
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return
    for s in _strings(data):
        decoded = e2e.decode_blob(s)
        if decoded:
            yield decoded


def assert_absent(blobs, needles, what):
    for raw in blobs:
        for hay in haystacks(raw):
            for needle in needles:
                assert needle.encode() not in hay, f"{needle!r} found in {what}"


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A relay with a file database and the real Apple client on a mock wire."""
    clock = Clock()
    wire = AppleWire()
    apple = HttpApns(
        httpx.AsyncClient(transport=httpx.MockTransport(wire)),
        ec.generate_private_key(ec.SECP256R1()),  # throwaway, this run only
        "KEYID12345",
        "TEAMID1234",
        clock=clock,
    )
    db = tmp_path / "relay.db"
    store = Store(str(db))
    app = create_app(
        Config(db_path=str(db), topic=TOPIC, fake_apple=True),
        apple,
        store=store,
        clock=clock,
        monotonic=clock,
        maintain_every=None,
    )
    keys = pair()
    computer_wire = Recorder(app, COMPUTER_IP)
    phone_wire = Recorder(app, PHONE_IP)
    return {
        "app": app,
        "relay": app.state.relay,
        "clock": clock,
        "wire": wire,
        "db": db,
        "store": store,
        "keys": keys,
        "computer_wire": computer_wire,
        "phone_wire": phone_wire,
        "computer": ComputerClient(BASE, keys[0], computer_wire, lambda: True),
        "phone": PhoneClient(BASE, keys[1], phone_wire),
    }


async def run_everything(w):
    """Every route, with the planted card text in every message."""
    phone, computer = w["phone"], w["computer"]
    assert await phone.register(DEVICE, la_start_token=START) == 200
    assert (
        await computer.send_card("k-permission", card(), badge=3, thread=SESSION)
        == Result.SENT
    )
    assert (
        await computer.send_card("clear", {"card_id": "c_1", "session": SESSION})
        == Result.SENT
    )
    aid = new_activity_id()
    state = {"session": SESSION, "step": HEADLINE, "code": CODE}
    assert (
        await computer.activity(
            "start", aid, state, {"session": SESSION, "computer": COMPUTER_NAME}
        )
        == Result.SENT
    )
    assert await phone.activity_token(aid, ACTIVITY_TOKEN) == 200
    assert await computer.activity("update", aid, state) == Result.SENT
    assert await computer.activity("end", aid, state) == Result.SENT
    # A careless client that puts plaintext in the request is refused, and the
    # refusal does not echo it. (Its own wire is not one the capture checks:
    # it is the careless client's request, not the reference client's.)
    careless = Recorder(w["app"], COMPUTER_IP)
    status, _, body = await careless(
        BASE + "/v1/send",
        {"authorization": f"Bearer {w['keys'][0].sender_token}"},
        json.dumps({"kind": "k-review", "c": "x", "session": SESSION}).encode(),
    )
    assert status == 400 and SESSION.encode() not in body
    status, _, body = await careless(
        BASE + "/v1/send",
        {"authorization": f"Bearer {w['keys'][0].sender_token}"},
        json.dumps({"kind": SESSION, "c": "x"}).encode(),
    )
    assert status == 400 and SESSION.encode() not in body


async def test_planted_card_text_appears_nowhere(world, caplog):
    w = world
    caplog.set_level(logging.DEBUG)  # every logger, every level, httpx included
    await run_everything(w)

    sent_to_relay = [
        b for (_, _, b) in w["computer_wire"].requests + w["phone_wire"].requests
    ]
    sent_to_relay += [
        json.dumps(h).encode() + u.encode() for (u, h, _) in w["computer_wire"].requests
    ]
    to_apple = [r.content for r in w["wire"].requests]
    to_apple += [
        str(r.url).encode() + json.dumps(dict(r.headers)).encode()
        for r in w["wire"].requests
    ]
    assert len(w["wire"].requests) == 5

    # Positive control: the card really was on the wire, sealed, and the phone reads it.
    alert = json.loads(w["wire"].requests[0].content)
    opened = e2e.PhoneInbox(w["keys"][1]).open_notify("k-permission", alert["c"])
    assert (
        opened["card"]["session"] == SESSION and opened["card"]["headline"] == HEADLINE
    )
    assert opened["thread"] == SESSION and opened["badge"] == 3

    assert_absent(sent_to_relay, NEEDLES, "a request to the relay")
    assert_absent(to_apple, NEEDLES, "a request to Apple")
    assert_absent(
        [r.getMessage().encode() for r in caplog.records], NEEDLES, "a log line"
    )
    w["store"].close()
    files = [p.read_bytes() for p in Path(w["db"]).parent.glob("relay.db*")]
    assert files
    assert_absent(files, NEEDLES, "the database file")


async def test_with_the_relays_logging_no_line_holds_an_address_or_token(world, caplog):
    """Production logging (__main__.setup_logging): one fixed-vocabulary line per request."""
    from mindflock_relay.__main__ import QUIET_LOGGERS, setup_logging

    saved = {
        n: (logging.getLogger(n).level, logging.getLogger(n).disabled)
        for n in ("mindflock_relay", *QUIET_LOGGERS)
    }
    try:
        setup_logging()
        caplog.set_level(logging.DEBUG, logger="mindflock_relay")
        await run_everything(world)
        lines = [r.getMessage() for r in caplog.records]
        secrets = [
            DEVICE,
            START,
            ACTIVITY_TOKEN,
            world["keys"][0].sender_token,
            COMPUTER_IP,
            PHONE_IP,
            *NEEDLES,
        ]
        for line in lines:
            for s in secrets:
                assert s not in line, f"{s!r} in log line {line!r}"
        ours = [l for l in lines if l.startswith("event=")]
        assert ours and all(
            re.fullmatch(
                r"event=[a-z-]+ kind=[a-z0-9-]+ status=\d{3} apple=(\d{3}|-|network|held) ms=\d+",
                l,
            )
            for l in ours
        ), ours
    finally:
        for n, (level, disabled) in saved.items():
            logging.getLogger(n).setLevel(level)
            logging.getLogger(n).disabled = disabled


async def test_network_addresses_are_kept_only_scrambled_and_forgotten_in_an_hour(
    world,
):
    """An hour after the last call, or a day after a phone registered from the
    address: the per-source sign-up bucket keeps its entry until it is full
    again, or forgetting it would hand back a burst (DECISIONS.md D13)."""
    w = world
    await run_everything(w)
    relay = w["relay"]
    tables = (
        relay.per_source,
        relay.per_source_register,
        relay.per_registration,
        relay.per_address,
        relay.per_registration_reserve,
    )
    for table in tables + (relay.per_source_new,):
        for key in table.keys():
            assert COMPUTER_IP.encode() not in key and PHONE_IP.encode() not in key
            assert DEVICE.encode() not in key and bytes.fromhex(DEVICE) not in key
    assert relay.in_flight == {}  # requests in progress: none once they end
    assert len(relay.per_source_new) == 1  # the phone's address registered
    w["clock"].advance(relay.cfg.limits.forget_after)
    relay.maintain()
    assert all(len(t) == 0 for t in tables)
    assert len(relay.per_source_new) == 1
    w["clock"].advance(86400 - relay.cfg.limits.forget_after)
    relay.maintain()
    assert len(relay.per_source_new) == 0
    w["store"].close()
    for p in Path(w["db"]).parent.glob("relay.db*"):
        raw = p.read_bytes()
        assert COMPUTER_IP.encode() not in raw and PHONE_IP.encode() not in raw


def test_what_is_stored_is_exactly_what_the_paragraph_lists():
    """Push addresses (+ a random label per Live Activity), the test-build flag,
    the check value, and when they were last used. Nothing else."""
    s = Store(":memory:")
    assert s.columns("registrations") == [
        "reg_key",
        "env",
        "device_token",
        "la_start_token",
        "updated_at",
        "used_at",
    ]
    assert s.columns("activities") == ["reg_key", "activity_id", "token", "updated_at"]


async def test_apple_gets_only_the_relays_own_words_kind_and_blob(world):
    w = world
    await run_everything(w)
    cfg = w["relay"].cfg
    allowed_aps = {
        "alert",
        "mutable-content",
        "category",
        "sound",
        "content-available",
        "timestamp",
        "event",
        "content-state",
        "attributes-type",
        "attributes",
    }
    for req in w["wire"].requests:
        payload = json.loads(req.content)
        assert set(payload) <= {"aps", "k", "c"}
        aps = payload["aps"]
        assert set(aps) <= allowed_aps
        if "alert" in aps:
            assert aps["alert"]["title"] == cfg.alert_title
            assert aps["alert"]["body"] in (cfg.alert_body, cfg.activity_alert_body)
        for field in ("content-state", "attributes"):
            if field in aps:
                assert set(aps[field]) == {"c"}
        for name in req.headers:
            assert name in {
                "authorization",
                "apns-push-type",
                "apns-topic",
                "apns-priority",
                "apns-expiration",
                "content-type",
                "content-length",
                "host",
                "accept",
                "accept-encoding",
                "connection",
                "user-agent",
            }, name


def test_the_relay_has_no_route_for_answers():
    """'Your answers go straight from your phone to your computer.'"""
    app = create_app(
        Config(topic=TOPIC, fake_apple=True),
        None,
        store=Store(":memory:"),
        maintain_every=None,
    )
    assert {r.path for r in app.routes} == {
        "/v1/health",
        "/v1/register",
        "/v1/unregister",
        "/v1/activity/token",
        "/v1/send",
        "/v1/activity/send",
    }


def test_numbers_in_the_paragraph_match_the_code():
    text = disclosure.WHAT_THE_RELAY_SEES
    lim = Limits()
    assert "one of four sizes" in text and len(e2e.NOTIFY_SIZES) == 4
    assert "one of three sizes" in text and len(e2e.ACTIVITY_SIZES) == 3
    assert set(e2e.ACTIVITY_SIZES) <= set(e2e.NOTIFY_SIZES)
    assert "about an hour after its last call" in text and lim.forget_after == 3600
    assert lim.sweep_every <= 60  # "about": forgotten within a minute of the hour
    # The per-source sign-up bucket keeps its entry until it is full again.
    assert "about a day after a phone last registered from it" in text
    assert lim.source_new_registration_burst / lim.source_new_registration_rate == 86400
    assert "how many of its calls run at once" in text and lim.source_in_flight == 8
    assert "30 days without use" in text and lim.registration_ttl == 30 * 86400
    assert lim.unproven_ttl <= lim.registration_ttl
    assert lim.activity_ttl <= lim.registration_ttl
    assert "log files after 14 days" in text and lim.log_days == 14
    assert "only your phone and your computer can open it" in text
    assert (
        '"asks you"' in text
        and "k-permission" in DEFAULT_KINDS
        and "k-question" in DEFAULT_KINDS
    )
    assert '"ready to review"' in text and "k-review" in DEFAULT_KINDS


def test_the_off_switch_sentence_waits_for_t153_and_t157():
    """Not true of the app until the computer's switch and the phone's side exist."""
    text = disclosure.WHAT_THE_RELAY_SEES
    assert disclosure.OFF_SWITCH_SENTENCE not in text
    assert "turn the relay off" not in text.lower()


def test_log_files_are_deleted_after_14_days(tmp_path):
    from mindflock_relay.logfiles import DailyFiles, prune

    clock = Clock(1_800_000_000.0)
    handler = DailyFiles(str(tmp_path), Limits().log_days, clock=clock)
    log = logging.getLogger("mindflock_relay.test_logfiles")
    log.addHandler(handler)
    log.propagate = False
    try:
        for _ in range(20):
            log.warning("event=send kind=k-review status=202 apple=200 ms=1")
            clock.advance(86400)
    finally:
        log.removeHandler(handler)
    files = sorted(p.name for p in tmp_path.iterdir())
    assert len(files) == 14, files
    clock.advance(14 * 86400)
    assert prune(str(tmp_path), 14, clock()) == 14  # a quiet relay deletes them too
    assert not list(tmp_path.iterdir())


def test_serve_logs_to_files_by_default():
    from mindflock_relay.config import from_env

    cfg = from_env({"MFR_FAKE_APPLE": "1", "MFR_DB": "/data/relay.db"})
    assert cfg.log_dir == "/data/logs"
    assert from_env({"MFR_FAKE_APPLE": "1", "MFR_LOG_DIR": "-"}).log_dir == "-"


@pytest.mark.parametrize("path", ["relay/WHAT-THE-RELAY-SEES.md", "docs/push-relay.md"])
def test_the_paragraph_is_copied_word_for_word(path):
    text = (ROOT / path).read_text()
    assert (
        disclosure.WHAT_THE_RELAY_SEES in text.splitlines()
    ), f"{path} must hold the paragraph on one line, verbatim"
    assert disclosure.TITLE in text
