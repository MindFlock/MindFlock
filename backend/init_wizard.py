"""``mindflock init`` — the guided first run, so nobody has to sequence it by hand.

Getting from a fresh install to a first agent session takes four things, in
order: the host dependencies (tmux, a coding-agent CLI), that CLI actually
*logged in*, a folder to work in, and a running server. The README spells them
out as prose, which leaves a stranger to work out which of them are already
true on their machine — and the one that hurts most is invisible: an agent CLI
that is installed but never authenticated starts a session whose terminal sits
on a login screen forever, looking like MindFlock hung.

Every terminal door tells the same story: THREE steps to a first agent —
install the tools, sign in to your agent, pick a project folder — rendered by
one function (:func:`steps_block`, ✓/✗ per step and a "← you are here" marker)
and closed by exactly ONE next action (:func:`next_action`). install.sh prints
it through ``mindflock init --steps``, ``mindflock init`` ends on it, and the
top of ``mindflock serve`` prints it with step 3 the boxed browser address.
"You're set." appears only when all three are done; the agent's sign-in
counts as required (the web checklist's reading, :mod:`backend.web.core.
setup_steps` ``doctor_progress``), so a signed-out agent never reads as ready.

:func:`report` is the non-interactive half: the serve banner (see
:mod:`backend.web.run`) and a piped-stdin ``init``. That call site sets the
rules — the desktop app auto-starts the server and polls its port, so run.py
prints this from a background thread that cannot delay the bind, and nothing
here prompts (nobody is watching that thread's stdin) or raises (a report that
blew up would throw a traceback across the boot banner). The swallow in
:func:`report` is the only place that degrades this text: the boot path
deliberately keeps no fallback copy of it to rot out of sync.

:func:`run` is the interactive wizard behind ``mindflock init`` (and
``mindflock serve --setup``): the app's first run in a terminal (SPEC §10.5).
It asks the card's questions in the card's order and with its defaults —
who does the work, how much it asks, which project, what it should do first
— and ends by starting that session through the server, the same ``POST
/api/instances`` the card's Start sends. Between the agent and the project
it reuses the doctor's own fix loop (:func:`backend.cli._fix_checks`)
limited to the ``run`` group — installing tmux and the agent, and signing
the agent in, are doctor checks that already carry runnable commands — so
nothing optional (Tailscale, GitHub, the MTU…) is ever offered on a first
run, and a second copy of that confirm-run-re-probe dance can't drift from
the first one.

"First computer, or join one you already have?" (:mod:`backend.onboarding`)
is asked BEFORE the agent sign-in, because joining brings the default agent,
the GitHub token and ticket sources along — but only when another MindFlock
answers on this tailnet (:func:`_mindflock_peer_nearby`); everyone else sees
``mindflock join`` in the block's closing line instead of a returning-user
question on screen one.

Nothing here marks a checklist step by hand. Each step is marked by the
backend hook that observes the thing itself — the doctor run this wizard
performs marks "Install the tools" and "Sign in to your agent"; the first
session create marks "Start your first agent" — so finishing the wizard
without starting anything leaves the app's own first-run surfaces in place.
"""

from __future__ import annotations

import os
import sys
import time
from typing import TYPE_CHECKING, List, Optional, TextIO

if TYPE_CHECKING:
    from backend.doctor import Check

__all__ = ["report", "run"]

#: How many folders the wizard offers to choose from, and how many the
#: (much terser) first-run report lists. Long enough to contain the repo the
#: user meant, short enough to stay a glance rather than a page.
_MAX_CANDIDATES = 8
_REPORT_CANDIDATES = 5

#: Stop re-asking which folder to use after this many unusable answers, so a
#: scripted stdin that keeps answering nonsense can never trap the wizard in a
#: loop nobody is watching.
_MAX_REPO_PROMPTS = 5

#: Stand-in seed prompt for the copy-pasteable ``mindflock new`` line. A concrete
#: task reads as an example; ``-p "…"`` reads as syntax to decode.
_EXAMPLE_PROMPT = "add a test for the login flow"


# --------------------------------------------------------------------------- #
# Probes — every one of these degrades instead of raising, because both entry
# points run on paths (a server boot, a CLI a stranger just installed) where an
# exception costs far more than a missing line of advice.
# --------------------------------------------------------------------------- #
def _stdin_is_tty() -> bool:
    """True when stdin can be prompted at all.

    Mirrors the guard in :func:`backend.cli._fix_checks`: without it a piped or
    closed stdin turns every prompt into an instant EOF, and a stdin that is
    open but unattended (the desktop app's spawn) turns it into a wait with
    nothing on screen to explain what it is waiting for."""
    try:
        return bool(sys.stdin.isatty())
    except Exception:  # noqa: BLE001 — exotic stdin replacements
        return False


def _doctor_checks(group: str = "") -> List["Check"]:
    """Every doctor result (or only ``group``'s), or ``[]`` when the doctor
    itself could not run.

    The wizard reports what it can: a broken import or a probe that blows up
    costs the dependency table, not the rest of the setup."""
    try:
        from backend import doctor

        return list(doctor.run_checks(group) if group else doctor.run_checks())
    except Exception:  # noqa: BLE001 — no checks is survivable; a traceback isn't
        return []


def _remembered_repo() -> str:
    """``general.last_repo_path`` — the folder the most recent session or wizard
    run used — or ``""``. Never raises: an unreadable settings store just means
    we have no memory to rank the suggestions with."""
    try:
        from backend.config.settings import load_settings

        return str(load_settings().general.last_repo_path or "")
    except Exception:  # noqa: BLE001 — advisory only
        return ""


def _remember_repo(path: str) -> None:
    """Persist the picked folder as ``general.last_repo_path`` so the New Session
    dialog and the ``/api/repos/suggest`` ranking both start where the user just
    said they work. Never raises — a read-only settings store costs the memory,
    not the setup that earned it."""
    try:
        from backend.config import settings as settings_mod

        settings_mod.update_settings(general={"last_repo_path": path})
    except Exception:  # noqa: BLE001 — a store we can't write is not a setup failure
        pass


def _is_git_worktree(path: str) -> bool:
    """True when MindFlock will treat ``path`` as a git-backed folder.

    Asks git itself (``rev-parse --is-inside-work-tree``, via
    :mod:`backend.web.core.git_ops`) because that is the same question the
    session-create path asks (:func:`backend.web.core.plain_repo._prepare_plain_repo`
    calls the very same probe). A SUBDIRECTORY of a repo carries no ``.git`` of
    its own, so testing for that entry would tell someone standing in
    ``~/code/foo/src`` that diff, commit and PR are off — and then hand them a
    session with all three on. The probe lives under the web extras like the
    picker does, so its absence degrades to the cheap existence test rather than
    to no answer at all."""
    try:
        from backend.web.core.git_ops import _is_git_repo

        return bool(_is_git_repo(path))
    except Exception:  # noqa: BLE001 — no web extras, or git itself unlaunchable
        return os.path.exists(os.path.join(path, ".git"))


def _candidate_repos(limit: int = _MAX_CANDIDATES) -> List[dict]:
    """Folders to offer as the working repo, best first. Never raises.

    The picker backs ``GET /api/repos/suggest`` and therefore lives under
    :mod:`backend.web.core`, so it is imported lazily and its absence is
    survivable: an install without the web extras must still be able to finish
    this wizard, and "the folder you are standing in" is enough to do that."""
    remembered = _remembered_repo()
    recent = [remembered] if remembered else []
    found: List[dict] = []
    try:
        from backend.web.core.repo_picker import suggest_repos

        found = [
            dict(s)
            for s in suggest_repos(recent_paths=recent, cwd=os.getcwd(), limit=limit)
        ]
    except Exception:  # noqa: BLE001 — no web extras, or a scan that hit a bad mount
        found = []
    try:
        # The app's order (GET /api/repos/recent): the git repos most
        # recently changed first, then any plain folder.
        from backend.web.core.project_pick import with_activity

        found = with_activity(found)
    except Exception:  # noqa: BLE001 — the picker's own order is fine too
        pass
    return found[:limit] if found else _fallback_candidates(recent)


def _fallback_candidates(recent: List[str]) -> List[dict]:
    """The suggestion list we can build without the picker: the remembered folder
    and the current directory, in the picker's own wire shape so callers never
    have to care which one they got. ``is_git`` comes from the same probe the
    picker uses, so a folder does not change its answer depending on which of the
    two lists the user is looking at."""
    out: List[dict] = []
    seen: set[str] = set()
    for raw, source in [(p, "recent") for p in recent] + [(os.getcwd(), "cwd")]:
        try:
            path = os.path.realpath(os.path.expanduser(raw))
        except Exception:  # noqa: BLE001 — an unresolvable path is simply not offered
            continue
        if path in seen or not os.path.isdir(path):
            continue
        seen.add(path)
        out.append(
            {
                "path": path,
                "name": os.path.basename(path) or path,
                "is_git": _is_git_worktree(path),
                "source": source,
            }
        )
    return out


def _git_note(candidate: dict) -> str:
    """The one-word status shown beside a candidate folder. Plain "no git yet"
    rather than silence, because a non-git folder still works — it just works
    without diff, commit and PR."""
    return "git repo" if candidate.get("is_git") else "no git yet"


# --------------------------------------------------------------------------- #
# The three steps — ONE block every terminal door prints (install.sh via
# `mindflock init --steps`, `mindflock init`, the top of `mindflock serve`) and
# the one next-action line every door (doctor included) ends on.
# --------------------------------------------------------------------------- #
#: The address the browser door is on when nothing says otherwise.
DEFAULT_URL = "http://127.0.0.1:8765"

#: An agent's name as people know it (the provider id otherwise).
_AGENT_NAMES = {
    "claude": "Claude Code",
    "codex": "Codex",
    "aider": "Aider",
    "opencode": "OpenCode",
    "antigravity": "Antigravity",
    "cline": "Cline",
    "goose": "Goose",
    "copilot": "GitHub Copilot",
    "gemini": "Gemini CLI",
    "cursor": "Cursor CLI",
    "kiro": "Kiro CLI",
    "grok": "Grok Build",
    "devin": "Devin",
    "droid": "Factory Droid",
    "qoder": "Qoder",
    "codebuddy": "CodeBuddy Code",
    "qwen": "Qwen Code",
    "kimi": "Kimi Code",
    "minimax-code": "MiniMax Code",
    "openclaude": "OpenClaude",
    "autohand": "Autohand Code",
    "ante": "Ante",
    "mimo-code": "MiMo Code",
    "pi": "Pi",
    "omp": "Oh My Pi",
    "prime-agent": "Prime Agent",
    "qoder-cn": "Qoder CN",
    "amp": "Amp",
    "auggie": "Auggie",
    "kilo": "Kilo Code",
    "crush": "Crush",
    "freebuff": "Freebuff",
    "continue": "Continue CLI",
    "mistral-vibe": "Mistral Vibe",
    "rovo": "Rovo Dev",
    "hermes": "Hermes Agent",
    "openclaw": "OpenClaw",
    "muse": "Muse Code",
    "dsh": "DeepSeek Harness",
    "zcode": "ZCode",
    "jcode": "jcode",
    "reasonix": "Reasonix",
    "command-code": "Command Code",
    "trae": "TRAE CLI",
}

#: A tool's name on the "Install the tools" row (check id → name).
_TOOL_NAMES = {"git": "git", "tmux": "tmux", "herdr": "herdr", "node": "Node.js"}

#: Step titles — the web checklist's words for steps 1 and 2 (setup_steps).
STEP_TITLES = ("Install the tools", "Sign in to your agent", "Pick a project folder")

OPTIONAL_LINE = (
    "Optional, later: GitHub, ticket sources, phone. "
    "Already use MindFlock elsewhere? mindflock join"
)


def agent_name(provider: str) -> str:
    """``"Claude Code"`` for ``claude``; the provider id for anything unknown."""
    return _AGENT_NAMES.get(provider or "", provider or "your agent")


def _tool_name(c: "Check") -> str:
    if c.id == "agent-cli":
        return agent_name(c.provider)
    return _TOOL_NAMES.get(c.id, c.label)


def _plain(text: str) -> str:
    """A fix line without the backticks a web page renders as code."""
    return (text or "").replace("`", "")


def sign_in_hint(auth: Optional["Check"]) -> str:
    """How to sign the default agent in, as one plain instruction."""
    if auth is None:
        return "sign in to your agent"
    cmd = (auth.cmd or "").strip()
    if cmd and "login" in cmd:
        return "run %s" % cmd
    if cmd:
        quit_ = "type /exit" if cmd == "claude" else "quit it"
        return "run %s, sign in, then %s" % (cmd, quit_)
    return _plain(auth.fix) or "sign in from inside %s" % agent_name(auth.provider)


def readiness(checks: List["Check"], folder: str = "") -> dict:
    """Where the three steps stand, from a doctor run (``run`` group at least)
    and the project folder (``""`` = not picked yet).

    ``tools``: no ``run`` row other than the sign-in fails. ``sign_in``: the
    default agent is installed and its sign-in row is not a warning (a CLI
    with nothing to probe counts as signed in — the web checklist's reading).
    Never raises."""
    run = [c for c in checks if getattr(c, "group", "") == "run"]
    tools = [c for c in run if c.id != "agent-auth"]
    missing = [c for c in tools if c.status == "fail"]
    cli = next((c for c in run if c.id == "agent-cli"), None)
    auth = next((c for c in run if c.id == "agent-auth"), None)
    provider = (cli.provider if cli else "") or (auth.provider if auth else "")
    # A row the doctor did not return is not held against the user (every
    # real run returns both; a narrowed probe list may not).
    signed_in = (cli is None or cli.status != "fail") and (
        auth is None or auth.status not in ("warn", "fail")
    )
    # The home folder (or one above it) is never the project, even when it
    # was remembered (a `mindflock new` run there): step 3 is still to do,
    # and its note says why instead of "run git init there".
    wide = ""
    if folder:
        from backend.fsutil import home_reach

        if home_reach(folder):
            wide, folder = folder, ""
    return {
        "checked": bool(run),
        "tools": bool(run) and not missing,
        "missing": missing,
        "installable": [c for c in missing if c.install and (c.pkg or c.cmd)],
        "have": [c for c in tools if c.status != "fail"],
        "sign_in": signed_in,
        "auth": auth,
        "agent": agent_name(provider),
        "folder": folder,
        "folder_wide": wide,
        "folder_git": bool(folder) and _is_git_worktree(folder),
        "done": bool(run) and not missing and signed_in and bool(folder),
    }


def _names(cs: List["Check"]) -> str:
    return ", ".join(dict.fromkeys(_tool_name(c) for c in cs))


def next_action(st: dict, door: str, url: str = DEFAULT_URL) -> str:
    """The ONE line a door ends on. ``door``: ``install`` | ``init`` |
    ``doctor``. (``serve`` ends on its boxed address instead.)"""
    again = ". Then run mindflock init again." if door == "init" else ""
    if door == "install" and not st["done"]:
        return "Next: run mindflock init"
    if not st["checked"]:
        return "Next: run mindflock doctor again (the check could not run)"
    if not st["tools"]:
        n = len(st["installable"])
        if n and n == len(st["missing"]):
            return (
                "Next: mindflock doctor --fix installs the %d missing tool%s (%s)%s"
                % (
                    n,
                    "" if n == 1 else "s",
                    _names(st["missing"]),
                    again,
                )
            )
        if door == "doctor":
            return "Next: fix the ✗ lines above, then run mindflock doctor again"
        return "Next: mindflock doctor shows how to install %s%s" % (
            _names(st["missing"]),
            again,
        )
    if not st["sign_in"]:
        return "Next: sign in to %s — %s%s" % (
            st["agent"],
            sign_in_hint(st["auth"]),
            again,
        )
    if not st["folder"]:
        if door == "init":
            return "Next: run mindflock init again and type the path to your project folder"
        return "Next: run mindflock init to pick your project folder"
    return 'Next: mindflock serve, then open %s and click "+ New session"' % url


def _box(lines: List[str]) -> List[str]:
    width = max(len(s) for s in lines)
    out = ["  ┌" + "─" * (width + 2) + "┐"]
    out += ["  │ " + s.ljust(width) + " │" for s in lines]
    out.append("  └" + "─" * (width + 2) + "┘")
    return out


def _home_reach(path: str) -> str:
    from backend.fsutil import home_reach

    try:
        return home_reach(path)
    except (OSError, ValueError):
        return ""


def _wide_note(path: str) -> str:
    """Step 3's note for the home folder (or one above it): never "run git
    init there", which would make one project of everything the person has."""
    what = (
        "your whole home folder"
        if _home_reach(path) == "home"
        else "above your home folder"
    )
    return "%s is %s — cd into your project's folder, or pick a repo" % (path, what)


def steps_block(
    st: dict,
    door: str,
    *,
    url: str = DEFAULT_URL,
    suggestion: Optional[dict] = None,
) -> List[str]:
    """The three steps with ✓/✗ and a "← you are here" marker on the first one
    still to do. ``door``: ``install`` | ``init`` | ``serve``. ``serve``'s
    step 3 is the boxed browser address (the page walks through the rest);
    ``suggestion`` is the folder to propose when none is picked yet."""
    if st["done"]:
        head = "You're set."
    elif door == "serve":
        head = "Three steps to your first agent:"
    else:
        head = "MindFlock is installed. Three steps to your first agent:"
    if not st["checked"]:
        tools_note = "the check could not run — mindflock doctor has the details"
    elif st["tools"]:
        tools_note = _names(st["have"])
    else:
        tools_note = "missing " + _names(st["missing"])
    if st["sign_in"]:
        sign_note = st["agent"]
    elif not st["tools"]:
        sign_note = "after the tools"
    else:
        sign_note = sign_in_hint(st["auth"])
    if st["folder"] and not st.get("folder_git", True):
        folder_note = "%s has no git yet — run git init there, or pick a repo" % (
            st["folder"]
        )
    elif st["folder"]:
        folder_note = st["folder"]
    elif st.get("folder_wide"):
        folder_note = _wide_note(st["folder_wide"])
    elif suggestion and suggestion.get("path"):
        if _home_reach(suggestion["path"]):
            folder_note = _wide_note(suggestion["path"])
        elif suggestion.get("is_git"):
            folder_note = "e.g. %s" % suggestion["path"]
        else:
            folder_note = (
                "%s has no git yet — run git init there, or pick a repo"
                % suggestion["path"]
            )
    else:
        folder_note = ""
    rows = [
        (st["tools"], STEP_TITLES[0], tools_note),
        (st["sign_in"], STEP_TITLES[1], sign_note),
        (bool(st["folder"]), STEP_TITLES[2], folder_note),
    ]
    here = next((i for i, r in enumerate(rows) if not r[0]), -1)
    width = max(len(r[1]) for r in rows)
    out = [head]
    shown = rows[:2] if door == "serve" else rows
    for i, (ok, title, note) in enumerate(shown):
        line = "  %s %d. %s  %s" % ("✓" if ok else "✗", i + 1, title.ljust(width), note)
        if i == here:
            line += "   ← you are here"
        out.append(line.rstrip())
    if door == "serve":
        out += _box(
            [
                "3. Open %s in your browser" % url,
                "   — it walks you through the rest.",
            ]
        )
    out.append("  " + OPTIONAL_LINE)
    return out


# --------------------------------------------------------------------------- #
# The devices question (backend.onboarding) — asked only when it can matter
# --------------------------------------------------------------------------- #
def _plan(checks: List["Check"]) -> Optional[dict]:
    """The devices plan for these checks, or ``None`` when it can't be built
    (only its ``devices`` step is read). Never asks GitHub who the token is
    (no network from here)."""
    try:
        from backend import onboarding

        return onboarding.build_plan(
            onboarding.collect(checks=[c.to_dict() for c in checks], check_user=False)
        )
    except Exception:  # noqa: BLE001 — the plan is advice; the wizard goes on
        return None


def _devices_step(plan: Optional[dict]) -> dict:
    return next((s for s in (plan or {}).get("steps", []) if s["id"] == "devices"), {})


#: How long the wizard waits for another computer on the tailnet to answer
#: as MindFlock before it stops asking "first computer, or join?".
_PEER_PROBE_S = 2.5


def _mindflock_peer_nearby(timeout: float = _PEER_PROBE_S) -> bool:
    """Whether another computer on this tailnet answers as MindFlock — the only
    case where "first computer, or join the one you already have?" is worth a
    first-timer's attention. Same probe as device discovery (the hello path on
    each online peer), run once with a short cap. Never raises: no Tailscale,
    no web extras, or nobody answering all read as "no"."""
    try:
        from backend.web.core import remote

        _self, peers = remote.tailscale_nodes()
        bases = [b for p in peers for b in remote._candidate_bases(p)][:32]
        hello_path = remote.HELLO_PATH
    except Exception:  # noqa: BLE001
        return False
    if not bases:
        return False
    import json
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor, wait

    def _hello(base: str) -> bool:
        try:
            with urllib.request.urlopen(base + hello_path, timeout=timeout) as resp:
                data = json.loads(resp.read(65536) or b"{}")
            return isinstance(data, dict) and data.get("app") == "mindflock"
        except Exception:  # noqa: BLE001 — refused, timeout, TLS, not JSON
            return False

    pool = ThreadPoolExecutor(max_workers=min(16, len(bases)))
    try:
        futures = [pool.submit(_hello, b) for b in bases]
        done, _pending = wait(futures, timeout=timeout + 0.5)
        return any(f.result() for f in done)
    except Exception:  # noqa: BLE001
        return False
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _should_ask_devices(plan: Optional[dict]) -> bool:
    """Ask "first computer, or join?" only while it is unanswered AND another
    MindFlock is on this tailnet; everyone else gets ``mindflock join`` in the
    closing lines instead of a returning-user question on screen one."""
    step = _devices_step(plan)
    if step.get("status") != "todo" or not step.get("ask"):
        return False
    return _mindflock_peer_nearby()


def _ask_devices(plan: Optional[dict]) -> str:
    """Ask Setup's devices question when it hasn't been answered; store the
    answer (``"first"``/``"join"``) and return it — ``""`` when not asked."""
    step = _devices_step(plan)
    if step.get("status") != "todo" or not step.get("ask"):
        return ""
    print()
    print("Another computer on your tailnet runs MindFlock.")
    print(
        "Is this your first computer with MindFlock, or do you already use it on that one?"
    )
    print("  (joining it first brings your settings, GitHub token and ticket sources)")
    try:
        answer = (
            input("\n  [F]irst computer / [j]oin the one I already have: ")
            .strip()
            .lower()
        )
    except (EOFError, KeyboardInterrupt):
        print()
        return ""
    choice = "join" if answer.startswith("j") else "first"
    try:
        from backend import onboarding

        onboarding.set_choice(choice)
    except Exception:  # noqa: BLE001 — an unwritable store costs the memory only
        pass
    if choice == "join":
        print()
        print(
            "  On your other computer: Settings → Your computers → Add a computer (or run"
        )
        print("  mindflock devices bootstrap there). It shows a code; then, here:")
        print("    mindflock devices join COMPUTER CODE")
    return choice


# --------------------------------------------------------------------------- #
# Read-only doors: the serve banner, piped-stdin init, install.sh
# --------------------------------------------------------------------------- #
def _known_folder() -> str:
    """The project folder already picked (``general.last_repo_path``) when it
    still exists, else ``""``."""
    path = _remembered_repo()
    return path if path and os.path.isdir(path) else ""


def report(
    stream: Optional[TextIO] = None, *, serving: bool = False, url: str = DEFAULT_URL
) -> Optional[dict]:
    """Print the three steps for a door that cannot ask anything, and return
    where they stand (``None`` when even that failed).

    ``serving``: the top of ``mindflock serve`` — the steps with the boxed
    browser address as step 3 (or, once all three are done, just the address);
    the doctor runs only its ``run`` probes there. Otherwise the piped-stdin
    ``mindflock init`` summary, ending on its one next action.

    Never prompts, never blocks, never raises — see the module docstring for why
    the server boot path cannot tolerate any of the three. ``stream`` is
    resolved at call time so a caller that swapped ``sys.stdout`` is honored.
    """
    out = stream if stream is not None else sys.stdout
    try:
        return _print_report(out, serving=serving, url=url)
    except Exception:  # noqa: BLE001 — advisory text must never break its caller
        return None


def _print_report(out: TextIO, *, serving: bool, url: str) -> dict:
    checks = _doctor_checks("run" if serving else "")
    folder = _known_folder()
    st = readiness(checks, folder)
    if serving:
        if st["done"]:
            lines = _box(["Open %s in your browser" % url])
        else:
            lines = steps_block(st, "serve", url=url)
    else:
        cands = [] if folder else _candidate_repos(_REPORT_CANDIDATES)
        lines = steps_block(st, "init", suggestion=cands[0] if cands else None)
        lines += ["", next_action(st, "init", url)]
    print("\n".join(lines), file=out)
    return st


def print_steps(door: str = "install", stream: Optional[TextIO] = None) -> int:
    """``mindflock init --steps``: the block + next line for ``door`` (what
    install.sh ends on). Read-only; always exits 0."""
    out = stream if stream is not None else sys.stdout
    try:
        st = readiness(_doctor_checks(), _known_folder())
        lines = steps_block(st, door) + ["", next_action(st, door)]
        print("\n".join(lines), file=out)
    except Exception:  # noqa: BLE001 — an installer's last lines must not crash
        print("Next: run mindflock init", file=out)
    try:
        # WSL only: the Windows drive repair needs the person's password
        # once, so an install says so (nothing is printed anywhere else).
        from backend import wsl_drvfs

        notice = wsl_drvfs.notice_lines()
        if notice:
            print("\n".join([""] + notice), file=out)
    except Exception:  # noqa: BLE001
        pass
    return 0


# --------------------------------------------------------------------------- #
# The app's first run, asked in a terminal (SPEC §10.5: the same questions in
# the same order — agent and how much it asks, project, first task — with the
# same defaults, ending on a started session). The words are the card's
# (frontend/src/lib/onboarding.ts, components/firstrun/Step*.tsx).
# --------------------------------------------------------------------------- #
WELCOME_TITLE = "Welcome to your flock"
WELCOME_LINE = (
    "MindFlock runs coding agents for you, several at once, each on its own branch."
)
AGENT_TITLE = "Who does the work?"
AGENT_LEAD = "Pick the coding agent you have an account for. You can add more later."
ASK_TITLE = "How much should it ask you?"
ASKS_WORDS = "asks before it acts"
NO_ASK_WORDS = "doesn't ask"
ASKS_TIP = "It asks before running commands or editing outside its task."
NO_ASK_TIP = (
    "Faster, but it can change anything in the project. Only for code you trust."
)
PROJECT_TITLE = "Which project?"
#: True whichever folder is picked: only a git project gets a branch.
PROJECT_LEAD = "In a git project the agent works on its own branch, and your folder stays as it is."
#: A folder with no git (the words the web's first-run card used): said before
#: anything starts there.
PLAIN_FOLDER = (
    "This folder is not a git project. The agent would change your files directly."
)
TASK_TITLE = "What should it do first?"
TASK_LEAD = "Say it the way you'd say it to a colleague."
#: The safe first tasks, safest first (as the web's first-run card had them).
SAFE_CHIPS = (
    "Explain how this project fits together",
    "Find and fix a failing test",
    "Improve the README",
)
#: The first tasks for a new, empty project, where there is no code to
#: explain or test yet (the web's first-run card had them too; newcomer judge 5,
#: finding 11).
EMPTY_CHIPS = (
    "Set up a starter app",
    "Add a README that says what this is for",
    "Ask me what to build, then plan it",
)


def chips_for(kind: str) -> tuple:
    """The first-task chips for a project of ``kind`` ("empty", "folder"…)."""
    return EMPTY_CHIPS if kind == "empty" else SAFE_CHIPS


#: The agents shown before the rest, when they are not installed, and how
#: many show (StepAgent.tsx FEATURED / TILE_COUNT).
FEATURED = ("claude", "codex", "gemini", "opencode")
TILE_COUNT = 4
#: "Start an empty project"'s first name (as the web's first-run card named it).
EMPTY_NAME = "my-project"
#: The route a first session starts on: just the agent (RoutePicker
#: JUST_THE_AGENT).
JUST_THE_AGENT = "none"

#: What the project question answers besides a folder.
_EMPTY = ":empty:"
_CLONE = ":clone:"


def _agent_tiles() -> List[dict]:
    """Every agent step 1 can offer, each with its state, in the app's order
    (``[{name, label, state}]``; state ``signed-in`` | ``sign-in`` |
    ``installed`` | ``missing``): the agents ``GET /api/setup`` lists, read
    the same way (``setup_steps.agent_choices`` and ``provider_logins``).
    Reads PATH and files only: never a login, never an install. ``[]`` when
    they can't be read (no web extras): the question is then not asked."""
    try:
        from backend.web.core import setup_steps

        agents = setup_steps.agent_choices()
        logins = {l["name"]: l for l in setup_steps.provider_logins()}
    except Exception:  # noqa: BLE001 — no picker: the default agent stays
        return []
    out = []
    for a in agents:
        login = logins.get(a["name"]) or {}
        installed = bool(a.get("installed") or login.get("installed"))
        if not installed:
            state = "missing"
        elif login.get("logged_in") is True:
            state = "signed-in"
        elif login.get("logged_in") is False:
            state = "sign-in"
        else:
            state = "installed"
        label = str(a.get("label") or "") or agent_name(a["name"])
        out.append({"name": a["name"], "label": label, "state": state})
    return out


def _installed(tile: dict) -> bool:
    return tile.get("state") in ("signed-in", "sign-in", "installed")


def shown_tiles(tiles: List[dict]) -> List[dict]:
    """The agents listed before "another agent": every installed one, then
    the featured ones that are not, until there are :data:`TILE_COUNT`
    (StepAgent.tsx ``shownTiles``)."""
    out = [t for t in tiles if _installed(t)]
    for name in FEATURED:
        if len(out) >= TILE_COUNT:
            break
        t = next((x for x in tiles if x["name"] == name), None)
        if t is not None and t not in out:
            out.append(t)
    for t in tiles:
        if len(out) >= TILE_COUNT:
            break
        if t not in out:
            out.append(t)
    return out


def default_pick(tiles: List[dict]) -> str:
    """The prefilled agent: the first signed-in one, else the first installed,
    else Claude Code, else the first there is (StepAgent.tsx ``defaultPick``)."""
    for pred in (
        lambda t: t["state"] == "signed-in",
        _installed,
        lambda t: t["name"] == "claude",
        lambda t: True,
    ):
        hit = next((t for t in tiles if pred(t)), None)
        if hit is not None:
            return hit["name"]
    return ""


_STATE_WORDS = {
    "signed-in": "Signed in",
    "sign-in": "Installed · sign in",
    "installed": "Installed",
    "missing": "Not installed — we'll install it",
}


def _ask(prompt: str) -> Optional[str]:
    """One answer, stripped; ``None`` when stdin ended (EOF, Ctrl-C)."""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print()  # leave the shell prompt on a line of its own
        return None


def _heading(title: str, lead: str = "") -> None:
    print()
    print(title)
    if lead:
        print("  " + lead)
    print()


def _pick_agent(tiles: List[dict], assume_yes: bool = False) -> str:
    """Question 1: which agent does the work → its provider name (``""`` when
    there is nothing to pick from). Enter keeps the prefilled one; a number
    picks from the list; a name picks any agent MindFlock can set up."""
    if not tiles:
        return ""
    top = default_pick(tiles)
    if assume_yes:
        return top
    shown = shown_tiles(tiles)
    _heading(AGENT_TITLE, AGENT_LEAD)
    width = max(len(t["label"]) for t in shown)
    for n, t in enumerate(shown, 1):
        mark = "  (picked)" if t["name"] == top else ""
        print(
            "  %d  %s  %s%s"
            % (n, t["label"].ljust(width), _STATE_WORDS[t["state"]], mark)
        )
    rest = len(tiles) - len(shown)
    if rest > 0:
        print("     Another agent: type its name (%d more; ? lists them)" % rest)
    top_n = next((n for n, t in enumerate(shown, 1) if t["name"] == top), 1)
    prompt = "\n  Enter = %d, or type a number or a name: " % top_n
    for _ in range(_MAX_REPO_PROMPTS):
        answer = _ask(prompt)
        if not answer:
            return top
        if answer == "?":
            print("  " + ", ".join("%s (%s)" % (t["label"], t["name"]) for t in tiles))
            continue
        if answer.isdigit():
            n = int(answer)
            if 1 <= n <= len(shown):
                return shown[n - 1]["name"]
            print("  there is no %d in that list — pick 1-%d" % (n, len(shown)))
            continue
        key = answer.lower()
        hit = next(
            (t for t in tiles if key in (t["name"].lower(), t["label"].lower())),
            None,
        )
        if hit is not None:
            return hit["name"]
        print("  MindFlock can't set up %s — type ? to see the agents it can" % answer)
    return top


def _pick_ask(assume_yes: bool = False, agent: str = "") -> bool:
    """Question 2: how much it asks → True for "doesn't ask". Enter keeps
    the safe answer, "asks before it acts" (the app's default). Not asked
    for an agent with no way to skip its questions."""
    if assume_yes or not _skip_flag(agent or _default_agent()):
        return False
    _heading(ASK_TITLE)
    print("  1  %s  %s" % (ASKS_WORDS.ljust(len(ASKS_WORDS)), ASKS_TIP))
    print("  2  %s  %s" % (NO_ASK_WORDS.ljust(len(ASKS_WORDS)), NO_ASK_TIP))
    for _ in range(_MAX_REPO_PROMPTS):
        answer = _ask("\n  Enter = 1, or 2: ")
        if not answer or answer == "1":
            return False
        if answer == "2":
            return True
        print("  pick 1 or 2")
    return False


def _skip_flag(agent: str) -> List[str]:
    """The agent's "doesn't ask" flag as launch arguments (the provider's
    ``skip_perms_flag``, what the app's toggle sends); ``[]`` for none — the
    question is then not asked, as the card offers no toggle."""
    import shlex

    try:
        from backend import providers

        prov = providers.resolve(agent)
        cfg = getattr(prov, "cfg", None)
        flag = str(getattr(cfg, "skip_perms_flag", "") or "")
        if not flag and hasattr(prov, "launcher_spec"):
            # A built-in agent (Claude Code) keeps its flag in its launcher.
            flag = str(getattr(prov.launcher_spec(), "skip_perms_flag", "") or "")
        return shlex.split(flag) if flag else []
    except Exception:  # noqa: BLE001
        return []


def _new_project_parent(candidates: List[dict]) -> str:
    """Where a new project goes: beside the most recent git repo, else
    ``~/code`` (the web's first-run card did the same)."""
    for c in candidates:
        if c.get("is_git") and c.get("path"):
            return os.path.dirname(str(c["path"]).rstrip("/")) or "/"
    return os.path.join(os.path.expanduser("~"), "code")


def _git_available() -> bool:
    try:
        from backend.web.core import git_ops

        return bool(git_ops.git_available())
    except Exception:  # noqa: BLE001
        import shutil

        return bool(shutil.which("git"))


def _pick_project(
    candidates: List[dict], assume_yes: bool = False, tries: int = _MAX_REPO_PROMPTS
) -> Optional[dict]:
    """Question 3: which project → ``{"path", "kind": "folder" | "empty" |
    "clone", "url"?}``, or ``None`` when no folder came of it. A clone runs
    here, when a person typed its URL; an empty project is made at Start."""
    answer = _pick_repo(candidates, assume_yes, offer_new=True)
    if not answer:
        return None
    if answer.startswith(_CLONE):
        url = answer[len(_CLONE) :]
        try:
            from backend.web.core import project_pick

            name = project_pick.repo_name(url) or "project"
            dest = os.path.join(_new_project_parent(candidates), name)
            print("  Cloning %s into %s…" % (url, dest))
            made = project_pick.clone(url, dest)
        except Exception as err:  # noqa: BLE001 — git's own words, then stop
            print("  The clone didn't work: %s" % err)
            return None
        return {"path": str(made.get("path") or dest), "kind": "folder"}
    if answer == _EMPTY:
        parent = _new_project_parent(candidates)
        name = EMPTY_NAME
        if not assume_yes:
            typed = _ask("  Name it (Enter = %s): " % EMPTY_NAME)
            name = (typed or "").strip() or EMPTY_NAME
        path = os.path.join(parent, name)
        if os.path.exists(path) and (not os.path.isdir(path) or os.listdir(path)):
            print("  There's already a folder at %s — run mindflock init again" % path)
            return None
        return {"path": path, "kind": "empty"}
    listed = next((c for c in candidates if c.get("path") == answer), {})
    if not (listed.get("is_git") or _is_git_worktree(answer)):
        print("  " + PLAIN_FOLDER)
        if not assume_yes:
            more = _ask("  Enter picks another folder, y goes on anyway: ")
            if more is None:
                return None
            if more.lower() not in ("y", "yes"):
                if tries <= 1:
                    return None
                return _pick_project(candidates, tries=tries - 1)
    return {"path": answer, "kind": "folder"}


def _pick_task(assume_yes: bool = False, kind: str = "") -> str:
    """Question 4: the first task → its words (``""``: none, so nothing
    starts — the app's Start stays off until there is a task). A number
    takes one of the safe first tasks (:func:`chips_for` the project's
    ``kind``: an empty project gets its own)."""
    if assume_yes:
        return ""
    _heading(TASK_TITLE, TASK_LEAD)
    chips = chips_for(kind)
    for n, chip in enumerate(chips, 1):
        print("  %d  %s" % (n, chip))
    for _ in range(_MAX_REPO_PROMPTS):
        answer = _ask("\n  Type the task, or a number: ")
        if answer is None:
            return ""
        if answer.isdigit() and 1 <= int(answer) <= len(chips):
            return chips[int(answer) - 1]
        if answer:
            return answer
        print("  Start needs a task — type one, or pick a number")
    return ""


def _branch_of(task: str) -> str:
    """The name the server gives a session from its task (``"health-endpoint"``)."""
    try:
        from backend.web.core import session_create

        return str(session_create.title_from_prompt(task) or "")
    except Exception:  # noqa: BLE001
        return ""


def start_body(agent: str, no_ask: bool, project: dict, task: str) -> dict:
    """``POST /api/instances``'s body for the first session — the app's
    (the web's first-run card sent the same): the task, just the agent (no route), the
    agent, the folder; an empty project is made (and git-initialised when
    git is here); a folder without git runs in place; "doesn't ask" adds
    the agent's flag. No title: the server names it from the task."""
    body: dict = {"prompt": task, "plan": JUST_THE_AGENT}
    if agent:
        body["program"] = agent
    body["repo_path"] = project["path"]
    git = _git_available()
    if project.get("kind") == "empty":
        body["create_folder"] = True
        if git:
            body["init_repo"] = True
    elif not git or not _is_git_worktree(project["path"]):
        body["in_place"] = True
    if no_ask:
        flag = _skip_flag(agent)
        if flag:
            body["extra_launch_args"] = flag
    return body


def summary_line(agent: str, no_ask: bool, project: dict, task: str) -> str:
    """The line above Start: "Claude Code · in acme-api · new branch
    health-endpoint · asks before it acts" (the web's first-run card's summary)."""
    name = os.path.basename(str(project["path"]).rstrip("/")) or project["path"]
    own = project.get("kind") == "empty" or (
        _git_available() and _is_git_worktree(project["path"])
    )
    branch = _branch_of(task)
    where = ("new branch " + branch).strip() if own else "in the folder itself"
    return " · ".join(
        [agent_name(agent), "in " + name, where, NO_ASK_WORDS if no_ask else ASKS_WORDS]
    )


def _api_error(err: Exception) -> str:
    payload = getattr(err, "payload", None) or {}
    if isinstance(payload, dict):
        text = payload.get("detail") or payload.get("error")
        if text:
            return str(text)
    return str(err) or type(err).__name__


def _post_start(base: str, body: dict) -> dict:
    """Create the session on the server at ``base`` and close the first run
    (``POST /api/setup/first-run {done}``, as the card's Start does) →
    the new row. Raises the client's error when the create is refused."""
    from backend import client

    created = client.post(base, "/api/instances", body) or {}
    try:
        client.post(base, "/api/setup/first-run", {"done": True})
    except Exception:  # noqa: BLE001 — the session is what matters
        pass
    return created if isinstance(created, dict) else {}


def _start_session(body: dict, serving: bool) -> str:
    """Start the first session → its title (``""`` when it could not).

    ``mindflock init`` finds the server, or starts it in the background
    (``cli._ensure_server``), and creates the session through it — the
    same ``POST /api/instances`` the app sends. ``mindflock serve --setup``
    IS the server, not bound yet: the session is created from a background
    thread once it answers, and its line follows the serve banner."""
    from backend import cli, client

    if serving:
        import threading

        def later() -> None:
            deadline = time.monotonic() + _SERVE_WAIT_S
            while time.monotonic() < deadline:
                try:
                    base = client.discover(None, None)
                except Exception:  # noqa: BLE001 — not up yet
                    time.sleep(1.0)
                    continue
                try:
                    created = _post_start(base, body)
                except Exception as err:  # noqa: BLE001
                    print("The first session didn't start: %s" % _api_error(err))
                    return
                _landing(body, str(created.get("title") or ""), base)
                return
            print("The first session didn't start: the server didn't answer")

        threading.Thread(target=later, name="init-first-session", daemon=True).start()
        return "(starting)"
    import argparse

    try:
        base = cli._ensure_server(argparse.Namespace(host=None, port=None))
        created = _post_start(base, body)
    except Exception as err:  # noqa: BLE001 — said, then the exit code is 1
        print()
        print("The first session didn't start: %s" % _api_error(err))
        return ""
    title = str(created.get("title") or "")
    _landing(body, title, base)
    return title or "(started)"


#: How long ``serve --setup``'s first session waits for its own server.
_SERVE_WAIT_S = 120.0


def _landing(body: dict, title: str, base: str = DEFAULT_URL) -> None:
    """The one welcome (SPEC §10.1's landing), in a terminal."""
    agent = agent_name(str(body.get("program") or ""))
    print()
    print("Your first bird is flying")
    print(
        "  %s is working on %s. Keep working: Needs you tells you when it wants you."
        % (agent, title or "your task")
    )
    if title:
        print("  Watch it: mindflock attach %s · or open %s" % (title, base))
    else:
        print("  Open %s to watch it." % base)


# --------------------------------------------------------------------------- #
# Interactive wizard (`mindflock init`, `mindflock serve --setup`)
# --------------------------------------------------------------------------- #
def run(assume_yes: bool = False, *, serving: bool = False) -> int:
    """Ask the app's first-run questions in a terminal and start the first
    session; return a process exit code.

    The same questions in the same order as the app's card (SPEC §10.5):
    **who does the work** (the first signed-in agent prefilled, else the
    first installed, else Claude Code) and **how much it asks** ("asks
    before it acts" prefilled), then the agent's install and sign-in — the
    doctor's own fix loop (:func:`backend.cli._fix_checks`) limited to the
    ``run`` group, so nothing optional (Tailscale, GitHub, the MTU…) is ever
    offered — then **which project** (the most recently changed repo
    prefilled; a path, a git URL to clone, or an empty project), and **what
    it should do first** (typed, or one of the safe first tasks). With the
    tools in and the agent signed in, it starts that session through the
    server (started in the background when none runs) and ends on the one
    welcome. Otherwise it ends on the three-steps block and ONE next action.

    Exit code 0 when no required dependency fails and the session (when one
    was asked for) started, 1 otherwise, matching ``mindflock doctor``.

    ``assume_yes`` takes every default without asking, for scripts and tests.
    It deliberately does *not* accept the fix offers (no installer runs
    unwatched) and starts nothing: there is no default task, as the app's
    Start stays off until there is one. A non-TTY stdin degrades to
    :func:`report`, explanation first.

    ``serving`` says the calling process is the server (``mindflock serve
    --setup``): the session starts once it answers, and the block and the
    next action are left to the serve banner printed the moment this returns.
    """
    from backend import cli

    if not assume_yes and not _stdin_is_tty():
        # Piped or closed stdin (an installer script, CI, the desktop app's
        # spawn): every prompt below would come straight back as EOF, so say
        # so FIRST, then print the same facts.
        print(
            "No terminal attached, so this is a read-only summary — run "
            "mindflock init in a terminal to be walked through it."
        )
        print()
        report(serving=serving)
        return 0

    print(WELCOME_TITLE)
    print("  " + WELCOME_LINE)
    checks = _doctor_checks()
    if not checks:
        print("  (the check could not run — mindflock doctor has the details)")

    plan = _plan(checks)
    if not assume_yes and _should_ask_devices(plan):
        _ask_devices(plan)
        plan = _plan(checks)
    joining = _devices_step(plan).get("choice") == "join" and (
        _devices_step(plan).get("status") != "ok"
    )

    # 1. Who does the work? (Joining brings the default agent along.)
    agent = ""
    if not joining:
        agent = _pick_agent(_agent_tiles(), assume_yes)
        current = ""
        try:
            from backend import doctor

            current = doctor._default_provider_name()
        except Exception:  # noqa: BLE001
            current = ""
        if agent and agent != current:
            err = _choose_agent(agent)
            if err:
                print("  " + err)
            else:
                # The install and sign-in below follow the default agent.
                checks = _doctor_checks() or checks
    # 2. How much should it ask you?
    no_ask = _pick_ask(assume_yes, agent)

    if not assume_yes:
        if joining:
            # Sign the agent in after joining: the join may change which
            # agent is the default here.
            later = [c for c in checks if c.id.startswith("agent-auth")]
            checks = (
                cli._fix_checks(
                    [c for c in checks if not c.id.startswith("agent-auth")],
                    groups=("run",),
                )
                + later
            )
        else:
            checks = cli._fix_checks(checks, groups=("run",))

    # 3. Which project?
    if assume_yes:
        print()
    else:
        _heading(PROJECT_TITLE, PROJECT_LEAD)
    candidates = _candidate_repos()
    project = _pick_project(candidates, assume_yes)
    repo = project["path"] if project and project["kind"] == "folder" else ""
    if repo:
        _remember_repo(repo)

    failed = [c for c in checks if c.status == "fail"]
    # 4. What should it do first?
    task = _pick_task(assume_yes, project.get("kind", "")) if project else ""
    if task and project:
        st = readiness(checks, project["path"] if project["kind"] == "folder" else "")
        if st["tools"] and st["sign_in"] and not failed:
            agent = agent or _default_agent()
            body = start_body(agent, no_ask, project, task)
            print()
            print(summary_line(agent, no_ask, project, task))
            title = _start_session(body, serving)
            if title and project["kind"] == "empty":
                _remember_repo(project["path"])
            return 0 if title else 1
        print()
        print("Not started yet: %s comes first." % _first_gap(st))

    if not serving:
        st = readiness(checks, repo)
        print()
        print("\n".join(steps_block(st, "init")))
        print()
        print(next_action(st, "init"))
    return 1 if failed else 0


def _first_gap(st: dict) -> str:
    if not st["tools"]:
        return "installing " + (_names(st["missing"]) or "the tools")
    return "signing in to " + st["agent"]


def _choose_agent(agent: str) -> str:
    """Make ``agent`` the default, as the app's step 1 does
    (``setup_steps.choose_agent``) → ``""``, else why not."""
    try:
        from backend.web.core import setup_steps

        return setup_steps.choose_agent(agent)
    except Exception as err:  # noqa: BLE001
        return "couldn't save the agent: %s" % err


def _default_agent() -> str:
    try:
        from backend import doctor

        return str(doctor._default_provider_name() or "")
    except Exception:  # noqa: BLE001
        return ""


def _pick_repo(
    candidates: List[dict], assume_yes: bool = False, *, offer_new: bool = False
) -> str:
    """Ask which folder MindFlock should work in; return an absolute path.

    A number picks from the printed list, anything else is read as a path, and an
    empty answer keeps the top suggestion — the most recently changed repo, so
    the common case is one keystroke. Returns ``""`` only when there was
    nothing to suggest and nobody answered with a path.

    ``offer_new`` (the first run's project question) also takes ``e`` for
    *Start an empty project* (:data:`_EMPTY`) and a git URL for *Clone from a
    URL…* (``_CLONE + url``); with nothing to suggest, Enter starts an
    empty project, as the app leads with it then."""
    top = candidates[0]["path"] if candidates else ""
    if candidates:
        if not offer_new:
            print("Which project folder should MindFlock work in?")
            print()
        width = max(len(c["path"]) for c in candidates)
        for n, c in enumerate(candidates, 1):
            note = _git_note(c)
            if c.get("source") == "recent":
                note += ", used most recently"
            print("  %d  %s  %s" % (n, c["path"].ljust(width), note))
    elif not offer_new:
        print("I could not find a folder to suggest.")
    if offer_new:
        if candidates:
            print(
                "     Or type a path, a git URL to clone, or e to start an empty project"
            )
        else:
            print("  No projects found here. Start an empty project, or clone one.")
    if assume_yes:
        return top
    if offer_new and not top:
        top = _EMPTY

    # Leading newline in the prompt, like the doctor's fix loop: it spaces the
    # question off the list without leaving a stray blank line behind when
    # there is no question to ask.
    if candidates:
        prompt = "\n  Enter = 1, or type a number or a path: "
    elif offer_new:
        prompt = "\n  Enter = an empty project, or type a path or a git URL: "
    else:
        prompt = "\n  Type the path to your project folder: "
    for _ in range(_MAX_REPO_PROMPTS):
        try:
            answer = input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            print()  # leave the shell prompt on a line of its own
            return top
        if not answer:
            return top
        if offer_new and answer.lower() in ("e", "empty"):
            return _EMPTY
        if offer_new and _looks_like_url(answer):
            return _CLONE + answer
        if answer.isdigit() and candidates:
            n = int(answer)
            if 1 <= n <= len(candidates):
                return candidates[n - 1]["path"]
            print(
                "  there is no %d in that list — pick 1-%d, or type a path"
                % (n, len(candidates))
            )
            continue
        path = os.path.realpath(os.path.expanduser(answer))
        if os.path.isdir(path):
            return path
        print(
            "  %s is not a folder yet — create it first, or pick from the list" % path
        )
    return top


def _looks_like_url(text: str) -> bool:
    try:
        from backend.web.core import project_pick

        return project_pick.valid_url(text)
    except Exception:  # noqa: BLE001
        return text.startswith(("https://", "http://", "ssh://", "git@"))
