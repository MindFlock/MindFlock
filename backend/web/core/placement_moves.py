"""Moves, move proposals and cooldowns that outlive a restart (SPEC §13.1).

One file, ``placement_moves.json`` under the MindFlock home (:func:`path`,
``$MINDFLOCK_PLACEMENT_MOVES_FILE``), in sections:

* ``running`` — title → a move under way (core.placement_handoff ``_MOVES``;
  a restart resolves each one, :func:`placement_handoff.recover`);
* ``done`` — move id → a finished move (placement_handoff ``_DONE``): what
  "Move it back" (:func:`placement_handoff.undo`) and the moves list read;
* ``proposals`` — id → an open proposal to move (placement_offload
  ``_PROPOSALS``): its card and one-click accept;
* ``recent`` — title → when it was last proposed or moved (placement_offload
  ``_RECENT``): never the same session again within ``COOLDOWN``;
* ``last_move`` — when the last automatic move started (one per ``PACE``).

The in-memory dicts stay where they are. :func:`ensure_loaded` reads the
file once, on first use, and fills them (entries already in memory win);
each owner writes its own section back with :func:`save` (read, replace that
section, write atomically through a temp file of its own, all under an OS
file lock so two processes on one home take turns), so a write never drops
another section. A file
written before 1.0 (a flat title → running move map) reads as ``running``.
A missing or unreadable file, or a bad entry, reads as empty. Cooldowns
already over are dropped, on load and on every write.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import threading
import time
from typing import Any, Dict, Iterator

VERSION = 2
#: The sections that are maps (``last_move`` is a number).
MAPS = ("running", "done", "proposals", "recent")
#: The most finished moves kept (placement_handoff keeps as many in memory).
MAX_DONE = 100

#: File reads and writes (never held while calling out).
_LOCK = threading.Lock()
#: :func:`ensure_loaded` (taken before the owners' locks, never under them).
_LOAD_LOCK = threading.Lock()
_LOADED = False


def path() -> str:
    """``$MINDFLOCK_PLACEMENT_MOVES_FILE``, else
    ``<config dir>/placement_moves.json``."""
    env = os.environ.get("MINDFLOCK_PLACEMENT_MOVES_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "placement_moves.json"), "placement moves"
    )


def _cooldown() -> float:
    from backend.web.core import placement_offload as _o

    return float(_o.COOLDOWN)


def _pace() -> float:
    from backend.web.core import placement_offload as _o

    return float(_o.PACE)


def _num(v: Any) -> float:
    """A finite number, or raises ValueError/TypeError."""
    if isinstance(v, bool):
        raise TypeError("not a number")
    f = float(v)
    if f != f or f in (float("inf"), float("-inf")):
        raise ValueError("not finite")
    return f


def _clean_done(got: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for mid, m in got.items() if isinstance(got, dict) else []:
        if not isinstance(m, dict) or not isinstance(m.get("title"), str):
            continue
        try:
            started = _num(m.get("started") or 0)
        except (TypeError, ValueError):
            continue
        out[str(mid)] = dict(m, id=str(m.get("id") or mid), started=started)
    if len(out) > MAX_DONE:
        keep = sorted(out, key=lambda k: out[k]["started"])[-MAX_DONE:]
        out = {k: out[k] for k in keep}
    return out


def _clean_proposals(got: Any) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for pid, p in got.items() if isinstance(got, dict) else []:
        if not isinstance(p, dict):
            continue
        title, device = p.get("title"), p.get("device")
        if not (isinstance(title, str) and title and isinstance(device, str)):
            continue
        if not device:
            continue
        try:
            at = _num(p.get("at"))
        except (TypeError, ValueError):
            continue
        out[str(pid)] = dict(
            p,
            id=str(pid),
            at=at,
            label=str(p.get("label") or device),
            reason=str(p.get("reason") or ""),
        )
    return out


def _clean_recent(got: Any, now: float) -> Dict[str, float]:
    out: Dict[str, float] = {}
    cool = _cooldown()
    for title, at in got.items() if isinstance(got, dict) else []:
        try:
            at = _num(at)
        except (TypeError, ValueError):
            continue
        if title and now - at < cool:
            out[str(title)] = at
    return out


def _clean_last_move(v: Any, now: float) -> float:
    try:
        v = _num(v)
    except (TypeError, ValueError):
        return 0.0
    return v if now - v < _pace() else 0.0


def read() -> Dict[str, Any]:
    """The file, every section present and checked (see the module
    docstring). Never raises."""
    try:
        with open(path(), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        got = {}
    if not isinstance(got, dict):
        got = {}
    now = time.time()
    if not isinstance(got.get("version"), int):
        # Before 1.0: the whole file was the moves under way.
        got = {"running": got}
    running = got.get("running")
    return {
        "running": {
            str(t): dict(m)
            for t, m in (running.items() if isinstance(running, dict) else [])
            if isinstance(m, dict)
        },
        "done": _clean_done(got.get("done")),
        "proposals": _clean_proposals(got.get("proposals")),
        "recent": _clean_recent(got.get("recent"), now),
        "last_move": _clean_last_move(got.get("last_move"), now),
    }


def save(**sections: Any) -> None:
    """Replace the named sections (``running``, ``done``, ``proposals``,
    ``recent``, ``last_move``) and write the file atomically; every other
    section is kept as the file has it. Before :func:`ensure_loaded` ran, a
    map is merged into what the file holds, so nothing written by an earlier
    run is lost. Never raises."""
    unknown = set(sections) - set(MAPS) - {"last_move"}
    if unknown:
        raise ValueError("unknown sections: %s" % sorted(unknown))
    try:
        with _LOCK, _file_lock():
            doc = read()
            for name, val in sections.items():
                if name == "last_move":
                    doc[name] = float(val or 0.0)
                    continue
                val = {str(k): v for k, v in dict(val or {}).items()}
                if not _LOADED and name != "running":
                    val = dict(doc[name], **val)
                doc[name] = val
            now = time.time()
            doc["done"] = _clean_done(doc["done"])
            doc["recent"] = _clean_recent(doc["recent"], now)
            doc["last_move"] = _clean_last_move(doc["last_move"], now)
            out = dict(doc, version=VERSION)
            p = path()
            fd, tmp = tempfile.mkstemp(
                prefix=os.path.basename(p) + ".", suffix=".tmp", dir=os.path.dirname(p)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(out, f, default=str)
                os.replace(tmp, p)
                from backend import fsutil

                fsutil.sweep_stale_temps(
                    os.path.dirname(p), os.path.basename(p) + ".", ".tmp", keep=p
                )
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
    except Exception:  # noqa: BLE001 — a failed write never stops a move
        pass


@contextlib.contextmanager
def _file_lock() -> Iterator[None]:
    """One writer at a time across processes too (two servers on one
    MindFlock home): an OS lock on ``placement_moves.json.lock`` around the
    read-modify-write, as ``providers.profile_home`` locks its options
    file. Creates the file's folder."""
    from backend import compat

    p = path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    fd = os.open(p + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        compat.flock(fd, compat.LOCK_EX)
        try:
            yield
        finally:
            compat.flock(fd, compat.LOCK_UN)
    finally:
        os.close(fd)


def ensure_loaded() -> None:
    """Fill placement_handoff's finished moves and placement_offload's
    proposals and cooldowns from the file, once per process. Must not be
    called with either module's lock held. Never raises."""
    global _LOADED
    if _LOADED:
        return
    from backend.web.core import placement_handoff as _h
    from backend.web.core import placement_offload as _o

    with _LOAD_LOCK:
        if _LOADED:
            return
        doc = read()
        with _h._LOCK:
            for mid, m in doc["done"].items():
                _h._DONE.setdefault(mid, m)
        with _o._LOCK:
            for pid, p in doc["proposals"].items():
                if not any(q["title"] == p["title"] for q in _o._PROPOSALS.values()):
                    _o._PROPOSALS.setdefault(pid, p)
            for title, at in doc["recent"].items():
                if at > _o._RECENT.get(title, 0.0):
                    _o._RECENT[title] = at
            if doc["last_move"] > float(_o._STATE.get("last_move") or 0.0):
                _o._STATE["last_move"] = doc["last_move"]
        _LOADED = True


def save_offload() -> None:
    """Write placement_offload's proposals, cooldowns and last automatic
    move. Must not be called with its lock held."""
    from backend.web.core import placement_offload as _o

    with _o._LOCK:
        proposals = {k: dict(v) for k, v in _o._PROPOSALS.items()}
        recent = dict(_o._RECENT)
        last = float(_o._STATE.get("last_move") or 0.0)
    save(proposals=proposals, recent=recent, last_move=last)


def rename(old: str, new: str) -> None:
    """A renamed session keeps its open proposal and its cooldown. Finished
    moves keep their title: that session lives on another device now, and a
    later session here may reuse the name. A moving session is never renamed
    (rename refuses)."""
    from backend.web.core import placement_offload as _o

    ensure_loaded()
    changed = False
    with _o._LOCK:
        for p in _o._PROPOSALS.values():
            if p.get("title") == old:
                p["title"] = new
                changed = True
        if old in _o._RECENT:
            _o._RECENT[new] = max(_o._RECENT.pop(old), _o._RECENT.get(new, 0.0))
            changed = True
    if changed:
        save_offload()


def _reset_for_tests() -> None:
    """Forget that the file was read (a "restart")."""
    global _LOADED
    with _LOAD_LOCK:
        _LOADED = False
