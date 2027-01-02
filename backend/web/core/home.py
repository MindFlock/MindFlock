"""Home: one thread of everything the person typed, where each part went and
what came of it (HOME-DESIGN.md, layout A; docs/web-api.md "Home").

The thread is kept in ``home.json`` in the config folder::

    {"v": 1,
     "host": {"computer", "label", "epoch", "moved_to", "read_only"},
     "entries": [entry, … oldest first],
     "copy_at": seconds | null,
     "hours": {computer key: {"YYYY-MM-DD": hours on}},
     "first_open": {computer key: seconds}}

An entry is ``{id, at, from, text, mode, here, files, legs, reply, kept}``.
A leg points at today's Dispatch batch and piece ids (``batch``,
``piece``, ``sent_by``), so the router and Dispatch stay the one way text
is sent; the leg keeps a copy of the piece's state, so it outlives
Dispatch's 50-batch history. Entries are kept 30 days and only appended to
(a leg's state and an entry's reply change in place, never its text).

What a leg's session is doing now (``session_state``, ``line``,
``asking``) is never stored: :func:`view_entry` reads it from the live
session rows when the thread is read.

``home_pending.json`` holds the entries this computer sent while the home
computer was off (``kept: "waiting"``), until the home computer merges them
(:func:`merge`): in time order, by id, so the same send is written once.
A move raises the epoch (:func:`move_to`); a home computer that sees a newer
epoch hands its entries over and turns read-only.

This module holds no HTTP and calls no Dispatch route: ``routes/home.py``
translates and sends. Everything here is plain data in, plain data out, so
the tests drive it without a server.
"""

from __future__ import annotations

import os
import re
import secrets
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

#: The thread's file and the file of sends waiting for the home computer.
FILE_NAME = "home.json"
PENDING_NAME = "home_pending.json"
#: How long an entry is kept.
KEEP_S = 30 * 86400
#: Never more entries than this, whatever their age (a runaway sender).
ENTRIES_MAX = 20000
#: Longest text an entry keeps (Dispatch's own cap is lower; this is a guard).
TEXT_MAX = 100_000
#: Page size of ``GET /api/home`` by default and at most.
PAGE_DEFAULT = 100
PAGE_MAX = 300
#: Days of on-hours kept to choose the home computer.
HOURS_DAYS = 7
#: The ways in an entry may come from.
VIAS = ("home", "quick", "new", "phone")
MODES = ("auto", "new", "ask")
#: Leg kinds: Dispatch's place kinds, and ``home`` (Home's agent answers).
LEG_KINDS = ("session", "new", "idea", "schedule", "ticket", "remind", "home")
#: Piece states after which nothing about the leg's sending changes.
SETTLED = ("sent", "failed", "undone")
#: The acts Home's agent may only ask for; a person's press does them.
CONFIRM_ACTS = ("close", "delete", "merge", "push")
REPLY_STATES = ("waiting", "waking", "answering", "done", "off", "failed")
#: Rows a reply's table keeps, and cells per row.
ROWS_MAX = 60
CELLS_MAX = 12

_LOCK = threading.RLock()
_ID_RE = re.compile(r"^h[0-9a-f]{12}$")


class HomeError(Exception):
    """A request Home refuses; ``status`` is the HTTP answer."""

    def __init__(self, msg: str, status: int = 409) -> None:
        super().__init__(msg)
        self.status = status


# --------------------------------------------------------------------------- #
# Files
# --------------------------------------------------------------------------- #
def store_path() -> str:
    env = os.environ.get("MINDFLOCK_HOME_FILE")
    if env:
        return guard(env, "home thread")
    return guard(os.path.join(GetConfigDir(), FILE_NAME), "home thread")


def pending_path() -> str:
    return os.path.join(os.path.dirname(store_path()), PENDING_NAME)


def _blank() -> dict:
    return {
        "v": 1,
        "host": {
            "computer": "",
            "label": "",
            "epoch": 0,
            "moved_to": None,
            "read_only": False,
        },
        "entries": [],
        "copy_at": None,
        "hours": {},
        "first_open": {},
    }


def _load() -> dict:
    data = read_json(store_path(), {}, expect=dict)
    out = _blank()
    host = data.get("host") if isinstance(data.get("host"), dict) else {}
    out["host"].update({k: host[k] for k in out["host"] if k in host})
    try:
        out["host"]["epoch"] = max(0, int(out["host"]["epoch"] or 0))
    except (TypeError, ValueError):
        out["host"]["epoch"] = 0
    out["entries"] = [
        e
        for e in (data.get("entries") or [])
        if isinstance(e, dict) and _ID_RE.match(str(e.get("id") or ""))
    ]
    if isinstance(data.get("copy_at"), (int, float)):
        out["copy_at"] = float(data["copy_at"])
    if isinstance(data.get("hours"), dict):
        out["hours"] = data["hours"]
    if isinstance(data.get("first_open"), dict):
        out["first_open"] = data["first_open"]
    return out


def _save(data: dict) -> None:
    atomic_write_json(store_path(), data, prefix=".home.")


def _trim(entries: List[dict], now: float) -> Tuple[List[dict], List[str]]:
    """Entries younger than :data:`KEEP_S` (a ``kept`` one always stays),
    at most :data:`ENTRIES_MAX` → ``(kept, ids gone)``."""
    cut = now - KEEP_S
    keep = [e for e in entries if e.get("kept") or float(e.get("at") or 0) >= cut]
    if len(keep) > ENTRIES_MAX:
        keep = keep[-ENTRIES_MAX:]
    ids = {e["id"] for e in keep}
    return keep, [e["id"] for e in entries if e["id"] not in ids]


def new_id() -> str:
    return "h" + secrets.token_hex(6)


# --------------------------------------------------------------------------- #
# Entries
# --------------------------------------------------------------------------- #
def make_entry(
    text: str,
    *,
    mode: str = "auto",
    here: Optional[str] = None,
    files: Optional[list] = None,
    via: str = "home",
    computer: str = "",
    now: Optional[float] = None,
) -> dict:
    """A new entry, not kept yet (no legs)."""
    return {
        "id": new_id(),
        "at": time.time() if now is None else float(now),
        "from": {
            "computer": str(computer or ""),
            "via": via if via in VIAS else "home",
        },
        "text": str(text or "")[:TEXT_MAX],
        "mode": mode if mode in MODES else "auto",
        "here": (str(here) if here else None),
        "files": clean_files(files),
        "legs": [],
        "reply": None,
        "kept": None,
    }


def clean_files(raw) -> list:
    out = []
    for f in raw or []:
        if isinstance(f, dict) and (f.get("path") or f.get("name")):
            out.append(
                {
                    "name": str(f.get("name") or os.path.basename(str(f.get("path")))),
                    "path": str(f.get("path") or ""),
                }
            )
        elif isinstance(f, str) and f:
            out.append({"name": os.path.basename(f), "path": f})
    return out[:20]


def add(entry: dict, now: Optional[float] = None) -> dict:
    """Keep a new entry at the end of the thread → the entry."""
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        data["entries"].append(entry)
        data["entries"], _gone = _trim(data["entries"], now)
        _save(data)
    return entry


def entries(
    before: Optional[str] = None, limit: int = PAGE_DEFAULT
) -> Tuple[list, bool]:
    """``(entries oldest first, more)``: the newest ``limit`` entries, or
    the ``limit`` before the entry ``before``."""
    limit = max(1, min(PAGE_MAX, int(limit or PAGE_DEFAULT)))
    with _LOCK:
        got = _load()["entries"]
    if before:
        idx = next((i for i, e in enumerate(got) if e["id"] == before), None)
        got = got[:idx] if idx is not None else got
    return got[-limit:], len(got) > limit


def all_entries() -> list:
    with _LOCK:
        return _load()["entries"]


def get(entry_id: str) -> dict:
    with _LOCK:
        for e in _load()["entries"]:
            if e["id"] == entry_id:
                return e
    raise HomeError("No such entry in Home: %s" % entry_id, status=404)


def change(entry_id: str, fn: Callable[[dict], None]) -> dict:
    """Apply ``fn(entry)`` under the lock and keep it → the entry. ``fn``
    raises :class:`HomeError` to refuse (nothing written)."""
    with _LOCK:
        data = _load()
        entry = next((e for e in data["entries"] if e["id"] == entry_id), None)
        if entry is None:
            raise HomeError("No such entry in Home: %s" % entry_id, status=404)
        fn(entry)
        _save(data)
        return entry


def clear_files() -> None:
    """Forget the thread (tests; Settings › Home › Clear)."""
    with _LOCK:
        for p in (store_path(), pending_path()):
            try:
                os.remove(p)
            except FileNotFoundError:
                pass


def rename_session(old: str, new: str) -> int:
    """A renamed session keeps its legs (core.rename_stores) → legs changed."""
    if not old or not new or old == new:
        return 0

    def walk(items: List[dict]) -> int:
        n = 0
        for e in items:
            for leg in e.get("legs") or []:
                if leg.get("session") == old:
                    leg["session"] = new
                    n += 1
                for place in [leg.get("to") or {}] + [
                    c.get("to") or {} for c in leg.get("choices") or []
                ]:
                    if place.get("title") == old:
                        place["title"] = new
        return n

    with _LOCK:
        data = _load()
        n = walk(data["entries"])
        if n:
            _save(data)
        waiting = _load_pending()
        m = walk(waiting)
        if m:
            atomic_write_json(
                pending_path(), {"entries": waiting}, prefix=".home_pending."
            )
    return n + m


# --------------------------------------------------------------------------- #
# Legs from Dispatch pieces
# --------------------------------------------------------------------------- #
def _split_title(title: str) -> Tuple[str, str]:
    """``("mac-mini", "x")`` for ``"mac-mini::x"``, ``("", "x")`` for ``"x"``."""
    if "::" in title:
        dev, name = title.split("::", 1)
        return dev, name
    return "", title


def where_of(
    to: Optional[dict],
    result: Optional[dict],
    me: dict,
    label_of: Callable[[str], str],
) -> Tuple[Optional[str], str, bool]:
    """``(session, computer name, this computer)`` of a place. ``me`` is
    ``{"key", "label"}`` of this computer; ``label_of(key)`` names another."""
    to = to or {}
    result = result or {}
    title = str(result.get("session") or to.get("title") or "")
    dev, name = _split_title(title)
    if not dev and to.get("device") and to.get("device") != me.get("key"):
        dev = str(to["device"])
    if dev and dev != me.get("key"):
        label = str(to.get("device_label") or "") or label_of(dev) or dev
        return (name or None), label, False
    return (name or None), str(me.get("label") or me.get("key") or ""), True


def _shown_computer(name: str) -> str:
    """A computer's name as the page shows it (lib/hostName shortHost): no
    ".local" (the desktop walk: a Needs you card offered "A new session ·
    laptop.local" where Home said "on laptop")."""
    return re.sub(r"\.local$", "", str(name or ""), flags=re.I)


def _choice_label(place: dict, me: dict, label_of) -> str:
    kind = place.get("kind")
    if kind == "session":
        session, computer, _here = where_of(place, None, me, label_of)
        return "%s · %s" % (session or "", _shown_computer(computer))
    if kind == "new":
        _s, computer, _here = where_of(place, None, me, label_of)
        return "A new session · %s" % _shown_computer(computer)
    from backend.web.core import prompt_router as _pr

    words = _pr.place_words(place)
    return words[:1].upper() + words[1:]


def leg_from_piece(
    piece: dict,
    batch_id: str,
    sent_by: str,
    me: dict,
    label_of: Callable[[str], str],
    leg_id: str = "",
) -> dict:
    """A leg for one Dispatch piece as ``view_batch`` gives it."""
    to = piece.get("to") or None
    choices = [c for c in (piece.get("choices") or []) if isinstance(c, dict)]
    kind = (to or (choices[0] if choices else {})).get("kind") or "session"
    session, computer, here = where_of(to, piece.get("result"), me, label_of)
    if to is None:
        session = None
    leg = {
        "id": leg_id or ("l" + str(piece.get("id") or "1").lstrip("p")),
        "text": str(piece.get("text") or piece.get("quote") or ""),
        "kind": kind if kind in LEG_KINDS else "session",
        "session": session,
        "computer": computer,
        "this_computer": here,
        "batch": batch_id,
        "piece": str(piece.get("id") or ""),
        "sent_by": sent_by,
        "to": to,
    }
    refresh_leg(leg, piece, me, label_of)
    leg["choices"] = [
        {"label": _choice_label(c, me, label_of), "to": c} for c in choices
    ]
    return leg


def refresh_leg(leg: dict, piece: dict, me: dict, label_of) -> bool:
    """Bring a leg up to its piece's current state → whether it changed."""
    before = (
        leg.get("state"),
        leg.get("session"),
        leg.get("computer"),
        leg.get("error"),
        (leg.get("undo") or {}).get("words"),
        len(leg.get("choices") or []),
        bool(leg.get("waking")),
    )
    to = piece.get("to") or None
    leg["state"] = str(piece.get("state") or "")
    # Words waiting for a sleeping session that wakes for them.
    leg["waking"] = leg["state"] == "queued" and bool(
        (piece.get("result") or {}).get("waking")
    )
    leg["to"] = to
    if to is not None:
        session, computer, here = where_of(to, piece.get("result"), me, label_of)
        kind = to.get("kind")
        if kind in LEG_KINDS:
            leg["kind"] = kind
        leg["session"] = session if kind in ("session", "new", "ticket") else None
        leg["computer"] = computer
        leg["this_computer"] = here
    leg["why"] = str(piece.get("why") or "")
    leg["named"] = piece.get("how") in ("named", "cue", "mention", "at")
    leg["undo"] = piece.get("undo") or {"can": False, "words": ""}
    leg["error"] = piece.get("error") or None
    if leg["state"] == "waiting" and piece.get("goes_at"):
        leg["goes_at"] = float(piece["goes_at"])
    else:
        leg.pop("goes_at", None)
    leg.pop("seconds_left", None)
    if leg["state"] != "held":
        leg["choices"] = []
    elif piece.get("choices") is not None:
        leg["choices"] = [
            {"label": _choice_label(c, me, label_of), "to": c}
            for c in piece.get("choices") or []
            if isinstance(c, dict)
        ]
    after = (
        leg.get("state"),
        leg.get("session"),
        leg.get("computer"),
        leg.get("error"),
        (leg.get("undo") or {}).get("words"),
        len(leg.get("choices") or []),
        bool(leg.get("waking")),
    )
    return before != after


def home_leg(text: str, me: dict, leg_id: str = "l1") -> dict:
    """A leg Home's agent answers (no batch)."""
    return {
        "id": leg_id,
        "text": str(text or ""),
        "kind": "home",
        "session": None,
        "computer": str(me.get("label") or me.get("key") or ""),
        "this_computer": True,
        "batch": None,
        "piece": None,
        "sent_by": str(me.get("label") or me.get("key") or ""),
        "to": None,
        "state": "sent",
        "why": "",
        "named": False,
        "undo": {"can": False, "words": ""},
        "error": None,
        "choices": [],
    }


def refresh_entries(
    batches: Dict[str, dict],
    me: dict,
    label_of,
    since: Optional[float] = None,
) -> List[str]:
    """Bring every leg whose batch is in ``batches`` (``{id: view_batch}``)
    up to date and keep the changes → ids of the entries that changed."""
    changed: List[str] = []
    with _LOCK:
        data = _load()
        for e in data["entries"]:
            if since is not None and float(e.get("at") or 0) < since:
                continue
            hit = False
            for leg in e.get("legs") or []:
                b = batches.get(str(leg.get("batch") or ""))
                if not b:
                    continue
                piece = next(
                    (
                        p
                        for p in b.get("pieces") or []
                        if p.get("id") == leg.get("piece")
                    ),
                    None,
                )
                if piece is not None and refresh_leg(leg, piece, me, label_of):
                    hit = True
            if hit:
                changed.append(e["id"])
        if changed:
            _save(data)
    return changed


# --------------------------------------------------------------------------- #
# The view: what the page reads
# --------------------------------------------------------------------------- #
def session_state(row: Optional[dict], closed: bool = False) -> Optional[str]:
    """The leg's chip from a session row (``GET /api/instances``). Finished
    work waiting on the person's check (the row's ``ready_to_check``, an open
    check card) is ``done`` — "Ready to check", never a bare "idle" or
    "asleep" (newcomer walk, N4)."""
    if row is None:
        return "closed" if closed else None
    act = str(row.get("activity") or "")
    if row.get("asking") or act == "clarify":
        return "asks"
    if act in ("working", "limit"):
        return "working"
    if row.get("ready_to_check") and act != "offline":
        return "done"
    if row.get("sleeping"):
        return "asleep"
    if act == "offline":
        return "closed"
    if act == "idle":
        return "idle"
    return None


def _row_title(leg: dict, me: dict, keys_by_label: Dict[str, str]) -> str:
    session = str(leg.get("session") or "")
    if not session:
        return ""
    if leg.get("this_computer"):
        return session
    key = keys_by_label.get(str(leg.get("computer") or ""), leg.get("computer") or "")
    return "%s::%s" % (key, session)


def roll_up(entry: dict) -> str:
    """``needs_you`` · ``working`` · ``done`` · ``failed`` (a viewed entry)."""
    legs = entry.get("legs") or []
    reply = entry.get("reply") or {}
    conf = reply.get("confirm") or {}
    if conf.get("state") == "asked":
        return "needs_you"
    if any(l.get("state") == "held" or l.get("asking") for l in legs):
        return "needs_you"
    if legs and all(l.get("state") == "failed" for l in legs):
        return "failed"
    if reply.get("state") in ("waiting", "waking", "answering"):
        return "working"
    for l in legs:
        if l.get("state") in (
            "waiting",
            "later",
            "sending",
            "queued",
            "undoing",
            "stopping",
        ):
            return "working"
        if l.get("session_state") == "working":
            return "working"
    return "done"


def view_entry(
    entry: dict,
    rows: Dict[str, dict],
    me: dict,
    keys_by_label: Optional[Dict[str, str]] = None,
    closed: Iterable[str] = (),
    now: Optional[float] = None,
) -> dict:
    """The entry as the API answers it: each leg with what its session is
    doing now, ``this_computer`` from where it is read, and the roll-up."""
    now = time.time() if now is None else now
    keys_by_label = keys_by_label or {}
    closed = set(closed)
    out = dict(entry)
    fr = dict(entry.get("from") or {})
    fr["this_computer"] = bool(fr.get("computer")) and fr.get("computer") in (
        me.get("label"),
        me.get("key"),
    )
    out["from"] = fr
    legs = []
    for leg in entry.get("legs") or []:
        v = {k: val for k, val in leg.items() if k not in ("to", "goes_at")}
        v["this_computer"] = (leg.get("computer") or "") in (
            me.get("label"),
            me.get("key"),
        )
        title = _row_title(leg, me, keys_by_label)
        row = rows.get(title) if title else None
        if leg.get("state") in ("sent", "queued") or leg.get("kind") == "new":
            v["session_state"] = (
                session_state(row, closed=title in closed) if title else None
            )
            if leg.get("waking") and v["session_state"] in ("idle", "closed"):
                # A woken CLI reads idle before its words are typed (40 s
                # with a real claude): never "Idle" while they wait.
                v["session_state"] = None
            v["line"] = (row or {}).get("last_say") or None
            v["asking"] = (row or {}).get("asking") or None
        else:
            v["session_state"] = None
            v["line"] = None
            v["asking"] = None
        if leg.get("state") == "waiting" and leg.get("goes_at"):
            v["seconds_left"] = max(0.0, round(float(leg["goes_at"]) - now, 1))
        legs.append(v)
    out["legs"] = legs
    out["state"] = roll_up(out)
    return out


# --------------------------------------------------------------------------- #
# Home's agent: replies and the confirm card
# --------------------------------------------------------------------------- #
def set_reply_state(entry_id: str, state: str, text: Optional[str] = None) -> dict:
    if state not in REPLY_STATES:
        raise ValueError(state)

    def fn(e):
        r = dict(e.get("reply") or {"text": "", "rows": None, "confirm": None})
        r["state"] = state
        r.setdefault("at", None)
        if text is not None:
            r["text"] = text
        e["reply"] = r

    return change(entry_id, fn)


def _clean_rows(rows) -> Optional[list]:
    if rows is None:
        return None
    if not isinstance(rows, list):
        raise HomeError("rows must be a list of rows", status=400)
    out = []
    for r in rows[:ROWS_MAX]:
        if not isinstance(r, list):
            raise HomeError("each row must be a list of cells", status=400)
        out.append([str(c) if c is not None else "" for c in r[:CELLS_MAX]])
    return out or None


def _clean_confirm(raw) -> Optional[dict]:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise HomeError("confirm must be {act, targets, words}", status=400)
    act = str(raw.get("act") or "")
    if act not in CONFIRM_ACTS:
        raise HomeError("confirm.act must be one of %s" % ", ".join(CONFIRM_ACTS), 400)
    targets = []
    for t in raw.get("targets") or []:
        if isinstance(t, str) and t:
            dev, name = _split_title(t)
            targets.append({"session": name, "computer": dev or ""})
        elif isinstance(t, dict) and t.get("session"):
            targets.append(
                {"session": str(t["session"]), "computer": str(t.get("computer") or "")}
            )
    if not targets:
        raise HomeError("confirm.targets names no session", status=400)
    words = " ".join(str(raw.get("words") or "").split())
    if not words:
        n = len(targets)
        words = "%s %s?" % (
            act.capitalize(),
            targets[0]["session"] if n == 1 else "%d sessions" % n,
        )
    return {
        "id": "c" + secrets.token_hex(5),
        "act": act,
        "targets": targets[:50],
        "words": words,
        "state": "asked",
        "results": None,
    }


def reply(
    entry_id: str,
    text: str,
    rows=None,
    confirm=None,
    now: Optional[float] = None,
) -> dict:
    """Home's agent answers an entry (``home_reply``) → the entry. A new
    answer replaces the last (the agent may write it in steps); a confirm it
    asked and the person already pressed stays as pressed."""
    now = time.time() if now is None else now
    rows = _clean_rows(rows)
    conf = _clean_confirm(confirm)

    def fn(e):
        if not any(l.get("kind") == "home" for l in e.get("legs") or []):
            raise HomeError("That entry did not ask Home's agent anything.", 409)
        old = e.get("reply") or {}
        r = {
            "state": "done",
            "at": now,
            "text": str(text or "")[:TEXT_MAX],
            "rows": rows,
            "confirm": old.get("confirm"),
        }
        if conf is not None:
            prev = old.get("confirm") or {}
            if prev.get("state") in ("doing", "done"):
                raise HomeError("The person already answered this entry's question.")
            r["confirm"] = conf
        e["reply"] = r

    return change(entry_id, fn)


def press_confirm(
    entry_id: str, confirm_id: str, yes: bool
) -> Tuple[dict, Optional[dict]]:
    """The person pressed the confirm card → ``(entry, confirm to carry
    out or None)``. Only an ``asked`` card turns: a second press is refused,
    so an act is never done twice."""
    out: Dict[str, Optional[dict]] = {"do": None}

    def fn(e):
        conf = (e.get("reply") or {}).get("confirm") or {}
        if conf.get("id") != confirm_id:
            raise HomeError("That question is not in this entry any more.", 404)
        if conf.get("state") != "asked":
            raise HomeError("That was already answered.")
        conf["state"] = "doing" if yes else "declined"
        if yes:
            out["do"] = dict(conf)

    return change(entry_id, fn), out["do"]


def finish_confirm(entry_id: str, confirm_id: str, results: List[dict]) -> dict:
    def fn(e):
        conf = (e.get("reply") or {}).get("confirm") or {}
        if conf.get("id") != confirm_id:
            return
        conf["results"] = results
        conf["state"] = "done" if all(r.get("ok") for r in results) else "failed"

    return change(entry_id, fn)


# --------------------------------------------------------------------------- #
# The home computer
# --------------------------------------------------------------------------- #
def host() -> dict:
    with _LOCK:
        return dict(_load()["host"])


def set_host(computer: str, label: str, epoch: Optional[int] = None) -> dict:
    with _LOCK:
        data = _load()
        h = data["host"]
        h["computer"], h["label"] = str(computer), str(label or computer)
        if epoch is not None:
            h["epoch"] = max(int(h.get("epoch") or 0), int(epoch))
        h["read_only"] = False
        h["moved_to"] = None
        _save(data)
        return dict(h)


def move_to(computer: str, label: str) -> dict:
    """Home moves: the epoch goes up by one → the new host."""
    with _LOCK:
        data = _load()
        h = data["host"]
        h["epoch"] = int(h.get("epoch") or 0) + 1
        h["computer"], h["label"] = str(computer), str(label or computer)
        h["read_only"], h["moved_to"] = False, None
        _save(data)
        return dict(h)


def step_down(computer: str, label: str, epoch: int) -> dict:
    """This computer was home and saw a newer epoch: its copy is read-only."""
    with _LOCK:
        data = _load()
        h = data["host"]
        h["epoch"] = max(int(h.get("epoch") or 0), int(epoch))
        h["computer"], h["label"] = str(computer), str(label or computer)
        h["read_only"], h["moved_to"] = True, str(label or computer)
        _save(data)
        return dict(h)


def keep_copy(
    entries_in: List[dict], host_in: dict, now: Optional[float] = None
) -> None:
    """A computer that is not home keeps the home computer's thread as its
    copy, so Home opens at once and still shows something when the link
    drops: each entry home sent replaces ours by id (older ones stay until
    30 days pass). Its own waiting sends stay in ``home_pending.json``."""
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        by_id = {e["id"]: e for e in data["entries"]}
        for e in entries_in:
            if isinstance(e, dict) and _ID_RE.match(str(e.get("id"))):
                by_id[e["id"]] = e
        data["entries"], _gone = _trim(
            sorted(by_id.values(), key=lambda e: float(e.get("at") or 0)), now
        )
        h = data["host"]
        for k in ("computer", "label"):
            if host_in.get(k):
                h[k] = str(host_in[k])
        h["epoch"] = max(int(h.get("epoch") or 0), int(host_in.get("epoch") or 0))
        data["copy_at"] = now
        _save(data)


def copy_at() -> Optional[float]:
    with _LOCK:
        return _load()["copy_at"]


# --- on-hours, to choose the home computer --------------------------------- #
def note_on(keys: Iterable[str], seconds: float, now: Optional[float] = None) -> None:
    """Count ``seconds`` of being on for each computer in ``keys`` today;
    only the last :data:`HOURS_DAYS` days are kept."""
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    oldest = time.strftime("%Y-%m-%d", time.localtime(now - HOURS_DAYS * 86400))
    with _LOCK:
        data = _load()
        hours = data["hours"]
        for k in keys:
            if not k:
                continue
            per = hours.setdefault(str(k), {})
            per[day] = round(float(per.get(day) or 0) + seconds / 3600.0, 4)
            for d in [d for d in per if d <= oldest]:
                per.pop(d, None)
        _save(data)


def note_first_open(key: str, now: Optional[float] = None) -> None:
    with _LOCK:
        data = _load()
        if key and key not in data["first_open"]:
            data["first_open"][key] = time.time() if now is None else now
            _save(data)


def hours_on() -> Dict[str, float]:
    with _LOCK:
        data = _load()
    return {
        k: round(sum(float(v) for v in per.values()), 3)
        for k, per in data["hours"].items()
    }


def choose_host(
    candidates: List[str], hours: Dict[str, float], first_open: Dict[str, float]
) -> str:
    """The computer on the most hours over the last 7 days among
    ``candidates`` (computers on 1.0); a tie goes to the one where Home was
    opened first, then the name. "" when there is none."""
    if not candidates:
        return ""

    def key(k):
        return (
            -float(hours.get(k) or 0.0),
            float(first_open.get(k) or float("inf")),
            k,
        )

    return sorted(candidates, key=key)[0]


def first_open() -> Dict[str, float]:
    with _LOCK:
        return dict(_load()["first_open"])


# --------------------------------------------------------------------------- #
# Sends made while the home computer is off, and the merge
# --------------------------------------------------------------------------- #
def _load_pending() -> List[dict]:
    data = read_json(pending_path(), {}, expect=dict)
    return [
        e
        for e in (data.get("entries") or [])
        if isinstance(e, dict) and _ID_RE.match(str(e.get("id") or ""))
    ]


def pending() -> List[dict]:
    with _LOCK:
        return _load_pending()


def add_pending(entry: dict) -> dict:
    entry["kept"] = "waiting"
    with _LOCK:
        got = _load_pending()
        got.append(entry)
        atomic_write_json(pending_path(), {"entries": got}, prefix=".home_pending.")
    return entry


def change_pending(entry_id: str, fn) -> Optional[dict]:
    with _LOCK:
        got = _load_pending()
        e = next((x for x in got if x["id"] == entry_id), None)
        if e is None:
            return None
        fn(e)
        atomic_write_json(pending_path(), {"entries": got}, prefix=".home_pending.")
        return e


def drop_pending(ids: Iterable[str]) -> int:
    ids = set(ids)
    with _LOCK:
        got = _load_pending()
        keep = [e for e in got if e["id"] not in ids]
        if len(keep) != len(got):
            atomic_write_json(
                pending_path(), {"entries": keep}, prefix=".home_pending."
            )
        return len(got) - len(keep)


def merge(incoming: List[dict], now: Optional[float] = None) -> Tuple[int, int]:
    """On the home computer: add entries another computer kept while home
    was off → ``(merged, skipped)``. By id (one already here is skipped,
    so a send is never written twice) and in their own time order among
    themselves; each joins the thread at its own ``at`` place."""
    now = time.time() if now is None else now
    merged = skipped = 0
    with _LOCK:
        data = _load()
        have = {e["id"] for e in data["entries"]}
        add_list = []
        for e in incoming or []:
            if not isinstance(e, dict) or not _ID_RE.match(str(e.get("id") or "")):
                skipped += 1
                continue
            if e["id"] in have:
                skipped += 1
                continue
            have.add(e["id"])
            item = dict(e)
            item["kept"] = None
            for k in ("state", "dirty"):
                item.pop(k, None)
            add_list.append(item)
            merged += 1
        if add_list:
            data["entries"] = sorted(
                data["entries"] + add_list, key=lambda e: float(e.get("at") or 0)
            )
            data["entries"], _gone = _trim(data["entries"], now)
            _save(data)
    return merged, skipped


__all__ = [
    "HomeError",
    "add",
    "find",
    "refresh_pending",
    "update_legs",
    "add_pending",
    "change",
    "choose_host",
    "entries",
    "get",
    "home_leg",
    "host",
    "leg_from_piece",
    "make_entry",
    "merge",
    "move_to",
    "note_on",
    "pending",
    "press_confirm",
    "refresh_entries",
    "rename_session",
    "reply",
    "roll_up",
    "view_entry",
]


def update_legs(incoming: List[dict], sender: str) -> int:
    """On the home computer: later states of legs another computer sent
    (``sender`` = its name) → entries changed. Only that computer's own
    legs change (``sent_by``); nothing else of the entry does."""
    if not sender:
        return 0
    n = 0
    with _LOCK:
        data = _load()
        by_id = {e["id"]: e for e in data["entries"]}
        for inc in incoming or []:
            if not isinstance(inc, dict):
                continue
            e = by_id.get(str(inc.get("id") or ""))
            if e is None:
                continue
            new_legs = {
                str(l.get("id")): l
                for l in inc.get("legs") or []
                if isinstance(l, dict) and l.get("sent_by") == sender
            }
            hit = False
            for i, leg in enumerate(e.get("legs") or []):
                if leg.get("sent_by") == sender and str(leg.get("id")) in new_legs:
                    if new_legs[str(leg["id"])] != leg:
                        e["legs"][i] = new_legs[str(leg["id"])]
                        hit = True
            if hit:
                n += 1
        if n:
            _save(data)
    return n


def refresh_pending(batches: Dict[str, dict], me: dict, label_of) -> List[str]:
    """Our own sends kept for home: legs brought up to our Dispatch, a
    changed one marked ``dirty`` so its change reaches home → ids changed."""
    changed: List[str] = []
    with _LOCK:
        got = _load_pending()
        for e in got:
            hit = False
            for leg in e.get("legs") or []:
                b = batches.get(str(leg.get("batch") or ""))
                if not b:
                    continue
                piece = next(
                    (
                        p
                        for p in b.get("pieces") or []
                        if p.get("id") == leg.get("piece")
                    ),
                    None,
                )
                if piece is not None and refresh_leg(leg, piece, me, label_of):
                    hit = True
            if hit:
                e["dirty"] = True
                changed.append(e["id"])
        if changed:
            atomic_write_json(pending_path(), {"entries": got}, prefix=".home_pending.")
    return changed


def find(entry_id: str) -> Tuple[Optional[dict], str]:
    """``(entry, "thread" | "pending")``, or ``(None, "")``."""
    with _LOCK:
        for e in _load()["entries"]:
            if e["id"] == entry_id:
                return e, "thread"
        for e in _load_pending():
            if e["id"] == entry_id:
                return e, "pending"
    return None, ""
