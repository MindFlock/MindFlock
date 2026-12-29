"""No agent runs on with no session: the guard on every agent start, and
the sweep that is its net.

**The cause.** An agent starts behind the answer (``inst.Start`` off the
event loop: the worktree, then the tmux session). A close that lands while
that start is still under way finds no tmux session to stop
(``session_teardown._step_agent`` stops what is live at that moment), and
the start then makes one — an agent nobody sees, spending the person's
usage. A move whose link dropped half way showed it: the computer that
woke up closed the copy while its agent was still starting.

**The guard** (:data:`backend.session.instance.START_WATCH`): every Start
says when it begins and ends, and once its agent is up asks
:func:`Watch.still_wanted` — under ``ENGINE.lock``, the lock the close
takes to take the session out of the registry, where it also marks the
instance ended (:func:`mark_ended`). A close before the question: the start
stops the agent it just made (the folder stays, as a close leaves it). A
close after it: its teardown finds the agent live and stops it. So the
close never waits on a start: it cancels it.

**The net** (:func:`pass_once`, every :data:`INTERVAL_S`): an agent tmux
session that THIS MindFlock started — on the tmux server it uses, tagged
with its config folder (``tmux.OWNER_OPTION``), named ``mindflock_<title>``
— that no session owns, that something says was closed, and that is the
only such agent, is stopped after :data:`GRACE_S` with one line in the log —
see :func:`pass_once` for every rule. Whenever MindFlock can't be sure of
its own sessions it stops nothing: an agent left running beats a wanted one
stopped. An untagged session (a person's own, another MindFlock's, one
started by an older build) is never touched.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple

#: How long an agent tmux session must be seen with no session owning it
#: before the net stops it.
GRACE_S = 60.0
#: How often the net looks, and how long after the server starts.
INTERVAL_S = 30.0
FIRST_DELAY_S = 45.0
#: Tests and the off switch: True/False forces it; None = on, but not under
#: pytest.
ENABLED: Optional[bool] = None

_LOCK = threading.Lock()
#: id(inst) -> (title, since): the Starts under way in this process.
_STARTING: Dict[int, Tuple[str, float]] = {}
#: tmux name -> when the net first saw it with no owner.
_UNOWNED: Dict[str, float] = {}
#: The attribute :func:`mark_ended` sets on an instance a close took out.
_ENDED = "_mf_closed"


def _server() -> Any:
    return sys.modules.get("backend.web.server")


def _log(fmt: str, *args: Any) -> None:
    try:
        from backend import log

        if log.InfoLog is not None:
            log.InfoLog.Printf(fmt, *args)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# The guard
# --------------------------------------------------------------------------- #
def mark_ended(inst: Any) -> None:
    """``inst`` was closed (taken out of the registry): a Start of it still
    under way stops its agent. Call it holding ``ENGINE.lock``."""
    try:
        setattr(inst, _ENDED, True)
    except Exception:  # noqa: BLE001
        pass


def starting() -> Set[str]:
    """Titles whose agent is starting in this process right now."""
    with _LOCK:
        return {t for t, _since in _STARTING.values()}


class Watch:
    """:data:`backend.session.instance.START_WATCH` as the server answers it."""

    def begin(self, inst: Any) -> None:
        from backend.session.tmux import tmux as _tmux

        title = str(getattr(inst, "Title", "") or "")
        with _LOCK:
            _STARTING[id(inst)] = (title, time.time())
            if title:
                _SAW_START.add(_tmux.to_mindflock_tmux_name(title))

    def end(self, inst: Any) -> None:
        with _LOCK:
            _STARTING.pop(id(inst), None)

    def still_wanted(self, inst: Any) -> bool:
        """False only for an instance a close took out while it started and
        that is not registered again: its agent is stopped by the start."""
        srv = _server()
        engine = getattr(srv, "ENGINE", None)
        if engine is None:
            return True
        title = str(getattr(inst, "Title", "") or "")
        with engine.lock:
            if not getattr(inst, _ENDED, False):
                return True
            if engine.instances.get(title) is inst:
                return True
        _log(
            "launch guard: %s was closed while its agent was starting; that "
            "agent is stopped now",
            title,
        )
        return False


WATCH = Watch()


def install() -> None:
    """Every Start in this server is watched from now on."""
    from backend.session import instance as _instance

    _instance.START_WATCH = WATCH


# --------------------------------------------------------------------------- #
# The net
# --------------------------------------------------------------------------- #
def enabled() -> bool:
    if ENABLED is not None:
        return bool(ENABLED)
    from backend.web.core import restart as _restart

    return not _restart._under_pytest()


def tagged_agents() -> Optional[List[str]]:
    """The agent tmux sessions this MindFlock started (tagged with its
    owner, named with its prefix, not a shell pane), ``[]`` with no tmux
    server, None when tmux can't be asked (then the net does nothing)."""
    from backend.session import mux
    from backend.session.tmux import tmux as _tmux

    if mux.uses_host():
        return None  # not tmux: the session host keeps its own sessions
    try:
        me = _tmux.owner_id()
        out = mux.run(
            [
                "tmux",
                "list-sessions",
                "-F",
                "#{session_name}\t#{%s}" % _tmux.OWNER_OPTION,
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except Exception:  # noqa: BLE001
        return None
    if out.returncode != 0:
        return []
    names: List[str] = []
    for line in (out.stdout or "").splitlines():
        name, _sep, owner = line.partition("\t")
        if (
            me
            and owner == me
            and name.startswith(_tmux.TmuxPrefix)
            and not name.endswith("_sh")
        ):
            names.append(name)
    return names


class _Unsure(Exception):
    """MindFlock can't tell right now which sessions it has: no pass."""


def _disk_titles() -> Set[str]:
    """Every title ``state.json`` holds — tombstoned or not, loaded by this
    server or not (one that failed to load is still a session) — read
    straight from the file. Raises :class:`_Unsure` when the config folder
    or the file is not there, can't be read, or doesn't parse whole."""
    import json
    import os

    from backend.config import config as _config
    from backend.config import state as _state

    try:
        folder = _config.GetConfigDir()
        path = os.path.join(folder, _state.StateFileName)
        with _state.state_file_lock():
            with open(path, "rb") as f:
                data = json.loads(f.read().decode("utf-8"))
        raw = data.get("instances") if isinstance(data, dict) else None
        items = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
    except Exception as err:  # noqa: BLE001 — missing, empty, half written
        raise _Unsure("state.json can't be read: %s" % err) from err
    if items is None:
        items = []
    if not isinstance(items, list):
        raise _Unsure("state.json's sessions are not a list")
    return {
        str(x.get("title")) for x in items if isinstance(x, dict) and x.get("title")
    }


def _closed_titles() -> Set[str]:
    """Titles in Recently closed: positive evidence that a session was closed
    (``set()`` when it can't be read: then there is none)."""
    try:
        from backend.web.core import recently_closed as _rc

        return {
            str(e.get("title") or "")
            for e in _rc._load_recently_closed()
            if isinstance(e, dict) and e.get("title")
        }
    except Exception:  # noqa: BLE001
        return set()


def owned_names(srv: Any) -> Set[str]:
    """The tmux names some session owns right now: registered here, in
    ``state.json`` (another server's, or one that failed to load here),
    being created or reopened, or starting. Raises :class:`_Unsure` when
    this server's own session list never loaded, or the file can't be read."""
    from backend.session.tmux import tmux as _tmux
    from backend.web.core import session_create as _create

    engine = getattr(srv, "ENGINE", None)
    if engine is None or not getattr(engine, "instances_loaded", False):
        raise _Unsure("this server's session list never loaded")
    titles: Set[str] = set()
    with engine.lock:
        titles.update(engine.instances.keys())
    titles.update(_disk_titles())
    titles.update(starting())
    try:
        titles.update(_create._claiming())
    except Exception as err:  # noqa: BLE001
        raise _Unsure("sessions being created can't be listed") from err
    return {_tmux.to_mindflock_tmux_name(t) for t in titles if t}


#: tmux name -> {"name", "since", "why"}: agents no session owns that the
#: net left for the person (``GET /api/leftovers`` lists them).
_LEFT: Dict[str, dict] = {}
#: tmux names of the titles this process saw an agent start for.
_SAW_START: Set[str] = set()
_SAID: Dict[str, str] = {}


def left_over() -> List[dict]:
    """The agents the net left running for the person to look at."""
    with _LOCK:
        return [dict(v) for v in sorted(_LEFT.values(), key=lambda v: v["since"])]


def _say_once(key: str, msg: str) -> None:
    if _SAID.get(key) != msg:
        _SAID[key] = msg
        _log("launch guard: %s", msg)


def pass_once(srv: Any, now: Optional[float] = None) -> List[str]:
    """One look → the names stopped. It stops an agent only when ALL hold:

    * this server's session list loaded, and ``state.json`` reads whole
      (else no pass at all: MindFlock is the one that is confused);
    * no session owns it (:func:`owned_names`), nor is it ending;
    * there is positive evidence it was closed: this process saw it start,
      or its title is in Recently closed;
    * it is the ONLY agent that looks unowned, and not the only agent there
      is — several at once, or all of them, look like MindFlock lost track
      rather than a session lost its agent: none is stopped, they are left
      for the person (:func:`left_over`) and that is said once;
    * it has looked so for :data:`GRACE_S`, and still does just before.

    Better one agent left running than one wanted agent stopped."""
    from backend.session.tmux import tmux as _tmux
    from backend.web.core import session_teardown as _teardown

    now = time.time() if now is None else now
    names = tagged_agents()
    if names is None:
        return []
    try:
        owned = owned_names(srv)
    except _Unsure as err:
        with _LOCK:
            _UNOWNED.clear()
        _say_once("unsure", "no sweep: %s" % err)
        return []
    _SAID.pop("unsure", None)
    loose = [n for n in names if n not in owned and not _teardown.is_ending(n)]
    with _LOCK:
        for n in list(_UNOWNED):
            if n not in loose:
                _UNOWNED.pop(n, None)
        for n in list(_LEFT):
            if n not in loose:
                _LEFT.pop(n, None)
        for n in loose:
            _UNOWNED.setdefault(n, now)
    if len(loose) > 1 or (loose and len(loose) == len(names)):
        why = (
            "%d agents MindFlock started look like no session owns them; it "
            "may have lost track of its sessions, so none is stopped" % len(loose)
            if len(loose) > 1
            else "the only agent running looks like no session owns it; "
            "MindFlock leaves it running"
        )
        with _LOCK:
            for n in loose:
                _LEFT.setdefault(n, {"name": n, "since": _UNOWNED[n], "why": why})
                _LEFT[n]["why"] = why
        _say_once("cap", "%s: %s" % (why, ", ".join(sorted(loose))))
        return []
    _SAID.pop("cap", None)
    closed = {_tmux.to_mindflock_tmux_name(t) for t in _closed_titles()}
    stopped: List[str] = []
    for name in loose:
        with _LOCK:
            seen_start = name in _SAW_START
            since = _UNOWNED.get(name, now)
        if not seen_start and name not in closed:
            with _LOCK:
                _LEFT.setdefault(
                    name,
                    {
                        "name": name,
                        "since": since,
                        "why": "no session owns it, and nothing says it was closed",
                    },
                )
            continue
        if now - since < GRACE_S:
            continue
        # Looked at again just before: a session may have taken it since.
        try:
            if name in owned_names(srv) or _teardown.is_ending(name):
                continue
        except _Unsure:
            continue
        _stop(srv, name)
        with _LOCK:
            _UNOWNED.pop(name, None)
            _LEFT.pop(name, None)
        stopped.append(name)
        _log(
            "launch guard: stopped %s: an agent MindFlock started that no "
            "session has owned for %ds",
            name,
            int(GRACE_S),
        )
    return stopped


def _stop(srv: Any, name: str) -> None:
    """Stop the tmux session ``name`` exactly, and what of its process tree
    outlives the hangup."""
    from backend.web.core import sleep as _sleep

    tree: list = []
    try:
        tree = _sleep._pane_tree(name)
    except Exception:  # noqa: BLE001
        tree = []
    srv._kill_named_session(name)
    if tree:
        try:
            _sleep._reap(tree)
        except Exception:  # noqa: BLE001
            pass


async def run_loop(srv: Any, first_delay: float = FIRST_DELAY_S) -> None:
    """:func:`pass_once` after ``first_delay``, then every :data:`INTERVAL_S`,
    on the ticks' own pool."""
    await asyncio.sleep(first_delay)
    while True:
        try:
            await srv._in_bg_pool(pass_once, srv)
        except Exception:  # noqa: BLE001 — the net must never die
            pass
        await asyncio.sleep(INTERVAL_S)
