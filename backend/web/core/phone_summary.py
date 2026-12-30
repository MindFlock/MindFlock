"""``GET /api/mobile/summary``: one small JSON for the iPhone app's widgets and Siri (T-153).

::

    {"v": 1, "at": <unix seconds>, "computer": {"name"}, "count", "counts",
     "top": {"id", "kind", "headline"} | null, "usage": "<one line>" | "",
     "computers": [{"name", "state"}]}

* ``count`` / ``counts``: THE count every badge reads and its four groups
  (core.decisions ``summary``, i.e. core.needs_you ``overview``: ``blocked``,
  ``trouble``, ``to_check``, ``yours``), and beside them, for one version,
  the keys the iPhone widgets read: ``needs`` (the count again), ``routes``
  (sessions on a route now: Routes › Running by itself's route rows still
  going) and ``incoming`` (Incoming › Arrived: tickets not in a done column,
  pull requests and issues, each with no session yet, the phone page's
  rule) — left out while none of those three lists was ever read here,
  since it is counted from what this computer already holds, never fetched.
* ``top``: the first card of the list (its order: group, then oldest):
  ``id`` the id the phone answers it by (core.card_answer ``answer_id``),
  ``kind`` its relay kind (null: a card that is never pushed), ``headline``
  its own words cut to :data:`HEADLINE_MAX` characters.
* ``usage``: the phone page's usage words ("Claude 42%": the most used plan
  among the agents the usage panel shows, its 5-hour meter, else its week's;
  ``usageTop`` in static/mobile-flock.js), from readings already cached on
  this computer. It never asks a provider: no reading cached, no line.
* ``computers``: this computer (``on``), then each of the person's other
  computers this one knows (one of "Your devices", or one it holds a token
  for) as ``on`` (answering, and this computer can drive it), ``off`` (not
  answering) or ``no_access`` (answering, but this computer may not drive
  it: remote control off there, or no token).

Under :data:`MAX_BYTES` always. No network: everything is read from this
process's own state and files. A part that fails is empty (0, null, "",
[]); :func:`summary` never raises.
"""

from __future__ import annotations

import json
import math
import time
from typing import Callable, List, Optional

__all__ = ["HEADLINE_MAX", "MAX_BYTES", "summary", "usage_line", "usage_top"]

#: The longest headline ``top`` carries, in characters.
HEADLINE_MAX = 120
#: The whole answer stays under this many bytes (UTF-8).
MAX_BYTES = 4096
#: The most computers listed, and the longest name kept.
MAX_COMPUTERS = 16
NAME_MAX = 40
#: The computers' states.
STATES = ("on", "off", "no_access")


def _cut(text, limit: int) -> str:
    """``text`` on one line, at most ``limit`` characters: cut at a word,
    with "…", when it is longer."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:·—-")
    return (cut or text[: limit - 1]) + "…"


def _safe(fn: Callable, empty):
    try:
        out = fn()
    except Exception:  # noqa: BLE001 — a failing part is empty, never a 500
        return empty
    return empty if out is None else out


# --------------------------------------------------------------------------- #
# The count and the top card
# --------------------------------------------------------------------------- #
def _cards() -> List[dict]:
    from backend.web.core import decisions as _decisions

    return [c for c in _decisions.decisions() if isinstance(c, dict)]


def _count(cards: List[dict]) -> dict:
    from backend.web.core import decisions as _decisions

    s = _decisions.summary(cards)
    counts = {str(k): int(v) for k, v in (s.get("counts") or {}).items()}
    return {"count": int(s.get("count") or 0), "counts": counts}


def _routes() -> int:
    """Sessions on a route now: Routes › Running by itself's ``route`` rows
    still going (core.unattended), the number the phone's pill and the
    desktop's say. Local stores only."""
    from backend.web.core import unattended as _unattended

    return sum(
        1
        for r in _unattended.running_rows()
        if r.get("group") == "route" and _unattended.going(r)
    )


def _incoming() -> Optional[int]:
    """Incoming › Arrived's count by the phone page's rule (tickets not in a
    done column, pull requests and issues, each with no session yet), from
    the lists this computer last read (the panels' caches): None when it
    never read one, so the widget shows no number rather than a false 0.
    Never fetches."""
    from backend.web import server as srv

    lists = (
        (srv._ASSIGNED_TICKETS_CACHE, "tickets"),
        (srv._OPEN_PRS_CACHE, "prs"),
        (srv._OPEN_ISSUES_CACHE, "issues"),
    )
    seen = False
    total = 0
    for cache, key in lists:
        held = cache.get("v")
        if not held or not isinstance(held[1], dict):
            continue
        seen = True
        data = held[1]
        done = set(data.get("done_buckets") or [])
        for r in data.get(key) or []:
            if not isinstance(r, dict):
                continue
            sess = r.get("session")
            if sess and (sess in srv.ENGINE.instances or srv._pending_has(sess)):
                continue
            if r.get("bucket") and r["bucket"] in done:
                continue
            total += 1
    return total if seen else None


def _widget_counts(counted: dict) -> dict:
    """``counts`` with the iPhone widgets' keys beside the four groups."""
    counts = dict(counted.get("counts") or {})
    counts["needs"] = int(counted.get("count") or 0)
    counts["routes"] = _safe(_routes, 0)
    incoming = _safe(_incoming, None)
    if incoming is not None:
        counts["incoming"] = incoming
    return counts


def _top(cards: List[dict]) -> Optional[dict]:
    from backend.web.core import card_answer as _card_answer

    if not cards:
        return None
    card = cards[0]
    return {
        "id": _card_answer.answer_id(card),
        "kind": _card_answer.relay_kind(card),
        "headline": _cut(card.get("headline"), HEADLINE_MAX),
    }


# --------------------------------------------------------------------------- #
# The usage line
# --------------------------------------------------------------------------- #
def _pct(m) -> Optional[int]:
    """``pctOf``: a meter's ``percent_used``, rounded, at least 0."""
    v = m.get("percent_used") if isinstance(m, dict) else None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return max(0, int(math.floor(x + 0.5)))


def _head(w) -> Optional[int]:
    """``headOf``: its 5-hour meter, else its own, else its week's."""
    if not isinstance(w, dict):
        return None
    if _pct(w.get("session")) is not None:
        return _pct(w.get("session"))
    if _pct(w) is not None:
        return _pct(w)
    return _pct(w.get("weekly"))


def usage_top(providers: List[dict]) -> Optional[dict]:
    """The phone page's ``usageTop`` over ``[{name, label, mode, window}]``
    (``window`` a cached reading): the windowed agent with the most used
    meter, ``{name, pct}``, or None. An agent with no reading is left out
    (the page would say 0%: a cached-only read cannot tell 0 from unknown)."""
    best = None
    for p in providers or ():
        if not isinstance(p, dict) or p.get("mode") != "windowed":
            continue
        pct = _head(p.get("window"))
        if pct is None:
            continue
        name = str(p.get("label") or p.get("name") or "")
        for tail in (" Code", " CLI"):
            if name.endswith(tail):
                name = name[: -len(tail)]
        if name and (best is None or pct > best["pct"]):
            best = {"name": name, "pct": pct}
    return best


def usage_line(top: Optional[dict]) -> str:
    """``"Claude 42% used"`` (the usage half of the page's status line:
    static/mobile-flock.js usageWords), ``"Claude usage unknown"`` with no
    reading, or ""."""
    if not top or not top.get("name"):
        return ""
    if top.get("pct") is None:
        return "%s usage unknown" % top["name"]
    return "%s %d%% used" % (top["name"], int(top.get("pct") or 0))


def _cached_reading(name: str) -> Optional[dict]:
    """The reading already on this computer for agent ``name``: never a
    fetch. Claude's is the machine's shared file (read, not refreshed);
    Codex's and Antigravity's the last good one in this process, while it is
    within its grace."""
    now = time.time()
    if name == "claude":
        from backend.providers import claude_usage_api as cu

        shared = cu._shared()
        return shared.view(shared.load(), now)
    if name in ("codex", "antigravity"):
        import importlib

        mod = importlib.import_module("backend.providers.%s_usage_api" % name)
        cache = getattr(mod, "_cache", None) or {}
        good = cache.get("good")
        if isinstance(good, dict) and now - float(cache.get("good_at") or 0.0) < float(
            getattr(mod, "_GRACE", 0.0)
        ):
            return good
    return None


def _usage_providers() -> List[dict]:
    """The agents the usage panel shows, each with its cached reading."""
    from backend import providers as _providers
    from backend.web.core import usage_api as _usage_api

    out = []
    for p in _providers.all_providers():
        try:
            if not p.usage_panel_visible() or p.usage_mode() != "windowed":
                continue
            out.append(
                {
                    "name": p.name,
                    "label": _usage_api._provider_label(p.name),
                    "mode": "windowed",
                    "window": _cached_reading(p.name),
                }
            )
        except Exception:  # noqa: BLE001 — one agent's usage never empties the line
            continue
    return out


def _usage() -> str:
    return usage_line(usage_top(_usage_providers()))


# --------------------------------------------------------------------------- #
# The computers
# --------------------------------------------------------------------------- #
def _this_name() -> str:
    from backend.web.core import remote as _remote

    ident = _remote.self_identity()
    return _cut(ident.get("host") or ident.get("key") or "", NAME_MAX)


def computer_state(dev: dict) -> str:
    """One of :data:`STATES` for a ``GET /api/devices`` entry."""
    if not dev.get("reachable"):
        return "off"
    return "on" if dev.get("connected") else "no_access"


def _computers(this: str) -> List[dict]:
    from backend.web.core import remote as _remote

    out = [{"name": this, "state": "on"}] if this else []
    devices = (_remote.devices_json() or {}).get("devices") or []
    for dev in devices:
        if not isinstance(dev, dict):
            continue
        if not (dev.get("member") or dev.get("has_token")):
            continue  # a stranger on the tailnet, not one of the person's
        name = _cut(dev.get("host") or dev.get("device") or "", NAME_MAX)
        if name:
            out.append({"name": name, "state": computer_state(dev)})
    return out[:MAX_COMPUTERS]


# --------------------------------------------------------------------------- #
# The whole answer
# --------------------------------------------------------------------------- #
def _size(doc: dict) -> int:
    return len(json.dumps(doc, ensure_ascii=False).encode("utf-8"))


def fit(doc: dict, limit: int = MAX_BYTES) -> dict:
    """``doc`` made to fit in ``limit`` bytes: computers dropped from the
    end, then the usage line, then the headline cut shorter."""
    doc = dict(doc)
    doc["computers"] = list(doc.get("computers") or [])
    while _size(doc) >= limit and doc["computers"]:
        doc["computers"].pop()
    if _size(doc) >= limit:
        doc["usage"] = ""
    top = doc.get("top")
    while _size(doc) >= limit and isinstance(top, dict) and top.get("headline"):
        top = dict(top, headline=_cut(top["headline"], len(top["headline"]) // 2))
        doc["top"] = top
    if _size(doc) >= limit:
        doc["top"] = None
    return doc


def summary() -> dict:
    """The summary (see the module docstring). Never raises; never fetches."""
    cards = _safe(_cards, [])
    counted = _safe(lambda: _count(cards), {"count": 0, "counts": {}})
    this = _safe(_this_name, "")
    doc = {
        "v": 1,
        "at": int(time.time()),
        "computer": {"name": this},
        "count": counted.get("count", 0),
        "counts": _widget_counts(counted),
        "top": _safe(lambda: _top(cards), None),
        "usage": _safe(_usage, ""),
        "computers": _safe(lambda: _computers(this), []),
    }
    try:
        return fit(doc)
    except Exception:  # noqa: BLE001
        return dict(doc, top=None, usage="", computers=[])
