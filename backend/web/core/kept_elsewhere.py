"""Is everything in this folder kept somewhere else?

One answer for the folders MindFlock removes by age that it did not make
itself: a transfer received in the inbox (``core.inbox.prune``). A received
folder goes only while it holds exactly what arrived — what was sent is the
sender's — and nothing made there since:

* **files**: every file on disk is one the transfer record lists, with the
  same size and SHA-256; nothing added, nothing changed, no link.
* **bundle** (a moved session's checkout, its own repository): no
  uncommitted change, no untracked or ignored file (a build output or a
  secret made there exists nowhere else), no stash, no commit that is not
  part of what arrived (``git rev-list --all --reflog`` beyond the received
  head), no hidden edit (skip-worktree / assume-unchanged), no merge or
  rebase under way, no submodule.

Anything it can't read, it keeps: :func:`received` → ``""`` when the folder
may go, else the sentence saying why it stays. Read-only: it never writes to
the folder or its git (``--no-optional-locks``).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from typing import Dict, Optional

K_RECORD = "its transfer record can't be read"
K_LINK = "it is a link"
K_MADE = "%d file%s in it changed or were made there after it arrived (%s)"
K_EXTRA = "it holds files the transfer didn't bring (%s)"
K_GIT = "its checkout can't be read"
K_CHANGES = "its checkout has changes nobody committed"
K_UNTRACKED = "its checkout has files git doesn't track (%s), made there"
K_STASH = "its checkout has a stash"
K_COMMITS = "its checkout has %d commit%s made there, kept nowhere else"
K_HIDDEN = (
    "its checkout has edits git hides from status (skip-worktree or assume-unchanged)"
)


def _git(cwd: str, *args: str) -> Optional[str]:
    """Read-only git through the inbox guard (``gitutil.git`` →
    ``untrusted_guard``: no hooks, no fsmonitor, no discovery above it)."""
    from backend.web.core import worktree_gc as gc

    try:
        cp = gc._git(cwd, *args)
    except Exception:  # noqa: BLE001
        return None
    return cp.stdout if cp.returncode == 0 else None


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _plural(n: int) -> str:
    return "" if n == 1 else "s"


def _record(path: str) -> Optional[dict]:
    try:
        with open(path + ".json", encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError):
        return None
    return rec if isinstance(rec, dict) else None


def _files(path: str, rec: dict) -> str:
    want: Dict[str, dict] = {}
    for f in rec.get("files") or []:
        if isinstance(f, dict) and isinstance(f.get("path"), str):
            want[f["path"]] = f
    made = []
    for dp, dn, fn in os.walk(path):
        for d in list(dn):
            if os.path.islink(os.path.join(dp, d)):
                made.append(os.path.relpath(os.path.join(dp, d), path))
                dn.remove(d)
        for name in fn:
            full = os.path.join(dp, name)
            rel = os.path.relpath(full, path).replace(os.sep, "/")
            w = want.get(rel)
            try:
                st = os.lstat(full)
                same = (
                    w is not None
                    and stat.S_ISREG(st.st_mode)
                    and st.st_size == w.get("size")
                    and _sha(full) == w.get("sha256")
                )
            except OSError:
                same = False
            if not same:
                made.append(rel)
    if not made:
        return ""
    made.sort()
    shown = ", ".join(made[:3]) + (", …" if len(made) > 3 else "")
    return K_MADE % (len(made), _plural(len(made)), shown)


def _checkout(repo: str, head: str) -> str:
    from backend.web.core import work_pin

    if not os.path.isdir(repo) or os.path.islink(repo):
        return K_GIT
    busy = work_pin.refusal(repo)
    if busy:
        return "its checkout: " + busy
    st = _git(repo, "status", "--porcelain", "--ignored", "--untracked-files=all", "-z")
    if st is None:
        return K_GIT
    rows = [r for r in st.split("\0") if r]
    loose = [r[3:] for r in rows if r[:2] in ("??", "!!")]
    if len(loose) != len(rows):
        return K_CHANGES
    if loose:
        shown = ", ".join(sorted(loose)[:3]) + (", …" if len(loose) > 3 else "")
        return K_UNTRACKED % shown
    if (_git(repo, "stash", "list") or "").strip():
        return K_STASH
    if not head or _git(repo, "cat-file", "-e", head + "^{commit}") is None:
        return K_GIT
    extra = _git(repo, "rev-list", "--all", "--reflog", "--not", head)
    if extra is None:
        return K_GIT
    n = len([x for x in extra.splitlines() if x.strip()])
    if n:
        return K_COMMITS % (n, _plural(n))
    tags = _git(repo, "ls-files", "-v")
    if tags is None:
        return K_GIT
    if any(t[:1].islower() or t[:1] == "S" for t in tags.splitlines()):
        return K_HIDDEN
    return ""


def received(path: str, rec: Optional[dict] = None) -> str:
    """``""`` when the received folder ``path`` holds exactly what arrived
    (so removing it loses nothing that exists only here), else why it stays.
    ``rec``: its transfer record (read from ``<path>.json`` when None)."""
    if os.path.islink(path):
        return K_LINK
    rec = _record(path) if rec is None else rec
    if not rec:
        return K_RECORD
    if rec.get("kind") != "bundle":
        return _files(path, rec)
    repo = str(rec.get("path") or "")
    if not repo or os.path.dirname(os.path.realpath(repo)) != os.path.realpath(path):
        return K_RECORD
    others = [n for n in os.listdir(path) if n != os.path.basename(repo)]
    if others:
        return K_EXTRA % ", ".join(sorted(others)[:3])
    return _checkout(repo, str(rec.get("head") or ""))
