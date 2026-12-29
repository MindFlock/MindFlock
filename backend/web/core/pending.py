"""Force-starts that have been accepted but are not sessions yet.

A forced PR review / issue / ticket answers 202 and then does the slow work
(clone the head, run setup, launch the agent) before it can register an
instance — tens of seconds during which the sidebar showed nothing at all and
the start looked like it had failed. Every accepted start is recorded here the
moment the request comes in, and :func:`rows` renders each as a provisioning
row the UI already knows how to draw (status ``loading`` + stage
``provisioning``, exactly like a session whose ``Start`` is still running).
The entry is dropped as soon as the real instance exists, so the row is
replaced rather than duplicated.

Three consumers, which is why this is its own module rather than more of
``server.py``:

* ``GET /api/instances`` — appends :func:`rows` to the sessions snapshot.
* The three force-start endpoints — the registry doubles as their
  double-click guard, and the panels' ``has_session`` annotation reads it.
* The ingestion addon's status — :func:`provisioning_kinds` is what turns the
  sidebar bars' dots green while work is being brought in by THIS server
  (the pipeline's own beacon only knows about the pipeline's own queue).

A start that waited (in the launch gate's queue) and then FAILED is not
dropped: :func:`fail` keeps its row with ``start_failed: {"error", "at",
"prompt_preview", "kind"}`` for :data:`FAILED_TTL_S` (or until
:func:`dismiss` / :func:`drop`), so the person sees what was lost and can
retry it. A failed row is no longer in flight: :func:`has`,
:func:`snapshot` and :func:`provisioning_kinds` leave it out, and a new
:func:`add` for its title (the retry) clears it.

A failed row also keeps the words of its request (``words``), so they can
be copied, and, while this server still holds the request itself
(:func:`hold`: in memory, for the row's life), ``held: true``: its Needs you
card then offers Try again, which :func:`take` hands over exactly once
(core.decisions_start; core.session_create ``try_again``).
"""

from __future__ import annotations

import threading
import time
from typing import Dict, Optional, Set

from backend import providers
from backend.session.storage import Loading
from backend.web.core import autopilot as _autopilot
from backend.web.core import lanes as _lanes
from backend.web.core.engine import get_engine

# title -> {"kind": "pr"|"iss"|"tix", "since": epoch, **display meta}
_PENDING: Dict[str, dict] = {}
# title -> the request a failed start can be made again from (:func:`hold`):
# {"payload", "person", "kind"}. Never served; dropped with its row.
_HELD: Dict[str, dict] = {}
_LOCK = threading.Lock()

#: How long a failed start's row stays (the create-failure note's TTL).
FAILED_TTL_S = 600.0
#: How much of the lost task a failed row keeps, so a person can retry it.
PROMPT_PREVIEW_CHARS = 200
#: How much of the request's words a failed row keeps, to copy them.
WORDS_CHARS = 4000


def _prune_failed(now: float) -> None:
    """Drop failed rows past their TTL. Caller holds ``_LOCK``."""
    for t in [
        t
        for t, m in _PENDING.items()
        if m.get("start_failed")
        and now - float((m.get("start_failed") or {}).get("at") or 0) > FAILED_TTL_S
    ]:
        _PENDING.pop(t, None)
    for t in [t for t in _HELD if not (_PENDING.get(t) or {}).get("start_failed")]:
        _HELD.pop(t, None)


def add(title: str, kind: str, **meta) -> None:
    """Record (or enrich) an accepted force-start.

    Called twice per start: once from the request path with only what the
    payload knows, then again once the upstream lookup has filled in the
    branch. ``since`` survives the second call so it stays the moment the user
    actually asked for the work. A new start for a title whose last start
    failed (a retry) begins afresh: the failure and its ``since`` go.
    """
    if not title:
        return
    with _LOCK:
        prev = _PENDING.get(title) or {}
        if prev.get("start_failed"):
            prev = {}
            _HELD.pop(title, None)
        _PENDING[title] = {
            "kind": kind,
            "since": prev.get("since") or time.time(),
            **{k: v for k, v in prev.items() if k not in ("kind", "since")},
            **meta,
        }


def fail(
    title: str,
    error: str,
    *,
    kind: str = "",
    prompt: str = "",
    now: Optional[float] = None,
    **meta,
) -> dict:
    """Keep ``title``'s row as a start that FAILED (instead of dropping it):
    ``start_failed = {"error", "at", "prompt_preview", "kind"}``. Made when
    there is no row (a restore that could not even queue it). → the
    ``start_failed`` record."""
    now = time.time() if now is None else float(now)
    rec = {
        "error": str(error or "the session could not be started"),
        "at": now,
        "prompt_preview": str(prompt or "")[:PROMPT_PREVIEW_CHARS],
        "words": str(prompt or "")[:WORDS_CHARS],
        "kind": str(kind or ""),
    }
    if not title:
        return rec
    with _LOCK:
        _prune_failed(now)
        prev = _PENDING.get(title) or {}
        _PENDING[title] = {
            **prev,
            **meta,
            "kind": prev.get("kind") or kind or "spawn",
            "since": prev.get("since") or now,
            "start_failed": rec,
        }
    return dict(rec)


def failed(title: str) -> Optional[dict]:
    """``title``'s ``start_failed`` record while its row stays, else None."""
    if not title:
        return None
    with _LOCK:
        _prune_failed(time.time())
        rec = (_PENDING.get(title) or {}).get("start_failed")
        return dict(rec) if rec else None


def failed_rows(parent: Optional[str] = None) -> Dict[str, dict]:
    """``{title: meta}`` of the failed rows (of ``parent``'s workers when
    given)."""
    with _LOCK:
        _prune_failed(time.time())
        return {
            t: dict(m)
            for t, m in _PENDING.items()
            if m.get("start_failed")
            and (parent is None or str(m.get("parent") or "") == parent)
        }


def dismiss(title: str) -> bool:
    """A person read a failed start's row: drop it. Only a FAILED row — an
    in-flight start is not this call's to forget. True if one went."""
    if not title:
        return False
    with _LOCK:
        if (_PENDING.get(title) or {}).get("start_failed"):
            _PENDING.pop(title, None)
            _HELD.pop(title, None)
            return True
    return False


def hold(title: str, request: dict) -> bool:
    """Keep the request a FAILED start can be made again from (``{"payload",
    "person", "kind"}``) while its row stays. False when ``title`` has no
    failed row (nothing to hold it for)."""
    if (
        not title
        or not isinstance(request, dict)
        or not isinstance(request.get("payload"), dict)
    ):
        return False
    with _LOCK:
        _prune_failed(time.time())
        if not (_PENDING.get(title) or {}).get("start_failed"):
            return False
        _HELD[title] = {
            "payload": dict(request["payload"]),
            "person": str(request.get("person") or ""),
            "kind": str(request.get("kind") or "spawn"),
        }
        return True


def held(title: str) -> bool:
    """Whether a failed start's request is still held here (Try again)."""
    if not title:
        return False
    with _LOCK:
        _prune_failed(time.time())
        return title in _HELD


def take(title: str) -> Optional[dict]:
    """Hand over a failed start's held request, exactly once: the first
    caller gets it, every later one None (a second press starts nothing)."""
    if not title:
        return None
    with _LOCK:
        _prune_failed(time.time())
        return _HELD.pop(title, None)


def drop(title: str) -> None:
    """Forget a start (it registered its session, or it failed). Tolerates ""
    so callers can drop an unregistered provisional title unconditionally."""
    if not title:
        return
    with _LOCK:
        _PENDING.pop(title, None)
        _HELD.pop(title, None)


def has(title: str) -> bool:
    """Whether a start for ``title`` is in flight — the double-click guard.
    A failed start's row is not in flight (its retry is welcome)."""
    if not title:
        return False
    with _LOCK:
        meta = _PENDING.get(title)
        return meta is not None and not meta.get("start_failed")


def snapshot(*, failed: bool = False) -> Dict[str, dict]:
    """``{title: meta}`` of the starts in flight; ``failed=True`` adds the
    failed rows (their meta carries ``start_failed``)."""
    with _LOCK:
        _prune_failed(time.time())
        return {
            t: dict(m)
            for t, m in _PENDING.items()
            if failed or not m.get("start_failed")
        }


def session_kind(title: str, branch: str) -> str:
    """``"pr"`` | ``"iss"`` | ``"tix"`` | ``""`` for a session title+branch.

    The pipeline titles PR sessions ``pr-<slug>`` and issue sessions
    ``issue-<slug>``; a ticket session is titled by its bare provider slug and
    is recognised by the branch it owns. Mirrors the sidebar's own label logic
    (``frontend/src/lib/sessionLabel.ts``) — keep the two in step.
    """
    if not title:
        return ""
    if title.startswith("pr-"):
        return "pr"
    if title.startswith("issue-"):
        return "iss"
    if branch.startswith(f"feature/{title}/"):
        return "tix"
    return ""


def _is_provisioning(inst) -> bool:
    """A session that exists but is still being provisioned (same test the
    sidebar snapshot uses to report stage ``provisioning``)."""
    try:
        return not inst.Started() and inst.Status == Loading
    except Exception:  # noqa: BLE001 — a half-built instance is not our problem
        return False


def provisioning_kinds(engine=None) -> Set[str]:
    """Kinds of work being brought in by THIS server right now.

    A kind is included while a force-start of it has no session yet, or while
    the session it created is still provisioning. This is what makes the
    sidebar bars' dots green for work started from the UI: the pipeline's
    activity beacon only reports the pipeline's own queue, so without this a
    forced ticket provisioned for two minutes with the light showing idle.
    """
    kinds = {(m.get("kind") or "") for m in snapshot().values()}
    engine = engine if engine is not None else get_engine()
    for inst in list(engine.instances.values()):
        if not _is_provisioning(inst):
            continue
        kinds.add(session_kind(inst.Title or "", getattr(inst, "Branch", "") or ""))
    return {k for k in kinds if k}


def _pending_lane(title: str):
    try:
        from backend.web import server

        return server._row_lane(title)
    except Exception:  # noqa: BLE001 — enrichment only
        return _lanes.lane_dto(title)


def _pending_flight(title: str):
    """The row's ``flight`` (``flights.row_dto``): intake arms it before the
    session exists, so the Board shows the item in flight from second one."""
    try:
        from backend.web.core import flights as _flights

        return _flights.row_dto(title)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _pending_run(title: str):
    try:
        from backend.web import server

        return server._row_run(title)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def rows(engine=None) -> list:
    """Sidebar entries for accepted starts with no instance yet.

    Same key set as ``_instance_json`` plus ``pending``, which tells the UI the
    row has no tmux session behind it yet (so it offers no actions on it),
    and ``start_failed`` (None, or the record :func:`fail` left on a start
    that waited and then could not start).
    """
    engine = engine if engine is not None else get_engine()
    program = engine.default_program()
    provider = providers.resolve(program).name
    out = []
    with _LOCK:
        held_now = set(_HELD)
    for title, meta in snapshot(failed=True).items():
        # The instance exists now: the real snapshot entry is the truth.
        if title in engine.instances:
            continue
        out.append(
            {
                "title": title,
                "branch": meta.get("branch", ""),
                "repo": meta.get("repo", ""),
                "folder": "",
                "folder_label": "",
                "program": program,
                "provider": provider,
                # Auth profile: a pending row has no instance yet, so it can
                # only report "not pinned". Present-but-empty, not absent —
                # these rows must carry the same key set as a live row.
                "profile_id": "",
                "profile_effective": "",
                "profile_label": "",
                "profile_model": "",
                "path": "",
                "status": "loading",
                "started": False,
                "tmux_name": "",
                "provisioned": True,
                "workspace_strategy": meta.get("workspace_strategy", "clone"),
                "in_place": False,
                "hidden_by": "",
                "quiet": False,
                "person": "",
                # Intake starts are human-side roots — unless an agent started
                # the item as its own worker (the MCP's spawn_ticket_session),
                # which the start route records here so the provisioning row
                # already reads as that agent's child.
                "parent": str(meta.get("parent") or ""),
                "spawned": bool(meta.get("spawned")),
                "playbook": "",
                "peer_share": False,
                "peer_with": None,
                "created_at": None,  # no session record exists yet
                "diff_stat": None,
                "workspace_missing": False,
                "sleeping": None,  # nothing launched yet, so nothing asleep
                "stops_at_turn_end": False,
                "ready_to_check": None,  # nothing finished yet, so nothing to check
                # Nothing to branch from until it has started (Branch is
                # left out for a starting session anyway).
                "git_repo": False,
                "general": False,
                "has_origin": False,
                # No worktree yet, so no zones (red or green) to summarize.
                "redzone": None,
                # No agent launched yet, and an intake start reports to nobody.
                "mcp_attached": None,
                "last_report": None,
                # Not agent-spawned: the auto-close sweep never touches it.
                "auto_close": None,
                "favorite": False,
                # Not started from another device until it is live.
                "origin": None,
                # No session yet, so no identity and no move ("" / null).
                "lineage_id": "",
                "moved": None,
                "stage": "provisioning",
                "pr_url": None,
                "merge_state": None,
                "failed_step": None,
                "failed_hook": None,
                # A provisioning row must carry it too: intake arms BEFORE the
                # session exists, so without this the fast-track toggle showed OFF
                # for the whole clone+provision window — exactly when you would
                # want to change your mind and turn it off.
                "autopilot": _autopilot.dto(title),
                # …and the lane it carries out, for the same reason.
                "lane": _pending_lane(title),
                # …and the team run it belongs to (a run's ticket task is a
                # provisioning row first).
                "run": _pending_run(title),
                # …and the flight it was started on, for the same reason.
                "flight": _pending_flight(title),
                # An intake start is nobody's worker: no order to keep.
                "order": None,
                "queue": None,
                "tokens": 0,
                "tokens_in": 0,
                "tokens_cache_read": 0,
                "tokens_cache_write": 0,
                "tokens_ctx": 0,
                "tokens_ctx_window": 0,
                "tokens_cost": 0.0,
                "tokens_model": "",
                "budget": None,
                "activity": "offline",
                "activity_since": 0.0,
                "last_turn": None,
                "last_prompt": None,
                "last_prompt_full": None,
                "task_headline": None,
                "task_headline_prompt": None,
                "setup": None,
                "check": None,
                "ports": None,
                "pending": True,
                # A failed start: its record, and whether its request is
                # still held here (Try again) — never the request itself.
                "start_failed": (
                    dict(meta["start_failed"], held=title in held_now)
                    if meta.get("start_failed")
                    else None
                ),
            }
        )
    return out


def cached_row(cache: dict, list_key: str, match) -> Optional[dict]:
    """The cached panel row for one item, or ``None`` if nothing is cached.

    The panels annotate each row with everything an action on it needs (the
    session title it maps to, the branch it takes, where it provisions), so a
    request that acts on a row the user just saw can read that row instead of
    re-deriving it from the upstream — which is both slow (a provider round
    trip) and a second implementation waiting to drift.
    """
    entry: Optional[tuple] = cache.get("v")
    data = entry[1] if entry else None
    if not isinstance(data, dict):
        return None
    for item in data.get(list_key) or []:
        if isinstance(item, dict) and match(item):
            return item
    return None


def cached_session_title(cache: dict, list_key: str, match) -> str:
    """The session title a settings panel's cached list already computed for an
    item, or ``""`` when nothing usable is cached.

    The panels annotate every entry with ``session`` — the exact output of the
    module-level ``session_title()`` the force-start will use — so a row
    registered from it can't disagree with the session that turns up. Reading
    it here is what lets the provisioning row go up BEFORE the upstream lookup
    (a GitHub/provider round trip) that the title would otherwise wait on.
    Slug derivation is deliberately NOT reimplemented: providers set their own
    (Shortcut hardcodes ``sc-<id>``), so a second implementation would drift.
    """
    row = cached_row(cache, list_key, match)
    return str(row.get("session") or "") if row else ""
