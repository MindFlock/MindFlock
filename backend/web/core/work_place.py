"""Where typed work runs when no session takes it: the project you are in.

The top box (and Dispatch behind its Enter) start new work and schedules.
The newcomer judge (docs/qa/1.0-judge2-newcomer.md, N1 and N3) found both
going wrong: a plain task started "in General" while a project was open on
screen, and "Schedule it…" failed with "this template has no folder"
because a schedule was given no folder at all. One rule, here, for both:

* **A new session** runs where :func:`repo_guess.guess` is *sure* of (the
  project named in the task), else in the project you are in (the session
  in focus, unless it is a General one), else where the guess leans.
* **A schedule** runs in the project the task names, else the project you
  are in, else the *likely project*. With none of these (no project, or
  several equally likely) it has no folder and the box asks for one on the
  spot from ``folders``: the projects MindFlock knows, newest first.

**With no project you are in** (the phone, the Dispatch panel, the top box
with nothing in focus) new work used to start in General whenever the
guess had no clue. Now the *likely project* (:func:`likely_project`) takes
it: your only project, or the one you clearly used last (the folder the
last session used, with no live session working in another project).
General stays when the text plainly isn't about code (the guess says
General for a reason of its own: a question, the computer, like a past
General session) and when there is no project at all.

Pure but for :func:`known_projects`, :func:`last_used_path` and
:func:`likely_place`, which read the recent-folder ladder and settings.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, List, Optional

#: The reason a place is the focused session's project.
HERE_WHY = "the project you are in"
#: The reason a schedule runs in the one project there is.
ONLY_WHY = "your only project"
#: The reason new work runs in the project clearly used last.
LAST_WHY = "the project you used last"
#: Projects offered when the box asks where a schedule runs.
FOLDERS_MAX = 6


def _name(path: str) -> str:
    path = str(path or "").rstrip("/\\")
    return re.split(r"[\\/]", path)[-1] if path else ""


def project_of(title: str, rows: Iterable) -> Optional[dict]:
    """The project of the session called ``title`` among ``rows`` (``GET
    /api/instances`` rows), as a place: ``{"kind": "repo", "path", "name",
    "why"}``. None for no such session, a General one, or one with no
    folder."""
    title = str(title or "").strip()
    if not title:
        return None
    for r in rows or []:
        if not isinstance(r, dict) or str(r.get("title") or "") != title:
            continue
        if r.get("general"):
            return None
        path = str(r.get("path") or "").strip()
        if not path:
            return None
        return {
            "kind": "repo",
            "path": path,
            "name": str(r.get("repo") or "") or _name(path),
            "why": HERE_WHY,
        }
    return None


def _sure_repo(guess: Optional[dict]) -> bool:
    g = guess or {}
    return (
        g.get("kind") == "repo" and bool(g.get("path")) and g.get("confident") is True
    )


def _norm(path: object) -> str:
    p = str(path or "").strip()
    return p.rstrip("/\\") or p


def likely_project(
    projects: List[dict], last_path: str = "", live_paths: Iterable = ()
) -> Optional[dict]:
    """The project new work likely belongs to when nothing says where you
    are, as a place: your only project, or the one you clearly used last
    (``last_path``, the folder the last session used, is one of
    ``projects`` and no live session works in another project). None when
    there is no project, or several and none clearly last."""
    if not projects:
        return None
    if len(projects) == 1:
        return dict(projects[0], kind="repo", why=ONLY_WHY)
    by_path = {_norm(p.get("path")): p for p in projects}
    last = _norm(last_path)
    if not last or last not in by_path:
        return None
    if any(_norm(x) and _norm(x) != last for x in live_paths or ()):
        return None
    return dict(by_path[last], kind="repo", why=LAST_WHY)


def _no_clue(guess: Optional[dict]) -> bool:
    """Whether the guess says General only for want of any clue (not because
    the text is a question, about the computer, or like a General session)."""
    from backend.web.core.repo_guess import NOTHING_WHY

    g = guess or {}
    return g.get("kind") == "general" and g.get("why") == NOTHING_WHY


def new_repo(
    guess: Optional[dict], here: Optional[dict], likely: Optional[dict] = None
) -> Optional[dict]:
    """Where a new session runs: the project the guess is sure of, else the
    project you are in, else the likely project when the guess has no clue,
    else the guess as it is."""
    if _sure_repo(guess):
        return guess
    if here:
        return here
    if likely and _no_clue(guess):
        return likely
    return guess


def schedule_repo(
    guess: Optional[dict],
    here: Optional[dict],
    projects: List[dict],
    likely: Optional[dict] = None,
) -> Optional[dict]:
    """Where a schedule runs, or None when the box must ask: the project the
    task names, else the project you are in, else the likely project (at
    least the only one)."""
    if _sure_repo(guess):
        return {k: guess.get(k) for k in ("kind", "path", "name", "why")}
    if here:
        return here
    if likely:
        return likely
    if len(projects) == 1:
        return dict(projects[0], kind="repo", why=ONLY_WHY)
    return None


def live_paths(rows: Iterable) -> List[str]:
    """The project folders live sessions work in (``GET /api/instances``
    rows; General ones left out)."""
    out = []
    for r in rows or []:
        if isinstance(r, dict) and not r.get("general") and r.get("path"):
            out.append(str(r["path"]))
    return out


def last_used_path() -> str:
    """The folder the last session used (``settings.general.last_repo_path``),
    "" when unknown. Blocking; never raises."""
    try:
        from backend.config import settings as _settings

        return str(_settings.load_settings().general.last_repo_path or "")
    except Exception:  # noqa: BLE001 — no settings yet: no last project
        return ""


def likely_place(
    rows: Iterable, projects: Optional[List[dict]] = None
) -> Optional[dict]:
    """:func:`likely_project` from what is on disk: the known projects, the
    last folder used and the live sessions in ``rows``. Blocking."""
    projects = known_projects() if projects is None else projects
    return likely_project(projects, last_used_path(), live_paths(rows))


def known_projects() -> List[dict]:
    """The git projects MindFlock knows, newest first (the New dialog's own
    recent-folder ladder), as ``{"path", "name"}``. Blocking; never raises."""
    try:
        from backend.session import general as _general
        from backend.web import server as srv

        paths = [p for p in srv._recent_repo_paths() if p]
    except Exception:  # noqa: BLE001 — no list: the box offers Choose a folder…
        return []
    out: List[dict] = []
    seen = set()
    for p in paths:
        p = str(p).rstrip("/\\") or str(p)
        if p in seen:
            continue
        seen.add(p)
        try:
            if (
                not os.path.isdir(p)
                or _general.IsGeneralFolder(p)
                or not os.path.exists(os.path.join(p, ".git"))
            ):
                continue
        except Exception:  # noqa: BLE001 — one odd folder is skipped
            continue
        out.append({"path": p, "name": _name(p)})
        if len(out) >= FOLDERS_MAX:
            break
    return out


__all__ = [
    "FOLDERS_MAX",
    "HERE_WHY",
    "LAST_WHY",
    "ONLY_WHY",
    "known_projects",
    "last_used_path",
    "likely_place",
    "likely_project",
    "live_paths",
    "new_repo",
    "project_of",
    "schedule_repo",
]
