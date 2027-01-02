"""Approval by content for the commands a repository asks MindFlock to run.

A repository's committed ``.mindflock.toml`` names shell commands MindFlock
runs by itself: ``[workspace] setup_commands`` in every new worktree
(:func:`backend.web.core.worktree_setup.start_setup`) and ``check_command``
after commits and before pushes (:func:`~backend.web.core.worktree_setup.start_check`,
reached from the push gate, autopilot and team runs). The file comes with the
code: a pull, a fork's pull request checked out for review, or an agent's edit
in its own worktree can change it, and the next session then ran the new text
on this machine without anyone having read it.

So the TEXT is what gets approved, not the repository. A command list runs
only when the SHA-256 of its exact text is one the person approved for that
repository; every earlier approval is remembered, so switching between
branches that carry different (approved) versions never asks again.
Approvals are keyed per repository and per kind (``setup`` | ``check``).

Until the text is approved the worktree is still created, nothing of the
repository's runs, and the session says so: its setup status reads
``state: "approval"`` with the command text (``approval``), queued prompts are
held (as for any declared setup), a person's To-do item ("needs you") names
the repository and the commands, and ``session.setup_approval`` goes over the
event bus. Approving runs what was waiting; declining leaves it unrun.

What needs no approval:

* commands the person typed into MindFlock's own Settings (the
  ``repository.worktree_setup`` block, ``config.toml``) — they are theirs —
  in a tree whose install is trusted (below);
* the automatic dependency install (``uv sync``, ``npm ci`` …) of a tree
  whose install is trusted: every file that decides what the install runs
  (manifests, lock files, build-backend files, the package manager's
  settings, the pre-commit config) is the same as in the checkout the person
  already installed from, or as on the base branch, or the commit is
  reachable from one of those (:func:`backend.worktree_prepare.install_trust`);
* a repository whose ``.mindflock.toml`` names no commands.

**Installs** (kind ``install``). The install commands are MindFlock's, but
what they RUN is the tree's: ``uv sync`` builds the project with the build
backend ``pyproject.toml`` names, ``npm ci`` runs ``preinstall``, a
``.pnpmfile.cjs`` loads, ``uv run … pre-commit install`` syncs first. So a
tree whose install is not trusted — its deciding files differ, or it is a
pull request whose author is not the person (or unknown), which is never
trusted however its files compare (:func:`mark_untrusted`) — gets the safe
install only (scripts and builds off,
:func:`backend.worktree_prepare.safe_install_command`, where the tool has
one), and the full install, with every setup command that would run after
it in that tree (the person's own Settings commands too), waits for one
approval whose text names the commands and each deciding file's blob id
(:func:`backend.worktree_prepare.install_text`). Approving it also approves
the repository's ``setup_commands`` text it covered (``covers``). The
session starts either way; its prompts are held only when declared setup
commands wait (as before).

**Who may approve.** Only a person: the approve route
(``POST /api/setup-trust/approve``) answers 403 unless
:func:`backend.web.core.auth.may_configure` says the request is the person at
this device (never relayed by another MindFlock, never a guest link), and no
MCP tool reaches it — the same split as the other things only the owner
changes. :func:`approve` itself stamps ``by``; nothing in the engine calls it.

**Where it is asked.** Each pending request is ONE Needs you card
(``core/decision_kinds.trust_card``): the desktop, the session's pane, the
corner card, the phone and ``mindflock answer`` show that card, its exact
text folded under "What would run", and every answer to it names the hash
of the text shown (``routes/decisions.shown_text``). Its to-do is not a card
of its own; a session's row names the request it waits on
(:func:`waits_row`), and a route's **Skip this stop** takes only that
session's wait off (:func:`withdraw`).

**Migration** (:func:`migrate`, once, at the first start of a server that has
this module): every live or closed session's worktree whose setup status or
check status shows the repository's commands were ALREADY being run gets
that exact text approved, with ``how: "migrated"`` and a log line naming the
session. Nobody's running fleet stops; a repository that never ran its
commands before, or changes them afterwards, asks.

**Checked again at release.** An approval runs only what was approved: the
setup, check and install kinds work their text out again when they resume
(a new text is a new request), and :func:`resume` releases the pre-commit
script and a held agent only when the folder still holds the approved text
(:func:`_still_as_approved`; otherwise a new request asks).

The store is ``<config>/setup_trust.json`` (shared by every server on this
home, written under a file lock). One that exists but can't be read fails
closed until it is repaired, which the first launch or install that looks
at the marks does (:func:`_marks_store`): the bad file is kept beside it
(``.unreadable-<time>``) and a new record starts that remembers the loss.
A folder MindFlock made before the loss then can't be told to be the
person's (:func:`marks_doubt`), and ONE question per folder asks (kind
``folder``: "is the code in <folder> yours?"); approving it clears the doubt
for that folder for good, for its agents and its installs alike. The
person's own checkout, which MindFlock didn't make, is never in doubt.

**Sessions made before the marks** (:func:`migrate_reviews`, once per home):
a pull request review an earlier MindFlock made (titled
``pr-<repo>-<number>``) recorded no author, so it gets the mark ("made before
MindFlock recorded whose pull request it is") with its folder and commit,
and the same folder question; approving it takes the mark away. No network
call: nothing can hang a start.

**What a tree shapes is shown, never obeyed.** Every value of a tree in an
approval text, a sentence, a To-do or a log line (a command, a file name,
a lockfile value) is shown on one line with its control characters escaped
(:func:`backend.worktree_prepare.shown` / ``one_line``), so a newline can't
fake or hide a line of what a person approves.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sys
import subprocess
import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterable, List, Optional, Tuple

from backend import config
from backend.fsutil import atomic_write_json, stat_sig
from backend import gitutil as _gitutil

_logger = logging.getLogger(__name__)

STORE_NAME = "setup_trust.json"
KIND_SETUP = "setup"
KIND_CHECK = "check"
#: A repository script MindFlock runs by a fixed name in provisioned
#: workspaces (``auto_fix_precommit_hook.py``): its file text is approved.
KIND_SCRIPT = "script"
#: A dependency install whose tree isn't trusted as it is (see the module
#: doc): its text is :func:`backend.worktree_prepare.install_text`.
KIND_INSTALL = "install"
#: Starting an agent CLI that has no switch for its folder's own
#: configuration, in a tree nobody here vouched for whose configuration
#: differs from the base branch (:mod:`backend.providers.tree_guard`): its
#: text names the CLI and each configuration file's blob id.
KIND_AGENT = "agent"
#: "Is the code in this folder yours?": asked when the marks can't settle it
#: (the record was lost, or the session predates the marks); approving it
#: clears the doubt for the folder for good.
KIND_FOLDER = "folder"
#: A command MindFlock would run by itself in a folder nobody here vouched
#: for (:func:`ask_command`): a route stop's (command, test, preview), a
#: schedule's precheck, ticket intake's setup. Its text is the command pinned
#: to the folder's exact content (:func:`pinned_text`).
KIND_COMMAND = "command"
KINDS = (
    KIND_SETUP,
    KIND_CHECK,
    KIND_SCRIPT,
    KIND_INSTALL,
    KIND_AGENT,
    KIND_FOLDER,
    KIND_COMMAND,
)
#: The script :data:`KIND_SCRIPT` covers.
PRECOMMIT_SCRIPT = "auto_fix_precommit_hook.py"

#: Approvals remembered per repository and kind (the oldest drop off).
MAX_APPROVALS = 50
#: Pending requests kept at most (the oldest drop off; each is tiny).
MAX_PENDING = 200
#: Sessions a pending request remembers (the ones to resume on approval).
MAX_WAITING = 50
#: Sessions remembered as working in a tree never trusted (the oldest drop).
MAX_UNTRUSTED = 500

#: The To-do item key prefix (one open item per pending request).
TODO_KEY = "setup-approval:"
#: The event a change of approval state emits (``new``: waiting | approved |
#: declined; ``data``: the request).
EVENT = "session.setup_approval"

_LOCK = threading.Lock()
#: ``.on`` while this thread is inside :func:`_edit` (:func:`editing`).
_EDITING = threading.local()


# --------------------------------------------------------------------- store


def _path() -> str:
    """``$MINDFLOCK_SETUP_TRUST_FILE`` (tests, a scratch server), else
    ``<config>/setup_trust.json``."""
    override = os.environ.get("MINDFLOCK_SETUP_TRUST_FILE", "").strip()
    if override:
        return override
    return os.path.join(config.GetConfigDir(), STORE_NAME)


def _empty() -> dict:
    return {
        "version": 1,
        "migrated_at": None,
        "repos": {},
        "pending": {},
        "untrusted": {},
    }


def _load() -> dict:
    """The store. A file that is missing is an empty store; one that exists
    but can't be read or parsed is NOT: the answer carries ``unreadable``
    (every mark lookup then fails closed, :func:`marks_doubt`) and
    :func:`_edit` keeps the bad copy before it writes anything."""
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError, UnicodeDecodeError):
        return dict(_empty(), unreadable=True)
    if not isinstance(d, dict):
        return dict(_empty(), unreadable=True)
    shapes = {
        dict: ("repos", "pending", "untrusted", "lost", "derived", "own_made"),
        list: ("own_folders", "own_reviews"),
    }
    if any(
        d.get(k) is not None and not isinstance(d[k], t)
        for t, keys in shapes.items()
        for k in keys
    ):
        return dict(_empty(), unreadable=True)  # a part of it was lost
    out = _empty()
    for marker in ("migrated_at", "workspaces_migrated_at", MIGRATED_REVIEWS):
        out[marker] = d.get(marker)
    for k in ("own_folders", "own_reviews"):
        if isinstance(d.get(k), list):
            out[k] = [x for x in d[k] if isinstance(x, str)]
    if isinstance(d.get("repos"), dict):
        out["repos"] = d["repos"]
    if isinstance(d.get("pending"), dict):
        out["pending"] = d["pending"]
    if isinstance(d.get("untrusted"), dict):
        out["untrusted"] = d["untrusted"]
    for k in ("lost", "derived", "own_made"):
        if isinstance(d.get(k), dict):
            out[k] = d[k]
    return out


def _keep_unreadable(path: str) -> dict:
    """Copy the unreadable store at ``path`` beside it
    (``<name>.unreadable-<time>``) and return the fresh store that replaces
    it, which remembers the loss (``lost``: since when, and where the copy
    is): a folder made before then can't be told to be the person's own
    (:func:`marks_doubt`). Raises when the copy can't be made, so nothing
    overwrites the only copy."""
    now = time.time()
    copy = "%s.unreadable-%d" % (path, int(now * 1000))
    shutil.copy2(path, copy)
    _logger.warning(
        "setup trust: %s couldn't be read; kept it as %s and started a new "
        "record (folders made before now wait for your approval)",
        path,
        copy,
    )
    return dict(_empty(), lost={"since": now, "copy": copy})


@contextmanager
def _edit():
    """Read-modify-write the store under this process's lock and the
    store's file lock (two servers share one home). An unreadable store is
    kept beside the new one first, never written over."""
    from backend.web.core import title_store

    path = _path()
    with _LOCK:
        _EDITING.on = True
        try:
            with title_store.file_lock(path):
                d = _load()
                if d.pop("unreadable", False):
                    d = _keep_unreadable(path)
                yield d
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                atomic_write_json(path, d, indent=1, newline=True, ensure_ascii=True)
        finally:
            _EDITING.on = False


def editing() -> bool:
    """Whether this thread is changing the store now, so a look at it would
    wait for itself (a git command started from there)."""
    return bool(getattr(_EDITING, "on", False))


def _read() -> dict:
    with _LOCK:
        return _load()


def _marks_store() -> dict:
    """The store as a launch or an install reads it: one that can't be read
    is repaired first (kept beside, a new record that remembers the loss,
    :func:`_edit`), so the person's own checkout isn't held by it. When even
    that fails, the answer still says ``unreadable`` (fails closed)."""
    d = _read()
    if d.get("unreadable"):
        try:
            with _edit():
                pass
        except Exception as err:  # noqa: BLE001 — stays closed
            _logger.warning("setup trust: couldn't repair the record (%s)", err)
            return d
        d = _read()
    return d


# ------------------------------------------------------------- the content


def setup_text(commands: Iterable[str]) -> str:
    """The exact text approved for a setup command list: one command per
    line, in order (what the person reads is what the hash covers). A
    command with a newline or another control character in it is shown as a
    JSON string (:func:`backend.worktree_prepare.shown`), so it can't pass
    for two lines or hide one."""
    from backend.worktree_prepare import shown

    return "\n".join(shown(c) for c in commands or [])


def check_text(command: str) -> str:
    """The exact text approved for a ``check_command`` (shown like a setup
    command)."""
    from backend.worktree_prepare import shown

    return shown(command)


def pinned_text(text: str, title: str, folder: str) -> str:
    """``text`` as a person approves it for ``folder``. In their own folder:
    ``text`` as it is, for the whole repository. In one nobody here vouched
    for (:func:`tree_untrusted`, :func:`marks_doubt`) a command is only as
    good as the files behind it (``npm test`` runs whatever the pull request
    put in ``package.json``), so the text names the folder's exact content
    (:func:`backend.worktree_prepare.tree_id`): the approval covers this
    content only, never another pull request's, a later push's, nor the
    person's own work. Content that can't be read is a text of its own each
    time, which no approval matches. Blocking."""
    if not (text or "").strip():
        return text
    if not (
        tree_untrusted(title, workdir=folder) or marks_doubt(title, folder, ask=False)
    ):
        return text
    import uuid

    from backend.worktree_prepare import tree_id

    tid = tree_id(folder) or "couldn't be read (%s)" % uuid.uuid4().hex
    return "%s\n%s%s" % (text, _PINNED, tid)


def ask_command(
    command: str,
    folder: str,
    *,
    title: str = "",
    what: str = "This command",
    then: str = "",
    text: str = "",
    extra: Optional[dict] = None,
) -> Optional[dict]:
    """``None`` when ``command`` may run in ``folder`` now; else the pending
    request (kind ``command``) a person approves or declines.

    In the person's own work this is one look, never a remembered one (an
    agent may have checked something out a second ago), and nothing else: no
    question. In a folder that look answers for (someone else's
    pull request, a tree built on one, a folder MindFlock made before its
    record was lost) the command is pinned to the folder's exact content
    (:func:`pinned_text`), so an approval covers exactly that code: a push
    or an edit since asks again. ``what`` names what waits in the sentence
    ("This route stop"), ``then`` what declining does ("; declining stops
    the route"); ``text`` replaces the command as the approved text (a list
    of setup commands); ``extra`` is what resumes the waiting one
    (:func:`resume`). Blocking; never raises (unsure = it waits)."""
    if not (command or "").strip() or not folder:
        return None
    try:
        from backend.providers import tree_guard as _tg

        why, root = _tg.untrusted_at(folder, title, fresh=True)
    except Exception as err:  # noqa: BLE001 — can't tell = it waits
        root = folder
        why = "MindFlock couldn't tell whose code it is (%s)" % err
    if not why:
        return None
    from backend.worktree_prepare import shown

    sentence = _one_line(
        "%s would run %s in %s, where %s, so it waits for you: approving runs "
        "it with exactly the code there now%s."
        % (what, shown(command), shown(folder), why, then)
    )
    try:
        # The whole tree, also for a folder inside it: a command there can use
        # any of it.
        pinned = pinned_text(text or check_text(command), title, root)
        if os.path.realpath(root) != os.path.realpath(folder):
            pinned += "\nrun in: %s" % os.path.relpath(
                os.path.realpath(folder), os.path.realpath(root)
            )
    except Exception as err:  # noqa: BLE001 — unread content: never approved
        _logger.warning("setup trust: couldn't read %s (%s)", folder, err)
        return {"id": "", "kind": KIND_COMMAND, "why": sentence}
    req = gate(
        KIND_COMMAND,
        pinned,
        folder,
        title=title,
        wt_path=folder,
        why=sentence,
        extra=extra,
    )
    return req


#: The line :func:`pinned_text` adds.
_PINNED = "with exactly this code in the folder: tree "


def text_hash(kind: str, text: str) -> str:
    """SHA-256 of ``text`` for ``kind``. The kind is part of the digest, so
    an approved check command never doubles as an approved setup list."""
    return hashlib.sha256(
        ("mindflock-%s\n%s" % (kind, text)).encode("utf-8", "surrogateescape")
    ).hexdigest()


def _git(path: str, *args: str) -> str:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(["git", "-C", path, *args]),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        return ""
    return cp.stdout.strip() if cp.returncode == 0 else ""


class CantTell(Exception):
    """Git didn't answer whose commits a folder holds: it waits, and nothing
    is remembered of that look."""


def _resolve(path: str, rev: str) -> str:
    """The commit ``rev`` names in the repository at ``path``, "" when git
    says there is none (or ``path`` is in no repository). Raises
    :class:`CantTell` when git didn't answer."""
    if not rev or rev.startswith("-"):
        return ""
    try:
        cp = subprocess.run(
            ["git", "-C", path, "rev-parse", "--verify", "--quiet", rev + "^{commit}"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=20,
            stdin=subprocess.DEVNULL,
        )
    except Exception as err:  # noqa: BLE001
        raise CantTell(str(err)) from err
    if cp.returncode == 0:
        return cp.stdout.strip()
    if cp.returncode == 1 or not os.path.exists(os.path.join(_top(path), ".git")):
        return ""
    raise CantTell((cp.stderr or "").strip()[-200:])


def repo_key(path: str) -> Tuple[str, str]:
    """``(key, label)`` for the repository ``path`` (a checkout or one of its
    worktrees) belongs to: its forge ``owner/name`` when its origin (or its
    origin's origin, for a clone of a local checkout) names one, else the
    main checkout's real path. Worktrees, clones and fork-PR checkouts of
    one repository share approvals; the content hash does the rest."""
    if not path:
        return "", ""
    try:
        from backend.session import provisioned as _prov

        slug = _prov.repo_slug_for(path) or ""
    except Exception:  # noqa: BLE001
        slug = ""
    if slug:
        return "origin:" + slug.lower(), slug
    real = _local_root(path)
    return "path:" + real, real


def _main_checkout_of(path: str) -> str:
    common = _git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    main = ""
    if common:
        main = os.path.dirname(common) if os.path.basename(common) == ".git" else common
    return os.path.realpath(main or path)


def _local_root(path: str) -> str:
    """A repository with no forge remote: its main checkout — followed
    through a clone's local ``origin`` (up to two hops), so every fresh
    clone the provisioning paths make of one local repository shares its
    approvals instead of asking again per clone."""
    root = _main_checkout_of(path)
    for _ in range(2):
        origin = _git(root, "config", "--get", "remote.origin.url")
        if origin.startswith("file://"):
            origin = origin[len("file://") :]
        if not origin:
            break
        origin = os.path.join(root, os.path.expanduser(origin))  # relative or not
        if not os.path.isdir(origin):
            break
        root = _main_checkout_of(origin)
    return root


# ------------------------------------------------------------------ queries


def is_approved(key: str, kind: str, digest: str) -> bool:
    if not key or not digest:
        return False
    rec = (_read()["repos"].get(key) or {}).get(kind) or []
    return any(isinstance(a, dict) and a.get("hash") == digest for a in rec)


def approvals(key: str = "") -> Dict[str, dict]:
    """Every remembered approval (or one repository's), newest last."""
    repos = _read()["repos"]
    return {k: v for k, v in repos.items() if not key or k == key}


def pending_list() -> List[dict]:
    """Requests waiting for a person, oldest first."""
    items = [p for p in _read()["pending"].values() if isinstance(p, dict)]
    return sorted(items, key=lambda p: float(p.get("first_seen") or 0))


def pending_for(title: str) -> List[dict]:
    """The requests ``title`` waits on."""
    return [p for p in pending_list() if title in (p.get("sessions") or {})]


def pending_id(key: str, kind: str, digest: str) -> str:
    return hashlib.sha1(("%s|%s|%s" % (key, kind, digest)).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ the gate


def gate(
    kind: str,
    text: str,
    repo_path: str,
    *,
    title: str = "",
    wt_path: str = "",
    why: str = "",
    covers: Iterable[Tuple[str, str]] = (),
    extra: Optional[dict] = None,
    folder: str = "",
    held: Iterable[str] = (),
) -> Optional[dict]:
    """``None`` when ``text`` may run for the repository at ``repo_path``
    (nothing to approve, or approved); else the pending request (recorded,
    with ``title``/``wt_path`` remembered so an approval resumes them, a
    To-do item raised and the event emitted on its first sighting).
    ``why``: the one plain sentence that says what waits and why (kind
    ``install``). ``covers``: ``(kind, text)`` pairs approving this request
    also approves (the setup commands an install request names).
    ``extra``: more to remember per waiting session (what resumes it).
    ``folder``: the folder a ``folder`` question is about, ``held`` the
    commits of someone else's work its text names.
    Never raises: a store fault fails CLOSED (the request is returned
    unrecorded, so the commands wait)."""
    if kind not in KINDS or not (text or "").strip():
        return None
    ensure_migrated(wt_path or repo_path)
    key, label = repo_key(repo_path or wt_path)
    digest = text_hash(kind, text)
    pid = pending_id(key, kind, digest)
    req = {
        "id": pid,
        "repo": key,
        "repo_label": label,
        "kind": kind,
        "hash": digest,
        "text": text,
        "first_seen": time.time(),
        "sessions": {},
    }
    if why:
        req["why"] = why
    if folder:
        req["folder"] = folder
        req["held"] = list(held)
    covered = [
        {"kind": k, "hash": text_hash(k, t), "text": t}
        for k, t in covers or ()
        if k in KINDS and (t or "").strip()
    ]
    if covered:
        req["covers"] = covered
    try:
        if is_approved(key, kind, digest):
            return None
        fresh = False
        with _edit() as d:
            if any(
                isinstance(a, dict) and a.get("hash") == digest
                for a in ((d["repos"].get(key) or {}).get(kind) or [])
            ):
                return None
            cur = d["pending"].get(pid)
            if not isinstance(cur, dict):
                cur, fresh = req, True
                d["pending"][pid] = cur
                _trim_pending(d)
            sessions = cur.setdefault("sessions", {})
            who = title or (("path:" + wt_path) if wt_path else "")
            if why:
                cur["why"] = why
            if who:
                sessions[who] = dict(extra or {}, wt=wt_path, repo_path=repo_path)
                while len(sessions) > MAX_WAITING:
                    sessions.pop(next(iter(sessions)))
            req = dict(cur)
    except Exception as err:  # noqa: BLE001 — fail closed, say why in the log
        _logger.warning("setup trust: couldn't record a request (%s)", err)
        return req
    if fresh:
        _logger.info(
            "setup trust: %s asks to run %s commands MindFlock hasn't seen "
            "approved (%s); waiting for a person",
            label,
            kind,
            digest[:12],
        )
        _raise_todo(req, title)
    _emit(title, "waiting", req)
    return req


def _trim_pending(d: dict) -> None:
    pend = d["pending"]
    while len(pend) > MAX_PENDING:
        oldest = min(pend, key=lambda k: float((pend[k] or {}).get("first_seen") or 0))
        pend.pop(oldest, None)


def _remember(d: dict, key: str, kind: str, digest: str, entry: dict) -> None:
    rec = d["repos"].setdefault(key, {})
    lst = [a for a in rec.get(kind) or [] if isinstance(a, dict)]
    lst = [a for a in lst if a.get("hash") != digest]
    lst.append(entry)
    rec[kind] = lst[-MAX_APPROVALS:]


def approve(pid: str, *, by: str = "person", digest: str = "") -> Optional[dict]:
    """Approve pending request ``pid`` → the request (with the sessions that
    waited on it, for the caller to resume), or None when unknown.

    ``digest`` set: the hash the person was SHOWN; it must match, so an
    approval can't land on a text that changed after the card was drawn.
    Only a person's route calls this (see the module docstring)."""
    with _edit() as d:
        req = d["pending"].get(pid)
        if not isinstance(req, dict):
            return None
        if digest and digest != req.get("hash"):
            return None
        _remember(
            d,
            req["repo"],
            req["kind"],
            req["hash"],
            {
                "hash": req["hash"],
                "text": req.get("text", ""),
                "at": time.time(),
                "how": "approved",
                "by": by,
            },
        )
        for c in req.get("covers") or []:
            if isinstance(c, dict) and c.get("kind") in KINDS and c.get("hash"):
                _remember(
                    d,
                    req["repo"],
                    c["kind"],
                    c["hash"],
                    {
                        "hash": c["hash"],
                        "text": c.get("text", ""),
                        "at": time.time(),
                        "how": "approved",
                        "by": by,
                        "with": pid,
                    },
                )
        if req.get("kind") == KIND_FOLDER and req.get("folder"):
            _clear_folder(d, str(req["folder"]), req.get("held") or [])
        d["pending"].pop(pid, None)
    _close_todo(pid)
    _logger.info(
        "setup trust: %s %s commands approved by %s (%s)",
        req.get("repo_label"),
        req.get("kind"),
        by,
        str(req.get("hash"))[:12],
    )
    for title in req.get("sessions") or {}:
        _emit(title, "approved", req)
    return req


def decline(pid: str) -> Optional[dict]:
    """Drop pending request ``pid`` unrun → the request, or None. The
    sessions keep waiting-free worktrees with nothing run; the next session
    that meets the same text asks again."""
    with _edit() as d:
        req = d["pending"].pop(pid, None)
    if not isinstance(req, dict):
        return None
    _close_todo(pid)
    for title in req.get("sessions") or {}:
        _emit(title, "declined", req)
    return req


def forget(key: str, kind: str = "", digest: str = "") -> int:
    """Withdraw approvals (all of a repository's, one kind's, or one hash)
    → how many went. The next run of that text asks again."""
    n = 0
    with _edit() as d:
        rec = d["repos"].get(key)
        if not isinstance(rec, dict):
            return 0
        for k in list(rec):
            if kind and k != kind:
                continue
            before = rec[k] or []
            keep = [a for a in before if digest and a.get("hash") != digest]
            n += len(before) - len(keep)
            if keep:
                rec[k] = keep
            else:
                rec.pop(k, None)
        if not rec:
            d["repos"].pop(key, None)
    return n


def drop_session(title: str) -> None:
    """Forget ``title`` in every pending request (its session is gone)."""
    try:
        with _edit() as d:
            for req in d["pending"].values():
                if isinstance(req, dict):
                    (req.get("sessions") or {}).pop(title, None)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------ trees never trusted as is


def mark_untrusted(title: str, why: str, *, sha: str = "") -> bool:
    """Session ``title`` works in a tree whose code nobody here vouched for
    (a pull request by someone else, or whose author can't be told): its
    installs never run as they are, whatever its files compare like
    (:func:`untrusted_why`), and its agent starts with the tree's own
    configuration switched off or waits (:mod:`backend.providers.tree_guard`).
    ``why``: a plain clause ("pull request #7 is by alice, not you").
    ``sha``: the commit the tree was made from (the pull request's head), so
    every tree built on it is known too (:func:`tree_untrusted`). False when
    it couldn't be recorded (the caller should not start the session then).
    Raises nothing."""
    if not title:
        return False
    from backend.worktree_prepare import one_line

    rec = {"why": one_line(why or "its author is not you"), "at": time.time()}
    tmux_name = _tmux_name(title)
    if tmux_name:
        rec["tmux"] = tmux_name
    if sha and all(c in "0123456789abcdef" for c in sha.lower()) and len(sha) >= 7:
        rec["sha"] = sha.lower()
    try:
        with _edit() as d:
            marks = d["untrusted"]
            old = marks.pop(title, None)
            if isinstance(old, dict):
                # Marked again (the pull request was force-pushed): the trees
                # built on its earlier commits and the folders it had are
                # still someone else's code.
                before = [old.get("sha")] + list(old.get("shas_before") or [])
                rec["shas_before"] = [
                    x for x in dict.fromkeys(before) if x and x != rec.get("sha")
                ][:MAX_OLD_SHAS]
                if old.get("wts"):
                    rec["wts"] = list(old["wts"])[-MAX_TREE_DIRS:]
                if old.get("heads"):
                    rec["heads"] = list(old["heads"])[-MAX_SEEN:]
                if old.get("moved"):
                    rec["moved"] = list(old["moved"])[-MAX_SEEN:]
            marks[title] = rec
            own = d.get("own_reviews")
            if isinstance(own, list) and title in own:
                own.remove(title)
            while len(marks) > MAX_UNTRUSTED:
                marks.pop(next(iter(marks)))
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't mark %s untrusted (%s)", title, err)
        return False
    return True


#: Earlier head commits kept per marked tree (a force-pushed pull request).
MAX_OLD_SHAS = 10

#: The key prefix of a mark whose session is gone: no title can start with
#: a NUL, so such a mark never matches a new session's title.
_GONE = "\x00gone:"


def session_gone(title: str) -> None:
    """``title``'s session is deleted for good: the title is free again (a new
    session of that name is the person's own), and only the commits stay
    marked, so a tree still built on them — a child, a branch — keeps the
    mark. Raises nothing."""
    if not title or title.startswith(_GONE):
        return
    try:
        with _edit() as d:
            marks = d["untrusted"]
            rec = marks.pop(title, None)
            if not isinstance(rec, dict):
                return
            shas = [rec.get("sha")] + list(rec.get("shas_before") or [])
            shas = [x for x in shas + list(rec.get("heads") or []) if x]
            if not shas:
                return
            kept = {
                k: rec[k]
                for k in ("why", "at", "sha", "shas_before", "heads", "moved", "how")
                if rec.get(k)
            }
            kept["was"] = title
            marks[_GONE + str(shas[0])] = kept
            while len(marks) > MAX_UNTRUSTED:
                marks.pop(next(iter(marks)))
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't free %s (%s)", title, err)


def clear_untrusted(title: str) -> None:
    """``title`` is the person's own work again (their own pull request):
    its mark goes, and the title is remembered as the person's own review
    (so the upgrade never marks it, :func:`migrate_reviews`)."""
    if not title:
        return
    try:
        d0 = _read()
        if title in d0["untrusted"] or title not in (d0.get("own_reviews") or []):
            with _edit() as d:
                d["untrusted"].pop(title, None)
                _drop_derived(d, [title])
                own = [t for t in d.get("own_reviews") or [] if t != title]
                d["own_reviews"] = (own + [title])[-MAX_UNTRUSTED:]
    except Exception:  # noqa: BLE001
        pass


def untrusted_why(title: str) -> str:
    """The clause :func:`mark_untrusted` recorded for ``title``, or "".
    A store that can't be read answers that it can't tell (fails closed)."""
    if not title:
        return ""
    try:
        d = _read()
    except Exception:  # noqa: BLE001
        return _UNREADABLE % _path()
    if d.get("unreadable"):
        return _UNREADABLE % _path()
    rec = d["untrusted"].get(title)
    return (
        str(rec.get("why") or "its author is not you") if isinstance(rec, dict) else ""
    )


_UNREADABLE = (
    "MindFlock can't read its record of whose pull requests are whose (%s), "
    "so it can't tell whether this folder is yours"
)
_LOST = (
    "MindFlock lost its record of whose pull requests are whose (it kept the "
    "unreadable copy as %s), and this folder was made before that, so it "
    "can't tell whether it is yours"
)


_LOST_CHILD = (
    "MindFlock lost its record of whose pull requests are whose (it kept the "
    "unreadable copy as %s), and this folder is built on work in %s from "
    "before that, so it can't tell whether it is yours"
)


def store_unreadable() -> str:
    """A plain clause when the store can't be read even after the repair
    (:func:`_marks_store`), else ""."""
    try:
        d = _marks_store()
    except Exception:  # noqa: BLE001
        return _UNREADABLE % _path()
    return _UNREADABLE % _path() if d.get("unreadable") else ""


def _made_before(workdir: str, since: float) -> bool:
    """Whether the git checkout ``workdir`` was made before ``since``: by its
    ``.git`` file (a worktree; git writes it once) or ``.git/description``
    (a clone). Unknown counts as before (fails closed)."""
    if not workdir:
        return True
    g = os.path.join(workdir, ".git")
    probe = g if os.path.isfile(g) else os.path.join(g, "description")
    try:
        return os.stat(probe).st_mtime < since
    except OSError:
        return True


def _persons_checkout(workdir: str) -> bool:
    """Whether ``workdir`` is a checkout of the person's that MindFlock
    didn't make: a repository's own folder (``.git`` a folder, not a
    worktree's file) outside every place MindFlock provisions checkouts (one
    of those can't be told: it isn't)."""
    if not workdir or not os.path.isdir(os.path.join(workdir, ".git")):
        return False
    real = _real(workdir)
    roots, known = _roots()
    return known and not any(real == r or real.startswith(r + os.sep) for r in roots)


def _older_heads(d: dict, workdir: str, since: float) -> Dict[str, dict]:
    """After a lost record: ``{folder: {"heads": [...]}}`` for every worktree
    of ``workdir``'s repository made before the loss that nobody said is
    theirs — each commit it was ever at (its HEAD log). Read from git's own
    files; remembered in the store too, so a folder removed since still
    counts."""
    common = _git(workdir, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return {}
    kept = (d.get("lost") or {}).get("folders")
    kept = dict((kept if isinstance(kept, dict) else {}).get(common) or {})
    found = {f: list(h) for f, h in kept.items() if isinstance(h, list)}
    base = os.path.join(common, "worktrees")
    for name in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        gd = os.path.join(base, name)
        try:
            with open(os.path.join(gd, "gitdir"), encoding="utf-8") as fh:
                dot_git = fh.read().strip()
            folder = _real(os.path.dirname(dot_git))
        except (OSError, ValueError):
            continue
        if not folder or not _made_before(folder, since):
            continue
        shas: List[str] = []
        try:
            with open(
                os.path.join(gd, "logs", "HEAD"), encoding="utf-8", errors="replace"
            ) as fh:
                shas = [ln.split(" ", 2)[1] for ln in fh if ln.count(" ") > 1]
        except OSError:
            pass  # a bare repository keeps no log
        shas.append(_git(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"))
        had = found.setdefault(folder, [])
        had += [s for s in dict.fromkeys(shas) if s.strip("0") and s not in had]
    clone = _main_checkout_of(workdir)
    if clone and not _persons_checkout(clone) and _made_before(clone, since):
        # A workspace MindFlock cloned: what it was at counts the same.
        try:
            with open(
                os.path.join(common, "logs", "HEAD"), encoding="utf-8", errors="replace"
            ) as fh:
                shas = [ln.split(" ", 2)[1] for ln in fh if ln.count(" ") > 1]
        except OSError:
            shas = []
        had = found.setdefault(_real(clone), [])
        had += [s for s in dict.fromkeys(shas) if s.strip("0") and s not in had]
    if any(h != kept.get(f) for f, h in found.items()):
        try:
            with _edit() as cur:
                if isinstance(cur.get("lost"), dict):
                    cur["lost"].setdefault("folders", {})[common] = found
        except Exception as err:  # noqa: BLE001 — what git holds still counts
            _logger.warning("setup trust: couldn't note older folders (%s)", err)
    return {f: {"heads": h} for f, h in found.items() if not _is_own(d, f)}


def _built_on_older(d: dict, workdir: str, since: float, rev: str) -> Dict[str, str]:
    """``{commit: folder}``: each folder from before the loss (:func:`_older_heads`) that ``rev`` in
    ``workdir`` holds unmerged commits of, with those commits: a worktree made after the
    loss from a pull request's branch is no more the person's than the
    folder it came from. What a base branch, or the person's own checkout of
    the repository, already holds is theirs. Can't tell = all of them."""
    real = _real(workdir)
    older = {f: r for f, r in _older_heads(d, workdir, since).items() if f != real}
    of = {s: f for f, r in older.items() for s in r["heads"]}
    if not of or not rev or rev.startswith("-"):
        return {}
    head = _git(workdir, "rev-parse", "--verify", "--quiet", rev + "^{commit}")
    if not head:
        return {}
    try:
        from backend.providers import tree_guard as _tg

        refs = list(_tg.base_refs(workdir))
    except Exception:  # noqa: BLE001 — origin/HEAD still counts
        refs = []
    held = [
        _git(workdir, "rev-parse", "--verify", "--quiet", r + "^{commit}")
        for r in refs + list(_BASE_REFS)
        if r and not r.startswith("-")
    ]
    main = _main_checkout_of(workdir)
    if main and _persons_checkout(main):
        held.append(_git(main, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"))
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(
                ["git", "-C", workdir, "rev-list", head, "--not"]
                + [h for h in held if h]
            ),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=20,
        )
    except Exception:  # noqa: BLE001
        cp = None
    if cp is None or cp.returncode != 0:
        return of
    return {s: of[s] for s in cp.stdout.split() if s in of}


def note_older(workdir: str) -> None:
    """After a lost record, remember what the repository's older worktrees
    hold (:func:`_older_heads`) before one of them is removed. Never raises."""
    try:
        d = _read()
        lost = d.get("lost")
        if isinstance(lost, dict) and workdir and os.path.isdir(workdir):
            _older_heads(d, workdir, float(lost.get("since") or 0))
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't note older folders (%s)", err)


def marks_doubt(
    title: str = "", workdir: str = "", *, ask: bool = True, rev: str = "HEAD"
) -> str:
    """A plain clause when the marks can't settle whether ``title``'s folder
    ``workdir`` is the person's own: the store can't be read (even after
    the repair), or it was lost (:func:`_keep_unreadable`) and the folder,
    one MindFlock made, is older than the loss, while nothing marked
    ``title`` since and the person hasn't said the folder is theirs. A newer
    folder is in doubt when it is built on such an older one
    (:func:`_built_on_older`); another ``rev`` than HEAD is judged by that
    alone. "" otherwise.
    ``ask``: raise the folder's one question (:func:`ask_folder`) when in
    doubt. Never raises."""
    try:
        d = _marks_store()
    except Exception:  # noqa: BLE001
        return _UNREADABLE % _path()
    if d.get("unreadable"):
        return _UNREADABLE % _path()
    lost = d.get("lost")
    if not isinstance(lost, dict):
        return ""
    if title and isinstance(d["untrusted"].get(title), dict):
        return ""  # marked since: the mark decides
    real = _real(workdir)
    if rev == "HEAD" and _is_own(d, real):
        return ""
    try:
        since = float(lost.get("since") or 0)
    except (TypeError, ValueError):
        since = 0.0
    if not since or (rev == "HEAD" and _persons_checkout(workdir)):
        return ""
    why = _LOST % (lost.get("copy") or "?")
    older: Dict[str, str] = {}
    if rev != "HEAD" or not _made_before(workdir, since):
        try:
            older = _built_on_older(d, workdir, since, rev)
        except Exception as err:  # noqa: BLE001 — can't tell
            older = {"unknown": "another folder (%s)" % err}
        if not older:
            return ""
        from backend.worktree_prepare import one_line

        why = _LOST_CHILD % (
            lost.get("copy") or "?",
            one_line(next(iter(older.values()))),
        )
        if rev == "HEAD":
            _note_derived(real, {x: [f, True, why] for x, f in older.items()})
    if ask and rev == "HEAD":
        ask_folder(title, workdir, why, again=True, held=older)
    return why


#: Commits a ``folder`` question names before it counts the rest.
_SHOWN_HELD = 5


def _folder_text(folder: str, held: Iterable[str] = ()) -> str:
    """The question, with the commits of someone else's work the folder holds:
    a yes is to exactly those (its hash covers them all)."""
    from backend.worktree_prepare import shown

    text = "Is the code in %s yours?" % shown(folder)
    held = sorted(set(held))
    if held:
        text += "\nIt holds work from: " + ", ".join(held[:_SHOWN_HELD])
        if len(held) > _SHOWN_HELD:
            text += " and %d more (%s)" % (
                len(held) - _SHOWN_HELD,
                hashlib.sha256(" ".join(held).encode()).hexdigest(),
            )
    return text


def ask_folder(
    title: str,
    folder: str,
    why: str,
    *,
    again: bool = False,
    held: Iterable[str] = (),
) -> Optional[dict]:
    """Raise the one question for ``folder`` ("is the code in it yours?"),
    with ``why`` it is asked; a person's approval clears the doubt for the
    folder for good (:func:`_clear_folder`) — or, with ``held`` (the commits
    of someone else's work it holds), for exactly those: more of it later is
    a new question in the old one's place. Returns the pending request, or
    None when it was answered yes before; ``again``: that yes was about
    something else (another checkout at the path), so it is asked anew.
    Never raises."""
    real = _real(folder)
    if not real:
        return None
    from backend.worktree_prepare import one_line

    held = sorted(set(held))
    text = _folder_text(real, held)
    digest = text_hash(KIND_FOLDER, text)
    try:
        have = folder_request(real)
        if have and have.get("hash") == digest:
            if not title or title in (have.get("sessions") or {}):
                return have
        elif have:
            if not held:
                return have  # it says more than this one would
            with _edit() as d:
                d["pending"].pop(have["id"], None)
            _close_todo(have["id"])
        if again:
            key = repo_key(real)[0]
            if is_approved(key, KIND_FOLDER, digest):
                forget(key, KIND_FOLDER, digest)
        return gate(
            KIND_FOLDER,
            text,
            real,
            title=title,
            wt_path=real,
            why="%s. Is the code in %s yours?" % (one_line(why), one_line(real)),
            folder=real,
            held=held,
        )
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't ask about %s (%s)", real, err)
        return None


def folder_request(folder: str) -> Optional[dict]:
    """The pending ``folder`` question for ``folder``, or None."""
    real = _real(folder)
    if not real:
        return None
    try:
        for req in _read()["pending"].values():
            if (
                isinstance(req, dict)
                and req.get("kind") == KIND_FOLDER
                and req.get("folder") == real
            ):
                return dict(req)
    except Exception:  # noqa: BLE001
        pass
    return None


#: Folders the person said are theirs (kept per home).
MAX_OWN_FOLDERS = 500


def _clear_folder(d: dict, folder: str, held: Iterable[str] = ()) -> None:
    """Inside :func:`_edit`: the person says the code in ``folder`` is
    theirs. The doubt of a lost record goes for it, and so does every mark
    the upgrade gave (:func:`migrate_reviews`) to a session in it, and
    ``held``, the commits of someone else's work the question named."""
    own = [f for f in d.get("own_folders") or [] if f != folder]
    d["own_folders"] = own = (own + [folder])[-MAX_OWN_FOLDERS:]
    made = dict(d.get("own_made") or {}, **{folder: _git_file_time(folder)})
    d["own_made"] = {f: m for f, m in made.items() if f in own}
    marks = d["untrusted"]
    gone = []
    for t in list(marks):
        r = marks[t]
        if (
            isinstance(r, dict)
            and r.get("how") == "upgrade"
            and folder in (r.get("wts") or [])
        ):
            marks.pop(t, None)
            gone.append(t)
    rec = (d.get("derived") or {}).get(folder)
    if isinstance(rec, dict):
        rec["ok"] = sorted(set(rec.get("ok") or []) | set(held))
    _drop_derived(d, gone + ([folder] if not _pending(rec) else []))


def _drop_derived(d: dict, sources: Iterable[str]) -> None:
    """Inside :func:`_edit`: ``sources`` (marked titles, folders) are the
    person's, so what a folder is known to hold of them is too, and what
    others hold of a folder nothing is left to ask about."""
    derived = d.get("derived") or {}
    todo = list(sources)
    while todo:
        by = todo.pop()
        for f, r in list(derived.items()):
            seen = r.get("seen") or {}
            mine = [x for x, t in seen.items() if by and t and t[0] == by]
            for x in mine:
                seen.pop(x)
            if mine and not _pending(r):
                todo.append(f)
            if not seen:
                derived.pop(f)


def _is_own(d: dict, folder: str) -> bool:
    """Whether the person said ``folder`` is theirs — that checkout, not
    another one made at its path since."""
    if not folder or folder not in (d.get("own_folders") or []):
        return False
    made = (d.get("own_made") or {}).get(folder)
    return made is None or made == _git_file_time(folder)


def _tmux_name(title: str) -> str:
    try:
        from backend.session.tmux import tmux as _tmux

        return _tmux.to_mindflock_tmux_name(title)
    except Exception:  # noqa: BLE001
        return ""


def _real(path: str) -> str:
    try:
        return os.path.realpath(path) if path else ""
    except (OSError, ValueError):
        return ""


#: The refs a tree's base branch is read from when nothing names it: what a
#: commit reachable from one of these is, the person already has.
_BASE_REFS = ("refs/remotes/origin/HEAD",)


def _bases_of(path: str, bases: Iterable[str] = ()) -> List[str]:
    """The commits of ``path``'s base branches: ``bases``, by default the
    ones Settings name (a colleague's pull request merged into ``staging`` is
    the person's work there); ``origin/HEAD`` always counts. Raises
    :class:`CantTell`."""
    refs = list(bases)
    if not refs:
        try:
            from backend.providers import tree_guard as _tg

            refs = list(_tg.base_refs(path))
        except Exception:  # noqa: BLE001 — origin/HEAD still counts
            refs = []
    got = (_resolve(path, r) for r in dict.fromkeys(refs + list(_BASE_REFS)))
    return [b for b in got if b]


_CANT_TELL = (
    "MindFlock couldn't read its git history just now, so it can't tell whose "
    "code it holds"
)


def _hits(
    path: str,
    tokens: Iterable[str],
    bases: Iterable[str],
    rev: str = "HEAD",
    log: Iterable[str] = (),
) -> Dict[str, str]:
    """Which of ``tokens`` (commits) the commit ``rev`` in the repository at
    ``path`` is built on, or are themselves in ``log`` (commits the folder
    was at), and no base ref already holds: ``{full name: token}``. One walk
    of the unmerged commits, compared by name here: git is never asked about
    a commit it may not have (a partial clone would ask the network for each).
    Raises :class:`CantTell` when git fails."""
    tokens = set(tokens)
    if not tokens or not path or not os.path.isdir(path):
        return {}
    if not rev or rev.startswith("-"):
        return {}
    short = [t for t in tokens if len(t) < 40]

    def token(sha: str) -> str:
        if sha in tokens:
            return sha
        return next((t for t in short if sha.startswith(t)), "")

    head = _resolve(path, rev)
    if not head and (rev != "HEAD" or (_head_log(_top(path)) and not _unborn(path))):
        raise CantTell("%s didn't resolve" % rev)
    starts = ([head] if head else []) + [x for x in log if token(x)]
    if not starts:
        return {}
    not_in = _bases_of(path, bases)
    return {x: token(x) for x in _unmerged(path, starts, not_in) if token(x)}


def _unborn(path: str) -> bool:
    """Whether HEAD is on a branch that has no commit yet."""
    branch = _git(path, "symbolic-ref", "-q", "HEAD")
    if not branch:
        return False
    try:
        cp = subprocess.run(
            ["git", "-C", path, "show-ref", "--verify", "--quiet", branch],
            env=_gitutil.safe_env(),
            capture_output=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        return False
    return cp.returncode == 1


def _unmerged(path: str, starts: Iterable[str], held: Iterable[str]) -> List[str]:
    """The commits ``starts`` are built on, themselves included, that
    ``held`` doesn't have. Raises :class:`CantTell`."""
    try:
        cp = subprocess.run(
            ["git", "-C", path, "rev-list", "--ignore-missing", "--stdin"],
            env=_gitutil.safe_env(),
            input="\n".join(list(starts) + ["^" + b for b in held]) + "\n",
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as err:  # noqa: BLE001
        raise CantTell(str(err)) from err
    if cp.returncode != 0:
        raise CantTell((cp.stderr or "").strip()[-200:])
    return cp.stdout.split()


#: Folders remembered as built on someone else's work (the oldest drop off).
MAX_DERIVED = 500


def _git_file_time(folder: str) -> float:
    """When ``folder`` became a checkout (its ``.git``), so another one made
    later at the same path isn't taken for it. 0.0 unknown."""
    try:
        g = os.path.join(folder, ".git")
        return os.stat(g if os.path.isfile(g) else g + "/description").st_mtime
    except OSError:
        return 0.0


def _top(folder: str) -> str:
    """The checkout ``folder`` is in (itself, or the nearest one above), or
    ``folder``."""
    d = folder
    while d:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return folder


#: In a checkout's git folder while a rebase is under way.
_REBASING = ("rebase-merge", "rebase-apply")


def _git_dir(folder: str) -> str:
    """The git folder of the checkout ``folder`` (a worktree's own one)."""
    gd = os.path.join(folder, ".git")
    if os.path.isfile(gd):
        with open(gd, encoding="utf-8", errors="replace") as fh:
            gd = os.path.join(folder, fh.read().partition("gitdir:")[2].strip())
    return gd


def _head_log(folder: str) -> List[Tuple[str, str]]:
    """``(commit, what moved HEAD there)`` for every place the checkout
    ``folder`` was at, oldest first, from git's own log of its HEAD; []
    when there is none."""
    try:
        log = os.path.join(_git_dir(folder), "logs", "HEAD")
        with open(log, encoding="utf-8", errors="replace") as fh:
            return [
                (ln.split(" ", 2)[1], ln.partition("\t")[2].strip())
                for ln in fh
                if ln.count(" ") > 1
            ]
    except OSError:
        return []


#: What moves HEAD to a commit that was there before, so not the folder's. A
#: branch name (no space, no colon) or a commit's subject (after the colon)
#: can stand in the line, so each pattern is anchored where neither can be.
_MOVES = re.compile(
    r"(checkout|reset|clone|branch|worktree):"
    r"|(rebase|pull)[^:]* \((start|abort)\):"
    r"|(merge|pull)( [^:(]*)?: Fast-forward$"
)


def _mark_shas(rec: dict) -> List[str]:
    """The commits a mark names."""
    shas = [rec.get("sha")] + list(rec.get("shas_before") or [])
    return [s for s in shas + list(rec.get("heads") or []) if isinstance(s, str) and s]


def _folder_heads(
    folder: str, since: str = "", live: bool = False
) -> Tuple[List[str], List[str]]:
    """``(made, moved)``: the commits HEAD of ``folder`` was at (from the
    first time it was at ``since`` on; "" from the start), those made there
    and those it only moved to. A move can bring in someone else's newer work
    (a reset to a force-pushed branch) as well as the person's, so the asker
    judges it (:func:`_moved_to_own`); where a rebase starts from counts only
    while it is stopped there (``live``: a look now, nothing to remember),
    what it ends in always does."""
    log = _head_log(folder)
    if not log:
        head = _git(folder, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
        return ([head] if head else []), []
    at = next((i for i, (x, _w) in enumerate(log) if x == since), 0)
    made, moved = [], []
    for x, w in log[at:]:
        if not _MOVES.match(w):
            made.append(x)
        elif not re.match(r"(rebase|pull)[^:]* \((start|abort)\):", w):
            moved.append(x)
    # Where it is now counts whatever brought it there.
    gd = _git_dir(folder)
    if live or not any(os.path.exists(os.path.join(gd, r)) for r in _REBASING):
        moved.append(log[-1][0])
    made = list(dict.fromkeys(made))
    return made, [x for x in dict.fromkeys(moved) if x not in made]


def _moved_to_own(path: str, moved: Iterable[str]) -> set:
    """Which of ``moved`` (commits a folder of someone else's work only moved
    to) the person's own checkout of the repository holds: theirs."""
    moved = set(moved)
    main = _main_checkout_of(path)
    if not moved or not main or not _persons_checkout(main):
        return set()
    head = _git(main, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    if not head:
        return set()
    return moved - set(_unmerged(path, moved, [head]))


def _tokens(marks: Dict[str, dict]) -> Dict[str, str]:
    """``{commit: marked title}`` of every mark."""
    out: Dict[str, str] = {}
    for t, r in marks.items():
        for x in _mark_shas(r) if isinstance(r, dict) else ():
            out.setdefault(x, t)
    return out


def _pending(rec) -> Dict[str, list]:
    """What a remembered folder holds that no person said is theirs:
    ``{commit: [marked title or folder, only a question says so, why]}``."""
    if not isinstance(rec, dict) or not isinstance(rec.get("seen"), dict):
        return {}
    ok = set(rec.get("ok") or [])
    return {x: t for x, t in rec["seen"].items() if x not in ok}


#: Commits of someone else's work remembered per folder (answered ones drop
#: off first; unanswered ones never do).
MAX_SEEN = 200


def _note_derived(wt: str, seen: Dict[str, list]) -> dict:
    """Remember that folder ``wt`` holds someone else's work, ``seen``
    (:func:`_pending`'s shape), and return its record. A rebase, an amend or
    a squash there gives the same code new commits, which nothing else could
    know, so nothing git shows ends it: only the person's yes to exactly
    those commits does. Not for the person's own checkout, which moves
    between branches ({}). Never raises."""
    if not os.path.exists(os.path.join(wt, ".git")) or _persons_checkout(wt):
        return {}
    made = _git_file_time(wt)
    head = _git(wt, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")

    def merged(d: dict) -> dict:
        old = (d.get("derived") or {}).get(wt)
        if not isinstance(old, dict) or old.get("made") != made:
            old = {}
        ok = [x for x in old.get("ok") or []]
        both = dict(old.get("seen") or {})
        for x, t in seen.items():
            was = both.get(x)
            both[x] = [t[0], bool(t[1]) and (was is None or bool(was[1])), t[2]]
        for x in [x for x in both if x in ok]:
            if len(both) <= MAX_SEEN:
                break
            if x not in seen:
                both.pop(x)
        since = old.get("since") or head
        # The commits this folder made of it: a tree built on one holds it too.
        here, moved = _folder_heads(wt, since)
        heads = list(dict.fromkeys(list(old.get("heads") or []) + here))
        moved = list(dict.fromkeys(list(old.get("moved") or []) + moved))
        return {
            "seen": both,
            "ok": ok,
            "since": since,
            "heads": heads[-MAX_SEEN:],
            "moved": [x for x in moved if x not in heads][-MAX_SEEN:],
            "made": made,
        }

    rec: dict = {}
    try:
        d = _read()
        rec = merged(d)
        if rec["seen"] and rec != (d.get("derived") or {}).get(wt) and _roots()[1]:
            with _edit() as cur:
                rec = merged(cur)
                derived = cur.setdefault("derived", {})
                derived.pop(wt, None)
                derived[wt] = rec
                # Folders that are gone leave first.
                for f in sorted(derived, key=os.path.isdir):
                    if len(derived) <= MAX_DERIVED:
                        break
                    if f != wt:
                        derived.pop(f)
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't note %s (%s)", wt, err)
    return rec


def _heads_since(folder: str, rec: dict) -> Tuple[List[str], List[str]]:
    """``(made, moved)`` of a remembered folder (:func:`_folder_heads`): what
    was noted, and what its HEAD log holds since."""
    made = [h for h in rec.get("heads") or [] if h]
    moved = [h for h in rec.get("moved") or [] if h]
    if rec.get("made") == _git_file_time(folder):
        more, went = _folder_heads(folder, str(rec.get("since") or ""), live=True)
        made, moved = made + more, moved + went
    return list(dict.fromkeys(made)), [x for x in moved if x not in made]


_BUILT_ON = "it is built on %s, where %s"


def tree_untrusted(
    title: str = "",
    tmux_name: str = "",
    workdir: str = "",
    *,
    bases: Iterable[str] = (),
    rev: str = "HEAD",
    note: bool = False,
    source: str = "",
    skip_upgrade: bool = False,
) -> str:
    """Why the session ``title`` (or tmux session ``tmux_name``) working in
    ``workdir`` works in a tree nobody here vouched for, or "".

    Untrusted when :func:`mark_untrusted` named the title, its tmux name or
    its folder (noted the first time the title is asked about with a folder,
    so a rename, reopen, copy or wake that keeps the folder keeps the mark),
    or when ``rev`` (default ``workdir``'s HEAD) is built on a marked tree's
    commit that no base ref holds yet (``bases``: refs such as
    ``refs/remotes/origin/main``, by default the ones Settings name for the
    repository; ``origin/HEAD`` always counts) — a child
    session, a branch or a Verify checkout made from that tree — or when
    ``source``, the folder the session was made from, is such a tree. A
    commit merged into the base is the person's. ``note``: ``workdir`` is
    the session's own folder (a launch, its install), remembered with its
    HEAD for a title that matched, so a child of the folder after a
    force-push is still known. A store that is there but can't be read is
    repaired first, and answers that it can't tell when it can't be (fail
    closed). One that was LOST is the caller's to ask about
    (:func:`marks_doubt`), for a folder MindFlock made. ``skip_upgrade``:
    leave the marks the upgrade gave (:func:`migrate_reviews`) out, so only
    a real mark answers (the agent guard asks it to tell whether the
    folder's question alone holds a launch). Never raises."""
    d: dict = {}
    try:
        d = _marks_store()
        _reviews_due(d)
        d = _read() if not d.get("unreadable") else d
        marks = d["untrusted"]
    except Exception:  # noqa: BLE001
        marks = None
    wt = _real(workdir)
    if (
        title
        and not wt
        and not tmux_name
        and isinstance(marks, dict)
        and not isinstance(marks.get(title), dict)
        and isinstance(d.get("lost"), dict)
    ):
        # No folder to judge by, and the title's mark may have been in the
        # lost record: it can't be told.
        return _LOST % (d["lost"].get("copy") or "?")
    here = rev == "HEAD" and bool(wt)
    top = _top(wt)
    derived = d.get("derived") if isinstance(d.get("derived"), dict) else {}
    if not isinstance(marks, dict) or not marks:
        unreadable = store_unreadable()
        if unreadable or not (source or derived):
            return unreadable
        marks = {}

    if skip_upgrade:
        marks = {
            t: r
            for t, r in marks.items()
            if not (isinstance(r, dict) and r.get("how") == "upgrade")
        }

    def why(rec) -> str:
        return str((rec or {}).get("why") or "its author is not you")

    def name(t: str) -> str:
        r = marks.get(t)
        return str((r or {}).get("was") or t) if t.startswith(_GONE) else t

    def matched(t: str, rec: dict) -> str:
        known = wt in (rec.get("wts") or [])
        if (note or known) and os.path.isdir(wt) and not t.startswith(_GONE):
            made, moved = _folder_heads(wt)
            have = set(_mark_shas(rec)) | set(rec.get("moved") or [])
            if not known or not have.issuperset(made + moved):
                _note_tree(t, wt, made, moved)
        if rec.get("how") == "upgrade" and wt:
            ask_folder(t, wt, _before_marks(name(t)))
        return why(rec)

    rec = marks.get(title) if title and not title.startswith(_GONE) else None
    if isinstance(rec, dict):
        return matched(title, rec)
    for t, r in marks.items():
        if not isinstance(r, dict):
            continue
        if tmux_name and r.get("tmux") == tmux_name:
            return why(r)
        if wt and wt in (r.get("wts") or []):
            return matched(t, r)
    if wt and (marks or derived):
        from backend.worktree_prepare import one_line

        # Someone else's commits, by marked title, and what each remembered
        # folder made of them since (a rebase gives them new names).
        whose = {
            x: [t, (marks.get(t) or {}).get("how") == "upgrade", ""]
            for x, t in _tokens(marks).items()
        }
        moved_to = set()
        for t, r in marks.items():
            if not isinstance(r, dict):
                continue
            k = [t, r.get("how") == "upgrade", ""]
            went = list(r.get("moved") or [])
            for f in r.get("wts") or []:
                # What the marked session's own folder was at since.
                if f != top and os.path.isdir(f) and not _persons_checkout(f):
                    made, more = _folder_heads(f, live=True)
                    went += more
                    for x in made:
                        whose.setdefault(x, k)
            for x in went:
                if x not in whose:
                    whose[x] = k
                    moved_to.add(x)
        for f, r in derived.items():
            left = _pending(r)
            if skip_upgrade:
                left = {x: v for x, v in left.items() if not v[1]}
            if f != top and left:
                says = next(iter(left.values()))[2]
                soft = all(v[1] for v in left.values())
                k = [f, soft, "it is built on %s: %s" % (one_line(f), says)]
                made, went = _heads_since(f, r)
                for x in made + went:
                    if x not in whose:
                        whose[x] = k
                        if x in went:
                            moved_to.add(x)
        own = here and not (
            os.path.exists(os.path.join(top, ".git")) and _persons_checkout(top)
        )
        log = [x for x, _w in _head_log(top)] if own else []
        hits = {}
        try:
            found = _hits(wt, whose, bases, rev, log)
            for x in _moved_to_own(wt, [x for x in found if x in moved_to]):
                found.pop(x)
        except CantTell as err:
            _logger.warning("setup trust: git didn't answer for %s (%s)", wt, err)
            return _CANT_TELL
        for x, k in found.items():
            t, soft, says = whose[k]
            hits[x] = [t, soft, says or _BUILT_ON % (name(t), why(marks.get(t)))]
        left = dict(hits)
        rec = derived.get(top)
        if own and (hits or isinstance(rec, dict)):
            rec = _note_derived(top, hits)
            left = _pending(rec) or {
                x: t for x, t in hits.items() if x not in (rec.get("ok") or [])
            }
            if skip_upgrade:
                left = {x: t for x, t in left.items() if not t[1]}
        if left:
            said = next((t[2] for x, t in left.items() if x in hits), "")
            said = said or next(iter(left.values()))[2]
            if own:
                # While it is plainly built on a marked commit, that answers;
                # anything else it holds only the person can settle.
                try:
                    plain = _hits(wt, left, bases)
                except CantTell:
                    return said
                if any(x not in plain or t[0] in derived for x, t in left.items()):
                    ask_folder("", top, said, again=True, held=_pending(rec))
            return said
    src = _real(source)
    if src and src != wt:
        src_why = tree_untrusted(workdir=src, skip_upgrade=skip_upgrade)
        if src_why:
            from backend.worktree_prepare import one_line

            return "it was made from %s, where %s" % (one_line(src), src_why)
    return ""


#: Folders (and their commits) remembered per marked tree (the oldest drop
#: off).
MAX_TREE_DIRS = 20


def _note_tree(
    title: str, wt: str, made: Iterable[str] = (), moved: Iterable[str] = ()
) -> None:
    """Remember folder ``wt`` (and the commits its HEAD was at,
    :func:`_folder_heads`) with the mark of ``title``: a session in the
    folder keeps the mark, and a tree built on any commit the folder was ever
    at is known (a pull request force-pushed after its worktree was made).
    Earlier ones are kept."""

    def more(old, new) -> List[str]:
        out = [h for h in old or [] if isinstance(h, str) and h not in new]
        return (out + list(new))[-MAX_SEEN:]

    try:
        with _edit() as d:
            rec = d["untrusted"].get(title)
            if not isinstance(rec, dict):
                return
            wts = [w for w in rec.get("wts") or [] if isinstance(w, str) and w != wt]
            wts.append(wt)
            rec["wts"] = wts[-MAX_TREE_DIRS:]
            if made:
                rec["heads"] = more(rec.get("heads"), list(made))
            if moved:
                rec["moved"] = more(rec.get("moved"), list(moved))
    except Exception as err:  # noqa: BLE001
        _logger.warning("setup trust: couldn't note %s's folder (%s)", title, err)


# ----------------------------------------------------------------- migration


MIGRATED_SESSIONS = "migrated_at"
MIGRATED_WORKSPACES = "workspaces_migrated_at"
MIGRATED_REVIEWS = "reviews_marked_at"

#: How an earlier MindFlock titled a pull request review session
#: (``pr_review.session_title``: ``pr-<repo name>-<number>``).
_REVIEW_TITLE = re.compile(r"^pr-[A-Za-z0-9._-]+-[0-9]+$")
_BEFORE_MARKS = "it was made before MindFlock recorded whose pull request it is"


def _before_marks(title: str) -> str:
    return "%s was made before MindFlock recorded whose pull request it is" % title


def migrated() -> bool:
    return bool(_read().get(MIGRATED_SESSIONS))


def migrate(worktrees: Iterable[tuple]) -> List[dict]:
    """Once per home: approve what was already running before this module
    existed. ``worktrees`` = ``(title, repo_path, wt_path[, provisioned])`` of
    every session (live or closed) MindFlock knows. For each worktree whose
    setup status ran the repository's current ``setup_commands`` (they open
    its recorded command list), and whose check status recorded a
    ``check_command`` run, that exact text is approved with ``how:
    "migrated"``; so is a provisioned workspace's
    :data:`PRECOMMIT_SCRIPT` (provisioning ran it unasked every time).
    Returns the approvals made; a second call is a no-op. Also marks the
    pull request reviews an earlier MindFlock made (:func:`migrate_reviews`,
    once per home, whatever this home's approvals migration did before)."""
    worktrees = list(worktrees)
    try:
        migrate_reviews(worktrees)
    except Exception as err:  # noqa: BLE001 — retried at the next start
        _logger.warning("setup trust: couldn't mark earlier reviews (%s)", err)
    return _migrate(worktrees, MIGRATED_SESSIONS)


def migrate_reviews(worktrees: Iterable[tuple]) -> List[str]:
    """Once per home: every session (``(title, repo_path, wt_path, …)``)
    that an earlier MindFlock made as a pull request review — titled
    ``pr-<repo>-<number>`` — and that isn't marked nor recorded as the
    person's own review (:func:`clear_untrusted`) gets the mark, with its
    folder and its commit (so a child of it is known too): such sessions
    recorded no author, so nothing proves the pull request is the
    person's. Each folder's one question (:func:`ask_folder`) asks; a yes
    takes the mark away. Reads nothing over the network. Returns the titles
    marked."""
    if _read().get(MIGRATED_REVIEWS):
        return []
    rows = []
    for row in worktrees:
        title, wt = str(row[0] or ""), str(row[2] or "") if len(row) > 2 else ""
        if _REVIEW_TITLE.match(title) and wt and os.path.isdir(wt):
            rows.append((title, _real(wt), _git(wt, "rev-parse", "HEAD")))
    marked: List[Tuple[str, str]] = []
    with _edit() as d:
        if d.get(MIGRATED_REVIEWS):
            return []
        own = set(d.get("own_reviews") or [])
        for title, wt, head in rows:
            if title in d["untrusted"] or title in own:
                continue
            rec = {"why": _BEFORE_MARKS, "at": time.time(), "how": "upgrade"}
            tmux_name = _tmux_name(title)
            if tmux_name:
                rec["tmux"] = tmux_name
            if head and all(c in "0123456789abcdef" for c in head):
                rec["sha"] = head
            rec["wts"] = [wt]
            d["untrusted"][title] = rec
            marked.append((title, wt))
        while len(d["untrusted"]) > MAX_UNTRUSTED:
            d["untrusted"].pop(next(iter(d["untrusted"])))
        d[MIGRATED_REVIEWS] = time.time()
    for title, wt in marked:
        _logger.warning(
            "setup trust: %s is a pull request review made before MindFlock "
            "recorded authors; its agent and installs wait until you say the "
            "code in %s is yours",
            title,
            wt,
        )
        ask_folder(title, wt, _before_marks(title))
    return [t for t, _w in marked]


_REVIEWS_BUSY = threading.local()


def _reviews_due(d: dict) -> None:
    """Mark the earlier reviews before the first launch looks at the marks
    (the server's own migration task may not have run yet): only in the
    server, once per home, never under ``MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE=0``."""
    if d.get(MIGRATED_REVIEWS) or d.get("unreadable"):
        return
    if os.environ.get("MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE", "1") == "0":
        return
    if getattr(_REVIEWS_BUSY, "on", False):
        return
    srv = sys.modules.get("backend.web.server")
    if srv is None or getattr(srv, "ENGINE", None) is None:
        return
    _REVIEWS_BUSY.on = True
    try:
        migrate_reviews(known_worktrees(srv))
    except Exception as err:  # noqa: BLE001 — retried at the next look
        _logger.warning("setup trust: couldn't mark earlier reviews (%s)", err)
    finally:
        _REVIEWS_BUSY.on = False


def migrate_workspaces(
    roots: Optional[List[str]] = None, exclude: Iterable[str] = ()
) -> List[dict]:
    """Once per home: approve the provisioning script of every provisioned
    checkout still on disk (:func:`provisioned_workspaces` under
    :func:`provisioning_roots`) — provisioning ran it unasked before this
    gate existed. Covers a repository unattended ticket intake provisions
    whose sessions are all gone, so its next ticket doesn't stall on the
    upgrade. Needs no server, so the pipeline's own process can run it.
    ``exclude``: checkouts NOT to count (the one being gated right now)."""
    rows = [
        ("", wt, wt, True)
        for wt in provisioned_workspaces(
            provisioning_roots() if roots is None else roots
        )
    ]
    return _migrate(rows, MIGRATED_WORKSPACES, exclude, kinds=(KIND_SCRIPT,))


def ensure_migrated(wt_path: str = "") -> None:
    """Run what's left of the upgrade before the first gate decides, in
    whichever process gates first: the ticket pipeline runs apart from the
    server, and a check can be started seconds after boot — before the
    server's own migration task got there, an already-trusted repository
    would otherwise wait. ``wt_path`` (the checkout being gated) never counts
    as evidence. The session half needs the server's engine, so only the
    server process runs it. ``MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE=0`` turns
    this off (the test suite does)."""
    if os.environ.get("MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE", "1") == "0":
        return
    try:
        d = _read()
        skip = [wt_path] if wt_path else []
        if not d.get(MIGRATED_WORKSPACES):
            migrate_workspaces(exclude=skip)
        if not d.get(MIGRATED_SESSIONS):
            srv = sys.modules.get("backend.web.server")
            if srv is not None and getattr(srv, "ENGINE", None) is not None:
                _migrate(known_worktrees(srv), MIGRATED_SESSIONS, skip)
        _reviews_due(d)
    except Exception as err:  # noqa: BLE001 — unmigrated = it asks
        _logger.warning("setup trust: upgrade check failed (%s)", err)


def _migrate(
    worktrees: Iterable[tuple],
    marker: str,
    exclude: Iterable[str] = (),
    kinds: Optional[Tuple[str, ...]] = None,
) -> List[dict]:
    from backend.web.core import worktree_setup as _wts

    if _read().get(marker):
        return []
    skip = {os.path.realpath(e) for e in exclude if e}
    made: List[dict] = []
    seen = set()
    for row in worktrees:
        title, repo_path, wt = row[0], row[1], row[2]
        provisioned = bool(row[3]) if len(row) > 3 else False
        if not wt or not os.path.isdir(wt) or os.path.realpath(wt) in skip:
            continue
        try:
            found = _ran_before(_wts, wt)
            if provisioned:
                text = script_text(wt)
                if text:
                    found.append((KIND_SCRIPT, text))
        except Exception:  # noqa: BLE001
            continue
        for kind, text in found:
            if kinds is not None and kind not in kinds:
                continue
            key, label = repo_key(repo_path or wt)
            digest = text_hash(kind, text)
            if not key or (key, kind, digest) in seen:
                continue
            seen.add((key, kind, digest))
            made.append(
                {
                    "repo": key,
                    "repo_label": label,
                    "kind": kind,
                    "hash": digest,
                    "text": text,
                    "at": time.time(),
                    "how": "migrated",
                    "by": "upgrade",
                    "session": title,
                    "where": wt,
                }
            )
    with _edit() as d:
        if d.get(marker):
            return []
        for entry in made:
            _remember(
                d,
                entry["repo"],
                entry["kind"],
                entry["hash"],
                {
                    k: v
                    for k, v in entry.items()
                    if k not in ("repo", "repo_label", "kind")
                },
            )
        d[marker] = time.time()
    for entry in made:
        _logger.warning(
            "setup trust: approved %s's %s commands on upgrade because %s was "
            "already running them (%s): %s",
            entry["repo_label"],
            entry["kind"],
            (
                "session %r" % entry["session"]
                if entry["session"]
                else "the provisioned workspace %s" % entry["where"]
            ),
            entry["hash"][:12],
            _one_line(entry["text"].replace("\n", " ; ")),
        )
    return made


def _ran_before(wts, wt: str) -> List[Tuple[str, str]]:
    """What the worktree's status files say already ran there, matched
    against the text its ``.mindflock.toml`` declares now."""
    out: List[Tuple[str, str]] = []
    cfg = wts.load_config(wt)
    st = wts.setup_status(wt) or {}
    ran = [str(c) for c in st.get("commands") or []]
    declared = list(cfg.setup_commands or [])
    if (
        declared
        and st.get("state") in ("ok", "failed", "running")
        and (ran[: len(declared)] == declared)
    ):
        out.append((KIND_SETUP, setup_text(declared)))
    ck = wts.check_status(wt) or {}
    command = ck.get("command")
    command = check_text(command) if isinstance(command, str) else command
    if (
        isinstance(command, str)
        and command.strip()
        and ck.get("state")
        in (
            "ok",
            "failed",
            "running",
        )
    ):
        out.append((KIND_CHECK, command))
    return out


def script_text(directory: str, name: str = PRECOMMIT_SCRIPT) -> str:
    """The approved-text form of a repository script: its name, a newline,
    its content ("" when there is no such file or it can't be read)."""
    p = os.path.join(directory or "", name)
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, encoding="utf-8", errors="surrogateescape") as f:
            return "%s\n%s" % (name, f.read(1024 * 1024))
    except OSError:
        return ""


# ------------------------------------------------------ to-do item + events

_WHAT = {
    KIND_SETUP: "these setup commands",
    KIND_CHECK: "this check command",
    KIND_SCRIPT: "this script",
    KIND_INSTALL: "a dependency install",
    KIND_AGENT: "an agent in a folder whose configuration it runs",
    KIND_FOLDER: "work in a folder it can't tell is yours",
    KIND_COMMAND: "a command in a folder whose code isn't yours",
}


def _one_line(text) -> str:
    from backend.worktree_prepare import one_line

    return one_line(text)


def _visible(text) -> str:
    """A multi-line text (a script, a configuration file, an approval text)
    as it is shown: its lines kept, every other control character on each
    written as its escape, so nothing in it hides or fakes a line."""
    return "\n".join(_one_line(ln) for ln in str(text or "").split("\n"))


def describe(req: dict) -> str:
    if req.get("kind") in (
        KIND_INSTALL,
        KIND_AGENT,
        KIND_FOLDER,
        KIND_COMMAND,
    ) and req.get("why"):
        return _one_line(req["why"])
    return "%s asks MindFlock to run %s you haven't approved" % (
        _one_line(req.get("repo_label") or "A repository"),
        _WHAT.get(str(req.get("kind")), "commands"),
    )


def _raise_todo(req: dict, title: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        text = _visible(req.get("text", "")[:4000])
        if req.get("kind") == KIND_FOLDER:
            details = (
                "%s Approving tells MindFlock the code there is yours: its "
                "agents and installs run as for your own work from then on. "
                "Declining leaves them switched off." % describe(req)
            )
        elif req.get("kind") == KIND_AGENT:
            details = (
                "%s Approving starts it as usual, and it then runs what those "
                "files tell it to; declining leaves it unstarted.\n\n```\n%s\n```"
                % (describe(req), text)
            )
        elif req.get("kind") == KIND_COMMAND:
            details = (
                "%s Nothing of it has run. Approving runs the command below "
                "there (a route stop goes on by itself; a schedule's precheck "
                "or a setup runs the next time it is due); declining leaves "
                "it unrun.\n\n```\n%s\n```" % (describe(req), text)
            )
        elif req.get("kind") == KIND_INSTALL:
            details = (
                "%s Approving runs the full install below in the session's "
                "folder; declining leaves it as it is.\n\n```\n%s\n```"
                % (describe(req), text)
            )
        else:
            details = (
                "From the repository (%s). Nothing of it has run; the "
                "session waits (its queued prompts are held) until you approve "
                "or decline it on the session card.\n\n```\n%s\n```"
                % (
                    (
                        PRECOMMIT_SCRIPT
                        if req.get("kind") == KIND_SCRIPT
                        else ".mindflock.toml"
                    ),
                    text,
                )
            )
        _todos.add_items(
            [
                {
                    "text": "Approve or decline: " + describe(req),
                    "details": details,
                    "kind": "needs_you",
                    "priority": "high",
                    "session": title or "",
                    "source": "setup-trust",
                    "key": TODO_KEY + req["id"],
                }
            ]
        )
    except Exception as err:  # noqa: BLE001 — the status still says it
        _logger.warning("setup trust: couldn't add the To-do item (%s)", err)


def _close_todo(pid: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        for item in _todos.list_items():
            if (
                isinstance(item, dict)
                and not item.get("done")
                and item.get("key") == TODO_KEY + pid
            ):
                _todos.patch_item(item["id"], {"done": True})
    except Exception:  # noqa: BLE001
        pass


def _emit(title: str, new: str, req: dict) -> None:
    try:
        from backend.web.core import events as _events

        _events.BUS.emit(
            EVENT,
            session=title or "",
            new=new,
            data=public(req),
        )
    except Exception:  # noqa: BLE001
        pass


def public(req: dict) -> dict:
    """A request as the UI, the setup status and the Needs you card carry it.

    Beyond the text and its hash: ``session`` (the first session that waits
    on it, "" when only a folder does), ``folder`` (where it would run, as
    shown), ``program`` (the agent a ``agent`` request would start),
    ``whose`` (whose pull request the code is, when MindFlock knows: the
    clause :func:`mark_untrusted` recorded) and ``routes`` (the route stops
    parked on it: ``[{session, flight, step}]``). Every value a tree shaped
    is shown with its control characters escaped (:func:`_one_line`)."""
    sessions = req.get("sessions") if isinstance(req.get("sessions"), dict) else {}
    titles = [t for t in sessions if not str(t).startswith("path:")]
    first = titles[0] if titles else ""
    rec0 = sessions.get(first) if first else None
    if not isinstance(rec0, dict):
        rec0 = next((r for r in sessions.values() if isinstance(r, dict)), {})
    folder = str(req.get("folder") or rec0.get("wt") or rec0.get("repo_path") or "")
    whose = ""
    for t in titles[:3]:
        why = untrusted_why(t)
        if "pull request" in why:
            whose = why
            break
    routes = [
        {"session": t, "flight": str(r["flight"]), "step": str(r["step"])}
        for t, r in sessions.items()
        if isinstance(r, dict) and r.get("flight") and r.get("step")
    ]
    return {
        "id": req.get("id", ""),
        "repo": req.get("repo_label") or req.get("repo") or "",
        "kind": req.get("kind", ""),
        "hash": req.get("hash", ""),
        "text": _visible(req.get("text", "")),
        "first_seen": req.get("first_seen"),
        "sessions": sorted(sessions.keys()),
        "session": first,
        "summary": describe(req),
        "why": _one_line(req.get("why", "")),
        "folder": _one_line(folder),
        "program": _one_line(rec0.get("program") or ""),
        "whose": _one_line(whose),
        "routes": routes,
    }


#: The per-session index :func:`waits_row` reads: (store mtime, size) → map.
_INDEX: Dict[str, object] = {"stamp": None, "map": {}}


def _index() -> Dict[str, dict]:
    """``{title: {id, kind}}``: the oldest open request each session waits
    on. Read again only when the store file changed (the rows ask for it on
    every publish)."""
    try:
        path = _path()
        st = os.stat(path)
        stamp = stat_sig(st, path)
    except OSError:
        stamp = None
    with _LOCK:
        if _INDEX["stamp"] == stamp and stamp is not None:
            return _INDEX["map"]  # type: ignore[return-value]
    out: Dict[str, dict] = {}
    if stamp is not None:
        for req in pending_list():
            for who in req.get("sessions") or {}:
                if str(who).startswith("path:") or who in out:
                    continue
                out[who] = {"id": str(req.get("id") or ""), "kind": req.get("kind", "")}
    with _LOCK:
        _INDEX["stamp"], _INDEX["map"] = stamp, out
    return out


def waits_row(title: str) -> Optional[dict]:
    """``{id, kind}`` of the open request session ``title`` waits on (its
    row's ``approval``: "Waits for your approval" on every surface), or None.
    Never raises."""
    if not title:
        return None
    try:
        got = _index().get(title)
    except Exception:  # noqa: BLE001
        return None
    return dict(got) if got else None


def withdraw(pid: str, who: str) -> Optional[dict]:
    """Session ``who`` stops waiting on request ``pid`` (its route stop was
    skipped): nothing runs and nothing is declined for the others that wait
    on it. When nobody waits any more the request goes (its To-do closes).
    → the request as it was, or None when unknown."""
    with _edit() as d:
        req = d["pending"].get(pid)
        if not isinstance(req, dict):
            return None
        before = dict(req)
        sessions = req.get("sessions") if isinstance(req.get("sessions"), dict) else {}
        sessions.pop(who, None)
        empty = not sessions
        if empty:
            d["pending"].pop(pid, None)
    if empty:
        _close_todo(pid)
    _emit(who, "withdrawn", before)
    return before


# ------------------------------------------------- server glue (srv = server)


_SCAN_DEPTH = 3
_SCAN_MAX_DIRS = 2000


def provisioning_roots() -> List[str]:
    """:func:`_roots`, those that resolve."""
    return _roots()[0]


def _roots() -> Tuple[List[str], bool]:
    """Where MindFlock's two provisioning paths put their checkouts: a
    session's (``session/provisioned.default_workspace_dir``) and unattended
    ticket intake's (the pipeline config's ``workspace_dir``, which falls back
    to ``./workspaces`` under the server's directory). Each one only if it
    resolves; duplicates dropped; and whether both could be read.
    ``MINDFLOCK_PROVISIONING_ROOTS`` (``os.pathsep``-separated) replaces both
    (the test suite sets it)."""
    known = True
    env = os.environ.get("MINDFLOCK_PROVISIONING_ROOTS")
    if env is not None:
        out = [r for r in env.split(os.pathsep) if r]
    else:
        out, known = _configured_roots()
    seen, roots = set(), []
    for r in out:
        real = os.path.realpath(os.path.abspath(r))
        if real not in seen and os.path.isdir(real):
            seen.add(real)
            roots.append(real)
    return roots, known


def _configured_roots() -> Tuple[List[str], bool]:
    out: List[str] = []
    known = True
    try:
        from backend.session import provisioned as _prov

        out.append(str(_prov.default_workspace_dir()))
    except Exception:  # noqa: BLE001
        known = False
    try:
        from backend.ticket_ingestion import config as _icfg

        out.append(str(_icfg.load_config().workspace_dir))
    except ModuleNotFoundError:
        pass  # installed without ticket intake: it makes no checkouts
    except Exception as err:  # noqa: BLE001 — a config file with a mistake in it
        known = False
        _logger.warning(
            "setup trust: the ticket configuration can't be read (%s): no folder "
            "counts as your own checkout until it is fixed",
            err,
        )
    return out, known


def provisioned_workspaces(roots: List[str]) -> List[str]:
    """Every checkout under ``roots`` that holds the provisioning script —
    each one was provisioned before this gate existed, which ran the script
    unasked, so it is evidence the script already ran. A clone's folder can
    be nested (``<dir>/<branch>`` with a ``/`` in the branch): looked for up
    to three levels down, never inside a checkout, at most 2000 folders."""
    found: List[str] = []
    budget = [_SCAN_MAX_DIRS]

    def walk(d: str, depth: int) -> None:
        if budget[0] <= 0:
            return
        budget[0] -= 1
        if os.path.exists(os.path.join(d, ".git")):
            if os.path.isfile(os.path.join(d, PRECOMMIT_SCRIPT)):
                found.append(d)
            return
        if depth >= _SCAN_DEPTH:
            return
        try:
            names = sorted(os.listdir(d))
        except OSError:
            return
        for n in names:
            sub = os.path.join(d, n)
            if not n.startswith(".") and os.path.isdir(sub) and not os.path.islink(sub):
                walk(sub, depth + 1)

    for r in roots:
        walk(r, 0)
    return found


def known_worktrees(srv) -> List[tuple]:
    """``(title, repo_path, wt_path, provisioned)`` of every live session and
    every Recently closed entry — what :func:`migrate` looks at."""
    rows: List[tuple] = []
    try:
        insts = list(srv.ENGINE.instances.items())
    except Exception:  # noqa: BLE001
        insts = []
    for title, inst in insts:
        try:
            wt = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001
            wt = ""
        rows.append(
            (
                title,
                getattr(inst, "Path", "") or wt,
                wt,
                bool(getattr(inst, "Provisioned", False)),
            )
        )
    try:
        closed = list(srv._load_recently_closed())
    except Exception:  # noqa: BLE001
        closed = []
    for e in closed:
        if isinstance(e, dict) and e.get("folder"):
            rows.append(
                (
                    str(e.get("title") or ""),
                    str(e.get("repo") or ""),
                    str(e.get("folder") or ""),
                    bool(e.get("provisioned")),
                )
            )
    return rows


#: What an approval of a "wants to run" request is called after the
#: project's name, for the line said after it ("acme-api setup is running").
_APPROVED_NAMES = {KIND_SETUP: "setup", KIND_CHECK: "check", KIND_SCRIPT: "script"}


def approved_said(req: dict, resumed: List[str]) -> str:
    """The line said after the person approved ``req`` (the toast, the phone,
    Your answers): what happened, with the project's name, not the button's
    small print again. Running only when :func:`resume` started something,
    else only that it is approved (short: a toast shows two lines). "" for
    a kind this does not word (the caller keeps the button's effect). Pure."""
    name = _APPROVED_NAMES.get(str(req.get("kind") or ""))
    if not name:
        return ""
    # The repository's own name: the last part of its label (a forge's
    # "owner/acme-api", or the main checkout's path).
    label = str(req.get("repo_label") or "") or re.sub(
        r"^(?:origin|path):", "", str(req.get("repo") or "")
    )
    repo = os.path.basename(label.rstrip("/\\"))
    what = ("%s %s" % (repo, name)) if repo else "The " + name
    if resumed:
        return "%s is running" % what
    return "%s is approved" % what


def resume(srv, req: dict) -> List[str]:
    """Run what waited on an approved request, in every worktree that waited
    (still waiting, still there). Returns the sessions resumed. Blocking:
    call it off the event loop."""
    from backend.web.core import worktree_setup as _wts

    done: List[str] = []
    kind = req.get("kind")
    done += _folder_answered(req, True)
    for who, rec in (req.get("sessions") or {}).items():
        rec = rec if isinstance(rec, dict) else {}
        wt = str(rec.get("wt") or "")
        repo_path = str(rec.get("repo_path") or "") or wt
        title = "" if who.startswith("path:") else who
        if kind == KIND_AGENT:
            # The held launch line is waiting on its state file: it starts the
            # agent as usual the moment the file says approved — only when
            # the folder still holds what was approved.
            from backend.providers import tree_guard as _tg

            # Only what was approved starts: the folder is read again first
            # (tree_guard.release re-asks when it changed since the request).
            if _tg.release(
                str(rec.get("hold") or ""), _tg.APPROVED, str(req.get("hash") or "")
            ):
                done.append(who)
            continue
        if not wt or not os.path.isdir(wt):
            continue
        try:
            if kind == KIND_COMMAND:
                # A route stop parked on it goes on (its start asks again, so
                # content changed since asks anew). Anything else that waited
                # (a schedule's precheck, a setup) runs when next due.
                if rec.get("flight") and rec.get("step"):
                    from backend.web.core import flight_driver as _fd

                    if _fd.command_answered(
                        str(rec["flight"]), str(rec["step"]), True, req.get("id", "")
                    ):
                        done.append(who)
                continue
            if kind == KIND_SETUP:
                st = _wts.setup_status(wt) or {}
                if st.get("state") != "approval":
                    continue
                cfg = _wts.load_setup_config(repo_path, repo_path)
                if _wts.start_setup(title, repo_path, wt, cfg, resume=True):
                    done.append(who)
            elif kind == KIND_CHECK:
                st = _wts.check_status(wt) or {}
                if st.get("state") != "approval":
                    continue
                command = _wts.load_config(wt).check_command
                if command and _wts.start_check(title, wt, command):
                    done.append(who)
            elif kind == KIND_INSTALL and rec.get("provision"):
                from pathlib import Path

                from backend.session import provisioned as _prov

                threading.Thread(
                    target=_prov.resume_held_install,
                    args=(Path(wt), list(rec.get("commands") or []), title),
                    name="mindflock-approved-install",
                    daemon=True,
                ).start()
                done.append(who)
            elif kind in (KIND_INSTALL, KIND_FOLDER):
                st = _wts.setup_status(wt) or {}
                if st.get("state") != "approval":
                    continue
                cfg = _wts.load_setup_config(repo_path, repo_path)
                if _wts.start_setup(title, repo_path, wt, cfg, resume=True):
                    done.append(who)
            elif kind == KIND_SCRIPT:
                from pathlib import Path

                if not _still_as_approved(req, rec, wt, repo_path, title):
                    continue

                from backend.session import provisioned as _prov

                threading.Thread(
                    target=_prov.run_precommit_script,
                    args=(Path(wt),),
                    name="mindflock-approved-script",
                    daemon=True,
                ).start()
                done.append(who)
        except Exception as err:  # noqa: BLE001 — one bad worktree never stops the rest
            _logger.warning("setup trust: couldn't resume %s (%s)", who, err)
    return done


def _current_text(kind: str, rec: dict, wt: str) -> Optional[str]:
    """The text a request of ``kind`` would show for folder ``wt`` now, or
    None when it can't be worked out (the release then waits)."""
    if kind == KIND_SCRIPT:
        if not (wt and os.path.isdir(wt)):
            return None
        return pinned_text(script_text(wt), "", wt)
    return None


def _still_as_approved(
    req: dict, rec: dict, wt: str, repo_path: str, title: str
) -> bool:
    """Whether folder ``wt`` still holds exactly what request ``req`` approved
    (its text is worked out again, now). When it moved, a new request asks
    for the new text and nothing is released. Kinds whose resume works the
    text out again by itself (setup, check, install; an agent:
    ``tree_guard.release``) pass."""
    kind = str(req.get("kind") or "")
    if kind != KIND_SCRIPT:
        return True
    try:
        text = _current_text(kind, rec, wt)
    except Exception as err:  # noqa: BLE001 — unsure = keep waiting
        _logger.warning("setup trust: couldn't check %s again (%s)", wt, err)
        text = None
    if text is not None and text_hash(kind, text) == req.get("hash"):
        return True
    _logger.info(
        "setup trust: %s changed after it was approved; asking again", wt or title
    )
    if text is not None:
        gate(
            kind,
            text,
            repo_path or wt,
            title=title,
            wt_path=wt,
            why=str(req.get("why") or ""),
            extra={k: v for k, v in rec.items() if k not in ("wt", "repo_path")},
        )
    return False


def _folder_answered(req: dict, yes: bool) -> List[str]:
    """The answer to a ``folder`` question decides every agent held on it,
    whichever session raised it (``tree_guard.folder_answered``). Returns the
    titles of the sessions whose agent was decided."""
    if req.get("kind") != KIND_FOLDER or not req.get("folder"):
        return []
    from backend.providers import tree_guard as _tg

    names = _tg.folder_answered(str(req["folder"]), yes)
    return [str(_tg.read_meta(n).get("title") or n) for n in names]


def decline_waiting(req: dict) -> List[str]:
    """Mark every worktree that waited on a declined request as declined."""
    from backend.web.core import worktree_setup as _wts

    out: List[str] = _folder_answered(req, False)
    for who, rec in (req.get("sessions") or {}).items():
        if req.get("kind") == KIND_AGENT and isinstance(rec, dict):
            from backend.providers import tree_guard as _tg

            if _tg.release(str(rec.get("hold") or ""), _tg.DECLINED):
                out.append(who)
            continue
        if (
            req.get("kind") == KIND_COMMAND
            and isinstance(rec, dict)
            and rec.get("flight")
            and rec.get("step")
        ):
            # Declined: the route stops, as a person's Stop does.
            try:
                from backend.web.core import flight_driver as _fd

                if _fd.command_answered(
                    str(rec["flight"]), str(rec["step"]), False, req.get("id", "")
                ):
                    out.append(who)
            except Exception as err:  # noqa: BLE001
                _logger.warning("setup trust: couldn't stop %s (%s)", who, err)
            continue
        wt = str((rec or {}).get("wt") or "") if isinstance(rec, dict) else ""
        if not wt:
            continue
        try:
            if req.get("kind") in (
                KIND_SETUP,
                KIND_INSTALL,
                KIND_FOLDER,
            ) and _wts.decline_setup(wt):
                out.append(who)
            elif req.get("kind") == KIND_CHECK and _wts.decline_check(wt):
                out.append(who)
        except Exception:  # noqa: BLE001
            continue
    return out
