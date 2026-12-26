"""Fixtures for the push relay's tests (relay/ is its own small project).

The relay package lives in ``relay/mindflock_relay``; it is not part of the
``mindflock`` wheel, so these tests put ``relay/`` on the import path. Nothing
here touches the network: Apple is ``FakeApns`` (or ``HttpApns`` over an httpx
mock transport), and the relay app is called in memory.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx
import pytest

RELAY_DIR = Path(__file__).resolve().parents[3] / "relay"
if str(RELAY_DIR) not in sys.path:
    sys.path.insert(0, str(RELAY_DIR))

from cryptography.hazmat.primitives.asymmetric.x25519 import (
    X25519PrivateKey,
)  # noqa: E402

from mindflock_relay import e2e  # noqa: E402
from mindflock_relay.apns import FakeApns  # noqa: E402
from mindflock_relay.app import create_app  # noqa: E402
from mindflock_relay.client import ComputerClient, PhoneClient  # noqa: E402
from mindflock_relay.config import Config  # noqa: E402
from mindflock_relay.store import Store  # noqa: E402

TOPIC = "ai.mindflock.test"
BASE = "https://relay.test"
COMPUTER_IP = "203.0.113.7"
#: Apple push addresses are hex; these are made up for tests.
DEVICE = "a1" * 32
DEVICE_2 = "b2" * 32
START = "c3" * 32
ACTIVITY_TOKEN = "d4" * 32


@pytest.fixture(autouse=True)
def _umask_put_back():
    """The relay's command makes its own process private (umask 077); in the
    test process that must not reach the tests after it."""
    before = os.umask(0o022)
    os.umask(before)
    yield
    os.umask(before)


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class Recorder:
    """A ``post`` for the reference clients that calls the app in memory and
    keeps every request it sent (url, headers, body) for the capture tests."""

    def __init__(self, app, host: str = COMPUTER_IP) -> None:
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=(host, 50000))
        )
        self.requests: list = []

    async def __call__(self, url, headers, body):
        self.requests.append((url, dict(headers), body))
        resp = await self.http.post(url, headers=headers, content=body)
        return resp.status_code, resp.headers, resp.content


def pair():
    """Both ends of one pairing: (computer keys, phone keys)."""
    c, p = X25519PrivateKey.generate(), X25519PrivateKey.generate()
    c_pub, p_pub = e2e.public_bytes(c), e2e.public_bytes(p)
    secret = e2e.new_push_secret()  # the QR's, made for this run
    ck = e2e.derive(
        c, p_pub, computer_public=c_pub, phone_public=p_pub, push_secret=secret
    )
    pk = e2e.derive(
        p, c_pub, computer_public=c_pub, phone_public=p_pub, push_secret=secret
    )
    return ck, pk


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def apple():
    return FakeApns()


@pytest.fixture
def cfg():
    return Config(db_path=":memory:", topic=TOPIC, fake_apple=True)


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s


@pytest.fixture
def app(cfg, apple, store, clock):
    # One fake clock drives both the wall clock and the rate limits' clock.
    return create_app(
        cfg, apple, store=store, clock=clock, monotonic=clock, maintain_every=None
    )


@pytest.fixture
def relay(app):
    return app.state.relay


@pytest.fixture
def http(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(COMPUTER_IP, 50000)),
        base_url=BASE,
    )


@pytest.fixture
def keys():
    return pair()


@pytest.fixture
def recorder(app):
    return Recorder(app)


@pytest.fixture
def phone(keys, recorder):
    return PhoneClient(BASE, keys[1], recorder)


@pytest.fixture
def switch():
    return {"on": True}


@pytest.fixture
def computer(keys, recorder, switch):
    return ComputerClient(BASE, keys[0], recorder, lambda: switch["on"])


def auth(token: str) -> dict:
    return {"authorization": f"Bearer {token}"}
