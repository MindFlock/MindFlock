"""The session engine: config/state/storage + the in-memory instance set.

``get_engine()`` returns a process-wide singleton (the in-memory ``instances``
dict is the live source of truth, shared with the 4s adopt loop and background
spawn tasks, so it must NOT be rebuilt per request). The reload/adopt loop that
pulls in instances written by other processes (the TUI, a co-running pipeline)
lives here too.

Multi-server convergence (L1): several servers can share one
``~/.mindflock/state.json``. Two rules keep them from resurrecting each
other's dead sessions:

* **Deletion tombstones** — deleting a session records ``{title: deleted_ts}``
  in the state file's ``tombstones`` map (pruned after 24h). Merge-on-save and
  the adopt/reload path drop any instance whose title carries a tombstone
  NEWER than the instance's own last-updated stamp, so a deletion propagates
  to every co-running server instead of ping-ponging back from their merges.
  Re-creating a session with the same title clears its tombstone (the new
  instance's timestamps postdate it).
* **Liveness validation** — adopt and merge skip/drop instances whose worktree
  directory is gone AND whose tmux session no longer exists, with a ~120s
  grace window from creation/last-known activity so in-flight provisioning is
  never culled. Paused sessions are exempt (no tmux by design; and one
  paused by a build up to 0.7.5 has no worktree either — only its branch).
  A session culled this way when the engine
  LOADS is never dropped silently: it lands in Recently closed with
  ``reason: "workspace missing"``, ``wiped`` and ``branch_exists`` (see
  :func:`backend.web.core.recently_closed.record_missing_workspace`).

Instances the engine drops on its own (the tombstone convergence above, in
``Engine.save`` and ``_sync_external_instances``) never pass through a route,
so the web server registers a removal listener on its engine
(:meth:`Engine.add_removal_listener`) to run the same per-title teardown the
delete routes do.
"""

from __future__ import annotations

import asyncio
import datetime as _dt
import json
import os
import subprocess
import threading
import time
from typing import Callable, Dict, Iterable, List, Mapping, NamedTuple, Optional

from backend import config, log
from backend.fsutil import stat_sig
from backend import session
from backend.session import mux

# Tombstones older than this are pruned on every save (a co-running server
# only needs to see one within its merge/adopt cycle, i.e. seconds).
TOMBSTONE_TTL_SECONDS = 24 * 3600.0
# How long a freshly created / recently active instance is exempt from the
# dead-instance cull (worktree missing + tmux gone) — provisioning can take
# a while before the worktree dir exists.
ADOPT_GRACE_SECONDS = 120.0


def _epoch(dt) -> float:
    """A datetime's epoch seconds, or 0.0 when absent/unparseable."""
    try:
        return float(dt.timestamp()) if dt is not None else 0.0
    except Exception:  # noqa: BLE001
        return 0.0


def _data_last_seen(data) -> float:
    """Last-known activity for a serialized instance (created/updated max)."""
    return max(
        _epoch(getattr(data, "created_at", None)),
        _epoch(getattr(data, "updated_at", None)),
    )


def _inst_last_seen(inst) -> float:
    """Last-known activity for an in-memory instance (created/updated max)."""
    return max(
        _epoch(getattr(inst, "CreatedAt", None)),
        _epoch(getattr(inst, "UpdatedAt", None)),
    )


def _prune_tombstones(tombs: dict, now: float) -> Dict[str, float]:
    """Drop malformed entries and any tombstone older than the 24h TTL."""
    out: Dict[str, float] = {}
    for title, ts in (tombs or {}).items():
        try:
            ts = float(ts)
        except (TypeError, ValueError):
            continue
        if isinstance(title, str) and title and now - ts < TOMBSTONE_TTL_SECONDS:
            out[title] = ts
    return out


def _merge_tombstones(a: dict, b: dict) -> Dict[str, float]:
    """Union of two tombstone maps, keeping the newest timestamp per title."""
    out = dict(a or {})
    for title, ts in (b or {}).items():
        if title not in out or ts > out[title]:
            out[title] = ts
    return out


def _is_tombstoned(title: str, last_seen: float, tombs: dict) -> bool:
    """True when ``title`` carries a tombstone NEWER than the instance's own
    last-updated stamp (a same-name session re-created after the deletion has
    newer timestamps and survives)."""
    ts = tombs.get(title)
    return ts is not None and float(ts) > last_seen


#: title -> monotonic time until which "its tmux session exists" is taken as
#: read. :meth:`Engine.save` asks this under the cross-process state lock for
#: another server's session whose folder is gone; one that is alive was asked
#: again by every save, a tmux process each time with every other save (and
#: every co-running server) waiting behind it. Only "exists" is remembered: a
#: session found gone is dropped from the file and never asked about again,
#: so the worst a stale answer does is keep a dead row this much longer.
_TMUX_ALIVE: Dict[str, float] = {}
_TMUX_ALIVE_S = 30.0


def _tmux_session_exists(title: str) -> bool:
    """Best-effort: does the mindflock tmux session for ``title`` exist?"""
    now = time.monotonic()
    if _TMUX_ALIVE.get(title, 0.0) > now:
        return True
    try:
        from backend.session import tmux as _tmux

        name = _tmux.to_mindflock_tmux_name(title)
        alive = (
            mux.run(
                ["tmux", "has-session", "-t", "=" + name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        )
    except Exception:  # noqa: BLE001 — no tmux binary etc. = "doesn't exist"
        return False
    if alive:
        if len(_TMUX_ALIVE) > 256:
            _TMUX_ALIVE.clear()
        _TMUX_ALIVE[title] = now + _TMUX_ALIVE_S
    else:
        _TMUX_ALIVE.pop(title, None)
    return alive


def _data_looks_dead(data, now: float) -> bool:
    """True when a serialized instance's workspace is gone AND its tmux
    session no longer exists (outside the provisioning grace window).

    Paused sessions are never dead this way — their agent's tmux is stopped
    by design, and one paused by a build up to 0.7.5 has no worktree either
    (only its branch). An instance with no recorded worktree
    path can't be judged and is kept.
    """
    try:
        if int(data.status) == int(session.Paused):
            return False
        wt = (getattr(data.worktree, "worktree_path", "") or "").strip()
        if not wt:
            return False  # nothing recorded to validate against
        if os.path.isdir(wt):
            return False
        if now - _data_last_seen(data) < ADOPT_GRACE_SECONDS:
            return False  # in-flight provisioning / just-created
        return not _tmux_session_exists(data.title)
    except Exception:  # noqa: BLE001 — when in doubt, keep it
        return False


def _load_disk_tombstones(state=None, now: Optional[float] = None) -> Dict[str, float]:
    """The (pruned) tombstone map currently on disk. Never raises."""
    if now is None:
        now = time.time()
    try:
        st = state if state is not None else config.LoadState()
        return _prune_tombstones(getattr(st, "tombstones", {}) or {}, now)
    except Exception:  # noqa: BLE001
        return {}


def _record_dropped_at_load(data) -> None:
    """Record a session dropped at load for a missing workspace in Recently
    closed (:func:`recently_closed.record_missing_workspace`). Never raises."""
    try:
        from backend.web.core import recently_closed

        recently_closed.record_missing_workspace(data)
    except Exception:  # noqa: BLE001 — recording must never break the seed
        pass


class Engine:
    """Holds the storage + the in-memory set of instances (keyed by title)."""

    def __init__(self) -> None:
        self.cfg = config.LoadConfig()
        self.state = config.LoadState()
        self.storage = session.NewStorage(self.state)
        self.instances: Dict[str, session.Instance] = {}
        # Guards mutations / check-then-act sequences on ``instances``: the
        # 4s adopt loop mutates it from a worker thread (asyncio.to_thread)
        # while API handlers mutate it on the event loop. Reentrant so nested
        # helpers can take it again. Never held across slow operations
        # (subprocess calls, Start/Kill) — only around the dict access itself.
        self.lock = threading.RLock()
        # Called as ``cb(title)`` for every instance THIS engine drops from
        # ``instances`` on its own (tombstone convergence). Per engine, not
        # global, so a throwaway Engine (tests, tools) never runs the server's
        # teardown against the live registry.
        self.removal_listeners: List[Callable[[str], None]] = []
        # Whether the saved sessions were read: False when state.json could
        # not be read or parsed, so an empty ``instances`` then means
        # "unknown", never "every session is gone" (placement_offload.expire).
        self.instances_loaded = False
        # Seed from persisted state so previously-created sessions show up —
        # skipping tombstoned entries (deleted by a co-running server) and
        # instances whose workspace + tmux session are both gone (L1). One bad
        # entry no longer aborts the whole seed.
        now = time.time()
        tombs = _prune_tombstones(getattr(self.state, "tombstones", {}) or {}, now)
        try:
            from backend.session.instance import FromInstanceData
            from backend.session.storage import InstanceData

            raw = self.state.GetInstances()
            if isinstance(raw, (bytes, bytearray)):
                raw = bytes(raw).decode("utf-8")
            found: List[str] = []
            for x in (json.loads(raw) if raw else []) or []:
                data = InstanceData.from_dict(x)
                if not data.title:
                    continue
                found.append(data.title)
                if _is_tombstoned(data.title, _data_last_seen(data), tombs):
                    continue
                if _data_looks_dead(data, now):
                    # Never silently: a Recently closed entry says why it
                    # went and whether its branch survives (+ a log line).
                    _record_dropped_at_load(data)
                    continue
                try:
                    # attach=False: no server-side PTY. The web layer talks to
                    # sessions via `tmux send-keys` and the terminal websocket
                    # attaches on its own; a server-held attach would shrink
                    # the window to the smallest client and duplicate
                    # keystroke routing (same reason _sync_external_instances
                    # passes attach=False).
                    inst = FromInstanceData(data, attach=False)
                except Exception as err:  # noqa: BLE001
                    if log.ErrorLog is not None:
                        log.ErrorLog.Printf(
                            "failed to load instance %s: %v", data.title, err
                        )
                    continue
                self.instances[inst.Title] = inst
            self.instances_loaded = True
            from backend.web.core import spawn_intent as _spawn_intent

            _spawn_intent.place_saved(found, loaded=True)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to load instances: %v", err)

    def add_removal_listener(self, cb: Callable[[str], None]) -> None:
        """Register ``cb(title)`` for engine-side removals (idempotent)."""
        if cb not in self.removal_listeners:
            self.removal_listeners.append(cb)

    def remove_removal_listener(self, cb: Callable[[str], None]) -> None:
        """Unregister a removal listener (no-op when absent)."""
        try:
            self.removal_listeners.remove(cb)
        except ValueError:
            pass

    def _notify_removed(self, titles: Iterable[str]) -> None:
        """Tell every removal listener about each dropped title.

        Call AFTER the registry and state-file locks are released (a listener
        may itself save). One title at a time; a failing listener is logged
        and never raises into the engine.
        """
        for title in titles:
            for cb in list(getattr(self, "removal_listeners", ()) or ()):
                try:
                    cb(title)
                except Exception as err:  # noqa: BLE001 — never break a sync
                    if log.ErrorLog is not None:
                        log.ErrorLog.Printf(
                            "removal listener failed for %s: %v", title, err
                        )

    def default_program(self) -> str:
        """The agent CLI new sessions launch with.

        Deliberately NOT ``self.cfg.GetProgram()``: that reads only the engine
        config, which ignores the default the user picked in Settings → Agent
        provider (stored as ``coding_cli.default_provider``). Resolving through
        the shared chain also means this is read fresh rather than from the
        config snapshot taken at server start, so changing the default takes
        effect without a restart.
        """
        from backend.config.program import resolve_default_program

        return resolve_default_program()

    def save(self, exclude_titles=()) -> None:
        """Persist instances, merging in entries written by other processes.

        A plain "write my in-memory set" would clobber instances that another
        process (e.g. MindFlock persisting sessions via the engine) wrote to
        state.json after this server started. So we re-read the file fresh and
        keep any on-disk instance whose title this server neither owns nor is
        explicitly removing (``exclude_titles``). Reads use the pure
        ``InstanceData.from_dict`` (no tmux/worktree reconstruction side
        effects).

        L1 convergence rules applied here:
          * every ``exclude_titles`` entry gets a deletion tombstone (now);
          * in-memory instances tombstoned by another server are dropped
            (never written back — deletions converge instead of resurrecting);
          * surviving owned instances newer than their tombstone clear it
            (same-name re-create after delete);
          * merged-in on-disk instances are dropped when tombstoned or when
            their workspace AND tmux session are both gone (post-grace).
        """
        from backend.session.storage import InstanceData, _marshal_instances

        dropped: List[str] = []
        try:
            now = time.time()
            exclude = set(exclude_titles)

            # Hold the cross-process state lock for the whole read-merge-write
            # so a co-running server can't write between our read and our save
            # (lost update). Reentrant: the inner LoadState/SaveState nest.
            with config.state_file_lock():
                # Fresh disk state: other servers' instances AND their
                # tombstones.
                fresh = None
                try:
                    fresh = config.LoadState()
                except Exception as err:  # noqa: BLE001
                    if log.ErrorLog is not None:
                        log.ErrorLog.Printf("merge-on-save state read failed: %v", err)
                tombs = _merge_tombstones(
                    _prune_tombstones(getattr(self.state, "tombstones", {}) or {}, now),
                    _load_disk_tombstones(fresh, now),
                )
                # Record the deletions this save performs.
                for title in exclude:
                    tombs[title] = now

                # Deletions from other servers apply to OUR in-memory set too —
                # otherwise this server writes the dead session right back.
                with self.lock:
                    for title, inst in list(self.instances.items()):
                        if title in exclude:
                            continue
                        if _is_tombstoned(title, _inst_last_seen(inst), tombs):
                            self.instances.pop(title, None)
                            dropped.append(title)

                    mine = [i for i in self.instances.values() if i.Started()]
                mine_titles = {i.Title for i in mine}
                # A surviving owned session re-created after a deletion clears
                # the old tombstone, so deleting it AGAIN later works.
                for i in mine:
                    ts = tombs.get(i.Title)
                    if ts is not None and _inst_last_seen(i) >= ts:
                        tombs.pop(i.Title, None)

                datas = [i.ToInstanceData() for i in mine]
                try:
                    raw = fresh.GetInstances() if fresh is not None else b""
                    if isinstance(raw, (bytes, bytearray)):
                        raw = bytes(raw).decode("utf-8")
                    for x in (json.loads(raw) if raw else []) or []:
                        t = x.get("title")
                        if not t or t in mine_titles or t in exclude:
                            continue
                        data = InstanceData.from_dict(x)
                        if _is_tombstoned(t, _data_last_seen(data), tombs):
                            continue
                        if _data_looks_dead(data, now):
                            continue
                        datas.append(data)
                except Exception as merge_err:  # noqa: BLE001
                    if log.ErrorLog is not None:
                        log.ErrorLog.Printf("merge-on-save read failed: %v", merge_err)
                self.state.tombstones = tombs
                self.state.SaveInstances(_marshal_instances(datas))
            # A start another computer placed here is only now not lost by a
            # restart (or was removed here): its receipt may say so.
            from backend.web.core import spawn_intent as _spawn_intent

            _spawn_intent.place_saved(mine_titles | exclude)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to save instances: %v", err)
        # Outside both locks: a listener may itself save.
        self._notify_removed(dropped)


_ENGINE: Optional[Engine] = None


def get_engine() -> Engine:
    """The process-wide engine singleton (built on first use)."""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = Engine()
    return _ENGINE


class DiskView(NamedTuple):
    """What state.json says about every server's sessions."""

    live: frozenset  # saved and not deleted since
    #: title -> epoch it was deleted (or closed) by some server; a session
    #: created AFTER that epoch under the same title is a new one.
    tombstoned: Mapping[str, float]


def disk_view() -> DiskView:
    """Every server's saved, undeleted session titles plus the tombstoned
    ones. A loop that judges "is this session gone?" from its own
    ``engine.instances`` alone mistakes a co-running server's brand-new
    session for a deleted one — but a session reaches state.json only once
    it has STARTED (minutes for a provisioned workspace), so absence here is
    not proof either: only a tombstone is. Never raises (unreadable →
    empty)."""
    try:
        state = config.LoadState()
        tombs = _load_disk_tombstones(state)
        raw = state.GetInstances()
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8")
        items = json.loads(raw) if raw else []
    except Exception:  # noqa: BLE001
        return DiskView(frozenset(), {})
    live = set()
    for x in items or []:
        title = x.get("title") if isinstance(x, dict) else None
        if not title:
            continue
        ts = tombs.get(title)
        if ts is not None:
            seen = 0.0
            for k in ("created_at", "updated_at"):
                try:
                    seen = max(seen, _dt.datetime.fromisoformat(str(x[k])).timestamp())
                except (KeyError, TypeError, ValueError):
                    pass
            if float(ts) > seen:
                continue
        live.add(title)
    return DiskView(
        frozenset(live), {t: float(ts) for t, ts in tombs.items() if t not in live}
    )


def looks_dead_on_disk(title: str) -> bool:
    """``title``'s state.json entry is one :func:`_sync_external_instances`
    never adopts: its workspace AND its tmux session are gone (past the
    adopt grace). :func:`disk_view` still lists it as live — it stays until
    some server saves the file again — so a loop asking "is this other
    server's session alive?" checks this too. Costs a state read and a tmux
    probe: call it for a few titles, not every entry. Never raises."""
    from backend.session.storage import InstanceData

    try:
        raw = config.LoadState().GetInstances()
        if isinstance(raw, (bytes, bytearray)):
            raw = bytes(raw).decode("utf-8")
        for x in json.loads(raw) if raw else []:
            if isinstance(x, dict) and x.get("title") == title:
                return _data_looks_dead(InstanceData.from_dict(x), time.time())
    except Exception:  # noqa: BLE001 — when in doubt, alive
        return False
    return False


# (mtime_ns, size) of state.json at the last sync, plus the tombstones parsed
# from that same read — the fast path below still needs them.
_LAST_STATE_SIG: list = [None, None]


def _sync_external_instances() -> int:
    """Pull instances written to state.json by other processes into the engine.

    Reconstructs each on-disk instance not already in the engine without
    attaching its tmux session (no server-side PTY). Returns the number newly
    added. Kills go through the API — but deletions performed by a co-running
    server (tombstones, L1) ARE applied here: a tombstoned in-memory instance
    is dropped, and tombstoned / dead on-disk entries are never adopted.

    When state.json is unchanged since the last sync (the common case on the
    4s loop), the read+parse+adopt work is skipped; only the in-memory
    tombstone drop still runs (an instance can be added to THIS engine's
    memory between syncs without touching the file).
    """
    from backend.session.instance import FromInstanceData
    from backend.session.storage import InstanceData

    from backend.web.core import rename as _rename

    engine = get_engine()
    now = time.time()
    sig = None
    try:
        state_path = os.path.join(config.GetConfigDir(), config.StateFileName)
        st = os.stat(state_path)
        sig = stat_sig(st, state_path)
    except Exception:  # noqa: BLE001 — stat trouble: fall through to a full sync
        pass
    if sig is not None and sig == _LAST_STATE_SIG[0] and _LAST_STATE_SIG[1] is not None:
        tombs = _LAST_STATE_SIG[1]
        dropped: List[str] = []
        with engine.lock:
            for title, inst in list(engine.instances.items()):
                if _is_tombstoned(title, _inst_last_seen(inst), tombs):
                    engine.instances.pop(title, None)
                    dropped.append(title)
        engine._notify_removed(dropped)
        return 0
    state = config.LoadState()
    tombs = _load_disk_tombstones(state, now)
    _LAST_STATE_SIG[0] = sig
    _LAST_STATE_SIG[1] = tombs
    # Apply other servers' deletions to the in-memory set (convergence).
    dropped = []
    with engine.lock:
        for title, inst in list(engine.instances.items()):
            if _is_tombstoned(title, _inst_last_seen(inst), tombs):
                engine.instances.pop(title, None)
                dropped.append(title)
    engine._notify_removed(dropped)
    raw = state.GetInstances()
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode("utf-8")
    try:
        items = json.loads(raw) if raw else []
    except (ValueError, TypeError):
        return 0
    added = 0
    for x in items or []:
        title = x.get("title")
        if not title or title in engine.instances:
            continue
        try:
            data = InstanceData.from_dict(x)
            if _is_tombstoned(title, _data_last_seen(data), tombs):
                continue  # deleted by another server — never re-adopt
            if _data_looks_dead(data, now):
                continue  # workspace + tmux both gone (post-grace)
            inst = FromInstanceData(data, attach=False)
            # Re-check under the lock: an API handler may have created this
            # title while we reconstructed — never clobber a live Instance.
            with engine.lock:
                if title in engine.instances:
                    continue
                # …nor bring back the old name of a session renamed since
                # the file was read: it was listed twice, and the old name
                # stayed taken.
                if _rename.renamed_away(title, _data_last_seen(data)):
                    continue
                engine.instances[title] = inst
            added += 1
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("reload: skipping %s: %v", title, err)
    return added


async def _reload_loop() -> None:
    while True:
        await asyncio.sleep(4)
        try:
            await asyncio.to_thread(_sync_external_instances)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("reload loop error: %v", err)
