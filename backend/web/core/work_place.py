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
  are in, else your only project. With none of these (no project, or
  several equally likely) it has no folder and the box asks for one on the
  spot from ``folders``: the projects MindFlock knows, newest first.

Pure but for :func:`known_projects`, which reads the recent-folder ladder.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, List, Optional

#: The reason a place is the focused session's project.
HERE_WHY = "the project you are in"
#: The reason a schedule runs in the one project there is.
ONLY_WHY = "your only project"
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


def new_repo(guess: Optional[dict], here: Optional[dict]) -> Optional[dict]:
    """Where a new session runs: the project the guess is sure of, else the
    project you are in, else the guess as it is."""
    if _sure_repo(guess):
        return guess
    if here:
        return here
    return guess


def schedule_repo(
    guess: Optional[dict], here: Optional[dict], projects: List[dict]
) -> Optional[dict]:
    """Where a schedule runs, or None when the box must ask: the project the
    task names, else the project you are in, else the only project."""
    if _sure_repo(guess):
        return {k: guess.get(k) for k in ("kind", "path", "name", "why")}
    if here:
        return here
    if len(projects) == 1:
        return dict(projects[0], kind="repo", why=ONLY_WHY)
    return None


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
    "ONLY_WHY",
    "known_projects",
    "new_repo",
    "project_of",
    "schedule_repo",
]
