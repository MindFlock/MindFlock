"""Dependency doctor — preflight checks for a working MindFlock host.

One pure-Python module (no web deps) shared by the ``/api/doctor`` addon
(:mod:`backend.web.addons.doctor`) and the ``mindflock doctor`` CLI
(:mod:`backend.cli`), so a missing tmux/claude surfaces as an actionable
checklist instead of a cryptic ``FileNotFoundError`` at session-create time.
Optional tools (``gh``, ``uv``, ``tailscale``, ``git`` itself) are reported the
same way but can never fail the run — notably ``gh``, whose absence costs only
the PR create/merge shortcut, never a push.

Each check is independent, fast (subprocesses capped at ~5s), and never raises:
a broken probe degrades to a ``warn`` result. Remediation hints are picked per
platform via :func:`backend.osenv.os_kind` (apt for linux/WSL, brew for
macOS, winget for native Windows).

Native Windows is a supported host (docs/windows.md): there is no tmux row,
the ``session-host`` row checks the MindFlock session host instead (ConPTY,
Windows 10 1809+, and its pywinpty/pyte packages), and ``git`` means Git for
Windows — ``git.exe`` AND its ``bash.exe``, which runs every launch script.

Statuses: ``ok`` (good) · ``info`` (optional dep absent) · ``warn`` (works but
needs attention) · ``fail`` (a required dependency is missing). The overall
``ok`` flag is "no fails".

Installing is one step, not one per tool: :func:`install_plan` folds every
missing dependency this host actually needs (``Check.install``) into ONE script
— a single package-manager run for everything that has a system package
(``Check.pkg``), then each tool's own installer. ``doctor --fix`` runs it after
one confirmation, and the web UI runs it in a terminal (one sudo prompt).
On native Windows the plan is a PowerShell script (winget first), handed back
as ONE ``powershell -EncodedCommand`` line that ``cmd.exe`` and Git Bash both
run as is.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from backend import gitutil as _gitutil
from backend import muxchoice
from backend import osenv
from backend.which import which

__all__ = [
    "Check",
    "CHECKS_BY_ID",
    "run_checks",
    "to_payload",
    "check_agent_cli",
    "check_agent_cli_for",
    "check_agent_auth",
    "check_agent_auth_for",
    "check_referenced_agents_auth",
    "referenced_agents",
    "check_node",
    "install_plan",
    "group_of",
    "GROUPS",
    "GROUP_TITLES",
]

#: Cap on every subprocess probe so /api/doctor stays snappy.
_TIMEOUT_S = 5

_DOCS = {
    "gh": "https://cli.github.com",
    "tmux": "https://github.com/tmux/tmux/wiki/Installing",
    "herdr": "https://herdr.dev/docs/install",
    "uv": "https://docs.astral.sh/uv/getting-started/installation/",
    "tailscale": "https://tailscale.com/download",
    "cloudflared": "https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/",
    "claude": "https://docs.anthropic.com/en/docs/claude-code/setup",
    "node": "https://nodejs.org/en/download",
    "brew": "https://brew.sh",
    "bubblewrap": "https://github.com/containers/bubblewrap",
}


@dataclass
class Check:
    """One doctor result, serialized verbatim into the ``/api/doctor`` payload."""

    id: str
    label: str
    status: str  # ok | info | warn | fail
    detail: str = ""
    fix: str = ""  # one-line, platform-appropriate remediation ("" when none)
    docs: str = ""  # optional docs URL hint ("" when none)
    cmd: str = ""  # shell command `doctor --fix` may offer to run ("" = not runnable)
    #: The system package that provides this tool on THIS host's package
    #: manager ("" = not a package install). Every missing package in the
    #: install plan goes into one ``apt``/``dnf``/``brew`` run.
    pkg: str = ""
    #: Part of the one-shot install plan: a dependency this host needs (given
    #: its settings) that is missing and that ``pkg``/``cmd`` installs. Login
    #: commands and optional extras stay out — they are offered on their own.
    install: bool = False
    #: The agent provider a row is about (agent CLI / agent auth rows), so the
    #: UI can offer that provider's own sign-in terminal ("" for everything
    #: else).
    provider: str = ""
    #: Which heading the row sits under (:data:`GROUPS`): ``run`` (needed to
    #: run an agent), ``ship`` (needed to commit/push/PR) or ``optional``.
    #: Derived from ``id`` when left empty.
    group: str = ""

    def __post_init__(self) -> None:
        if not self.group:
            self.group = group_of(self.id)

    def to_dict(self) -> dict:
        return asdict(self)


#: The doctor's three headings, in the order every surface prints them.
GROUP_RUN = "run"
GROUP_SHIP = "ship"
GROUP_OPTIONAL = "optional"
GROUPS = (GROUP_RUN, GROUP_SHIP, GROUP_OPTIONAL)
GROUP_TITLES = {
    GROUP_RUN: "Needed to run an agent",
    GROUP_SHIP: "Needed to ship",
    GROUP_OPTIONAL: "Optional",
}
#: Rows a first agent session cannot do without (the agent's sign-in included:
#: an agent at a login screen is not a running agent).
_RUN_IDS = frozenset(
    {
        "git",
        "tmux",
        "herdr",
        "session-host",
        "python",
        "agent-cli",
        "node",
        "agent-auth",
    }
)
#: Rows only commit / push / PR need.
_SHIP_IDS = frozenset({"git-identity", "gh"})


def group_of(cid: str) -> str:
    """The heading a check id sits under; anything unlisted is optional, so a
    new probe never lands in a first-run fix loop by accident."""
    if cid in _RUN_IDS:
        return GROUP_RUN
    if cid in _SHIP_IDS:
        return GROUP_SHIP
    return GROUP_OPTIONAL


# --------------------------------------------------------------------------- #
# Probe helpers
# --------------------------------------------------------------------------- #
def _run(argv: List[str]) -> Tuple[Optional[int], str]:
    """Run ``argv`` with a hard timeout. Returns ``(returncode, output)``;
    ``(None, "")``-ish on any failure (missing binary, timeout) — never raises."""
    try:
        proc = subprocess.run(
            _gitutil.pin_argv(argv),
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            # Pinned git settings (judge 17, Z1: gitutil.SAFE_CONFIG).
            env=_gitutil.safe_env() if argv[:1] == ["git"] else None,
        )
    except (OSError, subprocess.SubprocessError):
        return None, ""
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip()


def _first_line(text: str) -> str:
    return text.splitlines()[0].strip() if text else ""


def _linux_pkg_manager() -> str:
    """The host's package manager: ``apt`` | ``dnf`` | ``pacman`` | ``zypper``.

    Probed once per process from what's actually on PATH, so the fix line we
    print is the one command that works on THIS machine (Debian/Ubuntu, Fedora,
    Arch, openSUSE). Falls back to ``apt`` (the most common) when none match.
    """
    for mgr in ("apt", "dnf", "pacman", "zypper"):
        if shutil.which(mgr):
            return mgr
    return "apt"


def _pkg_fix(pkg: str) -> str:
    """A one-line install hint for ``pkg`` on the current platform."""
    kind = osenv.os_kind()
    if kind == "macos":
        return f"brew install {pkg}"
    if kind in ("linux", "wsl"):
        mgr = _linux_pkg_manager()
        if mgr == "pacman":
            return f"sudo pacman -S {pkg}"
        if mgr == "zypper":
            return f"sudo zypper install {pkg}"
        return f"sudo {mgr} install {pkg}"
    if kind == "windows":
        return _win_fix(pkg) or f"install {pkg} for Windows"
    return f"install {pkg} with your system's package manager"


def _pkg_supported() -> bool:
    """Whether :func:`_pkg_fix` names a real package manager here — one whose
    packages batch into ONE run (``Check.pkg``). winget is not one of them:
    each winget install is its own step (``Check.cmd``)."""
    return osenv.os_kind() in ("macos", "linux", "wsl")


#: herdr's own installer (https://herdr.dev/docs/install); Homebrew has it too.
_HERDR_INSTALLER = "curl -fsSL https://herdr.dev/install.sh | sh"


# --------------------------------------------------------------------------- #
# Native Windows
# --------------------------------------------------------------------------- #
#: winget package ids of what MindFlock installs on native Windows.
_WINGET_IDS = {
    "git": "Git.Git",
    "uv": "astral-sh.uv",
    "gh": "GitHub.cli",
    "node": "OpenJS.NodeJS.LTS",
    "tailscale": "tailscale.tailscale",
    "cloudflared": "Cloudflare.cloudflared",
}

#: Windows 10 1809 — the first build with ConPTY, which the session host
#: (backend.session.winmux) runs every session in.
CONPTY_MIN_BUILD = 17763

#: Where the Windows one-liner installer lives (install.ps1).
_WIN_INSTALLER = (
    "irm https://raw.githubusercontent.com/MindFlock/MindFlock/main/install.ps1 | iex"
)

#: The agent CLIs' own Windows installers, for the bundled providers whose
#: ``install_hint`` is a POSIX one (``curl … | sh`` runs nowhere on Windows).
#: A provider that declares ``install_hint_windows()`` wins over this table;
#: an npm hint needs no entry (npm is the same command there). A CLI with no
#: Windows installer gets no runnable install, never a guess.
_WINDOWS_AGENT_INSTALL = {
    "claude": "irm https://claude.ai/install.ps1 | iex",
    "codex": "npm install -g @openai/codex",
    "aider": "irm https://aider.chat/install.ps1 | iex",
    "opencode": "npm install -g opencode-ai",
}


def _winget(package_id: str) -> str:
    """The non-interactive winget install of ``package_id``."""
    return (
        f"winget install --id {package_id} -e --source winget"
        " --accept-package-agreements --accept-source-agreements"
    )


def _win_fix(tool: str) -> str:
    """winget's install of ``tool`` (``""`` when winget doesn't carry it)."""
    pid = _WINGET_IDS.get(tool)
    return _winget(pid) if pid else ""


def _windows_build() -> int:
    """This Windows' build number (``0`` when unknown, or not Windows)."""
    try:
        return int(sys.getwindowsversion().build)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — not Windows, or an odd Python
        pass
    import platform

    m = re.search(r"\d+\.\d+\.(\d+)", platform.version() or "")
    return int(m.group(1)) if m else 0


def _git_bash() -> str:
    """Git for Windows' ``bash.exe`` (:func:`backend.compat.posix_shell`), or
    ``""`` when there is none — or when this is not Windows."""
    from backend import compat

    if not compat.IS_WINDOWS:
        return ""
    try:
        return compat.posix_shell(bash=True)
    except (FileNotFoundError, OSError):
        return ""


def _git_for_windows_exe() -> str:
    """``git.exe`` in Git for Windows' default folders (``""`` if none) — a
    fresh winget install lands there before this process's PATH sees it."""
    for base in (
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
    ):
        p = os.path.join(base, "Git", "cmd", "git.exe")
        if base and os.path.isfile(p):
            return p
    return ""


def _windows_agent_install(name: str, provider) -> str:
    """Agent ``name``'s Windows installer (see :data:`_WINDOWS_AGENT_INSTALL`)."""
    hook = getattr(provider, "install_hint_windows", None)
    if callable(hook):
        try:
            return hook() or ""
        except Exception:  # noqa: BLE001 — a provider quirk must not break it
            return ""
    if name in _WINDOWS_AGENT_INSTALL:
        return _WINDOWS_AGENT_INSTALL[name]
    try:
        hint = provider.install_hint() or ""
    except Exception:  # noqa: BLE001
        return ""
    if re.match(r"npm\s+(?:i|install)\s", hint):
        # `--prefix ~/.local` is a POSIX no-sudo trick; on Windows npm's
        # global prefix is already the user's own (%APPDATA%\npm).
        return re.sub(r"\s+--prefix\s+\S+", "", hint)
    return ""


#: Where Homebrew's installer puts ``brew`` (Apple silicon, then Intel). A
#: desktop-launched engine may not have either on PATH even when it exists.
_BREW_PATHS = ("/opt/homebrew/bin/brew", "/usr/local/bin/brew")

#: Homebrew's official installer. NONINTERACTIVE skips its "Press RETURN", but
#: it then refuses to ask for a password itself (``sudo -n``), so ``sudo -v``
#: asks first — in the install terminal, where the one sudo prompt goes.
_BREW_INSTALL = (
    "sudo -v && NONINTERACTIVE=1 /bin/bash -c "
    '"$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
)

#: Puts a just-installed (or merely off-PATH) Homebrew on this shell's PATH.
_BREW_SHELLENV = (
    'eval "$( (/opt/homebrew/bin/brew shellenv || /usr/local/bin/brew shellenv)'
    ' 2>/dev/null)"'
)


def _brew_installed() -> bool:
    """Whether Homebrew exists on this Mac, on PATH or not."""
    return bool(shutil.which("brew")) or any(os.path.isfile(p) for p in _BREW_PATHS)


def _npm_path() -> str:
    """``npm`` on PATH, or ``""``.

    On WSL the Windows PATH is appended, so a Windows Node answers ``which npm``
    from ``/mnt/c/…`` — and installs Windows binaries a Linux engine can't run.
    That one doesn't count."""
    path = shutil.which("npm") or ""
    if path and osenv.os_kind() == "wsl" and path.startswith("/mnt/"):
        return ""
    return path


def _node_pkg() -> str:
    """The system package(s) that bring ``npm`` on this host ("" = no route)."""
    kind = osenv.os_kind()
    if kind == "macos":
        return "node"
    if kind in ("linux", "wsl"):
        # Debian/Ubuntu split npm out of nodejs; naming both is harmless on
        # the managers that don't.
        return "nodejs npm"
    return ""


def _parse_version(text: str) -> Tuple[int, ...]:
    """First ``X.Y[.Z]`` looking token in ``text`` as an int tuple; ``()`` when
    none found (never raises — a weird version string degrades to 'unknown')."""
    import re

    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    if not m:
        return ()
    return tuple(int(g) for g in m.groups() if g is not None)


# --------------------------------------------------------------------------- #
# Individual checks
# --------------------------------------------------------------------------- #
#: Minimum versions, derived from the newest flag/subcommand MindFlock uses:
#: git ``worktree remove`` needs 2.17; tmux ``send-keys -X -N <count>`` (the
#: copy-mode scroll tuning) needs 2.4.
GIT_MIN = (2, 17)
TMUX_MIN = (2, 4)


def check_git() -> Check:
    if osenv.os_kind() == "windows":
        return _check_git_windows()
    path = shutil.which("git")
    if not path:
        fix = _pkg_fix("git")
        cmd = fix
        pkg = "git" if _pkg_supported() else ""
        if osenv.os_kind() == "macos":
            fix = "xcode-select --install (or: brew install git)"
            cmd = "xcode-select --install"
            pkg = ""
        # Optional: sessions run in-place in plain folders without git — only
        # the worktree/diff/commit/PR features need it. Still in the install
        # plan: nearly everything people use MindFlock for wants it.
        return Check(
            "git",
            "git",
            "info",
            "not found (optional — sessions run in plain folders; "
            "diff/commit/PR and isolated worktrees need git)",
            fix,
            cmd=cmd,
            pkg=pkg,
            install=bool(cmd),
        )
    _, out = _run(["git", "--version"])
    line = _first_line(out) or path
    ver = _parse_version(out)
    if ver and ver < GIT_MIN:
        want = ".".join(map(str, GIT_MIN))
        return Check(
            "git",
            "git",
            "fail",
            f"{line} is too old — `git worktree remove` needs git ≥ {want}",
            _pkg_fix("git"),
            cmd=_pkg_fix("git"),
            pkg="git" if _pkg_supported() else "",
            install=_pkg_supported(),
        )
    return Check("git", "git", "ok", line)


def _check_git_windows() -> Check:
    """Git for Windows: required on Windows, unlike git elsewhere — its
    ``bash.exe`` runs every session's launch script and exit marker (and
    Claude Code on Windows needs it too)."""
    label = "Git for Windows"
    fix = _win_fix("git")
    path = shutil.which("git")
    bash = _git_bash()
    if not path and not bash:
        return Check(
            "git",
            label,
            "fail",
            "not found — sessions run their launch scripts with Git for "
            "Windows' bash.exe",
            fix,
            docs="https://git-scm.com/download/win",
            cmd=fix,
            install=True,
        )
    if not path:
        where = _git_for_windows_exe() or bash
        return Check(
            "git",
            label,
            "warn",
            f"installed ({where}) but git is not on PATH — open a new terminal "
            "(or restart MindFlock) so it is found",
            "open a new terminal",
        )
    if not bash:
        return Check(
            "git",
            label,
            "fail",
            f"{path} has no bash.exe next to it — install Git for Windows (or set "
            "MINDFLOCK_GIT_BASH to its bash.exe)",
            fix,
            docs="https://git-scm.com/download/win",
            cmd=fix,
            install=True,
        )
    _, out = _run(["git", "--version"])
    line = _first_line(out) or path
    ver = _parse_version(out)
    if ver and ver < GIT_MIN:
        want = ".".join(map(str, GIT_MIN))
        return Check(
            "git",
            label,
            "fail",
            f"{line} is too old — `git worktree remove` needs git ≥ {want}",
            fix,
            cmd=fix,
            install=True,
        )
    return Check("git", label, "ok", f"{line} · bash: {bash}")


def check_session_host() -> Optional[Check]:
    """Native Windows' tmux: the MindFlock session host (backend.session.winmux)
    — ConPTY (Windows 10 1809+) and its pywinpty + pyte packages. ``None`` (no
    row) everywhere else."""
    if osenv.os_kind() != "windows":
        return None
    import importlib.util

    label = "session host (ConPTY)"
    build = _windows_build()
    if build and build < CONPTY_MIN_BUILD:
        return Check(
            "session-host",
            label,
            "fail",
            f"Windows build {build} has no ConPTY — sessions need Windows 10 "
            f"1809 (build {CONPTY_MIN_BUILD}) or newer",
            "update Windows (Settings → Windows Update)",
        )
    missing = [
        mod for mod in ("winpty", "pyte") if importlib.util.find_spec(mod) is None
    ]
    if missing:
        names = ", ".join("pywinpty" if m == "winpty" else m for m in missing)
        return Check(
            "session-host",
            label,
            "fail",
            f"{names} missing from MindFlock's environment — sessions cannot start",
            "reinstall MindFlock: " + _WIN_INSTALLER,
            cmd=_WIN_INSTALLER,
        )
    return Check(
        "session-host",
        label,
        "ok",
        "winmux on ConPTY" + (f" (Windows build {build})" if build else ""),
    )


def check_python() -> Optional[Check]:
    """The interpreter MindFlock runs on, on native Windows (``None``
    elsewhere — install.sh pins it there): 3.12 or newer."""
    if osenv.os_kind() != "windows":
        return None
    ver = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info[:2] < (3, 12):
        return Check(
            "python",
            "Python",
            "fail",
            f"Python {ver} — MindFlock needs 3.12 or newer",
            "reinstall MindFlock (uv fetches Python 3.12): " + _WIN_INSTALLER,
            cmd=_WIN_INSTALLER,
        )
    return Check("python", "Python", "ok", f"Python {ver} ({sys.executable})")


def check_tmux() -> Optional[Check]:
    if osenv.os_kind() == "windows":
        return None  # the session host stands in (check_session_host)
    if muxchoice.chosen() == "herdr":
        return None  # sessions run in herdr (check_herdr)
    path = shutil.which("tmux")
    if not path:
        return Check(
            "tmux",
            "tmux",
            "fail",
            "not found on PATH — sessions cannot start without it",
            _pkg_fix("tmux"),
            docs=_DOCS["tmux"],
            cmd=_pkg_fix("tmux"),
            pkg="tmux" if _pkg_supported() else "",
            install=_pkg_supported(),
        )
    _, out = _run(["tmux", "-V"])
    line = _first_line(out) or path
    ver = _parse_version(out)
    if ver and ver < TMUX_MIN:
        want = ".".join(map(str, TMUX_MIN))
        return Check(
            "tmux",
            "tmux",
            "fail",
            f"{line} is too old — MindFlock's copy-mode scroll control needs tmux ≥ {want}",
            _pkg_fix("tmux"),
            docs=_DOCS["tmux"],
            cmd=_pkg_fix("tmux"),
            pkg="tmux" if _pkg_supported() else "",
            install=_pkg_supported(),
        )
    return Check("tmux", "tmux", "ok", line)


def check_herdr() -> Optional[Check]:
    """herdr, when sessions run in it instead of tmux (docs/herdr.md)."""
    if osenv.os_kind() == "windows" or muxchoice.chosen() != "herdr":
        return None
    from backend.session.herdr import api

    want = api.version_text(api.MIN_VERSION)
    brew = osenv.os_kind() == "macos"
    install = "brew install herdr" if brew else _HERDR_INSTALLER

    def failed(detail: str, cmd: str = install, fix: str = "") -> Check:
        return Check(
            "herdr",
            "herdr",
            "fail",
            detail,
            fix or cmd,
            docs=_DOCS["herdr"],
            cmd=cmd,
            pkg="herdr" if brew and cmd == install else "",
            install=bool(cmd),
        )

    if not shutil.which("herdr"):
        return failed("not found on PATH — sessions cannot start without it")
    _, out = _run(["herdr", "--version"])
    ver = api.parse_version(out)
    if ver < api.MIN_VERSION:
        return failed(
            f"{_first_line(out) or 'herdr'} is too old — MindFlock needs {want} or newer",
            "brew upgrade herdr" if brew else install,
        )
    try:
        running = str(api.call("ping").get("version"))
    except api.HerdrError:
        running = ""  # not running: the first session starts it
    if running and api.parse_version(running) < api.MIN_VERSION:
        return failed(
            f"the herdr server still runs {running} — MindFlock needs {want} or newer",
            "",
            "restart it when its panes can close: herdr server stop",
        )
    if herdr_resumes_agents():
        return Check(
            "herdr",
            "herdr",
            "warn",
            f"{_first_line(out)}, but herdr resumes agents by itself after it "
            "restarts: an agent MindFlock moved or restarted could run twice",
            "add to %s: [session] resume_agents_on_restore = false"
            % herdr_config_path(),
            docs="https://herdr.dev/tui/docs/session-state/",
        )
    return Check("herdr", "herdr", "ok", _first_line(out))


def herdr_config_path() -> str:
    """herdr's ``config.toml`` (``$XDG_CONFIG_HOME/herdr``, else
    ``~/.config/herdr``), where its socket lives too."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config"
    )
    return os.path.join(base, "herdr", "config.toml")


def herdr_resumes_agents() -> bool:
    """Whether herdr's ``[session] resume_agents_on_restore`` is on (its
    default) in its ``config.toml``. An unreadable file reads as on: herdr
    then uses its default too."""
    import tomllib

    try:
        with open(herdr_config_path(), "rb") as f:
            doc = tomllib.load(f)
    except (OSError, ValueError):
        return True
    session = doc.get("session")
    if not isinstance(session, dict):
        return True
    return session.get("resume_agents_on_restore", True) is not False


def check_gh() -> Check:
    path = shutil.which("gh")
    if not path:
        # Optional: MindFlock runs fine without it — only the GitHub PR features
        # (opening/merging PRs and the automated PR-review loop) need gh, and
        # even those fall back to the REST API or a prefilled browser URL.
        # Pushing never touches gh: it is plain `git push` over whatever remote
        # (SSH or HTTPS) the user already configured. Absent gh is ``info``
        # (optional dep absent), not ``fail``, so it never trips the "required
        # dependency missing" exit.
        return Check(
            "gh",
            "GitHub CLI (gh)",
            "info",
            "not found (optional — only PR create/merge and PR review need it; "
            "pushing uses plain git)",
            _pkg_fix("gh"),
            docs=_DOCS["gh"],
            cmd=_pkg_fix("gh"),
        )
    code, _out = _run(["gh", "auth", "status"])
    if code == 0:
        return Check("gh", "GitHub CLI (gh)", "ok", "installed and authenticated")
    if _github_token_connected():
        # A token MindFlock already uses (Connect GitHub, $GH_TOKEN) does gh's
        # whole job — an unsigned gh is nothing to attend to.
        return Check(
            "gh",
            "GitHub CLI (gh)",
            "info",
            "installed, not signed in — not needed: MindFlock uses your "
            "connected GitHub token",
            docs=_DOCS["gh"],
        )
    # gh's own words ("You are not logged into any GitHub hosts. To log in,
    # run: gh auth login") repeated the fix line below and read as a
    # requirement; gh is optional, so say what it is for instead.
    return Check(
        "gh",
        "GitHub CLI (gh)",
        "warn",
        "installed, not signed in (optional: only Open PR and Merge use it, "
        "Connect GitHub in the app does the same, and pushing uses plain git)",
        "run `gh auth login`",
        docs=_DOCS["gh"],
        cmd="gh auth login",
    )


def _github_token_connected() -> bool:
    """Whether MindFlock already has a GitHub token of its own (Settings, or
    ``$GH_TOKEN``/``$GITHUB_TOKEN``) — never the ``gh auth token`` rung, which
    is exactly what an unsigned gh lacks."""
    try:
        from backend.web.core import github_auth

        return bool(github_auth.resolve_token(gh=False)[1])
    except Exception:  # noqa: BLE001 — a probe never breaks the doctor
        return False


def _default_provider_name() -> str:
    """The configured default coding-CLI provider: the chosen one, else
    "claude" — or, when claude is not installed, the first agent that is
    (:func:`backend.config.program.default_provider_name`)."""
    try:
        from backend.config.program import default_provider_name

        return default_provider_name()
    except Exception:  # noqa: BLE001 — settings are optional
        return "claude"


def _resolve_agent_binary(name: str) -> str:
    """Resolve the provider's executable honoring settings/env overrides."""
    try:
        from backend import providers
        from backend.providers import config as provider_config

        p = providers.get(name)
        cfg = getattr(p, "cfg", None) if p is not None else None
        return provider_config.resolve_provider_binary(name, cfg)
    except Exception:  # noqa: BLE001
        return name


def _agent_install_cmd(name: str, binary: str) -> str:
    """The command that installs provider ``name``'s CLI, or ``""``.

    Asked of the provider itself (``install_hint``: each vendor's own
    installer — claude's, codex's, aider's…), so whichever agent you picked
    gets a runnable install — not just claude. A provider that names no installer gets
    none: guessing a package name for an arbitrary custom CLI would install the
    wrong thing.
    """
    provider = _agent_provider(name)
    if provider is None:
        return ""
    if osenv.os_kind() == "windows":
        return _windows_agent_install(name, provider)
    try:
        return provider.install_hint() or ""
    except Exception:  # noqa: BLE001 — a provider quirk must not break the doctor
        return ""


def _agent_version(name: str, binary: str) -> str:
    """The CLI's own version line (``"2.1.295 (Claude Code)"``), or ``""``.

    Asked with the provider's declared ``version_args`` only — a CLI that
    declares none is never run — and only an answer that exits 0 and carries
    a version number counts, so a CLI that ignores the flag and starts its UI
    (killed by the probe timeout) reports nothing rather than garbage."""
    provider = _agent_provider(name)
    try:
        args = tuple(provider.version_args()) if provider is not None else ()
    except Exception:  # noqa: BLE001 — a provider quirk must not break the doctor
        args = ()
    if not args:
        return ""
    code, out = _run([binary, *args])
    line = _first_line(out)
    if code != 0 or not _parse_version(line):
        return ""
    return line[:80]


def _with_version(name: str, binary: str) -> str:
    ver = _agent_version(name, binary)
    return f"{binary} — {ver}" if ver else binary


def _agent_cli_check(cid: str, name: str, role: str, missing: str) -> Check:
    """One agent CLI's install check (``role`` names it in the label).

    An explicit binary-path override (a name containing ``os.sep``) is validated
    directly — it must be an executable file; otherwise the provider's binary
    name is resolved on ``PATH``. ``missing`` is the status when it isn't
    there."""
    binary = _resolve_agent_binary(name)
    label = f"{role} ({name})"
    if os.sep in binary:  # explicit path override — check it directly
        p = Path(binary).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return Check(cid, label, "ok", _with_version(name, str(p)), provider=name)
        return Check(
            cid,
            label,
            missing,
            f"configured binary {binary} is missing or not executable",
            "fix the binary path in Settings → Agents",
            provider=name,
        )
    path = which(binary)
    if path:
        return Check(cid, label, "ok", _with_version(name, path), provider=name)
    cmd = _agent_install_cmd(name, binary)
    fix = cmd or f"install `{binary}` or set a binary path in Settings → Agents"
    return Check(
        cid,
        label,
        missing,
        f"`{binary}` not found on PATH",
        fix,
        docs=_DOCS["claude"] if binary == "claude" else "",
        cmd=cmd,
        install=bool(cmd),
        provider=name,
    )


def check_agent_cli() -> Check:
    """Check the default coding-agent CLI is available — whichever provider is
    the default (Settings → Agents), with that provider's own installer as
    the fix. A missing binary is a ``fail``: sessions launch it."""
    return check_agent_cli_for(_default_provider_name())


def check_agent_cli_for(name: str) -> Check:
    """The ``agent-cli`` row for provider ``name`` instead of the default —
    Settings → Agents's **Test agent CLI** with a provider picked."""
    return _agent_cli_check(
        "agent-cli", name or _default_provider_name(), "agent CLI", "fail"
    )


def _assistant_provider_name() -> str:
    """Settings → Agents's Assistant provider, or ``""`` when unset."""
    try:
        from backend.config.settings import load_settings

        return load_settings().coding_cli.assistant_provider or ""
    except Exception:  # noqa: BLE001 — settings are optional
        return ""


def check_assistant_cli() -> Optional[Check]:
    """The Assistant's CLI, when it is set to a different provider than the
    default (``None`` otherwise — the default's own check already covers it).
    ``warn``, not ``fail``: only the Assistant needs it."""
    name = _assistant_provider_name()
    if not name or name == _default_provider_name():
        return None
    return _agent_cli_check("assistant-cli", name, "assistant CLI", "warn")


def check_synced_agents() -> List[Check]:
    """Agent CLIs your other devices' synced settings name (the default
    agent, PR review's…) that aren't installed here. Settings sync holds
    such a value back until the CLI exists (``settings_sync.DEFER_PATHS``);
    listing them as ``install`` rows puts them in the one-shot install plan,
    so Settings → Your devices can install them with one click and the next sync
    applies the setting. Empty outside a server (only it syncs)."""
    try:
        from backend.web.core import settings_sync

        names = sorted(settings_sync.deferred_providers())
    except Exception:  # noqa: BLE001 — no web extras / no sync state
        return []
    covered = {_default_provider_name(), _assistant_provider_name()}
    return [
        _agent_cli_check(f"synced-{n}-cli", n, "synced agent CLI", "warn")
        for n in names
        if n and n not in covered
    ]


def check_git_identity() -> Optional[Check]:
    """git's ``user.name``/``user.email`` (``warn`` when either is unset).
    Without them the first commit on a fresh machine or WSL distro fails with
    "Please tell me who you are". ``None`` without git (its own row says so)."""
    if not shutil.which("git"):
        return None
    _, name = _run(["git", "config", "--get", "user.name"])
    _, email = _run(["git", "config", "--get", "user.email"])
    name, email = _first_line(name), _first_line(email)
    if name and email:
        return Check("git-identity", "git identity", "ok", f"{name} <{email}>")
    unset = " and ".join(
        k for k, v in (("user.name", name), ("user.email", email)) if not v
    )
    return Check(
        "git-identity",
        "git identity",
        "warn",
        f"{unset} not set — commits will fail on this computer",
        # The fix is the bare command, so it pastes as is; the browser's
        # checklist asks for the two values in place, and `doctor --fix`
        # asks for them in the terminal.
        'git config --global user.name "Your Name" && '
        "git config --global user.email you@example.com",
    )


def _npm_install_wanted(name: str) -> bool:
    """Whether agent ``name`` is missing AND its installer is an npm one."""
    import re

    binary = _resolve_agent_binary(name)
    if os.sep in binary or which(binary):
        return False
    cmd = _agent_install_cmd(name, binary)
    return bool(re.search(r"(?:^|[;&|(]\s*)npm\s", cmd))


def check_node() -> Optional[Check]:
    """Node.js, but only as a means: when an agent CLI this host needs is
    missing and npm is the only way its vendor ships it (cline). ``None`` —
    no row at all — otherwise; nobody else needs Node.

    Its package joins the install plan's one package-manager run, which goes
    before every installer, so the npm step that follows finds npm."""
    names = [_default_provider_name(), _assistant_provider_name()]
    wanting = [n for n in dict.fromkeys(names) if n and _npm_install_wanted(n)]
    if not wanting:
        return None
    who = ", ".join(wanting)
    path = _npm_path()
    if path:
        return Check("node", "Node.js (npm)", "ok", f"{path} (installs {who})")
    pkg = _node_pkg()
    detail = f"npm not found — {who} is installed with npm"
    if shutil.which("npm"):  # only the Windows one, through WSL interop
        detail += " (the Windows npm under /mnt/ can't install Linux tools)"
    if osenv.os_kind() == "windows":
        fix = _win_fix("node")
        return Check(
            "node",
            "Node.js (npm)",
            "warn",
            detail,
            fix,
            docs=_DOCS["node"],
            cmd=fix,
            install=True,
        )
    return Check(
        "node",
        "Node.js (npm)",
        "warn",
        detail,
        _pkg_fix(pkg) if pkg else "install Node.js from nodejs.org",
        docs=_DOCS["node"],
        cmd=_pkg_fix(pkg) if pkg else "",
        pkg=pkg,
        install=bool(pkg),
    )


def _agent_provider(name: str):
    """The registered provider object for ``name``, or ``None`` when the registry
    cannot produce one (a stale provider name in settings, a user TOML that was
    deleted, an import that failed). Never raises — the auth check has to say
    something useful even when the registry is unhappy."""
    try:
        from backend import providers

        return providers.get(name)
    except Exception:  # noqa: BLE001 — a broken registry must not break the doctor
        return None


def _declares_auth_sources(provider) -> bool:
    """Whether ``provider`` has told us where its credentials could live.

    This is what separates the two meanings of "no evidence". A CLI that named
    its credential files or env vars and has none of them is probably logged
    out, which is worth a nudge; a CLI that named nothing keeps its token
    somewhere we never look, so its absence proves nothing and warning about it
    would nag on every doctor run forever (antigravity, cline, goose). Config-
    driven providers declare it as data; the hand-written ones (claude) carry no
    ``cfg``, so overriding the base no-op probe IS their declaration.
    """
    cfg = getattr(provider, "cfg", None)
    if cfg is not None:
        return bool(getattr(cfg, "auth_files", ()) or getattr(cfg, "auth_env", ()))
    try:
        from backend.providers.base import BaseProvider

        return type(provider).auth_evidence is not BaseProvider.auth_evidence
    except Exception:  # noqa: BLE001 — unknowable, so claim nothing and stay quiet
        return False


def _auth_evidence(provider) -> str:
    """The provider's own login evidence, or ``""``.

    Same doctrine as Settings → Providers (:func:`backend.web.addons.settings.
    _provider_status`): a probe that finds nothing — or blows up — means "login
    status unknown", never "logged out"."""
    try:
        return provider.auth_evidence() or ""
    except Exception:  # noqa: BLE001 — a broken probe is no evidence, not a 500
        return ""


def _local_model_auth(name: str) -> str:
    """``"runs on your local model"`` when the user's local-model config gives
    agent ``name`` its endpoint (aider, goose… against ollama / LM Studio /
    a custom server need no account), else ``""``. Never raises."""
    try:
        from backend.providers import local_models

        env, args = local_models.launch_overlay(name)
        return "runs on your local model — no sign-in needed" if (env or args) else ""
    except Exception:  # noqa: BLE001 — no local model is no evidence
        return ""


def _declared_login_command(provider) -> str:
    """The login command ``provider`` EXPLICITLY declares, or ``""``.

    :meth:`BaseProvider.login_command` never answers nothing — with no login
    flow to name it hands back the bare program name — and taking that at face
    value made the doctor offer to run the agent itself: ``doctor --fix`` and
    the ``mindflock init`` wizard printed "agent auth (aider): run `aider`?" and
    Enter replaced the wizard with aider's own REPL in whatever directory it was
    started in, having authenticated nothing. So a bare program name only counts
    when a provider means it: config-driven providers declare it as data
    (``cfg.login_command``), and the hand-written ones declare it by overriding
    the base method — which claude does deliberately, because the ``claude`` CLI
    really does prompt to sign in on first run.
    """
    cfg = getattr(provider, "cfg", None)
    if cfg is not None:
        return str(getattr(cfg, "login_command", "") or "")
    try:
        from backend.providers.base import BaseProvider

        if type(provider).login_command is BaseProvider.login_command:
            return ""
        return provider.login_command() or ""
    except Exception:  # noqa: BLE001 — a provider must never break the doctor
        return ""


def _login_fix(provider, base: str) -> Tuple[str, str]:
    """``(fix line, runnable command)`` for a CLI that looks logged out.

    The command comes from the provider itself, so each CLI is pointed at its own
    flow instead of everyone being told to run ``claude``. One that already says
    "login" (``codex login``) reads as an instruction on its own, while a bare
    program name (``claude``) needs the "once to log in" tail to explain why you
    would run it at all. A provider that declares no flow gets a human fix line
    and no runnable command at all — naming the API keys it reads is remediation,
    dropping the user into an agent REPL is not.
    """
    cmd = _declared_login_command(provider)
    if "login" in cmd:
        return f"run `{cmd}`", cmd
    if cmd:
        return f"run `{cmd}` once to log in", cmd
    cfg = getattr(provider, "cfg", None)
    env = [str(v) for v in (getattr(cfg, "auth_env", ()) or ())]
    if env:
        keys = ", ".join(env[:3])
        return f"set one of the API keys `{base}` reads ({keys})", ""
    return f"log `{base}` in from inside the CLI itself", ""


def _agent_auth_check(cid: str, name: str, label: str) -> Check:
    """The login probe for provider ``name`` as row ``cid`` — the body of
    :func:`check_agent_auth`, parametrised so every provider some setting
    points at gets the same three-way verdict (see
    :func:`check_referenced_agents_auth`)."""
    binary = _resolve_agent_binary(name)
    base = Path(binary).name
    provider = _agent_provider(name)
    if provider is None:
        return Check(
            cid,
            label,
            "info",
            f"`{name}` is not a registered provider — no login probe",
        )
    evidence = _auth_evidence(provider) or _local_model_auth(name)
    if evidence:
        return Check(cid, label, "ok", evidence, provider=name)
    if not _declares_auth_sources(provider):
        return Check(
            cid,
            label,
            "info",
            f"there is no login probe for `{base}` — check its status inside the CLI itself",
            provider=name,
        )
    if not which(base) and os.sep not in binary:
        return Check(
            cid,
            label,
            "warn",
            "install the agent first — then sign in",
            provider=name,
        )
    fix, cmd = _login_fix(provider, base)
    # `provider` is what the UI's "Sign in to <agent>" button opens the login
    # terminal for; `cmd` (a DECLARED login flow) is what makes it offer one.
    return Check(
        cid,
        label,
        "warn",
        "CLI is installed but no sign of a login was found",
        fix,
        docs=_DOCS["claude"] if base == "claude" else "",
        cmd=cmd,
        provider=name,
    )


def check_agent_auth() -> Check:
    """Auth probe for the configured coding-agent CLI, asked of the provider.

    Every provider already knows where its own credentials live
    (``auth_evidence``), so routing through the registry makes this work for
    codex/opencode/aider too. Before that, anything but claude got "no auth probe
    — skipped" and a logged-out CLI was discovered the hard way: the first
    session started and died silently.

    The three-way verdict is the whole point. Evidence is ``ok``. No evidence
    from a provider that DID tell us where to look is a ``warn`` carrying that
    provider's own login command as ``cmd`` — but only a login command it
    actually declared (see :func:`_declared_login_command`), so ``doctor --fix``
    never offers to run an agent that has no login flow. A provider that
    declares no credential sources at all is ``info``:
    there is nothing to probe, so silence is the honest report rather than a
    warning the user can never clear.

    This row is the DEFAULT provider's; the CLIs other settings point at (a
    ticket source's agent, PR review's…) get their own rows from
    :func:`check_referenced_agents_auth`.
    """
    return check_agent_auth_for(_default_provider_name())


def check_agent_auth_for(name: str) -> Check:
    """:func:`check_agent_auth` for provider ``name`` instead of the default —
    the same ``agent-auth`` id, so the Setup / Settings sign-in button reads
    it the same way (Settings → Agents's test with a provider picked)."""
    name = name or _default_provider_name()
    return _agent_auth_check("agent-auth", name, f"agent auth ({name})")


def referenced_agents() -> Dict[str, List[str]]:
    """Every provider a setting other than the default points at, with the
    roles naming it: ``{"codex": ["PR review", "ticket source jira"]}``.

    The default provider is left out (its own rows cover it); an empty value
    inherits and names nothing. Read straight from the settings store, not the
    pipeline's resolved config: the doctor runs without a pipeline, and the
    question is "which CLIs would this configuration launch", not "which is
    running". Sources: the Assistant's provider, the ticket pipeline's default
    (``engine.agent``), each ticket source's ``agent``, PR review's ``agent``
    and ``issue_agent``, and each watched repo's per-repo override of either.
    """
    out: Dict[str, List[str]] = {}

    def add(name: object, role: str) -> None:
        n = str(name or "").strip()
        if not n:
            return
        roles = out.setdefault(n, [])
        if role not in roles:
            roles.append(role)

    try:
        from backend.config.settings import load_settings

        s = load_settings()
    except Exception:  # noqa: BLE001 — settings are optional
        return out
    add(getattr(s.coding_cli, "assistant_provider", ""), "Assistant")
    add(getattr(s.engine, "agent", ""), "ticket default")
    for src in getattr(s.ticketing, "sources", []) or []:
        label = (
            getattr(src, "id", "")
            or getattr(src, "label", "")
            or getattr(src, "provider", "")
        )
        add(getattr(src, "agent", ""), f"ticket source {label}".rstrip())
    gh = s.github
    add(getattr(gh, "agent", ""), "PR review")
    add(getattr(gh, "issue_agent", ""), "issue handling")
    for repo, over in (getattr(gh, "repo_settings", {}) or {}).items():
        if isinstance(over, dict):
            add(over.get("agent"), f"PR review of {repo}")
    for repo, over in (getattr(gh, "issue_repo_settings", {}) or {}).items():
        if isinstance(over, dict):
            add(over.get("agent"), f"issues of {repo}")
    out.pop(_default_provider_name(), None)
    return out


def check_referenced_agents_auth() -> List[Check]:
    """One ``agent-auth-<name>`` row per CLI :func:`referenced_agents` names —
    the login probe the default provider already gets, for every other CLI a
    ticket source, PR review or the Assistant would launch. Before this, a
    codex-reviewed repo on a claude-default machine learned codex was logged
    out from its first dead review session. ``doctor --fix`` offers each row's
    login one at a time, exactly as it does for the default's."""
    return [
        _agent_auth_check(
            f"agent-auth-{name}", name, f"agent auth ({name} — {', '.join(roles)})"
        )
        for name, roles in sorted(referenced_agents().items())
    ]


def _uv_install_cmd() -> str:
    """Download → verify → run the SAME pinned uv installer ``install.sh``
    uses (:mod:`backend._pins`), never an unpinned ``curl | sh``. A checksum
    mismatch refuses to run it."""
    from backend import _pins

    url = f"https://astral.sh/uv/{_pins.UV_PINNED_VERSION}/install.sh"
    return (
        f'T="$(mktemp)" && curl -LsSf -o "$T" {url}'
        ' && S="$( (sha256sum "$T" 2>/dev/null || shasum -a 256 "$T") | cut -d" " -f1)"'
        f' && if [ "$S" = "{_pins.UV_INSTALLER_SHA256}" ]; then sh "$T";'
        ' else echo "uv installer checksum mismatch — not running it" >&2; false; fi;'
        ' r=$?; rm -f "$T"; [ "$r" = 0 ]'
    )


def check_uv() -> Check:
    path = shutil.which("uv")
    if not path and osenv.os_kind() == "windows":
        return Check(
            "uv",
            "uv",
            "warn",
            "not found on PATH (used for installs/updates)",
            _win_fix("uv"),
            docs=_DOCS["uv"],
            cmd=_win_fix("uv"),
            install=True,
        )
    if not path:
        from backend import _pins

        return Check(
            "uv",
            "uv",
            "warn",
            "not found on PATH (used for installs/updates)",
            f"install uv {_pins.UV_PINNED_VERSION} (Astral's installer, "
            "pinned and sha256-verified)",
            docs=_DOCS["uv"],
            cmd=_uv_install_cmd(),
            install=True,
        )
    _, out = _run(["uv", "--version"])
    return Check("uv", "uv", "ok", _first_line(out) or path)


def check_clipboard() -> Check:
    """Copy-to-clipboard backend (optional). pyperclip silently no-ops on
    native Linux without xclip/xsel — surface that instead of letting the
    copy button be mysteriously dead. macOS (pbcopy) and WSL (clip.exe via
    interop) always have a backend."""
    if osenv.os_kind() != "linux":
        return Check("clipboard", "clipboard", "ok", "built-in backend")
    for tool in ("xclip", "xsel"):
        path = shutil.which(tool)
        if path:
            return Check("clipboard", "clipboard", "ok", path)
    return Check(
        "clipboard",
        "clipboard",
        "info",
        "no xclip/xsel found (optional — copy-to-clipboard will be a no-op)",
        _pkg_fix("xclip"),
        cmd=_pkg_fix("xclip"),
    )


def _tailscale_wanted() -> bool:
    """Whether this host uses something that needs Tailscale: tailscale serve
    mode, the shared phone link, or "Your devices". Then a missing Tailscale
    is a ``warn`` in the install plan instead of an optional ``info``."""
    try:
        from backend.config.settings import load_settings

        g = load_settings().general
        if (g.serve_mode or "") == "tailscale" or (g.shared_link or ""):
            return True
    except Exception:  # noqa: BLE001 — settings are optional
        pass
    try:
        from backend.web.core import fleet as _fleet

        return bool(_fleet.in_fleet())
    except Exception:  # noqa: BLE001
        return False


def check_tailscale() -> Check:
    """Tailscale, from :func:`backend.tailscale_cli.health`: found where (PATH,
    the macOS app bundle, or only as Windows' ``tailscale.exe`` from WSL),
    signed in or not, key expiry. Present-but-broken is a ``warn`` with the
    one next step, not a ✓ on presence alone."""
    from backend import tailscale_cli

    h = tailscale_cli.health()
    issues = h["issues"]
    if not h["installed"]:
        issue = issues[0] if issues else {}
        if issue.get("id") == "wsl_windows_only":
            # A second Tailscale node inside WSL is the user's call (it is
            # its own device in the admin console): offered, never in the
            # one-shot install plan.
            return Check(
                "tailscale",
                "tailscale",
                "warn",
                issue["message"],
                issue.get("fix", ""),
                docs=issue.get("docs", ""),
                cmd=issue.get("fix", ""),
            )
        wanted = _tailscale_wanted()
        fix = issue.get("fix") or tailscale_cli.LINUX_INSTALL
        if osenv.os_kind() == "windows":
            fix = _win_fix("tailscale")
        if osenv.os_kind() == "macos":
            # The GUI app (cask `tailscale-app`, or the Standalone download) is
            # what Tailscale recommends on a Mac; formula `tailscale` is the
            # headless daemon.
            hint = "%s (or the Standalone app from %s)" % (
                fix,
                tailscale_cli.DOWNLOAD_MAC,
            )
        else:
            hint = fix
        return Check(
            "tailscale",
            "tailscale",
            "warn" if wanted else "info",
            (
                "not found (needed for phone access and Your computers)"
                if wanted
                else "not found (optional — only needed for phone/tailnet access)"
            ),
            hint,
            docs=issue.get("docs") or _DOCS["tailscale"],
            cmd=fix,
            install=wanted,
        )
    where = h["path"] + (" (Tailscale app)" if h["kind"] == "app-bundle" else "")
    problem = next((i for i in issues if i["level"] in ("fail", "warn")), None)
    if problem:
        return Check(
            "tailscale",
            "tailscale",
            problem["level"],
            problem["message"],
            problem.get("fix", ""),
            docs=problem.get("docs", ""),
        )
    who = " · ".join(
        x for x in (h["tailnet"], h["device"]["dns"] or h["device"]["name"]) if x
    )
    return Check("tailscale", "tailscale", "ok", where + (" — " + who if who else ""))


def check_tailnet_mtu() -> Optional[Check]:
    """Whether Tailscale's tunnel fits inside the network adapter's MTU
    (:mod:`backend.web.core.tailnet_mtu`). When it doesn't, other devices can
    reach this one but its large responses are silently dropped. ``None``
    (left out) off Linux or without a local Tailscale interface."""
    from backend.web.core import tailnet_mtu

    p = tailnet_mtu.plan()
    if not p.tunnel_if or not p.underlay_mtu:
        return None
    label = "tailnet MTU"
    if not p.mismatch:
        return Check(
            "tailnet-mtu",
            label,
            "ok",
            "%s %d fits inside %s %d"
            % (p.tunnel_if, p.tunnel_mtu, p.underlay_if, p.underlay_mtu),
        )
    target = p.underlay_mtu - tailnet_mtu.OVERHEAD
    if p.source == "off":
        ours = "MindFlock's own clamp is off (%s=0)" % tailnet_mtu.ENV
    else:
        ours = "MindFlock caps its own tailnet connections (TCP MSS %d)" % p.mss
    return Check(
        "tailnet-mtu",
        label,
        "warn",
        "%s MTU %d over %s MTU %d leaves no room for Tailscale's headers, so "
        "large responses to other computers are dropped. %s; other tailnet "
        "traffic from this machine still stalls."
        % (p.tunnel_if, p.tunnel_mtu, p.underlay_if, p.underlay_mtu, ours),
        fix=(
            "sudo ip link set dev %s mtu %d (until reboot); to keep it, add "
            "TS_DEBUG_MTU=%d to /etc/default/tailscaled and run "
            "sudo systemctl restart tailscaled" % (p.tunnel_if, target, target)
        ),
    )


def _peer_settings() -> dict:
    """``peer.*`` as the engine reads it (``{}`` when settings can't load)."""
    try:
        from backend.config.settings import load_settings

        return load_settings().peer.effective() or {}
    except Exception:  # noqa: BLE001 — settings are optional
        return {}


def check_bwrap() -> Check:
    """bubblewrap, which every peer shared session runs inside.

    Wanted (``warn`` + in the install plan) only when peer links are on; on a
    host that doesn't use them it is ``info`` and never installed. A ``bwrap``
    that is present but fails the sandbox's own self-test (user namespaces
    switched off, an AppArmor restriction) is reported with that reason —
    reinstalling would not fix it, so there is no install command for it."""
    label = "peer sandbox (bubblewrap)"
    wanted = bool(_peer_settings().get("enabled"))
    if osenv.os_kind() == "macos":
        # macOS ships its sandbox (sandbox-exec / Seatbelt): nothing to
        # install, only whether it works here.
        label = "peer sandbox (sandbox-exec)"
        try:
            from backend.peer import sandbox

            ok, why = sandbox.available()
        except Exception as err:  # noqa: BLE001
            ok, why = False, f"sandbox module failed to load: {err}"
        if ok:
            return Check("bwrap", label, "ok", why)
        return Check("bwrap", label, "warn" if wanted else "info", why)
    if osenv.os_kind() not in ("linux", "wsl"):
        return Check(
            "bwrap",
            label,
            "info",
            "peer shared sessions need Linux or macOS",
        )
    try:
        from backend.peer import sandbox
    except Exception as err:  # noqa: BLE001
        return Check("bwrap", label, "warn", f"sandbox module failed to load: {err}")
    ok, why = sandbox.available()
    if ok:
        return Check("bwrap", label, "ok", why)
    status = "warn" if wanted else "info"
    if sandbox.find_bwrap():
        return Check(
            "bwrap",
            label,
            status,
            why,
            "bubblewrap is installed but can't create a sandbox here — "
            "unprivileged user namespaces must be allowed",
            docs=_DOCS["bubblewrap"],
        )
    fix = _pkg_fix("bubblewrap")
    return Check(
        "bwrap",
        label,
        status,
        (
            "not found, but peer links are on — shared sessions can't start"
            if wanted
            else "not found (optional — only for peer shared sessions)"
        ),
        fix,
        docs=_DOCS["bubblewrap"],
        cmd=fix,
        pkg="bubblewrap",
        install=wanted,
    )


#: ``platform.machine()`` → the arch suffix on cloudflared's release assets.
_CLOUDFLARED_ARCH = {
    "x86_64": "amd64",
    "amd64": "amd64",
    "aarch64": "arm64",
    "arm64": "arm64",
    "armv7l": "arm",
    "i686": "386",
    "i386": "386",
}


def _cloudflared_install() -> Tuple[str, str]:
    """``(command, package)`` that installs cloudflared on this host.

    Through the package manager where it carries cloudflared (Homebrew, Arch),
    otherwise Cloudflare's own signed ``.deb``/``.rpm`` from its GitHub
    releases — the route Cloudflare's docs give for Debian/Ubuntu/Fedora, whose
    distro repos don't have it. ``("", "")`` when there is no route here."""
    import platform

    kind = osenv.os_kind()
    if kind == "macos":
        return "brew install cloudflared", "cloudflared"
    if kind == "windows":
        return _win_fix("cloudflared"), ""
    if kind not in ("linux", "wsl"):
        return "", ""
    mgr = _linux_pkg_manager()
    if mgr == "pacman":
        return "sudo pacman -S cloudflared", "cloudflared"
    arch = _CLOUDFLARED_ARCH.get(platform.machine().lower())
    if not arch:
        return "", ""
    base = "https://github.com/cloudflare/cloudflared/releases/latest/download/"
    if mgr == "apt":
        deb = "/tmp/cloudflared.deb"
        return (
            f"curl -fsSL -o {deb} {base}cloudflared-linux-{arch}.deb"
            f" && sudo dpkg -i {deb} && rm -f {deb}"
        ), ""
    rpm_arch = {"amd64": "x86_64", "arm64": "aarch64"}.get(arch, arch)
    return f"sudo rpm -Uvh {base}cloudflared-linux-{rpm_arch}.rpm", ""


def check_cloudflared() -> Check:
    """Peer links across networks run a locally installed ``cloudflared``.
    Wanted — and in the install plan — when ``peer.relay`` is ``cloudflare``,
    or ``auto`` (the default) with peer links on: that is what lets an invite
    reach someone on another network. Also wanted for a guest link's public
    address (backend.web.core.guest_tunnel)."""
    import os

    from backend.peer.tunnel import find_cloudflared

    path = find_cloudflared(os.environ.get("MINDFLOCK_CLOUDFLARED", ""))
    if path:
        return Check("cloudflared", "cloudflared", "ok", path)
    peer = _peer_settings()
    relay = peer.get("relay")
    wanted = relay == "cloudflare" or (relay == "auto" and bool(peer.get("enabled")))
    # Guest links (backend.web.core.guest_tunnel) open through the same
    # kind of tunnel: wanted once the owner asks for one, or has links.
    guests = False
    try:
        from backend.web.core import guest_tunnel as _guest_tunnel

        guests = _guest_tunnel.wanted()
    except Exception:  # noqa: BLE001 — the doctor must never fail on it
        guests = False
    wanted = wanted or guests
    # Reach my devices from anywhere runs the same kind of tunnel.
    anywhere = _devices_anywhere_on()
    wanted = wanted or anywhere
    cmd, pkg = _cloudflared_install()
    if anywhere and relay != "cloudflare":
        detail = (
            "not found — Reach my computers from anywhere is on, but this "
            "computer can't open its private tunnel until it's installed"
        )
    elif relay == "cloudflare":
        detail = "not found, but peer.relay is 'cloudflare' — invites will fail"
    elif guests and not (relay == "auto" and bool(peer.get("enabled"))):
        detail = (
            "not found — a guest link only reaches people on your own network "
            "or tailnet until it's installed"
        )
    elif wanted:
        detail = (
            "not found — your peer-link invites only reach people on your own "
            "network or tailnet until it's installed"
        )
    else:
        detail = "not found (optional — only for peer links across networks)"
    return Check(
        "cloudflared",
        "cloudflared",
        "warn" if wanted else "info",
        detail,
        cmd or "install cloudflared from Cloudflare's downloads page",
        docs=_DOCS["cloudflared"],
        cmd=cmd,
        pkg=pkg,
        install=wanted and bool(cmd),
    )


def _devices_anywhere_on() -> bool:
    try:
        from backend.config.settings import load_settings

        return bool(getattr(load_settings().general, "devices_anywhere", False))
    except Exception:  # noqa: BLE001 — settings are optional
        return False


def check_devices_anywhere() -> Optional[Check]:
    """Reach my devices from anywhere (``docs/devices-anywhere.md``): the
    pieces — cloudflared, the GitHub permission, the tunnel, the published
    record — as the running server last saw them (it writes a no-secrets
    snapshot; this may be another process). None while the switch is off."""
    if not _devices_anywhere_on():
        return None
    import os
    import time as _time

    from backend.peer.tunnel import find_cloudflared
    from backend.web.core import devices_anywhere as _anywhere

    label = "Reach my computers from anywhere"
    have_cf = bool(find_cloudflared(os.environ.get("MINDFLOCK_CLOUDFLARED", "")))
    snap = _anywhere.last_status()
    fresh = bool(snap) and _time.time() - float(snap.get("at") or 0) < 120
    parts = ["cloudflared %s" % ("found" if have_cf else "missing")]
    gh = (snap.get("github") or {}) if fresh else {}
    gh_state = gh.get("state") or "unknown"
    parts.append(
        {
            "ok": "GitHub permission ok",
            "permission": "GitHub permission missing",
            "no_token": "GitHub not signed in",
            "public_repo": "GitHub repo is public",
            "not_owned": "GitHub repo isn't yours",
            "moved": "GitHub repo was moved",
            "unreachable": "GitHub unreachable",
            "rate_limited": "GitHub rate-limiting",
        }.get(gh_state, "GitHub not checked yet")
    )
    if fresh:
        parts.append("tunnel %s" % (snap.get("tunnel") or "off"))
        parts.append(
            "record %s" % ("published" if snap.get("published_at") else "not published")
        )
        parts.append("%d other computer(s) found" % int(snap.get("found") or 0))
    else:
        parts.append("the server isn't running (or hasn't reported yet)")
    detail = " · ".join(parts)
    if not have_cf:
        return Check(
            "devices-anywhere",
            label,
            "warn",
            detail,
            "install cloudflared (see the cloudflared row)",
            docs=_DOCS["cloudflared"],
        )
    if gh_state in ("permission", "no_token", "public_repo", "not_owned", "moved"):
        return Check("devices-anywhere", label, "warn", detail, gh.get("text") or "")
    if fresh and snap.get("state") == "failed":
        return Check("devices-anywhere", label, "warn", detail, snap.get("text") or "")
    if fresh and snap.get("state") == "on" and snap.get("published_at"):
        return Check("devices-anywhere", label, "ok", detail)
    return Check("devices-anywhere", label, "info", detail)


# --------------------------------------------------------------------------- #
# Runner
# --------------------------------------------------------------------------- #
#: Check id → probe, so `doctor --fix` can re-run a single check after its fix.
def check_state_schema() -> Check:
    """Report a state file this build refused to read (a downgrade).

    ``LoadState`` moves a newer-schema ``state.json`` aside and starts empty —
    nothing is lost, but every session disappears from the UI, which looks
    exactly like data loss unless we say otherwise. ``warn``, not ``fail``: it
    is not a missing dependency and must not make ``doctor`` exit 1 (the
    installer runs it) — but it is loud everywhere the doctor is shown.
    """
    from backend.config import state as state_mod

    notice = state_mod.downgrade_notice()
    if not notice:
        return Check("state-schema", "session state", "ok", "readable")
    where = notice.get("backup_path") or "(it could not be backed up)"
    return Check(
        "state-schema",
        "session state",
        "warn",
        "your state file was written by a newer MindFlock (v%s > v%s), so this "
        "build started with an empty session list. Nothing was deleted — the "
        "file is preserved at %s."
        % (notice.get("file_version"), notice.get("supported_version"), where),
        fix="upgrade MindFlock, then rename that file back to state.json to recover your sessions",
    )


def check_local_model() -> Check:
    """Check the configured local model server, when local models are enabled.

    Skipped entirely (``info``) when the feature is off — the common case — so
    this never nags a user on a hosted CLI. When it IS on, three things can be
    wrong and each has a different fix, so they are reported apart:

    * the server isn't reachable -> start it,
    * it's reachable but doesn't serve the configured model -> pull it,
    * it's fine, but the default agent has no local route -> the session would
      silently go on using its hosted API, which is the failure the privacy
      story most needs surfaced.
    """
    from backend.providers import local_models

    cfg = local_models.load_config()
    if not cfg.enabled:
        return Check("local-model", "local model", "info", "not enabled")
    if not cfg.model.strip():
        return Check(
            "local-model",
            "local model",
            "fail",
            "enabled but no model is set",
            "pick a model in Settings → Local model",
        )
    label = f"local model ({cfg.runtime})"
    result = local_models.probe(cfg)
    if not result.get("running"):
        fix = {
            "ollama": "start it with `ollama serve`",
            "lmstudio": "start LM Studio's local server (Developer → Start Server)",
        }.get(cfg.runtime, "start your OpenAI-compatible server")
        return Check("local-model", label, "fail", result.get("error", ""), fix)
    models = result.get("models") or []
    # Compare on the bare name too: servers report tags ("qwen2.5-coder:7b") and
    # a user may have configured either spelling.
    wanted = cfg.model.strip()
    served = any(m == wanted or m.split(":")[0] == wanted.split(":")[0] for m in models)
    if not served:
        listed = ", ".join(models[:5]) or "none"
        fix = (
            f"pull it with `ollama pull {wanted}`"
            if cfg.runtime == "ollama"
            else f"load {wanted} in your local server"
        )
        return Check(
            "local-model",
            label,
            "warn",
            f"{result['base_url']} is up but does not serve {wanted} (has: {listed})",
            fix,
        )
    note = local_models.unsupported_note(
        _resolve_agent_binary(_default_provider_name())
    )
    if note:
        return Check(
            "local-model",
            label,
            "warn",
            note,
            "set the session or source agent to codex, aider or goose",
        )
    return Check("local-model", label, "ok", f"{wanted} at {result['base_url']}")


#: A seed this many refresh intervals old means the refresher is not publishing.
_SEED_STALE_INTERVALS = 3
#: Floor for the staleness window, so a short interval doesn't warn on a single
#: slow refresh (a full-suite testmon rebuild can take most of an hour).
_SEED_STALE_FLOOR_S = 6 * 3600


def _human_age(seconds: float) -> str:
    hours = seconds / 3600
    if hours < 48:
        return f"{hours:.0f}h"
    return f"{hours / 24:.0f}d"


def _refresher_lag(directory: Path, branch: str) -> Optional[int]:
    """Commits the refresher checkout is behind its (already fetched) remote
    branch, or None when that can't be read. Local refs only — no fetch — so
    the doctor stays fast; the refresher's own fetch runs even on a cycle that
    then fails, so ``origin/<branch>`` is current exactly when it matters."""
    if not (directory / ".git").exists():
        return None
    rc, out = _run(
        ["git", "-C", str(directory), "rev-list", "--count", f"HEAD..origin/{branch}"]
    )
    if rc != 0:
        return None
    try:
        return int(out.strip())
    except ValueError:
        return None


def check_cache_seeds() -> Check:
    """Warn when a warm cache seed (e.g. testmon's) has stopped refreshing.

    Every provisioned workspace is seeded from ``seed_path``; the background
    refresher rebuilds it from ``refresh_branch`` every interval. When it stops
    publishing — a failing cycle only logs, hourly, to the ingestion log — each
    new workspace starts from an ever-older seed, and for testmon that means
    the FULL suite on its first commit (a changed package list, or a month of
    base-branch drift, invalidates everything). This went unnoticed for a month
    once, hence the check. ``warn``, never ``fail``: tests still run, just slow.
    """
    import time

    from backend.session import provisioned
    from backend.workspace_setup import refresher_dirname

    settings = provisioned.load_provision_settings()
    caches = [
        c
        for c in (settings.caches if settings else [])
        if c.refresh_enabled and c.refresh_command
    ]
    if not caches:
        return Check("cache-seeds", "warm cache seeds", "info", "none configured")

    problems: List[str] = []
    healthy: List[str] = []
    for cache in caches:
        directory = settings.workspace_dir / refresher_dirname(cache.name)
        lag = _refresher_lag(directory, cache.refresh_branch)
        lag_note = (
            f"; refresher is {lag} commits behind origin/{cache.refresh_branch}"
            if lag
            else ""
        )
        if not cache.seed_path.is_file():
            problems.append(
                f"'{cache.name}' has no seed at {cache.seed_path}{lag_note}"
            )
            continue
        age = time.time() - cache.seed_path.stat().st_mtime
        limit = max(
            _SEED_STALE_INTERVALS * cache.refresh_interval_seconds, _SEED_STALE_FLOOR_S
        )
        if age > limit:
            problems.append(
                f"'{cache.name}' seed is {_human_age(age)} old "
                f"(refreshes every {_human_age(cache.refresh_interval_seconds)}){lag_note}"
            )
        else:
            healthy.append(f"'{cache.name}' {_human_age(age)} old")

    if problems:
        return Check(
            "cache-seeds",
            "warm cache seeds",
            "warn",
            "; ".join(problems)
            + " — new workspaces start cold (testmon re-runs the full suite)",
            fix=(
                "the refresher runs inside ticket ingestion — make sure it is on, "
                "then `grep cache_refresher logs/ticket-ingestion.log | tail` for "
                "the failing step"
            ),
        )
    return Check("cache-seeds", "warm cache seeds", "ok", ", ".join(healthy))


def check_db_drivers() -> Optional[Check]:
    """Informational: the Database explorer drivers this machine keeps across
    engine updates (``~/.mindflock/dbclient/drivers.json``). ``None`` — no
    row — until one was installed."""
    from backend.web.core import self_update

    record = self_update.read_driver_record()
    if not record:
        return None
    names = ", ".join(
        "%s (%s)" % (re.split(r"[\[<>=!~;]", entry["package"], maxsplit=1)[0], engine)
        for engine, entry in sorted(record.items())
    )
    return Check(
        "db-drivers",
        "Database drivers",
        "info",
        names + " — reinstalled automatically after updates",
        group=GROUP_OPTIONAL,
    )


def check_voice_packages() -> Optional[Check]:
    """Informational: the local speech models' packages Settings → Voice
    installed, kept across engine updates (``~/.mindflock/voice/packages.json``).
    ``None`` — no row — until they were installed. When ``kokoro-onnx`` (the
    voice assistant's built-in voice, :mod:`backend.web.core.speech_kokoro`)
    is among them but cannot speak — its model files missing, or the package
    gone — a ``warn`` with the one-click install as the fix."""
    from backend.web.core import self_update

    packages = self_update.recorded_voice_packages()
    if not packages:
        return None
    detail = ", ".join(packages) + " — reinstalled automatically after updates"
    if "kokoro-onnx" in packages:
        try:
            from backend.web.core import speech_kokoro

            why = speech_kokoro.unavailable_reason()
        except Exception as err:  # noqa: BLE001 — a probe, never a failure
            why = str(err) or type(err).__name__
        if why:
            return Check(
                "voice-packages",
                "Local speech models",
                "warn",
                "%s; the built-in voice cannot speak: %s" % (detail, why),
                "Settings → Voice → Assistant → Install the built-in voice "
                "(Kokoro, ~120 MB)",
                group=GROUP_OPTIONAL,
            )
    return Check(
        "voice-packages",
        "Local speech models",
        "info",
        detail,
        group=GROUP_OPTIONAL,
    )


def check_fast_recognition() -> Optional[Check]:
    """While local recognition is on (``voice.stt_backend = "local"``):
    which engine the live words run (``core.speech.stream_engine``) —
    Moonshine tiny-streaming, final text ~30 ms after the person stops, or
    whisper, ~0.5–1 s. A ``warn`` with the one-click install as the fix when
    Moonshine is not installed and the setting would use it; ``None`` — no
    row — for any other recognition backend."""
    from backend.web.core import speech, speech_moonshine

    if speech._configured("stt") != "local":
        return None
    raw = str(getattr(speech._voice(), "stt_stream_model", "") or "")
    engine = speech.stream_engine(raw)
    label = "Fast recognition"
    if engine == speech.ENGINE_MOONSHINE:
        return Check(
            "fast-recognition",
            label,
            "ok",
            "live words: Moonshine %s" % speech_moonshine.ARCH,
            group=GROUP_OPTIONAL,
        )
    whisper = "live words: Whisper " + speech.stream_whisper_model(raw)
    if raw.strip() and raw.strip().lower() != speech.STREAM_MOONSHINE:
        return Check(
            "fast-recognition",
            label,
            "info",
            whisper + " (voice.stt_stream_model picks it)",
            group=GROUP_OPTIONAL,
        )
    return Check(
        "fast-recognition",
        label,
        "warn",
        "%s — %s" % (whisper, speech_moonshine.unavailable_reason() or "unavailable"),
        "Settings → Voice → Install fast recognition (Moonshine, ~200 MB): "
        "phrase ends land in ~30 ms instead of ~1 s",
        group=GROUP_OPTIONAL,
    )


def check_builtin_speech() -> Check:
    """Informational, never a failure: the operating system's own speech
    engine the voice features use by default (:mod:`backend.web.core.
    speech_system`) — its recognizer cultures and voices, or why there is
    none (plain Linux: local models or an OpenAI-compatible host instead)."""
    from backend.web.core import speech_system

    found = speech_system.probe()
    if found.platform == "none":
        return Check(
            "builtin-speech", "Built-in speech", "info", speech_system.LINUX_NONE
        )
    where = {"windows": "Windows", "wsl": "Windows via WSL", "mac": "macOS"}.get(
        found.platform, found.platform
    )
    parts = [
        "recognition: "
        + (
            ", ".join(found.recognizers)
            if found.stt_ok and found.recognizers
            else found.stt_detail
        ),
        "voices: " + (", ".join(found.voices) if found.tts_ok else found.tts_detail),
    ]
    return Check(
        "builtin-speech",
        "Built-in speech",
        "ok" if found.stt_ok and found.tts_ok else "info",
        "%s — %s" % (where, "; ".join(parts)),
    )


#: A probe may answer ``None`` — "doesn't apply on this host" (the Assistant
#: CLI check when the Assistant uses the default provider) — and is then left
#: out of the report entirely; or a list (one row per synced agent CLI).
#: How long the Windows-drive check waits for the drive to answer a ``stat``.
DRIVE_PROBE_TIMEOUT_S = 3.0


def check_windows_drive() -> Optional[Check]:
    """WSL only: ``stat`` the files agent CLIs read on the Windows drive before
    they will start (each provider's ``start_paths``: Claude Code's
    administrator policy file, …), all at once under
    :data:`DRIVE_PROBE_TIMEOUT_S`. A drive that does not answer — a stalled
    9p mount under memory pressure, after the host slept — makes those CLIs
    refuse to start (Claude Code: "Unable to read managed policy settings …
    EIO"); MindFlock retries such a start by itself, and this row says why
    it happens. None off WSL, or when no provider names such a path."""
    if osenv.os_kind() != "wsl":
        return None
    from backend import providers
    from backend.providers import start_failures as sf

    paths = sf.known_paths(
        [
            p
            for prov in providers.all_providers()
            for p in (prov.start_paths() or ())
            if sf.windows_drive(p)
        ]
    )
    if not paths:
        return None
    answers = sf.probe_paths(paths, DRIVE_PROBE_TIMEOUT_S)
    label = "Windows drive"
    repaired = ""
    if any(sf.probe_failing(st, d) for st, d in answers.values()):
        # A mount that has gone bad never clears by itself: remount it when
        # the repair is installed (backend.wsl_drvfs), then look again.
        from backend import wsl_drvfs

        drives = wsl_drvfs.ensure(force=True)
        if any(d.state == wsl_drvfs.REMOUNTED for d in drives):
            repaired = "; it had stopped answering and was remounted just now"
            answers = sf.probe_paths(paths, DRIVE_PROBE_TIMEOUT_S)
        note = next(
            (
                wsl_drvfs.repair_sentence(d)
                for d in drives
                if d.state == wsl_drvfs.BROKEN
            ),
            "",
        )
    else:
        note = ""
    for path, (state, detail) in answers.items():
        if not sf.probe_failing(state, detail):
            continue
        failure = sf.StartFailure(
            cause=sf.IO_ERROR, retry=True, errno=detail or "", path=path
        )
        what = (
            "did not answer in %ds" % DRIVE_PROBE_TIMEOUT_S
            if state == sf.PROBE_STALLED
            else "answered with %s" % detail
        )
        return Check(
            "windows-drive",
            label,
            "warn",
            "%s %s. The Windows drive isn't answering inside WSL, and agent "
            "CLIs that read it before they start (Claude Code reads its "
            "administrator policy there) refuse to start until it does. "
            "MindFlock retries such a start by itself." % (path, what),
            fix=note or sf.fix(failure),
        )
    errors = [(p, d) for p, (st, d) in answers.items() if st == sf.PROBE_ERROR]
    if errors:
        path, detail = errors[0]
        failure = sf.StartFailure(
            cause=sf.cause_of(detail)[0], retry=False, errno=detail, path=path
        )
        return Check(
            "windows-drive", label, "info", "%s: %s" % (path, sf.meaning(failure))
        )
    return Check(
        "windows-drive",
        label,
        "ok",
        "answers (%s)%s" % (", ".join(paths), repaired),
    )


def check_windows_drive_repair() -> Optional[Check]:
    """WSL only: whether MindFlock can remount a Windows drive that has gone
    bad (:mod:`backend.wsl_drvfs`: a root-owned helper and one sudoers rule
    for it). After a long uptime the drive's mount can answer EIO for every
    path until it is replaced, and Claude Code then refuses to start; with
    the helper installed MindFlock replaces it by itself. Part of the
    one-shot install (``doctor --fix``). None off WSL."""
    if osenv.os_kind() != "wsl":
        return None
    from backend import wsl_drvfs

    cid, label = "windows-drive-repair", "Windows drive repair"
    problem = wsl_drvfs.helper_problem(fresh=True)
    if not problem:
        return Check(
            cid,
            label,
            "ok",
            "installed: a Windows drive that stops answering inside WSL is "
            "remounted by itself",
            group=GROUP_RUN,
        )
    return Check(
        cid,
        label,
        "warn",
        "NOT READY. " + wsl_drvfs.helper_sentence(problem),
        fix="%s  (in a real terminal on this computer; asks for your "
        "password once)" % wsl_drvfs.INSTALL_HINT,
        cmd=wsl_drvfs.install_command(),
        install=True,
        group=GROUP_RUN,
    )


CHECKS_BY_ID: dict[str, Callable[[], "Optional[Check] | List[Check]"]] = {
    "git": check_git,
    "git-identity": check_git_identity,
    "tmux": check_tmux,
    "herdr": check_herdr,
    "session-host": check_session_host,
    "python": check_python,
    "gh": check_gh,
    "agent-cli": check_agent_cli,
    "assistant-cli": check_assistant_cli,
    "node": check_node,
    "agent-auth": check_agent_auth,
    "agent-auth-referenced": check_referenced_agents_auth,
    "synced-agents": check_synced_agents,
    "local-model": check_local_model,
    "uv": check_uv,
    "clipboard": check_clipboard,
    "tailscale": check_tailscale,
    "tailnet-mtu": check_tailnet_mtu,
    "windows-drive": check_windows_drive,
    "windows-drive-repair": check_windows_drive_repair,
    "bwrap": check_bwrap,
    "cloudflared": check_cloudflared,
    "devices-anywhere": check_devices_anywhere,
    "state-schema": check_state_schema,
    "cache-seeds": check_cache_seeds,
    "db-drivers": check_db_drivers,
    "voice-packages": check_voice_packages,
    "fast-recognition": check_fast_recognition,
    "builtin-speech": check_builtin_speech,
}

_ALL_CHECKS: List[Callable[[], "Optional[Check] | List[Check]"]] = list(
    CHECKS_BY_ID.values()
)


def _check_crashed_detail(err: BaseException) -> str:
    """The line a check that threw shows: the check itself could not run (not
    that the thing it checks is broken), try again, and the exception as a
    short detail — its first line, capped."""
    why = (str(err).strip().splitlines() or [""])[0] or type(err).__name__
    if len(why) > 120:
        why = why[:117] + "..."
    return "This check couldn't run, so its result is unknown. Try again. (%s)" % why


def run_checks(group: str = "") -> List[Check]:
    """Run every check; an individual probe blowing up becomes a ``warn`` result
    (the doctor itself must never 500). ``group`` runs only that heading's
    probes (``"run"``: the few a boot banner needs, without the slow extras)."""
    out: List[Check] = []
    fns = (
        [fn for cid, fn in CHECKS_BY_ID.items() if group_of(cid) == group]
        if group
        else _ALL_CHECKS
    )
    for fn in fns:
        try:
            check = fn()
        except Exception as err:  # noqa: BLE001 — degrade, never raise
            cid = fn.__name__.removeprefix("check_").replace("_", "-")
            check = Check(cid, cid, "warn", _check_crashed_detail(err))
        if isinstance(check, list):
            out.extend(check)
        elif check is not None:
            out.append(check)
    _note_setup_progress(out)
    return out


def _note_setup_progress(checks: List[Check]) -> None:
    """Tell the first-run checklist what this run found: ``tools`` is done when
    no required check fails, ``agent_login`` when the default agent CLI is
    installed and signed in (:mod:`backend.web.core.setup_steps`). Best-effort:
    the doctor must never fail over a bookkeeping flag."""
    try:
        from backend.web.core import setup_steps

        setup_steps.note_doctor(checks)
    except Exception:  # noqa: BLE001 — advisory flags only
        pass


def _is_brew_cmd(cmd: str) -> bool:
    """Whether an install step's command is a Homebrew one (``brew …``)."""
    return (cmd or "").lstrip().split(" ", 1)[0] == "brew"


def _pkg_install_line(pkgs: List[str]) -> str:
    """ONE command installing every package in ``pkgs`` with this host's package
    manager (non-interactive: the user already said yes to the whole plan)."""
    names = " ".join(pkgs)
    if osenv.os_kind() == "macos":
        if shutil.which("brew"):
            return f"brew install {names}"
        # Homebrew installed earlier in this same script, or present but off
        # this process's PATH (a desktop-launched engine): put it on PATH first.
        return f"{_BREW_SHELLENV}; brew install {names}"
    mgr = _linux_pkg_manager()
    if mgr == "pacman":
        return f"sudo pacman -S --needed --noconfirm {names}"
    if mgr == "zypper":
        return f"sudo zypper --non-interactive install {names}"
    if mgr == "dnf":
        return f"sudo dnf install -y {names}"
    # `;` not `&&`: one broken third-party source makes `update` exit non-zero
    # while the distro's own lists refreshed fine, and the install still works.
    return f"sudo apt-get update; sudo apt-get install -y {names}"


#: Prepended to every install script. Running as root (a container, a fresh
#: VPS) there may be no sudo at all, so it becomes a pass-through.
_SCRIPT_HEAD = """#!/bin/sh
# MindFlock: install everything this machine is missing, in one go.
if [ "$(id -u)" = 0 ] && ! command -v sudo >/dev/null 2>&1; then
  sudo() { "$@"; }
fi
failed=""
"""


def install_plan(checks: List[Check]) -> dict:
    """Everything missing that this host needs, as ONE runnable script.

    Every ``install`` check that has a system package joins a single
    package-manager run (one sudo prompt, one ``apt-get update``); the rest run
    their own installers after it, each in turn, so one failure doesn't stop
    the others. The script ends by saying what failed, and exits non-zero if
    anything did. On a Mac without Homebrew, installing Homebrew is the first
    step whenever there is a package — or a ``brew …`` step of its own, such
    as a cask — to install.

    Returns ``{"steps": [{"id", "label", "cmd"}], "packages": [...],
    "script": str}`` — ``steps`` empty (and ``script`` ``""``) when there is
    nothing to install.
    """
    wanted = [c for c in checks if c.install and c.status != "ok" and (c.pkg or c.cmd)]
    if osenv.os_kind() == "windows":
        return _install_plan_windows(wanted)
    pkgs: List[str] = []
    steps: List[dict] = []
    pkg_labels: List[str] = []
    for c in wanted:
        if c.pkg:
            if c.pkg not in pkgs:
                pkgs.append(c.pkg)
            pkg_labels.append(c.label)
    # Installers of their own that are brew too (`brew install --cask
    # tailscale-app`): they need Homebrew exactly like the package run does.
    brew_cmds = any(not c.pkg and _is_brew_cmd(c.cmd) for c in wanted)
    macos = osenv.os_kind() == "macos"
    if (pkgs or brew_cmds) and macos and not _brew_installed():
        # A fresh Mac has no Homebrew, and every package below is a `brew
        # install` — so Homebrew itself goes first (it asks for the password
        # once, in the install terminal).
        steps.append(
            {
                "id": "homebrew",
                "label": "Homebrew (the macOS package manager)",
                "cmd": _BREW_INSTALL,
            }
        )
    if pkgs:
        steps.append(
            {
                "id": "packages",
                "label": "system packages: " + ", ".join(pkgs),
                "cmd": _pkg_install_line(pkgs),
            }
        )
    for c in wanted:
        if not c.pkg:
            cmd = c.cmd
            if macos and _is_brew_cmd(cmd) and not shutil.which("brew"):
                # Just installed above, or present but off this PATH.
                cmd = f"{_BREW_SHELLENV}; {cmd}"
            steps.append({"id": c.id, "label": c.label, "cmd": cmd})
    if not steps:
        return {"steps": [], "packages": [], "script": ""}
    import shlex

    body = [_SCRIPT_HEAD]
    for st in steps:
        label = shlex.quote(st["label"])
        body.append(
            f"echo; echo '==> '{label}\n"
            f"( {st['cmd']} ) || failed=\"$failed\n  - \"{label}\n"
        )
    body.append(
        "echo\n"
        'if [ -n "$failed" ]; then\n'
        '  printf "[mindflock] these did not install:%b\\n" "$failed"\n'
        "  exit 1\n"
        "fi\n"
        "echo '[mindflock] everything installed. Open a new terminal if a tool "
        "is still not found (PATH).'\n"
    )
    return {"steps": steps, "packages": pkgs, "script": "".join(body)}


def _ps_quote(text: str) -> str:
    """``text`` as a single-quoted PowerShell literal."""
    return "'" + str(text).replace("'", "''") + "'"


#: The PowerShell install script's head: ``S`` runs one step in a child
#: PowerShell (an installer's own ``exit`` ends that child, not the plan),
#: then re-reads PATH from the registry so the next step finds what this one
#: installed (winget's Git before npm's CLI, …).
_PS_HEAD = (
    "$ErrorActionPreference='Continue';$ProgressPreference='SilentlyContinue';"
    "$global:f=@();function W($t){[Console]::WriteLine($t)};"
    "function S($l,$c){W '';W ('==> '+$l);"
    "& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command $c;"
    "if($LASTEXITCODE -ne 0){$global:f+=$l};"
    "$env:Path=$env:Path+';'+[Environment]::GetEnvironmentVariable('Path','Machine')"
    "+';'+[Environment]::GetEnvironmentVariable('Path','User')}\n"
)

#: Messages go through ``[Console]::WriteLine`` (``W``), not ``Write-Host``:
#: with ``-EncodedCommand`` and a redirected stderr, Windows PowerShell 5.1
#: also serializes every Write-Host record onto stderr as CLIXML.
_PS_TAIL = (
    "W '';if($global:f.Count){W '[mindflock] these did not install:';"
    "$global:f|ForEach-Object{W ('  - '+$_)};exit 1}\n"
    "W '[mindflock] everything installed. Open a new terminal if a tool "
    "is still not found (PATH).'\n"
)


def _install_plan_windows(wanted: List[Check]) -> dict:
    """:func:`install_plan` on native Windows: winget installs first (they put
    Git, Node and uv on PATH for the installers after them), then each tool's
    own installer, every one run in turn so one failure doesn't stop the rest.

    ``script`` is ONE ``powershell -EncodedCommand`` line, because the callers
    hand it to a shell as is (``doctor --fix``: ``cmd.exe``; Setup's install
    terminal: Git Bash) — the base64 payload needs no quoting in either.
    ``ps1`` is the same script in clear, for reading. A step command must not
    contain ``"``: PowerShell 5.1 passes it to the child unescaped."""
    steps = [
        {"id": c.id, "label": c.label, "cmd": c.cmd}
        for c in wanted
        if c.cmd and '"' not in c.cmd
    ]
    steps.sort(key=lambda st: 0 if st["cmd"].startswith("winget ") else 1)
    if not steps:
        return {"steps": [], "packages": [], "script": ""}
    body = [_PS_HEAD]
    for st in steps:
        body.append(f"S {_ps_quote(st['label'])} {_ps_quote(st['cmd'])}\n")
    body.append(_PS_TAIL)
    ps1 = "".join(body)
    encoded = base64.b64encode(ps1.encode("utf-16-le")).decode("ascii")
    script = (
        "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass"
        " -EncodedCommand " + encoded
    )
    return {"steps": steps, "packages": [], "script": script, "ps1": ps1}


def to_payload(checks: List[Check]) -> dict:
    """The wire shape served by ``GET /api/doctor``.

    Two fields ride along with the checks because this endpoint is the one
    thing every client already talks to:

    ``version``
        The running engine's version. The desktop shell compares it against its
        own to catch app/engine drift — the app only installs the engine when
        it is *absent*, so updating the app alone silently leaves an old engine
        in place. Serving it over HTTP works identically on macOS, Linux and
        Windows/WSL, unlike shelling out to ``mindflock --version``.
    ``state_notice``
        Present only after a downgrade left the session list empty
        (see :func:`backend.config.state.downgrade_notice`); drives the UI
        banner that explains where the preserved file went.
    """
    from backend import __version__
    from backend.config import state as state_mod

    plan = install_plan(checks)
    return {
        "checks": [c.to_dict() for c in checks],
        "ok": all(c.status != "fail" for c in checks),
        # What "Install everything missing" would run — the steps only; the
        # script itself is rebuilt server-side when the terminal opens, so a
        # client can never hand the server a command to run.
        "install": {"steps": plan["steps"], "packages": plan["packages"]},
        "version": __version__,
        "state_notice": state_mod.downgrade_notice(),
    }
