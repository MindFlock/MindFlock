"""Projects: the store, joining sessions to projects, and the board
(PROJECTS-DESIGN.md; the shapes are PROJECTS-API.md; docs/web-api.md
"Projects").

A project is a finish line someone waits for: a few plain statements, each
true only with proof. It is kept in ``<config dir>/projects.json``
(``$MINDFLOCK_PROJECTS_FILE`` in tests) and syncs to every linked computer
through settings sync (``core.sync_stores`` registers it). Settings sync
keeps one newest-wins value per entry, so the store hands it ONE ENTRY PER
FIELD (``<pid>~name``, ``<pid>~finish``, ``<pid>~m~<lineage>`` …): two
computers editing different fields of one project at once both land, and
the newer edit of one field wins. A deleted project leaves ``gone~<pid>``,
which nothing removes: a field arriving later for it is not written, so a
deleted project stays deleted everywhere. A computer on an older version
knows nothing of the store: it neither carries nor deletes these entries.

Who belongs: a session is named by its ``lineage_id`` (never its title, so a
renamed or moved session keeps its project). It joins

* by a certain link, silently: started from the project, a worker of one of
  its sessions, the same team run, pull request or branch, a ticket the
  project links; worked out again on every read, so sessions on a computer
  that runs an older version join too;
* by the typed prompt when it starts (``on_session_created``), with the
  reason shown ("Joined because your prompt matches …").

What a person moved is never moved back: a move is stored as ``how:
"person"`` (and ``out: true`` on the project it left), and automatic
joining never touches a session a person placed. "Not one" on an offer is
kept and never offered again.

Facts decide (``core.projects_facts``), templates word
(``core.projects_words``). Recomputed on events (a turn ended, a PR's
state, a card raised or answered, a session started, moved or closed, a
sync arrived), never on a timer; each recompute that changes a project
emits ``projects.changed`` with ``{"type": "projects", "changed": [id]}``
on the app's event socket. While nobody has a project, an event costs one
cached ``stat``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import secrets
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend import log
from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, stat_sig
from backend.web.core import project_limits as L
from backend.web.core import project_rows as R
from backend.web.core import project_tickets as T
from backend.web.core import projects_facts as F
from backend.web.core import projects_words as W

FILE_NAME = "projects.json"
#: The sync store's name (``store:projects``).
STORE = "projects"
#: Caps (PROJECTS-API "Sync and size").
MAX_PROJECTS = 200
MAX_STATEMENTS = 40
MAX_MEMBERS = 400
#: The most decisions one project keeps (newest kept); none expire.
MAX_DECISIONS = 300
MAX_PEOPLE = 30
MAX_NOT_ONE = 1000
MAX_GONE = 2000
MAX_EDITS = 50
MAX_LINKS = 50
#: Seconds after an event before the board is recomputed (one per burst).
SETTLE_S = 0.5
#: The project fields that sync, each as its own entry.
FIELDS = ("name", "made", "finish", "people", "links", "limit", "tickets")
HOWS = ("certain", "prompt", "topic", "person")

_PID_RX = re.compile(r"^p-[0-9a-f]{10}$")
_SID_RX = re.compile(r"^s-[0-9a-f]{8}$")
_OID_RX = re.compile(r"^o-[0-9a-f]{10}$")
_LID_RX = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
_PR_NUM_RX = re.compile(r"/pull/(\d+)")
_GENERIC_BRANCHES = {"main", "master", "dev", "develop", "trunk", "head"}

_LOCK = threading.RLock()
_CACHE: Dict[str, object] = {"sig": None, "data": None}
_STATE: Dict[str, object] = {
    "gen": 0,
    "board": None,
    "board_key": None,
    "board_lines": None,
    "board_lines_key": None,
    "index": None,
    "index_key": None,
    "prints": {},
    "timer": None,
    "unsub": None,
}
_BUILDING = threading.local()


def _log_error(fmt: str, *args) -> None:
    if log.ErrorLog is not None:
        log.ErrorLog.Printf(fmt, *args)


class ProjectError(Exception):
    """A refused call: ``status`` and ``code`` for the route."""

    def __init__(self, msg: str, status: int = 400, code: str = "", **extra):
        super().__init__(msg)
        self.status = status
        self.code = code
        self.extra = extra


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
_PATH: Dict[str, object] = {"key": None, "path": ""}


def store_path() -> str:
    """``$MINDFLOCK_PROJECTS_FILE``, else ``<config dir>/projects.json``;
    resolved once per environment (it is asked on every card line)."""
    env = os.environ.get("MINDFLOCK_PROJECTS_FILE") or ""
    key = (env, os.environ.get("MINDFLOCK_HOME") or "", os.environ.get("HOME") or "")
    if _PATH["key"] == key:
        return str(_PATH["path"])
    path = guard(env or os.path.join(GetConfigDir(), FILE_NAME), "projects store")
    _PATH["key"], _PATH["path"] = key, path
    return path


def _blank() -> dict:
    return {
        "v": 1,
        "projects": {},
        "members": {},
        "decisions": {},
        "gone": {},
        "not_one": {},
        "seen": {},
        "reports": {},
        "routes": {},
        "looked": {},
    }


def _sig(path: str, wrote: bool = False) -> Optional[tuple]:
    """The store's signature; ``wrote``: taken just after our own write, so
    an unsettled file's bytes are not vouched for (fsutil.stat_sig)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (path,) + stat_sig(st, None if wrote else path)


def _set_aside(path: str, why: str) -> None:
    """A damaged file is moved aside and logged; the store starts empty."""
    dest = "%s.damaged-%d" % (path, int(time.time()))
    try:
        os.replace(path, dest)
    except OSError as err:
        _log_error("projects: could not set aside %s: %v", path, err)
        return
    _log_error("projects: %s was damaged (%v), set aside as %s", path, why, dest)
    try:
        atomic_write_json(path, dict(_blank(), damaged=time.time()), mode=0o600)
    except OSError as err:
        _log_error("projects: could not start a new store: %v", err)


def _norm(raw: object) -> dict:
    """The stored shape, made safe to read (unknown keys dropped, caps
    kept). Raises ValueError for a file that is not the store at all."""
    if not isinstance(raw, dict):
        raise ValueError("not an object")
    data = _blank()
    for key in (
        "projects",
        "members",
        "decisions",
        "gone",
        "not_one",
        "seen",
        "reports",
    ):
        val = raw.get(key, {})
        if not isinstance(val, dict):
            raise ValueError("%s is not an object" % key)
    if raw.get("damaged"):
        data["damaged"] = float(raw["damaged"]) if _isnum(raw["damaged"]) else 1.0
    for pid, p in (raw.get("projects") or {}).items():
        if _PID_RX.match(str(pid)) and isinstance(p, dict):
            data["projects"][pid] = _norm_project(pid, p)
    for pid, ms in (raw.get("members") or {}).items():
        if not _PID_RX.match(str(pid)) or not isinstance(ms, dict):
            continue
        clean = {}
        for lid, m in ms.items():
            if _LID_RX.match(str(lid)) and isinstance(m, dict):
                clean[lid] = _norm_member(m)
        data["members"][pid] = dict(list(clean.items())[-MAX_MEMBERS:])
    for pid, ds in (raw.get("decisions") or {}).items():
        if not _PID_RX.match(str(pid)) or not isinstance(ds, dict):
            continue
        kept = [
            (did, _norm_decision(d))
            for did, d in ds.items()
            if _DID_RX.match(str(did)) and isinstance(d, dict)
        ]
        kept.sort(key=lambda kv: kv[1]["at"])
        data["decisions"][pid] = dict(kept[-MAX_DECISIONS:])
    for key, cap in (("gone", MAX_GONE), ("not_one", MAX_NOT_ONE)):
        items = [
            (k, float(v))
            for k, v in (raw.get(key) or {}).items()
            if isinstance(k, str) and _isnum(v)
        ]
        items.sort(key=lambda kv: kv[1])
        data[key] = dict(items[-cap:])
    for key in ("seen", "reports"):
        val = raw.get(key) or {}
        data[key] = {k: v for k, v in val.items() if isinstance(k, str)}
    routes = raw.get("routes") if isinstance(raw.get("routes"), dict) else {}
    kept_routes = [
        (k, v) for k, v in routes.items() if isinstance(k, str) and isinstance(v, dict)
    ]
    kept_routes.sort(
        key=lambda kv: float(kv[1].get("at") or 0) if _isnum(kv[1].get("at")) else 0.0
    )
    data["routes"] = dict(kept_routes[-L.MAX_ROUTES :])
    looked = raw.get("looked") if isinstance(raw.get("looked"), dict) else {}
    data["looked"] = {
        k: float(v)
        for k, v in looked.items()
        if (_PID_RX.match(str(k)) or _OID_RX.match(str(k))) and _isnum(v)
    }
    for pid in data["gone"]:
        data["projects"].pop(pid, None)
        data["members"].pop(pid, None)
        data["decisions"].pop(pid, None)
    if len(data["projects"]) > MAX_PROJECTS:
        keep = sorted(
            data["projects"].values(),
            key=lambda p: float((p.get("made") or {}).get("at") or 0),
        )[-MAX_PROJECTS:]
        data["projects"] = {p["id"]: p for p in keep}
    return data


def _isnum(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


_DID_RX = re.compile(r"^d-[0-9a-f]{10}$")


def _norm_decision(d: dict) -> dict:
    """One decision kept with its project (design §5): what was said, why,
    the other options, when and by whom, and the statement it was about."""
    by = str(d.get("by") or "you")
    sid = str(d.get("statement") or "")
    return {
        "at": float(d["at"]) if _isnum(d.get("at")) else 0.0,
        "by": by if by in ("you", "default") else "you",
        "kind": W.clean(d.get("kind"), 40),
        "asked": W.clean(d.get("asked"), 300),
        "said": W.clean(d.get("said"), 160),
        "why": W.clean(d.get("why"), 1000),
        "others": [W.clean(x, 160) for x in d.get("others") or [] if x][:6],
        "statement": sid if _SID_RX.match(sid) else None,
        "session": W.clean(d.get("session"), 200),
        "undone": bool(d.get("undone")),
        "answer": W.clean(d.get("answer"), 40),
    }


def _norm_member(m: dict) -> dict:
    how = str(m.get("how") or "")
    out = {
        "how": how if how in HOWS else "certain",
        "at": float(m["at"]) if _isnum(m.get("at")) else 0.0,
    }
    if m.get("out"):
        out["out"] = True
    if m.get("why"):
        out["why"] = W.clean(m["why"], 200)
    if m.get("title"):
        out["title"] = W.clean(m["title"], 120)
    if m.get("ended") in ENDED_WORDS:
        out["ended"] = m["ended"]
        out["ended_at"] = float(m["ended_at"]) if _isnum(m.get("ended_at")) else 0.0
    return out


def _norm_statement(s: dict) -> Optional[dict]:
    if not isinstance(s, dict):
        return None
    sid = str(s.get("id") or "")
    if not _SID_RX.match(sid):
        return None
    out = {
        "id": sid,
        "text": W.clean(s.get("text"), W.STATEMENT_CHARS),
        "proof_kinds": F.valid_kinds(s.get("proof_kinds") or []),
    }
    sess = [str(x) for x in s.get("sessions") or [] if _LID_RX.match(str(x))]
    if sess:
        out["sessions"] = sess[:MAX_MEMBERS]
    if s.get("from"):
        out["from"] = W.clean(s["from"], 20)
    return out


def _norm_finish(f: object) -> dict:
    f = f if isinstance(f, dict) else {}
    stmts = [x for x in (_norm_statement(s) for s in f.get("statements") or []) if x]
    out = {
        "statements": stmts[:MAX_STATEMENTS],
        "agreed": bool(f.get("agreed")),
        "agreed_at": float(f["agreed_at"]) if _isnum(f.get("agreed_at")) else None,
        "edits": [
            {"at": float(e.get("at") or 0), "text": W.clean(e.get("text"), 300)}
            for e in (f.get("edits") or [])
            if isinstance(e, dict)
        ][-MAX_EDITS:],
    }
    pb = f.get("proposed_by")
    if isinstance(pb, dict):
        out["proposed_by"] = {
            "session": W.clean(pb.get("session"), 80) or None,
            "from": [
                x
                for x in pb.get("from") or []
                if x in ("prompt", "report", "agent", "model", "you")
            ],
        }
    return out


def _norm_project(pid: str, p: dict) -> dict:
    out = {"id": pid}
    if "name" in p:
        out["name"] = W.clean(p.get("name"), W.NAME_CHARS)
    made = p.get("made") if isinstance(p.get("made"), dict) else {}
    out["made"] = {
        "at": float(made["at"]) if _isnum(made.get("at")) else 0.0,
        "from": W.clean(made.get("from"), 20),
    }
    if made.get("prompt"):
        out["made"]["prompt"] = W.clean(made["prompt"], 2000)
    out["finish"] = _norm_finish(p.get("finish"))
    people = []
    for x in p.get("people") or []:
        if isinstance(x, dict) and W.clean(x.get("name"), 60):
            person = {"name": W.clean(x["name"], 60)}
            if x.get("role"):
                person["role"] = W.clean(x["role"], 60)
            cares = [c for c in x.get("cares") or [] if _SID_RX.match(str(c))]
            person["cares"] = cares[:MAX_STATEMENTS]
            src = str(x.get("from") or "you")
            person["from"] = src if src in ("ticket", "prompt", "you") else "you"
            if _isnum(x.get("told_at")):
                person["told_at"] = float(x["told_at"])
            people.append(person)
    out["people"] = people[:MAX_PEOPLE]
    links = p.get("links") if isinstance(p.get("links"), dict) else {}
    out["links"] = {
        k: [W.clean(v, 300) for v in links.get(k) or [] if isinstance(v, str)][
            :MAX_LINKS
        ]
        for k in ("tickets", "prs", "plan_ids", "repos")
    }
    out["limit"] = L.norm_limit(p.get("limit"))
    # Its tickets (made from a ticket or an epic): core.project_tickets.
    out["tickets"] = T.norm(p.get("tickets"))
    return out


def _read_raw(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _load() -> dict:
    """The store (a copy-on-read cache keyed by the file's stat). A damaged
    file is set aside and an empty store answered; never raises for it."""
    path = store_path()
    sig = _sig(path)
    with _LOCK:
        if sig is not None and _CACHE["sig"] == sig and _CACHE["data"] is not None:
            return _CACHE["data"]  # type: ignore[return-value]
        if sig is None:
            data = _blank()
        else:
            try:
                data = _norm(_read_raw(path))
            except FileNotFoundError:
                data = _blank()
            except (ValueError, OSError, UnicodeDecodeError) as err:
                _set_aside(path, str(err))
                data = dict(_blank(), damaged=time.time())
                sig = _sig(path)
        _CACHE["sig"] = sig
        _CACHE["data"] = data
        return data


def _save(data: dict) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, data, mode=0o600, prefix=".proj.")
    with _LOCK:
        _CACHE["sig"] = _sig(path, wrote=True)
        _CACHE["data"] = data


def _flock(path: str):
    """An advisory lock on ``<path>.lock`` for one read-modify-write across
    processes; ``None`` when it can't be had (the write goes on under
    :data:`_LOCK` alone)."""
    try:
        from backend import compat

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        fd = os.open(path + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
    except (OSError, ImportError):
        return None
    deadline = time.monotonic() + 5.0
    while True:
        try:
            compat.flock(fd, compat.LOCK_EX | compat.LOCK_NB)
            return fd
        except OSError:
            if time.monotonic() >= deadline:
                os.close(fd)
                return None
            time.sleep(0.01)


def _mutate(apply: Callable[[dict], object], *, person: bool = True) -> object:
    """``apply(data)`` on a fresh copy of the store under the locks, then
    save it and tell sync (``person``: the person's own edit, so whatever
    it clears is theirs and never pauses sync)."""
    path = store_path()
    with _LOCK:
        fd = _flock(path)
        try:
            data = copy.deepcopy(_load())
            out = apply(data)
            _save(data)
        finally:
            if fd is not None:
                os.close(fd)
    if person and not data.get("damaged"):
        _tell_sync()
    _bump()
    return out


def _tell_sync() -> None:
    try:
        from backend.web.core import settings_sync

        settings_sync.local_change(["store:%s" % STORE])
    except Exception as err:  # noqa: BLE001 — a save never fails on sync
        _log_error("projects: telling sync failed: %v", err)


def rename_session(old: str, new: str) -> bool:
    """A renamed session stays in its projects under its new name.

    Membership is by lineage id and survives a rename by itself; what holds
    the title is the name a member is shown under once it is gone, who
    proposed a finish line, and the session a kept decision came from.
    Registered in :mod:`core.rename_stores`. True when anything moved."""
    if not old or not new or old == new or not has_projects():
        return False

    def holds(data: dict) -> bool:
        for ms in data["members"].values():
            if any(m.get("title") == old for m in ms.values()):
                return True
        for p in data["projects"].values():
            pb = (p.get("finish") or {}).get("proposed_by") or {}
            if pb.get("session") == old:
                return True
        for ds in data["decisions"].values():
            if any(d.get("session") == old for d in ds.values()):
                return True
        return False

    if not holds(_load()):
        return False

    def apply(data: dict) -> bool:
        moved = False
        for ms in data["members"].values():
            for m in ms.values():
                if m.get("title") == old:
                    m["title"] = new
                    moved = True
        for p in data["projects"].values():
            pb = (p.get("finish") or {}).get("proposed_by") or {}
            if pb.get("session") == old:
                pb["session"] = new
                moved = True
        for ds in data["decisions"].values():
            for d in ds.values():
                if d.get("session") == old:
                    d["session"] = new
                    moved = True
        return moved

    return bool(_mutate(apply))


def has_projects() -> bool:
    """Whether any project exists here: one cached ``stat``."""
    path = store_path()
    if _sig(path) is None:
        return False
    return bool(_load()["projects"])


def projects() -> Dict[str, dict]:
    """The live projects ``{id: project}`` (a project still missing its name
    while its fields arrive from another computer is left out)."""
    return {
        pid: p for pid, p in _load()["projects"].items() if p.get("name") is not None
    }


def new_project_id() -> str:
    return "p-" + secrets.token_hex(5)


def new_statement_id() -> str:
    return "s-" + secrets.token_hex(4)


# --------------------------------------------------------------------------- #
# Settings sync: one entry per field
# --------------------------------------------------------------------------- #
def sync_list() -> Dict[str, object]:
    """Every entry this computer holds. RAISES while a damaged file was just
    set aside and no sync has refilled it yet: an empty answer would read as
    "every project was deleted" and delete them on every computer."""
    path = store_path()
    sig = _sig(path)
    if sig is not None:
        raw = _read_raw(path)  # raises on a file that can't be read
        _norm(raw)  # raises on one that isn't the store
    data = _load()
    if data.get("damaged"):
        raise ValueError("projects.json was damaged and set aside; waiting for a sync")
    out: Dict[str, object] = {}
    for pid in data["gone"]:
        out["gone~%s" % pid] = {"at": data["gone"][pid]}
    for pid, p in data["projects"].items():
        for field in FIELDS:
            # No tickets: no entry (a computer before tickets reads none).
            if field in p and (field != "tickets" or p[field]):
                out["%s~%s" % (pid, field)] = p[field]
    for pid, ms in data["members"].items():
        if pid in data["gone"]:
            continue
        for lid, m in ms.items():
            out["%s~m~%s" % (pid, lid)] = m
    for pid, ds in data["decisions"].items():
        if pid in data["gone"]:
            continue
        for did, d in ds.items():
            out["%s~d~%s" % (pid, did)] = d
    for oid, at in data["not_one"].items():
        out["no~%s" % oid] = {"at": at}
    return out


def _parse_key(key: str) -> Tuple[str, str, str]:
    """``(kind, pid_or_oid, rest)``: kind is field | member | decision |
    gone | no."""
    parts = str(key or "").split("~")
    if len(parts) == 2 and parts[0] == "gone" and _PID_RX.match(parts[1]):
        return "gone", parts[1], ""
    if len(parts) == 2 and parts[0] == "no" and _OID_RX.match(parts[1]):
        return "no", parts[1], ""
    if len(parts) == 2 and _PID_RX.match(parts[0]) and parts[1] in FIELDS:
        return "field", parts[0], parts[1]
    if (
        len(parts) == 3
        and _PID_RX.match(parts[0])
        and parts[1] == "m"
        and _LID_RX.match(parts[2])
    ):
        return "member", parts[0], parts[2]
    if (
        len(parts) == 3
        and _PID_RX.match(parts[0])
        and parts[1] == "d"
        and _DID_RX.match(parts[2])
    ):
        return "decision", parts[0], parts[2]
    raise ValueError("not a projects entry: %r" % key)


def sync_write(key: str, value: object) -> None:
    kind, pid, rest = _parse_key(key)

    def apply(data: dict) -> None:
        data.pop("damaged", None)  # a sync refilled it
        if kind == "gone":
            at = (
                float((value or {}).get("at") or time.time())
                if isinstance(value, dict)
                else time.time()
            )
            data["gone"][pid] = at
            data["projects"].pop(pid, None)
            data["members"].pop(pid, None)
            data["decisions"].pop(pid, None)
            return
        if kind == "no":
            at = (
                float((value or {}).get("at") or time.time())
                if isinstance(value, dict)
                else time.time()
            )
            data["not_one"][pid] = at
            return
        if pid in data["gone"]:
            return  # deleted stays deleted
        if kind == "member":
            if not isinstance(value, dict):
                raise ValueError("a member must be an object")
            data["members"].setdefault(pid, {})[rest] = _norm_member(value)
            return
        if kind == "decision":
            if not isinstance(value, dict):
                raise ValueError("a decision must be an object")
            ds = data["decisions"].setdefault(pid, {})
            ds[rest] = _norm_decision(value)
            if len(ds) > MAX_DECISIONS:
                for old in sorted(ds, key=lambda k: ds[k]["at"])[:-MAX_DECISIONS]:
                    ds.pop(old, None)
            return
        p = data["projects"].get(pid)
        if p is None:
            live = sum(1 for x in data["projects"].values())
            if live >= MAX_PROJECTS:
                raise ValueError("too many projects")
            p = {"id": pid}
        merged = _norm_project(pid, dict(p, **{rest: value}))
        if rest != "name" and "name" not in p:
            merged.pop("name", None)
        data["projects"][pid] = merged

    _mutate(apply, person=False)


def sync_delete(key: str) -> None:
    kind, pid, rest = _parse_key(key)

    def apply(data: dict) -> None:
        if kind == "gone":
            return  # a tombstone is never taken back
        if kind == "no":
            data["not_one"].pop(pid, None)
        elif kind == "member":
            data["members"].get(pid, {}).pop(rest, None)
        elif kind == "decision":
            data["decisions"].get(pid, {}).pop(rest, None)
        else:
            p = data["projects"].get(pid)
            if p is not None and rest == "name":
                p.pop("name", None)
            elif p is not None:
                p[rest] = _norm_project(pid, {})[rest]

    _mutate(apply, person=False)


# --------------------------------------------------------------------------- #
# Rows, cards and open work (module-level: tests replace them)
# --------------------------------------------------------------------------- #
#: The route states a project's "Happening now" names (lib/flights isLive).
_LIVE_ROUTES = ("running", "waiting_you", "paused", "halted")


def _route_of(row: dict) -> Optional[dict]:
    """The session's route while it is in the air, from its row's ``flight``
    (``{plan, n, total, kind, step}``: "Ship the dashboard", stop 2 of 3, its
    state, the stop's title), else None. The bottom bar and the phone show
    "Step 2 of 3"; the project page says the same (whole-day judge, fault
    13)."""
    f = row.get("flight")
    if not isinstance(f, dict) or str(f.get("state") or "") not in _LIVE_ROUTES:
        return None
    try:
        total = max(0, int(f.get("total") or 0))
        n = min(max(1, int(f.get("cursor") or 0) + 1), total) if total else 0
    except (TypeError, ValueError):
        return None
    step = f.get("step") if isinstance(f.get("step"), dict) else {}
    return {
        "plan": W.clean(f.get("plan_name"), 80),
        "n": n,
        "total": total,
        "kind": str(f.get("state") or ""),
        "step": W.clean(step.get("title"), 80),
    }


def _rows() -> List[dict]:
    """Every session row: this computer's published list and each linked
    computer's (``remote.merged_instances``)."""
    out: List[dict] = []
    try:
        from backend.web.core import events as _events

        out += [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import remote as _remote

        out += [r for r in _remote.merged_instances() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        pass
    return out


def _cards() -> List[dict]:
    """The Needs you cards (``decisions.decisions``); ``[]`` when they can't
    be read."""
    try:
        from backend.web.core import decisions as _decisions

        return [c for c in _decisions.decisions() if isinstance(c, dict)]
    except Exception:  # noqa: BLE001
        return []


def _work_items() -> Dict[str, dict]:
    """Open work by lineage id (``work_open``'s store)."""
    try:
        from backend.web.core import work_open as _wo

        with _wo._LOCK:
            items = (_wo._load().get("items") or {}).items()
            return {k: v for k, v in items if isinstance(v, dict)}
    except Exception:  # noqa: BLE001
        return {}


def _production(item: dict, row: dict) -> dict:
    """Where the work's project runs (``work_open.production``)."""
    try:
        from backend.web.core import work_open as _wo

        slug = str(item.get("slug") or item.get("project") or "")
        if not slug:
            root = str(row.get("git_repo") or row.get("path") or "")
            slug = _wo.project_key(root) if root and not row.get("device") else ""
        return _wo.production(slug) if slug else {}
    except Exception:  # noqa: BLE001
        return {}


def _patience(prod: dict) -> float:
    try:
        from backend.web.core import work_open as _wo

        return float(_wo.deploy_patience(prod))
    except Exception:  # noqa: BLE001
        return 2 * 3600.0


# --------------------------------------------------------------------------- #
# Joining
# --------------------------------------------------------------------------- #
def _pr_url(row: dict) -> str:
    return str(row.get("pr_url") or "").strip()


def _branch_key(branch: str) -> str:
    """The branch's work name: its last part, trailing number dropped, first
    two words ("alex/invoice-export-2" → "invoice-export"); "" when too
    generic to group by."""
    last = str(branch or "").strip().rsplit("/", 1)[-1].lower()
    last = re.sub(r"[-_]?(v?\d+)$", "", last)
    words = [w for w in re.split(r"[-_]", last) if w]
    if len(words) < 2 or last in _GENERIC_BRANCHES:
        return ""
    return "-".join(words[:2])


def _run_id(row: dict) -> str:
    run = row.get("run")
    return str(run.get("id") or "") if isinstance(run, dict) else ""


def _lid(row: dict) -> str:
    return str(row.get("lineage_id") or "")


def _title_of(row: Optional[dict]) -> str:
    """What a person reads for a session row ("" for none)."""
    return str((row or {}).get("display_title") or (row or {}).get("title") or "")


def memberships(
    rows: List[dict], data: Optional[dict] = None
) -> Dict[str, Dict[str, dict]]:
    """``{pid: {lineage_id: {"how", "why"?, "title"?, "ended"?}}}``: the stored members plus the
    sessions certain links join (worked out on every read, so sessions on a
    computer that runs an older version join too). A session a person moved
    out of a project never joins it again."""
    data = data if data is not None else _load()
    live = {pid for pid, p in data["projects"].items() if p.get("name") is not None}
    out: Dict[str, Dict[str, dict]] = {pid: {} for pid in live}
    stored = data["members"]
    for pid in live:
        for lid, m in (stored.get(pid) or {}).items():
            if not m.get("out"):
                out[pid][lid] = {
                    "how": m.get("how") or "certain",
                    "why": m.get("why"),
                    "title": m.get("title"),
                }
                if m.get("ended"):
                    out[pid][lid]["ended"] = m["ended"]
    by_title = {str(r.get("title") or ""): r for r in rows if r.get("title")}
    by_lid = {_lid(r): r for r in rows if _lid(r)}

    def refused(pid: str, lid: str) -> bool:
        return bool((stored.get(pid) or {}).get(lid, {}).get("out"))

    changed = True
    rounds = 0
    while changed and rounds < 8:
        changed = False
        rounds += 1
        for pid in live:
            mine = out[pid]
            prs = {_pr_url(by_lid[l]) for l in mine if l in by_lid} - {""}
            prs |= set(data["projects"][pid]["links"].get("prs") or [])
            runs = {_run_id(by_lid[l]) for l in mine if l in by_lid} - {""}
            branches = {
                str(by_lid[l].get("branch") or "") for l in mine if l in by_lid
            } - {""}
            tickets = [
                t.lower()
                for t in data["projects"][pid]["links"].get("tickets") or []
                if t
            ]
            for row in rows:
                lid = _lid(row)
                if not lid or lid in mine or refused(pid, lid):
                    continue
                parent = by_title.get(str(row.get("parent") or ""))
                why = ""
                if parent is not None and _lid(parent) in mine:
                    why = "a worker of one of its sessions"
                elif _pr_url(row) and _pr_url(row) in prs:
                    why = "the same pull request"
                elif _run_id(row) and _run_id(row) in runs:
                    why = "the same team run"
                elif row.get("branch") and str(row["branch"]) in branches:
                    why = "the same branch"
                elif tickets and any(
                    T.in_branch(t, str(row.get("branch") or "")) for t in tickets
                ):
                    why = "a ticket the project links"
                if why:
                    mine[lid] = {"how": "certain", "why": why, "derived": True}
                    changed = True
    return out


def _terms(text: str) -> set:
    try:
        from backend.web.core import session_topics as _st

        return set(_st.terms(text))
    except Exception:  # noqa: BLE001
        return {w for w in re.findall(r"[a-z]{4,}", str(text or "").lower())}


def _project_terms(p: dict, member_rows: List[dict]) -> set:
    words = [p.get("name") or "", (p.get("made") or {}).get("prompt") or ""]
    words += [s.get("text") or "" for s in p["finish"]["statements"]]
    words += [str(r.get("task") or "")[:600] for r in member_rows[:12]]
    return _terms(" ".join(words))


def fit(prompt: str, rows: Optional[List[dict]] = None) -> Optional[dict]:
    """The open project the typed ``prompt`` fits, or None: ``{"id",
    "name", "shared"}``. It needs at least two telling words in common and
    a clear lead over the next project."""
    data = _load()
    if not data["projects"]:
        return None
    want = _terms(prompt)
    if len(want) < 2:
        return None
    rows = rows if rows is not None else _rows()
    members = memberships(rows, data)
    by_lid = {_lid(r): r for r in rows if _lid(r)}
    scored = []
    for pid, p in projects().items():
        mrows = [by_lid[l] for l in members.get(pid, {}) if l in by_lid]
        shared = want & _project_terms(p, mrows)
        if shared:
            scored.append((len(shared), pid, p, shared))
    scored.sort(key=lambda t: (-t[0], t[1]))
    if not scored or scored[0][0] < 2:
        return None
    if len(scored) > 1 and scored[1][0] >= scored[0][0]:
        return None
    n, pid, p, shared = scored[0]
    return {"id": pid, "name": p.get("name"), "shared": sorted(shared)}


def on_session_created(
    lineage_id: str,
    *,
    prompt: str = "",
    parent: str = "",
    project: str = "",
    rows: Optional[List[dict]] = None,
    ticket: bool = False,
) -> Optional[str]:
    """A session started here (``core.session_create``, and Intake's starts
    through ``note_started`` with ``ticket``): join it to the project it was
    started from, or its parent's, or the one its typed prompt fits; the
    people its words name as waiting join that project's people (``from``
    ticket or prompt). → the project id it joined, or None. Never raises."""
    try:
        pid = _on_created(lineage_id, prompt, parent, project, rows)
        if pid and prompt:
            add_people(pid, W.people_from(prompt), "ticket" if ticket else "prompt")
        return pid
    except Exception as err:  # noqa: BLE001 — never fails a start
        _log_error("projects: joining a new session failed: %v", err)
        return None


def _on_created(lid, prompt, parent, project, rows) -> Optional[str]:
    if not lid or not _LID_RX.match(lid) or not has_projects():
        return None
    data = _load()
    now = time.time()
    held = {pid for pid, ms in data["members"].items() if lid in ms}
    if any(data["members"][pid][lid].get("how") == "person" for pid in held):
        return None  # a person placed it: automatic joining never moves it
    target, how, why = "", "", ""
    if project and project in projects():
        target, how, why = project, "certain", "started from the project"
    if not target and parent:
        rows = rows if rows is not None else _rows()
        prow = next((r for r in rows if str(r.get("title") or "") == parent), None)
        plid = _lid(prow or {})
        if plid:
            for pid, ms in memberships(rows, data).items():
                if plid in ms and pid not in held:
                    target, how, why = pid, "certain", "a worker of one of its sessions"
                    break
    if not target and prompt:
        hit = fit(prompt, rows)
        if hit and hit["id"] not in held:
            target, how = hit["id"], "prompt"
            why = W.joined_why("prompt", " ".join(hit["shared"][:4]))
    if not target:
        _bump()
        return None

    def apply(d: dict) -> None:
        ms = d["members"].setdefault(target, {})
        if lid in ms:
            return  # a person's placement, or already there
        ms[lid] = {"how": how, "at": now, "why": why}

    _mutate(apply)
    _changed([target])
    return target


def note_report(title: str, data: object, text: str = "") -> None:
    """A session's report_result arrived (server's message route): keep its
    first and newest claims, and while the finish line of its project is
    only proposed, propose statements from the FIRST report. Never raises."""
    try:
        _note_report(title, data, text)
    except Exception as err:  # noqa: BLE001
        _log_error("projects: noting a report failed: %v", err)


def _slim_report(data: dict, text: str, now: float) -> dict:
    return {
        "at": now,
        "status": W.clean(data.get("status"), 24),
        "summary": W.clean(text, 300),
        "claims": [
            {
                "text": W.clean(c.get("text"), 300),
                "evidence": W.clean(c.get("evidence"), 500),
            }
            for c in (data.get("claims") or [])[:30]
            if isinstance(c, dict)
        ],
        "how_to_check": [
            {
                "text": W.clean(h.get("text"), 300),
                "expect": W.clean(h.get("expect"), 300),
            }
            for h in (data.get("how_to_check") or [])[:30]
            if isinstance(h, dict)
        ],
    }


def _note_report(title: str, data: object, text: str) -> None:
    if not has_projects() or not isinstance(data, dict):
        return
    rows = _rows()
    row = next((r for r in rows if str(r.get("title") or "") == title), None)
    lid = _lid(row or {})
    if not lid:
        return
    members = memberships(rows)
    mine = [pid for pid, ms in members.items() if lid in ms]
    if not mine:
        return
    now = time.time()
    slim = _slim_report(data, text, now)
    kinds = _default_kinds([row] if row else [])

    def apply(d: dict) -> None:
        rec = d["reports"].setdefault(lid, {})
        first = "first" not in rec
        rec.setdefault("first", slim)
        rec["last"] = slim
        if len(d["reports"]) > MAX_MEMBERS * 2:
            for old in list(d["reports"])[: len(d["reports"]) - MAX_MEMBERS * 2]:
                d["reports"].pop(old, None)
        if not first:
            return
        for pid in mine:
            p = d["projects"].get(pid)
            if p is None or p["finish"]["agreed"]:
                continue
            fin = p["finish"]
            have = {s["text"].lower() for s in fin["statements"]}
            for s in W.statements_from_report(slim, kinds):
                if len(fin["statements"]) >= W.MAX_PROPOSED:
                    break
                if s["text"].lower() in have:
                    continue
                fin["statements"].append(
                    {
                        "id": new_statement_id(),
                        "text": s["text"],
                        "proof_kinds": s["proof_kinds"],
                        "sessions": [lid],
                        "from": "report",
                    }
                )
            pb = fin.setdefault("proposed_by", {"session": title, "from": []})
            if "report" not in pb["from"]:
                pb["from"].append("report")

    _mutate(apply)
    _changed(mine)


def _default_kinds(rows: List[dict]) -> List[str]:
    """What proves a statement proposed for these sessions: merged, plus
    deployed and checked live where their project runs somewhere."""
    items = _work_items()
    for row in rows:
        prod = _production(items.get(_lid(row)) or {}, row)
        if str(prod.get("kind") or "") == "runs":
            return ["merged", "deployed", "checked_live"]
    return ["merged"]


# --------------------------------------------------------------------------- #
# The projects MindFlock sorts by itself
# --------------------------------------------------------------------------- #
def _offer_id(anchor: str) -> str:
    return "o-" + hashlib.sha1(("offer:" + anchor).encode("utf-8")).hexdigest()[:10]


def _repo_key(row: dict) -> str:
    return _repo_name(row).lower()


def derive(
    rows: List[dict],
    data: Optional[dict] = None,
    now: Optional[float] = None,
    *,
    members: Optional[Dict[str, Dict[str, dict]]] = None,
    joins: Optional[Dict[str, List[str]]] = None,
) -> List[dict]:
    """The projects MindFlock sorts by itself (w200): nothing is offered and
    nothing is written. Sessions in no kept project are grouped by their
    repository; inside one, sessions one effort links (one worker tree, the
    same team run, pull request or branch name) are one project, named
    "<repository>: <what it is for>", and the repository's lone sessions
    are one more, named after the repository. A repository with one effort
    and no lone session is named after the repository alone. No name is
    shown twice. Received files and General sessions have no repository
    and are in none. A group a person called "not a project" (or "Not one"
    on an older version) stays out.

    → ``[{offer_id, name, repo, sessions: [{lineage_id, title, device}],
    why, anchor_at, base}]``; the ids are stable while the group's first
    session is open (an effort) or forever (a repository's lone sessions,
    ``base``). Once a person kept a repository's own project (its
    ``links.repos`` names the repository), that repository's lone sessions
    join it instead: ``joins`` (when given) gets ``{pid: [lineage_id]}``."""
    data = data if data is not None else _load()
    members = members if members is not None else memberships(rows, data)
    placed = {lid for ms in members.values() for lid in ms}
    placed |= {
        lid
        for ms in data["members"].values()
        for lid, m in ms.items()
        if m.get("how") == "person"
    }
    free = [
        r
        for r in rows
        if _lid(r) and _lid(r) not in placed and not _place(r) and _repo_key(r)
    ]
    if not free:
        return []
    parent_of: Dict[str, str] = {_lid(r): _lid(r) for r in free}
    by_title = {str(r.get("title") or ""): r for r in rows}

    def find(x: str) -> str:
        while parent_of[x] != x:
            parent_of[x] = parent_of[parent_of[x]]
            x = parent_of[x]
        return x

    reasons: Dict[str, List[str]] = {}

    def union(a: str, b: str, why: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent_of[rb] = ra
            reasons.setdefault(ra, []).extend(reasons.pop(rb, []))
        reasons.setdefault(find(a), []).append(why)

    keys: Dict[Tuple[str, str, str], str] = {}
    for r in free:
        lid, repo = _lid(r), _repo_key(r)
        par = by_title.get(str(r.get("parent") or ""))
        if par is not None and _lid(par) in parent_of and _repo_key(par) == repo:
            union(_lid(par), lid, "one worker tree")
        for kind, val, why in (
            ("run", _run_id(r), "same team run"),
            ("pr", _pr_url(r), "same pull request"),
            ("branch", _branch_key(str(r.get("branch") or "")), "same branch name"),
        ):
            if not val:
                continue
            other = keys.get((repo, kind, val))
            if other is None:
                keys[(repo, kind, val)] = lid
            else:
                union(other, lid, why)
    groups: Dict[str, List[dict]] = {}
    for r in free:
        groups.setdefault(find(_lid(r)), []).append(r)
    by_repo: Dict[str, dict] = {}
    for root, grp in groups.items():
        grp.sort(key=lambda r: (float(r.get("created_at") or 0), _lid(r)))
        repo = _repo_key(grp[0])
        slot = by_repo.setdefault(
            repo, {"name": _repo_name(grp[0]), "efforts": [], "alone": []}
        )
        if len(grp) > 1:
            slot["efforts"].append((root, grp))
        elif _offer_id(_lid(grp[0])) not in data["not_one"]:
            slot["alone"].extend(grp)

    def entry(oid: str, name: str, repo: str, grp: List[dict], why: str) -> dict:
        return {
            "base": False,
            "offer_id": oid,
            "name": name,
            "repo": repo,
            "sessions": [
                {
                    "lineage_id": _lid(r),
                    "title": W.clean(r.get("display_title") or r.get("title"), 120),
                    "device": W.clean(r.get("device_label"), 60) or None,
                }
                for r in grp[:MAX_MEMBERS]
            ],
            "why": why,
            "anchor_at": float(grp[0].get("created_at") or 0),
        }

    kept = projects()
    taken = {str(p.get("name") or "").lower() for p in kept.values()}
    home_of = {
        str(r).lower(): pid
        for pid, p in sorted(kept.items())
        for r in (p.get("links") or {}).get("repos") or []
    }

    def unique(name: str, fallback: str) -> str:
        for cand in (name, fallback):
            if cand and cand.lower() not in taken:
                taken.add(cand.lower())
                return cand
        n = 2
        while ("%s (%d)" % (name, n)).lower() in taken:
            n += 1
        taken.add(("%s (%d)" % (name, n)).lower())
        return "%s (%d)" % (name, n)

    out: List[dict] = []
    for repo in sorted(by_repo):
        slot = by_repo[repo]
        base = slot["name"]
        efforts = sorted(
            slot["efforts"], key=lambda e: float(e[1][0].get("created_at") or 0)
        )
        alone = sorted(slot["alone"], key=lambda r: float(r.get("created_at") or 0))
        only = len(efforts) == 1 and not alone
        for root, grp in efforts:
            oid = _offer_id(_lid(grp[0]))
            if oid in data["not_one"]:
                continue
            task = next((str(r.get("task") or "") for r in grp if r.get("task")), "")
            what = W.name_from(task, "") if task else ""
            if not what:
                what = W.clean(grp[0].get("display_title") or grp[0].get("title"), 40)
            name = base if only else "%s: %s" % (base, what)
            devices = len({r.get("device") or "" for r in grp})
            out.append(
                entry(
                    oid,
                    unique(name, "%s: %s" % (base, what)),
                    base,
                    grp,
                    W.offer_why(reasons.get(root, []), devices),
                )
            )
        if alone and repo in home_of:
            if joins is not None:
                joins.setdefault(home_of[repo], []).extend(_lid(r) for r in alone)
            continue
        if alone:
            oid = _offer_id("repo:" + repo)
            if oid in data["not_one"]:
                continue
            e = entry(
                oid,
                unique(base, base + ": other sessions"),
                base,
                alone,
                "Sessions in %s with no effort of their own" % base,
            )
            e["base"] = True
            out.append(e)
    return out


def derived_one(pid: str, rows: Optional[List[dict]] = None) -> Optional[dict]:
    """The derived project ``pid`` names now (:func:`derive`), or None."""
    if not _OID_RX.match(str(pid or "")):
        return None
    rows = rows if rows is not None else _rows()
    return next((d for d in derive(rows) if d["offer_id"] == pid), None)


# --------------------------------------------------------------------------- #
# Facts
# --------------------------------------------------------------------------- #
def _seen_at(data: dict, key: str, now: float, pending: Dict[str, float]) -> float:
    """When this computer first saw a fact with no time of its own (a PR
    reads merged): kept locally (``seen``, never synced)."""
    at = data["seen"].get(key)
    if _isnum(at):
        return float(at)
    pending[key] = now
    return now


def _has_changes(row: dict) -> bool:
    """Whether the session's folder holds changes against its base: its
    diff-stat, committed or not, reads more than zero."""
    d = row.get("diff_stat") if isinstance(row.get("diff_stat"), dict) else {}
    u = d.get("uncommitted") if isinstance(d.get("uncommitted"), dict) else {}

    def n(x: dict) -> int:
        total = 0
        for k in ("files", "additions", "deletions"):
            try:
                total += int(x.get(k) or 0)
            except (TypeError, ValueError):
                pass
        return total

    return n(d) + n(u) > 0


def _live_verify(item: dict, verify: dict) -> bool:
    """Whether a row's Verify result is its work's live check."""
    if verify.get("live") is True:
        return True
    if not item:
        return False
    from backend.web.core import work_open as _work_open

    try:
        return _work_open.is_held_verify(
            item, str(verify.get("plan") or ""), float(verify.get("at") or 0.0)
        )
    except (TypeError, ValueError):
        return False


def _session_fact(
    row: dict,
    item: dict,
    cards: List[dict],
    report: Optional[dict],
    data: dict,
    now: float,
    pending: Dict[str, float],
) -> dict:
    lid = _lid(row)
    pr_url = _pr_url(row) or str(item.get("pr_url") or "")
    m = _PR_NUM_RX.search(pr_url)
    pr = {"url": pr_url, "number": int(m.group(1))} if pr_url else None
    if pr and not m:
        pr.pop("number")
    merged_at = float(item.get("merged_at") or 0.0)
    if not merged_at and row.get("pr_merged"):
        merged_at = _seen_at(data, "merged:" + lid, now, pending)
    deploy = item.get("deploy") if isinstance(item.get("deploy"), dict) else {}
    check_raw = item.get("check") if isinstance(item.get("check"), dict) else {}
    answer = item.get("answer") if isinstance(item.get("answer"), dict) else {}
    check = None
    if check_raw.get("state") in ("passed", "failed"):
        check = {
            "state": check_raw["state"],
            "at": float(
                check_raw.get("at")
                or check_raw.get("done_at")
                or item.get("done_at")
                or 0.0
            )
            or _seen_at(data, "check:%s:%s" % (lid, check_raw["state"]), now, pending),
            "detail": W.clean(check_raw.get("detail"), 300),
            "evidence": W.clean(check_raw.get("evidence"), 300),
        }
    else:
        verify = row.get("verify") if isinstance(row.get("verify"), dict) else {}
        # Only this work's live check (core.work_open ``is_held_verify``; a
        # linked computer's row comes marked ``live``): a Verify run on the
        # branch before the merge proves nothing is checked live (audit,
        # day two: a point asking "checked live" read true, the project
        # Done, with nothing merged).
        if (
            verify.get("state") in ("passed", "failed")
            and verify.get("at")
            and _live_verify(item, verify)
        ):
            check = {
                "state": verify["state"],
                "at": float(verify["at"]),
                "detail": W.clean(verify.get("detail"), 300),
                "evidence": "",
            }
    prod = _production(item, row) if (merged_at or check) else {}
    kind = str(prod.get("kind") or "")
    live = True if kind == "runs" else (False if kind == "nothing" else None)
    deployed_at = float(deploy.get("seen_at") or 0.0)
    deploy_until = 0.0
    if merged_at and kind == "runs" and not deployed_at:
        deploy_until = float(deploy.get("patience_until") or 0.0) or (
            merged_at + _patience(prod)
        )
    you_said_at = 0.0
    if answer.get("op") == "works":
        you_said_at = float(answer.get("at") or item.get("done_at") or 0.0) or _seen_at(
            data, "works:" + lid, now, pending
        )
    title = str(row.get("title") or "")
    card = _held_card(data, lid)
    for c in cards:
        sess = c.get("session") if isinstance(c.get("session"), dict) else {}
        if str(sess.get("title") or "") == title:
            at = float(c.get("since") or 0.0) or now
            if card is None or at < card["at"]:
                card = {
                    "id": str(c.get("id") or ""),
                    "at": at,
                    "hash": "#needs-you/%s" % title,
                    "kind": str(c.get("kind") or ""),
                    "text": W.clean(c.get("headline") or c.get("subject"), 200),
                }
    working = str(row.get("activity") or "") == "working" and not row.get(
        "device_quiet"
    )
    # Work in its folder that is not merged: committed or not (the diff-stat
    # the session menu reads for Push). Unknown (no stat) is none.
    unshipped = not merged_at and _has_changes(row)
    touched = max(
        float(row.get("activity_since") or 0.0),
        float(row.get("created_at") or 0.0),
        merged_at,
        deployed_at,
        float((check or {}).get("at") or 0.0),
        float((report or {}).get("at") or 0.0),
    )
    return {
        "lineage_id": lid,
        "title": W.clean(row.get("display_title") or title, 120),
        "device": row.get("device") or None,
        "device_label": W.clean(row.get("device_label"), 60) or None,
        "heard_at": float(row.get("device_heard") or 0.0) if row.get("device") else 0.0,
        "quiet": bool(row.get("device_quiet")),
        "working": working,
        "unshipped": unshipped,
        "repo": W.clean(row.get("repo"), 120),
        "branch": W.clean(row.get("branch"), 200),
        "task": W.clean(row.get("task"), 600),
        "pr": pr,
        "merged_at": merged_at,
        "deployed_at": deployed_at,
        "deploy_until": deploy_until,
        "deploy_failed": bool(deploy.get("failed")),
        "check": check,
        "live": live,
        "you_said_at": you_said_at,
        "sent_back": str(answer.get("op") or "") in ("wrong", "send_back"),
        # A Verify that passed on its work, before the merge or after: the
        # "checked" step (the live check above is what "checked live" needs).
        "verified": (check or {}).get("state") == "passed"
        or (
            isinstance(row.get("verify"), dict)
            and row["verify"].get("state") == "passed"
        ),
        "verified_at": (
            float(row["verify"].get("at") or 0.0)
            if isinstance(row.get("verify"), dict)
            and row["verify"].get("state") == "passed"
            and _isnum(row["verify"].get("at"))
            else 0.0
        ),
        "card": card,
        "waiting_on": [],
        "report": report,
        "route": _route_of(row),
        "touched_at": touched,
        "created_at": float(row.get("created_at") or 0.0),
        # Where its work runs, for "All the way"'s lock (never sent out).
        "_where": {
            "slug": str(item.get("slug") or item.get("project") or ""),
            "root": (
                ""
                if row.get("device")
                else str(row.get("git_repo") or row.get("path") or "")
            ),
            "repo": W.clean(row.get("repo"), 120),
        },
        "state_icon": (
            "working"
            if working
            else str(row.get("activity") or row.get("status") or "")
        ),
    }


# --------------------------------------------------------------------------- #
# The board
# --------------------------------------------------------------------------- #
def _gather(with_cards: bool = True) -> dict:
    """Everything the board is computed from, read once."""
    data = _load()
    rows = _rows()
    some = bool(data["projects"] or rows)
    return {
        "data": data,
        "rows": rows,
        "cards": _cards() if (with_cards and some) else [],
        "items": _work_items() if some else {},
    }


def _compute(src: dict, now: float) -> dict:
    """``{"projects": {pid: computed}, "members", "offers", "facts"}``."""
    data, rows = src["data"], src["rows"]
    members = memberships(rows, data)
    by_lid = {_lid(r): r for r in rows if _lid(r)}
    joins: Dict[str, List[str]] = {}
    derived = derive(rows, data, now, members=members, joins=joins)
    kept_ids = set(members)
    for pid, lids in joins.items():
        for lid in lids:
            members.setdefault(pid, {}).setdefault(
                lid,
                {
                    "how": "certain",
                    "why": "a session in its repository",
                    "derived": True,
                },
            )
    for d in derived:
        members[d["offer_id"]] = {
            s["lineage_id"]: {"how": "certain", "why": d["why"], "derived": True}
            for s in d["sessions"]
        }
    pending: Dict[str, float] = {}
    facts: Dict[str, dict] = {}
    needed = {lid for ms in members.values() for lid in ms}
    for lid in needed:
        row = by_lid.get(lid)
        if row is None:
            continue
        rep = (data["reports"].get(lid) or {}).get("last")
        facts[lid] = _session_fact(
            row, src["items"].get(lid) or {}, src["cards"], rep, data, now, pending
        )
        _remember_title(facts[lid].get("title"), lid)
    if pending:
        _remember_seen(pending)
    ghosts: Dict[str, dict] = {}
    for lid in needed - set(facts):
        g = _gone_holder(lid, src["items"].get(lid), members)
        if g is not None:
            ghosts[lid] = g
    out: Dict[str, dict] = {}
    for pid, p in projects().items():
        out[pid] = _compute_one(
            p, members.get(pid, {}), facts, members, now, ghosts=ghosts
        )
    for d in derived:
        oid = d["offer_id"]
        p = _norm_project(
            oid, {"name": d["name"], "made": {"at": d["anchor_at"], "from": "auto"}}
        )
        out[oid] = _compute_one(p, members[oid], facts, members, now, ghosts={})
        out[oid]["auto"] = True
    by_title = {str(r.get("title") or ""): _lid(r) for r in rows if _lid(r)}
    cards_by = R.cards_by_session(src["cards"], by_title)
    for pid, c in out.items():
        c["row"] = _row_of(pid, c, cards_by, now)
    return {
        "projects": out,
        "members": members,
        "facts": facts,
        "rows": rows,
        "kept": kept_ids,
        "cards_by": cards_by,
        "cards": src["cards"],
    }


def _row_of(pid: str, c: dict, cards_by: Dict[str, List[dict]], now: float) -> dict:
    """The row every page shows for one project (``core.project_rows``)."""
    p = c["p"]
    cards: List[dict] = []
    for lid in c["members"]:
        cards.extend(cards_by.get(lid) or [])
    cards.sort(key=lambda x: x["since"] or 0.0)
    finish = None
    if p["finish"]["statements"]:
        finish = {
            "done": c["state"]["word"] == "done",
            "since": float(c["state"].get("since") or 0.0),
        }
    lids = set(c["members"])
    return R.row(
        pid,
        p.get("name") or "",
        c["facts"],
        cards,
        p.get("people") or [],
        c["touched_at"],
        now,
        kept=not c.get("auto"),
        finish=finish,
        delivered=[
            d
            for d in _delivered()
            if d.get("lineage_id") in lids or d.get("project") == pid
        ],
        looked_at=float((_load().get("looked") or {}).get(pid) or 0.0),
        tickets=T.counts(p, c["facts"]),
    )


def _tied_to(p: dict, facts: List[dict]) -> dict:
    """What a project is tied to, each a link where there is one: its pull
    requests (its sessions' and the ones it links) and its tickets."""
    prs: Dict[str, dict] = {}
    for s in facts:
        pr = s.get("pr") or {}
        if pr.get("url"):
            prs[pr["url"]] = {
                "url": pr["url"],
                "number": pr.get("number"),
                "merged": bool(s.get("merged_at")),
            }
    for url in (p.get("links") or {}).get("prs") or []:
        m = _PR_NUM_RX.search(url)
        prs.setdefault(
            url,
            {"url": url, "number": int(m.group(1)) if m else None, "merged": False},
        )
    tickets = T.tied(p, facts)
    if not tickets:
        # A project from before tickets were kept whole: the ids it links.
        tickets = [
            {"id": t, "name": t, "url": "", "done": False}
            for t in (p.get("links") or {}).get("tickets") or []
            if t
        ]
    return {"prs": list(prs.values()), "tickets": tickets}


def _delivered() -> List[dict]:
    """Finished work the deliverables store holds (``core.deliverables``,
    when this version has it): ``[{lineage_id, session, project, words,
    at, link}]`` as the project's "since" items; ``[]`` without it."""
    try:
        from backend.web.core import deliverables as _dl  # type: ignore
    except ImportError:
        return []
    try:
        got = _dl.since(0.0)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for d in got or []:
        if not isinstance(d, dict) or not _isnum(d.get("at")):
            continue
        who = W.clean(d.get("session"), 120) or "a session"
        out.append(
            {
                "text": "%s: %s" % (who, W.clean(d.get("words"), 400) or "finished"),
                "session": who,
                "lineage_id": str(d.get("lineage_id") or ""),
                "project": str(d.get("project") or ""),
                "at": float(d["at"]),
                "link": W.clean(d.get("link"), 600),
            }
        )
    return out


def looked(pid: str) -> None:
    """The person opened project ``pid`` now: "Since you last looked"
    counts from here. Kept on this computer only (``looked``, never
    synced); a derived project's mark is kept under its ``o-`` id."""
    pid = str(pid or "")
    if not (_PID_RX.match(pid) or _OID_RX.match(pid)):
        raise ProjectError("No such project.", 404, "no_project")
    now = time.time()

    def apply(d: dict) -> None:
        marks = d.setdefault("looked", {})
        marks[pid] = now
        if len(marks) > MAX_PROJECTS * 4:
            for old in sorted(marks, key=lambda k: marks[k])[: len(marks) // 4]:
                marks.pop(old, None)

    _mutate(apply, person=False)
    _bump()


def _remember_seen(pending: Dict[str, float]) -> None:
    def apply(d: dict) -> None:
        for k, v in pending.items():
            d["seen"].setdefault(k, v)
        if len(d["seen"]) > 4000:
            for old in sorted(d["seen"], key=lambda k: d["seen"][k])[:1000]:
                d["seen"].pop(old, None)

    try:
        _mutate(apply, person=False)
    except OSError as err:
        _log_error("projects: keeping first-seen times failed: %v", err)


def _gone_holder(
    lid: str, item: Optional[dict], members: Dict[str, Dict[str, dict]]
) -> Optional[dict]:
    """A member whose session has no row here (closed, on a computer that
    is off, or gone) but whose work is not merged: it still holds a point's
    merged proof back (day-two audit: a point read true, the project Done,
    once the session with the unmerged half was closed). Only what serving
    a statement reads; None when nothing shows unmerged work (no work item,
    merged, set aside) or the person deleted it (the work was thrown away)."""
    if not isinstance(item, dict) or not item:
        return None
    if _isnum(item.get("set_aside_at")) and float(item["set_aside_at"]) > 0:
        return None
    try:
        from backend.web.core import work_open as _wo

        if _wo.merged_at_of(item):
            return None
    except Exception:  # noqa: BLE001 — unknown is not unmerged
        return None
    recs = [ms[lid] for ms in members.values() if lid in ms]
    if any(m.get("ended") == "deleted" for m in recs):
        return None
    title = next((m.get("title") for m in recs if m.get("title")), None)
    return {
        "lineage_id": lid,
        "title": W.clean(title or item.get("title"), 120),
        "gone": True,
        "working": False,
        "unshipped": True,
        "pr": None,
        "merged_at": 0.0,
        "deployed_at": 0.0,
        "deploy_until": 0.0,
        "you_said_at": 0.0,
        "live": None,
        "check": None,
        "report": None,
        "card": None,
    }


def _compute_one(
    p: dict,
    mine: Dict[str, dict],
    facts: Dict[str, dict],
    members: Dict[str, Dict[str, dict]],
    now: float,
    ghosts: Optional[Dict[str, dict]] = None,
) -> dict:
    fin = p["finish"]
    agreed = bool(fin["agreed"])
    sfacts = [facts[l] for l in mine if l in facts]
    deployed_at = max((s["deployed_at"] for s in sfacts), default=0.0)
    statements = []
    for i, st in enumerate(fin["statements"]):
        serving = st.get("sessions") or []
        sess = (
            [facts[l] for l in serving if l in facts and l in mine]
            if serving
            else sfacts
        )
        # A member gone from here with its work unmerged still holds it.
        held = [
            (ghosts or {})[l]
            for l in (serving or list(mine))
            if l in (ghosts or {}) and l in mine
        ]
        statements.append(
            F.statement_view(st, i + 1, sess + held, now, agreed, deployed_at)
        )
    count = F.count(statements, agreed)
    state = F.project_state(
        statements,
        agreed,
        sfacts,
        now,
        had_work=bool(mine),
        agreed_at=float(fin.get("agreed_at") or 0.0) if agreed else 0.0,
    )
    touched = max(
        [s["touched_at"] for s in sfacts]
        + [float((p.get("made") or {}).get("at") or 0.0)]
        + [float(fin.get("agreed_at") or 0.0)]
    )
    if not state.get("since"):
        state["since"] = touched  # nothing open to date it: when last touched
    if state["word"] == "no_finish" or state.get("why") == "start":
        state["fact"]["at"] = state["since"]
        state["fact"]["age_s"] = F.age_s(state["since"], now)
        state["fact"]["open"] = {"hash": "#projects/%s/finish-line" % p["id"]}
    words = W.state_words(state, count, now)
    who_waits = [x["name"] for x in p.get("people") or []]
    born = [float((p.get("made") or {}).get("at") or 0.0)] + [
        float(s.get("created_at") or 0.0) for s in sfacts
    ]
    born = [b for b in born if b > 0]
    est = F.estimate(statements, agreed, sfacts, min(born) if born else 0.0, now)
    return {
        "p": p,
        "statements": statements,
        "count": count,
        "state": state,
        "words": words,
        "facts": sfacts,
        "touched_at": touched,
        "who_waits": who_waits,
        "members": mine,
        "estimate": est,
    }


def _estimate_dto(c: dict) -> dict:
    """The estimate as the page shows it: ``{kind, short, basis, text,
    left_s, yours_points}`` — words with their basis, never a bare date."""
    est = c["estimate"]
    words = W.estimate_words(est)
    return {
        "kind": est["kind"],
        "short": words["short"],
        "basis": words["basis"],
        "text": words["text"],
        "left_s": int(est.get("left_s") or 0),
        "yours_points": int((est.get("yours") or {}).get("points") or 0),
    }


def _state_dto(c: dict, now: float) -> dict:
    st = c["state"]
    since = float(st.get("since") or 0.0)
    # Worded as of ``now``, as the page's other sentences are: the board is
    # built on events, and its own words said "Waiting on you · a moment"
    # above "Your move, waiting 2 min" for the same wait (fault 13).
    words = W.state_words(st, c["count"], now)
    out = {
        "word": st["word"],
        "label": words["label"],
        "reason": words["reason"],
        "since": since,
        "age_s": F.age_s(since, now),
        "whose_move": dict(st["whose_move"]),
        "fact": st["fact"],
    }
    wm = out["whose_move"]
    if wm.get("who") not in (None, "you"):
        w = st.get("wait") or {}
        wm["reminder"] = W.reminder(wm["who"], str(w.get("what") or ""))
    return out


def _summary_row(pid: str, c: dict, now: float) -> dict:
    return {
        "id": pid,
        "name": c["p"].get("name") or "",
        "state": _state_dto(c, now),
        "count": c["count"],
        "statements_dots": [s["state"] for s in c["statements"]],
        "who_waits": c["who_waits"],
        "estimate": _estimate_dto(c),
        "owed": None,
        "touched_at": c["touched_at"],
        "touched_age_s": F.age_s(c["touched_at"], now),
        "touched_words": W.age_words(c["touched_at"], now),
    }


def _fingerprint(c: dict) -> str:
    parts = [
        c["p"].get("name"),
        c["state"]["word"],
        c["words"]["label"],
        c["words"]["reason"],
        c["count"],
        [(s["id"], s["state"], s["missing"]) for s in c["statements"]],
        sorted(c["members"]),
        # Each member's line ("Idle", "Working", gone, how it ended): a
        # Delete from the page changed only this, and no page heard of it.
        sorted((str(s.get("title") or ""), _work_line(s)) for s in c["facts"]),
        sorted((lid, m.get("ended") or "") for lid, m in c["members"].items()),
        c["who_waits"],
        W.estimate_words(c["estimate"])["text"],
    ]
    return hashlib.sha1(
        json.dumps(parts, sort_keys=True, default=str).encode()
    ).hexdigest()


def _bump() -> None:
    with _LOCK:
        _STATE["gen"] = int(_STATE["gen"]) + 1  # type: ignore[arg-type]


def _key() -> tuple:
    return (_CACHE.get("sig"), _STATE["gen"])


def _board(with_cards: bool = True) -> dict:
    """The computed board, recomputed only after an event or a store
    change. ``with_cards=False`` is the cheaper board the card line is read
    from (a line does not depend on the cards, and a card being built must
    never build the cards again); each is cached on its own. Re-entrant
    calls get the last board rather than building again."""
    _load()
    key = (_key(), with_cards)
    slot = "board" if with_cards else "board_lines"
    with _LOCK:
        if _STATE.get(slot) is not None and _STATE.get(slot + "_key") == key:
            return _STATE[slot]  # type: ignore[return-value]
        if getattr(_BUILDING, "on", False):
            last = _STATE.get(slot) or _STATE.get("board")
            return last or {"projects": {}, "members": {}, "facts": {}, "rows": []}  # type: ignore[return-value]
    _BUILDING.on = True
    try:
        now = time.time()
        board = _compute(_gather(with_cards), now)
        board["at"] = now
    finally:
        _BUILDING.on = False
    with _LOCK:
        _STATE[slot] = board
        _STATE[slot + "_key"] = (_key(), with_cards)
        _STATE["index"] = None
    return board


def _aged(obj, now: float):
    """Every Fact in ``obj`` with its ``age_s`` as of ``now`` (the board is
    built on events; an answer says how old each fact is when it is sent)."""
    if isinstance(obj, dict):
        out = {k: _aged(v, now) for k, v in obj.items()}
        if "age_s" in out and _isnum(out.get("at")):
            out["age_s"] = F.age_s(out["at"], now)
        return out
    if isinstance(obj, list):
        return [_aged(v, now) for v in obj]
    return obj


def board_list() -> dict:
    """``GET /api/projects``."""
    return _aged(_board_list(), time.time())


def _fresh_rows(b: dict, now: float) -> List[dict]:
    """Every project's row worded as of ``now`` (the board is built on
    events; an age in it would go stale), in the list's order."""
    cards_by = b.get("cards_by") or {}
    rows = [
        dict(_summary_row(pid, c, now), **_row_of(pid, c, cards_by, now))
        for pid, c in b["projects"].items()
    ]
    rows.sort(key=R.sort_key)
    return rows


def _not_in_project(cards: List[dict], rows: List[dict]) -> int:
    """How many of the Needs you count's cards (core.needs_you: every card
    in a band) belong to no project."""
    from backend.web.core import needs_you as _needs_you

    held = {c.get("id") for r in rows for c in r.get("cards") or []}
    bands = set(_needs_you.BAND_ORDER)
    return sum(
        1
        for c in cards
        if isinstance(c, dict)
        and str(c.get("band") or "") in bands
        and c.get("id") not in held
    )


def _board_list() -> dict:
    """``GET /api/projects`` (w200): one row a project, the ones waiting on
    the person first, then working, idle and done; a project done more than
    a day ago comes ``folded`` (the page shows them under "Done earlier")."""
    now = time.time()
    b = _board()
    rows = _fresh_rows(b, now)
    summary = {g: 0 for g in R.GROUP_ORDER}
    for r in rows:
        summary[r["group"]] += 1
    heard = [
        float(s["heard_at"])
        for c in b["projects"].values()
        for s in c["facts"]
        if s.get("heard_at")
    ]
    quiet = sorted(
        {
            str(s.get("device_label") or s.get("device"))
            for c in b["projects"].values()
            for s in c["facts"]
            if s.get("quiet")
        }
    )
    return {
        "projects": rows,
        "summary": summary,
        "knows": dict(KNOWS),
        # Always empty: nothing is offered any more; a page from an older
        # version (a cached app) still reads the list.
        "offers": [],
        "needs_you": sum(r["needs_you"] for r in rows),
        # Cards in the Needs you count that no project holds, so the rows
        # plus this add up to the nav's number ("Not in a project: 2").
        "not_in_project": _not_in_project(b.get("cards") or [], rows),
        "done_earlier": sum(1 for r in rows if r["folded"] and r["group"] == "done"),
        "quiet": sum(1 for r in rows if r["folded"] and r["group"] == "idle"),
        "as_of": now,
        "oldest_fact_age_s": int(max((now - h for h in heard), default=0.0)),
        "devices_quiet": quiet,
    }


def now_lines() -> dict:
    """``GET /api/projects/now``: Home's project lines, the projects with
    anything live, in the Projects page's order and words:
    ``{"projects": [{id, name, status, needs_you, needs_you_hash, hash,
    group}]}``."""
    now = time.time()
    rows = _fresh_rows(_board(), now)
    return {"projects": [R.now_line(r) for r in rows if r["live"]]}


def _ship_act(c: dict, rows: List[dict]) -> dict:
    """The button when the work is done and not merged: ``{label, hash,
    ship}``. The page opens the session's diff, where it ships (as the top
    box's "ship X" does: nothing ships from here); ``hash`` is its card in
    Needs you, for a page that does not know ``ship``."""
    s = c["state"].get("ship") or {}
    title = ""
    lid = str(s.get("lineage_id") or "")
    for r in rows:
        if _lid(r) == lid:
            title = str(r.get("title") or "")
    if not title:
        return _stuck_act(c, rows)
    name = str(s.get("title") or title)
    return {
        "label": "Open %s to ship it" % name,
        "hash": "#needs-you/%s" % title,
        "ship": title,
    }


def _stuck_act(c: dict, rows: List[dict]) -> dict:
    """The button a Stuck project's "In the way" box carries: ``{label,
    hash}``. Nobody's move, so the person's: open the session the work
    stopped in (the one whose deploy is late, else the last one touched)
    while it is still open here, else start a new one. An agreed finish
    line no session has moved on since (or that none is on yet) carries the
    same button: the move is to send one on it."""
    live = {_lid(r): r for r in rows if _lid(r)}
    late = c["state"].get("late") or {}
    lids = [str(late.get("lineage_id") or "")] + [
        str(s.get("lineage_id") or "")
        for s in sorted(c["facts"], key=lambda s: -float(s.get("touched_at") or 0.0))
    ]
    for lid in lids:
        if lid and lid in c["members"] and lid in live:
            label = "Open the merged session" if late else "Open the last session"
            return {
                "label": label,
                "hash": "#needs-you/%s" % str(live[lid].get("title") or ""),
            }
    return {"label": "Start a new session", "hash": "#new"}


def project_view(pid: str) -> dict:
    """``GET /api/project/{id}``; raises ProjectError 404 ``no_project``."""
    return _aged(_project_view(pid), time.time())


def _project_view(pid: str) -> dict:
    if pid not in projects() and not _OID_RX.match(str(pid or "")):
        raise ProjectError("No such project.", 404, "no_project")
    now = time.time()
    b = _board()
    c = b["projects"].get(pid)
    if c is None:
        raise ProjectError("No such project.", 404, "no_project")
    row = _row_of(pid, c, b.get("cards_by") or {}, now)
    p = c["p"]
    fin = p["finish"]
    st = _state_dto(c, now)
    card = c["state"].get("card")
    in_the_way = {
        # The box's own words: its head already says "In the way · your
        # move", and the lede says the whole sentence once.
        "text": W.in_the_way_box(c["state"], c["count"], now),
        "whose_move": st["whose_move"],
    }
    if card:
        in_the_way["card"] = {
            "id": card["id"],
            "hash": card["hash"],
            "if_no_answer": "it waits",
        }
    if c["state"].get("why") == "ship":
        in_the_way["act"] = _ship_act(c, b["rows"])
    elif c["state"].get("word") == "stuck" or c["state"].get("why") in (
        "agreed",
        "start",
    ):
        in_the_way["act"] = _stuck_act(c, b["rows"])
    working = [s for s in c["facts"] if s.get("working")]
    others = {
        lid: [
            {"id": q, "name": b["projects"][q]["p"].get("name")}
            for q, ms in b["members"].items()
            if q != pid and lid in ms and q in b["projects"]
        ]
        for lid in c["members"]
    }
    work = []
    for lid, m in c["members"].items():
        s = b["facts"].get(lid)
        how = m.get("how") or "certain"
        entry = {
            "lineage_id": lid,
            "title": (s or {}).get("title") or m.get("title") or None,
            # The computer only when it is another one ("on mac-mini").
            "device": (
                ((s or {}).get("device_label") or (s or {}).get("device") or None)
                if (s or {}).get("device")
                else None
            ),
            # The sessions list's marks: a card is "asks", merged "landed".
            "state_icon": (
                "asks"
                if (s or {}).get("card")
                else (
                    "landed"
                    if (s or {}).get("merged_at")
                    else (s or {}).get("state_icon") or "gone"
                )
            ),
            "line": _work_line(s, m),
            "joined": "certain" if how == "person" else how,
        }
        if how in ("prompt", "topic") and m.get("why"):
            entry["why"] = m["why"]
        if others.get(lid):
            entry["also_in"] = others[lid]
        work.append(entry)
    unknown = []
    if not p.get("people"):
        unknown.append("Nobody named as waiting for it")
    if not fin["statements"]:
        unknown.append("No finish line yet")
    if any(s.get("quiet") for s in c["facts"]):
        unknown.append(
            "Some computers are not answering; their sessions are as last heard"
        )
    proposed_by = fin.get("proposed_by") or {"session": None, "from": []}
    return {
        "id": pid,
        "name": p.get("name") or "",
        "kept": not c.get("auto"),
        "row": row,
        "left": R.left(
            R.progress(c["facts"], now, T.counts(p, c["facts"])), c["statements"]
        ),
        "tied_to": _tied_to(p, c["facts"]),
        "go": R.go_to(c["facts"], row["cards"]),
        "history": R.history(c["facts"], now),
        "state": st,
        "count": c["count"],
        "touched_at": c["touched_at"],
        "touched_age_s": F.age_s(c["touched_at"], now),
        "touched_words": W.age_words(c["touched_at"], now),
        "lede": W.lede(pid, c["statements"], c["count"], c["state"], c["facts"], now),
        "estimate": _estimate_dto(c),
        "limit": _limit_dto(pid, c, now),
        "in_the_way": in_the_way,
        "now": {
            "text": W.now_words(c["facts"]),
            "sessions": [s["lineage_id"] for s in working],
        },
        "next": {
            "text": W.box_words(
                W.next_words(c["statements"], c["state"], now), "Next: "
            )
        },
        "statements": [
            (
                dict(x, unchecked_words=W.day_words(x["unchecked_since"], now))
                if x.get("unchecked_since")
                else x
            )
            for x in c["statements"]
        ],
        "finish_line": dict(
            {
                "agreed": bool(fin["agreed"]),
                "agreed_at": fin.get("agreed_at"),
                "agreed_words": W.day_words(fin.get("agreed_at") or 0.0, now),
                "proposed_by": proposed_by,
                "edits": fin.get("edits") or [],
            },
            **(
                {"ask": W.finish_question((p.get("made") or {}).get("prompt") or "")}
                if not fin["statements"]
                else {}
            ),
        ),
        "people": [_person_dto(x, now) for x in p.get("people") or []],
        "knows": dict(KNOWS),
        "decisions": decisions_of(pid, now),
        "work": work,
        "unknown": unknown,
    }


#: Sessions that run in a folder MindFlock made, with no project of their
#: own: files another computer sent (``…/inbox/<computer>/<transfer id>``)
#: and General (``…/general/<name>``, a chat with no repository). Their
#: folder names nothing a person knows, so no project is offered from them
#: or named after them.
_RECEIVED_RX = re.compile(
    r"[/\\]inbox[/\\][^/\\]+[/\\]\d{8}-\d{6}-[0-9a-f]{8}(?:[/\\]|$)", re.I
)
_GENERAL_RX = re.compile(r"[/\\]\.mindflock[^/\\]*[/\\]general[/\\][^/\\]+[/\\]?$")
PLACE_NAMES = {"received": "Received files", "general": "General"}


def _place(row: dict) -> str:
    """``"received"``, ``"general"`` or "" (:data:`PLACE_NAMES`)."""
    row = row or {}
    where = [str(row.get(k) or "") for k in ("path", "repo")]
    task = str(row.get("task") or "")
    if any(_RECEIVED_RX.search(w) for w in where) or (
        W.system_line(task) and "Files from MindFlock" in task[:60]
    ):
        return "received"
    if any(_GENERAL_RX.search(w) for w in where):
        return "general"
    if not row.get("device"):
        from backend.session import general as _general

        # Only a whole path: a row's ``repo`` is often the repository's bare
        # name ("shop"), which a realpath would read against the server's
        # own folder.
        if any(w and os.path.isabs(w) and _general.IsGeneralFolder(w) for w in where):
            return "general"
    return ""


def _repo_name(row: dict) -> str:
    """The repository's short name for a project name ("shop"), or "": none
    for a folder MindFlock made (:func:`_place`) or one named by an id."""
    repo = str((row or {}).get("repo") or "").rstrip("/\\")
    if not repo or _place(row):
        return ""
    return W.folder_name(repo.rsplit("/", 1)[-1].rsplit("\\", 1)[-1])


#: What the facts can tell yet. ``waiting_on_people``: "Waiting on <name>"
#: needs a session row field naming whom it waits on (``waiting_on: [{who,
#: since, last_asked_at, what}]``, from a PR's requested reviewers or a
#: ticket's assignee). No row carries one, so the word never comes from live
#: data: the summary has no ``other`` count and a page must not offer it.
KNOWS = {"waiting_on_people": False}


def _empty_summary() -> dict:
    summary = {"stuck": 0, "you": 0, "no_finish": 0, "track": 0, "done_week": 0}
    if KNOWS["waiting_on_people"]:
        summary["other"] = 0
    return summary


#: How a member's session ended here (:func:`note_ended`), in the page's
#: words once it is gone: "Not open on any computer that answers" said a
#: computer was off when the person had deleted it (u10's phone walk).
ENDED_WORDS = {
    "deleted": "Deleted: its folder is in Left over",
    "closed": "Closed: Recently closed can reopen it",
}


def _work_line(s: Optional[dict], m: Optional[dict] = None) -> str:
    if s is None:
        ended = (m or {}).get("ended")
        if ended in ENDED_WORDS:
            return ENDED_WORDS[ended]
        return "Not open on any computer that answers"
    if s.get("card"):
        return "Needs you"
    if s.get("working"):
        return "Working"
    if s.get("check") and s["check"]["state"] == "failed":
        return "The live check failed"
    if s.get("deployed_at"):
        return "Deployed"
    if s.get("merged_at"):
        return "Merged"
    if s.get("pr"):
        return "Pull request open"
    return "Idle"


# --------------------------------------------------------------------------- #
# The project line on a card or a row
# --------------------------------------------------------------------------- #
def _ranks(board: dict) -> Dict[str, int]:
    """Each project's place in the Projects list's own order (slipping
    first): a card's project line carries it, so Needs you can group by
    project in that order."""
    ranked = sorted(
        (q for q in board["projects"] if not board["projects"][q].get("auto")),
        key=lambda q: R.sort_key(board["projects"][q]["row"]),
    )
    return {q: i for i, q in enumerate(ranked)}


def _line_index() -> dict:
    """``{"lines": {lineage_id: line}, "by_title": {title: lineage_id}}``
    from the last board (built without cards when there is none yet, so a
    card being built never waits on the cards)."""
    key = _key()
    with _LOCK:
        if _STATE["index"] is not None and _STATE["index_key"] == key:
            return _STATE["index"]  # type: ignore[return-value]
        board = _STATE["board"]
        fresh = _STATE["board_key"] == (key, True)
    if board is None or not fresh:
        board = _board(with_cards=False)
    lines: Dict[str, List[dict]] = {}
    rank = _ranks(board)
    now = time.time()
    for pid, c in board["projects"].items():
        if c.get("auto"):
            continue  # a card's project line names kept projects only
        statements = c["statements"]
        waiting = c["who_waits"]
        # The state as the Projects page words it, without the age (a line is
        # cached until something changes; an age would go stale in it).
        label = W.state_words(c["state"], c["count"], now)["label"]
        for lid in c["members"]:
            serving = [s for s in statements if lid in s["sessions"]]
            pick = next((s for s in serving if s["state"] != "true"), None)
            if pick is None and serving:
                pick = serving[-1]
            line = {
                "id": pid,
                "name": c["p"].get("name") or "",
                "statement": None,
                "behind": "",
                "proposed": c["count"]["proposed"],
                "state": label.split(" · ")[0],
                "state_word": c["state"].get("word") or "stuck",
                "rank": rank[pid],
                "_count": c["count"],
            }
            if pick is not None:
                cares = [
                    x["name"]
                    for x in c["p"].get("people") or []
                    if not x.get("cares") or pick["id"] in x["cares"]
                ]
                still = [
                    s for s in statements if s["state"] != "true" and s is not pick
                ]
                line["_order"] = {
                    "last": pick["state"] != "true" and not still,
                    "waits": bool(cares or waiting),
                    "behind": len(still),
                    "n": pick["n"],
                    "open": pick["state"] != "true",
                    "names": list(cares or waiting),
                }
                line["statement"] = {
                    "id": pick["id"],
                    "n": pick["n"],
                    "of": len(statements),
                    "text": pick["text"],
                }
                line["behind"] = W.behind(pick["n"], statements, cares or waiting)
            lines.setdefault(lid, []).append(line)
    best: Dict[str, dict] = {}
    order: Dict[str, dict] = {}
    for lid, ls in lines.items():
        chosen = F.closest_to_done(ls) if len(ls) > 1 else ls[0]
        if chosen is not None:
            best[lid] = {k: v for k, v in chosen.items() if not k.startswith("_")}
            if chosen.get("_order"):
                order[lid] = chosen["_order"]
    by_title = {str(r.get("title") or ""): _lid(r) for r in board["rows"] if _lid(r)}
    index = {"lines": best, "by_title": by_title, "order": order}
    with _LOCK:
        _STATE["index"] = index
        _STATE["index_key"] = key
    return index


def project_line_for(row_or_card: dict) -> Optional[dict]:
    """The project line for a session row (``lineage_id``) or a Needs you
    card (``session.title``): ``{id, name, statement: {id, n, of, text} |
    None, behind, proposed}`` or None. A dict lookup once the board is
    built; while nobody has a project, one cached ``stat``."""
    if not isinstance(row_or_card, dict) or not has_projects():
        return None
    index = _line_index()
    lid = str(row_or_card.get("lineage_id") or "")
    if not lid:
        sess = row_or_card.get("session")
        title = str(sess.get("title") or "") if isinstance(sess, dict) else ""
        title = title or str(row_or_card.get("title") or "")
        lid = index["by_title"].get(title, "")
    line = index["lines"].get(lid) if lid else None
    return dict(line) if line else None


def lines_for(lineage_ids: Iterable[str]) -> Dict[str, Optional[dict]]:
    """``GET /api/projects/line``: one line per lineage id."""
    ids = [str(x) for x in lineage_ids if _LID_RX.match(str(x))][:200]
    if not has_projects():
        return {lid: None for lid in ids}
    index = _line_index()
    return {
        lid: (dict(index["lines"][lid]) if lid in index["lines"] else None)
        for lid in ids
    }


# --------------------------------------------------------------------------- #
# The Needs you cards: their project fields and their order (w150 contract)
# --------------------------------------------------------------------------- #
#: A card's order inside its band when it serves no project: after the cards
#: on a last open point and those a named person waits on, by age.
NO_ORDER = (1, 1, 0)


def _card_lid(card: dict, by_title: Dict[str, str]) -> str:
    sess = card.get("session") if isinstance(card.get("session"), dict) else {}
    lid = str(sess.get("lineage_id") or "")
    return lid or by_title.get(str(sess.get("title") or ""), "")


def annotate_cards(cards: List[dict]) -> None:
    """In place, on every card: ``if_no_answer`` (always), and for a card
    whose session serves a project its ``project`` line, what waits with it
    and ``_order``, the in-band order (the last open point first, then one a
    named person waits on, then more points behind it; the caller breaks ties
    by age). While nobody has a project: one cached ``stat`` in all."""
    if not has_projects():
        for c in cards:
            c.setdefault("if_no_answer", {"text": W.IF_NO_ANSWER})
        return
    index = _line_index()
    for c in cards:
        if c.get("kind") == "finish_line":
            c.setdefault("if_no_answer", {"text": W.if_no_answer_finish()})
            continue
        lid = _card_lid(c, index["by_title"])
        line = index["lines"].get(lid) if lid else None
        if line is None:
            c.setdefault("if_no_answer", {"text": W.IF_NO_ANSWER})
            continue
        c["project"] = dict(line)
        o = index["order"].get(lid)
        if o is None:
            c["if_no_answer"] = {"text": W.IF_NO_ANSWER}
            continue
        c["_order"] = (0 if o["last"] else 1, 0 if o["waits"] else 1, -o["behind"])
        c["if_no_answer"] = {
            "text": W.if_no_answer(
                o["n"] if o["open"] else 0, line["proposed"], o["names"]
            )
        }


def card_order(card: dict) -> tuple:
    """The in-band order key :func:`annotate_cards` left (``NO_ORDER``
    for a card that serves no project)."""
    o = card.get("_order")
    return o if isinstance(o, tuple) else NO_ORDER


def finish_line_asks() -> List[dict]:
    """Nothing (w200): a finish line is optional and never asked for; a
    person adds one from the project's menu when they want one. Kept so an
    older caller (``decisions.build(finish_lines=)``) still reads a list."""
    return []


# --------------------------------------------------------------------------- #
# Actions
# --------------------------------------------------------------------------- #
def _live_or_404(data: dict, pid: str) -> dict:
    p = data["projects"].get(pid)
    if p is None or pid in data["gone"] or p.get("name") is None:
        raise ProjectError("No such project.", 404, "no_project")
    return p


def _clean_lids(items: object) -> List[str]:
    out = []
    for x in items if isinstance(items, list) else []:
        x = str(x or "").strip()
        if _LID_RX.match(x) and x not in out:
            out.append(x)
    return out[:MAX_MEMBERS]


def make(
    *,
    offer_id: str = "",
    name: str = "",
    sessions: object = None,
    from_prompt: str = "",
    propose: bool = True,
) -> str:
    """Make a project → its id. From a derived project (``offer_id``, the
    id :func:`derive` gives it), or from a name and sessions (and the
    prompt it came from, which proposes the finish line). ``propose=False``
    proposes nothing: no finish line, nobody waiting (a derived project a
    person renamed, merged or gave a "reports to" is kept as it was)."""
    rows = _rows()
    prompt = W.clean(from_prompt, 2000)
    lids: List[str] = []
    via = "you"
    base_repo = ""
    if offer_id:
        offer = derived_one(offer_id, rows)
        if offer is None:
            raise ProjectError("That project is gone.", 404, "no_offer")
        lids = [s["lineage_id"] for s in offer["sessions"]]
        name = name or offer["name"]
        base_repo = offer["repo"].lower() if offer.get("base") else ""
        by_lid = {_lid(r): r for r in rows}
        prompt = prompt or next(
            (
                W.clean(by_lid[l].get("task"), 2000)
                for l in lids
                if l in by_lid and by_lid[l].get("task")
            ),
            "",
        )
        via = "offer"
    else:
        lids = _clean_lids(sessions)
        if not prompt:
            # made by hand from sessions: the first one's prompt proposes
            # the finish line, as an offer's would
            have = {_lid(r): r for r in rows}
            prompt = next(
                (
                    W.clean(have[l].get("task"), 2000)
                    for l in lids
                    if l in have and have[l].get("task")
                ),
                "",
            )
    by_lid = {_lid(r): r for r in rows}
    repo = next(
        (_repo_name(by_lid[l]) for l in lids if l in by_lid and _repo_name(by_lid[l])),
        "",
    )
    name = W.clean(name, W.NAME_CHARS) or W.name_from(prompt, repo)
    if not name:
        # Made from received files or General sessions only: that place's
        # name, never the transfer's id.
        places = {_place(by_lid[l]) for l in lids if l in by_lid}
        name = PLACE_NAMES.get(places.pop(), "") if len(places) == 1 else ""
    if not name:
        raise ProjectError("Give the project a name.", 400, "no_name")
    kinds = _default_kinds([by_lid[l] for l in lids if l in by_lid])
    statements = []
    for s in W.statements_from_prompt(prompt, kinds) if propose else []:
        statements.append(dict(s, id=new_statement_id(), **{"from": "prompt"}))
    pid = new_project_id()
    now = time.time()
    first = next((by_lid[l] for l in lids if l in by_lid), None)
    people = (
        [dict(x, cares=[], **{"from": "prompt"}) for x in W.people_from(prompt)]
        if propose
        else []
    )

    def apply(data: dict) -> None:
        if len(data["projects"]) >= MAX_PROJECTS:
            raise ProjectError(
                "There are already %d projects; delete one first." % MAX_PROJECTS,
                409,
                "too_many",
            )
        data["projects"][pid] = _norm_project(
            pid,
            {
                "name": name,
                "made": {"at": now, "from": via, "prompt": prompt},
                "finish": {
                    "statements": statements,
                    "agreed": False,
                    "proposed_by": {
                        "session": W.clean(
                            (first or {}).get("display_title")
                            or (first or {}).get("title"),
                            80,
                        )
                        or None,
                        "from": ["prompt"] if statements else [],
                    },
                },
                "people": people,
            },
        )
        ms = data["members"].setdefault(pid, {})
        for lid in lids:
            ms[lid] = _norm_member(
                {
                    "how": "person" if via == "you" else "certain",
                    "at": now,
                    "title": _title_of(by_lid.get(lid)),
                }
            )
        if offer_id and base_repo:
            # A repository's own project: its lone sessions, now and later,
            # sit in it (derive's ``joins``); nothing to hide.
            data["projects"][pid]["links"]["repos"] = [base_repo]
        elif offer_id:
            data["not_one"][offer_id] = now  # kept: never derived again

    _mutate(apply)
    _changed([pid] + ([offer_id] if offer_id else []))
    if prompt and propose and W.model_on():
        threading.Thread(
            target=_sharpen, args=(pid, prompt), daemon=True, name="project-words"
        ).start()
    return pid


def _sharpen(pid: str, prompt: str) -> None:
    """The model's sharper finish line replaces the template one, only while
    nobody has agreed or edited it."""
    lines = W.model_statements(pid, prompt)
    if not lines:
        return

    def apply(data: dict) -> None:
        p = data["projects"].get(pid)
        if p is None or p["finish"]["agreed"] or p["finish"].get("edits"):
            return
        if any(
            s.get("from") not in ("prompt", None) for s in p["finish"]["statements"]
        ):
            return
        p["finish"]["statements"] = [
            dict(s, id=new_statement_id(), **{"from": "model"}) for s in lines
        ]
        p["finish"].setdefault("proposed_by", {"session": None, "from": []})
        if "model" not in p["finish"]["proposed_by"]["from"]:
            p["finish"]["proposed_by"]["from"].append("model")

    try:
        _mutate(apply)
        _changed([pid])
    except Exception as err:  # noqa: BLE001
        _log_error("projects: the model's finish line failed: %v", err)


def not_one(offer_id: str) -> None:
    if not _OID_RX.match(str(offer_id or "")):
        raise ProjectError("offer_id names an offer.", 400, "bad_offer")
    now = time.time()

    def apply(data: dict) -> None:
        data["not_one"][offer_id] = now

    _mutate(apply)


def kept_id(pid: str) -> str:
    """``pid`` as a kept project's id: a kept project's own, or a derived
    project stored now as it is (its name and sessions, nothing proposed),
    so a person's change to it lasts. 404 ``no_project`` for neither."""
    pid = str(pid or "")
    if pid in projects():
        return pid
    if _OID_RX.match(pid) and derived_one(pid) is not None:
        return make(offer_id=pid, propose=False)
    raise ProjectError("No such project.", 404, "no_project")


def not_a_project(pid: str) -> None:
    """ "Not a project", from a project's menu: a derived one is never shown
    again; a kept one goes (its sessions stay) and the groups its sessions
    would form are never shown either."""
    pid = str(pid or "")
    if _OID_RX.match(pid) and pid not in projects():
        not_one(pid)
        _changed([pid])
        return
    data = _load()
    _live_or_404(data, pid)
    rows = _rows()
    lids = set(memberships(rows, data).get(pid) or {})
    delete(pid)
    ids = [
        d["offer_id"]
        for d in derive(rows)
        if lids & {s["lineage_id"] for s in d["sessions"]}
    ]
    ids += [_offer_id(l) for l in lids]
    now = time.time()

    def apply(d: dict) -> None:
        for i in ids:
            d["not_one"][i] = now

    if ids:
        _mutate(apply)
    _changed([pid] + ids)


def merge(pid: str, into: str) -> str:
    """Every session of ``pid`` moves into ``into`` and ``pid`` goes (a
    derived one is stored first, so the move lasts) → the kept id of
    ``into``."""
    if str(pid) == str(into):
        raise ProjectError("Pick another project to merge it into.", 400, "same")
    target = kept_id(into)
    src = kept_id(pid)
    lids = list(_board(with_cards=False)["members"].get(src) or {})
    for lid in lids:
        move(src, lid, target)
    delete(src)
    _changed([pid, src, target])
    return target


def split(pid: str, lineage_id: str, name: str = "") -> str:
    """One session of ``pid`` becomes a project of its own (named ``name``,
    else after the session) → the new project's id."""
    lid = str(lineage_id or "")
    if not _LID_RX.match(lid):
        raise ProjectError("lineage_id names the session.", 400, "bad_session")
    src = kept_id(pid)
    row = next((r for r in _rows() if _lid(r) == lid), None)
    title = W.clean(
        name or (row or {}).get("display_title") or (row or {}).get("title"),
        W.NAME_CHARS,
    )
    new = make(name=title or "Split off", sessions=[lid], propose=False)
    move(src, lid, new)
    return new


def move(pid: str, lineage_id: str, to: Optional[str]) -> List[str]:
    """A person moves one session out of ``pid`` and, with ``to``, into
    another project (``to == pid`` keeps it where automatic joining put
    it). Automatic joining never moves it back. → the changed ids."""
    lid = str(lineage_id or "")
    if not _LID_RX.match(lid):
        raise ProjectError("lineage_id names the session.", 400, "bad_session")
    to = str(to) if to else None
    now = time.time()
    title = _title_of(next((r for r in _rows() if _lid(r) == lid), None))

    def apply(data: dict) -> None:
        _live_or_404(data, pid)
        if to is not None:
            if to not in data["projects"] or to in data["gone"]:
                raise ProjectError("No such project to move it to.", 404, "no_project")
        here = {"how": "person", "at": now, "title": title}
        if to == pid:
            data["members"].setdefault(pid, {})[lid] = _norm_member(here)
            return
        data["members"].setdefault(pid, {})[lid] = _norm_member(dict(here, out=True))
        if to is not None:
            data["members"].setdefault(to, {})[lid] = _norm_member(here)

    _mutate(apply)
    changed = [pid] + ([to] if to and to != pid else [])
    _changed(changed)
    return changed


def edit_statements(
    pid: str,
    payload: dict,
    *,
    person: bool,
    agent_session: str = "",
) -> None:
    """Agree to the finish line, or edit it.

    Only a person agrees or edits an agreed one. An agent may propose
    statements (edit / remove while it is only proposed) for a project
    that holds its own session (``agent_session``: its title), nothing
    more. A statement without a way to prove it is refused (400
    ``no_proof_kind``)."""
    payload = payload if isinstance(payload, dict) else {}
    agree = payload.get("agree") is True
    edits = payload.get("edit") if isinstance(payload.get("edit"), list) else []
    removes = [str(x) for x in payload.get("remove") or [] if isinstance(x, str)]
    if not agree and not edits and not removes:
        raise ProjectError("Send agree, edit or remove.", 400, "nothing")
    if not person:
        if agree:
            raise ProjectError(
                "Only a person agrees to a finish line.", 403, "person_only"
            )
        rows = _rows()
        row = next(
            (r for r in rows if str(r.get("title") or "") == agent_session), None
        )
        if row is None or _lid(row) not in memberships(rows).get(pid, {}):
            raise ProjectError(
                "An agent may only propose statements for a project that holds its own session.",
                403,
                "person_only",
            )
    clean_edits = []
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            raise ProjectError(
                "Each edit is {id?, text, proof_kinds}.", 400, "bad_edit"
            )
        sid = str(e.get("id") or "")
        if sid and not _SID_RX.match(sid):
            raise ProjectError("Not a statement id.", 400, "bad_edit", id=sid)
        text = W.clean(e.get("text"), W.STATEMENT_CHARS)
        if not text:
            raise ProjectError(
                "A statement needs words.", 400, "no_text", id=sid or None, n=i + 1
            )
        kinds = F.valid_kinds(e.get("proof_kinds") or [])
        if not kinds:
            raise ProjectError(
                "How would we know? Give each statement a way to prove it: "
                "merged, deployed, checked_live, you_said or test.",
                400,
                "no_proof_kind",
                id=sid or None,
                n=i + 1,
            )
        clean_edits.append({"id": sid, "text": text, "proof_kinds": kinds})
    now = time.time()
    lid = ""
    if not person:
        lid = next(
            (_lid(r) for r in _rows() if str(r.get("title") or "") == agent_session), ""
        )

    def apply(data: dict) -> None:
        p = _live_or_404(data, pid)
        fin = p["finish"]
        if not person and fin["agreed"]:
            raise ProjectError(
                "The finish line is agreed; only a person changes it now.",
                403,
                "person_only",
            )
        stmts = {s["id"]: s for s in fin["statements"]}
        order = [s["id"] for s in fin["statements"]]
        for sid in removes:
            if sid in stmts:
                stmts.pop(sid)
                order.remove(sid)
                if person:
                    fin["edits"].append({"at": now, "text": "Removed a point"})
        for e in clean_edits:
            if e["id"] and e["id"] in stmts:
                stmts[e["id"]] = dict(
                    stmts[e["id"]], text=e["text"], proof_kinds=e["proof_kinds"]
                )
                if person:
                    fin["edits"].append({"at": now, "text": "Changed: " + e["text"]})
            else:
                if len(order) >= MAX_STATEMENTS:
                    raise ProjectError(
                        "A finish line holds at most %d statements." % MAX_STATEMENTS,
                        400,
                        "too_many",
                    )
                sid = new_statement_id()
                rec = {
                    "id": sid,
                    "text": e["text"],
                    "proof_kinds": e["proof_kinds"],
                    "from": "you" if person else "agent",
                }
                if lid:
                    rec["sessions"] = [lid]
                stmts[sid] = rec
                order.append(sid)
                if person:
                    fin["edits"].append({"at": now, "text": "Added: " + e["text"]})
        fin["statements"] = [stmts[s] for s in order]
        fin["edits"] = fin["edits"][-MAX_EDITS:]
        if not person:
            pb = fin.setdefault("proposed_by", {"session": agent_session, "from": []})
            pb["session"] = pb.get("session") or agent_session
            if "agent" not in pb["from"]:
                pb["from"].append("agent")
        if agree:
            if not fin["statements"]:
                raise ProjectError(
                    "There is no finish line to agree to yet.", 400, "no_finish"
                )
            fin["agreed"] = True
            fin["agreed_at"] = now

    _mutate(apply)
    _changed([pid])


def rename(pid: str, name: str) -> None:
    name = W.clean(name, W.NAME_CHARS)
    if not name:
        raise ProjectError("Give the project a name.", 400, "no_name")

    def apply(data: dict) -> None:
        _live_or_404(data, pid)["name"] = name

    _mutate(apply)
    _changed([pid])


def set_people(pid: str, people: object) -> None:
    if not isinstance(people, list):
        raise ProjectError("set is a list of {name, role?, cares?}.", 400, "bad_people")

    def apply(data: dict) -> None:
        p = _live_or_404(data, pid)
        known = {s["id"] for s in p["finish"]["statements"]}
        kept = {x["name"]: x for x in p.get("people") or []}
        out = []
        for x in people[:MAX_PEOPLE]:
            if not isinstance(x, dict) or not W.clean(x.get("name"), 60):
                raise ProjectError("Each person needs a name.", 400, "bad_people")
            name = W.clean(x["name"], 60)
            rec = {"name": name, "from": (kept.get(name) or {}).get("from") or "you"}
            if x.get("role"):
                rec["role"] = W.clean(x["role"], 60)
            rec["cares"] = [c for c in x.get("cares") or [] if c in known]
            if (kept.get(name) or {}).get("told_at"):
                rec["told_at"] = kept[name]["told_at"]
            out.append(rec)
        p["people"] = out

    _mutate(apply)
    _changed([pid])


def add_people(pid: str, found: List[dict], src: str) -> None:
    """People a ticket's or prompt's words name join the project's people
    (a name already there keeps what it has). Never raises."""
    if not found:
        return

    def apply(data: dict) -> None:
        p = data["projects"].get(pid)
        if p is None:
            return
        have = {x["name"] for x in p.get("people") or []}
        for x in found:
            if x["name"] in have or len(p["people"]) >= MAX_PEOPLE:
                continue
            p["people"].append(dict(x, cares=[], **{"from": src}))
            have.add(x["name"])

    try:
        _mutate(apply)
        _changed([pid])
    except Exception as err:  # noqa: BLE001
        _log_error("projects: adding people failed: %v", err)


def _person_dto(x: dict, now: float) -> dict:
    out = {
        "name": x["name"],
        "from": x.get("from") or "you",
        "cares": list(x.get("cares") or []),
        "told_at": x.get("told_at"),
        "told_words": W.age_words(x.get("told_at") or 0.0, now),
    }
    if x.get("role"):
        out["role"] = x["role"]
    return out


def _person_of(p: dict, person: object) -> dict:
    name = W.clean(person, 60)
    hit = next((x for x in p.get("people") or [] if x["name"] == name), None)
    if hit is None:
        raise ProjectError(
            "%s is not among this project's people." % (name or "Nobody"),
            404,
            "no_person",
        )
    return hit


def tell(pid: str, person: object) -> dict:
    """What changed since ``person`` was last told (design §4), each item
    with its proof, the ones they care about ticked (``on``), and a draft
    to copy: ``{person, told_at, items: [{text, proof?, new, on}],
    draft}``. MindFlock never sends anything."""
    now = time.time()
    b = _board()
    c = b["projects"].get(pid)
    if c is None or pid not in projects():
        raise ProjectError("No such project.", 404, "no_project")
    p = c["p"]
    who = _person_of(p, person)
    told_at = float(who.get("told_at") or 0.0)
    cares = set(who.get("cares") or [])
    items: List[dict] = []
    done_text: List[str] = []
    for st in c["statements"]:
        if st["state"] != "true":
            continue
        at = max((float(x.get("at") or 0.0) for x in st.get("proof") or []), default=0)
        new = at > told_at
        on = new and (not cares or st["id"] in cares)
        item = {"text": st["text"], "new": new, "on": on, "statement": st["id"]}
        if st.get("proof"):
            item["proof"] = st["proof"][-1].get("fact") or st["proof"][-1]
        items.append(item)
        if on:
            done_text.append(st["text"])
    way_text: List[str] = []
    state = c["state"]
    if state.get("word") in ("stuck", "you", "other") and state.get("fact"):
        since = float(state.get("since") or 0.0)
        new = since > told_at or not told_at
        text = W.in_the_way_words(state, c["count"], now)
        items.append({"text": text, "new": new, "on": new, "proof": state["fact"]})
        if new:
            way_text.append(W.told_way(state))
    items.sort(key=lambda i: (not i["new"], not i["on"]))
    count = c["count"]
    nxt = next((x["text"] for x in c["statements"] if x["state"] != "true"), "")
    draft = W.tell_draft(
        who["name"],
        p.get("name") or "",
        done_text,
        way_text,
        (int(count["true"]), int(count["of"]), bool(count.get("proposed"))),
        nxt,
        bool(told_at),
        when=W.estimate_told(c["estimate"]),
    )
    return {
        "person": who["name"],
        "told_at": who.get("told_at"),
        "told_words": W.age_words(told_at, now),
        "items": items,
        "draft": draft,
    }


def told(pid: str, person: object, undo: object = None) -> dict:
    """``person`` was told now (copying the draft counts): ``{told_at,
    undo}``. ``undo`` is the object a told gave back, sent back unchanged:
    the earlier time is put back, only while nobody has told them since
    (409 ``moved_on``) → ``{told_at: <earlier or null>, undo: null}``.
    Synced with the people."""
    now = time.time()
    out: Dict[str, object] = {}
    if undo is not None and not (
        isinstance(undo, dict) and _isnum(undo.get("was")) and "told_at" in undo
    ):
        raise ProjectError("undo is the object told gave back.", 400, "bad_undo")

    def apply(data: dict) -> None:
        p = _live_or_404(data, pid)
        who = _person_of(p, person)
        prev = who.get("told_at")
        if undo is not None:
            if W.clean(undo.get("person"), 60) not in ("", who["name"]):
                raise ProjectError("That undo is for someone else.", 400, "bad_undo")
            if not _isnum(prev) or float(prev) != float(undo["was"]):
                raise ProjectError(
                    "%s was told again since; nothing was undone." % who["name"],
                    409,
                    "moved_on",
                )
            back = undo.get("told_at")
            if _isnum(back):
                who["told_at"] = float(back)
            else:
                who.pop("told_at", None)
            out.update(told_at=who.get("told_at"), undo=None)
            return
        who["told_at"] = now
        out.update(
            told_at=now,
            undo={
                "person": who["name"],
                "told_at": float(prev) if _isnum(prev) else None,
                "was": now,
            },
        )

    _mutate(apply)
    _changed([pid])
    return out


# --------------------------------------------------------------------------- #
# Decisions kept with the project (design §5) and what came after an answer
# --------------------------------------------------------------------------- #
#: A permission answer is kept only when it decides more than one command.
_LASTING_RX = re.compile(
    r"\b(always|every time|don.t ask|this session|for good)\b", re.I
)


def _card_project(card: dict, title: str) -> Tuple[str, Optional[str], str]:
    """``(project id, statement id or None, name)`` an answered card was
    about, or ``("", None, "")``."""
    fin = card.get("finish_line") if isinstance(card.get("finish_line"), dict) else {}
    if card.get("kind") == "finish_line" and fin.get("project_id"):
        pid = str(fin["project_id"])
        return pid, None, str(fin.get("name") or "")
    line = card.get("project") if isinstance(card.get("project"), dict) else None
    if line is None and title:
        index = _line_index()
        lid = index["by_title"].get(title, "")
        line = index["lines"].get(lid) if lid else None
    if not line or not line.get("id"):
        return "", None, ""
    st = line.get("statement") if isinstance(line.get("statement"), dict) else None
    return str(line["id"]), (str(st["id"]) if st else None), str(line.get("name") or "")


def note_decision(entry: dict, card: Optional[dict] = None) -> Optional[dict]:
    """An answer was written down (core.needs_you ``record``): when its
    card was about a project, keep it with the project, synced and past
    Your answers' 30 days: what was said, why (the note), the other
    options, when, by whom, the statement. A permission for one command is
    left out. → ``{id, name, statement}``, the project it was about (for
    Your answers), or None. Never raises."""
    try:
        if not has_projects():
            return None
        card = card if isinstance(card, dict) else {}
        kind = str(entry.get("kind") or card.get("kind") or "")
        said = str(entry.get("said") or "")
        pid, sid, name = _card_project(card, str(entry.get("session") or ""))
        if not pid or pid not in projects():
            return None
        line = {"id": pid, "name": name, "statement": sid}
        if kind == "permission" and not _LASTING_RX.search(said):
            return line
        others = []
        for btn in (card.get("yes"), card.get("no")):
            if isinstance(btn, dict) and btn.get("label"):
                others.append(str(btn["label"]))
        choice = card.get("choice") if isinstance(card.get("choice"), dict) else {}
        for opt in choice.get("options") or []:
            if isinstance(opt, dict) and opt.get("label"):
                others.append(str(opt["label"]))
        did = "d-" + hashlib.sha1(str(entry.get("id")).encode()).hexdigest()[:10]
        rec = _norm_decision(
            {
                "at": entry.get("at") or time.time(),
                "by": "you",
                "kind": kind,
                "asked": entry.get("asked") or card.get("headline") or "",
                "said": said,
                "why": entry.get("note") or "",
                "others": [o for o in others if o != said],
                "statement": sid,
                "session": entry.get("session") or "",
                "answer": str(entry.get("id") or ""),
            }
        )

        def apply(data: dict) -> None:
            if pid not in data["projects"]:
                return
            ds = data["decisions"].setdefault(pid, {})
            ds[did] = rec
            if len(ds) > MAX_DECISIONS:
                for old in sorted(ds, key=lambda k: ds[k]["at"])[:-MAX_DECISIONS]:
                    ds.pop(old, None)

        _mutate(apply)
        _changed([pid])
        return line
    except Exception as err:  # noqa: BLE001
        _log_error("projects: keeping a decision failed: %v", err)
        return None


def note_undone(answer_id: str) -> None:
    """An answer was taken back: its decision says so. Never raises."""
    try:
        if not answer_id or not has_projects():
            return
        hit = [
            (pid, did)
            for pid, ds in _load()["decisions"].items()
            for did, d in ds.items()
            if d.get("answer") == answer_id
        ]
        if not hit:
            return

        def apply(data: dict) -> None:
            for pid, did in hit:
                d = data["decisions"].get(pid, {}).get(did)
                if d is not None:
                    d["undone"] = True

        _mutate(apply)
        _changed(sorted({pid for pid, _ in hit}))
    except Exception as err:  # noqa: BLE001
        _log_error("projects: taking back a decision failed: %v", err)


def decisions_of(pid: str, now: Optional[float] = None) -> List[dict]:
    """The page's ``decisions``, newest first: ``[{id, at, at_words, by,
    kind, asked, said, why, others, statement, session}]`` (taken-back
    answers left out)."""
    now = time.time() if now is None else now
    ds = _load()["decisions"].get(pid) or {}
    out = []
    for did, d in sorted(ds.items(), key=lambda kv: -kv[1]["at"]):
        if d.get("undone"):
            continue
        row = {k: v for k, v in d.items() if k not in ("answer", "undone")}
        row["id"] = did
        row["at_words"] = W.day_words(d["at"], now)
        out.append(row)
    return out


#: Only the newest answers get ``after`` (each reads the routes once).
AFTER_MAX = 50
_AFTER_KINDS = (
    ("merged", "Merged", "merged_at"),
    ("deployed", "Deployed", "deployed_at"),
    ("checked_live", "Checked live", None),
)


def _after_route(title: str, since: float) -> List[dict]:
    from backend.web.core import flights as _flights

    f = _flights.for_session(title, unfinished_only=False)
    if not f:
        return []
    out = []
    states = f.get("step_states") or {}
    for step in f.get("steps") or []:
        st = states.get(step.get("id")) or {}
        state = str(st.get("state") or "pending")
        at = float(st.get("since") or 0.0)
        text = str(step.get("title") or "").strip()
        if not text or state == "skipped":
            continue
        if state == "done":
            if at and at < since:
                continue  # done before the answer: not what came after it
            out.append({"text": text, "state": "done", "at": at or None})
        elif state in ("running", "waiting_you", "failed"):
            out.append({"text": text, "state": "now"})
        else:
            out.append({"text": text, "state": "next"})
    return out[:6]


def _after_facts(lid: str, sid: Optional[str], since: float) -> List[dict]:
    b = _board(with_cards=False)
    s = b["facts"].get(lid)
    if s is None:
        return []
    kinds = ["merged"]
    for c in b["projects"].values():
        for st in c["statements"]:
            if st["id"] == sid:
                kinds = [k for k in st.get("proof_kinds") or [] if k != "you_said"]
    out = []
    current = False
    for kind, text, key in _AFTER_KINDS:
        if kind not in kinds:
            continue
        if key:
            at = float(s.get(key) or 0.0)
        else:
            chk = s.get("check") or {}
            at = float(chk.get("at") or 0.0) if chk.get("state") == "passed" else 0.0
        if at:
            out.append({"text": text, "state": "done", "at": at})
        elif not current:
            current = True
            out.append({"text": text, "state": "now" if s.get("working") else "next"})
        else:
            out.append({"text": text, "state": "next"})
    return out


def answers_after(entries: List[dict]) -> None:
    """In place, on Your answers (core.needs_you ``answers``): ``after``,
    what came after each answer, from its session's route (its stops done
    since, the one now, the next) or else the project's own facts (merged,
    deployed, checked live as its point needs them); never guessed, so an
    answer with neither has none. ``project`` is kept on the entry when it
    was recorded."""
    rows_by_title: Optional[Dict[str, str]] = None
    for e in entries[:AFTER_MAX]:
        title = str(e.get("session") or "")
        if not title or e.get("undone"):
            continue
        try:
            after = _after_route(title, float(e.get("at") or 0.0))
        except Exception:  # noqa: BLE001 — the routes unreadable: the facts
            after = []
        try:
            if not after and has_projects():
                if rows_by_title is None:
                    rows_by_title = _line_index()["by_title"]
                lid = rows_by_title.get(title, "")
                if lid:
                    sid = (e.get("project") or {}).get("statement")
                    after = _after_facts(lid, sid, float(e.get("at") or 0.0))
        except Exception:  # noqa: BLE001 — an answer without its after
            after = []
        if after:
            e["after"] = after


def delete(pid: str) -> None:
    now = time.time()

    def apply(data: dict) -> None:
        _live_or_404(data, pid)
        data["projects"].pop(pid, None)
        data["members"].pop(pid, None)
        data["decisions"].pop(pid, None)
        data["gone"][pid] = now

    _mutate(apply)
    _changed([pid])


# --------------------------------------------------------------------------- #
# Events: recompute then, and only then
# --------------------------------------------------------------------------- #
#: The bus events a project's page is computed from.
# --------------------------------------------------------------------------- #
# How far it goes by itself (core.project_limits)
# --------------------------------------------------------------------------- #
def route_entry(key: str) -> Optional[dict]:
    """The route stop ``<flight>:<step>`` as the limit last saw it."""
    got = _load()["routes"].get(str(key or ""))
    return dict(got) if isinstance(got, dict) else None


def route_note(key: str, entry: dict) -> None:
    """Keep what the limit did at one route stop (local, never synced)."""

    def apply(data: dict) -> None:
        data["routes"][str(key)] = dict(entry)
        if len(data["routes"]) > L.MAX_ROUTES:
            for old in sorted(
                data["routes"], key=lambda k: float(data["routes"][k].get("at") or 0)
            )[: len(data["routes"]) - L.MAX_ROUTES]:
                data["routes"].pop(old, None)

    _mutate(apply, person=False)


def route_undone(fid: str) -> bool:
    """Whether the person took back a step this route took without asking:
    from then on the route asks before its merge."""
    pre = str(fid or "") + ":"
    return any(
        k.startswith(pre) and v.get("undone") for k, v in _load()["routes"].items()
    )


def _rolled_back(data: dict, pid: str) -> Dict[str, float]:
    """``{lineage id: when}`` of the rollbacks MindFlock ran in ``pid``."""
    out: Dict[str, float] = {}
    for v in data["routes"].values():
        back = (v.get("runs") or {}).get("rollback")
        if v.get("pid") == pid and isinstance(back, dict):
            lid = str(v.get("lid") or "")
            out[lid] = max(out.get(lid, 0.0), float(back.get("at") or 0.0))
    return out


def live_kind(where: dict) -> str:
    """Verify's production answer for one session's repository ("runs",
    "nothing", "later" or ""): the live stop checks only where it is "runs".
    Module-level: tests replace it."""
    try:
        from backend.web.core import work_open as _wo

        slug = str(where.get("slug") or "")
        root = str(where.get("root") or "")
        if not slug and root:
            slug = _wo.project_key(root)
        return str(_wo.production(slug).get("kind") or "") if slug else ""
    except Exception:  # noqa: BLE001
        return ""


def _nowhere_live(c: dict) -> List[str]:
    """The project's repositories whose live check cannot run, by name;
    ``[""]`` when it has no repository to ask about."""
    seen: Dict[str, str] = {}
    for f in c["facts"]:
        w = f.get("_where") or {}
        key = str(w.get("slug") or w.get("root") or "")
        if key and key not in seen:
            seen[key] = str(w.get("repo") or "") or os.path.basename(key.rstrip("/"))
            if live_kind(w) == "runs":
                seen[key] = ""
    if not seen:
        return [""]
    return [n for n in seen.values() if n]


def _limit_of(data: dict, pid: str, c: dict) -> dict:
    lim = c["p"].get("limit") or L.norm_limit(None)
    record = L.track_record(c["facts"], _rolled_back(data, pid))
    lacks = L.missing(lim, record, _nowhere_live(c))
    return {
        "limit": lim,
        "record": record,
        "lacks": lacks,
        "effective": L.effective(lim, lacks),
    }


def limits_for_session(title: str) -> List[dict]:
    """``[{pid, name, lid, to, effective, lacks}]`` for every project the
    session ``title`` is in (empty: in none)."""
    if not title or not has_projects():
        return []
    data = _load()
    b = _board(with_cards=False)
    lid = next((_lid(r) for r in b["rows"] if str(r.get("title") or "") == title), "")
    if not lid:
        return []
    out = []
    for pid, ms in b["members"].items():
        c = b["projects"].get(pid)
        if lid not in ms or c is None:
            continue
        got = _limit_of(data, pid, c)
        out.append(
            {
                "pid": pid,
                "name": c["p"].get("name") or "This project",
                "lid": lid,
                "to": got["limit"]["to"],
                "check": got["limit"]["check"],
                "rollback": got["limit"]["rollback"],
                "effective": got["effective"],
                "lacks": got["lacks"],
            }
        )
    return out


def _flight(fid: str) -> Optional[dict]:
    try:
        from backend.web.core import flights as _fl

        return _fl.get(fid)
    except Exception:  # noqa: BLE001
        return None


def _still_held(entry: dict) -> bool:
    """A hold is the person's while its route still stands at that stop."""
    f = _flight(str(entry.get("fid") or ""))
    if not f or f.get("state") in ("done", "halted", "cancelled"):
        return False
    try:
        from backend.web.core import flights as _fl

        cur = _fl._current(f)
    except Exception:  # noqa: BLE001
        return False
    if cur is None or str(cur.get("id")) != str(entry.get("sid")):
        return False
    return (f["step_states"].get(cur["id"]) or {}).get("state") in (
        "pending",
        "running",
    )


_WHAT_WORDS = {
    "merge": "before merging",
    "check": "before the deploy and the production check",
}


def _held_card(data: dict, lid: str) -> Optional[dict]:
    """A route of this session held by its project's limit, as a card: the
    project waits on the person while it does."""
    best = None
    for key, v in data["routes"].items():
        if v.get("state") != "held" or v.get("lid") != lid:
            continue
        if not _still_held(v):
            continue
        if best is None or float(v.get("at") or 0) < float(best[1].get("at") or 0):
            best = (key, v)
    if best is None:
        return None
    key, v = best
    return {
        "id": "route:" + key,
        "at": float(v.get("at") or 0.0),
        "hash": "#projects/%s" % v.get("pid"),
        "kind": "limit",
        "text": "The route waits for your go %s"
        % _WHAT_WORDS.get(str(v.get("what")), "here"),
    }


def _step_of(f: Optional[dict], sid: str) -> dict:
    return ((f or {}).get("step_states") or {}).get(sid) or {}


def _pr_link(ss: dict) -> str:
    for v in ((ss.get("detail") or {}).get("url"), ss.get("note")):
        if isinstance(v, str) and v.startswith(("https://", "http://")):
            return v.split(" ")[0]
    return ""


def _alone_dto(key: str, v: dict, now: float) -> dict:
    """One step taken without asking, as the page lists it, with Undo where
    undo is possible (a merge that has not landed yet)."""
    title = str(v.get("title") or "a session")
    f = _flight(str(v.get("fid") or ""))
    out = {
        "key": key,
        "at": float(v.get("at") or 0.0),
        "at_words": W.age_words(float(v.get("at") or 0.0), now),
        "undo": False,
    }
    if v.get("what") == "merge":
        ss = _step_of(f, str(v.get("merge_sid") or v.get("sid") or ""))
        link = _pr_link(ss)
        if link:
            out["link"] = link
        if v.get("undone"):
            out["text"] = "Started merging %s without asking; you took it back" % title
        elif ss.get("state") == "done":
            out["text"] = "Merged %s without asking" % title
            out["cant_undo"] = (
                "Merged already: to take it back, revert it on the main branch."
            )
        elif ss.get("state") in ("pending", "running", "waiting_you"):
            out["text"] = "Merging %s without asking, once it is green" % title
            out["undo"] = True
        else:
            out["text"] = (
                "Started merging %s without asking; the route stopped there" % title
            )
        return out
    runs = v.get("runs") or {}
    if v.get("state") == "rolled_back":
        out["text"] = str(
            v.get("reason")
            or "The production check failed and MindFlock ran the rollback"
        )
    elif (runs.get("check") or {}).get("state") == "passed":
        out["text"] = (
            "Checked %s in production without asking: the check passed" % title
        )
    elif runs:
        out["text"] = "Checking %s in production without asking" % title
    else:
        out["text"] = (
            "Went on to the deploy and the production check for %s without asking"
            % title
        )
    out["cant_undo"] = "A check changes nothing, so there is nothing to undo."
    return out


def _limit_dto(pid: str, c: dict, now: float) -> dict:
    data = _load()
    got = _limit_of(data, pid, c)
    lim = got["limit"]
    held, alone = [], []
    for key, v in data["routes"].items():
        if v.get("pid") != pid:
            continue
        if v.get("state") in ("held",) and _still_held(v):
            held.append(
                {
                    "key": key,
                    "title": str(v.get("title") or ""),
                    "what": _WHAT_WORDS.get(str(v.get("what")), ""),
                    "why": str(v.get("why") or ""),
                    "at_words": W.age_words(float(v.get("at") or 0.0), now),
                }
            )
        elif v.get("state") in ("auto", "rolled_back"):
            alone.append(_alone_dto(key, v, now))
    alone.sort(key=lambda x: -x["at"])
    words = L.words(lim, got["lacks"])
    return {
        "to": lim["to"],
        "effective": got["effective"],
        "label": words["label"],
        "says": words["says"],
        "check": lim["check"],
        "rollback": lim["rollback"],
        "track": {"clean": got["record"]["clean"], "need": lim["track"]},
        "options": L.options(lim, got["lacks"]),
        "held": held,
        "alone": alone[:30],
    }


def set_limit(pid: str, body: object) -> None:
    """The person's choice of how far the project goes by itself (a person
    only: the route refuses an agent). ``{to, check?, rollback?, track?}``.
    "All the way" is refused (400 ``locked``) while anything it needs is
    missing, saying what."""
    b = body if isinstance(body, dict) else {}
    to = str(b.get("to") or "")
    if to not in L.CHOICES:
        raise ProjectError("Choose ask, merge, all, or none.", 400, "bad_limit")
    board = _board(with_cards=False)
    c = board["projects"].get(pid)
    if c is None or pid not in projects():
        raise ProjectError("No such project.", 404, "no_project")
    lim = dict(c["p"].get("limit") or L.norm_limit(None))
    for k in ("check", "rollback"):
        if k in b:
            lim[k] = W.clean(b.get(k), L.COMMAND_CHARS)
    if "track" in b:
        lim["track"] = L.norm_limit({"track": b.get("track")})["track"]
    refused = None
    if to == "all":
        lacks = L.missing(
            lim,
            L.track_record(c["facts"], _rolled_back(_load(), pid)),
            _nowhere_live(c),
        )
        if lacks:
            # The commands typed are kept; the limit stays where it was.
            no_check = any(
                x == "a production check" or x.startswith(L.NOWHERE) for x in lacks
            )
            refused = ProjectError(
                "All the way is locked: it still needs %s." % W.and_list(lacks),
                400,
                "no_production_check" if no_check else "locked",
                missing=lacks,
            )
    if refused is None:
        lim["to"] = to
        lim["at"] = time.time()

    def apply(data: dict) -> None:
        p = _live_or_404(data, pid)
        p["limit"] = L.norm_limit(lim)

    _mutate(apply)
    _wake_routes()
    if refused is not None:
        raise refused


def _wake_routes() -> None:
    try:
        from backend.web.core import flight_driver as _fd

        _fd.wake()
    except Exception:  # noqa: BLE001
        pass


def go_ahead(pid: str, key: str) -> None:
    """Go ahead, once, at one stop the limit held (``key`` from the page)."""

    def apply(data: dict) -> None:
        _live_or_404(data, pid)
        v = data["routes"].get(str(key or ""))
        if not isinstance(v, dict) or v.get("pid") != pid or v.get("state") != "held":
            raise ProjectError("Nothing waits for your go there now.", 409, "not_held")
        data["routes"][key] = dict(v, state="permitted", permit_at=time.time())

    _mutate(apply, person=False)
    _wake_routes()


def undo_route(pid: str, key: str) -> None:
    """Take back a merge MindFlock started without asking, while it has not
    landed: the lane is turned off (the route halts saying so, and Run it
    again ships it) and this route asks before its merge from now on. 409
    ``cant_undo`` once it merged, or for a check (it changed nothing)."""
    v = route_entry(key)
    if not v or v.get("pid") != pid or v.get("state") != "auto":
        raise ProjectError("There is no such step to undo.", 404, "no_step")
    if v.get("what") != "merge":
        raise ProjectError(
            "A check changes nothing, so there is nothing to undo.", 409, "cant_undo"
        )
    f = _flight(str(v.get("fid") or ""))
    msid = str(v.get("merge_sid") or v.get("sid") or "")
    ss = _step_of(f, msid)
    if ss.get("state") == "done":
        raise ProjectError(
            "Merged already: to take it back, revert it on the main branch.",
            409,
            "cant_undo",
        )
    if ss.get("state") == "running":
        try:
            from backend.web.core import lanes as _lanes

            _lanes.arm_session(str(v.get("title") or ""), "leave", by="user")
        except Exception as err:  # noqa: BLE001
            raise ProjectError("Couldn't stop it: %s" % err, 409, "cant_undo")
    route_note(key, dict(v, undone=True, undone_at=time.time()))
    _wake_routes()


WATCHED = frozenset(
    {
        "session.created",
        "session.deleted",
        "session.renamed",
        "session.moved",
        "session.turn_ended",
        "session.activity_changed",
        "session.stage_changed",
        "session.pr_state_changed",
        "session.pr_review_changed",
        "session.pushed",
        "session.message",
        "session.answered",
        "session.test_plan_checked",
        "session.test_plan_failed",
        "session.test_plan_settled",
        "decisions.changed",
        "settings.synced",
    }
)
EVENT = "projects.changed"


def _on_event(env: dict) -> None:
    try:
        name = env.get("event")
        if name not in WATCHED:
            return
        if name == "settings.synced":
            _clear_damaged()
        if not has_projects() and not _read_once():
            return
        title = str(env.get("session") or "")
        if (
            name in ("session.deleted", "session.created")
            and title
            and "::" not in title
        ):
            data = env.get("data") if isinstance(env.get("data"), dict) else {}
            # A Delete moves the folder to Left over (a scrub only removes
            # what is left after that, core.session_end).
            how = (
                None
                if name == "session.created"
                else "closed" if data.get("closed") else "deleted"
            )
            # Off the emit: a file write under the store's locks.
            threading.Thread(target=note_ended, args=(title, how), daemon=True).start()
        _bump()
        _schedule()
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


#: title → the member lineage last seen under it (:func:`note_ended` finds
#: a member whose row is already gone). Bounded; the newest kept.
_TITLES: Dict[str, str] = {}
_TITLES_MAX = 400


def _remember_title(title: object, lid: str) -> None:
    if not title or not isinstance(title, str):
        return
    with _LOCK:
        _TITLES.pop(title, None)
        _TITLES[title] = lid
        while len(_TITLES) > _TITLES_MAX:
            _TITLES.pop(next(iter(_TITLES)))


def note_ended(title: str, how: Optional[str]) -> List[str]:
    """The session ``title`` ended here (``how``: deleted or closed,
    from ``session.deleted``), or came back (None, ``session.created``, a
    Reopen): its member records say so, and keep its name for the page once
    its row is gone. The member is found by the name it holds or by the last
    board's facts (a member that joined by itself holds no name). → the
    projects it changed. Never raises."""
    try:
        if not title or not has_projects():
            return []
        with _LOCK:
            lids = {_TITLES[title]} if title in _TITLES else set()
        board = _STATE.get("board") or {}
        for lid, f in (
            (board.get("facts") if isinstance(board, dict) else None) or {}
        ).items():
            if isinstance(f, dict) and f.get("title") == title:
                lids.add(lid)

        def hits(data: dict):
            for pid, ms in data["members"].items():
                for lid, m in ms.items():
                    if lid in lids or m.get("title") == title:
                        yield pid, m

        if how is None and not any(m.get("ended") for _, m in hits(_load())):
            return []
        if how is not None and not any(True for _ in hits(_load())):
            return []
        now = time.time()

        def apply(data: dict) -> List[str]:
            moved = []
            for pid, m in hits(data):
                if how is None:
                    if m.pop("ended", None):
                        m.pop("ended_at", None)
                        moved.append(pid)
                    continue
                m["ended"] = how
                m["ended_at"] = now
                m.setdefault("title", title)
                moved.append(pid)
            return moved

        changed = sorted(set(_mutate(apply, person=False) or []))  # type: ignore[arg-type]
        if changed:
            _changed(changed)
        return changed
    except Exception as err:  # noqa: BLE001
        _log_error("projects: noting an ended session failed: %v", err)
        return []


def _clear_damaged() -> None:
    """A full sync pass ran after a damaged file was set aside: what the
    other computers hold has been adopted, so this one may list again."""
    try:
        if _load().get("damaged"):
            _mutate(lambda d: d.pop("damaged", None), person=False)
    except Exception:  # noqa: BLE001
        pass


def _read_once() -> bool:
    """Whether a page read the board since the server started: until one
    does, an event with nothing kept costs nothing (every project is then
    derived, and is worked out when a page first asks)."""
    with _LOCK:
        return _STATE.get("board") is not None or _STATE.get("board_lines") is not None


def _schedule() -> None:
    with _LOCK:
        if _STATE["timer"] is not None:
            return
        t = threading.Timer(SETTLE_S, recompute)
        t.daemon = True
        _STATE["timer"] = t
    t.start()


def recompute() -> List[str]:
    """Rebuild the board and announce the projects whose page changed."""
    with _LOCK:
        _STATE["timer"] = None
    if not has_projects() and not _read_once():
        return []
    try:
        board = _board()
    except Exception as err:  # noqa: BLE001
        _log_error("projects: recompute failed: %v", err)
        return []
    prints = {pid: _fingerprint(c) for pid, c in board["projects"].items()}
    with _LOCK:
        old = _STATE["prints"]
        _STATE["prints"] = prints
    changed = sorted(
        pid for pid in set(prints) | set(old) if prints.get(pid) != old.get(pid)  # type: ignore[union-attr]
    )
    if changed:
        _publish(changed)
    return changed


def _changed(ids: List[str]) -> None:
    """An action here changed these projects: tell the pages now."""
    _bump()
    _publish(sorted(set(i for i in ids if i)))


def _publish(ids: List[str]) -> None:
    if not ids:
        return
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(EVENT, data={"type": "projects", "changed": ids})
    except Exception:  # noqa: BLE001
        pass


def watch() -> None:
    """Tap the event bus (idempotent; the server calls it at start)."""
    with _LOCK:
        if _STATE["unsub"] is not None:
            return
    from backend.web.core import events as _events

    off_bus = _events.BUS.subscribe(_on_event)
    # The board reads the published session list, which can catch up after
    # the event that made a session: a project made in between said "a
    # session no computer lists now" until the next event. A change in the
    # list itself recomputes it.
    off_rows = _events.on_rows_changed(_on_rows)

    def unsub() -> None:
        off_bus()
        off_rows()

    with _LOCK:
        _STATE["unsub"] = unsub


def _on_rows() -> None:
    """The published session list changed (from its publishing thread:
    quick). Only when there are projects."""
    try:
        if not has_projects() and not _read_once():
            return
        _bump()
        _schedule()
    except Exception:  # noqa: BLE001 — a watcher never breaks a publish
        pass


def unwatch() -> None:
    with _LOCK:
        unsub = _STATE["unsub"]
        _STATE["unsub"] = None
        t = _STATE["timer"]
        _STATE["timer"] = None
    if callable(unsub):
        unsub()
    if isinstance(t, threading.Timer):
        t.cancel()


def _reset_for_tests() -> None:
    unwatch()
    with _LOCK:
        _CACHE["sig"] = None
        _CACHE["data"] = None
        _PATH["key"] = None
        _STATE.update(
            gen=0,
            board=None,
            board_key=None,
            board_lines=None,
            board_lines_key=None,
            index=None,
            index_key=None,
            prints={},
        )
