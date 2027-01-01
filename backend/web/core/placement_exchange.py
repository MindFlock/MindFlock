"""Capability reports exchanged between your devices (docs/placement.md
"Exchange").

Pull, not push: every :data:`INTERVAL` s this server asks each CONNECTED
device (:func:`remote.connected_devices` — reachable, remote control on, a
credential for it) for ``GET /api/placement/capabilities`` over the same
authenticated link every other device call rides, and keeps the answer in
memory with how long it took (``rtt_ms``, the link speed placement weighs for
interactive work: the round trip less the time the other computer spent
building its answer, :func:`link_ms`). Nothing is stored on disk; nothing is pushed.

A device that stops answering keeps its last report, marked ``stale`` with
``offline_since``; after :data:`FORGET_AFTER` s it is dropped. A device whose
MindFlock predates the endpoint (404) is listed ``supported: false`` and is
never picked by Auto (it can still be picked by hand).

A peer's report is DATA from another machine: :func:`sanitize` keeps only the
known keys, bounded, typed — a peer cannot make this device run anything or
show anything but plain text.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from backend.web.core import placement_headroom as _headroom

INTERVAL = 30.0
TIMEOUT = 4.0
FORGET_AFTER = 30 * 60.0
#: A report older than this is "stale" even if the last fetch did not fail.
STALE_AFTER = 120.0
#: Fetches missed in a row before a device counts as gone while its last
#: report is still young. ONE slow answer (a busy computer) is not a device
#: that went away: counted so, every automatic start stayed here for a tick,
#: without a reason. The start itself still asks the device, so one that
#: really is gone is never relied on.
MISSES_GONE = 2
PATH = "/api/placement/capabilities"

#: device key → {"report", "fetched_at", "rtt_ms", "ok", "error",
#: "supported", "offline_since"}
_PEERS: Dict[str, Dict[str, Any]] = {}

#: (dev, path, timeout) → (status, body). Swapped for a fake peer in tests.
Fetcher = Callable[[dict, str, float], Awaitable[Tuple[int, Any]]]


async def _default_fetch(dev: dict, path: str, timeout: float) -> Tuple[int, Any]:
    from backend.web.core import remote as _remote

    return await _remote.get_json(dev, path, timeout)


FETCH: Dict[str, Fetcher] = {"fn": _default_fetch}


def linked() -> List[dict]:
    """The devices placement may use: reachable AND one of the person's own
    linked devices (:func:`remote.is_linked` — on the roster and saying so,
    or paired by a pasted token). A gate-off MindFlock that merely shares
    the tailnet is drivable but never a candidate, on any path."""
    try:
        from backend.web.core import remote as _remote

        return [d for d in _remote.connected_devices() if _remote.is_linked(d)]
    except Exception:  # noqa: BLE001
        return []


_connected = linked


def is_linked_key(key: str) -> bool:
    """Whether device ``key`` is one of the person's own linked devices
    right now (reachable or not)."""
    try:
        from backend.web.core import remote as _remote

        dev = _remote._DEVICES.get(key)
        return bool(dev) and bool(_remote.is_linked(dict(dev)))
    except Exception:  # noqa: BLE001
        return False


_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]+")


def _s(v: Any, n: int = 80) -> str:
    """A peer's string, safe to show and to put in a reason an agent reads:
    one line, no control characters (a newline could start a line that
    looks like an instruction), at most ``n`` long."""
    return _CONTROL.sub(" ", str(v if v is not None else "")).strip()[:n]


def _b(v: Any) -> Optional[bool]:
    return None if v is None else bool(v)


def _i(v: Any) -> Optional[int]:
    try:
        if v is None or isinstance(v, bool):
            return None
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _strs(v: Any, most: int = 50, n: int = 80) -> List[str]:
    return [
        _s(x, n)
        for x in (v if isinstance(v, list) else [])[:most]
        if isinstance(x, str) and x
    ]


def sanitize(raw: Any) -> Dict[str, Any]:
    """A peer's report → the known shape, every field bounded and typed."""
    r = raw if isinstance(raw, dict) else {}
    gpu = r.get("gpu") if isinstance(r.get("gpu"), dict) else {}
    power = r.get("power") if isinstance(r.get("power"), dict) else {}
    seat = r.get("seat") if isinstance(r.get("seat"), dict) else {}
    creds = r.get("creds") if isinstance(r.get("creds"), dict) else {}
    rules = r.get("rules") if isinstance(r.get("rules"), dict) else {}
    sess = r.get("sessions") if isinstance(r.get("sessions"), dict) else {}
    osd = r.get("os") if isinstance(r.get("os"), dict) else {}
    usage = r.get("usage") if isinstance(r.get("usage"), dict) else {}
    pools = r.get("pools") if isinstance(r.get("pools"), dict) else {}
    hints: Dict[str, Any] = {}
    raw_hints = rules.get("hints") if isinstance(rules.get("hints"), dict) else {}
    for k, h in list(raw_hints.items())[:200]:
        if not isinstance(h, dict):
            continue
        hints[_s(k, 200)] = {
            "gpu": bool(h.get("gpu")),
            "heavy": bool(h.get("heavy")),
            "creds": _strs(h.get("creds"), 10, 80),
            "pin": _s(h.get("pin"), 63),
            "prefer": _s(h.get("prefer"), 63),
        }
    by_repo = {}
    raw_by = sess.get("by_repo") if isinstance(sess.get("by_repo"), dict) else {}
    for k, n in list(raw_by.items())[:200]:
        v = _i(n)
        if v is not None:
            by_repo[_s(k, 200)] = v
    claude = usage.get("claude") if isinstance(usage.get("claude"), dict) else None
    return {
        "v": _i(r.get("v")) or 0,
        "device": _s(r.get("device"), 63),
        "host": _s(r.get("host"), 80),
        "label": _s(r.get("label"), 40),
        "tags": _strs(r.get("tags"), 20, 40),
        "os": {
            "system": _s(osd.get("system"), 16),
            "wsl": bool(osd.get("wsl")),
            "arch": _s(osd.get("arch"), 16),
        },
        "cpu": {
            "cores": _i(
                (r.get("cpu") or {}).get("cores")
                if isinstance(r.get("cpu"), dict)
                else None
            )
        },
        "ram_mb": _i(r.get("ram_mb")),
        "headroom": _headroom.normalize(r.get("headroom")),
        "gpu": {
            "present": bool(gpu.get("present")),
            "on": _b(gpu.get("on")),
            "kind": _s(gpu.get("kind"), 12),
            "devices": [
                {
                    "name": _s(d.get("name"), 80),
                    "vram_mb": _i(d.get("vram_mb")),
                    "used_mb": _i(d.get("used_mb")),
                    "util_pct": _i(d.get("util_pct")),
                }
                for d in (gpu.get("devices") or [])[:8]
                if isinstance(d, dict)
            ],
            "why": _s(gpu.get("why"), 120),
        },
        "power": {
            "battery": bool(power.get("battery")),
            "on_battery": _b(power.get("on_battery")),
            "percent": _i(power.get("percent")),
        },
        "seat": {"here": bool(seat.get("here")), "why": _s(seat.get("why"), 120)},
        "agents": [
            {
                "name": _s(a.get("name"), 32),
                "installed": bool(a.get("installed")),
                "signed_in": _b(a.get("signed_in")),
            }
            for a in (r.get("agents") or [])[:60]
            if isinstance(a, dict) and a.get("name")
        ],
        "accounts": [
            {
                "id": _s(a.get("id"), 64),
                "label": _s(a.get("label"), 64),
                "provider": _s(a.get("provider"), 32),
            }
            for a in (r.get("accounts") or [])[:30]
            if isinstance(a, dict)
        ],
        "usage": (
            {
                "claude": {
                    "percent_used": _i(claude.get("percent_used")),
                    "window": _s(claude.get("window"), 12),
                }
            }
            if claude
            else {}
        ),
        "pools": {
            _s(k, 32): {"room": _b(v.get("room")), "why": _s(v.get("why"), 160)}
            for k, v in list(pools.items())[:20]
            if isinstance(k, str) and k and isinstance(v, dict)
        },
        "repos": [
            {"key": _s(x.get("key"), 200), "name": _s(x.get("name"), 80)}
            for x in (r.get("repos") or [])[:200]
            if isinstance(x, dict)
            and x.get("key")
            and not str(x.get("key")).startswith("path:")
        ],
        "creds": {
            "aws_profiles": _strs(creds.get("aws_profiles"), 50, 64),
            "gh": bool(creds.get("gh")),
            "docker": bool(creds.get("docker")),
            "docker_running": bool(creds.get("docker_running")),
            "gcloud": _strs(creds.get("gcloud"), 20, 64),
            "azure": bool(creds.get("azure")),
            "kube": bool(creds.get("kube")),
        },
        "tools": _strs(r.get("tools"), 30, 20),
        "rules": {"stays": _strs(rules.get("stays"), 200, 200), "hints": hints},
        # What a start sent there may carry (core.placement_apply STARTS). An
        # older MindFlock sends none: it is skipped for a route or a ticket.
        "starts": _strs(r.get("starts"), 20, 20),
        "sessions": {"total": _i(sess.get("total")) or 0, "by_repo": by_repo},
        "auto": "off" if r.get("auto") == "off" else "on",
        "at": float(_i(r.get("at")) or 0),
    }


def link_ms(round_trip: int, body: Any) -> int:
    """The link's share of ``round_trip``: less the time the other computer
    says it spent building its answer (``built_ms``). Timed whole, a busy
    computer on the same network read as a slow link (its GPU probe alone
    took 290-420 ms under load): Auto then scored it "its link is slow". An
    older MindFlock sends no ``built_ms`` and keeps the whole round trip."""
    built = body.get("built_ms") if isinstance(body, dict) else None
    if isinstance(built, bool) or not isinstance(built, (int, float)) or built < 0:
        return round_trip
    return max(0, round_trip - int(built))


async def refresh_one(dev: dict) -> Dict[str, Any]:
    """Fetch one device's report now and file it; returns its entry."""
    key = str(dev.get("key") or "")
    now = time.time()
    entry = dict(_PEERS.get(key) or {})
    t0 = time.monotonic()
    try:
        status, body = await FETCH["fn"](dev, PATH, TIMEOUT)
    except Exception:  # noqa: BLE001 — the fake or the link failed
        status, body = 0, None
    rtt = link_ms(round((time.monotonic() - t0) * 1000), body)
    if status == 200 and isinstance(body, dict):
        rep = sanitize(body)
        rep["device"] = key  # the LINK names it, not the report
        entry.update(
            report=rep,
            fetched_at=now,
            rtt_ms=rtt,
            ok=True,
            misses=0,
            error="",
            supported=True,
            offline_since=0.0,
        )
    elif status == 404:
        entry.update(
            ok=False,
            supported=False,
            misses=0,
            error="runs an older MindFlock without capability reports",
            fetched_at=now,
        )
    else:
        entry.update(
            ok=False,
            misses=int(entry.get("misses") or 0) + 1,
            error="not answering" if status == 0 else "answered HTTP %d" % status,
            offline_since=entry.get("offline_since") or now,
        )
        entry.setdefault("supported", True)
    entry["host"] = str(dev.get("host") or key)
    _PEERS[key] = entry
    return entry


async def refresh_all() -> None:
    devs = _connected()
    keys = {str(d.get("key") or "") for d in devs}
    if devs:
        await asyncio.gather(*(refresh_one(d) for d in devs), return_exceptions=True)
    now = time.time()
    for key in list(_PEERS):
        e = _PEERS[key]
        if key not in keys:
            # Not connected any more: offline from now (once), forgotten later.
            if e.get("ok") or e.get("misses"):
                e.update(
                    ok=False,
                    misses=0,
                    error="not connected",
                    offline_since=e.get("offline_since") or now,
                )
            if now - float(e.get("offline_since") or now) > FORGET_AFTER:
                _PEERS.pop(key, None)


async def loop() -> None:
    """The exchange tick (a background task of routes.placement)."""
    while True:
        try:
            await refresh_all()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 — never dies
            pass
        await asyncio.sleep(INTERVAL)


def peers() -> Dict[str, Dict[str, Any]]:
    """Every known peer's entry (copies), with ``stale`` computed now."""
    now = time.time()
    out = {}
    for key, e in _PEERS.items():
        c = dict(e)
        # One missed fetch is "ok": False with misses 1; a device no longer
        # connected, or without the report, is ok False with no count.
        gone = not c.get("ok") and int(c.get("misses") or 0) not in range(
            1, MISSES_GONE
        )
        c["stale"] = gone or now - float(c.get("fetched_at") or 0) > STALE_AFTER
        out[key] = c
    return out


def _set_for_tests(key: str, entry: Dict[str, Any]) -> None:
    _PEERS[key] = dict(entry)


def _reset_for_tests() -> None:
    _PEERS.clear()
    FETCH["fn"] = _default_fetch
