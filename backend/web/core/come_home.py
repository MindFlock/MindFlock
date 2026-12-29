"""A moved session that comes back by bundle lands in its OWN repository —
on its own branch, in its own folder — instead of a new repository in the
inbox (docs/devices.md "When it comes back").

A session moved to a computer without its repository travels as a git
bundle (:mod:`backend.web.core.session_bundle`): one snapshot commit, then
its own commits re-created on it (same trees, authors, dates, messages; new
hashes). Bringing it back does the same the other way, so it arrives as a
bundle again. Without this module it is unpacked into a NEW repository in
the inbox, and the original folder and branch here are never touched again.

**When.** :func:`arrive` is called by ``placement_handoff.arm_receive`` for
a handoff that starts in place in a bundle's inbox copy. It looks for the
finished move that took this very session from here to the computer it now
comes from (``placement_handoff`` ``_DONE``: ``device``, ``remote_title``,
``left_folder``, ``left_tree``, and on newer records ``left_head``,
``left_branch``, ``left_repo``). Only that record chooses the folder and
repository here: nothing in the bundle, its manifest or the request names
a path. The sender must be the computer the move went to: the link says so
(both the transfer and the create verified), or this computer asked that
computer for this very move back a moment ago (:func:`expect`, from
``placement_handoff.undo``).

**What must still hold, or it falls back.** The branch here is still where
it was when the session left; its folder is still on that branch with the
same files (``left_tree``, every uncommitted and untracked file counted);
nothing stayed behind as a secret (a file the move left here would be
removed); the bundle's history is one straight line whose first commits
are the ones that left (same trees, authors, committers and messages, the
first one judged by its tree alone: it may be the snapshot), so only the
commits made away are new; and those commits plus the patch that came with
them make exactly the tree the sender says it sent. Anything else — or git
refusing any step — and nothing here is written: the session comes back as
today, a separate copy in the inbox, and the move's result says which
folder it is in and why it could not go into its own (:func:`words`).

**How it writes, in order** (:func:`come_home`):

1. The inbox copy's branch is bundled again (run in the inbox, under its
   isolation) and fetched into the repository here under a ref of its own,
   ``refs/mindflock/home/<id>`` (created, never overwritten; objects
   checked, no hooks, no global config).
2. The commits made away are written again on top of the branch's tip here
   — the same commit, byte for byte, with only its parent changed (a
   signature, no longer valid, is dropped; the trailing blank line the
   bundle's re-creation adds to a message is taken off) — and the ref is
   moved to that new tip by compare-and-swap.
3. The folder's state as it is now (its uncommitted work included) is
   pinned as a commit under ``refs/mindflock/left/<id>``.
4. What will be tried is written on the move record (``home_try``) before
   anything in the folder changes, so a stop after this point is
   recognised next time.
5. The folder's files go from the tree they had when it left to the tree
   that came back (one ``git apply`` of their difference, checked first:
   it refuses to overwrite a file it does not expect), then its index is
   set to the new tip (edits unstaged, new files untracked, as a move
   leaves them everywhere), then the folder's tree is checked.
6. Only then the branch moves forward: ``git update-ref refs/heads/<b>
   <new> <old>``, a fast-forward compare-and-swap. If it fails, steps 5
   are undone (the files back by the reverse patch, the index file back
   from its copy) and it falls back.

A folder tidied away after the move (the finished-session tidy) gets a new
worktree of its repository instead, beside where the old one was: the
branch moves forward first (compare-and-swap), then ``git worktree add``
(no force); if git refuses, the branch is moved back by compare-and-swap
to exactly where it was and it falls back. The patch is then laid over the
new worktree the usual way (``placement_handoff.receive_now``).

**A stop at any point** loses nothing: before step 5 nothing in the folder
or branch changed (only refs of its own were added); during step 5 the
work is in the folder's files and in ``refs/mindflock/home/<id>``, the
earlier state in ``refs/mindflock/left/<id>``, the branch still where it
was; after step 6 it is done. The sender, never told the move finished,
keeps its copy running there: one live copy. The next attempt accepts the
folder either as it left or exactly as a previous attempt made it
(``home_try``); any state in between falls back.

Never forced, never reset, no file or branch deleted, nothing run from
the received repository.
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
LEFT_REF = "refs/mindflock/left/"
_HID_RE = re.compile(r"^[a-f0-9]{8,32}$")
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
_IDENTITY = {
    "GIT_AUTHOR_NAME": "MindFlock",
    "GIT_AUTHOR_EMAIL": "mindflock@localhost",
    "GIT_COMMITTER_NAME": "MindFlock",
    "GIT_COMMITTER_EMAIL": "mindflock@localhost",
}

_LOCK = threading.Lock()  # one come-home at a time
_STATE_LOCK = threading.Lock()
#: move id → {"device", "remote_title", "at"}: Bring back asked from here.
_EXPECT: Dict[str, Dict[str, Any]] = {}
#: move id → the newest outcome of a return of that move.
_OUTCOME: Dict[str, Dict[str, Any]] = {}

#: Tests: called with each step's name before it runs (raise to stop there).
_STEP: Optional[Callable[[str], None]] = None


class Fallback(Exception):
    """It cannot go into its own folder: ``why`` in plain words."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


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


def _commit(where: str, sha: str, git_dir: str = "") -> Dict[str, Any]:
    """A commit's headers and message, as bytes."""
    cp = _git(where, "cat-file", "commit", sha, git_dir=git_dir, text=False)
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
# Bring back asked from here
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
    """The newest return of move ``mid`` (since ``since``) → the outcome
    (:func:`come_home`'s), else None."""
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


def words(res: Dict[str, Any]) -> str:
    """The outcome in one or two plain sentences, for the move's result."""
    title = str(res.get("title") or "it")
    branch = str(res.get("branch") or "")
    added = int(res.get("added") or 0)
    away = str(res.get("from") or "the other computer")
    extra = (
        "; %d commit%s made on %s added on top"
        % (added, "" if added == 1 else "s", away)
        if added
        else ""
    )
    if res.get("into") == "original":
        return "%s is back in its own folder, %s, on %s%s." % (
            title,
            res.get("folder") or "?",
            branch or "its branch",
            extra,
        )
    if res.get("into") == "new_worktree":
        return (
            "%s is back in its own repository, on %s%s, in a new folder %s "
            "(the folder it left from had been tidied away)."
            % (title, branch or "its branch", extra, res.get("folder") or "?")
        )
    own = str(res.get("own") or "")
    copy = str(res.get("copy") or "")
    s = "%s came back as a separate copy%s, not into its own folder%s, because %s." % (
        title,
        (" in %s" % copy) if copy else "",
        (" %s" % own) if own else "",
        str(res.get("why") or "it could not be matched to it").rstrip("."),
    )
    if res.get("undone") is False:
        s += (
            " Putting its own folder back as it was did not work either: its "
            "earlier state is kept in git as %s." % (res.get("left_ref") or "a ref")
        )
    elif own:
        s += " Nothing in its own folder was changed."
    return s


# --------------------------------------------------------------------------- #
# the receiving side's call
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
    ``into: "original" | "new_worktree"`` with ``folder`` (the session works
    there; ``applied``: its uncommitted work is already laid over), or
    ``into: "copy"`` with ``why`` (as today, in ``repo_path``). Never
    raises."""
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
            res = come_home(
                m,
                received=str(rec.get("path") or ""),
                received_branch=str(rec.get("branch") or ""),
                received_head=str(rec.get("head") or ""),
                tree=str(handoff.get("tree") or ""),
                patch=patch,
                hid=str(handoff.get("id") or ""),
                title=title,
                note=_note_try,
            )
            res = dict(base, **res)
    except Exception as err:  # noqa: BLE001 — never in the way of today's copy
        if not base:
            return {}
        res = dict(
            base,
            into="copy",
            why="something went wrong while matching it: %s" % str(err)[:200],
        )
    res["at"] = time.time()
    res["words"] = words(res)
    _remember(res)
    _record(res)
    return res


def _note_try(mid: str, fields: Dict[str, Any]) -> None:
    from backend.web.core import placement_handoff as _ph

    _ph.note_move(mid, **fields)


def _record(res: Dict[str, Any]) -> None:
    """The decision log ("What moved, and why"): a return asked from here is
    written there by ``placement_handoff.undo`` with these words; one the
    other computer started is written here."""
    mid = str(res.get("move") or "")
    if not mid or _expected(mid):
        return
    try:
        from backend.web.core import placement_log as _log

        _log.record(
            "move.undone",
            str(res.get("title") or ""),
            str(res.get("from") or ""),
            "moved back from %s — %s" % (res.get("from") or "?", res.get("words")),
            id=mid,
            came_home=str(res.get("into") or ""),
        )
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# the work
# --------------------------------------------------------------------------- #
def _bases(m: Dict[str, Any]) -> List[Dict[str, str]]:
    """The states the session's own folder may be in for it to come home:
    as it left, or exactly as an earlier attempt made it."""
    out = [
        {
            "folder": str(m.get("left_folder") or ""),
            "head": str(m.get("left_head") or ""),
            "tree": str(m.get("left_tree") or ""),
            "branch": str(m.get("left_branch") or ""),
            "repo": str(m.get("left_repo") or ""),
            "what": "left",
        }
    ]
    t = m.get("home_try")
    if isinstance(t, dict) and t.get("folder") and t.get("head") and t.get("tree"):
        out.append(
            {
                "folder": str(t.get("folder")),
                "head": str(t.get("head")),
                "tree": str(t.get("tree")),
                "branch": str(t.get("branch") or out[0]["branch"]),
                "repo": str(t.get("repo") or out[0]["repo"]),
                "what": "try",
            }
        )
    return out


def _folder_state(b: Dict[str, str]) -> Tuple[str, str, str]:
    """``(branch, tip, why)`` for an existing folder ``b["folder"]``: on which
    branch it is and where that branch is; ``why`` when it can't come home
    there."""
    f = b["folder"]
    top = _maybe(f, "rev-parse", "--show-toplevel")
    if not top:
        return "", "", "its folder %s is no longer a git checkout" % f
    if os.path.realpath(top) != os.path.realpath(f):
        return "", "", "its folder %s is not the top of its checkout" % f
    ref = _maybe(f, "symbolic-ref", "--quiet", "HEAD")
    if not ref.startswith("refs/heads/"):
        return "", "", "its folder %s is no longer on a branch" % f
    branch = ref[len("refs/heads/") :]
    if b["branch"] and branch != b["branch"]:
        return (
            "",
            "",
            "its folder %s is on the branch %s now, not %s" % (f, branch, b["branch"]),
        )
    tip = _maybe(f, "rev-parse", "--verify", "-q", ref + "^{commit}")
    if not tip:
        return "", "", "the branch %s has no commit here" % branch
    return branch, tip, ""


def _choose(m: Dict[str, Any]) -> Dict[str, str]:
    """Which state of its own folder it comes home to → a base with
    ``branch``, ``tip``, ``mode`` ("folder" | "tidied"). Raises Fallback."""
    reasons: List[str] = []
    for b in _bases(m):
        f = b["folder"]
        if not f:
            continue
        if os.path.lexists(f):
            branch, tip, why = _folder_state(b)
            if why:
                reasons.append(why)
                continue
            if b["head"] and tip != b["head"]:
                reasons.append(
                    "the branch %s here moved on since it left (it was at %s, it "
                    "is at %s now)" % (branch, b["head"][:10], tip[:10])
                )
                continue
            try:
                tree = _tree_of(f)
            except Exception as err:  # noqa: BLE001
                reasons.append("git could not read its folder %s: %s" % (f, err))
                continue
            if tree != b["tree"]:
                reasons.append(
                    "files in its folder %s changed since it left (git's tree of "
                    "it is %s, it was %s)" % (f, tree[:10], b["tree"][:10])
                )
                continue
            return dict(b, branch=branch, tip=tip, mode="folder")
        if b["what"] != "left":
            continue
        # Tidied away: a new worktree of its repository, if that is still here.
        repo = b["repo"]
        if not repo or not os.path.isdir(repo):
            reasons.append(
                "its folder %s is gone and %s"
                % (
                    f,
                    (
                        "so is the repository it was in (%s)" % repo
                        if repo
                        else "the move did not record which repository it was in"
                    ),
                )
            )
            continue
        if not _maybe("", "rev-parse", "--git-dir", git_dir=repo):
            reasons.append(
                "its folder %s is gone and %s is no longer a git repository" % (f, repo)
            )
            continue
        if not b["branch"] or not b["head"]:
            reasons.append(
                "its folder %s is gone and the move did not record its branch" % f
            )
            continue
        tip = _maybe(
            "",
            "rev-parse",
            "--verify",
            "-q",
            "refs/heads/%s^{commit}" % b["branch"],
            git_dir=repo,
        )
        if not tip:
            reasons.append(
                "its folder %s is gone and so is its branch %s" % (f, b["branch"])
            )
            continue
        if tip != b["head"]:
            reasons.append(
                "the branch %s here moved on since it left (it was at %s, it is at "
                "%s now)" % (b["branch"], b["head"][:10], tip[:10])
            )
            continue
        used = _checked_out(repo, b["branch"])
        if used:
            reasons.append("its branch %s is checked out in %s" % (b["branch"], used))
            continue
        return dict(b, tip=tip, mode="tidied")
    raise Fallback(reasons[0] if reasons else "the move did not record its folder")


def _checked_out(repo: str, branch: str) -> str:
    """The folder where ``branch`` is checked out, else ""."""
    listing = _maybe("", "worktree", "list", "--porcelain", git_dir=repo)
    path = ""
    for line in listing.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree ") :]
        elif line == "branch refs/heads/" + branch:
            return path or "another folder"
    return ""


def _import(
    where: str, git_dir: str, received: str, branch: str, head: str, hid: str
) -> str:
    """Fetch the inbox copy's branch into ``refs/mindflock/home/<hid>`` →
    its tip. The inbox copy is bundled IN the inbox (its isolation), and the
    bundle fetched here with objects checked and no global config."""
    from backend.web.core import session_bundle as _bundle

    if not received or not _bundle.valid_branch(branch):
        raise Fallback("the copy that came back has no usable branch")
    ref = HOME_REF + hid
    if _maybe(where, "rev-parse", "--verify", "-q", ref, git_dir=git_dir):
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
        cp = _git(
            where,
            "-c",
            "fetch.fsckObjects=true",
            "-c",
            "transfer.fsckObjects=true",
            "-c",
            "protocol.allow=never",
            "-c",
            "protocol.file.allow=always",
            "fetch",
            "-q",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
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
    got_tip = _maybe(where, "rev-parse", "--verify", "-q", ref, git_dir=git_dir)
    if got_tip != tip:
        raise Fallback("the commits that came back did not arrive whole")
    return tip


def _align(where: str, git_dir: str, came: str, tip: str) -> List[Dict[str, Any]]:
    """The commits made away, oldest first: the bundle's history must be one
    straight line whose first commits are the branch's own here, down from
    ``tip``. Raises Fallback."""
    rows = _out(
        where,
        "rev-list",
        "--first-parent",
        "--reverse",
        "--parents",
        "-n",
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
        where,
        "rev-list",
        "--first-parent",
        "-n",
        str(len(came_ids)),
        tip,
        git_dir=git_dir,
    ).split()
    cache: Dict[str, Dict[str, Any]] = {}

    def c(sha: str) -> Dict[str, Any]:
        if sha not in cache:
            cache[sha] = _commit(where, sha, git_dir)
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


def _write_chain(where: str, git_dir: str, tip: str, new: List[Dict[str, Any]]) -> str:
    prev = tip
    for c in new:
        cp = _git(
            where,
            "hash-object",
            "-t",
            "commit",
            "-w",
            "--stdin",
            git_dir=git_dir,
            input=_reparent(c, prev),
            text=False,
        )
        sha = (cp.stdout or b"").strip()
        if cp.returncode != 0 or not _SHA_RE.match(sha):
            raise Fallback("git would not write a commit that came back")
        prev = sha.decode()
    return prev


def _tree_after(where: str, git_dir: str, head: str, patch: str) -> str:
    """The tree of ``head`` with the received patch laid over it."""
    with tempfile.TemporaryDirectory(prefix="mf-home-ix-") as tmp:
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
        _out(where, "read-tree", head, git_dir=git_dir, env=env)
        if patch and os.path.getsize(patch) > 0:
            cp = _git(
                where,
                "apply",
                "--cached",
                "--binary",
                "--whitespace=nowarn",
                patch,
                git_dir=git_dir,
                env=env,
            )
            if cp.returncode != 0:
                raise Fallback(
                    "its uncommitted work does not fit the commits that came back"
                )
        return _out(where, "write-tree", git_dir=git_dir, env=env)


def _cas(where: str, git_dir: str, ref: str, new: str, old: str, why: str) -> bool:
    cp = _git(where, "update-ref", "-m", why, ref, new, old, git_dir=git_dir)
    return cp.returncode == 0


def _create_ref(where: str, git_dir: str, ref: str, sha: str) -> bool:
    cp = _git(
        where,
        "update-ref",
        "--stdin",
        git_dir=git_dir,
        input=("create %s %s\n" % (ref, sha)).encode(),
        text=False,
    )
    return cp.returncode == 0


def come_home(
    m: Dict[str, Any],
    *,
    received: str,
    received_branch: str,
    received_head: str,
    tree: str,
    patch: str,
    hid: str,
    title: str = "",
    note: Optional[Callable[[str, Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """Bring the session of the finished move ``m`` home from the inbox copy
    ``received`` (its branch ``received_branch`` at ``received_head``), with
    the uncommitted work ``patch`` (a path, "" = none) that together must
    make ``tree``. ``hid``: this return's move id (names the refs).
    ``note(move id, fields)`` writes onto the move record. → the outcome:
    ``into`` "original" / "new_worktree" (``folder``, ``branch``, ``added``,
    ``applied``) or "copy" (``why``; ``undone``: False when putting the
    folder back failed). Never raises Fallback; a stop (a BaseException)
    goes through."""
    if not _HID_RE.match(hid or ""):
        return {"into": "copy", "why": "the return has no usable id"}
    with _LOCK:
        try:
            return _come_home(
                m,
                received,
                received_branch,
                received_head,
                tree,
                patch,
                hid,
                title,
                note,
            )
        except Fallback as fb:
            return {"into": "copy", "why": fb.why, **getattr(fb, "extra", {})}


def _come_home(
    m: Dict[str, Any],
    received: str,
    received_branch: str,
    received_head: str,
    tree: str,
    patch: str,
    hid: str,
    title: str,
    note: Optional[Callable[[str, Dict[str, Any]], None]],
) -> Dict[str, Any]:
    if m.get("left_out"):
        names = ", ".join(str(p) for p in list(m.get("left_out") or [])[:5])
        raise Fallback(
            "some files stayed here as secrets when it left (%s), and putting it "
            "back into its own folder would remove them" % names
        )
    if m.get("left_branch") and received_branch != m.get("left_branch"):
        raise Fallback(
            "it came back on the branch %s, not %s, the one it left on"
            % (received_branch, m.get("left_branch"))
        )
    _step("choose")
    b = _choose(m)
    folder = b["folder"]
    tidied = b["mode"] == "tidied"
    where, git_dir = ("", b["repo"]) if tidied else (folder, "")
    branch, h0 = b["branch"], b["tip"]
    if received_branch != branch:
        raise Fallback(
            "it came back on the branch %s, not %s, the one its folder is on"
            % (received_branch, branch)
        )
    if not tidied and not b.get("repo"):
        b["repo"] = _maybe(
            folder, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
    _step("import")
    came = _import(where, git_dir, received, received_branch, received_head, hid)
    _step("align")
    new = _align(where, git_dir, came, h0)
    h1 = _write_chain(where, git_dir, h0, new)
    home_ref = HOME_REF + hid
    if h1 != came and not _cas(
        where, git_dir, home_ref, h1, came, "MindFlock: came back"
    ):
        raise Fallback("git would not record the commits that came back")
    t1 = _tree_after(where, git_dir, h1, patch)
    if not tree or t1 != tree:
        raise Fallback(
            "the work that came back is not the work that was sent (%s, not %s)"
            % (t1[:10], (tree or "?")[:10])
        )
    why = "MindFlock: %s came back" % (title or "a session")
    out = {"branch": branch, "added": len(new), "head": h1, "tree": t1}
    if tidied:
        return _into_new_worktree(m, b, h0, h1, t1, hid, why, note, out)
    return _into_folder(m, b, h0, h1, t1, hid, why, note, out)


def _into_folder(m, b, h0, h1, t1, hid, why, note, out) -> Dict[str, Any]:
    folder, branch, t0 = b["folder"], b["branch"], b["tree"]
    # 3. the folder as it is now, pinned.
    _step("pin")
    head_tree = _out(folder, "rev-parse", h0 + "^{tree}")
    pin = h0
    if t0 != head_tree:
        env = dict(_IDENTITY)
        pin = _out(
            folder,
            "commit-tree",
            "--no-gpg-sign",
            t0,
            "-p",
            h0,
            "-m",
            "MindFlock: %s's folder as it was before it came back"
            % (m.get("title") or "a session"),
            env=env,
        )
    left_ref = LEFT_REF + hid
    if not _create_ref(folder, "", left_ref, pin):
        raise Fallback("git would not keep the folder's state before it came back")
    diff = _git(
        folder,
        "diff",
        "--binary",
        "--full-index",
        "--no-renames",
        t0,
        t1,
        text=False,
    )
    if diff.returncode != 0:
        raise Fallback("git could not compare its folder with what came back")
    patch = diff.stdout or b""
    tmp = tempfile.mkdtemp(prefix="mf-home-")
    try:
        ppath = os.path.join(tmp, "home.patch")
        with open(ppath, "wb") as f:
            f.write(patch)
        if patch:
            cp = _git(
                folder, "apply", "--check", "--binary", "--whitespace=nowarn", ppath
            )
            if cp.returncode != 0:
                raise Fallback(
                    "git would not lay what came back over its folder: %s"
                    % ((cp.stderr or "").strip().splitlines() or ["?"])[-1][:200]
                )
        index = _out(
            folder, "rev-parse", "--path-format=absolute", "--git-path", "index"
        )
        saved = os.path.join(tmp, "index")
        had_index = os.path.exists(index)
        if had_index:
            shutil.copy2(index, saved)
        # 4. what is about to be tried, written down first.
        if note is not None:
            note(
                str(m.get("id") or ""),
                {
                    "home_try": {
                        "hid": hid,
                        "folder": folder,
                        "branch": branch,
                        "head": h1,
                        "tree": t1,
                        "repo": b.get("repo") or "",
                        "from_head": h0,
                        "from_tree": t0,
                        "at": time.time(),
                    }
                },
            )
        # 5. files, index, check; 6. the branch, forward only. Any failure
        # puts the folder back as it was (a stop goes straight through:
        # what it leaves is told in the module docstring).
        applied = False

        def undo(why: str) -> Fallback:
            return _undo(folder, ppath, index, saved, had_index, left_ref, why, applied)

        try:
            _step("files")
            if patch:
                cp = _git(folder, "apply", "--binary", "--whitespace=nowarn", ppath)
                if cp.returncode != 0:
                    raise undo(
                        "git refused to change its files: %s"
                        % ((cp.stderr or "").strip().splitlines() or ["?"])[-1][:200]
                    )
                applied = True
            _step("index")
            if _git(folder, "read-tree", h1).returncode != 0:
                raise undo("git refused to set its index")
            _git(folder, "update-index", "-q", "--refresh")
            _step("check")
            try:
                now = _tree_of(folder)
            except Exception:  # noqa: BLE001
                now = ""
            if now != t1:
                raise undo("its folder did not end up with the work that came back")
            _step("branch")
            if h1 != h0 and not _cas(folder, "", "refs/heads/" + branch, h1, h0, why):
                raise undo("the branch %s moved while it was coming back" % branch)
        except Fallback:
            raise
        except Exception as err:  # noqa: BLE001
            raise undo("something went wrong: %s" % str(err)[:200]) from None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _step("done")
    if note is not None:
        note(
            str(m.get("id") or ""),
            {"left_head": h1, "left_tree": t1, "left_branch": branch},
        )
    return dict(out, into="original", folder=folder, applied=True, left_ref=left_ref)


def _undo(
    folder, ppath, index, saved, had_index, left_ref, why, applied=True
) -> Fallback:
    """Put the folder back as it was (the files by the reverse patch, the
    index from its copy) → the Fallback to raise, saying whether it worked."""
    ok = True
    if applied and os.path.getsize(ppath) > 0:
        if _git(folder, "apply", "-R", "--check", "--binary", ppath).returncode == 0:
            ok = _git(folder, "apply", "-R", "--binary", ppath).returncode == 0
        else:
            ok = False
    try:
        if had_index:
            shutil.copy2(saved, index)
    except OSError:
        ok = False
    fb = Fallback(why)
    fb.extra = {"undone": ok, "left_ref": left_ref}  # type: ignore[attr-defined]
    return fb


def _into_new_worktree(m, b, h0, h1, t1, hid, why, note, out) -> Dict[str, Any]:
    repo, branch, old = b["repo"], b["branch"], b["folder"]
    new = "%s-back-%s" % (old.rstrip("/\\"), hid[:8])
    if os.path.lexists(new):
        raise Fallback("a folder %s is already there" % new)
    if note is not None:
        note(
            str(m.get("id") or ""),
            {
                "home_try": {
                    "hid": hid,
                    "folder": new,
                    "branch": branch,
                    "head": h1,
                    "tree": t1,
                    "repo": repo,
                    "from_head": h0,
                    "at": time.time(),
                }
            },
        )
    _step("branch")
    ref = "refs/heads/" + branch
    if h1 != h0 and not _cas("", repo, ref, h1, h0, why):
        raise Fallback("the branch %s moved while it was coming back" % branch)
    _step("worktree")
    cp = _git("", "worktree", "add", "-q", new, branch, git_dir=repo)
    if cp.returncode != 0:
        back = h1 == h0 or _cas("", repo, ref, h0, h1, why + " (put back)")
        fb = Fallback(
            "git would not make a new folder for it: %s"
            % ((cp.stderr or "").strip().splitlines() or ["?"])[-1][:200]
        )
        if not back:
            fb.why += "; its branch %s now has the commits made away" % branch
        raise fb
    _step("done")
    if note is not None:
        note(
            str(m.get("id") or ""),
            {
                "left_head": h1,
                "left_branch": branch,
                "left_folder": new,
                "left_repo": repo,
            },
        )
    return dict(out, into="new_worktree", folder=new, applied=False)


def agent_line(home: Dict[str, Any]) -> str:
    """The line put before the moved session's brief when it came home."""
    folder = home.get("folder") or "?"
    branch = home.get("branch") or "its branch"
    away = home.get("from") or "the other computer"
    return (
        "You came back to this computer into your own repository: %s, on %s. "
        "The commits made on %s are on top of the ones you left with, and your "
        "uncommitted work is back as uncommitted changes. What the brief below "
        "says about a new repository with no remote does not apply here.\n\n"
        % (folder, branch, away)
    )


def _reset_for_tests() -> None:
    with _STATE_LOCK:
        _EXPECT.clear()
        _OUTCOME.clear()
