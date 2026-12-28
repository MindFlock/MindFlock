"""tmux plumbing for a session's two panes: the agent CLI and the shell.

Naming (:func:`_shell_tmux_name`, :func:`_live_session_name`), lifecycle
(:func:`_ensure_shell_session`, :func:`_ensure_agent_session` — which decides
fresh-start vs ``--continue`` resume from the exit marker the launch wrapper
records — and the ``_kill_*`` teardown helpers), and typed input
(:func:`_send_to_shell`, :func:`_send_to_agent`).

Split out of ``backend.web.server`` (which re-imports these names — the
routes, the queue drain, the window-refresh keepalive, and tests reference
them through the server namespace).
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
import threading
import time
import uuid
from typing import Dict

from backend import compat
from backend.session import instance as _instance_mod
from backend import git_auth_hints, providers
from backend import session
from backend.session import provisioned as provisioning
from backend.session import tmux
from backend.session.tmux.tmux import exact_pane_target
from backend.web.core import input_hold as _input_hold
from backend.web.core import proc as _proc
from backend.web.core import send_outcome as _send_outcome
from backend.web.core.terminal import (
    apply_scroll_speed,
    _clear_exit_marker,
    _read_exit_marker,
    _wrap_launch_cmd,
)


def _server():
    """The ``backend.web.server`` module, imported lazily (it imports this
    module at startup, so a top-level import would be circular)."""
    from backend.web import server

    return server


def _shell_tmux_name(title: str) -> str:
    """tmux session name for the interactive shell pane of an instance."""
    return tmux.to_mindflock_tmux_name(title) + "_sh"


#: Scrollback lines tmux keeps for a shell tab when ``general.
#: shell_history_lines`` is unset, and the range a setting is held to.
SHELL_HISTORY_LINES = 20000
_SHELL_HISTORY_RANGE = (1000, 200000)


def shell_history_lines() -> int:
    """``history-limit`` for a session's shell tab: ``general.
    shell_history_lines``, else :data:`SHELL_HISTORY_LINES`. It was a fixed
    100,000; tmux keeps a pane's history in its server process for as long
    as the session lives. Never raises."""
    try:
        from backend.config import settings as _settings

        n = getattr(_settings.load_settings().general, "shell_history_lines", None)
        if n:
            lo, hi = _SHELL_HISTORY_RANGE
            return max(lo, min(hi, int(n)))
    except Exception:  # noqa: BLE001
        pass
    return SHELL_HISTORY_LINES


def _live_session_name(name: str):
    """The session name if a tmux session with it exists, else None."""
    if (
        _proc.run_capped(
            ["tmux", "has-session", "-t=" + name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).returncode
        == 0
    ):
        return name
    return None


#: :func:`session_probe`'s answers.
PROBE_LIVE = "live"
PROBE_GONE = "gone"
PROBE_UNKNOWN = "unknown"

#: What tmux says when the session is definitely not there: no session by
#: that name, or no server at all (no socket, or a dead one's socket). Any
#: other failure — a timeout (``run_capped``'s 124), a server too busy to
#: answer, a protocol error — says nothing about the session.
_GONE_SAYINGS = (
    "can't find session",
    "no server running",
    "no such file or directory",
    "connection refused",
)


def session_probe(name: str, timeout: float = 10) -> str:
    """Whether tmux session ``name`` (exact match) is there:
    :data:`PROBE_LIVE`, :data:`PROBE_GONE` (tmux ANSWERED that it is not), or
    :data:`PROBE_UNKNOWN` (no answer: the probe timed out, tmux failed some
    other way, or running it raised).

    :func:`_live_session_name` folds UNKNOWN into "not there", which is right
    for a caller about to (re)create the session but wrong for one about to
    announce a death: under load (a 35 s event-loop stall at load 29 was
    recorded) a ``has-session`` times out on a perfectly healthy session.
    A failed probe with nothing on stderr is read as GONE — real tmux always
    names its error, so that is a test double's exit 1. Never raises."""
    try:
        cp = _proc.run_capped(
            ["tmux", "has-session", "-t=" + name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001
        return PROBE_UNKNOWN
    rc = getattr(cp, "returncode", None)
    if rc == 0:
        return PROBE_LIVE
    if rc != 1:
        return PROBE_UNKNOWN
    err = getattr(cp, "stderr", None) or b""
    if isinstance(err, bytes):
        err = err.decode("utf-8", "replace")
    err = str(err).strip().lower()
    if not err or any(s in err for s in _GONE_SAYINGS):
        return PROBE_GONE
    return PROBE_UNKNOWN


#: ``_ensure_agent_session``'s error for a PAUSED session whose agent is not
#: running. Pause stopped the agent on purpose; only Resume (the engine's
#: ``Instance.Resume``, which never comes through here) starts it again. Every
#: relaunch-on-touch path — the terminal socket, ``/send``, Send now, the
#: queue drain, a wake, a revive — gets this instead of a fresh agent, and the
#: routes answer it with 409 (the terminal socket with close code 4423).
PAUSED_REFUSED = "session is paused — resume it first"

#: ``_ensure_agent_session``'s error for a session HELD OFFLINE
#: (:mod:`backend.web.core.held`): its agent died in a crash, and with
#: ``general.revive_on_start`` off nothing but a person's Start brings it back
#: — so a crash can't refill the memory that just ran out. Refused exactly
#: like :data:`PAUSED_REFUSED` on every relaunch-on-touch path (the terminal
#: socket closes with 4424; ``/send`` queues the prompt and answers 409
#: ``{"held": true}``). ``POST /api/instances/{title}/revive`` and ``POST
#: /api/server/revive-all`` release the hold, then launch.
HELD_REFUSED = "offline since a crash — press Start to bring it back"


#: ``_ensure_agent_session``'s error for an ORDERED worker still waiting its
#: turn whose agent has never run (``worker_order_driver.waiting_turn``):
#: opening its pane — or anything else that relaunches on touch — must not
#: start it with no launch gate and no person behind it (the row would go on
#: reading Waiting over an agent idling at an empty prompt). Its turn starts
#: it (through the launch gate); a person's Start (``POST /revive``, which
#: notes the start first) starts it early. The terminal socket shows it as
#: the pane's error line and closes with 4410 ("waiting its turn"), which the
#: pane reads as waiting, not gone.
WAITING_TURN_REFUSED = "waiting its turn — press Start to start it early"

#: ``_ensure_agent_session``'s error while a session moves between devices
#: (core.input_hold): its agent is never (re)launched meanwhile — a relaunch
#: can re-seed its first prompt, and on the receiving side it would start a
#: second agent on the branch before the sender closed its own. One whose
#: agent is alive is just attached.
MOVING_REFUSED = "being moved between computers — it starts once the move is done"

#: ``_ensure_agent_session``'s errors while :mod:`backend.web.core.start_guard`
#: owns a session's start: its agent could not start (a drive not answering,
#: a full disk…) and the guard is retrying it on its own schedule — after a
#: probe of the failing file — or has handed it to the person. A
#: relaunch-on-touch (terminal socket, queue drain, wake) would only fail
#: again the same way without the probe; the terminal socket reads the first
#: as waiting (4410). The guard's own retry passes ``start_retry=True``; a
#: person's Start goes through ``start_guard.person_retry`` first.
START_RETRY_REFUSED = "couldn't start — trying again by itself"
START_FAILED_REFUSED = "couldn't start — press Try again"

#: How recently a person's start must have been noted
#: (``launch_gate.note_start``) for a waiting worker's launch to go ahead.
START_NOTED_S = 30.0


def _start_noted(title: str) -> bool:
    """A start of ``title`` was just noted with the launch gate — the
    person's Start route (``/revive``, ``/resume``) or an automatic start the
    gate admitted — rather than a pane attaching."""
    try:
        from backend.web.core import launch_gate as _lg

        with _lg._LOCK:
            at = _lg._ADMITTED.get(_lg._tmux_name(title))
        return at is not None and time.time() - float(at) < START_NOTED_S
    except Exception:  # noqa: BLE001
        return False


def _waiting_turn(inst, title: str) -> bool:
    """``title`` is an ordered worker waiting its turn that never ran, and
    no start of it was noted: refused with :data:`WAITING_TURN_REFUSED`."""
    try:
        from backend.web.core import worker_order_driver as _wod

        if not _wod.waiting_turn(title, inst):
            return False
    except Exception:  # noqa: BLE001 — never block a launch over this
        return False
    return not _start_noted(title)


def _is_paused(inst) -> bool:
    """Whether ``inst`` is Paused. An unreadable status is not paused (the
    caller's other gates still hold)."""
    try:
        return getattr(inst, "Status", None) == session.Paused
    except Exception:  # noqa: BLE001
        return False


PEER_SHELL_REFUSED = (
    "the shell pane is disabled for shared-folder (peer) sessions — its "
    "folder holds a remote collaborator's changes and only runs sandboxed"
)


def _peer_shell_refused(title: str, wt: str) -> bool:
    """True when ``title``/``wt`` is a shared-folder session's (or anything
    under the peer root, or undecidable)."""
    try:
        from backend.peer import paths as _peer_paths

        if wt and _peer_paths.is_inside_peer_root(wt):
            return True
    except Exception:  # noqa: BLE001 — undecidable: refuse
        return True
    try:
        inst = _server().ENGINE.instances.get(title)
    except Exception:  # noqa: BLE001
        inst = None
    return bool(getattr(inst, "PeerShare", "") if inst is not None else False)


def _ensure_shell_session(title: str, wt: str):
    """Ensure the interactive shell tmux session exists in ``wt``.

    Returns ``(name, error_or_None)``.
    """
    srv = _server()
    name = srv._shell_tmux_name(title)
    # Shared-folder (peer) sessions get NO host shell: a shell in that folder
    # runs whatever the peer's agent planted there, outside the sandbox. Keyed
    # on the folder itself (fail closed — no instance lookup to get wrong) and
    # on the instance flag. Checked before attaching too: a shell session left
    # over under this name must not be handed out either.
    if _peer_shell_refused(title, wt):
        return name, PEER_SHELL_REFUSED
    live = srv._live_session_name(name)
    if live is not None:
        return live, None  # attach the existing session
    shell = os.environ.get("SHELL") or (
        compat.posix_shell(bash=True) if compat.IS_WINDOWS else "/bin/bash"
    )
    # Run through sh so the shell starts with the agents' OOM score
    # (launch_script.OOM_SCORE_ADJ): what a person runs here — a test suite, a
    # build — is the OOM killer's pick before the server, like the agent's.
    oom = providers.launch_script.oom_score_prefix()
    # The connected GitHub sign-in as git's helper for github.com, so the
    # Push button's push (typed in here) and anything run in this shell
    # against GitHub over HTTPS ask no keychain and need no gh. Exported in
    # the wrapper, nothing without a sign-in.
    signin = "".join(
        "export %s=%s; " % (k, shlex.quote(str(v)))
        for k, v in sorted(git_auth_hints.github_signin({}).items())
    )
    from backend.providers import tree_guard

    wrapper = oom + signin + tree_guard.git_prefix(title=title, workdir=wt)
    created = _proc.run_capped(
        [
            "tmux",
            "new-session",
            "-d",
            "-s",
            name,
            "-c",
            wt,
            # (On Windows the shell is a path with a blank in it — Program
            # Files — so it always goes quoted behind exec.)
            (
                (wrapper + "exec " + shlex.quote(shell))
                if wrapper or compat.IS_WINDOWS
                else shell
            ),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=10,
    )
    if created.returncode != 0:
        # Race: the shell websocket (opened by switchToTerminal) and the
        # commit both ensure this session at once; the loser gets "duplicate
        # session". If it exists now, that's success, not an error.
        if (
            _proc.run_capped(
                ["tmux", "has-session", "-t=" + name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        ):
            return name, None
        return name, created.stderr.decode("utf-8", "replace").strip()
    # mouse ON for wheel scroll / tmux copy-mode. Browser text selection is
    # still available via Shift+drag (xterm.js shouldForceSelection), which
    # the copy-on-select handler copies to the clipboard.
    for opt, val in (
        ("mouse", "on"),
        ("history-limit", str(shell_history_lines())),
        ("window-size", "latest"),
        ("alternate-screen", "off"),
        # no tmux status bar: the pane head already says what it is
        ("status", "off"),
    ):
        _proc.run_capped(
            ["tmux", "set-option", "-t", exact_pane_target(name), opt, val],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
    apply_scroll_speed()  # wheel speed (global; re-asserted per server)
    return name, None


def _queue_seed(title: str, seed: str) -> bool:
    """Put a pending first prompt at the FRONT of ``title``'s prompt queue
    (a launch that cannot carry it as an argument): the queue types it once
    the agent is idle at its prompt, and holds it until then. The guard's
    copy is dropped once the queue has it. A queue a person paused with
    prompts in it stays paused. Never raises; True when queued."""
    try:
        from backend.web.core import prompt_queue
        from backend.web.core import start_guard as _start_guard

        st = prompt_queue.get_state(title)
        if not any(it.get("text") == seed for it in st["items"]):
            prompt_queue.enqueue(title, seed, index=0, carries=True)
        if not st["items"] or st["enabled"]:
            prompt_queue.set_flags(title, enabled=True)
        _start_guard.clear_seed(title)
        return True
    except Exception:  # noqa: BLE001 — the guard keeps its copy
        return False


def _ensure_agent_session(inst, title: str, start_retry: bool = False):
    """Ensure the agent tmux session exists, recreating (rebooting) it if it has
    died. Returns ``(name, error_or_None)``; a non-None error means the workspace
    is gone (caller should stop retrying).

    The session ALWAYS restarts on its own. What changes is whether it *resumes*
    the prior conversation: a clean quit (Ctrl+C / exit, codes 0/130) restarts
    fresh, while an unnatural death (kill/crash, or no exit marker) resumes via
    --continue. This is decided from the exit code the launch wrapper records.

    In-place sessions (copies, and any session running directly in an existing
    repo) are *borrowing* a worktree, so they never reuse a launcher left there
    by the worktree's owner — they always start the program fresh (a new thread,
    not a --continue resume of someone else's conversation).

    A SLEEPING session (:mod:`backend.web.core.sleep`) always resumes —
    its agent was stopped on purpose at the end of a turn, and the exit code
    the hangup left says nothing — and its launch ends the sleep.

    A PAUSED session is never relaunched here: with no live agent it is
    :data:`PAUSED_REFUSED`. (One whose agent is somehow still alive is just
    attached — nothing is started.) Resume goes through the engine instead.

    A session HELD OFFLINE (:mod:`backend.web.core.held`) is never relaunched
    here either: :data:`HELD_REFUSED` until a person's Start releases it. One
    whose agent is alive after all is attached, and its stale hold dropped.

    An ordered worker WAITING ITS TURN whose agent never ran is not launched
    here either (:data:`WAITING_TURN_REFUSED`) unless a person's Start was
    just noted: its turn launches it through the launch gate.

    A session whose agent COULD NOT START (core.start_guard) is not
    relaunched here while the guard retries it (:data:`START_RETRY_REFUSED`)
    or has handed it to the person (:data:`START_FAILED_REFUSED`), unless
    ``start_retry`` (the guard's own retry) — a person's Start resets the
    guard first.

    A first prompt that never reached a started agent
    (``start_guard.pending_seed``: the first launch died before it could take
    it) is delivered again by THIS launch, whoever asked for it: a fresh
    start seeded with it — the provisioned launcher's first-launch branch
    (``.mindflock_started`` removed, so it types ``.mindflock_prompt.md``
    again), or the provider's command with it as the prompt — never a resume
    that would bring the agent up at an empty prompt."""
    from backend.web.core import held as _held
    from backend.web.core import sleep as _sleep

    srv = _server()
    name = tmux.to_mindflock_tmux_name(title)
    # A session that is being closed is never attached or relaunched: its
    # tmux session is about to be killed (core.session_teardown), and a
    # terminal socket that reconnects in that moment must not start the
    # agent again under a name no row owns.
    from backend.web.core import session_teardown as _teardown

    if _teardown.is_ending(name):
        return name, _teardown.ENDING_REFUSED
    asleep = _sleep.is_sleeping(title)
    # Attach an already-running session instead of spawning a duplicate agent
    # on the same worktree.
    live = srv._live_session_name(name)
    if live is not None:
        if asleep:
            _sleep.woke(title)  # someone relaunched it meanwhile
        _held.release(title)  # it is running: nothing to hold
        return live, None
    if _is_paused(inst):
        return name, PAUSED_REFUSED
    if _input_hold.reason(title):
        # Moving between devices: no relaunch (it could seed a prompt). A copy
        # received here may still LAUNCH — its prompt is empty, its brief
        # waits parked in its queue, and its input stays held.
        from backend.web.core import placement_handoff as _handoff

        if not _handoff.may_launch_held(inst, title):
            return name, MOVING_REFUSED
    if _held.is_held(title):
        return name, HELD_REFUSED
    if not start_retry:
        from backend.web.core import start_guard as _start_guard

        guarded = _start_guard.refusal(title)
        if guarded is not None:
            return name, (
                START_FAILED_REFUSED
                if guarded == _start_guard.GAVE_UP_REFUSED
                else START_RETRY_REFUSED
            )
    if _waiting_turn(inst, title):
        return name, WAITING_TURN_REFUSED
    wt = inst.GetWorktreePath()
    if not wt or not os.path.isdir(wt):
        return name, "workspace no longer exists"
    # The person's agent.launch guard hooks (core.user_guards), on every
    # relaunch: revive, Start, wake, a queued prompt's reboot. A deny is the
    # error (callers stop retrying and show it); no hooks = nothing runs.
    from backend.web.core import user_guards as _user_guards

    guard = _user_guards.check_launch(inst, source="relaunch")
    if not guard.allowed:
        return name, guard.message()
    provider = providers.resolve(inst.Program)
    # How did it die? Natural (clean quit) -> restart fresh; unnatural (kill /
    # crash / no marker) -> resume the conversation. The provider owns the
    # exit-code policy (claude: 0/130 = clean).
    resume = asleep or not provider.is_natural_exit(_read_exit_marker(name))
    peer_share = getattr(inst, "PeerShare", "") or ""
    # The first prompt a failed first launch never delivered: this launch
    # starts fresh and carries it (see the docstring). Not for a shared
    # session — its prompts are always typed in through the queue.
    seed = ""
    if not peer_share:
        from backend.web.core import start_guard as _start_guard

        seed = _start_guard.pending_seed(title, _start_guard.seed_ident(inst))
        if seed:
            resume = False
    if not peer_share:
        try:
            from backend.peer import paths as _peer_paths

            if _peer_paths.is_inside_peer_root(wt):
                # An ordinary session on a shared folder: never launched.
                return (
                    name,
                    "refusing to launch an unsandboxed agent in a shared folder",
                )
        except Exception:  # noqa: BLE001
            return name, "refusing to launch: peer root check failed"
    # Auth-profile routing has to be re-derived HERE too, for the same reason
    # as the local-model overlay below: the engine put the profile env on the
    # first start's tmux session, but a relaunch builds a fresh command from
    # inst state. Re-resolving from inst.ProfileId is also exactly what makes a
    # profile SWAP take effect: kill the agent session, and the next ensure
    # relaunches under the new identity. No-op when no profile applies.
    prof_env: dict = {}
    prof_args: tuple = ()
    try:
        prof_env, prof_args = providers.launch_script.profile_overlay(
            inst.Program or "",
            getattr(inst, "ProfileId", "") or "",
            getattr(inst, "ProfileModel", "") or "",
        )
    except Exception:  # noqa: BLE001 — never block a relaunch over settings
        pass
    # Only a provisioned session has a launcher, and MindFlock's own: for a
    # tree nobody here vouched for it lives outside the tree
    # (provisioned.launcher_path) and is written afresh before every run, so
    # nothing the tree commits or a pull brings stands in for it.
    launcher = provisioning.launcher_path(wt)
    use_launcher = (
        not peer_share
        and getattr(inst, "Provisioned", False)
        and not getattr(inst, "InPlace", False)
    )
    if use_launcher and provisioning.launch_home(wt):
        use_launcher = srv._rewrite_provisioned_launcher(inst, wt, title=title)
        if not use_launcher:
            return name, "refusing to launch: couldn't write this session's launcher"
        # Judged again just now: a folder the person said is theirs has its
        # launcher back inside it.
        launcher = provisioning.launcher_path(wt)
    use_launcher = (
        use_launcher and os.path.isfile(launcher) and not os.path.islink(launcher)
    )
    if peer_share:
        # Shared-folder session: sandboxed with the peer-mode MCP, or not at
        # all (fail closed — the error stops the caller retrying). Nothing of
        # the host's env overlays rides along, and no hooks are installed
        # into the shared folder on its behalf.
        from backend.peer import launch as _peer_launch

        try:
            cmd = _peer_launch.build_command(
                program=inst.Program or "",
                share_id=peer_share,
                session_name=name,
                launch_args=tuple(getattr(inst, "LaunchArgs", ()) or ()),
                resume=resume,
            )
        except Exception as err:  # noqa: BLE001
            return name, "shared-folder session not started: %s" % err
        mcp_attached = True
        prof_env = {}
    elif use_launcher:
        # The launcher handles --continue itself; just re-run it. The profile
        # env is exported in front (it is never baked into the script): the
        # exports survive the launcher's `exec bash -ilc` chain, so every link
        # of its resume loop runs under the profile.
        cmd = launcher
        if seed:
            # Its first-launch branch seeds the persisted prompt file; the
            # marker it touches on that branch is what made every rerun a
            # resume. Without the file, the queue carries the seed instead.
            if os.path.isfile(provisioning.prompt_path(wt)):
                try:
                    os.unlink(provisioning.started_path(wt))
                except OSError:
                    pass
            else:
                _queue_seed(title, seed)
        # Its MCP attach args were baked in when it was written. When they no
        # longer match this launch (reopened under a de-duplicated title — the
        # old one names ANOTHER live session's identity; attach toggled off;
        # scope changed) rewrite the launcher first. Then keep the run file(s)
        # it names current (port / interpreter / scope), and present.
        try:
            with open(launcher, encoding="utf-8", errors="replace") as fh:
                script = fh.read()
            # Also a launcher written before its resume chain learned to ask
            # whether the CLI failed to start for a reason outside the task
            # (providers.start_check): its fresh fallback would still run.
            from backend.providers import start_check as _start_check

            if providers.mcp_attach.launcher_attach_stale(
                provider, title=title, tmux_name=name, workdir=wt, script=script
            ) or (
                provider.launcher_spec().start_check
                and "resume failed twice" in script
                and _start_check.ENV not in script
            ):
                srv._rewrite_provisioned_launcher(inst, wt, title=title)
        except Exception:  # noqa: BLE001 — never block a relaunch over this
            pass
        mcp_attached = providers.mcp_attach.refresh_launcher_config(
            provider, title=title, tmux_name=name, workdir=wt, launcher=launcher
        )
    else:
        # Plain / in-place session. The provider builds the launch command
        # (claude: resume via --resume <id>/--continue with a retried fallback;
        # a custom program runs bare — resuming a killed thread, starting clean
        # after a quit). ``None`` -> use the bare program.
        # Local-model routing has to be re-derived HERE, not inherited: the
        # engine applied it when the session first started, but a relaunch
        # rebuilds the command from inst.Program/LaunchArgs, which never carried
        # the overlay. Without this a rebooted local-model session would quietly
        # go back to the CLI's hosted API. No-op when the feature is off.
        local_env: dict = {}
        local_args: tuple = ()
        try:
            local_env, local_args = providers.launch_script.local_overlay(
                inst.Program or ""
            )
        except Exception:  # noqa: BLE001 — never block a relaunch over settings
            pass
        # MindFlock MCP auto-attach, re-derived per launch like the overlays
        # above (never persisted in inst.LaunchArgs). () when off/unsupported.
        mcp_args = providers.mcp_attach.attach_args(
            provider, title=title, tmux_name=name, workdir=wt
        )
        mcp_attached = bool(mcp_args)
        if resume:
            # A recorded conversation that never came to exist is swapped for
            # the window's last real one before the command names it (the
            # provider knows how to tell; a no-op for most).
            try:
                provider.repair_resume_thread(name, wt)
            except Exception:  # noqa: BLE001 — never block a relaunch over this
                pass
        cmd = provider.build_launch_command(
            providers.LaunchContext(
                program=inst.Program or "",
                prompt=seed,
                resume=resume,
                skip_permissions=False,
                in_place=bool(getattr(inst, "InPlace", False)),
                session_name=name,
                git_repo=_instance_mod._launch_git_repo(inst, wt),
                launch_args=tuple(mcp_args)
                + tuple(local_args)
                + tuple(prof_args)
                + tuple(getattr(inst, "LaunchArgs", ()) or ()),
            )
        )
        if cmd is None:
            cmd = inst.Program
            mcp_attached = False  # the bare program takes no launch args
        if seed and (cmd == inst.Program or not _start_guard.carries_prompt(provider)):
            # A bare program, or a CLI with no prompt argument (its command
            # is built without the seed): the queue types it.
            _queue_seed(title, seed)
        # Export the env in FRONT of the command: this runs under `sh -c`, and
        # the `||` fallback chains mean a `K=V cmd` prefix would only cover the
        # first link of the chain.
        if local_env:
            cmd = _env_prefix(name, local_env) + cmd
    if prof_env:
        cmd = _env_prefix(name, prof_env) + cmd
    # (Re)install the provider's activity-reporting + red-zone hooks right before
    # launching, so the CLI announces working/idle/clarify and arrives with the
    # guard armed. The session name is resolved at fire time (not baked in), so
    # copies sharing a worktree each attribute their own events; Claude Code hot-
    # reloads its hook config, so the reconcile tick can also re-arm a live run.
    if not peer_share:
        try:
            provider.install_activity_hooks(wt, name)
        except Exception:  # noqa: BLE001 — activity hooks are best-effort
            pass
    # Launch through the exit-recording wrapper and drop any stale marker so the
    # next death is judged fresh.
    _clear_exit_marker(name)
    _PENDING_SECRETS.pop(name, None)  # this relaunch's file is written
    # A FRESH start begins a new conversation — drop the recorded thread id so
    # a later crash-resume can't target a conversation this run never had.
    # (A resume keeps it: that id is exactly what the launch command targets.)
    if not resume:
        try:
            from backend.providers import thread_markers

            thread_markers.clear(name)
        except Exception:  # noqa: BLE001 — markers are enrichment only
            pass
    # A resume chain asks, before it starts fresh, whether the CLI failed to
    # start for a reason outside the task: the script it asks is named here
    # (providers.start_check). A sandboxed shared session asks nothing (the
    # script is a host path), and a fresh launch has no chain.
    if resume and not peer_share:
        from backend.web.core import terminal as _terminal

        cmd = _terminal._start_check_export(name, inst.Program or provider.name) + cmd
    wrapped = _wrap_launch_cmd(cmd, name)
    created = _proc.run_capped(
        [
            "tmux",
            "new-session",
            "-d",
            "-s",
            name,
            "-c",
            wt,
            _proc.shell(),
            "-c",
            wrapped,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=10,
    )
    if created.returncode != 0:
        # Race: two terminal clients can ensure the agent session at once; the
        # loser gets "duplicate session". If it exists now, treat as success.
        if (
            _proc.run_capped(
                ["tmux", "has-session", "-t=" + name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        ):
            return name, None
        return name, created.stderr.decode("utf-8", "replace").strip()
    if asleep:
        _sleep.woke(title)  # the sleep ends with this launch
    # A new agent process: record whether it got the MindFlock tools (the
    # row's mcp_attached) — a relaunch with the feature off, or of a provider
    # that can't attach, has none, whatever the previous launch had.
    providers.mcp_attach.note_launch(name, mcp_attached)
    # alternate-screen off: don't honor the TUI's alt-screen request, so its
    # output scrolls into tmux history — that's what makes "Copy all" (and
    # wheel-scroll through real history) work for EVERY cli tool, not just ones
    # with their own transcript files.
    from backend.providers import auth_profiles as _ap

    for opt, val in (
        ("mouse", "on"),
        ("history-limit", "10000"),
        ("window-size", "latest"),
        ("alternate-screen", "off"),
        # no tmux status bar: the pane head already says what it is
        ("status", "off"),
        # which account THIS agent process runs as (a history merge reads it)
        _ap.launch_record(prof_env),
    ):
        _proc.run_capped(
            ["tmux", "set-option", "-t", exact_pane_target(name), opt, val],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
    apply_scroll_speed()  # wheel speed (global; re-asserted per server)
    return name, None


def _send_to_shell(name: str, command: str) -> None:
    """Type ``command`` into the shell tmux session and press Enter."""
    _proc.run_capped(
        ["tmux", "send-keys", "-t", exact_pane_target(name), "-l", command],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    _proc.run_capped(
        ["tmux", "send-keys", "-t", exact_pane_target(name), "Enter"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )


#: One lock per tmux session name, held across a typer's text, its pause and
#: its Enter. The prompt queue, the mailbox lane, ``delivery: "now"``, the
#: limit auto-resume and ``/send`` all type through here from different
#: threads; without it one typer's text could land inside another's 150 ms
#: window and the CLI would submit "<prompt><message>" as a single turn.
_TYPING_LOCKS: Dict[str, threading.Lock] = {}
_TYPING_LOCKS_GUARD = threading.Lock()


def _typing_lock(name: str) -> threading.Lock:
    with _TYPING_LOCKS_GUARD:
        lock = _TYPING_LOCKS.get(name)
        if lock is None:
            lock = _TYPING_LOCKS[name] = threading.Lock()
        return lock


def _paste_into(name: str, text: str) -> bool:
    """Put ``text`` into tmux session ``name`` as ONE bracketed paste.

    A multi-line text typed with ``send-keys -l`` reaches the pane as raw LF
    bytes, and a prompt_toolkit CLI (aider, …) reads every LF as Enter — each
    line went in as its own turn, the red-zone note arriving apart from the
    task. ``paste-buffer -p`` wraps the text in bracketed-paste markers when
    the app asked for them, so the newlines land IN the input box; ``-r``
    keeps them as LF (the bytes ``send-keys -l`` sent) and ``-d`` drops the
    one-shot buffer. The same method the provisioned seeder uses
    (:func:`backend.providers.launch_script.seed_by_keys_function`)."""
    buf = "mindflock-send-" + uuid.uuid4().hex[:12]
    fd, path = tempfile.mkstemp(prefix="mindflock-paste-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        loaded = _proc.run_capped(
            ["tmux", "load-buffer", "-b", buf, path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        if loaded.returncode != 0:
            return False
        pasted = _proc.run_capped(
            [
                "tmux",
                "paste-buffer",
                "-b",
                buf,
                "-p",
                "-r",
                "-d",
                "-t",
                exact_pane_target(name),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
        if pasted.returncode != 0:
            _proc.run_capped(
                ["tmux", "delete-buffer", "-b", buf],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            return False
        return True
    except OSError:
        return False
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def literal_keys_argv(name: str, text: str) -> list:
    """``tmux send-keys -l -- text`` as ONE invocation, into session ``name``
    matched exactly (:func:`tmux.exact_pane_target`). tmux reads an
    argument that ENDS in ``;`` as a command separator and drops it (``fix
    it;`` arrived as ``fix it``), so trailing semicolons go as their hex key
    (``-H 3b``) after the literal text."""
    body = text.rstrip(";")
    target = exact_pane_target(name)
    argv = ["tmux"]
    if body:
        argv += ["send-keys", "-t", target, "-l", "--", body]
    tail = len(text) - len(body)
    if tail:
        if body:
            argv.append(";")
        argv += ["send-keys", "-t", target, "-H", *(["3b"] * tail)]
    return argv


def _send_to_agent(name: str, text: str, submit: bool = True) -> bool:
    """Type ``text`` into the agent tmux session; press Enter when ``submit``.

    The same ``send-keys -l`` primitive the commit plumbing uses, but the Enter
    is a SEPARATE ``send-keys Enter`` a beat later — an agent TUI (claude) treats
    a text+newline burst as a paste and turns the ``\\r`` into a literal newline
    in its input box instead of submitting (the same subtlety the mobile compose
    box handles). A MULTI-LINE text goes in as one bracketed paste instead
    (:func:`_paste_into`): typed as keys, a CLI that submits on LF fired it one
    line at a time. Returns False if the session doesn't exist or tmux errored,
    so callers (the single-send endpoint, the queue drain) can report/retry.

    A submitted text is checked before its Enter: the typer waits (polling
    ~100 ms, capped ~5 s) for the text to show in the agent's input box —
    the provider's own reader (``input_holds``) where it has one, else the
    text's tail newly on screen — and presses Enter either way. True then
    means tmux took the keys; whether the text was SEEN is the third outcome,
    read with :func:`backend.web.core.send_outcome.take` right after
    (``sent`` / ``unconfirmed``). Never retried here: a resend could run a
    prompt twice."""
    _send_outcome.reset()
    if not name:
        return False
    # Moving between devices (core.input_hold): nothing is typed; the caller
    # keeps what it was sending (a queue item stays, a message stays unread).
    if _input_hold.reason(name):
        return False
    # A copy moved here whose hold ended: anything typed takes it over, so a
    # late abort from its sender never closes it (core.placement_handoff).
    from backend.web.core import placement_handoff as _handoff

    _handoff.note_input(name)
    exists = (
        _proc.run_capped(
            ["tmux", "has-session", "-t=" + name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).returncode
        == 0
    )
    if not exists:
        return False
    with _typing_lock(name):
        settle = 0.15
        # The screen before typing: the landed check counts the text's tail
        # on it, so a prompt already visible from an earlier turn proves
        # nothing (core.send_outcome.text_landed). Only for a submitted text:
        # an unsubmitted paste is left for a person to read anyway.
        check = bool(submit and text and text.strip())
        before = _screen_or_none(name) if check else None
        if "\n" in text or "\r" in text:
            if not _paste_into(name, text):
                return False
            settle = 0.4  # a long paste takes the TUI a moment to absorb
        elif text:
            # An empty text types nothing: literal_keys_argv("") is a bare
            # `tmux`, which fails ("not a terminal") — that turned every
            # Enter-only send (the voice "over", /send {"enter": true}) into
            # a 502 with nothing pressed (2026-11-10).
            typed = _proc.run_capped(
                literal_keys_argv(name, text),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            if typed.returncode != 0:
                return False
        outcome = _send_outcome.SENT
        if check:
            # Wait for evidence the text is in the agent's input box before
            # pressing Enter — at most ~5 s, then Enter anyway, marked
            # UNCONFIRMED (never retried: a resend could run it twice). A
            # screen that can't be read at all is no evidence and no reason
            # to wait.
            landed = before is not None and _send_outcome.wait_landed(
                lambda: _screen_or_none(name),
                text,
                before,
                _input_reader(name, text),
            )
            if not landed:
                outcome = _send_outcome.UNCONFIRMED
        if submit:
            time.sleep(settle)  # end the paste burst so Enter submits, not newlines
            _proc.run_capped(
                ["tmux", "send-keys", "-t", exact_pane_target(name), "Enter"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
    _send_outcome.note(outcome)
    return True


def _screen_or_none(name: str):
    """The visible screen of tmux session ``name``, or None when it can't be
    read (or is blank: a TUI always draws something). Never raises."""
    try:
        from backend.web.core import agent_io as _agent_io

        text, err = _agent_io.capture_screen(name)
    except Exception:  # noqa: BLE001
        return None
    if err is not None or not isinstance(text, str) or not text.strip():
        return None
    return text


def _input_reader(name: str, text: str):
    """The provider's own input-box reader for tmux session ``name``
    (``BaseProvider.input_holds`` with ``text`` bound in), or None
    when the session's CLI has none or the session can't be found. Read off
    the engine by tmux name, so the typer's signature stays as it is."""
    try:
        from backend.providers.base import BaseProvider

        srv = _server()
        for title, inst in list(srv.ENGINE.instances.items()):
            if tmux.to_mindflock_tmux_name(title) != name:
                continue
            provider = providers.resolve(getattr(inst, "Program", "") or "")
            if type(provider).input_holds is BaseProvider.input_holds:
                return None
            return lambda screen: provider.input_holds(screen, text)
    except Exception:  # noqa: BLE001
        return None
    return None


def _send_escape_to_agent(name: str) -> bool:
    """Send a single Escape keypress to the agent tmux session (best-effort).

    Used by the queue drain to dismiss a lingering usage-limit menu the CLI
    leaves on screen after the window reopens — pressing Esc drops back to a
    normal prompt so the next queued message lands instead of selecting a menu
    entry. Returns False if the session is gone or tmux errored, or while it
    moves between devices (core.input_hold)."""
    if not name or _input_hold.reason(name):
        return False
    exists = (
        _proc.run_capped(
            ["tmux", "has-session", "-t=" + name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
        ).returncode
        == 0
    )
    if not exists:
        return False
    rc = _proc.run_capped(
        ["tmux", "send-keys", "-t", exact_pane_target(name), "Escape"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    return rc.returncode == 0


def _kill_named_session(name: str) -> None:
    """Kill the tmux session ``name`` (best-effort) — EXACTLY that one.

    ``-t=name``, never ``-t name``: tmux resolves a missing name as a unique
    PREFIX, so closing ``orch`` whose agent had already died (or was asleep)
    killed the live ``orch-w1`` beside it."""
    _proc.run_capped(
        ["tmux", "kill-session", "-t=" + name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )


def _kill_shell_session(title: str) -> None:
    srv = _server()
    srv._kill_named_session(srv._shell_tmux_name(title))


def _env_prefix(session_name: str, env: dict) -> str:
    """Shell that puts ``env`` in front of a relaunch command.

    Splits credentials out of the literal string: this whole command becomes
    the argv of ``sh -c``, so an inline ``export ANTHROPIC_API_KEY=…`` is
    readable by every local user via ``ps`` for as long as the session lives.
    Secrets are written to a 0600 file and sourced by path instead
    (:mod:`backend.session.secret_env`); everything else is inlined exactly as
    before.

    The file is shared with the first-start path (same session name, same
    path), and each writer replaces it wholesale — a relaunch always writes the
    full set it is about to need, so there is no half-updated state.
    """
    from backend.session import secret_env

    plain, secret = secret_env.split(env)
    out = providers.launch_script.env_exports(plain)
    if secret:
        merged = dict(secret)
        # Don't drop a credential the other overlay put there on this same
        # relaunch: the profile and local-model prefixes are applied one after
        # the other and both may carry one.
        try:
            existing = _PENDING_SECRETS.setdefault(session_name, {})
            existing.update(merged)
            merged = dict(existing)
        except Exception:  # noqa: BLE001
            pass
        path = secret_env.write(session_name, merged)
        out = secret_env.source_prefix(path) + out
    return out


#: Secrets accumulated while assembling ONE relaunch command, so two overlays
#: writing the same session's file do not clobber each other. Cleared when the
#: command is handed to tmux.
_PENDING_SECRETS: dict = {}


def _kill_agent_session(title: str) -> None:
    """Kill just the agent tmux session (does NOT touch the git worktree)."""
    _server()._kill_named_session(tmux.to_mindflock_tmux_name(title))
