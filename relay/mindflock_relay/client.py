"""Reference clients for the relay (CONTRACT.md §4, §5): the computer's and the phone's.

These are what the tests drive, and what T-153 (computer) and T-157/T-158
(phone) follow. They are transport-agnostic: give them ``post(url, headers,
body) -> (status, response headers, body)``; the computer's backend can wire
aiohttp, the tests wire the relay app in memory.

The computer's calls return an ``Answer``: one ``Result`` per action CONTRACT.md
§4 asks of the caller, the relay's error code, and ``Retry-After`` when the
relay sent one.

The off switch (CONTRACT.md §6) is ``is_on``: a callable read at the moment of
each call, before anything touches the network. When it says off,
``ComputerClient`` returns ``Result.OFF`` and makes no request at all, not even
an unregister, and keeps nothing to send later.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Dict, Mapping, Optional, Tuple

from . import e2e

Post = Callable[
    [str, Dict[str, str], bytes], Awaitable[Tuple[int, Mapping[str, str], bytes]]
]

#: Lifetimes the computer puts inside each message (the phone enforces them).
NOTIFY_TTL = 86400
ACTIVITY_TTL = 8 * 3600


class Result(Enum):
    """What the computer does next (CONTRACT.md §4, the answer table)."""

    SENT = "sent"
    OFF = "off"  # the switch is off: nothing was sent
    #: 404 not_registered: show "Your phone is not set up for notifications".
    NOT_REGISTERED = "not_registered"
    #: 404 no_activity: stop updating this Live Activity; the phone is fine.
    NO_ACTIVITY = "no_activity"
    #: 409 no_start_address / too_many_activities: do not start one by push.
    NO_LIVE_ACTIVITY = "no_live_activity"
    #: 410 gone: stop sending to this phone until it registers again.
    GONE = "gone"
    #: 429: drop this push; send nothing to this pairing before ``retry_after``.
    RATE_LIMITED = "rate_limited"
    #: 408: the body was too slow; drop this call.
    TIMEOUT = "timeout"
    #: 503: the relay is at its limit of requests at once; drop this push.
    BUSY = "busy"
    #: 400, 401, 413: a mistake in the caller's code; never retry it.
    INVALID = "invalid"
    #: 502 apple, or any other answer: drop this push.
    FAILED = "failed"


@dataclass(frozen=True)
class Answer:
    """One call's outcome. Compares equal to its ``Result``."""

    result: Result
    status: int = 0
    #: The relay's error code ("" for none): always from its fixed list.
    code: str = ""
    #: Seconds from ``Retry-After``, if the relay sent it (429).
    retry_after: Optional[int] = None

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Result):
            return self.result is other
        if isinstance(other, Answer):
            return (self.result, self.status, self.code, self.retry_after) == (
                other.result,
                other.status,
                other.code,
                other.retry_after,
            )
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.result)


OFF = Answer(Result.OFF)


def _error_code(body: bytes) -> str:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ""  # uvicorn's own 503 is plain text
    code = data.get("error") if isinstance(data, dict) else None
    return code if isinstance(code, str) else ""


def _retry_after(headers: Mapping[str, str]) -> Optional[int]:
    value = next((v for k, v in headers.items() if k.lower() == "retry-after"), "")
    return int(value) if value.isdigit() else None


def answer(status: int, headers: Mapping[str, str], body: bytes) -> Answer:
    """Read one relay answer the way CONTRACT.md §4 says to act on it."""
    code = _error_code(body) if status >= 400 else ""
    if status in (200, 202):
        result = Result.SENT
    elif status == 404:
        result = Result.NO_ACTIVITY if code == "no_activity" else Result.NOT_REGISTERED
    elif status == 409:
        result = Result.NO_LIVE_ACTIVITY
    elif status == 410:
        result = Result.GONE
    elif status == 429:
        result = Result.RATE_LIMITED
    elif status == 408:
        result = Result.TIMEOUT
    elif status == 503:
        result = Result.BUSY
    elif status in (400, 401, 413):
        result = Result.INVALID
    else:
        result = Result.FAILED
    retry = _retry_after(headers) if status == 429 else None
    return Answer(result, status, code, retry)


def _headers(token: str) -> Dict[str, str]:
    return {"authorization": f"Bearer {token}", "content-type": "application/json"}


@dataclass
class ComputerClient:
    """The computer's side: send notifications and Live Activity changes."""

    base_url: str
    keys: e2e.PushKeys
    post: Post
    is_on: Callable[[], bool]
    #: Per activity id, the last ``seq`` sent. T-153 keeps this with the
    #: activity id on disk, so it survives a restart (CONTRACT.md §3.3).
    seqs: Dict[str, int] = field(default_factory=dict)

    async def _call(self, path: str, body: Dict[str, Any]) -> Answer:
        if not self.is_on():  # read now, every call; never cached
            return OFF
        status, headers, raw = await self.post(
            self.base_url.rstrip("/") + path,
            _headers(self.keys.sender_token),
            json.dumps(body, separators=(",", ":")).encode(),
        )
        return answer(status, headers, raw)

    async def send_card(
        self,
        kind: str,
        card: Dict[str, Any],
        *,
        badge: Optional[int] = None,
        thread: Optional[str] = None,
        now: Optional[float] = None,
    ) -> Answer:
        """One notification. Everything readable goes inside the sealed blob."""
        if not self.is_on():
            return OFF
        body: Dict[str, Any] = {"kind": kind, "card": card}
        if badge is not None:
            body["badge"] = badge
        if thread is not None:
            body["thread"] = thread
        message = e2e.new_message(body, ttl=NOTIFY_TTL, now=now)
        blob = e2e.seal(self.keys, e2e.aad_notify(kind), message, e2e.NOTIFY_SIZES)
        return await self._call("/v1/send", {"kind": kind, "c": blob})

    async def send_clear(self, card_id: str, *, now: Optional[float] = None) -> Answer:
        """A card was answered elsewhere: a background push whose sealed card
        holds only its id (CONTRACT.md §3.3)."""
        return await self.send_card("clear", {"id": card_id}, now=now)

    async def activity(
        self,
        event: str,
        activity_id: str,
        state: Dict[str, Any],
        attributes: Optional[Dict[str, Any]] = None,
        now: Optional[float] = None,
    ) -> Answer:
        """Start, update or end a Live Activity. ``activity_id``: 32 random hex.

        Every state is sealed with the activity id (in its AAD and inside), the
        event, and ``seq``: 0 at the start, one more for each later state, so
        the phone shows only the newest (e2e.ActivityView)."""
        if not self.is_on():
            return OFF
        seq = 0 if event == "start" else self.seqs.get(activity_id, -1) + 1
        self.seqs[activity_id] = seq
        if event == "end":
            del self.seqs[activity_id]
        msg = e2e.new_message(
            {"aid": activity_id, "event": event, "seq": seq, "state": state},
            ttl=ACTIVITY_TTL,
            now=now,
        )
        body: Dict[str, Any] = {
            "event": event,
            "c": e2e.seal(
                self.keys,
                e2e.aad_activity_state(activity_id),
                msg,
                e2e.ACTIVITY_SIZES,
            ),
        }
        if event == "start":
            attrs = e2e.new_message(
                {"aid": activity_id, **(attributes or {})}, ttl=ACTIVITY_TTL, now=now
            )
            body["a"] = e2e.seal(
                self.keys, e2e.AAD_ACTIVITY_ATTRIBUTES, attrs, e2e.ACTIVITY_SIZES
            )
        else:
            body["activity_id"] = activity_id
        return await self._call("/v1/activity/send", body)

    async def unregister(self) -> Answer:
        """When the person signs this phone out on the computer (switch on only)."""
        return await self._call("/v1/unregister", {})


def new_activity_id() -> str:
    return os.urandom(16).hex()


@dataclass
class PhoneClient:
    """The phone's side, for tests and as the reference for the Swift app."""

    base_url: str
    keys: e2e.PushKeys
    post: Post

    async def _call(self, path: str, body: Dict[str, Any]) -> int:
        status, _, _ = await self.post(
            self.base_url.rstrip("/") + path,
            _headers(self.keys.sender_token),
            json.dumps(body, separators=(",", ":")).encode(),
        )
        return status

    async def register(
        self,
        device_token: str,
        env: str = "production",
        la_start_token: Optional[str] = None,
    ) -> int:
        body: Dict[str, Any] = {"env": env, "device_token": device_token}
        if la_start_token:
            body["la_start_token"] = la_start_token
        return await self._call("/v1/register", body)

    async def activity_token(self, activity_id: str, token: str) -> int:
        return await self._call(
            "/v1/activity/token", {"activity_id": activity_id, "token": token}
        )

    async def unregister(self) -> int:
        return await self._call("/v1/unregister", {})
