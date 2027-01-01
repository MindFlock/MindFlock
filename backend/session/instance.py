"""Port of the Go ``session/instance.go``.

Defines the :class:`Instance` type: a running or paused Claude Code session that
manages a tmux session, a git worktree, and associated metadata. Supports the
lifecycle operations start / pause / resume / kill, git diff statistics, and
tmux interaction (send prompt / keys, capture pane content, resize).

Error-convention bridge:
  * The git worktree port (``session.git``) *raises* on failure (and getters /
    predicates return values).
  * The tmux port (``session.tmux``) returns ``Optional[Exception]`` Go-style.
This module converts both into Python idioms, raising ``RuntimeError`` with the
same wrapped messages the Go source produces.

The serialization dataclasses (``InstanceData`` / ``GitWorktreeData`` /
``DiffStatsData``) and the ``Status`` enum live in :mod:`.storage`; this module
imports them from there to avoid a circular import.
"""

from __future__ import annotations

import dataclasses as _dataclasses
import datetime as _datetime
import hashlib
import os
import re
import shutil
import subprocess
import time
from typing import List, Optional, Protocol, Tuple

import pyperclip

from backend import gitutil, log
from backend.session import git
from backend.session import tmux
from backend.session.storage import (
    DiffStatsData,
    GitWorktreeData,
    InstanceData,
    Loading,
    Paused,
    Ready,
    Running,
    Status,
)
from backend import gitutil as _gitutil

__all__ = [
    "Status",
    "Running",
    "Ready",
    "Loading",
    "Paused",
    "Instance",
    "InstanceOptions",
    "NewInstance",
    "new_instance",
    "FromInstanceData",
    "CheckMoveToRepo",
    "MoveToRepo",
    "from_instance_data",
    "MoveError",
    "MoveWorkspace",
    "CheckMoveDest",
    "MOVE_REASONS",
    "new_lineage_id",
    "clean_lineage_id",
    "clean_moved",
]


def _err_text(err: BaseException) -> str:
    """Render an exception like Go's ``err.Error()`` (its message only)."""
    return str(err)


# --------------------------------------------------------------------------- #
# Identity across devices and accounts (no Go original; SPEC §13.1 "Identity")
# --------------------------------------------------------------------------- #
#: Why a session last changed computer (``Instance.Moved["reason"]``):
#: ``memory`` / ``cpu`` — the computer it left ran short of that; ``short`` —
#: it ran short and the sender did not say of what; ``you`` — a person moved
#: it; ``back`` — it was brought back.
MOVE_REASONS = ("memory", "cpu", "short", "you", "back")

_LINEAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")
_DEVICE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,62}$")


def new_lineage_id() -> str:
    """A fresh lineage id: 32 random hex digits."""
    import uuid

    return uuid.uuid4().hex


def clean_lineage_id(value) -> str:
    """``value`` when it is a well-formed lineage id, else ""."""
    if isinstance(value, str) and _LINEAGE_RE.match(value):
        return value
    return ""


def clean_moved(value) -> dict:
    """``{"from", "reason", "at"}`` from ``value`` when it is a well-formed
    move record, else ``{}``. ``from`` is the device the session left, ``at``
    whole epoch seconds; the keys are always in that order (state.json is a
    byte-exact contract)."""
    if not isinstance(value, dict):
        return {}
    src = value.get("from")
    reason = value.get("reason")
    at = value.get("at")
    if not isinstance(src, str) or not _DEVICE_RE.match(src):
        return {}
    if reason not in MOVE_REASONS:
        return {}
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
        at = 0
    return {"from": src, "reason": reason, "at": int(at)}


def _derived_lineage_id(title: str, created_at) -> str:
    """The lineage id of a session saved before lineage ids existed: stable
    for that saved entry (its title and creation time), and written down at
    its next save, so a later rename keeps it."""
    try:
        stamp = created_at.isoformat() if created_at is not None else ""
    except Exception:  # noqa: BLE001
        stamp = ""
    raw = "%s\0%s" % (title or "", stamp)
    return "l" + hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()[:31]


# Seconds to wait on the short ``git rev-parse`` / ``symbolic-ref`` probes used to
# detect a worktree's current branch and base commit.
_GIT_PROBE_TIMEOUT_SECONDS = 30


class InstanceOptions:
    """Options for creating a new instance (Go ``InstanceOptions``).

    ``Branch`` is an existing branch name to start the session on; empty means a
    new branch from HEAD. ``AutoYes`` is currently ignored (the instance is
    created with ``AutoYes=False``), matching the Go source.

    Provisioned-workspace extension (all optional, off by default — ordinary
    sessions are unaffected):
      * ``provisioned``        - provision a fully-loaded workspace (setup
        commands + warm cache seeds; see :mod:`backend.session.provisioned`).
      * ``workspace_strategy`` - ``"worktree"`` (default) or ``"clone"``.
      * ``provision_repo``     - provision THIS local git repo instead of the
        configured ``[repository].url`` (the universal any-repo flow).
      * ``new_branch``         - explicit new branch name to create (overrides
        the ``<branch_prefix><title>`` scheme); used for Shortcut-style
        ``feature/sc-<id>/<slug>`` names.
      * ``prompt``             - initial prompt to seed the agent with on launch.
      * ``launch_args``        - per-session argv tokens appended on every
        launch/relaunch, after provider defaults. ``None`` (default) = not
        specified, so the session inherits the global default launch flags
        (``coding_cli.default_launch_args``); a list/tuple (even empty) is
        explicit and used verbatim (the global default is NOT re-applied).
      * ``workspace_path``     - adopt an already-provisioned directory.
      * ``base_ref``           - plain new-branch worktrees only: cut the new
        branch from this commit-ish instead of the repo's HEAD (a worker
        forking from its orchestrator's commit while ``path`` stays the
        canonical repo root).
      * ``base_branch``        - the branch to record as the session's
        ``BaseBranch`` (diff/stage base) instead of the inferred one; honored
        together with ``base_ref``, and for a provisioned session (a PR review
        into a branch other than the repo's configured base).
      * ``carry_ref``          - with ``base_ref``: a snapshot commit
        (:func:`backend.session.git.snapshot_changes` of another worktree) whose
        files are laid over the new worktree before the agent starts, so the
        branch begins with that worktree's uncommitted changes (left
        uncommitted). "Branch session" passes it.
      * ``parent``             - title of the session that spawned this one
        ("" = a root).
      * ``spawned``            - True when an agent (not a human) created it.
      * ``playbook``           - the playbook the session was created with
        ("split" = an orchestrator from its first prompt), "" = none.
      * ``lineage_id``         - the identity of the session this one
        continues (a session moved here from another device keeps the one it
        had there); "" = a new session, which gets a fresh one.
      * ``moved``              - ``{"from", "reason", "at"}`` when this
        session arrived from another device (:func:`clean_moved`).
    """

    def __init__(
        self,
        title: str = "",
        path: str = "",
        program: str = "",
        auto_yes: bool = False,
        branch: str = "",
        provisioned: bool = False,
        workspace_strategy: str = "worktree",
        new_branch: str = "",
        prompt: str = "",
        launch_args=None,
        workspace_path: str = "",
        provision_repo: str = "",
        provision_repo_url: str = "",
        in_place: bool = False,
        profile_id: str = "",
        profile_model: str = "",
        base_ref: str = "",
        base_branch: str = "",
        parent: str = "",
        spawned: bool = False,
        playbook: str = "",
        peer_share: str = "",
        carry_ref: str = "",
        general: bool = False,
        lineage_id: str = "",
        moved=None,
    ) -> None:
        self.title = title
        self.path = path
        self.program = program
        self.auto_yes = auto_yes
        self.branch = branch
        self.provisioned = provisioned
        self.workspace_strategy = workspace_strategy
        self.new_branch = new_branch
        self.prompt = prompt
        # None = "not specified" -> new_instance applies the global default
        # launch flags; a list/tuple (even empty) = explicit, used verbatim so a
        # default the user toggled off for one session is honored.
        self.launch_args = None if launch_args is None else tuple(launch_args)
        # Adopt an already-provisioned directory (e.g. a PR workspace) instead
        # of creating a fresh worktree/clone. Branch is taken from new_branch.
        self.workspace_path = workspace_path
        # Universal provisioning: the local repo to provision (empty = the
        # configured [repository].url).
        self.provision_repo = provision_repo
        # Multi-repo ticket ingestion: a remote clone URL to provision this ONE
        # session from, overriding [repository].url (empty = use the config).
        # Unlike provision_repo (a local path), this is a URL the engine clones.
        self.provision_repo_url = provision_repo_url
        # Run the session DIRECTLY in ``path`` (an existing repo) with NO
        # worktree and NO new branch — so several sessions share the same
        # working copy. Cleanup never deletes the directory.
        self.in_place = in_place
        # Auth profile this session's CLI runs under. "" = inherit the global
        # default profile; "default" = explicitly none (the CLI's own ambient
        # login); anything else pins a configured profile id. Same tri-state
        # convention as launch_args (see backend.providers.auth_profiles).
        self.profile_id = profile_id
        # Per-session model override of the profile's own model pin (the New
        # dialog's Model picker). "" = the profile's pin, itself defaulting to
        # the CLI's own model.
        self.profile_model = profile_model
        # Fork point for a plain new-branch worktree ("" = the repo's HEAD),
        # and the BaseBranch to record with it ("" = inferred).
        self.base_ref = base_ref
        self.base_branch = base_branch
        # Uncommitted changes to lay over that worktree ("" = none).
        self.carry_ref = carry_ref
        # Lineage (see Instance.Parent / Instance.Spawned).
        self.parent = parent
        self.spawned = spawned
        # Instance.Playbook.
        self.playbook = playbook
        # Instance.PeerShare.
        self.peer_share = peer_share
        # Instance.General: no repo — the session runs in place in a fresh
        # folder of its own under ~/.mindflock/general (``path`` is ignored).
        self.general = general
        # Instance.LineageId / Instance.Moved.
        self.lineage_id = lineage_id
        self.moved = moved


class StartWatch(Protocol):
    """Who is told about every :meth:`Instance.Start` (the web server)."""

    def begin(self, inst: "Instance") -> None: ...

    def still_wanted(self, inst: "Instance") -> bool: ...

    def end(self, inst: "Instance") -> None: ...


#: Set by the web server (``core.launch_guard``): told when a Start begins
#: and ends, and asked, once the agent is up, whether its session is still
#: wanted — under the lock a close takes, so a session closed while its agent
#: was starting never keeps that agent running with no row. None outside the
#: server: every Start runs as it always has.
START_WATCH: Optional[StartWatch] = None


class Instance:
    """A running (or paused) instance of Claude Code (Go ``Instance``).

    Exported fields mirror the Go struct; unexported state (``_started``,
    ``_tmux_session``, ``_git_worktree``, ``_diff_stats``, ``_selected_branch``)
    is initialized during :meth:`Start` / :func:`FromInstanceData`.
    """

    def __init__(self) -> None:
        # Exported fields.
        self.Title: str = ""
        self.Path: str = ""
        self.Branch: str = ""
        self.Status: Status = Status.Running
        self.Program: str = ""
        self.Height: int = 0
        self.Width: int = 0
        self.CreatedAt: _datetime.datetime = None  # type: ignore[assignment]
        self.UpdatedAt: _datetime.datetime = None  # type: ignore[assignment]
        self.AutoYes: bool = False
        self.Prompt: str = ""
        self.LaunchArgs: tuple[str, ...] = ()
        # Extra env vars for the agent's tmux session (O4 port block). Set by
        # the web server before Start/Resume; not persisted — the server
        # re-derives it from its ports allocation on every (re)start.
        self.ExtraEnv: dict = {}
        # Called with the worktree path once a first-time Start has created
        # it (after a Branch session's carry) and BEFORE the agent launches:
        # the web server prepares the worktree there (pin files carried,
        # dependency setup started in the background). Not persisted; a
        # failing hook never fails the start.
        self.OnWorktreeReady = None
        # Provisioned-workspace extension (off by default).
        self.Provisioned: bool = False
        self.WorkspaceStrategy: str = "worktree"
        # In-place mode: run directly in an existing repo, no worktree.
        self.InPlace: bool = False
        # Auth profile the agent runs under ("" = global default, "default" =
        # explicitly the CLI's own login). Persisted; the launch paths resolve
        # it to an (env, args) overlay on every (re)start, so a swap only needs
        # an agent restart. ProfileModel is this session's model override of
        # the profile's pin ("" = the pin).
        self.ProfileId: str = ""
        self.ProfileModel: str = ""
        # Branch this session's worktree was cut from, recorded at first Start
        # (per-session diff/stage base). "" when unrecorded — readers resolve a
        # base via a fallback chain (origin/HEAD -> main/master -> configured
        # base).
        self.BaseBranch: str = ""
        # Lineage. Parent is the title of the session that spawned (or later
        # adopted) this one, "" for a root; the web server clears it when that
        # session leaves, so a reused title never inherits someone's children.
        # Spawned marks a session an agent created — set once at create time,
        # never afterwards; it gates the destructive agent-driven operations.
        self.Parent: str = ""
        self.Spawned: bool = False
        # The playbook the session was created with ("split": the New
        # dialog's "Split across workers" — an orchestrator from its first
        # prompt, before it has a child). Set once at create time.
        self.Playbook: str = ""
        # What the session was asked to do when it was created (the create
        # prompt, trimmed and capped). Set once at create time and kept: the
        # launch path clears ``Prompt`` once it is sent or queued, and the UI's
        # "Task:" line must still have it. Persisted.
        self.Task: str = ""
        # Peer links: the share_id of the shared folder this session runs in
        # ("" = an ordinary session). Set once at create time by the peer
        # service, persisted. A PeerShare session's agent only ever launches
        # inside the bubblewrap sandbox (fail closed — see
        # :meth:`_peer_sandbox_launch`), and the web server refuses every
        # host-side feature that would execute the folder's content.
        self.PeerShare: str = ""
        # A General session ("Ask or do anything on this computer"): no repo,
        # no git, no branch. It runs in place (InPlace) in a folder of its own
        # under <config dir>/general (backend.session.general), made by its
        # first Start. Set at create time; cleared by MoveToRepo. Persisted.
        self.General: bool = False
        # Identity across devices and accounts (SPEC §13.1). LineageId stays
        # the same for the life of the session: through a rename, an account
        # switch (the same Instance relaunches), and a move to another of the
        # person's devices (the copy there is created with it). Everything
        # that points at a session and must follow it (Needs you, the work
        # box, Ideas, the bell, History, Reports) keys on it, never on the
        # title, which a move namespaces as ``<device>::<title>``. Moved is
        # ``{"from", "reason", "at"}`` (clean_moved) when the session arrived
        # here from another device, else {}. Both persisted.
        self.LineageId: str = ""
        self.Moved: dict = {}

        # Unexported fields.
        self._diff_stats: Optional[git.DiffStats] = None
        self._selected_branch: str = ""
        self._new_branch: str = ""
        self._workspace_path: str = ""
        self._provision_repo: str = ""
        self._provision_repo_url: str = ""
        # Create-time fork point / recorded base override for a plain
        # new-branch worktree (InstanceOptions.base_ref / base_branch). Only
        # read by the first Start; not persisted.
        self._base_ref: str = ""
        self._base_branch_override: str = ""
        # Create-time snapshot of another worktree's uncommitted changes
        # (InstanceOptions.carry_ref), applied once by the first Start to a
        # new-branch worktree; not persisted.
        self._carry_ref: str = ""
        # Whether the launch command _configure_launch_command set carries the
        # MindFlock MCP attach flags. A session loaded from storage has no
        # configured command (it relaunches the bare program), hence False.
        self._mcp_launch_attached: bool = False
        # The sandboxed command _configure_peer_launch_command built (PeerShare
        # sessions only); _peer_guard_launch checks tmux runs exactly this.
        self._peer_launch_cmd: str = ""
        self._started: bool = False
        self._tmux_session: Optional[tmux.TmuxSession] = None
        self._git_worktree: Optional[git.GitWorktree] = None

    # --- Serialization ------------------------------------------------------
    def ToInstanceData(self) -> InstanceData:
        """Convert to the serializable :class:`InstanceData` (Go ``ToInstanceData``).

        ``updated_at`` is set to *now* (overriding the stored value). The
        ``worktree`` block is filled from the git worktree only if one is
        initialized; ``diff_stats`` only if diff stats exist. Otherwise each is
        left as a zero-value object (always present in JSON).
        """
        data = InstanceData(
            title=self.Title,
            path=self.Path,
            branch=self.Branch,
            status=self.Status,
            height=self.Height,
            width=self.Width,
            created_at=self.CreatedAt,
            updated_at=_datetime.datetime.now(_datetime.timezone.utc).astimezone(),
            program=self.Program,
            launch_args=tuple(getattr(self, "LaunchArgs", ()) or ()),
            auto_yes=self.AutoYes,
            provisioned=self.Provisioned,
            workspace_strategy=self.WorkspaceStrategy,
            in_place=self.InPlace,
            base_branch=self.BaseBranch,
            profile_id=getattr(self, "ProfileId", "") or "",
            profile_model=getattr(self, "ProfileModel", "") or "",
            parent=getattr(self, "Parent", "") or "",
            spawned=bool(getattr(self, "Spawned", False)),
            playbook=getattr(self, "Playbook", "") or "",
            peer_share=getattr(self, "PeerShare", "") or "",
            task=getattr(self, "Task", "") or "",
            general=bool(getattr(self, "General", False)),
            lineage_id=getattr(self, "LineageId", "") or "",
            moved=clean_moved(getattr(self, "Moved", None)),
        )

        if self._git_worktree is not None:
            data.worktree = GitWorktreeData(
                repo_path=self._git_worktree.GetRepoPath(),
                worktree_path=self._git_worktree.GetWorktreePath(),
                session_name=self.Title,
                branch_name=self._git_worktree.GetBranchName(),
                base_commit_sha=self._git_worktree.GetBaseCommitSHA(),
                is_existing_branch=self._git_worktree.IsExistingBranch(),
            )

        if self._diff_stats is not None:
            data.diff_stats = DiffStatsData(
                added=self._diff_stats.Added,
                removed=self._diff_stats.Removed,
                content=self._diff_stats.Content,
            )

        return data

    # --- Lifecycle ----------------------------------------------------------
    def SetStatus(self, status: Status) -> None:
        """Set the instance status (Go ``SetStatus``)."""
        self.Status = status

    def Start(self, first_time_setup: bool) -> None:
        """Initialize the git worktree and tmux session (Go ``Start``), told
        to :data:`START_WATCH` when one is set (see there): a start that
        finds its session closed meanwhile stops the agent it just made."""
        watch = START_WATCH
        if watch is None:
            self._start(first_time_setup)
            return
        watch.begin(self)
        try:
            self._start(first_time_setup)
            if not watch.still_wanted(self):
                self._stop_unwanted()
        finally:
            watch.end(self)

    def _stop_unwanted(self) -> None:
        """The session was closed while its agent started: that agent goes
        now. Only the agent: the folder stays, as the close left it."""
        try:
            if self._tmux_session is not None:
                self._tmux_session.close()
        except Exception:  # noqa: BLE001 — the server's sweep is the net
            pass
        self._started = False
        self.SetStatus(Status.Paused)

    def _start(self, first_time_setup: bool) -> None:
        """Initialize the git worktree and tmux session (Go ``Start``).

        ``first_time_setup=True`` creates a fresh worktree (from the selected
        branch, or a new branch off HEAD) and starts a new tmux session.
        ``False`` restores an existing session. On success ``_started`` is set
        and the status becomes ``Running``. On failure all resources are cleaned
        up (via :meth:`Kill`) and a ``RuntimeError`` is raised; cleanup errors
        are chained as ``"<orig> (cleanup error: <cleanup>)"``.
        """
        if self.Title == "":
            raise RuntimeError("instance title cannot be empty")

        if self._tmux_session is not None:
            # Use existing tmux session (useful for testing).
            tmux_session = self._tmux_session
        else:
            tmux_session = tmux.NewTmuxSession(self.Title, self.Program)
        self._tmux_session = tmux_session

        if first_time_setup:
            self._create_first_time_worktree()

        # Mirror Go's deferred error handler: run cleanup on failure, set
        # _started only on complete success.
        setup_err: Optional[BaseException] = None
        try:
            if not first_time_setup:
                err = tmux_session.restore()
                if err is not None:
                    setup_err = RuntimeError(
                        "failed to restore existing session: {}".format(_err_text(err))
                    )
                    raise setup_err
            else:
                # Setup git worktree first.
                try:
                    self._git_worktree.Setup()
                except Exception as err:  # noqa: BLE001
                    setup_err = RuntimeError(
                        "failed to setup git worktree: {}".format(_err_text(err))
                    )
                    raise setup_err from err

                # Branch session: the source's uncommitted changes, before
                # the agent can see the folder. A failure fails the start (and
                # removes the worktree) rather than quietly leaving them out.
                self._apply_carry()
                self._worktree_ready()

                # Resolve the coding provider and configure the launch
                # command now that the worktree exists and before tmux starts.
                self._configure_launch_command()

                # Create new tmux session.
                if self.ExtraEnv:
                    self._tmux_session.extra_env = dict(self.ExtraEnv)
                self._peer_guard_launch(resume=False)
                start_err = self._tmux_session.start(
                    self._git_worktree.GetWorktreePath()
                )
                if start_err is not None:
                    # Cleanup git worktree if tmux session creation fails.
                    try:
                        self._git_worktree.Cleanup()
                    except Exception as cleanup_err:  # noqa: BLE001
                        start_err = Exception(
                            "{} (cleanup error: {})".format(
                                _err_text(start_err), _err_text(cleanup_err)
                            )
                        )
                    setup_err = RuntimeError(
                        "failed to start new session: {}".format(_err_text(start_err))
                    )
                    raise setup_err

            self.SetStatus(Status.Running)
        except BaseException as raised:  # noqa: BLE001
            if setup_err is None:
                setup_err = raised
            try:
                if self._started:
                    self.Kill()
                else:
                    # Start never completed, so Kill() would no-op (it guards on
                    # _started) and leak the workspace. In provisioned mode the
                    # failure-prone heavy work (full clone / worktree add + uv
                    # sync) happens inside worktree.Setup(), so a partial clone /
                    # registered worktree may exist — clean it up directly.
                    self._cleanup_partial()
            except Exception as cleanup_err:  # noqa: BLE001
                setup_err = RuntimeError(
                    "{} (cleanup error: {})".format(
                        _err_text(setup_err), _err_text(cleanup_err)
                    )
                )
            raise setup_err
        else:
            self._started = True

    def _apply_carry(self) -> None:
        """Lay the create-time ``carry_ref`` snapshot over a new-branch
        worktree, once (see :mod:`backend.session.git.carry`). Raises
        ``RuntimeError``; a no-op for every other workspace shape."""
        carry = getattr(self, "_carry_ref", "") or ""
        if (
            not carry
            or self.Provisioned
            or self.InPlace
            or self._selected_branch
            or getattr(self, "PeerShare", "")
        ):
            return
        try:
            git.apply_snapshot(self._git_worktree.GetWorktreePath(), carry)
        except Exception as err:  # noqa: BLE001
            raise RuntimeError(
                "failed to carry uncommitted changes: {}".format(_err_text(err))
            ) from err
        self._carry_ref = ""

    def _worktree_ready(self) -> None:
        """Run :attr:`OnWorktreeReady` once (best-effort, never raises)."""
        hook, self.OnWorktreeReady = self.OnWorktreeReady, None
        if hook is None:
            return
        try:
            hook(self._git_worktree.GetWorktreePath())
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf(
                    "worktree-ready hook for %v failed: %v", self.Title, err
                )

    def _create_first_time_worktree(self) -> None:
        """Create the git worktree for a first-time :meth:`Start`.

        Chooses one of four workspace shapes based on the instance's options and
        sets ``self._git_worktree``, ``self.Branch`` and ``self.BaseBranch``
        accordingly:

          * provisioned - a fully-loaded workspace (worktree off a canonical
            clone, or a fresh clone) for the configured / chosen repo;
          * in-place    - run directly in the existing repo at ``self.Path``
            (no worktree, no new branch);
          * from-branch - a worktree checked out from an existing branch;
          * new-branch  - a worktree on a fresh branch cut from HEAD (or from
            the create-time ``base_ref`` when one was given).

        Raises ``RuntimeError`` (wrapping the underlying error) on failure.
        """
        if self.Provisioned:
            # Optional provisioned mode: build a fully-loaded workspace
            # (worktree off a canonical clone, or a fresh clone) instead of
            # a plain worktree of self.Path. The provisioning itself runs
            # inside the worktree's Setup() below. The target repo is the
            # configured [repository].url, or — universal flow — any local
            # repo passed via provision_repo.
            from backend.session import provisioned as _prov

            if self._provision_repo:
                settings = _prov.local_settings_for(self._provision_repo)
                if settings is None:
                    raise RuntimeError(
                        "provisioned session requested for {} but it is "
                        "not a git repository".format(self._provision_repo)
                    )
            else:
                settings = _prov.load_provision_settings(
                    repo_url_override=self._provision_repo_url or None
                )
                if settings is None:
                    raise RuntimeError(
                        "provisioned session requested but no repo is "
                        "configured (config.toml with [repository].url) "
                        "and no local repo was chosen"
                    )
                # A flat base branch only where this repository has it
                # (backend.repo_base); else the repository's own default.
                settings = _prov.settle_base_branch(settings)
            branch = (
                self._new_branch
                or self._selected_branch
                or _prov.branch_name_for(None, self.Title)
            )
            try:
                git_worktree = _prov.build_provisioned_worktree(
                    self.WorkspaceStrategy,
                    branch,
                    self.Title,
                    settings,
                    workspace_path=(self._workspace_path or None),
                    base_branch=self._base_branch_override,
                )
            except Exception as err:  # noqa: BLE001
                raise RuntimeError(
                    "failed to create provisioned worktree: {}".format(err)
                ) from err
            self._git_worktree = git_worktree
            self.Branch = git_worktree.GetBranchName()
            # K1: the branch this workspace forked from (per-session base) —
            # the creator's own pick first (a PR review's base_ref).
            self.BaseBranch = self._base_branch_override or settings.base_branch or ""
        elif self.InPlace:
            if getattr(self, "General", False):
                # A General session's own folder, made now (not at create
                # time: an unstarted instance has no side effects). A path
                # already inside the General root is kept — Start after a
                # failed first attempt must not make a second folder.
                from backend.session import general as _general

                if not _general.IsGeneralFolder(self.Path):
                    try:
                        self.Path = _general.NewGeneralFolder(self.Title)
                    except OSError as err:
                        raise RuntimeError(
                            "failed to create the General folder: {}".format(err)
                        ) from err
            # Run directly in the existing repo at self.Path — no worktree,
            # no new branch. Cleanup/Remove are no-ops so the user's repo is
            # never deleted; several sessions can share the same directory.
            cls = (
                _GeneralWorktree
                if getattr(self, "General", False)
                else _InPlaceWorktree
            )
            git_worktree = cls(
                repoPath=self.Path,
                worktreePath=self.Path,
                sessionName=self.Title,
                branchName="",
            )
            self._git_worktree = git_worktree
            self.Branch = git_worktree.GetBranchName()
            # K1: in-place sessions live ON their branch — that branch is
            # also the base, so "committed" keys off origin/<branch>.
            self.BaseBranch = self.Branch or ""
        elif self._selected_branch != "":
            try:
                git_worktree = git.NewGitWorktreeFromBranch(
                    self.Path, self._selected_branch, self.Title
                )
            except Exception as err:  # noqa: BLE001
                raise RuntimeError(
                    "failed to create git worktree from branch: {}".format(err)
                ) from err
            self._git_worktree = git_worktree
            self.Branch = self._selected_branch
            # K1: an existing branch is its own base (diff vs its origin).
            self.BaseBranch = self._selected_branch
        else:
            base_ref = getattr(self, "_base_ref", "") or ""
            # K1: record the branch the new session forks from BEFORE cutting
            # the worktree — the source repo's current branch, unless the
            # creator forked it elsewhere: then the branch it named, else the
            # ref itself when that is a local branch.
            self.BaseBranch = (
                getattr(self, "_base_branch_override", "")
                or (base_ref if _is_local_branch(self.Path, base_ref) else "")
                or _current_branch_of(self.Path)
            )
            try:
                if base_ref:
                    git_worktree, branch_name = git.NewGitWorktree(
                        self.Path, self.Title, base_ref=base_ref
                    )
                else:
                    git_worktree, branch_name = git.NewGitWorktree(
                        self.Path, self.Title
                    )
            except Exception as err:  # noqa: BLE001
                raise RuntimeError(
                    "failed to create git worktree: {}".format(err)
                ) from err
            self._git_worktree = git_worktree
            self.Branch = branch_name

    def _configure_launch_command(self, resume: bool = False) -> None:
        """Resolve the coding provider and set the tmux launch command.

        ``resume=True`` (a Resume relaunch into the kept worktree) asks the
        provider for its resume form of the command, so the agent picks the
        conversation back up instead of re-sending the seed prompt.

        Called from :meth:`Start` after the git worktree is set up and before
        the tmux session is created. Reads ``self.Program``/``Prompt``/
        ``LaunchArgs``/``InPlace``/``Provisioned`` and the worktree/tmux
        session, and mutates only ``self._tmux_session.launch_command``. Both
        branches are best-effort: a failure here is logged and swallowed so the
        session falls back to running the bare program.
        """
        # Resolve the coding provider for this session and let it decide
        # the launch command. Both this engine path and the web UI's
        # ``_ensure_agent_session`` drive the SAME provider so they can't
        # drift. We set launch_command rather than program so program
        # stays the human binary name for has_updated() / trust-prompt
        # handling. tmux runs the command as a single argv element.
        # Best-effort: a failure here just falls back to running program.
        if getattr(self, "PeerShare", ""):
            # A shared-folder session: sandboxed, or not started (raises).
            self._configure_peer_launch_command(resume=resume)
            return
        from backend import providers as _providers
        from backend.providers import LaunchContext as _LaunchContext

        _provider = _providers.resolve(self.Program)
        _wt_path = self._git_worktree.GetWorktreePath()
        if not resume and self.Prompt:
            # The first prompt rides on this launch (an argument, or the
            # provisioned launcher's prompt file). Kept by the web server's
            # start guard until the agent is proven started, so a launch that
            # dies before it takes it — a drive not answering at start — is
            # relaunched WITH it, never resumed at an empty prompt. Only the
            # web server keeps it (same optional import as the launch
            # wrapper in tmux.Start). Only when this launch really carries
            # it: a plain CLI with no prompt argument gets its first prompt
            # through the prompt queue (session_create), never here. Bound
            # to this session's creation time, so a later session reusing
            # the title never inherits it.
            try:
                from backend.web.core import start_guard as _start_guard
            except ImportError:
                pass
            else:
                if self.Provisioned or _start_guard.carries_prompt(_provider):
                    _start_guard.note_seed(
                        self.Title, self.Prompt, _start_guard.seed_ident(self)
                    )
        _ctx = _LaunchContext(
            program=self.Program,
            workdir=_wt_path,
            prompt="" if resume else self.Prompt,
            resume=resume,
            skip_permissions=False,
            in_place=bool(getattr(self, "InPlace", False)),
            session_name=self._tmux_session.sanitized_name,
            launch_args=tuple(getattr(self, "LaunchArgs", ()) or ()),
            git_repo=_launch_git_repo(self, _wt_path),
        )
        # Auth-profile overlay: which identity this session's CLI runs as.
        # The env ALWAYS rides on the tmux session (ExtraEnv), never inside the
        # provisioned launcher script, so a profile swap only needs an agent
        # restart; the flags join the launch args like the local-model ones.
        # No-op ({}, ()) when no profile applies.
        from backend.providers import launch_script as _ls

        _prof_env, _prof_args = _ls.profile_overlay(
            self.Program,
            getattr(self, "ProfileId", "") or "",
            getattr(self, "ProfileModel", "") or "",
        )
        if _prof_args:
            _ctx = _dataclasses.replace(
                _ctx, launch_args=tuple(_prof_args) + tuple(_ctx.launch_args)
            )
        if _prof_env:
            self.ExtraEnv = {**(self.ExtraEnv or {}), **_prof_env}
        # GitHub sign-in overlay: with one connected, git in this session —
        # the agent's own push, the Push button's — uses it for github.com
        # (git's per-process config on the tmux env: no keychain prompt, no
        # global git config). {} without one, so a session with no sign-in
        # launches byte-identically to before.
        from backend import git_auth_hints as _git_auth_hints

        _gh_env = _git_auth_hints.github_signin({})
        if _gh_env:
            self.ExtraEnv = {**(self.ExtraEnv or {}), **_gh_env}
        # MindFlock MCP auto-attach: the provider's flags for this launch (a
        # per-session --mcp-config run file for Claude, one -c inline table for
        # Codex) ride in front of the launch args, for the provisioned launcher
        # and the plain command alike. Per launch, never persisted into
        # LaunchArgs. () when off / unsupported / anything fails.
        from backend.providers import mcp_attach as _mcp_attach

        # attach_parts: the tree guard's switch for a tree nobody here vouched
        # for (providers/tree_guard; () for the person's own work), then the
        # MCP's own tokens.
        _guard_args, _mcp_args = _mcp_attach.attach_parts(
            _provider,
            title=self.Title,
            tmux_name=_ctx.session_name,
            workdir=_wt_path,
            base_branch=getattr(self, "BaseBranch", "") or "",
        )
        if _guard_args or _mcp_args:
            _ctx = _dataclasses.replace(
                _ctx,
                launch_args=tuple(_guard_args)
                + tuple(_mcp_args)
                + tuple(_ctx.launch_args),
            )
        # Whether the command set below really carries them: only once the
        # launcher is written / the provider built a command (a bare program
        # runs without any launch args).
        self._mcp_launch_attached = False
        if self.Provisioned:
            # Provisioned: launch via a wrapper script written into the
            # (now provisioned) workspace. The wrapper exports each
            # cache's env vars (e.g. TESTMON_ENV, so a warm testmon seed
            # stays valid for in-session commits) and seeds the ticket
            # prompt when one is set. The script is MindFlock-owned but
            # provider-NEUTRAL: provisioning.write_launcher asks the
            # provider that claims self.Program for its flag vocabulary,
            # so an ingested ticket on codex/aider/goose is launched the
            # way that CLI expects instead of with Claude's flags.
            try:
                from backend import workspace_setup as _ws
                from backend.session import provisioned as _provisioning

                _scs = getattr(self._git_worktree, "_provision_settings", None)
                _skip = _scs.skip_permissions if _scs is not None else True
                _cache_env = (
                    _ws.merged_cache_env(_scs.caches) if _scs is not None else None
                )
                # The resolved provider still gets to prepare the workspace for
                # its own launch (Claude installs its activity hooks and
                # pre-trusts the folder here; Codex installs its hooks.json).
                try:
                    _provider.install_activity_hooks(_wt_path, _ctx.session_name)
                except Exception:  # noqa: BLE001 — hooks are best-effort
                    pass
                launcher = _provisioning.write_launcher(
                    _wt_path,
                    self.Prompt,
                    program=self.Program or "claude",
                    skip_permissions=_skip,
                    cache_env=_cache_env,
                    launch_args=_ctx.launch_args,
                )
                self._tmux_session.launch_command = launcher
                self._mcp_launch_attached = bool(_mcp_args)
            except Exception as err:  # noqa: BLE001
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("failed to write workspace launcher: %v", err)
                _refuse_unguarded(self, _guard_args, err)
        else:
            # Plain / in-place session (no launcher). The provider
            # builds the launch command; a custom program runs bare.
            # ``cmd is None`` means "use the bare program".
            try:
                # Local-model routing: the flags join this session's launch args
                # and the env rides on the tmux session (ExtraEnv is applied to
                # the pane right after this returns). No-op when off.
                _local_env, _local_args = _ls.local_overlay(self.Program)
                if _local_args:
                    _ctx = _dataclasses.replace(
                        _ctx, launch_args=tuple(_local_args) + tuple(_ctx.launch_args)
                    )
                if _local_env:
                    self.ExtraEnv = {**(self.ExtraEnv or {}), **_local_env}
                _cmd = _provider.build_launch_command(_ctx)
                if _cmd is not None:
                    self._tmux_session.launch_command = _cmd
                    self._mcp_launch_attached = bool(_mcp_args)
                elif _guard_args:
                    raise RuntimeError("the CLI builds no launch command")
            except Exception as err:  # noqa: BLE001
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("failed to build launch command: %v", err)
                _refuse_unguarded(self, _guard_args, err)
        _mcp_attach.note_launch(_ctx.session_name, self._mcp_launch_attached)
        if resume:
            # The resume chain asks this script, before it starts a fresh
            # session, whether the CLI failed to start for a reason outside
            # the task (backend.providers.start_check). Named in the pane's
            # env; only the web server writes it (same optional import as
            # the launch wrapper in tmux.Start).
            try:
                from backend.providers import start_check as _start_check
                from backend.web.core import terminal as _terminal

                _check = _start_check.write(
                    _terminal._start_check_path(_ctx.session_name),
                    self.Program or _provider.name,
                )
                if _check:
                    self.ExtraEnv = {
                        **(self.ExtraEnv or {}),
                        _start_check.ENV: _ls.shell_path(_check),
                    }
            except Exception:  # noqa: BLE001 — the chain then asks nothing
                pass

    def _configure_peer_launch_command(self, resume: bool) -> None:
        """Set the launch command of a ``PeerShare`` session: the provider's
        command with the PEER-mode MCP, wrapped in ``sandbox_exec``.

        FAIL CLOSED, unlike the best-effort branches of
        :meth:`_configure_launch_command`: the launch command is cleared first
        and only set once the sandboxed command exists, and every failure
        raises — the caller must not start tmux, since a bare
        ``launch_command`` would run the bare (unsandboxed) program. Nothing of
        the host's per-session env (port block, auth-profile overlay) rides
        into the launch either.
        """
        from backend.peer import launch as _peer_launch
        from backend.providers import mcp_attach as _mcp_attach

        self._mcp_launch_attached = False
        self._peer_launch_cmd = ""
        self._tmux_session.launch_command = None
        self.ExtraEnv = {}
        try:
            cmd = _peer_launch.build_command(
                program=self.Program,
                share_id=self.PeerShare,
                session_name=self._tmux_session.sanitized_name,
                launch_args=tuple(getattr(self, "LaunchArgs", ()) or ()),
                resume=resume,
            )
        except Exception as err:  # noqa: BLE001
            raise RuntimeError(
                "shared-folder session not started: {}".format(_err_text(err))
            ) from err
        self._tmux_session.launch_command = cmd
        self._peer_launch_cmd = cmd
        self._mcp_launch_attached = True
        _mcp_attach.note_launch(self._tmux_session.sanitized_name, True)

    def _peer_guard_launch(self, resume: bool) -> None:
        """Right before ANY ``tmux start`` of this instance: a ``PeerShare``
        session must be about to run exactly the sandboxed command configured
        in this process — otherwise (re)build it, which raises when it can't.
        An ordinary session whose folder lies under the peer root is refused
        outright (a copy / reopen / adopt of a shared folder would otherwise
        run an unsandboxed agent there)."""
        if not getattr(self, "PeerShare", ""):
            try:
                wt = self._git_worktree.GetWorktreePath() if self._git_worktree else ""
            except Exception:  # noqa: BLE001
                wt = ""
            if wt and isinstance(wt, str):
                from backend.peer import paths as _peer_paths

                if _peer_paths.is_inside_peer_root(wt):
                    raise RuntimeError(
                        "refusing to start an unsandboxed session in a shared "
                        "(peer) folder"
                    )
            return
        cmd = getattr(self, "_peer_launch_cmd", "") or ""
        if not cmd or self._tmux_session.launch_command != cmd:
            self._configure_peer_launch_command(resume=resume)
        if not self._tmux_session.launch_command:
            raise RuntimeError("shared-folder session not started: no sandbox")
        self._tmux_session.extra_env = {}

    def _cleanup_partial(self) -> None:
        """Tear down resources created by a Start() that failed before completion.

        Mirrors :meth:`Kill` but without the ``_started`` guard, for the window
        where Start() raised mid-setup. Closes any tmux session and cleans up the
        git worktree / clone so a failed workspace provision does not leak a
        multi-hundred-MB clone or an orphaned worktree registration.
        """
        if self._tmux_session is not None:
            try:
                self._tmux_session.close()
            except Exception:  # noqa: BLE001
                pass
        if self._git_worktree is not None:
            self._git_worktree.Cleanup()

    def Kill(self) -> None:
        """Terminate the instance and clean up all resources (Go ``Kill``).

        Both the tmux session and git worktree are cleaned up even if one fails;
        errors are combined via :meth:`_combine_errors` and raised. A no-op if
        the instance was never started.
        """
        if not self._started:
            return

        errs: List[BaseException] = []

        # Clean up tmux session first (it is using the git worktree).
        if self._tmux_session is not None:
            err = self._tmux_session.close()
            if err is not None:
                errs.append(
                    RuntimeError(
                        "failed to close tmux session: {}".format(_err_text(err))
                    )
                )

        # Then clean up the git worktree.
        if self._git_worktree is not None:
            try:
                self._git_worktree.Cleanup()
            except Exception as err:  # noqa: BLE001
                errs.append(
                    RuntimeError(
                        "failed to cleanup git worktree: {}".format(_err_text(err))
                    )
                )

        _forget_tree_mark(self)

        combined = self._combine_errors(errs)
        if combined is not None:
            raise combined

    def _combine_errors(self, errs: List[BaseException]) -> Optional[BaseException]:
        """Combine multiple errors into one (Go ``combineErrors``).

        Returns None for an empty list, the single error for one, and a
        ``RuntimeError`` with the header ``"multiple cleanup errors occurred:"``
        followed by ``"\\n  - <err>"`` per error otherwise.
        """
        if len(errs) == 0:
            return None
        if len(errs) == 1:
            return errs[0]

        err_msg = "multiple cleanup errors occurred:"
        for err in errs:
            err_msg += "\n  - " + _err_text(err)
        return RuntimeError(err_msg)

    def Preview(self) -> str:
        """Return the current tmux pane content (Go ``Preview``).

        Returns an empty string if the instance is not started or is paused.
        """
        if not self._started or self.Status == Status.Paused:
            return ""
        content, err = self._tmux_session.capture_pane_content()
        if err is not None:
            raise RuntimeError(_err_text(err))
        return content

    def HasUpdated(self) -> Tuple[bool, bool]:
        """Return ``(updated, has_prompt)`` for the session (Go ``HasUpdated``).

        Returns ``(False, False)`` if not started.
        """
        if not self._started:
            return False, False
        return self._tmux_session.has_updated()

    def CheckAndHandleTrustPrompt(self) -> bool:
        """Dismiss the trust prompt for supported programs (Go ``CheckAndHandleTrustPrompt``).

        Returns False if not started, the tmux session is missing, or the
        program is not claude/aider (matched by suffix).
        """
        if not self._started or self._tmux_session is None:
            return False
        program = self.Program
        if not program.endswith(tmux.ProgramClaude) and not program.endswith(
            tmux.ProgramAider
        ):
            return False
        return self._tmux_session.check_and_handle_trust_prompt()

    def TapEnter(self) -> None:
        """Send Enter to the session if AutoYes is enabled (Go ``TapEnter``).

        Fire-and-forget: errors are logged, not raised.
        """
        if not self._started or not self.AutoYes:
            return
        err = self._tmux_session.tap_enter()
        if err is not None and log.ErrorLog is not None:
            log.ErrorLog.Printf("error tapping enter: %v", err)

    def Attach(self):
        """Attach to the live session (Go ``Attach``).

        Returns the detach channel/event from the tmux session. Raises if the
        instance has not been started.
        """
        if not self._started:
            raise RuntimeError("cannot attach instance that has not been started")
        ch, err = self._tmux_session.attach()
        if err is not None:
            raise RuntimeError(_err_text(err))
        return ch

    def GetGitWorktree(self) -> git.GitWorktree:
        """Return the git worktree (Go ``GetGitWorktree``).

        Raises if the instance has not been started.
        """
        if not self._started:
            raise RuntimeError(
                "cannot get git worktree for instance that has not been started"
            )
        return self._git_worktree

    def GetWorktreePath(self) -> str:
        """Return the worktree path, or "" if unavailable (Go ``GetWorktreePath``)."""
        if self._git_worktree is None:
            return ""
        return self._git_worktree.GetWorktreePath()

    def Started(self) -> bool:
        """Return whether :meth:`Start` has completed (Go ``Started``)."""
        return self._started

    def Paused(self) -> bool:
        """Return whether the status is ``Paused`` (Go ``Paused``)."""
        return self.Status == Status.Paused

    def Pause(self) -> None:
        """Stop the agent and keep the worktree and branch exactly as they are.

        Kills the tmux session (the PTY goes with it) and marks the instance
        ``Paused``. Nothing is committed and nothing is removed: a paused
        session is the same folder and the same branch with no agent in it,
        and :meth:`Resume` relaunches the agent there. The branch name is
        copied to the clipboard, as before.

        (The old scheme committed the dirty tree under the user's identity and
        removed the checkout; both lost work. Sessions paused that way still
        resume — see the legacy branch of :meth:`Resume`.)
        """
        if not self._started:
            raise RuntimeError("cannot pause instance that has not been started")
        if self.Status == Status.Paused:
            raise RuntimeError("instance is already paused")

        # Paused BEFORE the kill: an open terminal socket sees its tmux die and
        # reconnects at once, and the web relaunch path refuses a Paused
        # session — marked any later, that reconnect could revive the agent.
        self.SetStatus(Status.Paused)

        errs: List[BaseException] = []
        cerr = self._tmux_session.close()
        if cerr is not None:
            errs.append(
                RuntimeError("failed to close tmux session: {}".format(_err_text(cerr)))
            )
            if log.ErrorLog is not None:
                log.ErrorLog.Print(cerr)
            # The agent may be gone already (a tmux that died); pause anyway.

        _clipboard_write(self._git_worktree.GetBranchName())

        combined = self._combine_errors(errs)
        if combined is not None:
            if log.ErrorLog is not None:
                log.ErrorLog.Print(combined)
            raise combined

    def _worktree_present(self) -> bool:
        """Whether the paused session's checkout is still on disk and usable.

        True for a session paused under the current scheme (the worktree was
        kept) and for a clone-strategy workspace paused under the old one (its
        directory survived); False for an old-scheme pause, which removed the
        checkout. A stat error counts as absent: the legacy path's ``Setup``
        is the one that can report it properly.
        """
        try:
            return bool(self._git_worktree.IsValidWorktree())
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Print(err)
            return False

    def Resume(self) -> None:
        """Relaunch the agent in the paused session's worktree (Go ``Resume``).

        Raises if not started or not paused. With the worktree on disk (the
        current pause keeps it) the agent is simply started again there —
        reattaching the tmux session when one is still alive, else launching
        a new one; the worktree is never touched, and a failed launch leaves
        it alone.

        LEGACY: a session paused under the old scheme has no worktree (it was
        removed, with a ``[mindflock] … (paused)`` commit on the branch when
        the tree was dirty — that commit is the other fingerprint, but a clean
        tree left none, so the missing checkout is what decides). That path is
        kept as it was: refuse if the branch is checked out elsewhere, re-run
        ``Setup()`` (provisioned workspaces are re-provisioned), then reattach
        or restart tmux, cleaning the fresh worktree up if the launch fails.
        """
        if not self._started:
            raise RuntimeError("cannot resume instance that has not been started")
        if self.Status != Status.Paused:
            raise RuntimeError("can only resume paused instances")

        if self._worktree_present():
            # Current scheme: the checkout is right where the agent left it.
            self._relaunch_in_worktree()
            self.SetStatus(Status.Running)
            return

        # Legacy pause (worktree removed, branch kept): rebuild the checkout.
        # Check if branch is checked out.
        try:
            checked = self._git_worktree.IsBranchCheckedOut()
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Print(err)
            raise RuntimeError(
                "failed to check if branch is checked out: {}".format(err)
            ) from err
        if checked:
            raise RuntimeError(
                "cannot resume: branch is checked out, please switch to a "
                "different branch"
            )

        # Setup git worktree.
        try:
            self._git_worktree.Setup()
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Print(err)
            raise RuntimeError("failed to setup git worktree: {}".format(err)) from err

        # Restore existing tmux session if it exists, otherwise create new one.
        if self._tmux_session.does_session_exist():
            rerr = self._tmux_session.restore()
            if rerr is not None:
                if log.ErrorLog is not None:
                    log.ErrorLog.Print(rerr)
                # If restore fails, fall back to creating new session.
                self._start_tmux_or_cleanup()
        else:
            self._start_tmux_or_cleanup()

        self.SetStatus(Status.Running)

    def _relaunch_in_worktree(self) -> None:
        """Bring the stopped agent back in the worktree as it stands: reattach
        a tmux session that is still alive, else launch the provider's RESUME
        command so the conversation continues (the first-start command would
        re-send the seed prompt into a fresh agent). A failed launch never
        touches the worktree. Raises ``RuntimeError``."""
        if self._tmux_session.does_session_exist():
            rerr = self._tmux_session.restore()
            if rerr is not None:
                if log.ErrorLog is not None:
                    log.ErrorLog.Print(rerr)
                self._configure_launch_command(resume=True)
                self._start_tmux_or_cleanup(cleanup=False)
        else:
            self._configure_launch_command(resume=True)
            self._start_tmux_or_cleanup(cleanup=False)

    # --- Move ---------------------------------------------------------------
    def MoveWorkspace(self, dest: str) -> None:
        """Move this session's workspace folder to ``dest`` and carry on there.

        In order: check ``dest`` (:func:`CheckMoveDest`); stop the agent the
        way :meth:`Pause` does (``Paused`` first, then the tmux session); move
        the folder — ``git worktree move`` then ``git worktree repair`` from
        the main repo for a linked worktree, ``shutil.move`` then ``git
        worktree repair`` in the new place for a main clone (so its linked
        worktrees find it again) or a plain folder; re-point every path the
        instance keeps (``Path``, the worktree's repo and worktree paths); let
        the provider carry its per-directory state (``carry_workdir``); and,
        when the agent was running, relaunch it in the new folder through
        Resume's path (the provider's resume command). A paused session stays
        paused.

        Raises :class:`MoveError` (refused before anything was touched) or
        ``RuntimeError``. After any failure the paths name wherever the folder
        really is; an agent that could not be relaunched leaves the session
        ``Paused`` (Resume brings it back).
        """
        if not self._started or self._git_worktree is None:
            raise RuntimeError("cannot move instance that has not been started")
        if getattr(self, "PeerShare", ""):
            raise MoveError(
                "peer_share", "a shared folder's session moves with its peer link"
            )
        old = self._git_worktree.GetWorktreePath()
        new = CheckMoveDest(old, dest)
        if not os.path.isdir(old):
            raise RuntimeError("workspace not found: {}".format(old))
        main, linked = _git_layout(old)
        nested = [] if linked else _nested_worktrees(old)
        olds = _path_aliases(old)

        was_running = self.Status != Status.Paused
        if was_running:
            # Paused BEFORE the kill, as Pause does: a terminal socket that
            # reconnects must not revive the agent in a folder mid-move.
            self.SetStatus(Status.Paused)
            if self._tmux_session is not None:
                cerr = self._tmux_session.close()
                if cerr is not None and log.ErrorLog is not None:
                    log.ErrorLog.Print(cerr)

        errs: List[BaseException] = []
        try:
            repair_err = _move_folder(old, new, main, linked, nested)
            if repair_err is not None:
                errs.append(
                    RuntimeError(
                        "moved, but git worktree repair failed: {}".format(
                            _err_text(repair_err)
                        )
                    )
                )
        except Exception as err:  # noqa: BLE001
            errs.append(
                RuntimeError("failed to move workspace: {}".format(_err_text(err)))
            )
        # Wherever the folder really is now — a move that failed half-way
        # (a cross-device copy) leaves the original in place.
        moved = os.path.isdir(new) and not os.path.lexists(old)
        if moved:
            self._repoint_paths(olds, new)
            try:
                from backend import providers as _providers

                _providers.resolve(self.Program).carry_workdir(old, new)
            except Exception as err:  # noqa: BLE001 — history is best-effort
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("carry_workdir %s failed: %v", new, err)

        if was_running:
            try:
                self._relaunch_in_worktree()
                self.SetStatus(Status.Running)
            except Exception as err:  # noqa: BLE001
                errs.append(
                    RuntimeError(
                        "failed to relaunch the agent: {}".format(_err_text(err))
                    )
                )

        combined = self._combine_errors(errs)
        if combined is not None:
            if log.ErrorLog is not None:
                log.ErrorLog.Print(combined)
            raise combined

    # --- Move to a repo (General -> worktree) --------------------------------
    def MoveToRepo(self, repo_path: str, handoff: str = "") -> bool:
        """Put this session in a fresh worktree of ``repo_path`` and carry on there.

        For a session that started in the wrong place: a General session (no
        repo), a plain-folder in-place session, or a worktree session that has
        nothing of its own yet (no changes, no commits). In order: check the
        source and the repo (:func:`CheckMoveToRepo`, raises
        :class:`MoveError` before anything is touched); stop the agent the way
        :meth:`Pause` does; cut a new branch worktree off the repo's HEAD (the
        same ``NewGitWorktree`` a new session gets); then

          * when the provider can carry a conversation to another folder
            (``carries_conversation``), let it (``carry_workdir``) and relaunch
            with its RESUME command — the same conversation, now in the repo;
          * otherwise launch FRESH with ``handoff`` (a summary of the earlier
            chat the caller wrote) as the seed prompt ("" = no seed: the caller
            types it in through the prompt queue).

        The old folder is never deleted here: a General folder is left to
        :func:`backend.session.general.SweepGeneralFolders` (it keeps the
        files the agent saved there for the grace period), a plain folder is
        the person's, and an empty source worktree is removed with its branch
        (it had nothing in it). The session stops being General / in place.
        Returns True when the conversation was carried, False when it started
        fresh. Raises :class:`MoveError` (nothing touched) or ``RuntimeError``:
        a worktree that could not be made leaves the session ``Paused`` where
        it was; a relaunch that failed leaves it ``Paused`` in the new
        worktree (Resume brings it back there).
        """
        if not self._started or self._git_worktree is None:
            raise RuntimeError("cannot move instance that has not been started")
        repo = CheckMoveToRepo(self, repo_path)
        from backend import providers as _providers

        provider = _providers.resolve(self.Program)
        old_wt = self._git_worktree
        old = old_wt.GetWorktreePath()
        was_worktree = not self.InPlace and not self.Provisioned

        if self.Status != Status.Paused:
            self.SetStatus(Status.Paused)
        if self._tmux_session is not None and self._tmux_session.does_session_exist():
            cerr = self._tmux_session.close()
            if cerr is not None and log.ErrorLog is not None:
                log.ErrorLog.Print(cerr)

        base_branch = _current_branch_of(repo)
        try:
            new_wt, branch = git.NewGitWorktree(repo, self.Title)
            new_wt.Setup()
        except Exception as err:  # noqa: BLE001
            raise RuntimeError(
                "failed to create a worktree in {}: {}".format(repo, _err_text(err))
            ) from err
        new = new_wt.GetWorktreePath()

        carried = False
        if provider.carries_conversation():
            try:
                provider.carry_workdir(old, new)
                carried = True
            except Exception as err:  # noqa: BLE001 — falls back to the summary
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("carry_workdir %s failed: %v", new, err)

        self._git_worktree = new_wt
        self.Path = new_wt.GetRepoPath()
        self.Branch = branch
        self.BaseBranch = base_branch
        self.InPlace = False
        self.General = False
        self.Provisioned = False
        self._diff_stats = None

        if was_worktree:
            # Checked empty by CheckMoveToRepo: nothing in it to lose.
            try:
                old_wt.Cleanup()
            except Exception as err:  # noqa: BLE001
                if log.ErrorLog is not None:
                    log.ErrorLog.Printf("removing the old worktree %s: %v", old, err)

        if self._tmux_session is None:
            self._tmux_session = tmux.NewTmuxSession(self.Title, self.Program)
        if carried:
            # The first prompt was sent long ago: never again.
            self.Prompt = ""
            self._configure_launch_command(resume=True)
        else:
            self.Prompt = handoff or ""
            self._configure_launch_command(resume=False)
            self.Prompt = ""
        self._start_tmux_or_cleanup(cleanup=False)
        self.SetStatus(Status.Running)
        return carried

    def _repoint_paths(self, olds, new: str) -> bool:
        """Re-point every path this instance keeps that is (or lies under) one
        of ``olds`` at ``new``. True when anything changed."""
        changed = False
        rebased = _rebase_path(self.Path, olds, new)
        if rebased != self.Path:
            self.Path = rebased
            changed = True
        wt = self._git_worktree
        if wt is not None:
            for attr in ("repoPath", "worktreePath"):
                cur = getattr(wt, attr, "") or ""
                rebased = _rebase_path(cur, olds, new)
                if rebased != cur:
                    setattr(wt, attr, rebased)
                    changed = True
        return changed

    def _start_tmux_or_cleanup(self, cleanup: bool = True) -> None:
        """Start a new tmux session; with ``cleanup`` (the legacy resume, whose
        worktree was just rebuilt) remove the worktree again on failure.

        Helper for :meth:`Resume`'s start paths (which are identical in Go).
        Raises ``"failed to start new session: ..."`` chaining any cleanup error.
        ``cleanup=False`` is the current resume: the worktree holds the user's
        work and a launch that failed is no reason to lose it.
        """
        if self.ExtraEnv:
            self._tmux_session.extra_env = dict(self.ExtraEnv)
        # A PeerShare session resumed (or loaded from storage, which has no
        # configured command) must still launch sandboxed — or raise here.
        self._peer_guard_launch(resume=True)
        start_err = self._tmux_session.start(self._git_worktree.GetWorktreePath())
        if start_err is None:
            # A new agent process: it has the MindFlock tools only when the
            # command it reran was configured with them in this process.
            from backend.providers import mcp_attach as _mcp_attach

            _mcp_attach.note_launch(
                getattr(self._tmux_session, "sanitized_name", "") or "",
                self._mcp_launch_attached,
            )
        if start_err is not None:
            if log.ErrorLog is not None:
                log.ErrorLog.Print(start_err)
            try:
                if cleanup:
                    self._git_worktree.Cleanup()
            except Exception as cleanup_err:  # noqa: BLE001
                start_err = Exception(
                    "{} (cleanup error: {})".format(
                        _err_text(start_err), _err_text(cleanup_err)
                    )
                )
                if log.ErrorLog is not None:
                    log.ErrorLog.Print(start_err)
            raise RuntimeError(
                "failed to start new session: {}".format(_err_text(start_err))
            )

    # --- Prompt / keys ------------------------------------------------------
    def SendPrompt(self, prompt: str) -> None:
        """Send a prompt then Enter to the session (Go ``SendPrompt``)."""
        if not self._started:
            raise RuntimeError("instance not started")
        if self._tmux_session is None:
            raise RuntimeError("tmux session not initialized")
        err = self._tmux_session.send_keys(prompt)
        if err is not None:
            raise RuntimeError(
                "error sending keys to tmux session: {}".format(_err_text(err))
            )

        # Brief pause to prevent carriage return from being interpreted as
        # newline.
        time.sleep(0.1)
        err = self._tmux_session.tap_enter()
        if err is not None:
            raise RuntimeError("error tapping enter: {}".format(_err_text(err)))

    def SendKeys(self, keys: str) -> None:
        """Send raw keys to the session (Go ``SendKeys``).

        Raises if not started or paused. Unlike :meth:`SendPrompt`, does not add
        Enter or sleep.
        """
        if not self._started or self.Status == Status.Paused:
            raise RuntimeError(
                "cannot send keys to instance that has not been started or is paused"
            )
        err = self._tmux_session.send_keys(keys)
        if err is not None:
            raise RuntimeError(_err_text(err))

    # snake_case aliases
    has_updated = HasUpdated
    check_and_handle_trust_prompt = CheckAndHandleTrustPrompt
    tap_enter = TapEnter
    send_keys = SendKeys


# ---------------------------------------------------------------------------
# Constructors
# ---------------------------------------------------------------------------
def _provider_default_launch_args(program: str) -> tuple[str, ...]:
    """Default launch flags for the provider that runs ``program`` — read from
    ``coding_cli.default_launch_args`` (a provider-name -> flags-string map).

    Launch flags are provider-specific (no flag is common to every CLI), so the
    default is looked up by the resolved provider's name: a default set for
    claude never leaks onto a codex session. The flags string is split into argv
    tokens with shell rules and validated with the same guard as per-session /
    provider args. Best-effort: any failure (no settings, malformed flags) yields
    no defaults so session creation never breaks."""
    try:
        import shlex

        from backend import providers as _providers
        from backend.config.settings import load_settings
        from backend.providers.config import validate_launch_args

        provider = _providers.resolve(program).name
        raw = load_settings().coding_cli.launch_args_for(provider).strip()
        if not raw:
            return ()
        return validate_launch_args(shlex.split(raw))
    except Exception:  # noqa: BLE001 — a bad default must not break creation
        return ()


def provider_default_launch_args(program: str) -> tuple[str, ...]:
    """Public reader for the global default launch flags of ``program``'s CLI.

    A caller that passes ``InstanceOptions.launch_args`` EXPLICITLY opts out of
    the inherit-the-defaults path below, so anything adding per-session flags of
    its own (the intake force-starts and their per-start effort) has to fold the
    defaults back in itself — or a session started with an effort would silently
    lose the user's configured flags. Thin wrapper on purpose: the private name
    stays the one :func:`new_instance` calls, so tests that patch it still bite.
    """
    return _provider_default_launch_args(program)


def _flag_groups(args) -> list:
    """Split an argv into flag groups: each ``-``-prefixed token together with
    the non-flag tokens that follow it (its value(s)); leading positionals form
    a group of their own."""
    groups: list = []
    for a in args or ():
        if not groups or str(a).startswith("-"):
            groups.append([a])
        else:
            groups[-1].append(a)
    return [tuple(g) for g in groups]


#: How much of the create prompt ``Task`` keeps (the UI shows its first line).
TASK_MAX_CHARS = 2000


def _task_text(prompt: str) -> str:
    """The create prompt as the session's ``Task``: trimmed, capped."""
    return (prompt or "").strip()[:TASK_MAX_CHARS]


def _merge_launch_args(*groups) -> tuple[str, ...]:
    """Concatenate arg groups, dropping a repeated FLAG GROUP (a flag together
    with its value) while preserving first-seen order — so a flag set both
    globally and per-session appears exactly once.

    De-duplicating per TOKEN tore flag/value pairs apart: defaults
    ``--model sonnet`` plus ``--model opus`` became ``--model sonnet opus`` (a
    stray positional, claude's prompt slot), and ``--model opus`` plus
    ``--fallback-model opus`` lost the second value so the CLI refused to
    start. Whole groups only: a re-set flag with a DIFFERENT value is kept,
    later, so the CLI's last-flag-wins rule applies."""
    seen: set = set()
    out: list = []
    for group in groups:
        for fg in _flag_groups(group):
            if fg not in seen:
                seen.add(fg)
                out.extend(fg)
    return tuple(out)


#: Public alias — same group-de-duplicating concatenation, for callers assembling
#: per-session launch args before :func:`new_instance` sees them.
merge_launch_args = _merge_launch_args


def new_instance(opts: InstanceOptions) -> Instance:
    """Create a new (unstarted) :class:`Instance` (Go ``NewInstance``).

    Captures the current time for ``CreatedAt``/``UpdatedAt``, resolves the path
    to absolute, sets ``Status=Ready`` and ``AutoYes=False`` (opts.AutoYes is
    intentionally ignored, matching Go), and stores ``opts.Branch`` as the
    selected branch.
    """
    t = _datetime.datetime.now().astimezone()

    try:
        abs_path = os.path.abspath(opts.path)
    except (OSError, ValueError) as err:
        raise RuntimeError("failed to get absolute path: {}".format(err)) from err

    # Peer links: no session may be created on a path under the peer root
    # unless it IS that share's sandboxed session, on exactly its folder,
    # in place. Every creator (HTTP, MCP spawn, tickets, copies, reopen, team
    # runs, the pipeline) comes through here, so this is the guard that holds
    # when a route-level check is missed.
    _check_peer_path(abs_path, getattr(opts, "peer_share", "") or "", opts)

    inst = Instance()
    inst.Title = opts.title
    inst.Status = Status.Ready
    inst.Path = abs_path
    inst.Program = opts.program
    inst.Height = 0
    inst.Width = 0
    inst.CreatedAt = t
    inst.UpdatedAt = t
    inst.AutoYes = False
    # None = caller didn't specify -> inherit the global default launch flags;
    # an explicit list/tuple (even empty) is used verbatim so a per-session
    # toggle-off is honored and the global default is NOT re-applied.
    _la = getattr(opts, "launch_args", None)
    if _la is None:
        inst.LaunchArgs = _merge_launch_args(
            _provider_default_launch_args(opts.program)
        )
    else:
        inst.LaunchArgs = _merge_launch_args(tuple(_la))
    inst._selected_branch = opts.branch
    inst.Provisioned = opts.provisioned
    inst.WorkspaceStrategy = opts.workspace_strategy or "worktree"
    inst._new_branch = opts.new_branch
    inst.Prompt = opts.prompt
    inst.Task = _task_text(opts.prompt)
    inst._workspace_path = opts.workspace_path
    inst._provision_repo = opts.provision_repo
    inst._provision_repo_url = opts.provision_repo_url
    inst.InPlace = opts.in_place
    inst.ProfileId = getattr(opts, "profile_id", "") or ""
    inst.ProfileModel = getattr(opts, "profile_model", "") or ""
    inst._base_ref = getattr(opts, "base_ref", "") or ""
    inst._base_branch_override = (
        (getattr(opts, "base_branch", "") or "")
        if (inst._base_ref or inst.Provisioned)
        else ""
    )
    inst._carry_ref = (getattr(opts, "carry_ref", "") or "") if inst._base_ref else ""
    inst.Parent = getattr(opts, "parent", "") or ""
    inst.Spawned = bool(getattr(opts, "spawned", False))
    inst.Playbook = getattr(opts, "playbook", "") or ""
    inst.PeerShare = getattr(opts, "peer_share", "") or ""
    inst.LineageId = (
        clean_lineage_id(getattr(opts, "lineage_id", "")) or new_lineage_id()
    )
    inst.Moved = clean_moved(getattr(opts, "moved", None))
    # A General session always runs in place, never provisioned.
    inst.General = bool(getattr(opts, "general", False)) and not inst.PeerShare
    if inst.General:
        inst.InPlace = True
        inst.Provisioned = False
        inst._selected_branch = ""
        inst._base_ref = ""
        inst._base_branch_override = ""
        inst._carry_ref = ""
    return inst


def _check_peer_path(abs_path: str, peer_share: str, opts) -> None:
    """Raise ``RuntimeError`` unless ``abs_path`` is fine for this session:
    outside the peer root for an ordinary session; exactly the share's
    ``work`` folder (in place, not provisioned) for a ``peer_share`` one."""
    from backend.peer import paths as _peer_paths

    if not peer_share:
        if _peer_paths.is_inside_peer_root(abs_path):
            raise RuntimeError(
                "refusing to create a session inside the peer-link folder "
                "(shared folders only run sandboxed, via their peer link)"
            )
        return
    try:
        work = _peer_paths.share_paths(peer_share)["work"]
    except ValueError as err:
        raise RuntimeError("bad peer share id") from err
    if os.path.realpath(abs_path) != os.path.realpath(work):
        raise RuntimeError("a shared-folder session must run in its share's folder")
    if not getattr(opts, "in_place", False) or getattr(opts, "provisioned", False):
        raise RuntimeError("a shared-folder session runs in place")


class _InPlaceWorktree(git.GitWorktree):
    """Run a session directly inside an existing repo — NO worktree, NO new branch.

    ``repoPath == worktreePath ==`` the user's folder. Git operations (diff,
    commit, push, dirty-check) work natively. ``Setup`` just records the current
    branch + a diff base (HEAD at session start); ``Remove`` / ``Prune`` /
    ``Cleanup`` are no-ops so the user's original repo is NEVER deleted, and the
    directory survives Pause. Multiple sessions can target the same folder.
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._detect()

    def _detect(self) -> None:
        d = self.worktreePath
        try:
            argv, env = gitutil.guarded(
                ["git", "-C", d, "rev-parse", "--abbrev-ref", "HEAD"]
            )
            r = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=_GIT_PROBE_TIMEOUT_SECONDS,
                env=env,
            )
            if r.returncode == 0 and r.stdout.strip():
                self.branchName = r.stdout.strip()
        except Exception:  # noqa: BLE001
            pass
        if not self.baseCommitSHA:
            try:
                argv, env = gitutil.guarded(["git", "-C", d, "rev-parse", "HEAD"])
                r = subprocess.run(
                    argv,
                    capture_output=True,
                    text=True,
                    timeout=_GIT_PROBE_TIMEOUT_SECONDS,
                    env=env,
                )
                if r.returncode == 0 and r.stdout.strip():
                    self.baseCommitSHA = r.stdout.strip()
            except Exception:  # noqa: BLE001
                pass

    def Setup(self) -> None:  # noqa: N802
        if not os.path.isdir(self.worktreePath):
            raise RuntimeError("in-place repo no longer exists: " + self.worktreePath)
        self._detect()

    def Remove(self) -> None:  # noqa: N802
        return None

    def Prune(self) -> None:  # noqa: N802
        return None

    def Cleanup(self) -> None:  # noqa: N802
        # Never delete the user's real repository.
        return None

    def IsBranchCheckedOut(self) -> bool:  # noqa: N802
        return False

    def keeps_dir_across_pause(self) -> bool:
        return True


class _GeneralWorktree(_InPlaceWorktree):
    """A General session's folder (backend.session.general): in place, never
    deleted by the session, and recreated EMPTY by ``Setup`` when it is gone
    (removed by hand, or swept while the session was closed and then
    reopened) — a General session has no repo to lose, so a missing folder
    is no reason to refuse to start."""

    def Setup(self) -> None:  # noqa: N802
        if not os.path.isdir(self.worktreePath):
            try:
                os.makedirs(self.worktreePath, mode=0o700, exist_ok=True)
            except OSError as err:
                raise RuntimeError(
                    "cannot recreate the General folder {}: {}".format(
                        self.worktreePath, err
                    )
                ) from err
        self._detect()


def _worktree_from_data(data: InstanceData):
    """Rebuild the git worktree for a persisted instance.

    For provisioned instances, reconstructs the matching provisioned worktree
    subclass (so Resume re-provisions the workspace); otherwise a plain
    ``GitWorktree``. Falls back to a plain worktree if provisioning config is
    no longer available.
    """
    fields = dict(
        repoPath=data.worktree.repo_path,
        worktreePath=data.worktree.worktree_path,
        sessionName=data.worktree.session_name,
        branchName=data.worktree.branch_name,
        baseCommitSHA=data.worktree.base_commit_sha,
        isExistingBranch=data.worktree.is_existing_branch,
    )
    if data.in_place and getattr(data, "general", False):
        return _GeneralWorktree(**fields)
    if data.in_place:
        # MUST reconstruct the no-op subclass — a plain GitWorktree here would
        # let Kill/Cleanup delete the user's real repo.
        return _InPlaceWorktree(**fields)
    if data.provisioned:
        try:
            from backend.session import provisioned as _prov

            # Reconstruct the matching subclass even if settings are missing
            # (config moved): clone strategy in particular MUST keep its
            # clone-safe Remove/Prune/IsBranchCheckedOut overrides, or Resume of
            # a healthy session would wrongly trip the "branch already checked
            # out" guard. Setup() tolerates settings=None by skipping
            # provisioning. settings_for_workspace picks the configured repo's
            # settings when this workspace belongs to it, else local-repo
            # settings (universal flow).
            settings = _prov.settings_for_workspace(data.worktree.repo_path)
            if (data.workspace_strategy or "worktree") == "clone":
                return _prov.ProvisionedCloneWorktree(settings=settings, **fields)
            return _prov.ProvisionedWorktree(settings=settings, **fields)
        except Exception as err:  # noqa: BLE001
            if log.ErrorLog is not None:
                log.ErrorLog.Printf("failed to rebuild provisioned worktree: %v", err)
    return git.NewGitWorktreeFromStorage(
        data.worktree.repo_path,
        data.worktree.worktree_path,
        data.worktree.session_name,
        data.worktree.branch_name,
        data.worktree.base_commit_sha,
        data.worktree.is_existing_branch,
    )


def from_instance_data(data: InstanceData, attach: bool = True) -> Instance:
    """Reconstruct an :class:`Instance` from serialized data (Go ``FromInstanceData``).

    Builds the git worktree from the stored worktree fields and the diff stats
    from the stored diff fields. If the instance is paused, marks it started and
    creates (without starting) a tmux session; otherwise restores the running
    session via ``Start(False)``.

    ``attach=False`` reconstructs a *running* instance without re-attaching its
    tmux session (no server-side PTY is opened): it is marked started with a
    tmux-session object but no live attach. Used to surface sessions created by
    another process (e.g. MindFlock) in the web UI — the worktree (for diff) and
    the tmux name (for the terminal websocket, which attaches on its own) are
    all the UI needs.
    """
    inst = Instance()
    inst.Title = data.title
    inst.Path = data.path
    inst.Branch = data.branch
    inst.Status = data.status
    inst.Height = data.height
    inst.Width = data.width
    inst.CreatedAt = data.created_at
    inst.UpdatedAt = data.updated_at
    inst.Program = data.program
    inst.LaunchArgs = tuple(data.launch_args or ())
    inst.AutoYes = data.auto_yes
    inst.Provisioned = data.provisioned
    inst.WorkspaceStrategy = data.workspace_strategy or "worktree"
    inst.InPlace = data.in_place
    inst.BaseBranch = data.base_branch or ""
    inst.ProfileId = data.profile_id or ""
    inst.ProfileModel = data.profile_model or ""
    inst.Parent = data.parent or ""
    inst.Spawned = bool(data.spawned)
    inst.Playbook = data.playbook or ""
    inst.PeerShare = getattr(data, "peer_share", "") or ""
    inst.Task = getattr(data, "task", "") or ""
    inst.General = bool(getattr(data, "general", False))
    inst.LineageId = clean_lineage_id(
        getattr(data, "lineage_id", "")
    ) or _derived_lineage_id(data.title, data.created_at)
    inst.Moved = clean_moved(getattr(data, "moved", None))
    inst._git_worktree = _worktree_from_data(data)
    inst._diff_stats = git.DiffStats(
        added=data.diff_stats.added,
        removed=data.diff_stats.removed,
        content=data.diff_stats.content,
    )

    if inst.Paused() or not attach:
        inst._started = True
        inst._tmux_session = tmux.NewTmuxSession(inst.Title, inst.Program)
    else:
        inst.Start(False)

    return inst


# ---------------------------------------------------------------------------
# Moving a workspace (no Go original)
# ---------------------------------------------------------------------------
class MoveError(RuntimeError):
    """A move refused before anything was touched. ``code`` is what the web
    route answers with: ``bad_dest``, ``exists``, ``unknown_session``,
    ``bad_source`` or ``peer_share``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def MoveWorkspace(instances, title: str, dest: str, save=None):
    """The engine's move (Go style: returns the error, never raises).

    Moves ``instances[title]``'s workspace to ``dest`` (:meth:`Instance.
    MoveWorkspace`), re-points the paths of every OTHER instance that kept the
    old folder too (window copies sharing it in place, worktrees cut from a
    main clone that moved), then persists through ``save`` (the engine's
    ``save``) — also after a failure, so state.json names wherever the folder
    really is. Returns ``None`` or the error (a :class:`MoveError` for a
    refusal, ``unknown_session`` for an unknown title).
    """
    inst = (instances or {}).get(title)
    if inst is None:
        return MoveError("unknown_session", "instance not found: {}".format(title))
    old = inst.GetWorktreePath()
    olds = _path_aliases(old) if old else ()
    errs: List[BaseException] = []
    try:
        inst.MoveWorkspace(dest)
    except MoveError as err:
        return err
    except Exception as err:  # noqa: BLE001
        errs.append(err)
    new = inst.GetWorktreePath()
    if olds and new != old:
        for other in list(instances.values()):
            if other is not inst and hasattr(other, "_repoint_paths"):
                other._repoint_paths(olds, new)
    if save is not None:
        try:
            save()
        except Exception as err:  # noqa: BLE001
            errs.append(RuntimeError("failed to save state: {}".format(_err_text(err))))
    return inst._combine_errors(errs)


def CheckMoveToRepo(inst, repo_path: str) -> str:
    """The repo root ``inst`` may move into (:meth:`Instance.MoveToRepo`), or
    a :class:`MoveError`: ``peer_share`` for a shared folder's session,
    ``bad_source`` for a provisioned one or a worktree with work of its own
    (changes or commits — move those by shipping them, not by dropping them),
    ``bad_dest`` for an empty / relative path or one that is not a git repo
    with a commit, or that is the folder the session already works in."""
    if getattr(inst, "PeerShare", ""):
        raise MoveError(
            "peer_share", "a shared folder's session moves with its peer link"
        )
    if getattr(inst, "Provisioned", False):
        raise MoveError("bad_source", "a provisioned workspace cannot change repos")
    repo = os.path.expanduser((repo_path if isinstance(repo_path, str) else "").strip())
    if not repo:
        raise MoveError("bad_dest", "pick a repository to move to")
    if not os.path.isabs(repo):
        raise MoveError("bad_dest", "the repository must be an absolute path")
    if not os.path.isdir(repo):
        raise MoveError("bad_dest", "no such folder: {}".format(repo))
    try:
        top = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--show-toplevel"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
        head = subprocess.run(
            ["git", "-C", repo, "rev-parse", "--verify", "--quiet", "HEAD"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
    except Exception as err:  # noqa: BLE001
        raise MoveError("bad_dest", "could not read {}: {}".format(repo, err)) from err
    if top.returncode != 0 or not top.stdout.strip():
        raise MoveError("bad_dest", "{} is not a git repository".format(repo))
    if head.returncode != 0:
        raise MoveError("bad_dest", "{} has no commits yet".format(repo))
    root = top.stdout.strip()
    wt = getattr(inst, "_git_worktree", None)
    cur = wt.GetWorktreePath() if wt is not None else ""
    if not getattr(inst, "InPlace", False):
        # A worktree session: only one with nothing of its own may move (its
        # worktree and branch are removed afterwards).
        if cur and os.path.realpath(wt.GetRepoPath()) == os.path.realpath(root):
            raise MoveError("bad_dest", "the session already works in this repository")
        if cur and _worktree_has_work(cur, wt.GetBaseCommitSHA()):
            raise MoveError(
                "bad_source",
                "the session has changes or commits of its own in its worktree — "
                "ship or discard them first, or start a new session in the repo",
            )
    elif cur and os.path.realpath(cur) == os.path.realpath(root):
        raise MoveError("bad_dest", "the session already works in this folder")
    return root


def _worktree_has_work(path: str, base_sha: str) -> bool:
    """Whether the worktree at ``path`` has uncommitted changes, untracked
    files, or commits past ``base_sha``. An unreadable worktree counts as
    having work (never remove what we could not look at)."""
    try:
        st = subprocess.run(
            ["git", "-C", path, "status", "--porcelain"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
        if st.returncode != 0 or st.stdout.strip():
            return True
        if not base_sha:
            return True
        ahead = subprocess.run(
            ["git", "-C", path, "rev-list", "--count", base_sha + "..HEAD"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
        return ahead.returncode != 0 or ahead.stdout.strip() != "0"
    except Exception:  # noqa: BLE001
        return True


def MoveToRepo(instances, title: str, repo_path: str, handoff: str = "", save=None):
    """The engine's move-to-repo (Go style: returns ``(carried, err)``).

    Runs :meth:`Instance.MoveToRepo` on ``instances[title]`` and persists
    through ``save`` — also after a failure, so state.json names wherever the
    session really is. ``err`` is None, a :class:`MoveError` (refused before
    anything was touched; ``unknown_session`` for an unknown title) or the
    error that stopped it."""
    inst = (instances or {}).get(title)
    if inst is None:
        return False, MoveError(
            "unknown_session", "instance not found: {}".format(title)
        )
    carried = False
    errs: List[BaseException] = []
    try:
        carried = inst.MoveToRepo(repo_path, handoff)
    except MoveError as err:
        return False, err
    except Exception as err:  # noqa: BLE001
        errs.append(err)
    if save is not None:
        try:
            save()
        except Exception as err:  # noqa: BLE001
            errs.append(RuntimeError("failed to save state: {}".format(_err_text(err))))
    return carried, inst._combine_errors(errs)


def CheckMoveDest(old: str, dest: str) -> str:
    """The normalized new folder for a workspace at ``old``, or a
    :class:`MoveError`: ``bad_dest`` for an empty / relative path, one inside
    the current workspace, one whose parent folder does not exist, or one in
    the peer-link folder; ``exists`` when something is already there. A
    leading ``~`` is expanded."""
    dest = (dest if isinstance(dest, str) else "").strip()
    if not dest:
        raise MoveError("bad_dest", "a destination folder is required")
    dest = os.path.expanduser(dest)
    if not os.path.isabs(dest):
        raise MoveError("bad_dest", "the destination must be an absolute path")
    new = os.path.normpath(dest)
    parent = os.path.dirname(new)
    real_new = os.path.join(os.path.realpath(parent), os.path.basename(new))
    for base in _path_aliases(old):
        for cand in (new, real_new):
            if cand == base or cand.startswith(base.rstrip(os.sep) + os.sep):
                raise MoveError(
                    "bad_dest", "the destination is inside the current workspace"
                )
    if os.path.lexists(new):
        raise MoveError("exists", "something already exists at {}".format(new))
    if not os.path.isdir(parent):
        raise MoveError(
            "bad_dest", "the parent folder {} does not exist".format(parent)
        )
    from backend.peer import paths as _peer_paths

    if _peer_paths.is_inside_peer_root(new):
        raise MoveError("bad_dest", "the peer-link folder is not a place for sessions")
    return new


def _path_aliases(path: str) -> tuple:
    """``path`` normalized, plus its realpath when that differs."""
    if not path:
        return ()
    norm = os.path.normpath(path)
    real = os.path.realpath(path)
    return (norm,) if real == norm else (norm, real)


def _rebase_path(path: str, olds, new: str) -> str:
    """``path`` with a leading ``olds`` folder swapped for ``new`` (unchanged
    when it is not that folder or under it)."""
    if not path:
        return path
    norm = os.path.normpath(path)
    for base in olds:
        if norm == base:
            return new
        if norm.startswith(base.rstrip(os.sep) + os.sep):
            return new + norm[len(base) :]
    return path


def _git_out(folder: str, *args: str) -> Tuple[int, str]:
    """``git -C <folder> <args>`` → ``(returncode, stdout+stderr)``."""
    r = subprocess.run(
        _gitutil.pin_argv(["git", "-C", folder, *args]),
        env=_gitutil.safe_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=_GIT_PROBE_TIMEOUT_SECONDS,
    )
    return r.returncode, (r.stdout or "").strip()


def _git_layout(folder: str) -> Tuple[str, bool]:
    """``(main repo root, is_linked_worktree)`` for ``folder``; ``("", False)``
    for a plain (non-git) folder. Raises :class:`MoveError` (``bad_source``)
    for a folder that is not the top of its own repository — moving it would
    carry tracked files out of their repo."""
    code, out = _git_out(
        folder,
        "rev-parse",
        "--path-format=absolute",
        "--show-toplevel",
        "--git-dir",
        "--git-common-dir",
    )
    lines = out.splitlines() if code == 0 else []
    if len(lines) < 3:
        return "", False
    top, git_dir, common = lines[:3]
    if os.path.realpath(top) != os.path.realpath(folder):
        raise MoveError(
            "bad_source",
            "{} is a folder inside the repository at {} — move the repository "
            "instead".format(folder, top),
        )
    if os.path.realpath(git_dir) == os.path.realpath(common):
        return top, False
    if os.path.basename(common.rstrip(os.sep)) == ".git":
        return os.path.dirname(common.rstrip(os.sep)), True
    return common, True  # a bare repo's worktree


def _nested_worktrees(folder: str) -> List[str]:
    """The linked worktrees of the repo at ``folder`` that live INSIDE it
    (they move with it, so ``git worktree repair`` needs their new paths)."""
    code, out = _git_out(folder, "worktree", "list", "--porcelain")
    if code != 0:
        return []
    olds = _path_aliases(folder)
    found = []
    for line in out.splitlines():
        if not line.startswith("worktree "):
            continue
        path = os.path.normpath(line[len("worktree ") :])
        if path in olds:
            continue
        if any(path.startswith(b.rstrip(os.sep) + os.sep) for b in olds):
            found.append(path)
    return found


def _move_folder(
    old: str, new: str, main: str, linked: bool, nested: List[str]
) -> Optional[BaseException]:
    """Move the folder and repair git's links. Raises when the folder did not
    move; returns the repair's error (or None) once it has."""
    if linked:
        code, out = _git_out(main, "worktree", "move", old, new)
        if code != 0:
            if "cross-device" not in out.lower() or os.path.lexists(new):
                raise RuntimeError("git worktree move: {}".format(out))
            # git renames; across filesystems move it by hand, then tell git
            # where the worktree went.
            shutil.move(old, new)
            code, out = _git_out(main, "worktree", "repair", new)
        else:
            code, out = _git_out(main, "worktree", "repair")
        return RuntimeError(out) if code != 0 else None
    shutil.move(old, new)
    if not main:
        return None  # a plain folder: nothing points at it
    moved_nested = [_rebase_path(p, _path_aliases(old), new) for p in nested]
    code, out = _git_out(new, "worktree", "repair", *moved_nested)
    return RuntimeError(out) if code != 0 else None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _forget_tree_mark(inst) -> None:
    """The session is gone for good (tmux and worktree): its title stops
    meaning "someone else's code" (a new session of that name is the
    person's), its launch decision goes, and only the marked commits stay
    (:func:`backend.web.core.setup_trust.session_gone`). Never raises."""
    try:
        from backend.providers import tree_guard as _tg

        if inst._tmux_session is not None:
            _tg.forget(inst._tmux_session.sanitized_name)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import setup_trust as _trust
    except Exception:  # noqa: BLE001 — engine-only install: nothing marks trees
        return
    _trust.session_gone(getattr(inst, "Title", "") or "")


def _refuse_unguarded(inst, guard_args, err) -> None:
    """A launch that was to carry the tree guard's switch (a tree nobody here
    vouched for, :mod:`backend.providers.tree_guard`) and whose command
    couldn't be built: the start fails with a plain sentence. Falling back to
    the bare program would run the CLI with the tree's configuration on."""
    if not guard_args:
        return
    try:
        inst._tmux_session.launch_command = None
        from backend.providers import tree_guard as _tg

        _tg._write(inst._tmux_session.sanitized_name, _tg.FAILED)
    except Exception:  # noqa: BLE001
        pass
    raise RuntimeError(
        "MindFlock didn't start this agent: this folder holds code nobody here "
        "vouched for, and its launch couldn't be built with the folder's "
        "configuration switched off ({})".format(_err_text(err))
    ) from err


def _launch_git_repo(inst, workdir: str) -> bool:
    """The launch context's ``git_repo``: False for a General session, and
    for an in-place one whose folder has no ``.git`` on its way up; True for
    every worktree / provisioned session. A filesystem look, never a git
    call."""
    if getattr(inst, "General", False):
        return False
    if not getattr(inst, "InPlace", False) or not workdir:
        return True
    d = os.path.abspath(workdir)
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return True
        parent = os.path.dirname(d)
        if parent == d:
            return False
        d = parent


def _current_branch_of(repo_path: str) -> str:
    """Branch currently checked out at ``repo_path`` ("" if detached/error)."""
    try:
        r = subprocess.run(
            ["git", "-C", repo_path, "symbolic-ref", "--quiet", "--short", "HEAD"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


def _is_local_branch(repo_path: str, name: str) -> bool:
    """Whether ``name`` is a local branch (``refs/heads/<name>``) of the repo at
    ``repo_path``. False for an empty name, a commit sha, a tag or any error."""
    if not name or name.startswith("-"):
        return False
    try:
        r = subprocess.run(
            [
                "git",
                "-C",
                repo_path,
                "show-ref",
                "--verify",
                "--quiet",
                "refs/heads/{}".format(name),
            ],
            env=_gitutil.safe_env(),
            capture_output=True,
            timeout=_GIT_PROBE_TIMEOUT_SECONDS,
        )
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def _clipboard_write(text: str) -> None:
    """Equivalent of Go's ``clipboard.WriteAll``: best-effort, errors ignored."""
    try:
        pyperclip.copy(text)
    except Exception:  # noqa: BLE001
        pass


# Go-name aliases.
NewInstance = new_instance
FromInstanceData = from_instance_data
