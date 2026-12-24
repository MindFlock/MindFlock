"""Reference clients for the relay (CONTRACT.md §4, §5): the computer's and the phone's.

These are what the tests drive, and what T-153 (computer) and T-157/T-158
(phone) follow. They are transport-agnostic: give them ``post(url, headers,
body) -> (status, body)``; the computer's backend can wire aiohttp, the tests
wire the relay app in memory.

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
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple

from . import e2e

Post = Callable[[str, Dict[str, str], bytes], Awaitable[Tuple[int, bytes]]]

#: Lifetimes the computer puts inside each message (the phone enforces them).
NOTIFY_TTL = 86400
ACTIVITY_TTL = 8 * 3600


class Result(Enum):
    SENT = "sent"
    OFF = "off"  # the switch is off: nothing was sent
    NOT_REGISTERED = "not_registered"  # the phone has not registered (or was removed)
    GONE = "gone"  # Apple says the phone's address is dead; relay dropped it
    RATE_LIMITED = "rate_limited"
    FAILED = "failed"


_STATUS = {
    202: Result.SENT,
    200: Result.SENT,
    404: Result.NOT_REGISTERED,
    410: Result.GONE,
    429: Result.RATE_LIMITED,
}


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

    async def _call(self, path: str, body: Dict[str, Any]) -> Result:
        if not self.is_on():  # read now, every call; never cached
            return Result.OFF
        status, _ = await self.post(
            self.base_url.rstrip("/") + path,
            _headers(self.keys.sender_token),
            json.dumps(body, separators=(",", ":")).encode(),
        )
        return _STATUS.get(status, Result.FAILED)

    async def send_card(
        self,
        kind: str,
        card: Dict[str, Any],
        *,
        badge: Optional[int] = None,
        thread: Optional[str] = None,
        now: Optional[float] = None,
    ) -> Result:
        """One notification. Everything readable goes inside the sealed blob."""
        if not self.is_on():
            return Result.OFF
        body: Dict[str, Any] = {"kind": kind, "card": card}
        if badge is not None:
            body["badge"] = badge
        if thread is not None:
            body["thread"] = thread
        message = e2e.new_message(body, ttl=NOTIFY_TTL, now=now)
        blob = e2e.seal(self.keys, e2e.aad_notify(kind), message, e2e.NOTIFY_SIZES)
        return await self._call("/v1/send", {"kind": kind, "c": blob})

    async def send_clear(self, card_id: str, *, now: Optional[float] = None) -> Result:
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
    ) -> Result:
        """Start, update or end a Live Activity. ``activity_id``: 32 random hex.

        Every state is sealed with the activity id (in its AAD and inside), the
        event, and ``seq``: 0 at the start, one more for each later state, so
        the phone shows only the newest (e2e.ActivityView)."""
        if not self.is_on():
            return Result.OFF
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

    async def unregister(self) -> Result:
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
        status, _ = await self.post(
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
