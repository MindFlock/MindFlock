"""One quiet notice per memory episode (SPEC §13.1 "One bell entry per
easing episode"; docs/placement.md "One notice per memory episode").

When this computer runs short of memory, MindFlock takes several steps in a
row: idle sessions are put to sleep (core.sleep, core.memory_shield), a
session moves to another computer (core.placement_offload →
core.placement_handoff), a new start waits (core.launch_gate), a move fails
and rolls back. Each of those emits its own event. This module collects them
into ONE **episode**, from the moment memory turns tight until it eases, and
says what happened once, at the end:

* ``system.memory_eased`` (``session`` "", ``new`` the episode id), data::

    {"id", "started", "ended", "peak": "low" | "critical" | "busy",
     "cause": "memory" | "cpu", "causes": ["memory", "cpu"],
     "slept": [title], "moved": [{"title", "device", "label", "id", "line"}],
     "held": [title], "paused": [title],
     "failed": [{"title", "device", "label", "why"}],
     "detail": "Memory was tight: moved search-index to mac-mini and put 2
                idle sessions to sleep",
     "bell": bool, "lines": {title: pane line}, "undo": [{"title", "id"}]}

  ``detail`` is the one bell entry's sentence (:func:`sentence`); ``bell``
  is false when nothing was done (memory eased by itself: no entry). No
  toast: the UI lists it in the bell, the phone in its feed. ``lines`` is
  the line each moved session's pane shows ("Moved to mac-mini to free
  memory on studio-laptop, with feat/x."); ``undo`` is what **Bring it
  back** undoes (``POST /api/placement/moves/{id}/undo``).

* While the episode is open, :func:`status` (``GET /api/memory/capacity`` →
  ``shield.episode``) has the present-tense sentence, and in **Ask me** mode
  (``placement.auto_move`` "ask") :func:`cards` is ONE decision card
  (core.decisions' contract, kind ``memory_move``) for the move step 3
  proposed: **Move it** accepts the proposal, **Don't move it** dismisses
  it (``POST /api/placement/proposals/{id}/accept|dismiss``).

**Memory or CPU: one episode, with its cause** (T-146, SPEC §13.1 "One
idea, one name"). A computer runs short of memory or of CPU, and the same
episode collects both: ``causes`` lists what was short during it (memory
first), and ``cause`` is ``memory`` whenever memory was short (memory wins),
else ``cpu``. The sentence says which: "Memory was tight: …", "CPU was busy:
…", or "Memory was tight and CPU was busy: …". The CPU level comes from
core.cpu_level (``busy``; ``unknown`` counts as ok). Steps 1, 3 and 4 count
for CPU as for memory; step 2 (sleep) never happens for CPU.

**When an episode starts and ends.** It opens when memory reads ``low`` or
``critical``, or the CPU reads ``busy`` (:func:`Episodes.observe`, fed by
the memory watch through :func:`memory_shield.tick` every 10 s, both
levels, and by ``system.memory_changed``), or when a ladder step happens
with none open (the step proves it is short). It ends once memory and CPU
have both read ``ok`` for :data:`EASE_SECONDS`: a level that flaps ok → low
→ ok inside that window is one episode, not three.

**What counts** (read off the event bus, never by editing the emitters):

* slept — ``system.sessions_slept`` with ``reason`` "memory";
* moved — ``placement.moved`` that was automatic, said "memory" in its
  reason, or was a proposal of this episode the person accepted;
* couldn't move — ``placement.decision`` rows ``move.rolled_back`` /
  ``move.refused`` / ``move.failed`` for such a move (a later success for
  the same session takes it off the list);
* held — a start the launch gate queued for memory or CPU (``why``
  "memory" / "cpu") while the episode was open (``system.memory_changed``
  with ``cause`` "launch_gate" carries the queue);
* paused — a session whose next turn waited because ladder step 4 paused
  new turns (``system.turns_paused`` with ``reason`` "memory" or "cpu",
  core.turn_pause);
* a proposal (``placement.move_proposed``) is remembered for the Ask-me
  card and for counting its move. One made to free memory goes once memory
  has read fine for :data:`EASE_SECONDS` while the episode stays open for
  the CPU alone (core.placement_offload.memory_eased); the CPU's stay.

**Restarts.** The open episode and the last :data:`KEEP` closed ones are
written to ``memory_episodes.json`` under the MindFlock home
(``$MINDFLOCK_MEMORY_EPISODES_FILE``) on every change. A restart mid-episode
keeps collecting into the same episode (not lost); an episode is announced
once — it is marked ``announced`` in the file, and one that closed but was
not yet announced when the server stopped is announced on the next load
(not doubled).

Stdlib only at import; everything else is imported lazily. Never raises out
of a public call.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from typing import Any, Callable, Dict, Iterable, List, Optional

__all__ = [
    "EASE_SECONDS",
    "EVENT",
    "Episodes",
    "EPISODES",
    "cards",
    "ensure_watching",
    "observe",
    "pane_line",
    "path",
    "present_sentence",
    "sentence",
    "status",
]

#: The event emitted once per episode, at its end.
EVENT = "system.memory_eased"
#: The decision card's kind (core.decisions contract).
CARD_KIND = "memory_move"
#: Memory must read ok this long before an episode ends.
EASE_SECONDS = 60.0
#: Closed episodes kept in the file (the newest).
KEEP = 20
#: Names listed before a part says a count instead ("moved 4 sessions").
MAX_NAMES = 3
#: The levels that are "tight" (docs/vocabulary.md: Memory fine / tight).
TIGHT = ("low", "critical")
#: Per cause, the levels that make this computer short (CPU fine / busy).
SHORT = {"memory": TIGHT, "cpu": ("busy",)}
#: Per cause, the levels that read fine (CPU ``unknown`` behaves as ok).
FINE = {"memory": ("ok",), "cpu": ("ok", "unknown")}
CAUSES = ("memory", "cpu")
#: Placement log kinds that mean a move did not happen.
_FAILED_KINDS = frozenset({"move.rolled_back", "move.refused", "move.failed"})


def _info(fmt: str, *args) -> None:
    try:
        from backend import log as _log

        logger = _log.InfoLog or _log.ErrorLog
        if logger is not None:
            logger.Printf("memory episode: " + fmt, *args)
    except Exception:  # noqa: BLE001 — a log line never breaks the collector
        pass


def path() -> str:
    """``$MINDFLOCK_MEMORY_EPISODES_FILE``, else
    ``<config dir>/memory_episodes.json``."""
    env = os.environ.get("MINDFLOCK_MEMORY_EPISODES_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "memory_episodes.json"), "memory episodes"
    )


# --------------------------------------------------------------------------- #
# Words (pure)
# --------------------------------------------------------------------------- #
def _join(parts: List[str]) -> str:
    """``a`` · ``a and b`` · ``a, b and c``."""
    parts = [p for p in parts if p]
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _sessions(n: int, what: str = "session") -> str:
    return "1 %s" % what if n == 1 else "%d %ss" % (n, what)


def _by_label(items: List[dict]) -> List[tuple]:
    """``[(label, [titles])]`` in first-seen order."""
    out: Dict[str, List[str]] = {}
    for it in items:
        label = str(it.get("label") or it.get("device") or "")
        out.setdefault(label, []).append(str(it.get("title") or ""))
    return list(out.items())


def _moves_phrase(verb: str, items: List[dict]) -> str:
    """``moved search-index to mac-mini`` · ``moved a and b to mac-mini`` ·
    ``moved a to mac-mini and b to work-pc`` · ``moved 4 sessions to
    mac-mini`` (more than :data:`MAX_NAMES`)."""
    if not items:
        return ""
    groups = _by_label(items)
    if len(items) > MAX_NAMES:
        if len(groups) == 1 and groups[0][0]:
            return "%s %s to %s" % (verb, _sessions(len(items)), groups[0][0])
        return "%s %s" % (verb, _sessions(len(items)))
    bits = []
    for label, titles in groups:
        names = _join(titles)
        bits.append("%s to %s" % (names, label) if label else names)
    return "%s %s" % (verb, _join(bits))


def _parts(ep: dict) -> List[str]:
    """What was done, in the order the sentence says it: moved, slept, held,
    paused, couldn't move."""
    parts = []
    parts.append(_moves_phrase("moved", list(ep.get("moved") or [])))
    slept = len(ep.get("slept") or [])
    if slept:
        parts.append("put %s to sleep" % _sessions(slept, "idle session"))
    held = len(ep.get("held") or [])
    if held:
        parts.append("kept %s waiting" % _sessions(held, "new start"))
    paused = len(ep.get("paused") or [])
    if paused:
        parts.append("paused new turns in %s" % _sessions(paused))
    parts.append(_moves_phrase("couldn't move", list(ep.get("failed") or [])))
    return [p for p in parts if p]


def did_something(ep: dict) -> bool:
    return bool(_parts(ep))


def causes_of(ep: Optional[dict]) -> List[str]:
    """What was short in ``ep``, memory first (an episode from before CPU
    joined the ladder names none: it was memory's)."""
    got = (ep or {}).get("causes")
    out = [c for c in CAUSES if isinstance(got, list) and c in got]
    return out or ["memory"]


def cause_of(ep: Optional[dict]) -> str:
    """``memory`` when memory was short at all (memory wins), else ``cpu``."""
    return causes_of(ep)[0]


def _lead(ep: dict, past: bool) -> str:
    """``Memory was tight`` · ``CPU was busy`` · ``Memory was tight and CPU
    was busy`` (``is`` in the present)."""
    verb = "was" if past else "is"
    words = {"memory": "Memory %s tight" % verb, "cpu": "CPU %s busy" % verb}
    return " and ".join(words[c] for c in causes_of(ep))


def sentence(ep: dict) -> str:
    """The bell entry, past tense: ``Memory was tight: moved search-index to
    mac-mini and put 2 idle sessions to sleep`` · ``CPU was busy: kept 1
    new start waiting``. Nothing done: ``Memory was tight and eased by
    itself`` (``CPU was busy and eased by itself``; both: ``… and both eased
    by themselves``)."""
    parts = _parts(ep)
    lead = _lead(ep, True)
    if not parts:
        if len(causes_of(ep)) > 1:
            return lead + ", and both eased by themselves"
        return lead + " and eased by itself"
    return lead + ": " + _join(parts)


def present_sentence(ep: dict, proposal: Optional[dict] = None) -> str:
    """While it is still happening: ``Memory is tight: put 2 idle sessions
    to sleep so far.`` · ``CPU is busy: kept 1 new start waiting so far.``
    (+ ``docs-refresh can move to mac-mini.`` when a move waits on the
    person)."""
    parts = _parts(ep)
    lead = _lead(ep, False)
    out = "%s: %s so far." % (lead, _join(parts)) if parts else lead + "."
    if proposal:
        out += " %s can move to %s." % (
            proposal.get("title") or "A session",
            proposal.get("label") or proposal.get("device") or "another computer",
        )
    return out


def pane_line(move: dict, here: str = "") -> str:
    """The line a moved session's pane shows (SPEC §13.1 "The session
    itself"): ``Moved to mac-mini to free memory on studio-laptop, with
    feat/redis-queue, 2 uncommitted files and the conversation.`` Only what
    is known is said: ``Moved to mac-mini to free memory.`` A move for CPU
    (``cause`` "cpu") says ``to ease the CPU``."""
    label = str(move.get("label") or move.get("device") or "another computer")
    why = "ease the CPU" if move.get("cause") == "cpu" else "free memory"
    out = "Moved to %s to %s" % (label, why)
    if here:
        out += " on %s" % here
    with_ = []
    if move.get("branch"):
        with_.append(str(move["branch"]))
    changed = move.get("changed")
    if isinstance(changed, int) and not isinstance(changed, bool) and changed > 0:
        with_.append("%d uncommitted file%s" % (changed, "" if changed == 1 else "s"))
    if move.get("conversation"):
        with_.append("the conversation")
    if with_:
        out += ", with " + _join(with_)
    return out + "."


def _here_name() -> str:
    """This computer's name as the others see it (its label, host or key)."""
    try:
        from backend.web.core import remote

        me = remote.self_identity() or {}
        name = str(me.get("label") or me.get("host") or me.get("key") or "")
        if name:
            return name
    except Exception:  # noqa: BLE001
        pass
    try:
        import socket

        return socket.gethostname().split(".")[0]
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- #
# The collector
# --------------------------------------------------------------------------- #
def _new_episode(now: float, level: str, cause: str = "memory") -> dict:
    cause = cause if cause in CAUSES else "memory"
    if cause == "memory":
        peak = level if level in TIGHT else "low"
    else:
        peak = "busy"
    return {
        "id": uuid.uuid4().hex[:12],
        "started": now,
        "ended": None,
        "peak": peak,
        "causes": [cause],
        "slept": [],
        "moved": [],
        "held": [],
        "paused": [],
        "failed": [],
        "proposed": {},
        "announced": False,
    }


def _emit_bus(event: str, **kw) -> None:
    from backend.web.core import events as _events

    _events.BUS.emit(event, **kw)


class Episodes:
    """The episode state machine (see the module docstring). ``emit``
    (``(event, **envelope)``), ``store`` (a file path; None = not written)
    and ``here`` (this computer's name) are injectable for tests."""

    def __init__(
        self,
        store: Optional[str] = None,
        *,
        emit: Optional[Callable[..., Any]] = None,
        here: Optional[Callable[[], str]] = None,
        ease_seconds: float = EASE_SECONDS,
    ) -> None:
        self._lock = threading.RLock()
        self._store = store
        self._emit = emit or _emit_bus
        self._here = here or _here_name
        self.ease_seconds = float(ease_seconds)
        self.open: Optional[dict] = None
        self.ok_since: Optional[float] = None
        #: cause -> whether its last reading was short (memory low/critical,
        #: CPU busy); the episode eases only once none is.
        self.short: Dict[str, bool] = {}
        #: Memory has read fine since (while the episode stays open for the
        #: CPU); its proposals go after :attr:`ease_seconds`.
        self.mem_ok_since: Optional[float] = None
        self.mem_eased = False
        self.closed: List[dict] = []
        self._loaded = False

    # -- the file ----------------------------------------------------------- #
    def _path(self) -> Optional[str]:
        if self._store is not None:
            return self._store or None
        try:
            return path()
        except Exception:  # noqa: BLE001 — no home (or a guarded one): memory only
            return None

    def load(self) -> None:
        """Read the file once (a missing or bad one reads as empty), then
        announce any episode that closed but was never announced."""
        with self._lock:
            if self._loaded:
                return
            self._loaded = True
            p = self._path()
            doc: Dict[str, Any] = {}
            if p:
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        got = json.load(f)
                    doc = got if isinstance(got, dict) else {}
                except (OSError, ValueError):
                    doc = {}
            op = doc.get("open")
            if isinstance(op, dict) and op.get("id"):
                self.open = self._clean(op)
                try:
                    self.ok_since = (
                        float(doc["ok_since"]) if doc.get("ok_since") else None
                    )
                except (TypeError, ValueError):
                    self.ok_since = None
                short = doc.get("short")
                self.short = {
                    c: bool(short.get(c))
                    for c in CAUSES
                    if isinstance(short, dict) and c in short
                }
            self.closed = [
                self._clean(e)
                for e in (doc.get("closed") or [])
                if isinstance(e, dict) and e.get("id")
            ][-KEEP:]
            pending = [e for e in self.closed if not e.get("announced")]
        for ep in pending:
            self._announce(ep)

    @staticmethod
    def _clean(ep: dict) -> dict:
        out = _new_episode(float(ep.get("started") or time.time()), "low")
        for k in ("id", "started", "ended", "peak", "announced"):
            if k in ep:
                out[k] = ep[k]
        out["causes"] = causes_of(ep)
        for k in ("slept", "held", "paused"):
            out[k] = [str(t) for t in (ep.get(k) or []) if t]
        for k in ("moved", "failed"):
            out[k] = [dict(m) for m in (ep.get(k) or []) if isinstance(m, dict)]
        prop = ep.get("proposed")
        out["proposed"] = (
            {str(k): dict(v) for k, v in prop.items() if isinstance(v, dict)}
            if isinstance(prop, dict)
            else {}
        )
        for k in ("detail", "lines", "undo"):
            if k in ep:
                out[k] = ep[k]
        return out

    def _save(self) -> None:
        p = self._path()
        if not p:
            return
        doc = {
            "version": 1,
            "open": self.open,
            "ok_since": self.ok_since,
            "short": dict(self.short),
            "closed": self.closed[-KEEP:],
        }
        try:
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            tmp = "%s.%d.tmp" % (p, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(doc, f, indent=1)
            os.replace(tmp, p)
        except OSError as err:
            _info("can't write %s (%s)", p, err)

    # -- the level ---------------------------------------------------------- #
    def observe(
        self, level: str, now: Optional[float] = None, cause: str = "memory"
    ) -> Optional[dict]:
        """One reading of ``cause`` (memory: ``ok`` / ``low`` / ``critical``;
        cpu: ``ok`` / ``busy`` / ``unknown``, unknown counting as ok;
        anything else is ignored) → the episode it closed, if any. The
        episode eases once no cause reads short."""
        now = time.time() if now is None else float(now)
        level = str(level or "")
        cause = cause if cause in CAUSES else "memory"
        self.load()
        done = None
        ids: List[str] = []
        mem_ids: Optional[List[str]] = None
        with self._lock:
            if cause == "memory" and level in SHORT[cause]:
                self.mem_ok_since = None
            if level in SHORT[cause]:
                changed = self.ok_since is not None or not self.short.get(cause)
                self.ok_since = None
                self.short[cause] = True
                if self.open is None:
                    self.open = _new_episode(now, level, cause)
                    changed = True
                else:
                    changed = self._add_cause(self.open, cause) or changed
                    if level == "critical" and self.open.get("peak") != "critical":
                        self.open["peak"] = "critical"
                        changed = True
                if changed:
                    self._save()
            elif level in FINE[cause]:
                was = self.short.pop(cause, None)
                if self.open is None or any(self.short.values()):
                    if was is not None:
                        self._save()
                    if cause == "memory" and self.open is not None:
                        mem_ids = self._memory_eased_locked(now)
                elif self.ok_since is None:
                    self.ok_since = now
                    self._save()
                elif now - self.ok_since >= self.ease_seconds:
                    ids = [
                        str(p.get("id") or "")
                        for p in (self.open.get("proposed") or {}).values()
                    ]
                    done = self._close_locked(self.ok_since)
                elif was is not None:
                    self._save()
        if mem_ids is not None:
            self._memory_proposals_end(mem_ids, now)
        if done is not None:
            self._announce(done)
            self._proposals_end(ids, float(done.get("ended") or now))
        return done

    def _memory_eased_locked(self, now: float) -> Optional[List[str]]:
        """Memory reads fine while the episode stays open for the CPU: once
        it has for :attr:`ease_seconds` (the same minute an episode needs to
        ease, so a flap keeps the card), the proposals made to free memory
        go → their ids (None: not yet, or already done for this stretch)."""
        if "memory" not in causes_of(self.open):
            return None
        if self.mem_ok_since is None:
            self.mem_ok_since = now
            self.mem_eased = False
            return None
        if self.mem_eased or now - self.mem_ok_since < self.ease_seconds:
            return None
        self.mem_eased = True  # once per eased stretch
        prop = self.open.get("proposed") or {}
        ids = []
        for t in [t for t, p in prop.items() if p.get("cause") == "memory"]:
            ids.append(str(prop.pop(t).get("id") or ""))
        self._save()
        return ids

    def _memory_proposals_end(self, ids: List[str], now: float) -> None:
        """Memory eased while the CPU is still busy: the proposals made to
        free memory no longer stand (placement_offload.memory_eased); the
        CPU's stay. Never raises."""
        try:
            from backend.web.core import placement_offload as _off

            _off.memory_eased(ids, now)
        except Exception as err:  # noqa: BLE001
            _info("can't drop the memory proposals (%s)", err)

    @staticmethod
    def _add_cause(ep: dict, cause: str) -> bool:
        """Note ``cause`` on ``ep`` (memory first) → whether it was new. A
        memory episode that the CPU joins keeps its memory peak; a CPU one
        that memory joins takes memory's (``low`` until critical)."""
        have = causes_of(ep) if ep.get("causes") else []
        if cause in have:
            return False
        ep["causes"] = [c for c in CAUSES if c in have or c == cause]
        if cause == "memory" and ep.get("peak") not in TIGHT:
            ep["peak"] = "low"
        return True

    def _proposals_end(self, ids: List[str], ended: float) -> None:
        """The episode closed: the move proposals made for it no longer
        stand (core.placement_offload.episode_closed). Never raises."""
        try:
            from backend.web.core import placement_offload as _off

            _off.episode_closed(ids, ended)
        except Exception as err:  # noqa: BLE001
            _info("can't drop the episode's proposals (%s)", err)

    def _ensure_open(self, now: float, cause: str = "memory") -> dict:
        if self.open is None:
            self.open = _new_episode(now, "low", cause)
        else:
            self._add_cause(self.open, cause)
        # A step while easing: it is still short, the ease clock restarts.
        self.ok_since = None
        return self.open

    def _close_locked(self, ended: float) -> dict:
        ep = self.open or _new_episode(ended, "low")
        self.open = None
        self.ok_since = None
        self.mem_ok_since = None
        ep["ended"] = ended
        ep["proposed"] = {}
        here = ""
        try:
            here = self._here() if ep.get("moved") else ""
        except Exception:  # noqa: BLE001
            here = ""
        for m in ep.get("moved") or []:
            m["line"] = pane_line(m, here)
        ep["detail"] = sentence(ep)
        ep["lines"] = {m["title"]: m["line"] for m in ep.get("moved") or []}
        ep["undo"] = [
            {"title": m["title"], "id": m["id"]}
            for m in ep.get("moved") or []
            if m.get("id")
        ]
        ep["announced"] = False
        self.closed.append(ep)
        self.closed = self.closed[-KEEP:]
        self._save()
        return ep

    def _announce(self, ep: dict) -> None:
        """Emit ``system.memory_eased`` once for ``ep`` (marked in the file
        first: a crash between the two loses one notice, never doubles it)."""
        with self._lock:
            if ep.get("announced"):
                return
            ep["announced"] = True
            self._save()
        data = {
            k: ep.get(k)
            for k in (
                "id",
                "started",
                "ended",
                "peak",
                "causes",
                "slept",
                "moved",
                "held",
                "paused",
                "failed",
                "detail",
                "lines",
                "undo",
            )
        }
        data["bell"] = did_something(ep)
        data["cause"] = cause_of(ep)
        data["causes"] = causes_of(ep)
        _info("%s (%s)", ep.get("detail"), ep.get("id"))
        try:
            self._emit(EVENT, new=str(ep.get("id") or ""), data=data)
        except Exception as err:  # noqa: BLE001 — a notice never breaks the watch
            _info("can't emit %s (%s)", EVENT, err)

    # -- the steps (event bus) --------------------------------------------- #
    def on_event(self, env: dict) -> None:
        """A bus subscriber: route one envelope. Never raises."""
        try:
            self._on_event(env)
        except Exception as err:  # noqa: BLE001
            _info("event skipped (%s)", err)

    def _on_event(self, env: dict) -> None:
        name = str(env.get("event") or "")
        if name not in (
            "system.memory_changed",
            "system.sessions_slept",
            "system.turns_paused",
            "placement.moved",
            "placement.move_proposed",
            "placement.decision",
        ):
            return
        data = env.get("data") or {}
        if not isinstance(data, dict):
            data = {}
        now = float(env.get("ts") or time.time())
        if name == "system.memory_changed":
            if data.get("cause") == "launch_gate":
                self._held(data.get("gate") or {}, now)
            elif env.get("old") != env.get("new"):
                self.observe(str(env.get("new") or ""), now)
            return
        self.load()
        with self._lock:
            changed = False
            if name == "system.sessions_slept":
                if str(data.get("reason") or "") != "memory":
                    return
                ep = self._ensure_open(now)
                for t in data.get("titles") or []:
                    if t and t not in ep["slept"]:
                        ep["slept"].append(str(t))
                        changed = True
            elif name == "system.turns_paused":
                why = str(data.get("reason") or "")
                if why not in CAUSES:
                    return
                ep = self._ensure_open(now, why)
                for t in data.get("titles") or [env.get("session")]:
                    if t and t not in ep["paused"]:
                        ep["paused"].append(str(t))
                        changed = True
            elif name == "placement.move_proposed":
                title = str(data.get("title") or env.get("session") or "")
                why = self._cause_of(data, title) if title else ""
                if not why:
                    return
                ep = self._ensure_open(now, why)
                ep["proposed"][title] = {
                    "id": str(data.get("id") or ""),
                    "title": title,
                    "device": str(data.get("device") or ""),
                    "label": str(data.get("label") or data.get("device") or ""),
                    "cause": why,
                    "at": now,
                }
                changed = True
            elif name == "placement.moved":
                title = str(data.get("title") or env.get("session") or "")
                why = self._cause_of(data, title) if title else ""
                if not why:
                    return
                ep = self._ensure_open(now, why)
                ep["failed"] = [f for f in ep["failed"] if f.get("title") != title]
                ep["proposed"].pop(title, None)
                if not any(m.get("title") == title for m in ep["moved"]):
                    ep["moved"].append(dict(self._move_rec(data, title), cause=why))
                changed = True
            elif name == "placement.decision":
                kind = str(data.get("kind") or "")
                title = str(data.get("session") or env.get("session") or "")
                if not title:
                    return
                if kind == "move.dismissed":
                    if self.open is not None and self.open["proposed"].pop(title, None):
                        changed = True
                elif kind in _FAILED_KINDS and self._cause_of(data, title):
                    ep = self._ensure_open(now, self._cause_of(data, title))
                    label = str(
                        (ep["proposed"].get(title) or {}).get("label")
                        or data.get("label")
                        or data.get("device")
                        or ""
                    )
                    ep["proposed"].pop(title, None)
                    if not any(
                        f.get("title") == title for f in ep["failed"]
                    ) and not any(m.get("title") == title for m in ep["moved"]):
                        ep["failed"].append(
                            {
                                "title": title,
                                "device": str(data.get("device") or ""),
                                "label": label,
                                "why": str(data.get("reason") or "")[:300],
                            }
                        )
                        changed = True
            if changed:
                self._save()

    def _cause_of(self, data: dict, title: str) -> str:
        """Whether a move (proposed, made or failed) was the ladder's, and
        for what → ``memory``, ``cpu`` or "": a reason that says memory (or
        the CPU's busy: core.placement_offload.CPU_CAUSE), a proposal of
        this episode (its cause), or automatic during an open episode (the
        episode's cause)."""
        reason = str(data.get("reason") or "").lower()
        # The CPU's cause leads its reason (placement_offload.CPU_CAUSE); the
        # target's words after it may name memory.
        if reason.startswith("this computer's cpu is busy"):
            return "cpu"
        if "memory" in reason:
            return "memory"
        if "cpu is busy" in reason:
            return "cpu"
        if self.open is None:
            return ""
        prop = self.open["proposed"].get(title)
        if prop is not None:
            return str(prop.get("cause") or cause_of(self.open))
        return cause_of(self.open) if data.get("auto") else ""

    @staticmethod
    def _move_rec(data: dict, title: str) -> dict:
        rec = {
            "title": title,
            "device": str(data.get("device") or ""),
            "label": str(data.get("label") or data.get("device") or ""),
            "id": str(data.get("id") or ""),
            "auto": bool(data.get("auto")),
        }
        # Said in the pane line when the emitter carries them (placement.moved
        # does not yet: the branch comes from the session's row).
        for k in ("branch", "changed", "conversation"):
            v = data.get(k)
            if isinstance(v, list):
                v = len(v)
            if v not in (None, "", []):
                rec[k] = v
        if "branch" not in rec:
            try:
                from backend.web.core import events as _events

                for row in _events.sessions_snapshot():
                    if isinstance(row, dict) and row.get("title") == title:
                        if row.get("branch"):
                            rec["branch"] = str(row["branch"])
                        break
            except Exception:  # noqa: BLE001
                pass
        return rec

    def _held(self, gate: dict, now: float) -> None:
        """The launch gate's queue changed: every start it holds for memory
        or CPU while an episode is open is a held start (a CPU hold notes
        the CPU on the episode)."""
        self.load()
        with self._lock:
            if self.open is None:
                return
            changed = False
            for it in gate.get("queued") or []:
                if not isinstance(it, dict) or it.get("why") not in CAUSES:
                    continue
                t = str(it.get("title") or "")
                if t and t not in self.open["held"]:
                    self.open["held"].append(t)
                    self._add_cause(self.open, str(it["why"]))
                    changed = True
            if changed:
                self._save()

    # -- reading ------------------------------------------------------------ #
    def proposal(self, proposals: Iterable[dict]) -> Optional[dict]:
        """The open proposal this episode's Ask-me card is about: one made
        during the episode (by id), else one whose reason says memory —
        the newest."""
        with self._lock:
            ep = self.open
            if ep is None:
                return None
            ours = {p.get("id") for p in ep["proposed"].values() if p.get("id")}
        best = None
        for p in proposals or ():
            if not isinstance(p, dict) or not p.get("id"):
                continue
            reason = str(p.get("reason") or "").lower()
            if p["id"] in ours or "memory" in reason or "cpu is busy" in reason:
                if best is None or float(p.get("at") or 0) > float(best.get("at") or 0):
                    best = p
        return best

    def status(self, proposals: Iterable[dict] = ()) -> dict:
        """``{"open": {...} | None, "sentence", "recent": [...]}`` (the
        newest closed first)."""
        self.load()
        prop = self.proposal(proposals)
        with self._lock:
            op = dict(self.open) if self.open else None
            recent = [dict(e) for e in reversed(self.closed)]
            ok_since = self.ok_since
        out_open = None
        if op is not None:
            out_open = {
                k: op.get(k)
                for k in (
                    "id",
                    "started",
                    "peak",
                    "causes",
                    "slept",
                    "moved",
                    "held",
                    "paused",
                    "failed",
                )
            }
            out_open["easing_since"] = ok_since
            out_open["cause"] = cause_of(op)
            out_open["causes"] = causes_of(op)
        return {
            "open": out_open,
            "sentence": present_sentence(op, prop) if op is not None else "",
            "recent": [
                {
                    k: e.get(k)
                    for k in (
                        "id",
                        "started",
                        "ended",
                        "peak",
                        "causes",
                        "slept",
                        "moved",
                        "held",
                        "paused",
                        "failed",
                        "detail",
                        "lines",
                        "undo",
                    )
                }
                for e in recent
            ],
        }

    def lines(self) -> Dict[str, str]:
        """title → pane line, for every session a recent episode moved (the
        newest wins)."""
        self.load()
        with self._lock:
            out: Dict[str, str] = {}
            for e in self.closed:
                out.update(e.get("lines") or {})
            return out

    def cards(
        self, proposals: Iterable[dict], mode: str, now: Optional[float] = None
    ) -> List[dict]:
        """The Ask-me card (core.decisions' contract), only in ``ask`` mode,
        while an episode is open and step 3 proposed a move."""
        if str(mode or "") != "ask":
            return []
        self.load()
        prop = self.proposal(proposals)
        with self._lock:
            ep = dict(self.open) if self.open else None
        if ep is None or prop is None:
            return []
        from backend.web.core import decisions as _d

        now = time.time() if now is None else float(now)
        title = str(prop.get("title") or "")
        label = str(prop.get("label") or prop.get("device") or "another computer")
        pid = str(prop["id"])
        since = float(ep.get("started") or now)
        try:
            from backend.web.core import placement_offload as _off

            mins = int(float(_off.COOLDOWN) // 60)
        except Exception:  # noqa: BLE001
            mins = 30
        base = "/api/placement/proposals/%s" % _d._enc(pid)
        return [
            {
                "id": _d._card_id(CARD_KIND, "%s:%s" % (ep["id"], pid)),
                "kind": CARD_KIND,
                "glyph": _d.GLYPHS.get(CARD_KIND, "k-question"),
                "band": "yours",
                "session": None,
                "subject": title,
                "since": since,
                "age_text": _d.age_text(since, now),
                "headline": present_sentence(ep, prop),
                "look_at": {
                    "text": "It moves at its next pause, with its branch, its "
                    "changes and the conversation. Bring back returns it."
                },
                "folds": [],
                "yes": _d._yes(
                    "Move it",
                    "%s moves to %s at its next pause" % (title, label),
                ),
                "no": _d._no(
                    "Don't move it",
                    "%s stays here; it isn't offered again for %d min" % (title, mins),
                ),
                "extras": [],
                "_acts": {
                    "yes": [_d._post(base + "/accept")],
                    "no": [_d._post(base + "/dismiss")],
                },
            }
        ]

    def reset(self) -> None:
        with self._lock:
            self.open = None
            self.ok_since = None
            self.short = {}
            self.mem_ok_since = None
            self.mem_eased = False
            self.closed = []
            self._loaded = False


# --------------------------------------------------------------------------- #
# The process-wide collector
# --------------------------------------------------------------------------- #
EPISODES = Episodes()
_WATCH: Dict[str, Any] = {"unsub": None}
_WATCH_LOCK = threading.Lock()


def ensure_watching() -> None:
    """Subscribe :data:`EPISODES` to the event bus (idempotent)."""
    with _WATCH_LOCK:
        if _WATCH["unsub"] is not None:
            return
        try:
            from backend.web.core import events as _events

            _WATCH["unsub"] = _events.BUS.subscribe(EPISODES.on_event)
        except Exception as err:  # noqa: BLE001
            _info("can't watch the event bus (%s)", err)
            return
    EPISODES.load()


def observe(
    level: str, now: Optional[float] = None, cause: str = "memory"
) -> Optional[dict]:
    """The memory watch's reading of ``cause`` (core.memory_shield.tick:
    memory's level, then the CPU's). Never raises."""
    try:
        ensure_watching()
        return EPISODES.observe(level, now, cause)
    except Exception as err:  # noqa: BLE001
        _info("observe failed (%s)", err)
        return None


def _proposals() -> List[dict]:
    try:
        from backend.web.core import placement_offload as _off

        return list(_off.proposals())
    except Exception:  # noqa: BLE001
        return []


def _mode() -> str:
    try:
        from backend.web.core import placement_store as _store

        return str(_store.load().get("auto_move") or "ask")
    except Exception:  # noqa: BLE001
        return "ask"


def status() -> dict:
    """For ``GET /api/memory/capacity`` → ``shield.episode``. Never raises."""
    try:
        return EPISODES.status(_proposals())
    except Exception:  # noqa: BLE001
        return {"open": None, "sentence": "", "recent": []}


def cards(now: Optional[float] = None) -> List[dict]:
    """The Ask-me card for ``GET /api/decisions`` (``cards_in``). Never
    raises."""
    try:
        return EPISODES.cards(_proposals(), _mode(), now)
    except Exception:  # noqa: BLE001
        return []


def _reset_for_tests() -> None:
    with _WATCH_LOCK:
        unsub = _WATCH["unsub"]
        _WATCH["unsub"] = None
    if callable(unsub):
        unsub()
    EPISODES.reset()
