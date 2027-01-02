"""User settings store — the productization layer.

A per-user JSON store at ``~/.mindflock/settings.json`` that lets a new user
configure MindFlock entirely from the web Settings UI (API keys, binary paths,
repo + ticketing config, coding-CLI providers) without editing any committed
file or matching the original developer's machine.

This module is **purely additive**: it does NOT touch the Go-wire
``~/.mindflock/config.json`` (:mod:`backend.config.config`) nor the pipeline's
``config.toml`` (:mod:`backend.ticket_ingestion.config`). Instead it sits as a
higher-priority layer above ``config.toml`` in one resolution order::

    env var  →  settings.json  →  config.toml (advanced override)  →  default

The single :func:`resolve` accessor implements that precedence. Callers pass the
value they already parsed out of ``config.toml`` as ``toml_value`` so this module
never has to know anything about TOML.

Every field is optional; an absent field (empty string / ``None``) falls through
to the next layer. A missing or corrupt ``settings.json`` yields an all-empty
:class:`Settings` (never raises), so the store is safe to read unconditionally.
"""

from __future__ import annotations

import functools
import json
import logging
import os
import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional

from backend import compat
from backend.fsutil import atomic_write_text
from backend.config.config import GetConfigDir

_logger = logging.getLogger(__name__)

__all__ = [
    "SettingsFileName",
    "SETTINGS_SCHEMA_VERSION",
    "GIT_TRANSPORTS",
    "AUTH_PROFILE_KINDS",
    "POOL_POLICIES",
    "POOL_ON_LIMIT",
    "POOL_ALL_OUT",
    "AuthProfile",
    "AccountPool",
    "AuthProfilesSettings",
    "CodingCliSettings",
    "TicketingSource",
    "TicketingSettings",
    "RepositorySettings",
    "GithubSettings",
    "EngineSettings",
    "UiSettings",
    "PlatformSettings",
    "GeneralSettings",
    "NotificationSettings",
    "ExtensionsSettings",
    "PrefsSettings",
    "PersonSettings",
    "FlightsSettings",
    "Settings",
    "settings_path",
    "load_settings",
    "load_settings_strict",
    "SettingsUnreadable",
    "UNREADABLE_HINT",
    "save_settings",
    "update_settings",
    "set_ticketing_sources",
    "set_auth_profiles",
    "invalidate",
    "resolve",
    "resolve_str",
    "resolve_int",
    "resolve_bool",
    "resolve_path",
]

SettingsFileName: str = "settings.json"

# Version of the settings.json document layout this build reads and writes.
# Same emit-on-deviation pattern as config/state.py: the key is only written
# when > 1, so every existing (implicitly v1) store serializes unchanged.
SETTINGS_SCHEMA_VERSION: int = 1

# Migration ladder: from-version -> function upgrading the parsed document one
# step (v -> v+1). Applied in Settings.from_dict when the file is older than
# SETTINGS_SCHEMA_VERSION. Empty today.
_SETTINGS_MIGRATIONS: dict = {}


# --------------------------------------------------------------------------- #
# Grouped settings dataclasses. Every field is optional; the "unset" sentinel is
# "" for strings, {} for maps, None for optional scalars. to_dict emits only the
# groups/fields that carry a value so the on-disk file stays minimal and a hand
# edit that drops a key simply falls through to the next resolution layer.
# --------------------------------------------------------------------------- #
@dataclass
class CodingCliSettings:
    #: Preferred provider name for new sessions (e.g. "claude", "codex").
    #: Read at launch time via :func:`backend.config.program.resolve_default_program`
    #: — it outranks the engine config's ``default_program``, which is only a
    #: first-run seed.
    default_provider: str = ""
    #: Provider the built-in Assistant runs. Empty = the same default as
    #: everything else. Its own field because the Assistant is a long-lived
    #: chat rather than a coding session, so people pair it with a different
    #: CLI than the one doing the work.
    assistant_provider: str = ""
    #: provider-name -> absolute binary path override.
    binary_paths: Dict[str, str] = field(default_factory=dict)
    #: Default launch flags, keyed by PROVIDER NAME (e.g. "claude", "codex").
    #: The flags for a session's provider are prepended to every new session of
    #: that provider, before any per-session flags. Each value is the raw flags
    #: string the Settings UI persists (e.g. "--dangerously-skip-permissions");
    #: split into argv tokens and validated at session-creation time. Flags are
    #: provider-specific (there is no flag common to every CLI), so a default set
    #: for claude never leaks onto a codex session. Empty map = no defaults.
    default_launch_args: Dict[str, str] = field(default_factory=dict)

    def launch_args_for(self, provider: str) -> str:
        """The raw default-flags string saved for ``provider``, or ``""``."""
        if not provider:
            return ""
        return self.default_launch_args.get(provider, "") or ""

    def to_dict(self) -> dict:
        d: dict = {}
        if self.default_provider:
            d["default_provider"] = self.default_provider
        if self.assistant_provider:
            d["assistant_provider"] = self.assistant_provider
        if self.binary_paths:
            # Drop empty-string overrides so a cleared field falls through.
            paths = {k: v for k, v in self.binary_paths.items() if k and v}
            if paths:
                d["binary_paths"] = paths
        if self.default_launch_args:
            # Drop empty entries so a cleared provider field falls through.
            la = {
                k: v
                for k, v in self.default_launch_args.items()
                if k and isinstance(v, str) and v.strip()
            }
            if la:
                d["default_launch_args"] = la
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CodingCliSettings":
        raw_paths = d.get("binary_paths") or {}
        paths = (
            {
                str(k): str(v)
                for k, v in raw_paths.items()
                if isinstance(k, str) and isinstance(v, str)
            }
            if isinstance(raw_paths, dict)
            else {}
        )
        default_provider = str(d.get("default_provider", "") or "")
        raw_la = d.get("default_launch_args")
        if isinstance(raw_la, dict):
            launch_args = {
                str(k): str(v)
                for k, v in raw_la.items()
                if isinstance(k, str) and isinstance(v, str) and v.strip()
            }
        else:
            launch_args = {}
        return cls(
            default_provider=default_provider,
            assistant_provider=str(d.get("assistant_provider", "") or ""),
            binary_paths=paths,
            default_launch_args=launch_args,
        )


@dataclass
class LocalModelSettings:
    """Run sessions against a model served on this machine (``[local_model]``).

    Off by default, and off means every launch path behaves exactly as before.
    On, the launch paths overlay the env vars and flags that point the session's
    CLI at ``base_url`` (see :mod:`backend.providers.local_models`) — no
    subscription needed, and no prompt or diff leaves the machine.

    ``runtime`` is ``ollama`` | ``lmstudio`` | ``custom`` (any other
    OpenAI-compatible server); ``base_url`` blank = that runtime's documented
    default; ``model`` is the name the server itself reports.
    """

    enabled: Optional[bool] = None
    runtime: str = ""
    base_url: str = ""
    model: str = ""

    def to_dict(self) -> dict:
        d: dict = {}
        if self.enabled is not None:
            d["enabled"] = self.enabled
        if self.runtime:
            d["runtime"] = self.runtime
        if self.base_url:
            d["base_url"] = self.base_url
        if self.model:
            d["model"] = self.model
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "LocalModelSettings":
        return cls(
            enabled=_opt_bool(d.get("enabled")),
            runtime=str(d.get("runtime", "") or ""),
            base_url=str(d.get("base_url", "") or ""),
            model=str(d.get("model", "") or ""),
        )


@dataclass
class TicketingSource:
    """One configured ticketing source. Field keys map 1:1 onto
    :class:`~backend.ticket_ingestion.config.TicketProviderConfig`.

    ``id`` is a stable, per-source discriminator (also the slug/branch prefix and
    poll-state key) so several sources — including multiple of the *same*
    provider — never collide. ``api_token`` is a SECRET (masked by the addon)."""

    id: str = ""
    provider: str = ""
    api_token: str = ""  # SECRET
    base_url: str = ""
    email: str = ""
    member_id: str = ""
    project: str = ""
    workflow_state: str = ""
    workflow_state_id: Optional[int] = None
    poll_interval_seconds: Optional[int] = None
    label: str = ""
    # Git clone URL / local path this source's tickets provision into. Empty =
    # fall back to the global repository.url (single-repo behavior). With
    # several ``repos`` below this always mirrors the FIRST one, so a reader
    # that only knows this field (an older MindFlock on a synced device, a
    # hand-written script) still gets a working single repo.
    repo_url: str = ""
    # Optional: the SET of repos this source's tickets may need, as
    # ``[{"url": ..., "hint": ...}]`` — first = the default. Stored only when
    # there are two or more; a one-repo source keeps the historic shape (just
    # ``repo_url``) byte for byte. ``hint`` is free text (comma-separated words
    # such as "frontend, ui") the ingestion router matches against a ticket's
    # labels and title before asking the agent CLI — see
    # backend/ticket_ingestion/repo_routing.py. Read the list through
    # :meth:`repo_entries`, which folds the old single-field shape in.
    repos: list = field(default_factory=list)
    # Coding-CLI provider name this source's tickets run ("claude", "codex",
    # "aider", …). Empty = fall back to engine.agent, then the engine default.
    agent: str = ""
    # How hard the agent thinks about a ticket from this source — one of the
    # neutral rungs in backend/providers/effort.py ("low".."ultra"). Blank =
    # whatever the CLI does on its own, which is what every source did before
    # this field existed.
    #
    # Per SOURCE because that is where the property actually lives: a queue of
    # customer bug reports and a queue of gnarly migration tickets want different
    # amounts of thinking, and nobody wants to set it per ticket forever. An
    # individual ticket can still override it on its row.
    #
    # The rungs are NEUTRAL. The CLI that ends up running the ticket translates
    # them into its own spelling and clamps anything above its own ceiling, so a
    # source pinned to "ultra" is safe to point at a CLI that tops out lower.
    effort: str = ""
    # How far autopilot carries a ticket ingested from this source. Blank =
    # inherit (ultimately "off"). Never "merge" — a per-source default applies to
    # every future ticket with no human in the loop, and merging cannot be
    # undone; the consumer enforces that.
    depth: str = ""
    # The flight plan a ticket from this source flies (a plan id from
    # ``~/.mindflock/flights/plans.json``, e.g. ``builtin:ticket`` or
    # ``p_7f3a2c``). Blank = the built-in ticket plan cut at ``depth`` above —
    # which, with no depth either, is no flight at all: every source saved
    # before this field existed behaves exactly as it did. See docs/flights.md.
    plan: str = ""
    # Whose tickets this source ingests: "" / "mine" (assigned to member_id) or
    # "anyone" (every ticket in the configured workflow states, whoever owns it —
    # the QA queue). "anyone" is only honoured alongside an ingest-state filter.
    assignee_scope: str = ""
    # Optional: comma-separated label names a ticket must carry (any one) to be
    # auto-ingested — for boards where every ticket sits in the same state and
    # the label is the per-ticket opt-in. Applied on top of workflow_state, and
    # bounds an "anyone" scope on its own. Blank = no label filter. Shortcut only.
    ingest_labels: str = ""
    # Optional: the workflow state a ticket from this source is MOVED INTO when
    # a session starts for it — a provider-native state id, picked from the same
    # list as the ingest filter above. Blank = leave the ticket where it is,
    # which is what every source did before this field existed.
    #
    # Per SOURCE and opt-in because "starting work" only means something on a
    # board that has a column for it: a QA queue wants its tickets moved out of
    # "Ready for dev" the moment a session takes one, while a personal backlog
    # has nowhere to move them to. Only Shortcut / Jira / Linear can move a
    # ticket at all; the other providers never offer the field.
    start_state: str = ""
    # Optional: "on" posts "MindFlock (<name>) is taking this on." on the ticket
    # whenever the move above actually happens. Blank = move silently. Stored as
    # the string the Intake card's select writes, so a bool from a hand-edited
    # file is normalized to it on read.
    start_comment: str = ""
    # Optional: the claim label's stem. When a session starts on a ticket from
    # this source MindFlock puts "<claim_label>:working" on it (and assigns it
    # to you), so a teammate's MindFlock that was never paired with yours sees
    # who is on it (backend.ticket_ingestion.tracker_claims). Blank = "mindflock".
    claim_label: str = ""
    # "on" = this source auto-starts nothing until at least one ingest state
    # (``workflow_state``) or ingest label is picked. Intake writes it on every
    # source it creates, so a new source's default is "start nothing" rather
    # than "start every ticket assigned to me". Blank = the historic rule (an
    # empty filter takes every state), which every source saved before this
    # field existed keeps — nobody's working setup changes under them. See
    # backend.ticket_ingestion.providers.base.auto_start_waiting.
    needs_filter: str = ""
    # EPICS (docs/epics.md): the epic-workflow state ids (comma-separated)
    # whose epics this source ingests — each one, if it is the person's own,
    # becomes ONE lead session that works the person's stories in it (in
    # parallel where independent, stacked where one blocks another). Blank =
    # no epics. ``epic_auto`` "on" starts them by themselves (like tickets in
    # ``workflow_state``); blank lists them in Intake to start by hand.
    # ``epic_start_state``: the epic state an epic moves to when its lead
    # starts (blank = leave it).
    epic_states: str = ""
    epic_auto: str = ""
    epic_start_state: str = ""
    # The last connection test the Intake card (or its auto-test after a save)
    # ran against THIS configuration: ``{ok, at, message, member_id?, states?,
    # workspaces?}``. Written only by the test route; the sources PUT carries
    # the stored one over while the tested fields are unchanged and drops it
    # otherwise, so a source is "connected" only once what is stored has been
    # seen to work. Empty = never tested since this configuration was saved.
    last_test: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d: dict = {}
        for k in (
            "id",
            "provider",
            "api_token",
            "base_url",
            "email",
            "member_id",
            "project",
            "workflow_state",
            "label",
            "repo_url",
            "agent",
            "effort",
            "depth",
            "plan",
            "assignee_scope",
            "ingest_labels",
            "start_state",
            "start_comment",
            "claim_label",
            "needs_filter",
            "epic_states",
            "epic_auto",
            "epic_start_state",
        ):
            v = getattr(self, k)
            if v:
                d[k] = v
        repos = self.repo_entries()
        if len(repos) > 1:
            d["repos"] = [dict(r) for r in repos]
            d["repo_url"] = repos[0]["url"]
        elif repos and not d.get("repo_url"):
            d["repo_url"] = repos[0]["url"]
        if self.workflow_state_id is not None:
            d["workflow_state_id"] = self.workflow_state_id
        if self.poll_interval_seconds is not None:
            d["poll_interval_seconds"] = self.poll_interval_seconds
        if self.last_test:
            d["last_test"] = dict(self.last_test)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "TicketingSource":
        return cls(
            id=str(d.get("id", "") or ""),
            provider=str(d.get("provider", "") or ""),
            api_token=str(d.get("api_token", "") or ""),
            base_url=str(d.get("base_url", "") or ""),
            email=str(d.get("email", "") or ""),
            member_id=str(d.get("member_id", "") or ""),
            project=str(d.get("project", "") or ""),
            workflow_state=str(d.get("workflow_state", "") or ""),
            workflow_state_id=_opt_int(d.get("workflow_state_id")),
            poll_interval_seconds=_opt_int(d.get("poll_interval_seconds")),
            label=str(d.get("label", "") or ""),
            repo_url=str(d.get("repo_url", "") or ""),
            repos=_repo_entries(d.get("repos")),
            agent=str(d.get("agent", "") or ""),
            # Coerced against the ladder rather than stored verbatim: this is
            # read on every settings load, and a hand-edited rung that no
            # provider knows would be forwarded to a CLI that rejects it.
            effort=_effort_level(d.get("effort")),
            depth=str(d.get("depth", "") or ""),
            plan=str(d.get("plan", "") or "").strip(),
            assignee_scope=str(d.get("assignee_scope", "") or ""),
            ingest_labels=str(d.get("ingest_labels", "") or ""),
            start_state=str(d.get("start_state", "") or ""),
            start_comment=_on_or_blank(d.get("start_comment")),
            claim_label=str(d.get("claim_label", "") or "").strip(),
            needs_filter=_on_or_blank(d.get("needs_filter")),
            epic_states=",".join(
                x.strip()
                for x in str(d.get("epic_states", "") or "").split(",")
                if x.strip()
            ),
            epic_auto=_on_or_blank(d.get("epic_auto")),
            epic_start_state=str(d.get("epic_start_state", "") or "").strip(),
            last_test=(
                dict(d["last_test"]) if isinstance(d.get("last_test"), dict) else {}
            ),
        )

    def repo_entries(self) -> list:
        """This source's repos as ``[{"url", "hint"?}]``, first = the default.

        The ``repos`` list when it names two or more, else the single
        ``repo_url`` as a one-element list (a lone ``repos`` entry when
        ``repo_url`` is blank; ``[]`` when neither is set) — so every source,
        old or new, reads as a set of repos, and a one-repo source is exactly
        its ``repo_url``."""
        repos = _repo_entries(self.repos)
        if len(repos) > 1:
            return repos
        url = (self.repo_url or "").strip()
        if url:
            return [{"url": url}]
        return repos


def _repo_entries(v: Any) -> list:
    """Normalize a source's ``repos`` list to ``[{"url", "hint"?}]``.

    Accepts the stored dicts and, for a hand-edited config, bare URL strings.
    Blank URLs and repeats (the same URL twice) are dropped, a blank hint is
    omitted, and anything else is ignored — tolerant like every coercion here,
    since a bad entry must not take the settings load down."""
    if not isinstance(v, (list, tuple)):
        return []
    out: list = []
    seen: set = set()
    for item in v:
        if isinstance(item, str):
            url, hint = item, ""
        elif isinstance(item, dict):
            url, hint = item.get("url"), item.get("hint")
        else:
            continue
        url = str(url or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        entry = {"url": url}
        hint = str(hint or "").strip()
        if hint:
            entry["hint"] = hint
        out.append(entry)
    return out


@dataclass
class TicketingSettings:
    """All configured ticketing sources.

    Stored as ``{"sources": [ {…}, {…} ]}`` — one or many, mixing providers and
    even multiple of the same provider (distinct ``id``/credentials)."""

    sources: list = field(default_factory=list)  # list[TicketingSource]

    def to_dict(self) -> dict:
        arr = [s.to_dict() for s in self.sources if s.provider]
        return {"sources": arr} if arr else {}

    @classmethod
    def from_dict(cls, d: dict) -> "TicketingSettings":
        raw = d.get("sources")
        if isinstance(raw, list) and raw:
            sources = [TicketingSource.from_dict(s) for s in raw if isinstance(s, dict)]
        else:
            sources = []
        return cls(sources=sources)


#: Accepted :attr:`AuthProfile.kind` values. ``account`` is a separate login of
#: the CLI itself (an isolated config dir — e.g. a second Claude subscription);
#: ``api_key`` injects a vendor API key for the session's CLI; ``openrouter``
#: routes the session through OpenRouter with its own key (and optional model).
AUTH_PROFILE_KINDS = ("account", "api_key", "openrouter")


@dataclass
class AuthProfile:
    """One authentication identity a session can run under.

    Same list-of-records-with-a-secret shape as :class:`TicketingSource` (and
    managed the same way: whole-list replacement via :func:`set_auth_profiles`,
    ``api_key`` masked by the settings addon). ``id`` is the stable slug the
    session field / CLI / UI reference; deleting and re-adding an id re-binds
    every session that pinned it.
    """

    id: str = ""
    label: str = ""
    #: One of :data:`AUTH_PROFILE_KINDS`.
    kind: str = "account"
    #: The coding CLI this profile authenticates ("claude", "codex", …). For
    #: ``openrouter`` profiles blank means "any CLI with an OpenRouter route".
    provider: str = ""
    #: ``account`` kind: the CLI's isolated config dir. Blank = the derived
    #: default (``~/.mindflock/accounts/<id>``).
    config_dir: str = ""
    api_key: str = ""  # SECRET
    #: ``openrouter`` kind: alternate endpoint. Blank = OpenRouter's default.
    base_url: str = ""
    #: Optional model pin (e.g. "anthropic/claude-sonnet-4.5" on OpenRouter).
    model: str = ""
    #: Extra env vars overlaid last, for setups the typed fields can't express.
    env: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d: dict = {}
        for k in (
            "id",
            "label",
            "kind",
            "provider",
            "config_dir",
            "api_key",
            "base_url",
            "model",
        ):
            v = getattr(self, k)
            if v:
                d[k] = v
        if self.env:
            env = {k: v for k, v in self.env.items() if k and v}
            if env:
                d["env"] = env
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AuthProfile":
        raw_env = d.get("env")
        env = (
            {
                str(k): str(v)
                for k, v in raw_env.items()
                if isinstance(k, str) and isinstance(v, str) and k and v
            }
            if isinstance(raw_env, dict)
            else {}
        )
        kind = str(d.get("kind", "") or "").strip().lower()
        return cls(
            id=str(d.get("id", "") or ""),
            label=str(d.get("label", "") or ""),
            # Tolerant like every coercion here: an unrecognised kind is kept
            # VERBATIM rather than taking the store down. Keeping it is also
            # what makes it safe — no typed overlay matches an unknown kind, so
            # `overlay_for` applies the profile's raw ``env`` and nothing else.
            # Coercing it to "account" would do the opposite: point the CLI at
            # ~/.mindflock/accounts/<id> via CLAUDE_CONFIG_DIR and launch it
            # logged out. The API rejects unknown kinds on write, so this path
            # is only reached by a hand-edited settings.json or a store written
            # by a newer build — both of which want preservation, not a guess.
            kind=kind,
            provider=str(d.get("provider", "") or ""),
            config_dir=str(d.get("config_dir", "") or ""),
            api_key=str(d.get("api_key", "") or ""),
            base_url=str(d.get("base_url", "") or ""),
            model=str(d.get("model", "") or ""),
            env=env,
        )


#: How a pool picks among its accounts: ``in_order`` (the next one down the
#: list) or ``spread`` (the one with the most room).
POOL_POLICIES = ("in_order", "spread")
#: When an account hits its limit: switch and continue, ask, or wait for reset.
#: Blank in the store = not chosen (see ``auth_profiles.pool``).
POOL_ON_LIMIT = ("switch", "ask", "wait")
#: When every account in the pool is out: wait, or offer another agent.
POOL_ALL_OUT = ("wait", "offer")


@dataclass
class AccountPool:
    """One agent's accounts on this computer, in order (SPEC §13.2).

    Ids are auth-profile ids; ``"default"`` is the agent's own login. Account
    ids not named in ``order`` follow it in the order they were added. Values
    are kept as stored; :mod:`backend.providers.auth_profiles` validates on
    write and resolves defaults on read.
    """

    order: list = field(default_factory=list)
    policy: str = "in_order"
    #: The account kept for sessions you start. None = the default (the last
    #: account of a pool of 3 or more); "" = none.
    reserve_id: Optional[str] = None
    #: New sessions start on the next account at this % of the 5-hour window.
    early_pct: int = 90
    #: The person's choice; "" = never chosen.
    on_limit: str = ""
    #: The default stamped by ``auth_profiles.stamp_new_pools``: "switch"
    #: when a second account made this a pool, "wait" when it already was one
    #: before this version first saved the accounts; "" = never saved since.
    new_pool_on_limit: str = ""
    all_out: str = "wait"
    #: Accounts left out of rotation.
    left_out: list = field(default_factory=list)

    def to_dict(self) -> dict:
        d: dict = {}
        if self.order:
            d["order"] = list(self.order)
        if self.policy and self.policy != "in_order":
            d["policy"] = self.policy
        if self.reserve_id is not None:
            d["reserve_id"] = self.reserve_id
        if self.early_pct != 90:
            d["early_pct"] = self.early_pct
        if self.on_limit:
            d["on_limit"] = self.on_limit
        if self.new_pool_on_limit:
            d["new_pool_on_limit"] = self.new_pool_on_limit
        if self.all_out and self.all_out != "wait":
            d["all_out"] = self.all_out
        if self.left_out:
            d["left_out"] = list(self.left_out)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AccountPool":
        def _ids(v) -> list:
            return (
                [str(x) for x in v if isinstance(x, str) and x]
                if isinstance(v, list)
                else []
            )

        try:
            pct = int(d.get("early_pct", 90))
        except (TypeError, ValueError):
            pct = 90
        reserve = d.get("reserve_id")
        return cls(
            order=_ids(d.get("order")),
            policy=str(d.get("policy", "") or "in_order"),
            reserve_id=str(reserve) if isinstance(reserve, str) else None,
            early_pct=pct,
            on_limit=str(d.get("on_limit", "") or ""),
            new_pool_on_limit=str(d.get("new_pool_on_limit", "") or ""),
            all_out=str(d.get("all_out", "") or "wait"),
            left_out=_ids(d.get("left_out")),
        )


@dataclass
class AuthProfilesSettings:
    """All configured auth profiles, plus which one new sessions default to.

    ``default_profile`` names the profile every session with no per-session pin
    runs under; blank = no overlay (each CLI's own ambient login — the
    pre-feature behaviour). ``pools`` maps an agent ("claude", "codex") to its
    :class:`AccountPool`. Stored as ``{"profiles": […], "default_profile": …,
    "pools": {…}}``.
    """

    profiles: list = field(default_factory=list)  # list[AuthProfile]
    default_profile: str = ""
    pools: dict = field(default_factory=dict)  # dict[str, AccountPool]

    def get(self, profile_id: str) -> Optional[AuthProfile]:
        """The profile with ``profile_id``, or None."""
        for p in self.profiles:
            if p.id and p.id == profile_id:
                return p
        return None

    def to_dict(self) -> dict:
        d: dict = {}
        arr = [p.to_dict() for p in self.profiles if p.id]
        if arr:
            d["profiles"] = arr
        if self.default_profile:
            d["default_profile"] = self.default_profile
        pools = {
            a: p.to_dict() for a, p in (self.pools or {}).items() if a and p.to_dict()
        }
        if pools:
            d["pools"] = pools
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AuthProfilesSettings":
        raw = d.get("profiles")
        if isinstance(raw, list) and raw:
            profiles = [AuthProfile.from_dict(p) for p in raw if isinstance(p, dict)]
        else:
            profiles = []
        raw_pools = d.get("pools")
        pools = (
            {
                str(a): AccountPool.from_dict(p)
                for a, p in raw_pools.items()
                if isinstance(a, str) and a and isinstance(p, dict)
            }
            if isinstance(raw_pools, dict)
            else {}
        )
        return cls(
            profiles=profiles,
            default_profile=str(d.get("default_profile", "") or ""),
            pools=pools,
        )


#: Accepted ``[repository].git_transport`` values. ``"auto"`` matches the
#: transport of the user's own ``url`` when it names the repo being cloned and
#: falls back to HTTPS otherwise; ``"ssh"``/``"https"`` force one spelling.
GIT_TRANSPORTS = ("auto", "ssh", "https")


@dataclass
class RepositorySettings:
    url: str = ""
    workspace_dir: str = ""
    base_branch: str = ""
    # The branch the "Make PR" button targets. When set it overrides the
    # per-session fork-point (K1) as the PR base, so a plain worktree session
    # PRs into e.g. "staging" instead of whatever branch it happened to be cut
    # from. Blank = use the session's own base (the prior behaviour).
    pr_base_branch: str = ""
    #: Per-repo overrides of the two branches above, keyed by ``owner/name``:
    #: ``{"owner/name": {"base_branch": str, "pr_base_branch": str}}``. The flat
    #: pair is the default for every repo; a repo whose trunk is not that
    #: branch (most repos fork from ``staging``, a few only have ``main``) says
    #: so here instead of the whole flock being switched to it.
    #:
    #: Inside a block, a blank ``pr_base_branch`` means "this repo's own
    #: ``base_branch``", NOT the flat ``pr_base_branch``: a repo was given a
    #: block because its branches differ from the flock's, and inheriting the
    #: flock's PR target would point a main-only repo's PRs at a ``staging`` it
    #: does not have. Resolution lives in :func:`repo_branches_for`.
    #:
    #: Keyed by slug, compared case-insensitively, like ``verify_repo_settings``
    #: and ``github.repo_settings``: a slug is the repo in every clone and
    #: worktree, where a path is a different key in each.
    repo_branches: Dict[str, dict] = field(default_factory=dict)
    # The branch that means "this is in front of users". Verify watches it: once
    # a pushed session's sha is an ancestor of ``origin/<live_branch>``, that
    # session's manual test plan becomes due, because the change is now
    # something a person could hit. Deliberately its own knob rather than
    # reusing ``pr_base_branch`` — where a PR is *targeted* and where code is
    # *deployed* are the same branch in most repos but not all (PR into
    # "develop", ship from "release"), and conflating them would make plans fall
    # due at merge time in a shop where merging is not shipping. Resolution is
    # live_branch -> pr_base_branch -> base_branch -> "main", so leaving it blank
    # keeps the sensible behaviour with no configuration at all.
    live_branch: str = ""
    # Which transport the ingestion pipeline clones with when it only knows a
    # repo by its owner/name slug (see
    # :mod:`backend.ticket_ingestion.clone_transport`). One of GIT_TRANSPORTS;
    # blank = unset, which falls through the resolution chain to "auto".
    # NOT a rewrite of `url` — that spelling is always used verbatim.
    git_transport: str = ""
    # THE fast-track default for new sessions (the New dialog and Start
    # together start on it): one of "commit" / "push" / "pr" / "merge", or
    # "off". Blank = the built-in default ("pr").
    fasttrack_depth: str = ""
    # THE default route for a new session (1.0, SPEC §7.3 / §9.3: Settings ›
    # Routes & checks › Default route for new sessions): a saved route's id
    # (``builtin:lane-push``, ``p_7f3a2c``…) or ``"none"`` (Just the agent).
    # Blank = Just the agent. Deliberately NOT migrated from
    # ``fasttrack_depth`` above: in 0.x that value seeded only batches and
    # ticket runs ("New sessions start at Agent only"), so a single new
    # session of an updating user starts exactly where it always started.
    # ``fasttrack_depth`` keeps its meaning (the route a batch starts on,
    # read as a route by core.lanes.saved_routes).
    default_route: str = ""
    # Comma-separated pre-commit hook IDs (NOT display names) whose failure the
    # fast-track driver may retry, and then skip via ``SKIP=`` on a final
    # attempt. Exists because the hooks that fail spuriously live in the repos
    # being worked on, not in this one — an index-rebuilding hook with a corrupt
    # index blocks a commit forever, while a test hook failing must always stop.
    # Test and secret-scanning hooks are refused at the consumer (NEVER_SKIP).
    precommit_retry_hooks: str = ""
    # When fast-track stops on something the AGENT can fix — a pre-commit hook
    # or the verification check failed, CI failed, the PR conflicts with its
    # base — type a short note into that agent saying what failed and to fix
    # it (or to tell the user when it is a conflict that needs their call).
    # Defaults on, so only the OFF state is ever written.
    fasttrack_failure_notes: bool = True
    # Settings › Routes & checks "Ask me before it ships" (SPEC §9.3): where
    # the New dialog's toggle of the same name starts. Off (0.24's start: the
    # toggle always started unticked); a session's own toggle still wins.
    ship_ask_first: bool = False
    #: The repos Verify tracks, as ``owner/name`` slugs — the same spelling
    #: :attr:`GithubSettings.repos` uses, because it is the same kind of thing: a
    #: GitHub repo somebody CONFIGURED by typing its name. MEMBERSHIP IS THE
    #: OPT-IN. There is no separate ``auto`` flag: a repo gets automatic test
    #: plans because a person put it on this list, exactly as a repo in
    #: ``github.repos`` is watched by virtue of being there, and a list whose
    #: entries could each be individually switched off would be two settings
    #: pretending to be one.
    #:
    #: This REPLACED a map keyed by absolute repo root that Verify populated by
    #: discovering the repos behind open sessions. A path was the wrong identity
    #: twice over: the same repo is a different key in every clone and every
    #: worktree, so a live branch configured on one checkout was invisible from
    #: the next, and the list grew a row for every directory anybody had ever
    #: opened a session on — a settings file that filled itself in with things
    #: nobody asked for. A slug is the repo, wherever it happens to be checked
    #: out on this machine.
    #:
    #: Stored as the user typed it and compared case-insensitively: GitHub
    #: preserves the case of a slug but does not distinguish it, so
    #: ``MindFlock/app`` and ``mindflock/app`` are one repo (see
    #: ``test_plans.repo_slug``).
    #:
    #: A checkout with no GitHub origin cannot be named here at all — there is no
    #: slug to type. Its opt-in is the repo's own committed ``.mindflock.toml``
    #: (``[workspace] verify_on_push``), which is path-based, travels with the
    #: code, and is OR'd with this list; neither can switch the other off.
    verify_repos: List[str] = field(default_factory=list)
    #: Master pause for the whole Verify feature, and the sidebar bar's switch.
    #:
    #: Off means MindFlock does nothing about verification ON ITS OWN: no plan is
    #: written when a branch lands (``server._verify_auto_for``), and a plan a
    #: push wrote is not watched, written or moved to ``due`` by the loop. A
    #: checklist somebody ASKED for — a route's Verify stop, the Verify button,
    #: an empty or branch checklist — is still followed until its work ships
    #: (``test_plans.is_asked_for``, ``test_plans_driver._plans_to_follow``):
    #: the switch never strands a check that was asked for. Nothing is deleted and nothing is
    #: forgotten — the tracked repos, the plans and their recorded answers all
    #: survive, and turning it back on resumes exactly where it stopped. This is
    #: the twin of ``github.enabled``, and it pauses the same KIND of thing: the
    #: automatic half.
    #:
    #: It deliberately does NOT block a person asking for something by hand —
    #: Write plan, Run, and answering a step all still work while it is off, the
    #: same way a forced PR review does. A switch that disabled the buttons too
    #: would mean "off" had two meanings, and the one people actually want is
    #: "stop doing things without me".
    #:
    #: Defaults ON because the real gate is membership: with no repo on
    #: ``verify_repos`` and no committed ``verify_on_push``, nothing happens
    #: anyway. Defaulting it off would have added a second, invisible reason for
    #: a repo somebody DID add to stay silent.
    verify_enabled: bool = True
    #: Whether writing a checklist may read the session's own conversation as
    #: context.
    #:
    #: On by default because it is what makes a checklist about the WORK rather
    #: than about the diff — the transcript is where "we were adding a parked-page
    #: gate for the collage service" lives, and a diff alone cannot say it. Off is
    #: for a machine where people paste credentials or third-party material into
    #: the pane: the conversation is the one input to this feature that nobody
    #: reviewed before it was written, and it is admitted into a store that
    #: outlives its session. What reaches the prompt is already filtered hard
    #: (recency-biased, per-turn size cap, output-contract and credential shapes
    #: dropped whole — see ``test_plans._filter_conversation``); this is the
    #: switch for not doing it at all.
    #:
    #: Flock-wide and not per repo, on purpose: the hazard is about what gets
    #: typed into panes on THIS machine, not about a repository. Distinct from
    #: :attr:`verify_enabled`, which pauses the whole feature.
    verify_use_conversation: bool = True
    #: Minutes between work MERGING and it being worth checking — the flock-wide
    #: default, overridable per repo (``verify_repo_settings[slug]``).
    #:
    #: Merged is not deployed. Ancestry against the live branch is a git fact and
    #: it is true the instant a PR lands, while the thing a checklist actually
    #: tests is a running service that a pipeline has not reached yet. Marking a
    #: checklist due in that window is worse than marking it late: somebody
    #: checks, sees the old behaviour, and records a FAIL against correct code —
    #: which is the one outcome the whole surface cannot survive.
    #:
    #: Five minutes because that is roughly the shortest real deploy and a
    #: too-short wait fails in the dangerous direction; a repo that takes longer
    #: says so on its card. Zero restores the old behaviour (due the moment it
    #: merges) for a repo where merging IS shipping.
    deploy_delay_minutes: int = 5
    #: Per-repo Verify overrides, keyed by a slug in ``verify_repos``:
    #: ``{"owner/name": {"live_branch": str, "prompt": str}}``. The twin of
    #: :attr:`GithubSettings.repo_settings`, and split out from the list for the
    #: same reason: the dialog draws one card per repo, so anything a card can
    #: edit has to be storable per repo, while the list itself stays a plain list
    #: of names that any other reader can use without understanding the blocks.
    #:
    #: ``live_branch`` OVERRIDES the flat ``live_branch`` above. "What counts as
    #: shipped" is a per-repo fact — ``main`` in one repo, ``staging`` in the
    #: next, ``release`` in a third — so one flock-wide branch is wrong the moment
    #: a user works in two repos, and a plan that came due against the wrong
    #: branch is worse than no plan. Blank/absent = inherit the chain (see
    #: ``test_plans.resolve_live_branch``).
    #:
    #: ``prompt`` is optional standing instructions folded into THIS repo's
    #: generation prompt. It exists because the useful thing to say is usually
    #: repo-shaped and repetitive — "the UI runs on :3000", "always check the
    #: migration ran", "ignore the vendored directory" — and re-typing it into
    #: every plan is how it stops being said. Capped at
    #: :data:`VERIFY_PROMPT_MAX`, and subordinate to the prompt's output
    #: contract: see ``test_plans.build_generation_prompt``.
    #:
    #: ``environments`` is the repo's list of places a Verify stop can check:
    #: ``[{"name", "reach", "branch", "deploy_minutes"}]`` — a sandbox that only
    #: takes squash PRs, a staging site, a canary. The block's own
    #: ``target``/``live_branch``/``deploy_delay_minutes`` are the implicit one
    #: named ``live`` (``test_plans.environments``), and a listed ``live``
    #: overrides it. Normalized by :func:`_verify_environments`.
    verify_repo_settings: Dict[str, dict] = field(default_factory=dict)
    #: Per-repo "prepare a new worktree" recipe, the user's half of the one a
    #: repo commits in ``.mindflock.toml`` (``web.core.worktree_setup``):
    #: ``{"<owner/name or /abs/repo/path>": {"setup_commands": [str],
    #: "copy_untracked": [str], "dependencies": "auto"|"install"|"off"}}``.
    #: Keyed by slug like the blocks above, or by the source checkout's
    #: absolute path for a repo with no forge remote. Commands here run after
    #: the repo's own; ``dependencies`` here wins over the repo's.
    worktree_setup: Dict[str, dict] = field(default_factory=dict)
    #: Per-project "Default route" (Settings › a project's page, SPEC §9.3):
    #: ``{"owner/name": "<route id>"}``, the route New picks for a session in
    #: that repo over :attr:`default_route`. Absent = your default. Keyed by
    #: slug like ``repo_branches``; a route since deleted reads as absent
    #: (``core.lanes`` / the New dialog check it against the saved routes).
    repo_routes: Dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d: dict = {}
        if self.url:
            d["url"] = self.url
        if self.workspace_dir:
            d["workspace_dir"] = self.workspace_dir
        if self.base_branch:
            d["base_branch"] = self.base_branch
        if self.pr_base_branch:
            d["pr_base_branch"] = self.pr_base_branch
        if self.repo_branches:
            d["repo_branches"] = {k: dict(v) for k, v in self.repo_branches.items()}
        if self.repo_routes:
            d["repo_routes"] = dict(self.repo_routes)
        # Blank stays unwritten here too: an emitted "" would pin the empty
        # string and cut the live_branch -> pr_base_branch -> base_branch ->
        # "main" chain off at its first link.
        if self.live_branch:
            d["live_branch"] = self.live_branch
        if self.git_transport:
            d["git_transport"] = self.git_transport
        # Emit-on-deviation, like every field above: writing a blank would PIN
        # the blank and stop the config.toml layer from supplying a value.
        if self.fasttrack_depth:
            d["fasttrack_depth"] = self.fasttrack_depth
        if self.default_route:
            d["default_route"] = self.default_route
        if self.precommit_retry_hooks:
            d["precommit_retry_hooks"] = self.precommit_retry_hooks
        if not self.fasttrack_failure_notes:
            d["fasttrack_failure_notes"] = False
        if self.ship_ask_first:
            d["ship_ask_first"] = True
        # Same emit-on-deviation rule as `github.repos` / `github.repo_settings`,
        # whose shape these two copy: an empty list and an empty map are not
        # written at all, and the coercer below has already dropped every block
        # that overrides nothing — so a repo the user only added (and never
        # customized) costs one string, not a row of blanks.
        if self.verify_repos:
            d["verify_repos"] = list(self.verify_repos)
        # Emitted only when it deviates from the default, like every other flag
        # here — but note the polarity: this one defaults TRUE, so what gets
        # written is the OFF state. A file with no key means "on".
        if not self.verify_enabled:
            d["verify_enabled"] = False
        # Same polarity as verify_enabled above: defaults true, so only the OFF
        # state is ever written.
        if not self.verify_use_conversation:
            d["verify_use_conversation"] = False
        # Written only when it deviates, like every other default here — but this
        # one is a number, so "deviates" is != rather than falsiness: 0 is a
        # meaningful, deliberate value (merging IS shipping here) and must
        # survive a round trip.
        if self.deploy_delay_minutes != 5:
            d["deploy_delay_minutes"] = self.deploy_delay_minutes
        if self.verify_repo_settings:
            # One level deeper than a dict() copy: ``environments`` is a list of
            # maps, and handing the caller our own list is how an edit to a
            # serialized copy would reach back into the loaded settings.
            d["verify_repo_settings"] = {
                k: {
                    kk: ([dict(e) for e in vv] if isinstance(vv, list) else vv)
                    for kk, vv in v.items()
                }
                for k, v in self.verify_repo_settings.items()
            }
        if self.worktree_setup:
            d["worktree_setup"] = {
                k: {
                    kk: (list(vv) if isinstance(vv, list) else vv)
                    for kk, vv in v.items()
                }
                for k, v in self.worktree_setup.items()
            }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "RepositorySettings":
        return cls(
            url=str(d.get("url", "") or ""),
            workspace_dir=str(d.get("workspace_dir", "") or ""),
            base_branch=str(d.get("base_branch", "") or ""),
            pr_base_branch=str(d.get("pr_base_branch", "") or ""),
            repo_branches=_repo_branches(d.get("repo_branches")),
            repo_routes=_repo_routes(d.get("repo_routes")),
            live_branch=str(d.get("live_branch", "") or ""),
            git_transport=_git_transport(d.get("git_transport")),
            fasttrack_depth=str(d.get("fasttrack_depth", "") or ""),
            default_route=str(d.get("default_route", "") or "").strip(),
            precommit_retry_hooks=str(d.get("precommit_retry_hooks", "") or ""),
            fasttrack_failure_notes=d.get("fasttrack_failure_notes", True) is not False,
            ship_ask_first=d.get("ship_ask_first") is True,
            verify_repos=_str_list(d.get("verify_repos")),
            verify_repo_settings=_verify_repo_settings(d.get("verify_repo_settings")),
            # Absent => on. Only an explicit `false` pauses it, so a settings
            # file written before this flag existed keeps behaving as it did.
            verify_enabled=d.get("verify_enabled", True) is not False,
            verify_use_conversation=d.get("verify_use_conversation", True) is not False,
            deploy_delay_minutes=_non_negative_int(d.get("deploy_delay_minutes"), 5),
            worktree_setup=_worktree_setup(d.get("worktree_setup")),
        )


@dataclass
class GithubSettings:
    """The ``[github]`` block — the automated PR-review + issue-handling features.

    When ``enabled``, the ingestion pipeline polls every repo in ``repos`` for
    the user's own open PRs against ``base_branch`` and auto-runs a coding
    session to handle review comments. ``min_age_minutes`` /
    ``poll_interval_seconds`` / ``skip_authors`` tune that loop; all are optional
    and fall through to the engine defaults (15 min / 60 s / none) when unset.

    ``issues_enabled`` gates the sibling issue-handling loop: newly opened
    issues in ``issue_repos`` (its OWN repo list, independent of PR review's
    ``repos``) are picked up (with their comments) and a coding session
    starts work on each in a fresh branch. Unlike ``enabled`` (unset counts
    as on), issue handling is opt-in — unset counts as OFF. It has its OWN
    tuning knobs too — ``issue_min_age_minutes`` / ``issue_poll_interval_seconds``
    / ``issue_skip_authors`` — independent of PR review's; all optional and
    falling through to the same engine defaults (15 min / 60 s / none).

    ``repos`` is the list of ``owner/name`` repos PR review watches;
    ``issue_repos`` is the list issue handling watches. ``token`` (the GitHub
    credential) is shared by both — it authenticates the same account.

    ``repo_settings`` / ``issue_repo_settings`` carry PER-REPO overrides of the
    knobs above, keyed by the repo slug. They exist because the Intake tab
    presents each watched repo as its own card — one repo can want a different
    agent CLI, base branch or grace period than the next — and a card that
    could only edit a screen-wide value would be lying about its scope. The
    flat fields stay the DEFAULT every repo inherits; an override is only what
    a card was explicitly given (see :func:`_repo_overrides`).
    """

    token: str = ""  # SECRET
    base_branch: str = ""
    enabled: Optional[bool] = None
    issues_enabled: Optional[bool] = None
    min_age_minutes: Optional[int] = None
    poll_interval_seconds: Optional[int] = None
    skip_authors: List[str] = field(default_factory=list)
    repos: List[str] = field(default_factory=list)
    issue_repos: List[str] = field(default_factory=list)
    # Issue-handling tuning, independent of the PR-review knobs above.
    issue_min_age_minutes: Optional[int] = None
    issue_poll_interval_seconds: Optional[int] = None
    issue_skip_authors: List[str] = field(default_factory=list)
    # Coding-CLI provider name PR-review sessions run ("claude", "codex", …).
    # Empty = fall back to engine.agent, then the resolved default. Separate
    # from ``issue_agent`` because reviewing your own PR and taking a fresh
    # issue are different jobs people reasonably want different CLIs for.
    agent: str = ""
    #: Same, for issue-handling sessions. Independent of ``agent`` exactly as
    #: ``issue_repos`` is independent of ``repos``.
    issue_agent: str = ""
    #: ``{"owner/name": {agent?, base_branch?, min_age_minutes?, skip_authors?,
    #: depth?, plan?}}`` — per-repo overrides of the PR-review knobs (``plan``:
    #: the flight plan its items fly, docs/flights.md). Absent key = inherit.
    repo_settings: Dict[str, dict] = field(default_factory=dict)
    #: The issue-handling twin, keyed by a repo in ``issue_repos``.
    #: ``base_branch`` is accepted but unused (issue work branches off the
    #: repo's own default), and dropped rather than silently honoured.
    issue_repo_settings: Dict[str, dict] = field(default_factory=dict)
    #: The device (its fleet key) that runs PR review and issue handling for
    #: the whole group of the user's devices. SYNCED, so every device agrees:
    #: every field above follows the person across their devices, and without
    #: one shared answer each of them would review the same PRs. ``""`` (or a
    #: device that isn't a live member any more) = the live member with the
    #: lowest key runs them (``settings_hooks.automation_here``); a lone
    #: device always does. Admitting a device fills it in.
    automation_device: str = ""
    #: A GitHub OAuth App's client id (public, not a secret), turning Setup's
    #: "Connect GitHub" into GitHub's device flow: a code to type at
    #: github.com/login/device, no token to copy. ``""`` = none registered;
    #: Setup then falls back to the build's ``DEFAULT_GITHUB_OAUTH_CLIENT_ID``
    #: (:mod:`backend.web.core.github_auth`), and with that empty too drives
    #: ``gh auth login --web`` or links to a pre-filled token page.
    #: ``MINDFLOCK_GITHUB_CLIENT_ID`` (``mindflock serve --github-client-id``)
    #: wins over it. SYNCED, like the token it produces.
    oauth_client_id: str = ""

    def repo_list(self) -> List[str]:
        """Effective ``owner/name`` repos to watch (blanks stripped)."""
        return [r.strip() for r in (self.repos or []) if r and r.strip()]

    def issue_repo_list(self) -> List[str]:
        """Effective ``owner/name`` repos issue handling watches."""
        return [r.strip() for r in (self.issue_repos or []) if r and r.strip()]

    def to_dict(self) -> dict:
        d: dict = {}
        if self.token:
            d["token"] = self.token
        if self.base_branch:
            d["base_branch"] = self.base_branch
        if self.enabled is not None:
            d["enabled"] = self.enabled
        if self.issues_enabled is not None:
            d["issues_enabled"] = self.issues_enabled
        if self.min_age_minutes is not None:
            d["min_age_minutes"] = self.min_age_minutes
        if self.poll_interval_seconds is not None:
            d["poll_interval_seconds"] = self.poll_interval_seconds
        if self.skip_authors:
            d["skip_authors"] = list(self.skip_authors)
        if self.repos:
            d["repos"] = list(self.repos)
        if self.issue_repos:
            d["issue_repos"] = list(self.issue_repos)
        if self.issue_min_age_minutes is not None:
            d["issue_min_age_minutes"] = self.issue_min_age_minutes
        if self.issue_poll_interval_seconds is not None:
            d["issue_poll_interval_seconds"] = self.issue_poll_interval_seconds
        if self.issue_skip_authors:
            d["issue_skip_authors"] = list(self.issue_skip_authors)
        if self.agent:
            d["agent"] = self.agent
        if self.issue_agent:
            d["issue_agent"] = self.issue_agent
        if self.repo_settings:
            d["repo_settings"] = {k: dict(v) for k, v in self.repo_settings.items()}
        if self.issue_repo_settings:
            d["issue_repo_settings"] = {
                k: dict(v) for k, v in self.issue_repo_settings.items()
            }
        if self.automation_device:
            d["automation_device"] = self.automation_device
        if self.oauth_client_id:
            d["oauth_client_id"] = self.oauth_client_id
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "GithubSettings":
        return cls(
            token=str(d.get("token", "") or ""),
            base_branch=str(d.get("base_branch", "") or ""),
            enabled=_opt_bool(d.get("enabled")),
            issues_enabled=_opt_bool(d.get("issues_enabled")),
            min_age_minutes=_opt_int(d.get("min_age_minutes")),
            poll_interval_seconds=_opt_int(d.get("poll_interval_seconds")),
            skip_authors=_str_list(d.get("skip_authors")),
            repos=_str_list(d.get("repos")),
            issue_repos=_str_list(d.get("issue_repos")),
            issue_min_age_minutes=_opt_int(d.get("issue_min_age_minutes")),
            issue_poll_interval_seconds=_opt_int(d.get("issue_poll_interval_seconds")),
            issue_skip_authors=_str_list(d.get("issue_skip_authors")),
            agent=str(d.get("agent", "") or ""),
            issue_agent=str(d.get("issue_agent", "") or ""),
            repo_settings=_repo_overrides(d.get("repo_settings")),
            issue_repo_settings={
                # base_branch is meaningless for issue work — an issue session
                # branches off the repo's own default — so it is not carried.
                repo: {k: v for k, v in block.items() if k != "base_branch"}
                for repo, block in _repo_overrides(d.get("issue_repo_settings")).items()
                if any(k != "base_branch" for k in block)
            },
            # (A device-local ``run_here`` from a pre-release build is ignored.)
            automation_device=str(d.get("automation_device", "") or "").strip(),
            oauth_client_id=str(d.get("oauth_client_id", "") or "").strip(),
        )


@dataclass
class EngineSettings:
    """The optional engine block (config.toml's ``[mindflock]`` section)."""

    enabled: Optional[bool] = None
    mode: str = ""  # worktree | clone
    open_cursor: Optional[bool] = None
    skip_permissions: Optional[bool] = None
    # Coding-CLI provider name ingested sessions run when their ticketing source
    # names none. Empty = the engine's configured default program.
    agent: str = ""
    # Most ingested ticket sessions alive at once; the pipeline holds further
    # tickets in its queue until one ends. None = unset, 0 = no limit.
    max_sessions: Optional[int] = None

    def to_dict(self) -> dict:
        d: dict = {}
        if self.enabled is not None:
            d["enabled"] = self.enabled
        if self.mode:
            d["mode"] = self.mode
        if self.open_cursor is not None:
            d["open_cursor"] = self.open_cursor
        if self.skip_permissions is not None:
            d["skip_permissions"] = self.skip_permissions
        if self.agent:
            d["agent"] = self.agent
        if self.max_sessions is not None:
            d["max_sessions"] = self.max_sessions
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "EngineSettings":
        return cls(
            enabled=_opt_bool(d.get("enabled")),
            mode=str(d.get("mode", "") or ""),
            open_cursor=_opt_bool(d.get("open_cursor")),
            skip_permissions=_opt_bool(d.get("skip_permissions")),
            agent=str(d.get("agent", "") or ""),
            max_sessions=_opt_nonneg_int(d.get("max_sessions")),
        )


@dataclass
class UiSettings:
    # Lines per wheel notch, in thirds of a line (0.3333 … 3) — fractional, so
    # not an int: a whole value stays an int on disk. The live value is the
    # scroll-speed FILE (web/core/terminal.py); this copy is what syncs.
    scroll_speed: Optional[float] = None
    # The phone's own scroll speed (/m touch scrollback): lines scrolled per
    # terminal row the finger drags, whole lines 1 … 8. None = the default
    # (MOBILE_SCROLL_SPEED_DEFAULT, how the phone felt before it had its own
    # setting). Independent of scroll_speed: the phone divides the desktop's
    # lines per wheel tick back out (mobile.js touchScrollTicks).
    mobile_scroll_speed: Optional[int] = None
    # The one Terminal font size (px, whole, TERMINAL_FONT_SIZE_MIN … MAX) every
    # xterm uses, on the grid and in windows. None = TERMINAL_FONT_SIZE_DEFAULT.
    terminal_font_size: Optional[int] = None
    cursor_autoadopt: Optional[bool] = None
    # Appearance themes (Settings → Appearance): accent preset name and surface
    # (background/panel/border/text) preset name. Empty = built-in defaults.
    # Persisted server-side so desktop and mobile (/m) share the same look; the
    # values are plain preset names — the actual colors live in theme.css.
    accent: str = ""
    surface: str = ""
    # The three bars' optional items (SPEC §5.1 "All three bars"): the
    # right-click "Show in the bar" ticks, ``{"items": {item_id: shown}}``.
    # None = never set (every item at its default). Synced like the other UI
    # prefs; the browser keeps the item ids (frontend/src/state/bars.ts).
    bars: Optional[dict] = None
    # Density (SPEC §4.2, Settings › Appearance › Density): "comfortable" or
    # "compact" (30 px rows, 12 px body, 24 px tile head). Empty = never set,
    # which is Comfortable. The browser applies it (frontend/src/state/density.ts).
    density: str = ""
    # Settings › Experimental (SPEC §9.7): ``{"items": {experiment_id: on}}``.
    # None = never set: the server seeds it once from what this computer
    # already used (backend/web/core/experimental.py), so an updating user
    # keeps what they had and a new install starts with everything off.
    # Per computer (settings_sync LOCAL), like the section's norm.
    experimental: Optional[dict] = None
    # Appearance › Layout's optional row items (SPEC §12.0, OD-80): the state
    # word and the running time on sidebar rows, ``{"items": {id: on}}``.
    # None = never set (all off). The bar items live in ``bars``.
    row_items: Optional[dict] = None

    def to_dict(self) -> dict:
        d: dict = {}
        if self.scroll_speed is not None:
            d["scroll_speed"] = self.scroll_speed
        if self.mobile_scroll_speed is not None:
            d["mobile_scroll_speed"] = self.mobile_scroll_speed
        if self.terminal_font_size is not None:
            d["terminal_font_size"] = self.terminal_font_size
        if self.cursor_autoadopt is not None:
            d["cursor_autoadopt"] = self.cursor_autoadopt
        if self.accent:
            d["accent"] = self.accent
        if self.surface:
            d["surface"] = self.surface
        if self.bars is not None:
            d["bars"] = {"items": dict(self.bars.get("items") or {})}
        if self.density:
            d["density"] = self.density
        if self.experimental is not None:
            d["experimental"] = _flags_out(self.experimental)
        if self.row_items is not None:
            d["row_items"] = _flags_out(self.row_items)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "UiSettings":
        return cls(
            scroll_speed=_opt_speed(d.get("scroll_speed")),
            mobile_scroll_speed=_opt_mobile_scroll_speed(d.get("mobile_scroll_speed")),
            terminal_font_size=_opt_terminal_font_size(d.get("terminal_font_size")),
            cursor_autoadopt=_opt_bool(d.get("cursor_autoadopt")),
            accent=str(d.get("accent") or ""),
            surface=str(d.get("surface") or ""),
            bars=_opt_bars(d.get("bars")),
            density=_opt_density(d.get("density")),
            experimental=_opt_flags(d.get("experimental")),
            row_items=_opt_flags(d.get("row_items")),
        )


@dataclass
class PlatformSettings:
    """OS-integration knobs (IDE / WSL / Windows Terminal). Empty = use
    built-in defaults ("cursor" / "Ubuntu" / "wt.exe")."""

    wsl_distro: str = ""
    wt_command: str = ""
    #: Editor CLI used to open workspaces (e.g. "cursor", "code", "windsurf").
    #: Resolved by :mod:`backend.config.ide`; empty = Cursor.
    ide_command: str = ""

    def to_dict(self) -> dict:
        d: dict = {}
        if self.wsl_distro:
            d["wsl_distro"] = self.wsl_distro
        if self.wt_command:
            d["wt_command"] = self.wt_command
        if self.ide_command:
            d["ide_command"] = self.ide_command
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PlatformSettings":
        return cls(
            wsl_distro=str(d.get("wsl_distro", "") or ""),
            wt_command=str(d.get("wt_command", "") or ""),
            ide_command=str(d.get("ide_command", "") or ""),
        )


#: Flock mode's request (``general.workers_request``): what a session is told
#: on each prompt while the person wants MindFlock workers by default
#: (:mod:`backend.web.core.flock_mode`). ``{model}`` is replaced by
#: ``general.workers_model``.
DEFAULT_WORKERS_REQUEST = (
    "Use MindFlock workers for this: spawn as many MindFlock agents as the work "
    "needs (model {model}), each fenced to disjoint files with a self-contained "
    "brief; wait for them, review and merge their branches, then report. Do the "
    "small connecting pieces yourself."
)
#: The model Flock mode's request names for the workers (``general.workers_model``).
DEFAULT_WORKERS_MODEL = "claude-opus-5-5"
#: What "Workers on every prompt" adds while ``general.workers_decide`` is on
#: (the default): the agent places each prompt — here, across workers, or as a
#: separate session on its own branch — instead of always splitting.
#: ``{workers}`` is replaced by the filled-in workers request. ONE line: a CLI
#: with no prompt hook gets it typed, and a newline there would submit early.
DEFAULT_WORKERS_DECIDE = (
    "MindFlock workers are on for this session. Before you start, decide where "
    "this prompt belongs. (1) Part of what this session is already doing, and "
    "small: do it here. (2) Part of it, but large or splittable: {workers} "
    "(3) A separate idea that does not need this branch's unfinished work (on "
    "the base branch itself, anything beyond a small fix): keep it off this "
    "branch. Start it with spawn_session(separate=true) and a title naming the "
    "idea, so it gets its own worktree and branch off the base branch; write "
    "its brief to stand alone, with what the person is going for. Say in one "
    "line where it went and carry on here; when it reports, review its diff "
    'and leave it on its own branch (ship_session depth "pr" if that is how '
    "the person ships), never merged into yours; once it is pushed or its PR "
    "is open it closes itself and the PR is yours to carry. Not sure between "
    "here and separate: stay here and say so."
)


@dataclass
class GeneralSettings:
    """Cross-cutting knobs that don't belong to one integration.

    ``session_budget_usd``: per-session cost guardrail (J5). When a session's
    estimated cost crosses this figure the server emits a one-shot
    ``session.budget_exceeded`` event on the bus (toast / notify addon / shell
    hooks). ``None`` or ``0`` = guardrail off.

    ``window_budget_usd``: the user's estimate of their plan's rolling-window
    allowance in API-equivalent dollars — the denominator for the header's
    best-effort "% used" on subscription plans. ``None``/``0`` = unknown (the
    UI shows only the reset countdown, never a made-up percent).

    ``auth_token``: shared bearer token for the web server's auth gate
    (:mod:`backend.web.core.auth`). Auto-generated + persisted here on first
    tailnet start when nothing is configured; treated as a SECRET (masked on
    read, keep-on-empty on write) by the settings addon.

    ``auth_mode``: user's explicit choice for the auth gate — ``"on"`` (always
    require the token), ``"off"`` (never), or ``"auto"``/``""`` (the default:
    on only when the server is exposed beyond localhost). Overrides the
    exposed-mode heuristic; the ``MINDFLOCK_AUTH`` env var still wins over it.

    ``tailnet_trusted_logins``: Tailscale login names whose UNTAGGED devices
    skip the access token (:mod:`backend.web.core.tailnet_trust`). Empty (the
    default) = off. Stored lower-cased and de-duplicated.

    ``setup``: the first-run checklist (:mod:`backend.web.core.setup_steps`),
    ``{tools, agent_login, repo, github, tracker, phone}`` each ``{"done": bool,
    "at": iso|null}`` (the three optional ones also ``"skipped": bool``). Written
    only by the backend's own hooks (the doctor, the first session create, a
    GitHub credential, the first ticket source, a phone QR fetch, the skip
    route) and only forwards. Empty
    until something is done; stored per device.

    ``devices_anywhere``: "Reach my devices from anywhere (no Tailscale
    needed)" — Settings → Your devices. On: this device runs a private
    Cloudflare quick tunnel and leaves its address, encrypted with the group's
    key, in the user's own private GitHub repo, and finds the other devices
    the same way (:mod:`backend.web.core.devices_anywhere`,
    ``docs/devices-anywhere.md``). Off by default; per device, never synced.

    ``session_search``: "Search past sessions" — Settings → General.
    On: :mod:`backend.web.core.session_search` keeps a full-text index of
    the user and assistant turns of this device's Claude Code / Codex
    conversations in ``<config dir>/session-search/index.sqlite3`` (a second
    copy of that text). Off (the default): nothing is read, and turning it
    off deletes the index. Set through ``PUT /api/session-search/settings``;
    per device, never synced (each device indexes its own sessions).

    ``phone_pairing``: "Each phone signs in on its own" — Settings → Your
    phone. On (and the sign-in gate on): the phone link carries a one-time
    ticket instead of the access token, each phone trades it for a sign-in
    of its own, and the gate accepts those sign-ins
    (:mod:`backend.web.core.mobile_access`, ``auth.phone_pairing_on``). Off
    (the default): links carry the token as before and paired phones' own
    sign-ins are not accepted (their list is kept). Set through
    ``PUT /api/mobile/pairing``; per device, never synced (each device's gate
    is its own).

    ``onboarded``: DERIVED — ``True`` exactly when ``setup.repo.done``. Kept as
    a field so settings sync and every existing reader keep working; a store
    that still carries the old standalone ``onboarded: true`` is migrated on
    load (``repo`` becomes done; the doctor marks ``tools`` / ``agent_login``
    on its next run). Nothing writes it directly any more.

    ``last_repo_path``: the folder the most recent session (or init-wizard run)
    was based on, written by the create-session path. It seeds the New Session
    dialog's folder field and tops the repo-suggestion list
    (:mod:`backend.web.core.repo_picker`), so the second session in a repo is one
    click instead of another walk down the folder tree. Purely a convenience
    hint — nothing resolves through it, and a stale path is dropped rather than
    offered once the folder is gone.

    ``remote_control``: whether OTHER MindFlock devices on the tailnet may
    control this one (:mod:`backend.web.core.remote`) — ``"on"`` allows it,
    ``""``/``"off"`` (the default) refuses remote-flagged requests and
    advertises ``remote_control: false`` in the discovery hello. The
    controller-side device tokens are NOT stored here (they live in
    ``remote_devices.json`` next to the state file, outside the settings
    document, so they never transit the settings GET).

    ``serve_mode``: the server bind mode used when no explicit mode is given
    (CLI arg / ``CS_WEB_MODE``) — ``"tailscale"`` binds 0.0.0.0 for phone
    access, ``""``/``"local"`` binds 127.0.0.1. This is what makes the
    Settings → Your phone toggle stick across restarts: the desktop app's
    auto-start runs a bare ``mindflock serve``, which falls back to this.

    ``shared_link``: the Tailscale Service name this device answers the shared
    phone link on (``"mindflock"`` → ``https://mindflock.<tailnet>.ts.net/m``),
    ``""`` (the default) for none. Every device with the same name advertises
    the same service, so the phone keeps one URL and Tailscale routes it to
    whichever of them is up (:mod:`backend.web.core.shared_link`).

    ``ingestion_autostart``: the last state the ticket-ingestion toggle was
    set to (written by ``/api/mindflock/start|stop``). ``True`` makes the
    web server start the pipeline on boot, so a reboot restores the toggle
    to where the user left it; ``None`` (never toggled) / ``False`` = stay
    stopped.

    ``intake_paused``: LEGACY. What Intake's former **Pause intake** turned
    off — a list of ``"tickets"`` / ``"prs"`` / ``"issues"`` — while paused;
    ``None`` (the default) when not. The control was removed and the web UI
    neither reads nor writes this any more: whatever a pause turned off simply
    shows as off. Still parsed and round-tripped so a store an older build
    wrote loads unchanged (and an older build on this machine still finds its
    record). Per device, like ``ingestion_autostart``; never synced.

    ``setup_devices``: the answer to Setup's "First computer, or join one you
    already have?" (``"first"`` | ``"join"``; ``""`` = not asked yet). It
    orders the first-run plan (:mod:`backend.onboarding`): joining brings the
    default agent, the GitHub token and ticket sources, so those steps wait
    for it. Per device — every computer answers it for itself.

    ``resume_on_usage_reset``: whether a session parked on a usage-limit screen
    is nudged to carry on once the window reopens. The prompt queue has always
    done this for sessions with something queued (``wait_for_limit``); this
    extends it to sessions that ran out mid-task with an empty queue, which
    otherwise sit on the limit screen until a human comes back. ``None``
    (never set) reads as ON — the whole point of the limit gate is that running
    out is temporary. ``False`` turns it off.

    ``save_scrollback`` ("Keep each agent's earlier output after a restart"):
    whether the server saves each agent pane's text to
    ``~/.mindflock/scrollback/`` when it changed and prints it, dimmed under a
    dated divider, into the pane the session next starts in
    (:mod:`backend.web.core.scrollback_store`). ``None`` (never set) reads as
    ON; ``False`` stops saving and replaying. ``MINDFLOCK_SCROLLBACK`` wins.
    Per device.

    ``multiplexer`` ("Run sessions in"): what sessions run in on Linux and
    macOS — ``"tmux"``, ``"herdr"``, or ``""`` / ``"auto"`` (tmux if it is
    installed, otherwise herdr; :mod:`backend.muxchoice`). Read when MindFlock
    starts; running sessions are not moved. ``MINDFLOCK_MULTIPLEXER`` wins.
    Per device.

    ``keep_awake`` ("Keep this computer awake while agents work"): ``""`` /
    ``"off"`` (never), ``"auto"`` (a sleep lock while any local session is
    working, let go 90 s after the last) or ``"on"`` (while the server runs)
    — :mod:`backend.web.core.keep_awake`. Linux and macOS only; inside WSL the
    Windows host decides sleep. ``MINDFLOCK_KEEP_AWAKE`` wins. Per device.

    ``revive_on_start`` ("Bring agents back by themselves after a shutdown or
    crash"): whether the server relaunches, in the background after it boots,
    every session whose agent was running when it stopped
    (:mod:`backend.web.core.revive`), and brings back an agent the OOM killer
    took once memory recovers (the auto-revive, rate-limited per session).
    ``None`` (never set) reads as OFF, like ``False``: at boot, a session
    whose agent died in what looks like a CRASH (its exit marker, or memory
    history that ends in distress — ``revive.stop_evidence``) is HELD offline
    (:mod:`backend.web.core.held`) — nothing starts it, not a pane attaching
    nor a queued prompt, until a person presses Start — so a crash can't
    refill memory; one that went down in a plain shutdown (the computer
    turned off) comes back ASLEEP (:mod:`backend.web.core.sleep`, reason
    ``shutdown``) and wakes when a person opens it or sends it something.
    ``True`` opts in to the old behaviour (nothing is held or slept at boot).
    ``POST /api/server/revive-all`` runs the sweep on demand either way.

    ``sleep_idle_minutes``: put an agent to sleep (:mod:`backend.web.core.sleep`
    — its CLI and MCP servers stopped to give their memory back, the session,
    worktree and conversation kept) once its turn has ended and it has sat
    idle, unwatched and with nothing waiting for it this many minutes; it
    wakes, resuming its conversation, as soon as it is opened or sent
    anything. ``None`` (never set) = 45; ``0`` turns sleeping off. While
    memory reads low the wait drops to ``memory_sleep_minutes``.

    ``memory_sleep_minutes``: while memory reads low or critical
    (:mod:`backend.memory_pressure`), agents idle this long are put to sleep,
    longest-idle first, whatever ``sleep_idle_minutes`` says (``0`` there
    turns off only the everyday sleeping). ``None`` = 5; ``0`` turns sleeping
    for memory off.

    ``auto_close_children`` ("Close finished sub-sessions automatically"):
    whether a worker an agent spawned is CLOSED by itself — agent stopped,
    worktree and branch kept, reopenable from Recently closed — once it has
    reported done or failed, sits idle, and its work is merged, has no commits
    of its own, its PR merged or closed, or it is handed to its parent: its
    branch pushed or its PR open at its last commit — the parent carries the
    PR from there (:mod:`backend.web.core.auto_close`).
    ``None`` (never set) reads as ON; ``False`` turns it off. A session's own
    "Keep open" (its ⋯ menu) still wins.

    ``model_downshift`` ("Switch to the next model when one runs out"): when a
    session's newest notice is a limit on ONE model while the plan still has
    room ("your Fable limit resets Nov 30"), MindFlock types the switch to the
    next model down (``/model opus``) and tells the agent to carry on
    (:mod:`backend.web.core.model_downshift`). ``None`` (never set) reads as
    ON; ``False`` turns it off.

    ``auto_close_grace_minutes``: how long such a finished worker stays open
    first, so its parent can still read it, and how long after a person last
    typed into it. ``None`` = 10; at least 1.

    ``memory_low_pct`` / ``memory_critical_pct``: the share of RAM the kernel
    reports available (MemAvailable) at or below which memory reads low /
    critical — a FLOOR, one distress signal among several
    (:mod:`backend.memory_pressure`: PSI stalls, swap-in rate, OOM kills).
    ``None`` = 8 / 4 (was 15 / 7: MemAvailable at 15% of a 26 GB box is
    still 3.9 GB a new agent can have); ``0`` drops that signal (the absolute
    floors and the other signals still count).

    ``long_command_minutes``: how long a command an agent started may run,
    while it keeps using CPU or disk, before the owner is told and offered
    Stop (:mod:`backend.web.core.long_commands`). ``None`` = 5; ``0`` turns
    the watch off.

    ``shell_history_lines``: how many lines of scrollback tmux keeps for a
    session's shell tab (``history-limit`` of the ``…_sh`` tmux session, set
    when the shell is created; :func:`backend.web.core.agent_sessions.
    shell_history_lines`). ``None`` = 20,000 (it was a fixed 100,000: tmux
    holds a pane's history in its own server process for as long as the
    session lives, so thirty noisy shells cost real memory); kept within
    1,000–200,000. An agent's own pane keeps 10,000.

    ``needs_you_expire_days``: a finished card (Ready to check; changed, not
    committed) that nobody touched for this many days leaves Needs you by
    itself, and so does any card whose session is closed
    (:mod:`backend.web.core.needs_you_expiry`). ``None`` = 3; ``0`` turns it
    off (nothing leaves by itself).

    ``fair_share`` ("Make room for new work when the CPU is busy"): while
    the CPU reads busy, a session whose commands kept the CPU busy for
    minutes gets a lower CPU weight (a share, never a cap: it still uses
    every idle cycle) and new or small work gets room
    (:mod:`backend.web.core.fair_share`, docs/scheduling.md). ``None``
    (never set) reads as ON; ``False`` turns it off and puts every weight
    back. ``MINDFLOCK_FAIR_SHARE=0`` wins. Per device.

    ``self_watch`` ("Keep MindFlock's own helpers in check"): MindFlock
    measures the processes it started itself (its server, the shared MCP
    servers, the ticket pipeline, tmux…), restarts a shared MCP server that
    holds far more memory than its kind needs with nothing running, and asks
    you about the rest (:mod:`backend.web.core.self_watch`). ``None`` reads as
    ON; ``False`` is off: no restarts, no items, no notices, no new memory
    ceilings and the ones placed are lifted — the sizes are still measured
    and shown. ``self_watch_budgets_mb`` overrides a kind's budget in MB
    (``{"shared": 2048}``; kinds: server, bridge, shared, session_mcp,
    pipeline, voice, tmux, terminal, other).

    ``max_live_agents`` / ``agent_warmup_mb``: the launch gate
    (:mod:`backend.web.core.launch_gate`). The first is the most live agents
    that automatic starts (an agent's spawned worker, a queued prompt, a
    schedule, a flight, the ticket pipeline) bring the machine to. ``None`` =
    one per 1.2 GB of RAM; ``0`` = no cap. The second is what one agent
    started in the last 90 s is assumed to still take as it grows. ``None`` =
    700. The ``MINDFLOCK_MAX_LIVE_AGENTS`` / ``MINDFLOCK_AGENT_WARMUP_MB`` env
    vars win.

    ``agent_mcp``: whether every session's agent CLI is launched with the
    MindFlock MCP server attached (:mod:`backend.providers.mcp_attach`), so
    agents can list, message, spawn and steer each other. ``None`` (never set)
    reads as ON; ``False`` turns it off for new launches (live sessions keep
    what they started with). The ``MINDFLOCK_AGENT_MCP=0`` env var wins.

    ``agent_mcp_scope``: how far an attached agent may MANAGE other sessions —
    ``"readonly"``, ``"children"`` (the default, also for ``""``: only the
    sessions it spawned and their descendants) or ``"all"``. Reading the flock
    and messaging are not gated by it beyond ``readonly``. Unknown values read
    as ``""``.

    ``mcp_shared_servers``: names of the user's own stdio MCP servers (from
    their Claude config) that run ONCE per machine in the shared-MCP bridge
    instead of once per agent window (:mod:`backend.providers.mcp_share`).
    ``[]`` (the default) shares nothing. Per device. MindFlock's own server is
    never shareable (it carries each session's identity); the
    ``MINDFLOCK_MCP_SHARE=0`` env var turns sharing off. Read at launch.

    ``agent_max_children`` / ``agent_max_spawn_depth`` / ``agent_max_spawned``:
    the spawn guard-rails (``backend.web.core.lineage``) — live sub-sessions
    per orchestrator, how deep spawns may nest, and agent-spawned sessions
    alive at once. ``None`` = the built-in default (8 / 3 / 24); a negative
    value reads as unset. The ``MINDFLOCK_MAX_CHILDREN`` /
    ``MINDFLOCK_MAX_SPAWN_DEPTH`` / ``MINDFLOCK_MAX_SPAWNED`` env vars, when
    set, still win over these (an operator's override).

    ``heavy_slots``: how many heavy commands wrapped in ``mindflock slot``
    (:mod:`backend.slot`) run at once on this machine. ``None`` = by RAM (1
    below ~32 GB, else 2); ``MINDFLOCK_HEAVY_SLOTS`` and ``--max`` win. Per
    device (RAM is), so settings sync leaves it alone. ``backend.slot`` reads
    the file directly, never through this layer — it wraps every commit.

    ``agent_memory``: the memory limits every launched agent runs under and
    the ``gitnexus analyze`` gate (:mod:`backend.providers.agent_limits`) —
    ``enabled``, per-agent ``high`` / ``max`` / ``swap``, all-agents
    ``fleet_high`` / ``fleet_max`` / ``fleet_swap`` (``"30%"`` of RAM,
    ``"6G"``, ``"off"``), ``gitnexus_heap_mb`` (0 = no gate),
    ``agent_low`` (the agent CLI's protected memory, in its own group
    apart from its jobs; ``"off"`` = no split), ``gitnexus_at_once`` and
    ``shed_idle`` (default true: when memory stays
    critical, :mod:`backend.web.core.memory_shield` puts idle agents to
    sleep; false turns that off), ``heavy_gate`` (default true: agents' test
    runs and builds go through ``mindflock slot`` and take turns, only in
    sessions that don't ask for permission; :mod:`backend.heavy_gate`)
    and ``test_workers`` (the ``pytest -n`` cap; 0 = by CPU count). ``fleet_high`` (default ``"65%"``) is the
    share of RAM all agents together may use before the kernel throttles
    them as one (``MemoryHigh`` on the agents' slice). ``{}`` (the default)
    = the built-in defaults; only keys the user set are stored. Per device
    (RAM is). Read at launch (``shed_idle``: on every memory watch pass).

    ``workers_request`` / ``workers_model``: Flock mode's words
    (:mod:`backend.web.core.flock_mode`) — the request a session gets with
    each prompt while its Flock mode is on (or with one ``/send {flock:
    true}``), ``{model}`` replaced by the model. Default
    :data:`DEFAULT_WORKERS_REQUEST` / :data:`DEFAULT_WORKERS_MODEL`; a blank
    value reads as the default, and the default is never written to disk.
    Synced: they are the person's words, not this machine's.

    ``workers_decide``: whether "Workers on every prompt" lets the agent
    place each prompt (here / across workers / a separate session on its own
    branch — :data:`DEFAULT_WORKERS_DECIDE` around the workers request) rather
    than asking for workers every time. ``None`` (the default) = on; only an
    explicit choice is stored. Synced with the words above.
    """

    session_budget_usd: Optional[float] = None
    window_budget_usd: Optional[float] = None
    auth_token: str = ""  # SECRET
    auth_mode: str = ""  # "" / "auto" | "on" | "off"
    tailnet_trusted_logins: List[str] = field(default_factory=list)
    setup: Dict[str, dict] = field(default_factory=dict)
    onboarded: bool = False  # derived: setup["repo"]["done"] (see docstring)
    last_repo_path: str = ""
    remote_control: str = ""  # "" / "off" | "on"
    serve_mode: str = ""  # "" / "local" | "tailscale"
    shared_link: str = ""  # "" = off | a Tailscale Service name, e.g. "mindflock"
    devices_anywhere: bool = False  # Reach my devices from anywhere (see docstring)
    session_search: bool = False  # Search past sessions (see docstring)
    phone_pairing: bool = False  # Each phone signs in on its own (see docstring)
    ingestion_autostart: Optional[bool] = None
    intake_paused: Optional[List[str]] = None  # LEGACY, unread (see docstring)
    setup_devices: str = ""  # "" (not asked) | "first" | "join"
    resume_on_usage_reset: Optional[bool] = None  # None = on (see docstring)
    revive_on_start: Optional[bool] = None  # None = OFF (see docstring)
    save_scrollback: Optional[bool] = None  # None = on (see docstring)
    multiplexer: str = ""  # "" / "auto" | "tmux" | "herdr" (see docstring)
    keep_awake: str = ""  # "" / "off" | "auto" | "on" (see docstring)
    sleep_idle_minutes: Optional[int] = None  # None = 45; 0 = off (see docstring)
    memory_sleep_minutes: Optional[int] = None  # None = 5; 0 = off (see docstring)
    auto_close_children: Optional[bool] = None  # None = on (see docstring)
    auto_close_grace_minutes: Optional[int] = None  # None = 10 (see docstring)
    model_downshift: Optional[bool] = None  # None = on (see docstring)
    memory_low_pct: Optional[int] = None  # None = 8 (see docstring)
    memory_critical_pct: Optional[int] = None  # None = 4 (see docstring)
    long_command_minutes: Optional[int] = None  # None = 10; 0 = off (see docstring)
    shell_history_lines: Optional[int] = None  # None = 20000 (see docstring)
    needs_you_expire_days: Optional[int] = None  # None = 3; 0 = off (see docstring)
    fair_share: Optional[bool] = None  # None = on (see docstring)
    self_watch: Optional[bool] = None  # None = on (see docstring)
    self_watch_budgets_mb: Dict[str, int] = field(default_factory=dict)
    max_live_agents: Optional[int] = None  # None = RAM / 1.2 GB; 0 = no cap
    agent_warmup_mb: Optional[int] = None  # None = 700 (see docstring)
    agent_mcp: Optional[bool] = None  # None = on (see docstring)
    agent_mcp_scope: str = ""  # "" (= children) | "readonly" | "children" | "all"
    agent_max_children: Optional[int] = None  # None = lineage default (8)
    agent_max_spawn_depth: Optional[int] = None  # None = lineage default (3)
    agent_max_spawned: Optional[int] = None  # None = lineage default (24)
    heavy_slots: Optional[int] = None  # None = by RAM (see docstring)
    mcp_shared_servers: List[str] = field(default_factory=list)
    agent_memory: Dict[str, Any] = field(default_factory=dict)  # see docstring
    # The DEFAULT FOLDER (2026-11-02): a chain run with no session picked
    # runs here ("" = MindFlock's own ~/.mindflock/default).
    default_folder: str = ""
    workers_request: str = DEFAULT_WORKERS_REQUEST
    workers_model: str = DEFAULT_WORKERS_MODEL
    workers_decide: Optional[bool] = None  # None = on (see docstring)

    def to_dict(self) -> dict:
        d: dict = {}
        if self.session_budget_usd is not None:
            d["session_budget_usd"] = self.session_budget_usd
        if self.window_budget_usd is not None:
            d["window_budget_usd"] = self.window_budget_usd
        if self.auth_token:
            d["auth_token"] = self.auth_token
        if self.auth_mode:
            d["auth_mode"] = self.auth_mode
        if self.tailnet_trusted_logins:
            d["tailnet_trusted_logins"] = list(self.tailnet_trusted_logins)
        setup = _setup_compact(self.setup)
        if setup:
            d["setup"] = setup
        if self.onboarded or _setup_repo_done(self.setup):
            d["onboarded"] = True
        if self.last_repo_path:
            d["last_repo_path"] = self.last_repo_path
        if self.remote_control:
            d["remote_control"] = self.remote_control
        if self.serve_mode:
            d["serve_mode"] = self.serve_mode
        if self.shared_link:
            d["shared_link"] = self.shared_link
        if self.devices_anywhere:
            d["devices_anywhere"] = True
        if self.session_search:
            d["session_search"] = True
        if self.phone_pairing:
            d["phone_pairing"] = True
        if self.ingestion_autostart is not None:
            d["ingestion_autostart"] = self.ingestion_autostart
        if self.intake_paused is not None:
            d["intake_paused"] = list(self.intake_paused)
        if self.setup_devices:
            d["setup_devices"] = self.setup_devices
        if self.resume_on_usage_reset is not None:
            d["resume_on_usage_reset"] = self.resume_on_usage_reset
        if self.revive_on_start is not None:
            d["revive_on_start"] = self.revive_on_start
        if self.save_scrollback is not None:
            d["save_scrollback"] = self.save_scrollback
        if self.multiplexer:
            d["multiplexer"] = self.multiplexer
        if self.keep_awake:
            d["keep_awake"] = self.keep_awake
        if self.sleep_idle_minutes is not None:
            d["sleep_idle_minutes"] = self.sleep_idle_minutes
        if self.auto_close_children is not None:
            d["auto_close_children"] = self.auto_close_children
        if self.model_downshift is not None:
            d["model_downshift"] = self.model_downshift
        if self.fair_share is not None:
            d["fair_share"] = self.fair_share
        if self.self_watch is not None:
            d["self_watch"] = self.self_watch
        if self.self_watch_budgets_mb:
            d["self_watch_budgets_mb"] = dict(self.self_watch_budgets_mb)
        for key in (
            "auto_close_grace_minutes",
            "memory_sleep_minutes",
            "memory_low_pct",
            "memory_critical_pct",
            "long_command_minutes",
            "shell_history_lines",
            "needs_you_expire_days",
            "max_live_agents",
            "agent_warmup_mb",
        ):
            if getattr(self, key) is not None:
                d[key] = getattr(self, key)
        if self.agent_mcp is not None:
            d["agent_mcp"] = self.agent_mcp
        if self.agent_mcp_scope:
            d["agent_mcp_scope"] = self.agent_mcp_scope
        if self.default_folder:
            d["default_folder"] = self.default_folder
        for key in AGENT_SPAWN_CAP_FIELDS:
            value = getattr(self, key)
            if value is not None:
                d[key] = value
        if self.heavy_slots is not None:
            d["heavy_slots"] = self.heavy_slots
        if self.mcp_shared_servers:
            d["mcp_shared_servers"] = list(self.mcp_shared_servers)
        if self.agent_memory:
            d["agent_memory"] = dict(self.agent_memory)
        if self.workers_request and self.workers_request != DEFAULT_WORKERS_REQUEST:
            d["workers_request"] = self.workers_request
        if self.workers_model and self.workers_model != DEFAULT_WORKERS_MODEL:
            d["workers_model"] = self.workers_model
        if self.workers_decide is not None:
            d["workers_decide"] = self.workers_decide
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "GeneralSettings":
        # Migration from the standalone flag: a store that says onboarded but
        # has no checklist yet (or one without the repo step) gets repo.done —
        # that flag always meant "has created a session". Idempotent: once the
        # step is written the flag is derived from it and never consulted.
        setup = _setup_state(d.get("setup"))
        if bool(d.get("onboarded", False)) and not _setup_repo_done(setup):
            setup = _setup_mark_repo(setup)
        return cls(
            session_budget_usd=_opt_float(d.get("session_budget_usd")),
            window_budget_usd=_opt_float(d.get("window_budget_usd")),
            auth_token=str(d.get("auth_token", "") or ""),
            auth_mode=str(d.get("auth_mode", "") or "").strip().lower(),
            tailnet_trusted_logins=_login_list(d.get("tailnet_trusted_logins")),
            setup=setup,
            onboarded=_setup_repo_done(setup),
            last_repo_path=str(d.get("last_repo_path", "") or ""),
            remote_control=str(d.get("remote_control", "") or "").strip().lower(),
            serve_mode=str(d.get("serve_mode", "") or "").strip().lower(),
            shared_link=str(d.get("shared_link", "") or "").strip().lower(),
            devices_anywhere=d.get("devices_anywhere") is True,
            session_search=d.get("session_search") is True,
            phone_pairing=d.get("phone_pairing") is True,
            ingestion_autostart=_opt_bool(d.get("ingestion_autostart")),
            intake_paused=_intake_kinds(d.get("intake_paused")),
            setup_devices=_setup_devices(d.get("setup_devices")),
            resume_on_usage_reset=_opt_bool(d.get("resume_on_usage_reset")),
            revive_on_start=_opt_bool(d.get("revive_on_start")),
            save_scrollback=_opt_bool(d.get("save_scrollback")),
            multiplexer=_multiplexer(d.get("multiplexer")),
            keep_awake=_keep_awake_mode(d.get("keep_awake")),
            sleep_idle_minutes=_opt_nonneg_int(d.get("sleep_idle_minutes")),
            memory_sleep_minutes=_opt_nonneg_int(d.get("memory_sleep_minutes")),
            auto_close_children=_opt_bool(d.get("auto_close_children")),
            auto_close_grace_minutes=_opt_pos_int(d.get("auto_close_grace_minutes")),
            model_downshift=_opt_bool(d.get("model_downshift")),
            memory_low_pct=_opt_pct(d.get("memory_low_pct")),
            memory_critical_pct=_opt_pct(d.get("memory_critical_pct")),
            long_command_minutes=_opt_nonneg_int(d.get("long_command_minutes")),
            shell_history_lines=_opt_pos_int(d.get("shell_history_lines")),
            needs_you_expire_days=_opt_nonneg_int(d.get("needs_you_expire_days")),
            fair_share=_opt_bool(d.get("fair_share")),
            self_watch=_opt_bool(d.get("self_watch")),
            self_watch_budgets_mb=_self_watch_budgets(d.get("self_watch_budgets_mb")),
            max_live_agents=_opt_nonneg_int(d.get("max_live_agents")),
            agent_warmup_mb=_opt_nonneg_int(d.get("agent_warmup_mb")),
            agent_mcp=_opt_bool(d.get("agent_mcp")),
            agent_mcp_scope=_agent_mcp_scope(d.get("agent_mcp_scope")),
            agent_max_children=_opt_nonneg_int(d.get("agent_max_children")),
            agent_max_spawn_depth=_opt_nonneg_int(d.get("agent_max_spawn_depth")),
            agent_max_spawned=_opt_nonneg_int(d.get("agent_max_spawned")),
            heavy_slots=_opt_pos_int(d.get("heavy_slots")),
            mcp_shared_servers=_mcp_server_names(d.get("mcp_shared_servers")),
            agent_memory=_agent_memory(d.get("agent_memory")),
            default_folder=str(d.get("default_folder") or "").strip()[:1024],
            workers_request=str(d.get("workers_request", "") or "").strip()
            or DEFAULT_WORKERS_REQUEST,
            workers_model=str(d.get("workers_model", "") or "").strip()
            or DEFAULT_WORKERS_MODEL,
            workers_decide=_opt_bool(d.get("workers_decide")),
        )


@dataclass
class NotificationSettings:
    """Which notification rules the user has toggled off/on, and the optional
    ntfy push channel that delivers them to a phone.

    Rules carry a per-rule default (see ``notify.NOTIFY_RULES``):

    * **default-on** rules fire unless their id is in ``muted_rules`` (opt-out),
      so new default-on rules added later start enabled.
    * **default-off** rules (e.g. "went idle", "pre-commit hooks running" — noisy
      by nature) fire only when their id is in ``enabled_rules`` (opt-in).

    The rule list is shared by every delivery channel — one "what notifies me"
    list, not one per channel. The ``ntfy_*`` fields configure the second
    channel (:mod:`backend.web.core.ntfy`), which is off until the user opts in:

    ``ntfy_enabled``: master switch for server-side pushes.
    ``ntfy_server``: base URL of the ntfy server (``""`` -> the public
    ``https://ntfy.sh``). ``ntfy_topic``: the topic to publish to — on a public
    server the topic name IS the credential, so it should be long and random.
    ``ntfy_token``: access token for a protected topic / self-hosted server, a
    SECRET (masked on read, keep-on-empty on write by the settings addon).
    ``ntfy_click_url``: optional URL a tapped notification opens (your phone
    MindFlock URL); never store an access token in it — it would be handed to
    the ntfy server.
    ``ntfy_agent_words``: whether push bodies carry the agent's own words (the
    spoken ``Say:`` line of a finished turn, the question of a dialog) so a
    phone that reads notifications aloud says something useful. On by default;
    off keeps bodies generic (the words would travel through the ntfy server).
    ``ask_popup``: whether a session's question (a dialog, or a question its
    turn ended on — the instance rows' ``asking``) pops up in the middle of
    the screen; the desktop app and the phone page both follow it. On by
    default; synced like the rest of the group.
    ``prose_questions``: whether a reply that ENDS with a question in plain
    words counts as the session asking at all (the instance rows' ``asking``
    of kind ``question``, the ``session.question`` event, the outbox's
    question rows, the needs-input push). Off by default — the owner wants
    only real prompts (a permission, a plan approval, Claude's question
    menu) to raise a Question; a closing "Should I also…?" is not one.
    ``app_push``: notifications to the MindFlock iPhone app through the push
    relay (relay/CONTRACT.md §6; owner decision 69: on by default, a plain
    off switch). Off means this computer starts no request to the relay.
    ``app_push_relay``: the push relay's base URL. Empty by default: no relay
    is hosted yet, and with none nothing is ever called
    (``MINDFLOCK_PUSH_RELAY`` overrides). Both are this computer's own, never
    synced (:mod:`backend.web.core.push_sender` reads and checks them).
    """

    muted_rules: List[str] = field(default_factory=list)
    enabled_rules: List[str] = field(default_factory=list)
    ntfy_enabled: bool = False
    ntfy_server: str = ""  # "" -> ntfy.ntfy DEFAULT_SERVER (https://ntfy.sh)
    ntfy_topic: str = ""
    ntfy_token: str = ""  # SECRET
    ntfy_click_url: str = ""
    ntfy_agent_words: bool = True
    ask_popup: bool = True
    prose_questions: bool = False
    app_push: bool = True
    app_push_relay: str = ""

    def to_dict(self) -> dict:
        out: dict = {}
        if self.muted_rules:
            out["muted_rules"] = list(self.muted_rules)
        if self.enabled_rules:
            out["enabled_rules"] = list(self.enabled_rules)
        if self.ntfy_enabled:
            out["ntfy_enabled"] = True
        if self.ntfy_server:
            out["ntfy_server"] = self.ntfy_server
        if self.ntfy_topic:
            out["ntfy_topic"] = self.ntfy_topic
        if self.ntfy_token:
            out["ntfy_token"] = self.ntfy_token
        if self.ntfy_click_url:
            out["ntfy_click_url"] = self.ntfy_click_url
        if not self.ntfy_agent_words:
            out["ntfy_agent_words"] = False
        if not self.ask_popup:
            out["ask_popup"] = False
        if self.prose_questions:
            out["prose_questions"] = True
        if not self.app_push:
            out["app_push"] = False
        if self.app_push_relay:
            out["app_push_relay"] = self.app_push_relay
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "NotificationSettings":
        return cls(
            muted_rules=_str_list(d.get("muted_rules")),
            enabled_rules=_str_list(d.get("enabled_rules")),
            ntfy_enabled=bool(d.get("ntfy_enabled", False)),
            ntfy_server=str(d.get("ntfy_server", "") or "").strip(),
            ntfy_topic=str(d.get("ntfy_topic", "") or "").strip(),
            ntfy_token=str(d.get("ntfy_token", "") or "").strip(),
            ntfy_click_url=str(d.get("ntfy_click_url", "") or "").strip(),
            ntfy_agent_words=bool(d.get("ntfy_agent_words", True)),
            ask_popup=bool(d.get("ask_popup", True)),
            prose_questions=bool(d.get("prose_questions", False)),
            app_push=d.get("app_push", True) is not False,
            app_push_relay=str(d.get("app_push_relay", "") or "").strip()[:2048],
        )


@dataclass
class ExtensionsSettings:
    """Which Addon API v3 extensions the user has switched OFF.

    Membership in ``disabled`` is the opt-out (extension ids — see
    ``backend.web.addons.base``); everything else is enabled, so a fresh
    install writes nothing and an extension added later starts on. This is the
    ONLY per-extension state settings.json ever carries: an extension's own
    configuration lives in its own file under ``~/.mindflock/`` (the
    namespaced-everything rule), never in a per-extension settings group.
    """

    disabled: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        # Emit-on-deviation, like every group here: an empty list is the
        # default and stays unwritten.
        return {"disabled": list(self.disabled)} if self.disabled else {}

    @classmethod
    def from_dict(cls, d: dict) -> "ExtensionsSettings":
        return cls(disabled=_str_list(d.get("disabled")))


@dataclass
class PrefsSettings:
    """UI preferences that follow the PERSON across their devices.

    The browser keeps each one in localStorage (its synchronous cache) and
    mirrors it here (``GET/POST /api/prefs``), so settings sync carries a
    keymap, prompt presets or the light/dark choice to every device. Shapes
    are the frontend's own: ``keymap`` is ``{"keys": {…}, "chords": {…}}``,
    a prompt preset ``{"name", "prompt"}``. ``None`` / empty = "never set
    here", which the browser reads as "use the built-in default".
    """

    keymap: dict = field(default_factory=dict)
    prompt_presets: List[dict] = field(default_factory=list)
    theme: str = ""  # "" | "light" | "dark"
    diff_mode: str = ""
    diff_base: str = ""
    hidden_bars: Optional[List[str]] = None  # None = never set; [] = none hidden
    bar_order: List[str] = field(default_factory=list)
    tours_seen: List[str] = field(default_factory=list)  # tour ids seen on any device
    reduce_motion: Optional[bool] = None
    break_on: Optional[bool] = None
    break_every: Optional[int] = None
    idle_flock: Optional[bool] = None
    idle_after: Optional[int] = None
    hints: Optional[bool] = None
    # The Map tab's first-open tour: True once seen (here or on any device).
    map_tour: Optional[bool] = None
    # The welcome tour: True once seen or dismissed (here or on any device), so
    # it auto-opens on a first launch exactly once.
    welcome_tour: Optional[bool] = None
    # Settings shows its advanced screens; unset = the basic set only.
    settings_advanced: Optional[bool] = None
    # What a session pane's header shows and in what order (Customize → Pane
    # header): ``{"order": [item id…], "hidden": [item id…]}``; None = never
    # customized (the built-in default set).
    pane_header: Optional[dict] = None
    # What's new: the newest release version whose window this person has seen
    # ("" = never), so it pops once per person across browser, desktop, phone.
    whats_new_seen: str = ""

    _STRS = ("theme", "diff_mode", "diff_base", "whats_new_seen")
    _BOOLS = (
        "reduce_motion",
        "break_on",
        "idle_flock",
        "hints",
        "map_tour",
        "welcome_tour",
        "settings_advanced",
    )
    _INTS = ("break_every", "idle_after")

    def to_dict(self) -> dict:
        d: dict = {}
        if self.keymap:
            d["keymap"] = dict(self.keymap)
        if self.prompt_presets:
            d["prompt_presets"] = [dict(p) for p in self.prompt_presets]
        for f in self._STRS:
            if getattr(self, f):
                d[f] = getattr(self, f)
        if self.hidden_bars is not None:
            d["hidden_bars"] = list(self.hidden_bars)
        if self.bar_order:
            d["bar_order"] = list(self.bar_order)
        if self.tours_seen:
            d["tours_seen"] = list(self.tours_seen)
        for f in self._BOOLS + self._INTS:
            if getattr(self, f) is not None:
                d[f] = getattr(self, f)
        if self.pane_header is not None:
            d["pane_header"] = {
                "order": list(self.pane_header["order"]),
                "hidden": list(self.pane_header["hidden"]),
            }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "PrefsSettings":
        keymap = d.get("keymap")
        hidden = d.get("hidden_bars")
        return cls(
            keymap=dict(keymap) if isinstance(keymap, dict) else {},
            prompt_presets=_prompt_presets(d.get("prompt_presets")),
            theme=str(d.get("theme") or ""),
            diff_mode=str(d.get("diff_mode") or ""),
            diff_base=str(d.get("diff_base") or ""),
            hidden_bars=(
                _str_list(hidden) if isinstance(hidden, (list, tuple)) else None
            ),
            bar_order=_str_list(d.get("bar_order")),
            tours_seen=_str_list(d.get("tours_seen")),
            reduce_motion=_opt_bool(d.get("reduce_motion")),
            break_on=_opt_bool(d.get("break_on")),
            break_every=_opt_int(d.get("break_every")),
            idle_flock=_opt_bool(d.get("idle_flock")),
            idle_after=_opt_int(d.get("idle_after")),
            hints=_opt_bool(d.get("hints")),
            map_tour=_opt_bool(d.get("map_tour")),
            welcome_tour=_opt_bool(d.get("welcome_tour")),
            settings_advanced=_opt_bool(d.get("settings_advanced")),
            pane_header=_pane_header(d.get("pane_header")),
            whats_new_seen=str(d.get("whats_new_seen") or "")[:32],
        )


def _pane_header(v: Any) -> Optional[dict]:
    """``{"order": [str], "hidden": [str]}`` or None. Anything else — not a
    dict, a missing or non-list half — is "never customized"; the ids are the
    frontend's (lib/paneHeader.ts) and kept as given, so an item a newer
    build adds survives an older server."""
    if not isinstance(v, dict):
        return None
    order, hidden = v.get("order"), v.get("hidden")
    if not isinstance(order, (list, tuple)) or not isinstance(hidden, (list, tuple)):
        return None
    return {"order": _str_list(order), "hidden": _str_list(hidden)}


def _prompt_presets(v: Any) -> List[dict]:
    """``[{name, prompt}]`` — entries without a name are dropped, and a name
    repeated (case-insensitively: a preset IS its name) keeps the first."""
    out: List[dict] = []
    seen = set()
    for item in v if isinstance(v, (list, tuple)) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        out.append({"name": name, "prompt": str(item.get("prompt") or "")})
    return out


#: Peer-link listener defaults (docs/peer-link.md). The port is the inviter's
#: TLS listener — never the HTTP API's.
PEER_DEFAULT_LISTEN_HOST = "0.0.0.0"
PEER_DEFAULT_LISTEN_PORT = 8799
PEER_RELAY_MODES = ("off", "cloudflare", "url", "auto")
_PEER_NAME_RE = re.compile(r"[^A-Za-z0-9 ._-]")


def _peer_display_name(v: Any) -> str:
    """A display name the way a peer will see it: ``[A-Za-z0-9 ._-]``, ≤ 32."""
    return _PEER_NAME_RE.sub("", str(v or "")).strip()[:32]


def _egress_hosts(v: Any) -> List[str]:
    """Extra egress hosts for shared sessions: lowercase DNS names (an entry
    starting with ``.`` allows subdomains), nothing else — no ports, schemes,
    paths, wildcards or IP literals."""
    out: List[str] = []
    for h in _str_list(v):
        h = h.lower()
        if re.fullmatch(
            r"\.?[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", h
        ):
            if h.rsplit(".", 1)[-1].isdigit():
                continue  # an IP literal, not a name
            if h not in out:
                out.append(h)
    return out


@dataclass
class PeerSettings:
    """Peer links: pair-coding with another MindFlock instance.

    * ``enabled`` — master switch (unset = off). Off: no listener, no dialing.
    * ``listen_host`` / ``listen_port`` — where the INVITER's TLS listener
      binds (default ``0.0.0.0:8799``); it only runs while an invite or a
      listener-role link exists.
    * ``display_name`` — the name the peer sees (default: the hostname).
    * ``advertise_host`` — the address written into invite codes (the one
      your peer dials); blank = Tailscale IPv4, else the LAN address.
    * ``egress_allow`` — extra hosts the sandboxed agent may CONNECT to on
      443, on top of its CLI's own API hosts.
    * ``relay`` — how joiners on OTHER networks reach your invites
      (docs/peer-link.md, "Connecting across networks"): ``auto`` (default:
      the Cloudflare quick tunnel whenever ``cloudflared`` is installed, else
      direct), ``off`` (direct TCP to ``listen_port`` — Tailscale / LAN only),
      ``cloudflare`` (always the quick tunnel; no account), or ``url`` (your
      own WebSocket-capable HTTPS reverse proxy at ``relay_url``). The
      pinned-key TLS runs end to end inside the relay either way.
    * ``relay_url`` — ``relay = "url"`` only: the public ``wss://host[:port]
      [/prefix]`` that forwards (path unchanged) to the relay port.
    * ``relay_port`` — the loopback port of the relay ingress (blank = any
      free port; set it when your own proxy must find it).
    """

    enabled: Optional[bool] = None
    listen_host: str = ""
    listen_port: Optional[int] = None
    display_name: str = ""
    advertise_host: str = ""
    egress_allow: List[str] = field(default_factory=list)
    relay: str = ""
    relay_url: str = ""
    relay_port: Optional[int] = None

    def effective(self) -> dict:
        """Every field with its default applied."""
        import socket

        port = self.listen_port
        if not isinstance(port, int) or not 0 < port < 65536:
            port = PEER_DEFAULT_LISTEN_PORT
        name = self.display_name or _peer_display_name(socket.gethostname())
        return {
            "enabled": self.enabled is True,
            "listen_host": self.listen_host or PEER_DEFAULT_LISTEN_HOST,
            "listen_port": port,
            "display_name": name or "peer",
            "advertise_host": self.advertise_host,
            "egress_allow": list(self.egress_allow),
            "relay": self.relay or "auto",
            "relay_url": self.relay_url,
            "relay_port": self.relay_port or 0,
        }

    def to_dict(self) -> dict:
        out: dict = {}
        if self.enabled is not None:
            out["enabled"] = self.enabled
        if self.listen_host:
            out["listen_host"] = self.listen_host
        if self.listen_port is not None:
            out["listen_port"] = self.listen_port
        if self.display_name:
            out["display_name"] = self.display_name
        if self.advertise_host:
            out["advertise_host"] = self.advertise_host
        if self.egress_allow:
            out["egress_allow"] = list(self.egress_allow)
        if self.relay:
            out["relay"] = self.relay
        if self.relay_url:
            out["relay_url"] = self.relay_url
        if self.relay_port is not None:
            out["relay_port"] = self.relay_port
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "PeerSettings":
        port = _opt_int(d.get("listen_port"))
        if port is not None and not 0 < port < 65536:
            port = None
        host = str(d.get("listen_host", "") or "").strip()
        if host and not re.fullmatch(r"[A-Za-z0-9.:_-]{1,253}", host):
            host = ""
        adv = str(d.get("advertise_host", "") or "").strip()
        if adv and not re.fullmatch(r"[A-Za-z0-9.:_-]{1,253}", adv):
            adv = ""
        relay = str(d.get("relay", "") or "").strip().lower()
        if relay not in PEER_RELAY_MODES:
            relay = ""
        relay_url = str(d.get("relay_url", "") or "").strip()
        if relay_url and not re.fullmatch(
            r"(?:wss|https)://[A-Za-z0-9.:\[\]_~/-]{1,300}", relay_url
        ):
            relay_url = ""
        relay_port = _opt_int(d.get("relay_port"))
        if relay_port is not None and not 0 < relay_port < 65536:
            relay_port = None
        return cls(
            enabled=_opt_bool(d.get("enabled")),
            listen_host=host,
            listen_port=port,
            display_name=_peer_display_name(d.get("display_name")),
            advertise_host=adv,
            egress_allow=_egress_hosts(d.get("egress_allow")),
            relay=relay,
            relay_url=relay_url,
            relay_port=relay_port,
        )


#: A person id: a UUID (``uuid4`` when this device made it), lower-case.
_PERSON_ID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
#: A git identity the way ``git -c user.email=…`` takes it: no whitespace and
#: no angle brackets (git refuses them), one ``@``.
_GIT_EMAIL_RE = re.compile(r"^[^\s<>@]{1,128}@[^\s<>@]{1,125}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def person_id(v: Any) -> str:
    """A well-formed person id (lower-cased), or ``""``."""
    s = str(v or "").strip().lower()
    return s if _PERSON_ID_RE.match(s) else ""


def _person_text(v: Any, limit: int) -> str:
    """One line of display text: control characters dropped, trimmed."""
    return _CONTROL_RE.sub("", str(v or "")).strip()[:limit]


def _git_name(v: Any) -> str:
    """A git author name: one line, no ``<>`` (git rejects them)."""
    return re.sub(r"[<>]", "", _person_text(v, 100)).strip()


def _git_email(v: Any) -> str:
    s = _person_text(v, 254)
    return s if _GIT_EMAIL_RE.match(s) else ""


@dataclass
class PersonSettings:
    """The PERSON all of one person's devices share (docs/people.md).

    * ``id`` — a UUID made once on the first device; every device the person
      pairs adopts it (the pairing handshake), and settings sync settles a
      disagreement deterministically. An identifier, never a credential:
      the bearer token and device pairing keep gating everything.
    * ``name`` — how MindFlock names the person ("" = unnamed).
    * ``git_name`` / ``git_email`` — the identity MindFlock's OWN commits
      (fast-track, team-run integration, peer export) are authored as; blank
      = the repo's git config decides (:mod:`backend.web.core.person`).

    ``id`` is device-held (settings sync treats it specially); the other
    three sync like any shared field.
    """

    id: str = ""
    name: str = ""
    git_name: str = ""
    git_email: str = ""

    def to_dict(self) -> dict:
        return {
            k: getattr(self, k)
            for k in ("id", "name", "git_name", "git_email")
            if getattr(self, k)
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PersonSettings":
        return cls(
            id=person_id(d.get("id")),
            name=_person_text(d.get("name"), 80),
            git_name=_git_name(d.get("git_name")),
            git_email=_git_email(d.get("git_email")),
        )


@dataclass
class VoiceSettings:
    """Talking to sessions by voice (docs/web-ui.md, "Voice"; Settings → Voice).

    The phone page uses its own engines (Web Speech recognition and
    synthesis) unless ``stt`` / ``tts`` say ``"server"``; the desktop app's
    mic always uses the server's (Electron has no working Web Speech
    recognition). The server's engines are :mod:`backend.web.core.speech`:

    * ``approve_dialogs`` — whether a spoken "yes"/"no" may answer a permission
      dialog after its command was read aloud ("always" only when said
      literally). Off: dialogs are read out, never answered by voice.
    * ``stt`` / ``tts`` — ``"phone"`` (default) or ``"server"``: which engine
      the PHONE page prefers. Server recognition is what makes an iOS
      home-screen icon hands-free (Web Speech works only in a Safari tab).
      Not a gate: ``/api/voice/transcribe`` / ``speak`` serve any signed-in
      client whenever a backend is ready.
    * ``stt_backend`` / ``tts_backend`` — which server backend: ``""`` = the
      first ready one, which is the built-in engine wherever it exists (the
      fresh-install default on Windows, WSL and macOS); ``"system"`` = this
      computer's own speech engine (Windows ``System.Speech``, macOS ``say``
      + Apple's Speech framework); ``"openai"`` = any OpenAI-compatible host
      (OpenAI, Groq, ...); ``"local"`` = faster-whisper / piper on this
      machine (``uv sync --group voice``).
    * ``stt_url`` / ``tts_url`` — base URL of a compatible host; ``stt_model``
      / ``tts_model`` / ``tts_voice`` — the model and voice names it wants.
      For ``system``, ``tts_voice`` is the OS voice name (a Windows voice like
      "Microsoft Zira Desktop", a macOS voice like "Samantha"); a name the OS
      does not have falls back to its default voice.
    * ``stt_stream_model`` — the engine the LIVE transcript
      (``POST /api/voice/stream``) runs on ``local``: ``""`` = Moonshine
      tiny-streaming for English when it is installed
      (``backend.web.core.speech_moonshine``: final text ~30 ms after the
      person stops), else ``base.en``; ``base`` for any other language.
      ``"moonshine"`` asks for Moonshine explicitly (still ``base.en`` while
      it is not installed, and for other languages); any faster-whisper
      size or ``org/repo`` id keeps that whisper model. Whisper's stream is
      about five times faster than the one-shot ``stt_model`` (``small``),
      which a phrase sent whole still uses.
    * ``stt_final`` — the model the ACCURATE pass at the end of each live
      phrase runs (``POST …/stream/{id}/end`` → ``final``): ``""`` = the
      one-shot ``stt_model``, ``"off"`` = no accurate pass (speed only), any
      other value = that faster-whisper model. The live words come from the
      fast model and are corrected once to this pass's text.
    * ``stt_api_key`` / ``tts_api_key`` — SECRETS (masked on read, keep-on-empty
      on write by the settings addon).

    * ``words`` — the person's own voice keywords (send / end / clear / stop /
      hush phrases and the wake word), stored as
      :func:`backend.web.core.voice_words.normalize` keeps them: only the
      kinds that differ from the defaults; ``{}`` = all defaults.
    * ``pronounce`` — the person's own pronunciations for what MindFlock says
      out loud (``[{"say": "<word or phrase>", "as": "<respelling>"}]``,
      applied first by :func:`backend.web.core.spoken_text.shape`), stored as
      :func:`backend.web.core.spoken_text.normalize_pronounce` keeps them.

    ``approve_dialogs``, ``words`` and ``pronounce`` are personal policy and
    sync across the person's devices; everything else names THIS machine's backends and stays
    local.
    """

    approve_dialogs: bool = True
    stt: str = "phone"
    tts: str = "phone"
    stt_backend: str = ""
    stt_url: str = ""
    stt_api_key: str = ""  # SECRET
    stt_model: str = ""
    stt_stream_model: str = ""
    stt_final: str = ""
    tts_backend: str = ""
    tts_url: str = ""
    tts_api_key: str = ""  # SECRET
    tts_model: str = ""
    tts_voice: str = ""
    # The MindFlock assistant (docs/voice-assistant.md): the model that maps
    # free speech to app actions ("" = claude-haiku-5-5), how much it says
    # back ("" = "brief": speaks answers, questions and results, never echoes
    # a plain navigation; "quiet" = captions + chimes only; "chatty"), and
    # its own voice — a built-in Kokoro voice id ("" = "af_heart"), so the
    # assistant sounds the same whatever engine reads the sessions.
    assistant_model: str = ""
    assistant_talk: str = ""
    assistant_voice: str = ""
    words: dict = field(default_factory=dict)
    pronounce: list = field(default_factory=list)

    _STR_FIELDS = (
        "stt_backend",
        "stt_url",
        "stt_api_key",
        "stt_model",
        "stt_stream_model",
        "stt_final",
        "tts_backend",
        "tts_url",
        "tts_api_key",
        "tts_model",
        "tts_voice",
        "assistant_model",
        "assistant_talk",
        "assistant_voice",
    )

    def to_dict(self) -> dict:
        out: dict = {}
        if not self.approve_dialogs:
            out["approve_dialogs"] = False
        if self.stt != "phone":
            out["stt"] = self.stt
        if self.tts != "phone":
            out["tts"] = self.tts
        for k in self._STR_FIELDS:
            v = getattr(self, k)
            if v:
                out[k] = v
        if self.words:
            out["words"] = dict(self.words)
        if self.pronounce:
            out["pronounce"] = list(self.pronounce)
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "VoiceSettings":
        from backend.web.core import spoken_text, voice_words

        def _where(v: Any) -> str:
            v = str(v or "").strip().lower()
            return v if v in ("phone", "server") else "phone"

        return cls(
            approve_dialogs=bool(d.get("approve_dialogs", True)),
            stt=_where(d.get("stt")),
            tts=_where(d.get("tts")),
            words=voice_words.normalize(d.get("words")),
            pronounce=spoken_text.normalize_pronounce(d.get("pronounce")),
            **{k: str(d.get(k, "") or "").strip() for k in cls._STR_FIELDS},
        )


#: ``flights.schedule_usage_skip``'s default: the percent 0.24 turned a
#: schedule's "Skip when usage is over" on at.
SCHEDULE_USAGE_SKIP_DEFAULT = 80

#: ``flights.schedule_failures``'s choices: "" = Needs you, "bell" = only the
#: bell.
SCHEDULE_FAILURES = ("", "bell")


@dataclass
class FlightsSettings:
    """Routes (flights, docs/flights.md) the app picks for you.

    ``pr_review_plan``: the saved route (a plan id, or its name) that "Run
    the PR review" flies on an open PR's session
    (:func:`backend.web.core.pr_review.run_pr_review`, ``POST
    /api/pr-review``, MCP ``run_pr_review``). Empty = none configured: the
    action then needs a route named per call.

    ``schedule_usage_skip``: the percent a schedule's "Skip when usage is
    over" uses when it is turned on without a number of its own (Settings ›
    New work › Schedule, SPEC §8.6). A schedule that already holds a percent
    keeps it; 0.24 turned it on at 80, which is the default, so nothing an
    updating user set changes.

    ``schedule_failures``: where a scheduled run that failed or did not start
    is told: ``""`` (the default) a card in Needs you, as 0.24 did, or
    ``"bell"`` only in the bell (Incoming › Scheduled still lists it).
    """

    pr_review_plan: str = ""
    schedule_usage_skip: int = SCHEDULE_USAGE_SKIP_DEFAULT
    schedule_failures: str = ""

    def to_dict(self) -> dict:
        d: dict = {}
        if self.pr_review_plan:
            d["pr_review_plan"] = self.pr_review_plan
        if self.schedule_usage_skip != SCHEDULE_USAGE_SKIP_DEFAULT:
            d["schedule_usage_skip"] = self.schedule_usage_skip
        if self.schedule_failures:
            d["schedule_failures"] = self.schedule_failures
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "FlightsSettings":
        try:
            pct = int(round(float(d.get("schedule_usage_skip"))))
        except (TypeError, ValueError):
            pct = SCHEDULE_USAGE_SKIP_DEFAULT
        if not 1 <= pct <= 100:
            pct = SCHEDULE_USAGE_SKIP_DEFAULT
        failures = str(d.get("schedule_failures") or "").strip()
        return cls(
            pr_review_plan=str(d.get("pr_review_plan") or "").strip()[:120],
            schedule_usage_skip=pct,
            schedule_failures=failures if failures in SCHEDULE_FAILURES else "",
        )


#: ``updates.mode``'s choices (:mod:`backend.web.core.self_update`).
UPDATE_MODES = ("auto", "ask", "off")


@dataclass
class UpdatesSettings:
    """How THIS machine takes a new MindFlock version (Settings → Advanced,
    ``POST /api/update/mode``, ``mindflock update --auto``).

    ``mode``: ``"auto"`` installs a new version by itself and restarts onto
    it when nobody is typing; ``"ask"`` says so once per version, one click
    installs; ``"off"`` neither checks nor announces (a manual check still
    works). Blank = never chosen, which acts as ``"ask"`` (the desktop app
    migrates its own old switch into it once). Machine-local: never synced.
    """

    mode: str = ""

    def to_dict(self) -> dict:
        return {"mode": self.mode} if self.mode else {}

    @classmethod
    def from_dict(cls, d: dict) -> "UpdatesSettings":
        mode = str(d.get("mode") or "").strip().lower()
        return cls(mode=mode if mode in UPDATE_MODES else "")


#: ``cleanup.mode``'s choices (:mod:`backend.web.core.worktree_gc_driver`).
CLEANUP_MODES = ("auto", "ask", "off")


@dataclass
class CleanupSettings:
    """The worktree garbage collector on THIS machine (Settings → Disk
    cleanup, ``mindflock clean``).

    ``mode``: ``"auto"`` moves the provably safe leftovers and closed
    sessions' folders to Left over by itself (a background pass every few
    hours; Settings › Experimental, not yet proven; nothing is deleted:
    ``core.removals``); ``"ask"`` tells the person once when there is a
    meaningful amount that can go and moves nothing on its own; ``"off"`` neither scans nor tells (the Left over list, the
    Settings list and ``mindflock clean`` still work on demand). Blank =
    never chosen, which acts as ``"off"``: nothing moves without a
    press. An ``"auto"`` from before 1.0 is switched to ``"off"`` once
    (``core.tidy_default.switch_once``). ``after_days``: how long a worktree must sit unused before it
    counts as safe (None = 14). Machine-local: never synced.
    """

    mode: str = ""
    after_days: Optional[int] = None

    def to_dict(self) -> dict:
        out: dict = {}
        if self.mode:
            out["mode"] = self.mode
        if self.after_days is not None:
            out["after_days"] = self.after_days
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "CleanupSettings":
        mode = str(d.get("mode") or "").strip().lower()
        days = _opt_pos_int(d.get("after_days"))
        if days is not None:
            days = min(days, 3650)
        return cls(mode=mode if mode in CLEANUP_MODES else "", after_days=days)


#: Defaults of :class:`TransfersSettings` (docs/configuration.md "transfers").
TRANSFER_MAX_MB = 512
TRANSFER_MAX_FILES = 5000
TRANSFER_INBOX_MB = 4096
TRANSFER_KEEP_DAYS = 14


@dataclass
class TransfersSettings:
    """Files and session work sent between your own devices (``send_files``,
    ``send_session``'s git bundle; :mod:`backend.web.core.send_files`,
    :mod:`backend.web.core.inbox`, docs/devices.md "Send files").

    ``max_mb`` / ``max_files``: the most one transfer may carry — checked by
    the sender before anything leaves, and by the receiver against its own
    values (None = 512 MB / 5000 files). ``inbox_mb``: the quota of this
    device's inbox (``<mindflock home>/inbox``; None = 4096 MB).
    ``keep_days``: a received transfer no live session works in is removed
    after this many days (None = 14). ``allow_secrets``: whether a sender
    here may pass ``include_secrets`` at all (off by default: ``.env`` files,
    keys and credentials are left out of every send). Machine-local: never
    synced.
    """

    max_mb: Optional[int] = None
    max_files: Optional[int] = None
    inbox_mb: Optional[int] = None
    keep_days: Optional[int] = None
    allow_secrets: bool = False

    def to_dict(self) -> dict:
        out: dict = {}
        for key in ("max_mb", "max_files", "inbox_mb", "keep_days"):
            val = getattr(self, key)
            if val is not None:
                out[key] = val
        if self.allow_secrets:
            out["allow_secrets"] = True
        return out

    @classmethod
    def from_dict(cls, d: dict) -> "TransfersSettings":
        def cap(key: str, hi: int) -> Optional[int]:
            n = _opt_pos_int(d.get(key))
            return min(n, hi) if n is not None else None

        return cls(
            max_mb=cap("max_mb", 65536),
            max_files=cap("max_files", 1000000),
            inbox_mb=cap("inbox_mb", 1048576),
            keep_days=cap("keep_days", 3650),
            allow_secrets=d.get("allow_secrets") is True,
        )


#: Defaults of :class:`HubSettings` (docs/configuration.md "hub").
HUB_MAX_MB = 1024
HUB_ITEM_MB = 100
HUB_MAX_ITEMS = 300
HUB_KEEP_DAYS = 14


@dataclass
class HubSettings:
    """The hub: files, images and text snippets every session can use
    (:mod:`backend.web.core.hub`, docs/web-ui.md "Hub").

    ``max_mb``: the whole hub's quota (None = 1024 MB). ``item_mb``: the most
    one item can be (None = 100 MB). ``max_items``: how many items it holds
    (None = 300). ``keep_days``: an unpinned item is removed this many days
    after it was added or last used (None = 14); pinned items stay.
    ``offer_to_devices``: whether this device offers its shared files to
    the person's other devices (they list them and fetch one on use —
    :mod:`backend.web.core.hub_remote`); None = on, ``False`` = off. Each
    item can also be kept on this device only (its "local_only" mark).
    Machine-local: never synced.
    """

    max_mb: Optional[int] = None
    item_mb: Optional[int] = None
    max_items: Optional[int] = None
    keep_days: Optional[int] = None
    offer_to_devices: Optional[bool] = None

    def to_dict(self) -> dict:
        return {
            k: getattr(self, k)
            for k in ("max_mb", "item_mb", "max_items", "keep_days", "offer_to_devices")
            if getattr(self, k) is not None
        }

    @classmethod
    def from_dict(cls, d: dict) -> "HubSettings":
        def cap(key: str, hi: int) -> Optional[int]:
            n = _opt_pos_int(d.get(key))
            return min(n, hi) if n is not None else None

        return cls(
            max_mb=cap("max_mb", 1048576),
            item_mb=cap("item_mb", 65536),
            max_items=cap("max_items", 100000),
            keep_days=cap("keep_days", 3650),
            offer_to_devices=(
                d.get("offer_to_devices")
                if isinstance(d.get("offer_to_devices"), bool)
                else None
            ),
        )


@dataclass
class Settings:
    """The whole user settings document. All groups default to empty.

    ``schema_version`` is the document layout version (missing key -> 1). It
    is only emitted when > 1 so today's stores serialize unchanged; a store
    written by a *newer* MindFlock is loaded best-effort with a warning
    (least-destructive choice: settings are a fall-through overlay — an
    unknown field simply falls through to config.toml / defaults — and the
    version stamp is preserved on save so the newer build can recognize it).
    """

    coding_cli: CodingCliSettings = field(default_factory=CodingCliSettings)
    ticketing: TicketingSettings = field(default_factory=TicketingSettings)
    auth_profiles: AuthProfilesSettings = field(default_factory=AuthProfilesSettings)
    repository: RepositorySettings = field(default_factory=RepositorySettings)
    github: GithubSettings = field(default_factory=GithubSettings)
    engine: EngineSettings = field(default_factory=EngineSettings)
    local_model: LocalModelSettings = field(default_factory=LocalModelSettings)
    ui: UiSettings = field(default_factory=UiSettings)
    platform: PlatformSettings = field(default_factory=PlatformSettings)
    general: GeneralSettings = field(default_factory=GeneralSettings)
    notifications: NotificationSettings = field(default_factory=NotificationSettings)
    extensions: ExtensionsSettings = field(default_factory=ExtensionsSettings)
    peer: PeerSettings = field(default_factory=PeerSettings)
    prefs: PrefsSettings = field(default_factory=PrefsSettings)
    person: PersonSettings = field(default_factory=PersonSettings)
    voice: VoiceSettings = field(default_factory=VoiceSettings)
    flights: FlightsSettings = field(default_factory=FlightsSettings)
    updates: UpdatesSettings = field(default_factory=UpdatesSettings)
    cleanup: CleanupSettings = field(default_factory=CleanupSettings)
    transfers: TransfersSettings = field(default_factory=TransfersSettings)
    hub: HubSettings = field(default_factory=HubSettings)
    schema_version: int = 1

    def to_dict(self) -> dict:
        """Serialize to a minimal dict: omit any group that carries no value."""
        out: dict = {}
        # Emit-on-deviation, like every other field in this store.
        if self.schema_version > 1:
            out["schema_version"] = self.schema_version
        for key, group in self._groups().items():
            gd = group.to_dict()
            if gd:
                out[key] = gd
        return out

    def _groups(self) -> Dict[str, Any]:
        return {
            "coding_cli": self.coding_cli,
            "ticketing": self.ticketing,
            "auth_profiles": self.auth_profiles,
            "repository": self.repository,
            "github": self.github,
            "engine": self.engine,
            "local_model": self.local_model,
            "ui": self.ui,
            "platform": self.platform,
            "general": self.general,
            "notifications": self.notifications,
            "extensions": self.extensions,
            "peer": self.peer,
            "prefs": self.prefs,
            "person": self.person,
            "voice": self.voice,
            "flights": self.flights,
            "updates": self.updates,
            "cleanup": self.cleanup,
            "transfers": self.transfers,
            "hub": self.hub,
        }

    @classmethod
    def from_dict(cls, d: Optional[dict]) -> "Settings":
        """Parse a settings document. Tolerant: a non-dict, missing groups, or
        unknown keys never raise — they just yield empty groups."""
        d = d if isinstance(d, dict) else {}
        # Schema version: missing/invalid -> 1; older versions walk the
        # migration ladder; a newer version loads best-effort (see class
        # docstring) with a warning, keeping its stamp for round-trip.
        version = _opt_int(d.get("schema_version")) or 1
        if version > SETTINGS_SCHEMA_VERSION:
            _logger.warning(
                "settings.json has schema v%d but this build supports v%d "
                "(written by a newer MindFlock); loading best-effort — "
                "unknown fields fall through to config.toml/defaults",
                version,
                SETTINGS_SCHEMA_VERSION,
            )
        else:
            while version < SETTINGS_SCHEMA_VERSION:
                migrate = _SETTINGS_MIGRATIONS.get(version)
                if migrate is None:
                    break  # tolerant store: never raise on load
                migrated = migrate(d)
                d = migrated if isinstance(migrated, dict) else d
                version += 1
        obj = cls(
            coding_cli=CodingCliSettings.from_dict(_group(d, "coding_cli")),
            ticketing=TicketingSettings.from_dict(_group(d, "ticketing")),
            auth_profiles=AuthProfilesSettings.from_dict(_group(d, "auth_profiles")),
            repository=RepositorySettings.from_dict(_group(d, "repository")),
            github=GithubSettings.from_dict(_group(d, "github")),
            engine=EngineSettings.from_dict(_group(d, "engine")),
            local_model=LocalModelSettings.from_dict(_group(d, "local_model")),
            ui=UiSettings.from_dict(_group(d, "ui")),
            platform=PlatformSettings.from_dict(_group(d, "platform")),
            general=GeneralSettings.from_dict(_group(d, "general")),
            notifications=NotificationSettings.from_dict(_group(d, "notifications")),
            extensions=ExtensionsSettings.from_dict(_group(d, "extensions")),
            peer=PeerSettings.from_dict(_group(d, "peer")),
            prefs=PrefsSettings.from_dict(_group(d, "prefs")),
            person=PersonSettings.from_dict(_group(d, "person")),
            voice=VoiceSettings.from_dict(_group(d, "voice")),
            flights=FlightsSettings.from_dict(_group(d, "flights")),
            updates=UpdatesSettings.from_dict(_group(d, "updates")),
            cleanup=CleanupSettings.from_dict(_group(d, "cleanup")),
            transfers=TransfersSettings.from_dict(_group(d, "transfers")),
            hub=HubSettings.from_dict(_group(d, "hub")),
            schema_version=version,
        )
        _derive_setup_from_store(obj)
        return obj


# --------------------------------------------------------------------------- #
# Coercion helpers (tolerant — a bad value becomes "unset" rather than raising).
# --------------------------------------------------------------------------- #
def _effort_level(v: Any) -> str:
    """A thinking-effort rung, or ``""`` for "let the CLI decide".

    Unknown values are dropped rather than raised over, like every other coercion
    in this module: it runs on every settings load, so a hand-edited file must
    never be able to take the app down. The ladder itself lives in
    :mod:`backend.providers.effort`, imported lazily because this module is
    imported by nearly everything and the provider registry is not.
    """
    level = str(v or "").strip().lower()
    if not level:
        return ""
    try:
        from backend.providers import effort as _effort

        return level if level in _effort.EFFORTS else ""
    except Exception:  # noqa: BLE001 — a partial install keeps the old behaviour
        return ""


def _on_or_blank(v: Any) -> str:
    """An on/off source setting in its stored spelling: ``"on"`` or ``""``."""
    if isinstance(v, bool):
        return "on" if v else ""
    return "on" if str(v or "").strip().lower() in ("on", "true", "yes", "1") else ""


def _opt_int(v: Any) -> Optional[int]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    try:
        s = str(v).strip()
        return int(s) if s else None
    except (TypeError, ValueError):
        return None


def _opt_nonneg_int(v: Any) -> Optional[int]:
    """:func:`_opt_int`, with a negative count read as unset."""
    n = _opt_int(v)
    return n if n is not None and n >= 0 else None


def _opt_pct(v: Any) -> Optional[int]:
    """:func:`_opt_nonneg_int`, capped at 90 (a percent of RAM)."""
    n = _opt_nonneg_int(v)
    return min(n, 90) if n is not None else None


def _opt_pos_int(v: Any) -> Optional[int]:
    """:func:`_opt_int`, with anything below 1 read as unset."""
    n = _opt_int(v)
    return n if n is not None and n >= 1 else None


def _opt_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).strip()
        return float(s) if s else None
    except (TypeError, ValueError):
        return None


def _opt_speed(v: Any) -> Optional[float]:
    """A fractional number, kept an ``int`` when whole (``2`` not ``2.0``)."""
    f = _opt_float(v)
    if f is None or f != f or f in (float("inf"), float("-inf")):  # unset / NaN
        return None
    return int(f) if f.is_integer() else f


#: The phone's scroll speed (``ui.mobile_scroll_speed``): lines per row dragged.
MOBILE_SCROLL_SPEED_DEFAULT = 3
MOBILE_SCROLL_SPEED_MIN = 1
MOBILE_SCROLL_SPEED_MAX = 8


def _opt_mobile_scroll_speed(v: Any) -> Optional[int]:
    """Whole lines per row dragged, clamped to MIN … MAX; None when unset or
    not a number (the phone then uses MOBILE_SCROLL_SPEED_DEFAULT)."""
    f = _opt_float(v)
    if f is None or f != f:  # unset / NaN
        return None
    f = max(MOBILE_SCROLL_SPEED_MIN, min(MOBILE_SCROLL_SPEED_MAX, f))
    return int(round(f))


#: The Terminal font size (``ui.terminal_font_size``), px. The browser keeps
#: the same range (frontend/src/lib/terminalFont.ts).
TERMINAL_FONT_SIZE_DEFAULT = 13
TERMINAL_FONT_SIZE_MIN = 9
TERMINAL_FONT_SIZE_MAX = 24


def _opt_terminal_font_size(v: Any) -> Optional[int]:
    """Whole px, clamped to MIN … MAX; None when unset or not a number (the
    terminals then use TERMINAL_FONT_SIZE_DEFAULT)."""
    f = _opt_float(v)
    if f is None or f != f or f in (float("inf"), float("-inf")):
        return None
    f = max(TERMINAL_FONT_SIZE_MIN, min(TERMINAL_FONT_SIZE_MAX, f))
    return int(round(f))


#: The two densities (``ui.density``, SPEC §4.2). The browser keeps the same
#: words (frontend/src/state/density.ts).
DENSITIES = ("comfortable", "compact")


def _opt_density(v: Any) -> str:
    """One of DENSITIES (case and spaces ignored); "" when unset or unknown
    (the app then draws Comfortable)."""
    w = str(v or "").strip().lower()
    return w if w in DENSITIES else ""


#: The longest item id ``ui.bars`` keeps, and how many items it keeps.
BARS_ITEM_ID_MAX = 64
BARS_ITEMS_MAX = 200


def _opt_bars(v: Any) -> Optional[dict]:
    """``ui.bars``: ``{"items": {id: bool}}`` with only string ids (at most
    BARS_ITEM_ID_MAX characters) and real booleans kept; None when unset or
    not an object. An empty ``items`` is kept (every item back at its
    default, said on purpose)."""
    if not isinstance(v, dict):
        return None
    raw = v.get("items")
    items: Dict[str, bool] = {}
    if isinstance(raw, dict):
        for k, on in raw.items():
            if len(items) >= BARS_ITEMS_MAX:
                break
            if not isinstance(k, str) or not isinstance(on, bool):
                continue
            k = k.strip()
            if k and len(k) <= BARS_ITEM_ID_MAX:
                items[k] = on
    return {"items": items}


#: The most switches ``ui.experimental`` / ``ui.row_items`` keep.
FLAGS_MAX = 64


def _opt_flags(v: Any) -> Optional[dict]:
    """``{"items": {id: bool}}`` for a set of named switches
    (``ui.experimental``, ``ui.row_items``): ids up to BARS_ITEM_ID_MAX
    characters, real booleans only, at most FLAGS_MAX; None when unset or not
    an object. ``kept`` (Experimental only) lists the ids the 1.0 update kept
    on because this computer had used them ("On: you used it before"); it is
    kept only when given."""
    if not isinstance(v, dict):
        return None
    raw = v.get("items")
    items: Dict[str, bool] = {}
    if isinstance(raw, dict):
        for k, on in raw.items():
            if len(items) >= FLAGS_MAX:
                break
            if not isinstance(k, str) or not isinstance(on, bool):
                continue
            k = k.strip()
            if k and len(k) <= BARS_ITEM_ID_MAX:
                items[k] = on
    out: dict = {"items": items}
    kept = v.get("kept")
    if isinstance(kept, list):
        out["kept"] = [
            k.strip()
            for k in kept[:FLAGS_MAX]
            if isinstance(k, str) and k.strip() and len(k.strip()) <= BARS_ITEM_ID_MAX
        ]
    return out


def _flags_out(v: dict) -> dict:
    """A cleaned ``_opt_flags`` value as settings.json stores it."""
    out: dict = {"items": dict(v.get("items") or {})}
    if "kept" in v:
        out["kept"] = list(v.get("kept") or [])
    return out


#: The ``general`` fields holding the spawn guard-rails (see GeneralSettings).
AGENT_SPAWN_CAP_FIELDS = (
    "agent_max_children",
    "agent_max_spawn_depth",
    "agent_max_spawned",
)

#: Values ``general.agent_mcp_scope`` accepts (``""`` = the default, children).
AGENT_MCP_SCOPES = ("readonly", "children", "all")


def _agent_mcp_scope(v: Any) -> str:
    """A known ``agent_mcp_scope`` value, lower-cased, else ``""`` (default)."""
    s = str(v or "").strip().lower()
    return s if s in AGENT_MCP_SCOPES else ""


def _setup_devices(v: Any) -> str:
    """``"first"`` / ``"join"`` (Setup's devices question), else ``""``."""
    s = str(v or "").strip().lower()
    return s if s in ("first", "join") else ""


def _setup_state(v: Any) -> Dict[str, dict]:
    """The first-run checklist in its full shape (every step present), from
    whatever is stored. The shape is owned by
    :mod:`backend.web.core.setup_steps`; a non-dict reads as nothing done."""
    from backend.web.core import setup_steps

    return setup_steps.normalize(v)


def _setup_compact(v: Any) -> Dict[str, dict]:
    """The on-disk form of the checklist: ``{}`` while nothing is done or
    skipped, so an untouched store serializes unchanged."""
    from backend.web.core import setup_steps

    return setup_steps.compact(v)


def _setup_repo_done(v: Any) -> bool:
    """``onboarded``'s one source of truth: the repo step is done."""
    if not isinstance(v, dict):
        return False
    repo = v.get("repo")
    return bool(isinstance(repo, dict) and repo.get("done"))


def _derive_setup_from_store(s: "Settings") -> None:
    """Checklist steps a veteran's store already proves: a configured ticket
    source means "Connect a tracker" is done. Runs on every load, idempotent,
    never un-marks."""
    import datetime as _dt

    try:
        setup = s.general.setup
        tracker = setup.get("tracker") or {}
        if s.ticketing.sources and not (tracker.get("done") or tracker.get("skipped")):
            setup["tracker"] = {
                "done": True,
                "at": _dt.datetime.now(_dt.timezone.utc)
                .replace(microsecond=0)
                .isoformat(),
            }
    except Exception:  # noqa: BLE001 — derivation never blocks a load
        pass


def _setup_mark_repo(v: Dict[str, dict]) -> Dict[str, dict]:
    """The checklist with ``repo`` done now (the ``onboarded`` migration)."""
    import datetime as _dt

    out = _setup_state(v)
    out["repo"] = {
        "done": True,
        "at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
    }
    return out


def _login_list(v: Any) -> List[str]:
    """Tailscale login names, lower-cased + de-duplicated (order kept); a
    non-list or blank entries read as nothing."""
    out: List[str] = []
    if not isinstance(v, (list, tuple)):
        return out
    for item in v:
        s = str(item or "").strip().lower() if isinstance(item, str) else ""
        if s and s not in out:
            out.append(s)
    return out


#: What the former Pause intake could turn off, in tab order (legacy record).
INTAKE_KINDS = ("tickets", "prs", "issues")


def _intake_kinds(v: Any) -> Optional[List[str]]:
    """``general.intake_paused``: ``None`` (not paused) unless ``v`` is a list,
    then its known kinds, in tab order, each once (an empty list stays an
    empty list). Legacy: nothing reads it since Pause intake was removed."""
    if not isinstance(v, (list, tuple)):
        return None
    wanted = {str(x).strip().lower() for x in v}
    return [k for k in INTAKE_KINDS if k in wanted]


#: ``general.keep_awake``'s words (backend.web.core.keep_awake.MODES).
KEEP_AWAKE_MODES = ("off", "auto", "on")


def _keep_awake_mode(v: Any) -> str:
    """``general.keep_awake`` → ``"off"`` | ``"auto"`` | ``"on"``, or ``""``
    (never set = off) for anything else."""
    s = str(v or "").strip().lower()
    return s if s in KEEP_AWAKE_MODES else ""


def _multiplexer(v: Any) -> str:
    """``general.multiplexer`` → one of :data:`backend.muxchoice.CHOICES`, or
    ``""`` (never set = auto) for anything else."""
    from backend.muxchoice import CHOICES

    s = str(v or "").strip().lower()
    return s if s in CHOICES else ""


def _opt_bool(v: Any) -> Optional[bool]:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in ("true", "1", "yes", "on"):
        return True
    if s in ("false", "0", "no", "off"):
        return False
    return None


def _git_transport(v: Any) -> str:
    """Normalize a ``git_transport`` value (see :data:`GIT_TRANSPORTS`).

    Tolerant like every other coercion here: a typo ("shh", "SSH2") becomes
    ``"auto"`` — the safe default — rather than raising and taking the whole
    store down with it. Missing/blank stays ``""`` so it falls through to the
    next resolution layer instead of pinning "auto" over a config.toml value.
    """
    s = str(v or "").strip().lower()
    if not s:
        return ""
    return s if s in GIT_TRANSPORTS else "auto"


def _str_list(v: Any) -> List[str]:
    """Normalize a stored value into a clean list of strings.

    Accepts a JSON list (from the store / API) or a comma-separated string
    (what the settings form's text input sends), dropping blanks and stray
    whitespace. Anything else yields an empty list.
    """
    if isinstance(v, (list, tuple)):
        items = v
    elif isinstance(v, str):
        items = v.split(",")
    else:
        return []
    return [s for s in (str(x).strip() for x in items) if s]


_MCP_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _agent_memory(v: Any) -> Dict[str, Any]:
    """``general.agent_memory``: only the keys and values
    :mod:`backend.providers.agent_limits` understands."""
    from backend.providers.agent_limits import clean_config

    return clean_config(v)


_SELF_WATCH_KINDS = (
    "server",
    "bridge",
    "shared",
    "session_mcp",
    "pipeline",
    "voice",
    "tmux",
    "terminal",
    "other",
)


def _self_watch_budgets(v: Any) -> Dict[str, int]:
    """``general.self_watch_budgets_mb``: known kinds with a positive MB."""
    out: Dict[str, int] = {}
    if isinstance(v, dict):
        for k, mb in v.items():
            if (
                k in _SELF_WATCH_KINDS
                and isinstance(mb, (int, float))
                and not isinstance(mb, bool)
                and mb > 0
            ):
                out[k] = int(mb)
    return out


def _mcp_server_names(v: Any) -> List[str]:
    """``general.mcp_shared_servers``: de-duplicated MCP server names, never
    ``mindflock`` (MindFlock's own server is per-session by design)."""
    out: List[str] = []
    for name in _str_list(v):
        if _MCP_NAME_RE.match(name) and name != "mindflock" and name not in out:
            out.append(name)
    return out


def _group(d: dict, key: str) -> dict:
    g = d.get(key)
    return g if isinstance(g, dict) else {}


#: Keys a per-repo override block may carry (see
#: :attr:`GithubSettings.repo_settings`). Scoped names, not the flat field's
#: ``issue_`` prefixed ones: the map it lives in already says which surface it
#: belongs to, so ``min_age_minutes`` means the same thing in both.
REPO_OVERRIDE_KEYS = (
    "agent",
    "base_branch",
    "min_age_minutes",
    "skip_authors",
    # How far autopilot carries an item ingested from this repo. Blank/absent =
    # inherit. Never "merge": a per-repo default applies to every future item
    # with no human in the loop, and merging cannot be undone. The consumer
    # enforces that; this list only decides what round-trips.
    "depth",
    # The flight plan an item from this repo flies (docs/flights.md). Blank =
    # the built-in plan for that kind cut at ``depth`` (none without a depth).
    "plan",
    # PR review ROUNDS (docs/pr-review-rounds.md): what happens when one of
    # your PRs gets a new "changes requested" review or a new batch of review
    # comments after MindFlock first handled it. Blank = "triage" (the PR's
    # session decides per request: do it / push back with a reply / ask you,
    # then does what it decided), "ask" (it triages and recommends, then waits
    # for your go-ahead), "off" (new rounds are left to you).
    "changes_requested",
)


def _repo_overrides(v: Any) -> Dict[str, dict]:
    """Normalize a ``{"owner/name": {…}}`` per-repo override map.

    Tolerant like every other coercion here — an unknown key, a bad repo slug
    or a non-dict block is dropped rather than raising, because this store is
    read on every settings load and a hand-edited file must not take the app
    down. Blank values are dropped too, which is how a card's field means
    "inherit the screen-wide default" rather than "set it to empty".
    """
    if not isinstance(v, dict):
        return {}
    out: Dict[str, dict] = {}
    for repo, block in v.items():
        slug = str(repo or "").strip()
        if not slug or not isinstance(block, dict):
            continue
        clean: dict = {}
        for key in REPO_OVERRIDE_KEYS:
            if key not in block:
                continue
            raw = block[key]
            if key == "skip_authors":
                authors = _str_list(raw)
                if authors:
                    clean[key] = authors
            elif key == "min_age_minutes":
                n = _opt_int(raw)
                if n is not None:
                    clean[key] = n
            else:
                s = str(raw or "").strip()
                if s:
                    clean[key] = s
        if clean:
            out[slug] = clean
    return out


#: Ceiling on a per-repo Verify prompt. Room for a paragraph of standing
#: instructions ("the UI is on :3000", "always check the migration ran"), not
#: for a pasted design doc: the text shares a prompt with the branch diff, and
#: the diff is the half that describes the change under test.
VERIFY_PROMPT_MAX = 2000


#: Keys a per-repo Verify override block may carry (see
#: :attr:`RepositorySettings.verify_repo_settings`). Deliberately tiny next to
#: :data:`REPO_OVERRIDE_KEYS`: a Verify card asks two questions, and every other
#: knob the feature has (the generation timeout, the caps, the poll) is a
#: property of the machine rather than of one repo.
def _non_negative_int(v: Any, default: int) -> int:
    """A stored count, tolerating the string/None/garbage a hand-edited file or a
    text input can hold. Negative reads as ``0`` — "no wait" — never as an error,
    because this runs on every settings load."""
    try:
        return max(0, int(str(v).strip()))
    except (TypeError, ValueError):
        return default


#: Ceiling on a per-repo Verify target. A URL and a sentence about how to reach
#: it ("staging needs the VPN; log in as qa@example.com"), not a runbook.
VERIFY_TARGET_MAX = 500


VERIFY_OVERRIDE_KEYS = (
    "live_branch",
    "prompt",
    "deploy_delay_minutes",
    # WHERE THE RUNNING PRODUCT IS, for this repo. The one knob that decides
    # whether this feature validates a deployment or a checkout: with it blank,
    # a verify run checks out the live branch and exercises the steps against
    # that tree on this machine — honest, and all a library or a CLI can offer.
    # With it set, both the checklist and the run are written against the thing
    # users are actually hitting. Per-repo because it is per-repo: half a flock
    # ships web apps behind a URL and half ships packages that have no such
    # thing, and a flock-wide default would be wrong for whichever half did not
    # set it.
    "target",
)


def _verify_repo_settings(v: Any) -> Dict[str, dict]:
    """Normalize a ``{"owner/name": {"live_branch": …, "prompt": …}}`` map.

    Tolerant in exactly the direction :func:`_repo_overrides` is, and for the
    same reason — this runs on every settings load, so a hand-edited file must
    never be able to take the app down: a document that is not a map, a block
    that is not a map, a blank slug and an unknown key are all dropped rather
    than raised over. Blank VALUES are dropped too, which is how a card's empty
    field means "inherit" (the flock-wide ``live_branch``, no standing notes)
    rather than "pin the empty string" — and a block left with nothing in it is
    dropped whole, so settings.json carries a row only for a repo that actually
    overrides something.

    Nothing here decides whether a repo is TRACKED; ``verify_repos`` does. A
    block for a repo that is not on the list is inert, not an opt-in — which is
    what lets the dialog leave a removed repo's live branch behind and hand it
    back unchanged if the user re-adds the repo a minute later.

    THIS IS ALSO WHERE THE OLD SHAPE DIES, and it dies quietly. Verify used to
    store a map keyed by absolute repo root under ``verify_repos``; a settings
    file written by that build hands one to :func:`_str_list`, which answers
    ``[]`` for a dict, so the repo list reads as empty and the user re-adds their
    repos by slug. There is deliberately no migration: turning a path into an
    ``owner/name`` means shelling out to ``git remote`` from the settings loader
    — a hot path that must never raise or block — for a directory that may not
    exist any more, and a wrong guess would opt some repo into unattended model
    calls nobody asked for.
    """
    if not isinstance(v, dict):
        return {}
    out: Dict[str, dict] = {}
    for repo, block in v.items():
        slug = str(repo or "").strip()
        if not slug or not isinstance(block, dict):
            continue
        clean: dict = {}
        for key in VERIFY_OVERRIDE_KEYS:
            if key not in block:
                continue
            s = str(block[key] or "").strip()
            if not s:
                continue
            if key == "target":
                s = s[:VERIFY_TARGET_MAX]
            if key == "prompt":
                # Capped on the way IN, not just on the way out: this text is
                # concatenated into the generation prompt, and a pasted file
                # would crowd out the diff — the part of that prompt that is
                # actually true about the change.
                s = s[:VERIFY_PROMPT_MAX]
            clean[key] = s
        # Not one of VERIFY_OVERRIDE_KEYS: those are all strings, and this one
        # is a list of maps with its own rules (see _verify_environments).
        envs = _verify_environments(block.get("environments"))
        if envs:
            clean["environments"] = envs
        if clean:
            out[slug] = clean
    return out


#: Most environments one repo may name. A repo has a handful — live, staging, a
#: sandbox or two — and every one is a row in a Verify stop's "where" picker, so
#: a list long enough to need scrolling is a list nobody chose from.
VERIFY_ENVIRONMENTS_MAX = 20

#: Longest environment name, and the one shape it may take.
VERIFY_ENV_NAME_MAX = 40
_VERIFY_ENV_NAME_RE = re.compile(r"^[a-z0-9_-]{1,%d}$" % VERIFY_ENV_NAME_MAX)

#: Names an environment may NOT take. ``branch`` is the Verify stop's other
#: "where" answer — "this branch's own code, no deployment" — and the stop stores
#: both in one field, so an environment called ``branch`` could never be chosen.
VERIFY_ENV_RESERVED = frozenset({"branch"})

#: Ceiling on one environment's deploy wait: a day. Longer than any real pipeline,
#: short enough that a typo cannot park a route for a month.
VERIFY_ENV_DEPLOY_MAX = 1440

#: What a git branch name may look like here. Narrower than git's own rule on
#: purpose: this string is interpolated into a fetch refspec and into a shell
#: line the checker is told to run, so anything odd reads as "no branch" rather
#: than being carried into either.
_VERIFY_ENV_BRANCH_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]{0,199}$")


#: ``live``'s ``production``: it runs somewhere, nothing to deploy, ask later.
VERIFY_PRODUCTION_KINDS = ("runs", "nothing", "later")
#: ``live``'s ``ready``: how a deploy is seen (minutes passed, GitHub's
#: deployment or workflow, the version address showing the commit).
VERIFY_READY_KINDS = ("minutes", "github", "url")


def _verify_environments(v: Any) -> List[dict]:
    """Normalize one repo's ``environments`` list (see
    :attr:`RepositorySettings.verify_repo_settings`).

    ``[{"name", "reach", "branch", "deploy_minutes"}]``, in the order given.
    Tolerant the way the rest of the block is — this runs on every settings
    load — so a bad entry is DROPPED, never raised over: a non-map, a name that
    is not 1..40 of ``[a-z0-9_-]`` (case is folded first, so "Staging" is kept
    as "staging"), the reserved name ``branch``, and a repeat of a name already
    seen (first wins, so the dialog's top row is the one that counts).

    ``reach`` and ``branch`` may be blank and are real answers when they are:
    no reach = "use what you know about this repo", no branch = "it does not
    deploy from git, check the plan's own commit". A branch that is not a
    plausible ref name reads as blank rather than as a string git (or the
    checker's shell) would be handed. ``deploy_minutes`` is clamped to
    0..:data:`VERIFY_ENV_DEPLOY_MAX`; garbage reads as 0.
    """
    if not isinstance(v, list):
        return []
    out: List[dict] = []
    seen: set = set()
    for raw in v:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip().lower()
        if not _VERIFY_ENV_NAME_RE.match(name) or name in VERIFY_ENV_RESERVED:
            continue
        if name in seen:
            continue
        branch = str(raw.get("branch") or "").strip()
        if branch and (".." in branch or not _VERIFY_ENV_BRANCH_RE.match(branch)):
            branch = ""
        seen.add(name)
        env = {
            "name": name,
            "reach": str(raw.get("reach") or "").strip()[:VERIFY_TARGET_MAX],
            "branch": branch,
            "deploy_minutes": min(
                VERIFY_ENV_DEPLOY_MAX,
                _non_negative_int(raw.get("deploy_minutes"), 0),
            ),
        }
        # Where the project runs once merged (wave 1.28, core.work_open):
        # kept only on ``live`` and only with a known value, so a hand-edit
        # can't put anything else here.
        if name == "live":
            prod = str(raw.get("production") or "").strip()
            if prod in VERIFY_PRODUCTION_KINDS:
                env["production"] = prod
                ready = str(raw.get("ready") or "").strip()
                env["ready"] = ready if ready in VERIFY_READY_KINDS else "minutes"
                url = str(raw.get("version_url") or "").strip()
                if url and re.match(r"^https?://\S+$", url, re.I):
                    env["version_url"] = url[:VERIFY_TARGET_MAX]
        out.append(env)
        if len(out) >= VERIFY_ENVIRONMENTS_MAX:
            break
    return out


#: ``repository.worktree_setup`` ``dependencies`` values (mirrors
#: ``backend.worktree_prepare.DEPENDENCY_MODES``).
WORKTREE_DEPENDENCY_MODES = ("auto", "install", "off")


def _worktree_setup(v: Any) -> Dict[str, dict]:
    """Normalize ``repository.worktree_setup`` (see the field). Tolerant: a
    blank key, a non-map block, an unknown key or a bad value is dropped, and a
    block left empty is dropped whole."""
    if not isinstance(v, dict):
        return {}
    out: Dict[str, dict] = {}
    for repo, block in v.items():
        key = str(repo or "").strip()
        if not key or not isinstance(block, dict):
            continue
        clean: dict = {}
        for k in ("setup_commands", "copy_untracked"):
            items = block.get(k)
            if isinstance(items, list):
                vals = [
                    str(x).strip() for x in items if isinstance(x, str) and x.strip()
                ]
                if vals:
                    clean[k] = vals
        dep = str(block.get("dependencies") or "").strip().lower()
        if dep in WORKTREE_DEPENDENCY_MODES:
            clean["dependencies"] = dep
        if clean:
            out[key] = clean
    return out


def _repo_routes(v: Any) -> Dict[str, str]:
    """Normalize ``repository.repo_routes``: a blank slug or route is dropped
    (absent = your default), a value that is not text too. Never raises."""
    if not isinstance(v, dict):
        return {}
    out: Dict[str, str] = {}
    for repo, rid in v.items():
        key = str(repo or "").strip()
        val = rid.strip()[:120] if isinstance(rid, str) else ""
        if key and val:
            out[key] = val
    return out


def repo_route_for(slug: str, settings: Optional["Settings"] = None) -> str:
    """The route a project's page picked for repo ``slug`` (``""`` = your
    default), matched like :func:`repo_branches_for`: case and spacing
    ignored. Never raises."""
    want = str(slug or "").strip().lower()
    if not want:
        return ""
    try:
        st = settings if settings is not None else load_settings()
        table = st.repository.repo_routes or {}
    except Exception:  # noqa: BLE001 — a settings fault never blocks New
        return ""
    for key, rid in table.items():
        if str(key).strip().lower() == want:
            return str(rid or "").strip()
    return ""


#: The keys a ``repository.repo_branches`` block may carry.
REPO_BRANCH_KEYS = ("base_branch", "pr_base_branch")


def _repo_branches(v: Any) -> Dict[str, dict]:
    """Normalize a ``{"owner/name": {"base_branch": …, "pr_base_branch": …}}`` map.

    Tolerant like :func:`_repo_overrides`: a non-map, a blank slug, an unknown
    key and a blank value are dropped, and a block left with nothing in it is
    dropped whole — so a repo with no override costs nothing in settings.json.
    """
    if not isinstance(v, dict):
        return {}
    out: Dict[str, dict] = {}
    for repo, block in v.items():
        slug = str(repo or "").strip()
        if not slug or not isinstance(block, dict):
            continue
        clean = {
            k: str(block[k]).strip()
            for k in REPO_BRANCH_KEYS
            if k in block and str(block[k] or "").strip()
        }
        if clean:
            out[slug] = clean
    return out


def repo_branches_for(slug: str, settings: Optional["Settings"] = None) -> tuple:
    """``(base_branch, pr_base_branch)`` configured for repo ``slug``.

    ``("", "")`` when the repo has no ``repository.repo_branches`` block (or no
    slug is known): the caller then applies the flock-wide chain unchanged. A
    block with only ``base_branch`` answers it for both — see the field's
    comment for why the flat ``pr_base_branch`` is not inherited there.
    """
    want = str(slug or "").strip().lower()
    if not want:
        return ("", "")
    try:
        st = settings if settings is not None else load_settings()
        table = st.repository.repo_branches or {}
    except Exception:  # noqa: BLE001 — a settings fault must never block a launch
        return ("", "")
    for key, block in table.items():
        if str(key).strip().lower() == want and isinstance(block, dict):
            base = str(block.get("base_branch") or "").strip()
            pr = str(block.get("pr_base_branch") or "").strip() or base
            return (base, pr)
    return ("", "")


# --------------------------------------------------------------------------- #
# Load / save
# --------------------------------------------------------------------------- #
def settings_path() -> Path:
    """Path to ``settings.json``.

    Honors ``$MINDFLOCK_SETTINGS_FILE`` (used by tests to point at a tmp file);
    otherwise ``<config dir>/settings.json`` (``~/.mindflock/settings.json``).
    """
    env = os.environ.get("MINDFLOCK_SETTINGS_FILE")
    if env:
        from backend.config.home_guard import guard

        return Path(guard(env, "settings store"))
    return Path(GetConfigDir()) / SettingsFileName


# Process-lifetime cache of the parsed store. `resolve` reads it on the hot path
# (once per config field), so we avoid re-reading + re-parsing the file each
# call. Any save invalidates it; tests can call `invalidate()` directly.
_CACHE: Optional[Settings] = None
_CACHE_PATH: Optional[str] = None
#: Goes up at every :func:`invalidate`: a read that began before a save must
#: not be kept as the process's copy after it.
_CACHE_GEN = 0
_CACHE_LOCK = threading.Lock()


def invalidate() -> None:
    """Drop the in-memory settings cache (call after an out-of-band file change
    or when switching ``$MINDFLOCK_SETTINGS_FILE`` mid-process, e.g. in tests)."""
    global _CACHE, _CACHE_PATH, _CACHE_GEN
    with _CACHE_LOCK:
        _CACHE = None
        _CACHE_PATH = None
        _CACHE_GEN += 1


def load_settings() -> Settings:
    """Load the settings store, or an all-empty :class:`Settings` on any problem.

    Never raises: a missing file, a permission error, or corrupt JSON all yield
    empty settings so callers can read the store unconditionally. Cached for the
    process; the cache keys on the resolved path so a changed
    ``$MINDFLOCK_SETTINGS_FILE`` is picked up.
    """
    global _CACHE, _CACHE_PATH
    path = settings_path()
    key = str(path)
    with _CACHE_LOCK:
        if _CACHE is not None and _CACHE_PATH == key:
            return _CACHE
        gen = _CACHE_GEN

    try:
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except (OSError, ValueError):
        parsed = {}

    settings = Settings.from_dict(parsed if isinstance(parsed, dict) else {})
    with _CACHE_LOCK:
        if gen == _CACHE_GEN:
            _CACHE = settings
            _CACHE_PATH = key
    return settings


class SettingsUnreadable(Exception):
    """``settings.json`` exists but can't be read or parsed."""


#: What a route answers (409) when a save is refused because settings.json
#: exists but can't be read — saving would replace it with defaults.
UNREADABLE_HINT = "settings.json couldn't be read — fix or delete it"


_WRITE_MUTEX = threading.RLock()
_WRITE_DEPTH = 0


@contextmanager
def writing() -> Iterator[None]:
    """Hold this around a read-change-save of the settings. Two at once (a
    person's save and one the server makes itself, or the pipeline process's)
    each read the file, and the later save put back what the earlier one had
    changed. Reentrant within a thread; a lock file that can't be opened still
    leaves the lock between this process's threads."""
    global _WRITE_DEPTH
    with _WRITE_MUTEX:
        fd = None
        if _WRITE_DEPTH == 0:
            path = settings_path()
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                fd = os.open(str(path) + ".lock", os.O_CREAT | os.O_RDWR, 0o600)
                compat.flock(fd, compat.LOCK_EX)
            except OSError:
                pass
        _WRITE_DEPTH += 1
        try:
            yield
        finally:
            _WRITE_DEPTH -= 1
            if fd is not None:
                os.close(fd)  # closing it releases the lock


def _one_at_a_time(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with writing():
            return fn(*args, **kwargs)

    return run


def load_settings_strict() -> Settings:
    """The settings store, read from disk — but RAISES
    :class:`SettingsUnreadable` when the file exists and can't be read or
    isn't a JSON object (a missing file is empty settings).

    For callers that would do damage by mistaking a broken file for an empty
    one: settings sync reads "every source is gone, every token cleared" and
    spreads that to every device; a read-modify-write saves over the file the
    user could still fix. Bypasses (and leaves alone) the cache."""
    path = settings_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except OSError as err:
        raise SettingsUnreadable("%s couldn't be read: %s" % (path, err)) from err
    try:
        parsed = json.loads(raw)
    except ValueError as err:
        raise SettingsUnreadable("%s isn't valid JSON: %s" % (path, err)) from err
    if not isinstance(parsed, dict):
        raise SettingsUnreadable("%s isn't a JSON object" % path)
    return Settings.from_dict(parsed)


def save_settings(settings: Settings) -> None:
    """Persist the settings store atomically with owner-only permissions.

    Writes ``settings.json`` (mode 0600, dir 0700 — it holds secrets) via a
    temp file + ``os.replace`` so a concurrent reader never sees a partial file.
    Invalidates the in-memory cache.
    """
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass  # best-effort (e.g. a tmp dir we don't own)

    data = json.dumps(settings.to_dict(), indent=2, ensure_ascii=False) + "\n"

    try:
        atomic_write_text(path, data, mode=0o600, prefix=".settings.")
    finally:
        invalidate()


@_one_at_a_time
def update_settings(**group_patches: dict) -> Settings:
    """Read-modify-write one or more groups and persist.

    Each keyword is a group name (``github``, ``coding_cli`` …) mapped to a
    dict of field->value. Only the provided fields are changed; the rest of the
    store is preserved. An empty-string value for a field clears it (falls back
    through the resolution chain). Returns the new state.

    Example::

        update_settings(github={"token": "ghp_…"}, repository={"url": "…"})

    Raises :class:`SettingsUnreadable` (and saves nothing) when the file
    exists but doesn't parse: read as empty, the save would replace every
    token and source with defaults — and settings sync would then spread
    "all deleted" to every device. A missing file is empty settings.
    """
    current = load_settings_strict()
    merged = current.to_dict()
    for group, patch in group_patches.items():
        if not isinstance(patch, dict):
            continue
        base = dict(merged.get(group, {}))
        for k, v in patch.items():
            if v is None or v == "":
                base.pop(k, None)  # clear -> fall through to next layer
            else:
                base[k] = v
        if base:
            merged[group] = base
        else:
            merged.pop(group, None)
    new_settings = Settings.from_dict(merged)
    save_settings(new_settings)
    return new_settings


@_one_at_a_time
def set_ticketing_sources(sources: list) -> Settings:
    """Replace the whole ticketing sources list and persist.

    ``sources`` is a list of dicts (each a :class:`TicketingSource` shape). The
    field-merge :func:`update_settings` can't express a list replacement, so the
    ticketing CRUD endpoints go through here. Returns the new state.
    Raises :class:`SettingsUnreadable` like :func:`update_settings`.
    """
    current = load_settings_strict()
    merged = current.to_dict()
    clean = [s for s in (sources or []) if isinstance(s, dict) and s.get("provider")]
    if clean:
        merged["ticketing"] = {"sources": clean}
    else:
        merged.pop("ticketing", None)
    new_settings = Settings.from_dict(merged)
    save_settings(new_settings)
    return new_settings


@_one_at_a_time
def set_auth_profiles(profiles: list) -> Settings:
    """Replace the whole auth-profiles list and persist.

    ``profiles`` is a list of dicts (each an :class:`AuthProfile` shape). Same
    reason :func:`set_ticketing_sources` exists: the field-merge
    :func:`update_settings` can't express a list replacement. The group's
    ``default_profile`` scalar is preserved — unless it names a profile that no
    longer exists, in which case it is cleared so new sessions can't resolve to
    a deleted identity. Returns the new state. Raises
    :class:`SettingsUnreadable` like :func:`update_settings`.
    """
    current = load_settings_strict()
    merged = current.to_dict()
    clean = [p for p in (profiles or []) if isinstance(p, dict) and p.get("id")]
    group = dict(merged.get("auth_profiles", {}))
    if clean:
        group["profiles"] = clean
    else:
        group.pop("profiles", None)
    from backend.providers.auth_profiles import stamp_new_pools

    stamp_new_pools(current.auth_profiles.to_dict().get("profiles") or [], clean, group)
    if group.get("default_profile") and group["default_profile"] not in {
        p["id"] for p in clean
    }:
        group.pop("default_profile", None)
    if group:
        merged["auth_profiles"] = group
    else:
        merged.pop("auth_profiles", None)
    new_settings = Settings.from_dict(merged)
    save_settings(new_settings)
    return new_settings


# --------------------------------------------------------------------------- #
# The single resolution accessor: env → settings.json → config.toml → default
# --------------------------------------------------------------------------- #
_SENTINEL = object()


def _is_unset(v: Any) -> bool:
    """A value counts as 'unset' (fall through) when it is None, "", or {}."""
    return v is None or v == "" or v == {}


def resolve(
    *,
    env: Optional[str],
    settings_getter: Callable[[Settings], Any],
    toml_value: Any = _SENTINEL,
    default: Any,
    coerce: Optional[Callable[[str], Any]] = None,
) -> Any:
    """Resolve one value through ``env → settings.json → config.toml → default``.

    * ``env``: environment variable name to check first (or ``None`` to skip).
    * ``settings_getter``: reads the field from a :class:`Settings` (e.g.
      ``lambda s: s.github.token``).
    * ``toml_value``: the value the caller already parsed from ``config.toml``
      (pass :data:`_SENTINEL`/omit when there is none).
    * ``default``: the built-in fallback.
    * ``coerce``: applied to a raw *env-var string* (env values are always str).

    A value is skipped ("unset") when it is ``None``, ``""`` or ``{}``.
    """
    if env:
        ev = os.environ.get(env)
        if ev is not None and ev != "":
            return coerce(ev) if coerce else ev

    sv = settings_getter(load_settings())
    if not _is_unset(sv):
        return sv

    if toml_value is not _SENTINEL and not _is_unset(toml_value):
        return toml_value

    return default


def resolve_str(
    *, env=None, settings_getter, toml_value=_SENTINEL, default: str = ""
) -> str:
    return resolve(
        env=env, settings_getter=settings_getter, toml_value=toml_value, default=default
    )


def resolve_int(
    *, env=None, settings_getter, toml_value=_SENTINEL, default: Optional[int] = None
) -> Optional[int]:
    return resolve(
        env=env,
        settings_getter=settings_getter,
        toml_value=toml_value,
        default=default,
        coerce=_opt_int,
    )


def resolve_bool(
    *, env=None, settings_getter, toml_value=_SENTINEL, default: Optional[bool] = None
) -> Optional[bool]:
    return resolve(
        env=env,
        settings_getter=settings_getter,
        toml_value=toml_value,
        default=default,
        coerce=_opt_bool,
    )


def resolve_path(
    *, env=None, settings_getter, toml_value=_SENTINEL, default: Optional[Path] = None
) -> Optional[Path]:
    v = resolve(
        env=env, settings_getter=settings_getter, toml_value=toml_value, default=default
    )
    if v is None or v == "":
        return None
    return v if isinstance(v, Path) else Path(str(v)).expanduser()
