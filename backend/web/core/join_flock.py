"""Add a computer · Join your flock (SPEC §13.1.2, §10.1; T-145).

One code and one question. Nothing here is a new way in: the code is the
existing single-use own-computer code (:func:`backend.web.core.fleet
.create_invite` / :func:`~backend.web.core.fleet.redeem` — 8 characters, 10
minutes, once, per-caller lockout plus a global burn), carried the existing
way (``/api/fleet/redeem`` over the tailnet). This module adds only what the
two screens need around it:

* :func:`along_here` — on the computer that made the code, at the moment it
  is redeemed: how many projects and saved routes it has and which agent it
  uses, so the new computer can say "You're in. 3 projects, 4 routes and
  your settings came along. Sign in to Claude Code on this computer to
  start." Counts and a provider NAME only: never a path, a login, a key or
  a token (logins never travel; settings sync's LOCAL keeps accounts here).
* :func:`clean_along` — the same, read back on the new computer from what
  the other side sent (bounded, or dropped).
* :func:`pick_inviter` — "Join your flock" asks for the code alone: the
  computer it belongs to is the one MindFlock of yours this computer can
  join right now. When there are several the person picks one; the code is
  never tried on each in turn (that would hand it to a computer that didn't
  make it).
* :func:`came_along` / :func:`youre_in` — the sentence, for the CLI twin
  (``mindflock join``); the web page builds the same words itself.

A peer invite (another PERSON, ``mfp1:``/``mfp2:``, :mod:`backend.peer`) is
never an own-computer code and the other way round: the two live in separate
stores, are redeemed at separate routes, and :func:`backend.web.core.fleet
.classify_code` sorts a pasted code before anything is sent.
"""

from __future__ import annotations

import re
from typing import Iterable, List, Optional, Tuple

#: A count past this is shown as this (a hostile or broken answer can't
#: put a 20-digit number on the screen).
MAX_COUNT = 9999
#: A provider name as the registry spells it.
_AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")


def _projects() -> int:
    from backend.config import settings as _settings
    from backend.web.core import project_stats, repo_bases

    known = repo_bases._known(project_stats._server().ENGINE, _settings.load_settings())
    return len({project_stats.project_name(k) for k in known if k})


def _routes() -> int:
    """The person's own saved routes: what settings sync carries
    (``store:flight_plans``). The built-in ones are on every computer
    already, so they are not counted as coming along."""
    from backend.web.core import flights

    builtin = set(flights.BUILTIN_IDS)
    return sum(1 for k in flights.read_plans_strict() if k not in builtin)


def _agent() -> str:
    from backend.config import program

    name = (program.default_provider_name() or "").strip().lower()
    return name if _AGENT_RE.match(name) else ""


def along_here() -> dict:
    """``{"projects", "routes", "agent"}`` of THIS computer; each part that
    can't be read is 0 / "". Never raises."""
    out = {"projects": 0, "routes": 0, "agent": ""}
    for key, fn in (("projects", _projects), ("routes", _routes), ("agent", _agent)):
        try:
            out[key] = fn()
        except Exception:  # noqa: BLE001 — a count is a courtesy
            pass
    return clean_along(out) or {"projects": 0, "routes": 0, "agent": ""}


def _count(v) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        return 0
    return max(0, min(MAX_COUNT, v))


def clean_along(raw) -> Optional[dict]:
    """What another computer said came along, bounded; None when it said
    nothing usable (an older MindFlock sends nothing)."""
    if not isinstance(raw, dict):
        return None
    agent = raw.get("agent")
    agent = agent.strip().lower() if isinstance(agent, str) else ""
    return {
        "projects": _count(raw.get("projects")),
        "routes": _count(raw.get("routes")),
        "agent": agent if _AGENT_RE.match(agent) else "",
    }


def joinable(candidates: Iterable[dict]) -> List[dict]:
    """The other MindFlocks this computer could join with a code now
    (``fleet.status()["candidates"]``): answering, not already in this
    computer's group, new enough to redeem a code."""
    return [
        c
        for c in candidates or []
        if isinstance(c, dict)
        and c.get("reachable")
        and not c.get("member")
        and int(c.get("fleet_proto") or 0) >= 1
    ]


def pick_inviter(candidates: Iterable[dict]) -> Tuple[str, List[dict]]:
    """``(device, choices)``: the one computer to send the code to, or ""
    with the computers to choose from (empty when none can be joined)."""
    hits = joinable(candidates)
    if len(hits) == 1:
        return str(hits[0].get("device") or ""), hits
    return "", hits


def _n(count: int, word: str) -> str:
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


#: When the join stands but settings sync didn't start (the other computer
#: didn't answer in time): nothing has come along, so nothing says it has.
NOT_YET = "Your projects, routes and settings haven't come along yet: press Sync now in Settings › Your computers."


def came_along(along: Optional[dict], synced: bool = True) -> str:
    """ "3 projects, 4 routes and your settings came along." — a part with
    nothing in it is left out; :data:`NOT_YET` when sync didn't start."""
    if not synced:
        return NOT_YET
    a = clean_along(along) or {}
    parts = [
        _n(a[k], w)
        for k, w in (("projects", "project"), ("routes", "route"))
        if a.get(k)
    ]
    parts.append("your settings")
    if len(parts) == 1:
        return "Your settings came along."
    return "%s and %s came along." % (", ".join(parts[:-1]), parts[-1])


def youre_in(along: Optional[dict], signed_in: bool, synced: bool = True) -> str:
    """The whole line after a join: "You're in. … Sign in to Claude Code on
    this computer to start." (or "… is signed in here." when it is)."""
    from backend.init_wizard import agent_name

    a = clean_along(along) or {}
    name = agent_name(a.get("agent") or "")
    tail = (
        "%s is signed in on this computer too." % name
        if signed_in
        else "Sign in to %s on this computer to start." % name
    )
    return "You're in. %s %s" % (came_along(a, synced), tail)
