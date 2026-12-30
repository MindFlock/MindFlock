"""One Home for every computer (HOME-DESIGN.md "One Home for all computers";
"Server parts" 3).

* **Which computer.** Home lives on one computer, the *home computer*. Until
  a second computer on 1.0 (``hello.home``) is linked it is this one. Then
  the computer with the lowest key among those on 1.0 that answer chooses,
  once: the one on the most hours over the last 7 days, a tie to the one
  where Home was opened first (:func:`core.home.choose_host`). That choice
  is epoch 1. A 0.24 computer is never a candidate.
* **Agreeing.** Each computer asks the others for their host record every
  :data:`LOOK_S` and adopts a better one: a higher epoch, or at the same
  epoch the host whose key sorts first. Every computer applies the same rule,
  so they settle on one home whatever order they hear in.
* **Only home writes the thread.** Another computer sends through its own
  Dispatch and hands the finished entry to home (``POST /api/home/merge``,
  by id, so a send is written once). While home is off it keeps the entry
  in ``home_pending.json`` (``kept: "waiting"``) and merges it when home is
  back; it also pushes later changes of its own legs (``update``).
* **A move** raises the epoch (``POST /api/home/move``). A home computer
  that sees a newer epoch hands over every entry it has and turns its copy
  read-only ("Home moved to laptop").
* **The copy.** A computer that is not home keeps the last thread it read,
  so Home opens at once and still shows something when the link drops.

Network calls go through :func:`_get` / :func:`_post` (tests replace them).
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Dict, List, Optional, Tuple

from backend.web.core import home as _home

#: Seconds between looks at the other computers (``MINDFLOCK_HOME_LOOK_S``
#: shortens it for scripts/qa/home_pair.py).
LOOK_S = float(os.environ.get("MINDFLOCK_HOME_LOOK_S") or 10.0)
#: Seconds a pending entry of ours is kept after home has it, so later
#: changes of its legs still reach home.
OURS_KEEP_S = 6 * 3600
#: Seconds one call to another computer may take.
CALL_S = 6.0
#: The protocol a computer must speak to hold Home.
PROTO = 1

_STATE: Dict[str, object] = {"home_on": None, "home_seen": 0.0, "task": None}


# --------------------------------------------------------------------------- #
# Computers (module-level: tests replace these)
# --------------------------------------------------------------------------- #
def me() -> dict:
    from backend.web.routes import home as _routes

    return _routes._me()


def devices() -> List[dict]:
    from backend.web.routes import home as _routes

    return _routes._devices()


def _reachable(dev: dict) -> bool:
    return bool(dev.get("reachable"))


def can_host(dev: dict) -> bool:
    return int(dev.get("home") or 0) >= PROTO


def device(key: str) -> Optional[dict]:
    for d in devices():
        if d.get("key") == key:
            return d
    return None


def label_of(key: str) -> str:
    m = me()
    if key in ("", m["key"]):
        return m["label"]
    d = device(key)
    return str((d or {}).get("host") or key)


async def _get(dev: dict, path: str) -> Tuple[int, object]:
    from backend.web.core import remote as _remote

    return await _remote.get_json(dev, path, CALL_S)


async def _post(
    dev: dict, path: str, body: dict, timeout: float = CALL_S
) -> Tuple[int, object]:
    from backend.web.core import remote as _remote

    return await _remote.post_json(dev, path, body, timeout)


# --------------------------------------------------------------------------- #
# Where Home lives
# --------------------------------------------------------------------------- #
def record() -> dict:
    """This computer's host record ``{computer, label, epoch, read_only,
    moved_to}``; ``computer`` "" means this computer (nothing chosen yet)."""
    h = _home.host()
    if not h.get("computer"):
        m = me()
        h["computer"], h["label"] = m["key"], m["label"]
    return h


def home_key() -> str:
    return str(record()["computer"])


def is_home() -> bool:
    h = record()
    return h["computer"] == me()["key"] and not h.get("read_only")


def home_device() -> Optional[dict]:
    """The home computer as the link layer has it (None: this computer)."""
    key = home_key()
    if key == me()["key"]:
        return None
    return device(key) or {"key": key, "host": label_of(key), "reachable": False}


def better(a: dict, b: dict) -> bool:
    """Whether host record ``a`` wins over ``b``: a higher epoch, or the same
    epoch and a host key that sorts first. Epoch 0 never wins (nothing was
    chosen there)."""
    ea, eb = int(a.get("epoch") or 0), int(b.get("epoch") or 0)
    if ea != eb:
        return ea > eb
    if ea == 0:
        return False
    return str(a.get("computer") or "") < str(b.get("computer") or "")


def home_on() -> bool:
    """Whether the home computer answers now (always true on home)."""
    if is_home():
        return True
    dev = home_device()
    return bool(dev and _reachable(dev))


def one_line_per_computer(comps: List[dict], here: str) -> List[dict]:
    """One line per computer: the same computer known under two ids (after
    a restart: once off, once on) is one line, on when either answers, with
    the version of the one that answers. This computer's own name is never
    listed again (the lead's real try, fault F)."""
    out: Dict[str, dict] = {}
    for c in comps:
        key = str(c.get("name") or "").strip().lower()
        if not key or key == str(here or "").strip().lower():
            continue
        had = out.get(key)
        if had is None:
            out[key] = dict(c)
            continue
        if c.get("on") and not had.get("on"):
            out[key] = dict(c, can_host=bool(c.get("can_host") or had.get("can_host")))
        else:
            had["can_host"] = bool(had.get("can_host") or c.get("can_host"))
            had["version"] = had.get("version") or c.get("version") or ""
    return list(out.values())


def host_view() -> dict:
    """``Host`` of HOME-API.md, as this computer sees it."""
    m = me()
    h = record()
    home_here = h["computer"] == m["key"]
    on = True if home_here else home_on()
    dev = None if home_here else home_device()
    off_since = None
    if not on and dev is not None:
        off_since = (
            float(dev.get("last_seen") or 0.0) or _STATE.get("home_seen") or None
        )
    comps = [
        {
            "name": m["label"],
            "this_computer": True,
            "on": True,
            "version": _version(),
            "can_host": True,
        }
    ]
    comps += one_line_per_computer(
        [
            {
                "name": str(d.get("host") or d.get("key")),
                "this_computer": False,
                "on": _reachable(d),
                "version": str(d.get("version") or ""),
                "can_host": can_host(d),
            }
            for d in devices()
        ],
        m["label"],
    )
    return {
        "computer": str(h.get("label") or label_of(h["computer"])),
        "this_computer": home_here and not h.get("read_only"),
        "epoch": int(h.get("epoch") or 0),
        "on": on,
        "off_since": off_since,
        "copy_at": None if home_here else _home.copy_at(),
        "read_only": bool(h.get("read_only")),
        "moved_to": h.get("moved_to"),
        "can_move_here": (not home_here) and not on,
        "pending": sum(1 for e in _home.pending() if e.get("kept") == "waiting"),
        "computers": comps,
    }


def _version() -> str:
    try:
        from backend import __version__

        return str(__version__)
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- #
# Choosing, adopting, handing over
# --------------------------------------------------------------------------- #
def adopt(rec: dict) -> Tuple[bool, bool]:
    """Take host record ``rec`` when it wins over ours → ``(adopted, was
    home)``: ``was home`` means this computer held the thread and must hand
    it over (:func:`hand_over`)."""
    mine = record()
    if not better(rec, mine):
        return False, False
    m = me()
    was_home = mine["computer"] == m["key"] and not mine.get("read_only")
    key = str(rec.get("computer") or "")
    label = str(rec.get("label") or label_of(key))
    if key == m["key"]:
        _home.set_host(key, label, int(rec.get("epoch") or 0))
        return True, False
    if was_home and _home.all_entries():
        _home.step_down(key, label, int(rec.get("epoch") or 0))
        if int(mine.get("epoch") or 0) == 0:
            # The first choice, not a move: this computer simply isn't home.
            _home.set_host(key, label, int(rec.get("epoch") or 0))
    else:
        _home.set_host(key, label, int(rec.get("epoch") or 0))
    return True, was_home


def choose(candidates: List[str]) -> str:
    return _home.choose_host(candidates, _home.hours_on(), _home.first_open())


async def hand_over() -> bool:
    """Give every entry this computer holds to the home computer (merge by
    id) → whether home took them."""
    dev = home_device()
    if dev is None or not _reachable(dev):
        return False
    entries = _home.all_entries()
    if not entries:
        return True
    status, _body = await _post(
        dev,
        "/api/home/merge",
        {
            "from": me()["label"],
            "epoch": int(record().get("epoch") or 0),
            "entries": entries,
        },
        30.0,
    )
    return status == 200


async def push_ours() -> int:
    """Merge our waiting sends into home, and push later changes of the legs
    we sent → how many entries home took."""
    dev = home_device()
    if dev is None or not _reachable(dev):
        return 0
    ours = _home.pending()
    if not ours:
        return 0
    waiting = [e for e in ours if e.get("kept") == "waiting"]
    sent = [e for e in ours if e.get("kept") != "waiting" and e.get("dirty")]
    status, body = await _post(
        dev,
        "/api/home/merge",
        {
            "from": me()["label"],
            "epoch": int(record().get("epoch") or 0),
            "entries": waiting,
            "update": sent,
        },
        30.0,
    )
    if status != 200:
        return 0
    now = time.time()
    for e in waiting + sent:

        def mark(x):
            x["kept"] = None
            x["dirty"] = False

        _home.change_pending(e["id"], mark)
    old = [
        e["id"]
        for e in _home.pending()
        if e.get("kept") != "waiting"
        and not e.get("dirty")
        and now - float(e.get("at") or 0) > OURS_KEEP_S
    ]
    _home.drop_pending(old)
    return int((body or {}).get("merged") or 0) + len(sent)


async def pull_copy() -> bool:
    """Keep the home computer's thread as this computer's copy."""
    dev = home_device()
    if dev is None or not _reachable(dev):
        return False
    status, body = await _get(dev, "/api/home?limit=%d" % _home.PAGE_MAX)
    if status != 200 or not isinstance(body, dict):
        return False
    _home.keep_copy(list(body.get("entries") or []), record())
    if isinstance(body.get("agent"), dict):
        _STATE["agent"] = body["agent"]
    return True


def pull_soon() -> None:
    """Refresh the copy in the background (one pull at a time)."""
    task = _STATE.get("pull")
    if task is not None and not task.done():  # type: ignore[union-attr]
        return

    async def pull() -> None:
        try:
            await pull_copy()
        except Exception:  # noqa: BLE001
            pass

    try:
        _STATE["pull"] = asyncio.get_running_loop().create_task(pull())
    except RuntimeError:
        pass


def agent_there() -> dict:
    """Home's agent as the home computer last said, from a computer that is
    not home; while home is off: it waits."""
    label = str(record().get("label") or "")
    if not home_on():
        return {
            "state": "off",
            "line": "Waits for %s to be back" % label,
            "program": "",
            "enabled": True,
        }
    got = _STATE.get("agent")
    return (
        dict(got)
        if isinstance(got, dict)
        else {
            "state": "asleep",
            "line": "Lives on %s" % label,
            "program": "",
            "enabled": True,
        }
    )


def _refresh_ours() -> None:
    """Our kept sends brought up to our Dispatch, so a change reaches home."""
    from backend.web.routes import home as _routes

    try:
        _home.refresh_pending(_routes._batches(), me(), _routes._label_of)
    except Exception:  # noqa: BLE001
        pass


async def look() -> dict:
    """One look at the other computers: hours on, host records, the first
    choice, hand-over, our pending sends, the copy → what happened."""
    out: Dict[str, object] = {}
    m = me()
    devs = devices()
    on = [d for d in devs if _reachable(d)]
    await asyncio.to_thread(
        _home.note_on, [m["key"]] + [str(d.get("key")) for d in on], LOOK_S
    )
    hosts = [d for d in on if can_host(d)]
    mine = best = record()
    for d in hosts:
        status, body = await _get(d, "/api/home/host")
        rec = (
            (body or {}).get("host")
            if status == 200 and isinstance(body, dict)
            else None
        )
        if isinstance(rec, dict) and better(rec, best):
            best = rec
    was_home = False
    if best is not mine:
        adopted, was_home = await asyncio.to_thread(adopt, best)
        out["adopted"] = adopted
    mine = record()
    if int(mine.get("epoch") or 0) == 0 and hosts:
        keys = sorted([m["key"]] + [str(d.get("key")) for d in hosts])
        if keys[0] == m["key"]:
            chosen = choose(keys)
            rec = {"computer": chosen, "label": label_of(chosen), "epoch": 1}
            adopted, was_home = await asyncio.to_thread(adopt, rec)
            out["chose"] = chosen
            for d in hosts:
                await _post(d, "/api/home/adopt", {"host": rec})
    if was_home:
        out["handed_over"] = await hand_over()
    if not is_home():
        dev = home_device()
        if dev is not None and _reachable(dev):
            _STATE["home_seen"] = time.time()
            await asyncio.to_thread(_refresh_ours)
            out["pushed"] = await push_ours()
            out["copied"] = await pull_copy()
    return out


async def loop() -> None:
    while True:
        try:
            await look()
        except Exception:  # noqa: BLE001 — one bad look never ends it
            pass
        await asyncio.sleep(LOOK_S)


def ensure_loop() -> None:
    """Start the look loop once (the first request to Home starts it)."""
    task = _STATE.get("task")
    if task is not None and not task.done():  # type: ignore[union-attr]
        return
    try:
        _STATE["task"] = asyncio.get_running_loop().create_task(loop())
    except RuntimeError:
        pass


__all__ = [
    "adopt",
    "better",
    "can_host",
    "hand_over",
    "home_device",
    "home_key",
    "home_on",
    "host_view",
    "is_home",
    "look",
    "pull_copy",
    "push_ours",
    "record",
]
