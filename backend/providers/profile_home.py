"""Make a second account feel like the first: provision an ``account``
profile's config dir as a view of the person's real CLI home.

Why this exists: an ``account`` auth profile (:mod:`.auth_profiles`) runs its
CLI with its own config dir (claude: ``CLAUDE_CONFIG_DIR``, codex:
``CODEX_HOME``) so two subscriptions never share a login. But that dir used to
start EMPTY: no skills, agents, commands, plugins, settings, ``CLAUDE.md`` or
MCP servers, so the second account was a stranger. Here every account dir
gets the person's real home's surroundings — never its login.

What happens to each entry is DATA, one :class:`HomeSpec` per CLI
(:data:`SPECS`):

``link``
    Directories symlinked FROM the profile TO the real home (read-through; a
    skill added under either account shows in both). Where the platform
    refuses a symlink the directory is copied once instead.
``sync``
    Small files copied, and copied again while the profile's copy is still
    exactly what was copied last (rename-replace saves would break a link;
    once the profile edits its copy, the copy is the profile's own).
``merge_json``
    JSON objects merged per top-level key: the real home's file is the base,
    the profile's own keys win, and a key the profile changed or removed stays
    the profile's (digests of what was inherited live in the profile's state
    file, never values). Identity keys (:attr:`HomeSpec.merge_skip`) are never
    inherited.
``import_md``
    Memory files written as a one-line ``@<real path>`` import (Claude's
    documented import syntax), so edits to the real file reach every account.
``state_keys``
    Entries of these top-level keys of the CLI's state file (claude:
    ``.claude.json`` → ``mcpServers``) are added when missing. Nothing else in
    that file is read or written (it also holds the login's ``oauthAccount``).
``history``
    Conversation history, shared by every account of a pool (SPEC §13.2,
    OWNER-DECISIONS 27): on by default, one off switch per pool
    (:func:`set_pool_share_history`). The pool's shared folder is the CLI's
    own home (the pool's "your own login"); each account's entry is linked to
    it. An account that already has history of its own keeps it where it is
    until the person says yes (:func:`pool_share_state` reads ``pending``,
    :func:`history_cards` asks once per pool; an account with a folder the
    person picked needs a yes naming that folder): then its files move INTO
    the shared folder (a file of the same name with different content is
    kept aside in the account dir, never deleted), never while an agent
    LAUNCHED on that account is still running (the account each launch
    noted on its tmux session; an agent with no note counts for every
    account). Turning sharing off swaps each link for a folder of the
    account's own, with copies of what it brought in (its prompt-history
    file as it was when it joined) and of the conversations its sessions
    resume. With sharing off (or
    where this computer cannot link folders) :func:`carry_transcript` copies
    the one transcript a switch needs.
``never``
    Credentials and per-login state. Never linked, copied or written; listed
    so the UI and the tests can say so (and a test pins that no other list
    names one of them).

Hard rules, each with a guard below:

* A login is never copied, moved or written between directories by
  provisioning. Claude's refresh token ROTATES: a copied login that refreshes
  logs the other install out. :func:`copied_logins` detects a copy that
  already happened — by comparing SHA-256 hashes of each dir's refresh token,
  computed on demand and never stored or logged — with zero network calls.
* Nothing is written into the real home, except conversation history while
  sharing is on: an account's own transcripts are ADDED to the shared folder
  after the person's yes (never over an existing file; across filesystems
  copied, synced and renamed into place before the original goes), and an
  empty history folder may be created there. Links point from the profile
  to it; a profile dir that IS (or contains, or sits inside) the real home
  is left alone, and a real home that is an account's folder (a server
  started from inside an account's session) shares nothing.
* History is never copied whole: two copies of a folder would fork it. The
  only copies are the one transcript a switch needs (:func:`carry_transcript`)
  and, when sharing is turned off, what an account brought in.
* Under pytest (or ``$MINDFLOCK_HOME_GUARD=1``) the owner's real CLI homes are
  never read (:mod:`backend.config.home_guard`), so a test that forgot to
  redirect ``$HOME`` provisions nothing.

:func:`ensure` runs on every launch of a session on an ``account`` profile
(from :func:`.auth_profiles.launch_overlay`) and before its sign-in, so a
profile created before this module existed is provisioned the first time it is
used. It is cheap when nothing changed (a few ``lstat`` calls and two small
JSON reads) and never raises.

Also here, because they are about the same dirs: the staged Codex re-login
(:func:`staged_login_command`; ``codex login`` revokes and deletes the
current ``auth.json`` before the new login starts — verified in codex-rs
``cli/src/login.rs`` ``clear_existing_auth_before_login``, v0.164.0), and the
optional limit swap's choice of account (:func:`limit_swap_target`).
"""

from __future__ import annotations

import hashlib
import json
import os
import shlex
import shutil
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

__all__ = [
    "HomeSpec",
    "SPECS",
    "LIMIT_SWAP_MODES",
    "spec_for",
    "real_home",
    "own_home",
    "own_home_env",
    "inherited_home",
    "settle_inherited_homes",
    "ensure",
    "home_status",
    "SHARE_HISTORY_LINE",
    "share_history",
    "set_share_history",
    "SHARE_STATES",
    "pool_share_state",
    "pool_share_history",
    "set_pool_share_history",
    "set_folder_share_history",
    "history_cards",
    "carry_transcript",
    "limit_swap_mode",
    "set_limit_swap_mode",
    "login_fingerprint",
    "copied_logins",
    "has_login",
    "staged_login_command",
    "mark_cooling",
    "clear_cooling",
    "cooling_until",
    "limit_swap_target",
]

#: The per-profile bookkeeping file (digests and link targets — never values,
#: never secrets). Lives in the profile dir so it goes when the profile does.
STATE_NAME = ".mindflock-home.json"

#: Where a staged re-login runs, inside the profile dir (same filesystem, so
#: the swap is one rename; mode 0700 like the profile itself).
STAGING_NAME = ".mindflock-relogin"

#: Per account dir: what it brought into the shared history when it joined
#: (relative paths per entry), so turning sharing off can give it back.
HISTORY_NAME = ".mindflock-history.json"

#: Per account dir: its own history files that clashed with a different file
#: of the same name in the shared folder. Kept here, never deleted.
KEPT_NAME = ".mindflock-history-kept"

#: Per account dir: its own prompt-history file as it was when it joined
#: (the shared one holds every account's prompts after that). Turning
#: sharing off gives it back.
OWN_PROMPTS_NAME = ".mindflock-history-own"

#: An account's own history entry renamed aside while it merges into the
#: shared folder (a run that stops midway finishes on the next one).
_MERGING = ".mf-merging"

#: The account's own entry being put together when sharing goes off; swapped
#: in for the link only once every copy is made.
_UNSHARING = ".mf-unsharing"

#: The privacy line under each pool's switch (SPEC §13.2).
SHARE_HISTORY_LINE = "Accounts in a pool share conversation history on this computer"

#: A pool's history switch as the person sees it (:func:`pool_share_state`).
SHARE_STATES = ("on", "off", "pending")

#: The needs-the-person card that asks before an account's own history moves.
HISTORY_CARD_KIND = "share_history"

#: ``$MINDFLOCK_PROFILE_HOME=0`` turns provisioning off entirely (status
#: still reports, nothing is written).
_OFF_ENV = "MINDFLOCK_PROFILE_HOME"

#: What happens when a session on an account hits its usage limit while
#: another account of the same CLI has room: nothing, offer the move as a
#: needs-you entry, or move it without asking. Unset, each pool keeps its own
#: default (``auth_profiles.pool``).
LIMIT_SWAP_MODES = ("off", "ask", "auto")

#: Whether the usage-limit hold in ``backend/web/core`` asks
#: :func:`limit_swap_target`: it does (``core.limit_switch``, T-113), by each
#: pool's ``on_limit``, so the Accounts screen shows the option. False turns
#: the switching off entirely (and hides the option again).
LIMIT_SWAP_WIRED = True

#: A reading older than this says nothing about whether an account is spent.
_READING_FRESH_S = 30 * 60

#: How long an account that hit its limit cools down when its reset time is
#: not known: one 5-hour usage window.
_COOLING_DEFAULT_S = 5 * 3600


@dataclass(frozen=True)
class HomeSpec:
    """How one CLI's account dir is provisioned from its real home."""

    provider: str
    #: Env var naming the CLI's config dir, and its default under ``~``.
    env_var: str
    default_home: str
    link: Tuple[str, ...] = ()
    sync: Tuple[str, ...] = ()
    merge_json: Tuple[str, ...] = ()
    #: Top-level keys of ``merge_json`` files that are never inherited:
    #: they pick WHICH login or key the CLI uses.
    merge_skip: Tuple[str, ...] = ()
    import_md: Tuple[str, ...] = ()
    #: ``(file name, (key, ...))``: the CLI's state file and the keys whose
    #: missing entries are added. The real file's path comes from
    #: :attr:`state_source` when set (claude's lives outside its config dir).
    state_file: str = ""
    state_keys: Tuple[str, ...] = ()
    state_source: Optional[Callable[[], str]] = None
    history: Tuple[str, ...] = ()
    never: Tuple[str, ...] = ()
    #: The login file and the JSON path to its refresh token.
    credential_file: str = ""
    refresh_path: Tuple[str, ...] = ()
    #: Labels for the UI, per entry name (default: the name itself).
    labels: Dict[str, str] = field(default_factory=dict)
    #: How a session continues on another account of the pool at a usage
    #: limit (core.limit_switch): ``resume`` (the next account resumes the
    #: same conversation), ``summary`` (only a new conversation from a
    #: summary; ``switch_note`` says why), "" (it waits on its account).
    switch_continues: str = ""
    switch_note: str = ""


def _claude_state_source() -> str:
    """The ``.claude.json`` of the person's own home (its MCP servers): the
    one inside the own home when that is set by ``$CLAUDE_CONFIG_DIR``, else
    ``~/.claude.json`` (:func:`own_home_env`: an inherited variable that
    names an account's folder is not used)."""
    override = (os.environ.get("MINDFLOCK_CLAUDE_JSON") or "").strip()
    if override:
        return override
    env = own_home_env("claude")
    if env:
        return os.path.join(os.path.expanduser(env), ".claude.json")
    return os.path.join(os.path.expanduser("~"), ".claude.json")


#: Claude Code — what it reads from ``CLAUDE_CONFIG_DIR`` per
#: code.claude.com/docs/en/claude-directory (settings.json, CLAUDE.md,
#: keybindings.json, agents/, commands/, skills/, rules/, output-styles/,
#: plugins/, and ``.claude.json`` with user-scope MCP servers).
CLAUDE = HomeSpec(
    provider="claude",
    env_var="CLAUDE_CONFIG_DIR",
    default_home="~/.claude",
    link=("skills", "agents", "commands", "rules", "output-styles", "plugins", "hooks"),
    sync=("keybindings.json",),
    merge_json=("settings.json",),
    merge_skip=(
        "apiKeyHelper",
        "awsAuthRefresh",
        "awsCredentialExport",
        "forceLoginMethod",
        "forceLoginOrgUUID",
    ),
    import_md=("CLAUDE.md",),
    state_file=".claude.json",
    state_keys=("mcpServers",),
    state_source=_claude_state_source,
    history=(
        "projects",
        "todos",
        "tasks",
        "plans",
        "file-history",
        "shell-snapshots",
        "history.jsonl",
    ),
    never=(
        ".credentials.json",
        "sessions",
        "session-env",
        "statsig",
        "ide",
        "daemon",
        "cache",
        "backups",
        "telemetry",
        "state",
        "jobs",
        "settings.local.json",
        "remote-settings.json",
        "policy-limits.json",
        "stats-cache.json",
        "mcp-needs-auth-cache.json",
        "paste-cache",
        STATE_NAME,
        HISTORY_NAME,
        KEPT_NAME,
        OWN_PROMPTS_NAME,
    ),
    credential_file=".credentials.json",
    refresh_path=("claudeAiOauth", "refreshToken"),
    labels={
        "settings.json": "settings",
        ".claude.json": "MCP servers",
        "history.jsonl": "prompt history",
    },
    switch_continues="resume",
)

#: Codex — user config in ``CODEX_HOME`` per the codex-rs source
#: (config.toml, AGENTS.md / AGENTS.override.md, skills/, plugins/, prompts/,
#: rules/, the hooks file); rollouts in sessions/ + archived_sessions/,
#: prompt history in history.jsonl.
CODEX = HomeSpec(
    provider="codex",
    env_var="CODEX_HOME",
    default_home="~/.codex",
    link=("skills", "plugins", "prompts", "rules"),
    sync=("config.toml", "AGENTS.md", "AGENTS.override.md", "hooks.json"),
    history=("sessions", "archived_sessions", "history.jsonl"),
    never=(
        "auth.json",
        "log",
        "cache",
        "tmp",
        ".tmp",
        "version.json",
        "installation_id",
        "models_cache.json",
        "packages",
        "shell_snapshots",
        "thread-writer-locks",
        "state_5.sqlite",
        "thread_history_1.sqlite",
        "memories_1.sqlite",
        "goals_1.sqlite",
        "logs_2.sqlite",
        "queue_1.sqlite",
        STATE_NAME,
        STAGING_NAME,
        HISTORY_NAME,
        KEPT_NAME,
        OWN_PROMPTS_NAME,
    ),
    credential_file="auth.json",
    refresh_path=("tokens", "refresh_token"),
    labels={"config.toml": "config", "history.jsonl": "prompt history"},
    # Spike T-008 B0b: a rollout resends the earlier turns' encrypted
    # reasoning, which another organization refuses
    # ("invalid_encrypted_content"); a copy without it is unproven with real
    # accounts (owner experiment E3).
    switch_continues="summary",
    switch_note=(
        "Continued from a summary: Codex can't take a conversation to another "
        "account (its earlier reasoning works only on the account that made "
        "it), so it starts a new conversation."
    ),
)

SPECS: Dict[str, HomeSpec] = {s.provider: s for s in (CLAUDE, CODEX)}

#: Login file names: never moved into, or copied out of, a history folder,
#: even when one sits inside it.
_LOGIN_FILES = frozenset(s.credential_file for s in SPECS.values())

#: One lock per profile dir: two sessions on one account launching together
#: must not interleave a settings merge.
_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

#: Every account of a pool merges into the same shared folder: one at a time,
#: in this process (this lock) and across processes (an OS lock on
#: ``profile_home.json.history-lock``, :func:`_history_guard`).
_history_lock = threading.Lock()

#: ``profile_home.json`` has several writers (cooling marks, the history
#: switch, the limit-swap option): each change is a read-modify-write under
#: this lock and an OS file lock (the pipeline child is another process),
#: saved by atomic replace.
_options_lock = threading.Lock()


def spec_for(provider: str) -> Optional[HomeSpec]:
    return SPECS.get((provider or "").strip().lower())


def _off() -> bool:
    return os.environ.get(_OFF_ENV, "").strip().lower() in ("0", "false", "off", "no")


#: Where :func:`settle_inherited_homes` notes a home variable it took out
#: (``MINDFLOCK_INHERITED_CLAUDE_CONFIG_DIR``): an environment variable, so
#: the pipeline child and a re-exec'd server know it too and keep refusing
#: the history (:func:`inherited_home`).
_INHERITED_ENV = "MINDFLOCK_INHERITED_%s"


def real_home(spec: HomeSpec) -> str:
    """The person's own CLI home, used when no profile applies: the server's
    own ``$CLAUDE_CONFIG_DIR`` / ``$CODEX_HOME``, else the default under
    ``~``. A variable that names an account's folder, or anything inside one
    (a server started from inside a session on that account inherits it), is
    not the person's own home: the default is used instead, and
    :func:`settle_inherited_homes` takes the variable out of the server's
    environment at boot so the own login's sessions run there too. A custom
    home that is not an account's folder is kept."""
    default = os.path.expanduser(spec.default_home)
    env = (os.environ.get(spec.env_var) or "").strip()
    if not env:
        return default
    path = os.path.expanduser(env)
    return default if _in_account_folder(path) else path


def own_home(provider: str) -> str:
    """The single answer to "which folder does the person's own login use"
    for ``provider`` (claude, codex): :func:`real_home`. Every reader that
    means the own login asks this, never the raw variable. ``""`` for a CLI
    without a home plan. Never raises."""
    spec = spec_for(provider)
    if spec is None:
        return ""
    try:
        return real_home(spec)
    except Exception:  # noqa: BLE001
        return os.path.expanduser(spec.default_home)


def own_home_env(provider: str) -> str:
    """The value the own login's home variable has: the server's
    ``$CLAUDE_CONFIG_DIR`` / ``$CODEX_HOME`` as set, or ``""`` when it is
    unset or names an account's folder (the CLI's default then; for Claude
    that also means ``~/.claude.json``, not one inside the folder). For a
    reader that tells "set" from "default" the way the CLI does. Never
    raises."""
    spec = spec_for(provider)
    if spec is None:
        return ""
    env = (os.environ.get(spec.env_var) or "").strip()
    if not env:
        return ""
    try:
        return "" if _in_account_folder(os.path.expanduser(env)) else env
    except Exception:  # noqa: BLE001
        return ""


def inherited_home(spec: HomeSpec) -> str:
    """The home variable this server was started with when it names an
    account's folder, or cannot be told apart from one (the account list is
    unreadable), else ``""``. While this is set it is not certain where the
    own login's sessions write (a tmux server that was started with the
    variable hands it to every new session), so the history is not shared
    (:func:`_history_home_refusal`)."""
    noted = (os.environ.get(_INHERITED_ENV % spec.env_var) or "").strip()
    if noted:
        return noted
    env = (os.environ.get(spec.env_var) or "").strip()
    if env and _in_account_folder(os.path.expanduser(env)):
        return os.path.expanduser(env)
    return ""


def settle_inherited_homes() -> Dict[str, str]:
    """At server boot: take an inherited ``$CLAUDE_CONFIG_DIR`` /
    ``$CODEX_HOME`` that names an account's folder out of this process's
    environment, so what it starts for the own login (a plain-PTY session,
    a tmux server it starts, a sign-in window, the pipeline child) runs in
    the own home :func:`real_home` names, not in that account's folder. A
    custom home that is not an account's folder stays; so does a variable
    when the account list cannot be read (unsure: kept, and the history
    refuses). Returns ``{variable: path}`` of what was taken out."""
    out: Dict[str, str] = {}
    for spec in SPECS.values():
        env = (os.environ.get(spec.env_var) or "").strip()
        if not env:
            continue
        path = os.path.expanduser(env)
        if _account_folder_of(path):
            os.environ.pop(spec.env_var, None)
            os.environ[_INHERITED_ENV % spec.env_var] = path
            out[spec.env_var] = path
    return out


def _norm_path(path: str) -> str:
    """``path`` resolved for comparing folders: links and ``~`` resolved,
    case folded where the file system usually ignores it (Windows, macOS),
    as :func:`backend.config.home_guard._inside` compares."""
    p = os.path.normcase(os.path.realpath(os.path.expanduser(path)))
    return p.casefold() if sys.platform == "darwin" else p


def _path_inside(path: str, root: str) -> bool:
    p, r = _norm_path(path), _norm_path(root)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def _account_folder_of(path: str) -> Optional[str]:
    """Whose folder ``path`` is, or lies inside: the account's label
    (``"an account"`` for MindFlock's own ``accounts/`` folder with no
    profile behind it), ``""`` for none, or None when the account list
    cannot be read (unsure)."""
    from . import auth_profiles as ap

    profiles = ap.load_profiles_checked()
    if profiles is not None:
        for p in profiles:
            if p.kind == "account" and _path_inside(path, ap.account_dir(p)):
                return p.display_label()
    try:
        from backend.config.config import GetConfigDir

        if _path_inside(path, os.path.join(GetConfigDir(), "accounts")):
            return "an account"
    except Exception:  # noqa: BLE001
        pass
    return None if profiles is None else ""


def _in_account_folder(path: str) -> bool:
    """Whether ``path`` is an account's folder or inside one: anything under
    MindFlock's ``accounts/`` folder, or the folder of an ``account`` profile
    (its explicit ``config_dir`` included) or a path nested in it. Unsure
    (``settings.json`` exists but cannot be read) counts as yes."""
    try:
        return _account_folder_of(path) != ""
    except Exception:  # noqa: BLE001
        return True


def _same_or_nested(a: str, b: str) -> bool:
    ra, rb = os.path.realpath(a), os.path.realpath(b)
    return ra == rb or ra.startswith(rb + os.sep) or rb.startswith(ra + os.sep)


def _guard_refusal(spec: HomeSpec, home: str, prof_dir: str) -> str:
    """Why provisioning must not touch this pair, or ``""``."""
    if not prof_dir:
        return "no config dir"
    if _same_or_nested(prof_dir, home):
        return "this account's folder is the CLI's own home (or inside it)"
    return _test_guard(home, prof_dir)


def _test_guard(home: str, prof_dir: str = "") -> str:
    """Under a test run, why the owner's real homes are off limits, or ``""``."""
    try:
        from backend.config import home_guard

        if home_guard.active():
            owner = os.path.realpath(home_guard.real_home() or "")
            if owner and os.path.realpath(home).startswith(owner + os.sep):
                return "test run: the owner's real CLI home is off limits"
            if prof_dir:
                home_guard.guard(prof_dir)
    except OSError:
        return "test run: the owner's real MindFlock home is off limits"
    except Exception:  # noqa: BLE001 — the guard is a refinement
        pass
    return ""


# --------------------------------------------------------------------------
# small file helpers
# --------------------------------------------------------------------------


def _digest(value) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _file_digest(path: str) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except OSError:
        return ""


def _read_json(path: str):
    """``(doc, ok)``: ``({}, True)`` for a missing file, ``(None, False)`` for
    one that exists but cannot be read or parsed (never written over)."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except FileNotFoundError:
        return {}, True
    except OSError:
        return None, False
    if not raw.strip():
        return {}, True
    try:
        doc = json.loads(raw)
    except ValueError:
        return None, False
    return (doc, True) if isinstance(doc, dict) else (None, False)


def _atomic_write(path: str, data: bytes, mode: int = 0o600) -> None:
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".mf-", dir=d)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_json(path: str, doc: dict) -> None:
    _atomic_write(
        path, (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    )


def _load_state(prof_dir: str) -> dict:
    doc, ok = _read_json(os.path.join(prof_dir, STATE_NAME))
    return doc if ok and doc else {}


def _pruned(state: dict) -> dict:
    """``state`` without the empty sections the checks add as they go."""
    return {k: v for k, v in state.items() if v not in ({}, [], None)}


def _is_link(path: str) -> bool:
    """A symlink, or a Windows directory junction."""
    try:
        if os.path.islink(path):
            return True
        isjunction = getattr(os.path, "isjunction", None)
        return bool(isjunction and isjunction(path))
    except OSError:
        return False


def _is_link_to(dst: str, src: str) -> bool:
    try:
        return _is_link(dst) and os.path.realpath(dst) == os.path.realpath(src)
    except OSError:
        return False


def _remove_link(path: str) -> None:
    """Remove a link itself, never what it points at."""
    isjunction = getattr(os.path, "isjunction", None)
    if isjunction and isjunction(path):
        os.rmdir(path)  # a junction goes with rmdir; its target stays
    else:
        os.unlink(path)


def _junction(src: str, dst: str) -> None:
    """A Windows directory junction ``dst`` → ``src``: needs no privilege
    (a symlink there needs Developer Mode or an elevated shell). Raises
    elsewhere."""
    if os.name != "nt":
        raise OSError("junctions are Windows only")
    import _winapi  # type: ignore[import-not-found]  # pragma: no cover

    _winapi.CreateJunction(src, dst)  # pragma: no cover


def _history_link(src: str, dst: str, is_dir: bool) -> bool:
    """Link ``dst`` → ``src`` for history: a symlink, else (a folder on
    Windows) a junction. Never a copy: two copies would fork the history."""
    try:
        os.symlink(src, dst, target_is_directory=is_dir)
        return True
    except (OSError, NotImplementedError):
        pass
    if is_dir:
        try:
            _junction(src, dst)
            return True
        except Exception:  # noqa: BLE001
            pass
    return False


def _place(src: str, dst: str) -> str:
    """Link ``dst`` → ``src``; copy where the platform refuses a symlink.
    Returns ``"linked"`` or ``"copied"``."""
    is_dir = os.path.isdir(src)
    try:
        os.symlink(src, dst, target_is_directory=is_dir)
        return "linked"
    except (OSError, NotImplementedError):
        pass
    if is_dir:
        shutil.copytree(src, dst, symlinks=True)
    else:
        shutil.copy2(src, dst)
    return "copied"


# --------------------------------------------------------------------------
# options (per machine, MindFlock's own file — no secrets)
# --------------------------------------------------------------------------


def _options_path() -> str:
    override = (os.environ.get("MINDFLOCK_PROFILE_HOME_FILE") or "").strip()
    if override:
        return override
    from backend.config.config import GetConfigDir

    return os.path.join(GetConfigDir(), "profile_home.json")


def _load_options() -> dict:
    try:
        doc, ok = _read_json(_options_path())
    except Exception:  # noqa: BLE001
        return {}
    return doc if ok and doc else {}


def _update_options(change: Callable[[dict], object]):
    """Read ``profile_home.json``, let ``change`` edit the doc in place, save
    it by atomic replace. One writer at a time, in this process (a lock) and
    across processes (an OS lock on a side file), so a cooling mark and a
    history switch made at the same moment both land. A file that cannot be
    parsed is set aside as ``profile_home.json.unreadable``. Returns what
    ``change`` returned."""
    from backend import compat

    path = _options_path()
    os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
    with _options_lock:
        fd = os.open(path + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            compat.flock(fd, compat.LOCK_EX)
            try:
                doc, ok = _read_json(path)
                if not ok:
                    # Unparseable: keep it beside, start a fresh one (this
                    # file holds options and marks only, nothing secret).
                    try:
                        os.replace(path, path + ".unreadable")
                    except OSError:
                        pass
                doc = doc or {}
                result = change(doc)
                _write_json(path, doc)
                return result
            finally:
                compat.flock(fd, compat.LOCK_UN)
        finally:
            os.close(fd)


def _agent_of(profile_id: str) -> str:
    """The CLI of an ``account`` profile with a home plan, or ``""``."""
    from . import auth_profiles as ap

    prof = ap.get_profile(profile_id)
    if prof is None or getattr(prof, "kind", "") != "account":
        return ""
    spec = spec_for(prof.resolved_provider())
    return spec.provider if spec is not None else ""


def _pool_choice(opts: dict, agent: str) -> Optional[bool]:
    """What the person chose for ``agent``'s pool: True (yes), False (off),
    None (never said: on by default, unless an account has history of its
    own to move — see :func:`_needs_yes`)."""
    pools = opts.get("share_history_pools")
    if isinstance(pools, dict) and agent in pools:
        return bool(pools[agent])
    return None


def _legacy_yes(opts: dict, profile_id: str) -> bool:
    """The per-profile opt-in from before pools (``share_history: {id:
    true}``): that account's person already said yes."""
    old = opts.get("share_history")
    return isinstance(old, dict) and old.get(profile_id) is True


def _folder_yes(opts: dict, profile_id: str, prof_dir: str) -> bool:
    """Whether the person said yes to moving the history out of this
    account's own folder (``share_history_dirs: {id: folder}``). A yes names
    the folder: one given for another folder does not count."""
    dirs = opts.get("share_history_dirs")
    said = dirs.get(profile_id) if isinstance(dirs, dict) else None
    return (
        isinstance(said, str)
        and bool(said)
        and (os.path.realpath(said) == os.path.realpath(prof_dir))
    )


def _own_history(spec: HomeSpec, prof_dir: str) -> bool:
    """Whether the account dir holds conversation history of its own that
    sharing would move into the real home: a history entry that is not a
    link and is not empty. An entry this computer cannot link (no symlinks,
    no junction for a file) never moves, so it is not asked about."""
    marks = _load_state(prof_dir).get("history") or {}
    for name in spec.history:
        dst = os.path.join(prof_dir, name)
        if not os.path.lexists(dst) or _is_link(dst):
            continue
        if isinstance(marks, dict) and marks.get(name) == "unlinkable":
            continue
        if os.path.isdir(dst) != _history_is_dir(name):
            continue
        try:
            if not _history_is_dir(name):
                if os.path.getsize(dst) > 0:
                    return True
                continue
            for _d, _dirs, files in os.walk(dst):
                if files:
                    return True
        except OSError:
            return True  # cannot tell: treat it as history to protect
    return False


def _needs_yes(profile, spec: HomeSpec, prof_dir: str, opts: dict) -> str:
    """Which yes this account waits for before its own history moves:
    ``""`` (none: it has nothing of its own, or the person said yes),
    ``"pool"`` (the pool's question) or ``"folder"`` (an account with a
    folder the person picked, ``config_dir``: never moved without a yes
    that names that folder)."""
    if not _own_history(spec, prof_dir):
        return ""
    if (getattr(profile, "config_dir", "") or "").strip():
        return "" if _folder_yes(opts, profile.id, prof_dir) else "folder"
    if _pool_choice(opts, spec.provider) is True or _legacy_yes(opts, profile.id):
        return ""
    return "pool"


def _pool_accounts(agent: str) -> list:
    from . import auth_profiles as ap

    return [
        p
        for p in ap.load_profiles()
        if p.kind == "account" and p.resolved_provider() == agent
    ]


def pool_share_state(agent: str) -> str:
    """``agent``'s pool's history switch as it really is (one of
    :data:`SHARE_STATES`): ``off`` (the person turned it off), ``pending``
    (an account has history of its own and the person has not said yes yet:
    nothing of it moves, :func:`history_cards` asks) or ``on``. Pools whose
    accounts have nothing of their own share by default (OWNER-DECISIONS
    27)."""
    from . import auth_profiles as ap

    name = (agent or "").strip().lower()
    opts = _load_options()
    if _pool_choice(opts, name) is False:
        return "off"
    spec = spec_for(name)
    if spec is None:
        return "off"
    for p in _pool_accounts(name):
        if _needs_yes(p, spec, ap.account_dir(p), opts):
            return "pending"
    return "on"


def pool_share_history(agent: str) -> bool:
    """Whether ``agent``'s pool shares conversation history on this computer
    (:func:`pool_share_state` is ``on``). Kept per machine in
    ``profile_home.json`` (``share_history_pools``)."""
    return pool_share_state(agent) == "on"


def set_pool_share_history(agent: str, on: bool) -> Dict[str, dict]:
    """Turn ``agent``'s pool's history sharing on (the person's yes: an
    account's own history moves into the shared folder) or off, and apply it
    to every account of the pool at once (:func:`ensure`). Returns
    ``{profile_id: ensure result}``. Raises ValueError for an agent without a
    pool."""
    name = (agent or "").strip().lower()
    if spec_for(name) is None:
        raise ValueError("%s has no account pool" % (agent or "this agent"))

    def change(doc: dict) -> None:
        pools = doc.get("share_history_pools")
        pools = dict(pools) if isinstance(pools, dict) else {}
        pools[name] = bool(on)
        doc["share_history_pools"] = pools

    _update_options(change)
    return {p.id: ensure(p, person=True) for p in _pool_accounts(name)}


def set_folder_share_history(profile_id: str, folder: str) -> dict:
    """The person's yes to moving the history out of an account's own folder
    (an account with ``config_dir``). ``folder`` must name that folder: a yes
    for another folder is refused (ValueError), so a changed ``config_dir``
    asks again. Applies it at once; returns the :func:`ensure` result."""
    from . import auth_profiles as ap

    prof = ap.get_profile(profile_id)
    if (
        prof is None
        or prof.kind != "account"
        or spec_for(prof.resolved_provider()) is None
    ):
        raise ValueError("no CLI-account profile '%s'" % profile_id)
    prof_dir = ap.account_dir(prof)
    if not folder or os.path.realpath(os.path.expanduser(folder)) != os.path.realpath(
        prof_dir
    ):
        raise ValueError("that is not the folder of account '%s'" % profile_id)

    def change(doc: dict) -> None:
        dirs = doc.get("share_history_dirs")
        dirs = dict(dirs) if isinstance(dirs, dict) else {}
        dirs[prof.id] = os.path.realpath(prof_dir)
        doc["share_history_dirs"] = dirs

    _update_options(change)
    return ensure(prof, person=True)


def share_history(profile_id: str) -> bool:
    """Whether this account shares conversation history: its pool's switch."""
    agent = _agent_of(profile_id)
    return bool(agent) and pool_share_history(agent)


def set_share_history(profile_id: str, on: bool) -> None:
    """Sharing is per pool: this sets the switch of ``profile_id``'s pool."""
    agent = _agent_of(profile_id)
    if not agent:
        raise ValueError("no CLI-account profile '%s'" % profile_id)
    set_pool_share_history(agent, on)


def limit_swap_mode() -> str:
    """The old machine-wide limit-swap option as the Accounts screen shows it.
    Unset reads what the pools with no ``on_limit`` of their own do then
    (``auth_profiles.pool``'s default): ``auto`` when any of them switches,
    or when there is no pool yet (a new pool switches); else ``off`` (an
    updater's pool waits). So the screen never shows "off" over a pool that
    switches, nor "auto" over one that only waits."""
    mode = str(_load_options().get("limit_swap") or "")
    if mode in LIMIT_SWAP_MODES:
        return mode
    try:
        from . import auth_profiles as ap

        defaults = [
            p["on_limit"]
            for p in ap.pools().values()
            if p.get("on_limit_default") and len(p.get("order") or []) >= 2
        ]
    except Exception:  # noqa: BLE001
        defaults = []
    if not defaults or "switch" in defaults:
        return "auto"
    return "off"


def set_limit_swap_mode(mode: str) -> None:
    if mode not in LIMIT_SWAP_MODES:
        raise ValueError("limit_swap must be one of %s" % ", ".join(LIMIT_SWAP_MODES))
    _update_options(lambda doc: doc.__setitem__("limit_swap", mode))


# --------------------------------------------------------------------------
# provisioning
# --------------------------------------------------------------------------


def _merge_keys(base: dict, mine: dict, prev: dict) -> Tuple[dict, dict]:
    """Per-key three-way merge. ``prev`` maps each key last inherited from
    ``base`` to the digest of the value written (``"-"``: the profile removed
    it). Returns ``(merged, new_prev)``."""
    out = dict(mine)
    new_prev: Dict[str, str] = {}
    for k, v in base.items():
        if k in mine:
            if prev.get(k) not in (None, "-") and _digest(mine[k]) == prev[k]:
                out[k] = v  # still the inherited value: follow the base
                new_prev[k] = _digest(v)
            # else: the profile's own value (set before, or changed since)
        elif k in prev:
            new_prev[k] = "-"  # the profile removed an inherited key: respect it
        else:
            out[k] = v
            new_prev[k] = _digest(v)
    for k, d in prev.items():
        if k not in base and k in mine and d != "-" and _digest(mine[k]) == d:
            out.pop(k, None)  # the base dropped a key the profile only inherited
    return out, new_prev


def _credential_name(name: str) -> bool:
    """Whether an env name carries a login or key (``ANTHROPIC_API_KEY``,
    ``CLAUDE_CODE_OAUTH_TOKEN``) — not a setting that merely mentions one
    (``MAX_THINKING_TOKENS``)."""
    n = name.upper()
    return "AUTH" in n or n.endswith(
        ("KEY", "_TOKEN", "SECRET", "PASSWORD", "CREDENTIALS")
    )


def _filtered_base(spec: HomeSpec, base: dict) -> dict:
    out = {k: v for k, v in base.items() if k not in spec.merge_skip}
    env = out.get("env")
    if isinstance(env, dict):
        # Credential-looking env entries pick a login; never inherit them.
        out["env"] = {k: v for k, v in env.items() if not _credential_name(k)}
    return out


#: How long a launch waits for another account's history merge before it
#: leaves its own history step for the next launch (seconds).
LAUNCH_HISTORY_WAIT = 2.0


def ensure(profile, now: Optional[float] = None, person: bool = False) -> dict:
    """Provision ``profile``'s account dir from the real home. Idempotent,
    cheap when nothing changed, never raises. Returns
    ``{"ok": bool, "reason": str, "changed": [names]}`` (plus ``"history":
    "later"`` when another merge held the history step past
    :data:`LAUNCH_HISTORY_WAIT`: nothing of the history moved, the next
    launch tries again; or ``"history": "busy"`` with ``ok`` true and the
    ``reason`` naming the sessions that hold the account, when a history
    step waits for them: core.history_sweep retries it every minute).
    ``person``: a person's switch (the share card, the
    pool's on/off), which waits for a running merge and probes the sessions
    fresh instead of reusing a recent busy answer."""
    try:
        return _ensure(profile, person)
    except Exception as err:  # noqa: BLE001 — never break a launch
        return {
            "ok": False,
            "reason": "%s: %s" % (type(err).__name__, err),
            "changed": [],
        }


def _profile_dirs(profile) -> Tuple[Optional[HomeSpec], str, str, str]:
    from . import auth_profiles as ap

    if getattr(profile, "kind", "") != "account":
        return None, "", "", "not a CLI-account profile"
    spec = spec_for(profile.resolved_provider())
    if spec is None:
        return None, "", "", "no provisioning plan for %s" % profile.resolved_provider()
    home = real_home(spec)
    prof_dir = ap.account_dir(profile)
    refusal = _account_home_refusal(spec, prof_dir) or _guard_refusal(
        spec, home, prof_dir
    )
    return spec, home, prof_dir, refusal


def _ensure(profile, person: bool = False) -> dict:
    spec, home, prof_dir, refusal = _profile_dirs(profile)
    if spec is None or refusal:
        return {"ok": False, "reason": refusal, "changed": []}
    if _off():
        return {"ok": False, "reason": "turned off ($%s=0)" % _OFF_ENV, "changed": []}
    with _locks_guard:
        lock = _locks.setdefault(os.path.realpath(prof_dir), threading.Lock())
    with lock:
        if not os.path.isdir(home):
            return {
                "ok": True,
                "reason": "no %s to share" % spec.default_home,
                "changed": [],
            }
        os.makedirs(prof_dir, mode=0o700, exist_ok=True)
        state = _load_state(prof_dir)
        before = json.dumps(_pruned(state), sort_keys=True)
        changed: List[str] = []
        try:
            later = _ensure_steps(profile, spec, home, prof_dir, state, changed, person)
        finally:
            # Whatever went wrong part way, what was synced and merged up to
            # there is on disk: its digests must be too.
            if json.dumps(_pruned(state), sort_keys=True) != before:
                state = _pruned(state)
                state["v"] = 1
                _write_json(os.path.join(prof_dir, STATE_NAME), state)
        out = {"ok": True, "reason": "", "changed": changed}
        if later:
            out["history"] = "later"
        elif state.get("history_busy"):
            # Nothing failed, but the history waits: say for whom.
            out["history"] = "busy"
            out["reason"] = state["history_busy"]
        return out


def _ensure_steps(
    profile,
    spec: HomeSpec,
    home: str,
    prof_dir: str,
    state: dict,
    changed: List[str],
    person: bool,
) -> bool:
    """Every provisioning step of :func:`_ensure`, adding to ``changed``.
    Returns True when the history step was left for later (another merge
    held it past :data:`LAUNCH_HISTORY_WAIT`)."""
    for name in spec.link:
        if _ensure_link(os.path.join(home, name), os.path.join(prof_dir, name), state):
            changed.append(name)
    for name in spec.sync:
        if _ensure_sync(
            os.path.join(home, name), os.path.join(prof_dir, name), name, state
        ):
            changed.append(name)
    for name in spec.merge_json:
        if _ensure_merge(
            spec,
            os.path.join(home, name),
            os.path.join(prof_dir, name),
            name,
            state,
        ):
            changed.append(name)
    for name in spec.import_md:
        if _ensure_import(
            os.path.join(home, name), os.path.join(prof_dir, name), name, state
        ):
            changed.append(name)
    if spec.state_file and spec.state_keys:
        src = (
            spec.state_source()
            if spec.state_source
            else os.path.join(home, spec.state_file)
        )
        if _ensure_state_keys(
            spec, src, os.path.join(prof_dir, spec.state_file), state
        ):
            changed.append(spec.state_file)
    try:
        guard = _history_guard(None if person else LAUNCH_HISTORY_WAIT)
        with guard:
            changed += _ensure_histories(
                profile, spec, home, prof_dir, state, fresh=person
            )
    except _HistoryLater:
        return True
    return False


def _take_empty_dir(dst: str) -> bool:
    """Whether ``dst`` is free for a link: absent, or an EMPTY directory the
    CLI made before provisioning (removed here). Anything else is the
    profile's own and stays."""
    if not os.path.lexists(dst):
        return True
    if os.path.isdir(dst) and not os.path.islink(dst):
        try:
            os.rmdir(dst)
            return True
        except OSError:
            return False
    return False


def _ensure_link(src: str, dst: str, state: dict) -> bool:
    if not os.path.exists(src) or _is_link_to(dst, src):
        return False
    if not _take_empty_dir(dst):
        return False
    if _place(src, dst) == "copied":
        state.setdefault("copied", {})[os.path.basename(dst)] = True
    return True


def _ensure_sync(src: str, dst: str, name: str, state: dict) -> bool:
    if not os.path.isfile(src):
        return False
    synced = state.setdefault("synced", {})
    src_d = _file_digest(src)
    if os.path.islink(dst):
        return False  # someone linked it on purpose: theirs
    if os.path.lexists(dst):
        cur = _file_digest(dst)
        if synced.get(name) != cur:
            if synced.get(name):
                synced[name] = "own"
            return False  # the profile's own copy
        if cur == src_d:
            return False
    with open(src, "rb") as f:
        data = f.read()
    _atomic_write(dst, data, 0o600)
    synced[name] = src_d
    return True


def _ensure_merge(spec: HomeSpec, src: str, dst: str, name: str, state: dict) -> bool:
    base, ok_b = _read_json(src)
    mine, ok_m = _read_json(dst)
    if not ok_b or not ok_m or os.path.islink(dst):
        return False  # refuse on unreadable; never write through a link
    merged_state = state.setdefault("merged", {})
    prev = merged_state.get(name) if isinstance(merged_state.get(name), dict) else {}
    out, new_prev = _merge_keys(_filtered_base(spec, base), mine, prev)
    merged_state[name] = new_prev
    if out == mine:
        return False
    _write_json(dst, out)
    return True


def _ensure_import(src: str, dst: str, name: str, state: dict) -> bool:
    if not os.path.isfile(src) or os.path.islink(dst):
        return False
    line = ("@%s\n" % os.path.abspath(src)).encode("utf-8")
    imports = state.setdefault("imported", {})
    if os.path.lexists(dst):
        cur = _file_digest(dst)
        if imports.get(name) != cur:
            return False  # the profile's own memory file
        if cur == hashlib.sha256(line).hexdigest()[:16]:
            return False
    _atomic_write(dst, line, 0o600)
    imports[name] = hashlib.sha256(line).hexdigest()[:16]
    return True


def _ensure_state_keys(spec: HomeSpec, src: str, dst: str, state: dict) -> bool:
    try:
        st = os.stat(src)
    except OSError:
        return False
    stamp = [int(st.st_mtime), st.st_size]
    seen = state.setdefault("state_keys", {})
    if seen.get("_src") == stamp and os.path.exists(dst):
        return False  # the real file has not moved since the last check
    base, ok_b = _read_json(src)
    mine, ok_m = _read_json(dst)
    if not ok_b or not ok_m or os.path.islink(dst):
        return False
    out = dict(mine)
    for key in spec.state_keys:
        theirs = base.get(key)
        if not isinstance(theirs, dict):
            continue
        ours = out.get(key) if isinstance(out.get(key), dict) else {}
        added_before = set(seen.get(key) or ())
        merged = dict(ours)
        for entry, cfg in theirs.items():
            if entry not in ours and entry not in added_before:
                merged[entry] = cfg
                added_before.add(entry)
        seen[key] = sorted(added_before)
        if merged != ours:
            out[key] = merged
    seen["_src"] = stamp
    if out == mine:
        return False
    _write_json(dst, out)
    return True


# --------------------------------------------------------------------------
# conversation history: one shared folder per pool
# --------------------------------------------------------------------------


def _history_is_dir(name: str) -> bool:
    """History entries are folders except the ``*.jsonl`` prompt history."""
    return not name.endswith(".jsonl")


def _history_record(prof_dir: str) -> dict:
    doc, ok = _read_json(os.path.join(prof_dir, HISTORY_NAME))
    return doc if ok and doc else {}


def _save_history_record(prof_dir: str, doc: dict) -> None:
    path = os.path.join(prof_dir, HISTORY_NAME)
    doc = {k: v for k, v in doc.items() if v}
    if doc:
        _write_json(path, doc)
    elif os.path.lexists(path):
        os.unlink(path)


def _fsync_dir(path: str) -> None:
    """Make a rename in ``path`` durable (best effort: Windows cannot open a
    folder for this)."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _copy_across(src: str, dst: str) -> None:
    """Move ``src`` to ``dst`` on another filesystem without ever leaving a
    partial file at ``dst`` or losing ``src``: copy to a temp name in
    ``dst``'s folder, fsync it, rename it into place, and only then remove
    ``src``. Any failure removes the temp copy and leaves ``src`` where it
    was (raised, so the caller leaves it for the next run)."""
    d = os.path.dirname(dst) or "."
    tmp = ""
    try:
        if os.path.islink(src):
            tmp = os.path.join(d, ".mf-move-%d-%s" % (os.getpid(), os.urandom(4).hex()))
            os.symlink(os.readlink(src), tmp)
        else:
            fd, tmp = tempfile.mkstemp(prefix=".mf-move-", dir=d)
            with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
                shutil.copyfileobj(f, out, 1 << 20)
                out.flush()
                os.fsync(out.fileno())
            shutil.copystat(src, tmp)
            if os.path.getsize(tmp) != os.path.getsize(src):
                raise OSError("copy of %s came out short" % src)
        _rename_new(tmp, dst)
        tmp = ""
        _fsync_dir(d)
    except BaseException:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise
    os.unlink(src)


def _private_dirs(path: str) -> None:
    """``os.makedirs(path, exist_ok=True)``, except that every folder it
    creates is 0700 (``makedirs``' own mode reaches only the last one):
    conversation history is private, also where it lands in the real
    home."""
    path = os.path.abspath(path)
    missing: List[str] = []
    while not os.path.isdir(path):
        missing.append(path)
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    for p in reversed(missing):
        try:
            os.mkdir(p, 0o700)
        except FileExistsError:
            if not os.path.isdir(p):
                raise


def _rename_new(src: str, dst: str) -> None:
    """Give ``src`` the name ``dst`` only if ``dst`` does not exist, in one
    step that never replaces a file that appeared there meanwhile
    (``os.rename`` replaces on POSIX): a hard link (or a new symlink) made
    with ``EEXIST`` checked by the OS, then the old name removed. A crash
    in between leaves the same file under both names, which the next merge
    drops as a duplicate. Windows' rename never replaces; a filesystem with
    no hard links falls back to a check then a rename."""
    import errno

    if os.name == "nt":
        os.rename(src, dst)
        return
    if os.path.islink(src):
        os.symlink(os.readlink(src), dst)
    else:
        try:
            os.link(src, dst)
        except OSError as err:
            if err.errno in (errno.EEXIST, errno.EXDEV):
                raise
            if os.path.lexists(dst):
                raise FileExistsError(errno.EEXIST, "already there", dst)
            os.rename(src, dst)
            return
    os.unlink(src)


def _move(src: str, dst: str) -> None:
    """Move one file (or link) to a path that does not exist yet, never over
    one that appears meanwhile (:func:`_rename_new`; ``FileExistsError``).
    Across filesystems (EXDEV) it is copied safely first
    (:func:`_copy_across`). Folders it creates are 0700."""
    import errno

    _private_dirs(os.path.dirname(dst))
    try:
        _rename_new(src, dst)
    except OSError as err:
        if err.errno != errno.EXDEV:
            raise
        _copy_across(src, dst)


def _contained(mine: str, shared: str) -> bool:
    """Whether every byte of ``mine`` is already in ``shared``: the same
    file, or one ``shared`` grew from (transcripts only ever append)."""
    if _is_link(mine) or _is_link(shared):
        return False
    try:
        if os.path.getsize(mine) > os.path.getsize(shared):
            return False
        with open(mine, "rb") as a, open(shared, "rb") as b:
            while True:
                chunk = a.read(1 << 16)
                if not chunk:
                    return True
                if b.read(len(chunk)) != chunk:
                    return False
    except OSError:
        return False


def _keep_aside(prof_dir: str, name: str, rel: str, path: str) -> None:
    """Keep an account's file that clashed, under :data:`KEPT_NAME`."""
    base = (
        os.path.join(prof_dir, KEPT_NAME, name, rel)
        if rel
        else os.path.join(prof_dir, KEPT_NAME, name)
    )
    target, n = base, 1
    while os.path.lexists(target):
        n += 1
        target = "%s.%d" % (base, n)
    _move(path, target)


def _copy_whole(src: str, out: str, replace: bool = False) -> None:
    """Copy ``src`` to ``out`` through a temp file in ``out``'s folder,
    synced, then renamed into place: ``out`` is never a partial copy (one
    that fails part way leaves nothing). ``replace``: ``out`` may be
    replaced (MindFlock's own copies only)."""
    fd, tmp = tempfile.mkstemp(prefix=".mf-copy-", dir=os.path.dirname(out) or ".")
    try:
        with os.fdopen(fd, "wb") as dst, open(src, "rb") as f:
            shutil.copyfileobj(f, dst, 1 << 20)
            dst.flush()
            os.fsync(dst.fileno())
        shutil.copystat(src, tmp)
        if replace:
            os.replace(tmp, out)
        else:
            _rename_new(tmp, out)
        tmp = ""
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _keep_own_prompts(name: str, mine: str, prof_dir: str) -> None:
    """Keep a copy of the account's own prompt-history file, as it is when
    it joins, for :func:`_unshare` to give back (one per entry: a later
    join keeps the newer one)."""
    if _is_link(mine) or not os.path.isfile(mine):
        return
    keep = os.path.join(prof_dir, OWN_PROMPTS_NAME, name)
    _private_dirs(os.path.dirname(keep))
    _copy_whole(mine, keep, replace=True)


def _merge_file(name: str, mine: str, shared: str, prof_dir: str) -> List[str]:
    """Merge an account's own prompt-history file into the shared one: new
    lines are appended, nothing is dropped; a copy of the account's file is
    kept for turning sharing off (:func:`_keep_own_prompts`). Returns what
    was brought in."""
    _keep_own_prompts(name, mine, prof_dir)
    if not os.path.lexists(shared):
        _move(mine, shared)
        return [""]
    if not _contained(mine, shared):
        if _is_link(mine) or _is_link(shared):
            _keep_aside(prof_dir, name, "", mine)
            return []
        with open(shared, "rb") as f:
            raw = f.read()
        have = set(raw.splitlines())
        with open(mine, "rb") as f:
            new = [ln for ln in f.read().splitlines() if ln and ln not in have]
        if new:
            lead = b"\n" if raw and not raw.endswith(b"\n") else b""
            with open(shared, "ab") as f:
                f.write(lead + b"".join(ln + b"\n" for ln in new))
                f.flush()
                os.fsync(f.fileno())  # on disk before the account's copy goes
    os.unlink(mine)
    return []


def _merge_dir(name: str, staging: str, shared: str, prof_dir: str) -> List[str]:
    """Move an account's own history folder's files into the shared one.
    A file not there moves in; the same file (or one the shared copy grew
    from) is dropped as a duplicate; a different file of the same name is
    kept aside in the account dir. Nothing is deleted. A file that will not
    move (in use on Windows) stays in ``staging`` for the next run. Returns
    the relative paths brought in."""
    brought: List[str] = []
    for root, dirs, files in os.walk(staging):
        rel_root = os.path.relpath(root, staging)
        links = [d for d in dirs if os.path.islink(os.path.join(root, d))]
        for f in files + links:
            path = os.path.join(root, f)
            rel = os.path.normpath(os.path.join(rel_root, f))
            target = os.path.join(shared, rel)
            try:
                if f in _LOGIN_FILES:
                    _keep_aside(prof_dir, name, rel, path)  # stays this account's
                elif not os.path.lexists(target):
                    _move(path, target)
                    brought.append(rel)
                elif _contained(path, target):
                    os.unlink(path)
                else:
                    _keep_aside(prof_dir, name, rel, path)
            except OSError:
                continue  # left for the next run
    for root, _dirs, _files in os.walk(staging, topdown=False):
        try:
            os.rmdir(root)
        except OSError:
            pass
    return brought


def _merge_in(name: str, staging: str, shared: str, prof_dir: str) -> None:
    if _history_is_dir(name):
        brought = _merge_dir(name, staging, shared, prof_dir)
    else:
        brought = _merge_file(name, staging, shared, prof_dir)
    if brought:
        doc = _history_record(prof_dir)
        rec = doc.get("brought") if isinstance(doc.get("brought"), dict) else {}
        rec[name] = sorted(set(rec.get(name) or []) | set(brought))
        doc["brought"] = rec
        _save_history_record(prof_dir, doc)


def _engine_sessions(profile_id: str) -> Optional[List[dict]]:
    """``[{"title", "tmux", "workdir"}]`` of every MindFlock session on
    ``profile_id`` (pinned to it, or following the default that names it),
    from the engine of the server this runs in; None when this process holds
    no engine (it cannot tell)."""
    srv = sys.modules.get("backend.web.server")
    engine = getattr(srv, "ENGINE", None) if srv is not None else None
    insts = getattr(engine, "instances", None) if engine is not None else None
    if not isinstance(insts, dict):
        return None
    from . import auth_profiles as ap

    out: List[dict] = []
    for title, inst in list(insts.items()):
        try:
            pin = getattr(inst, "ProfileId", "") or ""
            if ap.effective_profile_id(pin) != profile_id:
                continue
            tm = getattr(getattr(inst, "_tmux_session", None), "sanitized_name", "")
            if not tm:
                from backend.session.tmux.tmux import to_mindflock_tmux_name

                tm = to_mindflock_tmux_name(str(title))
            try:
                wd = inst.GetWorktreePath()
            except Exception:  # noqa: BLE001
                wd = getattr(inst, "Path", "") or ""
            out.append({"title": str(title), "tmux": tm, "workdir": wd or ""})
        except Exception:  # noqa: BLE001 — one odd row: count it as in use
            out.append({"title": str(title), "tmux": "", "workdir": ""})
    return out


#: Who answers "which MindFlock sessions run on this account": the engine.
#: Tests replace it.
_session_source: Callable[[str], Optional[List[dict]]] = _engine_sessions


def _engine_agents() -> Optional[List[dict]]:
    """``[{"title", "tmux"}]`` of EVERY agent this server runs, whatever
    account its setting names today: each engine session, the Assistant, and
    each open sign-in window of a pooled CLI (:data:`_login_source`). None
    when this process holds no engine (it cannot tell)."""
    srv = sys.modules.get("backend.web.server")
    engine = getattr(srv, "ENGINE", None) if srv is not None else None
    insts = getattr(engine, "instances", None) if engine is not None else None
    if not isinstance(insts, dict):
        return None
    out: List[dict] = []
    for title, inst in list(insts.items()):
        try:
            tm = getattr(getattr(inst, "_tmux_session", None), "sanitized_name", "")
            if not tm:
                from backend.session.tmux.tmux import to_mindflock_tmux_name

                tm = to_mindflock_tmux_name(str(title))
            out.append({"title": str(title), "tmux": tm})
        except Exception:  # noqa: BLE001 — one odd row: count it as in use
            out.append({"title": str(title), "tmux": ""})
    assistant = sys.modules.get("backend.web.addons.assistant")
    name = getattr(assistant, "ASSIST_TMUX", "") if assistant is not None else ""
    if name:
        out.append({"title": "Assistant", "tmux": str(name)})
    return out + _login_source()


def _live_logins() -> List[dict]:
    """The open sign-in windows (``provider_login.live_logins``): a CLI
    signing in writes under the account's folder too. If they cannot be
    listed, one unknown entry holds every account."""
    try:
        from backend.web.core import provider_login

        return provider_login.live_logins()
    except Exception:  # noqa: BLE001
        return [{"title": "a sign-in window", "tmux": ""}]


#: Who answers "which sign-in windows are open". Tests replace it.
_login_source: Callable[[], List[dict]] = _live_logins

#: Who answers "which agents run on this computer": the engine. Tests
#: replace it.
_agent_source: Callable[[], Optional[List[dict]]] = _engine_agents


def _launch_profile(tmux_name: str) -> Optional[str]:
    """The account the live agent in tmux session ``tmux_name`` was launched
    as (``""`` = the ambient login), from the record its launch left on the
    session (``auth_profiles.LAUNCH_RECORD_OPTION``); None when there is no
    record or tmux did not answer (unknown)."""
    if not tmux_name:
        return None
    try:
        import subprocess

        from backend.session import mux
        from backend.session.tmux.tmux import exact_pane_target

        from . import auth_profiles as ap

        cp = mux.run(
            [
                "tmux",
                "show-options",
                "-t",
                exact_pane_target(tmux_name),
                "-qv",
                ap.LAUNCH_RECORD_OPTION,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        if cp.returncode != 0:
            return None
        out = cp.stdout or b""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        return ap.launched_as(str(out))
    except Exception:  # noqa: BLE001
        return None


def _session_live(tmux_name: str) -> bool:
    """Whether the session's agent process is there (running, or asleep with
    its process still alive). Unsure counts as live."""
    if not tmux_name:
        return True
    try:
        from backend.web.core import agent_sessions as _as

        return _as.session_probe(tmux_name) != _as.PROBE_GONE
    except Exception:  # noqa: BLE001
        return True


#: How long a "busy" answer is reused before the agents are probed again
#: (seconds). Only busy is kept: "free" is always probed fresh, so a session
#: launched a moment ago is never missed.
BUSY_KEEP = 30.0

#: ``{profile_id: (monotonic time, reason)}`` of recent busy answers.
_busy_memo: Dict[str, Tuple[float, str]] = {}


def _busy_reason(profile_id: str, fresh: bool = False) -> str:
    """Why this account's history must not move right now, or ``""``: an
    agent this server runs was LAUNCHED on it and its process is still
    there (it may be writing a transcript under the account's folder), an
    agent's launch account is unknown (started before launches were
    recorded, or tmux did not say: counted as using every account), or this
    process cannot see the agents at all. Decided by what each live process
    runs as, never by the account its session's setting names today (a
    changed default or pin takes effect only at the next launch). The move
    waits for a later launch. A busy answer is reused for
    :data:`BUSY_KEEP` seconds, so launches while an account is busy do not
    probe every session each time."""
    now = time.monotonic()
    kept = _busy_memo.get(profile_id)
    if not fresh and kept is not None and now - kept[0] < BUSY_KEEP:
        return kept[1]
    reason = _probe_busy(profile_id)
    if reason:
        _busy_memo[profile_id] = (now, reason)
    else:
        _busy_memo.pop(profile_id, None)
    return reason


def _probe_busy(profile_id: str) -> str:
    """:func:`_busy_reason`'s probe, in plain words that name the sessions
    holding the account up: *Waits for api-auth and flaky-ci to close or
    restart*. An agent entry may say how it runs itself (``"ran_as"``: a
    sign-in window without tmux); every other one is asked through tmux."""
    agents = _agent_source()
    if agents is None:
        return (
            "Waits for a start from the server: this process cannot see which "
            "sessions run on this account"
        )
    live: List[str] = []
    unknown: List[str] = []
    for a in agents:
        title = a.get("title") or "a session"
        if "ran_as" in a:
            ran_as = a.get("ran_as")
        else:
            tm = a.get("tmux", "")
            if not _session_live(tm):
                continue
            ran_as = _launch_profile(tm)
        if ran_as is None:
            unknown.append(title)
        elif ran_as == profile_id:
            live.append(title)
    holders = live + [t for t in unknown if t not in live]
    if not holders:
        return ""
    shown = holders[:3]
    if len(holders) > 3:
        shown.append("%d more" % (len(holders) - 3))
    text = "Waits for %s to close or restart" % _names(shown)
    if unknown and not live:
        who = "it was" if len(unknown) == 1 else "each was"
    elif unknown:
        who = "%s was" % _names(unknown) if len(unknown) <= 2 else "some of them were"
    if unknown:
        text += " (MindFlock cannot tell which account %s started on)" % who
    return text


def _thread_ids(tmux_name: str, profile_id: str) -> List[str]:
    """The conversations a session needs to resume on this account: its
    current one and the one it last had as this account."""
    try:
        from . import thread_markers as tm

        ids = [tm.read(tmux_name), tm.remembered(tmux_name, profile_id)]
    except Exception:  # noqa: BLE001
        return []
    out: List[str] = []
    for tid in ids:
        if tid and tid not in out:
            out.append(tid)
    return out


def _history_home_refusal(spec: HomeSpec, home: str) -> str:
    """Why ``home`` must not be used as the pool's shared history, or
    ``""``. While the server was started with a home variable that names an
    account's folder (:func:`inherited_home`) it is not certain where the own
    login's sessions write, so nothing is shared. A home that IS an account's
    folder (an account whose ``config_dir`` is the CLI's default home) is
    refused too, so the other accounts are never merged into an account's
    own history; so is any home while the account list cannot be read."""
    inherited = inherited_home(spec)
    if inherited:
        return _inherited_sentence(spec, inherited) + (
            " Sessions on your own login may write there instead of %s, so "
            "history is not shared until MindFlock is started without it."
            % _tilde(home)
        )
    whose = _account_folder_of(home)
    if whose is None:
        return (
            "MindFlock could not read its account list (settings.json), so "
            "history is not shared until it can."
        )
    if whose:
        return (
            "%s is the folder of %s, not your own login: history is not "
            "shared from there." % (_tilde(home), whose)
        )
    return ""


def _inherited_sentence(spec: HomeSpec, path: str) -> str:
    """ "MindFlock was started with $CLAUDE_CONFIG_DIR set to …, the folder of
    Work (…)." for an inherited home variable."""
    whose = _account_folder_of(path)
    if whose is None:
        what = "which may be an account's folder (the account list could not be read)"
    else:
        what = "the folder of %s" % (whose or "an account")
    return (
        "MindFlock was started with $%s set to %s, %s; a server started from "
        "inside a session on an account inherits it." % (spec.env_var, path, what)
    )


def _account_home_refusal(spec: HomeSpec, prof_dir: str) -> str:
    """Why this account's folder is left alone: the server was started with
    its home variable naming this very folder (or one inside it), which is
    either a session's inheritance or a custom home that is also registered
    as an account. MindFlock cannot tell which, so it changes nothing there
    and says so; ``""`` otherwise."""
    inherited = inherited_home(spec)
    if not inherited or not _path_inside(inherited, prof_dir):
        return ""
    return _inherited_sentence(spec, inherited) + (
        " MindFlock leaves this folder as it is and uses %s as your own "
        "login's home. Start MindFlock without $%s (or remove this account if "
        "that folder is your own home) to set it up."
        % (spec.default_home, spec.env_var)
    )


def _tilde(path: str) -> str:
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


class _HistoryLater(Exception):
    """Another merge held the history lock past the wait: the history step
    is left for the next launch."""


class _history_guard:
    """One merge at a time: the thread lock, then an OS lock on a side file
    next to ``profile_home.json`` (the pipeline child is another process,
    and two servers can share one MindFlock home). Its own file, not the
    options file's lock: a merge can take a while and must not hold up a
    cooling mark. ``wait``: give up after that many seconds
    (:class:`_HistoryLater`), so a launch never stalls behind a long merge
    of another account; None waits as long as it takes (a person's
    switch)."""

    def __init__(self, wait: Optional[float] = None):
        self._wait = wait

    def __enter__(self):
        from backend import compat

        deadline = None if self._wait is None else time.monotonic() + self._wait
        if deadline is None:
            _history_lock.acquire()
        elif not _history_lock.acquire(timeout=max(0.0, self._wait)):
            raise _HistoryLater()
        self._fd = -1
        try:
            path = _options_path() + ".history-lock"
            os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
            self._fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
            if deadline is None:
                compat.flock(self._fd, compat.LOCK_EX)
            else:
                while True:
                    try:
                        compat.flock(self._fd, compat.LOCK_EX | compat.LOCK_NB)
                        break
                    except OSError:  # BlockingIOError: held elsewhere
                        if time.monotonic() >= deadline:
                            raise _HistoryLater()
                        time.sleep(0.05)
        except BaseException:
            if self._fd >= 0:
                os.close(self._fd)
            _history_lock.release()
            raise
        return self

    def __exit__(self, *exc):
        from backend import compat

        try:
            compat.flock(self._fd, compat.LOCK_UN)
        finally:
            os.close(self._fd)
            _history_lock.release()
        return False


def _ensure_histories(
    profile,
    spec: HomeSpec,
    home: str,
    prof_dir: str,
    state: dict,
    fresh: bool = False,
):
    """Bring every history entry of an account in line with its pool's
    switch (under :class:`_history_guard`). Returns the names changed.
    ``fresh``: probe the sessions now, never reuse a recent busy answer."""
    marks = state.setdefault("history", {})
    # Why an entry reads "busy" (the sessions holding it), kept beside the
    # marks for the Accounts screen; set again below while one still waits.
    state.pop("history_busy", None)
    refusal = _history_home_refusal(spec, home)
    if refusal:
        for name in spec.history:
            marks[name] = "refused"
        return []
    for name in spec.history:
        if marks.get(name) == "refused":
            marks.pop(name, None)
    opts = _load_options()
    changed: List[str] = []
    busy_memo: List[str] = []

    def busy() -> str:
        if not busy_memo:
            busy_memo.append(_busy_reason(profile.id, fresh=fresh))
            if busy_memo[0]:
                state["history_busy"] = busy_memo[0]
        return busy_memo[0]

    if _pool_choice(opts, spec.provider) is False:
        for name in spec.history:
            # A merge that stopped between its rename aside and the link
            # (or an unshare between its copies and the swap): the entry is
            # gone, its contents sit beside it. Put them back.
            if _restore_absent(name, os.path.join(prof_dir, name)):
                changed.append(name)
        linked = [
            n
            for n in spec.history
            if _is_link_to(os.path.join(prof_dir, n), os.path.join(home, n))
        ]
        if not linked:
            for name in spec.history:
                marks.pop(name, None)
            return changed
        if busy():
            # A live session on the account reads the shared folder: taking
            # the link away under it would strand what it writes next.
            for name in linked:
                marks[name] = "busy"
            return changed
        for name in spec.history:
            marks.pop(name, None)
            if _unshare(
                name,
                os.path.join(home, name),
                os.path.join(prof_dir, name),
                prof_dir,
                _history_is_dir(name),
            ):
                changed.append(name)
        if _transcript_root(spec) in changed:
            _carry_session_transcripts(spec, profile.id)
        return changed

    wait = _needs_yes(profile, spec, prof_dir, opts)
    if wait:
        # Its own history stays put until the person says yes (one question
        # per pool, or per picked folder: history_cards).
        for name in spec.history:
            if marks.get(name) != "unlinkable":
                marks[name] = "waiting"
        return []
    for name in spec.history:
        if _ensure_history(name, os.path.join(home, name), prof_dir, marks, busy):
            changed.append(name)
    return changed


def busy_accounts() -> list:
    """The CLI-account profiles with a history entry left ``busy`` (a merge,
    or turning sharing off, waits for the sessions holding the account).
    Reads one small state file per account; never asks tmux."""
    from . import auth_profiles as ap

    out = []
    for p in ap.load_profiles():
        if p.kind != "account" or spec_for(p.resolved_provider()) is None:
            continue
        marks = _load_state(ap.account_dir(p)).get("history")
        if isinstance(marks, dict) and "busy" in marks.values():
            out.append(p)
    return out


def retry_busy_histories() -> Dict[str, dict]:
    """Try the waiting history steps again (core.history_sweep, every
    minute): :func:`ensure` for each of :func:`busy_accounts`, which probes
    the holders and moves nothing while any of them is live. Returns
    ``{profile_id: ensure result}``; ``{}`` (and no tmux call) when nothing
    waits. Never raises."""
    try:
        return {p.id: ensure(p) for p in busy_accounts()}
    except Exception:  # noqa: BLE001 — a sweep must not die
        return {}


def _carry_session_transcripts(spec: HomeSpec, profile_id: str) -> None:
    """Sharing just went off for this account: copy back the conversations
    its MindFlock sessions need to resume, which may have started while the
    history was shared and so live only in the shared folder."""
    for s in _session_source(profile_id) or []:
        for tid in _thread_ids(s.get("tmux", ""), profile_id):
            carry_transcript(spec.provider, "", profile_id, tid, s.get("workdir", ""))


def _ensure_history(
    name: str, shared: str, prof_dir: str, marks: dict, busy: Callable[[], str]
) -> bool:
    """Bring one history entry of an account in line with a pool that
    shares. Returns whether anything changed."""
    dst = os.path.join(prof_dir, name)
    is_dir = _history_is_dir(name)
    staging = dst + _MERGING
    if _is_link_to(dst, shared):
        marks.pop(name, None)
        if os.path.lexists(staging):  # an earlier merge stopped midway
            _merge_in(name, staging, shared, prof_dir)
            return True
        return False
    if os.path.lexists(staging):
        if os.path.lexists(dst):
            # Both there and no link: a person has to look (status: stuck).
            marks[name] = "stuck"
            return False
        if not _history_link(shared, dst, is_dir):
            marks[name] = "unlinkable"
            return False
        marks.pop(name, None)
        _merge_in(name, staging, shared, prof_dir)  # finish the stopped merge
        return True
    if _is_link(dst):
        return False  # a link someone else made: theirs
    if os.path.lexists(dst) and os.path.isdir(dst) != is_dir:
        return False  # not the kind of entry the CLI writes: leave it
    if is_dir:
        _private_dirs(shared)
    if not os.path.lexists(dst):
        if not is_dir and not os.path.exists(shared):
            return False  # no prompt history anywhere yet
        if not _history_link(shared, dst, is_dir):
            marks[name] = "unlinkable"
            return False
        marks.pop(name, None)
        return True
    # The account has history of its own: set it aside, link, merge it in.
    # Not while a MindFlock session on this account has a live agent: a line
    # appended during the move would start a second file.
    if busy():
        marks[name] = "busy"
        return False
    try:
        os.rename(dst, staging)
    except OSError:
        return False  # in use (Windows): try again next time
    if not _history_link(shared, dst, is_dir):
        os.rename(staging, dst)  # put it back: nothing moved
        marks[name] = "unlinkable"
        return False
    marks.pop(name, None)
    _merge_in(name, staging, shared, prof_dir)
    return True


def _restore_absent(name: str, dst: str) -> bool:
    """Sharing off, and the account's entry is not there at all: put back
    what a run that stopped part way left beside it — a merge's staging
    (renamed aside, never linked) or a finished :func:`_unshare` build
    (copied, never swapped in). Returns whether anything came back."""
    if os.path.lexists(dst):
        return False
    for side in (dst + _MERGING, dst + _UNSHARING):
        if os.path.lexists(side):
            os.rename(side, dst)
            return True
    return False


def _unshare(name: str, shared: str, dst: str, prof_dir: str, is_dir: bool) -> bool:
    """Sharing off: replace MindFlock's link with an entry of the account's
    own, holding copies of the files it brought in when it joined (if they
    are still there) and, for the prompt history, its own file as it was
    when it joined. Everything is put together beside the link first
    (``<entry>.mf-unsharing``, or the staging of a merge that stopped
    midway) and swapped in only when every copy is made: a copy that fails
    (a full disk) leaves the link as it was, for the next run. The shared
    folder is not touched."""
    if not _is_link_to(dst, shared):
        return False
    staging = dst + _MERGING
    build = dst + _UNSHARING
    doc = _history_record(prof_dir)
    rec = doc.get("brought") if isinstance(doc.get("brought"), dict) else {}
    brought = list(rec.get(name) or [])
    if is_dir:
        # A merge that stopped midway: its rest is the start of the folder.
        if os.path.lexists(staging) and not os.path.lexists(build):
            os.rename(staging, build)
        _private_dirs(build)
        for rel in brought:
            src = os.path.join(shared, rel)
            out = os.path.normpath(os.path.join(build, rel))
            if not out.startswith(os.path.normpath(build) + os.sep):
                continue  # a record that points outside: ignore it
            if os.path.basename(out) in _LOGIN_FILES:
                continue
            if _is_link(src) or not os.path.isfile(src) or os.path.lexists(out):
                continue
            _private_dirs(os.path.dirname(out))
            _copy_whole(src, out)
    else:
        # The shared prompt history holds every account's lines by now: the
        # account gets back its own file as it was when it joined.
        own = os.path.join(prof_dir, OWN_PROMPTS_NAME, name)
        if os.path.lexists(staging) and not os.path.lexists(build):
            os.rename(staging, build)
        elif os.path.isfile(own) and not os.path.lexists(build):
            _copy_whole(own, build)
    # Every copy is made: swap the link for the account's own entry.
    _remove_link(dst)
    if os.path.lexists(build):
        os.rename(build, dst)
    elif is_dir:
        _private_dirs(dst)
    if not is_dir:
        own = os.path.join(prof_dir, OWN_PROMPTS_NAME, name)
        if os.path.lexists(own):
            os.unlink(own)  # given back: a later join keeps a fresh copy
            try:
                os.rmdir(os.path.dirname(own))
            except OSError:
                pass
    rec.pop(name, None)
    doc["brought"] = rec
    _save_history_record(prof_dir, doc)
    return True


def _transcript_root(spec: HomeSpec) -> str:
    """The history folder one conversation's transcript lives in."""
    return "projects" if spec.provider == "claude" else "sessions"


def _carry_refusal(spec: HomeSpec, side: str) -> str:
    home = real_home(spec)
    if os.path.realpath(side) == os.path.realpath(home):
        return _test_guard(home)  # the own login: only the test guard applies
    return _guard_refusal(spec, home, side)


def _find_transcript(spec: HomeSpec, home: str, session_id: str, slug: str) -> str:
    """The transcript of ``session_id`` under ``home``, or ``""``. Only a
    regular ``*.jsonl`` file inside a history folder is ever returned."""
    if not session_id or os.sep in session_id or "/" in session_id:
        return ""
    if spec.provider == "claude":
        root = os.path.join(home, "projects")
        want = session_id + ".jsonl"
        if slug:
            p = os.path.join(root, slug, want)
            if os.path.isfile(p) and not _is_link(p):
                return p
        try:
            slugs = sorted(os.listdir(root))
        except OSError:
            return ""
        for s in slugs:
            p = os.path.join(root, s, want)
            if os.path.isfile(p) and not _is_link(p):
                return p
        return ""
    root = os.path.join(home, "sessions")
    tail = "-%s.jsonl" % session_id
    for d, _dirs, files in os.walk(root):
        for f in files:
            if f.startswith("rollout-") and f.endswith(tail):
                p = os.path.join(d, f)
                if not _is_link(p):
                    return p
    return ""


def _account_home(spec: HomeSpec, profile_id: str) -> str:
    """The config dir of a pool member (``""``/``default``: the own home)."""
    from . import auth_profiles as ap

    if not profile_id or profile_id == ap.AMBIENT_ID:
        return real_home(spec)
    prof = ap.get_profile(profile_id)
    if prof is None or prof.kind != "account":
        return ""
    if spec_for(prof.resolved_provider()) is not spec:
        return ""
    return ap.account_dir(prof)


def carry_transcript(
    agent: str,
    from_id: str,
    to_id: str,
    session_id: str,
    workdir: str = "",
) -> dict:
    """Make the conversation ``session_id`` readable under the account a
    session switches to (SPEC §13.2), so ``--resume <id>`` there continues
    it. With the pool sharing history both accounts read one folder and
    nothing is done; otherwise (sharing off, or this computer could not link
    the folders) the ONE transcript file is copied, at the same place under
    the other account. Only that ``*.jsonl`` is ever copied: never a login,
    never the rest of the history. Claude: ``projects/<slug>/<id>.jsonl``
    (``workdir`` picks the slug first); Codex: the ``rollout-…-<id>.jsonl``
    under ``sessions/``.

    Returns ``{"ok", "how", "path", "reason"}``; ``how`` is ``"shared"``,
    ``"copied"``, ``"already"`` (the target holds it, or a longer copy) or
    ``""`` with a ``reason``. Never raises."""
    out = {"ok": False, "how": "", "path": "", "reason": ""}
    try:
        return _carry(agent, from_id, to_id, session_id, workdir, out)
    except Exception as err:  # noqa: BLE001 — the caller falls back to a summary
        out["reason"] = "%s: %s" % (type(err).__name__, err)
        return out


def _carry(agent, from_id, to_id, session_id, workdir, out) -> dict:
    spec = spec_for(agent)
    if spec is None:
        out["reason"] = "no history plan for %s" % agent
        return out
    src_home = _account_home(spec, from_id)
    dst_home = _account_home(spec, to_id)
    if not src_home or not dst_home:
        out["reason"] = "unknown account"
        return out
    for side in (src_home, dst_home):
        refusal = _carry_refusal(spec, side)
        if refusal:
            out["reason"] = refusal
            return out
    if os.path.realpath(src_home) == os.path.realpath(dst_home):
        out["reason"] = "the same account"
        return out
    slug = ""
    if workdir and spec.provider == "claude":
        slug = "".join(c if c.isalnum() else "-" for c in os.path.abspath(workdir))
    src = _find_transcript(spec, src_home, session_id, slug)
    if not src:
        out["reason"] = "no transcript for %s under %s" % (session_id, src_home)
        return out
    root = _transcript_root(spec)
    if os.path.realpath(os.path.join(src_home, root)) == os.path.realpath(
        os.path.join(dst_home, root)
    ):
        out.update(ok=True, how="shared", path=src)
        return out
    rel = os.path.relpath(src, os.path.join(src_home, root))
    dst = os.path.join(dst_home, root, rel)
    out["path"] = dst
    if os.path.lexists(dst):
        if _is_link(dst):
            out["reason"] = "the other account's copy is a link: left alone"
            return out
        if _contained(src, dst):
            out.update(ok=True, how="already")
            return out
        if not _contained(dst, src):
            # Both went on separately: keep the other account's version
            # beside it (not a *.jsonl, so the CLI does not list it).
            n = 1
            while os.path.lexists("%s.kept-%d" % (dst, n)):
                n += 1
            os.rename(dst, "%s.kept-%d" % (dst, n))
    os.makedirs(os.path.dirname(dst), mode=0o700, exist_ok=True)
    with open(src, "rb") as f:
        data = f.read()
    _atomic_write(dst, data, 0o600)
    out.update(ok=True, how="copied")
    return out


# --------------------------------------------------------------------------
# the question before an account's own history moves (needs-the-person list)
# --------------------------------------------------------------------------

#: When each open question was first seen in this run (its card's age).
_asked_since: Dict[str, float] = {}


def _tilde(path: str) -> str:
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


def _whose(labels: List[str]) -> str:
    """``Work's history``, ``the history of Work and Spare``."""
    if len(labels) == 1:
        return "%s's history" % labels[0]
    return "the history of %s" % _names(labels)


def history_cards(now: Optional[float] = None) -> List[dict]:
    """The open history questions as decision cards (core.decisions'
    contract, band ``yours``, no session): one per pool with an account
    whose own history waits for a yes, and one per account with a folder the
    person picked (``config_dir``) whose history waits for a yes naming that
    folder. Yes posts to ``POST /api/connections/accounts``; Not now leaves
    the card closed (nothing moves). Never raises."""
    try:
        return _history_cards(time.time() if now is None else float(now))
    except Exception:  # noqa: BLE001
        return []


def _history_cards(now: float) -> List[dict]:
    from backend.web.core import decisions as _d

    from . import auth_profiles as ap

    opts = _load_options()
    out: List[dict] = []

    def card(key: str, subject: str, headline: str, move: str, yes_body: dict):
        since = _asked_since.setdefault(key, now)
        return {
            "id": _d._card_id(HISTORY_CARD_KIND, key),
            "kind": HISTORY_CARD_KIND,
            "glyph": _d.GLYPHS.get(HISTORY_CARD_KIND, "k-question"),
            "band": "yours",
            "session": None,
            "subject": subject,
            "since": since,
            "age_text": _d.age_text(since, now),
            "headline": headline,
            "look_at": {"text": move},
            "folds": [],
            "yes": _d._yes("Yes", move + "; nothing is deleted"),
            "no": _d._no(
                # Not "Not now": that is the skip (J) under every card.
                "No, keep them apart",
                "Nothing moves; each account keeps its own history until you "
                "turn sharing on in Settings, Connections",
            ),
            "extras": [],
            "_acts": {
                "yes": [_d._post("/api/connections/accounts", yes_body)],
                "no": [_d._local("dismiss")],
            },
        }

    for agent, spec in SPECS.items():
        if _pool_choice(opts, agent) is False:
            continue
        home = real_home(spec)
        if _test_guard(home) or _history_home_refusal(spec, home):
            continue
        word = _AGENT_WORD.get(agent, agent)
        by_pool: List = []
        for p in _pool_accounts(agent):
            prof_dir = ap.account_dir(p)
            if _guard_refusal(spec, home, prof_dir):
                continue
            need = _needs_yes(p, spec, prof_dir, opts)
            if need == "pool":
                by_pool.append(p)
            elif need == "folder":
                label = p.display_label()
                out.append(
                    card(
                        "folder:%s:%s" % (p.id, os.path.realpath(prof_dir)),
                        label,
                        "Share %s's conversation history from %s with your other "
                        "%s accounts?" % (label, _tilde(prof_dir), word),
                        "Moves the history in %s into %s so a conversation can "
                        "continue on any of them" % (_tilde(prof_dir), _tilde(home)),
                        {"profile_id": p.id, "share_history_folder": prof_dir},
                    )
                )
        if by_pool:
            n = len(ap.pool_members(agent))
            out.append(
                card(
                    "pool:%s:%s" % (agent, ",".join(sorted(p.id for p in by_pool))),
                    "%s accounts" % word,
                    "Share conversation history between your %d %s accounts?"
                    % (n, word),
                    "Moves %s into %s so a conversation can continue on any of "
                    "them"
                    % (_whose([p.display_label() for p in by_pool]), _tilde(home)),
                    {"agent": agent, "share_history": True},
                )
            )
    return out


# --------------------------------------------------------------------------
# status (read-only)
# --------------------------------------------------------------------------


def _entry_state(
    spec: HomeSpec, kind: str, src: str, dst: str, name: str, state: dict
) -> str:
    if kind == "history":
        live = state.get("_live") or {}
        mark = (state.get("history") or {}).get(name)
        if _is_link_to(dst, src):
            if mark == "busy":
                return "busy"  # sharing is off, but a live session holds it
            return "merging" if os.path.lexists(dst + _MERGING) else "linked"
        if os.path.lexists(dst + _MERGING) and os.path.lexists(dst):
            # A merge that stopped with the account's folder AND its set-aside
            # copy both there: nothing finishes it by itself.
            return "stuck"
        if live.get("refused"):
            return "refused"
        if live.get("waiting") and os.path.lexists(dst) and not _is_link(dst):
            return "waiting"
        if mark in ("unlinkable", "busy"):
            return mark
        if os.path.lexists(dst):
            return "own"
        return "pending" if os.path.exists(src) or _history_is_dir(name) else "absent"
    if not os.path.exists(src):
        return "absent"
    if kind == "link":
        if _is_link_to(dst, src):
            return "linked"
        if name in (state.get("copied") or {}):
            return "copied"
        if os.path.lexists(dst):
            return "own"
        return "pending"
    if kind == "sync":
        mark = (state.get("synced") or {}).get(name)
        if not os.path.lexists(dst):
            return "pending"
        if mark and mark != "own" and _file_digest(dst) == mark:
            return "synced"
        return "own"
    if kind == "merge":
        return "merged" if name in (state.get("merged") or {}) else "pending"
    if kind == "import":
        mark = (state.get("imported") or {}).get(name)
        if not os.path.lexists(dst):
            return "pending"
        return "imported" if mark and _file_digest(dst) == mark else "own"
    if kind == "state":
        return "merged" if (state.get("state_keys") or {}).get("_src") else "pending"
    return "pending"


def home_status(profile) -> dict:
    """What ``profile``'s dir shares with the real home, read-only — for the
    Accounts screen. Never raises, never writes."""
    try:
        return _home_status(profile)
    except Exception as err:  # noqa: BLE001
        return {"supported": False, "reason": str(err)}


def _home_status(profile) -> dict:
    spec, home, prof_dir, refusal = _profile_dirs(profile)
    if spec is None:
        return {"supported": False, "reason": refusal}
    out = {
        "supported": not refusal,
        "reason": refusal,
        "provider": spec.provider,
        "real_home": home,
        "config_dir": prof_dir,
        "share_history": False,
        "share_history_state": "off",
        "history_waiting": "",
        "history_refusal": "",
        "history_busy": "",
        "entries": [],
        "never": list(spec.never),
        "signed_in": has_login(profile),
        "relogin_staged": spec.provider == "codex" and os.name == "posix",
        "identity": identity(profile),
        "same_account_as": same_account_as(profile),
    }
    if out["signed_in"] is None and out["identity"]:
        # claude on macOS keeps the login in the Keychain; the account the
        # CLI names in its folder says it signed in there.
        out["signed_in"] = True
    share_state = pool_share_state(spec.provider)
    out["share_history_state"] = share_state
    out["share_history"] = share_state == "on"
    if refusal:
        return out
    state = _load_state(prof_dir)
    opts = _load_options()
    waiting = (
        _needs_yes(profile, spec, prof_dir, opts)
        if _pool_choice(opts, spec.provider) is not False
        else ""
    )
    home_refusal = _history_home_refusal(spec, home)
    out["history_waiting"] = waiting
    out["history_refusal"] = home_refusal
    # Who holds a "busy" entry, as the last provisioning (a launch, the
    # person's switch, or the retry sweep) found it: never probed here.
    out["history_busy"] = (
        str(state.get("history_busy") or "")
        if any(v == "busy" for v in (state.get("history") or {}).values())
        else ""
    )
    state["_live"] = {"refused": bool(home_refusal), "waiting": bool(waiting)}
    rows = []
    for kind, names in (
        ("link", spec.link),
        ("sync", spec.sync),
        ("merge", spec.merge_json),
        ("import", spec.import_md),
    ):
        for name in names:
            rows.append((kind, name, os.path.join(home, name)))
    if spec.state_file and spec.state_keys:
        src = (
            spec.state_source()
            if spec.state_source
            else os.path.join(home, spec.state_file)
        )
        rows.append(("state", spec.state_file, src))
    for name in spec.history:
        rows.append(("history", name, os.path.join(home, name)))
    kept = os.path.join(prof_dir, KEPT_NAME)
    out["history_kept"] = (
        sum(len(f) for _d, _s, f in os.walk(kept)) if os.path.isdir(kept) else 0
    )
    for kind, name, src in rows:
        out["entries"].append(
            {
                "name": name,
                "label": spec.labels.get(name, name),
                "kind": kind,
                "state": _entry_state(
                    spec, kind, src, os.path.join(prof_dir, name), name, state
                ),
            }
        )
    return out


# --------------------------------------------------------------------------
# copied-login detection (hash only, no network)
# --------------------------------------------------------------------------


def _dig(doc, path: Tuple[str, ...]):
    for key in path:
        if not isinstance(doc, dict):
            return None
        doc = doc.get(key)
    return doc


def login_fingerprint(spec: HomeSpec, config_dir: str) -> str:
    """A short SHA-256 of the refresh token in ``config_dir``'s login file,
    or ``""`` (no file, no token, unreadable — e.g. a macOS Keychain login).
    Computed on demand and compared in memory: neither the token nor this
    hash is logged or stored."""
    if not spec.credential_file or not config_dir:
        return ""
    doc, ok = _read_json(os.path.join(config_dir, spec.credential_file))
    if not ok or not doc:
        return ""
    token = _dig(doc, spec.refresh_path)
    if not isinstance(token, str) or not token:
        return ""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:24]


def _keychain_login(spec: HomeSpec) -> bool:
    """Claude on macOS keeps its login in the Keychain, not a file."""
    return spec.provider == "claude" and sys.platform == "darwin"


def has_login(profile) -> Optional[bool]:
    """Whether the profile's dir holds a login file: True / False, or None
    where the CLI keeps it elsewhere (claude on macOS: the Keychain)."""
    try:
        from . import auth_profiles as ap

        spec = spec_for(profile.resolved_provider())
        if spec is None or not spec.credential_file:
            return None
        if _keychain_login(spec):
            return None
        return os.path.isfile(
            os.path.join(ap.account_dir(profile), spec.credential_file)
        )
    except Exception:  # noqa: BLE001
        return None


def copied_logins(profiles=None) -> Dict[str, List[str]]:
    """``{profile_id: [labels of the other logins it shares a refresh token
    with]}`` across every ``account`` profile and each CLI's own home (label
    ``"your own login"``). Only profiles that share appear. Zero network."""
    from . import auth_profiles as ap

    if profiles is None:
        profiles = ap.load_profiles()
    groups: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
    for spec in SPECS.values():
        fp = login_fingerprint(spec, real_home(spec))
        if fp:
            groups.setdefault((spec.provider, fp), []).append(
                ("", "your own login (%s)" % spec.default_home)
            )
    for p in profiles:
        if getattr(p, "kind", "") != "account":
            continue
        spec = spec_for(p.resolved_provider())
        if spec is None:
            continue
        d = ap.account_dir(p)
        if spec.provider in SPECS and os.path.realpath(d) == os.path.realpath(
            real_home(spec)
        ):
            continue  # the profile IS the CLI's home: same file, not a copy
        fp = login_fingerprint(spec, d)
        if fp:
            groups.setdefault((spec.provider, fp), []).append((p.id, p.display_label()))
    out: Dict[str, List[str]] = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        for pid, _label in members:
            if pid:
                out[pid] = [lbl for other, lbl in members if other != pid]
    return out


# --------------------------------------------------------------------------
# who a login is (identity readout, no network)
# --------------------------------------------------------------------------

#: Plan names as the vendors write them, as a person reads them.
_PLAN_WORDS = {
    "free": "Free",
    "plus": "Plus",
    "pro": "Pro",
    "max": "Max",
    "team": "Team",
    "business": "Business",
    "enterprise": "Enterprise",
    "edu": "Edu",
}


def plan_label(raw) -> str:
    """``"team"`` / ``"claude_team"`` → ``"Team plan"``; ``""`` when unknown."""
    word = str(raw or "").strip().lower()
    if word.startswith("claude_"):
        word = word[len("claude_") :]
    if not word or len(word) > 32:
        return ""
    return _PLAN_WORDS.get(word, word.replace("_", " ").capitalize()) + " plan"


def _jwt_claims(token) -> dict:
    """The claims of a JWT read from a login file the CLI wrote, unverified
    (it is only read to name the account). ``{}`` when it is not one. The
    token itself is never returned, logged or stored."""
    if not isinstance(token, str) or token.count(".") != 2:
        return {}
    import base64

    part = token.split(".")[1]
    try:
        raw = base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
        doc = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, TypeError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _claude_identity(state_path: str, config_dir: str) -> Optional[dict]:
    doc, ok = _read_json(state_path)
    acct = doc.get("oauthAccount") if ok and isinstance(doc, dict) else None
    if not isinstance(acct, dict):
        return None
    email = str(acct.get("emailAddress") or "").strip()
    user = str(acct.get("accountUuid") or "").strip() or email.lower()
    if not user:
        return None
    org = str(acct.get("organizationUuid") or "").strip()
    raw_plan = ""
    creds, ok = _read_json(os.path.join(config_dir, CLAUDE.credential_file))
    oauth = creds.get("claudeAiOauth") if ok and isinstance(creds, dict) else None
    if isinstance(oauth, dict):
        raw_plan = oauth.get("subscriptionType") or ""
    for key in ("subscriptionType", "organizationType"):
        raw_plan = raw_plan or acct.get(key) or ""
    return {
        "email": email,
        "plan": plan_label(raw_plan),
        "key": "claude:%s:%s" % (user, org),
    }


def _codex_identity(config_dir: str) -> Optional[dict]:
    doc, ok = _read_json(os.path.join(config_dir, CODEX.credential_file))
    tokens = doc.get("tokens") if ok and isinstance(doc, dict) else None
    if not isinstance(tokens, dict):
        return None
    claims = _jwt_claims(tokens.get("id_token"))
    auth = claims.get("https://api.openai.com/auth")
    auth = auth if isinstance(auth, dict) else {}
    email = str(claims.get("email") or "").strip()
    user = str(claims.get("sub") or "").strip() or email.lower()
    account = str(
        auth.get("chatgpt_account_id") or tokens.get("account_id") or ""
    ).strip()
    if not (user or account):
        return None
    return {
        "email": email,
        "plan": plan_label(auth.get("chatgpt_plan_type")),
        "key": "codex:%s:%s" % (user, account),
    }


def _identity_at(
    spec: HomeSpec, config_dir: str, state_path: str = ""
) -> Optional[dict]:
    """``{"email", "plan", "key"}`` of the login in ``config_dir``, or None.
    ``key`` tells two logins of one account apart from two accounts (an
    account in another organization or workspace is another account: it has
    its own limits). Read from the files the CLI wrote; never a network call,
    never a token."""
    if not config_dir:
        return None
    try:
        if spec.provider == "claude":
            return _claude_identity(
                state_path or os.path.join(config_dir, CLAUDE.state_file), config_dir
            )
        if spec.provider == "codex":
            return _codex_identity(config_dir)
    except Exception:  # noqa: BLE001 — a readout never breaks a status read
        return None
    return None


def _own_identity(spec: HomeSpec) -> Optional[dict]:
    """The identity of the CLI's own login (its real home)."""
    home = real_home(spec)
    if _test_guard(home):
        return None
    state = ""
    if spec.provider == "claude" and spec.state_source is not None:
        state = spec.state_source()
    return _identity_at(spec, home, state)


def _profile_identity(profile) -> Optional[dict]:
    from . import auth_profiles as ap

    spec = spec_for(profile.resolved_provider())
    if spec is None or getattr(profile, "kind", "") != "account":
        return None
    d = ap.account_dir(profile)
    if os.path.realpath(d) == os.path.realpath(real_home(spec)):
        return _own_identity(spec)
    return _identity_at(spec, d)


def identity(profile) -> Optional[dict]:
    """``{"email", "plan"}`` the account profile is signed in as, or None
    (not signed in, or the CLI did not say). For the readout "Signed in as
    you@company.com · Team plan"."""
    found = _profile_identity(profile)
    if not found:
        return None
    return {"email": found["email"], "plan": found["plan"]}


def account_key(spec: HomeSpec, profile=None) -> dict:
    """``{"email", "key"}`` of a login (``None``: the CLI's own), ``{}`` when
    it is not signed in or does not say. ``key`` names the account itself, so
    it is only ever shown as a one-way mark (``usage_api``)."""
    found = _own_identity(spec) if profile is None else _profile_identity(profile)
    return {"email": found["email"], "key": found["key"]} if found else {}


def same_account_as(profile, profiles=None) -> List[str]:
    """Labels of the other logins of the same agent that are the SAME
    account as ``profile`` (its own login reads ``"your own login"``): a
    second sign-in of one account adds no room. ``[]`` when it is not signed
    in or is an account of its own."""
    from . import auth_profiles as ap

    mine = _profile_identity(profile)
    spec = spec_for(profile.resolved_provider())
    if not mine or spec is None:
        return []
    if profiles is None:
        profiles = ap.load_profiles()
    out: List[str] = []
    own = _own_identity(spec)
    d = os.path.realpath(ap.account_dir(profile))
    if own and own["key"] == mine["key"] and d != os.path.realpath(real_home(spec)):
        out.append(ap.AMBIENT_LABEL)
    for p in profiles:
        if p.id == profile.id or getattr(p, "kind", "") != "account":
            continue
        if p.resolved_provider() != spec.provider:
            continue
        other = _profile_identity(p)
        if other and other["key"] == mine["key"]:
            out.append(p.display_label())
    return out


# --------------------------------------------------------------------------
# an Add-an-account that did not finish leaves nothing behind
# --------------------------------------------------------------------------


def _signing_in(profile_id: str) -> bool:
    """Whether a sign-in terminal for this account is open (its CLI runs in
    the account's folder). Unsure counts as no: :func:`_probe_busy` follows."""
    try:
        from backend.web.core import provider_login

        from . import auth_profiles as ap

        prof = ap.get_profile(profile_id)
        if prof is None:
            return False
        return provider_login.login_session_live(prof.resolved_provider(), prof.id)
    except Exception:  # noqa: BLE001
        return False


#: Who answers "is a sign-in for this account open". Tests replace it.
_signin_source: Callable[[str], bool] = _signing_in


def _remove_tree(path: str) -> None:
    """Delete ``path`` and what is in it, removing each link itself and never
    what a link points at (an account folder links to the real home)."""
    with os.scandir(path) as it:
        entries = list(it)
    for e in entries:
        if _is_link(e.path):
            _remove_link(e.path)
        elif e.is_dir(follow_symlinks=False):
            _remove_tree(e.path)
        else:
            os.unlink(e.path)
    os.rmdir(path)


def discard_new_account(profile_id: str) -> dict:
    """Undo an Add-an-account that did not finish: the account's entry and
    the folder MindFlock made for it go, so nothing is left behind.
    ``{"discarded": bool, "reason": str}``.

    Only for an ``account`` that is not signed in, or is signed in to the
    same account as another login (a duplicate adds nothing), in the folder
    MindFlock made for it (a folder the person picked is never deleted),
    with no session running on it or set to use it, not the default, and
    with no conversations of its own. Anything else is refused with the
    reason, and nothing changes. The sign-in terminal is closed first by the
    caller."""
    from backend.config import settings as settings_store

    from . import auth_profiles as ap

    pid = (profile_id or "").strip().lower()
    prof = ap.get_profile(pid)
    if prof is None:
        return {"discarded": False, "reason": "there is no account '%s'" % pid}
    if prof.kind != "account":
        return {"discarded": False, "reason": "'%s' is not a sign-in account" % pid}
    if (prof.config_dir or "").strip():
        return {
            "discarded": False,
            "reason": "'%s' uses a folder you picked; remove it from its menu"
            % prof.display_label(),
        }
    if (has_login(prof) or _profile_identity(prof)) and not same_account_as(prof):
        return {
            "discarded": False,
            "reason": "'%s' is signed in to an account of its own"
            % prof.display_label(),
        }
    if ap.default_profile_id() == pid:
        return {"discarded": False, "reason": "it is the default for new sessions"}
    # Deleting the folder is stricter than _probe_busy: any open sign-in
    # window counts, also one whose login is over and that sits on its shell.
    busy = "a sign-in for it is open" if _signin_source(pid) else _probe_busy(pid)
    if busy:
        return {"discarded": False, "reason": busy}
    pinned = _session_source(pid)
    if pinned:
        return {
            "discarded": False,
            "reason": "sessions are set to use it: %s"
            % ", ".join("'%s'" % s.get("title", "?") for s in pinned[:3]),
        }
    prof_dir = ap.account_dir(prof)
    base = os.path.dirname(os.path.realpath(prof_dir))
    spec = spec_for(prof.resolved_provider())
    if os.path.basename(prof_dir) != pid or os.path.basename(base) != "accounts":
        return {"discarded": False, "reason": "its folder is not one MindFlock made"}
    if spec is not None and os.path.isdir(prof_dir) and _own_history(spec, prof_dir):
        return {"discarded": False, "reason": "it has conversations of its own"}
    refusal = _test_guard(prof_dir, prof_dir)
    if refusal:
        return {"discarded": False, "reason": refusal}
    kept = [
        p.to_dict()
        for p in settings_store.load_settings_strict().auth_profiles.profiles
        if p.id != pid
    ]
    settings_store.set_auth_profiles(kept)
    if os.path.isdir(prof_dir) and not _is_link(prof_dir):
        _remove_tree(prof_dir)
    _busy_memo.pop(pid, None)
    return {"discarded": True, "reason": ""}


# --------------------------------------------------------------------------
# staged re-login (codex)
# --------------------------------------------------------------------------


def staged_login_command(profile, login_cmd: str) -> str:
    """A POSIX shell command that re-logs ``profile`` in without risking its
    current login, or ``""`` when no staging is needed or possible.

    Only for codex: ``codex login`` (browser and device-code flows) revokes
    and deletes the existing ``auth.json`` before the new login starts, so a
    cancelled or failed re-login used to leave the account signed out. The
    login runs with ``CODEX_HOME`` at an empty staging dir inside the profile
    (its ``config.toml`` copied in, so the same options apply), and its
    ``auth.json`` is renamed over the profile's only when it appeared. The
    new login is MOVED, never copied: one login, one place. The old one is not
    revoked; it is simply replaced."""
    from . import auth_profiles as ap

    if os.name != "posix" or not login_cmd:
        return ""
    if (
        getattr(profile, "kind", "") != "account"
        or profile.resolved_provider() != "codex"
    ):
        return ""
    prof_dir = ap.account_dir(profile)
    if not os.path.isfile(os.path.join(prof_dir, CODEX.credential_file)):
        return ""  # a first sign-in has nothing to lose
    p = shlex.quote(prof_dir)
    s = shlex.quote(os.path.join(prof_dir, STAGING_NAME))
    ok = "[mindflock] signed in — the new login replaced the old one"
    kept = (
        "[mindflock] no new login appeared (cancelled, or Codex keeps logins "
        "in the keyring) — the old login is untouched"
    )
    return (
        f"rm -rf {s} && mkdir -m 700 {s} || exit 1; "
        f"if [ -f {p}/config.toml ]; then cp {p}/config.toml {s}/config.toml; fi; "
        f"if (export CODEX_HOME={s}; {login_cmd}) && [ -s {s}/auth.json ]; then "
        f"chmod 600 {s}/auth.json && mv -f {s}/auth.json {p}/auth.json && echo {shlex.quote(ok)}; "
        f"else echo {shlex.quote(kept)}; fi; "
        f"rm -rf {s}; export CODEX_HOME={p}"
    )


# --------------------------------------------------------------------------
# limit swap: which account could take a limited session
# --------------------------------------------------------------------------


def _reading(provider: str, profile_id: str) -> Optional[dict]:
    try:
        from . import resolve

        fn = getattr(resolve(provider), "account_usage", None)
        return fn(profile_id) if fn else None
    except Exception:  # noqa: BLE001
        return None


def _cooling_key(profile_id: str) -> str:
    from . import auth_profiles as ap

    return profile_id or ap.AMBIENT_ID


def _entry_until(entry) -> float:
    """A cooling entry's end time, or 0 for anything unreadable."""
    try:
        return float(entry.get("until") or 0) if isinstance(entry, dict) else 0.0
    except (TypeError, ValueError):
        return 0.0


def mark_cooling(
    provider: str,
    profile_id: str,
    resets_at: Optional[float] = None,
    now: Optional[float] = None,
) -> float:
    """Note that ``profile_id`` ("" or ``"default"`` = the CLI's own login)
    hit its usage limit: the chooser skips it until ``resets_at``, or for
    5 hours when the reset time is not known. Returns the time it cools
    until. Kept in ``profile_home.json`` (no secrets); expired entries are
    dropped on each write."""
    now = time.time() if now is None else float(now)
    until = (
        float(resets_at) if resets_at and resets_at > now else now + _COOLING_DEFAULT_S
    )

    def change(doc: dict) -> None:
        cooling = doc.get("cooling") if isinstance(doc.get("cooling"), dict) else {}
        cooling = {
            prov: {
                pid: e for pid, e in (entries or {}).items() if _entry_until(e) > now
            }
            for prov, entries in cooling.items()
            if isinstance(entries, dict)
        }
        cooling.setdefault(provider, {})[_cooling_key(profile_id)] = {
            "at": now,
            "until": until,
        }
        doc["cooling"] = {k: v for k, v in cooling.items() if v}

    _update_options(change)
    return until


def clear_cooling(provider: str, profile_id: str) -> None:
    """Forget a cooling mark (the account has room again)."""
    key = _cooling_key(profile_id)
    cooling = _load_options().get("cooling")
    if not isinstance(cooling, dict) or key not in (cooling.get(provider) or {}):
        return  # nothing to forget: no write

    def change(doc: dict) -> None:
        c = doc.get("cooling")
        if not isinstance(c, dict) or not isinstance(c.get(provider), dict):
            return
        c[provider].pop(key, None)
        if not c[provider]:
            c.pop(provider)

    _update_options(change)


def cooling_until(
    provider: str, profile_id: str, now: Optional[float] = None
) -> Optional[float]:
    """When ``profile_id`` stops cooling down, or None when it is not."""
    now = time.time() if now is None else float(now)
    cooling = _load_options().get("cooling")
    if not isinstance(cooling, dict):
        return None
    entry = (cooling.get(provider) or {}).get(_cooling_key(profile_id))
    until = _entry_until(entry)
    return until if until > now else None


#: How the reason sentences name an agent.
_AGENT_WORD = {"claude": "Claude", "codex": "Codex"}


def _names(labels: List[str]) -> str:
    """``A``, ``A and B``, ``A, B and C``."""
    if len(labels) <= 1:
        return "".join(labels)
    return "%s and %s" % (", ".join(labels[:-1]), labels[-1])


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _no_target_reason(
    agent: str,
    current_label: str,
    others: List[str],
    causes: Dict[str, str],
    labels: Dict[str, str],
) -> str:
    """The plain-English reason no other account can take the session, built
    from what ruled each one out (SPEC §13.2's fixed sentences where one cause
    covers every account; one sentence per cause otherwise)."""
    word = _AGENT_WORD.get(agent, agent.capitalize() or "This agent")
    if not others:
        return (
            "Only one %s account here, so there's nothing to switch to. "
            "Add one in Accounts & limits." % word
        )

    def of(cause: str) -> List[str]:
        return [labels[i] for i in others if causes.get(i) == cause]

    left = of("left_out")
    if len(left) == len(others):
        return "Your other accounts are left out of rotation."
    parts: List[str] = []
    limit = of("limit")
    if limit:
        group = [current_label] + limit  # the current account hit its limit
        if len(group) == len(others) + 1:
            parts.append(
                "Every %s account is at its limit: %s." % (word, _names(group))
            )
        elif len(group) == 1:
            parts.append("%s is at its limit." % group[0])
        else:
            parts.append("%s are at their limit." % _names(group))
    signed_out = of("signed_out")
    if signed_out:
        parts.append(
            "%s %s signing in again."
            % (_names(signed_out), "needs" if len(signed_out) == 1 else "need")
        )
    same = of("same_login")
    if same:
        parts.append(
            "%s %s the same login as %s, so %s no room."
            % (
                _names(same),
                "is" if len(same) == 1 else "are",
                current_label,
                "it adds" if len(same) == 1 else "they add",
            )
        )
    kept = of("kept")
    if kept:
        parts.append(
            "%s is kept for sessions you start, so automatic work does not use it."
            % kept[0]
        )
    if left:
        parts.append(
            "%s %s left out of rotation."
            % (_names(left), "is" if len(left) == 1 else "are")
        )
    return " ".join(_sentence(p) for p in parts)


def limit_swap_target(
    program: str,
    profile_id: str,
    now: Optional[float] = None,
    automatic: bool = False,
) -> dict:
    """The account a session limited on ``profile_id`` (its stored pin; ""
    = the default) continues on, from its agent's pool (SPEC §13.2).

    Walks the pool's order starting after the current account and skips, in
    this order: an account left out of rotation, one not signed in, one with
    the current account's login (same quota), one cooling down
    (:func:`mark_cooling`: until its reset, else 5 hours), one a reading less
    than 30 minutes old says is spent, and, when the work is ``automatic``,
    the account kept for sessions you start. An account with no reading is
    eligible. *In order* takes the first eligible account; *Spread evenly*
    the one with the most known room (no reading ranks last).

    Returns ``{"profile_id", "label", "known_room", "on_limit", "reason",
    "resets_at", "skipped"}``. With no eligible account ``profile_id`` is None
    and ``reason`` is a sentence for the person; ``resets_at`` is then the
    soonest known time an account at its limit comes back, else None.
    ``skipped`` is ``{id: cause}``. The caller (the limit hold in
    ``backend/web/core``) acts on it per ``on_limit``; this function changes
    nothing.
    """
    from . import auth_profiles as ap

    now = time.time() if now is None else float(now)
    name = ap._cli_name(program).lower()
    current = ap.effective_profile_id(profile_id) or ap.AMBIENT_ID
    out: dict = {
        "profile_id": None,
        "label": "",
        "known_room": False,
        "on_limit": "wait",
        "reason": "",
        "resets_at": None,
        "skipped": {},
    }
    spec = spec_for(name)
    pool = ap.pool(name) if spec is not None else None
    if spec is None or pool is None:
        out["reason"] = "%s has one account here, so there's nothing to switch to." % (
            _AGENT_WORD.get(name, name or "This agent")
        )
        return out
    labels = {ap.AMBIENT_ID: ap.AMBIENT_LABEL, **pool["labels"]}
    cur_label = labels.get(current) or current
    out["on_limit"] = pool["on_limit"]
    try:
        return _walk_pool(
            spec, name, pool, current, cur_label, labels, now, automatic, out
        )
    except Exception:  # noqa: BLE001 — a broken store must not take the hold down
        out.update(profile_id=None, label="", known_room=False, skipped={})
        out["reason"] = (
            "Couldn't check the other accounts, so this session waits on %s."
            % cur_label
        )
        return out


def _walk_pool(spec, name, pool, current, cur_label, labels, now, automatic, out):
    from . import auth_profiles as ap

    def _dir(pid: str) -> str:
        if pid == ap.AMBIENT_ID:
            return real_home(spec)
        prof = ap.get_profile(pid)
        return ap.account_dir(prof) if prof is not None else ""

    order = pool["order"]
    if current in order:
        i = order.index(current)
        walk = order[i + 1 :] + order[:i]
    else:
        walk = list(order)
    cur_prof = ap.get_profile(current) if current != ap.AMBIENT_ID else None
    cur_fp = ""
    if current == ap.AMBIENT_ID:
        cur_fp = login_fingerprint(spec, real_home(spec))
    elif cur_prof is not None and cur_prof.kind == "account":
        cur_fp = login_fingerprint(spec, ap.account_dir(cur_prof))

    def _reset(r: Optional[dict]) -> Optional[float]:
        end = r.get("end") if isinstance(r, dict) else None
        return float(end) if isinstance(end, (int, float)) and end > now else None

    skipped: Dict[str, str] = {}
    resets: List[float] = []
    eligible: List[Tuple[str, bool, Optional[float]]] = []
    for pid in walk:
        d = _dir(pid)
        reading_id = "" if pid == ap.AMBIENT_ID else pid
        if pid in pool["left_out"]:
            skipped[pid] = "left_out"
            continue
        if spec.credential_file and d and not _keychain_login(spec):
            if not os.path.isfile(os.path.join(d, spec.credential_file)):
                skipped[pid] = "signed_out"
                continue
        if d and cur_fp and login_fingerprint(spec, d) == cur_fp:
            skipped[pid] = "same_login"
            continue
        until = cooling_until(name, reading_id, now)
        if until is not None:
            skipped[pid] = "limit"
            resets.append(until)
            continue
        r = _reading(name, reading_id)
        pct = None
        if (
            isinstance(r, dict)
            and now - float(r.get("fetched_at") or 0) < _READING_FRESH_S
        ):
            v = r.get("percent_used")
            pct = float(v) if isinstance(v, (int, float)) else None
        if pct is not None and pct >= 100:
            skipped[pid] = "limit"
            at = _reset(r)
            if at:
                resets.append(at)
            continue
        if automatic and pid == pool["reserve_id"]:
            skipped[pid] = "kept"
            continue
        eligible.append((pid, pct is not None, pct))
        if pool["policy"] == "in_order":
            break

    out["skipped"] = skipped
    if eligible:
        if pool["policy"] == "spread":
            # Most known room first; no reading last; the order breaks ties.
            pick = min(
                enumerate(eligible),
                key=lambda e: (
                    not e[1][1],
                    e[1][2] if e[1][2] is not None else 0,
                    e[0],
                ),
            )[1]
        else:
            pick = eligible[0]
        out.update(
            profile_id=pick[0], label=labels.get(pick[0], pick[0]), known_room=pick[1]
        )
        return out
    cur_until = cooling_until(name, "" if current == ap.AMBIENT_ID else current, now)
    if cur_until:
        resets.append(cur_until)
    out["resets_at"] = min(resets) if resets else None
    out["reason"] = _no_target_reason(
        name,
        cur_label,
        walk,
        skipped,
        labels,
    )
    return out
