"""Closed sessions whose folder stays only because of unfinished work —
said once, where unfinished work is shown, with a way out.

Measured on 2026-12-29: one closed worker had uncommitted edits, another an
untracked folder of screenshots. ``finished_tidy`` rightly keeps such a
folder (it never removes work), but it said so nowhere: both would have
stayed for ever and nobody was told.

**Which** (:func:`scan`): a Recently closed entry (not deleted, not tidied)
whose folder is still there, strictly under the worktrees root, not a
symlink, whose wait is over (``finished_tidy.due``) and that the tidy pass
kept: changes nobody committed, files git doesn't track, ignored files that
exist nowhere else, a commit no branch has… To-do → Left over shows each
one once, as one line with that one reason (``why``) and its size
(``bytes``, as the pass left it: its rebuildable folders went already)
(``GET /api/leftovers`` → ``kept_work``), with these ways out:

* **Open** — the session's Reopen (``POST /api/recently-closed/{id}/reopen``);
* **Put it away** (:func:`put_away`) — the folder moves whole, every byte
  as it is, into the holding folder (``finished_tidy.tidy`` with
  ``person=True``: one rename); Open or Put back brings it back as it was;
* **Save it to its branch** (:func:`save`) — one commit of everything
  (``git add -A``, gitignored files stay out) on the folder's own branch,
  never pushed; the folder then goes like any finished one;
* **Throw it away** (:func:`discard`) — 1.0: moves the folder whole into
  the holding folder like Put it away (``core/holding.py``): nothing is
  deleted in place; Move to Trash there sends it to the Trash.

Nothing here acts by itself. A folder another live session uses is refused.

**Kept copies** (:func:`_copies`): ignored files kept aside by a Put it away
that a Reopen could not put back (a different file is there now) stay under
``kept-work/tidied/`` and are listed here, one row each (``copy: true``), until
the person deletes them: nothing else ever removes them.

**Put away**: the folder is still listed, ``saved: true``, with **Open**
(Reopen lays its work back, staged as staged) and **Throw it away** (a
patch under ``kept-work/`` first, then the pin goes back to the folder's
commit: a Reopen then gives a clean folder).
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
from typing import Dict, List, Optional, Tuple
from backend import gitutil as _gitutil

#: How long one scan's answer is reused.
CACHE_S = 120.0
#: Entries looked at per scan at most (a ``git status`` each).
MAX_PER_SCAN = 60
#: File names named per row.
SHOW_FILES = 3

_lock = threading.Lock()
_cache: Dict[str, object] = {"at": 0.0, "items": []}


def _git(
    folder: str, *args: str, timeout: float = 60
) -> Optional[subprocess.CompletedProcess]:
    try:
        return subprocess.run(
            _gitutil.pin_argv(["git", "-C", folder, *args]),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=_gitutil.safe_env(
                {
                    **os.environ,
                    "GIT_TERMINAL_PROMPT": "0",
                    "LC_ALL": "C",
                    "GIT_OPTIONAL_LOCKS": "0",
                }
            ),
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _status(folder: str) -> Optional[List[str]]:
    r = _git(
        folder,
        "--no-optional-locks",
        "status",
        "--porcelain=v1",
        "--untracked-files=normal",
    )
    if r is None or r.returncode != 0:
        return None
    return [ln for ln in r.stdout.splitlines() if ln.strip()]


def _ours(folder: str) -> bool:
    from backend.web.core import worktree_gc as gc

    return (
        bool(folder)
        and os.path.isdir(folder)
        and not os.path.islink(folder)
        and gc.strictly_under(folder, gc.worktrees_root())
    )


def _entries(srv=None) -> List[dict]:
    from backend.web.core import worktree_gc_driver as wgd

    return [e for e in wgd._closed_entries(srv) if isinstance(e, dict)]


def _row(e: dict, lines: List[str]) -> dict:
    from backend.web.core import finished_tidy as ft

    data = e.get("data") if isinstance(e.get("data"), dict) else {}
    wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
    untracked = [ln[3:] for ln in lines if ln.startswith("??")]
    changed = [ln[3:] for ln in lines if not ln.startswith("??")]
    return {
        "id": str(e.get("id") or ""),
        "title": str(e.get("title") or ""),
        "folder": ft.folder_of(e),
        "branch": str(wt.get("branch_name") or ""),
        "changed": len(changed),
        "untracked": len(untracked),
        "files": (changed + untracked)[:SHOW_FILES],
        "closed_at": ft.closed_ts(e),
    }


def _saved_row(e: dict, mark: dict) -> Optional[dict]:
    """The row of a folder that went with its work pinned, or None."""
    from backend.web.core import finished_tidy as ft

    pin = mark.get("pin") if isinstance(mark.get("pin"), dict) else None
    repo = str(mark.get("repo") or "")
    state = mark.get("state")
    # Gone, or a Reopen that failed before its folder was there again.
    away = state == "gone" or (
        state == ft.REBUILDING and not os.path.lexists(ft.folder_of(e))
    )
    if not pin or not away or not repo or not os.path.isdir(repo):
        return None
    head = str(pin.get("head") or "")
    r = _git(
        repo,
        "diff-tree",
        "-r",
        "--no-renames",
        "--name-status",
        "-z",
        head,
        str(pin.get("work") or ""),
    )
    if r is None or r.returncode != 0:
        return None
    parts = [x for x in r.stdout.split("\0") if x]
    pairs = list(zip(parts[0::2], parts[1::2]))
    new = [f for st, f in pairs if st == "A"]
    changed = [f for st, f in pairs if st != "A"]
    return {
        "id": str(e.get("id") or ""),
        "title": str(e.get("title") or ""),
        "folder": ft.folder_of(e),
        "branch": str(mark.get("branch") or ""),
        "changed": len(changed),
        "untracked": len(new),
        "files": (changed + new)[:SHOW_FILES],
        "closed_at": ft.closed_ts(e),
        "saved": True,
    }


def _size(folder: str) -> Optional[int]:
    """The folder's size as last measured by Disk cleanup, None unknown."""
    try:
        from backend.web.core import worktree_gc as gc

        cache = gc.size_cache()
        with cache.lock:
            cache._load()
            e = cache.entries.get(gc.norm(folder)) or cache.entries.get(folder)
        return int(e["size"]) if e else None
    except Exception:  # noqa: BLE001
        return None


def _kept_why(folder: str) -> Tuple[str, Optional[int]]:
    """The tidy pass's last reason for keeping ``folder`` and its size as
    the pass left it → ``("", None)`` when the pass hasn't kept it, or kept
    it for a reason no button changes (in use, just reopened, not ours)."""
    try:
        from backend.web.core import finished_tidy as ft
        from backend.web.core import finished_tidy_driver as ftd
        from backend.web.core import worktree_gc as gc

        key = gc.norm(folder)
        why = ftd._why_said.get(key, "")
        passing = (ft.K_IN_USE.split("%s")[0], ft.K_JUST_BACK, ft.K_REOPENED)
        if not why or why.startswith(passing) or why == ft.K_NOT_OURS:
            return "", None
        return why, ftd._kept_bytes.get(key)
    except Exception:  # noqa: BLE001
        return "", None


def _ignored_big(why: str) -> bool:
    from backend.web.core import finished_tidy as ft

    head, tail = ft.K_IGNORED_BIG.split("%s")
    return why.startswith(head) and why.endswith(tail)


def _why_row(e: dict, folder: str, why: str) -> dict:
    from backend.web.core import finished_tidy as ft

    row = {
        "id": str(e.get("id") or ""),
        "title": str(e.get("title") or ""),
        "folder": folder,
        "branch": str(e.get("branch") or ""),
        "changed": 0,
        "untracked": 0,
        "files": [],
        "closed_at": ft.closed_ts(e),
        "why": why[0].upper() + why[1:],
    }
    if _ignored_big(why):
        row["ignored"] = row["why"]
    return row


def scan(srv=None, *, fresh: bool = False, now: Optional[float] = None) -> List[dict]:
    """The closed sessions kept only by unfinished work (module docstring),
    oldest first. Cached :data:`CACHE_S`. Never raises."""
    now = time.time() if now is None else now
    with _lock:
        if not fresh and now - float(_cache["at"]) < CACHE_S:
            return list(_cache["items"])  # type: ignore[arg-type]
    out: List[dict] = []
    try:
        from backend.web.core import finished_tidy as ft

        looked = 0
        entries = _entries(srv)
        out.extend(_copies(entries))
        for e in sorted(entries, key=lambda x: ft.closed_ts(x)):
            if looked >= MAX_PER_SCAN:
                break
            data = e.get("data") if isinstance(e.get("data"), dict) else {}
            mark = ft.tidied(e)
            if mark and not e.get("wiped") and not ft.half_away(e):
                row = _saved_row(e, mark)
                if row:
                    out.append(row)
                continue
            if e.get("wiped") or data.get("in_place") or data.get("general"):
                continue
            folder = ft.folder_of(e)
            if not _ours(folder) or not ft.due(e, now):
                continue
            looked += 1
            why, size = _kept_why(folder)
            size = _size(folder) if size is None else size
            lines = _status(folder)
            if lines:
                row = dict(_row(e, lines), bytes=size)
                if why:
                    row["why"] = why[0].upper() + why[1:]
                out.append(row)
            elif why:
                out.append(dict(_why_row(e, folder, why), bytes=size))
    except Exception:  # noqa: BLE001 — the Left over list never fails on it
        pass
    with _lock:
        _cache["at"] = now
        _cache["items"] = list(out)
    return out


def _copies(entries: List[dict]) -> List[dict]:
    """A row for each kept copy no tidied folder will take back (module
    docstring)."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc as gc

    root = os.path.join(gc.kept_root(), ft.KEPT_SUBDIR)
    wanted = {str((ft.tidied(e) or {}).get("kept") or "") for e in entries}
    rows = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        d, got = os.path.join(root, name), os.path.join(root, name, "ignored")
        if d in wanted or not os.path.isdir(got):
            continue
        files = sorted(
            os.path.relpath(os.path.join(at, f), got)
            for at, _dirs, fs in os.walk(got)
            for f in fs
        )
        shown = ", ".join(files[:SHOW_FILES]) + (
            ", …" if len(files) > SHOW_FILES else ""
        )
        rows.append(
            {
                "id": COPY + name,
                "title": name,
                "folder": d,
                "branch": "",
                "changed": 0,
                "untracked": 0,
                "files": files[:SHOW_FILES],
                "closed_at": os.path.getmtime(d),
                "copy": True,
                "bytes": _size(d),
                "why": "A Reopen couldn't put back %s: a different file is there now"
                % shown,
            }
        )
    # What a removal stopped half way left: moved aside whole when Reopen
    # rebuilt the folder from its pin, never deleted by MindFlock.
    left = os.path.join(gc.kept_root(), ft.LEFT_SUBDIR)
    for name in sorted(os.listdir(left)) if os.path.isdir(left) else []:
        d = os.path.join(left, name)
        if not os.path.isdir(d) or os.path.islink(d):
            continue
        files = sorted(
            os.path.relpath(os.path.join(at, f), d)
            for at, _dirs, fs in os.walk(d)
            for f in fs
            if f != "README.txt" or at != d
        )
        rows.append(
            {
                "id": COPY + LEFT + name,
                "title": name,
                "folder": d,
                "branch": "",
                "changed": 0,
                "untracked": 0,
                "files": files[:SHOW_FILES],
                "closed_at": os.path.getmtime(d),
                "copy": True,
                "bytes": _size(d),
                "why": "What was left of a folder when MindFlock was stopped half way "
                "through taking it away; the folder itself came back with its work",
            }
        )
    return rows


#: The id of a kept copy's row; ``COPY + LEFT``: remains set aside.
COPY = "copy:"
LEFT = "left:"


def _discard_copy(name: str, srv=None) -> dict:
    """Delete one kept copy, the person's word given: only when no tidied
    folder takes it back (checked under the tidy's lock)."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import holding

    with ft._lock:
        rows = {r["id"]: r for r in _copies(_entries(srv))}
        row = rows.get(COPY + name)
        if row is None:
            return {"ok": False, "error": "That copy is no longer listed."}
        _rec, err = holding.put(
            row["folder"], "the person deleted a kept copy in Tidy up", kind="copy"
        )
    _forget_cache_and_recheck(row["folder"])
    return {"ok": not err, "saved": "", **({"error": err} if err else {})}


def _find(entry_id: str, srv=None) -> Optional[dict]:
    """The entry ``entry_id``; one whose Put it away stopped before its
    removal is settled first (its mark taken back when the folder holds all
    of its work), so every button works from there."""
    from backend.web.core import finished_tidy as ft

    for e in _entries(srv):
        if str(e.get("id") or "") == entry_id:
            if ft.half_away(e):
                ft.settle([e], None, srv, finish=False, mend=True)
                return next(
                    (x for x in _entries(srv) if str(x.get("id") or "") == entry_id),
                    None,
                )
            return e
    return None


def _refusal(e: Optional[dict], srv=None) -> str:
    from backend.web.core import finished_tidy as ft

    if e is None:
        return "That closed session is gone."
    if e.get("wiped") or ft.tidied(e):
        return "Its folder is gone already."
    folder = ft.folder_of(e)
    if not _ours(folder):
        return "MindFlock didn't make that folder, so it leaves it alone."
    try:
        from backend.web.core import worktree_gc as gc
        from backend.web.core import worktree_gc_driver as wgd

        # after_days=0: a closed entry never marks its own folder, so any
        # reason here is someone else's — a live session (awake or asleep),
        # a route, a team run. No title is compared.
        usage = wgd.build_usage(srv, after_days=0)
        # A person's press is judged on the processes running now, never on
        # a reading a few seconds old (PROCS_TTL_S): one taken while a Close
        # was still ending its shell names that shell as a program running.
        ft.fresh(usage, now=True)
        key = gc.norm(folder)
        why = usage.in_use.get(key, "")
        if why:
            return "It is in use: %s." % why
        for t in sorted(usage.live_titles):
            if usage.folders.get(t) == key:
                return "It is in use: session '%s' works in that folder." % t
        from backend.web.core import disk_ledger as dl

        procs = getattr(usage, "procs", None)
        if not callable(procs):
            return "It couldn't be checked that no program runs in it."
        held = procs(key)
        if held == dl.BLIND_WHY:
            return (
                "MindFlock can't see which programs are running on this "
                "computer, so it leaves the folder as it is."
            )
        if dl.cant_tell(held):
            return "%s, so it leaves the folder as it is." % held
        if held:
            return "A program is still running in it: %s." % held
    except Exception as err:  # noqa: BLE001 — unsure: refuse
        return "It couldn't be checked that nothing else uses it (%s)." % err
    return ""


def _forget_cache_and_recheck(folder: str) -> None:
    with _lock:
        _cache["at"] = 0.0
    try:
        from backend.web.core import finished_tidy_driver as ftd
        from backend.web.core import worktree_gc as gc

        with ftd._lock:
            ftd._kept.pop(gc.norm(folder), None)
    except Exception:  # noqa: BLE001
        pass


def save(entry_id: str, srv=None) -> dict:
    """Commit everything left in the folder to its own branch (never pushed)
    → ``{"ok", "commit"}`` or ``{"ok": False, "error"}``."""
    from backend.web.core import finished_tidy as ft

    e = _find(entry_id, srv)
    why = _refusal(e, srv)
    if why:
        return {"ok": False, "error": why}
    folder = ft.folder_of(e)
    title = str(e.get("title") or "")
    add = _git(folder, "add", "-A")
    if add is None or add.returncode != 0:
        return {
            "ok": False,
            "error": "git couldn't add the files: %s"
            % ((add.stderr if add else "") or "").strip(),
        }
    msg = "Work left in %s when it closed (saved by MindFlock)" % title
    cm = _git(
        folder,
        "-c",
        "user.useConfigOnly=false",
        "commit",
        "--no-verify",
        "-q",
        "-m",
        msg,
    )
    if cm is None or cm.returncode != 0:
        return {
            "ok": False,
            "error": "git couldn't commit: %s"
            % ((cm.stderr if cm else "") or "").strip(),
        }
    head = _git(folder, "rev-parse", "HEAD")
    _forget_cache_and_recheck(folder)
    return {"ok": True, "commit": (head.stdout.strip() if head else "")}


#: How long Put away waits for the Close of its own session to finish
#: (``session_teardown``: the agent's tmux session and its shell are still
#: being stopped), as Put back waits for a Delete (``holding.DELETE_WAIT_S``).
CLOSE_WAIT_S = 60.0
#: Then how long it waits for what that Close stopped to be gone (a shell
#: the hangup reached is still exiting a moment after the teardown ends).
GONE_WAIT_S = 5.0
K_STILL_CLOSING = (
    "Its session is still closing (the agent is being stopped): put it away "
    "again in a moment."
)


def _closing(e: Optional[dict]) -> Optional[str]:
    """Wait for a pending teardown of ``e``'s session. None when none was
    pending (nothing waited), "" once it has ended, :data:`K_STILL_CLOSING`
    when it is still running after :data:`CLOSE_WAIT_S`. Put away straight
    after Close would otherwise see the Close's own shell still running in
    the folder and refuse it as a program left running."""
    title = str((e or {}).get("title") or "")
    if not title:
        return None
    from backend.web.core import session_teardown

    rec = session_teardown.pending_record(title)
    if rec is None:
        return None
    if not session_teardown.wait(title, timeout=CLOSE_WAIT_S):
        return K_STILL_CLOSING
    _its_own_gone(rec)
    return ""


def _its_own_gone(rec) -> None:
    """Wait up to :data:`GONE_WAIT_S` for the processes of the closed
    session's panes (read before the kill: ``Teardown.panes``) to be gone.
    Not for the person's: the Shell tab's jobs and what the Close left
    running on purpose (``session_reap.left_running``) stay, and the
    refusal names them as always."""
    from backend.web.core import session_reap

    caps = [c for c in (getattr(rec, "panes", None) or {}).values() if c]
    if not caps:
        return
    theirs = set()
    for c in caps:
        theirs |= {int(p) for p in c.get("jobs") or ()}
    try:
        theirs |= {
            int(r.get("pid") or 0)
            for r in session_reap.left_running()
            if r.get("title") == rec.title
        }
    except Exception:  # noqa: BLE001
        pass
    deadline = time.monotonic() + GONE_WAIT_S
    while True:
        try:
            own = [p for p, _s in session_reap.find(caps) if p not in theirs]
        except Exception:  # noqa: BLE001 — unsure: the refusal decides
            return
        if not own or time.monotonic() >= deadline:
            return
        time.sleep(0.2)


def put_away(entry_id: str, srv=None) -> dict:
    """The person's door for a folder the tidy kept: the folder moves whole
    into the holding folder (``finished_tidy``, ``person=True``: one
    rename, nothing deleted); Open or Put back brings it back as it was →
    ``{"ok", "folder", "bytes"}`` or ``{"ok": False, "error"}``. Straight
    after Close it first waits for that Close to stop the agent
    (:func:`_closing`), then judges the folder: a program the person left
    running in it still refuses it."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc_driver as wgd

    e = _find(entry_id, srv)
    closing = _closing(e)
    if closing:
        return {"ok": False, "error": closing}
    if closing == "":
        e = _find(entry_id, srv)  # as the ended Close left it
    why = _refusal(e, srv)
    if why:
        return {"ok": False, "error": why}
    folder = ft.folder_of(e)
    r = ft.tidy(e, wgd.build_usage(srv, after_days=0), srv, person=True)
    _forget_cache_and_recheck(folder)
    if not r.get("ok"):
        return {
            "ok": False,
            "error": "It was kept: %s." % (r.get("why") or "it couldn't be removed"),
        }
    return {"ok": True, "folder": folder, "bytes": int(r.get("bytes") or 0)}


def discard(entry_id: str, confirm: bool, srv=None) -> dict:
    """1.0: nothing is thrown away in place. The person's "throw it away"
    moves the folder whole into the holding folder (``holding.put``), where
    Move to Trash sends it on → ``{"ok", "held"}``. A kept copy goes the
    same way. Only with ``confirm``."""
    from backend.web.core import finished_tidy as ft

    if not confirm:
        return {"ok": False, "error": "Say yes first."}
    if entry_id.startswith(COPY):
        return _discard_copy(entry_id[len(COPY) :], srv)
    e = _find(entry_id, srv)
    mark = ft.tidied(e) if e else None
    if mark and isinstance(mark.get("pin"), dict):
        return {
            "ok": False,
            "error": "Its work is kept on its pin; Open brings it back. Nothing was thrown away.",
        }
    r = put_away(entry_id, srv)
    return dict(r, held=bool(r.get("ok")))
