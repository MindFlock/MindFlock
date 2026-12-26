"""Shared pieces of the push sender's tests (not a test module itself).

A scripted transport, a pairing with keys in the scratch push store, and a
switch the tests set. Nothing here touches the network.
"""

from __future__ import annotations

import os
import threading
from typing import Dict, List, Optional, Tuple

from backend.web.core import push_e2e as pe
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps

RELAY = "https://relay.test"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t
        self._lock = threading.Lock()

    def __call__(self) -> float:
        with self._lock:
            return self.t

    def advance(self, seconds: float) -> None:
        with self._lock:
            self.t += seconds


class Switch:
    """``(setting on, address)`` for a Sender, set by the test."""

    def __init__(self, on: bool = True, address: str = RELAY) -> None:
        self.on, self.address = on, address

    def __call__(self) -> Tuple[bool, str]:
        return self.on, self.address


class Script:
    """A transport that answers from a script: each item is a status, a
    ``(status, body)``, a ``(status, body, headers)``, or an exception to
    raise. 202 when the script is empty. Keeps every request. ``path``: the
    script answers only calls to that path (the rest get 202), so a proving
    clear sent in the background never takes another call's answer."""

    def __init__(self, answers=None, path: str = "") -> None:
        self.answers: List = list(answers or [])
        self.path = path
        self.requests: List[Tuple[str, Dict[str, str], bytes]] = []
        self.lock = threading.Lock()

    def __call__(self, url, headers, body):
        with self.lock:
            self.requests.append((url, dict(headers), body))
            mine = not self.path or url.endswith(self.path)
            item = self.answers.pop(0) if self.answers and mine else 202
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, int):
            return item, {}, b'{"ok":true}' if item < 400 else b"{}"
        status, body = item[0], item[1]
        headers = item[2] if len(item) > 2 else {}
        return status, headers, body

    @property
    def paths(self) -> List[str]:
        return [u.split("relay.test", 1)[-1] for u, _, _ in self.requests]


def keys() -> pe.PushKeys:
    return pe.PushKeys(aead_key=os.urandom(32), sender_token=os.urandom(32).hex())


def pair(pid: str = "p1", now: Optional[float] = None):
    """A pairing with push keys in the scratch store: ``(record, keys)``."""
    k = keys()
    rec, _ = pp.add(
        pid, phone_uid=os.urandom(16), private=pe.new_private(), keys=k, now=now
    )
    return rec, k


class Anyone:
    """Every phone id counts as paired: these tests pair by :func:`pair`,
    which writes only the key store."""

    def __contains__(self, _pid) -> bool:
        return True


def anyone() -> Anyone:
    return Anyone()


def sender(post, clock=None, switch=None, **kw) -> ps.Sender:
    kw.setdefault("paired", anyone)
    return ps.Sender(post, clock=clock or Clock(), switch=switch or Switch(), **kw)


def opened(k: pe.PushKeys, body: bytes) -> dict:
    """The message inside a /v1/send body, opened as the phone would."""
    import json

    data = json.loads(body)
    return pe.open_sealed(k, pe.aad_notify(data["kind"]), data["c"])
