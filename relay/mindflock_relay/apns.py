"""Apple's push service behind one small interface (APPLE.md cites every detail).

``ApnsSender.send(ApnsPush) -> ApnsResult`` is all the relay needs. Two
implementations:

* ``HttpApns``: the real one. HTTP/2 to Apple with a token-based (ES256 JWT)
  connection. It takes an ``httpx.AsyncClient`` so tests hand it one with a
  mock transport and nothing leaves the machine; production builds it with
  ``http2=True`` (needs the ``h2`` package, in ``relay/pyproject.toml`` only).
* ``FakeApns``: records pushes in memory and answers what a test tells it to.

Neither logs a push address, a header or a payload.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Protocol

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

HOSTS = {
    "production": "https://api.push.apple.com",
    "development": "https://api.sandbox.push.apple.com",
}

#: Apple: refresh the provider token no more than once every 20 minutes and no
#: less than once every 60 minutes. We renew at 40.
TOKEN_RENEW_AFTER = 40 * 60
TOKEN_MIN_AGE = 20 * 60

#: After Apple answers 403 (the provider token or key is refused), send nothing
#: to that environment's host for this long: every push there would be refused
#: the same way, and the operator's alert is the one ``apple=403`` line
#: (OPERATIONS.md §6). One breaker per environment: a key that works in
#: production may be refused by the sandbox (APPLE.md, "Keys per environment"),
#: and a development push must not stop production (DECISIONS.md D29).
BREAKER_SECONDS = 60

#: Reasons that mean "this push address is dead": stop using it.
DEAD_REASONS = frozenset({"Unregistered", "ExpiredToken", "BadDeviceToken"})

#: Apple's own reason codes, kept in ``ApnsResult`` to decide what a failure
#: means. Anything else Apple writes is dropped. The sender never sees a
#: reason: it gets only the relay's fixed error codes (app.py).
KNOWN_REASONS = frozenset(
    {
        "BadCollapseId",
        "BadDeviceToken",
        "BadExpirationDate",
        "BadMessageId",
        "BadPriority",
        "BadTopic",
        "DeviceTokenNotForTopic",
        "DuplicateHeaders",
        "IdleTimeout",
        "InvalidPushType",
        "MissingDeviceToken",
        "MissingTopic",
        "PayloadEmpty",
        "TopicDisallowed",
        "BadCertificate",
        "BadCertificateEnvironment",
        "ExpiredProviderToken",
        "Forbidden",
        "InvalidProviderToken",
        "MissingProviderToken",
        "UnrelatedKeyIdInToken",
        "BadEnvironmentKeyIdInToken",
        "BadPath",
        "MethodNotAllowed",
        "ExpiredToken",
        "Unregistered",
        "PayloadTooLarge",
        "TooManyProviderTokenUpdates",
        "TooManyRequests",
        "InternalServerError",
        "ServiceUnavailable",
        "Shutdown",
    }
)


@dataclass(frozen=True)
class ApnsPush:
    env: str  # "production" | "development"
    token: str  # the push address, hex
    push_type: str  # "alert" | "background" | "liveactivity"
    topic: str
    priority: int  # 10 | 5
    expiration: int  # UNIX seconds
    payload: bytes = field(repr=False)


@dataclass(frozen=True)
class ApnsResult:
    status: int
    reason: Optional[str] = None
    #: For 410 only: when Apple found the address dead, milliseconds.
    timestamp_ms: Optional[int] = None

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def dead(self) -> bool:
        return self.status == 410 or (
            self.status == 400 and self.reason in DEAD_REASONS
        )


class ApnsSender(Protocol):
    async def send(self, push: ApnsPush) -> ApnsResult: ...

    async def aclose(self) -> None: ...


# --- provider token (JWT, ES256) ----------------------------------------------


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def load_signing_key(pem: bytes) -> ec.EllipticCurvePrivateKey:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise ValueError("the Apple key must be a P-256 (.p8) private key")
    return key


def provider_token(
    key: ec.EllipticCurvePrivateKey, key_id: str, team_id: str, now: int
) -> str:
    """Apple's provider token: header {alg ES256, kid}, claims {iss, iat}."""
    header = _b64url(json.dumps({"alg": "ES256", "kid": key_id}).encode())
    claims = _b64url(json.dumps({"iss": team_id, "iat": now}).encode())
    signing_input = f"{header}.{claims}".encode("ascii")
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")  # JOSE form, not DER
    return f"{header}.{claims}.{_b64url(signature)}"


class TokenCache:
    """The provider token, renewed by its age on ``monotonic`` (DECISIONS.md
    D50): a wall clock stepped back would keep a token past Apple's hour, and
    one stepped forward would renew it too often. Only the token's ``iat``,
    which Apple reads, is wall-clock time."""

    def __init__(
        self,
        key: ec.EllipticCurvePrivateKey,
        key_id: str,
        team_id: str,
        clock: Callable[[], float],
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._key, self._kid, self._team, self._clock = key, key_id, team_id, clock
        self._monotonic = monotonic
        self._token: Optional[str] = None
        self._issued = 0.0  # on ``monotonic``

    def get(self) -> str:
        age = self._monotonic() - self._issued
        if self._token is None or age >= TOKEN_RENEW_AFTER:
            self._token = provider_token(
                self._key, self._kid, self._team, int(self._clock())
            )
            self._issued = self._monotonic()
        return self._token

    def renew_if_allowed(self) -> bool:
        """After ExpiredProviderToken: renew, unless that would break the 20-minute rule."""
        if self._monotonic() - self._issued < TOKEN_MIN_AGE:
            return False
        self._token = None
        return True


# --- the real sender ----------------------------------------------------------


class HttpApns:
    def __init__(
        self,
        http,  # httpx.AsyncClient; production: httpx.AsyncClient(http2=True)
        key: ec.EllipticCurvePrivateKey,
        key_id: str,
        team_id: str,
        clock: Callable[[], float] = time.time,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        """``clock`` is the wall clock, for the token's ``iat`` only;
        ``monotonic`` runs the 403 breaker and the token's age (D50)."""
        self._http = http
        self._monotonic = monotonic
        self._tokens = TokenCache(key, key_id, team_id, clock, monotonic)
        #: Per environment: when its 403 breaker closes again (``monotonic``).
        self._held_until: Dict[str, float] = {}

    @classmethod
    def production(cls, pem: bytes, key_id: str, team_id: str) -> "HttpApns":
        import httpx  # the relay's own dependency set; see relay/pyproject.toml

        http = httpx.AsyncClient(http2=True, timeout=httpx.Timeout(10.0))
        return cls(http, load_signing_key(pem), key_id, team_id)

    async def _post(self, push: ApnsPush):
        headers = {
            "authorization": f"bearer {self._tokens.get()}",
            "apns-push-type": push.push_type,
            "apns-topic": push.topic,
            "apns-priority": str(push.priority),
            "apns-expiration": str(push.expiration),
            "content-type": "application/json",
        }
        url = f"{HOSTS[push.env]}/3/device/{push.token}"
        return await self._http.post(url, headers=headers, content=push.payload)

    async def send(self, push: ApnsPush) -> ApnsResult:
        if self._monotonic() < self._held_until.get(push.env, float("-inf")):
            return ApnsResult(status=0, reason="held")  # breaker open: not sent
        try:
            resp = await self._post(push)
            result = _parse(resp.status_code, resp.content)
            if (
                result.reason == "ExpiredProviderToken"
                and self._tokens.renew_if_allowed()
            ):
                resp = await self._post(push)
                result = _parse(resp.status_code, resp.content)
        except Exception as exc:  # network: the sender sees 502, Apple saw nothing
            return ApnsResult(status=0, reason=f"network:{type(exc).__name__}")
        if result.status == 403:
            self._held_until[push.env] = self._monotonic() + BREAKER_SECONDS
        return result

    async def aclose(self) -> None:
        await self._http.aclose()


def _parse(status: int, body: bytes) -> ApnsResult:
    if status == 200:
        return ApnsResult(200)
    reason, ts = None, None
    try:
        data = json.loads(body or b"{}")
        if isinstance(data, dict):
            if data.get("reason") in KNOWN_REASONS:
                reason = data["reason"]
            if isinstance(data.get("timestamp"), int):
                ts = data["timestamp"]
    except (ValueError, UnicodeDecodeError):
        pass
    return ApnsResult(status, reason, ts)


# --- the fake -----------------------------------------------------------------


@dataclass
class FakeApns:
    """Records every push; answers from ``answers`` (by ``(env, token)``, then
    by token) or 200."""

    sent: List[ApnsPush] = field(default_factory=list)
    answers: Dict[object, ApnsResult] = field(default_factory=dict)
    delay: float = 0.0

    async def send(self, push: ApnsPush) -> ApnsResult:
        if self.delay:
            await asyncio.sleep(self.delay)
        self.sent.append(push)
        answer = self.answers.get((push.env, push.token))
        return answer or self.answers.get(push.token, ApnsResult(200))

    async def aclose(self) -> None:
        return None
