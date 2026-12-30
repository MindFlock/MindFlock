"""The relay's settings, read from the environment (OPERATIONS.md §4).

Every limit has a default here so a test or a self-hoster can see them in one
place. Secrets (the Apple key) are read from a file or variable at start and
kept only in memory; ``Config`` never prints them.
"""

from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from typing import FrozenSet, Mapping, Optional

#: Card kinds from SPEC §6.1.2 (the `k-` ids), plus ``clear`` (a card was
#: answered elsewhere: a background push, no alert). A kind is the only thing
#: about a card the relay sees; it becomes the notification's category.
DEFAULT_KINDS = frozenset(
    {
        "k-permission",
        "k-question",
        "k-review",
        "k-paused",
        "k-stop",
        "k-failed",
        "k-plan",
        "k-ship",
        "k-followup",
        "k-account",
        "k-move",
        "k-finish",
        "clear",
    }
)
DEFAULT_BACKGROUND_KINDS = frozenset({"clear"})


@dataclass(frozen=True)
class Limits:
    #: Retention: a registration nobody registered or sent to for this long.
    registration_ttl: int = 30 * 86400
    #: Retention: a registration that has never carried a notification is
    #: deleted this long after its push address was registered (DECISIONS.md
    #: D13). A real phone's computer sends within a day, or the phone registers
    #: again at its next launch; junk rows that nobody sends to go in a day.
    unproven_ttl: int = 86400
    #: Retention: a Live Activity's push address after its last update.
    activity_ttl: int = 86400
    #: Live Activities one registration may hold at once.
    max_activities: int = 8
    #: Registrations the relay holds in all; past it, register answers 503.
    max_registrations: int = 500_000
    #: Registrations that may share one push address (one phone paired with
    #: this many computers). Bounds what one real phone can keep alive.
    max_per_device: int = 32
    #: Starts of an unproven registration's day, all callers together: a sender
    #: token the relay has not seen, or a proven registration moving to a new
    #: push address or environment. Burst, then per second. An unproven row's
    #: day never restarts, so rate x unproven_ttl + burst (87 400) is the most
    #: unproven rows the table can ever hold, under a fifth of the cap (D13).
    new_registration_burst: float = 1000
    new_registration_rate: float = 1.0
    #: The same starts per source (IPv4 /32, IPv6 /48), taken before the
    #: global bucket so a few sources cannot drain it: 10 at once, then 10 a
    #: day. Its entries are kept until the bucket is full again (a day), not
    #: an hour, or forgetting would hand back a burst every hour (D13).
    source_new_registration_burst: float = 10
    source_new_registration_rate: float = 10 / 86400
    #: Sends (notify + Live Activity) per registration: burst, then per second.
    send_burst: float = 30
    send_rate: float = 0.5
    #: Sends per push address, whichever registrations hold it (up to
    #: ``max_per_device``): burst, then per second (D34).
    address_send_burst: float = 60
    address_send_rate: float = 0.5
    #: When a push address's bucket is empty, each registration may still send
    #: to it on a small bucket of its own, so strangers' sends to the same
    #: address never shut out its real computer: burst, then per second (D34).
    address_reserve_burst: float = 10
    address_reserve_rate: float = 1 / 60
    #: Any call, per source address (IPv4 /32, IPv6 /48).
    source_burst: float = 120
    source_rate: float = 2.0
    #: Register and activity-token calls, per source address. Not unregister:
    #: a deletion must always get through (CONTRACT.md §4.2).
    register_burst: float = 20
    register_rate: float = 1 / 60
    #: Rate-limit memory: entries idle this long are forgotten (seconds).
    forget_after: int = 3600
    #: How often idle rate-limit entries are swept out (seconds), so an address
    #: is forgotten at most this long after ``forget_after``.
    sweep_every: int = 60
    #: Most rate-limit entries kept per table (least recently used dropped first).
    max_buckets: int = 100_000
    #: Seconds a caller has to send its whole request body (at most 4096
    #: bytes). The proxy in front buffers bodies (OPERATIONS.md §3), so a real
    #: one arrives at once; this bounds a caller that reaches the relay slowly.
    body_timeout: float = 2.0
    #: Requests handled at once; uvicorn answers 503 past it.
    max_concurrency: int = 256
    #: Requests one source (IPv4 /32, IPv6 /48) may have in progress at once;
    #: past it the relay answers 429 without reading the body (D32).
    source_in_flight: int = 8
    #: Apple expiry: how long Apple keeps trying, per push type (seconds).
    alert_expiry: int = 86400
    background_expiry: int = 3600
    activity_expiry: int = 3600
    #: Days of log files the relay keeps (``logfiles.py``).
    log_days: int = 14
    #: Rows the retention purge deletes per table in one short transaction;
    #: requests that need the database run between batches (D33).
    purge_batch: int = 500


@dataclass(frozen=True)
class Config:
    db_path: str = "relay.db"
    #: The app's bundle id (Apple's topic). Live Activities add a suffix.
    topic: str = ""
    team_id: str = ""
    key_id: str = ""
    apns_key_pem: Optional[bytes] = field(default=None, repr=False)
    #: Run with a fake Apple that sends nothing (local trials only).
    fake_apple: bool = False
    #: Accept development (Xcode) builds. Off by default: Apple's sandbox
    #: answers a production push address with BadDeviceToken (DECISIONS.md D17).
    allow_development: bool = False
    #: Where the Apple key came from: "file", "env" or "" (startup warning).
    key_source: str = ""
    #: Proxies whose X-Forwarded-For uvicorn believes (MFR_FORWARDED_ALLOW_IPS).
    forwarded_allow_ips: str = "127.0.0.1"
    #: Directory for the relay's daily log files; "-" logs to stderr instead
    #: (local trials only: nothing then deletes old lines). ``from_env`` always
    #: sets it (default: ``logs`` beside the database); "" means not set up.
    log_dir: str = ""
    kinds: FrozenSet[str] = DEFAULT_KINDS
    background_kinds: FrozenSet[str] = DEFAULT_BACKGROUND_KINDS
    #: ActivityKit's attributes type name in the app (T-158).
    activity_attributes_type: str = "SessionActivityAttributes"
    #: The fixed words Apple shows if the phone cannot open the note in time.
    #: They are the relay's own words, never the computer's.
    alert_title: str = "MindFlock"
    alert_body: str = "A session needs you"
    activity_alert_body: str = "A session you follow started"
    limits: Limits = Limits()

    def check(self) -> None:
        """Refuse to start half-configured (OPERATIONS.md §4)."""
        if not self.kinds or not self.background_kinds <= self.kinds:
            raise ValueError("MFR_KINDS must include every background kind")
        _check_forwarded(self.forwarded_allow_ips)
        if self.fake_apple:
            return
        missing = [
            name
            for name, value in (
                ("MFR_APNS_TOPIC", self.topic),
                ("MFR_APNS_TEAM_ID", self.team_id),
                ("MFR_APNS_KEY_ID", self.key_id),
                ("MFR_APNS_KEY_FILE or MFR_APNS_KEY", self.apns_key_pem),
            )
            if not value
        ]
        if missing:
            raise ValueError("missing settings: " + ", ".join(missing))


#: Ranges no caller on the internet can connect from (D26): trusting them is
#: not counted against the limit below.
_NOT_PUBLIC = tuple(
    ipaddress.ip_network(n)
    for n in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)
_V4_MAPPED = ipaddress.ip_network("::ffff:0:0/96")
#: IPv6 ranges whose addresses carry an IPv4 address inside them, so a small
#: prefix covers every IPv4 caller: NAT64 (well-known and local-use), 6to4 and
#: Teredo. No proxy connects from them; an entry that touches one is refused.
EMBEDS_IPV4 = tuple(
    ipaddress.ip_network(n)
    for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16", "2001::/32")
)
#: The most public addresses a trusted-proxy list may cover, per family: one
#: IPv4 /8 (16 777 216, 1/256 of IPv4) and one IPv6 /24 (2^104). A real proxy
#: is one machine or one provider's published ranges (IPv6: /29 to /32), far
#: under either.
MAX_TRUSTED_V4 = 2**24
MAX_TRUSTED_V6 = 2**104


def _public_size(nets) -> int:
    """How many addresses the merged ``nets`` cover outside ``_NOT_PUBLIC``."""
    merged = list(ipaddress.collapse_addresses(nets))
    total = sum(n.num_addresses for n in merged)
    for net in merged:
        for private in _NOT_PUBLIC:
            if private.version == net.version and net.overlaps(private):
                if private.subnet_of(net):
                    total -= private.num_addresses
                else:  # net lies inside the private range
                    total -= net.num_addresses
    return total


def _check_forwarded(value: str) -> None:
    """Refuse a setting that lets callers choose their own address (D26).

    uvicorn 0.58.0 (the version relay/uv.lock pins) believes X-Forwarded-For
    only from a peer in this list. It walks the header from the right and
    takes the first entry that is not itself trusted; with ``*``, or when
    every entry is trusted, it takes the leftmost, which a proxy that appends
    leaves under the caller's control (``_TrustedHosts`` in
    ``uvicorn/middleware/proxy_headers.py``). So a caller whose own address is
    inside a trusted range can put any address to its left and have it
    believed: a fresh fake address per request would dodge every per-source
    limit. Refused:

    * ``*`` anywhere, and an empty list;
    * an entry that is not an IP address or network: uvicorn would keep it as
      a literal that matches no address, silently trusting nothing;
    * an entry that touches a range embedding IPv4 (``EMBEDS_IPV4``);
    * a list whose entries together cover more than ``MAX_TRUSTED_V4`` public
      IPv4 addresses or ``MAX_TRUSTED_V6`` public IPv6 addresses (IPv4-mapped
      IPv6 counts as IPv4): ``0.0.0.0/1,128.0.0.0/1`` is every address.
    """
    bad = (
        "MFR_FORWARDED_ALLOW_IPS must name the proxy's own address or network: "
        "never '*', at most a /8 of public IPv4 and a /24 of public IPv6 in "
        "all, and no NAT64, 6to4 or Teredo range (OPERATIONS.md §3)"
    )
    entries = [e.strip() for e in value.split(",")]
    if not entries or any(e in ("", "*") for e in entries):
        raise ValueError(bad)
    v4, v6 = [], []
    for entry in entries:
        try:  # strict, as uvicorn parses it: host bits set is not a network
            net = ipaddress.ip_network(entry)
        except ValueError:
            raise ValueError(bad) from None
        if net.version == 6 and net.subnet_of(_V4_MAPPED):
            mapped = ipaddress.ip_address(int(net.network_address) & 0xFFFFFFFF)
            net = ipaddress.ip_network(f"{mapped}/{net.prefixlen - 96}")
        elif net.version == 6 and net.supernet_of(_V4_MAPPED):
            v4.append(ipaddress.ip_network("0.0.0.0/0"))
        if net.version == 6 and any(net.overlaps(e) for e in EMBEDS_IPV4):
            raise ValueError(bad)
        (v4 if net.version == 4 else v6).append(net)
    if _public_size(v4) > MAX_TRUSTED_V4 or _public_size(v6) > MAX_TRUSTED_V6:
        raise ValueError(bad)


def _kinds(raw: Optional[str], default: FrozenSet[str]) -> FrozenSet[str]:
    if not raw:
        return default
    return frozenset(k.strip() for k in raw.split(",") if k.strip())


def from_env(env: Mapping[str, str] = os.environ) -> Config:
    key: Optional[bytes] = None
    source = ""
    if env.get("MFR_APNS_KEY_FILE"):
        with open(env["MFR_APNS_KEY_FILE"], "rb") as fh:
            key = fh.read()
        source = "file"
    elif env.get("MFR_APNS_KEY"):
        key = env["MFR_APNS_KEY"].encode()
        source = "env"
    cfg = Config(
        db_path=env.get("MFR_DB", "relay.db"),
        topic=env.get("MFR_APNS_TOPIC", ""),
        team_id=env.get("MFR_APNS_TEAM_ID", ""),
        key_id=env.get("MFR_APNS_KEY_ID", ""),
        apns_key_pem=key,
        key_source=source,
        fake_apple=env.get("MFR_FAKE_APPLE") == "1",
        allow_development=env.get("MFR_ALLOW_DEVELOPMENT", "0") == "1",
        forwarded_allow_ips=env.get("MFR_FORWARDED_ALLOW_IPS", "127.0.0.1"),
        log_dir=env.get("MFR_LOG_DIR")
        or os.path.join(os.path.dirname(env.get("MFR_DB", "relay.db")), "logs"),
        kinds=_kinds(env.get("MFR_KINDS"), DEFAULT_KINDS),
        background_kinds=_kinds(
            env.get("MFR_BACKGROUND_KINDS"), DEFAULT_BACKGROUND_KINDS
        ),
        activity_attributes_type=env.get(
            "MFR_ACTIVITY_ATTRIBUTES_TYPE", "SessionActivityAttributes"
        ),
    )
    cfg.check()
    return cfg
