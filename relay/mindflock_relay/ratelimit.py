"""Rate limits in memory: token buckets per registration and per source.

A source is the caller's network address cut to its network (IPv4 /32, IPv6
/48: a home or office is usually given a /48 or a /56, so one site cannot
dodge the limit by moving between its /64s). The address is not kept: the
table key is an HMAC of it under a key made fresh at every start, and an entry
idle for ``forget_after`` seconds is dropped by the next sweep, which runs at
least every ``Limits.sweep_every`` seconds (WHAT-THE-RELAY-SEES.md: "forgets it
about an hour after its last call, or about a day after a phone last registered
from it": the per-source bucket for new registrations keeps an entry until it is
full again, DECISIONS.md D13).

When a table is full the least recently used entry goes first. Losing a
partly spent bucket that way needs more than ``max_entries`` other sources
active since that bucket's last call (100 000 networks by default); the
global cap on new registrations still holds then (DECISIONS.md D13).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
from collections import OrderedDict
from typing import Callable, Optional, Tuple


def source_network(host: Optional[str]) -> str:
    """The address's network as text; unparsable hosts share one bucket."""
    if not host:
        return "unknown"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "unknown"
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is None:
        return str(ipaddress.IPv6Network((ip, 48), strict=False))
    if isinstance(ip, ipaddress.IPv6Address):
        ip = ip.ipv4_mapped
    return str(ip)


class Buckets:
    """One table of token buckets, keyed by bytes."""

    def __init__(
        self,
        burst: float,
        rate: float,
        clock: Callable[[], float],
        forget_after: float,
        max_entries: int,
    ) -> None:
        self.burst, self.rate, self.clock = burst, rate, clock
        self.forget_after, self.max_entries = forget_after, max_entries
        self._b: "OrderedDict[bytes, Tuple[float, float]]" = OrderedDict()

    def __len__(self) -> int:
        return len(self._b)

    def keys(self):
        return list(self._b)

    def sweep(self) -> None:
        now = self.clock()
        while self._b:
            key, (_, last) = next(iter(self._b.items()))
            if now - last < self.forget_after:
                break
            del self._b[key]

    def take(self, key: bytes, cost: float = 1.0) -> Optional[float]:
        """Spend ``cost``; None if allowed, else seconds until it would be."""
        self.sweep()
        now = self.clock()
        tokens, last = self._b.pop(key, (self.burst, now))
        tokens = min(self.burst, tokens + (now - last) * self.rate)
        wait = None
        if tokens >= cost:
            tokens -= cost
        else:
            wait = (cost - tokens) / self.rate if self.rate > 0 else self.forget_after
        self._b[key] = (tokens, now)  # most recent last, so sweep stops early
        while len(self._b) > self.max_entries:
            self._b.popitem(last=False)
        return wait


class SourceKeys:
    """Turns an address into a table key that cannot be read back."""

    def __init__(self) -> None:
        self._secret = os.urandom(32)  # new at every start, never written

    def __call__(self, host: Optional[str]) -> bytes:
        net = source_network(host).encode()
        return hmac.new(self._secret, net, hashlib.sha256).digest()
