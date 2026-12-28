"""Comparing two inventories: what was there before is there after, with the
same meaning. ``after`` may hold more (1.0's new keys); a value seen before
must read the same after, a list item seen before must still be in the list.
"""

from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path
from typing import Any, Dict, List


def subset(want: Any, got: Any, where: str = "") -> List[str]:
    """The paths where ``got`` lost or changed something ``want`` had."""
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return ["%s: %s -> %s" % (where or "/", _short(want), _short(got))]
        out: List[str] = []
        for k, v in want.items():
            if k not in got:
                out.append("%s/%s: missing (was %s)" % (where, k, _short(v)))
            else:
                out += subset(v, got[k], "%s/%s" % (where, k))
        return out
    if isinstance(want, list):
        if not isinstance(got, list):
            return ["%s: %s -> %s" % (where or "/", _short(want), _short(got))]
        out = []
        for i, item in enumerate(want):
            if not any(not subset(item, g) for g in got):
                out.append("%s[%d]: missing %s" % (where, i, _short(item)))
        return out
    return [] if want == got else ["%s: %r -> %r" % (where, want, got)]


def _short(v: Any) -> str:
    text = repr(v)
    return text if len(text) < 160 else text[:157] + "..."


def files(root: Path) -> Dict[str, Dict[str, Any]]:
    """Every file under ``root``: its sha256 (first 16) and mode."""
    out: Dict[str, Dict[str, Any]] = {}
    if not root.exists():
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        # Logs, sockets and caches change on their own.
        dirnames[:] = [d for d in dirnames if d not in ("logs", "run", "cache")]
        for fn in filenames:
            p = Path(dirpath) / fn
            try:
                st = p.lstat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                h = hashlib.sha256(p.read_bytes()).hexdigest()[:16]
            except OSError:
                continue
            out[str(p.relative_to(root))] = {
                "sha": h,
                "mode": oct(stat.S_IMODE(st.st_mode)),
                "size": st.st_size,
            }
    return out


def git_moved(
    before: Dict[str, Any], after: Dict[str, Any], allow_new: str = ""
) -> Dict[str, Any]:
    """What moved between two :func:`git_state` readings of the same repos:
    HEAD, the branch, a ref that changed or went away, the working tree's
    status. A new ref is allowed only when its name contains ``allow_new``
    (the branch of a run that was due); every other new ref counts."""
    out: Dict[str, Any] = {}
    for path, b in before.items():
        a = after.get(path) or {}
        diffs = {}
        for k in ("head", "branch", "status"):
            if b.get(k) != a.get(k):
                diffs[k] = [b.get(k), a.get(k)]
        rb = dict(
            line.split(" ", 1)
            for line in (b.get("refs") or "").splitlines()
            if " " in line
        )
        ra = dict(
            line.split(" ", 1)
            for line in (a.get("refs") or "").splitlines()
            if " " in line
        )
        changed = {r: [sha, ra.get(r)] for r, sha in rb.items() if ra.get(r) != sha}
        new = [r for r in ra if r not in rb and not (allow_new and allow_new in r)]
        if changed:
            diffs["refs changed"] = changed
        if new:
            diffs["refs new"] = new
        if diffs:
            out[path] = diffs
    return out


def git_state(repo: Path, env: Dict[str, str]) -> Dict[str, Any]:
    """Every ref, HEAD and the porcelain status of one repository or
    worktree: what "nothing committed, pushed or moved" is read from."""

    def g(*args: str) -> str:
        r = subprocess.run(
            ["git", "-C", str(repo), *args],
            env=env,
            capture_output=True,
            text=True,
        )
        return r.stdout.strip() if r.returncode == 0 else "ERR " + r.stderr.strip()

    return {
        "head": g("rev-parse", "HEAD"),
        "branch": g("rev-parse", "--abbrev-ref", "HEAD"),
        "refs": g("for-each-ref", "--format=%(refname) %(objectname)"),
        "status": g("status", "--porcelain=v1", "--untracked-files=all"),
    }
