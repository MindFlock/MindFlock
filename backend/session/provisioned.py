"""Provisioned workspaces for mindflock sessions.

This module gives any session an *opt-in* "fully-loaded, fast-testing
workspace". None of it runs unless a session is created with
``InstanceOptions.provisioned=True`` — ordinary sessions are completely
unaffected.

What a provisioned session gets:

  * a **deterministic branch** (``feature/sc-<id>/<slug>`` for a Shortcut
    story, or ``mindflock/<title>`` for an ad-hoc warm workspace),
  * the target repo checked out (worktree off a canonical base clone, *or* a
    fresh ``git clone`` — selectable per session via ``workspace_strategy``),
  * the configured (or auto-detected) **workspace setup commands** — for a
    Python/uv project that means ``uv sync --all-groups`` + ``pre-commit
    install``,
  * every configured **warm cache seed** copied in (see
    :mod:`backend.workspace_setup`) with its env pinned in the installed
    pre-commit hook — e.g. a testmon seed (``.testmondata``) plus
    ``TESTMON_ENV``, so ``pytest --testmon`` only runs diff-impacted tests.

The target repo is either the configured ``[repository].url`` from
``config.toml`` (:func:`load_provision_settings`) or — universally — **any
local git repo** (:func:`local_settings_for`), in which case setup commands are
auto-detected from the workspace contents and no shared cache seeds apply.

Two worktree strategies are provided as drop-in replacements for the engine's
``GitWorktree`` (they duck-type its full method surface so ``Instance`` /
``backend.web.server`` need no special-casing beyond constructing the right
object):

  * :class:`ProvisionedWorktree`      — *worktree* strategy (default): a git
    worktree off a canonical per-repo base clone. Fast, disk-efficient, and
    native to mindflock's pause/resume/diff lifecycle.
  * :class:`ProvisionedCloneWorktree` — *clone* strategy: a full standalone
    ``git clone`` per session. Strongest git-level isolation; the clone is
    preserved across pause (Remove is a no-op).

Both run the *same* provisioning sequence, so the resulting branch is identical
and idempotent — you can run the full suite the same way in either.
"""

from __future__ import annotations

import logging
import os

import subprocess
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from backend import git_auth_hints, gitutil, workspace_setup
from backend import repo_base as _repo_base
from backend.providers import launch_script
from backend.providers.base import LauncherSpec
from backend.session import scratch as _scratch
from backend.session.git import remote_url
from backend.session.git.worktree import (
    GitWorktree,
    resolve_worktree_paths,
)
from backend.session.git.util import sanitize_branch_name
from backend.workspace_setup import CacheSeed
from backend import gitutil as _gitutil

__all__ = [
    "ProvisionError",
    "ProvisionSettings",
    "load_provision_settings",
    "provisioning_available",
    "local_settings_for",
    "settings_for_workspace",
    "forge_origin",
    "point_origin_at_forge",
    "default_workspace_dir",
    "slugify",
    "branch_name_for",
    "repo_display_name",
    "base_repo_dirname",
    "is_base_repo_dirname",
    "resolve_base_repo_dir",
    "ensure_base_repo",
    "provision_workspace",
    "write_launcher",
    "ProvisionedWorktree",
    "ProvisionedCloneWorktree",
    "build_provisioned_worktree",
    "LAUNCHER_BASENAME",
]

_logger = logging.getLogger("mindflock.provision")

_MISSING = object()

# Canonical base clones live under the workspace dir, one per repo:
# ``_base_<repo-slug>``.
BASE_REPO_PREFIX = "_base_"

# Constant testmon env key. testmon fingerprints its env by the absolute path of
# sys.executable; because every per-workspace `.venv` lives at a different path,
# the seeded `.testmondata` would otherwise be invalidated. Exporting a fixed
# TESTMON_ENV in the (untracked) pre-commit hook makes every workspace share one
# testmon env key without touching any tracked file. (Shared with the generic
# cache-seed primitive in backend.workspace_setup.)
TESTMON_ENV_NAME = workspace_setup.TESTMON_ENV_NAME

# Launcher script written into every provisioned workspace; the web server's
# reboot-resume reads it back.
LAUNCHER_BASENAME = ".mindflock_launch.sh"

# Workspace-local marker files:
#   .mindflock_prompt.md  — persisted seed prompt
#   .mindflock_started    — first-launch guard
# The git-exclude list for them lives in
# ``workspace_setup.WORKSPACE_ARTIFACTS`` so they never show up in diffs or
# commits.
PROMPT_BASENAME = ".mindflock_prompt.md"
STARTED_MARKER = ".mindflock_started"


class ProvisionError(Exception):
    """Raised when workspace provisioning fails in a way that should abort."""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@dataclass
class ProvisionSettings:
    """Everything provisioning needs, distilled from MindFlock config (or a
    local repo).

    ``workspace_dir`` holds both the canonical base clones (worktree strategy)
    and the per-session clones (clone strategy). ``base_branch`` is the fork
    point for new branches and the branch any cache seed is built against.
    ``repo_url`` may be a remote URL *or* an absolute local repo path
    (:func:`local_settings_for`) — it is the CLONE SOURCE.

    ``origin_url`` is the forge URL the provisioned workspace's ``origin`` must
    end up pointing at, which is NOT always the clone source. Cloning from the
    user's own checkout is fast and works offline, but it left ``origin`` set to
    a path on their laptop: pushes went to the local repo, reported success, and
    no branch ever reached the forge. So the local path stays the clone source
    and ``origin`` is re-pointed at this URL afterwards. Empty means "leave
    origin alone" — an offline repo with no forge remote keeps working exactly
    as before.
    """

    repo_url: str
    workspace_dir: Path
    origin_url: str = ""
    base_branch: str = "staging"
    #: Where ``base_branch`` came from: ``"repo"`` (``repository.repo_branches``,
    #: used as written), ``"setting"`` (a flat setting, still to be checked
    #: against this repository), ``""`` (nothing configured: an assumed
    #: ``main``), or — after :func:`settle_base_branch` — the
    #: :mod:`backend.repo_base` source that answered.
    base_source: str = ""
    #: "Using main: this repository has no staging branch" when settling
    #: passed over the flat setting; ``""`` otherwise.
    base_note: str = ""
    open_cursor: bool = False
    skip_permissions: bool = True
    # Generic workspace setup: shell commands run on provision (None =
    # auto-detect from workspace contents) and warm cache seeds.
    setup_commands: Optional[List[str]] = None
    caches: List[CacheSeed] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.workspace_dir = Path(self.workspace_dir).expanduser()


def _candidate_config_paths() -> List[Path]:
    """Where to look for MindFlock's ``config.toml``, most specific first."""
    paths: List[Path] = []
    env = os.environ.get("MINDFLOCK_CONFIG")
    if env:
        paths.append(Path(env).expanduser())
    # Current working directory (the repo the server was launched in).
    paths.append(Path.cwd() / "config.toml")
    # The MindFlock repo root: this file is at
    # <repo>/backend/session/provisioned.py -> parents[2] == <repo>.
    try:
        repo_root = Path(__file__).resolve().parents[2]
        paths.append(repo_root / "config.toml")
    except IndexError:  # pragma: no cover - defensive
        pass
    # De-dupe while preserving order.
    seen: set = set()
    out: List[Path] = []
    for p in paths:
        rp = p.resolve() if p.is_absolute() else (Path.cwd() / p).resolve()
        if rp in seen:
            continue
        seen.add(rp)
        out.append(p)
    return out


def _find_config() -> Optional[Path]:
    for p in _candidate_config_paths():
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def _read_config_toml(path: Path) -> dict:
    """Parse a MindFlock ``config.toml`` into a raw dict, tolerating failures.

    Uses the stdlib ``tomllib`` (Python 3.11+), falling back to ``tomli`` on
    older interpreters. Any read/parse error is logged and yields an empty dict
    so provisioning can still fall back to the settings-store / env layers.
    """
    try:
        import tomllib as _toml  # Python 3.11+

        with open(path, "rb") as f:
            return _toml.load(f)
    except ModuleNotFoundError:  # pragma: no cover - older interpreters
        try:
            import tomli as _toml  # type: ignore

            with open(path, "rb") as f:
                return _toml.load(f)
        except Exception as err:  # noqa: BLE001
            _logger.warning("provision: failed to read %s: %s", path, err)
            return {}
    except Exception as err:  # noqa: BLE001
        _logger.warning("provision: failed to read %s: %s", path, err)
        return {}


def load_provision_settings(
    config_path: Optional[Path] = None,
    repo_url_override: Optional[str] = None,
) -> Optional[ProvisionSettings]:
    """Build :class:`ProvisionSettings` from MindFlock's ``config.toml``.

    Reads the keys provisioning needs (``repository.url`` /
    ``repository.workspace_dir`` / the ``[workspace]`` setup + cache section /
    ``github.base_branch`` / the engine block) and layers the user settings
    store + env over them (``env → settings.json → config.toml``). Tolerates an
    incomplete or entirely absent ``config.toml``: if the settings store
    supplies ``repository.url`` provisioning is still available. Returns
    ``None`` (and logs) only when no ``repository.url`` can be resolved from
    any layer — sessions on an explicit local repo use
    :func:`local_settings_for` instead.
    """
    path = Path(config_path) if config_path is not None else _find_config()
    have_file = path is not None and Path(path).is_file()

    raw: dict = _read_config_toml(path) if have_file else {}

    # Base dir for resolving relative paths: the config file's dir when we have
    # one, else the current working directory (the repo root MindFlock runs from).
    base_dir = Path(path).resolve().parent if have_file else Path.cwd()

    repository = raw.get("repository", {}) or {}
    github = raw.get("github", {}) or {}
    cs_section = raw.get("mindflock") or {}

    from backend.config import settings as _s

    # An explicit per-session override (multi-repo ticket ingestion) wins over
    # every config/settings/env layer; only the repo changes, the rest of the
    # provisioning settings stay global.
    repo_url = (repo_url_override or "").strip() or _s.resolve_str(
        env="MINDFLOCK_REPO_URL",
        settings_getter=lambda s: s.repository.url,
        toml_value=repository.get("url"),
    )
    if not repo_url:
        _logger.info(
            "provision: no [repository].url resolved (config.toml / settings / env); "
            "configured-repo provisioning unavailable"
        )
        return None

    workspace_dir = _s.resolve_str(
        env="MINDFLOCK_WORKSPACE_DIR",
        settings_getter=lambda s: s.repository.workspace_dir,
        toml_value=repository.get("workspace_dir"),
        default="./workspaces",
    )
    # Resolve a relative workspace_dir against the config file's dir (or cwd when
    # configured entirely from the settings store).
    ws = Path(workspace_dir).expanduser()
    if not ws.is_absolute():
        ws = (base_dir / ws).resolve()

    # Generic workspace setup + cache seeds ([workspace] section).
    try:
        setup_commands = workspace_setup.parse_setup_commands(raw)
        caches = workspace_setup.parse_caches(raw, base_dir)
    except workspace_setup.WorkspaceConfigError as err:
        _logger.warning("provision: invalid [workspace] config (%s); ignoring", err)
        setup_commands, caches = None, []

    # The repo's own override (``repository.repo_branches``) beats every
    # flock-wide layer: one global base applied to every repo a ticket source
    # covers is wrong the moment one of them has no such branch. The flat
    # layers are only a CANDIDATE here: :func:`settle_base_branch` checks it
    # against the repository right before a workspace is cut (a network
    # question this loader, read on poll paths, must not ask).
    base_branch = _s.repo_branches_for(repo_slug_for(str(repo_url)))[0]
    base_source = _repo_base.SOURCE_REPO if base_branch else ""
    if not base_branch:
        base_branch = _s.resolve_str(
            env="MINDFLOCK_BASE_BRANCH",
            settings_getter=lambda s: s.repository.base_branch or s.github.base_branch,
            toml_value=github.get("base_branch"),
            default="",
        )
        base_source = _repo_base.SOURCE_SETTING if base_branch else ""
    base_branch = base_branch or "main"

    open_cursor = open_ide_on_ticket(toml_value=cs_section.get("open_cursor"))
    skip_permissions = _s.resolve_bool(
        settings_getter=lambda s: s.engine.skip_permissions,
        toml_value=cs_section.get("skip_permissions"),
        default=True,
    )

    # A LOCAL clone source (a ticket routed to the user's own checkout) still
    # pushes to that checkout's forge: without its origin here, forge_origin()
    # found nothing and the workspace's origin stayed the checkout's path, so
    # pushes landed on the laptop and Open PR found no GitHub remote.
    origin_url = ""
    local = os.path.expanduser(str(repo_url))
    if remote_url.is_local_path(str(repo_url)) and os.path.isdir(local):
        origin_url = _git_origin_url(local)

    return ProvisionSettings(
        repo_url=str(repo_url),
        origin_url=origin_url,
        workspace_dir=ws,
        base_branch=str(base_branch),
        base_source=base_source,
        open_cursor=bool(open_cursor),
        skip_permissions=bool(skip_permissions),
        setup_commands=setup_commands,
        caches=caches,
    )


def open_ide_on_ticket(*, toml_value=_MISSING, default: bool = False) -> bool:
    """Whether a freshly provisioned workspace is opened in the IDE
    (``engine.open_cursor``: settings.json → ``[mindflock].open_cursor`` in
    config.toml → ``default``). Settings → IDE writes settings.json, so an
    explicit switch there beats a ``config.toml`` that says ``true``.

    Re-reads settings.json: the ingestion pipeline is a separate process from the
    server that saves the switch, and its settings cache would otherwise hold the
    value from pipeline start."""
    from backend.config import settings as _s

    _s.invalidate()
    if toml_value is _MISSING:
        path = _find_config()
        raw = _read_config_toml(path) if path is not None else {}
        toml_value = (raw.get("mindflock") or {}).get("open_cursor")
    return bool(
        _s.resolve_bool(
            settings_getter=lambda s: s.engine.open_cursor,
            toml_value=toml_value,
            default=default,
        )
    )


def provisioning_available() -> bool:
    """Whether configured-repo provisioning can be offered (config present +
    usable). Local-repo provisioning (:func:`local_settings_for`) is always
    available for any git repo, so this only gates the no-repo-chosen flow."""
    return load_provision_settings() is not None


def default_workspace_dir() -> Path:
    """The workspace dir for provisioned checkouts: the configured
    ``[repository].workspace_dir`` when config resolves, else
    ``~/.mindflock/workspaces``."""
    s = load_provision_settings()
    if s is not None:
        return s.workspace_dir
    from backend.config.config import GetConfigDir

    return Path(GetConfigDir()) / "workspaces"


def _git_current_branch(repo: str | Path) -> str:
    try:
        cp = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--abbrev-ref", "HEAD"],
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return ""
    if cp.returncode != 0:
        return ""
    return cp.stdout.decode("utf-8", "replace").strip()


def _git_origin_url(repo: str | Path) -> str:
    try:
        cp = subprocess.run(
            ["git", "-C", str(repo), "remote", "get-url", "origin"],
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return ""
    if cp.returncode != 0:
        return ""
    return cp.stdout.decode("utf-8", "replace").strip()


def settle_base_branch(settings: ProvisionSettings) -> ProvisionSettings:
    """Check ``settings.base_branch`` against the repository before a cut.

    A per-repository base (``base_source == "repo"``) is used as written.
    Otherwise the :mod:`backend.repo_base` order applies: the flat setting
    only when the repository has that branch, else its default branch, else
    main/master — so a flock-wide "staging" never becomes the fork point of a
    repository that has none. Asked of the base clone when it exists (its
    refs are local), else of the clone source. Nothing resolving (offline, an
    empty remote) keeps the candidate: the clone path already falls back to
    the remote's default branch. Mutates and returns ``settings``; blocking
    (at most one cached ``ls-remote``)."""
    source = str(getattr(settings, "base_source", "") or "")
    if source == _repo_base.SOURCE_REPO or not getattr(settings, "repo_url", ""):
        return settings
    location = str(settings.repo_url)
    try:
        base_dir = resolve_base_repo_dir(settings)
        if (base_dir / ".git").is_dir():
            location = str(base_dir)
    except Exception:  # noqa: BLE001
        pass
    flat = settings.base_branch if source == _repo_base.SOURCE_SETTING else ""
    try:
        choice = _repo_base.resolve(location, "base", per_repo="", flat=flat)
    except Exception:  # noqa: BLE001 — never block a cut on the probe
        return settings
    if choice.branch:
        settings.base_branch = choice.branch
        try:
            settings.base_source = choice.source
            settings.base_note = choice.note
        except AttributeError:  # a frozen / slotted stand-in: the branch is what counts
            pass
        if choice.note:
            _logger.info("provision %s: %s", settings.repo_url, choice.note)
    return settings


def local_settings_for(repo_path: str | Path) -> Optional[ProvisionSettings]:
    """Provision settings for an arbitrary LOCAL git repo (universal flow).

    ``repo_url`` is the absolute repo path (``git clone`` / ``git worktree``
    both accept local paths), ``base_branch`` is the repo's own
    ``repository.repo_branches`` base when one is configured for its origin,
    else the repo's current branch, and
    setup commands are auto-detected per workspace
    (:func:`backend.workspace_setup.auto_setup_commands`). The globally
    configured cache seeds are NOT applied — they are built against the
    configured repo and would be wrong for any other one. Returns ``None`` when
    ``repo_path`` is not a git repo.

    ``origin_url`` carries the source repo's OWN origin so provisioned
    workspaces push to the forge rather than back into this checkout (see
    :func:`point_origin_at_forge`). It is copied verbatim — an SSH remote stays
    SSH — and is left empty for a repo with no origin, which keeps a purely
    local repo working offline exactly as it did.
    """
    repo = Path(repo_path).expanduser()
    if not (repo / ".git").exists():
        return None
    from backend.config import settings as _s

    origin = _git_origin_url(repo)
    branch = (
        _s.repo_branches_for(repo_slug_for(origin))[0]
        or _git_current_branch(repo)
        or "main"
    )
    return ProvisionSettings(
        repo_url=str(repo.resolve()),
        origin_url=origin,
        workspace_dir=default_workspace_dir(),
        base_branch=branch,
        open_cursor=False,
        skip_permissions=True,
        setup_commands=None,  # auto-detect per workspace
        caches=[],
    )


def repo_slug_for(url_or_path: str) -> str:
    """The ``owner/name`` a remote URL or a local checkout names, or ``""``.

    A local path is followed to its own ``origin`` (up to two hops): provisioned clones
    are cloned from the user's checkout, so the path is often all a caller
    has. Never raises — this feeds a settings lookup, and no slug just means
    the flock-wide branches apply.
    """
    u = (url_or_path or "").strip()
    if not u:
        return ""
    try:
        # Two hops: a session worktree -> the user's checkout -> the forge
        # (an older provisioned clone's origin is still the local path).
        for _ in range(2):
            if not (remote_url.is_local_path(u) or os.path.isdir(u)):
                break
            u = _git_origin_url(os.path.expanduser(u.replace("file://", "", 1)))
        ref = remote_url.parse_remote(u)
    except Exception:  # noqa: BLE001
        return ""
    return ref.slug if ref is not None else ""


def _same_repo_url(a: str, b: str) -> bool:
    """Whether two repo URLs/paths name the same repo.

    Transport-independent first: ``git@github.com:Org/app.git`` and
    ``https://github.com/Org/app`` are one repo, and a literal compare says
    otherwise — which is how a user whose checkout is SSH and whose
    ``[repository].url`` is the HTTPS spelling (or the reverse) silently lost
    their configured settings, base branch included.

    The old normalize-and-compare stays as the FALLBACK rather than being
    replaced: :func:`remote_url.same_repo` answers False whenever either side is
    a LOCAL PATH (there is no forge behind one), and MindFlock legitimately
    provisions from local paths — matching two spellings of the same local path
    is still this function's job.
    """
    if not a:
        return False
    if remote_url.same_repo(a, b):
        return True

    def norm(u: str) -> str:
        u = (u or "").strip().rstrip("/")
        if u.endswith(".git"):
            u = u[: -len(".git")]
        return u

    return norm(a) == norm(b)


def forge_origin(settings: ProvisionSettings) -> str:
    """The forge URL a workspace provisioned from ``settings`` should push to.

    ``origin_url`` wins (the universal flow sets it from the source repo's own
    origin); otherwise ``repo_url`` itself, which IS a forge URL whenever the
    clone source is remote — the configured and ingestion flows. Returns ``""``
    when neither names a forge, i.e. a purely local repo with no upstream, where
    there is nothing better to point origin at than the clone source.
    """
    for candidate in (settings.origin_url, settings.repo_url):
        u = (candidate or "").strip()
        if u and remote_url.parse_remote(u) is not None:
            return u
    return ""


def point_origin_at_forge(repo_dir: str | Path, settings: ProvisionSettings) -> None:
    """Re-point ``repo_dir``'s ``origin`` at the forge. Idempotent, best-effort.

    Provisioning clones from the user's own checkout because it is fast and
    works offline, but that leaves ``origin`` pointing at a directory on their
    laptop. Pushes then "succeed" into the local repo: the branch never reaches
    the forge, the stage chip still flips to ``pushed``, and Make PR fails
    against a remote that is not a GitHub repo. Cloning locally and pushing
    remotely is the point of splitting clone-source from origin.

    Called on both create and refresh, so a base clone left over from before
    this fix is healed on its next use rather than needing a manual reset. A
    failure here is logged and tolerated: a workspace with the old origin is
    exactly as broken as it was before, and never worse.

    Also records the clone source in the workspace's own git config. ``origin``
    used to double as the record of where a universal-flow workspace came from
    (:func:`settings_for_workspace` recovered it with ``os.path.isdir(origin)``);
    once origin is a forge URL that link is gone, and the workspace would be
    re-attributed to whatever repo happens to be configured — running THAT
    repo's setup commands and cache seeds inside it. So the provenance is stored
    explicitly instead of being inferred from the remote.
    """
    _record_clone_source(repo_dir, settings)
    forge = forge_origin(settings)
    if not forge:
        return
    current = _git_origin_url(repo_dir)
    if current == forge:
        return
    cp = _run("git", "-C", str(repo_dir), "remote", "set-url", "origin", forge)
    if cp.returncode != 0:
        _logger.warning(
            "provision: could not re-point origin of %s at %s — pushes from this "
            "workspace may go to %s instead of the forge",
            repo_dir,
            forge,
            current or "(unset)",
        )
        return
    # A pre-fix base clone was made with `--filter=blob:none` off a LOCAL path.
    # git ignores the filter for local clones (every object is present) but
    # still writes the partial-clone keys. Left in place while origin becomes a
    # forge, they would turn the next fetch into a genuinely partial one against
    # the network — re-aiming the exact hazard the local-source clone avoids.
    # The objects are all here, so dropping the keys is safe.
    for key in ("remote.origin.promisor", "remote.origin.partialclonefilter"):
        _run("git", "-C", str(repo_dir), "config", "--unset-all", key)
    if current:
        _logger.info(
            "provision: origin of %s re-pointed from %s to %s",
            repo_dir,
            current,
            forge,
        )


#: git-config key recording the local path a workspace was provisioned from.
SOURCE_REPO_CONFIG_KEY = "mindflock.source-repo"

#: Remote name for that same local path, so the base can still be refreshed
#: from the user's checkout once ``origin`` has become the forge.
SOURCE_REMOTE_NAME = "mindflock-source"


def _record_clone_source(repo_dir: str | Path, settings: ProvisionSettings) -> None:
    """Record the LOCAL clone source on the workspace, if there is one.

    Stored twice, for two different jobs:

    * a config key, so :func:`settings_for_workspace` can still resolve the
      workspace back to the user's repo after ``origin`` becomes a forge URL;
    * a git REMOTE, so :func:`_refresh_base_repo` can keep refreshing the base
      from the user's own checkout. Without it, re-pointing origin would also
      change *what the base tracks* — the first session would still contain the
      user's committed-but-unpushed work (it was cloned from the checkout) while
      every later one silently would not. Where a session's code comes from is
      not something a fix to where it PUSHES should quietly change.

    Only local sources are recorded: a remote ``repo_url`` is already ``origin``.
    Best-effort — the caller never fails because of this.
    """
    src = (settings.repo_url or "").strip()
    if not src or not remote_url.is_local_path(src):
        return
    _run("git", "-C", str(repo_dir), "config", SOURCE_REPO_CONFIG_KEY, src)
    # `remote add` fails when it already exists; `set-url` fails when it does
    # not. Try to add, then set-url — together they are idempotent.
    _run("git", "-C", str(repo_dir), "remote", "add", SOURCE_REMOTE_NAME, src)
    _run("git", "-C", str(repo_dir), "remote", "set-url", SOURCE_REMOTE_NAME, src)


def _refresh_remote_for(base: Path) -> str:
    """Which remote the base branch is refreshed from.

    The user's own checkout when the workspace was provisioned from one (so the
    base keeps following their local work), else ``origin``.
    """
    cp = _run("git", "-C", str(base), "remote")
    if cp.returncode == 0:
        names = cp.stdout.decode("utf-8", "replace").split()
        if SOURCE_REMOTE_NAME in names:
            return SOURCE_REMOTE_NAME
    return "origin"


def clone_source_of(repo_dir: str | Path) -> str:
    """The local repo a workspace was provisioned from, or ``""``."""
    cp = _run("git", "-C", str(repo_dir), "config", "--get", SOURCE_REPO_CONFIG_KEY)
    if cp.returncode != 0:
        return ""
    return cp.stdout.decode("utf-8", "replace").strip()


def settings_for_workspace(repo_path: str) -> Optional[ProvisionSettings]:
    """Best settings for re-provisioning a persisted workspace whose base repo
    (worktree ``repoPath`` / clone dir) is ``repo_path``.

    Prefers the configured settings when the workspace's ``origin`` matches the
    configured repo (or can't be read); otherwise falls back to local-repo
    settings derived from the origin (a local path) or the workspace itself.

    ``origin`` is matched against the configured ``origin_url`` as well as
    ``repo_url``: since a provisioned workspace's origin is now the FORGE and
    its clone source may have been a local path, comparing against the clone
    source alone would stop recognising the workspace as the configured repo.

    A workspace that records its own clone source
    (:data:`SOURCE_REPO_CONFIG_KEY`) is resolved from that FIRST, before the
    configured settings are consulted. Otherwise a universal-flow workspace —
    whose origin is now a forge URL rather than a directory — would fall past
    every check to the configured repo and be handed a different project's
    setup commands and cache seeds. The old ``os.path.isdir(origin)`` branch is
    kept below for workspaces provisioned before the source was recorded.
    """
    settings = load_provision_settings()
    origin = _git_origin_url(repo_path) if repo_path else ""
    source = clone_source_of(repo_path) if repo_path else ""
    if source and os.path.isdir(source):
        # Unless that source IS the configured repo, in which case the
        # configured settings carry more (cache seeds, setup commands).
        if settings is None or not _same_repo_url(source, settings.repo_url):
            local = local_settings_for(source)
            if local is not None:
                return local
    if settings is not None and (
        not origin
        or _same_repo_url(origin, settings.repo_url)
        or (settings.origin_url and _same_repo_url(origin, settings.origin_url))
    ):
        return settings
    if origin and os.path.isdir(origin):
        local = local_settings_for(origin)
        if local is not None:
            return local
    if settings is not None:
        return settings
    return local_settings_for(repo_path) if repo_path else None


# ---------------------------------------------------------------------------
# Branch naming
# ---------------------------------------------------------------------------
def slugify(text: str, max_len: int = 40) -> str:
    """Lower-case, dash-collapsed slug (mirrors the pipeline's ``_slugify``)."""
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rstrip("-")
    return slug or "story"


def branch_name_for(
    story_id: Optional[str | int], title: str, name: Optional[str] = None
) -> str:
    """Compute the branch name for a provisioned session.

    With a Shortcut story id -> ``feature/sc-<id>/<slug>`` (the pipeline's
    scheme, slugged from ``name`` or ``title``). Without one ->
    ``mindflock/<title>``.

    The story id is sanitized to a safe ref token, and a slug that just repeats
    ``sc-<id>`` (e.g. when the title was auto-derived as ``sc-<id>``) falls back
    to ``story`` so the branch reads ``feature/sc-<id>/story`` rather than
    ``feature/sc-<id>/sc-<id>``.
    """
    if story_id is not None and str(story_id).strip() != "":
        sid = re.sub(r"[^A-Za-z0-9_.-]+", "", str(story_id).strip()) or "story"
        slug = slugify(name or title)
        if not slug or slug == f"sc-{sid}" or slug == sid:
            slug = "story"
        return f"feature/sc-{sid}/{slug}"
    return f"mindflock/{slugify(title)}"


# ---------------------------------------------------------------------------
# Small subprocess helpers (synchronous — called from Instance.Start, which the
# backend.web already runs off the event loop via asyncio.to_thread).
# ---------------------------------------------------------------------------
#: Default subprocess budgets (seconds). Local git commands get the default;
#: network operations (clone/fetch) and setup commands pass a larger one.
_RUN_TIMEOUT: float = 60.0
_NET_TIMEOUT: float = 600.0


def _noninteractive_env(env: Optional[dict] = None) -> dict:
    """``env`` (or the inherited environment) plus git's fail-fast settings.

    Provisioning shells out to git from a server with no terminal attached.
    Without this, a clone/fetch that needs a credential parks on a prompt
    against whatever stdin we inherited and sits there until ``_NET_TIMEOUT``
    (ten minutes) kills it — the user sees an opaque timeout instead of an
    authentication error. Both transports are pinned so they fail immediately
    and say why:

      * ``GIT_TERMINAL_PROMPT=0`` — HTTPS asks for username/password on the
        terminal. Credential HELPERS (osxkeychain, libsecret, gh's) are
        untouched, so a configured helper still authenticates silently. Forced,
        not defaulted: there is no terminal here to prompt on, so an inherited
        ``=1`` can only produce the hang.
      * ``GIT_SSH_COMMAND=ssh -o BatchMode=yes`` — SSH asks for a key
        passphrase or a host-key confirmation, and ssh reads those from
        ``/dev/tty`` directly, so redirecting stdin alone does not stop it.
        Only DEFAULTED: a user who set ``GIT_SSH_COMMAND`` (or the older
        ``GIT_SSH``) for a custom key or jump host keeps their own command
        verbatim.
      * the connected GitHub sign-in as git's credential helper for
        github.com (:func:`backend.git_auth_hints.github_signin`; nothing
        without one) — so the clone/fetch of a GitHub repo over HTTPS asks no
        OS keychain, needs no gh and writes no global git config.
    """
    out = dict(os.environ if env is None else env)
    out["GIT_TERMINAL_PROMPT"] = "0"
    if not out.get("GIT_SSH_COMMAND") and not out.get("GIT_SSH"):
        out["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return git_auth_hints.github_signin(out)


def _run(
    *args: str,
    cwd: Optional[str] = None,
    env: Optional[dict] = None,
    check: bool = False,
    timeout: Optional[float] = _RUN_TIMEOUT,
) -> subprocess.CompletedProcess:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(args),
            cwd=cwd,
            env=(
                _gitutil.safe_env(_noninteractive_env(env))
                if args and args[0] == "git"
                else _noninteractive_env(env)
            ),
            # No stdin for any provisioning command: nothing here is
            # interactive, and an inherited stdin is what lets a credential
            # prompt block instead of failing.
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as err:
        # The child has been killed; surface the timeout as a failed run so
        # callers that branch on returncode keep working unchanged.
        out = err.output or b""
        msg = "timed out after {:g}s".format(timeout)
        cp = subprocess.CompletedProcess(
            list(args), 124, stdout=out + b"\n" + msg.encode("ascii"), stderr=None
        )
    if check and cp.returncode != 0:
        out = (cp.stdout or b"").decode("utf-8", "replace").strip()[-1000:]
        raise ProvisionError(
            "command failed ({}): {} -> {}".format(cp.returncode, " ".join(args), out)
        )
    return cp


def _resolve_base_sha(worktree_dir: str, base_branch: str) -> str:
    """Best diff base for a provisioned workspace: the fork point against
    ``base_branch`` (merge-base), falling back to the remote-tracking base, then
    the current HEAD. Returns "" only if even HEAD can't be resolved.
    """
    for args in (
        ["merge-base", "HEAD", base_branch],
        ["merge-base", "HEAD", "origin/" + base_branch],
        ["rev-parse", "HEAD"],
    ):
        try:
            cp = subprocess.run(
                _gitutil.pin_argv(["git", "-C", worktree_dir, *args]),
                env=_gitutil.safe_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=60,
            )
        except subprocess.TimeoutExpired:
            continue
        if cp.returncode == 0:
            sha = cp.stdout.decode("utf-8", "replace").strip()
            if sha:
                return sha
    return ""


#: Per-branch git-config key naming the branch a branch should be diffed
#: against when it is NOT the repo's configured base — a PR into ``develop`` on a
#: repo whose base is ``main``. Set by the PR-review provisioning
#: (``pr_provisioner.prepare_pr_worktree`` / ``PRProvisioner``) and read by both
#: worktree strategies' ``Setup``. It lives in the repo's own config, so worktrees
#: share it, it survives a restart or a pause/resume, and ``git branch -D`` drops
#: it along with the branch.
PR_BASE_CONFIG_KEY = "mindflock-base"


def record_base_branch(repo_dir: str | Path, branch: str, base_branch: str) -> None:
    """Record ``base_branch`` as ``branch``'s diff base in ``repo_dir``. Best-effort."""
    if not branch or not base_branch:
        return
    _run(
        "git",
        "-C",
        str(repo_dir),
        "config",
        "branch.{}.{}".format(branch, PR_BASE_CONFIG_KEY),
        base_branch,
    )


def recorded_base_branch(repo_dir: str | Path, branch: str) -> str:
    """The diff base recorded for ``branch`` by :func:`record_base_branch`, or ``""``."""
    if not branch:
        return ""
    cp = _run(
        "git",
        "-C",
        str(repo_dir),
        "config",
        "--get",
        "branch.{}.{}".format(branch, PR_BASE_CONFIG_KEY),
    )
    if cp.returncode != 0:
        return ""
    return (cp.stdout or b"").decode("utf-8", "replace").strip()


def _session_base_branch(
    repo_dir: str | Path,
    branch: str,
    settings: Optional[ProvisionSettings],
    override: str = "",
) -> str:
    """The branch a provisioned workspace's diff base is resolved against: the
    creator's override, else the branch's own recorded base (a PR's
    ``base_ref``, which outlives a restart), else the configured one."""
    if override:
        return override
    recorded = recorded_base_branch(repo_dir, branch)
    if recorded:
        return recorded
    return settings.base_branch if settings is not None else "HEAD"


def local_branch_exists(repo_dir: str | Path, branch: str) -> bool:
    """Whether ``refs/heads/<branch>`` exists in ``repo_dir`` (spelled exactly)."""
    if not branch or branch.startswith("-"):
        return False
    cp = _run(
        "git",
        "-C",
        str(repo_dir),
        "show-ref",
        "--verify",
        "--quiet",
        "refs/heads/" + branch,
    )
    return cp.returncode == 0


# ---------------------------------------------------------------------------
# Base repo (worktree strategy)
# ---------------------------------------------------------------------------
def worktree_holding_branch(base_repo: str, branch_name: str) -> str:
    """Path of the worktree that has ``branch_name`` checked out, else ``""``.

    Shared by the pre-flight guard below and the orphan reclaim in
    :mod:`backend.web.core.worktree_reclaim`, so "who holds this branch" has one
    implementation and the two can't disagree.
    """
    return gitutil.worktree_for_branch(base_repo, branch_name, timeout=60)


def provisioned_branch_taken_error(
    strategy: str,
    branch_name: str,
    provision_repo: str = "",
    repo_url_override: Optional[str] = None,
) -> Optional[str]:
    """Why a NEW provisioned session on ``branch_name`` cannot start, or None.

    Asked synchronously at create time, so the caller hears a 409 instead of
    a 202 whose background Start then fails (worktree strategy: the branch is
    still checked out by a closed session's kept worktree) — or, worse,
    silently ADOPTS a closed session's clone, old commits and all (clone
    strategy: the clone path is deterministic and Setup is idempotent). Both
    messages say "already exists", the wording callers retry on. Blocking;
    a probe that cannot run says nothing (Start's own guard is the backstop).
    """
    try:
        settings = (
            local_settings_for(provision_repo)
            if provision_repo
            else load_provision_settings(repo_url_override=repo_url_override)
        )
        if settings is None or not branch_name:
            return None
        branch = sanitize_branch_name(branch_name) or branch_name
        if strategy == "clone":
            path = settings.workspace_dir / branch.replace("/", "-")
            if path.exists():
                return (
                    "a workspace for branch %s already exists at %s (a closed "
                    "session keeps it) — pick another session title" % (branch, path)
                )
            return None
        base = resolve_base_repo_dir(settings)
        if not base.is_dir():
            return None
        # Same spelling rule as build_provisioned_worktree: an existing branch
        # is used exactly as named.
        if local_branch_exists(base, branch_name):
            branch = branch_name
        held_at = worktree_holding_branch(str(base), branch)
        if held_at:
            return (
                "a worktree for branch %s already exists at %s (a closed or paused "
                "session keeps it) — pick another session title" % (branch, held_at)
            )
    except Exception:  # noqa: BLE001 — never block a create on the probe
        return None
    return None


def _check_branch_not_checked_out(base_repo: str, branch_name: str) -> None:
    """Raise a clear error if ``branch_name`` is already checked out in base_repo.

    `git worktree add` of a branch that is checked out in another live worktree
    fails with an opaque message; this turns it into an actionable one.
    """
    held_at = worktree_holding_branch(base_repo, branch_name)
    if held_at:
        raise ProvisionError(
            "branch '{}' is already checked out at {}. Kill that "
            "session first, or use a different story id / title.".format(
                branch_name, held_at
            )
        )


def repo_display_name(repo_url: str) -> str:
    """The bare repo name behind ``repo_url`` — no owner, no host, no ``.git``.

    Transport-independent: every spelling of one repo yields one name, so
    ``git@github.com:Org/app.git``, ``https://github.com/Org/app`` and
    ``ssh://git@github.com:22/Org/app.git`` all give ``app``. That is what makes
    two spellings share ONE base clone (:func:`base_repo_dirname`) and show ONE
    label in the sidebar.

    Local clone sources have no forge behind them (``parse_remote`` returns
    ``None``), so they keep the historical tail-split: ``/home/me/app`` -> ``app``.
    """
    u = (repo_url or "").strip()
    ref = remote_url.parse_remote(u)
    if ref is not None:
        return ref.repo
    tail = u.rstrip("/").split("/")[-1]
    if not remote_url.is_local_path(u):
        # An scp-style remote whose path is a single segment
        # (``git@host:repo.git``) has no "/" in it at all, so the "/"-tail is
        # the WHOLE url — base clones and sidebar labels came out as
        # ``git@host:repo``. Everything up to the last ":" is ``user@host``.
        # Local paths are exempt: a Windows ``C:\repo`` would lose its drive
        # letter, and a POSIX path may legitimately contain ":".
        tail = tail.rsplit(":", 1)[-1]
    if tail.endswith(".git"):
        tail = tail[: -len(".git")]
    return tail


def base_repo_dirname(repo_url: str) -> str:
    """Per-repo base-clone dirname under the workspace dir: ``_base_<slug>``.

    Back-compat: the only spelling whose dirname CHANGES here is the
    single-segment scp remote (``git@host:repo.git``, formerly
    ``_base_git-host-repo``); the ``owner/repo`` spellings already agreed on
    their tail across transports.
    An affected base clone left over from the old naming is not migrated or
    deleted — the next provision simply clones a fresh ``_base_<repo>`` beside
    it. The orphan still matches :func:`is_base_repo_dirname`, so the workspace
    UI keeps classifying it as a base clone (not a stray session) and it can be
    removed by hand.
    """
    return BASE_REPO_PREFIX + slugify(repo_display_name(repo_url) or "repo")


def is_base_repo_dirname(name: str) -> bool:
    """Whether ``name`` is a canonical base clone dir."""
    return name.startswith(BASE_REPO_PREFIX)


def resolve_base_repo_dir(settings: ProvisionSettings) -> Path:
    """The base-clone directory for ``settings.repo_url``."""
    return settings.workspace_dir / base_repo_dirname(settings.repo_url)


def launch_workdirs(repo_url: str = "") -> List[str]:
    """Local checkouts sharing ``repo_url``'s repo identity, most specific
    first — for keying a provisioned start's launch prompt (its red zones, the
    repo's Plan-first flag) BEFORE the session's own worktree exists.

    ``repo_url`` itself when it names a local directory; then the configured
    default repo (``[repository].url`` / settings / ``MINDFLOCK_REPO_URL``)
    when ``repo_url`` is empty and that default is a local directory; then the
    provisioning base clone for the URL (or the default), whose origin IS the
    URL. Callers take the first that exists; a first-ever start of a remote
    URL has none yet, so its prompt carries no zone note (the hook guard still
    arms at install time).

    ONE helper for every intake path — the server's ticket/issue starts and
    the ingestion pipeline's SessionRunner — so a ticket gets the same
    Plan-first instruction whichever of them launches it. Never raises."""
    out: List[str] = []

    def _add(p: str) -> None:
        if p and p not in out:
            out.append(p)

    u = (repo_url or "").strip()
    try:
        if u and os.path.isdir(os.path.expanduser(u)):
            _add(os.path.expanduser(u))
        s = load_provision_settings(repo_url_override=u or None)
        if s is not None:
            default = (s.repo_url or "").strip()
            if not u and default and os.path.isdir(os.path.expanduser(default)):
                _add(os.path.expanduser(default))
            _add(str(resolve_base_repo_dir(s)))
    except Exception:  # noqa: BLE001 — decoration is best-effort
        pass
    return out


def ensure_base_repo(settings: ProvisionSettings) -> str:
    """Ensure the canonical base clone for ``settings.repo_url`` exists and
    return its path.

    Worktree-strategy sessions are ``git worktree add``-ed off this repo. On
    first call it is cloned (full clone, so worktrees work) and checked out to
    ``base_branch``; on later calls it is fetched and fast-forwarded
    best-effort (failures are tolerated so an offline run still works).
    Resetting ``base_branch`` here never disturbs the per-session worktrees,
    which always live on their own ``feature/...`` branches.
    """
    base = resolve_base_repo_dir(settings)
    if (base / ".git").is_dir():
        _refresh_base_repo(base, settings)
    else:
        _clone_base_repo(base, settings)
    _advance_base_to_forge(base, settings)
    return str(base)


def _advance_base_to_forge(base: Path, settings: ProvisionSettings) -> None:
    """Move the base branch up to the FORGE's tip when the user's checkout is
    merely behind it. Best-effort; never raises, never discards work.

    A base cloned from the user's own checkout tracks that checkout's
    ``<base_branch>``, which is only as fresh as their last pull — 339 commits
    behind GitHub in the case that motivated this. Every session then forked
    from history the agent first had to catch up on, and the catch-up merge
    made the new branch look like hundreds of commits of finished work against
    the stale ``origin/<base>``. So once origin is the forge, fetch its base
    branch and fast-forward to it — but only when the checkout's base is an
    ANCESTOR of it: a checkout with commits of its own (ahead or diverged)
    keeps them, which is why the base follows the checkout in the first place.
    """
    try:
        if _refresh_remote_for(base) != SOURCE_REMOTE_NAME or not forge_origin(
            settings
        ):
            return
        branch = settings.base_branch
        forge_ref = "refs/remotes/origin/" + branch
        fetched = _run(
            "git",
            "-C",
            str(base),
            "fetch",
            "--no-tags",
            "origin",
            "+refs/heads/{0}:{1}".format(branch, forge_ref),
            timeout=_NET_TIMEOUT,
        )
        if fetched.returncode != 0:
            return  # offline, or no such branch on the forge: keep the checkout's
        head = _run("git", "-C", str(base), "rev-parse", "HEAD")
        tip = _run("git", "-C", str(base), "rev-parse", forge_ref)
        if head.returncode != 0 or tip.returncode != 0:
            return
        if head.stdout.strip() == tip.stdout.strip():
            return
        behind = _run(
            "git", "-C", str(base), "merge-base", "--is-ancestor", "HEAD", forge_ref
        )
        if behind.returncode != 0:
            return  # the checkout has commits of its own: leave them be
        from backend.web.core import holding

        ok, _why = holding.move_branch(
            str(base),
            branch,
            forge_ref,
            "advance the base clone to the forge",
            how="checkout",
            label="base",
        )
        if ok:
            holding.move_branch(
                str(base),
                "",
                forge_ref,
                "advance the base clone to the forge",
                how="reset-hard",
                label="base",
            )
    except Exception as err:  # noqa: BLE001 — a stale base is no worse than before
        _logger.info("provision: could not advance %s to the forge: %s", base, err)


def _refresh_base_repo(base: Path, settings: ProvisionSettings) -> None:
    """Best-effort refresh of an existing canonical base clone to
    ``settings.base_branch``.

    Self-heals a base that got flipped to bare, fetches, and resets the base
    branch to its remote tip. Every step is tolerant: an offline run (or a
    ``base_branch`` that no longer resolves) leaves the base on its current HEAD
    rather than raising.
    """
    # Self-heal: the canonical base is always a normal (non-bare) working
    # clone. Worktree-add and the checkout/reset refresh below both need a
    # work tree, and `resolve_worktree_paths` resolves the repo via
    # `git rev-parse --show-toplevel`, which fails on a bare repo ("must be
    # run in a work tree"). If something flipped `core.bare` true out from
    # under us, restore it so provisioning doesn't wedge. Idempotent.
    _run("git", "-C", str(base), "config", "core.bare", "false")
    # Heal a base clone created before origin was split from the clone source:
    # its origin is still the user's local checkout, so it would fetch (and
    # push) there forever. Done BEFORE the fetch so this refresh already tracks
    # the forge.
    point_origin_at_forge(base, settings)
    # Refresh best-effort, from the user's own checkout when there is one — see
    # _record_clone_source. Pushing goes to origin (the forge); what the base
    # TRACKS is deliberately left as it was.
    source = _refresh_remote_for(base)
    fetched = _run(
        "git",
        "-C",
        str(base),
        "fetch",
        source,
        settings.base_branch,
        timeout=_NET_TIMEOUT,
    )
    if fetched.returncode != 0:
        # Offline, or a base_branch that does not exist on that remote. Do NOT
        # fall through to the reset: `<source>/<base_branch>` may still resolve
        # to a stale remote-tracking ref from the original clone, so resetting
        # would silently pin the base at that first snapshot and it would never
        # advance again. Leave it on its current HEAD instead.
        _logger.info(
            "provision: could not fetch %s from %s; leaving base repo on its "
            "current HEAD",
            settings.base_branch,
            source,
        )
        return
    tracking = "{}/{}".format(source, settings.base_branch)
    from backend.web.core import holding

    ok, _why = holding.move_branch(
        str(base),
        settings.base_branch,
        tracking,
        "refresh the base clone",
        how="checkout",
        label="base",
    )
    if ok:
        holding.move_branch(
            str(base),
            "",
            tracking,
            "refresh the base clone",
            how="reset-hard",
            label="base",
        )
    else:
        _logger.info(
            "provision: base repo could not track %s; leaving on current HEAD",
            settings.base_branch,
        )


def _clone_base_repo(base: Path, settings: ProvisionSettings) -> None:
    """One-time clone of the canonical base repo into ``base``.

    Fast-paths a blobless, single-branch, tag-less clone of ``base_branch`` and
    falls back to a plain full clone (then a best-effort checkout) when the fast
    clone can't be used — e.g. ``base_branch`` isn't found or the server doesn't
    support partial clone.

    The blobless filter is applied ONLY to remote sources. A blobless clone
    records its source as a promisor remote and fetches missing blobs from it on
    demand — but a local clone source is about to be replaced as ``origin`` by
    the forge (:func:`point_origin_at_forge`), which would leave every deferred
    blob reachable only over the network, breaking history-dependent work
    offline. Cloning a local path in full costs nothing anyway: git hardlinks
    the object store, so the "full" clone is both faster and smaller on disk
    than the filtered one.
    """
    base.parent.mkdir(parents=True, exist_ok=True)
    _logger.info(
        "provision: cloning canonical base repo into %s (one-time setup)", base
    )
    # Fast path: a (for remote sources, blobless) single-branch, tag-less clone.
    # Worktrees still work and blobs are fetched on demand — dramatically faster
    # than a full clone of a large repo, which is what made the first worktree
    # session feel stuck.
    filter_args = (
        [] if remote_url.is_local_path(settings.repo_url) else ["--filter=blob:none"]
    )
    fast = _run(
        "git",
        "clone",
        *filter_args,
        "--no-tags",
        "--single-branch",
        "--branch",
        settings.base_branch,
        settings.repo_url,
        str(base),
        timeout=_NET_TIMEOUT,
    )
    if fast.returncode != 0:
        # Fallback: a plain clone (e.g. base_branch not found, or the server
        # doesn't support partial clone), then best-effort checkout.
        if os.path.lexists(base):
            # git removes what a failed clone made: what is there is not
            # proven ours, so it is moved to the holding folder.
            from backend.web.core import removals

            why = removals.remove(
                str(base),
                "what was at a base clone's path when it failed",
                kind="clone_failed",
            )
            if why:
                raise RuntimeError("a folder is at {}: {}".format(base, why))
        _run(
            "git",
            "clone",
            settings.repo_url,
            str(base),
            check=True,
            timeout=_NET_TIMEOUT,
        )
        co = _run("git", "-C", str(base), "checkout", settings.base_branch)
        if co.returncode != 0:
            _logger.info(
                "provision: base_branch %s not found; base repo stays on default branch",
                settings.base_branch,
            )
    # The clone source may have been a local path; origin must be the forge, or
    # every session cut from this base pushes into the user's own checkout.
    point_origin_at_forge(base, settings)


# ---------------------------------------------------------------------------
# Provisioning (shared by both worktree strategies)
# ---------------------------------------------------------------------------
def provision_workspace(
    directory: str | Path,
    branch_name: str,
    settings: ProvisionSettings,
    *,
    seed_caches: bool = True,
    session_name: str = "",
) -> None:
    """Run the provisioning sequence against an already-created workspace.

    Setup commands (configured or auto-detected), cache-env pinning, cache
    seeding and git-excluding of mindflock's scratch artifacts. Each step is
    idempotent so it is safe to re-run on resume. ``session_name`` names the
    session a repository script waiting for approval is reported for.

    The setup commands (``uv sync`` builds the project with the branch's
    build backend; ``uv run … pre-commit install`` syncs first) run as they
    are only when the tree's install is trusted (:func:`_install_waits`):
    its deciding files match the base branch or the person's checkout, or
    its commit is on the base branch — and never for someone else's pull
    request. Otherwise the safe install runs (scripts and builds off) and the
    commands, the repository's ``auto_fix_precommit_hook.py`` and the IDE's
    automatic opening wait for the person's approval
    (:mod:`backend.web.core.setup_trust`, kind ``install``); approving runs
    them (:func:`resume_held_install`).
    """
    directory = Path(directory)
    _logger.info("provision: provisioning %s (branch %s)", directory, branch_name)

    commands = workspace_setup.resolve_setup_commands(
        settings.setup_commands, directory
    )
    waiting = _install_waits(
        directory, commands, session_name, settings=settings, branch_name=branch_name
    )
    if waiting is None:
        workspace_setup.run_setup_commands(commands, directory, log_prefix="provision")
    workspace_setup.pin_cache_env(directory, settings.caches)
    if seed_caches:
        workspace_setup.seed_caches(settings.caches, directory, log_prefix="provision")
    if waiting is None:
        _install_precommit_log_wrapper(directory, session_name)
    workspace_setup.exclude_artifacts(directory)
    if settings.open_cursor:
        from backend.providers import tree_guard as _tg

        foreign = waiting is None and _tg.untrusted(
            title=session_name, workdir=str(directory)
        )
        if waiting is None and not foreign:
            _launch_cursor(directory)
        elif foreign:
            # Nothing to install, but the code is still someone else's: an
            # editor would run its folder-open tasks. The person opens it.
            _logger.warning(
                "provision: not opening the IDE on %s by itself: %s",
                directory,
                foreign,
            )
        else:
            # An editor runs a folder's tasks on opening (VS Code-family
            # "runOn": "folderOpen" where workspace trust is off).
            _logger.warning(
                "provision: not opening the IDE on %s until you approve its install",
                directory,
            )
    _logger.info("provision: workspace ready at %s", directory)


#: The pre-commit config: ``pre-commit install`` sets up the hooks it names.
_PRECOMMIT_CONFIG = ".pre-commit-config.yaml"


def _install_steps(directory: Path, commands: List[str]) -> list:
    """The dependency steps the setup commands would make: each tracked
    lockfile's (:func:`backend.worktree_prepare.plan_dependencies`), plus the
    root uv project an auto-detected ``uv sync`` resolves without a lock."""
    from backend import worktree_prepare as _prep

    steps = _prep.plan_dependencies(str(directory))
    text = " ".join(commands)
    if (
        "uv " in text
        and not any(s.manager == "uv" and not s.dir for s in steps)
        and (
            (directory / "pyproject.toml").is_file()
            or (directory / "uv.lock").is_file()
        )
    ):
        steps.insert(0, _prep.DepStep("uv", "", "uv.lock"))
    return steps


def _install_waits(
    directory: Path,
    commands: List[str],
    session_name: str = "",
    *,
    settings: Optional[ProvisionSettings] = None,
    branch_name: str = "",
) -> Optional[dict]:
    """``None`` when ``commands`` may run in ``directory`` (nothing to run, its
    install is trusted, or a person approved this exact content); else the
    pending request — after running the safe install of each step a command
    names (no repository code runs). Never raises: unsure = it waits."""
    from backend import worktree_prepare as _prep
    from backend.web.core import setup_trust as _trust

    if not commands:
        return None
    try:
        steps = _install_steps(directory, commands)
        # By title, or by folder / commit: a renamed session, a copy or a
        # child of someone else's pull request keeps the mark.
        why = _trust.tree_untrusted(
            session_name, workdir=str(directory), note=True
        ) or _trust.marks_doubt(session_name, str(directory))
        refs: List[str] = []
        if settings is not None:
            for b in (
                recorded_base_branch(directory, branch_name),
                str(getattr(settings, "base_branch", "") or ""),
            ):
                if b and not b.startswith("-"):
                    refs.append("refs/remotes/origin/%s" % b)
        refs.append("refs/remotes/origin/HEAD")
        sources = []
        url = os.path.expanduser(str(getattr(settings, "repo_url", "") or ""))
        if (
            url
            and os.path.isdir(os.path.join(url, ".git"))
            and not _trust.tree_untrusted(workdir=url)
        ):
            sources.append(url)  # the person's own checkout, provisioned from
        if settings is None:
            # Resuming after an approval: only the approved text may run.
            why = why or "its files changed after you approved its install"
        trust = _prep.install_trust(
            str(directory),
            steps,
            sources=sources,
            refs=refs,
            extra=[_PRECOMMIT_CONFIG],
            untrusted=why,
        )
        if trust.trusted:
            return None
        text = " ".join(commands)
        safe = [
            (s,) + _prep.safe_install_command(s, str(directory), trust, all_groups=True)
            for s in steps
            if re.search(r"(?:^|[\s;&|(])%s\s" % s.manager, text)
        ]
        req = _trust.gate(
            _trust.KIND_INSTALL,
            _trust.pinned_text(
                _prep.install_text([], trust.files, commands),
                session_name,
                str(directory),
            ),
            str(directory),
            title=session_name,
            wt_path=str(directory),
            why=_prep.install_sentence(trust, safe, () if safe else commands),
            extra={"provision": True, "commands": list(commands)},
        )
    except Exception as err:  # noqa: BLE001 — unsure = don't run it
        _logger.warning("provision: couldn't check %s's install (%s)", directory, err)
        return {"why": "MindFlock couldn't check this install: %s" % err}
    if req is None:
        return None
    if settings is not None:
        for step, argv, _no in safe:
            if not argv:
                continue
            with tempfile.TemporaryFile("w+", encoding="utf-8") as log:
                res = _prep.run_dependency_step(
                    step, "", str(directory), "install", log, command=argv
                )
                log.seek(0)
                tail = log.read()[-300:].strip()
            _logger.info(
                "provision: safe install %s in %s: %s %s",
                step.name,
                directory,
                res.get("state"),
                tail,
            )
    _logger.warning("provision: %s %s", directory, req.get("why", ""))
    return req


def resume_held_install(
    directory: Path, commands: List[str], session_name: str = ""
) -> None:
    """A person approved a provisioned workspace's held install: check the
    tree again (a file changed since asks again instead), then run the setup
    commands and the repository's pre-commit script (through its own gate)."""
    directory = Path(directory)
    if not directory.is_dir():
        return
    if _install_waits(directory, list(commands), session_name) is not None:
        return
    workspace_setup.run_setup_commands(
        list(commands), directory, log_prefix="provision"
    )
    _install_precommit_log_wrapper(directory, session_name)


def _launch_cursor(directory: Path) -> None:
    """Open the workspace in the configured IDE (Settings -> Advanced; Cursor by
    default). Best-effort, non-blocking, fire-and-forget."""
    from backend.config import ide as _ide
    from backend.web.core import ide_launch as _ide_launch

    try:
        _ide_launch.launch_ide(str(directory))
        _logger.info("provision: opened %s at %s", _ide.ide_name(), directory)
    except _ide_launch.IdeLaunchError as err:
        _logger.info("provision: skipping IDE launch — %s", err)
    except Exception as err:  # noqa: BLE001
        _logger.warning("provision: failed to launch %s: %s", _ide.ide_name(), err)


def _install_precommit_log_wrapper(directory: Path, session_name: str = "") -> None:
    """Run the repository's ``auto_fix_precommit_hook.py`` when it has one —
    only once a person approved that file's exact text
    (:mod:`backend.web.core.setup_trust`, kind ``script``): it is code from
    the repository, and a pulled or fork-PR checkout can change it. Until
    then it is skipped (provisioning goes on) and the request waits in the
    person's To-do; approving runs it in the workspaces that waited."""
    script = directory / "auto_fix_precommit_hook.py"
    if not script.is_file():
        return
    try:
        from backend.web.core import setup_trust as _trust

        text = _trust.pinned_text(
            _trust.script_text(str(directory)), session_name, str(directory)
        )
        waiting = text and _trust.gate(
            _trust.KIND_SCRIPT,
            text,
            str(directory),
            title=session_name,
            wt_path=str(directory),
        )
    except Exception as err:  # noqa: BLE001 — unsure = don't run it
        _logger.warning("provision: couldn't check %s's approval (%s)", script, err)
        return
    if waiting:
        _logger.warning(
            "provision: %s is new or changed and waits for your approval; not run",
            script,
        )
        return
    run_precommit_script(directory)


def run_precommit_script(directory: Path) -> None:
    """Run an (approved) ``auto_fix_precommit_hook.py`` in ``directory``."""
    script = Path(directory) / "auto_fix_precommit_hook.py"
    if not script.is_file():
        return
    # `uv run` may resolve/install an environment on first use — be generous.
    cp = _run("uv", "run", "python", script.name, cwd=str(directory), timeout=900)
    if cp.returncode != 0:
        _logger.warning(
            "provision: auto_fix_precommit_hook.py failed (continuing): %s",
            (cp.stdout or b"").decode("utf-8", "replace").strip()[-300:],
        )


# ---------------------------------------------------------------------------
# Prompt launcher
#
# Every CLI-specific spelling in the generated script comes from the launching
# provider's LauncherSpec, via the shared backend.providers.launch_script
# vocabulary — the same helpers the standalone tmux launcher uses, so the two
# ingestion paths cannot disagree about how a CLI is started. The private
# aliases below keep this module's long-standing internal names.
# ---------------------------------------------------------------------------
_apply_binary_override = launch_script.apply_binary_override
_launcher_spec_for = launch_script.spec_for
_launch_program = launch_script.launch_program
_SEED_FN = launch_script.SEED_FN


def write_launcher(
    directory: str | Path,
    prompt: str,
    program: str = "claude",
    skip_permissions: bool = True,
    cache_env: Optional[dict] = None,
    launch_args=(),
    spec: Optional[LauncherSpec] = None,
) -> str:
    """Write the session launch script and return its absolute path.

    The script is what the tmux session runs (passed as a single argv element).
    It does two important things inside a ``bash -ilc`` login shell:

      1. ``export <KEY>=<value>`` for every cache env var (``cache_env``,
         defaulting to ``TESTMON_ENV=shared``) — this is the *authoritative*
         way a warm cache seed is kept valid. Every ``git commit`` the agent
         runs in this session inherits the exports, so e.g. the pre-commit
         ``pytest --testmon`` sees a stable env key regardless of where the
         active hook lives. This works even when the repo's hook framework sets
         ``core.hooksPath`` (which makes editing ``<gitdir>/hooks/pre-commit``
         directly ineffective) and without touching any tracked file.
      2. launch ``<program>``, seeded with ``prompt`` when one is given.

    With a prompt, the prompt is stored at ``.mindflock_prompt.md`` (so it
    survives restarts) and ``program`` is run with it; a trailing ``exec bash
    -i`` keeps the pane usable after the agent exits — the exported env carries
    across the ``exec``. Without a prompt (warm workspace), it just execs
    ``program``.

    Provider-neutral. Every CLI-specific spelling in the generated script — the
    skip-permissions flag, how the seed prompt is passed, the resume flag, which
    exit codes count as a deliberate quit — comes from the
    :class:`~backend.providers.base.LauncherSpec` of whichever provider claims
    ``program`` (``spec`` overrides the lookup; used by tests). This is what
    lets an *ingested* session run codex/aider/goose: the script used to hardcode
    Claude Code's four spellings, so a provisioned session on any other CLI was
    started with flags that CLI rejects. For ``program="claude"`` the spec
    reproduces those spellings exactly, so the bytes are unchanged.

    Reboot-safe resume. The launcher distinguishes the *first* launch (where the
    ticket prompt should be seeded into a brand-new conversation) from every
    *re*-launch (where the prior conversation should be resumed instead). When
    WSL crashes the tmux server dies; on reboot ``backend.web._ensure_agent_session``
    re-runs this very script from scratch, and without this guard the ``first``
    branch would re-type the ticket prompt into a fresh conversation. A
    ``.mindflock_started`` marker (created on the first run) flips later runs to
    the ``--continue`` resume path.

    Exit handling. The in-session loop inspects the agent's exit code: a clean
    quit (0 / 130 = Ctrl-C) is treated as deliberate and drops to a shell rather
    than re-running the ticket; any other (crash / kill) resumes after a short
    pause — except a SIGKILL (137, the OOM killer), which ends the script with
    that code so the server relaunches it once memory recovers.

    Before anything else the script raises its own ``oom_score_adj``
    (:data:`backend.providers.launch_script.OOM_SCORE_ADJ`), so under memory
    pressure the kernel kills the agent's tree, not the server.
    """
    # Absolute: the launcher's own path and its `cd` must work from tmux's
    # server cwd (not ours), so a relative worktree path would make the script
    # unfindable and the session exit immediately.
    directory = Path(os.path.abspath(directory))
    # A link or folder a tree committed under one of MindFlock's scratch
    # names goes first (the script's `: > .mindflock_started` would write
    # through a link).
    _scratch.clear(directory)
    # A tree nobody here vouched for gets its launcher, seed prompt and
    # first-launch marker OUTSIDE it (tree_guard.launch_home): nothing the
    # tree commits or a later pull brings can stand in for them. The
    # person's own tree keeps them in it, byte for byte as before.
    home = launch_home(str(directory))
    keep = Path(home) if home else directory
    _carry_started(directory, home)
    if home:
        prompt_ref = _sh_quote(launch_script.shell_path(keep / PROMPT_BASENAME))
        marker_ref = _sh_quote(launch_script.shell_path(keep / STARTED_MARKER))
    else:
        prompt_ref, marker_ref = PROMPT_BASENAME, STARTED_MARKER
    program = program or "claude"
    # Which CLI's flags this script speaks. Resolved from ``program`` so an
    # ingested ticket on codex/aider/goose is launched the way that CLI expects;
    # for claude the spec IS the vocabulary this function used to hardcode, so
    # the generated bytes are unchanged.
    spec = spec if spec is not None else _launcher_spec_for(program)
    # The CLI's own skip-all-prompts flag, when the workspace asked for one and
    # the CLI has one at all. Claude's --dangerously-skip-permissions also
    # suppresses its per-folder "Do you trust the files in this folder?" gate,
    # which would otherwise prompt on every freshly-created worktree path.
    flag = (
        f" {spec.skip_perms_flag}"
        if (skip_permissions and spec.skip_perms_flag)
        else ""
    )

    # The seed prompt always lands on disk (so it survives restarts and stays
    # readable when a seed attempt fails). HOW it reaches the agent depends on
    # the CLI: as a launch argument when it accepts one, otherwise typed into
    # the pane once its TUI has drawn.
    seed = ""
    seed_by_keys = False
    if prompt:
        # newline="": the bytes as given on every OS (Windows' text mode would
        # turn each \n into \r\n, and `$(cat …)` hands the CLI those \r).
        _scratch.write(keep / PROMPT_BASENAME, prompt)
        if spec.prompt_arg:
            seed = " " + spec.prompt_arg.format(prompt=f'"$(cat {prompt_ref})"')
        else:
            seed_by_keys = True

    # Local-model routing (Ollama / LM Studio / any OpenAI-compatible server):
    # its env joins the exports below and its flags ride on the launch program,
    # so every relaunch in the resume chain also stays on the local server.
    # Empty when the feature is off, leaving the script unchanged.
    local_env, local_args = launch_script.local_overlay(program)

    # Cache env exports (default: the shared testmon key when no cache config
    # is in play), plus any local-model env.
    if cache_env is None:
        cache_env = {"TESTMON_ENV": TESTMON_ENV_NAME}
    exports = "".join(
        "export {}={}\n".format(k, _sh_quote(str(v)))
        for k, v in sorted({**cache_env, **local_env}.items())
    )

    # The real executable: the provider's own entry command when it has one, else
    # ``program`` with a user binary-path override (settings/env) swapped in.
    # With neither, this leaves ``program`` untouched, so the generated script is
    # byte-identical to the pre-override behaviour.
    # skip_permissions rides along so a CLI whose skip-all-prompts switch is
    # an env var (LauncherSpec.skip_perms_env) gets it here too; without one
    # the program is byte-identical.
    all_args = tuple(local_args) + tuple(launch_args or ())

    def _prog(with_prompt: bool) -> str:
        word = _launch_program(
            program, spec, skip_permissions=skip_permissions, with_prompt=with_prompt
        )
        if all_args:
            import shlex

            word = "%s %s" % (word, " ".join(shlex.quote(str(a)) for a in all_args))
        return f"{word}{flag}"

    prog = _prog(False)
    # A launch that carries the prompt may start with a subcommand ahead of
    # every flag (spec.prompt_subcommand: hermes `chat`); resumes never do.
    first = f"{_prog(True) if seed else prog}{seed}"
    seed_fn = ""
    if seed_by_keys:
        # `seeder & cli` backgrounds the seeder and runs the CLI in the
        # foreground, so `$?` below is still the CLI's exit code.
        seed_fn = launch_script.seed_by_keys_function(
            str(keep / PROMPT_BASENAME) if home else PROMPT_BASENAME,
            ready_pattern=getattr(spec, "ready_pattern", ""),
        )
        first = f"{_SEED_FN} & {prog}"
    resume = _resume_chain(prog, spec)
    # Exit codes that mean "the human quit on purpose" -> drop to a shell rather
    # than relaunch. The provider owns the policy (claude/most CLIs: 0 exit,
    # 130 Ctrl-C).
    natural = "|".join(str(int(c)) for c in (spec.natural_codes or (0, 130)))
    # SIGKILL (137 — the OOM killer) ends the launcher with that code instead
    # of resuming here: relaunching straight back into the memory squeeze that
    # killed it is how a box OOMs in a loop. The pane closes, the launch
    # wrapper records 137, and the server's auto-revive brings the agent back
    # once memory has recovered, rate-limited, with a "continue" queued
    # (backend.web.core.revive).
    killed = launch_script.KILLED_EXIT_CODE

    # First launch (no marker) seeds the prompt into a fresh conversation.
    # A relaunch from scratch (marker present, e.g. a reboot after the tmux
    # server died = unnatural) resumes instead of re-typing the ticket; if the
    # resume fails twice it starts PLAIN — never re-seeded (see _resume_chain).
    #
    # SIGKILL (137) -> exit with it (see ``killed`` above), checked straight
    # after the launch while ``$?`` is still the CLI's.
    #
    # In-session loop: after the agent exits, inspect its code. Clean quit
    # (0 = exit, 130 = Ctrl-C) is deliberate -> drop to a shell. Anything else
    # (crash / kill) -> resume after a 3s pause (Ctrl-C during the pause escapes
    # to a shell). NOTE: ``cs_code=$?`` reads the status of the loop condition
    # (``true``, so 0) rather than the CLI's, so as written the loop always
    # breaks to the shell — pinned as-is by the goldens.
    inner = (
        f"{exports}"
        f"{seed_fn}"
        f"if [ -f {marker_ref} ]; then\n"
        f"  {resume}\n"
        "else\n"
        f"  : > {marker_ref}\n"
        f"  {first}\n"
        "fi\n"
        f"if [ $? -eq {killed} ]; then exit {killed}; fi\n"
        "while true; do\n"
        "  cs_code=$?\n"
        f'  case "$cs_code" in {natural}) break;; esac\n'
        '  echo "[agent died (code $cs_code) — resuming in 3s; press Ctrl-C for a shell]"\n'
        "  sleep 3 || break\n"
        f"  {resume}\n"
        "done\n"
        "exec bash -i\n"
    )

    launch = keep / LAUNCHER_BASENAME
    # bash -ilc: login+interactive so PATH/aliases are present. The OOM score
    # is raised before the exec, so the login shell, the CLI and everything the
    # agent runs inherit it (launch_script.OOM_SCORE_ADJ).
    oom = launch_script.oom_score_line()
    script = (
        "#!/usr/bin/env bash\n"
        "cd "
        + _sh_quote(launch_script.shell_path(directory))
        + "\n"
        + (oom + "\n" if oom else "")
        + "exec bash -ilc "
        + _sh_quote(inner)
        + "\n"
    )
    # LF-only on every OS — the script is bash's to read. Never through a
    # link a tree committed under this name (backend.session.scratch).
    _scratch.write(launch, script, 0o755)
    # The path doubles as the session's launch command (``sh -c <path>``). On
    # native Windows that shell is Git Bash, where an unquoted ``C:\x\y``
    # loses its backslashes; ``C:/x/y`` is the same file to Python and to
    # bash, which runs it by its shebang (docs/windows.md).
    return launch_script.shell_path(launch)


def _carry_started(directory: Path, home: str) -> None:
    """The first-launch marker follows the launcher when its place changes (a
    review from before marks were kept is marked at the upgrade; the person
    then says the folder is theirs), so the conversation is resumed instead of
    started again. Never a marker the tree itself commits. Best-effort."""
    from backend.providers import tree_guard as _tg

    try:
        inside = directory / STARTED_MARKER
        kept = Path(_tg.launch_path(str(directory))) / STARTED_MARKER
        old, new = (inside, kept) if home else (kept, inside)
        if new.exists() or old.is_symlink() or not old.is_file():
            return
        if home:
            cp = _run("git", "ls-files", "--", STARTED_MARKER, cwd=str(directory))
            if cp.returncode != 0 or (cp.stdout or b"").strip():
                return
        _scratch.write(new, "")
        old.unlink()
    except Exception as err:  # noqa: BLE001 — worst case: a fresh conversation
        _logger.debug("launcher: first-launch marker not carried (%s)", err)


def launch_home(directory: str) -> str:
    """The folder outside ``directory`` that holds its launcher, seed prompt
    and first-launch marker when ``directory`` holds code nobody here
    vouched for (``tree_guard.launch_home``), or "" (they live in it).
    Raises when such a folder's home can't be made: the launch then fails
    (``instance._refuse_unguarded``), it never falls back into the tree."""
    from backend.providers import tree_guard as _tg

    return _tg.launch_home(str(directory))


def launcher_path(directory: str) -> str:
    """Where ``directory``'s launcher is: outside it for a tree nobody
    vouched for (:func:`launch_home`), else ``<directory>/.mindflock_launch.sh``.
    A relaunch reads it from here, never from the tree of such a folder."""
    return os.path.join(launch_home(directory) or str(directory), LAUNCHER_BASENAME)


def prompt_path(directory: str) -> str:
    """Where ``directory``'s seed prompt is (see :func:`launcher_path`)."""
    return os.path.join(launch_home(directory) or str(directory), PROMPT_BASENAME)


def started_path(directory: str) -> str:
    """Where ``directory``'s first-launch marker is (see :func:`launcher_path`)."""
    return os.path.join(launch_home(directory) or str(directory), STARTED_MARKER)


def _resume_chain(prog: str, spec: LauncherSpec) -> str:
    """The launcher's resume command: the CLI's own resume flag, one retry after
    a pause, then a PLAIN unseeded launch. The ticket prompt is deliberately NOT
    the fallback: a non-zero exit can't distinguish "nothing to continue" from a
    transient failure (network not up right after boot),
    and re-seeding while the conversation still exists silently restarts the
    whole ticket in a fresh thread — this mass-restarted tasks on 2026-07-09.
    The prompt survives at ``.mindflock_prompt.md`` for manual re-driving.

    Two provider shapes short-circuit the chain. A CLI with no resume flag at all
    (``cline``) can only relaunch fresh. A CLI whose resume flag is harmless with
    nothing to resume (``aider --restore-chat-history`` just starts empty) needs
    no retry/fallback, so it gets the bare resume — a chain there would only add
    two ways to mis-read a real failure.
    """
    if not spec.resume_flag:
        return prog
    resume = f"{prog} {spec.resume_flag}"
    if not spec.resume_fallback:
        return resume
    # Double quotes on the echo: the whole inner script is single-quote-wrapped
    # into `bash -ilc`, so single quotes here would turn into `'"'"'` soup.
    # Neither fallback runs after a SIGKILL (launch_script.unless_killed): an
    # OOM-killed CLI is not a resume that failed.
    retry = launch_script.unless_killed(f"sleep 3; {resume}")
    fresh = (
        'echo "[mindflock] resume failed twice; starting a fresh session'
        " WITHOUT re-sending the ticket prompt (kept in "
        f'{PROMPT_BASENAME})"; {prog}'
    )
    if spec.start_check:
        # Not when the resume failed for a reason outside the task (a file
        # the CLI needs on a drive that is not answering): a fresh session
        # fails the same way and takes the conversation's place.
        fresh = launch_script.unless_start_failed(fresh)
    fresh = launch_script.unless_killed(fresh)
    return f"{resume} || {retry} || {fresh}"


def _sh_quote(s: str) -> str:
    import shlex

    return shlex.quote(s)


# ---------------------------------------------------------------------------
# Worktree strategies (duck-type GitWorktree)
# ---------------------------------------------------------------------------
class ProvisionedWorktree(GitWorktree):
    """Worktree-strategy provisioned workspace: a git worktree off the base clone.

    Inherits the full ``GitWorktree`` lifecycle; only :meth:`Setup` is extended
    to run provisioning after the worktree is created. Because Resume calls
    Setup again (the worktree is removed on Pause), the workspace is correctly
    re-provisioned on resume.
    """

    def __init__(
        self,
        *,
        settings: Optional[ProvisionSettings],
        base_branch: str = "",
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._provision_settings = settings
        self._base_branch = base_branch

    def Setup(self) -> None:  # noqa: N802 - mirror Go-cased API
        super().Setup()
        # setup_from_existing_branch (taken when the deterministic branch
        # already exists in the base repo) leaves baseCommitSHA empty,
        # which makes the Diff view run `git diff ''` and error. Backfill the
        # fork point so Diff has a valid comparison base.
        if not self.baseCommitSHA:
            base_branch = _session_base_branch(
                self.worktreePath,
                self.branchName,
                self._provision_settings,
                getattr(self, "_base_branch", ""),
            )
            self.baseCommitSHA = _resolve_base_sha(self.worktreePath, base_branch)
        if self._provision_settings is not None:
            provision_workspace(
                self.worktreePath,
                self.branchName,
                self._provision_settings,
                session_name=self.sessionName,
            )
        else:
            _logger.warning(
                "provision: settings unavailable; skipping re-provision of %s",
                self.worktreePath,
            )


def _hold_clone(path: str, why: str, kind: str) -> str:
    """Move a session's clone whole into MindFlock's holding folder → ""
    when it moved or nothing is there, else why it stays (never deleted:
    ``core/holding.py``)."""
    if not os.path.lexists(path):
        return ""
    from backend.web.core import holding

    _rec, err = holding.put(path, why, kind=kind)
    return err


class ProvisionedCloneWorktree(GitWorktree):
    """Clone-strategy provisioned workspace: a full standalone ``git clone`` per
    session.

    Git-level operations (diff, commit, push, dirty-check) work natively
    because ``repoPath == worktreePath ==`` the clone. The clone is preserved
    across Pause (``Remove`` is a no-op) and only removed on Kill
    (``Cleanup``).
    """

    def __init__(
        self,
        *,
        settings: Optional[ProvisionSettings],
        base_branch: str = "",
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self._provision_settings = settings
        self._base_branch = base_branch

    def Setup(self) -> None:  # noqa: N802
        d = Path(self.worktreePath)
        if (d / ".git").exists():
            # Idempotent: clone already present (e.g. resume) — ensure the
            # branch is checked out, then re-provision (cheap/incremental).
            # Heal the remote too: a clone-strategy workspace survives pause
            # (Remove is a no-op), so one created before origin was split from
            # the clone source would otherwise keep pushing into the user's own
            # checkout forever — the worktree strategy heals on refresh, and
            # this is the matching path.
            if self._provision_settings is not None:
                point_origin_at_forge(d, self._provision_settings)
            nh = self._no_tree_hooks(str(d))
            on = _run("git", "-C", str(d), "symbolic-ref", "-q", "HEAD")
            here = on.stdout.decode("utf-8", "replace").strip()
            if here != "refs/heads/" + self.branchName:
                # A checkout of another branch overwrites an ignored file in
                # its way and leaves a detached commit: kept first (judge 12).
                from backend.web.core import holding

                # Its branch's tip first (judge 13): whatever runs next, no
                # commit of the session's own branch is left on no ref.
                _tip, why = holding.pin_tip(
                    str(d), self.branchName, "resume", self.sessionName
                )
                if why:
                    raise ProvisionError(
                        "the tip of %s couldn't be kept before it is checked "
                        "out (%s): %s was left as it is" % (self.branchName, why, d)
                    )
                if holding.needs_keep(str(d), "", "", [self.branchName]):
                    _ref, why = holding.keep_worktree(
                        str(d), "resume", self.sessionName, [self.branchName]
                    )
                    if why and holding.CLONE_REFUSAL in why:
                        raise ProvisionError(why)
                    if why:
                        raise ProvisionError(
                            "what %s holds couldn't be kept before its branch "
                            "is checked out (%s): it was left as it is" % (d, why)
                        )
            cp = _run("git", *nh, "-C", str(d), "checkout", self.branchName)
            if cp.returncode != 0:
                # ``-B`` resets the branch to HEAD: only when that leaves no
                # commit of the branch's own behind (judge 13); otherwise the
                # resume refuses and the checkout stays exactly as it was.
                from backend.web.core import holding

                why = holding.may_move_branch(str(d), self.branchName)
                if why:
                    raise ProvisionError(
                        "%s couldn't be checked out in %s and %s: MindFlock "
                        "left the branch and the checkout as they are"
                        % (self.branchName, d, why)
                    )
                holding.move_branch(
                    str(d),
                    self.branchName,
                    "HEAD",
                    "resume %s on its own branch" % self.sessionName,
                    how="checkout",
                    label="resume",
                    title=self.sessionName,
                    git_args=nh,
                )
        else:
            if self._provision_settings is None:
                raise ProvisionError(
                    "provisioning config unavailable; cannot re-clone " + str(d)
                )
            self._clone_and_branch(d)
        # Ensure a diff base — the adoption path (existing dir checked out) and
        # reloads leave baseCommitSHA empty, which would make Diff run `git diff
        # ''` and error.
        if not self.baseCommitSHA:
            base_branch = _session_base_branch(
                str(d),
                self.branchName,
                self._provision_settings,
                getattr(self, "_base_branch", ""),
            )
            self.baseCommitSHA = _resolve_base_sha(str(d), base_branch)
        if self._provision_settings is not None:
            provision_workspace(
                str(d),
                self.branchName,
                self._provision_settings,
                session_name=self.sessionName,
            )
        else:
            _logger.warning(
                "provision: settings unavailable; skipping re-provision of %s", d
            )

    def _clone_and_branch(self, d: Path) -> None:
        d.parent.mkdir(parents=True, exist_ok=True)
        # Clone into a sibling temp dir first to avoid races with background
        # processes recreating `d` mid-clone (mirrors the pipeline's clone-tmp
        # dance).
        tmp = d.with_name(d.name + ".clone-tmp")
        from backend.web.core import removals

        if os.path.lexists(tmp):
            # Left by an earlier attempt, or made there since: not proven
            # ours, so it is moved to the holding folder, never deleted.
            why = removals.remove(
                str(tmp), "what was at a new clone's temp path", kind="clone_failed"
            )
            if why:
                raise RuntimeError("a folder is at {}: {}".format(tmp, why))
        settings = self._provision_settings
        # Try to fork from base_branch (aligns with any cache seed); fall back
        # to a plain shallow clone of the default branch.
        cp = _run(
            "git",
            "clone",
            "--depth=1",
            "--branch",
            settings.base_branch,
            settings.repo_url,
            str(tmp),
            timeout=_NET_TIMEOUT,
        )
        if cp.returncode != 0:
            cp = _run(
                "git",
                "clone",
                "--depth=1",
                settings.repo_url,
                str(tmp),
                check=True,
                timeout=_NET_TIMEOUT,
            )
        # The clone this call just made, as git left it: deleted in place
        # below only while nothing has touched it since.
        fresh = removals.made(str(tmp))
        if os.path.lexists(d):
            # A folder already at the session's path (an old clone) is moved
            # to MindFlock's holding folder whole, never deleted.
            why = _hold_clone(str(d), "a new session needed its path", "launch")
            if why:
                removals.remove(
                    str(tmp),
                    "its own fresh clone, not used",
                    proof=fresh,
                    kind="clone_failed",
                )
                raise RuntimeError("a folder is at {}: {}".format(d, why))
        tmp.rename(d)
        # Same split as the worktree strategy: clone from wherever is fastest,
        # then push to the forge.
        point_origin_at_forge(d, settings)
        # Record the base commit so the diff view has a comparison point.
        head = _run("git", "-C", str(d), "rev-parse", "HEAD")
        if head.returncode == 0:
            self.baseCommitSHA = head.stdout.decode("utf-8", "replace").strip()
        _run(
            "git",
            *self._no_tree_hooks(str(d)),
            "-C",
            str(d),
            "checkout",
            "-B",
            self.branchName,
        )

    def _no_tree_hooks(self, d: str) -> tuple:
        """Hooks off for a checkout in a tree nobody here vouched for (see
        :func:`backend.session.git.worktree_git._no_tree_hooks`)."""
        from backend.session.git.worktree_git import _no_tree_hooks

        return _no_tree_hooks(self, d, ("checkout",))

    def Remove(self) -> None:  # noqa: N802
        # Keep the clone on disk across Pause (there is no shared repo to detach
        # from; the branch lives inside this clone).
        return None

    def Prune(self) -> None:  # noqa: N802
        return None

    def IsBranchCheckedOut(self) -> bool:  # noqa: N802
        # The clone is always "on" its branch; Resume's guard does not apply.
        return False

    def Cleanup(self) -> None:  # noqa: N802
        # The clone (its branch and every commit live in it) is moved whole
        # into the holding folder, never deleted; when it can't be moved it
        # stays and Kill says why.
        why = _hold_clone(self.worktreePath, "its session was deleted", "deleted")
        if why:
            raise RuntimeError("its folder {} stays: {}".format(self.worktreePath, why))

    def keeps_dir_across_pause(self) -> bool:
        # Signals Instance.Pause not to rmtree this directory (even in the
        # orphan fast-path): the branch + committed work live in this clone.
        return True


def build_provisioned_worktree(
    strategy: str,
    branch_name: str,
    session_name: str,
    settings: ProvisionSettings,
    workspace_path: Optional[str] = None,
    base_branch: str = "",
) -> GitWorktree:
    """Construct the right provisioned worktree for ``strategy``
    (``'worktree'``|``'clone'``).

    Returns a ``GitWorktree``-compatible object with ``repoPath`` / ``branchName``
    / ``worktreePath`` populated and ready for ``Setup()``.

    ``workspace_path`` adopts an already-provisioned directory with
    ``branch_name`` already checked out (e.g. a PR workspace created by
    ``PRProvisioner``). The branch is used verbatim (not sanitized — it is a real
    existing ref) and treated clone-style: a standalone repo with an idempotent
    Setup that just re-checks-out the branch and re-provisions.

    Worktree strategy: a branch that already exists in the base clone under
    exactly this spelling is used verbatim too. A PR review fetches the PR head
    into the base clone as a local branch named after the PR's ``head_ref``
    (``pr_provisioner.prepare_pr_worktree``), and ``Feature/X`` sanitized to
    ``feature/x`` would be a different, nonexistent branch. A NEW branch is
    still sanitized.

    ``base_branch`` overrides the branch the workspace's diff base is resolved
    against (``""`` = the branch's recorded base, then ``settings.base_branch``).
    """
    if workspace_path is not None:
        return ProvisionedCloneWorktree(
            settings=settings,
            repoPath=workspace_path,
            worktreePath=workspace_path,
            sessionName=session_name,
            branchName=branch_name,
            base_branch=base_branch,
        )

    if strategy == "clone":
        branch_name = sanitize_branch_name(branch_name) or branch_name
        worktree_path = str(settings.workspace_dir / branch_name.replace("/", "-"))
        return ProvisionedCloneWorktree(
            settings=settings,
            repoPath=worktree_path,
            worktreePath=worktree_path,
            sessionName=session_name,
            branchName=branch_name,
            base_branch=base_branch,
        )

    # Default: worktree strategy off the canonical base clone.
    base_repo = ensure_base_repo(settings)
    if not local_branch_exists(base_repo, branch_name):
        branch_name = sanitize_branch_name(branch_name) or branch_name
    # Worktree-strategy branch names are deterministic and the base repo is
    # shared, so a second live session on the same branch would otherwise fail
    # deep in `git worktree add` with an opaque error. Surface it clearly up
    # front.
    _check_branch_not_checked_out(base_repo, branch_name)
    resolved_repo, worktree_path = resolve_worktree_paths(base_repo, branch_name)
    return ProvisionedWorktree(
        settings=settings,
        repoPath=resolved_repo,
        worktreePath=worktree_path,
        sessionName=session_name,
        branchName=branch_name,
        base_branch=base_branch,
    )
