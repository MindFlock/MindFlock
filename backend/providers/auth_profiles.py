"""Run a session's agent CLI under a chosen authentication identity.

Why this exists: one machine, several identities — a personal Claude
subscription next to a work one, an OpenRouter key next to both — and switching
between them meant logging the CLI out and back in. An **auth profile** names
one identity; a session (or the whole app, via the default profile) picks which
one its CLI runs as, and switching is a relaunch instead of a re-login.

The design copies :mod:`backend.providers.local_models` deliberately: a thin
**overlay**, not a new provider. :func:`overlay_for` maps
``(provider, AuthProfileConfig)`` to ``(env, launch_args)`` that every launch
path applies, and ``({}, ())`` must always mean "behave exactly as before" —
that contract is what keeps the golden-tested launch scripts byte-identical
when no profile is in play.

Three kinds of profile (see ``AUTH_PROFILE_KINDS`` in
:mod:`backend.config.settings`):

* ``account`` — a second login of the CLI itself, isolated in its own config
  dir. claude: ``CLAUDE_CONFIG_DIR`` (Claude Code ≥ 2.1.144 scopes its macOS
  Keychain entry per config dir, and ``/login`` writes into the dir the env var
  names, so two subscriptions stay cleanly apart); codex: ``CODEX_HOME``.
* ``api_key`` — a vendor API key injected for the session's CLI (claude:
  ``ANTHROPIC_API_KEY``; codex/aider/goose: ``OPENAI_API_KEY``).
* ``openrouter`` — route the CLI through OpenRouter under its own key. claude
  speaks OpenRouter's Anthropic-compatible endpoint (``ANTHROPIC_BASE_URL`` +
  ``ANTHROPIC_AUTH_TOKEN``); codex uses its OpenAI-compatible path; aider and
  goose have native OpenRouter support (``OPENROUTER_API_KEY`` + the
  ``openrouter/<model>`` spelling).

A combination without a verified route is reported via
:func:`unsupported_note` rather than launched with invented env — unless the
profile carries explicit ``env`` overrides, which apply to any CLI (the escape
hatch for user-defined providers).

Profile **env** is deliberately never baked into the provisioned launcher
script: it rides on the tmux environment (first start) or an ``export``
preamble (relaunch), so hot-swapping a session's profile only needs an agent
restart, not a rewritten workspace.
"""

from __future__ import annotations

import json
import os
import shlex
import urllib.error
import urllib.request
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Tuple

__all__ = [
    "AMBIENT_ID",
    "OPENROUTER_BASE_URL",
    "AuthProfileConfig",
    "load_profiles",
    "load_profiles_checked",
    "get_profile",
    "default_profile_id",
    "effective_profile_id",
    "overlay_for",
    "launch_overlay",
    "supported_agents",
    "account_dir",
    "login_env",
    "login_command",
    "unsupported_note",
    "claude_account_roots",
    "claude_account_root_map",
    "codex_account_root_map",
    "POOL_AGENTS",
    "AMBIENT_LABEL",
    "pool_members",
    "pool",
    "pools",
    "set_pool",
    "stamp_new_pools",
    "probe_openrouter",
]

#: The per-session id meaning "explicitly NO profile" — the CLI's own ambient
#: login — even when a global default profile is set. A session with an empty
#: profile id inherits the global default instead.
AMBIENT_ID = "default"

#: OpenRouter's documented API base (also its Anthropic-compatible endpoint).
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"

#: CLIs with a verified OpenRouter route (see the module docstring).
_OPENROUTER_SUPPORTED = ("claude", "codex", "aider", "goose")

#: ``account``-kind isolation env var per CLI. A CLI absent here has no known
#: way to point it at an alternate config dir, so the kind is unsupported for it.
_ACCOUNT_DIR_ENV = {
    "claude": "CLAUDE_CONFIG_DIR",
    "codex": "CODEX_HOME",
}

#: ``api_key``-kind env var per CLI.
_API_KEY_ENV = {
    "claude": "ANTHROPIC_API_KEY",
    "codex": "OPENAI_API_KEY",
    "aider": "OPENAI_API_KEY",
    "goose": "OPENAI_API_KEY",
}

#: Seconds to wait on an OpenRouter probe — it backs a settings screen "Test"
#: button, which must render a failure instead of hanging.
_PROBE_TIMEOUT = 6.0


@dataclass(frozen=True)
class AuthProfileConfig:
    """One auth profile, decoupled from the settings store (same reason
    :class:`~backend.providers.local_models.LocalModelConfig` exists: the
    launch paths read this on every start and a settings quirk must never
    break a launch)."""

    id: str = ""
    label: str = ""
    kind: str = "account"
    provider: str = ""
    config_dir: str = ""
    api_key: str = ""
    base_url: str = ""
    model: str = ""
    env: Dict[str, str] = field(default_factory=dict)

    def display_label(self) -> str:
        return self.label or self.id

    def resolved_provider(self) -> str:
        """The CLI this profile targets. Blank on ``account``/``api_key``
        means claude (the dominant use); blank on ``openrouter`` means "any
        CLI with an OpenRouter route"."""
        name = (self.provider or "").strip().lower()
        if name:
            return name
        return "" if self.kind == "openrouter" else "claude"


def _settings_profiles():
    """The raw settings group, or None. Best-effort by design — read on every
    launch, so a missing/corrupt store must degrade to "no profiles"."""
    try:
        from backend.config import settings as _settings

        return _settings.load_settings().auth_profiles
    except Exception:  # noqa: BLE001 — never break a launch over settings
        return None


def _from_settings(p) -> AuthProfileConfig:
    return AuthProfileConfig(
        id=p.id,
        label=p.label,
        kind=p.kind,
        provider=p.provider,
        config_dir=p.config_dir,
        api_key=p.api_key,
        base_url=p.base_url,
        model=p.model,
        env=dict(p.env or {}),
    )


def load_profiles() -> List[AuthProfileConfig]:
    """Every configured profile, or ``[]``. Never raises."""
    group = _settings_profiles()
    if group is None:
        return []
    return [_from_settings(p) for p in group.profiles if p.id]


def load_profiles_checked() -> Optional[List[AuthProfileConfig]]:
    """Every configured profile, ``[]`` when there are none, or None when
    ``settings.json`` exists but cannot be read (:func:`load_profiles` reads
    that as ``[]``). For a caller that must not take "could not read" for
    "no accounts". Never raises."""
    profiles = load_profiles()
    if profiles:
        return profiles
    try:
        from backend.config import settings as _settings

        group = _settings.load_settings_strict().auth_profiles
    except Exception:  # noqa: BLE001 — unreadable: the caller cannot tell
        return None
    return [_from_settings(p) for p in group.profiles if p.id]


def get_profile(profile_id: str) -> Optional[AuthProfileConfig]:
    """The profile with ``profile_id``, or None."""
    if not profile_id or profile_id == AMBIENT_ID:
        return None
    for p in load_profiles():
        if p.id == profile_id:
            return p
    return None


def default_profile_id() -> str:
    """The app-wide default profile id: ``$MINDFLOCK_AUTH_PROFILE`` →
    settings ``auth_profiles.default_profile`` → ``""`` (no profile)."""
    env = os.environ.get("MINDFLOCK_AUTH_PROFILE")
    if env is not None and env != "":
        return "" if env == AMBIENT_ID else env
    group = _settings_profiles()
    if group is None:
        return ""
    return group.default_profile or ""


def effective_profile_id(session_profile_id: str) -> str:
    """Resolve a session's stored profile id to the one that applies.

    Same tri-state as per-session launch args: ``""`` = not specified →
    inherit the global default; :data:`AMBIENT_ID` = explicitly none (the
    CLI's own ambient login); anything else = pinned to that profile.
    """
    pid = (session_profile_id or "").strip()
    if pid == AMBIENT_ID:
        return ""
    if pid:
        return pid
    return default_profile_id()


def account_dir(profile: AuthProfileConfig) -> str:
    """The isolated config dir an ``account`` profile lives in.

    An explicit ``config_dir`` wins (``~`` expanded); otherwise
    ``~/.mindflock/accounts/<id>`` — under the app's own config dir so an
    uninstall ``--purge`` sweeps it with everything else.
    """
    if profile.config_dir:
        return os.path.expanduser(profile.config_dir)
    try:
        from backend.config.config import GetConfigDir

        base = GetConfigDir()
    except Exception:  # noqa: BLE001
        base = os.path.join(os.path.expanduser("~"), ".mindflock")
    return os.path.join(base, "accounts", profile.id)


def _openai_compatible_env(base_url: str, api_key: str) -> Dict[str, str]:
    """Env for a CLI's OpenAI-compatible path (both spellings of the base URL,
    matching :func:`local_models._openai_compatible_env`)."""
    return {
        "OPENAI_API_BASE": base_url,
        "OPENAI_BASE_URL": base_url,
        "OPENAI_API_KEY": api_key,
    }


def _typed_overlay(
    name: str, p: AuthProfileConfig
) -> Optional[Tuple[Dict[str, str], Tuple[str, ...]]]:
    """The kind-specific ``(env, launch_args)`` for CLI ``name``, or None when
    this profile has no verified route for it (the caller then falls back to
    the profile's raw ``env`` overrides, if any)."""
    target = p.resolved_provider()
    model = (p.model or "").strip()

    if p.kind == "account":
        var = _ACCOUNT_DIR_ENV.get(name)
        if name != target or not var:
            return None
        env = {var: account_dir(p)}
        if name == "claude" and model:
            env["ANTHROPIC_MODEL"] = model
        return env, ()

    if p.kind == "api_key":
        var = _API_KEY_ENV.get(name)
        if name != target or not var or not p.api_key:
            return None
        env = {var: p.api_key}
        if name == "claude":
            if model:
                env["ANTHROPIC_MODEL"] = model
            return env, ()
        if name == "codex":
            return env, (("-m", model) if model else ())
        if name == "aider":
            return env, (("--model", model) if model else ())
        if name == "goose":
            env["GOOSE_PROVIDER"] = "openai"
            if model:
                env["GOOSE_MODEL"] = model
            return env, ()
        return None

    if p.kind == "openrouter":
        if not p.api_key or name not in _OPENROUTER_SUPPORTED:
            return None
        if target and name != target:
            return None
        base = (p.base_url or "").strip() or OPENROUTER_BASE_URL
        if name == "claude":
            # OpenRouter's Anthropic-compatible endpoint, per its own Claude
            # Code cookbook. The SDK appends /v1/… itself, so the base must
            # NOT carry the OpenAI-style /v1 suffix (…/api/v1/v1/messages
            # 404s — verified) — strip it from the stored base, which the
            # OpenAI-compatible routes below and the /key probe do need.
            # AUTH_TOKEN (a Bearer credential) is the gateway credential;
            # ANTHROPIC_API_KEY is pinned EMPTY per the cookbook so an
            # ambient key can't fight the gateway auth. Gateway model
            # discovery makes the CLI's own /model menu fetch a curated
            # picker from the gateway (refreshed at startup — which every
            # (re)launch and profile swap is). NOTE: a pinned ANTHROPIC_MODEL
            # bypasses that picker, per Claude Code's own precedence.
            anth_base = base.rstrip("/")
            if anth_base.endswith("/v1"):
                anth_base = anth_base[: -len("/v1")]
            env = {
                "ANTHROPIC_BASE_URL": anth_base,
                "ANTHROPIC_AUTH_TOKEN": p.api_key,
                "ANTHROPIC_API_KEY": "",
                "CLAUDE_CODE_ENABLE_GATEWAY_MODEL_DISCOVERY": "1",
            }
            if model:
                env["ANTHROPIC_MODEL"] = model
            return env, ()
        if name == "codex":
            return (
                _openai_compatible_env(base, p.api_key),
                ("-m", model) if model else (),
            )
        if name == "aider":
            return (
                {"OPENROUTER_API_KEY": p.api_key},
                ("--model", f"openrouter/{model}") if model else (),
            )
        if name == "goose":
            env = {"GOOSE_PROVIDER": "openrouter", "OPENROUTER_API_KEY": p.api_key}
            if model:
                env["GOOSE_MODEL"] = model
            return env, ()

    return None


def overlay_for(
    provider_name: str, profile: Optional[AuthProfileConfig]
) -> Tuple[Dict[str, str], Tuple[str, ...]]:
    """``(env, launch_args)`` that run ``provider_name`` as ``profile``.

    Returns ``({}, ())`` when there is no profile or no route — callers apply
    the result unconditionally, so "no overlay" must mean "behave exactly as
    before". The profile's raw ``env`` overrides are merged last (and are the
    only thing applied to a CLI without a typed route, so an env-only profile
    works for any user-defined provider).
    """
    if profile is None:
        return {}, ()
    name = (provider_name or "").strip().lower()
    typed = _typed_overlay(name, profile)
    env, args = typed if typed is not None else ({}, ())
    if profile.env:
        env = {**env, **{k: str(v) for k, v in profile.env.items() if k}}
    if not env and not args:
        return {}, ()
    return env, tuple(args)


#: Env var naming the auth profile a session is running as. Read by the
#: activity hook (which runs inside the session) so per-account thread memories
#: are filed correctly; never set for a session on the ambient login.
PROFILE_ID_ENV = "MINDFLOCK_PROFILE_ID"

#: The tmux session option that records which account a session's agent
#: process was LAUNCHED as: ``id:<profile id>``, ``id:`` for the ambient
#: login. Every launch site sets it right after it creates the tmux session
#: (:func:`launch_record`), and every relaunch makes a new tmux session, so
#: the record lives and dies with that one agent process (it survives a
#: server restart; it is never re-derived from today's settings). A session
#: without it was started before it existed, or by something else: unknown.
LAUNCH_RECORD_OPTION = "@mindflock-profile"


def launch_record(env: Optional[Dict[str, str]]) -> Tuple[str, str]:
    """``(option, value)`` to set on the tmux session of an agent launched
    with ``env`` (the env its process really got)."""
    return LAUNCH_RECORD_OPTION, "id:" + str((env or {}).get(PROFILE_ID_ENV) or "")


def launched_as(value: str) -> Optional[str]:
    """The profile id a :func:`launch_record` value names (``""`` = the
    ambient login), or None when ``value`` is not one (no record)."""
    value = (value or "").strip()
    return value[3:] if value.startswith("id:") else None


#: How each CLI takes a model when NO auth profile applies — the same routes
#: the api-key profile uses below, so a model reads the same either way.
#: A CLI missing here has no known model route: :func:`model_route` says so,
#: and callers warn instead of silently dropping the model.
_BARE_MODEL_ROUTE = {
    "claude": ("env", "ANTHROPIC_MODEL"),
    "codex": ("flag", "-m"),
    "aider": ("flag", "--model"),
    "goose": ("env", "GOOSE_MODEL"),
    "opencode": ("flag", "--model"),
}


def _cli_name(program: str) -> str:
    try:
        from . import resolve

        return resolve(program).name
    except Exception:  # noqa: BLE001
        return (program or "").strip().split()[0] if (program or "").strip() else ""


def model_route(program: str) -> bool:
    """Whether a per-session model can reach ``program`` without a profile."""
    return _cli_name(program) in _BARE_MODEL_ROUTE


def default_account_names_model(program: str) -> bool:
    """Whether a session started with NO account pick (``profile_id`` absent —
    the phone's create) runs as a key / OpenRouter account that routes
    ``program``. Such an account names its own models (its pin, a gateway's
    catalog), so a CLI family name like ``opus`` is not one it knows: the
    phone's Model picker offers nothing then (``GET /api/providers``). A
    login-dir ``account`` profile still takes the family name. Never raises."""
    try:
        profile = get_profile(effective_profile_id(""))
        if profile is None or profile.kind == "account":
            return False
        return _typed_overlay(_cli_name(program).lower(), profile) is not None
    except Exception:  # noqa: BLE001 — a broken settings file: offer the picker
        return False


def _bare_model_overlay(
    name: str, model: str
) -> Tuple[Dict[str, str], Tuple[str, ...]]:
    route = _BARE_MODEL_ROUTE.get(name)
    if not route or not model:
        return {}, ()
    kind, key = route
    if kind == "env":
        return {key: model}, ()
    return {}, (key, model)


def launch_overlay(
    program: str, profile_id: str = "", model: str = ""
) -> Tuple[Dict[str, str], Tuple[str, ...]]:
    """``(env, launch_args)`` for ``program`` under the profile a session with
    ``profile_id`` resolves to (see :func:`effective_profile_id`).

    ``model`` is a per-session override of the profile's own model pin (the
    New dialog's Model picker) — blank keeps the profile's pin, which blank in
    turn means the CLI's own default.

    The single entry point the launch paths call. ``({}, ())`` when no profile
    applies.
    """
    effective = effective_profile_id(profile_id)
    profile = get_profile(effective)
    if profile is None:
        # No account: a per-session model (the New dialog's Model, an MCP
        # spawn_session `model`) still has to reach the CLI. It used to be
        # dropped here, so every "model" spawn ran on the CLI's default.
        return _bare_model_overlay(_cli_name(program), (model or "").strip())
    if (model or "").strip():
        profile = replace(profile, model=model.strip())
    try:
        from . import resolve

        name = resolve(program).name
    except Exception:  # noqa: BLE001
        name = (program or "").strip()
    env, args = overlay_for(name, profile)
    if not env and not args:
        # No route for this CLI: the session runs on the ambient login, so it
        # must look exactly like an unprofiled one — including to the activity
        # hooks below.
        return {}, ()
    if profile.kind == "account" and _ACCOUNT_DIR_ENV.get(name) in env:
        # A second account should feel like the first: link/merge the real
        # home's skills, agents, settings … into the account dir before the
        # CLI reads it (a profile made before provisioning existed gets it
        # here, the first time it is used). Cheap when nothing moved; never
        # raises; never touches the login.
        from . import profile_home

        profile_home.ensure(profile)
    # Tell the session which identity it is running as. MindFlock's own
    # variable, not any CLI's: the activity hook fires *inside* this session and
    # reads it to file the conversation id under the right account, so a later
    # swap back can restore the thread instead of starting over
    # (:mod:`backend.providers.thread_markers`). Never set when no profile
    # applies, so the no-profile launch stays byte-identical.
    return {**env, PROFILE_ID_ENV: effective}, args


def supported_agents(profile: AuthProfileConfig) -> List[str]:
    """The CLIs this profile has a verified (typed) route for — what the New
    dialog uses to steer the Agent picker when an account is chosen, so a
    combination that would silently fall back to the CLI's own login is caught
    at selection time instead of at launch. A profile with raw ``env``
    overrides applies to every CLI regardless; callers check ``profile.env``
    for that case."""
    known = sorted(
        set(_ACCOUNT_DIR_ENV) | set(_API_KEY_ENV) | set(_OPENROUTER_SUPPORTED)
    )
    return [n for n in known if _typed_overlay(n, profile) is not None]


def login_env(profile: AuthProfileConfig) -> Dict[str, str]:
    """Env the profile's CLI needs while *logging in*, so the credential lands
    in this profile's isolated store rather than the ambient one. Empty for
    kinds that have nothing to log into (key-based profiles)."""
    if profile.kind != "account":
        return {}
    var = _ACCOUNT_DIR_ENV.get(profile.resolved_provider())
    if not var:
        return {}
    return {var: account_dir(profile)}


def login_command(profile: AuthProfileConfig) -> str:
    """A copy-pasteable shell command that logs the profile's CLI into this
    profile (``""`` when the kind has no login flow). The account dir is
    created by the caller; the CLI's own login flow does the rest."""
    env = login_env(profile)
    if not env:
        return ""
    try:
        from . import resolve

        provider = resolve(profile.resolved_provider())
        cmd = provider.login_command() or profile.resolved_provider()
    except Exception:  # noqa: BLE001
        cmd = profile.resolved_provider()
    exports = " ".join("%s=%s" % (k, shlex.quote(v)) for k, v in sorted(env.items()))
    return f"{exports} {cmd}"


def unsupported_note(program: str, profile_id: str = "") -> str:
    """A one-line explanation when a profile is in play but ``program`` has no
    route for it, else ``""`` — surfaced by the session UI and settings screen
    so the combination fails loudly instead of silently running the CLI on
    whatever it was already logged into (the one outcome an account switcher
    cannot afford to be quiet about)."""
    profile = get_profile(effective_profile_id(profile_id))
    if profile is None:
        return ""
    try:
        from . import resolve

        name = resolve(program).name
    except Exception:  # noqa: BLE001
        name = (program or "").strip()
    env, args = overlay_for(name, profile)
    if env or args:
        return ""
    return (
        f"account '{profile.display_label()}' has no route for "
        f"{name or program!r} — this session will keep using the CLI's own "
        f"login. Pick a different agent or account."
    )


def claude_account_roots() -> List[str]:
    """Config dirs of every claude ``account`` profile — the extra transcript
    roots the usage scanners must include, or a work-account session would
    report zero tokens (its transcripts live outside ``~/.claude*``)."""
    return list(claude_account_root_map())


def claude_account_root_map() -> Dict[str, str]:
    """``{config_dir: profile_id}`` for every claude ``account`` profile — how
    the usage scanners attribute a transcript root to the account it belongs
    to (a root not in this map is the ambient login)."""
    out: Dict[str, str] = {}
    for p in load_profiles():
        if p.kind == "account" and p.resolved_provider() == "claude":
            out[account_dir(p)] = p.id
    return out


def codex_account_root_map() -> Dict[str, str]:
    """``{CODEX_HOME: profile_id}`` for every codex ``account`` profile.

    The codex counterpart of :func:`claude_account_root_map`. A codex session
    running under an account profile writes its rollouts under that profile's
    ``CODEX_HOME``, so a scanner that only ever looks at the server's own
    ``$CODEX_HOME``/``~/.codex`` finds nothing for it — no tokens, no context
    figure, no thread binding.
    """
    out: Dict[str, str] = {}
    for p in load_profiles():
        if p.kind == "account" and p.resolved_provider() == "codex":
            out[account_dir(p)] = p.id
    return out


# --------------------------------------------------------------------------
# account pools (SPEC §13.2): each agent's accounts on this computer, in order
# --------------------------------------------------------------------------

#: Agents whose accounts form a pool: those with an ``account``-kind route (a
#: second login in its own config dir). The others have "one account".
POOL_AGENTS = tuple(_ACCOUNT_DIR_ENV)

#: How the agent's own login (pool id :data:`AMBIENT_ID`) is named.
AMBIENT_LABEL = "your own login"

#: A pool this size or larger keeps its last account for sessions you start,
#: unless the person picks another or none (OWNER-DECISIONS 30).
_RESERVE_DEFAULT_MIN = 3


def _pool_settings(agent: str):
    group = _settings_profiles()
    if group is None:
        return None
    return (getattr(group, "pools", None) or {}).get(agent)


def pool_members(agent: str) -> List[Tuple[str, str]]:
    """``[(id, label)]`` of every account ``agent``'s pool may hold, before
    ordering: its own login (:data:`AMBIENT_ID`) first, then each ``account``
    profile of that CLI in the order it was added. ``[]`` for an agent
    without pools. :func:`pool` leaves the own login out while it is not
    signed in and not placed by the person."""
    name = (agent or "").strip().lower()
    if name not in POOL_AGENTS:
        return []
    out = [(AMBIENT_ID, AMBIENT_LABEL)]
    for p in load_profiles():
        if p.kind == "account" and p.resolved_provider() == name:
            out.append((p.id, p.display_label()))
    return out


def _own_login_present(agent: str) -> bool:
    """Whether the agent's own home holds a login (or keeps it where it
    cannot be seen: claude's macOS Keychain)."""
    try:
        from . import profile_home as ph

        spec = ph.spec_for(agent)
        if spec is None or not spec.credential_file or ph._keychain_login(spec):
            return True
        return os.path.isfile(os.path.join(ph.real_home(spec), spec.credential_file))
    except Exception:  # noqa: BLE001
        return True


def _legacy_on_limit() -> str:
    """The pool's ``on_limit`` for a person who set the old hidden limit-swap
    option (``off``/``ask``/``auto`` in ``profile_home.json``), else "".

    ``auto`` reads as Ask me: in 0.24 the option did nothing, so switching
    accounts by itself would start with the update (SPEC §14.3: nobody's
    reach grows by updating). Switch and continue is one click away."""
    try:
        from . import profile_home

        raw = profile_home._load_options().get("limit_swap")
    except Exception:  # noqa: BLE001
        return ""
    return {"off": "wait", "ask": "ask", "auto": "ask"}.get(str(raw or ""), "")


#: ``on_limit`` of a pool that a second account makes from now on (stamped
#: on it by :func:`stamp_new_pools`); and of a pool that was already there
#: before pools had this setting (an updater's), whose owner never chose
#: automatic switching (SPEC §14.3): stamped on the first profiles save by
#: this version, read the same while nothing is stored.
NEW_POOL_ON_LIMIT = "switch"
OLDER_POOL_ON_LIMIT = "wait"


def _account_count(profiles: list, agent: str) -> int:
    """How many ``account`` profiles of ``agent`` the stored list (dicts, as
    settings.json holds them) has."""
    n = 0
    for p in profiles or ():
        if not isinstance(p, dict) or not p.get("id"):
            continue
        kind = str(p.get("kind") or "account").strip().lower()
        prov = str(p.get("provider") or "").strip().lower() or "claude"
        if kind == "account" and prov == agent:
            n += 1
    return n


def _own_home_seen(agent: str) -> bool:
    """For stamping only: whether the agent's own login may be in use here.
    True when :func:`_own_login_present` says so, and also when the agent's
    own home folder exists at all (the CLI ran here once, with a login this
    check may not see: kept outside the credential file, say). Erring toward
    True keeps an updater's pool on "wait"; a new install still gets
    "switch", only on its first account instead of its second."""
    if _own_login_present(agent):
        return True
    try:
        from . import profile_home as ph

        spec = ph.spec_for(agent)
        return spec is not None and os.path.isdir(ph.real_home(spec))
    except Exception:  # noqa: BLE001
        return True


def stamp_new_pools(before: list, after: list, group: dict) -> dict:
    """Record each pool's default ``on_limit`` in the settings group dict
    ``group`` (``auth_profiles`` as stored; changed in place and returned),
    on a save of the profiles list from ``before`` to ``after``.

    Only a pool with neither a choice (``on_limit``) nor a stamp
    (``new_pool_on_limit``) is looked at, for every pool agent on every save:

    * it already was a pool before this save (two or more accounts, its own
      login counting when :func:`_own_home_seen`): an older version made it,
      so :data:`OLDER_POOL_ON_LIMIT` is stamped. That records for good that it
      existed: removing an account and adding it back, or a later save whose
      own-login check reads differently, never turns it into a new pool;
    * this save makes it a pool (fewer than two before, two or more after):
      :data:`NEW_POOL_ON_LIMIT` is stamped.

    The stamp lives in settings.json, so it survives restarts. A pool never
    saved by this version has nothing stored and reads
    :data:`OLDER_POOL_ON_LIMIT`. Never raises: a profiles save must not fail
    over this."""
    try:
        pools = group.get("pools")
        pools = dict(pools) if isinstance(pools, dict) else {}
        changed = False
        for agent in POOL_AGENTS:
            was = _account_count(before, agent)
            now = _account_count(after, agent)
            if not was and not now:
                continue
            cur = pools.get(agent)
            cur = dict(cur) if isinstance(cur, dict) else {}
            if cur.get("on_limit") or cur.get("new_pool_on_limit"):
                continue
            placed = set()
            for key in ("order", "left_out"):
                if isinstance(cur.get(key), list):
                    placed |= {x for x in cur[key] if isinstance(x, str)}
            if isinstance(cur.get("reserve_id"), str):
                placed.add(cur["reserve_id"])
            own = 1 if AMBIENT_ID in placed or _own_home_seen(agent) else 0
            if was + own >= 2:
                stamp = OLDER_POOL_ON_LIMIT
            elif now + own >= 2:
                stamp = NEW_POOL_ON_LIMIT
            else:
                continue
            cur["new_pool_on_limit"] = stamp
            pools[agent] = cur
            changed = True
        if changed:
            group["pools"] = pools
    except Exception:  # noqa: BLE001
        pass
    return group


def pool(agent: str) -> Optional[dict]:
    """``agent``'s pool with every default resolved, or None for an agent
    without pools. Never raises.

    ``order`` is the stored order with unknown ids dropped and new accounts
    added at the end. ``reserve_id`` is the account kept for sessions you
    start ("" = none; ``reserve_default`` says it was not chosen).
    ``on_limit`` is the person's choice; else the old limit-swap option
    (``off`` → ``wait``, ``ask`` → ``ask``, ``auto`` → ``switch``), which they
    also chose; else the default stamped by :func:`stamp_new_pools`:
    ``switch`` on a pool a second account made from this version on, ``wait``
    on one that was already there (an updater's); ``wait`` too on a pool with
    no stamp (nobody gets automatic switching they did not choose). ``on_limit_default`` is true when the value
    is that default rather than a choice. A choice is never rewritten.
    """
    members = pool_members(agent)
    if not members:
        return None
    name = agent.strip().lower()
    stored = _pool_settings(name)
    placed = (
        set(stored.order) | set(stored.left_out) | {stored.reserve_id}
        if stored
        else set()
    )
    if AMBIENT_ID not in placed and not _own_login_present(name):
        # Never signed in on this computer and never placed by the person:
        # not an account of theirs, so not one to name in every reason.
        members = [m for m in members if m[0] != AMBIENT_ID]
    ids = [m for m, _ in members]
    order = [i for i in (stored.order if stored else []) if i in ids]
    order = list(dict.fromkeys(order))
    order += [i for i in ids if i not in order]
    left_out = [i for i in ids if stored and i in stored.left_out]
    raw_reserve = stored.reserve_id if stored else None
    if raw_reserve is None:
        reserve = order[-1] if len(order) >= _RESERVE_DEFAULT_MIN else ""
    else:
        reserve = raw_reserve if raw_reserve in ids else ""
    from backend.config import settings as _s

    policy = stored.policy if stored else ""
    on_limit = stored.on_limit if stored else ""
    if on_limit not in _s.POOL_ON_LIMIT:
        on_limit = _legacy_on_limit()
    stamp = getattr(stored, "new_pool_on_limit", "") if stored else ""
    all_out = stored.all_out if stored else ""
    pct = stored.early_pct if stored else 90
    return {
        "agent": name,
        "order": order,
        "labels": dict(members),
        "policy": policy if policy in _s.POOL_POLICIES else "in_order",
        "reserve_id": reserve,
        "reserve_default": raw_reserve is None,
        "early_pct": pct if isinstance(pct, int) and 1 <= pct <= 100 else 90,
        "on_limit": on_limit
        or (stamp if stamp in _s.POOL_ON_LIMIT else "")
        or OLDER_POOL_ON_LIMIT,
        "on_limit_default": not on_limit,
        "all_out": all_out if all_out in _s.POOL_ALL_OUT else "wait",
        "left_out": left_out,
        **_pool_history(name),
    }


def _pool_history(agent: str) -> dict:
    """The pool's history switch (per computer, in ``profile_home.json``)."""
    try:
        from . import profile_home as ph

        state = ph.pool_share_state(agent)
        line = ph.SHARE_HISTORY_LINE
    except Exception:  # noqa: BLE001
        state, line = "off", ""
    return {
        "share_history": state == "on",
        "share_history_state": state,
        "share_history_line": line,
    }


def pools() -> Dict[str, dict]:
    """Every agent's resolved pool, by agent name."""
    out: Dict[str, dict] = {}
    for agent in POOL_AGENTS:
        p = pool(agent)
        if p is not None:
            out[agent] = p
    return out


def set_pool(agent: str, changes: dict) -> dict:
    """Change ``agent``'s pool: any of ``order``, ``policy``, ``reserve_id``
    (None puts the default back, "" keeps none), ``early_pct``, ``on_limit``,
    ``all_out``, ``left_out``, ``share_history``. Fields left out of
    ``changes`` stay. Saves to settings.json (``share_history``: to this
    computer's ``profile_home.json``, applied to every account at once) and
    returns the resolved pool. Raises ValueError with a sentence for the
    person when a value is not allowed."""
    from backend.config import settings as _s

    members = pool_members(agent)
    if not members:
        raise ValueError("%s has no account pool" % (agent or "this agent"))
    if not isinstance(changes, dict):
        raise ValueError("expected an object of pool fields")
    name = agent.strip().lower()
    ids = {m for m, _ in members}
    known = {
        "order",
        "policy",
        "reserve_id",
        "early_pct",
        "on_limit",
        "all_out",
        "left_out",
        "share_history",
    }
    extra = sorted(set(changes) - known)
    if extra:
        raise ValueError("unknown pool field: %s" % ", ".join(extra))
    if "share_history" in changes and not isinstance(changes["share_history"], bool):
        raise ValueError("share_history must be true or false")

    def _id_list(key: str) -> list:
        v = changes[key]
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise ValueError("%s must be a list of account ids" % key)
        bad = [x for x in v if x not in ids]
        if bad:
            raise ValueError("no %s account named %s" % (name, ", ".join(bad)))
        if len(set(v)) != len(v):
            raise ValueError("%s names an account twice" % key)
        return list(v)

    stored = _pool_settings(name)
    cur = stored.to_dict() if stored is not None else {}
    if "order" in changes:
        cur["order"] = _id_list("order")
    if "left_out" in changes:
        cur["left_out"] = _id_list("left_out")
    if "policy" in changes:
        if changes["policy"] not in _s.POOL_POLICIES:
            raise ValueError("policy must be one of %s" % ", ".join(_s.POOL_POLICIES))
        cur["policy"] = changes["policy"]
    if "on_limit" in changes:
        if changes["on_limit"] not in _s.POOL_ON_LIMIT:
            raise ValueError("on_limit must be one of %s" % ", ".join(_s.POOL_ON_LIMIT))
        cur["on_limit"] = changes["on_limit"]
    if "all_out" in changes:
        if changes["all_out"] not in _s.POOL_ALL_OUT:
            raise ValueError("all_out must be one of %s" % ", ".join(_s.POOL_ALL_OUT))
        cur["all_out"] = changes["all_out"]
    if "early_pct" in changes:
        pct = changes["early_pct"]
        if isinstance(pct, bool) or not isinstance(pct, int) or not 1 <= pct <= 100:
            raise ValueError("early_pct must be a whole number from 1 to 100")
        cur["early_pct"] = pct
    if "reserve_id" in changes:
        r = changes["reserve_id"]
        if r is None:
            cur.pop("reserve_id", None)
        elif not isinstance(r, str) or (r and r not in ids):
            raise ValueError("no %s account named %s" % (name, r))
        else:
            cur["reserve_id"] = r
    group = _settings_profiles()
    all_pools = {
        a: p.to_dict() for a, p in ((getattr(group, "pools", None) or {}).items())
    }
    if set(changes) - {"share_history"}:
        all_pools[name] = _s.AccountPool.from_dict(cur).to_dict()
        all_pools = {a: d for a, d in all_pools.items() if d}
        _s.update_settings(auth_profiles={"pools": all_pools})
    if "share_history" in changes:
        from . import profile_home as ph

        ph.set_pool_share_history(name, changes["share_history"])
    return pool(name)


def probe_openrouter(api_key: str, base_url: str = "") -> dict:
    """Ask OpenRouter whether ``api_key`` works, what it has spent, and which
    models it can reach — the account-level usage story for key profiles, and
    the source for the model-picker dropdown.

    Returns ``{"ok", "label", "usage", "limit", "models", "error"}``.
    Synchronous ``urllib`` with a short timeout; every failure lands in
    ``error`` rather than raising (this backs a settings "Test" button).
    """
    base = (base_url or "").strip() or OPENROUTER_BASE_URL
    out = {
        "ok": False,
        "label": "",
        "usage": None,
        "limit": None,
        "models": [],
        "error": "",
    }
    if not api_key:
        out["error"] = "no API key configured"
        return out

    def _get(path: str):
        req = urllib.request.Request(
            base.rstrip("/") + path,
            headers={"Authorization": "Bearer %s" % api_key},
        )
        with urllib.request.urlopen(req, timeout=_PROBE_TIMEOUT) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8", "replace") or "{}")

    try:
        key_info = _get("/key")
    except urllib.error.HTTPError as err:
        out["error"] = (
            "invalid OpenRouter key" if err.code == 401 else f"HTTP {err.code}"
        )
        return out
    except Exception as err:  # noqa: BLE001 — offline / DNS / TLS
        out["error"] = f"cannot reach {base}: {err}"
        return out
    data = key_info.get("data") if isinstance(key_info, dict) else None
    if isinstance(data, dict):
        out["ok"] = True
        out["label"] = str(data.get("label") or "")
        out["usage"] = data.get("usage")
        out["limit"] = data.get("limit")
    else:
        out["error"] = "unexpected response shape from /key"
        return out
    try:
        models = _get("/models")
        entries = models.get("data") if isinstance(models, dict) else None
        out["models"] = [
            str(e["id"]) for e in entries or () if isinstance(e, dict) and e.get("id")
        ]
    except Exception:  # noqa: BLE001 — the key is valid; the list is a bonus
        pass
    return out
