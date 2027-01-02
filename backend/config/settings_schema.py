"""The settings registry: one typed list of every setting (SPEC §9.1–9.5).

Settings search, the scope chips, "Changed from default" and
``mindflock settings get|set|list|reset`` all read this one list, so a setting
is findable, resettable and reachable from the CLI the moment it is here.

Where the entries come from:

* **settings.json** — every field of every group dataclass in
  :mod:`backend.config.settings` (the ``prefs`` group included) is walked with
  :func:`dataclasses.fields`. Each field must be either placed here
  (:data:`_PLACED`: its section, card, label, help, aliases…) or named as
  app-written state that is not a setting (:data:`NOT_SETTINGS`, with the
  reason). ``tests/unit/test_settings_schema.py`` fails on a field that is
  neither, so a new field has to be placed on purpose. Its scope is read off
  settings sync's own classification (``SYNCED`` → All computers, ``LOCAL`` →
  This computer, :mod:`backend.web.core.settings_sync`).
* **This browser** — the few settings that live only in a browser's
  localStorage (:data:`_BROWSER`). The server never sees their values; the
  frontend fills them in (``frontend/src/lib/settingsSchema.ts``).

The id is the settings.json key (``group.field``) — what a row's ⋯ › Copy key
copies and the CLI takes. Browser entries use ``browser.<name>``.

Sections follow the 1.0 tree (SPEC §9.3): five groups, twenty sections, plus
the per-project pages. :func:`schema_payload` is what ``GET
/api/settings/schema`` serves (with current values and ``changed``);
:func:`registry_document` is the value-free copy ``scripts/gen_schemas.py``
writes to ``docs/schemas/settings.registry.json``.
"""

from __future__ import annotations

import dataclasses
import os
import typing
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from backend import muxchoice
from backend.config import settings as settings_store

__all__ = [
    "SCOPES",
    "CONTROLS",
    "EDITOR_SURFACES",
    "SECTION_GROUPS",
    "Section",
    "SECTIONS",
    "SettingDef",
    "NOT_SETTINGS",
    "SECRET_IDS",
    "registry",
    "get_def",
    "current_value",
    "is_changed",
    "schema_payload",
    "registry_document",
]

#: Bump when an entry's shape changes (not when entries are added).
REGISTRY_VERSION = 1

#: Where a setting is kept: this machine's settings.json, this browser's
#: localStorage, or settings.json and carried to every device by sync.
#: The chip words (SPEC §9.1) are the frontend's: This computer · This
#: browser · All computers.
SCOPES = ("computer", "browser", "synced")

#: The control a row draws. ``editor``: a list or table edited in its own
#: editor (a drill-in, a dialog); search still lands on its row.
CONTROLS = (
    "switch",
    "number",
    "text",
    "secret",
    "select",
    "list",
    "path",
    "editor",
)

#: Where a setting is edited. ``settings``: a row in Settings. The others are
#: settings whose editor lives elsewhere but that search must still find
#: (SPEC §9.2): ``incoming`` (the Incoming page), ``layout`` (Appearance ›
#: Layout, today's Customize), ``keyboard`` (the shortcut editor),
#: ``accounts`` (Accounts & limits' own cards and dialog), ``project`` (a
#: project page in Settings), ``routes`` (the Routes page).
EDITOR_SURFACES = (
    "settings",
    "incoming",
    "layout",
    "keyboard",
    "accounts",
    "project",
    "routes",
)

#: The nav's groups, in order (SPEC §9.3).
SECTION_GROUPS = (
    ("you", "You"),
    ("agents", "Agents"),
    ("work", "Work"),
    ("devices", "Computers & people"),
    ("mindflock", "MindFlock"),
    ("projects", "Projects"),
)


@dataclass(frozen=True)
class Section:
    """One section of the Settings nav.

    ``norm`` is the scope the section states once in its lede; a row carries a
    scope chip only when its own scope differs (SPEC §9.1)."""

    id: str
    group: str
    label: str
    norm: str
    lede: str

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


#: The twenty sections plus the per-project pages, in nav order.
SECTIONS: Tuple[Section, ...] = (
    # YOU
    Section("general", "you", "General", "computer", "Help, sessions and start-up."),
    Section(
        "appearance",
        "you",
        "Appearance",
        "synced",
        "How MindFlock looks, on all your computers.",
    ),
    Section(
        "notifications",
        "you",
        "Notifications",
        "synced",
        "Where alerts go and what sends one.",
    ),
    Section(
        "voice",
        "you",
        "Voice",
        "computer",
        "Talk to your sessions and hear them back.",
    ),
    Section("keyboard", "you", "Keyboard", "synced", "Every shortcut, and your own."),
    # AGENTS
    Section(
        "agents",
        "agents",
        "Agents",
        "synced",
        "Which agent starts and how new sessions begin.",
    ),
    Section(
        "accounts",
        "agents",
        "Accounts & limits",
        "computer",
        "Your accounts, what happens at a limit, and spending.",
    ),
    Section(
        "agent-teams",
        "agents",
        "Agent teams",
        "synced",
        "Workers that sessions start, and the tools they share.",
    ),
    # WORK
    Section(
        "new-work",
        "work",
        "Incoming",
        "synced",
        "Tickets, ideas, sending tasks and the schedule.",
    ),
    Section(
        "routes",
        "work",
        "Routes & checks",
        "synced",
        "How far work goes by itself, and how it is checked.",
    ),
    Section(
        "projects-git",
        "work",
        "Projects & git",
        "synced",
        "Folders, branches, your editor and commits.",
    ),
    Section(
        "connections",
        "work",
        "Connections",
        "computer",
        "GitHub, your ticket tracker and your agents: what MindFlock talks to.",
    ),
    Section(
        "cleanup",
        "work",
        "Disk cleanup",
        "computer",
        "When copies of your repos are put away in Left over.",
    ),
    # DEVICES & PEOPLE
    Section(
        "computers",
        "devices",
        "Your computers",
        "computer",
        "This computer, your other computers, and what moves between them.",
    ),
    Section(
        "phone",
        "devices",
        "Your phone",
        "computer",
        "Get MindFlock on your phone.",
    ),
    Section(
        "people",
        "devices",
        "People",
        "computer",
        "Connections to other people's MindFlock.",
    ),
    Section(
        "security",
        "devices",
        "Access & security",
        "computer",
        "Who may open MindFlock, and with what.",
    ),
    # MINDFLOCK
    Section(
        "health",
        "mindflock",
        "Health",
        "computer",
        "The tools MindFlock needs, and how this computer copes.",
    ),
    Section(
        "updates",
        "mindflock",
        "Updates",
        "computer",
        "How this computer takes a new version.",
    ),
    Section(
        "extensions",
        "mindflock",
        "Extensions",
        "synced",
        "Extra windows and commands.",
    ),
    Section(
        "experimental",
        "mindflock",
        "Experimental",
        "computer",
        "Advanced, rarely needed or unfinished.",
    ),
    # PROJECTS
    Section(
        "projects",
        "projects",
        "Projects",
        "synced",
        "Overrides for one repo.",
    ),
)

_SECTION_IDS = frozenset(s.id for s in SECTIONS)

#: Secrets: masked on read (``•••set`` / ``""``), never served in the clear.
#: The same set as ``backend.web.addons.settings._SECRET_FIELDS`` (a test
#: pins the two together).
SECRET_IDS = frozenset(
    {
        "github.token",
        "general.auth_token",
        "notifications.ntfy_token",
        "voice.stt_api_key",
        "voice.tts_api_key",
    }
)

_MASK = "\u2022\u2022\u2022set"  # addons/base.py SECRET_MASK, without the import


@dataclass(frozen=True)
class SettingDef:
    """One setting. Field names are the registry's wire format (SPEC §9.1,
    T-011): ``{id, section, card, label, help, aliases, control, default,
    scope, fold, editor_surface, env_override}`` plus the details a control
    needs (``options``, ``min``, ``max``, ``unit``), ``secret``,
    ``file_only`` (no control in the 0.24 UI: settings.json by hand only) and
    where the value lives: ``storage`` is ``settings.json`` or
    ``localStorage``; for a browser entry ``storage_key`` is the localStorage
    key, ``storage_field`` a field inside its JSON object (or ""), and
    ``storage_format`` how the text is read (``text``, ``flag`` for "1"/"0",
    ``json``). A notification rule's ``storage_key`` names the two lists that
    hold it."""

    id: str
    section: str
    card: str
    label: str
    help: str
    control: str
    default: Any
    scope: str
    aliases: Tuple[str, ...] = ()
    fold: bool = False
    editor_surface: str = "settings"
    env_override: Optional[str] = None
    options: Optional[Tuple[str, ...]] = None
    min: Optional[float] = None
    max: Optional[float] = None
    unit: str = ""
    secret: bool = False
    file_only: bool = False
    storage: str = "settings.json"
    storage_key: str = ""
    storage_field: str = ""
    storage_format: str = ""

    def to_dict(self) -> dict:
        d = dataclasses.asdict(self)
        d["aliases"] = list(self.aliases)
        if self.options is not None:
            d["options"] = list(self.options)
        return d


class _Place(typing.NamedTuple):
    """Where a settings.json field shows (the hand-written part of an entry).
    ``default`` is what an unset value means to the app; :data:`_FROM_FIELD`
    takes the dataclass default."""

    section: str
    card: str
    label: str
    help: str
    aliases: Tuple[str, ...] = ()
    control: str = ""
    default: Any = None
    fold: bool = False
    surface: str = "settings"
    env: Optional[str] = None
    options: Optional[Tuple[str, ...]] = None
    min: Optional[float] = None
    max: Optional[float] = None
    unit: str = ""
    file_only: bool = False


_FROM_FIELD = object()


def _p(
    section: str,
    card: str,
    label: str,
    help: str,
    *aliases: str,
    control: str = "",
    default: Any = _FROM_FIELD,
    fold: bool = False,
    surface: str = "settings",
    env: Optional[str] = None,
    options: Optional[Tuple[str, ...]] = None,
    min: Optional[float] = None,
    max: Optional[float] = None,
    unit: str = "",
    file_only: bool = False,
) -> _Place:
    return _Place(
        section,
        card,
        label,
        help,
        tuple(aliases),
        control,
        default,
        fold,
        surface,
        env,
        options,
        min,
        max,
        unit,
        file_only,
    )


#: Every settings.json field that is a setting, placed in the 1.0 tree.
#: Labels: sentence case, at most 6 words. Help: one line, at most 80
#: characters, says what it is (SPEC §9.1). ``default`` is what an unset
#: value means to the app when that differs from the dataclass default.
_PLACED: Dict[str, _Place] = {
    # ---- coding_cli ------------------------------------------------------
    "coding_cli.default_provider": _p(
        "agents",
        "Default agent",
        "Default agent",
        "The agent CLI new sessions start with",
        "default cli",
        "provider",
        "claude",
        "codex",
        "which agent",
        control="select",
        default="",
    ),
    "coding_cli.assistant_provider": _p(
        "agents",
        "Default agent",
        "Agent for the assistant",
        "The agent the built-in assistant runs; blank uses the default agent",
        "assistant",
        "helper agent",
        fold=True,
    ),
    "coding_cli.binary_paths": _p(
        "agents",
        "Installed agents",
        "Program paths",
        "Where each agent's program is, when it is not on your PATH",
        "binary",
        "binary path",
        "executable",
        "which",
        "path to cli",
        control="editor",
    ),
    "coding_cli.default_launch_args": _p(
        "agents",
        "Installed agents",
        "Extra flags",
        "Flags added to every launch of an agent",
        "launch flags",
        "arguments",
        "args",
        "cli flags",
        "yolo",
        "skip permissions",
        "dangerously",
        control="editor",
    ),
    # ---- ticketing -------------------------------------------------------
    "ticketing.sources": _p(
        "new-work",
        "Sources",
        "Ticket sources",
        "Trackers MindFlock takes tickets from",
        "shortcut",
        "jira",
        "linear",
        "asana",
        "tracker",
        "tickets",
        "intake",
        control="editor",
        surface="incoming",
    ),
    # ---- auth_profiles ---------------------------------------------------
    "auth_profiles.profiles": _p(
        "accounts",
        "Accounts",
        "Accounts",
        "Your agent accounts and API keys, in the order they are used",
        "account",
        "profile",
        "login",
        "api key",
        "openrouter",
        "second account",
        control="editor",
        surface="accounts",
    ),
    "auth_profiles.default_profile": _p(
        "accounts",
        "Accounts",
        "Account new sessions use",
        "Blank uses each agent's own sign-in",
        "default account",
        "default profile",
        control="select",
        surface="accounts",
    ),
    "auth_profiles.pools": _p(
        "accounts",
        "Accounts",
        "Account pools",
        "Each agent's accounts in order, and what happens at a limit",
        "pool",
        "rotation",
        "left out",
        "kept for sessions you start",
        "switch accounts",
        "usage limit",
        control="editor",
        default={},
        surface="accounts",
    ),
    # ---- repository ------------------------------------------------------
    "repository.url": _p(
        "projects-git",
        "Folders",
        "Repo for ticket sessions",
        "The repo tickets are worked in when a source names none",
        "repo url",
        "clone url",
        "git url",
        "repository",
        env="MINDFLOCK_REPO_URL",
    ),
    "repository.workspace_dir": _p(
        "projects-git",
        "Folders",
        "Folder for ticket and PR sessions",
        "Where ticket and PR sessions keep their copy of the repo",
        "Folder for ticket copies",
        "workspace",
        "worktree folder",
        "workspaces",
        "clone folder",
        control="path",
        default="./workspaces",
        env="MINDFLOCK_WORKSPACE_DIR",
    ),
    "repository.base_branch": _p(
        "projects-git",
        "Branches",
        "Default base branch",
        "New session branches start here; blank uses the repo's default",
        "base",
        "main",
        "master",
        "trunk",
        "fork from",
        env="MINDFLOCK_BASE_BRANCH",
    ),
    "repository.pr_base_branch": _p(
        "projects-git",
        "Branches",
        "Default PR base branch",
        "Where Open PR points; blank is the branch the session started from",
        "Branch PRs go into",
        "pr base",
        "target branch",
        "merge into",
        "pull request base",
    ),
    "repository.repo_branches": _p(
        "projects",
        "Branches",
        "Branches per project",
        "A base and PR branch for one repo, over the defaults",
        "per repo branch",
        "repo branches",
        control="editor",
        surface="project",
    ),
    "repository.repo_routes": _p(
        "projects",
        "Default route",
        "Default route per project",
        "The route New picks for one repo, over your default",
        "project route",
        "repo route",
        "default route",
        control="editor",
        surface="project",
    ),
    "repository.live_branch": _p(
        "projects-git",
        "Branches",
        "Live branch",
        "Work merged here counts as shipped",
        "production",
        "release branch",
        "deployed",
        "live",
        default="main",
    ),
    "repository.git_transport": _p(
        "projects-git",
        "Folders",
        "How repos are cloned",
        "SSH or HTTPS for a repo given as owner/name",
        "ssh",
        "https",
        "clone",
        "git transport",
        control="select",
        default="auto",
        options=settings_store.GIT_TRANSPORTS,
        fold=True,
        env="MINDFLOCK_GIT_TRANSPORT",
        file_only=True,
    ),
    "repository.default_route": _p(
        "routes",
        "Defaults",
        "Default route for new sessions",
        "The route New picks for you; a project's page can pick its own",
        "goes as far as",
        "default route",
        "fast track",
        "ship",
        "route",
        control="editor",
    ),
    "repository.ship_ask_first": _p(
        "routes",
        "Defaults",
        "Ask me before it ships",
        "New starts with its Ask me before it ships ticked",
        "ask first",
        "ask before shipping",
        "confirm before push",
        "approve before ship",
        default=False,
    ),
    "repository.fasttrack_depth": _p(
        "routes",
        "Defaults",
        "Default route for batches",
        "How far a batch or ticket run goes by itself",
        "goes as far as",
        "fast track",
        "depth",
        "commit",
        "push",
        "open pr",
        "merge when green",
        "ship",
        control="select",
        default="off",
        options=("off", "commit", "push", "pr", "merge"),
    ),
    "repository.precommit_retry_hooks": _p(
        "projects-git",
        "Commits",
        "Pre-commit hooks to retry",
        "Hooks MindFlock may skip when they fail without changing files",
        "pre-commit",
        "precommit",
        "hooks",
        "retry",
        "skip hook",
        fold=True,
    ),
    "repository.fasttrack_failure_notes": _p(
        "routes",
        "Defaults",
        "Tell the agent when shipping fails",
        "It gets a one-line note on what failed, and tries again",
        "failure notes",
        "halt",
        "ship failed",
    ),
    "repository.verify_repos": _p(
        "routes",
        "Verify",
        "Repos checked after they ship",
        "Merged work in these repos gets a check after it ships",
        "Repos to verify",
        "check work after it ships",
        "verify",
        "checklist",
        "after merge",
        "qa",
        control="list",
    ),
    "repository.verify_enabled": _p(
        "routes",
        "Verify",
        "Run checks after shipping",
        "Off pauses every automatic check, in every repo",
        "check work after it ships",
        "verify",
        "pause verify",
        "checks",
    ),
    "repository.verify_use_conversation": _p(
        "routes",
        "Verify",
        "Checks may read the conversation",
        "A checklist may use the session's conversation to know what changed",
        "transcript",
        "conversation",
        "verify context",
        fold=True,
        file_only=True,
    ),
    "repository.deploy_delay_minutes": _p(
        "routes",
        "Verify",
        "Wait after merge",
        "Minutes after a merge before its check is due · Default: 5",
        "deploy delay",
        "deploy",
        "wait",
        min=0,
        unit="min",
    ),
    "repository.verify_repo_settings": _p(
        "projects",
        "Verify",
        "Verify per project",
        "Environments, deploy delay, target and notes for one repo",
        "verify environments",
        "staging",
        "deploy target",
        control="editor",
        surface="project",
    ),
    "repository.worktree_setup": _p(
        "projects",
        "Worktree setup",
        "Worktree setup",
        "Commands and files a new copy of the repo gets before the agent starts",
        "setup script",
        "install dependencies",
        "npm install",
        "copy env",
        ".env",
        "bootstrap",
        control="editor",
        surface="project",
    ),
    # ---- github ----------------------------------------------------------
    "github.token": _p(
        "connections",
        "Connections",
        "GitHub token",
        "A token for GitHub when you are not signed in with gh",
        "github",
        "gh",
        "pat",
        "personal access token",
        "credential",
        control="secret",
    ),
    "github.base_branch": _p(
        "new-work",
        "Sources",
        "Base branch for PR work",
        "The branch PR and issue sessions start from",
        "pr base",
        "review base",
        surface="incoming",
        env="MINDFLOCK_BASE_BRANCH",
    ),
    "github.enabled": _p(
        "new-work",
        "Sources",
        "Review pull requests",
        "Start a session for new pull requests in the watched repos",
        "pr review",
        "pull requests",
        "code review",
        "prs",
        default=True,
        surface="incoming",
    ),
    "github.issues_enabled": _p(
        "new-work",
        "Sources",
        "Work on GitHub issues",
        "Start a session for new issues in the watched repos",
        "issues",
        "github issues",
        default=False,
        surface="incoming",
    ),
    "github.min_age_minutes": _p(
        "new-work",
        "Sources",
        "PR minimum age",
        "Minutes a PR waits before review starts · Default: 15",
        "pr age",
        "wait before review",
        default=15,
        min=0,
        unit="min",
        surface="incoming",
    ),
    "github.poll_interval_seconds": _p(
        "new-work",
        "Sources",
        "Check for PRs every",
        "Seconds between looks for new PRs · Default: 60",
        "poll",
        "interval",
        default=60,
        min=1,
        unit="s",
        surface="incoming",
    ),
    "github.skip_authors": _p(
        "new-work",
        "Sources",
        "Skip PRs from",
        "Authors whose PRs are never reviewed",
        "ignore authors",
        "bots",
        "dependabot",
        "renovate",
        control="list",
        surface="incoming",
    ),
    "github.repos": _p(
        "new-work",
        "Sources",
        "Repos to review",
        "Repos whose pull requests MindFlock reviews",
        "watched repos",
        "pr repos",
        control="list",
        surface="incoming",
    ),
    "github.issue_repos": _p(
        "new-work",
        "Sources",
        "Repos for issues",
        "Repos whose issues MindFlock works on",
        "issue repos",
        control="list",
        surface="incoming",
    ),
    "github.issue_min_age_minutes": _p(
        "new-work",
        "Sources",
        "Issue minimum age",
        "Minutes an issue waits before work starts · Default: 15",
        "issue age",
        default=15,
        min=0,
        unit="min",
        surface="incoming",
    ),
    "github.issue_poll_interval_seconds": _p(
        "new-work",
        "Sources",
        "Check for issues every",
        "Seconds between looks for new issues · Default: 60",
        "issue poll",
        default=60,
        min=1,
        unit="s",
        surface="incoming",
    ),
    "github.issue_skip_authors": _p(
        "new-work",
        "Sources",
        "Skip issues from",
        "Authors whose issues are never worked on",
        "ignore issue authors",
        control="list",
        surface="incoming",
    ),
    "github.agent": _p(
        "new-work",
        "Sources",
        "Agent for PR reviews",
        "Blank uses the ticket agent, then the default agent",
        "review agent",
        control="select",
        surface="incoming",
    ),
    "github.issue_agent": _p(
        "new-work",
        "Sources",
        "Agent for issues",
        "Blank uses the ticket agent, then the default agent",
        "issue agent",
        control="select",
        surface="incoming",
    ),
    "github.repo_settings": _p(
        "projects",
        "Incoming",
        "PR review per project",
        "Minimum age, authors to skip and agent for one repo's PRs",
        "per repo review",
        control="editor",
        surface="project",
    ),
    "github.issue_repo_settings": _p(
        "projects",
        "Incoming",
        "Issues per project",
        "Minimum age, authors to skip and agent for one repo's issues",
        "per repo issues",
        control="editor",
        surface="project",
    ),
    "github.automation_device": _p(
        "computers",
        "Your computers",
        "Computer that watches GitHub",
        "The one computer that reviews PRs and works issues for all of them",
        "automation device",
        "which computer reviews",
        control="select",
        fold=True,
    ),
    "github.oauth_client_id": _p(
        "connections",
        "Connections",
        "GitHub sign-in app",
        "Your own GitHub OAuth app's client id, for Sign in with GitHub",
        "oauth",
        "client id",
        "github app",
        fold=True,
    ),
    # ---- engine (ticket sessions) ---------------------------------------
    "engine.enabled": _p(
        "new-work",
        "Ticket sessions",
        "Ticket sessions",
        "Start sessions for tickets from your sources",
        "tickets",
        "ingestion",
        "pipeline",
        "ticket sessions in mindflock",
        default=True,
    ),
    "engine.mode": _p(
        "new-work",
        "Ticket sessions",
        "How ticket sessions copy the repo",
        "A worktree shares your repo's history; a full clone is separate",
        "worktree",
        "clone",
        "copy mode",
        "workspace mode",
        control="select",
        default="worktree",
        options=("worktree", "clone"),
    ),
    "engine.open_cursor": _p(
        "projects-git",
        "Editor",
        "Open the editor for tickets",
        "Opens your editor on each new ticket session's folder",
        "ide",
        "open ide",
        "cursor",
        "vs code",
        "editor on ticket",
        default=False,
    ),
    "engine.skip_permissions": _p(
        "new-work",
        "Ticket sessions",
        "Ticket sessions skip asking",
        "On lets ticket sessions run commands without asking first",
        "yolo",
        "skip permissions",
        "dangerously skip permissions",
        "auto approve",
        "permission prompts",
        "auto yes",
        "ask before it acts",
        default=False,
    ),
    "engine.agent": _p(
        "new-work",
        "Ticket sessions",
        "Agent for tickets",
        "Blank uses the default agent",
        "ticket agent",
        "ingestion agent",
        control="select",
        env="MINDFLOCK_INGESTION_AGENT",
    ),
    "engine.max_sessions": _p(
        "new-work",
        "Ticket sessions",
        "Ticket sessions at once",
        "Most ticket sessions alive together; 0 is no limit",
        "parallel tickets",
        "max sessions",
        "concurrency",
        "at once",
        default=0,
        min=0,
        env="MINDFLOCK_INGESTION_MAX_SESSIONS",
    ),
    # ---- local_model -----------------------------------------------------
    "local_model.enabled": _p(
        "agents",
        "Server and model",
        "Use a local model",
        "Sessions talk to a model server on this computer",
        "ollama",
        "lm studio",
        "local llm",
        "offline model",
        default=False,
    ),
    "local_model.runtime": _p(
        "agents",
        "Server and model",
        "Model server",
        "Ollama, LM Studio, or another OpenAI-compatible server",
        "ollama",
        "lmstudio",
        "runtime",
        control="select",
        default="ollama",
        options=("ollama", "lmstudio", "custom"),
    ),
    "local_model.base_url": _p(
        "agents",
        "Server and model",
        "Server address",
        "Blank uses the usual one; another machine on your network works too",
        "base url",
        "endpoint",
        "localhost",
    ),
    "local_model.model": _p(
        "agents",
        "Server and model",
        "Model",
        "The model name the server lists",
        "local model name",
    ),
    # ---- ui --------------------------------------------------------------
    "ui.scroll_speed": _p(
        "appearance",
        "Terminal",
        "Scroll speed on desktop",
        "How far the mouse wheel scrolls a terminal; below 1 a notch is damped",
        "scroll",
        "wheel",
        "scrolling too fast",
        "scrolling too slow",
        default=1,
        min=1 / 3,
        max=3,
        unit="lines",
    ),
    "ui.mobile_scroll_speed": _p(
        "appearance",
        "Terminal",
        "Scroll speed on the phone",
        "Lines per row your finger drags on the phone page · Default: 3",
        "touch scroll",
        "phone scroll",
        default=settings_store.MOBILE_SCROLL_SPEED_DEFAULT,
        min=settings_store.MOBILE_SCROLL_SPEED_MIN,
        max=settings_store.MOBILE_SCROLL_SPEED_MAX,
        unit="lines",
        file_only=True,
    ),
    "ui.terminal_font_size": _p(
        "appearance",
        "Terminal",
        "Font size",
        "Size of the text in every terminal · Default: 13",
        "terminal font",
        "text size",
        "terminal text too small",
        "terminal text too big",
        "zoom",
        default=settings_store.TERMINAL_FONT_SIZE_DEFAULT,
        min=settings_store.TERMINAL_FONT_SIZE_MIN,
        max=settings_store.TERMINAL_FONT_SIZE_MAX,
        unit="px",
    ),
    "ui.cursor_autoadopt": _p(
        "projects-git",
        "Editor",
        "Adopt editor windows",
        "Links an editor window you open on a session's folder to that session",
        "auto adopt",
        "cursor windows",
        "ide windows",
        default=False,
    ),
    "ui.accent": _p(
        "appearance",
        "Accent",
        "Accent",
        "The colour of buttons, focus and selection",
        "accent colour",
        "accent color",
        "colour",
        "color",
        control="select",
    ),
    "ui.surface": _p(
        "appearance",
        "Your bird",
        "Your bird",
        "The theme: background, panels and text, named for a bird",
        "theme",
        "bird theme",
        "swallow",
        "palette",
        "skin",
        control="select",
    ),
    "ui.density": _p(
        "appearance",
        "Density",
        "Row height",
        "Compact fits more rows on small screens · Default: Comfortable",
        "compact",
        "comfortable",
        "row height",
        "dense",
        "more rows",
        control="select",
        default="comfortable",
        options=settings_store.DENSITIES,
    ),
    "ui.bars": _p(
        "appearance",
        "Bars",
        "Bars",
        "Which optional items the upper bar, the lower bar and the bottom bar show",
        "show in the bar",
        "hide from the bar",
        "upper bar",
        "lower bar",
        "bottom bar",
        "customize",
        control="editor",
        surface="layout",
    ),
    "ui.row_items": _p(
        "appearance",
        "Optional items",
        "Optional items on rows",
        "The state word and the running time on sidebar rows; off by default",
        "state word",
        "running time",
        "how long",
        "working for",
        control="editor",
    ),
    "ui.experimental": _p(
        "experimental",
        "Experimental",
        "Experiments",
        "Which experiments are on: off until you turn one on, unless you used it",
        "experimental",
        "advanced",
        "beta",
        "labs",
        control="editor",
    ),
    # ---- platform --------------------------------------------------------
    "platform.wsl_distro": _p(
        "updates",
        "Windows",
        "WSL distro",
        "The Linux distro MindFlock runs in; blank is your default (wsl -l -v)",
        "wsl",
        "windows",
        "ubuntu",
        "distro",
        default="Ubuntu",
        env="MINDFLOCK_WSL_DISTRO",
    ),
    "platform.wt_command": _p(
        "updates",
        "Windows",
        "Windows Terminal command",
        "The command that opens Windows Terminal · Default: wt.exe",
        "wt",
        "windows terminal",
        "terminal",
        default="wt.exe",
        env="MINDFLOCK_WT_COMMAND",
    ),
    "platform.ide_command": _p(
        "projects-git",
        "Editor",
        "Editor",
        "The editor command that opens a session's folder · Default: cursor",
        "ide",
        "cursor",
        "vs code",
        "vscode",
        "code",
        "windsurf",
        "zed",
        "custom command",
        default="cursor",
        env="MINDFLOCK_IDE",
    ),
    # ---- general ---------------------------------------------------------
    "general.session_budget_usd": _p(
        "accounts",
        "Spending",
        "Per-session budget",
        "One alert when a session's estimated cost passes this; 0 is off",
        "budget",
        "cost",
        "spend",
        "money",
        "usd",
        "dollars",
        "cost alert",
        min=0,
        unit="USD",
    ),
    "general.window_budget_usd": _p(
        "accounts",
        "Spending",
        "Usage window, in dollars",
        "Your plan's allowance per window, in API dollars, for the sidebar's Usage bar",
        "plan budget",
        "window",
        "allowance",
        "percent used",
        min=0,
        unit="USD",
    ),
    "general.auth_mode": _p(
        "security",
        "Access",
        "Require an access token",
        "Auto: only when other computers can reach it. Always: every browser. Off: never",
        "auth",
        "token",
        "password",
        "sign in",
        "login gate",
        "security",
        control="select",
        default="auto",
        options=("auto", "on", "off"),
        env="MINDFLOCK_AUTH",
    ),
    "general.tailnet_trusted_logins": _p(
        "experimental",
        "Trust",
        "Trusted Tailscale accounts",
        "Computers signed in with these accounts skip the access token",
        "tailscale",
        "tailnet",
        "trusted logins",
        "trust",
        control="list",
    ),
    "general.remote_control": _p(
        "experimental",
        "Trust",
        "Allow remote control",
        "By a MindFlock you paired by token. Your own computers always can",
        "remote",
        "control from another computer",
        control="select",
        default="off",
        options=("off", "on"),
    ),
    "general.serve_mode": _p(
        "security",
        "Access",
        "Reachable from your other computers",
        "On: your phone and other computers can open it. Off: only this computer",
        "Who may open MindFlock",
        "bind",
        "listen",
        "network",
        "tailscale",
        "lan",
        "expose",
        control="select",
        default="local",
        options=("local", "tailscale"),
    ),
    "general.shared_link": _p(
        "computers",
        "Reach from anywhere",
        "Shared phone link",
        "The Tailscale Service name your phone opens MindFlock at",
        "tailscale service",
        "link",
        "phone link",
        fold=True,
    ),
    "general.devices_anywhere": _p(
        "computers",
        "Reach from anywhere",
        "Reach computers from anywhere",
        "A private tunnel to your computers, no Tailscale needed",
        "devices",
        "tunnel",
        "anywhere",
        "remote access",
        "away from home",
    ),
    "general.session_search": _p(
        "general",
        "Sessions",
        "Search past sessions",
        "Keeps a local copy of conversations so search can find them",
        "session search",
        "history",
        "old conversations",
        "transcripts",
        "index",
    ),
    "general.phone_pairing": _p(
        "phone",
        "Your phone",
        "A sign-in for each phone",
        "Phones get their own sign-in you can revoke here",
        "phone pairing",
        "pair phone",
        "qr",
        "mobile sign in",
    ),
    "general.resume_on_usage_reset": _p(
        "accounts",
        "Spending",
        "Resume when usage comes back",
        "Tells a session that ran out to carry on once usage resets",
        "usage reset",
        "resume",
        "limit reset",
        "carry on",
        default=True,
    ),
    "general.revive_on_start": _p(
        "general",
        "Sessions",
        "Restart agents when MindFlock starts again",
        "After a crash or a restart, agents that were running come back",
        "crash",
        "reboot",
        "shutdown",
        "revive",
        "restart agents",
        "come back",
        default=False,
    ),
    "general.save_scrollback": _p(
        "general",
        "Sessions",
        "Keep earlier output after a restart",
        "Saves each terminal's output and shows it again after a restart",
        "scrollback",
        "terminal history",
        "output",
        "replay",
        default=True,
        env="MINDFLOCK_SCROLLBACK",
    ),
    "general.keep_awake": _p(
        "health",
        "This computer",
        "Keep this computer awake",
        "Stop the computer sleeping while agents work",
        "awake",
        "sleep",
        "caffeinate",
        "lid",
        "power",
        "don't sleep",
        control="select",
        default="off",
        options=settings_store.KEEP_AWAKE_MODES,
        env="MINDFLOCK_KEEP_AWAKE",
    ),
    "general.multiplexer": _p(
        "health",
        "This computer",
        "Run sessions in",
        "tmux or herdr; a change applies after MindFlock restarts",
        "herdr",
        "tmux",
        "multiplexer",
        "terminal multiplexer",
        control="select",
        default="auto",
        options=muxchoice.CHOICES,
        env="MINDFLOCK_MULTIPLEXER",
    ),
    "general.sleep_idle_minutes": _p(
        "health",
        "This computer",
        "Put idle agents to sleep after",
        "Frees an unwatched agent's memory; it wakes on your next message. 0 is never",
        "sleep",
        "idle",
        "free memory",
        "suspend",
        default=45,
        min=0,
        unit="min",
    ),
    "general.memory_sleep_minutes": _p(
        "health",
        "This computer",
        "Sleep sooner when memory is low",
        "Idle minutes before an agent sleeps while memory is low; 0 is off · Default: 5",
        "low memory",
        "memory pressure",
        default=5,
        min=0,
        unit="min",
        fold=True,
    ),
    "general.auto_close_children": _p(
        "agent-teams",
        "Workers",
        "Close workers when they're done",
        "A worker that reported and has nothing left closes by itself",
        "auto close",
        "children",
        "sub-sessions",
        "cleanup workers",
        default=True,
    ),
    "general.auto_close_grace_minutes": _p(
        "agent-teams",
        "Workers",
        "A finished worker stays open",
        "Time for its lead to read it; typing into it keeps it open · Default: 10",
        "Close workers after",
        "grace",
        "auto close delay",
        default=10,
        min=1,
        unit="min",
        fold=True,
    ),
    "general.model_downshift": _p(
        "accounts",
        "Spending",
        "Switch model when one runs out",
        "Moves to the next model when the current one hits its limit",
        "downshift",
        "model fallback",
        "sonnet",
        "opus",
        "out of usage",
        default=True,
    ),
    "general.memory_low_pct": _p(
        "health",
        "This computer",
        "Memory counts as low under",
        "Free memory that counts as low; 0 is off · Default: 8",
        "memory threshold",
        "ram",
        "low memory",
        default=8,
        min=0,
        max=100,
        unit="%",
        fold=True,
    ),
    "general.memory_critical_pct": _p(
        "health",
        "This computer",
        "Memory counts as critical under",
        "Free memory that counts as critical; 0 is off · Default: 4",
        "memory threshold",
        "ram",
        "critical memory",
        "out of memory",
        default=4,
        min=0,
        max=100,
        unit="%",
        fold=True,
    ),
    "general.long_command_minutes": _p(
        "general",
        "Sessions",
        "Long-command alert after",
        "Says when an agent's command runs this long; 0 is off · Default: 10",
        "long command",
        "long-running",
        "stuck",
        "hung",
        "slow command",
        default=10,
        min=0,
        unit="min",
    ),
    "general.shell_history_lines": _p(
        "appearance",
        "Terminal",
        "Shell history lines",
        "Lines a shell tab keeps to scroll back through · Default: 20000",
        "scrollback lines",
        "history",
        "tmux",
        default=20000,
        min=1000,
        max=200000,
        fold=True,
        file_only=True,
    ),
    "general.needs_you_expire_days": _p(
        "general",
        "Sessions",
        "Put away finished cards after",
        "Days a finished card waits untouched. 0 is never · Default: 3",
        "expire",
        "old cards",
        "needs you",
        default=3,
        min=0,
        unit="days",
        file_only=True,
    ),
    "general.fair_share": _p(
        "health",
        "This computer",
        "Make room when CPU is busy",
        "Busy agents step back so new and small jobs stay quick",
        "cpu",
        "fair share",
        "nice",
        "priority",
        "slow",
        "laggy",
        default=True,
        env="MINDFLOCK_FAIR_SHARE",
    ),
    "general.self_watch": _p(
        "health",
        "This computer",
        "Restart helpers using too much memory",
        "Restarts a MindFlock helper that uses far more memory than it should",
        "self watch",
        "memory leak",
        "helpers",
        "watchdog",
        default=True,
        env="MINDFLOCK_SELF_WATCH",
    ),
    "general.self_watch_budgets_mb": _p(
        "experimental",
        "Engine tuning",
        "Helper memory allowances",
        "Memory each kind of helper may use before it is restarted, in MB",
        "budgets",
        "helper memory",
        control="editor",
        file_only=True,
    ),
    "general.max_live_agents": _p(
        "health",
        "This computer",
        "Sessions running at once",
        "More wait in line; 0 is no limit",
        "Agents running at once",
        "max agents",
        "live agents",
        "cap",
        "parallel",
        "sessions running at once",
        min=0,
        fold=True,
        env="MINDFLOCK_MAX_LIVE_AGENTS",
    ),
    "general.agent_warmup_mb": _p(
        "experimental",
        "Engine tuning",
        "Memory for a starting agent",
        "Memory counted for an agent that just started · Default: 700",
        "warmup",
        "launch memory",
        default=700,
        min=0,
        unit="MB",
        env="MINDFLOCK_AGENT_WARMUP_MB",
        file_only=True,
    ),
    "general.agent_mcp": _p(
        "agent-teams",
        "Workers",
        "Allow workers",
        "Gives every agent MindFlock's tools to start and steer workers",
        "mcp",
        "orchestration",
        "spawn",
        "sub-agents",
        "workers",
        default=True,
    ),
    "general.agent_mcp_scope": _p(
        "agent-teams",
        "Shared tools",
        "Sessions an agent may manage",
        "Its own workers, any session, or none: look only",
        "agent mcp scope",
        "scope",
        "permissions",
        "readonly",
        control="select",
        default="children",
        options=settings_store.AGENT_MCP_SCOPES,
        fold=True,
    ),
    "general.agent_max_children": _p(
        "agent-teams",
        "Workers",
        "Workers per session",
        "Most workers one session may have running · Default: 8",
        "children",
        "max workers",
        default=8,
        min=0,
    ),
    "general.agent_max_spawn_depth": _p(
        "agent-teams",
        "Workers",
        "How deep workers can nest",
        "How many levels of workers may start workers · Default: 3",
        "depth",
        "nesting",
        "recursion",
        default=3,
        min=0,
        fold=True,
    ),
    "general.agent_max_spawned": _p(
        "agent-teams",
        "Workers",
        "Workers in all",
        "Most workers running at the same time, all sessions together · Default: 24",
        "total workers",
        "spawned",
        default=24,
        min=0,
    ),
    "general.heavy_slots": _p(
        "experimental",
        "Engine tuning",
        "Heavy commands at once",
        "Builds and test runs allowed together; blank sizes it to this computer",
        "heavy slots",
        "builds",
        "tests",
        "parallel builds",
        min=1,
        env="MINDFLOCK_HEAVY_SLOTS",
        file_only=True,
    ),
    "general.mcp_shared_servers": _p(
        "agent-teams",
        "Shared tools",
        "Shared MCP servers",
        "Run each of your MCP servers once for every session, to save memory",
        "mcp servers",
        "shared mcp",
        "stdio servers",
        control="list",
        fold=True,
    ),
    "general.agent_memory": _p(
        "experimental",
        "Engine tuning",
        "Agent memory allowances",
        "Memory limits for the agents MindFlock starts",
        "memory limits",
        "agent memory",
        control="editor",
        file_only=True,
    ),
    "general.default_folder": _p(
        "general",
        "Start-up",
        "Default folder for new sessions",
        "Where a session starts when no project is picked",
        "default folder",
        "start folder",
        "home folder",
        control="path",
        default="~/.mindflock/default",
        file_only=True,
    ),
    "general.workers_request": _p(
        "agent-teams",
        "Workers",
        "Workers request",
        "What a session is told when you want it to use workers",
        "flock mode",
        "alt+g",
        "request template",
        "workers prompt",
        control="text",
        fold=True,
    ),
    "general.workers_model": _p(
        "agent-teams",
        "Workers",
        "Workers model",
        "The model the workers request names",
        "model",
        "worker model",
        fold=True,
    ),
    "general.workers_decide": _p(
        "agent-teams",
        "Workers",
        "Let the agent place each prompt",
        "With workers on, the agent decides: here, workers, or a new session",
        "decide",
        "every prompt",
        "separate session",
        default=True,
        fold=True,
    ),
    # ---- notifications ---------------------------------------------------
    "notifications.ntfy_enabled": _p(
        "notifications",
        "Where alerts go",
        "Your phone",
        "Send alerts to your phone through ntfy",
        "ntfy",
        "push",
        "phone alerts",
        "mobile notifications",
        env="MINDFLOCK_NTFY_ENABLED",
    ),
    "notifications.ntfy_server": _p(
        "notifications",
        "Your phone",
        "Server",
        "Leave as it is for the public server, or point at your own",
        "ntfy server",
        "ntfy",
        "server",
        "self-hosted",
        default="https://ntfy.sh",
        env="MINDFLOCK_NTFY_SERVER",
    ),
    "notifications.ntfy_topic": _p(
        "notifications",
        "Your phone",
        "Topic",
        "A long random name: on the public server it keeps strangers out",
        "ntfy topic",
        "ntfy",
        "topic",
        "channel",
        env="MINDFLOCK_NTFY_TOPIC",
    ),
    "notifications.ntfy_token": _p(
        "notifications",
        "Your phone",
        "Access token",
        "Only for a protected topic. Blank keeps the saved one",
        "ntfy token",
        "ntfy",
        "token",
        "password",
        control="secret",
        env="MINDFLOCK_NTFY_TOKEN",
    ),
    "notifications.ntfy_click_url": _p(
        "notifications",
        "Your phone",
        "Tapping opens",
        "The link a tapped alert opens. Never put a token in it",
        "click url",
        "link",
        "open url",
        env="MINDFLOCK_NTFY_CLICK_URL",
    ),
    "notifications.ntfy_agent_words": _p(
        "notifications",
        "Your phone",
        "Include the agent's words",
        "Alerts carry what the agent said, not only that it asked",
        "message text",
        "privacy",
        "agent words",
    ),
    "notifications.app_push": _p(
        "phone",
        "Notifications to the app",
        "Notifications to the MindFlock app",
        "Alerts go to the iPhone app through the push relay. Off: nothing is sent to it",
        "iphone",
        "push relay",
        "app notifications",
    ),
    "notifications.app_push_relay": _p(
        "phone",
        "Notifications to the app",
        "Push relay address",
        "The https relay for app alerts · Default: none, so nothing is sent",
        "relay",
        "relay url",
        "self-hosted relay",
        env="MINDFLOCK_PUSH_RELAY",
        fold=True,
    ),
    "notifications.ask_popup": _p(
        "notifications",
        "Where alerts go",
        "Show a card when asked",
        "A card in the corner when a session you can't see asks",
        "popup",
        "pop-up",
        "ask card",
        "corner card",
        "alt+a",
    ),
    "notifications.prose_questions": _p(
        "notifications",
        "More options",
        "Count a question at the end",
        "A reply that ends with a question counts as the agent asking",
        "prose questions",
        "plain question",
        fold=True,
    ),
    # ---- extensions ------------------------------------------------------
    "extensions.disabled": _p(
        "extensions",
        "Extensions",
        "Extensions turned off",
        "Extensions you switched off",
        "database",
        "usage optimizer",
        "workflow report",
        "addons",
        "plugins",
        control="list",
    ),
    # ---- peer ------------------------------------------------------------
    "peer.enabled": _p(
        "people",
        "People",
        "Connections to people",
        "Invite people and share work with their MindFlock",
        "peer",
        "peers",
        "invite",
        "share",
        "collaborate",
        "guests",
        default=False,
    ),
    "peer.listen_host": _p(
        "people",
        "People",
        "Invite address to listen on",
        "The address invites are accepted on · Default: 0.0.0.0",
        "listen host",
        "bind",
        default=settings_store.PEER_DEFAULT_LISTEN_HOST,
        fold=True,
        file_only=True,
    ),
    "peer.listen_port": _p(
        "people",
        "People",
        "Port",
        "Same-network invites only: it must be reachable from their computer",
        "Invite port",
        "listen port",
        "port",
        default=settings_store.PEER_DEFAULT_LISTEN_PORT,
        min=1,
        max=65535,
        fold=True,
    ),
    "peer.display_name": _p(
        "people",
        "People",
        "Your name for people",
        "What the other person sees",
        "display name",
        "name",
    ),
    "peer.advertise_host": _p(
        "people",
        "People",
        "Address in invites",
        "Same-network invites only: the address written into the code",
        "advertise",
        "host",
        "ip",
        fold=True,
    ),
    "peer.egress_allow": _p(
        "people",
        "People",
        "Extra sites the shared agent reaches",
        "HTTPS sites besides its own AI service. A leading dot allows subdomains",
        "Extra sites shared agents reach",
        "egress",
        "allow list",
        "sandbox",
        "network",
        control="list",
        fold=True,
    ),
    "peer.relay": _p(
        "people",
        "People",
        "How they reach you",
        "Through a relay it stays end-to-end encrypted: the relay can't read it",
        "relay",
        "cloudflare",
        "tunnel",
        control="select",
        default="auto",
        options=settings_store.PEER_RELAY_MODES,
        fold=True,
    ),
    "peer.relay_url": _p(
        "people",
        "People",
        "Relay URL",
        "The address of your own relay, when Relay is set to it",
        "Your own relay",
        "relay url",
        "reverse proxy",
        fold=True,
    ),
    "peer.relay_port": _p(
        "people",
        "People",
        "Relay port",
        "The port on this computer your relay forwards to. Blank: any free port",
        "relay port",
        min=1,
        max=65535,
        fold=True,
    ),
    # ---- prefs -----------------------------------------------------------
    "prefs.keymap": _p(
        "keyboard",
        "Your shortcuts",
        "Shortcuts you changed",
        "Shortcuts you changed from the built-in ones",
        "Your shortcuts",
        "keys",
        "keybindings",
        "hotkeys",
        "shortcuts",
        "rebind",
        control="editor",
        surface="keyboard",
    ),
    "prefs.prompt_presets": _p(
        "new-work",
        "Sending tasks",
        "Saved prompts",
        "Prompts you saved to send again",
        "presets",
        "templates",
        "snippets",
        "saved prompts",
        control="editor",
        surface="incoming",
    ),
    "prefs.theme": _p(
        "appearance",
        "Mode",
        "Light or dark",
        "Every theme has light and dark. Ctrl+Shift+L or More in the top bar switches too",
        "Mode",
        "follows the system",
        "dark mode",
        "light mode",
        "theme",
        "night",
        "match system",
        control="select",
        default="",
        options=("", "dark", "light"),
    ),
    "prefs.hidden_bars": _p(
        "appearance",
        "Sidebar",
        "Hidden sidebar bars",
        "Sidebar bars you turned off",
        "customize",
        "sidebar",
        "tools bars",
        "hide bar",
        control="editor",
        surface="layout",
    ),
    "prefs.bar_order": _p(
        "appearance",
        "Sidebar",
        "Sidebar bar order",
        "The order of the sidebar's bars",
        "customize",
        "sidebar",
        "reorder",
        control="editor",
        surface="layout",
    ),
    "prefs.reduce_motion": _p(
        "appearance",
        "Motion & comfort",
        "Reduce motion",
        "Hide a running agent's scrolling output behind a still panel",
        "animation",
        "motion",
        "accessibility",
        "vestibular",
        default=False,
    ),
    "prefs.break_on": _p(
        "appearance",
        "Motion & comfort",
        "Take a break after",
        "Reminder to take a break every so many minutes of work",
        "Take a break",
        "break reminder",
        "rest",
        "pomodoro",
        "health",
        default=False,
    ),
    "prefs.break_every": _p(
        "appearance",
        "Motion & comfort",
        "Take a break after",
        "Minutes of work before the break reminder · Default: 60",
        "break interval",
        default=60,
        min=5,
        max=480,
        unit="min",
    ),
    "prefs.idle_flock": _p(
        "appearance",
        "Motion & comfort",
        "Idle flock after",
        "Fly the flock over your grid after this many idle minutes",
        "Idle flock",
        "birds",
        "screensaver",
        "flock",
        default=True,
    ),
    "prefs.idle_after": _p(
        "appearance",
        "Motion & comfort",
        "Idle flock after",
        "Minutes away before the flock shows · Default: 10",
        "idle time",
        default=10,
        min=1,
        max=480,
        unit="min",
    ),
    "prefs.hints": _p(
        "general",
        "Help",
        "Show hints",
        "Small tips beside the controls they explain",
        "hints",
        "help",
        "tooltips",
        "tips",
        default=True,
    ),
    "prefs.pane_header": _p(
        "appearance",
        "Tile head",
        "Tile head",
        "What a session tile's header shows, and in what order",
        "pane header",
        "customize",
        "tile header",
        "tabs",
        control="editor",
        surface="layout",
    ),
    # ---- person ----------------------------------------------------------
    "person.name": _p(
        "computers",
        "This computer",
        "Your name",
        "The name MindFlock uses for you on all your computers",
        "name",
        "you",
        "person",
    ),
    "person.git_name": _p(
        "projects-git",
        "Commits",
        "Your name for commits",
        "The author on commits MindFlock makes; blank uses git's",
        "git name",
        "author",
        "user.name",
    ),
    "person.git_email": _p(
        "projects-git",
        "Commits",
        "Your email for commits",
        "The author email on commits MindFlock makes; blank uses git's",
        "git email",
        "author email",
        "user.email",
    ),
    # ---- voice -----------------------------------------------------------
    "voice.approve_dialogs": _p(
        "voice",
        "Approve by voice",
        "Approve dialogs by voice",
        "A spoken yes or no answers a permission dialog after it is read aloud",
        "Approve by voice",
        "voice approve",
        "say yes",
        "hands free",
    ),
    "voice.stt": _p(
        "voice",
        "On the phone",
        "Phone listens with",
        "The phone's own speech engine, or this computer's",
        "speech to text",
        "stt",
        "dictation",
        "transcribe",
        control="select",
        options=("phone", "server"),
    ),
    "voice.tts": _p(
        "voice",
        "On the phone",
        "Phone speaks with",
        "The phone's own voice, or this computer's",
        "text to speech",
        "tts",
        "read aloud",
        control="select",
        options=("phone", "server"),
    ),
    "voice.stt_backend": _p(
        "voice",
        "Engines",
        "Speech-to-text engine",
        "Which engine turns speech into text; blank picks the first ready one",
        "stt",
        "whisper",
        "transcription",
        "openai",
        control="select",
        options=("", "system", "openai", "local"),
    ),
    "voice.stt_url": _p(
        "voice",
        "Engines",
        "Speech-to-text server",
        "The address of an OpenAI-compatible speech-to-text server",
        "stt url",
        "whisper server",
        fold=True,
    ),
    "voice.stt_api_key": _p(
        "voice",
        "Engines",
        "Speech-to-text key",
        "The API key for the speech-to-text server",
        "stt key",
        "openai key",
        control="secret",
        fold=True,
    ),
    "voice.stt_model": _p(
        "voice",
        "Engines",
        "Speech-to-text model",
        "The model for one-shot transcription · Default: small",
        "whisper model",
        "stt model",
        default="small",
        fold=True,
    ),
    "voice.stt_stream_model": _p(
        "voice",
        "More options",
        "Live transcript model",
        "The engine for the live transcript; blank picks one",
        "streaming",
        "moonshine",
        "live captions",
        fold=True,
        file_only=True,
    ),
    "voice.stt_final": _p(
        "voice",
        "More options",
        "Final pass model",
        "A slower model that cleans up the transcript; off skips it",
        "accurate",
        "final pass",
        "second pass",
        fold=True,
        file_only=True,
    ),
    "voice.tts_backend": _p(
        "voice",
        "Engines",
        "Text-to-speech engine",
        "Which engine reads text aloud; blank picks the first ready one",
        "tts",
        "voice engine",
        "kokoro",
        control="select",
        options=("", "system", "openai", "local"),
    ),
    "voice.tts_url": _p(
        "voice",
        "Engines",
        "Text-to-speech server",
        "The address of an OpenAI-compatible text-to-speech server",
        "tts url",
        fold=True,
    ),
    "voice.tts_api_key": _p(
        "voice",
        "Engines",
        "Text-to-speech key",
        "The API key for the text-to-speech server",
        "tts key",
        control="secret",
        fold=True,
    ),
    "voice.tts_model": _p(
        "voice",
        "Engines",
        "Text-to-speech model",
        "The model that reads text aloud",
        "tts model",
        fold=True,
    ),
    "voice.tts_voice": _p(
        "voice",
        "Engines",
        "Voice name",
        "Which of the engine's voices reads aloud",
        "Voice",
        "speaker",
        "tts voice",
        fold=True,
    ),
    "voice.assistant_model": _p(
        "voice",
        "Assistant",
        "Assistant model",
        "The model that turns what you say into actions · Default: claude-haiku-5-5",
        "voice assistant",
        "model",
        default="claude-haiku-5-5",
    ),
    "voice.assistant_talk": _p(
        "voice",
        "Assistant",
        "How much it talks",
        "Brief, quiet or chatty replies from the voice assistant",
        "How much it says back",
        "talkative",
        "verbosity",
        "replies",
        control="select",
        default="brief",
        options=("brief", "quiet", "chatty"),
    ),
    "voice.assistant_voice": _p(
        "voice",
        "Assistant",
        "Assistant voice",
        "The voice the assistant speaks in",
        "speaker",
        "voice id",
        default="af_heart",
    ),
    "voice.words": _p(
        "voice",
        "Voice words",
        "Voice words",
        "Your own words for send, stop and the wake word",
        "keywords",
        "wake word",
        "send word",
        "stop word",
        "hotword",
        control="editor",
    ),
    "voice.pronounce": _p(
        "voice",
        "Say it as",
        "Say it as",
        "How names and words you use should be said aloud",
        "pronunciation",
        "pronounce",
        "respell",
        control="editor",
    ),
    # ---- flights ---------------------------------------------------------
    "flights.pr_review_plan": _p(
        "routes",
        "Defaults",
        "PR review route",
        "The route a pull request review runs on",
        "pr review",
        "review route",
        "flight plan",
        control="select",
    ),
    "flights.schedule_usage_skip": _p(
        "new-work",
        "Schedule",
        "Skip when usage is over",
        "The percent a schedule's Skip when usage is over turns on at",
        "usage skip",
        "skip when usage",
        "skip when busy",
        "scheduled runs",
        "schedule usage",
        control="number",
        min=1,
        max=100,
        unit="%",
    ),
    "flights.schedule_failures": _p(
        "new-work",
        "Schedule",
        "When a scheduled run fails",
        "Or does not start; Incoming › Scheduled lists it either way",
        "failed run",
        "scheduled run failed",
        "did not start",
        "schedule failures",
        "needs you",
        "bell",
        control="select",
        options=settings_store.SCHEDULE_FAILURES,
    ),
    # ---- updates ---------------------------------------------------------
    "updates.mode": _p(
        "updates",
        "Updates",
        "Install updates",
        "Automatically, ask me first, or never",
        "update",
        "auto update",
        "upgrade",
        "new version",
        control="select",
        default="ask",
        options=settings_store.UPDATE_MODES,
    ),
    # ---- cleanup ---------------------------------------------------------
    "cleanup.mode": _p(
        "cleanup",
        "Cleanup",
        "Remove finished copies",
        "Automatically, ask me first, or never",
        "disk",
        "space",
        "cleanup",
        "garbage",
        "worktrees",
        "delete",
        control="select",
        default="ask",
        options=settings_store.CLEANUP_MODES,
    ),
    "cleanup.after_days": _p(
        "cleanup",
        "Cleanup",
        "Unused for",
        "Days before a worktree or temp folder counts as safe · Default: 14",
        "Put away copies unused for",
        # Its old words still find it: someone who learned "remove" (the
        # cleanup story renamed the verb to Put away).
        "Remove copies unused for",
        "days",
        "age",
        "old worktrees",
        default=14,
        min=1,
        max=3650,
        unit="days",
    ),
    # ---- transfers -------------------------------------------------------
    "transfers.max_mb": _p(
        "computers",
        "More options",
        "Largest transfer",
        "The most one send to another computer may hold, in MB · Default: 512",
        "send files",
        "transfer size",
        "upload limit",
        default=settings_store.TRANSFER_MAX_MB,
        min=1,
        max=65536,
        unit="MB",
        fold=True,
        file_only=True,
    ),
    "transfers.max_files": _p(
        "computers",
        "More options",
        "Most files in a transfer",
        "The most files one send may hold · Default: 5000",
        "file count",
        default=settings_store.TRANSFER_MAX_FILES,
        min=1,
        max=1000000,
        fold=True,
        file_only=True,
    ),
    "transfers.inbox_mb": _p(
        "computers",
        "More options",
        "Received files limit",
        "Space this computer gives to files sent to it, in MB · Default: 4096",
        "inbox",
        "quota",
        default=settings_store.TRANSFER_INBOX_MB,
        min=1,
        max=1048576,
        unit="MB",
        fold=True,
        file_only=True,
    ),
    "transfers.keep_days": _p(
        "computers",
        "More options",
        "Keep received files for",
        "Days an unused received file stays · Default: 14",
        "expiry",
        "keep",
        default=settings_store.TRANSFER_KEEP_DAYS,
        min=1,
        max=3650,
        unit="days",
        fold=True,
    ),
    "transfers.allow_secrets": _p(
        "computers",
        "More options",
        "Allow sending secrets",
        "Let a send include files that look like keys or passwords",
        "secrets",
        ".env",
        "credentials",
        fold=True,
        file_only=True,
    ),
    # ---- hub -------------------------------------------------------------
    "hub.max_mb": _p(
        "computers",
        "More options",
        "Shared files limit",
        "Space all shared files may take, in MB · Default: 1024",
        "hub",
        "quota",
        "shared files",
        default=settings_store.HUB_MAX_MB,
        min=1,
        max=1048576,
        unit="MB",
        fold=True,
        file_only=True,
    ),
    "hub.item_mb": _p(
        "computers",
        "More options",
        "Largest shared file",
        "The most one shared file may be, in MB · Default: 100",
        "hub item",
        default=settings_store.HUB_ITEM_MB,
        min=1,
        max=65536,
        unit="MB",
        fold=True,
    ),
    "hub.max_items": _p(
        "computers",
        "More options",
        "Most shared files",
        "The most files the shared folder holds · Default: 300",
        "hub items",
        default=settings_store.HUB_MAX_ITEMS,
        min=1,
        max=100000,
        fold=True,
    ),
    "hub.keep_days": _p(
        "computers",
        "More options",
        "Keep shared files for",
        "Days an unpinned shared file stays · Default: 14",
        "hub expiry",
        default=settings_store.HUB_KEEP_DAYS,
        min=1,
        max=3650,
        unit="days",
        fold=True,
    ),
    "hub.offer_to_devices": _p(
        "computers",
        "More options",
        "Offer shared files to computers",
        "Your other computers see this one's shared files",
        "hub",
        "share with devices",
        default=True,
        fold=True,
    ),
}

#: settings.json fields that are not settings: app-written state, retired
#: keys, or the storage behind generated entries. Each says why, so the
#: coverage test can tell "left out on purpose" from "forgotten".
NOT_SETTINGS: Dict[str, str] = {
    "general.auth_token": "app-generated credential; Access & security shows, copies and regenerates it",
    "general.setup": "the first-run checklist, written by the app as steps are done",
    "general.onboarded": "derived from the first-run checklist",
    "general.last_repo_path": "the last folder used, remembered for the New dialog",
    "general.ingestion_autostart": "whether the ticket pipeline was running, remembered across restarts",
    "general.intake_paused": "retired: the former Pause intake (no longer read)",
    "general.setup_devices": "the first-run answer: first computer or joining one",
    "prefs.tours_seen": "which tours were shown",
    "prefs.map_tour": "whether the Map tour was shown",
    "prefs.welcome_tour": "whether the welcome tour was shown",
    "prefs.whats_new_seen": "the newest release notes shown",
    "prefs.settings_advanced": "retired in 1.0: every section is always shown (SPEC §14.3)",
    "prefs.diff_mode": "the Diff tab's last view, remembered",
    "prefs.diff_base": "the Diff tab's last base, remembered",
    "person.id": "the id your computers agree on, never set by hand",
    "notifications.muted_rules": "storage behind the notifications.rule.* entries",
    "notifications.enabled_rules": "storage behind the notifications.rule.* entries",
}


def _b(
    id: str,
    section: str,
    card: str,
    label: str,
    help: str,
    *aliases: str,
    key: str,
    fmt: str,
    default: Any,
    control: str = "switch",
    field: str = "",
    options: Optional[Tuple[str, ...]] = None,
    fold: bool = False,
) -> SettingDef:
    return SettingDef(
        id=id,
        section=section,
        card=card,
        label=label,
        help=help,
        control=control,
        default=default,
        scope="browser",
        aliases=tuple(aliases),
        fold=fold,
        options=options,
        storage="localStorage",
        storage_key=key,
        storage_field=field,
        storage_format=fmt,
    )


#: Settings kept only in this browser's localStorage. The keys are the
#: frontend's own (lib/buttonWords.ts, lib/featureTips.ts, lib/voiceDesktop.ts,
#: settings/screens/Notifications.tsx); settingsSchema.test.ts pins them.
_BROWSER: Tuple[SettingDef, ...] = (
    _b(
        "browser.card_words",
        "general",
        "Card buttons",
        "Card buttons",
        "The words on Needs you cards: plain, friendly or casual",
        "button words",
        "yes no words",
        "approve words",
        key="mf-card-words",
        fmt="text",
        default="friendly",
        control="select",
        options=("plain", "friendly", "casual"),
    ),
    _b(
        "browser.feature_tips",
        "general",
        "Help",
        "Show feature tips",
        "One tip at a time about a feature you have not used yet",
        "tips",
        "no tips",
        key="mf_feature_tips_on",
        fmt="json",
        default=True,
    ),
    _b(
        "browser.desktop_alerts",
        "notifications",
        "Where alerts go",
        "This computer",
        "Alerts from this browser on this computer's desktop",
        "desktop notifications",
        "browser notifications",
        "system notifications",
        key="mindflock.notify.enabled",
        fmt="flag",
        default=False,
    ),
    _b(
        "browser.mic_push_to_talk",
        "voice",
        "This computer's mic",
        "How the mic button works",
        "Press once to start and stop, or hold it while you talk",
        "push to talk",
        "ptt",
        "hold to talk",
        "microphone",
        key="cs_voice_desktop",
        field="ptt",
        fmt="json",
        default="toggle",
        control="select",
        options=("toggle", "hold"),
    ),
    _b(
        "browser.mic_replies",
        "voice",
        "This computer's mic",
        "Read replies aloud",
        "Nothing, replies to what you said, or every finished turn",
        "speak replies",
        "read aloud",
        "say all",
        key="cs_voice_desktop",
        field="replies",
        fmt="json",
        default="off",
        control="select",
        options=("off", "mine", "all"),
    ),
    _b(
        "browser.mic_wake",
        "voice",
        "This computer's mic",
        "Listen for the wake word",
        "The mic stays open and starts when it hears MindFlock",
        "wake word",
        "hey mindflock",
        "standby",
        "hands free",
        key="cs_voice_desktop",
        field="wake",
        fmt="json",
        default=False,
    ),
    _b(
        "browser.mic_confirm",
        "voice",
        "This computer's mic",
        "Say what your words did",
        'Short spoken confirmations such as "Sent."',
        "confirmations",
        "nods",
        key="cs_voice_desktop",
        field="nods",
        fmt="json",
        default=False,
        fold=True,
    ),
    _b(
        "browser.mic_sounds",
        "voice",
        "This computer's mic",
        "Mic sounds",
        "A chime when the mic starts and stops listening",
        "chime",
        "beep",
        key="cs_voice_desktop",
        field="sounds",
        fmt="json",
        default=True,
        fold=True,
    ),
)

#: Settings kept in a store of their own rather than settings.json (SPEC
#: §8.6, §14.3): Ideas' start rule in ``ideas.json``
#: (:mod:`backend.web.core.idea_backlog`) and the Router's "Always ask before
#: sending" in ``router.json`` (:mod:`backend.web.core.prompt_router`). They
#: stay where 0.24 kept them, on disk and in effect; the registry only reads
#: them, so search, Changed from default and the CLI know them. The id is the
#: 1.0 name (§14.3: ``ideas.*``, ``work.send_ask_first``); ``storage_field``
#: names the key inside the store.
_STORES: Tuple[SettingDef, ...] = (
    SettingDef(
        id="ideas.auto",
        section="new-work",
        card="Ideas",
        label="Start ideas by themselves",
        help="When usage is low, a waiting idea starts on its own",
        control="switch",
        default=False,
        scope="computer",
        aliases=(
            "ideas",
            "backlog",
            "auto start ideas",
            "start ideas when usage is low",
        ),
        storage="ideas.json",
        storage_field="auto",
    ),
    SettingDef(
        id="ideas.session_limit",
        section="new-work",
        card="Ideas",
        label="5-hour window under",
        help="An idea starts only while the 5-hour window is below this",
        control="number",
        default=50,
        scope="computer",
        aliases=("ideas", "session limit", "5 hour", "five hour"),
        min=1,
        max=100,
        unit="%",
        storage="ideas.json",
        storage_field="session_limit",
    ),
    SettingDef(
        id="ideas.weekly_limit",
        section="new-work",
        card="Ideas",
        label="Week under",
        help="An idea starts only while the week is below this",
        control="number",
        default=80,
        scope="computer",
        aliases=("ideas", "weekly limit", "week"),
        min=1,
        max=100,
        unit="%",
        storage="ideas.json",
        storage_field="weekly_limit",
    ),
    SettingDef(
        id="ideas.max_running",
        section="new-work",
        card="Ideas",
        label="At most at once",
        help="How many ideas may run at the same time",
        control="number",
        default=1,
        scope="computer",
        aliases=("ideas", "max running", "at once"),
        min=1,
        max=10,
        storage="ideas.json",
        storage_field="max_running",
    ),
    SettingDef(
        id="work.send_ask_first",
        section="new-work",
        card="Sending tasks",
        label="Always ask before sending",
        help="Typing in the top box never picks Send to by itself",
        control="switch",
        default=False,
        scope="computer",
        aliases=(
            "router",
            "ask first",
            "send to",
            "dispatch",
            "confirm before sending",
        ),
        storage="router.json",
        storage_field="ask_first",
    ),
)

#: Each own store's value reader, by ``storage``.
_STORE_STORAGES = ("ideas.json", "router.json")


def _store_value(d: SettingDef) -> Any:
    """The value of a :data:`_STORES` entry as its own store holds it (its
    default when the store can't be read)."""
    try:
        if d.storage == "ideas.json":
            from backend.web.core import idea_backlog

            return idea_backlog.get_settings().get(d.storage_field, d.default)
        if d.storage == "router.json":
            from backend.web.core import prompt_router

            return prompt_router.state().get(d.storage_field, d.default)
    except Exception:  # noqa: BLE001 — the registry never fails on one store
        pass
    return d.default


_RULE_PREFIX = "notifications.rule."


def _group_fields() -> List[Tuple[str, dataclasses.Field, Any]]:
    """``(group, field, its dataclass default)`` for every settings.json
    field, in document order."""
    out = []
    for group, obj in settings_store.Settings()._groups().items():
        for f in dataclasses.fields(obj):
            out.append((group, f, getattr(obj, f.name)))
    return out


def _control_for(value: Any) -> str:
    if isinstance(value, bool):
        return "switch"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "editor"
    return "text"


def _hint_control(tp: Any) -> str:
    """The control for an unset field from its annotation (``Optional[bool]``
    → switch)."""
    text = str(tp)
    if "bool" in text:
        return "switch"
    if "int" in text or "float" in text:
        return "number"
    if "List" in text or "list" in text:
        return "list"
    if "Dict" in text or "dict" in text:
        return "editor"
    return "text"


def _scope_of(sid: str) -> str:
    from backend.web.core import settings_sync  # settings sync owns the split

    group, _, fld = sid.partition(".")
    return "synced" if fld in settings_sync.SYNCED.get(group, ()) else "computer"


def _rules() -> List[dict]:
    from backend.web.addons.notify import NOTIFY_RULES

    return list(NOTIFY_RULES)


def _build() -> Tuple[SettingDef, ...]:
    out: List[SettingDef] = []
    for group, f, field_default in _group_fields():
        sid = "%s.%s" % (group, f.name)
        if sid in NOT_SETTINGS:
            continue
        place = _PLACED.get(sid)
        if place is None:
            # The coverage test names it; the registry stays servable.
            continue
        default = field_default if place.default is _FROM_FIELD else place.default
        control = place.control or (
            "secret"
            if sid in SECRET_IDS
            else (
                _control_for(field_default)
                if field_default is not None
                else _hint_control(f.type)
            )
        )
        out.append(
            SettingDef(
                id=sid,
                section=place.section,
                card=place.card,
                label=place.label,
                help=place.help,
                control=control,
                default=default,
                scope=_scope_of(sid),
                aliases=place.aliases,
                fold=place.fold,
                editor_surface=place.surface,
                env_override=place.env,
                options=place.options,
                min=place.min,
                max=place.max,
                unit=place.unit,
                secret=sid in SECRET_IDS,
                file_only=place.file_only,
            )
        )
    scope = _scope_of("notifications.muted_rules")
    for rule in _rules():
        out.append(
            SettingDef(
                id=_RULE_PREFIX + rule["id"],
                section="notifications",
                card="What sends one",
                label=str(rule.get("label") or rule["id"]),
                help=str(rule.get("description") or ""),
                control="switch",
                default=bool(rule.get("default_enabled", True)),
                scope=scope,
                # Its old names (``was``), so search still finds a renamed rule.
                aliases=("notify", "alert", "notification", *rule.get("was", ())),
                storage_key="notifications.muted_rules|notifications.enabled_rules",
            )
        )
    out.extend(_STORES)
    out.extend(_BROWSER)
    return tuple(out)


_REGISTRY: Optional[Tuple[SettingDef, ...]] = None


def registry() -> Tuple[SettingDef, ...]:
    """Every setting, in nav order of its section then document order."""
    global _REGISTRY
    if _REGISTRY is None:
        order = {s.id: i for i, s in enumerate(SECTIONS)}
        _REGISTRY = tuple(
            sorted(_build(), key=lambda d: order.get(d.section, len(order)))
        )
    return _REGISTRY


def get_def(sid: str) -> Optional[SettingDef]:
    """The entry for one id (``group.field``, ``notifications.rule.<id>``,
    ``browser.<name>``), or ``None``."""
    for d in registry():
        if d.id == sid:
            return d
    return None


def unplaced_fields() -> List[str]:
    """settings.json fields neither placed nor named in :data:`NOT_SETTINGS`
    (the coverage test wants this empty)."""
    return [
        "%s.%s" % (g, f.name)
        for g, f, _ in _group_fields()
        if "%s.%s" % (g, f.name) not in _PLACED
        and "%s.%s" % (g, f.name) not in NOT_SETTINGS
    ]


def _unset(v: Any) -> bool:
    """Nothing chosen: None, empty, or a record whose every member is
    (``ui.experimental``'s ``{"items": {}, "kept": []}``, which a new install
    writes on first load: it counted as "Changed from default" with nothing
    changed, newcomer judge 4)."""
    if isinstance(v, dict):
        return all(_unset(x) for x in v.values())
    return v is None or v == "" or v == []


def _rule_value(d: SettingDef, s: settings_store.Settings) -> bool:
    from backend.web.addons.notify import _rule_enabled

    rid = d.id[len(_RULE_PREFIX) :]
    rule = next((r for r in _rules() if r["id"] == rid), None)
    if rule is None:
        return bool(d.default)
    n = s.notifications
    return _rule_enabled(rule, set(n.muted_rules), set(n.enabled_rules))


def _rule_default_here(d: SettingDef) -> bool:
    """A rule's default on this home (a rule new in 1.0 is off for an
    updater: ``notify.rule_default_here``)."""
    from backend.web.addons.notify import rule_default_here

    rid = d.id[len(_RULE_PREFIX) :]
    rule = next((r for r in _rules() if r["id"] == rid), None)
    return bool(d.default) if rule is None else rule_default_here(rule)


def current_value(d: SettingDef, s: Optional[settings_store.Settings] = None) -> Any:
    """The value as stored (``None`` for a browser entry: the server never
    sees it). A secret is never returned: it reads ``•••set`` or ``""``."""
    if d.storage in _STORE_STORAGES:
        return _store_value(d)
    if d.storage != "settings.json":
        return None
    s = s if s is not None else settings_store.load_settings()
    if d.id.startswith(_RULE_PREFIX):
        return _rule_value(d, s)
    group, _, fld = d.id.partition(".")
    raw = getattr(s._groups()[group], fld)
    if set_by_env(d) and not d.secret:
        # What is in effect: the environment wins over settings.json, so the
        # row shows (and locks) the environment's value, never the stored one.
        return env_value(d, raw)
    if d.secret:
        return _MASK if raw else ""
    # A JSON-safe copy: the stored lists and dicts are never handed out, and
    # a record's own secrets (an account's API key, a ticket source's token)
    # are masked like a secret setting is.
    if isinstance(raw, (list, dict)):
        return _safe_copy(raw)
    return raw


#: A record field whose value is a secret, by the end of its name.
_SECRET_FIELD_ENDS = ("api_key", "token", "secret", "password")


def _safe_copy(v: Any) -> Any:
    """``v`` as plain JSON values with every secret masked. The lists hold
    records (``AuthProfile``, ``AccountPool``, ``TicketingSource``), which
    ``json`` cannot write; an account's ``env`` holds values that may be
    keys, so each reads as the mask."""
    if dataclasses.is_dataclass(v) and not isinstance(v, type):
        to_dict = getattr(v, "to_dict", None)
        v = to_dict() if callable(to_dict) else dataclasses.asdict(v)
    if isinstance(v, dict):
        out: Dict[str, Any] = {}
        for k, x in v.items():
            name = str(k)
            if name.lower().endswith(_SECRET_FIELD_ENDS):
                out[name] = _MASK if x else ""
            elif name == "env" and isinstance(x, dict):
                out[name] = {str(n): _MASK for n in x}
            else:
                out[name] = _safe_copy(x)
        return out
    if isinstance(v, (list, tuple, set)):
        return [_safe_copy(x) for x in v]
    if v is None or isinstance(v, (str, int, float, bool)):
        return v
    return str(v)


def _automatic_agent() -> str:
    """What a blank ``coding_cli.default_provider`` starts sessions with
    (:func:`backend.config.program.installed_fallback` of the registry's
    default). "" when it can't be told."""
    try:
        from backend import providers
        from backend.config import program

        return program.installed_fallback(providers.DEFAULT_PROVIDER)
    except Exception:  # noqa: BLE001 — a hint for the changed list only
        return ""


#: Settings whose blank default means a value the app works out: one saved
#: equal to it is not "changed from default" (judge 7 daily 7: picking
#: Claude Code again on Agents left "Default agent" listed, though nothing
#: had changed).
_DEFAULT_MEANS = {"coding_cli.default_provider": _automatic_agent}


def is_changed(
    d: SettingDef, s: Optional[settings_store.Settings] = None
) -> Optional[bool]:
    """Whether the stored value differs from the default (``None`` for a
    browser entry). An unset value is never changed; a value saved equal to
    the default is not changed either."""
    if d.storage in _STORE_STORAGES:
        return _store_value(d) != d.default
    if d.storage != "settings.json":
        return None
    s = s if s is not None else settings_store.load_settings()
    if d.id.startswith(_RULE_PREFIX):
        return _rule_value(d, s) != _rule_default_here(d)
    group, _, fld = d.id.partition(".")
    raw = getattr(s._groups()[group], fld)
    if _unset(raw):
        return False
    means = _DEFAULT_MEANS.get(d.id)
    if means is not None and d.default == "" and str(raw).strip() == means():
        return False
    return raw != d.default


def set_by_env(d: SettingDef) -> bool:
    """An environment variable overrides this setting right now."""
    return bool(d.env_override and (os.environ.get(d.env_override) or "").strip())


def env_value(d: SettingDef, stored: Any = None) -> Any:
    """The value the environment variable puts in effect, typed like the
    setting (a number reads as a number); ``stored`` when it isn't set."""
    if not set_by_env(d):
        return stored
    raw = (os.environ.get(d.env_override or "") or "").strip()
    if d.control == "number":
        try:
            f = float(raw)
            return int(f) if f.is_integer() else f
        except ValueError:
            return raw
    if d.control == "switch":
        return raw.lower() in ("1", "true", "yes", "on")
    return raw


def _jsonable(v: Any) -> Any:
    if isinstance(v, float) and v.is_integer():
        return int(v) if abs(v) < 1e15 else v
    return v


def registry_document() -> dict:
    """The registry without values: what ``docs/schemas/`` holds."""
    return {
        "version": REGISTRY_VERSION,
        "scopes": list(SCOPES),
        "controls": list(CONTROLS),
        "editor_surfaces": list(EDITOR_SURFACES),
        "groups": [{"id": g, "label": label} for g, label in SECTION_GROUPS],
        "sections": [s.to_dict() for s in SECTIONS],
        "settings": [d.to_dict() for d in registry()],
    }


def schema_payload(
    s: Optional[settings_store.Settings] = None,
    *,
    changed_only: bool = False,
    section: str = "",
) -> dict:
    """``GET /api/settings/schema``: the registry with each entry's current
    ``value``, ``changed`` and ``set_by_env``, optionally only the changed
    ones and/or one section. ``changed`` counts the settings.json entries that
    differ from their default (browser entries are counted by the frontend)."""
    s = s if s is not None else settings_store.load_settings()
    doc = registry_document()
    rows = []
    n_changed = 0
    for d in registry():
        if section and d.section != section:
            continue
        changed = is_changed(d, s)
        if changed:
            n_changed += 1
        if changed_only and not changed:
            continue
        row = d.to_dict()
        row["default"] = _jsonable(d.default)
        row["value"] = _jsonable(current_value(d, s))
        row["changed"] = changed
        row["set_by_env"] = set_by_env(d)
        rows.append(row)
    doc["settings"] = rows
    doc["changed"] = n_changed
    return doc
