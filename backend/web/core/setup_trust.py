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
branches that carry different (approved) versions never asks again. The
idea is Orca's (``created-worktree-setup-trust.ts``); this is MindFlock's own
version of it, keyed per repository and per kind (``setup`` | ``check``).

Until the text is approved the worktree is still created, nothing of the
repository's runs, and the session says so: its setup status reads
``state: "approval"`` with the command text (``approval``), queued prompts are
held (as for any declared setup), a person's To-do item ("needs you") names
the repository and the commands, and ``session.setup_approval`` goes over the
event bus. Approving runs what was waiting; declining leaves it unrun.

What needs no approval:

* commands the person typed into MindFlock's own Settings (the
  ``repository.worktree_setup`` block, ``config.toml``) — they are theirs;
* the automatic preparation (pin files, a lockfile's install) — MindFlock's
  own fixed recipe, not text from the repository;
* a repository whose ``.mindflock.toml`` names no commands.

**Who may approve.** Only a person: the approve route
(``POST /api/setup-trust/approve``) answers 403 unless
:func:`backend.web.core.auth.may_configure` says the request is the person at
this device (never relayed by another MindFlock, never a guest link), and no
MCP tool reaches it — the same split as the other things only the owner
changes. :func:`approve` itself stamps ``by``; nothing in the engine calls it.

**Migration** (:func:`migrate`, once, at the first start of a server that has
this module): every live or closed session's worktree whose setup status or
check status shows the repository's commands were ALREADY being run gets
that exact text approved, with ``how: "migrated"`` and a log line naming the
session. Nobody's running fleet stops; a repository that never ran its
commands before, or changes them afterwards, asks.

The store is ``<config>/setup_trust.json`` (shared by every server on this
home, written under a file lock).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import subprocess
import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterable, List, Optional, Tuple

from backend import config
from backend.fsutil import atomic_write_json

_logger = logging.getLogger(__name__)

STORE_NAME = "setup_trust.json"
KIND_SETUP = "setup"
KIND_CHECK = "check"
#: A repository script MindFlock runs by a fixed name in provisioned
#: workspaces (``auto_fix_precommit_hook.py``): its file text is approved.
KIND_SCRIPT = "script"
KINDS = (KIND_SETUP, KIND_CHECK, KIND_SCRIPT)
#: The script :data:`KIND_SCRIPT` covers.
PRECOMMIT_SCRIPT = "auto_fix_precommit_hook.py"

#: Approvals remembered per repository and kind (the oldest drop off).
MAX_APPROVALS = 50
#: Pending requests kept at most (the oldest drop off; each is tiny).
MAX_PENDING = 200
#: Sessions a pending request remembers (the ones to resume on approval).
MAX_WAITING = 50

#: The To-do item key prefix (one open item per pending request).
TODO_KEY = "setup-approval:"
#: The event a change of approval state emits (``new``: waiting | approved |
#: declined; ``data``: the request).
EVENT = "session.setup_approval"

_LOCK = threading.Lock()


# --------------------------------------------------------------------- store


def _path() -> str:
    """``$MINDFLOCK_SETUP_TRUST_FILE`` (tests, a scratch server), else
    ``<config>/setup_trust.json``."""
    override = os.environ.get("MINDFLOCK_SETUP_TRUST_FILE", "").strip()
    if override:
        return override
    return os.path.join(config.GetConfigDir(), STORE_NAME)


def _empty() -> dict:
    return {"version": 1, "migrated_at": None, "repos": {}, "pending": {}}


def _load() -> dict:
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(d, dict):
        return _empty()
    out = _empty()
    for marker in ("migrated_at", "workspaces_migrated_at"):
        out[marker] = d.get(marker)
    if isinstance(d.get("repos"), dict):
        out["repos"] = d["repos"]
    if isinstance(d.get("pending"), dict):
        out["pending"] = d["pending"]
    return out


@contextmanager
def _edit():
    """Read-modify-write the store under this process's lock and the
    store's file lock (two servers share one home)."""
    from backend.web.core import title_store

    path = _path()
    with _LOCK:
        with title_store.file_lock(path):
            d = _load()
            yield d
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            atomic_write_json(path, d, indent=1, newline=True, ensure_ascii=True)


def _read() -> dict:
    with _LOCK:
        return _load()


# ------------------------------------------------------------- the content


def setup_text(commands: Iterable[str]) -> str:
    """The exact text approved for a setup command list: one command per
    line, in order (what the person reads is what the hash covers)."""
    return "\n".join(str(c) for c in commands or [])


def text_hash(kind: str, text: str) -> str:
    """SHA-256 of ``text`` for ``kind``. The kind is part of the digest, so
    an approved check command never doubles as an approved setup list."""
    return hashlib.sha256(
        ("mindflock-%s\n%s" % (kind, text)).encode("utf-8", "surrogateescape")
    ).hexdigest()


def _git(path: str, *args: str) -> str:
    try:
        cp = subprocess.run(
            ["git", "-C", path, *args],
            capture_output=True,
            text=True,
            timeout=10,
            stdin=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        return ""
    return cp.stdout.strip() if cp.returncode == 0 else ""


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
) -> Optional[dict]:
    """``None`` when ``text`` may run for the repository at ``repo_path``
    (nothing to approve, or approved); else the pending request (recorded,
    with ``title``/``wt_path`` remembered so an approval resumes them, a
    To-do item raised and the event emitted on its first sighting).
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
            if who:
                sessions[who] = {"wt": wt_path, "repo_path": repo_path}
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


# ----------------------------------------------------------------- migration


MIGRATED_SESSIONS = "migrated_at"
MIGRATED_WORKSPACES = "workspaces_migrated_at"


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
    Returns the approvals made; a second call is a no-op."""
    return _migrate(worktrees, MIGRATED_SESSIONS)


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
            entry["text"].replace("\n", " ; "),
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
}


def describe(req: dict) -> str:
    return "%s asks MindFlock to run %s you haven't approved" % (
        req.get("repo_label") or "A repository",
        _WHAT.get(str(req.get("kind")), "commands"),
    )


def _raise_todo(req: dict, title: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        details = (
            "From the repository (%s). Nothing of it has run; the "
            "session waits (its queued prompts are held) until you approve or "
            "decline it on the session card.\n\n```\n%s\n```"
            % (
                (
                    PRECOMMIT_SCRIPT
                    if req.get("kind") == KIND_SCRIPT
                    else ".mindflock.toml"
                ),
                req.get("text", "")[:4000],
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
    """A request as the UI and the setup status carry it."""
    return {
        "id": req.get("id", ""),
        "repo": req.get("repo_label") or req.get("repo") or "",
        "kind": req.get("kind", ""),
        "hash": req.get("hash", ""),
        "text": req.get("text", ""),
        "first_seen": req.get("first_seen"),
        "sessions": sorted((req.get("sessions") or {}).keys()),
        "summary": describe(req),
    }


# ------------------------------------------------- server glue (srv = server)


_SCAN_DEPTH = 3
_SCAN_MAX_DIRS = 2000


def provisioning_roots() -> List[str]:
    """Where MindFlock's two provisioning paths put their checkouts: a
    session's (``session/provisioned.default_workspace_dir``) and unattended
    ticket intake's (the pipeline config's ``workspace_dir``, which falls back
    to ``./workspaces`` under the server's directory). Each one only if it
    resolves; duplicates dropped. ``MINDFLOCK_PROVISIONING_ROOTS``
    (``os.pathsep``-separated) replaces both (the test suite sets it)."""
    out: List[str] = []
    env = os.environ.get("MINDFLOCK_PROVISIONING_ROOTS")
    if env is not None:
        out = [r for r in env.split(os.pathsep) if r]
    else:
        out = _configured_roots()
    seen, roots = set(), []
    for r in out:
        real = os.path.realpath(os.path.abspath(r))
        if real not in seen and os.path.isdir(real):
            seen.add(real)
            roots.append(real)
    return roots


def _configured_roots() -> List[str]:
    out: List[str] = []
    try:
        from backend.session import provisioned as _prov

        out.append(str(_prov.default_workspace_dir()))
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.ticket_ingestion import config as _icfg

        out.append(str(_icfg.load_config().workspace_dir))
    except Exception:  # noqa: BLE001
        pass
    return out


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


def resume(srv, req: dict) -> List[str]:
    """Run what waited on an approved request, in every worktree that waited
    (still waiting, still there). Returns the sessions resumed. Blocking:
    call it off the event loop."""
    from backend.web.core import worktree_setup as _wts

    done: List[str] = []
    kind = req.get("kind")
    for who, rec in (req.get("sessions") or {}).items():
        rec = rec if isinstance(rec, dict) else {}
        wt = str(rec.get("wt") or "")
        repo_path = str(rec.get("repo_path") or "") or wt
        title = "" if who.startswith("path:") else who
        if not wt or not os.path.isdir(wt):
            continue
        try:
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
            elif kind == KIND_SCRIPT:
                from pathlib import Path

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


def decline_waiting(req: dict) -> List[str]:
    """Mark every worktree that waited on a declined request as declined."""
    from backend.web.core import worktree_setup as _wts

    out: List[str] = []
    for who, rec in (req.get("sessions") or {}).items():
        wt = str((rec or {}).get("wt") or "") if isinstance(rec, dict) else ""
        if not wt:
            continue
        try:
            if req.get("kind") == KIND_SETUP and _wts.decline_setup(wt):
                out.append(who)
            elif req.get("kind") == KIND_CHECK and _wts.decline_check(wt):
                out.append(who)
        except Exception:  # noqa: BLE001
            continue
    return out
