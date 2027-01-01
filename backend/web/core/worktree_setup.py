"""Per-worktree setup scripts, untracked-file propagation, and check runs.

Roadmap O2 + O3. A fresh worktree is missing everything git doesn't track —
``node_modules``, ``.venv``, ``.env`` — so the agent "fails immediately"
(the single most-requested feature across every competing session manager's
tracker). This module wires the existing :mod:`backend.workspace_setup`
machinery (already used by provisioned workspaces) into *plain* worktree
sessions, configured by a file committed to the target repo:

``<repo>/.mindflock.toml``::

    [workspace]
    setup_commands = ["npm install"]     # run in each new worktree, in order
    copy_untracked = [".env", ".env.local"]  # repo files copied into it first
    check_command  = "npm test"          # O3 verification gate (see below)

Every new plain worktree also gets the automatic half of the recipe
(:mod:`backend.worktree_prepare`), with no file at all: well-known pin files
(``.python-version`` …) carried from the source checkout, and each tracked
lockfile's dependencies made ready (uv from its cache, ``node_modules``
cloned from the source when the lockfile matches, else installed). That part
never holds prompts: it runs in the background while the agent reads code,
and the agent is told (a note on its first prompt, ``setup`` in MCP
``whoami``). Declared ``setup_commands`` (the repo's, then the user's
``repository.worktree_setup`` block) run after it and keep their contract:
queued prompts wait for them. The gate (``check_command``) stays opt-in.
(Provisioned workspaces keep their config.toml auto-detection.)

Trust: the commands a repository declares (``setup_commands``,
``check_command``) run only once a person approved their exact text
(:mod:`backend.web.core.setup_trust`, keyed by repository + SHA-256 of the
text, earlier approvals remembered). Until then the worktree is made, the
automatic preparation runs, and the status says ``state: "approval"`` with
the text (``approval``); queued prompts wait. Commands from the user's own
Settings block need no approval, and nothing ever runs for a shared
(peer-link) folder, whose ``.mindflock.toml`` came from another machine.

The dependency installs run the tree's code (a build backend, a
``preinstall``), so they run as they are only for a tree whose install is
trusted (:func:`install_trust`: its deciding files match the source
checkout's, or its commit is the source's history; never a session marked
as someone else's pull request). Otherwise each step runs its safe install
(scripts and builds off) and the full installs, with every declared command
after them (the user's Settings commands too: they would run in that tree),
wait for one approval of kind ``install`` (status ``held`` lists the
steps); the automatic part still never holds prompts by itself.

Every command sees MindFlock's workspace variables (``MINDFLOCK_ROOT_PATH``,
``MINDFLOCK_WORKTREE_PATH``, ``MINDFLOCK_WORKSPACE_NAME``) and the same values
under the names other worktree tools set (``CONDUCTOR_ROOT_PATH``,
``CONDUCTOR_WORKSPACE_PATH``, ``CONDUCTOR_WORKSPACE_NAME``,
``GHOSTX_ROOT_PATH``), so a repository's scripts written for those run
unchanged. ``[workspace] secrets = ["NAME", …]`` lists the environment
variable NAMES a project needs (never values); a name set nowhere (not in
the server's environment, not in the worktree's ``.env``) is reported at
session start (``secrets_missing`` in the status, a line in the log).

Both runners execute in a background thread, appending to a log file in the
worktree and maintaining a small status JSON next to it (state
``running`` → ``ok`` | ``failed``). All four artifacts use the
``.mindflock_*`` marker naming and are added to
:data:`backend.workspace_setup.WORKSPACE_ARTIFACTS` so they never appear
in diffs or commits. Events (``session.setup_started`` /
``session.setup_finished`` / ``session.check_started`` /
``session.check_finished``) go over the bus for the UI, shell hooks, and
addons.

The **check run** (O3) is the verification gate: it records the worktree's
HEAD sha when it finishes, so a result only vouches for the commit it ran
against — the push endpoint soft-gates on ``state == ok and sha == HEAD``
and the UI chip shows stale results as such.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import re
from typing import List, Optional

from backend import compat
from backend import worktree_prepare as _prep
from backend.session import scratch as _scratch
from backend.web.core import events as _events
from backend.web.core import ports as _ports
from backend.workspace_setup import WorkspaceConfigError, parse_setup_commands
from backend import gitutil as _gitutil

try:  # Python 3.11+
    import tomllib
except ImportError:  # pragma: no cover - py3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]

CONFIG_NAME = ".mindflock.toml"

SETUP_LOG = ".mindflock_setup.log"
SETUP_STATUS = ".mindflock_setup.json"
CHECK_LOG = ".mindflock_check.log"
CHECK_STATUS = ".mindflock_check.json"

#: A ``secrets`` entry: an environment variable NAME.
SECRET_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
MAX_SECRETS = 100

# One live runner per (worktree, kind) so a rerun can't race a running one.
_running_lock = threading.Lock()
_running: set = set()  # {(wt_path, "setup"|"check")}


class WorkspaceConfig:
    """Parsed ``[workspace]`` table of a repo's ``.mindflock.toml``."""

    def __init__(
        self,
        setup_commands: Optional[List[str]] = None,
        copy_untracked: Optional[List[str]] = None,
        check_command: str = "",
        verify_on_push: bool = False,
        dependencies: str = "auto",
        repo_setup_commands: Optional[List[str]] = None,
        secrets: Optional[List[str]] = None,
    ) -> None:
        self.setup_commands = setup_commands  # None = not configured
        # The part of ``setup_commands`` the REPOSITORY declared (what needs a
        # person's approval, :mod:`setup_trust`); the user's Settings block is
        # the rest. Unknown (a hand-built config) = all of it: fail closed.
        self.repo_setup_commands = (
            list(repo_setup_commands)
            if repo_setup_commands is not None
            else list(setup_commands or [])
        )
        # Env var NAMES the project needs (``[workspace] secrets``).
        self.secrets = list(secrets or [])
        self.copy_untracked = copy_untracked or []
        # The automatic dependency step: auto | install | off
        # (backend.worktree_prepare.DEPENDENCY_MODES).
        self.dependencies = (
            dependencies if dependencies in _prep.DEPENDENCY_MODES else "auto"
        )
        self.check_command = check_command
        # Whether a push in this repo should automatically have a Verify test
        # plan written for it. Default False, and deliberately so: generating a
        # plan is a real model call per push, and a Verify list that fills up on
        # its own destroys the one number the feature exists to show — how many
        # shipped things nobody has checked. A badge that over-counts stops being
        # read. So the button on a session is the normal way to get a plan, and
        # this key is how a repo whose work always warrants a manual test says
        # "do it for me" — the same explicit-opt-in bargain ``check_command``
        # already makes two fields up.
        self.verify_on_push = verify_on_push

    @property
    def has_setup(self) -> bool:
        """Whether anything is DECLARED (commands, files to carry, secret names)."""
        return (
            bool(self.setup_commands) or bool(self.copy_untracked) or bool(self.secrets)
        )

    @property
    def holds_prompts(self) -> bool:
        """Declared setup commands hold queued prompts until they succeed;
        the automatic part of the recipe never does."""
        return bool(self.setup_commands)


def _in_peer_folder(path: str) -> bool:
    """A shared (peer-link) folder, or undecidable: its ``.mindflock.toml`` was
    written by a remote collaborator's agent, so its commands never run on
    this host (setup, check, the auto check-run). Fail closed."""
    if not path:
        return False
    try:
        from backend.peer import paths as _peer_paths

        return _peer_paths.is_inside_peer_root(path)
    except Exception:  # noqa: BLE001
        return True


def load_config(repo_path: str) -> WorkspaceConfig:
    """Read ``<repo>/.mindflock.toml``. Missing/invalid file = empty config.

    A malformed file is reported (once per read, via the returned empty
    config's log line) rather than raised — session creation must never
    fail because of a typo in an optional config file. A shared (peer-link)
    folder always reads as the empty config.
    """
    if _in_peer_folder(repo_path):
        return WorkspaceConfig()
    path = os.path.join(repo_path or "", CONFIG_NAME)
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except FileNotFoundError:
        return WorkspaceConfig()
    except Exception:  # noqa: BLE001 — malformed toml
        return WorkspaceConfig()
    try:
        commands = parse_setup_commands(raw)
    except WorkspaceConfigError:
        commands = None
    ws = raw.get("workspace", {}) or {}
    copy_untracked = ws.get("copy_untracked") or []
    if not (
        isinstance(copy_untracked, list)
        and all(isinstance(p, str) for p in copy_untracked)
    ):
        copy_untracked = []
    check = ws.get("check_command", "")
    if not isinstance(check, str):
        check = ""
    deps = ws.get("dependencies", "auto")
    deps = deps.strip().lower() if isinstance(deps, str) else "auto"
    secrets = ws.get("secrets") or []
    if not isinstance(secrets, list):
        secrets = []
    secrets = [
        n.strip()
        for n in secrets
        if isinstance(n, str) and SECRET_NAME_RE.match(n.strip())
    ][:MAX_SECRETS]
    # Strict ``is True``: only the boolean turns this on. A repo that wrote
    # ``verify_on_push = "no"`` or ``= 0`` meant no, and Python's truthiness
    # would read the string as yes — spending a model call per push on the
    # strength of a typo. Anything that is not literally ``true`` is off, which
    # is also the safe direction for a key whose default is off.
    return WorkspaceConfig(
        setup_commands=commands,
        copy_untracked=[p.strip() for p in copy_untracked if p.strip()],
        check_command=check.strip(),
        verify_on_push=ws.get("verify_on_push") is True,
        dependencies=deps,
        repo_setup_commands=list(commands or []),
        secrets=secrets,
    )


def _user_block(repo_path: str) -> dict:
    """The user's ``repository.worktree_setup`` block for the repo at
    ``repo_path`` (by absolute path, else by its origin's ``owner/name``), or
    ``{}``. Never raises."""
    try:
        from backend.config import settings as _settings

        table = _settings.load_settings().repository.worktree_setup or {}
    except Exception:  # noqa: BLE001 — a settings fault never blocks a create
        return {}
    if not table or not repo_path:
        return {}
    try:
        real = os.path.realpath(os.path.expanduser(repo_path))
    except Exception:  # noqa: BLE001
        real = ""
    for key, block in table.items():
        if key.startswith(("/", "~")) or (len(key) > 2 and key[1] == ":"):
            try:
                if os.path.realpath(os.path.expanduser(key)) == real:
                    return dict(block)
            except Exception:  # noqa: BLE001
                continue
    try:
        from backend.session import provisioned as _prov

        slug = _prov.repo_slug_for(_prov._git_origin_url(repo_path)).lower()
    except Exception:  # noqa: BLE001
        slug = ""
    if slug:
        for key, block in table.items():
            if key.strip().lower() == slug:
                return dict(block)
    return {}


def load_setup_config(config_dir: str, repo_path: str = "") -> WorkspaceConfig:
    """:func:`load_config` of ``config_dir`` merged with the user's
    ``repository.worktree_setup`` block for ``repo_path`` (default: the same
    folder): the repo's commands first, then the user's; files carried from
    both; the user's ``dependencies`` wins. A shared folder gets neither."""
    cfg = load_config(config_dir)
    if _in_peer_folder(config_dir) or _in_peer_folder(repo_path or config_dir):
        return cfg
    block = _user_block(repo_path or config_dir)
    if not block:
        return cfg
    commands = list(cfg.setup_commands or []) + list(block.get("setup_commands") or [])
    carry = list(cfg.copy_untracked)
    carry += [p for p in block.get("copy_untracked") or [] if p not in carry]
    cfg.setup_commands = (
        commands if commands or cfg.setup_commands is not None else None
    )
    cfg.copy_untracked = carry
    if block.get("dependencies") in _prep.DEPENDENCY_MODES:
        cfg.dependencies = block["dependencies"]
    return cfg


def dependency_plan(checkout: str, cfg: WorkspaceConfig, source: str = "") -> list:
    """The automatic dependency steps a worktree of ``checkout`` will run
    (``[]`` when switched off for the repo or the machine). In ``auto`` mode
    only what ``source`` (default: ``checkout``) has installed."""
    if cfg.dependencies == "off" or _prep.deps_disabled():
        return []
    if not checkout or _in_peer_folder(checkout):
        return []
    mirror = (source or checkout) if cfg.dependencies == "auto" else ""
    return _prep.plan_dependencies(checkout, mirror)


def prompt_note(steps: list) -> str:
    """What an agent's first prompt is told while its worktree's dependencies
    are still being made ready ("" when there are none)."""
    if not steps:
        return ""
    what = ", ".join(s.name for s in steps)
    return (
        "\n\n(MindFlock: this worktree's dependencies are being prepared in the "
        "background — %s. Read and edit code now; before running tests or "
        'builds, check that `%s` says "state": "ok" (the `setup` field of '
        "the whoami tool says the same; log: `%s`).)" % (what, SETUP_STATUS, SETUP_LOG)
    )


# --- untracked-file propagation --------------------------------------------
def copy_untracked(repo_path: str, wt_path: str, patterns: List[str]) -> List[str]:
    """Copy declared untracked files/dirs from the repo into the worktree.

    Paths are repo-root-relative; escapes (``..``, absolute) are rejected.
    Never overwrites something already in the worktree and never raises —
    a missing source is simply skipped. Returns the paths actually copied.
    (Only the declared list: :func:`start_setup` adds the default pins.)
    """
    return _prep.carry_files(repo_path, wt_path, patterns, defaults=False)


# --- status files ------------------------------------------------------------
def _read_own(path: str, **kw):
    """Open one of MindFlock's own files in a tree to read it, never through
    a link a tree commits under its name (it could point at a secret that
    would then be shown)."""
    if os.path.islink(path):
        raise OSError("%s is a link" % path)
    return open(path, encoding="utf-8", **kw)


def _read_status(wt_path: str, name: str) -> Optional[dict]:
    try:
        with _read_own(os.path.join(wt_path, name)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _write_status(wt_path: str, name: str, status: dict) -> None:
    """Write a status file of MindFlock's: never through a link a tree
    commits under its name, through a temporary file whose name nobody can
    guess (:func:`backend.session.scratch.write`)."""
    try:
        _scratch.write(os.path.join(wt_path, name), json.dumps(status))
    except Exception:  # noqa: BLE001 — status is advisory
        pass


def _open_log(wt_path: str, name: str):
    """One of MindFlock's run logs in ``wt_path``, opened to append."""
    return _scratch.open_append(os.path.join(wt_path, name))


def setup_status(wt_path: str) -> Optional[dict]:
    """``{state, rc, started, finished, commands, copied}`` or None."""
    return _read_status(wt_path, SETUP_STATUS)


def check_status(wt_path: str) -> Optional[dict]:
    """``{state, rc, sha, command, started, finished}`` or None."""
    return _read_status(wt_path, CHECK_STATUS)


def clear_check(wt_path: str) -> bool:
    """Forget the recorded check result. Returns whether a file was removed.

    Only ever called for a result that is already STALE (its sha is not HEAD) —
    the push gate reads this file, so deleting a failure that still describes the
    current commit would silently un-gate the very push it exists to hold.
    """
    try:
        os.unlink(os.path.join(wt_path, CHECK_STATUS))
        return True
    except Exception:  # noqa: BLE001 — absent (or unremovable) is a no-op
        return False


def log_tail(wt_path: str, name: str, lines: int = 200) -> str:
    """Last ``lines`` lines of a runner log ("" when absent)."""
    try:
        with _read_own(os.path.join(wt_path, name), errors="replace") as f:
            return "".join(f.readlines()[-max(1, min(lines, 2000)) :])
    except Exception:  # noqa: BLE001
        return ""


def _head_sha(wt_path: str) -> str:
    try:
        r = subprocess.run(
            ["git", "-C", wt_path, "rev-parse", "HEAD"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        return ""


# --- env ---------------------------------------------------------------------
def workspace_env(root: str, wt_path: str) -> dict:
    """The workspace variables every setup/check command sees: MindFlock's
    own names, plus the same values under the names other worktree tools
    set (Conductor's ``CONDUCTOR_*``; GhostX's root),
    so a repository's scripts written for those run unchanged."""
    root = root or wt_path
    name = os.path.basename(os.path.normpath(wt_path)) if wt_path else ""
    return {
        "MINDFLOCK_ROOT_PATH": root,
        "MINDFLOCK_WORKTREE_PATH": wt_path,
        "MINDFLOCK_WORKSPACE_NAME": name,
        "CONDUCTOR_ROOT_PATH": root,
        "CONDUCTOR_WORKSPACE_PATH": wt_path,
        "CONDUCTOR_WORKSPACE_NAME": name,
        "GHOSTX_ROOT_PATH": root,
    }


def _dotenv_names(wt_path: str) -> set:
    """Variable names a worktree's ``.env`` defines (names only; values are
    never read past the ``=``)."""
    names = set()
    try:
        with open(
            os.path.join(wt_path, ".env"), encoding="utf-8", errors="replace"
        ) as f:
            for line in f.read(256 * 1024).splitlines():
                line = line.strip()
                if line.startswith("export "):
                    line = line[len("export ") :].lstrip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                names.add(line.split("=", 1)[0].strip())
    except OSError:
        pass
    return names


def missing_secrets(
    cfg: "WorkspaceConfig", wt_path: str, extra: Optional[dict] = None
) -> List[str]:
    """The ``secrets`` names set nowhere a session would see them: not in
    this server's environment (which the agent inherits), not in ``extra``
    (the session's own env), not in the worktree's ``.env``."""
    if not cfg.secrets:
        return []
    have = set(os.environ) | set(extra or {}) | _dotenv_names(wt_path)
    return [n for n in cfg.secrets if n not in have]


# --- runners -----------------------------------------------------------------
def _run_logged(
    commands: List[str],
    wt_path: str,
    log_name: str,
    title: str = "",
    root: str = "",
) -> int:
    """Run shell commands in order, appending output to the log. Returns rc.

    Commands see the session's O4 port block (``PORT`` etc.) so a setup step
    (seed a DB, prebuild) and the agent's dev server agree on ports, and the
    workspace variables (:func:`workspace_env`).
    """
    env = dict(os.environ)
    env.update(workspace_env(root, wt_path))
    if title:
        try:
            env.update(_ports.env_for(title))
        except Exception:  # noqa: BLE001 — ports are a nicety, not a gate
            pass
    with _open_log(wt_path, log_name) as logf:
        for command in commands:
            logf.write("$ %s\n" % _prep.shown(command))
            logf.flush()
            try:
                # A setup command is a POSIX shell string: run by /bin/sh
                # (shell=True) here, by Git for Windows' bash on Windows.
                cp = subprocess.run(
                    (
                        [compat.posix_shell(), "-c", command]
                        if compat.IS_WINDOWS
                        else command
                    ),
                    shell=not compat.IS_WINDOWS,
                    cwd=wt_path,
                    env=env,
                    stdout=logf,
                    stderr=subprocess.STDOUT,
                    timeout=900,  # generous: installs/builds, but never forever
                )
            except subprocess.TimeoutExpired:
                logf.write("[timed out after 900s: %s]\n" % _prep.shown(command))
                return 124
            if cp.returncode != 0:
                logf.write("[exit %d]\n" % cp.returncode)
                return cp.returncode
    return 0


def _note_crash(wt_path: str, log_name: str, err: BaseException) -> None:
    """Append a runner-body crash to the run log so a ``failed`` status has a
    trace. Best-effort: never raises (a failing log write must not mask the
    original crash or, worse, re-wedge the status)."""
    try:
        with _open_log(wt_path, log_name) as logf:
            logf.write("[runner crashed: %s]\n" % _prep.one_line(repr(err)))
    except OSError:
        pass


def _runner(kind: str, title: str, wt_path: str, run) -> None:
    key = (wt_path, kind)
    with _running_lock:
        if key in _running:
            return
        _running.add(key)
    try:
        run()
    finally:
        with _running_lock:
            _running.discard(key)


def is_running(wt_path: str, kind: str) -> bool:
    with _running_lock:
        return (wt_path, kind) in _running


def start_setup(
    title: str,
    repo_path: str,
    wt_path: str,
    cfg: Optional[WorkspaceConfig] = None,
    *,
    resume: bool = False,
) -> bool:
    """Kick off the "prepare a new worktree" pass (background thread).

    Synchronously, before returning (fast, and must precede everything that
    reads them): the default pin files and the declared ``copy_untracked``
    entries are carried from ``repo_path``. Then, in a thread: the automatic
    dependency steps (:func:`dependency_plan` of the worktree), then the
    declared ``setup_commands``, all logged to :data:`SETUP_LOG`. The status
    (:data:`SETUP_STATUS`) says ``hold`` — whether queued prompts wait for it
    (only declared commands make them) — and, on a failure, ``error``: the
    one-line why. Returns False when there is nothing to do or a run is
    already live for this worktree.

    The repository's own commands run only when a person approved their
    text (:func:`setup_trust.gate`); otherwise nothing declared runs, the
    status ends ``state: "approval"`` with ``approval`` (the request), and
    prompts stay held. ``resume`` = the person just approved: run the
    declared commands only (the carry and the dependency steps already ran),
    keeping the earlier status's record of them.
    """
    if _in_peer_folder(wt_path) or _in_peer_folder(repo_path):
        return False
    cfg = cfg or load_setup_config(repo_path)
    if not wt_path or not os.path.isdir(wt_path):
        return False
    if is_running(wt_path, "setup"):
        return False
    # A link (or a folder) a tree commits under one of MindFlock's own file
    # names is taken away before anything here writes (the log, the status).
    _scratch.clear(wt_path)
    before = (setup_status(wt_path) or {}) if resume else {}
    copied = [] if resume else _prep.carry_files(repo_path, wt_path, cfg.copy_untracked)
    if resume:
        # The installs that waited for the approval (the rest already ran).
        steps = [
            _prep.DepStep(
                str(h["manager"]), str(h.get("dir") or ""), str(h["lockfile"])
            )
            for h in before.get("held") or []
            if isinstance(h, dict) and h.get("manager") and h.get("lockfile")
        ]
    else:
        steps = dependency_plan(wt_path, cfg, source=repo_path)
    commands = list(cfg.setup_commands or [])
    repo_commands = [c for c in cfg.repo_setup_commands if c]
    missing = missing_secrets(cfg, wt_path, _session_env(title))
    if not (copied or steps or commands or cfg.has_setup):
        return False
    from backend.web.core import setup_trust as _trust

    # May this tree's installs (and the commands after them) run as they are?
    asked: list = []
    trust = (
        install_trust(title, repo_path, wt_path, steps, asked=asked)
        if (steps or commands)
        else None
    )
    approval = None
    safe: list = []  # (step, safe argv | None, why not) — the tree isn't trusted
    held: list = []
    if trust is not None and not trust.trusted:
        held = [(s, _prep.install_command(s, wt_path)) for s in steps]
        safe = [(s,) + _prep.safe_install_command(s, wt_path, trust) for s in steps]
        # Only a lost record is in doubt: the folder's one question is what
        # waits (a yes lets this setup run as for the person's own tree).
        approval = asked[0] if asked else None
    if trust is not None and not trust.trusted and approval is None:
        approval = _trust.gate(
            _trust.KIND_INSTALL,
            # Someone else's folder: for exactly this content of it.
            _trust.pinned_text(
                _prep.install_text(
                    [(s.dir, a) for s, a in held], trust.files, commands
                ),
                title,
                wt_path,
            ),
            repo_path or wt_path,
            title=title,
            wt_path=wt_path,
            why=_prep.install_sentence(trust, safe, commands),
            covers=(
                [(_trust.KIND_SETUP, _trust.setup_text(repo_commands))]
                if repo_commands and not trust.marked
                else ()
            ),
        )
        if approval is None:  # approved before: the full install runs
            safe, held = [], []
    install_waits = approval is not None
    # A marked tree's commands were approved with its content just above.
    if approval is None and repo_commands and not trust.marked:
        approval = _trust.gate(
            _trust.KIND_SETUP,
            _trust.setup_text(repo_commands),
            repo_path or wt_path,
            title=title,
            wt_path=wt_path,
        )
    # The status and log are MindFlock's, never the branch's (see start_check).
    try:
        from backend import workspace_setup as _ws

        _ws.exclude_artifacts(wt_path)
    except Exception:  # noqa: BLE001 — best-effort
        pass
    status = {
        "state": "running",
        "rc": None,
        "started": before.get("started") or time.time(),
        "finished": None,
        "commands": commands,
        "repo_commands": repo_commands,
        "copied": list(before.get("copied") or []) + copied,
        "deps": (
            list(before.get("deps") or []) if resume else [s.to_dict() for s in steps]
        ),
        "steps": list(before.get("steps") or []),
        # The full installs waiting for the approval (kind ``install``).
        "held": [s.to_dict() for s, _a in held],
        "hold": cfg.holds_prompts,
        "error": "",
        "log": SETUP_LOG,
    }
    if missing:
        status["secrets_missing"] = missing
    if approval is not None:
        status["approval"] = _trust.public(approval)
    _write_status(wt_path, SETUP_STATUS, status)
    _events.BUS.emit(
        "session.setup_started",
        session=title,
        data={
            "commands": commands,
            "copied": copied,
            "hold": status["hold"],
            "approval": bool(approval),
            "secrets_missing": missing,
        },
    )

    def run() -> None:
        # `status` starts as "running"; always drive it to a terminal state so
        # the session card can't wedge at "running" if the body raises (a stray
        # OSError from a command spawn used to strand it there forever).
        rc = 1
        error = ""
        try:
            rc = 0
            with _open_log(wt_path, SETUP_LOG) as logf:
                if copied:
                    logf.write(
                        "# carried from the source checkout: %s\n"
                        % ", ".join(_prep.one_line(c) for c in copied)
                    )
                if missing:
                    logf.write(
                        "# secrets this project names in .mindflock.toml are not "
                        "set (not in the environment, not in .env): %s\n"
                        % ", ".join(_prep.one_line(m) for m in missing)
                    )
                if resume:
                    logf.write("# approved: running the declared setup commands\n")
            if install_waits:
                with _open_log(wt_path, SETUP_LOG) as logf:
                    logf.write("# %s\n" % _prep.one_line(approval.get("why", "")))
            for i, step in enumerate(steps):
                argv = safe[i][1] if install_waits else None
                if install_waits and not argv:
                    res = {
                        "name": step.name,
                        "how": "held",
                        "state": "skipped",
                        "seconds": 0,
                        "note": "waits for your approval: %s"
                        % _prep.one_line(safe[i][2]),
                    }
                else:
                    with _open_log(wt_path, SETUP_LOG) as logf:
                        res = _prep.run_dependency_step(
                            step,
                            repo_path,
                            wt_path,
                            cfg.dependencies,
                            logf,
                            command=argv,
                            trusted=not install_waits,
                        )
                status["steps"].append(res)
                _write_status(wt_path, SETUP_STATUS, status)
                if res["state"] == "failed" and not error:
                    rc, error = 1, res.get("note") or ("%s failed" % step.name)
            if install_waits:
                with _open_log(wt_path, SETUP_LOG) as logf:
                    logf.write(
                        "# not run — waiting for your approval:\n%s\n"
                        % "\n".join(
                            "#   " + _prep.one_line(ln)
                            for ln in approval.get("text", "").splitlines()
                        )
                    )
            elif approval is not None:
                with _open_log(wt_path, SETUP_LOG) as logf:
                    logf.write(
                        "# not run — the repository's setup commands wait for "
                        "your approval (they are new or changed):\n%s\n"
                        % "\n".join("#   " + _prep.shown(c) for c in repo_commands)
                    )
            elif commands:
                crc = _run_logged(commands, wt_path, SETUP_LOG, title, repo_path)
                if crc != 0:
                    rc = crc
                    error = error or (
                        "a setup command timed out"
                        if crc == 124
                        else "a setup command exited %d" % crc
                    )
        except Exception as err:  # noqa: BLE001
            rc, error = 1, "setup crashed: %s" % err
            _note_crash(wt_path, SETUP_LOG, err)
        if approval is not None:
            state = "approval"
        else:
            state = "ok" if rc == 0 else "failed"
        status.update(state=state, rc=rc, finished=time.time(), error=error)
        _write_status(wt_path, SETUP_STATUS, status)
        _events.BUS.emit(
            "session.setup_finished",
            session=title,
            new=status["state"],
            data={"rc": rc, "hold": status["hold"], "error": error},
        )

    threading.Thread(
        target=_runner,
        args=("setup", title, wt_path, run),
        name="mindflock-setup-%s" % title,
        daemon=True,
    ).start()
    return True


def install_trust(
    title: str,
    repo_path: str,
    wt_path: str,
    steps: list,
    *,
    asked: Optional[list] = None,
):
    """:func:`backend.worktree_prepare.install_trust` of a worktree made from
    the checkout ``repo_path``: trusted when its deciding files are those of
    that checkout (which the person installed from), of the checkout's own
    commit, or of the remote's default branch (or its commit is reachable from
    one of those, unchanged since) — never when the tree is someone else's
    pull request or built on one (:func:`setup_trust.tree_untrusted`: by
    title, folder or commit), and never vouched for by a ``repo_path`` that is
    itself such a tree (a child session or Verify checkout made from a pull
    request's worktree). A session working in the checkout itself is the
    person's own. While the trust record can't be read, nothing is.
    ``asked``: gets the folder's pending "is this yours?" question when a
    lost record is the only doubt (:func:`setup_trust.marks_doubt`)."""
    from backend.web.core import setup_trust as _trust

    same = bool(repo_path) and os.path.realpath(repo_path) == os.path.realpath(wt_path)
    src = repo_path if repo_path and not same else ""
    why = _trust.tree_untrusted(title, workdir=wt_path, note=True, source=src)
    if not why:
        why = _trust.store_unreadable() if same else _trust.marks_doubt(title, wt_path)
        if why and not same and asked is not None:
            q = _trust.folder_request(wt_path)
            if q is not None:
                asked.append(q)
    if same and not why:
        return _prep.InstallTrust(True, against=repo_path)
    src_why = _trust.tree_untrusted(workdir=src) if src else ""
    vouch = bool(src) and not src_why
    refs = []
    src_head = _prep._rev(repo_path, "HEAD") if vouch else ""
    if src_head:
        refs.append(src_head)
    refs.append("refs/remotes/origin/HEAD")
    return _prep.install_trust(
        wt_path,
        steps,
        sources=[repo_path] if vouch else [],
        refs=refs,
        untrusted=why,
    )


def _session_env(title: str) -> dict:
    """The session's own env (its port block) — what a secret may also come
    from. {} when unknown."""
    if not title:
        return {}
    try:
        return dict(_ports.env_for(title))
    except Exception:  # noqa: BLE001
        return {}


def decline_setup(wt_path: str) -> bool:
    """The person declined the repository's setup commands: the status says
    ``declined`` (nothing of it ran) and stops holding prompts."""
    st = setup_status(wt_path)
    if not st or st.get("state") != "approval":
        return False
    st = dict(st, state="declined", hold=False, finished=time.time())
    _write_status(wt_path, SETUP_STATUS, st)
    try:
        with _open_log(wt_path, SETUP_LOG) as logf:
            logf.write("# declined: the repository's setup commands were not run\n")
    except OSError:
        pass
    return True


def holds_prompts(status: Optional[dict]) -> bool:
    """Whether a setup status holds queued prompts: running, failed or
    waiting for a person's approval, and not the automatic-only kind
    (``hold: false``). A status written before ``hold`` existed holds, as it
    always did."""
    if not status or status.get("state") not in ("running", "failed", "approval"):
        return False
    return status.get("hold", True) is not False


def start_check(title: str, wt_path: str, command: str) -> bool:
    """Kick off a check (verification) run in the worktree. See module doc.

    The command is the repository's (``check_command``), so it runs only
    when a person approved its text (:mod:`setup_trust`). Until then the
    check status reads ``state: "approval"`` with the command and the
    request, nothing runs, and this returns True all the same: the check is
    as good as started — it runs the moment the person approves — so the
    callers that wait for a result (autopilot, team runs) wait for it
    instead of retrying, and the push gate stays shut (its state is not
    ``ok``)."""
    if not command or not wt_path or not os.path.isdir(wt_path):
        return False
    if _in_peer_folder(wt_path):
        return False
    if is_running(wt_path, "check"):
        return False
    from backend.web.core import setup_trust as _trust

    _scratch.clear(wt_path)
    approval = _trust.gate(
        _trust.KIND_CHECK,
        # Someone else's folder: ``npm test`` runs what the folder says, so the
        # approval is for exactly this content of it.
        _trust.pinned_text(_trust.check_text(command), title, wt_path),
        wt_path,
        title=title,
        wt_path=wt_path,
    )
    if approval is not None:
        try:
            from backend import workspace_setup as _ws

            _ws.exclude_artifacts(wt_path)
        except Exception:  # noqa: BLE001 — best-effort
            pass
        _write_status(
            wt_path,
            CHECK_STATUS,
            {
                "state": "approval",
                "rc": None,
                "sha": "",
                "command": command,
                "started": time.time(),
                "finished": None,
                "approval": _trust.public(approval),
            },
        )
        return True
    # The status and log files are MindFlock's, never the branch's: exclude
    # them BEFORE writing them (a plain worktree may not have the exclude
    # yet, and the diff probe's `git add -N .` would otherwise mark them).
    try:
        from backend import workspace_setup as _ws

        _ws.exclude_artifacts(wt_path)
    except Exception:  # noqa: BLE001 — best-effort
        pass
    status = {
        "state": "running",
        "rc": None,
        "sha": "",
        "command": command,
        "started": time.time(),
        "finished": None,
    }
    _write_status(wt_path, CHECK_STATUS, status)
    _events.BUS.emit("session.check_started", session=title, data={"command": command})

    def run() -> None:
        # Always reach a terminal state even if the body raises (see start_setup).
        rc = 1
        try:
            rc = _run_logged(
                [command], wt_path, CHECK_LOG, title, _main_checkout(wt_path)
            )
        except Exception as err:  # noqa: BLE001
            _note_crash(wt_path, CHECK_LOG, err)
        try:
            sha = _head_sha(wt_path)
        except Exception:  # noqa: BLE001
            sha = ""
        status.update(
            state="ok" if rc == 0 else "failed",
            rc=rc,
            finished=time.time(),
            sha=sha,
        )
        _write_status(wt_path, CHECK_STATUS, status)
        _events.BUS.emit(
            "session.check_finished",
            session=title,
            new=status["state"],
            data={"rc": rc, "sha": status["sha"]},
        )

    threading.Thread(
        target=_runner,
        args=("check", title, wt_path, run),
        name="mindflock-check-%s" % title,
        daemon=True,
    ).start()
    return True


def _main_checkout(wt_path: str) -> str:
    """The main checkout a worktree belongs to (its ``ROOT_PATH``), or the
    worktree itself when that can't be told."""
    try:
        r = subprocess.run(
            [
                "git",
                "-C",
                wt_path,
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
        )
        common = r.stdout.strip() if r.returncode == 0 else ""
    except Exception:  # noqa: BLE001
        common = ""
    if common and os.path.basename(common) == ".git":
        return os.path.dirname(common)
    return wt_path


def decline_check(wt_path: str) -> bool:
    """The person declined the repository's check command: it did not run,
    and the gate reads that as a failed check (the push stays held; a
    changed command asks again)."""
    st = check_status(wt_path)
    if not st or st.get("state") != "approval":
        return False
    st = dict(
        st,
        state="failed",
        rc=None,
        finished=time.time(),
        declined=True,
        error="you declined to run this check command",
    )
    _write_status(wt_path, CHECK_STATUS, st)
    return True


def check_summary(wt_path: str) -> Optional[dict]:
    """Check state for the session card: status + staleness vs current HEAD."""
    st = check_status(wt_path)
    if st is None:
        return None
    state = st.get("state")
    if state in ("ok", "failed"):
        head = _head_sha(wt_path)
        st = dict(st)
        st["stale"] = bool(head) and st.get("sha") not in ("", head)
    return st


def setup_summary(wt_path: str) -> Optional[dict]:
    """Setup state for the session card (status file as-is)."""
    return setup_status(wt_path)
