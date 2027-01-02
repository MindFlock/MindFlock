"""The registry entries of :mod:`core.rename`: every store that keys state by
session title (or by its tmux name) and how a rename moves it.

One function per store, each under the store's own lock and through its own
load/save, so the store modules stay as they are. Each is registered with the
config-dir files it persists — ``tests/unit/test_rename.py`` scans the source
for ``*.json`` store names and fails on one that is neither registered here
nor listed there as not session-keyed.

Deliberately NOT here: Recently closed (a closed session keeps the name it
closed under), the worktree folder and the branch (named by branch), and the
plans of flights (they hold no session).
"""

from __future__ import annotations

import os
import time
from typing import Iterable

from backend.web.core import rename as _rename
from backend.web.core.rename import move_key, register, replace_value


def m_hub_index() -> str:
    from backend.web.core import hub

    return hub.INDEX


def _server():
    from backend.web import server

    return server


def _swap_fields(obj, old: str, new: str, keys: Iterable[str], skip=()) -> bool:
    """Replace ``old`` with ``new`` in the values of ``keys`` (a string, or a
    list of strings), anywhere inside ``obj`` except under ``skip`` keys.
    True when anything changed."""
    keys, skip = set(keys), set(skip)
    changed = False
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k in skip:
                continue
            if k in keys:
                nv = replace_value(v, old, new)
                if nv != v:
                    obj[k] = nv
                    changed = True
                    continue
            if isinstance(v, (dict, list)):
                changed = _swap_fields(v, old, new, keys, skip) or changed
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                changed = _swap_fields(v, old, new, keys, skip) or changed
    return changed


def _title_map(mod, loader: str = "_load", persist: str = "_persist"):
    """The rename of a :mod:`title_store`-style module (one ``title -> value``
    dict, loaded once, rewritten whole)."""

    def rename(old: str, new: str) -> None:
        with mod._LOCK:
            if move_key(getattr(mod, loader)(), old, new):
                getattr(mod, persist)()

    return rename


# --------------------------------------------------------------------------- #
# title -> value maps
# --------------------------------------------------------------------------- #
def _aliases(old: str, new: str) -> None:
    """The renamed session is CALLED its new title: an alias it had (or a stale
    one the new title had) would hide that again."""
    from backend.web.core import aliases

    aliases.drop(old)
    aliases.drop(new)


def _ownership(old: str, new: str) -> None:
    from backend.web.core import ownership as m

    with m._LOCK:
        if move_key(m._owners(), old, new):
            m._persist()
        move_key(m._DRIVERS, old, new)
        for c in m._CONNS.values():
            if c.get("title") == old:
                c["title"] = new
        for key in [k for k in m._INPUT_AT if k and k[0] == old]:
            m._INPUT_AT[(new,) + tuple(key[1:])] = m._INPUT_AT.pop(key)


def _sleep(old: str, new: str) -> None:
    from backend.web.core import sleep as m

    move_key(m._WOKE_AT, old, new)
    move_key(m._PERSON_WOKE_AT, old, new)
    move_key(m._WAKE_WHY, old, new)
    with m._LOCK:
        if move_key(m._load(), old, new):
            m._persist()


def _held(old: str, new: str) -> None:
    """``held.json`` (core.held, ``title -> record``) — guarded: the module
    lands from another branch. Uses its own ``rename`` when it has one, else
    its lock + load + persist/save the way the sibling stores do."""
    try:
        from backend.web.core import held as m  # type: ignore[attr-defined]
    except ImportError:
        return
    if callable(getattr(m, "rename", None)):
        m.rename(old, new)
        return
    lock = getattr(m, "_LOCK", None)
    load = getattr(m, "_load", None)
    save = getattr(m, "_persist", None) or getattr(m, "_save", None)
    if lock is None or not callable(load) or not callable(save):
        raise RuntimeError("core.held has no rename/_LOCK/_load/_persist to move a key")
    with lock:
        data = load()
        data = data[0] if isinstance(data, tuple) else data
        if isinstance(data, dict) and move_key(data, old, new):
            try:
                save()
            except TypeError:
                save(data)


def _prompt_queue(old: str, new: str) -> None:
    from backend.web.core import prompt_queue as m

    with m._LOCK:
        data = m._load()
        if move_key(data, old, new):
            m._save(data)


def _setup_trust(old: str, new: str) -> None:
    """A pending approval remembers the sessions waiting on it by title, and
    the mark of someone else's pull request is kept under its session's."""
    from backend.web.core import setup_trust as m

    if m.untrusted_why(old):
        with m._edit() as d:
            move_key(d["untrusted"], old, new)
    if not any(old in (p.get("sessions") or {}) for p in m.pending_list()):
        return
    with m._edit() as d:
        for req in d["pending"].values():
            if isinstance(req, dict) and isinstance(req.get("sessions"), dict):
                move_key(req["sessions"], old, new)


def _review_notes(old: str, new: str) -> None:
    from backend.web.core import review_notes as m

    m.rename(old, new)


def _hand_edits(old: str, new: str) -> None:
    from backend.web.core import hand_edits as m

    m.rename(old, new)


def _session_tickets(old: str, new: str) -> None:
    from backend.web.core import session_tickets as m

    m.rename(old, new)


def _overlap(old: str, new: str) -> None:
    from backend.web.core import overlap as m

    m.rename(old, new)


def _pr_watch(old: str, new: str) -> None:
    from backend.web.core import pr_watch as m

    with m._LOCK:
        data = m._load()
        if move_key(data, old, new):
            m._save(data)


def _autopilot(old: str, new: str) -> None:
    from backend.web.core import autopilot as m

    with m._LOCK:
        data = m._load()
        if move_key(data, old, new):
            m._save(data)


def _ports(old: str, new: str) -> None:
    """The block stays the session's: its running dev servers keep their
    ports (only a NEW allocation hashes the title)."""
    from backend.web.core import ports as m

    with m._lock:
        data = m._load()
        if move_key(data, old, new):
            m._save(data)


def _budget(old: str, new: str) -> None:
    from backend.web.core import budget as m

    srv = _server()
    with m._BUDGET_OV_LOCK:
        if move_key(srv._budget_overrides(), old, new):
            srv._persist_budget_overrides()
    move_key(m._BUDGET_FIRED, old, new)


def _asking(old: str, new: str) -> None:
    from backend.web.core import asking as m

    with m._LOCK:
        m._load_store()
        moved = False
        for d in (m._STATE, m._INPUT_AT, m._DIALOG_MEMO, m._DISMISSED_STORED):
            moved = move_key(d, old, new) or moved
        if moved:
            m._save_store([new], gone=[old])


def _tracker_claims(old: str, new: str) -> None:
    from backend.ticket_ingestion import tracker_claims as m

    with m._LOCK:
        claims = m._load()
        if move_key(claims, old, new):
            m._save(claims)
    try:
        m.clear_cache()
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# Stores that NAME sessions inside their records
# --------------------------------------------------------------------------- #
def _mailbox(old: str, new: str) -> None:
    """The box moves (merged into a stale box of the new name, if any) and
    every message that names the session as sender or recipient follows."""
    from backend.web.core import mailbox as m

    with m._mutate() as data:
        boxes = data["boxes"]
        changed = False
        if old in boxes:
            box = boxes.pop(old)
            if new in boxes:
                boxes[new]["messages"] = list(boxes[new].get("messages") or []) + list(
                    box.get("messages") or []
                )
            else:
                boxes[new] = box
            changed = True
        for box in boxes.values():
            for msg in box.get("messages") or []:
                for k in ("from", "to"):
                    if msg.get(k) == old:
                        msg[k] = new
                        changed = True
        if not changed:
            raise m._NoChange
        m._bump(data, new)
    with m._WAITERS_LOCK:
        move_key(m._WAITERS, old, new)


def _finished_children(old: str, new: str) -> None:
    from backend.web.core import finished_children as m

    with m._LOCK:
        data = m._load()
        changed = move_key(data, old, new)
        for entries in data.values():
            for e in entries:
                if isinstance(e, dict) and e.get("title") == old:
                    e["title"] = new
                    changed = True
        if changed:
            m._save(data)


def _auto_close(old: str, new: str) -> None:
    from backend.web.core import auto_close as m

    m.rename(old, new)


def _favorites(old: str, new: str) -> None:
    """A favorite's star follows its rename (core.favorites)."""
    from backend.web.core import favorites as m

    m.rename(old, new)


def _fair_share(old: str, new: str) -> None:
    """A "never slow this session down" pin and the scheduler's view of the
    session's scope follow the rename (core.fair_share)."""
    from backend.web.core import fair_share as m

    m.SCHED.rename(old, new)


def _remote_origin(old: str, new: str) -> None:
    """Where a session another device started came from (and its turn /
    report bookkeeping) follows the rename."""
    from backend.web.core import remote_origin as m

    m.rename(old, new)


def _flights(old: str, new: str) -> None:
    """A flight's ``session``, and the workers its join/spawn steps recorded.
    The plan copy (``steps``) is skipped: a step's ``title`` is its label."""
    from backend.web.core import flights as m

    with m._LOCK:
        flights = m._load_flights_locked()
        changed = False
        for f in flights.values():
            changed = (
                _swap_fields(f, old, new, ("session", "title", "children"), ("steps",))
                or changed
            )
        if changed:
            m._save_flights_locked(flights)


def _followups(old: str, new: str) -> None:
    """A follow-up's ``session`` (where it was made, whose agent checks it)
    and the check in flight (``checking.session``) follow the rename. A past
    check (``checks``) keeps the name it ran under, like Recently closed."""
    from backend.web.addons.followup import store as m

    def run(tx):
        if _swap_fields(tx.rows, old, new, ("session",), ("checks",)):
            tx.dirty = True

    m._transact(run)


def _limit_holds(old: str, new: str) -> None:
    """``limit_holds.json`` (core.limit_holds): the session's usage-limit
    hold (the queue driver's ``_LIMIT_STATE``) with its real reset time
    (``_LIMIT_RESET``), a paced start it is owed and its last paced turn."""
    from backend.web.core import limit_holds as m

    m.rename_session(old, new)


def _couldnt_do(old: str, new: str) -> None:
    """The "Couldn't do" list: an item's session and its tries name the
    session by its new title (core.couldnt_do)."""
    from backend.web.core import couldnt_do as m

    m.rename_session(old, new)


def _needs_you_expiry(old: str, new: str) -> None:
    """The cards that left Needs you by themselves keep naming their
    session by its new title (core.needs_you_expiry ``put_away_of``)."""
    from backend.web.core import needs_you_expiry as m

    m.rename_session(old, new)


def _deliverables(old: str, new: str) -> None:
    """A project's latest deliverables keep naming their session by its
    new title (core.deliverables)."""
    from backend.web.core import deliverables as m

    m.rename_session(old, new)


def _auto_answers(old: str, new: str) -> None:
    """What MindFlock answered Yes by itself keeps its session's new title
    (core.auto_answer)."""
    from backend.web.core import auto_answer as m

    m.rename_session(old, new)


def _work_open(old: str, new: str) -> None:
    """Open work a new session carries on stays that session's
    (core.work_open ``carried_to``)."""
    from backend.web.core import work_open as m

    m.rename_session(old, new)


def _projects(old: str, new: str) -> None:
    """A renamed session stays in its project: the name a member is shown
    under, who proposed the finish line and where a kept decision came from
    (core.projects; membership itself is by lineage id)."""
    from backend.web.core import projects as m

    m.rename_session(old, new)


def _ideas(old: str, new: str) -> None:
    """The idea backlog: a started idea keeps naming its session, so the
    rename never reads as the session closing (core.idea_backlog)."""
    from backend.web.core import idea_backlog as m

    m.rename_session(old, new)


def _unattended_stopped(old: str, new: str) -> None:
    """Routes › Running by itself's stopped rows (a route taken off, an
    agent paused) follow the session (core.unattended)."""
    from backend.web.core import unattended as m

    m.rename_stopped(old, new)


def _limit_switch(old: str, new: str) -> None:
    """A switch at a usage limit under way keeps its journal record and its
    place on an Ask-me card (core.limit_switch)."""
    from backend.web.core import limit_switch as m

    m.rename_session(old, new)


def _job_usage(old: str, new: str) -> None:
    """Scheduled job runs: a measured run keeps naming its sessions, so an
    open run never closes early as "gone" (core.job_usage)."""
    from backend.web.core import job_usage as m

    m.rename_session(old, new)


def _router(old: str, new: str) -> None:
    """The Router's history: a line that went to the session names its new
    title (core.prompt_router)."""
    from backend.web.core import prompt_router as m

    m.rename_session(old, new)


def _session_topics(old: str, new: str) -> None:
    """What the session is about, and the corrections that name it
    (core.session_topics)."""
    from backend.web.core import session_topics as m

    m.rename_session(old, new)


def _home(old: str, new: str) -> None:
    """Home's thread: a leg that went to the session names its new title
    (core.home)."""
    from backend.web.core import home as m

    m.rename_session(old, new)


def _send_outcome(old: str, new: str) -> None:
    """A sentence that may not have reached the agent: the newest send that
    couldn't be confirmed and the person's kept sentences follow the
    session, so Send again still names it (core.send_outcome)."""
    from backend.web.core import send_outcome as m

    m.rename(old, new)


def _review_cards(old: str, new: str) -> None:
    """Ready to check: a session's check cards (and a check it runs) follow
    its rename (addons/todo/review)."""
    from backend.web.addons.todo import review as m

    m.rename_session(old, new)


def _rework(old: str, new: str) -> None:
    """The Workflow report's "Sent back" records follow the session, so a
    Looks good before the rename and its PR merging after it stay one round
    of work (core.rework)."""
    from backend.web.core import rework as m

    m.rename_session(old, new)


def _worker_order(old: str, new: str) -> None:
    from backend.web.core import worker_order as m

    with m.edit() as data:
        parents = data.get("parents") or {}
        move_key(parents, old, new)
        for p in parents.values():
            for key in ("planned", "workers"):
                d = p.get(key)
                if isinstance(d, dict):
                    move_key(d, old, new)
            planned = p.get("planned") or {}
            for k, v in list(planned.items()):
                planned[k] = replace_value(v, old, new)
            for w in (p.get("workers") or {}).values():
                if not isinstance(w, dict):
                    continue
                if "after" in w:
                    w["after"] = replace_value(w["after"], old, new)
                if isinstance(w.get("why"), dict):
                    move_key(w["why"], old, new)


def _guests(old: str, new: str) -> None:
    """A guest link reaches the session by title: it must keep reaching it."""
    from backend.web.core import guests as m

    with m._LOCK:
        changed = False
        for link in m._load().values():
            nv = replace_value(link.get("sessions") or [], old, new)
            if nv != link.get("sessions"):
                link["sessions"] = nv
                changed = True
        for f in m._FOCUS.values():
            if f.get("title") == old:
                f["title"] = new
        if changed:
            m._persist()
            m._REVISION += 1


def _test_plans(old: str, new: str) -> None:
    from backend.web.core import test_plans as m

    with m._LOCK:
        data = m._load()
        if _swap_fields(m._plans_of(data), old, new, ("run_session", "session")):
            m._save(data)


def _template_runs(old: str, new: str) -> None:
    from backend.web.core import template_schedule as m

    for path in (m.runs_path(), m.flight_runs_path()):
        runs = m.load_runs(path)
        if _swap_fields(runs, old, new, ("last_session", "session")):
            m.save_runs(runs, path)


def _hub(old: str, new: str) -> None:
    """A hub item a session added keeps saying who: the agent may still
    remove its own items under its new title."""
    from backend.web.core import hub as m

    m.rename_session(old, new)


def _team_runs(old: str, new: str) -> None:
    from backend.web.core import team_runs as m

    for run in m.list_runs(include_finished=True):
        if _swap_fields(run, old, new, ("title",), ("announced",)):
            m.save(run)


def _job_expectations(old: str, new: str) -> None:
    from backend.providers import claude_background as m

    with m._store_lock:
        data = m._load_store()
        jobs = data.get("jobs") or {}
        if not any(
            isinstance(j, dict) and j.get("title") == old for j in jobs.values()
        ):
            return
        import copy

        data = copy.deepcopy(data)
        for j in data["jobs"].values():
            if isinstance(j, dict) and j.get("title") == old:
                j["title"] = new
        m._save_store(data, time.time())


def _session_fences(old_n: str, new_n: str) -> None:
    """Fences are keyed by the tmux name (the hook resolves its own at fire
    time) and owned by ``orch:<orchestrator title>``. The guard file of every
    touched worktree is rewritten at once — until it is, the renamed worker's
    hook would find no fence of its own and see the folder unfenced."""
    from backend.config import red_zones as m

    old_k, new_k = m._session_key(old_n), m._session_key(new_n)
    old_t, new_t = _title_of(old_n), _title_of(new_n)
    touched = []
    with m._LOCK:
        data = m._load()
        for wt, entry in (data.get("worktrees") or {}).items():
            sessions = entry.get("sessions")
            if not isinstance(sessions, dict):
                continue
            changed = move_key(sessions, old_k, new_k)
            if old_t is not None:
                for fence in sessions.values():
                    if isinstance(fence, dict):
                        for k in ("owner", "by"):
                            v = str(fence.get(k) or "")
                            # "by" is the orchestrator's title; "owner" is
                            # "orch:<title>" (or "run:<id>", left alone).
                            if v == old_t:
                                fence[k] = new_t
                                changed = True
                            elif v == "orch:" + old_t:
                                fence[k] = "orch:" + new_t
                                changed = True
            if changed:
                touched.append(wt)
        if touched:
            m._save(data)
    for wt in touched:
        try:
            m.sync_guard(wt, lroot=wt)
        except Exception:  # noqa: BLE001
            pass
    try:
        if os.path.exists(m.feed_path(old_n)):
            os.replace(m.feed_path(old_n), m.feed_path(new_n))
    except OSError:
        pass


#: tmux name -> title for the rename in flight (fences need both).
_TITLES: dict = {}


def _title_of(tmux_name: str):
    return _TITLES.get(tmux_name)


def _note_titles(old: str, new: str) -> None:
    """First entry: remember which titles the tmux names belong to."""
    from backend.session import tmux

    _TITLES.clear()
    _TITLES[tmux.to_mindflock_tmux_name(old)] = old
    _TITLES[tmux.to_mindflock_tmux_name(new)] = new


# --------------------------------------------------------------------------- #
# In-memory, per-process
# --------------------------------------------------------------------------- #
#: ``(module, attribute)`` of title-keyed dicts that live only in memory. A
#: missing one is skipped (the module renamed it; the test pins this list).
_MEMORY_DICTS = (
    ("backend.web.core.agent_state", "_ACTIVITY_CACHE"),
    ("backend.web.server", "_LIMIT_PROBE"),
    ("backend.web.server", "_TRUST_DISMISS_AT"),
    ("backend.web.server", "_HUMAN_INPUT_AT"),
    ("backend.web.core.queue_driver", "_QUEUE_STATE"),
    # queue_driver's _LIMIT_STATE and _LIMIT_RESET move in "limit holds"
    # (core.limit_holds.rename_session): together, once, saved once.
    ("backend.web.core.queue_driver", "_WORKER_HOLD"),
    ("backend.web.core.queue_driver", "_MAIL_STATE"),
    ("backend.web.core.flight_driver", "_TURN_ENDED"),
    ("backend.web.core.team_run_driver", "_TURN_ENDED"),
    ("backend.web.core.stage_reset", "_PINS"),
    ("backend.web.core.pending", "_PENDING"),
    ("backend.web.core.chat", "_CHATS"),
    ("backend.web.core.task_headlines", "_MEMO"),
    ("backend.web.core.thread", "_SEEDS"),
    ("backend.web.core.voice_actions", "_ANSWERED_AT"),
)
#: The same, keyed by the tmux name.
_MEMORY_TMUX_DICTS = (
    ("backend.web.server", "_THREAD_RECORD_AT"),
    ("backend.web.core.code_map", "_TP_LATCH"),
    ("backend.providers.claude_background", "_last"),
)


def _phone_follows(old: str, new: str) -> None:
    """``phone_push.json`` (core.push_pairs): a phone's Live Activity that
    follows the session follows it under its new title."""
    from backend.web.core import push_pairs

    push_pairs.rename_session(old, new)


def _disk_ledger(old: str, new: str) -> None:
    """Disk cleanup's ledger: a renamed session keeps the leftovers tied to
    it and its live window (core.disk_ledger); the removal log keeps the
    name each row was removed under."""
    from backend.web.core import disk_ledger as m

    m.rename_session(old, new)


def _launch_queue(old: str, new: str) -> None:
    """``launch_queue.json`` (core.launch_gate): a queued launch's title, a
    waiting create's parent, and the gate's in-memory entries."""
    from backend.web.core import launch_gate as m

    m.rename(old, new)


def _start_guard(old: str, new: str) -> None:
    """``start_seeds.json`` (core.start_guard): a first prompt kept until the
    agent is proven started, and the guard's retry record."""
    from backend.web.core import start_guard as m

    m.rename(old, new)


def _turn_guard(old: str, new: str) -> None:
    """core.turn_guard: the record of a session whose turns fail outside
    its task (in memory), and its To-do."""
    from backend.web.core import turn_guard as m

    m.rename(old, new)


def _memory(old: str, new: str) -> None:
    import importlib

    for modname, attr in _MEMORY_DICTS:
        try:
            d = getattr(importlib.import_module(modname), attr, None)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(d, dict):
            move_key(d, old, new)
    try:
        from backend.web.core import voice_actions as va

        with va._LOCK:
            for rec in va._LIVE.values():
                if rec.get("title") == old:
                    rec["title"] = new
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import session_stats

        session_stats.forget_tokens(old)
    except Exception:  # noqa: BLE001
        pass
    try:
        _server()._forget_probes(old)
    except Exception:  # noqa: BLE001
        pass


def _memory_tmux(old_n: str, new_n: str) -> None:
    import importlib

    for modname, attr in _MEMORY_TMUX_DICTS:
        try:
            d = getattr(importlib.import_module(modname), attr, None)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(d, dict):
            move_key(d, old_n, new_n)
    try:
        from backend.web.core import code_map, spoken

        code_map.forget_plan(old_n)
        spoken.forget(old_n)
    except Exception:  # noqa: BLE001
        pass


def _received_moves(old: str, new: str) -> None:
    from backend.web.core import placement_handoff

    placement_handoff.rename_received(old, new)


def _placement_moves(old: str, new: str) -> None:
    from backend.web.core import placement_moves

    placement_moves.rename(old, new)


def _placement_requests(old: str, new: str) -> None:
    from backend.web.core import placement_apply, spawn_intent

    spawn_intent.place_rename(old, new)
    placement_apply.rename_local(old, new)


def _move_wait(old: str, new: str) -> None:
    """A waiting move and "Never move this one" follow the rename
    (core.move_wait)."""
    from backend.web.core import move_wait

    move_wait.rename(old, new)


def _placement_gate(old: str, new: str) -> None:
    from backend.web.core import placement, placement_store

    placement_store.rename_gate_declined(old, new)
    if old in placement._GATE_DECLINED:
        placement._GATE_DECLINED[new] = placement._GATE_DECLINED.pop(old)


# --------------------------------------------------------------------------- #
# The registry
# --------------------------------------------------------------------------- #
def install() -> None:
    """Register every entry (idempotent: entries replace by name)."""
    from backend.web.core import (
        hidden_sessions,
        person_sessions,
        quiet_sessions,
        shared_branch,
    )

    register("titles", _note_titles)
    register("aliases", _aliases, files=("session_aliases.json",))
    register(
        "hidden sessions", _title_map(hidden_sessions), files=("session_hidden.json",)
    )
    register(
        "session person", _title_map(person_sessions), files=("session_person.json",)
    )
    register(
        "quiet sessions", _title_map(quiet_sessions), files=("quiet_sessions.json",)
    )
    register(
        "shared branch",
        _title_map(shared_branch),
        files=("session_shared_branch.json",),
    )
    register("ownership", _ownership, files=("session_owner.json",))
    register("sleep", _sleep, files=("sleeping.json",))
    register("fair_share", _fair_share, files=("fair_share.json",))
    register("pr_watch", _pr_watch, files=("pr_watch.json",))
    register("overlap orders", _overlap, files=("overlap_orders.json",))
    register("review notes", _review_notes, files=("review_notes.json",))
    register("hand edits", _hand_edits, files=("hand_edits.json",))
    register("session tickets", _session_tickets, files=("session_tickets.json",))
    register("setup_trust", _setup_trust, files=("setup_trust.json",))
    register("held", _held, files=("held.json",))
    register("prompt queue", _prompt_queue, files=("prompt_queues.json",))
    register("autopilot", _autopilot, files=("autopilot.json",))
    register("ports", _ports, files=("ports.json",))
    register("budget", _budget, files=("budget_overrides.json",))
    register("asking", _asking, files=("asking.json",))
    register("tracker claims", _tracker_claims, files=("tracker_claims.json",))
    register("mailbox", _mailbox, files=("mailbox.json",))
    register("finished children", _finished_children, files=("finished_children.json",))
    register("auto-close", _auto_close, files=("auto_close.json",))
    register("favorites", _favorites, files=("favorites.json",))
    register("remote origin", _remote_origin, files=("remote_origin.json",))
    register("flights", _flights, files=("flights.json",))
    register("follow-ups", _followups, files=("followups.json",))
    register("check cards", _review_cards, files=("review.json",))
    register("sent back", _rework, files=("rework.jsonl",))
    register("limit holds", _limit_holds, files=("limit_holds.json",))
    register("couldn't do", _couldnt_do, files=("couldnt_do.json",))
    register("open work", _work_open, files=("work_open.json",))
    register("needs you expiry", _needs_you_expiry, files=("needs_you_expiry.json",))
    register("deliverables", _deliverables, files=("deliverables.json",))
    register("answered by itself", _auto_answers, files=("auto_answers.json",))
    register("ideas", _ideas, files=("ideas.json",))
    register("projects", _projects, files=("projects.json",))
    register(
        "running by itself", _unattended_stopped, files=("unattended_stopped.json",)
    )
    register("job usage", _job_usage, files=("job_usage.json",))
    register("limit switch", _limit_switch, files=("limit_switch.json",))
    register("router", _router, files=("router.json",))
    register("session_topics", _session_topics, files=("session_topics.json",))
    register("home", _home, files=("home.json", "home_pending.json"))
    register("kept sentences", _send_outcome, files=("kept_sentences.json",))
    register("worker order", _worker_order, files=("worker_order.json",))
    register("guest links", _guests, files=("guest_links.json",))
    register("test plans", _test_plans, files=("test_plans.json",))
    register(
        "template runs",
        _template_runs,
        files=("template_runs.json", "schedule_runs.json"),
    )
    register("team runs", _team_runs)
    register("hub", _hub, files=(m_hub_index(),))
    register("job expectations", _job_expectations, files=("job_expectations.json",))
    register("session fences", _session_fences, files=("red_zones.json",), keyed="tmux")
    register("disk ledger", _disk_ledger, files=("disk_ledger.json",))
    register("phone follows", _phone_follows, files=("phone_push.json",))
    register(
        "received moves",
        _received_moves,
        files=("placement_received.json", "placement_recent.json"),
    )
    register("placement moves", _placement_moves, files=("placement_moves.json",))
    register(
        "placement requests",
        _placement_requests,
        files=("placement_requests.json", "placement_unsettled.json"),
    )
    register("placement gate", _placement_gate, files=("placement_gate.json",))
    register("waiting moves", _move_wait, files=("move_wait.json",))
    register("memory", _memory)
    register("memory (tmux)", _memory_tmux, keyed="tmux")
    # After "sleep" and "memory": a renamed queued launch is rebuilt through
    # its kind's factory, which reads the sleep store and the prompt-queue
    # state under the NEW title.
    register("launch queue", _launch_queue, files=("launch_queue.json",))
    register("start guard", _start_guard, files=("start_seeds.json",))
    register("turn guard", _turn_guard)
    # core.rename's own map, so the coverage test sees it declared.
    register("renamed_from", lambda old, new: None, files=(_rename._MAP_FILE,))


install()
