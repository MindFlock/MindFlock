"""The relay's settings, read from the environment (OPERATIONS.md §4).

Every limit has a default here so a test or a self-hoster can see them in one
place. Secrets (the Apple key) are read from a file or variable at start and
kept only in memory; ``Config`` never prints them.
"""

from __future__ import annotations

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
        "clear",
    }
)
DEFAULT_BACKGROUND_KINDS = frozenset({"clear"})


@dataclass(frozen=True)
class Limits:
    #: Largest request body the relay reads, any route (bytes).
    max_body: int = 8192
    #: Retention: a registration nobody registered or sent to for this long.
    registration_ttl: int = 30 * 86400
    #: Retention: a Live Activity's push address after its last update.
    activity_ttl: int = 86400
    #: Live Activities one registration may hold at once.
    max_activities: int = 8
    #: Registrations the relay holds in all; past it, register answers 503.
    max_registrations: int = 500_000
    #: Sends (notify + Live Activity) per registration: burst, then per second.
    send_burst: float = 30
    send_rate: float = 0.5
    #: Any call, per source address (IPv4 /32, IPv6 /64).
    source_burst: float = 120
    source_rate: float = 2.0
    #: Register / unregister / activity-token calls, per source address.
    register_burst: float = 20
    register_rate: float = 1 / 60
    #: Rate-limit memory: entries idle this long are forgotten (seconds).
    forget_after: int = 3600
    #: Most rate-limit entries kept per table (oldest dropped first).
    max_buckets: int = 100_000
    #: Apple expiry: how long Apple keeps trying, per push type (seconds).
    alert_expiry: int = 86400
    background_expiry: int = 3600
    activity_expiry: int = 3600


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
    allow_development: bool = True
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


def _kinds(raw: Optional[str], default: FrozenSet[str]) -> FrozenSet[str]:
    if not raw:
        return default
    return frozenset(k.strip() for k in raw.split(",") if k.strip())


def from_env(env: Mapping[str, str] = os.environ) -> Config:
    key: Optional[bytes] = None
    if env.get("MFR_APNS_KEY_FILE"):
        with open(env["MFR_APNS_KEY_FILE"], "rb") as fh:
            key = fh.read()
    elif env.get("MFR_APNS_KEY"):
        key = env["MFR_APNS_KEY"].encode()
    cfg = Config(
        db_path=env.get("MFR_DB", "relay.db"),
        topic=env.get("MFR_APNS_TOPIC", ""),
        team_id=env.get("MFR_APNS_TEAM_ID", ""),
        key_id=env.get("MFR_APNS_KEY_ID", ""),
        apns_key_pem=key,
        fake_apple=env.get("MFR_FAKE_APPLE") == "1",
        allow_development=env.get("MFR_ALLOW_DEVELOPMENT", "1") == "1",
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
