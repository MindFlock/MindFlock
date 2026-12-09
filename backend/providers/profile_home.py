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
    Conversation history, linked ONLY when the person turns sharing on for
    that profile (:func:`set_share_history`; default off — it mixes the
    accounts' transcripts). Turning it off removes only MindFlock's links.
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
* Nothing is ever written into the real home. Links point from the profile
  to it; a profile dir that IS (or contains, or sits inside) the real home is
  left alone.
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

The idea (a profile as a view of the real home; hashing the refresh token to
spot a copied login; staging a Codex re-login) comes from Orca
(stablyai/orca, MIT, Copyright (c) 2026 Lovecast Inc.),
``src/main/claude-accounts/profiles/setup/*`` and ``src/main/codex-accounts``.
This is a reimplementation in MindFlock's terms; no code was copied.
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
    "share_history",
    "set_share_history",
    "limit_swap_mode",
    "set_limit_swap_mode",
    "login_fingerprint",
    "copied_logins",
    "has_login",
    "staged_login_command",
    "limit_swap_target",
]

#: The per-profile bookkeeping file (digests and link targets — never values,
#: never secrets). Lives in the profile dir so it goes when the profile does.
STATE_NAME = ".mindflock-home.json"

#: Where a staged re-login runs, inside the profile dir (same filesystem, so
#: the swap is one rename; mode 0700 like the profile itself).
STAGING_NAME = ".mindflock-relogin"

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
    ),
    credential_file="auth.json",
    refresh_path=("tokens", "refresh_token"),
    labels={"config.toml": "config", "history.jsonl": "prompt history"},
)

SPECS: Dict[str, HomeSpec] = {s.provider: s for s in (CLAUDE, CODEX)}

#: One lock per profile dir: two sessions on one account launching together
#: must not interleave a settings merge.
_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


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
    try:
        from backend.config import home_guard

        if home_guard.active():
            owner = os.path.realpath(home_guard.real_home() or "")
            if owner and os.path.realpath(home).startswith(owner + os.sep):
                return "test run: the owner's real CLI home is off limits"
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


def _is_link_to(dst: str, src: str) -> bool:
    try:
        return os.path.islink(dst) and os.path.realpath(dst) == os.path.realpath(src)
    except OSError:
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


def _save_options(doc: dict) -> None:
    path = _options_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    _write_json(path, doc)


def share_history(profile_id: str) -> bool:
    """Whether this profile shares conversation history with the real home.
    Default off."""
    sh = _load_options().get("share_history")
    return bool(isinstance(sh, dict) and sh.get(profile_id))


def set_share_history(profile_id: str, on: bool) -> None:
    doc = _load_options()
    sh = doc.get("share_history") if isinstance(doc.get("share_history"), dict) else {}
    if on:
        sh[profile_id] = True
    else:
        sh.pop(profile_id, None)
    doc["share_history"] = sh
    _save_options(doc)


def limit_swap_mode() -> str:
    mode = str(_load_options().get("limit_swap") or "off")
    return mode if mode in LIMIT_SWAP_MODES else "off"


def set_limit_swap_mode(mode: str) -> None:
    if mode not in LIMIT_SWAP_MODES:
        raise ValueError("limit_swap must be one of %s" % ", ".join(LIMIT_SWAP_MODES))
    doc = _load_options()
    doc["limit_swap"] = mode
    _save_options(doc)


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
        sharing = share_history(profile.id)
        for name in spec.history:
            if _ensure_history(
                os.path.join(home, name), os.path.join(prof_dir, name), sharing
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


def _ensure_history(src: str, dst: str, sharing: bool) -> bool:
    if sharing:
        if not os.path.exists(src) or _is_link_to(dst, src):
            return False
        if not _take_empty_dir(dst):
            return False  # the profile's own history: never merged or moved
        try:
            os.symlink(src, dst, target_is_directory=os.path.isdir(src))
        except (OSError, NotImplementedError):
            return False  # never copy history: two copies would fork it
        return True
    if _is_link_to(dst, src):
        os.unlink(dst)  # only MindFlock's link; the transcripts stay in the real home
        return True
    return False


# --------------------------------------------------------------------------
# status (read-only)
# --------------------------------------------------------------------------


def _entry_state(
    spec: HomeSpec, kind: str, src: str, dst: str, name: str, state: dict
) -> str:
    if not os.path.exists(src):
        return "absent"
    if kind in ("link", "history"):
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
        "share_history": share_history(profile.id),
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


def limit_swap_target(
    program: str, profile_id: str, now: Optional[float] = None
) -> Optional[dict]:
    """The account a session limited on ``profile_id`` (its stored pin; ""
    = the default) could move to, or None. Candidates: every ``account``
    profile of the same CLI plus the CLI's own login, minus the current one,
    any that shares the current one's login (same quota), any not signed in,
    and any whose fresh usage reading says it is spent. One with a reading
    showing room beats one with no reading.

    Returns ``{"profile_id", "label", "known_room": bool, "mode"}``. The
    caller (the limit hold in ``backend/web/core``) offers or performs the
    move through ``POST /api/instances/{title}/profile`` per :func:`limit_swap_mode`.
    """
    from . import auth_profiles as ap

    now = time.time() if now is None else float(now)
    name = ap._cli_name(program).lower()
    spec = spec_for(name)
    if spec is None:
        return None
    current = ap.effective_profile_id(profile_id)
    profiles = ap.load_profiles()
    cur_fp = ""
    cur_prof = ap.get_profile(current) if current else None
    if cur_prof is not None and cur_prof.kind == "account":
        cur_fp = login_fingerprint(spec, ap.account_dir(cur_prof))
    elif not current:
        cur_fp = login_fingerprint(spec, real_home(spec))

    cands: List[Tuple[str, str, Optional[str]]] = []
    if current:
        cands.append((ap.AMBIENT_ID, "your own login", real_home(spec)))
    for p in profiles:
        if p.id == current or p.kind != "account" or p.resolved_provider() != name:
            continue
        cands.append((p.id, p.display_label(), ap.account_dir(p)))

    best = None
    for pid, label, d in cands:
        if d and cur_fp and login_fingerprint(spec, d) == cur_fp:
            continue  # the same login: the same spent quota
        if spec.credential_file and d and not _keychain_login(spec):
            if not os.path.isfile(os.path.join(d, spec.credential_file)):
                continue  # not signed in
        r = _reading(name, "" if pid == ap.AMBIENT_ID else pid)
        known_room = False
        if isinstance(r, dict):
            fresh = now - float(r.get("fetched_at") or 0) < _READING_FRESH_S
            pct = r.get("percent_used")
            if fresh and isinstance(pct, (int, float)):
                if pct >= 100:
                    continue
                known_room = True
        cand = {"profile_id": pid, "label": label, "known_room": known_room}
        if best is None or (known_room and not best["known_room"]):
            best = cand
    if best is not None:
        best["mode"] = limit_swap_mode()
    return best
