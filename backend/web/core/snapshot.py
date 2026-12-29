"""Per-session sidebar descriptors: names, folder labels, diff stats, JSON.

Everything that turns a :class:`backend.session.Instance` into the dict the
UI polls every ~4s: the repo/folder labels shown in the sidebar, the J3
one-line diff stat (total change vs the session's fork point, cached ~10s per
worktree), and :func:`_instance_json`, the per-session payload assembled by
``_build_instances_snapshot`` in the server.

Split out of ``backend.web.server`` (which re-imports these names — the
routes, the tick loops, and tests reference them through the server
namespace; ``core.agent_state`` pops ``_DIFF_STAT_CACHE`` entries on branch
drift via that same alias).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import time
from typing import Dict, Optional

from backend import config, providers, session
from backend.session import provisioned as provisioning
from backend.session import tmux
from backend.session.git.diff import scratch_index_env
from backend.web.core import hidden_sessions as _hidden_sessions
from backend.web.core import ownership as _ownership
from backend.web.core import person_sessions as _person_sessions
from backend.web.core import quiet_sessions as _quiet_sessions
from backend.web.core import shared_branch as _shared_branch
from backend.web.core import held as _held
from backend.web.core import ready_to_check as _ready_to_check
from backend.web.core import sleep as _sleep
from backend.web.core import unattended as _unattended


def _server():
    """The ``backend.web.server`` module, imported lazily (it imports this
    module at startup, so a top-level import would be circular)."""
    from backend.web import server

    return server


def _repo_name(inst: session.Instance) -> str:
    """Human name of the repo a session is based on (shown in the sidebar).

    For provisioned sessions on the configured repo that's the configured
    MindFlock repo; for plain sessions it's the basename of the chosen repo the
    worktree was cut from.
    """
    if getattr(inst, "Provisioned", False):
        # K2: a provisioned-on-local-repo session knows its target repo from
        # creation (provision_repo / an adopted workspace path) — prefer it, so
        # the sidebar doesn't report the CONFIGURED repo's name while Start is
        # still running (worktree not yet resolvable).
        local = getattr(inst, "_provision_repo", "") or getattr(
            inst, "_workspace_path", ""
        )
        if local:
            return os.path.basename(os.path.normpath(local))
        try:
            repo_path = ""
            try:
                repo_path = inst.GetGitWorktree().GetRepoPath()
            except Exception:  # noqa: BLE001
                repo_path = ""
            s = provisioning.settings_for_workspace(repo_path)
            url = getattr(s, "repo_url", "") if s else ""
            if url:
                # The repo COMPONENT of the remote, not its "/"-tail: an
                # scp-style remote with a one-segment path
                # (``git@github.com:app.git``) contains no "/" at all, so the
                # tail split labelled the sidebar ``git@github.com:app``. Local
                # clone sources have no forge and still use the tail.
                base = provisioning.repo_display_name(url)
                if base:
                    return base
        except Exception:  # noqa: BLE001
            pass
    repo_path = ""
    try:
        repo_path = inst.GetGitWorktree().GetRepoPath()
    except Exception:  # noqa: BLE001
        repo_path = inst.Path or ""
    if not repo_path or repo_path == ".":
        return ""
    name = os.path.basename(os.path.normpath(repo_path))
    if provisioning.is_base_repo_dirname(name):
        # A plain worktree of MindFlock's base clone — a piece of a ticket
        # session's split: name the repository, not the ``_base_`` folder,
        # so it reads (and groups) as its lead does.
        try:
            s = provisioning.settings_for_workspace(repo_path)
            url = getattr(s, "repo_url", "") if s else ""
            if url:
                return provisioning.repo_display_name(url) or name
        except Exception:  # noqa: BLE001
            pass
    return name


def _folder_label(folder: str) -> str:
    """Short label for a session's folder shown in the sidebar.

    For a worktree (under ``<configDir>/worktrees``) show the leaf's PARENT dir
    (e.g. ``.../worktrees/mindflock/gamer3_<hex>`` -> ``mindflock``); otherwise
    show the current directory's name. The full path stays in the tooltip/copy.
    """
    if not folder:
        return ""
    real = os.path.realpath(folder)
    try:
        wt_root = os.path.realpath(os.path.join(config.GetConfigDir(), "worktrees"))
    except Exception:  # noqa: BLE001
        wt_root = ""
    if wt_root and (real == wt_root or real.startswith(wt_root + os.sep)):
        parent = os.path.basename(os.path.dirname(real))
        if parent and parent != "worktrees":
            return parent
        # Worktree sits directly under worktrees/ — fall back to the leaf with
        # its ``_<hex>`` suffix stripped.
        return re.sub(r"_[0-9a-f]{6,}$", "", os.path.basename(real))
    return os.path.basename(real)


# J3: per-session one-line diff stat for the sidebar/pane context line.
# Cached ~10s per worktree so the UI's 4s poll stays cheap. Each entry also
# carries the worktree-state fingerprint at compute time: when the TTL lapses
# but the fingerprint still matches, the cached numbers are re-armed instead
# of re-running the shortstat pair (which re-counts every changed line —
# seconds of CPU on a big session diff, otherwise burned every 10s forever).
_DIFF_STAT_CACHE: Dict[str, tuple] = (
    {}
)  # worktree -> (expires_epoch, dict|None, fingerprint|None)
_DIFF_STAT_TTL = 10.0
#: The TTL while memory reads low or critical (``srv._memory_low()``). Even
#: the cheap re-check is ``rev-parse`` + ``merge-base`` + ``status
#: --untracked-files=all`` per session: ~260 ms of git per session measured on
#: the owner's worktrees at normal load (2026-11-19), every 10 s for every
#: session, and the status walk reads every directory of the worktree back
#: into the page cache the agents are short of. The row's +/- counts can lag
#: a minute while the machine is short; nothing gates on them.
_DIFF_STAT_TTL_LOW = 60.0
#: The TTL for a session nobody is looking at whose agent has been idle for a
#: minute, or is asleep (``srv._stage_reuse_ttl``: the rule its stage pill is
#: reused on). With the stage probe quiet for those, this re-check was the
#: largest thing left: three git children per session every 10 s.
_DIFF_STAT_TTL_QUIET = 30.0


def _diff_stat_ttl(title: str = "") -> float:
    """How long a diff-stat entry is trusted: :data:`_DIFF_STAT_TTL`;
    :data:`_DIFF_STAT_TTL_LOW` while memory reads low;
    :data:`_DIFF_STAT_TTL_QUIET` for a quiet background session. Never
    raises."""
    try:
        srv = _server()
        if srv._memory_low():
            return _DIFF_STAT_TTL_LOW
        if title and srv._stage_reuse_ttl(title) > 0:
            return _DIFF_STAT_TTL_QUIET
    except Exception:  # noqa: BLE001
        pass
    return _DIFF_STAT_TTL


# Fingerprinting stats every dirty/untracked path; past this many, skip it and
# fall back to plain TTL caching (a pathological status listing would cost
# more to stat than it saves).


def _git_run(argv, **kw):
    """``subprocess.run`` of a ``git -C <wt> …`` probe, hardened when the
    worktree is a folder that arrived from another device
    (:func:`backend.gitutil.guarded`)."""
    from backend import gitutil

    argv, env = gitutil.guarded(argv, kw.pop("env", None))
    return subprocess.run(argv, env=env, **kw)


_FP_MAX_PATHS = 5000


def _worktree_fingerprint(wt: str, base_ref: str) -> Optional[str]:
    """Cheap, content-sensitive fingerprint of everything the session diff
    stat depends on: HEAD, the fork point, the dirty/untracked path set, and
    each such path's (mtime_ns, size) — ``git status`` says WHICH paths
    differ, not what's in them, so without the stat pass an edit that keeps
    the path list identical would go unnoticed. ~10ms where the shortstat
    pair costs seconds. ``None`` = can't fingerprint (git trouble / too many
    paths) — the caller then falls back to plain TTL caching."""
    try:
        head = _git_run(
            ["git", "-C", wt, "rev-parse", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
        if head.returncode != 0:
            return None
        st = _git_run(
            [
                "git",
                "--no-optional-locks",  # a probe must not refresh their index
                "-C",
                wt,
                "status",
                "--porcelain",
                "-z",
                "--untracked-files=all",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
        if st.returncode != 0:
            return None
        # Porcelain v1 -z records: "XY path" NUL, with rename/copy entries
        # followed by the source path as its own NUL-separated field.
        paths = []
        fields = st.stdout.split(b"\0")
        i = 0
        while i < len(fields):
            rec = fields[i]
            i += 1
            if len(rec) < 4:
                continue
            paths.append(rec[3:])
            if rec[:1] in (b"R", b"C") and i < len(fields):
                paths.append(fields[i])
                i += 1
        if len(paths) > _FP_MAX_PATHS:
            return None
        h = hashlib.sha1()
        h.update(head.stdout)
        h.update(base_ref.encode("utf-8", "replace"))
        h.update(st.stdout)
        for p in paths:
            try:
                s = os.stat(os.path.join(wt, os.fsdecode(p)))
                h.update(b"%d:%d;" % (s.st_mtime_ns, s.st_size))
            except OSError:
                h.update(b"gone;")
        return h.hexdigest()
    except Exception:  # noqa: BLE001
        return None


def _session_fork_point(inst, wt: str) -> str:
    """The commit the session's work is measured against: the merge-base of
    HEAD and the K1-resolved per-session base branch (``origin/<base>`` first,
    then local ``<base>``), falling back to the worktree's recorded base
    commit, then ``HEAD``. Shared by the header diff stat, the Diff tab and
    the red-zone push gate, so all three agree on the baseline.

    FULL REFS (``refs/remotes/origin/<base>``, ``refs/heads/<base>``), never
    the short names: git resolves ``origin/main`` through ``refs/tags/`` and
    ``refs/heads/`` BEFORE ``refs/remotes/``, so a tag the agent names
    ``origin/main`` pointed at HEAD would make the fork point HEAD itself —
    an empty committed range, and the push gate waves the branch through.
    """
    base = str(_server()._session_base_branch(inst) or "").strip()
    refs = []
    if base and not base.startswith("-"):
        refs = ["refs/remotes/origin/" + base, "refs/heads/" + base]
    for ref in refs:
        cp = _git_run(
            ["git", "-C", wt, "merge-base", "HEAD", ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
        if cp.returncode == 0:
            sha = cp.stdout.decode("utf-8", "replace").strip()
            if sha:
                return sha
    try:
        return inst.GetGitWorktree().GetBaseCommitSHA() or "HEAD"
    except Exception:  # noqa: BLE001
        return "HEAD"


def _parse_shortstat(out: str) -> dict:
    # " 3 files changed, 42 insertions(+), 7 deletions(-)" (any part may be
    # missing); empty output = no changes.
    result = {"files": 0, "additions": 0, "deletions": 0}
    m = re.search(r"(\d+)\s+files?\s+changed", out)
    if m:
        result["files"] = int(m.group(1))
    m = re.search(r"(\d+)\s+insertions?\(\+\)", out)
    if m:
        result["additions"] = int(m.group(1))
    m = re.search(r"(\d+)\s+deletions?\(-\)", out)
    if m:
        result["deletions"] = int(m.group(1))
    return result


def _session_diff_stat(inst) -> Optional[dict]:
    """``{"files", "additions", "deletions", "uncommitted": {…}}`` or ``None``.

    The single most useful number for triage: the TOTAL change the session has
    produced — committed-beyond-base PLUS working-tree changes — i.e. one
    ``git diff --shortstat <fork-point>`` (see :func:`_session_fork_point`).
    Untracked files count too: both diffs run against a scratch intent-to-add
    index (:func:`scratch_index_env`), never the worktree's own — a session can
    run in place in a person's checkout, and this probe runs every few
    seconds. ``uncommitted`` carries the not-yet-committed slice
    (``git diff --shortstat HEAD``) so the UI can show both totals.

    ``None`` when unavailable: paused / loading / no worktree / git failure.
    """
    srv = _server()
    try:
        if not inst.Started() or inst.Status == session.Paused:
            return None
        wt = inst.GetWorktreePath()
        if not wt or not os.path.isdir(wt):
            return None
        now = time.time()
        cached = _DIFF_STAT_CACHE.get(wt)
        if cached and cached[0] > now:
            return cached[1]
        ttl = _diff_stat_ttl(getattr(inst, "Title", "") or "")
        base_ref = srv._session_fork_point(inst, wt)
        fp = _worktree_fingerprint(wt, base_ref)
        if cached and fp is not None and len(cached) > 2 and cached[2] == fp:
            # TTL lapsed but HEAD/fork-point/dirty-set are exactly as at the
            # last full compute — the numbers cannot have moved. Re-arm the
            # TTL and skip the expensive shortstat pair.
            _DIFF_STAT_CACHE[wt] = (now + ttl, cached[1], fp)
            return cached[1]
        with scratch_index_env(wt) as env:
            cp = _git_run(
                ["git", "-C", wt, "diff", "--shortstat", base_ref],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=60,
            )
            if cp.returncode != 0:
                _DIFF_STAT_CACHE[wt] = (now + ttl, None, None)
                return None
            result = _parse_shortstat(cp.stdout.decode("utf-8", "replace").strip())
            cp = _git_run(
                ["git", "-C", wt, "diff", "--shortstat", "HEAD"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                timeout=60,
            )
        un = (
            _parse_shortstat(cp.stdout.decode("utf-8", "replace").strip())
            if cp.returncode == 0
            else {"additions": 0, "deletions": 0}
        )
        result["uncommitted"] = {
            "files": int(un.get("files") or 0),
            "additions": un["additions"],
            "deletions": un["deletions"],
        }
        # The fingerprint taken BEFORE the diffs: the probe no longer changes
        # the status output (no intent-to-add in the real index), and an edit
        # made while the diffs ran then reads as a change on the next probe.
        _DIFF_STAT_CACHE[wt] = (now + ttl, result, fp)
        return result
    except Exception:  # noqa: BLE001
        return None


def _live_parent(inst: session.Instance) -> str:
    """The session's ``Parent`` when it names a LIVE local session, else "".

    Lazy validity: a stored parent is only a claim. Every removal path orphans
    the children it leaves behind, but a row must never vouch for a parent that
    is not there — a title reused before that cleanup lands would otherwise
    inherit the dead session's children (and the authority over them that the
    lineage grants)."""
    parent = getattr(inst, "Parent", "") or ""
    if not parent or parent == inst.Title:
        return ""
    try:
        return parent if parent in _server().ENGINE.instances else ""
    except Exception:  # noqa: BLE001 — enrichment only
        return ""


def _peer_with(inst: session.Instance) -> Optional[dict]:
    """For a shared-folder (peer-link) session: who it is shared with —
    ``{"link_id", "name", "connected"}`` — for the rail's "Shared with"
    chip. None for every other session, or when the link is gone."""
    share_id = getattr(inst, "PeerShare", "") or ""
    if not share_id:
        return None
    try:
        from backend.peer import service as _peer

        svc = _peer.get_service()
        for link in svc.store.list():
            if getattr(link, "share_id", None) == share_id:
                return {
                    "link_id": link.link_id,
                    "name": link.peer_name or "peer",
                    "connected": svc.is_connected(link.link_id),
                }
    except Exception:  # noqa: BLE001 — the chip is decoration; never fail a snapshot
        pass
    return None


def _created_epoch(inst: session.Instance):
    """``inst.CreatedAt`` as epoch seconds, or None when unknown."""
    created = getattr(inst, "CreatedAt", None)
    try:
        return float(created.timestamp()) if created is not None else None
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _instance_json(inst: session.Instance, cheap: bool = False) -> dict:
    """The per-session sidebar dict. ``cheap=True`` skips the fields that
    shell out to git (diff stat, origin probe) — they come back as None/False
    placeholders — so the fast first-paint path never blocks on a subprocess;
    every other field is computed exactly as in the full build."""
    srv = _server()
    status_name = getattr(inst.Status, "name", str(inst.Status)).lower()
    # Working folder for this session (worktree dir once started, else the base
    # path). Shown + copyable in the sidebar's expanded panel.
    try:
        folder = inst.GetWorktreePath() if inst.Started() else (inst.Path or "")
    except Exception:  # noqa: BLE001
        folder = inst.Path or ""
    # L1(c): a started session whose workspace directory vanished (deleted
    # outside MindFlock) — surfaced distinctly so the UI can offer "Clean up"
    # instead of a fake running terminal. Paused sessions are exempt: a pause
    # by a build up to 0.7.5 removed the dir by design (Resume rebuilds it).
    try:
        workspace_missing = bool(
            inst.Started()
            and inst.Status != session.Paused
            and folder
            and not os.path.isdir(folder)
        )
    except Exception:  # noqa: BLE001
        workspace_missing = False
    # Which auth profile the session's agent runs under: the stored pin plus
    # its resolution ("" pin -> the global default), so the UI can show the
    # active identity without re-implementing the tri-state.
    profile_id = getattr(inst, "ProfileId", "") or ""
    profile_effective = ""
    profile_label = ""
    try:
        from backend.providers import auth_profiles

        profile_effective = auth_profiles.effective_profile_id(profile_id)
        prof = auth_profiles.get_profile(profile_effective)
        if prof is not None:
            profile_label = prof.display_label()
        else:
            profile_effective = ""
    except Exception:  # noqa: BLE001 — profiles are enrichment only
        profile_effective = ""
    return {
        "title": inst.Title,
        "branch": inst.Branch,
        "repo": srv._repo_name(inst),
        "folder": folder,
        "folder_label": srv._folder_label(folder),
        "program": inst.Program,
        # The resolved coding provider for this session (claude / codex / …) —
        # the canonical identity behind the raw Program string, used by the UI
        # to label each window's usage with exactly who is serving it.
        "provider": providers.resolve(getattr(inst, "Program", "") or "").name,
        "profile_id": profile_id,
        "profile_effective": profile_effective,
        "profile_label": profile_label,
        "profile_model": getattr(inst, "ProfileModel", "") or "",
        "path": inst.Path,
        "status": status_name,
        "started": inst.Started(),
        "tmux_name": tmux.to_mindflock_tmux_name(inst.Title),
        "provisioned": getattr(inst, "Provisioned", False),
        "workspace_strategy": getattr(inst, "WorkspaceStrategy", "worktree"),
        "in_place": getattr(inst, "InPlace", False),
        # A General session ("Ask or do anything on this computer"): no repo,
        # no git — the UI hides its git, PR and route actions and offers
        # "Move to repo…" (backend.session.general).
        "general": bool(getattr(inst, "General", False)),
        # Whether the session's folder is in a git repository: a worktree or
        # provisioned session always is; an in-place one is when its folder
        # (or a parent) holds a .git. A filesystem look, never a git call —
        # what lets the UI grey out Branch for a plain folder up front.
        "git_repo": _in_git_repo(inst, folder),
        # Lineage: the live session that spawned/adopted this one ("" for a
        # root, or when the stored parent is gone), and whether an agent
        # created it.
        "parent": _live_parent(inst),
        "spawned": bool(getattr(inst, "Spawned", False)),
        # The playbook it was created with ("split" = an orchestrator from
        # its first prompt — the rail shows its prompts' answer strip before
        # it has a child). "" for none.
        "playbook": getattr(inst, "Playbook", "") or "",
        # The feature that owns this session and keeps it off the rail
        # ("verify" for a checklist run), "" for the user's own work. Web
        # metadata (core.hidden_sessions), never the engine's Instance JSON.
        "hidden_by": _hidden_sessions.hidden_by(inst.Title),
        # An agent check (a to-do's or a follow-up's) the To-do window's chat
        # shows: the grid and the rail leave it out until "Open as session"
        # (POST /api/instances/{title}/unquiet). Web metadata
        # (core.quiet_sessions); the listing re-overlays it on every poll.
        "quiet": _quiet_sessions.is_quiet(inst.Title),
        # The person the session was created for (core.person_sessions; web
        # metadata like hidden_by), "" for one that predates people.
        "person": _person_sessions.person(inst.Title),
        # "shared_branch": working ON someone's pushed branch (core.
        # shared_branch, web metadata); "behind": commits the remote branch
        # has that HEAD lacks, from the last fetch (never a fetch here).
        **_shared_branch.row_fields(
            inst.Title,
            folder if inst.Started() and not workspace_missing else "",
            inst.Branch or "",
            cheap,
        ),
        # Owner / driver / viewers (core.ownership): who the session belongs
        # to, who holds its keyboard ("" = nobody) and who has it open —
        # {"owner", "driver", "driver_name", "viewers"}. The listing
        # re-overlays them fresh on every poll (presence outruns the tick).
        **_ownership.row_fields(inst.Title),
        # A shared-folder (peer-link) session: sandboxed, and the host-side
        # features (ship, shell, IDE, spawn, rename, …) are refused for it.
        "peer_share": bool(getattr(inst, "PeerShare", "") or ""),
        # …and with whom: {"link_id", "name", "connected"} | None.
        "peer_with": _peer_with(inst),
        # When this session record was created (epoch seconds, or None): a
        # title can be reused once its session is gone, and anything keyed by
        # title (a stored report FROM it, say) must not be credited to the
        # namesake that came later.
        "created_at": _created_epoch(inst),
        # J3: {"files", "additions", "deletions"} — total change the session
        # has produced vs its per-session base — or null when unavailable.
        "diff_stat": None if cheap else srv._session_diff_stat(inst),
        # L1(c): true when the session's workspace dir no longer exists.
        "workspace_missing": workspace_missing,
        # Asleep (core.sleep): its agent was stopped on purpose, idle, to give
        # its memory back — {"since", "reason": idle|memory|manual,
        # "freed_mb"} — or null. Its activity reads "offline" meanwhile; the
        # UI paints it Sleeping, not Offline. Opening it or sending it
        # anything wakes it.
        "sleeping": _sleep.info(inst.Title),
        # Held offline (core.held): its agent died in a crash and nothing
        # but a person's Start brings it back — ``held_offline: true``,
        # ``held_since`` (epoch s) and ``held_reason`` ("the server
        # restarted" | "out of memory (killed)" | "the agent crashed").
        # Omitted when not held.
        **_held.row_fields(inst.Title),
        # Told to pause at the end of its turn (Stop all, Running by
        # itself's Pause) and still in it: the row says "stops when its turn
        # ends" with Stop it now (core.unattended). A cached file read.
        "stops_at_turn_end": _unattended.stops_at_turn_end(inst.Title),
        # Finished work waiting on a look (core.ready_to_check): {"card",
        # "since"} when the session has an OPEN check card — the cards To-do's
        # "Ready to check" lists and "N to check" counts — else null. The
        # chip then says "Ready to check" (lib/sessionState, mobile.js).
        "ready_to_check": _ready_to_check.row_field(inst.Title),
        # L2: whether the workspace has an `origin` remote (cached ~30s) — the
        # guided Push step is a dead end without one.
        "has_origin": bool(
            not cheap and not workspace_missing and srv._has_origin(folder)
        ),
        # Zones: {"zones", "breaches", "last_block_ts", "guard", "mode"} for
        # the rail chip ("mode": "green" while a green scope is in force),
        # or null when there is nothing to say. An in-memory read of
        # what the red-zone loop last computed — never a probe on this path.
        "redzone": _red_zone_summary(inst.Title),
        # Whether THIS launch of the agent got the MindFlock MCP tools: false
        # when it started without them (the toggle was off, a CLI that can't
        # attach, a resume path that bypasses the flags), null when no launch
        # was seen by this server process. An in-memory read.
        "mcp_attached": _mcp_attached(inst.Title),
        # A worker's newest report_result to its current parent ({"id",
        # "status", "summary", "ts"}, consumed or not) or null. A cached read
        # of the mailbox, recomputed only when the parent's box changes.
        "last_report": _last_report(inst.Title),
        # The ship lane ({"target", "ask_first", "owner"}) — how far MindFlock
        # carries this session once its agent is done — or null. A copy window
        # on a driven branch gets its owner's lane in a pass over the whole
        # listing (core.lanes.fill_duplicates); ``owner`` names the driver.
        "lane": srv._row_lane(inst.Title),
        # The team run this session belongs to ({"id", "name", "task", "role",
        # "grouping"}) or null — what the rail groups members under.
        "run": srv._row_run(inst.Title),
        # Where this worker stands in its orchestrator's order ({"state":
        # held|running|done|stopped, "word", "detail", "after", "fence"}) or
        # null when it was never ordered or fenced (core.worker_order).
        "order": _row_order(inst.Title, getattr(inst, "Parent", "") or ""),
        # Finished workers close themselves (core.auto_close): {"keep_open",
        # "orphan_of", "closes_at", "why"} for an agent-spawned session, null
        # for any other. Dict reads only.
        "auto_close": _auto_close_row(inst),
        # Starred by the person (core.favorites): listed under Favorites,
        # never closed by the auto-close sweep. A cached file read.
        "favorite": _favorite_row(inst),
        # Who started it, when another of your devices did (core.
        # remote_origin): {"device", "device_name", "verified", "session",
        # "by": agent|person, "label"} — "from tripwire-send on
        # EthanLaptop2026" — or null. A cached file read.
        "origin": _origin_row(inst),
        # The session's identity across devices and accounts (SPEC §13.1):
        # the same through a rename, an account switch and a move to another
        # device; what Needs you, the work box, Ideas, the bell and History
        # follow. Attribute reads.
        "lineage_id": getattr(inst, "LineageId", "") or "",
        # {"from", "reason", "at"} when it arrived from another device
        # (session.instance.clean_moved; a remote row adds "label", "on
        # mac-mini · moved for memory"), else null.
        "moved": dict(getattr(inst, "Moved", None) or {}) or None,
    }


def _in_git_repo(inst, folder: str) -> bool:
    """The row's ``git_repo``: True for a worktree/provisioned session, else
    whether ``folder`` or one of its parents has a ``.git`` (dir or file).
    Always False for a General session: its folder is no project, even when
    the home folder above it happens to be a (dotfiles) repository."""
    if getattr(inst, "General", False):
        return False
    if not getattr(inst, "InPlace", False):
        return True
    if not folder:
        return False
    cur = os.path.abspath(folder)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def _mcp_attached(title: str):
    """``mcp_attach.launch_attached`` for the session's agent, never raising."""
    try:
        from backend.providers import mcp_attach

        return mcp_attach.launch_attached(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _row_order(title: str, parent: str):
    """``worker_order_driver.row_order``, never raising into the row build."""
    if not parent:
        return None
    try:
        from backend.web.core import worker_order_driver

        return worker_order_driver.row_order(title, parent)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _row_verify(title: str):
    """The row's ``verify`` — the Verify pill: {"state":
    verifying|needs_you|passed|failed|blocked, "plan", "steps": {"total",
    "agent_done", "human"}, "human_steps", "failed_steps", "detail", "at"},
    or None when no verify is open or recent (a settled one shows for 10
    minutes). ``test_plans.verify_for_session``, never raising into the row.
    Set by the server's snapshot builders (beside ``flight``), and None on a
    pending row.

    ``queued`` (true while the check still waits on the session's prompt
    queue behind the agent's current turn) is passed to
    ``test_plans.verify_status`` when it takes it, and set on the row either
    way, so the pill can say "Verify waits for the agent's turn to end"
    instead of "Verifying"."""
    try:
        from backend.web.core import test_plans

        plans = getattr(test_plans, "_verify_plans_by_title", None)
        if plans is None:
            return test_plans.verify_for_session(title)
        plan = plans().get(str(title or ""))
        if not plan:
            return None
        runs = plan.get("runs") or []
        run = runs[-1] if runs else {}
        queued = False
        if run.get("outcome") == "verifying" and run.get("in_session"):
            from backend.web.core import test_plans_driver

            queued = test_plans_driver.walk_is_queued(str(run.get("session") or ""))
        try:
            out = test_plans.verify_status(plan, queued=queued)
        except TypeError:  # a store without ``queued``
            out = test_plans.verify_status(plan)
        if out is not None:
            out.setdefault("queued", queued)
        return out
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _origin_row(inst):
    """``remote_origin.row_field(inst)``, never raising into the row build."""
    try:
        from backend.web.core import remote_origin

        return remote_origin.row_field(inst)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _favorite_row(inst) -> bool:
    """``favorites.is_favorite(title)``, never raising into the row build."""
    try:
        from backend.web.core import favorites

        return favorites.is_favorite(inst.Title)
    except Exception:  # noqa: BLE001 — enrichment only
        return False


def _auto_close_row(inst):
    """``auto_close.row_field(inst)``, never raising into the row build."""
    try:
        from backend.web.core import auto_close

        return auto_close.row_field(inst)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _last_report(title: str):
    """``thread.last_report(title)``, never raising into the row build."""
    try:
        from backend.web.core import thread

        return thread.last_report(_server().ENGINE.instances, title)
    except Exception:  # noqa: BLE001 — enrichment only
        return None


def _red_zone_summary(title: str):
    """``red_zone_monitor.summary(title)``, never raising into the row build."""
    try:
        from backend.web.core import red_zone_monitor

        return red_zone_monitor.summary(title)
    except Exception:  # noqa: BLE001 — enrichment only
        return None
