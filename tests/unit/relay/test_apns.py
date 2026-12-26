"""The real Apple client over an httpx mock transport: exact request, no network.

Apple's rules these tests pin are cited in relay/APPLE.md.
"""

from __future__ import annotations

import base64
import json

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from mindflock_relay.apns import (
    TOKEN_MIN_AGE,
    TOKEN_RENEW_AFTER,
    ApnsPush,
    HttpApns,
    load_signing_key,
)

from .conftest import DEVICE, Clock


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def throwaway_key():
    """A P-256 key made for this test run only, never written anywhere."""
    return ec.generate_private_key(ec.SECP256R1())


def verify_jwt(token: str, public_key) -> tuple:
    header_b64, claims_b64, sig_b64 = token.split(".")
    sig = _b64d(sig_b64)
    assert len(sig) == 64  # JOSE r||s, not DER
    der = encode_dss_signature(
        int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
    )
    public_key.verify(
        der, f"{header_b64}.{claims_b64}".encode(), ec.ECDSA(hashes.SHA256())
    )
    return json.loads(_b64d(header_b64)), json.loads(_b64d(claims_b64))


class Apple:
    """Stands in for Apple's server: records requests, answers from a script."""

    def __init__(self, answers=None):
        self.requests = []
        self.answers = list(answers or [])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.answers:
            status, body = self.answers.pop(0)
            return httpx.Response(status, json=body)
        return httpx.Response(200)


def make(answers=None, clock=None):
    """One fake clock drives the wall clock and the monotonic clock here."""
    key = throwaway_key()
    apple = Apple(answers)
    http = httpx.AsyncClient(transport=httpx.MockTransport(apple))
    clock = clock or Clock()
    client = HttpApns(
        http, key, "KEYID12345", "TEAMID1234", clock=clock, monotonic=clock
    )
    return client, apple, key


def push(env="production", push_type="alert", topic="ai.mindflock.test", priority=10):
    return ApnsPush(
        env, DEVICE, push_type, topic, priority, 1_800_086_400, b'{"aps":{}}'
    )


async def test_request_matches_apples_documented_form():
    client, apple, key = make()
    result = await client.send(push())
    assert result.ok
    [req] = apple.requests
    assert req.method == "POST"
    assert str(req.url) == f"https://api.push.apple.com/3/device/{DEVICE}"
    assert req.headers["apns-push-type"] == "alert"
    assert req.headers["apns-topic"] == "ai.mindflock.test"
    assert req.headers["apns-priority"] == "10"
    assert req.headers["apns-expiration"] == "1800086400"
    assert "apns-collapse-id" not in req.headers  # would link pushes together
    assert req.content == b'{"aps":{}}'
    scheme, _, token = req.headers["authorization"].partition(" ")
    assert scheme == "bearer"
    header, claims = verify_jwt(token, key.public_key())
    assert header == {"alg": "ES256", "kid": "KEYID12345"}
    assert claims == {"iss": "TEAMID1234", "iat": 1_800_000_000}


async def test_development_goes_to_the_sandbox_host():
    client, apple, _ = make()
    await client.send(push(env="development"))
    assert apple.requests[0].url.host == "api.sandbox.push.apple.com"


async def test_live_activity_headers():
    client, apple, _ = make()
    await client.send(
        push(
            push_type="liveactivity",
            topic="ai.mindflock.test.push-type.liveactivity",
            priority=5,
        )
    )
    req = apple.requests[0]
    assert req.headers["apns-push-type"] == "liveactivity"
    assert req.headers["apns-topic"].endswith(".push-type.liveactivity")
    assert req.headers["apns-priority"] == "5"


async def test_provider_token_is_reused_then_renewed_at_40_minutes():
    clock = Clock()
    client, apple, _ = make(clock=clock)
    await client.send(push())
    clock.advance(TOKEN_RENEW_AFTER - 1)
    await client.send(push())
    clock.advance(1)
    await client.send(push())
    tokens = [r.headers["authorization"] for r in apple.requests]
    assert tokens[0] == tokens[1] != tokens[2]
    assert 20 * 60 <= TOKEN_RENEW_AFTER < 60 * 60


async def test_expired_provider_token_retries_once_only_when_allowed():
    clock = Clock()
    client, apple, _ = make(
        answers=[(403, {"reason": "ExpiredProviderToken"})], clock=clock
    )
    # Younger than 20 minutes: renewing would break Apple's rule, so no retry.
    result = await client.send(push())
    assert result.status == 403 and len(apple.requests) == 1
    clock.advance(TOKEN_MIN_AGE)
    apple.answers = [(403, {"reason": "ExpiredProviderToken"})]
    result = await client.send(push())
    assert result.ok and len(apple.requests) == 3
    assert (
        apple.requests[1].headers["authorization"]
        != apple.requests[2].headers["authorization"]
    )


async def test_dead_token_answer_is_parsed_with_its_timestamp():
    client, _, _ = make(
        answers=[(410, {"reason": "Unregistered", "timestamp": 1_799_999_000_000})]
    )
    result = await client.send(push())
    assert (
        result.dead
        and result.reason == "Unregistered"
        and result.timestamp_ms == 1_799_999_000_000
    )


async def test_unknown_reason_text_is_not_passed_on():
    client, _, _ = make(answers=[(400, {"reason": "something a person wrote"})])
    result = await client.send(push())
    assert result.status == 400 and result.reason is None


async def test_network_failure_is_a_result_not_an_exception():
    def boom(request):
        raise httpx.ConnectError("no route", request=request)

    http = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    client = HttpApns(http, throwaway_key(), "KEYID12345", "TEAMID1234", clock=Clock())
    result = await client.send(push())
    assert result.status == 0 and result.reason == "network:ConnectError"


def test_signing_key_must_be_p256():
    other = ec.generate_private_key(ec.SECP384R1())
    pem = other.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    with pytest.raises(ValueError, match="P-256"):
        load_signing_key(pem)
    good = throwaway_key().private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    assert load_signing_key(good).curve.name == "secp256r1"
