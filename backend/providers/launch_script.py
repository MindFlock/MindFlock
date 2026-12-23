"""Shell fragments that start ONE agent CLI, shared by every launch path.

MindFlock launches an agent from three places, and they must agree about which
CLI they are launching and how:

  * the **provisioned workspace launcher** (:mod:`backend.session.provisioned`)
    — the ``.mindflock_launch.sh`` script a ticket/PR session runs,
  * the **standalone tmux launcher** (:mod:`backend.ticket_ingestion`) — the
    detached tmux session + OS terminal tab used when the engine bridge is off,
  * the **web relaunch path**, which re-runs the launcher script above.

Every CLI-specific spelling comes from the provider's
:class:`~backend.providers.base.LauncherSpec`, so adding a CLI stays a
data-only change and no launch path can quietly hardcode one vendor's flags
again — which is exactly how ingestion ended up Claude-only: the launcher
appended ``--dangerously-skip-permissions`` and resumed with ``--continue``
whatever the session's program actually was.

This module deliberately depends only on :mod:`backend.providers` (never on
:mod:`backend.session`), because the standalone launcher is the path that runs
when the engine half of the package is not installed at all.
"""

from __future__ import annotations

import os
import shlex
from typing import Optional, Sequence

from backend import compat

from .base import LauncherSpec, program_args, split_program

__all__ = [
    "SEED_FN",
    "OOM_SCORE_ADJ",
    "KILLED_EXIT_CODE",
    "oom_score_adj",
    "oom_score_line",
    "oom_score_prefix",
    "unless_killed",
    "spec_for",
    "apply_binary_override",
    "launch_program",
    "seed_by_keys_function",
    "launch_command",
    "env_exports",
    "env_assignments",
    "local_overlay",
    "profile_overlay",
    "shell_path",
    "program_word",
]

#: Name of the generated shell function that types the seed prompt into a CLI
#: that takes no prompt argument (see :func:`seed_by_keys_function`).
SEED_FN = "mf_seed_prompt"

#: tmux buffer the keystroke seeder pastes from. Named (not the anonymous top
#: buffer) so a paste can never pick up whatever the user last copied.
_SEED_BUFFER = "mf_prompt"

#: How long the keystroke seeder waits for a TUI to finish drawing, in 1s ticks.
_SEED_WAIT_TICKS = 60

#: With a ``ready_pattern``, how many quiet ticks in a row still count as
#: ready when the pattern never shows (a CLI version that redrew its input
#: box): the prompt is typed late, never dropped.
_SEED_READY_QUIET_TICKS = 15

#: The ``oom_score_adj`` every agent launch gives itself before it starts the
#: CLI (Linux; -1000..1000, 0 = what every other process has). Inherited across
#: fork and exec, so the CLI, its MCP servers and everything the agent runs —
#: test suites, builds — carry it too. When the machine runs out of memory the
#: kernel kills the process with the highest *badness*: its memory plus
#: ``adj/1000`` of RAM+swap. Without this the biggest single process was the
#: MindFlock server itself (measured 2026-10-14: the OOM killer took the 2.1 GB
#: server rather than the 1.3 GB pytest workers agents had started), and every
#: agent went down with it. At 500 any agent-tree process outranks the server,
#: and the largest of them — the runaway test run, usually — goes first.
#: Raising the value needs no privilege (only going below 0 would), and the
#: server's own score is left alone — see docs/session-engine.md.
#: ``MINDFLOCK_OOM_SCORE_ADJ`` overrides it (``0`` turns it off).
OOM_SCORE_ADJ = 500

#: Exit status of a CLI that died to SIGKILL (128 + 9): what the OOM killer
#: leaves behind (and ``kill -9``). The resume fallbacks below never treat it
#: as "the resume failed" — relaunching a CLI the kernel just killed for memory
#: is the server's call (:mod:`backend.web.core.revive`), made once memory
#: has recovered, not the launch chain's three seconds later.
#:
#: Native Windows has no signals and no OOM killer: a process ended with
#: ``taskkill /F`` or ``TerminateProcess`` exits with the code its killer
#: chose (``taskkill`` picks 1, which reads as a crash and resumes). A
#: MindFlock memory guard there that means "killed for memory" must end the
#: agent with this code itself (``TerminateProcess(h, 137)``), so the launch
#: chains and the exit marker read the same on every OS.
KILLED_EXIT_CODE = 137


def shell_path(path) -> str:
    """``path`` as launch shell text spells it: unchanged on Linux/macOS; on
    native Windows with forward slashes (``C:/Users/me/x``). Git for Windows'
    ``bash.exe`` (which runs every launch script there, docs/windows.md) and
    the native programs it starts — claude.exe, node CLIs, python.exe — all
    accept that form, and no layer of shell quoting or ``\\``-escaping can
    eat a forward slash. Still quote the result (``shlex.quote``) for a
    path with spaces."""
    p = str(path)
    if not compat.IS_WINDOWS:
        return p
    return p.replace("\\", "/")


def program_word(program: str) -> str:
    """``program`` (an executable plus any arguments) as the start of a launch
    shell string.

    Linux/macOS: unchanged — every launcher stays byte-identical. Native
    Windows: when the executable is a path (``shutil.which``'s
    ``C:\\Users\\John Smith\\.local\\bin\\claude.EXE``, a binary-path
    override), it is spelled for Git Bash — :func:`shell_path` and
    ``shlex.quote`` — so neither a space in the profile path splits it nor
    bash eats its backslashes. The arguments follow verbatim."""
    if not compat.IS_WINDOWS or not program:
        return program
    exe, rest = split_program(program)
    if not exe or not any(c in exe for c in "\\/:"):
        return program
    word = shlex.quote(shell_path(exe))
    return word + (" " + rest if rest else "")


def spec_for(program: str) -> LauncherSpec:
    """The launcher flag vocabulary for whichever provider claims ``program``.

    Best-effort: any resolution failure falls back to the provider-NEUTRAL
    default (:class:`LauncherSpec`), never to Claude's flags — the whole point of
    the spec is that a foreign CLI is not handed
    ``--dangerously-skip-permissions`` and ``--continue``, and a lookup error
    must not quietly reinstate that.
    """
    if not program:
        program = "claude"
    try:
        from . import resolve

        return resolve(program).launcher_spec()
    except Exception:  # noqa: BLE001 — never break a launch over a lookup
        return LauncherSpec()


def apply_binary_override(program: str) -> str:
    """Swap a program's executable for a user binary-path override.

    Given ``program`` (e.g. ``"aider --foo"`` or ``"/usr/bin/codex"``), resolve
    which provider claims it and look up that provider's binary override
    (settings ``coding_cli.binary_paths[name]`` / env
    ``MINDFLOCK_PROVIDER_BIN_<NAME>``). If an override is set, replace only the
    executable token (keeping any trailing args); otherwise return ``program``
    unchanged — so with no override the generated launcher is byte-identical to
    the pre-override behaviour.

    Best-effort: any resolution error leaves ``program`` untouched.
    """
    if not program:
        return program
    try:
        from . import resolve
        from .config import binary_override

        rest = program_args(program)
        override = binary_override(getattr(resolve(program), "name", "") or "")
        if not override:
            return program
        return " ".join([override, *rest])
    except Exception:  # noqa: BLE001 — never break launch over an override lookup
        return program


def env_assignments(env) -> str:
    """``K=V K2=V2`` shell prefix assignments for ``env`` (a mapping or
    ``((k, v), …)``; sorted by name, values shell-quoted), or ``""``.

    Put in front of a command they apply to that command alone — how a
    provider's ``[launch] env`` rides on every launch path without touching
    the tmux session's env. Sorted, so a generated script is byte-stable."""
    if not env:
        return ""
    items = env.items() if hasattr(env, "items") else env
    return " ".join(
        "%s=%s" % (k, shlex.quote(str(v))) for k, v in sorted(dict(items).items())
    )


#: What a launcher script (run inside the session's tmux pane, from the
#: session's folder) puts for an env value's ``{session}`` / ``{worktree}``:
#: the pane's own tmux session (``-t "$TMUX_PANE"``, never a bare ``tmux``,
#: which answers for whichever session was used last) and the folder.
_RUNTIME_SESSION = '$(tmux display-message -p -t "$TMUX_PANE" "#S" 2>/dev/null)'
_RUNTIME_WORKTREE = "$PWD"


def runtime_env_assignments(env) -> str:
    """:func:`env_assignments`, with a value's ``{session}`` / ``{worktree}``
    expanded by the shell at launch (:data:`_RUNTIME_SESSION`,
    :data:`_RUNTIME_WORKTREE`). Such a value is double-quoted with its
    literal parts escaped; every other value is exactly as
    :func:`env_assignments` writes it, so a launcher without placeholders is
    byte-identical."""
    from .config import ENV_SESSION, ENV_WORKTREE

    if not env:
        return ""
    items = env.items() if hasattr(env, "items") else env
    out = []
    for k, v in sorted(dict(items).items()):
        v = str(v)
        if ENV_SESSION not in v and ENV_WORKTREE not in v:
            out.append("%s=%s" % (k, shlex.quote(v)))
            continue
        parts = []
        for i, chunk in enumerate(v.split(ENV_SESSION)):
            if i:
                parts.append(_RUNTIME_SESSION)
            parts.append(
                _RUNTIME_WORKTREE.join(_dq_escape(c) for c in chunk.split(ENV_WORKTREE))
            )
        out.append('%s="%s"' % (k, "".join(parts)))
    return " ".join(out)


def launch_program(
    program: str,
    spec: LauncherSpec,
    skip_permissions: bool = False,
    with_prompt: bool = False,
) -> str:
    """The executable (plus the caller's trailing args) a launch should run.

    Most CLIs are their own interactive entry point, so the program string is
    used verbatim (with a user binary-path override swapped in). Some are not:
    goose opens a chat with ``goose session``, cline needs ``cline -i``, and
    antigravity's binary is ``agy``. Those providers report the real command in
    :attr:`LauncherSpec.command`, which replaces the executable token here while
    keeping any args the caller appended to the program string.

    A spec's ``fixed_args`` (the provider's updater switches) follow the
    command, and its ``env`` — plus ``skip_perms_env`` when
    ``skip_permissions`` — goes in front as prefix assignments (an env
    value's ``{session}`` / ``{worktree}`` expanded at launch:
    :func:`runtime_env_assignments`). ``with_prompt``: this launch carries
    the prompt as an argument, so the spec's ``prompt_subcommand`` goes right
    after the executable. A spec without them returns exactly the command, as
    before.
    """
    from .config import insert_subcommand

    sub = tuple(getattr(spec, "prompt_subcommand", ()) or ()) if with_prompt else ()
    if not spec.command:
        word = program_word(insert_subcommand(apply_binary_override(program), sub))
    else:
        rest = program_args(program)
        word = program_word(insert_subcommand(" ".join([spec.command, *rest]), sub))
    if spec.fixed_args:
        word = "%s %s" % (word, " ".join(shlex.quote(str(a)) for a in spec.fixed_args))
    env = dict(spec.env or ())
    if skip_permissions:
        env.update(dict(spec.skip_perms_env or ()))
    prefix = runtime_env_assignments(env)
    return "%s %s" % (prefix, word) if prefix else word


def _dq_escape(text: str) -> str:
    """``text`` safe inside a shell double-quoted string."""
    for ch in ("\\", '"', "$", "`"):
        text = text.replace(ch, "\\" + ch)
    return text


def seed_by_keys_function(
    prompt_path: str, fn_name: str = SEED_FN, ready_pattern: str = ""
) -> str:
    """A shell function that TYPES the seed prompt into the agent's tmux pane.

    The fallback for a CLI that declares no ``prompt_arg`` — aider, goose,
    kiro, kimi, zcode… take their first instruction interactively, so
    a session on one of them would otherwise start idle and the ingested ticket would just
    sit there unread. Passing the prompt as argv is still strongly preferred (no
    race, no readiness wait) and is what every ``prompt_arg`` provider does; this
    exists so the CLIs that can't are seeded at all rather than not at all.

    Two details make it survive real TUIs:

    * It waits for the pane to stop changing before typing, so the text is not
      swallowed by a splash screen or a still-drawing layout. The wait is capped
      (~60s) and a stable, non-empty pane breaks out early.
    * It pastes through a named tmux buffer with bracketed paste (``-p``) rather
      than ``send-keys -l``. A multi-line prompt sent as literal keys would have
      every newline read as "submit", firing the ticket at the agent one line at
      a time; a bracketed paste arrives as one block, and the explicit ``Enter``
      after it is what submits.

    With a ``ready_pattern`` (the provider's ``[launch] ready_pattern``) the
    wait is for that positive marker — the CLI's input box — instead: a quiet
    second is not "ready" (aider 0.86 sat still while loading, the paste went
    into the raw terminal, and each line of the ticket was sent as its own
    turn), and an animated banner never goes quiet. If the marker never shows,
    :data:`_SEED_READY_QUIET_TICKS` quiet seconds (or the cap) still type it.

    Every step is best-effort (``|| return 0``): no tmux, no ``TMUX_PANE``, or a
    refused paste all leave the session running with the prompt still on disk.

    Uses only double quotes — callers embed the result in a single-quoted
    ``bash -ilc '…'`` string, where a single quote would turn into ``'"'"`` soup.
    """
    path = shlex.quote(shell_path(prompt_path))
    if ready_pattern:
        wait = (
            "  local prev= cur= i=0 q=0\n"
            f"  while [ $i -lt {_SEED_WAIT_TICKS} ]; do\n"
            "    sleep 1\n"
            '    cur=$(tmux capture-pane -p -t "$TMUX_PANE" 2>/dev/null)\n'
            f'    printf "%s\\n" "$cur" | grep -Eq -e "{_dq_escape(ready_pattern)}" && break\n'
            '    cur=$(printf "%s" "$cur" | tr -dc "[:graph:]")\n'
            '    if [ -n "$cur" ] && [ "$cur" = "$prev" ]; then q=$((q+1)); else q=0; fi\n'
            f"    [ $q -ge {_SEED_READY_QUIET_TICKS} ] && break\n"
            "    prev=$cur\n"
            "    i=$((i+1))\n"
            "  done\n"
        )
    else:
        wait = (
            "  local prev= cur= i=0\n"
            f"  while [ $i -lt {_SEED_WAIT_TICKS} ]; do\n"
            "    sleep 1\n"
            '    cur=$(tmux capture-pane -p -t "$TMUX_PANE" 2>/dev/null | tr -dc "[:graph:]")\n'
            '    [ -n "$cur" ] && [ "$cur" = "$prev" ] && break\n'
            "    prev=$cur\n"
            "    i=$((i+1))\n"
            "  done\n"
        )
    return (
        f"{fn_name}() {{\n"
        '  [ -n "$TMUX_PANE" ] || return 0\n'
        + wait
        + f"  tmux load-buffer -b {_SEED_BUFFER} {path} 2>/dev/null || return 0\n"
        f'  tmux paste-buffer -b {_SEED_BUFFER} -p -d -t "$TMUX_PANE" 2>/dev/null || return 0\n'
        "  sleep 1\n"
        '  tmux send-keys -t "$TMUX_PANE" Enter 2>/dev/null || true\n'
        "}\n"
    )


def oom_score_adj() -> int:
    """The ``oom_score_adj`` launches give themselves: :data:`OOM_SCORE_ADJ`,
    or ``MINDFLOCK_OOM_SCORE_ADJ`` when set to an integer (clamped to 1000;
    ``0`` or below = off, returned as 0). Garbage reads as the default."""
    raw = os.environ.get("MINDFLOCK_OOM_SCORE_ADJ", "").strip()
    if not raw:
        return OOM_SCORE_ADJ
    try:
        value = int(raw)
    except ValueError:
        return OOM_SCORE_ADJ
    return max(0, min(1000, value))


def oom_score_line() -> str:
    """One shell statement raising the running shell's own ``oom_score_adj``
    (see :data:`OOM_SCORE_ADJ`), or ``""`` when turned off.

    POSIX sh, bash and zsh alike, and silent wherever it can't apply: no
    ``/proc`` (macOS), a read-only ``/proc``, or a write the kernel refuses
    (only a value below the process's floor — 0 unless something privileged
    set one — needs privilege; this one is positive). The brace
    group is what makes it silent: ``echo … > f 2>/dev/null`` reports a failed
    ``> f`` before the ``2>`` applies. A builtin ``echo`` writes from the shell
    itself, so ``/proc/self`` is the shell that goes on to start the CLI.

    Native Windows: ``""`` — there is no OOM killer to volunteer for (Git
    Bash's emulated ``/proc`` accepts the write and nothing reads it), so the
    launch carries no statement that does nothing."""
    if compat.IS_WINDOWS:
        return ""
    value = oom_score_adj()
    if value <= 0:
        return ""
    return "{ echo %d >/proc/self/oom_score_adj; } 2>/dev/null || :" % value


def oom_score_prefix() -> str:
    """:func:`oom_score_line` as a prefix for a one-line command (``"…; "``),
    or ``""`` when turned off."""
    line = oom_score_line()
    return line + "; " if line else ""


def unless_killed(cmd: str) -> str:
    """The body of a ``|| …`` fallback that does NOT run after a SIGKILL.

    ``a || b`` runs ``b`` whenever ``a`` fails — including when ``a`` ran for
    an hour and the OOM killer took it. Every resume chain's fallbacks (retry
    the resume, then start fresh — re-seeded, for a CLI that takes its prompt
    as an argument) exist for a resume that FAILED, so after
    :data:`KILLED_EXIT_CODE` they pass the status through instead: the
    command's own exit code stays 137 for the launch wrapper's exit marker,
    and the relaunch waits for memory (:mod:`backend.web.core.revive`).
    ``(exit N)`` sets the status without leaving the shell, so a wrapper's
    trailing ``echo $? > marker`` still runs."""
    k = KILLED_EXIT_CODE
    return "if [ $? -eq %d ]; then (exit %d); else %s; fi" % (k, k, cmd)


#: What the chain prints when it stops instead of starting fresh. One short
#: line: the start guard reads the CLI's error as the END of the screen, a
#: few lines of slack at most (``start_failures.EXIT_AFTER_LINES``).
NO_FRESH_NOTE = (
    "[mindflock] could not start for a reason outside the task; "
    "no fresh session started"
)


def unless_start_failed(cmd: str) -> str:
    """``cmd`` (a resume chain's last resort: start FRESH), run only when the
    resume did not fail for a reason outside the task.

    The launch wrapper names a check script in ``$MINDFLOCK_START_CHECK``
    (:mod:`backend.providers.start_check`); it exits 0 when the pane shows
    one of the CLI's declared start failures. Then nothing is started: the
    screen stays, the status is 1 (not a clean quit, so the next start
    resumes), and the web server's start guard takes it from there. No
    variable, or a check that fails for any reason: ``cmd`` runs, as before.
    Double quotes only, so it can sit inside the provisioned launcher's
    single-quoted ``bash -ilc '…'``."""
    from .start_check import ENV

    return 'if [ -n "$%s" ] && sh "$%s"; then echo "%s"; (exit 1); else %s; fi' % (
        ENV,
        ENV,
        NO_FRESH_NOTE,
        cmd,
    )


def env_exports(env) -> str:
    """``export K=V`` lines for ``env`` (sorted, values shell-quoted), or ``""``.

    Sorted so the generated script is byte-stable across runs — the launcher is
    golden-tested and a dict-order change must not read as a behaviour change.
    """
    if not env:
        return ""
    return "".join(
        "export %s=%s\n" % (k, shlex.quote(str(v))) for k, v in sorted(env.items())
    )


def local_overlay(program: str) -> tuple[dict, tuple]:
    """``(env, launch_args)`` pointing ``program`` at the user's local model.

    ``({}, ())`` when local models are off, unconfigured, or unsupported for this
    CLI — so every launch path can apply the result unconditionally. Imported
    lazily and defensively: a settings read must never break a launch.
    """
    try:
        from . import local_models

        return local_models.launch_overlay(program)
    except Exception:  # noqa: BLE001
        return {}, ()


def _spent_model_args(program: str, profile_id: str, args) -> tuple:
    """``--model opus`` while this account's usual model is used up
    (:mod:`backend.providers.model_spent`, recorded by the model-downshift
    sweep), so the launch doesn't bounce off the same limit notice. Rides
    with the profile's flags because every launch path (first start,
    relaunch, launcher rewrite, the standalone command) asks for those. A
    session's own ``--model`` comes after them and wins (the CLI takes the
    last); a profile's model pin is in ``args`` and wins here. Never with
    local models on: a model flag there is what keeps the session on this
    machine."""
    try:
        l_env, l_args = local_overlay(program)
        if l_env or l_args:
            return ()
        from types import SimpleNamespace

        from . import model_spent
        from . import resolve as _resolve

        provider = _resolve(program)
        inst = SimpleNamespace(ProfileId=profile_id or "")
        return tuple(model_spent.launch_args(provider, inst, tuple(args)))
    except Exception:  # noqa: BLE001 — a hint, never a reason a launch fails
        return ()


def _session_model_args(program: str, model: str) -> tuple:
    """The provider's ``session_model_args(model)`` for ``program``, or ``()``.
    Never raises: a model flag is a hint, never a reason a launch fails."""
    try:
        from . import resolve as _resolve

        return tuple(_resolve(program).session_model_args(model.strip()))
    except Exception:  # noqa: BLE001
        return ()


def profile_overlay(
    program: str, profile_id: str = "", model: str = ""
) -> tuple[dict, tuple]:
    """``(env, launch_args)`` running ``program`` under an auth profile.

    ``profile_id`` is the session's stored id (``""`` = inherit the global
    default profile; ``"default"`` = explicitly none — see
    :mod:`backend.providers.auth_profiles`); ``model`` is the session's own
    model override of the profile's pin. Same contract and same defensive
    posture as :func:`local_overlay`: ``({}, ())`` means "behave exactly as
    before", and a settings read must never break a launch.
    """
    try:
        from . import auth_profiles

        env, args = auth_profiles.launch_overlay(program, profile_id, model)
    except Exception:  # noqa: BLE001
        return {}, ()
    if not env and not args and (model or "").strip():
        # No account route carried the session's model (a CLI the routing
        # tables don't know): the provider's own declared launch flag
        # (``[launch] model_args``) does. () for a CLI without one, so every
        # existing launch is unchanged.
        args = _session_model_args(program, model)
    args = tuple(args) + _spent_model_args(program, profile_id, args)
    if args:
        # Local models outrank an auth profile, on every launch path. The env
        # halves already resolve that way (callers merge ``{**prof, **local}``),
        # but the FLAG halves only concatenate — and a profile's ``-m``/
        # ``--model`` landing after the local overlay's would win on every CLI
        # that takes the last flag, quietly routing an on-machine session out
        # to a gateway. Dropping the profile's routing flags when local models
        # are live keeps the one flag the privacy story can't lose.
        try:
            if local_overlay(program)[1]:
                args = ()
        except Exception:  # noqa: BLE001 — a settings read must never block a launch
            pass
    return env, args


def launch_command(
    program: str,
    prompt_path: str = "",
    *,
    skip_permissions: bool = False,
    launch_args: Sequence[str] = (),
    spec: Optional[LauncherSpec] = None,
) -> tuple[str, str]:
    """A one-shot launch of ``program``, seeded with the prompt at ``prompt_path``.

    Returns ``(preamble, command)``: ``preamble`` is shell to emit *before*
    ``command`` (the keystroke-seeder function definition, or ``""``), and
    ``command`` starts the CLI. ``$?`` after ``command`` is the CLI's own exit
    code in both shapes, so callers can keep inspecting it.

    This is the *standalone* launch — one fresh start, no resume chain and no
    restart loop; :func:`backend.session.provisioned.write_launcher` builds the
    long-lived variant for engine sessions. ``prompt_path`` is used verbatim, so
    pass an absolute path when the caller's cwd is not the prompt's directory.
    """
    spec = spec if spec is not None else spec_for(program)
    with_prompt = bool(prompt_path and spec.prompt_arg)
    base = launch_program(
        program, spec, skip_permissions=skip_permissions, with_prompt=with_prompt
    )
    # Local-model routing (Ollama / LM Studio / any OpenAI-compatible server):
    # its flags ride on the base command and its env is exported in the preamble,
    # so the CLI talks to localhost and nothing leaves the machine. Empty when
    # the feature is off. The auth-profile overlay composes the same way (this
    # standalone path has no per-session pin, so it runs under the app-wide
    # default profile).
    local_env, local_args = local_overlay(program)
    prof_env, prof_args = profile_overlay(program)
    args = tuple(local_args) + tuple(prof_args) + tuple(launch_args)
    if args:
        base = "%s %s" % (base, " ".join(shlex.quote(str(a)) for a in args))
    if skip_permissions and spec.skip_perms_flag:
        base = "%s %s" % (base, spec.skip_perms_flag)
    # On a key collision the LOCAL overlay wins, here and on every other launch
    # path: local models are the privacy feature, and an auth profile quietly
    # re-routing a session off the machine is the one outcome that story cannot
    # afford.
    # The OOM score goes first, so everything after it — the CLI and all it
    # runs — inherits it (see OOM_SCORE_ADJ).
    oom = oom_score_line()
    preamble = (oom + "\n" if oom else "") + env_exports({**prof_env, **local_env})
    if not prompt_path:
        return preamble, base
    if spec.prompt_arg:
        seed = spec.prompt_arg.format(
            prompt=f'"$(cat {shlex.quote(shell_path(prompt_path))})"'
        )
        return preamble, "%s %s" % (base, seed)
    # No prompt argument: background the keystroke seeder and run the CLI in the
    # foreground. `seeder & cli` keeps $? pointing at the CLI.
    seeder = seed_by_keys_function(
        prompt_path, ready_pattern=getattr(spec, "ready_pattern", "")
    )
    return preamble + seeder, "%s & %s" % (SEED_FN, base)
