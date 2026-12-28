"""Where shipping stops when the work can't leave this computer (judge 7
daily 2).

A card, a button or a toast that says "pushes", "to origin" or "opens a PR"
must be true for that repository. Two things stop a push that no agent can
fix: the repository has no remote to push to, and the push or the PR is
refused for want of a sign-in. This module is the one place that knows both
and says them in words; the Needs you cards (``core.decisions``), and through
them the desktop, the phone, the corner card, the tile and the voice, read
it, and so does New's route line (``GET /api/repos/project`` ``gap``).

A gap is a dict::

    {"kind": "no_remote" | "no_sign_in",
     "name": "acme-api",          # the project, as a person knows it
     "why": "acme-api has no remote",
     "says": "acme-api has no remote, so it stops at commit",
     "how": "To push, add a remote in acme-api (git remote add origin …)"}

``says`` is the line said BEFORE the press ("acme-api has no remote, so it
stops at commit", the review card's own words, ``core.carry.reach``);
``how`` is what a person can do about it. Neither is ever handed to an agent
as something to fix: an agent can't add your remote or sign you in.

    of_path(path, name="")    the repo at ``path`` has no remote → a gap
    of_row(row)               the same for a session row (its ``path``)
    of_failure(text, name="") a failed push / PR's words → the gap they name
    for_ship(row, text="")    a failure's gap, else the row's repo's
"""

from __future__ import annotations

import os
import re
from typing import Optional

__all__ = [
    "NO_REMOTE",
    "NO_SIGN_IN",
    "of_path",
    "of_row",
    "of_failure",
    "for_ship",
]

NO_REMOTE = "no_remote"
NO_SIGN_IN = "no_sign_in"

#: A push that failed because there is nowhere to push (git's own words, and
#: MindFlock's "no origin remote · add one to push").
_NO_REMOTE_RE = re.compile(
    r"no (?:origin )?remote\b|has no remote|no remote (?:called|named) origin"
    r"|'?origin'? does not appear to be a git repository"
    r"|no configured push destination|no such remote",
    re.I,
)
#: A push or a PR refused because nobody is signed in (git over HTTPS or
#: SSH, the GitHub CLI, the REST API with no or a bad token).
_NO_SIGN_IN_RE = re.compile(
    r"authentication failed|could not read username|terminal prompts disabled"
    r"|permission denied \(publickey\)|invalid username or password"
    r"|gh auth login|not logged in(?:to| to)? (?:any )?github|not signed in"
    r"|requires authentication|bad credentials|no github token",
    re.I,
)


def _name_of(path: str, name: str = "") -> str:
    if name:
        return name
    base = os.path.basename(str(path or "").rstrip("/\\"))
    return base or "this project"


def _no_remote(name: str) -> dict:
    return {
        "kind": NO_REMOTE,
        "name": name,
        "why": "%s has no remote" % name,
        "says": "%s has no remote, so it stops at commit" % name,
        "how": (
            "To push, add a remote in %s (git remote add origin <its address>), "
            "then run it again" % name
        ),
    }


def _no_sign_in(name: str) -> dict:
    return {
        "kind": NO_SIGN_IN,
        "name": name,
        "why": "%s can't push: nobody is signed in for it" % name,
        "says": "%s can't push until you sign in, so it stops at commit" % name,
        "how": (
            "Sign in for %s (Settings › Connections › GitHub, or your git "
            "credentials), then run it again" % name
        ),
    }


def of_path(path: str, name: str = "") -> Optional[dict]:
    """The gap of the repository at ``path``: it has no remote. None when it
    has one, or git can't say (never a guess that blocks a push)."""
    path = str(path or "").strip()
    if not path:
        return None
    from backend.web.core import carry as _carry

    try:
        if _carry.has_remote(path) is not False:
            return None
    except Exception:  # noqa: BLE001 — a word on a card, never a failure
        return None
    return _no_remote(_name_of(path, name))


def of_row(row: Optional[dict]) -> Optional[dict]:
    """:func:`of_path` for a session row (``/api/instances``): its folder,
    named as its project. A General session has no repository."""
    if not isinstance(row, dict) or row.get("general"):
        return None
    path = str(row.get("path") or "")
    if not path:
        repo = str(row.get("repo") or "")
        path = repo if os.path.isabs(repo) else ""
    if not path:
        return None
    name = str(row.get("repo") or "")
    if not name or os.path.isabs(name):
        name = ""
    return of_path(path, name)


def of_failure(text: str, name: str = "") -> Optional[dict]:
    """The gap a failed push or PR names in its words, or None (a failure an
    agent can work on: a rejected push, a conflict, a hook)."""
    t = str(text or "")
    if not t.strip():
        return None
    who = name or "this project"
    if _NO_REMOTE_RE.search(t):
        return _no_remote(who)
    if _NO_SIGN_IN_RE.search(t):
        return _no_sign_in(who)
    return None


def for_ship(row: Optional[dict], text: str = "") -> Optional[dict]:
    """A ship's gap: what its failure says (``text``), else its repository
    having no remote."""
    name = ""
    if isinstance(row, dict):
        repo = str(row.get("repo") or "")
        name = "" if os.path.isabs(repo) else repo
        if not name:
            name = _name_of(str(row.get("path") or ""), "")
            name = "" if name == "this project" else name
    return of_failure(text, name) or of_row(row)
