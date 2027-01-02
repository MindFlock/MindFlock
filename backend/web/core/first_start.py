"""The first start: what a new install still needs before one sentence typed
into Home becomes a session in the person's own repository (docs/web-api.md
"First start"; the page draws it as ONE line in Home's empty state,
``frontend/src/components/firstrun/StartLine.tsx``).

Three facts, worst first, so the line never asks two things at once:

* ``agent`` — the coding agent sessions run: ``ready``, ``sign_in`` (installed,
  no sign-in found) or ``missing`` (with the one command that installs it).
  The default agent when it is here, else the first one that is installed and
  signed in, else the first installed, else the default (Claude Code).
* ``project`` — where a sentence typed into Home starts its session: the
  folder kept as ``general.last_repo_path``, else the git repo on this
  computer changed most recently (``project_pick.with_activity``). ``kept``
  says whether Home's router knows it yet; recording it (:func:`keep`) is what
  makes Dispatch start the first session THERE instead of in the general
  folder (``work_place.likely_project``: "your only project"). ``commits:
  false`` marks a repo with no commits yet: the agent's own copy would be
  empty, so the line offers to save what is there as the first commit. A
  folder picked that is not a git project yet is made one (``git init``,
  nothing committed), so it reaches that same offer: the person says yes
  before anything is saved.
* ``due`` — whether there is a first start at all: never once anything was
  started (``server._is_onboarded``), so someone updating from 0.24 and every
  returning person never see it.

Blocking (git and PATH probes): routes call it off the event loop.
"""

from __future__ import annotations

import os
import subprocess
import sys
from typing import List, Optional

#: Where a scratch project goes when no repository was found: ``~/<name>``,
#: ``~/<name>-2``… (the first free one).
SCRATCH_NAME = "my-project"

#: How many untracked files the "first commit" offer names at most.
FILE_COUNT_CAP = 9999

_GIT_TIMEOUT = 30


class FirstStartError(Exception):
    """A refused request, with its HTTP status and the words the line shows."""

    def __init__(self, msg: str, status: int = 400) -> None:
        super().__init__(msg)
        self.status = status


def _server():
    from backend.web import server

    return server


# --------------------------------------------------------------------------- #
# agent
# --------------------------------------------------------------------------- #
def install_command(name: str) -> str:
    """The one command that installs agent ``name`` on this computer (its
    provider's own installer; the Windows one there), ``""`` when it names
    none."""
    try:
        from backend import doctor, providers

        p = providers.get(name)
        if p is None:
            return ""
        if sys.platform == "win32":
            return doctor._windows_agent_install(name, p)
        return str(p.install_hint() or "")
    except Exception:  # noqa: BLE001 — no installer is a fact, not a failure
        return ""


def agent_label(name: str) -> str:
    try:
        from backend.web.addons.connections import agent_product_name

        return agent_product_name(name)
    except Exception:  # noqa: BLE001
        return name


def pick_agent(logins: List[dict], default: str) -> Optional[dict]:
    """The agent the first session runs, from ``setup_steps.provider_logins``
    rows: the default when it is installed, else the first installed and
    signed-in agent, else the first installed one, else the default row (to
    install), else Claude Code's. Pure."""
    rows = [r for r in logins if isinstance(r, dict) and r.get("name")]
    by = {r["name"]: r for r in rows}
    d = by.get(default)
    if d and d.get("installed"):
        return d
    for r in rows:
        if r.get("installed") and r.get("logged_in") is True:
            return r
    for r in rows:
        if r.get("installed"):
            return r
    return d or by.get("claude") or (rows[0] if rows else None)


def agent_fact(row: Optional[dict]) -> dict:
    """``{name, label, state, install}`` for the picked agent row. ``state``:
    ``ready`` (signed in, or the CLI keeps no sign-in we can see),
    ``sign_in`` (installed, its credential files absent), ``missing``."""
    if not row:
        return {"name": "", "label": "", "state": "missing", "install": ""}
    name = str(row["name"])
    if not row.get("installed"):
        state = "missing"
    elif row.get("logged_in") is False:
        state = "sign_in"
    else:
        state = "ready"
    return {
        "name": name,
        "label": agent_label(name),
        "state": state,
        "install": install_command(name) if state == "missing" else "",
    }


def agent() -> dict:
    """The agent fact for this computer. Never raises."""
    try:
        from backend import doctor
        from backend.web.core import setup_steps

        return agent_fact(
            pick_agent(setup_steps.provider_logins(), doctor._default_provider_name())
        )
    except Exception:  # noqa: BLE001
        return agent_fact(None)


# --------------------------------------------------------------------------- #
# project
# --------------------------------------------------------------------------- #
def _git(
    path: str, *args: str, ident: Optional[List[str]] = None
) -> subprocess.CompletedProcess:
    from backend import gitutil as _gitutil

    # The pinned git settings, as every git MindFlock runs (gitutil.SAFE_CONFIG).
    return subprocess.run(
        _gitutil.pin_argv(["git", "-C", path, *(ident or []), *args]),
        capture_output=True,
        text=True,
        timeout=_GIT_TIMEOUT,
        env=_gitutil.safe_env(),
    )


def untracked_count(path: str) -> int:
    """Files ``git add -A`` would take in ``path`` (ignored ones never)."""
    try:
        r = _git(path, "status", "--porcelain", "--untracked-files=all")
    except Exception:  # noqa: BLE001
        return 0
    if r.returncode != 0:
        return 0
    return min(FILE_COUNT_CAP, sum(1 for line in r.stdout.splitlines() if line.strip()))


def shown(path: str, home: Optional[str] = None) -> str:
    """``path`` as the person reads it: under the home folder, ``~/…``
    (``/home/ann2`` is not under ``/home/ann``); elsewhere, as it is."""
    home = (home if home is not None else os.path.expanduser("~")).rstrip(os.sep)
    if home and path == home:
        return "~"
    if home and path.startswith(home + os.sep):
        return "~" + path[len(home) :]
    return path


def project_fact(path: str, kept: bool) -> dict:
    """``{path, shown, name, kept, commits, files}`` for one git folder
    (``shown``: :func:`shown`, where the start line says it is)."""
    from backend.web.core import git_ops

    has = git_ops._git_has_commits(path)
    return {
        "path": path,
        "shown": shown(path),
        "name": os.path.basename(path.rstrip(os.sep)) or path,
        "kept": kept,
        "commits": has,
        "files": 0 if has else untracked_count(path),
    }


def kept_path() -> str:
    """``general.last_repo_path`` when it is still a git folder, else ``""``."""
    from backend.config import settings as _settings
    from backend.web.core import git_ops

    try:
        p = str(_settings.load_settings().general.last_repo_path or "")
    except Exception:  # noqa: BLE001
        return ""
    return p if p and os.path.isdir(p) and git_ops._is_git_repo(p) else ""


def found_path() -> str:
    """The git repo on this computer changed most recently, ``""`` when there
    is none (the depth-1 sweep of ``~`` and ``~/code``-like folders the
    project picker uses)."""
    try:
        from backend.web.core import project_pick
        from backend.web.core.repo_picker import suggest_repos

        found = suggest_repos(recent_paths=[], cwd=os.getcwd())
        for entry in project_pick.with_activity(found):
            if entry.get("is_git") and entry.get("path"):
                return str(entry["path"])
    except Exception:  # noqa: BLE001 — no list: the line offers a scratch one
        return ""
    return ""


def project() -> Optional[dict]:
    """The project fact, or None when no git repository was found."""
    kept = kept_path()
    if kept:
        return project_fact(kept, True)
    found = found_path()
    return project_fact(found, False) if found else None


# --------------------------------------------------------------------------- #
# the whole answer, and the three changes the line can ask for
# --------------------------------------------------------------------------- #
def due() -> bool:
    """Whether this install has a first start at all."""
    try:
        return not _server()._is_onboarded()
    except Exception:  # noqa: BLE001 — unsure: never show it to a veteran
        return False


def facts() -> dict:
    """``GET /api/first-start``: ``{due, agent, project, git}``. A veteran
    gets ``{due: false}`` alone (nothing is probed for them)."""
    if not due():
        return {"due": False}
    from backend.web.core import git_ops

    return {
        "due": True,
        "agent": agent(),
        "project": project(),
        "git": git_ops.git_available(),
    }


def _keep(path: str) -> None:
    from backend.config import settings as _settings

    _settings.update_settings(general={"last_repo_path": path})


#: How many entries of a folder :func:`_too_wide` looks through for a git
#: project inside it.
_LOOK_INSIDE = 500


def _too_wide(path: str, home: Optional[str] = None) -> str:
    """Why ``path`` can't become a project: the home folder itself, a folder
    above it or the top of the disk, or a folder that holds git projects
    (``~/code``) would make one project of everything in it ("" = it can).
    The folder picker opens on the home folder, and Choose another on the
    project's parent, so each is one Enter away."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    if path == home:
        return "That's your whole home folder. Pick the project's own folder inside it."
    if path == os.path.dirname(path) or home.startswith(path.rstrip(os.sep) + os.sep):
        return (
            "That folder holds your whole home folder. Pick the project's own folder."
        )
    try:
        with os.scandir(path) as it:
            for n, ent in enumerate(it):
                if n >= _LOOK_INSIDE:
                    break
                if ent.is_dir(follow_symlinks=False) and os.path.exists(
                    os.path.join(ent.path, ".git")
                ):
                    return (
                        "That folder holds other projects (%s). Pick the project's own folder."
                        % ent.name
                    )
    except OSError:
        pass
    return ""


def keep(path: str) -> dict:
    """Record ``path`` as where Home starts the first session. A folder that
    is not a git project yet is made one (``git init``, nothing committed):
    the line then offers to save its files as the first commit, so nothing
    is saved before the person says so. Answers :func:`facts`, with
    ``made_git`` when it ran ``git init``."""
    from backend.web.core import git_ops

    p = os.path.realpath(os.path.expanduser(str(path or "").strip()))
    if not path or not os.path.isdir(p):
        raise FirstStartError("That folder isn't there.")
    if not git_ops.git_available():
        raise FirstStartError(
            "Git isn't installed, so MindFlock can't give the agent its own copy.", 409
        )
    made = False
    if not git_ops._is_git_repo(p):
        why = _too_wide(p)
        if why:
            raise FirstStartError(why)
        r = _git(p, "init", "-q")
        if r.returncode != 0:
            raise FirstStartError(
                "Couldn't make that folder a git project: "
                + (r.stderr or r.stdout).strip(),
                500,
            )
        made = True
    _keep(p)
    out = facts()
    if made:
        out["made_git"] = True
    return out


def scratch_path(home: Optional[str] = None) -> str:
    """The first free ``~/my-project``, ``~/my-project-2``…"""
    base = home or os.path.expanduser("~")
    for n in range(1, 100):
        name = SCRATCH_NAME if n == 1 else "%s-%d" % (SCRATCH_NAME, n)
        p = os.path.join(base, name)
        if not os.path.exists(p):
            return p
    raise FirstStartError(
        "There's no free name for a new project in your home folder.", 409
    )


def _ident(path: str) -> List[str]:
    """Who authors a commit MindFlock makes for the person: their own git
    identity when set (theirs, or the repo's), else a plain MindFlock one."""
    from backend.web.core import person as _person

    own = _person.git_identity_args()
    if own:
        return own
    try:
        name = _git(path, "config", "user.name").stdout.strip()
        email = _git(path, "config", "user.email").stdout.strip()
    except Exception:  # noqa: BLE001
        name = email = ""
    if name and email:
        return []
    return ["-c", "user.name=MindFlock", "-c", "user.email=mindflock@localhost"]


def scratch() -> dict:
    """Make a new git project in the home folder (a README in its first
    commit, so the agent's copy has something to stand on) and record it.
    Answers :func:`facts` with ``made`` (the path)."""
    from backend.web.core import git_ops

    if not git_ops.git_available():
        raise FirstStartError(
            "Git isn't installed, so MindFlock can't make a project.", 409
        )
    p = scratch_path()
    os.makedirs(p)
    with open(os.path.join(p, "README.md"), "w", encoding="utf-8") as f:
        f.write(
            "# %s\n\nA new project. Say what it should become.\n" % os.path.basename(p)
        )
    steps = (
        ("init", "-q"),
        ("add", "README.md"),
        ("commit", "-q", "-m", "First commit"),
    )
    for args in steps:
        r = _git(p, *args, ident=_ident(p) if args[0] == "commit" else None)
        if r.returncode != 0:
            raise FirstStartError(
                "Couldn't make the project: " + (r.stderr or r.stdout).strip(), 500
            )
    _keep(p)
    return dict(facts(), made=p)


def first_commit(path: str) -> dict:
    """Save what is in ``path`` (a git repo with no commits) as its first
    commit — every file git would add, never an ignored one — so the
    agent's own copy holds the person's files. Answers :func:`facts`."""
    from backend.web.core import git_ops

    p = os.path.realpath(os.path.expanduser(str(path or "").strip()))
    if not path or not os.path.isdir(p) or not git_ops._is_git_repo(p):
        raise FirstStartError("That folder isn't a git project.")
    if git_ops._git_has_commits(p):
        _keep(p)
        return facts()
    for args in (
        ("add", "-A"),
        ("commit", "-q", "--allow-empty", "-m", "First commit"),
    ):
        r = _git(p, *args, ident=_ident(p) if args[0] == "commit" else None)
        if r.returncode != 0:
            raise FirstStartError(
                "Couldn't save the first commit: " + (r.stderr or r.stdout).strip(), 500
            )
    _keep(p)
    return facts()
