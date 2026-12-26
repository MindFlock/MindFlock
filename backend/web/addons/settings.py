"""Settings addon: the productization control panel.

Exposes the user settings store (:mod:`backend.config.settings`) and coding-CLI
provider management over ``/api/settings`` + ``/api/providers*`` so a new user
configures everything (API keys, binary paths, repo + ticketing config, custom
providers) from the web Settings dialog — no file editing, no matching the
original developer's machine.

Secrets are never returned in the clear: ``GET /api/settings`` reports a secret
as ``"•••set"`` when present or ``""`` when unset, and a ``POST`` that
sends an empty string for a secret leaves the stored value untouched.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import shutil  # noqa: F401 — tests patch settings_addon.shutil.which (shared module)
from pathlib import Path
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, Request, WebSocket
from fastapi.responses import JSONResponse

from backend import doctor, providers
from backend.config import settings as settings_store
from backend.providers import config as provider_config
from backend.web.core import auth as _web_auth
from backend.web.core import mobile_announce, restart, shared_link
from backend.web.core import phone_gate as _phone_gate
from backend.web.core import settings_hooks as _settings_hooks
from backend.web.core import setup_steps as _setup_steps

from .base import SECRET_MASK, Addon, AppContext, FrontendDescriptor

# Field paths (group, field) that hold secrets — masked on read, keep-on-empty
# on write.
# Flat (group, field) secrets. Ticketing tokens live inside a *list* of sources,
# so they're masked separately (see _mask_ticketing).
_SECRET_FIELDS = {
    ("github", "token"),
    ("general", "auth_token"),
    ("notifications", "ntfy_token"),
    ("voice", "stt_api_key"),
    ("voice", "tts_api_key"),
}
_MASK = SECRET_MASK  # the one sentinel, defined in addons/base.py
#: Not secrets (the owner sees them), but a paired phone's view hides them
#: (``phone_gate``): a save keeps the stored value when it comes from a phone
#: or carries the mask (``phone_gate.keeps_stored``), never "" for "keep".
_PHONE_HIDDEN_FIELDS = {
    ("notifications", "ntfy_topic"),
    ("notifications", "ntfy_server"),
}


# --------------------------------------------------------------------------- #
# Where worktrees live (Settings → Workspace)
# --------------------------------------------------------------------------- #
#: What a blank ``repository.workspace_dir`` means to the ticket pipeline.
_WORKSPACE_DEFAULT = "./workspaces"


def _nearest_existing(path: Path) -> Optional[Path]:
    for p in (path, *path.parents):
        if p.exists():
            return p
    return None


def _folder_state(path: Path) -> Tuple[str, str]:
    """``(state, warning)`` for a folder MindFlock will write checkouts into:
    ``ok`` (exists, writable), ``create`` (missing, but its nearest existing
    parent is writable — MindFlock makes it), ``not_dir``, ``not_writable``."""
    if path.exists():
        if not path.is_dir():
            return "not_dir", "That's a file, not a folder."
        if not os.access(path, os.W_OK | os.X_OK):
            return "not_writable", "MindFlock can't write in this folder."
        return "ok", ""
    parent = _nearest_existing(path.parent)
    if (
        parent is None
        or not parent.is_dir()
        or not os.access(parent, os.W_OK | os.X_OK)
    ):
        return (
            "not_writable",
            "This folder doesn't exist and MindFlock can't create it (%s isn't writable)."
            % (parent or path.anchor or "/"),
        )
    return (
        "create",
        "This folder doesn't exist yet. MindFlock creates it for the first session.",
    )


def workspace_paths(typed: Optional[str] = None) -> dict:
    """Where every session's copy of the repo lives, as absolute paths.

    * ``sessions_dir`` — sessions you start on a local repo: always
      ``<config dir>/worktrees`` (:func:`backend.session.git.worktree.get_worktree_directory`);
    * ``tickets_dir`` — ticket/PR sessions and fresh clones:
      ``repository.workspace_dir`` (``typed`` when given — the field being
      edited — else the saved value), a relative one anchored where the ticket
      pipeline runs (:mod:`backend.web.core.pipeline_root`), ``~`` expanded.

    ``tickets_state``/``tickets_warning`` say whether that folder exists and is
    writable (:func:`_folder_state`); ``env_override`` names an environment
    variable that wins over the field."""
    from backend.session.git.worktree import get_worktree_directory
    from backend.web.core import pipeline_root

    sessions = Path(get_worktree_directory()).expanduser()
    env = (os.environ.get("MINDFLOCK_WORKSPACE_DIR") or "").strip()
    if typed is not None:
        raw = typed.strip()
    else:
        try:
            raw = (
                settings_store.load_settings().repository.workspace_dir or ""
            ).strip()
        except Exception:  # noqa: BLE001 — an unreadable store reads as unset
            raw = ""
    value = env or raw or _WORKSPACE_DEFAULT
    tickets = Path(value).expanduser()
    if not tickets.is_absolute():
        try:
            root = pipeline_root.resolve_repo_root(__file__)
        except Exception:  # noqa: BLE001
            root = Path.cwd()
        tickets = root / tickets
    tickets = Path(os.path.normpath(str(tickets)))
    state, warning = _folder_state(tickets)
    return {
        "sessions_dir": str(sessions),
        "tickets_dir": str(tickets),
        "tickets_default": not (env or raw),
        "tickets_state": state,
        "tickets_warning": warning,
        "env_override": "MINDFLOCK_WORKSPACE_DIR" if env else "",
    }


def _expand_workspace_dir(payload: dict) -> dict:
    """A typed ``~/…`` workspace folder is stored expanded: the ticket pipeline
    reads ``repository.workspace_dir`` as a plain path, so a literal ``~``
    would become a folder named ``~`` under its directory. (The field is
    machine-local — never synced — so this machine's home is the right one.)"""
    repo_in = payload.get("repository")
    if not isinstance(repo_in, dict):
        return payload
    raw = repo_in.get("workspace_dir")
    if not isinstance(raw, str) or not raw.strip().startswith("~"):
        return payload
    return {
        **payload,
        "repository": {**repo_in, "workspace_dir": os.path.expanduser(raw.strip())},
    }


def _mask_ticketing(d: dict) -> None:
    """Mask the api_token of every ticketing source in-place."""
    tk = d.get("ticketing")
    if not isinstance(tk, dict):
        return
    for src in tk.get("sources", []) or []:
        if isinstance(src, dict):
            src["api_token"] = _MASK if src.get("api_token") else ""


def _mask_profile_dict(prof: dict) -> None:
    """Mask one auth profile's secrets in-place: ``api_key``, and every value
    in its raw ``env`` overrides — the env map is the documented escape hatch
    for carrying credentials the typed kinds don't know, so its VALUES are
    secrets even though its keys are not."""
    prof["api_key"] = _MASK if prof.get("api_key") else ""
    env = prof.get("env")
    if isinstance(env, dict):
        prof["env"] = {k: _MASK for k in env}


def _sessions_pinned_to(profile_ids: set) -> list:
    """Titles of live sessions whose stored pin names one of ``profile_ids``.

    Only an EXPLICIT pin counts: a session inheriting the app-wide default
    ("" pin) follows whatever the default becomes, which is the behaviour it
    asked for. Best-effort — the engine is not this addon's to depend on.
    """
    try:
        from backend.web import server as _srv

        return sorted(
            title
            for title, inst in (getattr(_srv.ENGINE, "instances", {}) or {}).items()
            if (getattr(inst, "ProfileId", "") or "") in profile_ids
        )
    except Exception:  # noqa: BLE001
        return []


def _mask_auth_profiles(d: dict) -> None:
    """Mask the secrets of every auth profile in-place (the profiles twin of
    :func:`_mask_ticketing` — secrets inside a list need their own walk)."""
    ap = d.get("auth_profiles")
    if not isinstance(ap, dict):
        return
    for prof in ap.get("profiles", []) or []:
        if isinstance(prof, dict):
            _mask_profile_dict(prof)


def _masked_view() -> dict:
    """The current settings as a grouped dict, with secrets masked.

    Secrets become ``"•••set"`` when present / ``""`` when unset, so the UI can
    show "a value is saved" without ever transmitting it.
    """
    d = settings_store.load_settings().to_dict()
    for group, fld in _SECRET_FIELDS:
        present = bool(d.get(group, {}).get(fld))
        d.setdefault(group, {})
        d[group][fld] = _MASK if present else ""
    _mask_ticketing(d)
    _mask_auth_profiles(d)
    return d


#: The only ``group.field``s ``POST /api/settings`` takes from a caller that
#: :func:`backend.web.core.auth.may_configure` refuses (an anonymous tailnet
#: caller of a gate-off, reachable device): bookkeeping about this machine
#: that runs nothing, and the cosmetic surface and accent. Everything else — every synced field (settings sync
#: would spread it to the owner's other devices as this one's edit), the
#: gate/bind/remote-control switches, agent binaries and accounts, the IDE
#: and terminal commands, peer links — needs the owner. An allow-list, so a
#: new field is guarded until someone decides otherwise.
_OPEN_FIELDS = frozenset({"general.last_repo_path", "ui.surface", "ui.accent"})


#: ``prefs`` fields ``POST /api/prefs`` takes only from a caller
#: ``auth.may_configure`` allows: what a key or a click sends to an agent.
_GUARDED_PREFS = frozenset({"keymap", "prompt_presets"})


def _guarded_paths(payload: dict) -> list:
    """The ``group.field``s ``payload`` would write that aren't in
    :data:`_OPEN_FIELDS` (a group that isn't a dict counts as itself)."""
    out = []
    for group, fields in (payload or {}).items():
        if not isinstance(fields, dict):
            out.append(str(group))
            continue
        out.extend(
            "%s.%s" % (group, f)
            for f in fields
            if "%s.%s" % (group, f) not in _OPEN_FIELDS
        )
    return out


# The "is this CLI installed" probes live in settings_hooks now (settings sync
# asks too, before adopting a default agent); these names stay because the
# routes below — and their tests — patch them here.
_installed_path = _settings_hooks.installed_path
_provider_installed = _settings_hooks.provider_installed


def _apply_post(payload: dict, scope=None) -> list:
    """Apply a partial ``{group: {field: value}}`` update to the store.

    An empty string clears a normal field (falls through the resolution chain);
    for a *secret* an empty string / the mask sentinel means "keep the existing
    value" (so re-saving the form doesn't wipe a token the UI never received).

    The default agent provider is guarded: it may only be set to a CLI that is
    actually installed — you can never make an absent CLI the launch default.

    Returns the ``group.field`` paths it wrote (what :func:`_stamp_for_sync`
    may count as the person's own edit).
    """
    patches: dict = {}
    for group, fields in (payload or {}).items():
        if group == "ticketing":
            continue  # a list of sources — managed via the dedicated CRUD endpoints
        if not isinstance(fields, dict):
            continue
        if group == "person":
            # The id is agreed between the devices (core.person), never set
            # by a save — POST /api/person edits the rest with validation.
            fields = {k: v for k, v in fields.items() if k != "id"}
        if group == "general" and "devices_anywhere" in fields:
            # Reach my devices from anywhere opens a public tunnel to this
            # device: only POST /api/devices/anywhere sets it, which takes it
            # from the person AT this device (never another MindFlock
            # relaying, never a request through the tunnel itself).
            fields = {k: v for k, v in fields.items() if k != "devices_anywhere"}
        if group == "general" and "phone_pairing" in fields:
            # Each phone signing in on its own changes the sign-in gate: only
            # PUT /api/mobile/pairing sets it, from the person at a browser
            # (never a bearer caller: an agent or the CLI).
            fields = {k: v for k, v in fields.items() if k != "phone_pairing"}
        if group == "auth_profiles":
            # The profiles LIST and the pools are managed via their own
            # endpoints (validated there);
            # the group's scalars (default_profile) stay settable here.
            fields = {k: v for k, v in fields.items() if k not in ("profiles", "pools")}
            dp = fields.get("default_profile")
            if isinstance(dp, str) and dp.strip():
                known = {
                    p.id for p in settings_store.load_settings().auth_profiles.profiles
                }
                if dp.strip() not in known:
                    raise ValueError(
                        "unknown account '%s' — add it under Settings → Accounts "
                        "before making it the default" % dp.strip()
                    )
        if group == "coding_cli":
            dp = fields.get("default_provider")
            if (
                isinstance(dp, str)
                and dp.strip()
                and not _provider_installed(dp.strip())
            ):
                raise ValueError(
                    "%s is not installed — install its CLI before making it the "
                    "default agent provider" % dp.strip()
                )
        clean: dict = {}
        for fld, val in fields.items():
            if (group, fld) in _SECRET_FIELDS and (val in ("", _MASK, None)):
                continue  # keep existing secret
            if (group, fld) in _PHONE_HIDDEN_FIELDS and _phone_gate.keeps_stored(
                scope or {}, val
            ):
                continue  # a phone's save, or the mask: keep what is stored
            clean[fld] = val
        if clean:
            patches[group] = clean
    if patches:
        settings_store.update_settings(**patches)
    # A new GitHub token has to reach the code that uses it. github_auth memoizes
    # the resolved token for a minute, so without this every consumer in THIS
    # process (Make PR, the per-repo access test) would keep the old one for up
    # to a minute — which reads exactly like the paste not having been saved.
    if "token" in (patches.get("github") or {}):
        try:
            from backend.ticket_ingestion import github_auth

            github_auth.invalidate()
        except Exception:  # noqa: BLE001 — a settings save must never fail on this
            pass
    return ["%s.%s" % (g, f) for g, fields in patches.items() for f in fields]


def _stamp_for_sync(*paths: str) -> None:
    """Stamp a just-saved shared field now, rather than at the next sync pass,
    so "last edit wins" orders by when the user actually changed it — and
    nudge the user's other devices to pull it now. ``paths`` are the bases
    this save wrote (``github.token``, ``ticketing.sources``,
    ``store:providers``): only what it clears under them is the person's own
    edit — anything else the scan finds cleared (settings.json replaced or
    deleted meanwhile) can still pause sync."""
    try:
        from backend.web.core import settings_sync

        settings_sync.local_change(paths)
    except Exception:  # noqa: BLE001 — a settings save must never fail on this
        pass


def _fleet_key_presented(request: Request) -> bool:
    """Whether the request's bearer is this fleet's key (member-to-member
    routes). Not the device token: those routes are for devices, and a
    browser never calls them. Never raises."""
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return False
    try:
        from backend.web.core import fleet as _fleet

        return bool(_fleet.key_valid(auth[7:].strip()))
    except Exception:  # noqa: BLE001 — no fleet = no member
        return False


def _fleet_401(error: str) -> dict:
    """A member route's 401 body: the error plus this device's fleet id and
    epoch (non-secret), so a calling device can tell "I am behind" from "it is
    behind" (backend.web.core.fleet.unauthorized_body). Never raises."""
    try:
        from backend.web.core import fleet as _fleet

        return {**_fleet.unauthorized_body(), "error": error}
    except Exception:  # noqa: BLE001 — no fleet store: just the error
        return {"error": error}


def _prefs_fields() -> Tuple[str, ...]:
    import dataclasses

    return tuple(f.name for f in dataclasses.fields(settings_store.PrefsSettings))


def _unreadable_response() -> JSONResponse:
    """409 for a read or save refused because settings.json exists but can't
    be read: a save would replace it with defaults (and settings sync would
    spread "everything deleted"), and defaults served as the stored prefs
    would overwrite what a browser still has."""
    return JSONResponse({"error": settings_store.UNREADABLE_HINT}, status_code=409)


def _prefs_view() -> dict:
    """The ``prefs`` group with EVERY field present (defaults filled). Raises
    ``SettingsUnreadable`` while settings.json can't be read — never defaults
    in place of a file that's only broken."""
    import dataclasses

    settings_store.invalidate()
    prefs = settings_store.load_settings_strict().prefs
    return {
        f.name: json.loads(json.dumps(getattr(prefs, f.name)))
        for f in dataclasses.fields(prefs)
    }


# --------------------------------------------------------------------------- #
# Provider management
# --------------------------------------------------------------------------- #
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _user_toml_overrides(name: str) -> bool:
    """Whether ``name`` is a bundled provider that the user's own TOML
    (``<providers dir>/<name>.toml``) replaces. Such a file is the user's: it
    can be edited and deleted (deleting brings the bundled config back) — a
    custom agent written before MindFlock bundled one of the same name must
    not turn read-only the day it ships. Never raises."""
    if name not in providers.BUILTIN_NAMES:
        return False
    try:
        return (provider_config._providers_dir() / f"{name}.toml").is_file()
    except OSError:
        return False


def _locked_builtin(name: str) -> bool:
    """A bundled provider with no user TOML over it: not editable here."""
    return name in providers.BUILTIN_NAMES and not _user_toml_overrides(name)


def _provider_view(p) -> dict:
    """Serialize a registered provider to a manage-view dict."""
    cfg = getattr(p, "cfg", None)
    overrides = _user_toml_overrides(p.name)
    is_builtin = p.name in providers.BUILTIN_NAMES and not overrides
    view = {
        "name": p.name,
        "aliases": list(getattr(p, "program_aliases", ()) or ()),
        "source": "builtin" if is_builtin else "user",
        "editable": not is_builtin,
        # The user's file replaces a bundled config of the same name; delete
        # restores the bundled one.
        "overrides_builtin": overrides,
    }
    if cfg is not None:
        view.update(
            {
                "command": cfg.command,
                "binary_path": cfg.binary_path,
                "resume_flag": cfg.resume_flag,
                "skip_perms_flag": cfg.skip_perms_flag,
                "launch_args": list(cfg.launch_args),
                "trust_patterns": list(cfg.trust_patterns),
                "idle_pattern": cfg.idle_pattern,
            }
        )
    else:
        # An agent written in Python (Claude Code) keeps its "doesn't ask"
        # flag in its launcher; the first run and New offer it from here.
        try:
            flag = str(p.launcher_spec().skip_perms_flag or "")
        except Exception:  # noqa: BLE001 — no launcher: no such flag
            flag = ""
        if flag:
            view["skip_perms_flag"] = flag
    # Per-provider binary override currently in effect (settings/env), if any.
    view["binary_override"] = provider_config.binary_override(p.name)
    # Whether the Map can show this CLI's plan and send it "Go" — the New
    # Session dialog offers "Plan first" only when it can (the server drops
    # plan-first for the rest: the agent would wait for a Go nobody can send).
    try:
        view["plan_supported"] = bool(p.plan_supported())
    except Exception:  # noqa: BLE001 — a broken provider just has no plans
        view["plan_supported"] = False
    # The New dialog's Model picker for this agent ([] = none): see
    # BaseProvider.model_choices.
    try:
        view["models"] = list(p.model_choices())
    except Exception:  # noqa: BLE001
        view["models"] = []
    return view


def _providers_dir_shown() -> str:
    """The resolved custom-provider TOML folder, ``$HOME`` as ``~``, with a
    trailing ``/``. ``""`` if it can't be resolved. Never raises."""
    try:
        d = str(provider_config._providers_dir())
        home = os.path.expanduser("~")
        if home and home != "/" and (d == home or d.startswith(home + os.sep)):
            d = "~" + d[len(home) :]
        return d.rstrip("/\\") + "/"
    except Exception:  # noqa: BLE001 — a hint, never a failure
        return ""


def _default_provider_name() -> str:
    """The configured default provider (falls back to the registry default, or
    to the first installed agent when that one's CLI is missing)."""
    try:
        from backend.config.program import default_provider_name

        return default_provider_name()
    except Exception:  # noqa: BLE001 — settings are optional
        return providers.DEFAULT_PROVIDER


def _provider_status(p, default_name: str) -> dict:
    """Connection status for one provider: is its binary installed, does it look
    logged in, and how to install / log into it. Drives Settings → Providers."""
    name = p.name
    cfg = getattr(p, "cfg", None)
    binary = provider_config.resolve_provider_binary(name, cfg)
    path = _installed_path(binary)
    installed = bool(path)

    def _safe(call, fallback=""):
        try:
            return call() or fallback
        except Exception:  # noqa: BLE001 — one provider must not break the list
            return fallback

    evidence = _safe(p.auth_evidence)
    env_var, _env_val = provider_config.env_binary_override(name)
    return {
        "name": name,
        "aliases": list(getattr(p, "program_aliases", ()) or ()),
        "binary": binary,
        "installed": installed,
        "path": path,
        # Auth probing is best-effort (many CLIs hide credentials): a miss means
        # "unknown", never "logged out" — the UI phrases it that way.
        "authenticated": bool(evidence),
        "auth_detail": evidence,
        "auth_known": bool(evidence),
        # Whether a miss MEANS anything: a provider that named its credential
        # files / env vars and has none is probably logged out; one that named
        # nothing keeps its token where we never look (doctor doctrine).
        "auth_probe": bool(_safe(lambda: doctor._declares_auth_sources(p), False)),
        "login_command": _safe(p.login_command),
        # A login step the provider DECLARED (codex login, claude's first run);
        # false = "no sign-in needed" (aider reads API keys), so the screen
        # never offers a Sign in button that would just open the agent's REPL.
        "has_login": bool(_safe(lambda: doctor._declared_login_command(p))),
        "install_hint": _safe(p.install_hint),
        # This device's saved binary path (coding_cli.binary_paths — LOCAL,
        # never synced) and the env var pinning one, if any: what the Binary
        # path field edits, and why an edit would seem to have no effect.
        "binary_override": provider_config.settings_binary_path(name),
        "binary_override_env": env_var,
        # Why a CUSTOM provider's CLI can't be found (built-ins ship an install
        # command instead, which is the more useful answer for them).
        "launch_hint": (
            ""
            if installed or name in providers.BUILTIN_NAMES
            else _binary_warning(binary, os.sep in binary)
        ),
        "is_default": name == default_name,
    }


def _provider_toml(body: dict) -> str:
    """Render a provider-management request body to a provider TOML document."""
    name = str(body.get("name", "")).strip()
    program = str(body.get("program", "") or name).strip()
    lines = [
        "[provider]",
        f"name = {json.dumps(name)}",
        f"program = {json.dumps(program)}",
    ]
    for key in ("command", "binary_path"):
        val = str(body.get(key, "") or "").strip()
        if val:
            lines.append(f"{key} = {json.dumps(val)}")
    launch = []
    for key in ("resume_flag", "skip_perms_flag"):
        val = str(body.get(key, "") or "").strip()
        if val:
            launch.append(f"{key} = {json.dumps(val)}")
    args = provider_config.validate_launch_args(body.get("launch_args", ()))
    if args:
        launch.append("args = [%s]" % ", ".join(json.dumps(a) for a in args))
    if "resume_fallback" in body:
        launch.append(f"resume_fallback = {str(bool(body['resume_fallback'])).lower()}")
    if launch:
        lines.append("")
        lines.append("[launch]")
        lines.extend(launch)
    classify = []
    patterns = body.get("trust_patterns")
    if isinstance(patterns, (list, tuple)) and patterns:
        rendered = ", ".join(json.dumps(str(p)) for p in patterns)
        classify.append(f"trust_patterns = [{rendered}]")
    idle = str(body.get("idle_pattern", "") or "").strip()
    if idle:
        classify.append(f"idle_pattern = {json.dumps(idle)}")
    ks = str(body.get("trust_keystroke", "") or "").strip()
    if ks:
        classify.append(f"trust_keystroke = {json.dumps(ks)}")
    if classify:
        lines.append("")
        lines.append("[classify]")
        lines.extend(classify)
    return "\n".join(lines) + "\n"


def _provider_updates(body: dict) -> dict:
    """The ``{table: {key: value}}`` patch a provider-management body means —
    ONLY the keys it carries (:func:`provider_config.patch_toml_tables` keeps
    everything else). An empty string / list clears a key (``None``), as the
    create path omits it; ``program`` is one string or a list of aliases."""
    up: dict = {}

    def put(table: str, key: str, value) -> None:
        up.setdefault(table, {})[key] = value

    if "program" in body:
        tokens = str(body.get("program") or "").split()
        put("provider", "program", tokens[0] if len(tokens) == 1 else tokens or None)
    for table, key, field in (
        ("provider", "command", "command"),
        ("provider", "binary_path", "binary_path"),
        ("launch", "resume_flag", "resume_flag"),
        ("launch", "skip_perms_flag", "skip_perms_flag"),
        ("classify", "idle_pattern", "idle_pattern"),
        ("classify", "trust_keystroke", "trust_keystroke"),
    ):
        if field in body:
            val = str(body.get(field, "") or "").strip()
            put(table, key, val or None)
    if "launch_args" in body:
        args = list(provider_config.validate_launch_args(body.get("launch_args", ())))
        put("launch", "args", args or None)
    if "resume_fallback" in body:
        put("launch", "resume_fallback", bool(body["resume_fallback"]))
    if "trust_patterns" in body:
        pats = body.get("trust_patterns")
        pats = [str(x) for x in pats] if isinstance(pats, (list, tuple)) else []
        put("classify", "trust_patterns", pats or None)
    return up


def _provider_body_error(body: dict) -> str:
    try:
        provider_config.validate_launch_args((body or {}).get("launch_args", ()))
    except ValueError as err:
        return str(err)
    return ""


def _provider_launch_warning(body: dict) -> str:
    """Why a saved provider won't be able to start, or ``""``.

    A provider whose executable can't be resolved is accepted (the CLI may not be
    installed yet) but is dead on arrival, and the failure surfaces far away: the
    pane just prints "command not found" and dies. The common cause is a SHELL
    ALIAS — sessions launch through ``sh -c``, which reads no shell rc file and
    has no aliases or functions, so a name that works in your terminal can be
    invisible here. Saying so at save time, next to the Binary path field that
    fixes it, is the difference between a one-field correction and a mystery.
    """
    body = body or {}
    name = str(body.get("name", "") or "").strip()
    explicit = str(body.get("binary_path", "") or "").strip()
    return _binary_warning(
        explicit or str(body.get("command", "") or "").strip() or name, bool(explicit)
    )


def _binary_warning(binary: str, explicit: bool) -> str:
    """The unresolvable-executable explanation for ``binary``, or ``""`` when it
    resolves. ``explicit`` marks a binary that came from the binary-path field
    (a wrong path, not a missing alias). See :func:`_provider_launch_warning`."""
    binary = shlex.split(binary)[0] if binary.strip() else ""
    if not binary or _installed_path(binary):
        return ""
    if explicit:
        return f"{binary!r} is not an executable file — check the binary path."
    return (
        f"{binary!r} was not found on PATH. Sessions start through a "
        "non-interactive shell, which has no aliases or shell functions — if "
        f"{binary!r} is one of those, put the real executable it points at "
        f"(what `type {binary}` prints) in the binary-path field."
    )


# --------------------------------------------------------------------------- #
# Account-attach validation ("Test" buttons — C5). Network/CLI probes live in
# module-level helpers so tests can monkeypatch them; endpoints always answer
# HTTP 200 with an ``ok`` flag (a failed probe is a *result*, not a 4xx/5xx)
# and never echo a token back.
# --------------------------------------------------------------------------- #
_SHORTCUT_MEMBER_URL = "https://api.app.shortcut.com/api/v3/member"


async def _fetch_shortcut_member(token: str) -> Tuple[Optional[dict], str]:
    """GET the Shortcut ``/member`` endpoint with ``token``.

    Returns ``(member_dict, "")`` on success or ``(None, error)`` on any
    failure (bad token, network trouble). Never raises.
    """
    import aiohttp

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(
                _SHORTCUT_MEMBER_URL, headers={"Shortcut-Token": token}
            ) as resp:
                if resp.status == 200:
                    return await resp.json(), ""
                if resp.status in (401, 403):
                    return None, "Shortcut rejected the token (HTTP %d)" % resp.status
                return None, f"Shortcut API returned HTTP {resp.status}"
    except asyncio.TimeoutError:
        return None, "Shortcut API timed out"
    except aiohttp.ClientError as err:
        return None, f"network error reaching Shortcut: {err}"


def _stored_shortcut_token() -> str:
    """The Shortcut token from the resolution chain (never echoed to clients)."""
    from backend.config.secrets import resolve_secret_sync

    def _from_ticketing(s) -> str:
        for src in s.ticketing.sources:
            if src.provider == "shortcut" and src.api_token:
                return src.api_token
        return ""

    return resolve_secret_sync(
        settings_getter=_from_ticketing,
        env_vars=("SHORTCUT_API_TOKEN",),
    )


def _github_token_source() -> str:
    """Where the GitHub token in use comes from, when that is knowable
    without shelling out: the Settings / env rungs of the one chain
    (:func:`backend.web.core.github_auth.resolve_token`, asked with
    ``gh=False``). ``""`` means "the gh CLI, config.toml, or nothing" — the
    gh rung outranks config.toml, so neither can be named without running
    gh (the doctor reports gh on its own). Never the token itself."""
    from backend.web.core import github_auth as web_auth

    source, _tok = web_auth.resolve_token(gh=False)
    return "" if source == "none" else source


def _gh_cli_status() -> Tuple[bool, bool, str]:
    """``(installed, authenticated, detail)`` for the local ``gh`` CLI."""
    check = doctor.check_gh()
    # Absent gh is reported as ``info`` (optional dep) or legacy ``fail``; both
    # mean "not installed". Present-but-unauthenticated is ``warn``; ``ok`` is
    # installed + signed in.
    installed = check.status in ("ok", "warn")
    authenticated = check.status == "ok"
    return installed, authenticated, check.detail


async def _stored_secret_refused(request, body: Optional[dict], field: str) -> bool:
    """Whether a Test / list route must refuse because it would use a STORED
    secret (``field`` blank or masked in ``body``) for a caller
    ``auth.may_configure`` refuses. The body may also name the endpoint
    (``base_url``), so an anonymous tailnet caller of a gate-off device could
    otherwise have this device send its saved token to a server of theirs.
    Inline credentials stay testable by anyone. Never raises (fails closed)."""
    try:
        v = str((body or {}).get(field, "") or "").strip()
        if v and v != _MASK:
            return False
        return not await _web_auth.may_configure(request.scope)
    except Exception:  # noqa: BLE001
        return True


def _source_cfg_from_body(body: dict):
    """Build a :class:`TicketProviderConfig` from a request body, filling any
    missing/masked field from the stored source matched by ``id`` (else the
    primary source). Lets the UI test or list-states for a saved source without
    re-sending its secret, or use inline creds for a brand-new source. Shared by
    the ``/test/ticketing`` and ``/ticketing/states`` endpoints."""
    from backend.ticket_ingestion.config import TicketProviderConfig

    body = body or {}
    all_sources = settings_store.load_settings().ticketing.sources
    src_id = str(body.get("id", "") or "")
    stored = next((s for s in all_sources if s.id == src_id), None)
    if stored is None:
        stored = all_sources[0] if all_sources else None
    # A stored source lends its fields (its token above all) only to a request
    # for the SAME provider: a new GitHub Issues source tested next to a saved
    # Shortcut one must never send the Shortcut token to api.github.com.
    asked = str(body.get("provider") or "").strip().lower()
    if stored is not None and asked:
        if str(getattr(stored, "provider", "") or "").strip().lower() != asked:
            stored = None

    def sp(attr: str) -> str:
        return getattr(stored, attr, "") if stored else ""

    provider = str(body.get("provider") or sp("provider") or "shortcut").strip().lower()

    def pick(key: str, fallback: str, secret: bool = False) -> str:
        v = str(body.get(key, "") or "").strip()
        if secret and v in ("", _MASK):
            return fallback
        return v or fallback

    return TicketProviderConfig(
        provider=provider,
        api_token=pick("api_token", sp("api_token"), secret=True),
        base_url=pick("base_url", sp("base_url")),
        email=pick("email", sp("email")),
        member_id=pick("member_id", sp("member_id")),
        project=pick("project", sp("project")),
        workflow_state=pick("workflow_state", sp("workflow_state")),
        # Round-tripped so the states endpoint answers for the source as the
        # card currently has it — the start-state picker reads the same list.
        start_state=pick("start_state", sp("start_state")),
        # Carried so Test exercises the query the pipeline will actually run:
        # an any-assignee source searches by state, not by member id.
        assignee_scope=pick("assignee_scope", sp("assignee_scope")),
        # Carried for the same reason: a label can bound an any-assignee search.
        ingest_labels=pick("ingest_labels", sp("ingest_labels")),
        # Carried so a provider that derives its scope from the repo (GitHub
        # Issues auto-detects owner/repo from repo_url) can Test with nothing but
        # a repo filled in, and so the agent shows up in the round-tripped config.
        repo_url=pick("repo_url", sp("repo_url")),
        agent=pick("agent", sp("agent")),
    )


async def _run_ticketing_test(cfg, get_provider, ProviderError) -> dict:
    """One connection test: the provider's own ``test_connection``, then —
    when it passed — its state list, so the card's pickers have something to
    offer without a second round trip. Never echoes a token. Shape::

        {ok, message, member_id, name, states?, project?, workspaces?}
        {ok: False, error, message}

    ``message`` is the one line the card and Connections both show. A state
    listing that fails does not fail the test (the credentials worked); the
    pickers simply stay empty and the message says so."""
    try:
        prov = get_provider(cfg)
    except ProviderError as err:
        return {"ok": False, "error": str(err), "message": str(err)}
    identity, error = await prov.test_connection()
    if identity is None:
        return {"ok": False, "error": error, "message": error}
    name = str(identity.get("name") or "")
    out: dict = {
        "ok": True,
        "member_id": str(identity.get("member_id", "") or ""),
        "name": name,
        "message": "Connected" + (f" — {name}" if name else ""),
    }
    for key in ("project", "project_name", "workspaces", "repo"):
        if identity.get(key):
            out[key] = identity[key]
    if out.get("workspaces"):
        out["message"] += " — pick a workspace"
    elif out.get("project_name"):
        out["message"] += f" · {out['project_name']}"
    try:
        states = await prov.list_states()
    except Exception as err:  # noqa: BLE001 — the credentials already worked
        if not (cfg.provider == "asana" and not cfg.project):
            out["message"] += f" (states not listed: {str(err)[:120]})"
        states = []
    if states:
        out["states"] = [
            {
                k: v
                for k, v in st.items()
                if k in ("id", "name", "type", "group", "label")
            }
            for st in states
            if isinstance(st, dict)
        ]
    return out


def _body_matches_stored_source(body: dict) -> bool:
    """Whether the configuration a ``record`` test ran on IS the stored source
    named by ``body["id"]``: every test-sensitive field the body carries
    resolves (the way :func:`_source_cfg_from_body` resolves it — blank, or a
    masked secret, means the stored value) to what is stored. A body that
    differs tested something else, so its verdict must not be stamped onto the
    stored source. ``True`` when no stored source has that id (nothing to
    record on, so nothing to protect)."""
    from backend.ticket_ingestion.providers import test_sensitive_keys

    try:
        current = settings_store.load_settings().ticketing.sources
    except Exception:  # noqa: BLE001
        return True
    src_id = str(body.get("id", "") or "")
    stored = next((s.to_dict() for s in current if s.id == src_id), None)
    if stored is None:
        return True
    keys = test_sensitive_keys(str(stored.get("provider") or ""))
    candidate = dict(stored)
    for key in keys:
        v = body.get(key)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, "") or (key == "api_token" and v == _MASK):
            continue
        candidate[key] = str(v).lower() if key == "provider" else v
    # Normalized the way a save stores it, so a value spelled differently
    # (an "on" flag, a padded claim label) is not mistaken for a change.
    normalized = settings_store.TicketingSource.from_dict(candidate).to_dict()
    return all(
        str(normalized.get(k) or "").strip() == str(stored.get(k) or "").strip()
        for k in keys
    )


def _record_ticketing_test(src_id: str, result: dict) -> Optional[dict]:
    """Stamp ``result`` onto the stored source ``src_id`` as its ``last_test``
    and fill in what Test resolved (a blank ``member_id``; a blank Asana
    workspace when the token sees exactly one). Returns the masked source, or
    ``None`` when no stored source has that id (nothing to record on)."""
    from datetime import datetime, timezone

    try:
        current = settings_store.load_settings().ticketing.sources
    except Exception:  # noqa: BLE001
        return None
    rows = [s.to_dict() for s in current]
    target = next((r for r in rows if str(r.get("id", "")) == src_id), None)
    if target is None:
        return None
    verdict: dict = {
        "ok": bool(result.get("ok")),
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "message": str(result.get("message") or result.get("error") or ""),
    }
    if result.get("ok"):
        if result.get("member_id"):
            verdict["member_id"] = str(result["member_id"])
            if str(target.get("member_id") or "") != str(result["member_id"]):
                # Test resolved the token's own identity: a stale id (the token
                # was swapped to another account) would make ingestion search
                # by the wrong owner while the card said Connected.
                target["member_id"] = str(result["member_id"])
        if result.get("project") and not target.get("project"):
            target["project"] = str(result["project"])
        if result.get("workspaces") and not target.get("project"):
            verdict["workspaces"] = list(result["workspaces"])
        if result.get("states"):
            verdict["states"] = list(result["states"])
    target["last_test"] = verdict
    try:
        settings_store.set_ticketing_sources(rows)
    except Exception:  # noqa: BLE001 — unreadable file: the test still answers
        return None
    _stamp_for_sync("ticketing.sources")
    if verdict.get("ok"):
        _setup_steps.mark("tracker")  # first-run checklist: a tracker really connected
    out = dict(target)
    out["api_token"] = _MASK if out.get("api_token") else ""
    return out


def _clean_ticketing_sources(incoming: list) -> tuple[list, dict]:
    """The sources list as it will be stored, and the per-source field errors
    that forbid storing it.

    Per source: the secret is resolved (absent / ``""`` / the mask keep the
    stored token, ``None`` clears it), a field Test fills in (``auto``) sent
    blank keeps its stored value, the body's ``last_test`` is discarded
    and the stored one carried over only while none of the provider's
    test-sensitive fields changed, then the source is validated — unless it is
    byte-for-byte what is already stored, so a source saved before a rule
    existed never blocks edits to its neighbours (Connections still reports it
    as needing attention through its stale or missing ``last_test``)."""
    from backend.ticket_ingestion.providers import (
        provider_meta,
        test_sensitive_keys,
        validate_source,
    )

    # Strict: a file that won't parse is the caller's 409, never a 400 about
    # fields in a list that was never going to be written.
    stored = {
        s.id: s.to_dict()
        for s in settings_store.load_settings_strict().ticketing.sources
    }
    clean: list = []
    errors: dict = {}
    for raw in incoming:
        if not isinstance(raw, dict) or not raw.get("provider"):
            continue
        s = dict(raw)
        sid = str(s.get("id", "") or "")
        prev = stored.get(sid) or {}
        cleared = "api_token" in s and s["api_token"] is None
        if cleared:
            # An explicit null clears the secret. The source is kept — "off"
            # (no credentials yet) on Connections and the card — instead of a
            # 400 that would silently keep the old token ingesting.
            s["api_token"] = ""
        else:
            tok = str(s.get("api_token", "") or "").strip()
            if tok in ("", _MASK):
                s["api_token"] = prev.get("api_token", "")
        if prev and str(s.get("provider") or "") == str(prev.get("provider") or ""):
            # Fields Test fills in are Test's: a blank one in the body is a
            # card that has not seen Test's answer yet (a blur racing the
            # post-save test), not a user clearing it — keep the stored value
            # rather than wiping it and the verdict that came with it.
            for f in (provider_meta(str(s.get("provider") or "")) or {}).get(
                "fields", []
            ):
                key = f["key"]
                if (
                    f.get("auto")
                    and not f.get("override")
                    and not str(s.get(key) or "").strip()
                ):
                    if prev.get(key):
                        s[key] = prev[key]
        s.pop("last_test", None)
        prev_test = prev.get("last_test")
        if prev_test and all(
            str(s.get(k) or "").strip() == str(prev.get(k) or "").strip()
            for k in test_sensitive_keys(str(s.get("provider") or ""))
        ):
            s["last_test"] = prev_test
        normalized = settings_store.TicketingSource.from_dict(s).to_dict()
        if normalized == prev:
            clean.append(s)
            continue
        field_errors = validate_source(normalized)
        if cleared:
            field_errors.pop("api_token", None)
        if field_errors:
            errors[sid or f"#{len(clean)}"] = field_errors
        clean.append(s)
    return clean, errors


class SettingsAddon(Addon):
    id = "settings"
    label = "Settings"

    def __init__(self, ctx: Optional[AppContext] = None) -> None:
        super().__init__(ctx)
        self._router = self._build_router()

    # --- routes ----------------------------------------------------------- #
    def _providers_dir(self) -> Path:
        return provider_config._providers_dir()

    def _build_router(self) -> APIRouter:
        router = APIRouter(prefix="/api")

        @router.get("/settings")
        def get_settings() -> JSONResponse:
            return JSONResponse({"settings": _masked_view()})

        @router.get("/settings/schema")
        def get_settings_schema(
            changed: Optional[str] = None, section: Optional[str] = None
        ) -> JSONResponse:
            """Every setting (:mod:`backend.config.settings_schema`) with its
            current ``value``, ``changed`` and ``set_by_env``: what settings
            search, the scope chips, Changed from default and
            ``mindflock settings`` read. ``?changed=1`` keeps only changed
            entries, ``?section=<id>`` one section. Secrets read ``•••set``.
            409 while settings.json can't be read: defaults served as the
            stored values would make every change look reset."""
            from backend.config import settings_schema

            sec = (section or "").strip()
            if sec and sec not in {s.id for s in settings_schema.SECTIONS}:
                return JSONResponse(
                    {"error": "No settings section called %r." % sec},
                    status_code=404,
                )
            try:
                settings_store.invalidate()
                current = settings_store.load_settings_strict()
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            return JSONResponse(
                settings_schema.schema_payload(
                    current,
                    changed_only=(changed or "").strip().lower()
                    in ("1", "true", "yes", "on"),
                    section=sec,
                )
            )

        @router.get("/settings/workspace-paths")
        def get_workspace_paths(dir: Optional[str] = None) -> JSONResponse:
            """Settings → Workspace's answer to "where do my worktrees live?":
            :func:`workspace_paths`, for ``dir`` (the folder being typed) or the
            saved one."""
            return JSONResponse(workspace_paths(dir))

        @router.get("/settings/auth-token")
        def get_auth_token(request: Request) -> JSONResponse:
            """This device's access token in the clear — what another MindFlock
            device enters to remote-control this one, and what the browser
            sign-in page asks for. Generates + persists a token on first use so
            the Security screen always has one to show.

            Only to a caller that already holds it (this device's OWN token as
            cookie or bearer), to this machine itself (unproxied, not relayed),
            or — gate off — to any direct caller of a server nothing beyond
            this machine can reach. Not to an anonymous tailnet caller of a
            gate-off, reachable one: holding the token would make it
            privileged (``auth.may_configure``). NOT to a caller that got
            past the gate with the fleet key: a member (or a phone signed in
            with the devices' key) must not be able to harvest every device's
            own token, which would outlive its removal from the group."""
            from backend.web.core import auth as web_auth

            if web_auth.may_see_own_token(request.scope, open_gate=True):
                return JSONResponse(
                    {
                        "token": web_auth.get_token(),
                        "auth_enabled": web_auth.auth_enabled(),
                    }
                )
            return JSONResponse(
                {
                    "token": None,
                    "auth_enabled": web_auth.auth_enabled(),
                    "reason": "signed in with your computers' key",
                }
            )

        @router.get("/settings/tailnet-trust")
        def get_tailnet_trust() -> JSONResponse:
            """Settings → Security's "Trusted Tailscale accounts": the logins
            that own untagged devices on this tailnet (the choices), this
            node's own, and whether shared-link requests can be vouched for
            here (:func:`backend.web.core.tailnet_trust.status`)."""
            from backend.web.core import tailnet_trust

            return JSONResponse(tailnet_trust.status())

        @router.get("/settings/mcp-shared")
        def get_mcp_shared() -> JSONResponse:
            """Settings → Agents → Shared MCP servers: the user's own MCP
            servers (from each provider that can share them — Claude today),
            which are shared (``general.mcp_shared_servers``), and the bridge
            that runs them (:mod:`backend.providers.mcp_share`). Names and
            command basenames only — never a server's env (it holds tokens).
            Saving goes through ``POST /api/settings`` (owner-only)."""
            from backend.providers import mcp_share

            shared = list(settings_store.load_settings().general.mcp_shared_servers)
            rows: list = []
            seen: set = set()
            for prov in providers.all_providers():
                try:
                    listed = prov.mcp_servers() or []
                except (
                    Exception
                ):  # noqa: BLE001 — one CLI's config must not sink the list
                    listed = []
                for row in listed:
                    if row.get("name") in seen:
                        continue
                    seen.add(row.get("name"))
                    rows.append(
                        dict(row, provider=prov.name, shared=row.get("name") in shared)
                    )
            return JSONResponse(
                {
                    "available": mcp_share.enabled(),
                    "servers": rows,
                    "shared": shared,
                    "bridge": mcp_share.bridge_status(),
                }
            )

        @router.get("/settings/sync")
        def get_settings_sync() -> JSONResponse:
            """Settings → Your devices → Settings sync: on/off, where this device
            started from, each fleet device's last pass, what's pinned here,
            what's held back (an agent CLI not installed) and the pinnable
            choices."""
            from backend.web.core import settings_sync

            return JSONResponse(settings_sync.status())

        @router.post("/settings/sync")
        async def post_settings_sync(payload: dict, request: Request) -> JSONResponse:
            """``{enabled: true, from?: <device key>}`` turns sync on — from
            THIS device (``from`` empty) or by first adopting one of your
            devices' shareable settings; ``{enabled: false}`` turns it off.
            This device's own choice: refused for a request relayed by
            another MindFlock, or from an anonymous caller of a gate-off,
            reachable device (``auth.may_configure``). 409 when this device
            isn't in a fleet yet."""
            from backend.web.core import auth as web_auth
            from backend.web.core import settings_sync

            if not await web_auth.may_configure(request.scope):
                return JSONResponse(
                    {"error": "settings sync can only be changed on this computer"},
                    status_code=403,
                )
            payload = payload or {}
            if not payload.get("enabled"):
                await asyncio.to_thread(settings_sync.disable)
                return JSONResponse(await asyncio.to_thread(settings_sync.status))
            try:
                result = await settings_sync.enable(str(payload.get("from") or ""))
            except LookupError as err:
                return JSONResponse({"error": str(err)}, status_code=409)
            status = await asyncio.to_thread(settings_sync.status)
            return JSONResponse({**status, **result})

        @router.post("/settings/sync/now")
        async def post_settings_sync_now(request: Request) -> JSONResponse:
            """Run one sync pass now (the "Sync now" button) and return the
            status plus what was adopted. This device's own button: refused
            for a relayed or anonymous request (``auth.may_configure``)."""
            from backend.web.core import auth as web_auth
            from backend.web.core import settings_sync

            if not await web_auth.may_configure(request.scope):
                return JSONResponse(
                    {"error": "settings sync can only be run on this computer"},
                    status_code=403,
                )
            adopted = await settings_sync.sync_once()
            status = await asyncio.to_thread(settings_sync.status)
            return JSONResponse({**status, "adopted": adopted})

        @router.post("/settings/sync/resume")
        async def post_settings_sync_resume(
            payload: dict, request: Request
        ) -> JSONResponse:
            """``{keep: "theirs"|"mine"}`` — sync paused because this device's
            settings look reset: take the other devices' values back, or
            spread this device's. Returns the status plus what was adopted.
            This device's own choice: refused for a relayed or anonymous
            request (``auth.may_configure``)."""
            from backend.web.core import auth as web_auth
            from backend.web.core import settings_sync

            if not await web_auth.may_configure(request.scope):
                return JSONResponse(
                    {"error": "settings sync can only be changed on this computer"},
                    status_code=403,
                )
            try:
                result = await settings_sync.resume(
                    str((payload or {}).get("keep") or "")
                )
            except ValueError as err:
                return JSONResponse({"error": str(err)}, status_code=400)
            except LookupError as err:
                return JSONResponse({"error": str(err)}, status_code=409)
            status = await asyncio.to_thread(settings_sync.status)
            return JSONResponse({**status, **result})

        @router.post("/settings/sync/pin")
        async def post_settings_sync_pin(
            payload: dict, request: Request
        ) -> JSONResponse:
            """``{path, pinned}`` — keep ``path`` (``group.field`` or
            ``store:<name>``) different on this device, or stop. Un-pinning
            lets the fleet's value win on the next pass. Refused for a relayed
            or anonymous request (``auth.may_configure``)."""
            from backend.web.core import auth as web_auth
            from backend.web.core import settings_sync

            if not await web_auth.may_configure(request.scope):
                return JSONResponse(
                    {"error": "settings sync can only be changed on this computer"},
                    status_code=403,
                )
            payload = payload or {}
            try:
                await asyncio.to_thread(
                    settings_sync.set_pinned,
                    str(payload.get("path") or ""),
                    bool(payload.get("pinned")),
                )
            except ValueError as err:
                return JSONResponse({"error": str(err)}, status_code=400)
            return JSONResponse(await asyncio.to_thread(settings_sync.status))

        @router.post("/settings/sync/nudge")
        async def post_settings_sync_nudge(request: Request) -> JSONResponse:
            """Another of your devices changed a shared setting: pull from it
            (and the rest) in a second rather than at the next pass. Only a
            fleet member may ask — the bearer must be the fleet key."""
            from backend.web.core import settings_sync

            if not _fleet_key_presented(request):
                return JSONResponse(
                    _fleet_401("only one of your computers can ask this"),
                    status_code=401,
                )
            return JSONResponse({"ok": True, "scheduled": settings_sync.nudged()})

        @router.get("/settings/sync/export")
        def get_settings_sync_export(request: Request) -> JSONResponse:
            """This device's shareable settings + their stamps, for the user's
            other devices. 401 unless the request itself carries a credential
            (the fleet key, or this device's token — a bearer header or the
            sign-in cookie): with the gate off any tailnet caller reaches the
            route, and the export holds secrets (backend.web.core.settings_sync)."""
            from backend.web.core import auth as web_auth
            from backend.web.core import settings_sync

            if not web_auth.presented_token(request.scope):
                return JSONResponse(
                    _fleet_401("present this computer's token or your computers' key"),
                    status_code=401,
                )
            try:
                return JSONResponse(settings_sync.export())
            except settings_store.SettingsUnreadable as err:
                # Never an empty export: the other devices would read it as
                # "everything was deleted here" (or, paused, start from a
                # reset file).
                why = (
                    settings_sync.PAUSED
                    if str(err) == settings_sync.PAUSED
                    else settings_sync.UNREADABLE
                )
                return JSONResponse({"error": why}, status_code=503)

        # --- UI preferences that follow the person ------------------------ #
        @router.get("/prefs")
        def get_prefs() -> JSONResponse:
            """Every ``prefs`` field (unset ones at their defaults) — the
            browser's localStorage is a cache of this, so a keymap or prompt
            preset set on one device shows up on the others. 409 while
            settings.json can't be read (the browser keeps its own copy)."""
            try:
                return JSONResponse(_prefs_view())
            except settings_store.SettingsUnreadable:
                return _unreadable_response()

        @router.post("/prefs")
        def post_prefs(
            payload: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            """``{field: value, …}`` (a partial update; ``null`` clears a
            field). Unknown fields are ignored. Stamped for sync at once.
            409 while settings.json can't be read — nothing is saved over it.

            :data:`_GUARDED_PREFS` from a caller ``auth.may_configure``
            refuses (a preset is text sent to an agent in one click, on every
            device sync reaches) are left out, NOT the whole save: the rest
            is saved and the answer carries ``refused`` (those fields) and
            ``error`` (why) beside the prefs — 403 only when nothing else
            was asked for. The browser keeps a refused edit as its own."""
            known = _prefs_fields()
            clean = {k: v for k, v in (payload or {}).items() if k in known}
            refused = [] if allowed else sorted(_GUARDED_PREFS.intersection(clean))
            for k in refused:
                clean.pop(k)
            if refused and not clean:
                return JSONResponse(
                    {"error": _web_auth.CONFIGURE_REFUSED, "refused": refused},
                    status_code=403,
                )
            if clean:
                try:
                    settings_store.update_settings(prefs=clean)
                except settings_store.SettingsUnreadable:
                    return _unreadable_response()
                except Exception as err:  # noqa: BLE001
                    return JSONResponse({"error": str(err)}, status_code=400)
                _stamp_for_sync(*("prefs." + k for k in clean))
                # Every other browser on this server (the desktop app beside a
                # tab) keeps its own localStorage copy: tell them to re-pull,
                # or the next whole-list save from a stale one drops this
                # write (and sync spreads the drop as a delete).
                try:
                    from backend.web.core import settings_hooks

                    settings_hooks.after_settings_change(
                        ["prefs.%s" % k for k in clean], source=""
                    )
                except Exception:  # noqa: BLE001 — a save never fails on this
                    pass
            try:
                view = _prefs_view()
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            if refused:
                view = dict(view, refused=refused, error=_web_auth.CONFIGURE_REFUSED)
            return JSONResponse(view)

        @router.post("/settings/auth-token/rotate")
        async def rotate_auth_token(request: Request) -> JSONResponse:
            """Invalidate the current access token and mint a fresh one
            (compromise recovery). Every signed-in browser cookie, ``/m`` QR
            code, and paired device's stored token stops working immediately.
            In a group of your devices the devices' shared key is replaced
            too, and every member's own access token
            (:func:`backend.web.core.fleet.rotate_key`) — the phone QR
            carries both, so a lost phone is signed out of every member
            that was reached; ``rekeyed`` / ``missed`` say which members took
            the new key now and which get it when they're back, ``rotated``
            / ``rotate_failed`` whose own token was replaced and whose must
            be rotated there by hand (the note names them). Phones scan the
            QR again.

            The new token goes back (and THIS caller's cookie is re-issued so
            it stays signed in) only to a caller that may see it
            (:func:`backend.web.core.auth.may_see_own_token`): a caller signed
            in with the devices' key gets ``token: null``. 409 when the token
            is pinned by ``MINDFLOCK_AUTH_TOKEN`` (the env var always wins, so
            rotating the setting would be a lie). 403 for a caller
            ``auth.may_configure`` refuses: a rotation signs every phone and
            paired device out, on every member it reaches."""
            from backend.web.core import auth as web_auth
            from backend.web.core import fleet as _fleet

            if not await web_auth.may_configure(request.scope):
                return web_auth.configure_refused()
            mine = web_auth.may_see_own_token(request.scope)
            try:
                token = web_auth.rotate_token()
            except RuntimeError as err:
                return JSONResponse({"error": str(err)}, status_code=409)
            except settings_store.SettingsUnreadable:
                return _unreadable_response()  # the old token still stands
            except Exception as err:  # noqa: BLE001 — settings store failure
                return JSONResponse(
                    {"error": "could not persist the new token: %s" % err},
                    status_code=500,
                )
            out = {
                "token": token if mine else None,
                "auth_enabled": web_auth.auth_enabled(),
                "rekeyed": [],
                "missed": [],
                "rotated": [],
                "rotate_failed": [],
                "in_fleet": False,
                "note": "Phones signed in before need to scan the QR again.",
            }
            try:
                if _fleet.in_fleet():
                    out.update(await _fleet.rotate_key(), in_fleet=True)
                    out["note"] = (
                        "Phones signed in before need to scan the QR again — "
                        "on every one of your computers: their shared key and "
                        "their own tokens were replaced too."
                    )
                    if out["rotate_failed"]:
                        members = _fleet.live_members()
                        names = [
                            (members.get(k) or {}).get("host") or k
                            for k in out["rotate_failed"]
                        ]
                        out["note"] += (
                            " Not reached: %s — rotate the token on %s too "
                            "(Settings → Security there), or a lost phone "
                            "stays signed in on %s."
                            % (
                                ", ".join(names),
                                "it" if len(names) == 1 else "each",
                                "it" if len(names) == 1 else "them",
                            )
                        )
            except Exception as err:  # noqa: BLE001 — the token rotated anyway
                out["fleet_error"] = "couldn't replace your computers' key: %s" % (
                    err or "error"
                )
            resp = JSONResponse(out)
            return web_auth.set_auth_cookies(resp) if mine else resp

        @router.post("/settings")
        async def post_settings(payload: dict, request: Request) -> JSONResponse:
            """A partial ``{group: {field: value}}`` save (:func:`_apply_post`).

            Who may: anything but :data:`_OPEN_FIELDS` needs
            :func:`backend.web.core.auth.may_configure` — never another
            MindFlock relaying (peer links, the gate, launch flags are this
            device's own business), and never an anonymous tailnet caller of
            a gate-off device: a synced field it wrote would be stamped as
            this device's edit and spread to every device holding the fleet
            key (``coding_cli.default_launch_args`` prefixes every new
            session there). The rest runs in a worker thread (it may call
            ``tailscale serve``)."""
            from starlette.concurrency import run_in_threadpool

            from backend.web.core import auth as web_auth

            payload = payload or {}
            if _guarded_paths(payload) and not await web_auth.may_configure(
                request.scope
            ):
                return web_auth.configure_refused()
            return await run_in_threadpool(_save_settings, payload, request.scope)

        def _save_settings(payload: dict, scope=None) -> JSONResponse:
            # Everything the ticket pipeline reads at boot (the PR-review /
            # issue-handling switches, repos, token, which device runs them…)
            # lives under github.*: snapshot its restart signature before
            # applying so `after_settings_change` can restart a live pipeline
            # when — and only when — the save moved it (debounced: a form that
            # saves on every blur restarts once).
            sig_before = (
                _settings_hooks.pipeline_signature()
                if isinstance(payload.get("github"), dict)
                else None
            )

            # Settings → Your phone's tailscale-mode switch (general.serve_mode).
            # Turning it ON is the moment a phone URL starts to exist, so it is
            # also the moment worth pushing that URL to the phone.
            def _serve_mode() -> str:
                return (
                    (settings_store.load_settings().general.serve_mode or "")
                    .strip()
                    .lower()
                )

            gen_in = payload.get("general")
            watch_serve = isinstance(gen_in, dict) and "serve_mode" in gen_in
            serve_before = _serve_mode() if watch_serve else None
            watch_gate = isinstance(gen_in, dict) and "auth_mode" in gen_in
            gate_before = _web_auth.auth_enabled() if watch_gate else None
            # Settings → Your phone's shared phone link (general.shared_link): the
            # name must be a valid Tailscale Service name, and a change takes
            # effect right here — `tailscale serve` needs no restart.
            watch_shared = isinstance(gen_in, dict) and "shared_link" in gen_in
            if watch_shared:
                raw = gen_in.get("shared_link")
                name = shared_link.normalize(raw)
                if str(raw or "").strip() and not name:
                    return JSONResponse(
                        {
                            "error": "a shared link name is one DNS label — "
                            "lowercase letters, digits and dashes"
                        },
                        status_code=400,
                    )
                payload = {**payload, "general": {**gen_in, "shared_link": name}}
            shared_before = shared_link.configured_name() if watch_shared else None
            payload = _expand_workspace_dir(payload)
            try:
                wrote = _apply_post(payload, scope)
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            except Exception as err:  # noqa: BLE001
                return JSONResponse({"error": str(err)}, status_code=400)
            _stamp_for_sync(*wrote)
            if any(p.startswith("general.workers_") for p in wrote):
                # Flock mode's words: every session already in Flock mode
                # gets them on its next prompt (core.flock_mode).
                from backend.web.core import flock_mode

                flock_mode.rewrite_all()
            if sig_before is not None and wrote:
                _settings_hooks.after_settings_change(
                    wrote, source="", pipeline_before=sig_before
                )

            view = {"settings": _masked_view()}
            # A changed name applies; the same one saved again reconciles —
            # re-serving when the live serve config no longer matches (what
            # this process remembers can be stale: the config may have been
            # cleared behind its back) or the host still isn't approved.
            if watch_shared and (shared_before or shared_link.configured_name()):
                from backend.web.core import mobile_access

                port = mobile_access._server()._server_port()
                url_before = shared_link.advertised_url()
                if shared_link.configured_name() != shared_before:
                    state = shared_link.apply(port)
                else:
                    state = shared_link.reconcile(port, nudge=True)
                view["shared_link"] = state
                if shared_link.advertised_url() != url_before:
                    # Notification taps point at the phone URL — it changed.
                    mobile_announce.refresh_url()
                    if state.get("advertised"):
                        # A new phone URL exists — the moment to push it.
                        mobile_announce.announce_soon(mobile_announce.REASON_SHARED)
            if (
                watch_serve
                and serve_before == "tailscale"
                and _serve_mode() != "tailscale"
            ) or (watch_gate and gate_before and not _web_auth.auth_enabled()):
                # Reachability or the sign-in gate went off: the phone's https
                # entry goes too, only if MindFlock made it (core.mobile_pair).
                from backend.web.core import mobile_access, mobile_pair

                https = mobile_pair.on_reachability_off(
                    mobile_access._server()._server_port()
                )
                if https is not None:
                    view["phone_https"] = https
            if (
                watch_serve
                and serve_before != "tailscale"
                and _serve_mode() == "tailscale"
            ):
                # Make reachable gives the phone https too (tailscale serve
                # for this port; core.mobile_pair), before any restart.
                from backend.web.core import mobile_access, mobile_pair

                https = mobile_pair.on_make_reachable(
                    mobile_access._server()._server_port()
                )
                if https is not None:
                    view["phone_https"] = https
                # A hand-flipped toggle is a fresh intent — it gets the full
                # retry budget back even if an earlier one was spent giving up.
                restart.reset_tailscale_attempts()
                if restart.auto_restart_for_tailscale(delay=0.5):
                    # Which bind uvicorn holds is fixed at boot, so the toggle
                    # only means something after a restart — take it here rather
                    # than leaving the user a button to press. `restarting` tells
                    # the client to wait for the server to come back instead of
                    # reporting the dropped connection as a failure.
                    view["restarting"] = True
                else:
                    # Already listening on the tailnet (or we've given up
                    # restarting): the URL is as live as it is going to get, so
                    # push it now. When a restart IS coming, the fresh process
                    # announces instead — it can say the URL works.
                    mobile_announce.announce_soon(mobile_announce.REASON_MOBILE)
            return JSONResponse(view)

        # --- account-attach validation (C5): "Test" buttons ----------------- #
        @router.post("/settings/test/shortcut")
        async def test_shortcut(body: Optional[dict] = None) -> JSONResponse:
            """Validate a Shortcut token (request-supplied or stored) against
            ``/api/v3/member``. Returns the member id so the UI can auto-fill
            ``shortcut.member_id`` — no more hunting for a raw UUID."""
            body = body or {}
            token = str(body.get("api_token", "") or "").strip()
            if token in ("", _MASK):
                token = _stored_shortcut_token()
            if not token:
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "no Shortcut token configured — paste one first",
                    }
                )
            member, error = await _fetch_shortcut_member(token)
            if member is None:
                return JSONResponse({"ok": False, "error": error})
            profile = member.get("profile") or {}
            return JSONResponse(
                {
                    "ok": True,
                    "member_id": str(member.get("id", "")),
                    "name": str(member.get("name") or profile.get("name") or ""),
                    "mention_name": str(
                        member.get("mention_name") or profile.get("mention_name") or ""
                    ),
                }
            )

        @router.post("/settings/test/local-model")
        def test_local_model(body: Optional[dict] = None) -> JSONResponse:
            """Probe a local model server and list what it serves.

            Uses the request-supplied runtime/base_url when present (so the user
            can Test before saving) and otherwise the stored config. The model
            list is what makes this more than a ping: it turns "type the exact
            tag your server uses" into picking from a dropdown.
            """
            from backend.providers import local_models

            body = body or {}
            stored = local_models.load_config()
            runtime = (
                str(body.get("runtime", "") or "").strip().lower() or stored.runtime
            )
            cfg = local_models.LocalModelConfig(
                # Probe on demand regardless of the saved on/off state — the
                # whole point is to check the server BEFORE switching it on.
                enabled=True,
                runtime=runtime if runtime in local_models.RUNTIMES else "ollama",
                base_url=str(body.get("base_url", "") or "").strip() or stored.base_url,
                model=str(body.get("model", "") or "").strip() or stored.model,
            )
            result = local_models.probe(cfg)
            return JSONResponse(
                {
                    "ok": bool(result.get("running")),
                    "runtime": cfg.runtime,
                    "base_url": result.get("base_url", ""),
                    "models": result.get("models", []),
                    "error": result.get("error", ""),
                    # Which of the installed CLIs can actually be pointed at it,
                    # so the screen can say so instead of failing at launch.
                    "supported_agents": [
                        p.name
                        for p in providers.all_providers()
                        if local_models.supported(p.name)
                    ],
                    "default_base_urls": {
                        r: local_models.default_base_url(r)
                        for r in local_models.RUNTIMES
                    },
                }
            )

        @router.get("/settings/providers/ticketing")
        def ticketing_providers() -> JSONResponse:
            """The provider catalog (id/label/blurb + credential fields) the
            Ticket Ingestion settings screen renders.

            Each entry carries the provider's ``slug_prefix`` (``sc`` for
            Shortcut): the UI seeds a new source's ``id`` from it, and that id
            IS the branch prefix, so seeding from the provider name branched
            Shortcut tickets as ``feature/shortcut-<id>/`` instead of
            ``feature/sc-<id>/``."""
            from backend.ticket_ingestion.providers import (
                PROVIDER_META,
                provider_slug_prefix,
            )

            return JSONResponse(
                {
                    "providers": [
                        {**m, "slug_prefix": provider_slug_prefix(m["id"])}
                        for m in PROVIDER_META
                    ]
                }
            )

        @router.post("/settings/test/ticketing")
        async def test_ticketing(
            request: Request, body: Optional[dict] = None
        ) -> JSONResponse:
            """Validate the active (or request-supplied) ticketing provider's
            credentials via its own ``test_connection``. Returns the resolved
            member id so the UI can auto-fill it. Never echoes a token. With
            the STORED token, owner only (:func:`_stored_secret_refused`)."""
            from backend.ticket_ingestion.providers import (
                ProviderError,
                get_provider,
            )

            body = body or {}
            if await _stored_secret_refused(request, body, "api_token"):
                return _web_auth.configure_refused()
            # ``record: true`` writes the verdict onto the stored source named
            # by ``id`` (and fills the fields Test resolves: member id, the
            # Asana workspace) — that is what "connected" is derived from, so
            # it is a configure, owner only. Without it the test is a look.
            record = bool(body.get("record"))
            if record and not await _web_auth.may_configure(request.scope):
                return _web_auth.configure_refused()
            cfg = _source_cfg_from_body(body)
            result = await _run_ticketing_test(cfg, get_provider, ProviderError)
            if record and not _body_matches_stored_source(body):
                # The body overrode a tested field, so this verdict is about
                # an unsaved configuration: stamping it onto the stored source
                # would mark that one connected without ever testing it.
                result["recorded"] = False
                result["message"] = (
                    str(result.get("message") or "") + " — save first to record it"
                )
            elif record:
                src = _record_ticketing_test(str(body.get("id", "") or ""), result)
                if src is not None:
                    result["source"] = src
            return JSONResponse(result)

        @router.post("/settings/ticketing/states")
        async def ticketing_states(
            request: Request, body: Optional[dict] = None
        ) -> JSONResponse:
            """The workflow states/statuses a ticket can be in, for the "ingest
            only when the ticket is in state X" picker. Uses the request-supplied
            or stored credentials (never echoes a token; the stored ones owner
            only — :func:`_stored_secret_refused`). Providers without
            workflow states return ``{"states": []}``."""
            from backend.ticket_ingestion.providers import (
                ProviderError,
                get_provider,
            )

            if await _stored_secret_refused(request, body, "api_token"):
                return _web_auth.configure_refused()
            cfg = _source_cfg_from_body(body or {})
            try:
                prov = get_provider(cfg)
                states = await prov.list_states()
            except ProviderError as err:
                return JSONResponse({"ok": False, "error": str(err), "states": []})
            except Exception as err:  # noqa: BLE001
                return JSONResponse(
                    {"ok": False, "error": f"{type(err).__name__}: {err}", "states": []}
                )
            return JSONResponse({"ok": True, "states": states})

        @router.post("/settings/ticketing/epic-states")
        async def ticketing_epic_states(
            request: Request, body: Optional[dict] = None
        ) -> JSONResponse:
            """The EPIC workflow's states (docs/epics.md), for the source
            card's "Epics in these states" picker — same credentials rules as
            the story states above. Providers without epics: ``{"states": []}``."""
            from backend.ticket_ingestion.providers import (
                ProviderError,
                get_provider,
            )

            if await _stored_secret_refused(request, body, "api_token"):
                return _web_auth.configure_refused()
            cfg = _source_cfg_from_body(body or {})
            try:
                prov = get_provider(cfg)
                fn = getattr(prov, "list_epic_states", None)
                states = await fn() if fn is not None else []
            except ProviderError as err:
                return JSONResponse({"ok": False, "error": str(err), "states": []})
            except Exception as err:  # noqa: BLE001
                return JSONResponse(
                    {"ok": False, "error": f"{type(err).__name__}: {err}", "states": []}
                )
            return JSONResponse({"ok": True, "states": states})

        # --- ticketing sources CRUD (multiple providers / same-provider dupes) --
        def _masked_sources() -> list:
            out = []
            for s in settings_store.load_settings().ticketing.sources:
                d = s.to_dict()
                d["api_token"] = _MASK if d.get("api_token") else ""
                out.append(d)
            return out

        @router.get("/settings/ticketing/sources")
        def get_ticketing_sources() -> JSONResponse:
            return JSONResponse({"sources": _masked_sources()})

        @router.put("/settings/ticketing/sources")
        def put_ticketing_sources(
            body: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            """Replace the whole sources list. A source whose ``api_token`` is
            absent, empty or the mask sentinel keeps its previously-stored
            token (matched by ``id``), so re-saving the form never wipes a
            secret the UI never received; an explicit ``null`` clears it. Blank
            ``provider`` entries are dropped. Every source that is new or
            changed is validated against the provider catalog
            (:func:`validate_source`): a miss is a **400** naming each field —
            ``{error, errors: {<id>: {<field>: <message>}}}`` — and nothing is
            written. ``last_test`` is never taken from the body: the stored
            verdict is carried over while the tested fields are unchanged and
            dropped otherwise (:func:`_clean_ticketing_sources`). Owner only
            (``auth.may_configure``): a source decides which tickets start
            agent sessions, and settings sync spreads it."""
            if not allowed:
                return _web_auth.configure_refused()
            incoming = (body or {}).get("sources")
            if not isinstance(incoming, list):
                return JSONResponse(
                    {"error": 'expected {"sources": [...]}'}, status_code=400
                )
            sig_before = _settings_hooks.pipeline_signature()
            try:
                clean, errors = _clean_ticketing_sources(incoming)
                if errors:
                    return JSONResponse(
                        {
                            "error": "Some sources are missing or have invalid fields",
                            "errors": errors,
                        },
                        status_code=400,
                    )
                settings_store.set_ticketing_sources(clean)
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            except Exception as err:  # noqa: BLE001
                return JSONResponse({"error": str(err)}, status_code=400)
            _stamp_for_sync("ticketing.sources")
            # The first-run checklist's "Connect your tracker" ticks from a
            # saved source whose test PASSED (see _record_ticketing_test),
            # never from the save alone: a wizard abandoned after a failing
            # Test must not read as "done".
            if any((r.get("last_test") or {}).get("ok") for r in clean):
                _setup_steps.mark("tracker")
            # A local edit reaches the running pipeline the way a synced one
            # does: restart it (debounced) when any field of any source moved.
            _settings_hooks.after_settings_change(
                ["ticketing.sources"], source="", pipeline_before=sig_before
            )
            return JSONResponse({"sources": _masked_sources()})

        # --- auth profiles CRUD (multiple identities per CLI) ---------------
        def _masked_profiles() -> list:
            from backend.providers import auth_profiles as ap

            out = []
            for p in settings_store.load_settings().auth_profiles.profiles:
                d = p.to_dict()
                _mask_profile_dict(d)
                # Read-only enrichment the Accounts screen renders: where an
                # account profile's isolated login lives, the command that logs
                # its CLI in there, and which CLIs the profile can route — what
                # the New dialog uses to steer the Agent picker so a
                # no-route combination is caught at selection time.
                try:
                    cfg = ap.get_profile(p.id)
                    if cfg is not None:
                        d["supported_agents"] = ap.supported_agents(cfg)
                        if p.kind == "account":
                            d["resolved_config_dir"] = ap.account_dir(cfg)
                            d["login_command"] = ap.login_command(cfg)
                except Exception:  # noqa: BLE001 — enrichment only
                    pass
                out.append(d)
            return out

        def _auth_profiles_view() -> dict:
            s = settings_store.load_settings().auth_profiles
            view = {
                "profiles": _masked_profiles(),
                "default_profile": s.default_profile,
                "kinds": list(settings_store.AUTH_PROFILE_KINDS),
            }
            # $MINDFLOCK_AUTH_PROFILE beats the stored default at launch time,
            # and it is read from the server process's own env — invisible to
            # this endpoint unless it is reported. Without this the screen and
            # `accounts ls` name one identity while every session runs as
            # another, and the "Make default" button appears to do nothing.
            try:
                from backend.providers import auth_profiles as _ap

                pinned = os.environ.get("MINDFLOCK_AUTH_PROFILE")
                if pinned:
                    view["default_profile"] = _ap.default_profile_id()
                    view["default_profile_env"] = pinned
                    view["default_profile_locked"] = True
            except Exception:  # noqa: BLE001 — enrichment only
                pass
            # The account a person's new session starts on, per agent with a
            # pool of two or more accounts: New preselects it, "Next with
            # room (Work)" (core.session_create.next_with_room).
            from backend.web.core import session_create as _sc

            view["next_with_room"] = _sc.next_with_room_all()
            return view

        @router.get("/settings/auth-profiles")
        def get_auth_profiles() -> JSONResponse:
            return JSONResponse(_auth_profiles_view())

        @router.get("/settings/auth-profiles/pools")
        def get_auth_pools() -> JSONResponse:
            from backend.providers import auth_profiles as _ap

            return JSONResponse({"pools": _ap.pools()})

        @router.put("/settings/auth-profiles/pools/{agent}")
        def put_auth_pool(
            agent: str,
            body: dict,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Change one agent's account pool (``auth_profiles.set_pool``):
            order, policy, kept account, left out, early %, on_limit,
            all_out. Owner only, like the profiles list."""
            if not allowed:
                return _web_auth.configure_refused()
            from backend.providers import auth_profiles as _ap

            try:
                return JSONResponse({"pool": _ap.set_pool(agent, body or {})})
            except ValueError as err:
                return JSONResponse({"error": str(err)}, status_code=400)
            except settings_store.SettingsUnreadable as err:
                return JSONResponse({"error": str(err)}, status_code=409)

        @router.put("/settings/auth-profiles")
        def put_auth_profiles(
            body: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            """Replace the whole profiles list (same contract as the ticketing
            sources CRUD: an ``api_key`` that is empty or the mask sentinel
            keeps the previously-stored key, matched by ``id``). A
            ``default_profile`` key in the body updates the app-wide default in
            the same save; account-kind profiles get their isolated config dir
            created here so a login can land in it. Owner only
            (``auth.may_configure``): a profile's env and config dir reach
            every agent launched with it."""
            if not allowed:
                return _web_auth.configure_refused()
            body = body or {}
            incoming = body.get("profiles")
            if not isinstance(incoming, list):
                return JSONResponse(
                    {"error": 'expected {"profiles": [...]}'}, status_code=400
                )
            stored_profiles = settings_store.load_settings().auth_profiles.profiles
            stored_profiles_raw = [
                {"id": getattr(p, "id", "")} for p in stored_profiles
            ]
            prev = {p.id: p.api_key for p in stored_profiles}
            prev_env = {p.id: dict(p.env or {}) for p in stored_profiles}
            clean: list = []
            seen: set = set()
            for raw in incoming:
                if not isinstance(raw, dict):
                    continue
                pid = str(raw.get("id", "") or "").strip().lower()
                if not pid:
                    continue
                if not _NAME_RE.match(pid):
                    return JSONResponse(
                        {
                            "error": "account id '%s' must be lowercase "
                            "letters/digits/-/_ (max 64)" % pid
                        },
                        status_code=400,
                    )
                if pid == "default":
                    # Reserved: "default" is the AMBIENT_ID sentinel meaning
                    # "the CLI's own login" (backend.providers.auth_profiles).
                    # A profile so named would be accepted everywhere and
                    # resolve to NO overlay — sessions silently on the ambient
                    # login while the UI shows the profile selected.
                    return JSONResponse(
                        {
                            "error": "'default' is reserved (it means the "
                            "CLI's own login) — pick another id"
                        },
                        status_code=400,
                    )
                if pid in seen:
                    return JSONResponse(
                        {"error": "duplicate account id '%s'" % pid},
                        status_code=400,
                    )
                seen.add(pid)
                kind = str(raw.get("kind", "") or "account").strip().lower()
                if kind not in settings_store.AUTH_PROFILE_KINDS:
                    return JSONResponse(
                        {
                            "error": "unknown account kind '%s' (expected one "
                            "of %s)"
                            % (kind, ", ".join(settings_store.AUTH_PROFILE_KINDS))
                        },
                        status_code=400,
                    )
                p = dict(raw)
                p["id"] = pid
                p["kind"] = kind
                key = str(p.get("api_key", "") or "").strip()
                if key in ("", _MASK):
                    p["api_key"] = prev.get(pid, "")
                # env values are masked on read (they carry credentials for
                # CLIs the typed kinds don't know), so the mask sentinel here
                # means "keep the stored value" — same rule as api_key, per
                # env KEY. A key absent from the stored env resolves to ""
                # and is dropped by the store's serializer.
                if isinstance(p.get("env"), dict):
                    kept = prev_env.get(pid, {})
                    lost = [
                        k
                        for k, v in p["env"].items()
                        if isinstance(k, str) and v == _MASK and k not in kept
                    ]
                    if lost:
                        # Same shape as the api_key rule below and for the same
                        # reason: the keep-secret map is keyed by id, so an id
                        # RENAME cannot resolve the mask. Blanking these
                        # silently is worse than a key going missing — an empty
                        # credential in the env can break the CLI's auth
                        # outright.
                        return JSONResponse(
                            {
                                "error": "account '%s': re-enter %s (renaming an "
                                "id requires re-entering its secrets)"
                                % (pid, ", ".join(sorted(lost))),
                            },
                            status_code=400,
                        )
                    p["env"] = {
                        k: (kept.get(k, "") if v == _MASK else v)
                        for k, v in p["env"].items()
                        if isinstance(k, str)
                    }
                if kind in ("api_key", "openrouter") and not p["api_key"]:
                    # The keep-secret map is keyed by id, so this is exactly
                    # what an id RENAME with the mask sentinel produces — and a
                    # keyless key-profile would later launch sessions silently
                    # on the CLI's own login. Fail loudly instead.
                    return JSONResponse(
                        {
                            "error": "account '%s' (%s) has no API key — paste "
                            "one (renaming an id requires re-entering its key)"
                            % (pid, kind)
                        },
                        status_code=400,
                    )
                clean.append(p)
            # EVERYTHING is validated before ANYTHING is written: a 400 from
            # this endpoint must mean "nothing changed", and the default has to
            # be checked against the INCOMING list — validating after the list
            # replacement half-applied the request (and the dangling-default
            # cleanup could silently clear the app default on the way).
            default = str(body.get("default_profile", "") or "").strip()
            if "default_profile" in body and default and default not in seen:
                return JSONResponse(
                    {
                        "error": "unknown account '%s' — it is not in the "
                        "profiles list being saved" % default
                    },
                    status_code=400,
                )
            # Removing a profile that sessions are PINNED to is an identity
            # change for each of them: the overlay resolves to nothing and they
            # come back on the CLI's own login — the one thing this feature is
            # not allowed to do quietly. Name them and refuse; `force: true`
            # (the UI's "remove anyway") proceeds, because a user who has read
            # the list is entitled to.
            gone = {
                (p.get("id") or "")
                for p in stored_profiles_raw
                if (p.get("id") or "") and (p.get("id") or "") not in seen
            }
            if gone and not bool(body.get("force")):
                pinned = _sessions_pinned_to(gone)
                if pinned:
                    return JSONResponse(
                        {
                            "error": "still in use by %s — swap %s off it first "
                            "(the pane's @account chip), or resend with "
                            "force to run %s on the CLI's own login"
                            % (
                                ", ".join("'%s'" % t for t in pinned[:5])
                                + (
                                    " and %d more" % (len(pinned) - 5)
                                    if len(pinned) > 5
                                    else ""
                                ),
                                "them" if len(pinned) > 1 else "it",
                                "them" if len(pinned) > 1 else "it",
                            ),
                            "in_use": pinned,
                        },
                        status_code=409,
                    )
            try:
                settings_store.set_auth_profiles(clean)
                if "default_profile" in body:
                    settings_store.update_settings(
                        auth_profiles={"default_profile": default}
                    )
            except settings_store.SettingsUnreadable:
                return _unreadable_response()
            except Exception as err:  # noqa: BLE001
                return JSONResponse({"error": str(err)}, status_code=400)
            # Create each account profile's isolated dir now (0700, like the
            # settings dir) so the login flow has somewhere to land.
            try:
                from backend.providers import auth_profiles as ap

                for cfg in ap.load_profiles():
                    if cfg.kind == "account" and ap.login_env(cfg):
                        os.makedirs(ap.account_dir(cfg), mode=0o700, exist_ok=True)
            except Exception:  # noqa: BLE001 — the dir is created again at login
                pass
            return JSONResponse(_auth_profiles_view())

        @router.post("/settings/test/openrouter")
        def test_openrouter(
            body: Optional[dict] = None,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Validate an OpenRouter key (request-supplied, or the one stored
            on ``profile_id`` — owner only, see :func:`_stored_secret_refused`)
            and report its spend + the models it can reach — the
            account-level usage story for key profiles, and the source for
            the model-picker dropdown. Never echoes the key."""
            from backend.providers import auth_profiles as ap

            body = body or {}
            key = str(body.get("api_key", "") or "").strip()
            base_url = str(body.get("base_url", "") or "").strip()
            if key in ("", _MASK) and not allowed:
                return _web_auth.configure_refused()
            if key in ("", _MASK):
                pid = str(body.get("profile_id", "") or "").strip()
                for p in settings_store.load_settings().auth_profiles.profiles:
                    if p.id == pid:
                        key = p.api_key
                        base_url = base_url or p.base_url
                        break
                else:
                    key = ""
            if not key:
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "no OpenRouter key configured — paste one first",
                    }
                )
            return JSONResponse(ap.probe_openrouter(key, base_url))

        @router.post("/settings/test/github")
        async def test_github() -> JSONResponse:
            """The Connect GitHub dialog's **Test**: a real ``GET /user`` with
            the token the one chain resolves (settings → env → gh CLI →
            config.toml), plus one repo-access check against the first
            configured repo. Also reports the gh CLI (optional). Never the
            token. ``ok`` is the whole verdict; ``token_source`` /
            ``gh_installed`` / ``gh_authenticated`` / ``detail`` keep the
            shape older callers render."""
            from backend.web.core import github_auth as web_auth

            out = await asyncio.to_thread(web_auth.test_connection)
            gh_installed, gh_authenticated, gh_detail = await asyncio.to_thread(
                _gh_cli_status
            )
            out["gh_installed"] = gh_installed
            out["gh_authenticated"] = gh_authenticated
            out["gh_detail"] = gh_detail
            # Connections' GitHub row reads the last verdict (lazy: that
            # module imports this one).
            from . import connections as _connections

            _connections.note_github_test(out)
            return JSONResponse(out)

        @router.post("/settings/test/github-repo")
        async def test_github_repo(body: Optional[dict] = None) -> JSONResponse:
            """Can the resolved GitHub token actually see ``owner/name``?

            The per-repo twin of ``/settings/test/github``: that one answers
            "is there a credential", this one answers "does it reach THIS
            repo" — which is the failure people actually hit (a typo'd slug, a
            private repo the PAT has no scope for). Each repo card in the Work
            surface has its own Test button for exactly this, mirroring the
            per-source Test on a ticketing card.
            """
            repo = str((body or {}).get("repo", "") or "").strip()
            if not re.match(r"^[^\s/]+/[^\s/]+$", repo):
                return JSONResponse({"ok": False, "error": "repo must be owner/name"})
            from backend.ticket_ingestion import github_auth
            from backend.web.core import github_pr

            # Resolve afresh: a memoized token from before the user pasted a
            # new one would make this button answer about the wrong credential.
            # The same config (config.toml rung included) the PR buttons use.
            github_auth.invalidate()
            try:
                token = (
                    await github_auth.resolve_token(github_pr._github_config())
                ).strip()
            except github_auth.GithubAuthError:
                # One sentence naming where the credential lives.
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "no GitHub token available — connect GitHub "
                        "under Settings → Connections → GitHub → Connect, or "
                        "sign in with the gh CLI",
                    }
                )
            except Exception as err:  # noqa: BLE001 — never 500 a probe
                return JSONResponse({"ok": False, "error": str(err)})
            import aiohttp

            url = "https://api.github.com/repos/{}".format(repo)
            headers = {
                "Authorization": "Bearer {}".format(token),
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
            try:
                timeout = aiohttp.ClientTimeout(total=15)
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.get(url, headers=headers) as resp:
                        status = resp.status
                        data = await resp.json(content_type=None)
            except Exception as err:  # noqa: BLE001 — offline / DNS / TLS
                return JSONResponse(
                    {"ok": False, "error": "could not reach api.github.com: %s" % err}
                )
            if status == 404:
                # 404 is also what GitHub returns for a private repo the token
                # can't see, so the message has to cover both readings.
                return JSONResponse(
                    {
                        "ok": False,
                        "error": "no such repo, or this token cannot see it "
                        "(private repos need the repo scope)",
                    }
                )
            if status != 200 or not isinstance(data, dict):
                msg = ""
                if isinstance(data, dict):
                    msg = str(data.get("message") or "").strip()
                return JSONResponse(
                    {"ok": False, "error": msg or "GitHub returned HTTP %d" % status}
                )
            perms = data.get("permissions") or {}
            return JSONResponse(
                {
                    "ok": True,
                    "name": data.get("full_name") or repo,
                    "private": bool(data.get("private")),
                    "default_branch": data.get("default_branch") or "",
                    # Reviewing pushes nothing, but issue handling needs to push
                    # a branch — so "read-only" is worth saying out loud.
                    "can_push": bool(perms.get("push")),
                }
            )

        @router.post("/settings/test/agent")
        def test_agent(body: Optional[dict] = None) -> JSONResponse:
            """Probe an agent CLI: binary resolvable + best-effort login
            evidence. ``{"provider": name}`` picks one; the default otherwise
            (Settings → Agent CLI's picker). The rows keep their ``agent-cli``
            / ``agent-auth`` ids so the Sign in button reads them as usual."""
            name = str((body or {}).get("provider") or "").strip().lower()
            cli = doctor.check_agent_cli_for(name)
            auth = doctor.check_agent_auth_for(name)
            ok = cli.status == "ok" and auth.status in ("ok", "info")
            return JSONResponse(
                {"ok": ok, "cli": cli.to_dict(), "auth": auth.to_dict()}
            )

        @router.get("/providers/manage")
        def list_providers_manage() -> JSONResponse:
            out = [
                _provider_view(p)
                for p in providers.all_providers()
                if p.name != "generic"  # the catch-all fallback isn't a real choice
            ]
            return JSONResponse({"providers": out})

        @router.get("/providers/status")
        def providers_status() -> JSONResponse:
            """Per-provider connection status (installed / logged-in / how to
            install + log in) for the Settings → Providers panel."""
            default_name = _default_provider_name()
            out = [
                _provider_status(p, default_name)
                for p in providers.all_providers()
                if p.name != "generic"  # the catch-all fallback isn't a choice
            ]
            return JSONResponse(
                {
                    "providers": out,
                    "default": default_name,
                    # Custom TOMLs that didn't load — a red row each, instead
                    # of a provider that silently isn't there.
                    "errors": provider_config.load_errors(),
                    # Where custom-agent TOMLs live on THIS server (env
                    # overrides honoured), ``~``-shortened: the screen's
                    # "edit the TOML" note names the real folder.
                    "providers_dir": _providers_dir_shown(),
                }
            )

        @router.put("/providers/{name}/binary-path")
        def set_provider_binary_path(
            name: str, body: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            """Set (or, with an empty ``path``, clear) THIS device's binary path
            for provider ``name`` — ``coding_cli.binary_paths[name]``, the
            override the launcher honours for built-ins and custom CLIs alike.
            Device-local: settings sync never carries it (``settings_sync.LOCAL``),
            because a path is about this machine. Owner only: it is a command
            line sessions run. A path that isn't an executable file is saved
            with a ``warning`` (the CLI may be installed next), not refused.
            An env override (``MINDFLOCK_PROVIDER_BIN_<NAME>``) still wins; the
            answer names it so the edit's silence is explained."""
            if not allowed:
                return _web_auth.configure_refused()
            name = (name or "").strip().lower()
            p = providers.get(name)
            if p is None or p.name != name or name == "generic":
                return JSONResponse(
                    {"error": f"unknown provider '{name}'"}, status_code=404
                )
            path = str((body or {}).get("path", "") or "").strip()
            paths = dict(settings_store.load_settings().coding_cli.binary_paths)
            if path:
                paths[name] = path
            else:
                paths.pop(name, None)
            # An empty map clears the field outright (update_settings pops "").
            settings_store.update_settings(coding_cli={"binary_paths": paths or ""})
            env_var, _env_val = provider_config.env_binary_override(name)
            warning = _binary_warning(path, True) if path else ""
            if env_var:
                warning = (
                    f"{env_var} is set in the server's environment and wins over "
                    f"this path. " + warning
                ).strip()
            return JSONResponse(
                {
                    "ok": True,
                    "binary_path": path,
                    "warning": warning,
                    "status": _provider_status(p, _default_provider_name()),
                }
            )

        @router.websocket("/providers/{name}/login-terminal")
        async def provider_login_terminal(
            ws: WebSocket, name: str, profile: str = ""
        ) -> None:
            """Open a browser terminal running provider ``name``'s login flow so
            the user authenticates the CLI through the CLI itself. With
            ``?profile=<id>`` the login runs under that auth profile's isolated
            config dir, so a second (work) account signs in without touching
            the first. Setup's and the doctor's "Sign in to <agent>" open it
            too. Works without tmux (a plain PTY).

            Only for the person at this device (:func:`privileged`): a sign-in
            lands credentials HERE, so an anonymous caller of an exposed
            gate-off server, or a relaying MindFlock, must not drive one."""
            from backend.web.core import auth, provider_login, pty_run

            await ws.accept()
            if not await auth.privileged(ws.scope):
                await ws.send_text(
                    json.dumps(
                        {
                            "type": "error",
                            "message": "signing in is only allowed from this "
                            "computer or a signed-in device",
                        }
                    )
                )
                await ws.close(code=4403)
                return
            session, err = await asyncio.to_thread(
                provider_login.ensure_login_session, name, profile
            )
            if err is not None:
                await ws.send_text(json.dumps({"type": "error", "message": err}))
                await ws.close(code=4500)
                return
            await pty_run.serve(ws, session)

        @router.post("/providers/{name}/login-close")
        def provider_login_close(
            name: str,
            profile: str = "",
            discard: bool = False,
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """Tear down a provider's login terminal (called when the UI closes
            the modal), so a completed login doesn't leave a stray tmux session.
            Owner only, like the terminal itself: a stranger mustn't kill a
            sign-in in progress. ``discard=1`` (Add an account, left before it
            finished) also removes the new account and its folder when it is
            not signed in or is the same account as another login
            (``profile_home.discard_new_account``; refused with a reason
            otherwise)."""
            from backend.web.core import provider_login

            if not allowed:
                return _web_auth.configure_refused()

            provider_login.kill_login_session(name, profile)
            if discard and profile:
                from backend.providers import profile_home

                try:
                    res = profile_home.discard_new_account(profile)
                except settings_store.SettingsUnreadable:
                    return _unreadable_response()
                return JSONResponse({"ok": True, **res})
            return JSONResponse({"ok": True})

        @router.get("/providers/{name}/login-link")
        def provider_login_link(
            name: str,
            profile: str = "",
            allowed: bool = Depends(_web_auth.configure_allowed),
        ) -> JSONResponse:
            """The sign-in link the login terminal printed (``{"url"}``, ""
            until it shows one), for "Copy sign-in link". Owner only, like the
            terminal; never logged."""
            from backend.web.core import provider_login

            if not allowed:
                return _web_auth.configure_refused()
            url = provider_login.login_link(name, profile)
            return JSONResponse({"url": url})

        @router.post("/providers")
        def create_provider(
            body: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            # A custom agent is a command line MindFlock runs, and settings
            # sync spreads it: owner only (auth.may_configure). So are its
            # edit and delete below.
            if not allowed:
                return _web_auth.configure_refused()
            body = body or {}
            name = str(body.get("name", "")).strip().lower()
            if not _NAME_RE.match(name):
                return JSONResponse(
                    {"error": "name must be lowercase letters/digits/-/_ (max 64)"},
                    status_code=400,
                )
            if name in providers.BUILTIN_NAMES:
                return JSONResponse(
                    {"error": f"'{name}' is a built-in provider; pick another name"},
                    status_code=400,
                )
            err = _provider_body_error(body)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            d = self._providers_dir()
            d.mkdir(parents=True, exist_ok=True)
            target = d / f"{name}.toml"
            if target.exists():
                return JSONResponse(
                    {"error": f"provider '{name}' already exists"}, status_code=409
                )
            body["name"] = name
            target.write_text(_provider_toml(body), encoding="utf-8")
            providers.rebuild_registry()
            _stamp_for_sync("store:providers")  # custom providers sync across devices
            p = providers.get(name)
            return JSONResponse(
                {
                    "provider": _provider_view(p) if p else None,
                    # Saved, but it may not be launchable — say so now rather than
                    # letting the pane die with "command not found" later.
                    "warning": _provider_launch_warning(body),
                }
            )

        @router.put("/providers/{name}")
        def update_provider(
            name: str, body: dict, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            if not allowed:
                return _web_auth.configure_refused()
            name = (name or "").strip().lower()
            if _locked_builtin(name):
                return JSONResponse(
                    {"error": f"'{name}' is built-in and cannot be edited"},
                    status_code=400,
                )
            d = self._providers_dir()
            d.mkdir(parents=True, exist_ok=True)
            target = d / f"{name}.toml"
            body = dict(body or {})
            body["name"] = name
            err = _provider_body_error(body)
            if err:
                return JSONResponse({"error": err}, status_code=400)
            if target.exists():
                # Patch the user's file: only the keys the form sent change.
                # Re-rendering from the form used to drop every key it didn't
                # know (prompt_arg, oneshot_args, effort, [usage], [activity],
                # [connect], [peer]) — and sync then spread the loss.
                import tomllib

                text = target.read_text(encoding="utf-8")
                try:
                    tomllib.loads(text)
                except Exception as exc:  # noqa: BLE001 — report, don't guess
                    return JSONResponse(
                        {
                            "error": f"{target.name} does not parse ({exc}) — fix "
                            "the file by hand before editing it here"
                        },
                        status_code=409,
                    )
                text = provider_config.patch_toml_tables(text, _provider_updates(body))
            else:
                text = _provider_toml(body)
            target.write_text(text, encoding="utf-8")
            providers.rebuild_registry()
            _stamp_for_sync("store:providers")
            p = providers.get(name)
            # The launch warning reads the SAVED provider, not just the body:
            # a patched file keeps a command the form never sent.
            view = _provider_view(p) if p else None
            probe = dict(body)
            if view:
                probe.setdefault("command", view.get("command", ""))
                probe.setdefault("binary_path", view.get("binary_path", ""))
            return JSONResponse(
                {
                    "provider": view,
                    "warning": _provider_launch_warning(probe),
                }
            )

        @router.delete("/providers/{name}")
        def delete_provider(
            name: str, allowed: bool = Depends(_web_auth.configure_allowed)
        ) -> JSONResponse:
            if not allowed:
                return _web_auth.configure_refused()
            name = (name or "").strip().lower()
            if _locked_builtin(name):
                return JSONResponse(
                    {"error": f"'{name}' is built-in and cannot be deleted"},
                    status_code=400,
                )
            target = self._providers_dir() / f"{name}.toml"
            existed = target.exists()
            if existed:
                try:
                    target.unlink()
                except OSError as err:
                    return JSONResponse({"error": str(err)}, status_code=500)
            providers.rebuild_registry()
            _stamp_for_sync("store:providers")
            return JSONResponse({"deleted": existed})

        return router

    @property
    def router(self) -> APIRouter:
        return self._router

    # --- frontend --------------------------------------------------------- #
    def frontend(self):
        return [
            FrontendDescriptor(
                id="settings",
                label="Settings",
                where="settings",
                module=None,  # rendered inline (index.html #settings-dialog)
                api_base="/api/settings",
                order=5,
                # The SPA renders the settings UI inline (index.html #settings-dialog)
                # rather than via the generic slot renderer.
                builtin_ui=True,
            )
        ]
