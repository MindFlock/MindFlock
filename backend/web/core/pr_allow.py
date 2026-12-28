"""Whose pull request it is decides whether MindFlock opens it by itself.

Opening a pull request puts its files on this computer and starts an agent in
them: its dependencies are installed, its setup and check commands may run, and
the agent CLI, git and a route's stops read what the folder tells them to. All
of that is the author's code. For the person's own pull requests (the author is
the GitHub login MindFlock acts as) nothing changes. For any other,
:func:`decide` says no before anything is fetched, with the command that
allows it:

* ``mindflock allow-pr owner/repo#7`` allows that pull request at the commit it
  is at now; a later push asks again;
* ``mindflock allow-pr owner/repo#7 --author`` allows every pull request its
  author opens in that repository (a teammate).

An approval of setup or check commands never counts here: these are kept as a
kind of their own (:data:`KIND`), in the same store
(:mod:`backend.web.core.setup_trust`), and ``POST /api/setup-trust/forget``
withdraws them. Allowing (``POST /api/github/prs/allow``) takes the same as
approving a setup command, :func:`backend.web.core.auth.may_configure`: never
relayed, never a guest. The command asks its question at a terminal, so an
agent told of a refusal can't answer it in passing; a program on this computer
that holds the access token still could.
"""

from __future__ import annotations

import asyncio
import time
from typing import Tuple

from backend.web.core import setup_trust as _trust

#: The approval kind; no command text is ever hashed under it.
KIND = "pull_request"


def _key(slug: str) -> str:
    return "origin:" + str(slug or "").strip().lower()


def _one_text(number: int, sha: str) -> str:
    return "pull request #%d at %s" % (int(number), str(sha or "").strip().lower())


def _author_text(author: str) -> str:
    return "pull requests by %s" % str(author or "").strip().lower()


def _allowed(slug: str, text: str) -> bool:
    return _trust.is_approved(_key(slug), KIND, _trust.text_hash(KIND, text))


def allow(slug: str, number: int, sha: str, author: str, *, every: bool = False) -> str:
    """Remember the person's yes → the text of what was allowed. ``every``:
    all of ``author``'s pull requests in ``slug``. ValueError when GitHub
    didn't say which commit / whose it is."""
    if every and not str(author or "").strip():
        raise ValueError("GitHub didn't say who opened #%d" % number)
    if not every and not str(sha or "").strip():
        raise ValueError("GitHub didn't say which commit #%d is at" % number)
    text = _author_text(author) if every else _one_text(number, sha)
    digest = _trust.text_hash(KIND, text)
    entry = {
        "hash": digest,
        "text": text,
        "at": time.time(),
        "how": "approved",
        "by": "person",
    }
    with _trust._edit() as d:
        _trust._remember(d, _key(slug), KIND, digest, entry)
    return text


async def decide(slug: str, pr) -> Tuple[str, bool]:
    """``(refusal, exact)`` for opening ``pr`` of ``slug``.

    ``refusal``: why MindFlock doesn't open it by itself, with how to allow
    it; ``""`` when it is the person's own or allowed. An author or an account
    that can't be told counts as someone else. ``exact``: the yes covers the
    commit GitHub named and no other, so the workspace must not be made from
    one pushed since."""
    from backend.web.core import flight_driver as _fd

    author = str(getattr(pr, "author", "") or "").strip()
    number = int(pr.number)
    login = str(await _fd._own_login() or "").strip()
    if author and login and author.lower() == login.lower():
        return "", False
    sha = str(getattr(pr, "head_sha", "") or "").strip()
    if author and await asyncio.to_thread(_allowed, slug, _author_text(author)):
        return "", False
    if sha and await asyncio.to_thread(_allowed, slug, _one_text(number, sha)):
        return "", True
    if author and login:
        whose = "Pull request #%d is by %s, and MindFlock acts on GitHub as %s" % (
            number,
            author,
            login,
        )
    elif author:
        whose = "MindFlock can't tell whether pull request #%d (by %s) is yours" % (
            number,
            author,
        )
    else:
        whose = "MindFlock can't tell who opened pull request #%d" % number
    how = "run `mindflock allow-pr %s#%d` in a terminal" % (slug, number)
    if author:
        how += " (add --author for every pull request by %s here)" % author
    return (
        "%s. Opening it lets its code run on this computer, so a person has to "
        "allow it first: %s, then start it again." % (whose, how)
    ), True
