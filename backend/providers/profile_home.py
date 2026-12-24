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
    it. An account that already has history when it joins keeps it: its files
    move INTO the shared folder (a file of the same name with different
    content is kept aside in the account dir, never deleted). Turning sharing
    off swaps each link for a folder of the account's own, with copies of
    what it brought in. With sharing off (or where this computer cannot link
    folders) :func:`carry_transcript` copies the one transcript a switch
    needs.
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
  when it joins (never over an existing file), and an empty history folder
  may be created there. Links point from the profile to it; a profile dir
  that IS (or contains, or sits inside) the real home is left alone.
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
    "ensure",
    "home_status",
    "SHARE_HISTORY_LINE",
    "share_history",
    "set_share_history",
    "pool_share_history",
    "set_pool_share_history",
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

#: An account's own history entry renamed aside while it merges into the
#: shared folder (a run that stops midway finishes on the next one).
_MERGING = ".mf-merging"

#: The privacy line under each pool's switch (SPEC §13.2).
SHARE_HISTORY_LINE = "Accounts in a pool share conversation history on this computer"

#: ``$MINDFLOCK_PROFILE_HOME=0`` turns provisioning off entirely (status
#: still reports, nothing is written).
_OFF_ENV = "MINDFLOCK_PROFILE_HOME"

#: What happens when a session on an account hits its usage limit while
#: another account of the same CLI has room: nothing (default), offer the move
#: as a needs-you entry, or move it without asking.
LIMIT_SWAP_MODES = ("off", "ask", "auto")

#: Whether the usage-limit hold in ``backend/web/core`` asks
#: :func:`limit_swap_target` yet. Until it does the Accounts screen hides the
#: option rather than show a setting that changes nothing.
LIMIT_SWAP_WIRED = False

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


def _claude_state_source() -> str:
    try:
        from .claude_mcp import user_config_path

        return user_config_path()
    except Exception:  # noqa: BLE001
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
    ),
    credential_file=".credentials.json",
    refresh_path=("claudeAiOauth", "refreshToken"),
    labels={
        "settings.json": "settings",
        ".claude.json": "MCP servers",
        "history.jsonl": "prompt history",
    },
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
    ),
    credential_file="auth.json",
    refresh_path=("tokens", "refresh_token"),
    labels={"config.toml": "config", "history.jsonl": "prompt history"},
)

SPECS: Dict[str, HomeSpec] = {s.provider: s for s in (CLAUDE, CODEX)}

#: Login file names: never moved into, or copied out of, a history folder,
#: even when one sits inside it.
_LOGIN_FILES = frozenset(s.credential_file for s in SPECS.values())

#: One lock per profile dir: two sessions on one account launching together
#: must not interleave a settings merge.
_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

#: Every account of a pool merges into the same shared folder: one at a time.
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


def real_home(spec: HomeSpec) -> str:
    """The real home the CLI uses when no profile applies: the server's own
    ``$CLAUDE_CONFIG_DIR`` / ``$CODEX_HOME``, else the default under ``~``."""
    env = (os.environ.get(spec.env_var) or "").strip()
    return os.path.expanduser(env) if env else os.path.expanduser(spec.default_home)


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


def pool_share_history(agent: str) -> bool:
    """Whether ``agent``'s pool shares conversation history on this computer.
    Default on (OWNER-DECISIONS 27); kept per machine in
    ``profile_home.json`` (``share_history_pools``, stored only when off)."""
    pools = _load_options().get("share_history_pools")
    name = (agent or "").strip().lower()
    if not isinstance(pools, dict) or name not in pools:
        return True
    return bool(pools[name])


def set_pool_share_history(agent: str, on: bool) -> Dict[str, dict]:
    """Turn ``agent``'s pool's history sharing on or off, and apply it to
    every account of the pool at once (:func:`ensure`). Returns ``{profile_id:
    ensure result}``. Raises ValueError for an agent without a pool."""
    from . import auth_profiles as ap

    name = (agent or "").strip().lower()
    if spec_for(name) is None:
        raise ValueError("%s has no account pool" % (agent or "this agent"))

    def change(doc: dict) -> None:
        pools = doc.get("share_history_pools")
        pools = dict(pools) if isinstance(pools, dict) else {}
        if on:
            pools.pop(name, None)
        else:
            pools[name] = False
        if pools:
            doc["share_history_pools"] = pools
        else:
            doc.pop("share_history_pools", None)

    _update_options(change)
    out: Dict[str, dict] = {}
    for p in ap.load_profiles():
        if p.kind == "account" and p.resolved_provider() == name:
            out[p.id] = ensure(p)
    return out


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
    mode = str(_load_options().get("limit_swap") or "off")
    return mode if mode in LIMIT_SWAP_MODES else "off"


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


def ensure(profile, now: Optional[float] = None) -> dict:
    """Provision ``profile``'s account dir from the real home. Idempotent,
    cheap when nothing changed, never raises. Returns
    ``{"ok": bool, "reason": str, "changed": [names]}``."""
    try:
        return _ensure(profile)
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
    return spec, home, prof_dir, _guard_refusal(spec, home, prof_dir)


def _ensure(profile) -> dict:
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

        for name in spec.link:
            if _ensure_link(
                os.path.join(home, name), os.path.join(prof_dir, name), state
            ):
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
        sharing = pool_share_history(spec.provider)
        with _history_lock:
            for name in spec.history:
                if _ensure_history(
                    name, os.path.join(home, name), prof_dir, sharing, state
                ):
                    changed.append(name)

        if json.dumps(_pruned(state), sort_keys=True) != before:
            state = _pruned(state)
            state["v"] = 1
            _write_json(os.path.join(prof_dir, STATE_NAME), state)
        return {"ok": True, "reason": "", "changed": changed}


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


def _move(src: str, dst: str) -> None:
    """Move one file (or link) to a path that does not exist yet."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        os.rename(src, dst)
    except OSError as err:
        import errno

        if err.errno != errno.EXDEV:
            raise
        shutil.move(src, dst)  # another filesystem: copy, then remove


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


def _merge_file(name: str, mine: str, shared: str, prof_dir: str) -> List[str]:
    """Merge an account's own prompt-history file into the shared one: new
    lines are appended, nothing is dropped. Returns what was brought in."""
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


#: An account's own history written to this recently is in use: its merge
#: waits for the next start.
_BUSY_S = 120


def _recently_written(path: str, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    try:
        if not os.path.isdir(path):
            return now - os.lstat(path).st_mtime < _BUSY_S
        for d, _dirs, files in os.walk(path):
            for f in files:
                if now - os.lstat(os.path.join(d, f)).st_mtime < _BUSY_S:
                    return True
    except OSError:
        return True
    return False


def _ensure_history(
    name: str, shared: str, prof_dir: str, sharing: bool, state: dict
) -> bool:
    """Bring one history entry of an account in line with its pool's switch.
    Returns whether anything changed."""
    dst = os.path.join(prof_dir, name)
    is_dir = _history_is_dir(name)
    marks = state.setdefault("history", {})
    if not sharing:
        marks.pop(name, None)
        return _unshare(name, shared, dst, prof_dir, is_dir)
    staging = dst + _MERGING
    if _is_link_to(dst, shared):
        marks.pop(name, None)
        if os.path.lexists(staging):  # an earlier merge stopped midway
            _merge_in(name, staging, shared, prof_dir)
            return True
        return False
    if os.path.lexists(staging):
        if os.path.lexists(dst):
            return False  # both there and no link: leave it for a person
        if not _history_link(shared, dst, is_dir):
            marks[name] = "unlinkable"
            return False
        _merge_in(name, staging, shared, prof_dir)  # finish the stopped merge
        return True
    if _is_link(dst):
        return False  # a link someone else made: theirs
    if os.path.lexists(dst) and os.path.isdir(dst) != is_dir:
        return False  # not the kind of entry the CLI writes: leave it
    if is_dir:
        os.makedirs(shared, exist_ok=True)
    if not os.path.lexists(dst):
        if not is_dir and not os.path.exists(shared):
            return False  # no prompt history anywhere yet
        if not _history_link(shared, dst, is_dir):
            marks[name] = "unlinkable"
            return False
        return True
    # The account has history of its own: set it aside, link, merge it in.
    # Not while a session on this account is writing to it: a line appended
    # during the move would start a second file.
    if _recently_written(dst):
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
    _merge_in(name, staging, shared, prof_dir)
    return True


def _unshare(name: str, shared: str, dst: str, prof_dir: str, is_dir: bool) -> bool:
    """Sharing off: replace MindFlock's link with a folder of the account's
    own, holding copies of the files it brought in when it joined (if they
    are still there). The shared folder is not touched."""
    if not _is_link_to(dst, shared):
        return False
    _remove_link(dst)
    staging = dst + _MERGING
    if os.path.lexists(staging):
        os.rename(staging, dst)  # a merge that stopped midway: its rest is back
    doc = _history_record(prof_dir)
    rec = doc.get("brought") if isinstance(doc.get("brought"), dict) else {}
    brought = rec.pop(name, None) or []
    if is_dir:
        os.makedirs(dst, mode=0o700, exist_ok=True)
        for rel in brought:
            src = os.path.join(shared, rel)
            out = os.path.normpath(os.path.join(dst, rel))
            if not out.startswith(os.path.normpath(dst) + os.sep):
                continue  # a record that points outside: ignore it
            if os.path.basename(out) in _LOGIN_FILES:
                continue
            if _is_link(src) or not os.path.isfile(src) or os.path.lexists(out):
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            shutil.copy2(src, out)
    # The prompt-history file holds every account's lines by now: the
    # account starts a new one rather than take the others' prompts.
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
# status (read-only)
# --------------------------------------------------------------------------


def _entry_state(
    spec: HomeSpec, kind: str, src: str, dst: str, name: str, state: dict
) -> str:
    if kind == "history":
        if _is_link_to(dst, src):
            return "merging" if os.path.lexists(dst + _MERGING) else "linked"
        mark = (state.get("history") or {}).get(name)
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
        "share_history": pool_share_history(spec.provider),
        "entries": [],
        "never": list(spec.never),
        "signed_in": has_login(profile),
        "relogin_staged": spec.provider == "codex" and os.name == "posix",
    }
    if refusal:
        return out
    state = _load_state(prof_dir)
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
