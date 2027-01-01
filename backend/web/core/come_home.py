"""A moved session that comes back by bundle lands in its OWN project, on a
new branch, in a new folder beside the one it left from, instead of a new
repository in the inbox (docs/devices.md "When it comes back").

**A return changes nothing that exists, and deletes nothing**: not the
files, index or HEAD of the folder it left from, not its branch, no other
ref or worktree. It only adds (:func:`come_home`): the commits made away,
fetched (objects checked, no hooks, no global config) under
``refs/mindflock/home/<id>`` and written again on the commit it LEFT with
(``left_head``), byte for byte bar their parent; one new branch there,
``<branch>-back`` (then ``-back-2`` ...), created only if no such branch
exists; one new worktree on it beside the old folder, with the uncommitted
work laid in and its tree checked. Every check that can fail runs before
the branch and the folder are made.

Only the finished move that took this very session from here
(``placement_handoff`` ``_DONE``, :func:`_find_move`) chooses the repository:
nothing in the bundle or the request names a path. It falls back (a
separate copy in the inbox, as before, the words saying why) when the
commit it left with is gone, the history is not one straight line on it,
a merge was made away, or the commits and the uncommitted work do not make
the tree that was sent. A failed step, a kill, a stop or an abort leaves
what the attempt made where it is, marked on the move (``home_tries``,
:func:`left_by`) and named in the words; the next return takes the next
free name. "Is back" is said only once the sender let go of its copy
(:func:`finished`).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend import gitutil

GIT_TIMEOUT = 300.0
#: How long a Bring back asked from here vouches for the return it causes.
EXPECT_S = 600.0
#: Longer bundle histories than this are not matched (the export sends at
#: most session_bundle.MAX_COMMITS, plus its snapshot).
MAX_CHAIN = 1000
HOME_REF = "refs/mindflock/home/"
#: At most this many names in a sentence.
NAMES_MAX = 5
#: At most this many "-back-N" branch names tried.
MAX_BACK = 100
#: At most this many returns of one move are remembered on it.
MAX_TRIES = 50
#: Room kept free on the disk beyond the new folder's files.
SPARE_BYTES = 64 << 20
_SHA_RE = re.compile(rb"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
#: Our own git runs in the person's repository: none of its hooks, no
#: fsmonitor, no automatic gc or maintenance started by us.
_SAFE = [
    "-c",
    "core.hooksPath=" + os.devnull,
    "-c",
    "core.fsmonitor=false",
    "-c",
    "gc.auto=0",
    "-c",
    "maintenance.auto=false",
]
#: Every git run in a folder we only look at: no optional locks, so not
#: even a read refreshes (rewrites) its index.
_QUIET = {"GIT_OPTIONAL_LOCKS": "0"}
_LOCK = threading.Lock()  # one come-home at a time
_STATE_LOCK = threading.Lock()
#: move id → {"device", "remote_title", "at"}: Bring back asked from here.
_EXPECT: Dict[str, Dict[str, Any]] = {}
#: move id → the newest outcome of a return of that move.
_OUTCOME: Dict[str, Dict[str, Any]] = {}

#: Tests: called with each step's name before it runs (raise to stop there).
_STEP: Optional[Callable[[str], None]] = None


class Fallback(Exception):
    """It cannot come home: ``why`` in plain words. ``left`` (set on the way
    out): what the attempt made, which stays."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why
        self.left: Dict[str, Any] = {}
        self.earlier = ""


def _step(name: str) -> None:
    if _STEP is not None:
        _STEP(name)


# --------------------------------------------------------------------------- #
# git
# --------------------------------------------------------------------------- #
def _isolated() -> Dict[str, str]:
    return {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }


def _git(
    where: str,
    *args: str,
    git_dir: str = "",
    env: Optional[Dict[str, str]] = None,
    input: Optional[bytes] = None,
    text: bool = True,
):
    """``git`` in the folder ``where`` (or on the repository ``git_dir``),
    with :data:`_SAFE`. Never raises: a GitResult."""
    pre = ["--git-dir", git_dir] if git_dir else []
    kw: Dict[str, Any] = {"timeout": GIT_TIMEOUT, "env": env, "text": text}
    if input is not None:
        kw["input"] = input
    else:
        kw["stdin"] = subprocess.DEVNULL
    return gitutil.git(pre + _SAFE + list(args), where or None, **kw)


def _out(where: str, *args: str, **kw) -> str:
    cp = _git(where, *args, **kw)
    if cp.returncode != 0:
        raise Fallback(
            "git %s failed: %s"
            % (args[0], ((cp.stderr or cp.stdout or "") or "").strip()[:300])
        )
    return (cp.stdout or "").strip()


def _maybe(where: str, *args: str, **kw) -> str:
    cp = _git(where, *args, **kw)
    return (cp.stdout or "").strip() if cp.returncode == 0 else ""


def _tree_of(folder: str) -> str:
    """The folder's tree as git would commit it all (placement_handoff's,
    the same on both sides of a move)."""
    from backend.web.core import placement_handoff as _ph

    return _ph.tree_of(folder)


def _commit(sha: str, git_dir: str) -> Dict[str, Any]:
    """A commit's headers and message, as bytes."""
    cp = _git("", "cat-file", "commit", sha, git_dir=git_dir, text=False)
    if cp.returncode != 0:
        raise Fallback("git could not read commit %s" % sha[:12])
    raw = cp.stdout or b""
    head, _, msg = raw.partition(b"\n\n")
    headers: List[Tuple[bytes, bytes]] = []
    for line in head.split(b"\n"):
        if line.startswith(b" ") and headers:
            k, v = headers[-1]
            headers[-1] = (k, v + b"\n" + line)
            continue
        k, _, v = line.partition(b" ")
        headers.append((k, v))
    return {"raw": raw, "headers": headers, "msg": msg}


def _field(c: Dict[str, Any], key: bytes) -> bytes:
    for k, v in c["headers"]:
        if k == key:
            return v
    return b""


def _same_commit(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """The same change by the same people at the same time, parents aside
    (a bundle re-creates every commit with new hashes)."""
    return (
        _field(a, b"tree") == _field(b, b"tree")
        and _field(a, b"author") == _field(b, b"author")
        and _field(a, b"committer") == _field(b, b"committer")
        and a["msg"].rstrip(b"\n") == b["msg"].rstrip(b"\n")
    )


def _reparent(c: Dict[str, Any], parent: str) -> bytes:
    """The commit ``c`` with ``parent`` as its one parent; a signature, no
    longer valid, dropped; its message ending in exactly one newline."""
    out: List[bytes] = []
    placed = False
    for k, v in c["headers"]:
        if k == b"parent":
            continue
        if k in (b"gpgsig", b"gpgsig-sha256", b"mergetag"):
            continue
        out.append(k + b" " + v)
        if k == b"tree" and not placed:
            out.append(b"parent " + parent.encode())
            placed = True
    if not placed:
        raise Fallback("a commit that came back has no tree")
    msg = c["msg"].rstrip(b"\n")
    return b"\n".join(out) + b"\n\n" + (msg + b"\n" if msg else b"")


# --------------------------------------------------------------------------- #
# Bring back asked from here, and the outcome
# --------------------------------------------------------------------------- #
def expect(move: Dict[str, Any]) -> None:
    """``placement_handoff.undo`` is about to ask ``move``'s computer to send
    it back: the return that follows is the one this computer asked for."""
    mid = str(move.get("id") or "")
    if not mid:
        return
    with _STATE_LOCK:
        _EXPECT[mid] = {
            "device": str(move.get("device") or ""),
            "remote_title": str(move.get("remote_title") or ""),
            "at": time.time(),
        }


def _expected(mid: str, now: Optional[float] = None) -> bool:
    now = time.time() if now is None else now
    with _STATE_LOCK:
        for k in [k for k, v in _EXPECT.items() if now - v["at"] > EXPECT_S]:
            _EXPECT.pop(k, None)
        return mid in _EXPECT


def asked_back(mid: str) -> bool:
    """Whether a Bring back of move ``mid`` was asked from here just now."""
    return _expected(mid)


def outcome(mid: str, since: float = 0.0) -> Optional[Dict[str, Any]]:
    """The newest word on a return of move ``mid`` (since ``since``) → the
    outcome (``state``: "landed" coming back, "back", "stopped", or
    ``into: "copy"``), else None."""
    with _STATE_LOCK:
        got = _OUTCOME.get(mid)
        if got is None or float(got.get("at") or 0) < since:
            return None
        return dict(got)


def _remember(res: Dict[str, Any]) -> None:
    mid = str(res.get("move") or "")
    if mid:
        with _STATE_LOCK:
            _OUTCOME[mid] = dict(res)


def _n(n: int, one: str, many: str = "") -> str:
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def _names(names: List[str], more: int = 0) -> str:
    shown = [str(x) for x in names[:NAMES_MAX]]
    more += len(names) - len(shown)
    return ", ".join(shown) + (" and %d more" % more if more > 0 else "")


def _left_words(left: Optional[Dict[str, Any]]) -> str:
    """What an attempt made, which stays, in a sentence."""
    made = _made_words(left)
    return (" What it made here, %s, stays." % made) if made else ""


def _made_words(left: Optional[Dict[str, Any]]) -> str:
    left = left or {}
    return " and ".join(
        "the %s %s" % (k, left[k]) for k in ("branch", "folder") if left.get(k)
    )


def _there_words(res: Dict[str, Any], away: str) -> str:
    """What the sender said stays on it: files git ignores and secrets held
    back, by name (None from an older sender, which says nothing)."""
    there = res.get("there")
    if not isinstance(there, dict):
        return " Files git ignores on %s did not come along." % away
    parts = []
    for key, what in (
        ("ignored", "files git ignores"),
        ("secrets", "secrets held back"),
    ):
        names = [str(x) for x in there.get(key) or []]
        if names:
            parts.append(
                "%s (%s)" % (what, _names(names, int(there.get(key + "_more") or 0)))
            )
    if not there.get("complete"):
        parts.append("perhaps more files git ignores (they could not all be read)")
    if not parts:
        return ""
    return (
        " Still only on %s, in the folder of its copy there, which %s removes "
        "once it is 14 days old: %s." % (away, away, "; ".join(parts))
    )


def words(res: Dict[str, Any]) -> str:
    """The outcome in plain sentences, for the move's result and the log."""
    title = str(res.get("title") or "it")
    name = str(res.get("branch") or "") or "a new branch"
    base = str(res.get("base") or "") or "its branch"
    away = str(res.get("from") or "") or "the other computer"
    new = str(res.get("folder") or "") or "?"
    old = str(res.get("own") or "")
    added = int(res.get("added") or 0)
    state = str(res.get("state") or "")
    earlier = (" " + str(res["earlier"])) if res.get("earlier") else ""
    same = " Nothing that was here already was changed."
    why = str(res.get("why") or "").rstrip(".")
    if state == "stopped":
        left = res.get("left") or {}
        s = "Bringing %s back stopped before it finished" % title
        if res.get("answered"):
            # Only the sender's own word on this attempt says where it runs.
            s += ", so it still runs on %s%s." % (away, " (%s)" % why if why else "")
            return s + _left_words(left) + same + earlier
        s += "%s. %s may have closed its copy already; what came back is here: " % (
            " (%s)" % why if why else "",
            away,
        )
        if left.get("folder"):
            s += "%s, on %s." % (left["folder"], left.get("branch") or "?")
        elif left.get("branch"):
            s += "the branch %s." % left["branch"]
        else:
            s += "its commits, under %s." % (left.get("ref") or HOME_REF + "?")
        return s + same + earlier
    if res.get("into") == "back":
        if state != "back":
            return (
                "%s is coming back into its own project, on %s, in %s; the move "
                "finishes once %s lets go of its copy." % (title, name, new, away)
            )
        s = "%s is back in its own project, on %s, in %s." % (title, name, new)
        both = [base] + ([old] if old and not res.get("tidied") else [])
        if res.get("notes") or res.get("changed"):
            s += " The return changed neither %s." % " nor ".join(both)
            if len(both) == 1:
                s = s.replace("changed neither", "did not change")
        elif len(both) == 2:
            s += " %s itself and %s are as they were." % (base, old)
        else:
            s += " %s itself is as it was." % base
        if added:
            s += " %s made on %s %s on top of where it left." % (
                _n(added, "commit"),
                away,
                "is" if added == 1 else "are",
            )
        if res.get("tidied"):
            s += " The folder it left from, %s, %s" % (
                old or "?",
                "had been tidied away" if res.get("pinned") else "is gone",
            )
            if res.get("kept"):
                s += "; the files git ignores that were set aside then are in %s" % (
                    res["kept"]
                )
            s += "."
        for note in res.get("notes") or []:
            s += " " + str(note)
        if res.get("changed"):
            s += " Changes made in %s since it left are there, not on %s." % (old, name)
        stayed = [str(x) for x in res.get("stayed") or []]
        if stayed:
            s += " Still only in %s: %s." % (old, "; ".join(stayed))
        if res.get("ignored_only"):
            s += (
                " The tidy keeps that folder for them, but Put away folders unused "
                "for a week, in Recently closed, does not look at files git "
                "ignores and would move them with it to Left over › Put away."
            )
        return s + _there_words(res, away) + earlier
    copy = str(res.get("copy") or "")
    s = "%s came back as a separate copy%s, not into its own project, because %s." % (
        title,
        (" in %s" % copy) if copy else "",
        why or "it could not be matched to it",
    )
    return s + _left_words(res.get("left")) + same + earlier


def short(res: Dict[str, Any]) -> str:
    """The outcome in one short line, for a toast (:func:`words` is its
    Details)."""
    title = str(res.get("title") or "it")
    name = str(res.get("branch") or "") or "a new branch"
    if res.get("state") == "stopped":
        if res.get("answered"):
            return "Bringing %s back stopped; it still runs on %s." % (
                title,
                res.get("from") or "the other computer",
            )
        return "Bringing %s back stopped; what came back is kept here." % title
    if res.get("into") == "back":
        if res.get("state") != "back":
            return "%s is coming back, on %s." % (title, name)
        old = "" if res.get("tidied") else " Its old folder is as it was."
        return "%s is back, on %s.%s" % (title, name, old)
    return "%s came back as a separate copy, because %s." % (
        title,
        str(res.get("why") or "it could not be matched to it").rstrip("."),
    )


# --------------------------------------------------------------------------- #
# the receiving side's calls
# --------------------------------------------------------------------------- #
def _find_move(
    rec: Dict[str, Any], sender: str, verified: bool
) -> Tuple[Optional[Dict[str, Any]], bool]:
    """The finished move this return undoes → ``(move, confirmed)``; ``(None,
    False)`` when none fits (not a session that left from here)."""
    from backend.web.core import inbox as _inbox
    from backend.web.core import placement_handoff as _ph

    came = str(rec.get("from_device") or "")
    if not came or came == "unknown-device":
        return None, False
    if sender and _inbox.device_label(sender) != came:
        return None, False
    cands = [
        m
        for m in _ph.finished_moves()
        if m.get("state") == "done"
        and not m.get("came_home")
        and m.get("left_folder")
        and _inbox.device_label(str(m.get("device") or "")) == came
    ]
    cands.sort(key=lambda m: -float(m.get("finished") or 0))
    named = str(rec.get("from_session") or "")
    by_title = [m for m in cands if named and m.get("remote_title") == named]
    marked = [m for m in cands if _expected(str(m.get("id") or ""))]
    if by_title:
        m = by_title[0]
    elif len(marked) == 1:
        m = marked[0]
    else:
        return None, False
    confirmed = (bool(rec.get("from_verified")) and verified) or any(
        x.get("id") == m.get("id") for x in marked
    )
    return m, confirmed


def arrive(
    inst: Any,
    title: str,
    handoff: Dict[str, Any],
    repo_path: str,
    sender: str = "",
    sender_verified: bool = False,
) -> Dict[str, Any]:
    """``placement_handoff.arm_receive``'s call for an in-place handoff →
    ``{}`` (not a session that left from here: as today), or the outcome:
    ``into: "back"`` with ``folder`` (the new folder it works in, its
    uncommitted work already laid in and checked; ``state: "landed"`` until
    :func:`finished`), or ``into: "copy"`` with ``why`` (as today, in
    ``repo_path``). Never raises."""
    base: Dict[str, Any] = {}
    try:
        from backend.web.core import inbox as _inbox

        rec = _inbox.bundle_at(repo_path)
        if not rec:
            return {}
        m, confirmed = _find_move(rec, sender, sender_verified)
        if m is None:
            return {}
        base = {
            "move": str(m.get("id") or ""),
            "title": title,
            "from": str(m.get("where") or m.get("device") or ""),
            "own": str(m.get("left_folder") or ""),
            "base": str(m.get("left_branch") or ""),
            "copy": str(rec.get("path") or repo_path),
            "hid": str(handoff.get("id") or ""),
        }
        if not confirmed:
            res = dict(
                base,
                into="copy",
                why="this computer could not confirm it came from %s"
                % (m.get("device") or "the computer it went to"),
            )
        else:
            patch = ""
            if handoff.get("transfer"):
                from backend.web.core import placement_handoff as _ph

                patch = _ph._patch_path(
                    str(handoff.get("transfer")),
                    str(handoff.get("file") or _ph.PATCH_NAME),
                )
            merges = rec.get("merges")
            there = rec.get("stays")
            res = come_home(
                m,
                received=str(rec.get("path") or ""),
                received_branch=str(rec.get("branch") or ""),
                received_head=str(rec.get("head") or ""),
                tree=str(handoff.get("tree") or ""),
                patch=patch,
                hid=str(handoff.get("id") or ""),
                title=title,
                merges=merges if isinstance(merges, int) else 0,
                skip=title,
            )
            res = dict(base, **res)
            if isinstance(there, dict):
                res["there"] = there
    except Exception as err:  # noqa: BLE001 — never in the way of today's copy
        if not base:
            return {}
        res = dict(
            base,
            into="copy",
            why="something went wrong while matching it: %s" % str(err)[:200],
        )
    if res.get("into") == "back":
        res["state"] = "landed"
    res["at"] = time.time()
    res["words"], res["short"] = words(res), short(res)
    _remember(res)
    if res.get("into") != "back":
        _record(res)
    return res


def finished(home: Dict[str, Any], title: str = "") -> Dict[str, Any]:
    """``placement_handoff.release``: the sender let go of its copy, so the
    session is back → the final outcome, with what is still only in the
    folder it left from, as it is now. Remembered and logged. Never
    raises."""
    res = dict(home, state="back", at=time.time())
    if title:
        res["title"] = title
    try:
        res.update(_now_here(res))
    except Exception:  # noqa: BLE001 — the words without it
        pass
    res["words"], res["short"] = words(res), short(res)
    _remember(res)
    _record(res)
    try:
        _mark(str(res.get("move") or ""), str(res.get("hid") or ""), state="back")
    except Exception:  # noqa: BLE001
        pass
    return res


def stopped(
    hid: str, why: str = "", skip: str = "", answered: bool = False
) -> Optional[Dict[str, Any]]:
    """The return ``hid`` stopped after it landed here, before the sender let
    go (the sender's abort, its copy here closed or never started, its last
    check failed). Nothing is put back or taken away: what it made stays,
    marked as left by a return that stopped → the outcome, else None (no
    such return here, or it finished). ``answered``: the sender itself
    stopped it, so it runs there still. Never raises."""
    try:
        with _LOCK:
            m, t = _find_try(hid)
            if m is None or t.get("state") not in ("trying", "landed"):
                return None
            mid = str(m.get("id") or "")
            _mark(mid, hid, state="stopped", stopped_at=time.time(), why=why)
        res = {
            "move": mid,
            "title": str(m.get("title") or ""),
            "from": str(m.get("where") or m.get("device") or ""),
            "own": str(m.get("left_folder") or ""),
            "base": str(m.get("left_branch") or ""),
            "hid": hid,
            "state": "stopped",
            "why": why,
            "answered": bool(answered),
            "left": _still_there(t),
            "at": time.time(),
        }
        res["words"], res["short"] = words(res), short(res)
        _remember(res)
        _record(res)
        return res
    except Exception:  # noqa: BLE001
        return None


def _find_try(hid: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """The move one of whose returns is ``hid``, and that return."""
    from backend.web.core import placement_handoff as _ph

    for m in _ph.finished_moves():
        for t in m.get("home_tries") or []:
            if isinstance(t, dict) and t.get("hid") == hid:
                return m, dict(t)
    return None, {}


def _mark(mid: str, hid: str, **fields: Any) -> None:
    """Change the return ``hid`` on move ``mid`` (``home_tries``), or add it."""
    from backend.web.core import placement_handoff as _ph

    if not mid or not hid:
        return
    m = _ph.move_by_id(mid) or {}
    tries = [dict(t) for t in m.get("home_tries") or [] if isinstance(t, dict)]
    for t in tries:
        if t.get("hid") == hid:
            t.update(fields)
            break
    else:
        tries.append(dict(fields, hid=hid))
    _note(mid, {"home_tries": tries[-MAX_TRIES:]})


def _still_there(t: Dict[str, Any]) -> Dict[str, Any]:
    """Of what a return made (its ``home_tries`` entry), what is still there:
    ``{branch, folder, ref}``."""
    repo = str(t.get("repo") or "")
    out: Dict[str, Any] = {}
    for key, ref in (
        ("branch", "refs/heads/%s" % t.get("branch")),
        ("ref", HOME_REF + str(t.get("hid") or "")),
    ):
        if (key != "branch" or t.get("branch")) and _maybe(
            "", "rev-parse", "--verify", "-q", ref, git_dir=repo
        ):
            out[key] = ref if key == "ref" else str(t["branch"])
    folder = str(t.get("folder") or "")
    if folder and os.path.isdir(folder):
        out["folder"] = folder
    return out


def left_by(path: str = "", branch: str = "") -> Optional[Dict[str, Any]]:
    """Whether the folder ``path`` or the branch ``branch`` is what a return
    that stopped left here → ``{title, hid, at, why, words}``, else None:
    for the tidy and the lists, to name it."""
    from backend.web.core import placement_handoff as _ph

    want = os.path.realpath(path) if path else ""
    for m in _ph.finished_moves():
        for t in m.get("home_tries") or []:
            if not isinstance(t, dict) or t.get("state") in ("landed", "back"):
                continue
            hit = (
                want and t.get("folder") and os.path.realpath(t["folder"]) == want
            ) or (branch and t.get("branch") == branch)
            if hit:
                return {
                    "title": str(m.get("title") or ""),
                    "hid": str(t.get("hid") or ""),
                    "at": float(t.get("stopped_at") or t.get("at") or 0),
                    "why": str(t.get("why") or ""),
                    "words": "left by a return of %s that stopped"
                    % (m.get("title") or "a session"),
                }
    return None


def _note(mid: str, fields: Dict[str, Any]) -> None:
    if not mid:
        return
    from backend.web.core import placement_handoff as _ph

    _ph.note_move(mid, **fields)


def _record(res: Dict[str, Any]) -> None:
    """The decision log ("What moved, and why"): a return asked from here is
    written there by ``placement_handoff.undo`` with these words; one the
    other computer started is written here, when it is true."""
    mid = str(res.get("move") or "")
    if not mid or _expected(mid):
        return
    try:
        from backend.web.core import placement_log as _log

        stop = res.get("state") == "stopped"
        _log.record(
            "move.undo_failed" if stop else "move.undone",
            str(res.get("title") or ""),
            str(res.get("from") or ""),
            "%s %s — %s"
            % (
                "moving back from" if stop else "moved back from",
                res.get("from") or "?",
                res.get("words"),
            ),
            id=mid,
            came_home=str(res.get("state") or res.get("into") or ""),
        )
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# what is only in the folder it left from
# --------------------------------------------------------------------------- #
def _now_here(res: Dict[str, Any]) -> Dict[str, Any]:
    """At release: what only the folder it left from holds now, and what
    the person should know about it and its branch. Read-only: nothing in
    that folder is written (temporary indexes, no locks)."""
    old, new = str(res.get("own") or ""), str(res.get("folder") or "")
    out: Dict[str, Any] = {"changed": False, "stayed": [], "ignored_only": False}
    if res.get("tidied") or not old or not os.path.isdir(old):
        return out
    try:
        now = _tree_of(old)
    except Exception:  # noqa: BLE001
        now = ""
    left = str(res.get("left_tree") or "")
    out["changed"] = bool(now and left and now != left)
    stayed: List[str] = []
    # Files git ignores, by their bytes: not rebuilt output, not the same
    # file in the new folder or the main checkout (an edited .env is only
    # here even when setup put the main checkout's .env in the new folder).
    try:
        from backend.web.core import worktree_gc as gc

        risk = gc.at_risk_ignored(old, new, full=True)
        main = gc.main_repo_of(old)
        files = [
            f
            for f in risk["files"]
            if not (
                main
                and gc.norm(main) != gc.norm(old)
                and gc._same_file(os.path.join(old, f), os.path.join(main, f))
            )
        ]
        if files:
            stayed.append("files git ignores (%s)" % _names(files))
        elif not risk["complete"]:
            stayed.append("perhaps files git ignores (they could not all be read)")
        # Only a folder MindFlock made is one that Put away folders unused for
        # a week may take.
        out["ignored_only"] = bool(stayed) and _made_here(old)
    except Exception:  # noqa: BLE001
        pass
    from backend.web.core import finished_tidy as _ft

    staged = staged_only_strict(old) or []
    secrets = [str(p) for p in res.get("left_out") or []]
    for what, names in (
        (
            "the bytes of files a git filter changes, which differ in the new folder",
            _ft.filtered_only_here(old, new) if new and os.path.isdir(new) else [],
        ),
        (
            "a staged version of %s that differs from the file"
            % _n(len(staged), "file"),
            staged,
        ),
        ("the files kept here as secrets when it left", secrets),
    ):
        if names:
            stayed.append("%s (%s)" % (what, _names(names)))
    out["stayed"] = stayed
    return out


def _notes(m: Dict[str, Any], repo: str, skip: str) -> List[str]:
    """What happened here meanwhile that the person needs to know, in
    sentences. None of it is touched or is a reason to fall back."""
    base = str(m.get("left_branch") or "")
    h0 = str(m.get("left_head") or "")
    old = str(m.get("left_folder") or "")
    out: List[str] = []
    tip = _maybe(
        "", "rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % base, git_dir=repo
    )
    if not tip:
        out.append("%s is not in the repository any more." % base)
    elif tip != h0:
        own = _maybe("", "rev-list", "--count", "%s..%s" % (h0, tip), git_dir=repo)
        on_top = _git("", "merge-base", "--is-ancestor", h0, tip, git_dir=repo)
        if own.isdigit() and int(own) and on_top.returncode == 0:
            out.append(
                "%s has %s of its own made here since it left; %s not in the new "
                "branch."
                % (base, _n(int(own), "commit"), "it is" if own == "1" else "they are")
            )
        else:
            out.append(
                "%s was moved here since it left (it was at %s, it is at %s now); "
                "the new branch starts from where it was." % (base, h0[:10], tip[:10])
            )
    try:
        who = _live(old, skip) if old and os.path.isdir(old) else ""
    except Fallback:
        who = ""
    if who:
        out.append("The session %s works in %s." % (who, old))
    return out


# --------------------------------------------------------------------------- #
# the commits that came back
# --------------------------------------------------------------------------- #
def _import(git_dir: str, received: str, branch: str, head: str, hid: str) -> str:
    """Fetch the inbox copy's branch into ``refs/mindflock/home/<hid>`` →
    its tip. The inbox copy is bundled IN the inbox (its isolation), and the
    bundle fetched here with objects checked and no global config."""
    from backend.web.core import session_bundle as _bundle

    if not received or not _bundle.valid_branch(branch):
        raise Fallback("the copy that came back has no usable branch")
    ref = HOME_REF + hid
    if _maybe("", "rev-parse", "--verify", "-q", ref, git_dir=git_dir):
        raise Fallback("%s already exists here" % ref)
    got = gitutil.git(
        ["rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % branch],
        received,
        timeout=GIT_TIMEOUT,
        env=_isolated(),
        stdin=subprocess.DEVNULL,
    )
    tip = (got.stdout or "").strip() if got.returncode == 0 else ""
    if not tip or (head and tip != head):
        raise Fallback("the copy that came back changed after it arrived")
    tmp = tempfile.mkdtemp(prefix="mf-home-")
    try:
        path = os.path.join(tmp, "back.bundle")
        cp = gitutil.git(
            ["-c", "core.hooksPath=" + os.devnull, "bundle", "create", "-q", path]
            + ["refs/heads/" + branch],
            received,
            timeout=GIT_TIMEOUT,
            env=_isolated(),
            stdin=subprocess.DEVNULL,
        )
        if cp.returncode != 0:
            raise Fallback("git could not read the copy that came back")
        safe = "fetch.fsckObjects=true transfer.fsckObjects=true protocol.allow=never"
        cfg = [
            x for o in (safe + " protocol.file.allow=always").split() for x in ("-c", o)
        ]
        cp = _git(
            "",
            *cfg,
            *"fetch -q --no-tags --no-write-fetch-head --no-recurse-submodules".split(),
            path,
            "refs/heads/%s:%s" % (branch, ref),
            git_dir=git_dir,
            env=_isolated(),
        )
        if cp.returncode != 0:
            raise Fallback(
                "git would not take the commits that came back: %s"
                % ((cp.stderr or "").strip().splitlines() or ["?"])[-1][:200]
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    got_tip = _maybe("", "rev-parse", "--verify", "-q", ref, git_dir=git_dir)
    if got_tip != tip:
        raise Fallback("the commits that came back did not arrive whole")
    return tip


def _align(git_dir: str, came: str, tip: str) -> List[Dict[str, Any]]:
    """The commits made away, oldest first: the bundle's history must be one
    straight line whose first commits are the branch's own here, down from
    ``tip``. Raises Fallback."""
    rows = _out(
        "",
        *"rev-list --first-parent --reverse --parents -n".split(),
        str(MAX_CHAIN + 1),
        came,
        git_dir=git_dir,
    ).splitlines()
    chain = [r.split() for r in rows if r.strip()]
    if not chain or len(chain) > MAX_CHAIN:
        raise Fallback("the history that came back is longer than MindFlock matches")
    for i, row in enumerate(chain):
        if i == 0 and len(row) != 1:
            raise Fallback(
                "the history that came back does not start with its own snapshot"
            )
        if i > 0 and (len(row) != 2 or row[1] != chain[i - 1][0]):
            raise Fallback("the history that came back is not one straight line")
    came_ids = [r[0] for r in chain]
    here = _out(
        "", "rev-list", "--first-parent", "-n", str(len(came_ids)), tip, git_dir=git_dir
    ).split()
    cache: Dict[str, Dict[str, Any]] = {}

    def c(sha: str) -> Dict[str, Any]:
        if sha not in cache:
            cache[sha] = _commit(sha, git_dir)
        return cache[sha]

    for j in range(len(came_ids) - 1, -1, -1):
        if j >= len(here):
            continue
        if _field(c(came_ids[j]), b"tree") != _field(c(here[0]), b"tree"):
            continue
        ok = True
        for i in range(j, -1, -1):
            k = j - i
            if k >= len(here):
                ok = False
                break
            a, b = c(came_ids[i]), c(here[k])
            if i == 0:
                ok = _field(a, b"tree") == _field(b, b"tree")
            else:
                ok = _same_commit(a, b)
            if not ok:
                break
        if ok:
            return [c(x) for x in came_ids[j + 1 :]]
    raise Fallback("the commits that came back do not start from the ones it left with")


def _write_chain(git_dir: str, tip: str, new: List[Dict[str, Any]]) -> str:
    prev = tip
    for c in new:
        cp = _git(
            "",
            *"hash-object -t commit -w --stdin".split(),
            git_dir=git_dir,
            input=_reparent(c, prev),
            text=False,
        )
        sha = (cp.stdout or b"").strip()
        if cp.returncode != 0 or not _SHA_RE.match(sha):
            raise Fallback("git would not write a commit that came back")
        prev = sha.decode()
    return prev


def _tree_after(git_dir: str, head: str, patch: str) -> str:
    """The tree of ``head`` with the received patch laid over it."""
    with tempfile.TemporaryDirectory(prefix="mf-home-ix-") as tmp:
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
        _out("", "read-tree", head, git_dir=git_dir, env=env)
        if patch and os.path.getsize(patch) > 0:
            cp = _git(
                "",
                *"apply --cached --binary --whitespace=nowarn".split(),
                patch,
                git_dir=git_dir,
                env=env,
            )
            if cp.returncode != 0:
                raise Fallback(
                    "its uncommitted work does not fit the commits that came back"
                )
        return _out("", "write-tree", git_dir=git_dir, env=env)


def staged_only_strict(folder: str) -> Optional[List[str]]:
    """Paths whose staged version is neither HEAD's nor the file's: that
    version is only in this folder's index; None when git can't say (what
    lets a tidy keep a folder it can't read). Read through a copy of the
    index; the real one is never written."""
    index = _maybe(
        folder, "rev-parse", "--path-format=absolute", "--git-path", "index", env=_QUIET
    )
    if not index:
        return None
    if not os.path.isfile(index):
        return []  # no index: nothing staged
    try:
        with tempfile.TemporaryDirectory(prefix="mf-home-ix-") as tmp:
            copy = os.path.join(tmp, "index")
            shutil.copyfile(index, copy)
            staged = _maybe(folder, "write-tree", env=dict(_QUIET, GIT_INDEX_FILE=copy))
        files = _tree_of(folder)
    except Exception:  # noqa: BLE001
        return None
    if not staged or not files:
        return None
    out = []
    for a, b in (("HEAD", staged), (staged, files)):
        cp = _git(folder, "diff-tree", "-r", "-z", "--name-only", a, b, env=_QUIET)
        if cp.returncode != 0:
            return None
        out.append({p for p in (cp.stdout or "").split("\0") if p})
    return sorted(out[0] & out[1])


def come_home(m: Dict[str, Any], **kw: Any) -> Dict[str, Any]:
    """Bring the return ``hid`` of move ``m`` home (``kw``: :func:`_come_home`'s)
    → ``{into: "back", folder, branch, ...}`` or ``{into: "copy", why,
    left?}``. Never raises (a kill leaves only what it added, named by the
    move's ``home_tries``)."""
    with _LOCK:
        try:
            return _come_home(m, **kw)
        except Fallback as fb:
            out: Dict[str, Any] = {"into": "copy", "why": fb.why}
            out.update(
                {k: v for k, v in (("left", fb.left), ("earlier", fb.earlier)) if v}
            )
            return out
        except Exception as err:  # noqa: BLE001 — nothing was made yet
            return {"into": "copy", "why": "something went wrong: %s" % str(err)[:200]}


def _repo(m: Dict[str, Any]) -> str:
    """The repository the move left from, as the move recorded it (its
    common git dir, else the folder it left from) → its git dir. Raises
    Fallback."""
    old = str(m.get("left_folder") or "")
    for cand in (str(m.get("left_repo") or ""), old):
        if not cand or not os.path.isdir(cand):
            continue
        got = _maybe(
            cand, "rev-parse", "--path-format=absolute", "--git-common-dir", env=_QUIET
        )
        if got and os.path.isdir(got):
            return got
    raise Fallback(
        "the repository it left from is not here any more (%s)"
        % (m.get("left_repo") or old or "not recorded")
    )


def _new_name(repo: str, base: str, claimed: Tuple[str, ...] = ()) -> str:
    """The first free name of ``<base>-back``, ``-back-2`` ... (a second trip
    of ``x-back`` gives ``x-back-2``). Names are compared without case: on a
    disk that ignores case, sess/X-back and sess/x-back are one file."""
    from backend.web.core import session_bundle as _bundle

    taken = {
        ln.strip().lower()
        for ln in _maybe(
            "", "for-each-ref", "--format=%(refname)", "refs/heads/", git_dir=repo
        ).splitlines()
    } | {("refs/heads/" + c).lower() for c in claimed if c}
    root = re.sub(r"-back(?:-\d+)?$", "", base) or base
    for i in range(1, MAX_BACK + 1):
        name = root + ("-back" if i == 1 else "-back-%d" % i)
        if not _bundle.valid_branch(name):
            break
        ref = ("refs/heads/" + name).lower()
        # A branch inside it (x-back/y) takes the name too.
        if ref in taken or any(t.startswith(ref + "/") for t in taken):
            continue
        return name
    raise Fallback("no free name for a new branch beside %s" % base)


def _earlier(m: Dict[str, Any], hid: str, skip: str) -> str:
    """What earlier returns of this move left here, as a sentence ("" =
    nothing). One killed while it was being made is marked as stopped now.
    Raises Fallback while another return of it is arriving."""
    from backend.web.core import placement_handoff as _ph

    left: List[Dict[str, Any]] = []
    for t in (_ph.move_by_id(str(m.get("id") or "")) or m).get("home_tries") or []:
        if not isinstance(t, dict) or t.get("hid") == hid:
            continue
        if t.get("state") in ("back",):
            continue
        folder = str(t.get("folder") or "")
        if t.get("state") in ("trying", "landed") and folder and os.path.isdir(folder):
            try:
                who = _live(folder, skip)
            except Fallback:
                who = "?"
            if who:
                raise Fallback(
                    "an earlier return of it is still arriving here, in %s" % folder
                )
        if t.get("state") != "stopped":
            _mark(
                str(m.get("id") or ""),
                str(t.get("hid") or ""),
                state="stopped",
                stopped_at=time.time(),
                why="MindFlock stopped while it was being made",
            )
            _unlock(str(t.get("repo") or ""), folder)
        there = _still_there(t)
        if there.get("branch") or there.get("folder"):
            left.append(there)
    if not left:
        return ""
    if len(left) == 1:
        made = _made_words(left[0])
        return "An earlier return of it left %s here; %s." % (
            made,
            "they stay" if " and " in made else "it stays",
        )
    return (
        "%d earlier returns of it that stopped left their branches and folders "
        "here (the newest: %s); they stay." % (len(left), _made_words(left[-1]))
    )


def _unlock(repo: str, folder: str) -> None:
    """A kill during ``git worktree add`` leaves the new folder locked
    ("initializing"), so no tidy would take it: unlocked. Never raises."""
    lock = os.path.join(
        _maybe(folder, "rev-parse", "--absolute-git-dir") or "-", "locked"
    )
    try:
        with open(lock, encoding="utf-8", errors="replace") as f:
            if f.read().strip() == "initializing":
                _git("", "worktree", "unlock", folder, git_dir=repo)
    except OSError:
        pass


def _room(repo: str, tree: str, where: str) -> None:
    """Raises Fallback when the disk at ``where`` has no room for the files
    of ``tree``: checked before anything is made."""
    rows = _maybe("", "ls-tree", "-r", "-l", tree, git_dir=repo).splitlines()
    need = sum(int(r.split()[3]) for r in rows if r.split()[3:4] != ["-"]) + SPARE_BYTES
    try:
        free = shutil.disk_usage(where).free
    except OSError:
        return  # (the steps say it, if it does not fit)
    if free < need:
        raise Fallback(
            "the disk here has %d MB free, and its files need %d MB"
            % (free >> 20, need >> 20)
        )


def _come_home(
    m: Dict[str, Any],
    *,
    received: str,
    received_branch: str,
    received_head: str,
    tree: str,
    patch: str,
    hid: str,
    title: str = "",
    merges: int = 0,
    skip: str = "",
) -> Dict[str, Any]:
    from backend.web.core import placement_handoff as _ph

    mid = str(m.get("id") or "")
    base = str(m.get("left_branch") or "")
    h0 = str(m.get("left_head") or "")
    old = str(m.get("left_folder") or "").rstrip(os.sep)
    earlier = ""
    try:
        if merges:
            raise Fallback(
                "%s made on the other computer, which a bundle carries as plain "
                "commits without what %s merged"
                % (_n(merges, "merge"), "it" if merges == 1 else "they")
            )
        if not base or not h0 or not old or not hid:
            raise Fallback("the move did not record the branch and commit it left with")
        if received_branch != base:
            raise Fallback(
                "the copy that came back is on another branch (%s, not %s)"
                % (received_branch or "none", base)
            )
        _step("choose")
        repo = _repo(m)
        if not _maybe(
            "", "rev-parse", "--verify", "-q", h0 + "^{commit}", git_dir=repo
        ):
            raise Fallback(
                "the commit it left with, %s, is not in the repository any more"
                % h0[:10]
            )
        earlier = _earlier(m, hid, skip)
        _mark(mid, hid, repo=repo, state="trying", at=time.time())
        _step("import")
        came = _import(repo, received, received_branch, received_head, hid)
        _step("align")
        h1 = _write_chain(repo, h0, _align(repo, came, h0))
        ref = HOME_REF + hid
        # A ref _import made create-only a moment ago, in this very call
        # (nothing of anyone's on it yet): moved with its old value checked.
        _out("", "update-ref", ref, h1, came, git_dir=repo)
        t1 = _tree_after(repo, h1, patch)
        if tree and t1 != tree:
            raise Fallback(
                "its commits and uncommitted work do not make its files there"
            )
        # (Not a name an earlier return of it chose: what is on a name is
        # then that return's for sure, for the words and left_by.)
        claimed = tuple(
            str(t.get("branch") or "")
            for t in (_ph.move_by_id(mid) or m).get("home_tries") or []
        )
        name = _new_name(repo, base, claimed)
        # Beside the top folder of its checkout (a session run in a sub
        # folder of it would otherwise come back inside the person's files).
        top = os.path.isdir(old) and _maybe(old, "rev-parse", "--show-toplevel")
        new = (
            (top or old).rstrip(os.sep)
            + "-back-"
            + re.sub(r"[^0-9A-Za-z]", "", hid)[:8]
        )
        if os.path.lexists(new):
            raise Fallback("a folder %s is in the way" % new)
        notes = _notes(m, repo, skip)
        _room(repo, t1, os.path.dirname(new))
    except BaseException as err:
        raise _stop(err, mid, hid, earlier, marked=_find_try(hid)[0] is not None)
    t: Dict[str, Any] = {"repo": repo, "branch": name, "folder": new, "head": h1}
    _mark(mid, hid, **t)
    try:
        _step("branch")
        made = ["-m", "mindflock: came back", "refs/heads/" + name, h1, ""]
        cp = _git("", "update-ref", *made, git_dir=repo)
        if cp.returncode != 0:
            raise Fallback("git would not make the branch %s" % name)
        _step("worktree")
        cp = _git("", "worktree", "add", "-q", new, name, git_dir=repo)
        if cp.returncode != 0:
            raise Fallback(
                "git would not make the folder %s: %s"
                % (new, ((cp.stderr or "").strip().splitlines() or ["?"])[-1][:200])
            )
        _named(new, repo, name, title or str(m.get("title") or ""))
        _step("files")
        if patch and os.path.getsize(patch) > 0:
            cp = _git(new, "apply", "--binary", "--whitespace=nowarn", patch)
            if cp.returncode != 0:
                raise Fallback("its uncommitted work did not go into %s" % new)
        _step("check")
        if _tree_of(new) != t1:
            raise Fallback("the files in %s are not the ones it had there" % new)
        _step("done")
    except BaseException as err:
        raise _stop(err, mid, hid, earlier, made=dict(t, hid=hid))
    _mark(mid, hid, state="landed")
    gone = not os.path.isdir(old)
    return {
        "into": "back",
        "folder": new,
        "branch": name,
        "base": base,
        "added": int(
            _maybe("", "rev-list", "--count", "%s..%s" % (h0, h1), git_dir=repo) or 0
        ),
        "head": h1,
        "tree": t1,
        "tidied": gone,
        "pinned": gone and _pinned(repo, old),
        "kept": _kept_aside(old) if gone else "",
        "left_tree": str(m.get("left_tree") or ""),
        "left_head": h0,
        "left_out": list(m.get("left_out") or []),
        "notes": notes,
        "earlier": earlier,
    }


def _live(folder: str, skip: str = "") -> str:
    """The title of a session here (not ``skip``) that works in ``folder``,
    or waits to start there, else "". Raises Fallback when this computer
    can't tell."""
    try:
        from backend.web.core import placement_handoff as _ph

        insts = list(_ph._srv().ENGINE.instances.items())
    except Exception:  # noqa: BLE001
        raise Fallback(
            "this computer could not tell whether a session works in %s" % folder
        ) from None
    for t, inst in insts:
        if skip and t == skip:
            continue
        try:
            at = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001
            at = ""
        if not at and getattr(inst, "InPlace", False):
            at = getattr(inst, "Path", "") or ""
        if at and os.path.realpath(at) == os.path.realpath(folder):
            return str(t)
    return ""


def agent_line(home: Dict[str, Any]) -> str:
    """The line put before the moved session's brief when it came home."""
    folder = home.get("folder") or "?"
    branch = home.get("branch") or "a new branch"
    base = home.get("base") or "its branch"
    away = home.get("from") or "the other computer"
    old = home.get("own") or ""
    line = (
        "You came back to this computer into your own project, on a new branch, "
        "%s, in a new folder, %s. The commits made on %s are on top of the ones "
        "you left %s with, and your uncommitted work is back as uncommitted "
        "changes. " % (branch, folder, away, base)
    )
    if old and not home.get("tidied"):
        line += (
            "The folder you left from, %s, and %s stay as they were, for the "
            "person: do not work there. " % (old, base)
        )
    return line + (
        "What the brief below says about a new repository with no remote does not "
        "apply here.\n\n"
    )


def _reset_for_tests() -> None:
    with _STATE_LOCK:
        _EXPECT.clear()
        _OUTCOME.clear()


def _named(new: str, repo: str, branch: str, title: str) -> None:
    """The new folder goes on MindFlock's list of worktrees it made (so no
    sweep takes it for a stray), its branch marked as one it did not cut
    (so no cleanup ever deletes the branch). Never raises."""
    try:
        from backend.session.git import created as _created
        from backend.web.core import worktree_gc as gc

        _created.record_created(
            new, gc.main_repo_of(new) or repo, branch, title=title, existing_branch=True
        )
    except Exception:  # noqa: BLE001
        pass


def _stop(
    err: BaseException,
    mid: str,
    hid: str,
    earlier: str,
    marked: bool = True,
    made: Optional[Dict[str, Any]] = None,
) -> BaseException:
    """A return stopped by ``err``: nothing is taken away; it is marked as
    stopped, what it made unlocked and named → what to raise (a Fallback,
    or ``err`` itself when it is no Exception: a kill, an interrupt)."""
    fb = (
        err
        if isinstance(err, Fallback)
        else Fallback(
            "it stopped while it was being made: %s"
            % (str(err)[:200] or type(err).__name__)
        )
    )
    if marked:
        _mark(mid, hid, state="stopped", stopped_at=time.time(), why=fb.why)
    if made:
        _unlock(str(made.get("repo") or ""), str(made.get("folder") or ""))
        fb.left = _still_there(made)
    fb.earlier = earlier
    return fb if isinstance(err, Exception) else err


def _made_here(folder: str) -> bool:
    """Whether MindFlock made the worktree ``folder`` (its list of them)."""
    try:
        from backend.session.git import created as _created

        return _created._norm(folder) in _created.load_records()
    except Exception:  # noqa: BLE001
        return False


def _pinned(repo: str, folder: str) -> bool:
    """Whether the tidy took ``folder`` away with its work kept."""
    try:
        from backend.web.core import finished_tidy as _ft

        main = os.path.dirname(repo) if os.path.basename(repo) == ".git" else repo
        return _ft._pinned(main, folder)
    except Exception:  # noqa: BLE001
        return False


def _kept_aside(old: str) -> str:
    """Where the finished-session tidy set aside the ignored files of the
    folder ``old`` when it removed it ("" when nothing is there)."""
    try:
        from backend.web.core import finished_tidy as _ft

        kept = _ft.kept_dir(old)
        if os.path.isdir(kept) and os.listdir(kept):
            return kept
    except Exception:  # noqa: BLE001
        pass
    return ""
