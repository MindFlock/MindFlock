"""The idea backlog: dump ideas, MindFlock picks one up when there are free
cycles (docs/web-ui.md "Ideas", docs/web-api.md "Ideas").

A person (or an agent, through the MCP ``add_idea``) adds an idea: one line
or a paragraph of "something worth building some day". A picker loop
(:func:`run_loop`, started by the server's lifespan) looks every
:data:`TICK_SECONDS` and starts AT MOST ONE idea per pass — the top waiting
one — as a session, but only when there is room to spare:

* the person's switch "Start ideas by themselves when usage is low" is on
  (``settings.auto``; off for a new install, SPEC §8.4.3: an idea waits
  until you start it. A backlog saved before 1.0 with ideas waiting keeps it
  on, and ``auto_kept`` says so for What moved);
* Claude plan usage has headroom: the 5-hour window under
  ``settings.session_limit`` % used and the week under
  ``settings.weekly_limit`` %, read on the account the idea will run on
  (:func:`launch_account`). Nothing picks an idea's account from the pool
  yet: it starts on the app-wide default profile, else the agent's own
  login, so that account's own reading decides — it may be at its limit
  while the pool has room. Only when that account is not in the Claude
  pool does the POOL's figure decide (SPEC §13.2, :func:`pool_figure`: per
  window, the average of the readings of the accounts automatic work may
  use now). The pool figure is still served for display. Read from files
  only (:func:`_usage_now`: never a network call of its own); no reading
  at all means "unknown", and an unknown meter starts nothing;
* the machine has room: the launch gate's capacity (the same ``room`` that
  MCP ``whoami`` and ``spawn_session`` read), and memory is not critical;
* fewer than ``settings.max_running`` backlog sessions are still busy;
* no session is stopped at a usage limit (a Claude session stopped on a
  pool account only takes that account out of the figure);
* this device runs automation (a group's automation device; a lone device
  always), so two devices never start the same idea.

The decision is the PURE :func:`plan_tick` (ideas, usage, capacity, running
count, limited flag, settings → which id and a reason line); the loop and
the routes' ``status_line`` both read it, so "why isn't it picking up?" is
always the same sentence the picker acted on.

A started idea names its session. When that session is gone (closed or
deleted) the idea is done — :func:`reconcile` runs at the top of every pass,
so it also catches up after a restart. Ideas a person starts by hand
(``Start now``) take the same path minus the free-cycles checks.

Stored in ``<config dir>/ideas.json`` (``$MINDFLOCK_IDEAS_FILE`` overrides
it; tests point it at a tmp file) as ``{"v": 2, "ideas": [Idea], "settings": {...}, "auto_kept": bool}``,
every write atomic under the module lock, like ``core.prompt_queue``. An
Idea::

    {"id", "text", "repo": "/abs/path" | "",   # "" = guess at start time
     "created", "order": int,                 # lower = picked first
     "status": "waiting"|"started"|"done"|"dropped",
     "session": "<title>" | "", "started_at": epoch | 0,
     "ended_at": epoch | 0, "note": str, "source": "person"|"<session>",
     "tried_at": epoch | 0,                   # last automatic start that failed
     "route": "<route id>" | "",              # "" = Just the agent
     "trying": "<title>" | ""}                # the title its start was sent as

Every change emits ``ideas.changed`` on the event bus (``data.what``:
added / edited / deleted / reordered / started / done / settings).
"""

from __future__ import annotations

import asyncio
import os
import re
import secrets
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

__all__ = [
    "IdeaError",
    "NotFound",
    "STATUSES",
    "DEFAULT_SETTINGS",
    "PREAMBLE",
    "ideas_path",
    "list_ideas",
    "get",
    "add",
    "add_many",
    "update",
    "delete",
    "reorder",
    "mark_done",
    "rename_session",
    "get_settings",
    "put_settings",
    "auto_kept",
    "plan_tick",
    "pool_figure",
    "launch_account",
    "reconcile",
    "running_count",
    "inputs_now",
    "status_now",
    "start_idea",
    "tick",
    "run_loop",
]

_FileName = "ideas.json"
_LOCK = threading.Lock()

STATUSES = ("waiting", "started", "done", "dropped")
MAX_TEXT = 4000
MAX_IDEAS = 500
#: How often the picker looks.
TICK_SECONDS = 60.0
#: A just-started session counts as busy this long whatever its row says (its
#: agent is still booting; a create can also wait in the launch gate).
START_GRACE_S = 180.0
#: An automatic start that failed is not retried for this long (a broken idea
#: — a folder that's gone — must not be retried every minute).
RETRY_AFTER_S = 30 * 60.0
#: Activities that mean the session is still working on its idea.
BUSY_ACTIVITIES = ("working", "clarify", "limit", "starting")

#: Off for a new install (SPEC §8.4.3, OD-87): an idea waits until you start
#: it. A backlog saved before 1.0 is read by :func:`_migrated_auto`.
DEFAULT_SETTINGS: Dict[str, Any] = {
    "auto": False,
    "session_limit": 50,
    "weekly_limit": 80,
    "max_running": 1,
}
_SETTING_RANGES = {
    "session_limit": (1, 100),
    "weekly_limit": (1, 100),
    "max_running": (1, 10),
}

#: The store's shape: 2 = 1.0 (ideas wait unless the switch is on; an idea
#: may carry a route). A file without it was saved before 1.0.
STORE_VERSION = 2
#: The longest route id an idea keeps (a saved route's id or a lane route's).
MAX_ROUTE = 200

#: The agent whose account pool the usage rule reads.
GATE_AGENT = "claude"
#: A per-account reading counts this long: the pool's own rule (SPEC §13.2;
#: the chooser calls an account spent only on a reading this young, and
#: ``claude_usage_api.ACCOUNT_KEEP`` keeps one this long).
READING_KEEP_S = 30 * 60.0
#: The pool id of the agent's own login (``auth_profiles.AMBIENT_ID``).
_OWN_LOGIN = "default"

PREAMBLE = (
    "From your idea backlog. Explore it, build it on this branch, commit; "
    "don't push or open a PR."
)


class IdeaError(ValueError):
    """A bad request (empty text, a bad setting)."""


class NotFound(KeyError):
    """No idea with that id."""


# --------------------------------------------------------------------------- #
# Store
# --------------------------------------------------------------------------- #
def ideas_path() -> str:
    """``$MINDFLOCK_IDEAS_FILE`` (tests) or ``<config dir>/ideas.json``."""
    env = os.environ.get("MINDFLOCK_IDEAS_FILE")
    if env:
        return guard(env, "idea backlog")
    return os.path.join(GetConfigDir(), _FileName)


def _num(v, default: float = 0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _norm_idea(raw: Any, i: int) -> Optional[dict]:
    if not isinstance(raw, dict) or not str(raw.get("text") or "").strip():
        return None
    status = str(raw.get("status") or "waiting")
    if status not in STATUSES:
        status = "waiting"
    return {
        "id": str(raw.get("id") or "i%d" % i),
        "text": str(raw["text"]),
        "repo": str(raw.get("repo") or ""),
        "created": _num(raw.get("created")),
        "order": int(_num(raw.get("order"), i)),
        "status": status,
        "session": str(raw.get("session") or ""),
        "started_at": _num(raw.get("started_at")),
        "ended_at": _num(raw.get("ended_at")),
        "note": str(raw.get("note") or ""),
        "source": str(raw.get("source") or "person"),
        "tried_at": _num(raw.get("tried_at")),
        # The route it starts on ("" = Just the agent): a saved route's id
        # or a lane route's (POST /api/instances ``plan``).
        "route": _norm_route(raw.get("route")),
        # The title its current start was sent as, written before the create:
        # after a restart mid-start, reconcile finds what became of it.
        "trying": str(raw.get("trying") or ""),
    }


def _norm_route(raw: Any) -> str:
    r = str(raw or "").strip()[:MAX_ROUTE]
    return "" if r == "none" else r


def _norm_settings(raw: Any) -> dict:
    out = dict(DEFAULT_SETTINGS)
    if isinstance(raw, dict):
        if isinstance(raw.get("auto"), bool):
            out["auto"] = raw["auto"]
        for k, (lo, hi) in _SETTING_RANGES.items():
            v = raw.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[k] = int(min(hi, max(lo, v)))
    return out


def _migrated_auto(doc: dict, ideas: List[dict]) -> Optional[bool]:
    """A backlog saved before 1.0 (no ``v``): its switch, read the 1.0 way.
    Ideas started by themselves then; an updating person who had ideas
    waiting to start keeps that (SPEC §14.4), anyone else gets 1.0's off.
    None for a 1.0 file or a new install (no file)."""
    if not doc or int(_num(doc.get("v"))) >= STORE_VERSION:
        return None
    raw = doc.get("settings")
    was = raw.get("auto") if isinstance(raw, dict) else None
    if was is False:
        return False
    return any(i["status"] == "waiting" for i in ideas)


def _load() -> dict:
    doc = read_json(ideas_path(), {}, expect=dict)
    ideas = []
    for i, raw in enumerate(doc.get("ideas") or []):
        idea = _norm_idea(raw, i)
        if idea is not None:
            ideas.append(idea)
    settings = _norm_settings(doc.get("settings"))
    kept = doc.get("auto_kept") is True
    moved = _migrated_auto(doc, ideas)
    if moved is not None:
        settings["auto"] = moved
        kept = moved
    # The next write saves it in the 1.0 shape (``v``), so this reads once.
    return {"v": STORE_VERSION, "ideas": ideas, "settings": settings, "auto_kept": kept}


def _save(doc: dict) -> None:
    atomic_write_json(ideas_path(), doc, prefix=".ideas.")


def _emit(what: str, **data) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit("ideas.changed", data=dict(data, what=what))
    except Exception:  # noqa: BLE001 — a notice never breaks a write
        pass


def _sorted(ideas: Iterable[dict]) -> List[dict]:
    """Waiting by order first, then started (newest first), then done and
    dropped (newest first): the list as the window shows it."""
    rank = {"started": 0, "waiting": 1, "done": 2, "dropped": 3}

    def key(i: dict):
        r = rank.get(i["status"], 9)
        if i["status"] == "waiting":
            return (r, i["order"], i["created"])
        return (r, -(i["ended_at"] or i["started_at"] or i["created"]), 0)

    return sorted(ideas, key=key)


def list_ideas() -> List[dict]:
    with _LOCK:
        return _sorted(_load()["ideas"])


def get(idea_id: str) -> Optional[dict]:
    with _LOCK:
        return next((i for i in _load()["ideas"] if i["id"] == idea_id), None)


def _clean_text(text: Any) -> str:
    if not isinstance(text, str):
        raise IdeaError("text must be a string")
    text = text.strip()
    if not text:
        raise IdeaError("an idea needs some text")
    if len(text) > MAX_TEXT:
        raise IdeaError("an idea is at most %d characters" % MAX_TEXT)
    return text


def _clean_repo(repo: Any) -> str:
    if repo in (None, ""):
        return ""
    if not isinstance(repo, str):
        raise IdeaError("repo must be a folder path")
    return os.path.expanduser(repo.strip())


def _clean_route(route: Any) -> str:
    if route in (None, ""):
        return ""
    if not isinstance(route, str):
        raise IdeaError("route must be a route's id")
    return _norm_route(route)


def add_many(
    texts: List[str],
    repo: str = "",
    source: str = "person",
    now: Optional[float] = None,
    route: str = "",
) -> List[dict]:
    """Add ideas at the BOTTOM of the waiting list, in the order given."""
    now = time.time() if now is None else now
    clean = [_clean_text(t) for t in texts]
    if not clean:
        raise IdeaError("an idea needs some text")
    repo = _clean_repo(repo)
    route = _clean_route(route)
    with _LOCK:
        doc = _load()
        if len(doc["ideas"]) + len(clean) > MAX_IDEAS:
            raise IdeaError(
                "the backlog holds %d ideas; delete some done ones first" % MAX_IDEAS
            )
        top = max([i["order"] for i in doc["ideas"]] + [-1])
        added = []
        for n, text in enumerate(clean):
            idea = _norm_idea(
                {
                    "id": "idea_" + secrets.token_hex(4),
                    "text": text,
                    "repo": repo,
                    "created": now,
                    "order": top + 1 + n,
                    "status": "waiting",
                    "source": source or "person",
                    "route": route,
                },
                0,
            )
            doc["ideas"].append(idea)
            added.append(idea)
        _save(doc)
    _emit("added", ids=[i["id"] for i in added])
    return added


def add(text: str, repo: str = "", source: str = "person", route: str = "") -> dict:
    return add_many([text], repo=repo, source=source, route=route)[0]


def _edit(idea_id: str, fn) -> dict:
    with _LOCK:
        doc = _load()
        idea = next((i for i in doc["ideas"] if i["id"] == idea_id), None)
        if idea is None:
            raise NotFound(idea_id)
        fn(idea, doc)
        _save(doc)
        return dict(idea)


def update(
    idea_id: str,
    *,
    text: Any = None,
    repo: Any = None,
    note: Any = None,
    status: Any = None,
    route: Any = None,
) -> dict:
    """Edit an idea. ``route``: the route it starts on ("" = Just the
    agent). ``status`` may be set to ``waiting`` (put it back in
    line, e.g. a done idea to try again), ``done`` or ``dropped``; only the
    picker and Start now set ``started``."""
    clean: Dict[str, Any] = {}
    if text is not None:
        clean["text"] = _clean_text(text)
    if repo is not None:
        clean["repo"] = _clean_repo(repo)
    if route is not None:
        clean["route"] = _clean_route(route)
    if note is not None:
        if not isinstance(note, str):
            raise IdeaError("note must be a string")
        clean["note"] = note.strip()[:MAX_TEXT]
    if status is not None:
        if status not in ("waiting", "done", "dropped"):
            raise IdeaError("status must be waiting, done or dropped")
        clean["status"] = status

    def fn(idea: dict, doc: dict) -> None:
        if clean.get("status") == "waiting" and idea["status"] != "waiting":
            idea.update(session="", started_at=0.0, ended_at=0.0, tried_at=0.0)
            idea["order"] = max([i["order"] for i in doc["ideas"]] + [-1]) + 1
        elif clean.get("status") in ("done", "dropped") and not idea["ended_at"]:
            idea["ended_at"] = time.time()
        idea.update(clean)

    out = _edit(idea_id, fn)
    _emit("edited", id=idea_id)
    return out


def mark_done(idea_id: str, note: str = "") -> dict:
    """Done (idempotent: a done idea stays as it is)."""

    def fn(idea: dict, _doc: dict) -> None:
        if idea["status"] == "done":
            return
        idea["status"] = "done"
        idea["ended_at"] = time.time()
        if note:
            idea["note"] = note

    out = _edit(idea_id, fn)
    _emit("done", id=idea_id)
    return out


def rename_session(old: str, new: str) -> bool:
    """A renamed session: the ideas naming it follow (core.rename_stores),
    so the picker never reads the rename as the session closing."""
    if not old or not new or old == new:
        return False
    with _LOCK:
        doc = _load()
        hit = [i for i in doc["ideas"] if i["session"] == old]
        for idea in hit:
            idea["session"] = new
        if hit:
            _save(doc)
    if hit:
        _emit("edited", ids=[i["id"] for i in hit])
    return bool(hit)


def delete(idea_id: str) -> None:
    with _LOCK:
        doc = _load()
        kept = [i for i in doc["ideas"] if i["id"] != idea_id]
        if len(kept) == len(doc["ideas"]):
            raise NotFound(idea_id)
        doc["ideas"] = kept
        _save(doc)
    _emit("deleted", id=idea_id)


def reorder(ids: List[str]) -> List[dict]:
    """Put the WAITING ideas in the order ``ids`` names; waiting ideas it
    leaves out keep their relative order after them."""
    if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
        raise IdeaError("ids must be a list of idea ids")
    with _LOCK:
        doc = _load()
        waiting = sorted(
            (i for i in doc["ideas"] if i["status"] == "waiting"),
            key=lambda i: (i["order"], i["created"]),
        )
        by_id = {i["id"]: i for i in waiting}
        unknown = [i for i in ids if i not in by_id]
        if unknown:
            raise IdeaError("not waiting ideas: %s" % ", ".join(unknown[:5]))
        first = [by_id[i] for i in dict.fromkeys(ids)]
        rest = [i for i in waiting if i["id"] not in set(ids)]
        for n, idea in enumerate(first + rest):
            idea["order"] = n
        _save(doc)
        out = _sorted(doc["ideas"])
    _emit("reordered")
    return out


def get_settings() -> dict:
    with _LOCK:
        return dict(_load()["settings"])


def auto_kept() -> bool:
    """The switch is on only because this backlog was saved before 1.0 with
    ideas waiting to start by themselves (What moved says so once: "Your
    ideas still start by themselves. Turn that off in Your list."). False
    once the switch is off."""
    with _LOCK:
        doc = _load()
    return bool(doc["auto_kept"] and doc["settings"]["auto"])


def put_settings(patch: Any) -> dict:
    if not isinstance(patch, dict):
        raise IdeaError("settings must be an object")
    unknown = sorted(k for k in patch if k not in DEFAULT_SETTINGS)
    if unknown:
        raise IdeaError("unknown settings: %s" % ", ".join(unknown))
    if "auto" in patch and not isinstance(patch["auto"], bool):
        raise IdeaError("auto must be true or false")
    for k, (lo, hi) in _SETTING_RANGES.items():
        if k not in patch:
            continue
        v = patch[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
            raise IdeaError("%s must be a number from %d to %d" % (k, lo, hi))
    with _LOCK:
        doc = _load()
        doc["settings"] = _norm_settings(dict(doc["settings"], **patch))
        if patch.get("auto") is False:
            # Turned off by the person: What moved's line no longer holds.
            doc["auto_kept"] = False
        _save(doc)
        out = dict(doc["settings"])
    _emit("settings")
    return out


# --------------------------------------------------------------------------- #
# The decision (pure)
# --------------------------------------------------------------------------- #
def _pct(window: Any) -> Optional[float]:
    if isinstance(window, dict) and window.get("percent_used") is not None:
        try:
            return float(window["percent_used"])
        except (TypeError, ValueError):
            return None
    return None


def _fmt_pct(v: float) -> str:
    return "%d%%" % round(v)


def _float(v: Any) -> Optional[float]:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _clock(at: float) -> str:
    """``3:40 pm`` in this computer's time (``usage_api.clock``)."""
    from backend.web.core import usage_api

    return usage_api.clock(at)


#: Why an account is not one automatic work may use, in words.
_UNFREE_WHICH = {
    "kept": "is kept for sessions you start",
    "left_out": "is left out of rotation",
    "signed_out": "needs signing in again",
}
_UNFREE_WORDS = {k: "%s " + v for k, v in _UNFREE_WHICH.items()}


def launch_account(usage: Any) -> Optional[dict]:
    """The pool account an idea's session will run on (``usage["launch"]``,
    its pool id, set by :func:`_usage_now`), or None when it is not one of
    ``usage["accounts"]`` (an API-key profile, an own login left out of the
    pool, or no ``launch`` given). PURE."""
    if not isinstance(usage, dict):
        return None
    lid = str(usage.get("launch") or "")
    for a in usage.get("accounts") or ():
        if lid and isinstance(a, dict) and str(a.get("id") or "") == lid:
            return a
    return None


def pool_figure(
    accounts: Iterable[dict],
    now: float,
    limited: Iterable[str] = (),
    keep: float = READING_KEEP_S,
) -> dict:
    """The pool's usage as the Ideas rule reads it ("the sum over the pool's
    non-kept accounts"). PURE.

    ``accounts``: the pool's accounts in ``/api/usage``'s ``pools`` shape
    (``{id, label, kept, left_out, signed_in, cooling_until, reading}``,
    ``usage_api._pool_account``). ``limited``: account ids a Claude session
    is stopped at its limit on. Each account is put in one group:

    * **not free** — kept for sessions you start, left out of rotation, or
      signed out (``signed_in`` False; None, not known, is free): automatic
      work never runs there, so it is not counted at all;
    * **out** — cooling down (``cooling_until`` ahead), a session on it is
      stopped at its limit, or its reading says a window is at 100 %: it has
      no room, so it is not counted either (an out account adds nothing to
      spend, so counting it at 100 % would hold ideas back while another
      account has room). ``back_at`` is the soonest known time one returns;
    * **in play** — the rest. One with a reading younger than ``keep``
      (30 min, the pool's own rule) is **counted**; one without is
      **unknown** and neither helps nor blocks.

    The figure, per window, is the SUM of the counted accounts' percents
    divided by how many have that window: the pool as one budget, each
    account an equal share. An account without a window (a weekly-only
    plan) is left out of that window's sum. With no counted account a
    window is None, and with both None usage is unknown and nothing starts.
    Examples: Personal out, Work 20 % → 20 %. Work 20 %, Spare 60 % → 40 %.
    Personal kept, Work unknown → unknown. A pool of one → that account's
    own reading, as before pools.

    → ``{"session": {"percent_used"} | None, "weekly": … | None, "counted":
    [label], "unknown": [label], "out": [label], "unfree": [[label, why]],
    "back_at": epoch | None, "back_label"}``."""
    limited = set(limited or ())
    counted: List[dict] = []
    unknown: List[str] = []
    out: List[Tuple[str, Optional[float]]] = []
    unfree: List[List[str]] = []
    for a in accounts or ():
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or "")
        label = str(a.get("label") or aid)
        if a.get("kept"):
            unfree.append([label, "kept"])
            continue
        if a.get("left_out"):
            unfree.append([label, "left_out"])
            continue
        if a.get("signed_in") is False:
            unfree.append([label, "signed_out"])
            continue
        r = a.get("reading") if isinstance(a.get("reading"), dict) else None
        if r is not None:
            at = _float(r.get("fetched_at"))
            if at is None or now - at >= keep:
                r = None
        wins = {}
        for name in ("session", "weekly"):
            w = r.get(name) if r is not None else None
            wins[name] = (
                _pct(w),
                _float(w.get("end")) if isinstance(w, dict) else None,
            )
        spent = [end for pct, end in wins.values() if pct is not None and pct >= 100]
        cool = _float(a.get("cooling_until"))
        if cool is not None and cool > now:
            out.append((label, cool))
            continue
        if aid in limited or spent:
            ends = [e for e in spent if e is not None and e > now]
            out.append((label, max(ends) if ends else None))
            continue
        five, week = wins["session"][0], wins["weekly"][0]
        if five is None and week is None:
            unknown.append(label)
            continue
        counted.append({"label": label, "five": five, "week": week})

    def total(key: str) -> Optional[float]:
        vals = [c[key] for c in counted if c[key] is not None]
        return sum(vals) / len(vals) if vals else None

    five, week = total("five"), total("week")
    backs = [(at, label) for label, at in out if at is not None]
    back_at, back_label = min(backs) if backs else (None, "")
    return {
        "session": None if five is None else {"percent_used": five},
        "weekly": None if week is None else {"percent_used": week},
        "counted": [c["label"] for c in counted],
        "unknown": unknown,
        "out": [label for label, _ in out],
        "unfree": unfree,
        "back_at": back_at,
        "back_label": back_label,
    }


def _pool_wait(fig: dict) -> str:
    """Why no account of the pool lets an idea start, or "" when one may."""
    if fig["counted"] or fig["unknown"]:
        return ""
    if fig["out"]:
        line = "Waiting: every Claude account ideas may use is at its limit"
        if fig["back_at"]:
            line += "; %s is back at %s" % (fig["back_label"], _clock(fig["back_at"]))
        return line + "."
    if fig["unfree"]:
        return "Waiting: no Claude account is free for ideas: %s." % "; ".join(
            _UNFREE_WORDS.get(why, "%s can't be used") % label
            for label, why in fig["unfree"]
        )
    return ""


def _launch_wait(fig: dict, label: str) -> str:
    """Why the account ideas start on keeps one from starting, or ""."""
    if fig["counted"] or fig["unknown"]:
        return ""
    if fig["out"]:
        line = "Waiting: ideas start on %s, which is at its limit" % label
        if fig["back_at"]:
            line += "; it's back at %s" % _clock(fig["back_at"])
        return line + "."
    if fig["unfree"]:
        return "Waiting: ideas start on %s, which %s." % (
            label,
            _UNFREE_WHICH.get(fig["unfree"][0][1], "can't be used"),
        )
    return ""


def plan_tick(
    ideas: List[dict],
    usage: Optional[dict],
    capacity: Optional[dict],
    running: int,
    limited: bool,
    settings: dict,
    now: float,
    *,
    here: bool = True,
    elsewhere: str = "",
    limited_accounts: Iterable[str] = (),
) -> Tuple[Optional[str], str]:
    """Which idea to start now, and why (or why not). PURE.

    ``usage``: the Claude plan reading — either one reading
    (``{"session": {"percent_used"} | None, "weekly": {...} | None}``) or
    the pool (``{"accounts": [...], "launch": pool id}``). With a pool, the
    account ideas start on (:func:`launch_account`) decides on its own
    reading; when that account is not in the pool, the pool's figure
    (:func:`pool_figure`) does. None = could not be read.
    ``capacity``: the launch gate's (``{"room": n | None, "level", "hint"}``),
    with ``room_elsewhere``: the device that could take the start when this
    computer has none (:func:`_capacity_now`).
    ``running``: backlog sessions still busy. ``limited``: a session not on
    a pool account is stopped at a usage limit (it holds every idea).
    ``limited_accounts``: pool account ids a Claude session is stopped at
    its limit on (each only takes its account out of the figure).
    ``here``: this device runs automation (``elsewhere`` names the one that
    does).

    → ``(idea id | None, reason line)``."""
    s = _norm_settings(settings)
    waiting = sorted(
        (i for i in ideas if i.get("status") == "waiting"),
        key=lambda i: (i.get("order", 0), i.get("created", 0)),
    )
    if not s["auto"]:
        return None, "Off: ideas start only when you press Start now."
    if not waiting:
        return None, "Nothing waiting. Add an idea and it starts when there's room."
    ready = [i for i in waiting if now - float(i.get("tried_at") or 0) >= RETRY_AFTER_S]
    if not ready:
        return None, "Waiting: the last start failed; it tries again in a while."
    if not here:
        where = elsewhere or "your other computer"
        return None, "Waiting: ideas are started on %s." % where
    if running >= s["max_running"]:
        return None, "Waiting: %d idea%s already running (max %d)." % (
            running,
            " is" if running == 1 else "s are",
            s["max_running"],
        )
    if limited:
        return None, "Waiting: a session is stopped at its usage limit."
    if not isinstance(usage, dict):
        return None, "Waiting: Claude usage can't be read right now."
    together = False
    named = ""
    if isinstance(usage.get("accounts"), list):
        launch = launch_account(usage)
        if launch is None:
            usage = pool_figure(usage["accounts"], now, limited_accounts)
            wait = _pool_wait(usage)
            together = len(usage["counted"]) > 1
        else:
            many = len(usage["accounts"]) > 1
            usage = pool_figure([launch], now, limited_accounts)
            label = str(launch.get("label") or launch.get("id") or "")
            named = label if many else ""
            wait = _launch_wait(usage, label) if many else _pool_wait(usage)
        if wait:
            return None, wait
    five, week = _pct(usage.get("session")), _pct(usage.get("weekly"))
    if five is None and week is None:
        if named:
            return None, (
                "Waiting: the usage of %s, where ideas start, can't be read "
                "right now." % named
            )
        return None, "Waiting: Claude usage can't be read right now."
    if five is not None and five >= s["session_limit"]:
        if named:
            return None, (
                "Waiting: ideas start on %s, whose 5-hour window is %s used "
                "(limit %s)." % (named, _fmt_pct(five), _fmt_pct(s["session_limit"]))
            )
        if together:
            return None, (
                "Waiting: your Claude accounts' 5-hour windows are %s used "
                "together (limit %s)." % (_fmt_pct(five), _fmt_pct(s["session_limit"]))
            )
        return None, "Waiting: the 5-hour window is %s used (limit %s)." % (
            _fmt_pct(five),
            _fmt_pct(s["session_limit"]),
        )
    if week is not None and week >= s["weekly_limit"]:
        if named:
            return None, (
                "Waiting: ideas start on %s, whose week is %s used (limit %s)."
                % (named, _fmt_pct(week), _fmt_pct(s["weekly_limit"]))
            )
        if together:
            return None, (
                "Waiting: your Claude accounts' weeks are %s used together "
                "(limit %s)." % (_fmt_pct(week), _fmt_pct(s["weekly_limit"]))
            )
        return None, "Waiting: this week is %s used (limit %s)." % (
            _fmt_pct(week),
            _fmt_pct(s["weekly_limit"]),
        )
    cap = capacity if isinstance(capacity, dict) else {}
    full = cap.get("level") == "critical" or (
        cap.get("room") is not None and int(cap.get("room") or 0) <= 0
    )
    if full and cap.get("room_elsewhere"):
        # No room here, but a device you let take sessions has room: the
        # start goes there (core.placement_apply.place_held, SPEC §13.1).
        return ready[0]["id"], "Starting the next idea on %s: no room here." % (
            cap["room_elsewhere"]
        )
    if cap.get("level") == "critical":
        return None, "Waiting: memory is critically low."
    if full:
        return None, "Waiting: no room for another session right now."
    return ready[0]["id"], "Starting the next idea now."


def idle_line(settings: dict) -> str:
    """What the window says the rule is, when nothing is in the way."""
    s = _norm_settings(settings)
    return (
        "Picks up the next idea when the 5-hour window is under %d%%, the "
        "week under %d%%, and there's room." % (s["session_limit"], s["weekly_limit"])
    )


# --------------------------------------------------------------------------- #
# The live inputs (thin; off the event loop)
# --------------------------------------------------------------------------- #
def _launch_id() -> str:
    """The pool id of the account an idea's session starts on. Nothing picks
    one from the pool yet: the session is created with no profile, so it
    runs on the app-wide default profile, else the agent's own login
    (:data:`_OWN_LOGIN`), as ``auth_profiles.effective_profile_id`` says."""
    from backend.providers import auth_profiles as ap

    return ap.effective_profile_id("") or _OWN_LOGIN


def _usage_now() -> Optional[dict]:
    """The Claude pool's accounts with their own readings
    (``{"agent", "accounts", "launch"}``, the same entries ``/api/usage``
    serves under ``pools``, and the pool id ideas start on,
    :func:`_launch_id`), read from files only — NEVER fetched: the picker adds no
    network call and never touches a login. Without a pool (no account on
    this computer is known), the machine's cached reading as before pools,
    no older than the providers' decision age. None when there is no usable
    reading."""
    try:
        from backend.providers import auth_profiles as ap
        from backend.web.core import usage_api

        pool = ap.pool(GATE_AGENT)
        if pool and pool.get("order"):
            accounts = []
            for i, pid in enumerate(pool["order"], 1):
                try:
                    accounts.append(
                        usage_api._pool_account(GATE_AGENT, pool, pid, i, False)
                    )
                except Exception:  # noqa: BLE001 — that account is unknown
                    label = (pool.get("labels") or {}).get(pid, pid)
                    accounts.append({"id": pid, "label": label, "reading": None})
            try:
                launch = _launch_id()
            except Exception:  # noqa: BLE001 — unknown: the pool's figure
                launch = ""
            return {"agent": GATE_AGENT, "accounts": accounts, "launch": launch}
    except Exception:  # noqa: BLE001 — no pool to read: the machine's reading
        pass
    try:
        from backend.providers import claude_usage_api as api

        api._fold_statusline()  # local files only (a session's statusline)
        shared = api._shared()
        return shared.view(shared.load(), time.time(), api.DECISION_MAX_AGE)
    except Exception:  # noqa: BLE001 — unknown, so nothing starts
        return None


def _capacity_now() -> dict:
    """The launch gate's capacity; when it has no room here, also
    ``room_elsewhere``: a device that may take an automatic start now
    (core.placement_apply.room_elsewhere; never with one computer)."""
    try:
        from backend.web.core import launch_gate

        cap = launch_gate.capacity()
    except Exception:  # noqa: BLE001
        return {"room": None}
    full = cap.get("level") == "critical" or (
        cap.get("room") is not None and int(cap.get("room") or 0) <= 0
    )
    if full:
        try:
            from backend.web.core import placement_apply

            other = placement_apply.room_elsewhere()
        except Exception:  # noqa: BLE001
            other = ""
        if other:
            cap = dict(cap, room_elsewhere=other)
    return cap


def _rows() -> Dict[str, dict]:
    try:
        from backend.web.core import events as _events

        return {
            str(r.get("title")): r
            for r in _events.sessions_snapshot()
            if isinstance(r, dict) and r.get("title")
        }
    except Exception:  # noqa: BLE001
        return {}


def _live_titles() -> Optional[set]:
    try:
        from backend.web import server

        return set(server.ENGINE.instances)
    except Exception:  # noqa: BLE001
        return None


def _placed_unknown(title: str) -> bool:
    """Whether ``title`` is a session a start put on another device
    (``<device>::<name>``) that may still be there: listed there, or that
    device's list can't be read now (core.placement_apply.placed_alive).
    Only a list read without it counts as gone."""
    try:
        from backend.web.core import placement_apply, remote

        if not remote.is_remote_title(title):
            return False
        return placement_apply.placed_alive(title) is not False
    except Exception:  # noqa: BLE001
        return False


def _start_outcome(task: str, live: set, since: float) -> Optional[str]:
    """core.placement_apply.start_outcome: the session a lost start became,
    "" none, None not known yet. Only a start begun at ``since`` or later
    (the idea's ``started_at``): an older one of the same title is not it."""
    try:
        from backend.web.core import placement_apply

        return placement_apply.start_outcome(task, live, since)
    except ImportError:
        return ""


def _gate_waiting(title: str) -> bool:
    try:
        from backend.web.core import launch_gate

        return launch_gate.waiting(title) is not None
    except Exception:  # noqa: BLE001
        return False


def running_count(
    ideas: List[dict], rows: Dict[str, dict], gate_waiting, now: float
) -> int:
    """Started ideas whose session is still busy (working, asking, at a
    limit), just started, or still waiting in the launch gate. A session
    that finished its turn and sits idle does not hold the next idea back."""
    n = 0
    for i in ideas:
        if i.get("status") != "started":
            continue
        title = i.get("session") or ""
        if now - float(i.get("started_at") or 0) < START_GRACE_S:
            n += 1
        elif title and str((rows.get(title) or {}).get("activity")) in BUSY_ACTIVITIES:
            n += 1
        elif title and gate_waiting(title):
            n += 1
    return n


def _any_limited(rows: Dict[str, dict]) -> bool:
    return any(str(r.get("activity")) == "limit" for r in rows.values())


def limited_split(rows: Dict[str, dict]) -> Tuple[bool, List[str]]:
    """Sessions stopped at a usage limit → ``(one is not on a Claude
    account, [Claude account ids with one])``. A Claude session's account is
    its row's ``profile_effective`` (``""`` = the own login,
    :data:`_OWN_LOGIN`). A row that doesn't say its agent counts as "not on
    a Claude account": it holds every idea, as before pools."""
    other = False
    ids: List[str] = []
    for r in rows.values():
        if str(r.get("activity")) != "limit":
            continue
        if str(r.get("provider") or "") != GATE_AGENT:
            other = True
            continue
        pid = str(r.get("profile_effective") or "") or _OWN_LOGIN
        if pid not in ids:
            ids.append(pid)
    return other, ids


def _where() -> Tuple[bool, str]:
    try:
        from backend.web.core import template_schedule as ts

        here = ts.automation_here()
        return here, "" if here else ts.automation_elsewhere()
    except Exception:  # noqa: BLE001
        return True, ""


def inputs_now(now: Optional[float] = None) -> dict:
    """Everything :func:`plan_tick` reads, from the running server. Blocking
    (the store, the capacity probe): call off the loop."""
    now = time.time() if now is None else now
    with _LOCK:
        doc = _load()
    rows = _rows()
    here, elsewhere = _where()
    usage = _usage_now()
    if isinstance(usage, dict) and isinstance(usage.get("accounts"), list):
        limited, limited_accounts = limited_split(rows)
    else:
        limited, limited_accounts = _any_limited(rows), []
    return {
        "ideas": doc["ideas"],
        "settings": doc["settings"],
        "usage": usage,
        "capacity": _capacity_now(),
        "running": running_count(doc["ideas"], rows, _gate_waiting, now),
        "limited": limited,
        "limited_accounts": limited_accounts,
        "here": here,
        "elsewhere": elsewhere,
        "now": now,
    }


def decide(inp: dict) -> Tuple[Optional[str], str]:
    return plan_tick(
        inp["ideas"],
        inp["usage"],
        inp["capacity"],
        inp["running"],
        inp["limited"],
        inp["settings"],
        inp["now"],
        here=inp["here"],
        elsewhere=inp["elsewhere"],
        limited_accounts=inp.get("limited_accounts") or (),
    )


def status_now() -> dict:
    """``{"status_line", "ready", "rule", "usage": {five_hour, weekly}}`` for
    the window's head: the picker's own reason, worded for a person. With a
    pool, ``usage`` is the pool's figure (:func:`pool_figure`, for display)
    and also carries ``pool: {counted, unknown, out, unfree, back_at}`` and,
    when ideas start on a pool account, ``launch: {id, label, five_hour,
    weekly}``: that account's own reading, the one the decision reads."""
    inp = inputs_now()
    pick, reason = decide(inp)
    usage = inp["usage"] if isinstance(inp["usage"], dict) else {}
    fig = None
    if isinstance(usage.get("accounts"), list):
        fig = pool_figure(
            usage["accounts"], inp["now"], inp.get("limited_accounts") or ()
        )
        usage = fig
    if pick:
        reason = "Ready: the next idea starts within a minute."
    out_usage = {
        "five_hour": _pct(usage.get("session")),
        "weekly": _pct(usage.get("weekly")),
    }
    if fig is not None:
        out_usage["pool"] = {
            k: fig[k] for k in ("counted", "unknown", "out", "unfree", "back_at")
        }
        launch = launch_account(inp["usage"])
        if launch is not None:
            r = launch.get("reading") if isinstance(launch.get("reading"), dict) else {}
            at = _float(r.get("fetched_at"))
            if at is None or inp["now"] - at >= READING_KEEP_S:
                r = {}  # too old to count, as pool_figure reads it
            out_usage["launch"] = {
                "id": str(launch.get("id") or ""),
                "label": str(launch.get("label") or launch.get("id") or ""),
                "five_hour": _pct(r.get("session")),
                "weekly": _pct(r.get("weekly")),
            }
    return {
        "status_line": reason,
        "ready": bool(pick),
        "rule": idle_line(inp["settings"]),
        "running": inp["running"],
        "usage": out_usage,
    }


# --------------------------------------------------------------------------- #
# Reconcile: a started idea whose session is gone is done
# --------------------------------------------------------------------------- #
def reconcile(
    live: Optional[set],
    gate_waiting=_gate_waiting,
    now: Optional[float] = None,
) -> List[str]:
    """Mark done every started idea whose session no longer exists (closed or
    deleted), once its start grace is over and it is not waiting in the
    launch gate. A claim that never got a session (a crash mid-start) goes
    back in line, unless its start was sent on its way and may run (placement
    knows: core.placement_apply.start_outcome): then it gets that session,
    or waits until it is known. Idempotent; ``live`` None (engine
    unreadable) does nothing. → the ids changed."""
    if live is None:
        return []
    now = time.time() if now is None else now
    changed: List[str] = []
    with _LOCK:
        doc = _load()
        for idea in doc["ideas"]:
            if idea["status"] != "started":
                continue
            if now - idea["started_at"] < START_GRACE_S:
                continue
            title = idea["session"]
            if not title:
                # A claim that never got its answer (a restart mid-start).
                # Its start may still run, there or here: placement's record
                # of it says so, and it is never started a second time.
                found = _start_outcome(
                    idea.get("trying") or "", live, float(idea["started_at"] or 0)
                )
                if found is None:
                    continue  # not known yet: its device has not answered
                if found:
                    idea["session"] = found
                    changed.append(idea["id"])
                    continue
                idea.update(status="waiting", started_at=0.0)
                changed.append(idea["id"])
                continue
            if title in live or gate_waiting(title) or _placed_unknown(title):
                continue
            idea["status"] = "done"
            idea["ended_at"] = now
            if not idea["note"]:
                idea["note"] = "Session %s closed." % title
            changed.append(idea["id"])
        if changed:
            _save(doc)
    if changed:
        _emit("done", ids=changed)
    return changed


# --------------------------------------------------------------------------- #
# Starting an idea
# --------------------------------------------------------------------------- #
def _claim(idea_id: str, now: float) -> dict:
    """Waiting → started (no session yet), under the lock: two starts of one
    idea can't both pass. Raises NotFound / IdeaError."""

    def fn(idea: dict, _doc: dict) -> None:
        if idea["status"] != "waiting":
            raise IdeaError("this idea is %s, not waiting" % idea["status"])
        idea.update(status="started", session="", started_at=now, note="", trying="")

    return _edit(idea_id, fn)


def _release(idea_id: str, err: str, auto: bool, now: float) -> None:
    def fn(idea: dict, _doc: dict) -> None:
        idea.update(status="waiting", session="", started_at=0.0)
        idea["note"] = "Couldn't start: %s" % err
        if auto:
            idea["tried_at"] = now

    try:
        _edit(idea_id, fn)
    except NotFound:
        pass
    _emit("edited", id=idea_id)


def _note_trying(idea_id: str, title: str) -> None:
    def fn(idea: dict, _doc: dict) -> None:
        idea["trying"] = title

    _edit(idea_id, fn)


def _set_session(idea_id: str, title: str, auto: bool = False) -> dict:
    def fn(idea: dict, _doc: dict) -> None:
        idea["session"] = title

    out = _edit(idea_id, fn)
    # An idea that started by itself says so, with its words: the bell's
    # "Started from Ideas: …" row (no toast, SPEC §8.4.3).
    extra = {"auto": True, "text": str(out.get("text") or "")} if auto else {}
    _emit("started", id=idea_id, session=title, **extra)
    return out


def _title_base(text: str) -> str:
    try:
        from backend.web.core import session_create

        base = session_create.title_from_prompt(text)
    except Exception:  # noqa: BLE001
        base = ""
    if not base:
        base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40].strip("-")
    return base or "idea"


def _place(idea: dict) -> dict:
    """Where it runs: the idea's folder, else a guess from its text
    (core.repo_guess), else General."""
    if idea.get("repo"):
        return {"repo_path": idea["repo"]}
    try:
        from backend.web.core import repo_guess

        g = repo_guess.guess_now(idea["text"])
    except Exception:  # noqa: BLE001
        g = {}
    if g.get("kind") == "repo" and g.get("path"):
        return {"repo_path": g["path"]}
    return {"general": True}


def _free_title(base: str) -> str:
    try:
        from backend.web.core import session_create

        return session_create.free_title(base)
    except Exception:  # noqa: BLE001
        return base


async def _default_create(payload: dict, auto: bool) -> Tuple[int, dict]:
    from backend.web.core import session_create

    if auto:
        return await session_create.create_result(payload, auto="schedule")
    return await session_create.create_result(payload)


async def start_idea(
    idea_id: str,
    *,
    auto: bool = False,
    create=None,
    now: Optional[float] = None,
    route: Optional[str] = None,
) -> Tuple[int, dict]:
    """Start ``idea_id`` as a session (the picker: ``auto=True``, through the
    launch gate like a scheduled start; a person's Start now: not queued) on
    its route, or on ``route`` for this start only (Start ▾ › another route;
    "none" = Just the agent).
    → ``(status, {"idea", "session"} | {"error"})``."""
    now = time.time() if now is None else now
    if route is not None and not isinstance(route, str):
        return 400, {"error": "route must be a route's id"}
    create = create or _default_create
    try:
        idea = await asyncio.to_thread(_claim, idea_id, now)
    except NotFound:
        return 404, {"error": "no such idea: %s" % idea_id}
    except IdeaError as err:
        return 409, {"error": str(err)}
    _emit("started", id=idea_id)
    try:
        place = await asyncio.to_thread(_place, idea)
        base = _title_base(idea["text"])
        status, body = 0, {}
        for _ in range(3):
            title = await asyncio.to_thread(_free_title, base)
            payload = dict(place, title=title, prompt=PREAMBLE + "\n\n" + idea["text"])
            # The one start path's event says it came from Ideas (SPEC §8.5).
            payload["from"] = "idea"
            plan = _norm_route(idea.get("route") if route is None else route)
            if plan:
                payload["plan"] = plan
            await asyncio.to_thread(_note_trying, idea_id, title)
            status, body = await create(payload, auto)
            if status != 409 or "exists" not in str(body.get("error") or ""):
                break
    except Exception as err:  # noqa: BLE001 — never leave a claim dangling
        status, body = 500, {"error": str(err)}
    if 200 <= status < 300 and body.get("title"):
        out = await asyncio.to_thread(_set_session, idea_id, str(body["title"]), auto)
        return 202, {"idea": out, "session": out["session"], "create": body}
    err = str(body.get("error") or "couldn't start (%s)" % status)
    await asyncio.to_thread(_release, idea_id, err, auto, now)
    return (status if status >= 400 else 409), {"error": err}


# --------------------------------------------------------------------------- #
# The loop
# --------------------------------------------------------------------------- #
_LAST: Dict[str, Any] = {"reason": "", "at": 0.0}


async def tick(now: Optional[float] = None) -> Optional[str]:
    """One pass: reconcile, decide, start at most one idea. → the id started."""
    await asyncio.to_thread(reconcile, _live_titles())
    inp = await asyncio.to_thread(inputs_now, now)
    pick, reason = decide(inp)
    _LAST.update(reason=reason, at=inp["now"])
    if not pick:
        return None
    status, body = await start_idea(pick, auto=True)
    _log(
        "idea backlog: start %s -> %s %s",
        pick,
        status,
        body.get("session") or body.get("error"),
    )
    return pick if 200 <= status < 300 else None


def _log(fmt: str, *args) -> None:
    try:
        from backend import log

        if log.InfoLog is not None:
            log.InfoLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


async def run_loop() -> None:
    """Forever: :func:`tick` every :data:`TICK_SECONDS` (the server's lifespan
    starts it; off under pytest)."""
    while True:
        try:
            await tick()
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 — one bad pass never stops it
            _log("idea backlog tick failed: %s", err)
        await asyncio.sleep(TICK_SECONDS)
