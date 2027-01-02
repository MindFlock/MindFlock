"""Move a RUNNING session to another of your devices — live handoff
(``POST /api/instances/{title}/handoff``; docs/placement.md "Moving a
running session").

The safe protocol, in order. Nothing on THIS device is touched until the
other device has proved it holds exactly the same work:

1. **Only at a turn boundary.** The session is idle (its agent ended its
   turn), not asking anything, nothing queued, no background job, not in a
   flight, not already moving, and not one the person is looking at when the
   move is automatic. Its repository is not pinned here ("stays on this
   device"). A session ASLEEP or WAITING FOR MEMORY (:func:`dormant`) moves
   with no agent process at all: no turn can be under way, and what waits
   for it (queued prompts, unread messages) travels in the brief.
2. **Snapshot, don't stash.** :func:`carry.snapshot_changes` records the
   working tree — tracked edits, deletions and untracked files ``.gitignore``
   does not exclude — as a dangling commit, on a COPY of the index. The
   worktree, its index and HEAD are never written. Files that look like
   secrets (``.env``, keys — :func:`send_files.classify`) are left OUT of
   the snapshot and named; they stay here, in the worktree that is kept.
3. **The branch travels as git**: pushed (``git push``, never forced) when
   the device has a checkout of the repository, else as a bundle unpacked
   into a new repository there — exactly what ``send_session`` does.
4. **The uncommitted rest travels as a binary patch** (``git diff --binary
   HEAD <snapshot>``) through the same verified file transfer as
   ``send_files`` (SHA-256 per file, into the device's inbox).
5. **The device starts the session** on that branch with ``handoff:
   {transfer, file, tree}``: between creating its worktree and launching the
   agent it applies the patch (``git apply --binary``: edits unstaged, new
   files untracked — as they were) and hashes its own working tree the same
   way. Equal tree hashes = nothing lost.
6. **The conversation travels when it can** (T-103,
   :mod:`backend.web.core.session_handoff`): a Claude Code transcript, its
   todos and file history go through the same verified transfer, are placed
   under the copy's account at the new folder's slug, and the copy launches
   with ``--resume <id>``; its line says "Conversation continued." only
   once the agent there shows it resumed it (session_handoff.decide).
   Otherwise its first
   prompt is a handoff brief ("Continued from a summary"): what the session
   was for, its commits, its last reply, that its uncommitted work was
   restored, and a summary of the conversation. A login is never copied (a
   Claude refresh token rotates: a copied one logs the real install out).
7. **Then, and only then, the session here is closed** — agent stopped,
   worktree KEPT (Recently closed can reopen it) — after checking that
   nothing changed here while the move ran (same HEAD, same tree). Changed =
   abort.
8. **Any failure rolls back**: the half-made session there is closed; this
   one keeps running as if nothing happened. The device dying mid-move is
   such a failure (a timeout). A move stopped after its transfers went but
   before a copy was made asks the device to drop them
   (:func:`discard_sent`).

The copy's first prompt (the brief, or the continued line) is measured
whole against ``session_handoff.FIRST_PROMPT_MAX_BYTES`` after the snapshot
and BEFORE step 4 (:func:`first_prompts`, :func:`first_prompt_refusal`),
with headroom for what only sending tells; too long is refused there, with
nothing sent, and remembered (:func:`prompt_refused`).

Every step is one line of the decision log; an automatic move announces
itself (``placement.moved``) with "Move it back" (:func:`undo`), which is the
same protocol run the other way.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
import threading
import time
import urllib.parse
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

from backend import gitutil
from backend.web.core import input_hold as _input_hold
from backend.web.core import peer_guard as _peer_guard
from backend.web.core.send_session import Refusal

PATCH_NAME = "handoff.patch"
#: How long the device has to create the worktree, apply and verify.
VERIFY_TIMEOUT = 180.0
#: The target's proof wait (session_handoff.RESUME_PROOF_WAIT_S) ends at the
#: latest this many seconds before the sender's VERIFY_TIMEOUT, counted from
#: when the copy was armed here: room for the poll (VERIFY_POLL, a 6 s read).
PROOF_MARGIN_S = 15.0
VERIFY_POLL = 1.0
#: The device may restart mid-move (its handoff record survives it): the
#: proof waits this long for it to answer again before giving up.
VERIFY_SILENCE_S = 60.0
#: Seconds between the tries of a release (a device restarting mid-move).
RELEASE_TRIES = (0.0, 2.0, 5.0, 10.0, 15.0, 30.0)
GIT_TIMEOUT = 120.0

#: title → the move under way / just finished ({id, title, device, state, ...})
_MOVES: Dict[str, Dict[str, Any]] = {}
#: move id → the finished move (for undo and the UI)
_DONE: Dict[str, Dict[str, Any]] = {}
#: (receiving side) handoff id → {"title", "state": "pending"|"applied"|"failed",
#: "tree", "want", "error", "at"}. Keyed by the id the sender chose for THIS
#: move (never the title a later session could reuse); dropped on release,
#: on close, and after RECEIVED_TTL.
_RECEIVED: Dict[str, Dict[str, Any]] = {}
#: handoff id → the Instance that was armed (a record whose title now names
#: another session, or none, is over).
_RECEIVED_INST: Dict[str, Any] = {}

#: Copies whose agent could not start here: move id → why, and who sent it.
#: The session and its record are gone by then; the sender, asking, is told
#: the reason instead of "no such move". Kept in memory, START_FAILED_KEEP_S.
_START_FAILED: Dict[str, Dict[str, Any]] = {}
START_FAILED_KEEP_S = 600.0
#: A handoff never released within this long is over: its input is freed and
#: its brief parked for a person (:func:`_sweep_received`).
RECEIVED_TTL = 900.0
_HID_RE = __import__("re").compile(r"^[a-f0-9]{8,32}$")
_LOCK = threading.Lock()
#: The largest uncommitted work (the patch: edits + untracked files) a move
#: carries; above it the move is refused with the size, before anything is
#: sent. ``$MINDFLOCK_HANDOFF_MAX_MB`` changes it.
MAX_PATCH_MB = 50.0


def _settle_s() -> float:
    """``$MINDFLOCK_HANDOFF_SETTLE_S``: seconds a verified move waits before
    its final check (default 0). The two-device run sets it to put input in
    flight on purpose."""
    try:
        return max(
            0.0, min(60.0, float(os.environ.get("MINDFLOCK_HANDOFF_SETTLE_S") or 0))
        )
    except ValueError:
        return 0.0


def max_patch_bytes() -> int:
    try:
        mb = float(os.environ.get("MINDFLOCK_HANDOFF_MAX_MB", "") or MAX_PATCH_MB)
    except ValueError:
        mb = MAX_PATCH_MB
    return int(max(1.0, mb) * 1024 * 1024)


def moves_path() -> str:
    """``$MINDFLOCK_PLACEMENT_MOVES_FILE``, else ``<config dir>/placement_moves.json``:
    the moves under way, so a restart mid-move resolves (:func:`recover`), and
    the finished ones, so "Move it back" survives it (core.placement_moves)."""
    from backend.web.core import placement_moves as _moves_store

    return _moves_store.path()


#: Moves a previous run left unresolved (read from the file before this
#: process writes it), keyed by title; resolved by :func:`recover`. None =
#: not loaded yet.
_PENDING: Optional[Dict[str, Dict[str, Any]]] = None


def _load_pending() -> Dict[str, Dict[str, Any]]:
    """(with _LOCK held) The file's moves, read once, before any write."""
    global _PENDING
    if _PENDING is None:
        from backend.web.core import placement_moves as _moves_store

        _PENDING = _moves_store.read()["running"]
    return _PENDING


def _pending() -> Dict[str, Dict[str, Any]]:
    with _LOCK:
        return dict(_load_pending())


def _persist() -> None:
    """(with _LOCK held) Write this process's running moves AND the earlier
    ones still unresolved, so a write never drops what a restart left."""
    from backend.web.core import placement_moves as _moves_store

    try:
        pending = _load_pending()
        running = {t: m for t, m in _MOVES.items() if m.get("state") == "running"}
        out = dict(pending)
        out.update(running)
        _moves_store.save(running=out)
    except Exception:  # noqa: BLE001
        pass


def _remember_done(res: Dict[str, Any]) -> None:
    """(with _LOCK held) Keep a finished move for "Move it back" and the
    moves list (the newest 100), written down so it survives a restart."""
    from backend.web.core import placement_moves as _moves_store

    mid = str(res.get("id") or "")
    if not mid:
        return
    _DONE[mid] = dict(res, steps=list((res.get("steps") or [])))
    if len(_DONE) > _moves_store.MAX_DONE:
        for k in sorted(_DONE, key=lambda k: _DONE[k].get("started") or 0)[
            : -_moves_store.MAX_DONE
        ]:
            _DONE.pop(k, None)
    _moves_store.save(done=_DONE)


# --------------------------------------------------------------------------- #
# git helpers (blocking)
# --------------------------------------------------------------------------- #
def _git(
    wt: str, *args: str, env: Optional[dict] = None, timeout: float = GIT_TIMEOUT
) -> Tuple[int, str, str]:
    cp = gitutil.git(
        list(args), wt, timeout=timeout, env=env, stdin=__import__("subprocess").DEVNULL
    )
    return cp.returncode, cp.stdout or "", cp.stderr or ""


def _out(wt: str, *args: str, env: Optional[dict] = None) -> str:
    rc, out, err = _git(wt, *args, env=env)
    if rc != 0:
        raise RuntimeError("git %s failed: %s" % (args[0], (err or out).strip()[:300]))
    return out.strip()


def tree_of(wt: str) -> str:
    """The tree hash of ``wt``'s working tree as git would commit it all
    (tracked + untracked, not ignored) — HEAD's tree when nothing is
    uncommitted. Same function on both sides of a move."""
    from backend.session.git import carry

    snap = carry.snapshot_changes(wt)
    return _out(wt, "rev-parse", (snap or "HEAD") + "^{tree}")


def snapshot(
    wt: str, classify: Optional[Callable[[str], Optional[str]]] = None
) -> Dict[str, Any]:
    """Record ``wt``'s uncommitted work without touching it →
    ``{snap, tree, patch_text: bytes, changed: [...], left_out: [...]}``.
    ``snap`` "" = nothing uncommitted (``tree`` is HEAD's then, ``patch``
    empty). ``classify(rel)`` → "secret"/"never" leaves a path out."""
    from backend.session.git import carry

    snap = carry.snapshot_changes(wt)
    head_tree = _out(wt, "rev-parse", "HEAD^{tree}")
    if not snap:
        return {
            "snap": "",
            "tree": head_tree,
            "full_tree": head_tree,
            "patch": b"",
            "changed": [],
            "left_out": [],
        }
    full_tree = _out(wt, "rev-parse", snap + "^{tree}")
    # NUL-separated and unquoted: a name git would quote ("caf\303\251/.env")
    # must reach the secret filter as the real path, or it slips past it.
    changed = _names(wt, "diff", "--name-only", "-z", "--no-renames", "HEAD", snap)
    left_out = [p for p in changed if classify is not None and classify(p)]
    if left_out:
        # The same snapshot without those paths: a temp index from it, the
        # left-out paths put back to HEAD's version (or dropped), re-written.
        with tempfile.TemporaryDirectory(prefix="mf-handoff-") as tmp:
            env = {"GIT_INDEX_FILE": os.path.join(tmp, "index")}
            _out(wt, "read-tree", snap, env=env)
            for p in left_out:
                rc, _, _ = _git(wt, "cat-file", "-e", "HEAD:" + p)
                if rc == 0:
                    _out(wt, "update-index", "--cacheinfo", _head_entry(wt, p), env=env)
                else:
                    # LITERAL: a name with * [ ? or :(magic) is that file
                    # alone — never a pattern ("[ab].pem") nor an exclusion
                    # (":(exclude)a.key" would drop every OTHER file).
                    _out(
                        wt,
                        "--literal-pathspecs",
                        "rm",
                        "--cached",
                        "-q",
                        "--",
                        p,
                        env=env,
                    )
            tree = _out(wt, "write-tree", env=env)
        if tree == head_tree:
            return {
                "snap": "",
                "tree": head_tree,
                "full_tree": full_tree,
                "patch": b"",
                "changed": [],
                "left_out": left_out,
            }
        head = _out(wt, "rev-parse", "HEAD")
        snap = _out(
            wt,
            "commit-tree",
            "--no-gpg-sign",
            tree,
            "-p",
            head,
            "-m",
            carry.SNAPSHOT_MESSAGE,
            env=dict(carry._IDENTITY),
        )
    cp = gitutil.git(
        # The flags every saved patch uses (worktree_gc.PATCH_FLAGS): never a
        # textconv driver's or an external diff's text, standard prefixes.
        [
            "diff",
            "--binary",
            "--full-index",
            "--no-renames",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            "--no-relative",
            "--src-prefix=a/",
            "--dst-prefix=b/",
            "HEAD",
            snap,
        ],
        wt,
        timeout=GIT_TIMEOUT,
        text=False,
        stdin=__import__("subprocess").DEVNULL,
    )
    if cp.returncode != 0:
        raise RuntimeError("git diff failed")
    return {
        "snap": snap,
        "tree": _out(wt, "rev-parse", snap + "^{tree}"),
        "full_tree": full_tree,
        "patch": cp.stdout or b"",
        "changed": [p for p in changed if p not in left_out],
        "left_out": left_out,
    }


def _names(wt: str, *args: str) -> List[str]:
    """The paths a ``-z`` git listing prints, exactly as on disk."""
    rc, out, err = _git(wt, "-c", "core.quotePath=false", *args)
    if rc != 0:
        raise RuntimeError("git %s failed: %s" % (args[0], (err or out).strip()[:300]))
    return [p for p in out.split("\0") if p]


def _head_entry(wt: str, path: str) -> str:
    """``mode,sha,path`` of ``path`` in HEAD (for update-index --cacheinfo)."""
    rc, line, err = _git(
        wt,
        "--literal-pathspecs",
        "-c",
        "core.quotePath=false",
        "ls-tree",
        "-z",
        "HEAD",
        "--",
        path,
    )
    if rc != 0:
        raise RuntimeError("git ls-tree failed: %s" % err.strip()[:300])
    line = line.rstrip("\0")
    meta, _, name = line.partition("\t")
    mode, _typ, sha = meta.split()
    return "%s,%s,%s" % (mode, sha, name)


def apply_patch(wt: str, patch_path: str) -> None:
    """Lay a handoff patch over ``wt`` (edits unstaged, new files untracked).
    Raises RuntimeError with git's words."""
    if os.path.getsize(patch_path) == 0:
        return
    rc, out, err = _git(wt, "apply", "--binary", "--whitespace=nowarn", patch_path)
    if rc != 0:
        raise RuntimeError("git apply failed: %s" % (err or out).strip()[:300])


# --------------------------------------------------------------------------- #
# The receiving side
# --------------------------------------------------------------------------- #
def _patch_path(transfer: str, file: str) -> str:
    """The received patch's path, found BY ITS TRANSFER ID among this
    device's inbox records — never a path the request names."""
    from backend.web.core import inbox as _inbox

    if file != PATCH_NAME or not isinstance(transfer, str) or not transfer:
        raise ValueError("bad handoff")
    for rec in _inbox.list_transfers():
        if rec.get("id") != transfer or rec.get("kind") != "files":
            continue
        if not any(f.get("path") == PATCH_NAME for f in rec.get("files") or []):
            break
        full = os.path.realpath(os.path.join(str(rec.get("path") or ""), PATCH_NAME))
        root = os.path.realpath(_inbox.root())
        if not full.startswith(root + os.sep) or not os.path.isfile(full):
            break
        return full
    raise ValueError("no handoff patch %s in the inbox" % transfer)


def received_path() -> str:
    """``$MINDFLOCK_PLACEMENT_RECEIVED_FILE``, else
    ``<config dir>/placement_received.json``: the handoffs received here and
    not yet released, so their hold survives a restart of THIS device."""
    env = os.environ.get("MINDFLOCK_PLACEMENT_RECEIVED_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "placement_received.json"), "placement handoffs"
    )


_RECEIVED_LOADED = False


def _load_received() -> None:
    """Read the received handoffs once (before any write) and HOLD the input
    of every one still waiting for its sender — after a restart its brief
    must not start an agent the sender's copy may still be running."""
    global _RECEIVED_LOADED
    import json

    with _LOCK:
        if _RECEIVED_LOADED:
            return
        _RECEIVED_LOADED = True
        try:
            with open(received_path(), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = {}
        for hid, rec in (got.items() if isinstance(got, dict) else []):
            if isinstance(rec, dict) and _HID_RE.match(str(hid)):
                _RECEIVED.setdefault(str(hid), dict(rec, restored=True))
        held = sorted(
            {str(r.get("title") or "") for r in _RECEIVED.values() if _active(r)} - {""}
        )
    for title in held:
        _input_hold.hold(title, "being handed over from another of your computers")
    # A conversation placement a crash stopped half-way is undone from its
    # plan (session_handoff: the old file back, the new one gone).
    from backend.web.core import session_handoff as _handoff_conv

    _handoff_conv.repair_placements()


def _save_received() -> None:
    """(with _LOCK held) Write the received handoffs (atomic)."""
    import json

    try:
        path = received_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_RECEIVED, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


#: A received record in one of these no longer holds its copy: it waited
#: too long ("expired"), a person here cancelled the move ("cancelled"), or a
#: restart left a copy MindFlock couldn't be sure of ("unsure").
INACTIVE = ("expired", "cancelled", "unsure")


def _active(rec: Dict[str, Any]) -> bool:
    """Whether a received record still holds its session."""
    return rec.get("state") not in INACTIVE


def _created(inst) -> Optional[float]:
    """A session's creation time (epoch seconds): what binds a record to the
    copy it was made for, as core.remote_origin does — a later session of
    the same name is never that copy."""
    try:
        return float(inst.CreatedAt.timestamp())
    except Exception:  # noqa: BLE001
        return None


def _is_copy(rec: Dict[str, Any], inst) -> bool:
    """Whether ``inst`` is the copy ``rec`` was made for (same creation time;
    a record written before it was pinned binds by title)."""
    if inst is None:
        return False
    pinned = rec.get("created")
    if pinned is None:
        return True
    got = _created(inst)
    try:
        return got is not None and abs(float(pinned) - got) < 1.0
    except (TypeError, ValueError):
        return False


def _received(hid: str, **kw: Any) -> None:
    _load_received()
    with _LOCK:
        cur = dict(_RECEIVED.get(hid) or {})
        cur.update(kw, at=time.time())
        cur.setdefault("armed_at", cur["at"])
        _RECEIVED[hid] = cur
        _save_received()


def _rehold(title: str) -> None:
    """Hold ``title`` while any active record names it, else free it."""
    with _LOCK:
        still = any(r.get("title") == title and _active(r) for r in _RECEIVED.values())
    if still:
        _input_hold.hold(title, "being handed over from another of your computers")
    else:
        _input_hold.release(title)


def _drop_received(hid: str) -> Optional[Dict[str, Any]]:
    """Forget ``hid``; its title's input is free again unless another
    record still holds it. → the dropped record."""
    _load_received()
    with _LOCK:
        rec = _RECEIVED.pop(hid, None)
        _RECEIVED_INST.pop(hid, None)
        _save_received()
    title = str((rec or {}).get("title") or "")
    if title:
        _rehold(title)
        _close_parked_todo(title)
    conv = (rec or {}).get("conversation")
    if isinstance(conv, dict) and conv.get("name"):
        # Its first launch is over (or never comes): later launches resume by
        # the thread marker, like any session's.
        from backend.web.core import session_handoff as _handoff_conv

        _handoff_conv.release_moved(conv)
    return rec


#: The To-do key of a copy parked because its sender never released it.
PARKED_TODO_KEY = "handoff-parked:"
#: An expired record (its copy parked) is kept this long, so a sender that
#: comes back can still release or abort it by its move id.
EXPIRED_KEEP_S = 7 * 86400.0


def _park(title: str) -> None:
    """Keep ``title``'s queue from draining: the brief waits, parked."""
    _srv()._prompt_queue.set_flags(title, held=True, enabled=False)


def _unpark(title: str) -> None:
    _srv()._prompt_queue.set_flags(title, held=False, enabled=True)


def _raise_parked_todo(title: str, sender: str) -> None:
    """ONE To-do for a copy parked because its sender never released it,
    saying plainly that the original may still be running there."""
    try:
        from backend.web.addons.todo import store as _todos

        there = sender or "the computer it came from"
        _todos.add_items(
            [
                {
                    "text": "Check %s: the original may still be running on %s"
                    % (title, there),
                    "details": (
                        "%s was moved here from %s, but %s never confirmed that "
                        "it closed its copy. Its brief waits, parked, in its "
                        "queue. The original may still be running on %s: look "
                        "there first. If it is gone, resume this queue; if it "
                        "still runs, close this copy." % (title, there, there, there)
                    ),
                    "kind": "needs_you",
                    "session": str(title),
                    "source": "placement",
                    "key": PARKED_TODO_KEY + str(title),
                }
            ]
        )
    except Exception:  # noqa: BLE001
        pass


#: The To-do key of a copy whose move record was dropped unread (+ move id).
DROPPED_TODO_KEY = "handoff-dropped:"
#: Move ids whose dropped-record To-do was raised (this process): once each,
#: even after a person ticks it off.
_DROPPED_TODO: set = set()


def _raise_dropped_todo(hid: str, title: str, sender: str) -> None:
    """ONE To-do (per move id) for a copy left here when its move record was
    dropped unread: it names the session (and the device it came from when
    known), says its brief waits, parked, and how to open or close it. None
    when no session of that name is here (nothing is parked); an unreadable
    session list raises it anyway."""
    with _LOCK:
        if hid in _DROPPED_TODO:
            return
        _DROPPED_TODO.add(hid)
    try:
        if title and title not in _srv().ENGINE.instances:
            return
    except Exception:  # noqa: BLE001 — can't tell: say it
        pass
    try:
        from backend.web.addons.todo import store as _todos

        there = sender or "another of your computers"
        name = title or "a session moved here"
        if title:
            # Its "may still be running" To-do (an expired copy) says less.
            _close_parked_todo(title)
        _todos.add_items(
            [
                {
                    "text": "Check %s: a moved copy is parked here" % name,
                    "details": (
                        "%s was moved here from %s, but MindFlock could not "
                        "read the record of that move, so it dropped it: %s "
                        "will not hear about this copy any more. Its brief "
                        "waits, parked, in its queue, and the original may "
                        "still be running on %s. Check there first. If the "
                        "original still runs, close this copy (open %s here "
                        "from the rail, then Close in its menu); if it is "
                        "gone, open it here and resume its queue to start it."
                        % (
                            title or "A session",
                            there,
                            sender or "that computer",
                            there,
                            title or "it",
                        )
                    ),
                    "kind": "needs_you",
                    "session": str(title),
                    "source": "placement",
                    "key": DROPPED_TODO_KEY + str(hid),
                }
            ]
        )
    except Exception:  # noqa: BLE001
        pass


def _close_parked_todo(title: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos

        for item in _todos.list_items():
            if (
                isinstance(item, dict)
                and not item.get("done")
                and item.get("key") == PARKED_TODO_KEY + str(title)
            ):
                _todos.patch_item(item["id"], {"done": True})
    except Exception:  # noqa: BLE001
        pass


def rename_received(old: str, new: str) -> None:
    """core.rename: a received copy renamed here. A held copy never is (rename
    refuses while it moves); an EXPIRED one can be, and its record (and its
    To-do) must follow it, or a sender that comes back would release or abort
    the wrong session."""
    _rename_recent(old, new)
    _load_received()
    moved = []
    with _LOCK:
        for rec in _RECEIVED.values():
            if rec.get("title") == old:
                rec["title"] = new
                moved.append(rec)
        if moved:
            _save_received()
    for rec in moved:
        if not _active(rec):
            _close_parked_todo(old)
            _raise_parked_todo(new, str(rec.get("from") or ""))


def _sweep_received() -> None:
    """Settle the records whose handoff is over without a release (the input
    hold sweeper, run before every read), each on its own — one record that
    can't be read is dropped (logged, its hold freed) and never stops the
    others:

    * its session is not the copy that was armed any more (the create
      failed, it closed, or a person made a new session of that name) —
      nothing to hold, the record goes. After a restart a record binds to the
      session of its title only if that session's creation time is the
      copy's;
    * no session of its title came back after a restart: see
      :func:`_settle_orphan` (closed only when it is certainly the copy);
    * it outlived RECEIVED_TTL (the sender died, or its release never
      arrived) — the brief is PARKED first, then the input is freed, and a
      To-do says the original may still run on the sender. The record stays
      (expired) so a sender that comes back can still release or abort it."""
    _load_received()
    with _LOCK:
        if not _RECEIVED:
            return
        items = [(h, dict(r), _RECEIVED_INST.get(h)) for h, r in _RECEIVED.items()]
    now = time.time()
    try:
        instances = _srv().ENGINE.instances
    except Exception:  # noqa: BLE001
        return
    for hid, rec, inst in items:
        try:
            _sweep_one(hid, rec, inst, instances, now)
        except Exception as err:  # noqa: BLE001 — one bad record, not all
            _drop_unreadable(hid, rec, err)


def _sweep_one(hid: str, rec: Dict[str, Any], inst, instances, now: float) -> None:
    title = str(rec.get("title") or "")
    if not title:
        raise ValueError("no title")
    if rec.get("state") == "closing":
        # An abort is closing it (its input held meanwhile); one that never
        # finished gives it back.
        if now - float(rec.get("closing_at") or 0.0) > CLOSING_MAX_S:
            _reopen(hid)
        return
    if hid in _ELSEWHERE and now - _ELSEWHERE[hid] < ELSEWHERE_RECHECK_S:
        return  # another server sharing this config dir has it
    if inst is None and rec.get("restored"):
        cand = instances.get(title)
        if cand is not None and _is_copy(rec, cand):
            with _LOCK:
                _RECEIVED_INST[hid] = cand
            inst = cand
        elif cand is not None:
            # A session of that name that is NOT the copy (made after a
            # restart): never held, never closed — the record goes.
            _forget_not_copy(hid, rec, "a new session took its name")
            return
        elif _active(rec):
            _settle_orphan(hid, rec)
            return
        else:
            _expire_keep(hid, rec, now)
            return
    if inst is None or instances.get(title) is not inst:
        _drop_received(hid)
        _stop_return(hid, "its copy here is gone")
        return
    if not _active(rec):
        _expire_keep(hid, rec, now)
        return
    if now - float(rec.get("armed_at") or now) <= RECEIVED_TTL:
        return
    # Parked BEFORE the hold goes: nothing can drain in between.
    try:
        _park(title)
    except Exception:  # noqa: BLE001 — keep holding rather than risk it
        return
    sender = str(rec.get("from") or "")
    _received(hid, state="expired", expired_at=now)
    _rehold(title)
    _raise_parked_todo(title, sender)
    _log_line(
        "move.expired",
        title,
        sender,
        "%s was handed over here but never released: its brief waits in "
        "its queue (parked) — the original may still be running on %s; "
        "check there before you resume it" % (title, sender or "its computer"),
        hid,
    )


def _expire_keep(hid: str, rec: Dict[str, Any], now: float) -> None:
    """An inactive record is kept EXPIRED_KEEP_S, so a sender that comes back
    can still release or abort it; after that it goes — unless its copy still
    lives here (an abort then still needs it to see that the copy was taken
    over, rather than "gone" and closed by name)."""
    if now - float(rec.get("expired_at") or now) <= EXPIRED_KEEP_S:
        return
    try:
        if str(rec.get("title") or "") in _srv().ENGINE.instances:
            return
    except Exception:  # noqa: BLE001
        return
    with _LOCK:
        _RECEIVED.pop(hid, None)
        _RECEIVED_INST.pop(hid, None)
        _save_received()


def _log_line(kind: str, title: str, device: str, msg: str, hid: str) -> None:
    try:
        from backend.web.core import placement_log as _log

        _log.record(kind, title, device, msg, id=hid)
    except Exception:  # noqa: BLE001
        pass


def _drop_unreadable(hid: str, rec: Any, err: Exception) -> None:
    """A record the sweep can't read (a bad field): it goes, its hold is
    freed (its brief stays parked in the queue), a line says so, and — when
    its copy may still be here — ONE To-do per record says a moved copy is
    parked here and how to open or close it (:func:`_raise_dropped_todo`):
    the sender, asking about it now, is told "gone" and closes nothing."""
    title = ""
    sender = ""
    try:
        if isinstance(rec, dict):
            title = str(rec.get("title") or "")
            sender = str(rec.get("from") or "")
    except Exception:  # noqa: BLE001
        pass
    with _LOCK:
        _RECEIVED.pop(hid, None)
        _RECEIVED_INST.pop(hid, None)
        _ELSEWHERE.pop(hid, None)
        _save_received()
    if title:
        _rehold(title)
    _raise_dropped_todo(hid, title, sender)
    _log_line(
        "move.record_dropped",
        title,
        sender,
        "a record of the move of %s here could not be read (%s): it was "
        "dropped and %s's input freed; its brief, if any, stays parked in its "
        "queue" % (title or "a session", err, title or "the session"),
        hid,
    )


def _forget_not_copy(hid: str, rec: Dict[str, Any], why: str) -> None:
    """The session under the record's title is not its copy: drop the record
    WITHOUT touching that session (no close, no kill)."""
    title = str(rec.get("title") or "")
    with _LOCK:
        _RECEIVED.pop(hid, None)
        _RECEIVED_INST.pop(hid, None)
        _save_received()
    _rehold(title)
    _stop_return(hid, "its copy here is gone")
    _log_line(
        "move.record_dropped",
        title,
        str(rec.get("from") or ""),
        "the copy of %s moved here is gone (%s); the session now named %s was "
        "left alone" % (title, why, title),
        hid,
    )


#: Records whose copy another server (sharing this config dir) holds: not
#: re-examined for this long.
ELSEWHERE_RECHECK_S = 60.0
_ELSEWHERE: Dict[str, float] = {}


def _disk_session(title: str) -> Optional[Dict[str, Any]]:
    """``title`` as saved in state.json — what EVERY server on this config
    dir sees, not only this one — or None. Raises when it can't be read."""
    import json

    from backend import config as _config

    raw = _config.LoadState().GetInstances()
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode("utf-8")
    for x in json.loads(raw) if raw else []:
        if isinstance(x, dict) and x.get("title") == title:
            return x
    return None


def _tmux_identity(name: str) -> Optional[Dict[str, Any]]:
    """The tmux session ``name``'s own start folder and creation time, or
    None when there is no such session. Raises when tmux can't answer."""
    from backend.session import mux

    has = mux.run(
        ["tmux", "has-session", "-t", "=" + name],
        capture_output=True,
        timeout=10,
    )
    if has.returncode != 0:
        return None
    got = mux.run(
        [
            "tmux",
            "display-message",
            "-p",
            "-t",
            # A pane target: "=name" alone names no pane (empty output) —
            # "=name:" is that session's current pane.
            "=" + name + ":",
            "#{session_path}\t#{session_created}",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if got.returncode != 0:
        raise RuntimeError("tmux could not describe %s" % name)
    path, _, created = (got.stdout or "").strip().partition("\t")
    if not path:
        raise RuntimeError("tmux said nothing of %s" % name)
    return {"path": path, "created": float(created)}


def _orphan_verdict(rec: Dict[str, Any]) -> Tuple[str, str]:
    """For a record whose title has no session here after a restart:

    * ``elsewhere`` — another server on this config dir has it saved (absence
      from THIS server is no proof);
    * ``replaced`` — a different session of that name is saved: not the copy;
    * ``gone`` — nothing of it runs (no tmux session);
    * ``kill`` — its tmux session is certainly the copy's: started in the
      copy's own folder, after the move began;
    * ``unsure`` — anything else, or something couldn't be read.

    → ``(verdict, why)``."""
    from backend.session import tmux as _tmux

    title = str(rec.get("title") or "")
    try:
        disk = _disk_session(title)
    except Exception:  # noqa: BLE001
        return "unsure", "the saved sessions could not be read"
    if disk is not None:
        try:
            from backend.session.storage import InstanceData

            saved = InstanceData.from_dict(disk).created_at.timestamp()
        except Exception:  # noqa: BLE001
            saved = None
        pinned = rec.get("created")
        if pinned is None or saved is None:
            return "unsure", "a session of that name is saved, and can't be told apart"
        if abs(float(pinned) - float(saved)) < 1.0:
            return "elsewhere", "another MindFlock on this computer has it"
        return "replaced", "a different session of that name is saved"
    got, why = _tmux_is_copys(rec, _tmux.to_mindflock_tmux_name(title))
    if got == "absent":
        return "gone", "nothing of it runs"
    if got == "copy":
        return "kill", "its agent still ran in tmux"
    return "unsure", why


def _tmux_is_copys(rec: Dict[str, Any], name: str) -> Tuple[str, str]:
    """Whether the tmux session ``name`` is certainly the copy's: started in
    the copy's own folder, after the move began → ``("copy" | "absent" |
    "unsure", why)``. Anything unreadable is "unsure"."""
    try:
        tm = _tmux_identity(name)
    except Exception:  # noqa: BLE001
        return "unsure", "tmux could not say what runs under its name"
    if tm is None:
        return "absent", ""
    wt = str(rec.get("wt") or "")
    if not wt:
        return "unsure", "its folder was never written down"
    if os.path.realpath(tm["path"]) != os.path.realpath(wt):
        return "unsure", "the tmux session of that name runs in another folder"
    if tm["created"] < float(rec.get("armed_at") or 0) - 5.0:
        return "unsure", "the tmux session of that name is older than the move"
    return "copy", ""


def _settle_orphan(hid: str, rec: Dict[str, Any]) -> None:
    """No session of the copy's title came back after a restart of this
    device. Closed only when its tmux session is certainly the copy's; never
    when another server on this config dir has it; when unsure, nothing is
    killed: its brief stays parked, the hold goes, and a To-do says so."""
    title = str(rec.get("title") or "")
    verdict, why = _orphan_verdict(rec)
    if verdict == "elsewhere":
        with _LOCK:
            _ELSEWHERE[hid] = time.time()
        _input_hold.release(title)
        return
    with _LOCK:
        _ELSEWHERE.pop(hid, None)
    if verdict == "replaced":
        _forget_not_copy(hid, rec, why)
        return
    if verdict in ("kill", "gone"):
        _end_orphan(hid, rec, kill=verdict == "kill")
        return
    try:
        _park(title)
    except Exception:  # noqa: BLE001
        pass
    sender = str(rec.get("from") or "")
    _received(hid, state="unsure", expired_at=time.time(), unsure=why)
    _rehold(title)
    _raise_unsure_todo(title, sender, why)
    _log_line(
        "move.orphan_unsure",
        title,
        sender,
        "%s was being handed over when MindFlock restarted here, and its "
        "session did not come back; nothing was closed, because %s. Its brief "
        "waits, parked; the original may still be running on %s"
        % (title, why, sender or "the computer it came from"),
        hid,
    )


def _raise_unsure_todo(title: str, sender: str, why: str) -> None:
    try:
        from backend.web.addons.todo import store as _todos
        from backend.session import tmux as _tmux

        _todos.add_items(
            [
                {
                    "text": "Check %s: a half-made copy may still be running here"
                    % title,
                    "details": (
                        "MindFlock restarted while %s was being moved here from "
                        "%s, and the session did not come back. It left the "
                        "tmux session %s alone, because %s. If that is the "
                        "half-made copy, close it; the original may still be "
                        "running on %s."
                        % (
                            title,
                            sender or "another computer",
                            _tmux.to_mindflock_tmux_name(title),
                            why,
                            sender or "the computer it came from",
                        )
                    ),
                    "kind": "needs_you",
                    "session": str(title),
                    "source": "placement",
                    "key": PARKED_TODO_KEY + str(title),
                }
            ]
        )
    except Exception:  # noqa: BLE001
        pass


def _end_orphan(hid: str, rec: Dict[str, Any], *, kill: bool = True) -> None:
    """A copy whose session did not come back after a restart of this
    device (:func:`_orphan_verdict` said it is certainly the copy, or
    nothing of it runs): its agent and shell (tmux) end, its brief leaves
    the queue, and the record goes (logged). Never raises."""
    title = str(rec.get("title") or "")
    closed = True
    if kill:
        try:
            _srv()._kill_agent_session(title)
        except Exception:  # noqa: BLE001
            closed = False
    # Its shell's tmux session ends only when it is certainly the copy's too
    # (the same test as the agent's): a shell of that name started elsewhere,
    # or before the move, is a person's.
    try:
        srv = _srv()
        shell = srv._shell_tmux_name(title)
        if _tmux_is_copys(rec, shell)[0] == "copy":
            srv._kill_named_session(shell)
    except Exception:  # noqa: BLE001
        pass
    for item_id in rec.get("brief_ids") or []:
        try:
            _srv()._prompt_queue.remove_item(title, str(item_id))
        except Exception:  # noqa: BLE001
            pass
    # T-103: the conversation placed for this copy goes with it, once its
    # agent has really stopped (tmux answers that its session is gone): a
    # kill that failed, or an agent still exiting, leaves it where that
    # agent uses it, and the undo runs later (undo_when_stopped). This runs
    # in the sweep: nothing here waits, not even for the lock.
    from backend.web.core import session_handoff as _handoff_conv

    conv = rec.get("conversation")
    if closed and copy_stopped(title, 0):
        _handoff_conv.unplace_conversation(conv, title, key=hid, wait=False)
    else:
        undo_when_stopped(hid, conv, title)
    _drop_received(hid)
    _stop_return(hid, "its copy here did not come back after a restart")
    try:
        from backend.web.core import placement_log as _log

        _log.record(
            "move.orphan_closed",
            title,
            str(rec.get("from") or ""),
            "%s was being handed over when MindFlock restarted here, before the "
            "session was saved: its half-made copy was closed; the original "
            "stays on %s" % (title, rec.get("from") or "the computer it came from"),
            id=hid,
        )
    except Exception:  # noqa: BLE001
        pass


_input_hold.add_sweeper(_sweep_received)
_input_hold.add_loader(_load_received)


def receive_now(hid: str, wt: str, handoff: Dict[str, Any]) -> Dict[str, Any]:
    """Apply + verify in ``wt`` (blocking). Records and returns the state:
    "applied" when the tree is exactly what was sent — not yet "ok", which
    :func:`status_of` says only once the agent has launched."""
    want = str(handoff.get("tree") or "")
    try:
        if handoff.get("transfer"):
            apply_patch(
                wt,
                _patch_path(
                    str(handoff.get("transfer")), str(handoff.get("file") or PATCH_NAME)
                ),
            )
        got = tree_of(wt)
    except Exception as err:  # noqa: BLE001
        _received(hid, state="failed", error=str(err)[:300], want=want, tree="")
        return dict(_RECEIVED.get(hid) or {"state": "failed", "error": str(err)})
    ok = bool(want) and got == want
    conv = handoff.get("conversation")
    if conv is not None:
        # T-103: the conversation that came with it, placed before the agent
        # launches (core.session_handoff) — or only its inbox copy dropped.
        from backend.web.core import session_handoff as _handoff_conv

        with _LOCK:
            inst = _RECEIVED_INST.get(hid)
            mine = dict(_RECEIVED.get(hid) or {})
        title = str(mine.get("title") or "")
        sender = str(mine.get("from") or "")
        sender_verified = bool(mine.get("from_verified"))
        if ok:
            _received(
                hid,
                conversation=_handoff_conv.receive_conversation(
                    inst, title, wt, conv, sender, sender_verified, key=hid
                ),
            )
        else:
            _handoff_conv.discard_inbox_copy(conv, sender, sender_verified)
    _received(
        hid,
        wt=wt,
        state="applied" if ok else "failed",
        verified=ok,
        tree=got,
        want=want,
        error=(
            ""
            if ok
            else "the work here differs from what was sent (%s ≠ %s)"
            % (got[:10], want[:10])
        ),
    )
    return dict(_RECEIVED.get(hid) or {})


def arm_receive(
    inst,
    title: str,
    handoff: Any,
    *,
    in_place: bool,
    repo_path: str,
    sender: str = "",
    sender_verified: bool = False,
) -> str:
    """Called by ``session_create`` for a create carrying ``handoff``, once
    the title is claimed: arm the patch for the worktree-ready moment (or
    apply it now for an in-place session) and HOLD the session's input
    (core.input_hold) until the sender releases it. → "" or a refusal."""
    if not isinstance(handoff, dict) or not isinstance(handoff.get("tree"), str):
        return "handoff must be {id, transfer, file, tree}"
    hid = str(handoff.get("id") or "")
    if not _HID_RE.match(hid):
        return "handoff needs its move id"
    _load_received()
    with _LOCK:
        if hid in _RECEIVED:
            return "handoff %s was already received" % hid
    if handoff.get("transfer"):
        try:
            _patch_path(
                str(handoff["transfer"]), str(handoff.get("file") or PATCH_NAME)
            )
        except ValueError as err:
            return str(err)
    # The copy first, its record after: a sweep between the two would find a
    # record with no copy and drop it, and the sender would then hear "no
    # handoff here" until it gave up ("lost the copy").
    with _LOCK:
        _RECEIVED_INST[hid] = inst
    _received(
        hid,
        title=title,
        state="pending",
        tree="",
        want=handoff["tree"],
        error="",
        created=_created(inst),
        **({"from": sender[:63]} if sender else {}),
        **({"from_verified": True} if sender and sender_verified else {}),
    )
    _input_hold.hold(title, "being handed over from another of your computers")
    if in_place:
        where, apply_with = repo_path, handoff
        # A session that left from here and comes back as a bundle lands in
        # its own repository, on its own branch, in a new folder beside the
        # one it left from (core.come_home); else in the inbox copy, as before.
        from backend.web.core import come_home as _come_home

        home = _come_home.arrive(
            inst, title, handoff, repo_path, sender, sender_verified
        )
        back = home.get("into") == "back" and bool(home.get("folder"))
        if back:
            where = str(home["folder"])
            inst.Path = where
            # Its uncommitted work is laid over and checked already: only
            # the check again (and the conversation, when one came).
            apply_with = dict(handoff, transfer="")
        if home:
            _received(hid, home={k: home.get(k) for k in _HOME_KEYS if k in home})
        st = receive_now(hid, where, apply_with)
        if st.get("state") != "applied":
            _drop_received(hid)
            if back:
                _come_home.stopped(
                    hid, str(st.get("error") or "its last check failed"), skip=title
                )
            return str(st.get("error") or "the handoff did not apply")
        if back:
            _prepare_back(title, where)
        note_moved(inst, title, sender)
        return ""
    # Moved here: it stays put for an hour (a copy that never comes to life
    # is closed, and session_removal's forget_received drops this again).
    note_moved(inst, title, sender)
    prev = getattr(inst, "OnWorktreeReady", None)

    def _hook(wt: str, _prev=prev) -> None:
        receive_now(hid, wt, handoff)
        if _prev is not None:
            _prev(wt)

    inst.OnWorktreeReady = _hook
    return ""


#: What a received record keeps of a come-home (core.come_home's outcome).
_HOME_KEYS = (
    "into",
    "folder",
    "branch",
    "base",
    "notes",
    "added",
    "move",
    "from",
    "why",
    "copy",
    "own",
    "title",
    "tidied",
    "kept",
    "pinned",
    "there",
    "earlier",
    "left_tree",
    "left_head",
    "left_out",
    "hid",
)


def _prepare_back(title: str, folder: str) -> None:
    """A session that came home works in a new worktree: it gets what any
    new worktree session gets (``worktree_setup.start_setup``: the pin files
    and the repository's declared ``copy_untracked`` from the main checkout,
    then its setup), after its tree was checked. Never raises."""
    try:
        from backend.web.core import worktree_gc as _gc
        from backend.web.core import worktree_setup as _wts

        main = _gc.main_repo_of(folder)
        if main:
            _wts.start_setup(title, main, folder)
    except Exception:  # noqa: BLE001 — the agent can still start
        pass


def note_brief(title: str, brief: str, *, order_held: bool = False) -> None:
    """``session_create``: the copy's brief is in its queue — PARKED there
    (only the sender's release unparks it) — and these queue items are THIS
    move's brief, tagged on the record by id: an abort never hands them back
    as a person's prompt, whatever the text became here. ``order_held``: its
    worker order parked it, and a release leaves that park to the order."""
    _load_received()
    try:
        items = _srv()._prompt_queue.list_queue(title)
    except Exception:  # noqa: BLE001
        items = []
    ids = [
        str(i.get("id") or "")
        for i in items
        if str(i.get("text") or "").strip() == str(brief or "").strip()
    ]
    with _LOCK:
        hids = [
            h for h, r in _RECEIVED.items() if r.get("title") == title and _active(r)
        ]
    for h in hids:
        _received(h, brief_ids=ids, order_held=bool(order_held))


def received(hid: str) -> Optional[Dict[str, Any]]:
    _sweep_received()
    with _LOCK:
        r = _RECEIVED.get(hid)
        return dict(r) if r else None


def receiving(title: str) -> bool:
    """Whether a handoff to ``title`` here is still waiting for release."""
    _sweep_received()
    with _LOCK:
        return any(r.get("title") == title and _active(r) for r in _RECEIVED.values())


def _agent_launched(title: str) -> bool:
    try:
        inst = _srv().ENGINE.instances.get(title)
        return bool(inst is not None and inst.Started())
    except Exception:  # noqa: BLE001
        return False


def settle_left_over() -> None:
    """Before a copy takes its name (and once after a restart): end what an
    interrupted move left here. A copy whose agent had started outlives a
    restart of MindFlock in tmux; the next copy of that name then could not
    start ("tmux session already exists"). The sweep ends it, only when it is
    certainly the copy's (:func:`_settle_orphan`), and only while no session
    here has its name. Never raises."""
    try:
        _sweep_received()
    except Exception:  # noqa: BLE001
        pass


def note_start_failed(handoff: Any, error: str) -> None:
    """The copy made for this move could not start: remember why for its
    sender (:func:`start_failed`), before the session and its record go."""
    hid = str((handoff or {}).get("id") or "") if isinstance(handoff, dict) else ""
    if not _HID_RE.match(hid):
        return
    now = time.time()
    with _LOCK:
        rec = _RECEIVED.get(hid) or {}
        for old in [
            h
            for h, r in _START_FAILED.items()
            if now - float(r.get("at") or 0) > START_FAILED_KEEP_S
        ]:
            _START_FAILED.pop(old, None)
        _START_FAILED[hid] = {
            "error": ("its agent could not start there: %s" % error)[:300],
            "from": str(rec.get("from") or ""),
            "from_verified": bool(rec.get("from_verified")),
            "at": now,
        }


def start_failed(hid: str) -> Optional[Dict[str, Any]]:
    """→ ``{error, from, from_verified}`` when this move's copy could not
    start here, else None."""
    with _LOCK:
        rec = _START_FAILED.get(hid)
        return dict(rec) if rec else None


def status_of(hid: str) -> Optional[Dict[str, Any]]:
    """What the sender polls: "ok" only once the tree matched AND the agent
    has launched (its brief still held); "failed" with the reason; "expired"
    once it waited too long (parked here)."""
    rec = received(hid)
    if rec is None:
        return None
    out = {k: rec.get(k) for k in ("state", "tree", "want", "error", "title")}
    conv = rec.get("conversation")
    if isinstance(conv, dict):
        out["conversation"] = conv.get("state") or "summary"
        if conv.get("reason"):
            out["conversation_reason"] = str(conv["reason"])[:300]
    if rec.get("state") == "applied":
        launched = _agent_launched(str(rec.get("title") or ""))
        out["state"] = "ok" if launched else "pending"
        if launched and out.get("conversation") == "continued":
            # Placed, but is its agent really IN that conversation? Only the
            # provider's runtime sign says so (session_handoff.decide); until
            # it comes, or RESUME_PROOF_WAIT_S passes, this stays pending.
            # Without it the sender records the summary and the copy keeps
            # its summary brief (session_handoff.continued_text).
            from backend.web.core import session_handoff as _handoff_conv

            now = time.time()
            since = float(rec.get("launched_seen") or 0)
            if not since:
                since = now
                _received(hid, launched_seen=now)
            # The sender waits VERIFY_TIMEOUT for "ok" from the moment its
            # create returned, after this record was armed: the proof's wait
            # ends PROOF_MARGIN_S before that, so a slow worktree here never
            # ends in a rollback of a good copy (the summary instead).
            armed = float(rec.get("armed_at") or rec.get("at") or now)
            left = armed + VERIFY_TIMEOUT - PROOF_MARGIN_S - now
            proof, why = _handoff_conv.decide(conv, now - since, left)
            if not proof:
                out["state"] = "pending"
                out["conversation"] = "waiting"
                out["waiting"] = _handoff_conv.WAITING
                out.pop("conversation_reason", None)
            else:
                if conv.get("proof") != proof:
                    _received(
                        hid, conversation=dict(conv, proof=proof, proof_reason=why)
                    )
                out["conversation"] = proof
                if why:
                    out["conversation_reason"] = why[:300]
    return out


def release(hid: str) -> Dict[str, Any]:
    """The sender closed its copy: the brief is unparked (unless a worker
    order parked it), then the hold ends, so the agent here starts on it, and
    the record is dropped. Works on a record that expired meanwhile (the
    sender came back): its parked copy starts the same way. Never on a move a
    person here cancelled. Only the sender of THIS move may ask
    (routes.placement_moves)."""
    rec = received(hid)
    if rec is not None and rec.get("state") == "cancelled":
        return {
            "ok": False,
            "code": "cancelled",
            "error": "a person on this computer cancelled the move: its brief "
            "waits here, parked — it does not start by itself",
        }
    ok_states = ("applied", "expired")
    if rec is None or rec.get("state") not in ok_states or not rec.get("verified"):
        return {"ok": False, "error": "no verified handoff %s to release" % hid}
    title = str(rec.get("title") or "")
    _use_continued_line(title, rec)
    _came_home(title, rec)
    if not rec.get("order_held"):
        try:
            _unpark(title)
        except Exception as err:  # noqa: BLE001 — still held: say so
            return {"ok": False, "error": "could not start its queue: %s" % err}
    _drop_received(hid)
    from backend.web.core import session_handoff as _handoff_conv

    _handoff_conv.keep_placement(title, hid)
    return {"ok": True, "title": title}


def _came_home(title: str, rec: Dict[str, Any]) -> None:
    """Released into its own repository (core.come_home): the move it undid
    is over (``came_home``), the words say it is back (only now: the sender
    let go of its copy), and its parked brief starts by saying where it is.
    Never raises."""
    home = rec.get("home") or {}
    if home.get("into") != "back":
        return
    from backend.web.core import come_home as _come_home

    try:
        note_move(
            str(home.get("move") or ""),
            came_home={
                "at": time.time(),
                "folder": str(home.get("folder") or ""),
                "old": "" if home.get("tidied") else str(home.get("own") or ""),
                "branch": str(home.get("branch") or ""),
                "title": title,
            },
        )
        _come_home.finished(home, title)
    except Exception:  # noqa: BLE001
        pass

    ids = [str(b) for b in rec.get("brief_ids") or []]
    if not ids:
        return
    try:
        q = _srv()._prompt_queue
        item = next(
            (i for i in q.list_queue(title) if str(i.get("id") or "") == ids[0]), None
        )
        if item is not None:
            q.update_item(
                title, ids[0], _come_home.agent_line(home) + str(item.get("text") or "")
            )
    except Exception:  # noqa: BLE001
        pass


def _use_continued_line(title: str, rec: Dict[str, Any]) -> None:
    """T-103: the copy's conversation continued here, so its parked brief
    (the summary the sender wrote for the case it couldn't) becomes the
    short "Conversation continued." line. Never raises: a failure leaves the
    summary, which is still right to read."""
    from backend.web.core import session_handoff as _handoff_conv

    text = _handoff_conv.continued_text(rec.get("conversation"))
    ids = [str(b) for b in rec.get("brief_ids") or []]
    if not text or not ids:
        return
    try:
        _srv()._prompt_queue.update_item(title, ids[0], text)
    except Exception:  # noqa: BLE001
        pass


def _in_use(rec: Dict[str, Any]) -> str:
    """Why the copy of a record that no longer holds it (expired, cancelled,
    unsure) must NOT be closed by an abort: a person (or its queue) may have
    taken it over — its brief went to its agent, its queue was resumed,
    someone typed into it, or its files changed since it arrived. "" when it
    is untouched. Fails closed: what can't be read counts as in use. A copy
    still held never took input (nothing types into it)."""
    if _active(rec):
        return ""
    title = str(rec.get("title") or "")
    if rec.get("touched"):
        return "someone typed into it"
    try:
        q = _srv()._prompt_queue
        ids = {str(i.get("id") or "") for i in q.list_queue(title)}
        brief = [str(b) for b in rec.get("brief_ids") or []]
        if any(b not in ids for b in brief):
            return "its brief was sent to its agent"
        flags = q.get_state(title)
        if not rec.get("order_held") and (
            not flags.get("held") or flags.get("enabled")
        ):
            return "its queue was resumed"
    except Exception:  # noqa: BLE001
        return "its queue could not be read"
    try:
        at = float(_srv()._HUMAN_INPUT_AT.get(title) or 0.0)
    except Exception:  # noqa: BLE001
        at = 0.0
    if at and at > float(rec.get("expired_at") or 0.0):
        return "someone typed into it"
    wt, tree = str(rec.get("wt") or ""), str(rec.get("tree") or "")
    if wt and tree and os.path.isdir(wt):
        try:
            if tree_of(wt) != tree:
                return "its files changed since it arrived"
        except Exception:  # noqa: BLE001
            return "its files could not be read"
    # Typed straight into its terminal (a tmux attach, SSH): MindFlock never
    # saw it. A CLIENT's input into its tmux session after the hold ended
    # counts — never the agent's own output (a spinner, a clock, a status
    # line redrawing an idle screen): see :func:`_tmux_activity`.
    from backend.session import tmux as _tmux

    ended = float(rec.get("expired_at") or 0.0)
    names = [_tmux.to_mindflock_tmux_name(title)]
    try:
        names.append(_srv()._shell_tmux_name(title))
    except Exception:  # noqa: BLE001
        pass
    for name in names:
        try:
            at = _tmux_activity(name)
        except Exception:  # noqa: BLE001
            return "its terminal could not be read"
        if at is not None and ended and at > ended + 1.0:
            return "its terminal was used since its hold ended"
    return ""


def _tmux_activity(name: str) -> Optional[float]:
    """The last time a CLIENT put input into the tmux session ``name`` (its
    keys, or attaching to it), or None when there is no such session. Raises
    when tmux can't answer.

    Measured on tmux 3.4 (a private server, tests/unit/
    test_placement_handoff.py ``test_tmux_activity_is_a_clients_input``):

    * ``window_activity`` follows the PANE's OUTPUT — it moves every second
      for a CLI that redraws an idle screen, with or without a client — so
      it is never read here;
    * ``client_activity`` is the attach time, then each key from that
      client; it is gone once the client detaches (``list-clients`` no
      longer lists it), so keys typed then a detach would be missed;
    * ``session_activity`` is the session's creation, then every attach and
      every key from ANY of its clients, and it survives the detach;
      neither pane output nor a ``tmux send-keys`` from the command line
      moves it. It is the latest ``client_activity`` the session ever had:
      what is read. An attach alone counts too (a person opened its
      terminal): the safe side. The MindFlock session host on Windows
      (backend.session.winmux) keeps it the same way.

    Read too, so a tmux that kept ``session_activity`` differently could
    never hide a person typing: each attached client's ``client_activity``
    (also never moved by output). The answer is the latest of them all."""
    from backend.session import mux

    has = mux.run(
        ["tmux", "has-session", "-t", "=" + name], capture_output=True, timeout=10
    )
    if has.returncode != 0:
        return None
    got = mux.run(
        [
            "tmux",
            "display-message",
            "-p",
            "-t",
            "=" + name + ":",
            "#{session_activity}",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    parts = [p for p in (got.stdout or "").split() if p.strip()]
    if got.returncode != 0 or not parts:
        raise RuntimeError("tmux said nothing of %s" % name)
    clients = mux.run(
        ["tmux", "list-clients", "-t", "=" + name, "-F", "#{client_activity}"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if clients.returncode != 0:
        raise RuntimeError("tmux could not list the clients of %s" % name)
    parts += [p for p in (clients.stdout or "").split() if p.strip()]
    return max(float(p) for p in parts)


def abort(hid: str) -> Dict[str, Any]:
    """The sender rolled back (or restarted mid-move): what a person queued
    on the copy made here for ``hid`` — never its brief (the items tagged on
    the record) — so the sender keeps it. The caller closes the copy WHILE it
    is still held, then the record goes (:func:`forget_received`, also run
    by the close itself). REFUSED (``{ok: false, code: "in_use"}``, nothing
    closed) once the copy was taken over here (:func:`_in_use`)."""
    rec = received(hid)
    if rec is None:
        return {"ok": True, "gone": True}
    title = str(rec.get("title") or "")
    why = _in_use(rec)
    if not why and not _active(rec):
        # Its hold had ended: input could land between this look and the
        # close. Hold it again (the record is "closing": active), then look
        # again with fresh reads — anything that landed meanwhile counts.
        prev = str(rec.get("state") or "")
        _received(hid, state="closing", closing_from=prev, closing_at=time.time())
        _rehold(title)
        why = _in_use(dict(received(hid) or rec, state=prev))
        if why:
            _reopen(hid)
    if why:
        _log_line(
            "move.abort_refused",
            title,
            str(rec.get("from") or ""),
            "%s's sender asked to close the copy here, but %s: it was left "
            "running" % (title, why),
            hid,
        )
        return {
            "ok": False,
            "code": "in_use",
            "title": title,
            "why": why,
            "error": "%s here was taken over (%s): it was not closed" % (title, why),
        }
    # T-103: the conversation placed for the copy is NOT undone here: only
    # once the copy's agent is closed (finish_abort), so a failed close
    # leaves it where that agent uses it.
    brief = set(rec.get("brief_ids") or [])
    queued: List[str] = []
    try:
        queued = [
            str(i.get("text") or "")
            for i in _srv()._prompt_queue.list_queue(title)
            if str(i.get("text") or "").strip() and str(i.get("id") or "") not in brief
        ]
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "title": title, "queued": queued}


def discard_sent(
    hid: str, transfers: Any, device: str, verified: bool = False
) -> List[str]:
    """The sender's move ``hid`` stopped before a copy was made here (no
    record of it: its first prompt was refused, here or there, or a step
    after the transfers failed): the inbox transfers it names (its patch,
    its bundle, its conversation) leave the inbox → the ids removed. Only
    ones ``device`` itself sent (:func:`inbox.discard`), never one a session
    here works in, and nothing at all while a copy for ``hid`` exists (its
    abort closes that copy instead). Never raises."""
    from backend.web.core import inbox as _inbox

    if received(hid) is not None or not isinstance(transfers, list):
        return []
    folders: List[str] = []
    try:
        for inst in list(_srv().ENGINE.instances.values()):
            try:
                folders.append(str(inst.GetWorktreePath() or ""))
            except Exception:  # noqa: BLE001
                pass
            folders.append(str(getattr(inst, "Path", "") or ""))
        folders = [os.path.realpath(f) for f in folders if f]
    except Exception:  # noqa: BLE001
        return []  # can't tell what is in use: nothing goes

    def in_use(path: str) -> bool:
        if not path:
            return False
        real = os.path.realpath(path)
        return any(f == real or f.startswith(real + os.sep) for f in folders)

    gone: List[str] = []
    for tid in transfers[:8]:
        if isinstance(tid, str) and _inbox.discard(
            tid, device, verified=verified, in_use=in_use
        ):
            gone.append(tid)
    if gone:
        _log_line(
            "move.discarded",
            "",
            device,
            "the move from %s made no session here: %d transfer%s it sent for "
            "it left the inbox" % (device, len(gone), "" if len(gone) == 1 else "s"),
            hid,
        )
    return gone


#: A "closing" record (an abort holding a copy whose hold had ended, while
#: the copy closes) that outlives this was never closed: it is reopened.
CLOSING_MAX_S = 120.0


def _reopen(hid: str) -> None:
    """Undo an abort's "closing": the record's state before it, and its hold
    freed again. Reads the record directly: it runs inside the sweep."""
    _load_received()
    with _LOCK:
        cur = _RECEIVED.get(hid)
        if cur is None or cur.get("state") != "closing":
            return
        cur["state"] = str(cur.pop("closing_from", "") or "expired")
        cur.pop("closing_at", None)
        title = str(cur.get("title") or "")
        _save_received()
    _rehold(title)


def abort_failed(hid: str) -> None:
    """The abort's close failed: nothing was closed — the record is as it
    was, its input free again (when its hold had ended). Its conversation
    stays placed (the copy's agent runs on it), and the record keeps what
    undoes it: a later abort, or the orphan settle at the next start, still
    can."""
    _reopen(hid)


#: How long the sender waits for the answer to its abort (``_rollback_remote``).
ABORT_ASK_S = 30.0
#: How long the abort waits, off the event loop, for the copy's agent to
#: really stop (its close answers before the tmux kill, which runs on the
#: teardown pool), and then for the conversation's lock: together well
#: inside :data:`ABORT_ASK_S`. Past them the undo runs later.
ABORT_STOP_WAIT_S = 15.0
ABORT_LOCK_WAIT_S = 5.0
#: The later undo looks for the stopped agent this often, and gives up
#: (nothing undone, logged) after this long.
UNDO_LATER_POLL_S = 10.0
UNDO_LATER_MAX_S = 24 * 3600.0


def copy_stopped(title: str, timeout: float = ABORT_STOP_WAIT_S) -> bool:
    """Whether the agent of the copy ``title`` has really stopped, waiting
    up to ``timeout`` for its teardown (:func:`session_teardown.agent_gone`).
    Blocking: call it off the event loop. Never raises."""
    from backend.web.core import session_teardown as _td

    try:
        return _td.agent_gone(title, timeout)
    except Exception:  # noqa: BLE001
        return False


def finish_abort(hid: str, conv: Any, title: str, wait: Any = True) -> bool:
    """The copy of ``hid`` has really stopped (or is not here): its
    conversation's placement is undone now (``conv``: the record's, read
    before the close) → whether it was done now (False: it finishes in the
    background once a placement still running lets go). ``wait``: how long
    for the conversation's lock (``unplace_conversation``). Blocking: call
    it off the event loop. Never raises."""
    from backend.web.core import come_home as _come_home
    from backend.web.core import session_handoff as _handoff_conv

    # A return that came home here stopped (core.come_home.stopped): the
    # sender said so itself, so the session lives on there.
    _come_home.stopped(
        hid, "the computer it came from stopped the move", skip=title, answered=True
    )
    try:
        return _handoff_conv.unplace_conversation(conv, title, key=hid, wait=wait)
    except Exception:  # noqa: BLE001
        return False


def undo_when_stopped(hid: str, conv: Any, title: str) -> None:
    """The copy of ``hid`` was closed, but its agent has not stopped yet (or
    its stop failed): nothing is undone now. A background thread undoes its
    conversation's placement once the agent is really gone
    (:func:`copy_stopped`); after :data:`UNDO_LATER_MAX_S` it gives up and
    logs it (the placement stays, the person's old files beside it as
    ``.kept-N``). Never raises."""

    def later() -> None:
        give_up = time.monotonic() + UNDO_LATER_MAX_S
        while time.monotonic() < give_up:
            if copy_stopped(title, UNDO_LATER_POLL_S):
                finish_abort(hid, conv, title)
                return
            time.sleep(UNDO_LATER_POLL_S)
        _log_line(
            "move.undo_gave_up",
            title,
            "",
            "the copy of %s here never stopped running: the conversation "
            "placed for it stays" % title,
            hid,
        )

    try:
        threading.Thread(target=later, name="carry-undo-stopped", daemon=True).start()
    except Exception:  # noqa: BLE001
        pass


def settle_missing(hid: str) -> None:
    """An abort for a copy whose session is not here: never dropped blind —
    settled as an orphan (:func:`_settle_orphan`: its tmux session ends only
    when it is certainly the copy's; another server on this config dir
    having it, or anything unsure, closes nothing)."""
    _reopen(hid)
    rec = received(hid)
    if rec is not None:
        _settle_orphan(hid, rec)
    from backend.web.core import come_home as _come_home

    _come_home.stopped(hid, "the computer it came from stopped the move", answered=True)


def is_copy(hid: str, inst) -> bool:
    """Whether ``inst`` is the copy received for ``hid`` (pinned by its
    creation time): what the abort route closes — never a later session of
    the same name."""
    with _LOCK:
        rec = dict(_RECEIVED.get(hid) or {})
        bound = _RECEIVED_INST.get(hid)
    if not rec:
        return False
    if bound is not None:
        return bound is inst
    return _is_copy(rec, inst)


def note_input(name: str) -> None:
    """Something was typed into ``name`` (a title or its tmux name): a copy
    whose record no longer holds it is marked taken over (:func:`_in_use`),
    so a late abort never closes it. Cheap; never raises."""
    try:
        from backend.session import tmux as _tmux

        with _LOCK:
            if not _RECEIVED:
                return
            hits = [
                h
                for h, r in _RECEIVED.items()
                if not _active(r)
                and not r.get("touched")
                and name
                in (
                    str(r.get("title") or ""),
                    _tmux.to_mindflock_tmux_name(str(r.get("title") or "")),
                )
            ]
            for h in hits:
                _RECEIVED[h]["touched"] = True
            if hits:
                _save_received()
    except Exception:  # noqa: BLE001
        pass


def cancel_receiving(title: str) -> Dict[str, Any]:
    """A person here cancels a move into ``title`` (person-only route): its
    brief is parked, the hold ends, a To-do says the original may still run
    on the sender, and the sender learns it the next time it asks (its
    status says "cancelled": a sender still checking rolls back and the copy
    closes; a release is refused)."""
    _sweep_received()
    with _LOCK:
        hids = [
            h
            for h, r in _RECEIVED.items()
            if r.get("title") == title and _active(r) and r.get("state") != "closing"
        ]
        senders = [str(_RECEIVED[h].get("from") or "") for h in hids]
        closing = [
            str(r.get("from") or "")
            for r in _RECEIVED.values()
            if r.get("title") == title and r.get("state") == "closing"
        ]
    if not hids and closing:
        there = next((x for x in closing if x), "") or "the computer it came from"
        return {
            "ok": False,
            "code": "closing",
            "error": "%s is already being closed here: %s took the move back, "
            "and the original stays there" % (title, there),
        }
    if not hids:
        return {
            "ok": False,
            "code": "not_moving",
            "error": "%s is not being moved here" % title,
        }
    try:
        _park(title)
    except Exception as err:  # noqa: BLE001 — still held: say so
        return {"ok": False, "error": "could not park its brief: %s" % err}
    now = time.time()
    for h in hids:
        _received(h, state="cancelled", cancelled_at=now, expired_at=now)
    _rehold(title)
    sender = next((x for x in senders if x), "")
    _raise_parked_todo(title, sender)
    for h in hids:
        _log_line(
            "move.cancelled",
            title,
            sender,
            "you cancelled the move of %s here: its brief waits, parked; the "
            "original may still be running on %s" % (title, sender or "its computer"),
            h,
        )
    return {"ok": True, "title": title, "from": sender}


def row_state(title: str) -> Optional[Dict[str, Any]]:
    """The rows' ``handoff``: ``{receiving: true, from, since, closing}``
    while a move into ``title`` holds it here (the rail's "arriving from …",
    with Cancel move); None otherwise. ``closing: true`` while its sender's
    abort is closing it (the record is "closing", up to CLOSING_MAX_S): Cancel
    move is refused then (:func:`cancel_receiving`), so it is not offered.
    Memory only; never raises."""
    try:
        with _LOCK:
            hits = [
                r for r in _RECEIVED.values() if r.get("title") == title and _active(r)
            ]
            if hits:
                # One that can still be cancelled wins over one closing.
                r = min(hits, key=lambda x: x.get("state") == "closing")
                return {
                    "receiving": True,
                    "from": str(r.get("from") or ""),
                    "since": float(r.get("armed_at") or 0.0),
                    "closing": r.get("state") == "closing",
                }
    except Exception:  # noqa: BLE001
        pass
    return None


def may_launch_held(inst, title: str) -> bool:
    """While held, may ``title``'s agent still LAUNCH? Only a copy received
    here whose prompt is empty (its brief waits, parked, in its queue): the
    launch types nothing, and its input stays held. Everything else waits —
    a relaunch could seed a prompt."""
    try:
        return receiving(title) and not str(getattr(inst, "Prompt", "") or "").strip()
    except Exception:  # noqa: BLE001
        return False


def drop_received(hid: str) -> None:
    """The abort route: this move's record (and its hold) goes."""
    _drop_received(hid)


def forget_received(title: str) -> None:
    """A received session closed: its handoff record (and hold) goes too,
    and so does its "moved here in the last hour"."""
    _forget_recent(title)
    _load_received()
    with _LOCK:
        hids = [k for k, r in _RECEIVED.items() if r.get("title") == title]
    for k in hids:
        _drop_received(k)
        _stop_return(k, "its copy here was closed", skip=title)


def _stop_return(hid: str, why: str, skip: str = "") -> None:
    """A received record went without a release: a return that came home
    here for it (core.come_home) stopped, and says so. Never raises."""
    try:
        from backend.web.core import come_home as _come_home

        _come_home.stopped(hid, why, skip=skip)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# The sending side
# --------------------------------------------------------------------------- #
def _srv():
    from backend.web import server

    return server


def _row(title: str) -> Dict[str, Any]:
    try:
        from backend.web.core import events as _events

        for r in _events.sessions_snapshot():
            if r.get("title") == title:
                return dict(r)
    except Exception:  # noqa: BLE001
        pass
    return {}


def turn_boundary(row: Dict[str, Any], dormant: str = "") -> str:
    """ "" when the row is at a turn boundary, else why not (one phrase).

    ``dormant`` (:func:`dormant`): its agent is asleep or waits for memory,
    so no turn can be under way, and what is queued for it travels with the
    move (the brief carries it): only being listed counts."""
    if not row:
        return "it is not listed yet"
    if dormant:
        return ""
    if row.get("asking"):
        return "it is asking something"
    act = str(row.get("activity") or "")
    if act and act not in ("idle", "done", "waiting"):
        return "its agent is mid-turn (%s)" % act
    q = row.get("queue") or {}
    if isinstance(q, dict) and int(q.get("pending") or 0) > 0:
        return "it has messages waiting for its agent"
    jobs = row.get("background_jobs") or row.get("jobs") or []
    if isinstance(jobs, list) and any(
        isinstance(j, dict) and j.get("state") in ("running", "stuck") for j in jobs
    ):
        return "it has a background job running"
    st = str(row.get("status") or "")
    if st in ("loading", "starting"):
        return "it is still starting"
    return ""


# --------------------------------------------------------------------------- #
# Never moved by itself (SPEC §13.1 "Never moved automatically")
# --------------------------------------------------------------------------- #
#: A session that arrived here less than this long ago never moves by itself
#: (no ping-pong; a move a person made is left alone).
RECENT_S = 3600.0
_RECENT_LOCK = threading.Lock()


def recent_path() -> str:
    """``$MINDFLOCK_PLACEMENT_RECENT_FILE``, else
    ``<config dir>/placement_recent.json``: the sessions moved here in the
    last hour, so a restart doesn't make them movable again."""
    env = os.environ.get("MINDFLOCK_PLACEMENT_RECENT_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "placement_recent.json"), "recent moves"
    )


def _load_recent(now: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
    """``{title: {at, created, from}}`` of the last hour (read from disk:
    small, and read only when a move is weighed)."""
    import json

    now = time.time() if now is None else now
    try:
        with open(recent_path(), encoding="utf-8") as f:
            got = json.load(f)
    except Exception:  # noqa: BLE001 — none yet, unreadable, or guarded
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for title, rec in (got.items() if isinstance(got, dict) else []):
        try:
            if isinstance(rec, dict) and now - float(rec.get("at") or 0) < RECENT_S:
                out[str(title)] = dict(rec)
        except (TypeError, ValueError):
            continue
    return out


def _save_recent(recs: Dict[str, Dict[str, Any]]) -> None:
    """Write the last hour's moves (atomic). Never raises."""
    import json

    try:
        path = recent_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(recs, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def note_moved(inst, title: str, sender: str = "") -> None:
    """A session was moved here (by hand or by itself): it stays put for
    :data:`RECENT_S`. Bound to its creation time, so a later session of the
    same name is not it."""
    with _RECENT_LOCK:
        recs = _load_recent()
        recs[title] = {"at": time.time(), "created": _created(inst)}
        if sender:
            recs[title]["from"] = sender[:63]
        _save_recent(recs)


def moved_ago(inst, title: str) -> Optional[float]:
    """Seconds since ``title`` was moved here, when that was in the last
    hour; None otherwise."""
    rec = _load_recent().get(title)
    if not rec or not _is_copy(rec, inst):
        return None
    return max(0.0, time.time() - float(rec.get("at") or 0))


def _rename_recent(old: str, new: str) -> None:
    with _RECENT_LOCK:
        recs = _load_recent()
        if old in recs:
            recs[new] = recs.pop(old)
            _save_recent(recs)


def _forget_recent(title: str) -> None:
    with _RECENT_LOCK:
        recs = _load_recent()
        if recs.pop(title, None) is not None:
            _save_recent(recs)


def _own_folder(inst) -> bool:
    """Whether the session works IN PLACE in the person's own folder (not a
    worktree of its own). A folder MindFlock made under its home (a branch
    that arrived as a bundle, a General session's folder) is not theirs."""
    if not getattr(inst, "InPlace", False):
        return False
    try:
        from backend.config.config import GetConfigDir

        home = os.path.realpath(GetConfigDir())
        path = os.path.realpath(str(getattr(inst, "Path", "") or ""))
        if path == home or path.startswith(home + os.sep):
            return False
    except Exception:  # noqa: BLE001
        pass
    return True


def _has_remote(inst) -> Optional[bool]:
    """Whether the session's branch has a remote to push to (the git way);
    False = it could only travel as a bundle; None = can't tell. Reads git
    the way :func:`send_session.local_facts` does."""
    from backend.web.core import send_session as _send

    try:
        wt = inst.GetWorktreePath() or ""
    except Exception:  # noqa: BLE001
        return None
    if not wt or not os.path.isdir(wt):
        return None
    rc, branch, _ = _send._git(wt, "symbolic-ref", "--quiet", "--short", "HEAD")
    branch = branch.strip()
    if rc != 0 or not branch:
        return None
    remote = _send._out(wt, "config", "--get", "branch.%s.remote" % branch)
    if not remote or remote == ".":
        remote = "origin"
    rc, url, _ = _send._git(wt, "remote", "get-url", remote)
    if rc == -1:
        return None
    return rc == 0 and bool(url.strip())


def _pid_tree(roots: List[int]) -> Optional[set]:
    """``roots`` and all their descendants, from one ``ps``; None when ``ps``
    can't be read."""
    from backend.web.core import proc as _proc

    try:
        cp = _proc.run_capped(
            ["ps", "-A", "-o", "pid=,ppid="],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except OSError:
        return None
    if cp.returncode != 0:
        return None
    kids: Dict[int, List[int]] = {}
    for ln in (cp.stdout or "").splitlines():
        parts = ln.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            kids.setdefault(int(parts[1]), []).append(int(parts[0]))
    seen: set = set()
    stack = list(roots)
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        stack.extend(kids.get(pid, ()))
    return seen


def _port_of(addr: str) -> Optional[int]:
    """The port of a local address as lsof/netstat print it: ``*:5173``,
    ``127.0.0.1:5173``, ``[::1]:5173``, ``*.5173``, ``::1.5173``."""
    tail = addr.rsplit(":", 1)[-1] if ":" in addr else ""
    if not tail.isdigit():
        tail = addr.rsplit(".", 1)[-1] if "." in addr else ""
    return int(tail) if tail.isdigit() else None


def _lsof_ports(pids: set) -> Optional[set]:
    """TCP ports ``pids`` listen on, from ``lsof``; None when it can't run."""
    from backend.web.core import proc as _proc

    if not pids:
        return set()
    try:
        cp = _proc.run_capped(
            [
                "lsof",
                "-nP",
                "-a",
                "-iTCP",
                "-sTCP:LISTEN",
                "-p",
                ",".join(str(p) for p in sorted(pids)),
                "-Fn",
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except OSError:
        return None
    out = cp.stdout or ""
    # lsof exits 1 when it found nothing (and says nothing).
    if cp.returncode not in (0, 1) or (cp.returncode == 1 and cp.stderr.strip()):
        return None
    ports = set()
    for ln in out.splitlines():
        if ln.startswith("n"):
            port = _port_of(ln[1:].split("->", 1)[0])
            if port:
                ports.add(port)
    return ports


def _netstat_ports(pids: set) -> Optional[set]:
    """TCP ports ``pids`` listen on, from ``netstat`` (macOS ``-anv``:
    ``proc:pid``; Linux ``-ltnp``: ``pid/proc``; Windows ``-ano``: a bare pid
    last); None when it can't run or names no processes."""
    from backend.web.core import proc as _proc
    import re
    import sys

    if not pids:
        return set()
    if sys.platform == "darwin":
        argv = ["netstat", "-anv", "-p", "tcp"]
    elif sys.platform.startswith("win"):
        argv = ["netstat", "-ano", "-p", "TCP"]
    else:
        argv = ["netstat", "-ltnp"]
    try:
        cp = _proc.run_capped(argv, capture_output=True, text=True, timeout=10)
    except OSError:
        return None
    if cp.returncode != 0:
        return None
    ports = set()
    listens = named = False
    for ln in (cp.stdout or "").splitlines():
        parts = ln.split()
        if len(parts) < 2 or not parts[0].lower().startswith("tcp"):
            continue
        at = next((i for i, p in enumerate(parts) if p in ("LISTEN", "LISTENING")), -1)
        if at < 0:
            continue
        listens = True
        pid = None
        for tok in parts[at + 1 :]:
            m = re.match(r"^(\d+)/\S+$", tok) or re.match(r"^\S+:(\d+)$", tok)
            if m:
                pid = int(m.group(1))
                break
        if pid is None and parts[at] == "LISTENING" and parts[-1].isdigit():
            pid = int(parts[-1])
        if pid is None:
            continue
        named = True
        # Linux/macOS: proto recv-q send-q LOCAL …; Windows: proto LOCAL …
        local = parts[1] if not parts[1].isdigit() else parts[3]
        port = _port_of(local) if pid in pids else None
        if port:
            ports.add(port)
    if not listens:
        return set()
    return ports if named else None


def serving_ports(title: str) -> Optional[List[int]]:
    """The TCP ports the processes in ``title``'s panes LISTEN on (lowest
    first, MindFlock's own server left out); None when that can't be read.
    Linux reads ``/proc`` (:func:`session_ports.scan`); elsewhere ``lsof``,
    then ``netstat``. Blocking."""
    from backend.session import tmux as _tmux
    from backend.web.core import memory_watch as _mw
    from backend.web.core import session_ports as _sp

    pids = _mw.pane_pids().get(_tmux.to_mindflock_tmux_name(title)) or []
    if not pids:
        return None  # its agent runs, but no pane was read: can't tell
    skip = set(_sp._server_ports())
    me = os.getpid()
    if _sp.supported():
        got = _sp.scan({title: pids}, exclude_ports=skip, exclude_pids=[me])
        return sorted({int(p["port"]) for p in got.get(title) or []})
    tree = _pid_tree(pids)
    if tree is None:
        return None
    tree.discard(me)
    for read in (_lsof_ports, _netstat_ports):
        got = read(tree)
        if got is not None:
            return sorted(p for p in got if p not in skip)
    return None


def ports_phrase(ports: List[int]) -> str:
    """``dev server on :5173`` (the "stays: …" words)."""
    return "dev server on " + ", ".join(":%d" % p for p in ports)


#: The short "stays: …" words for the refusals that have no ``stays`` of
#: their own (This computer's list, SPEC §13.1).
STAYS_WORDS = {
    "moving": "it is being moved",
    "recovering": "a move is still being resolved",
    "fenced": "it has a fence",
    "not_running": "its agent isn't running",
    "not_at_turn_boundary": "it is mid-turn",
    "draft": "text typed in its box",
    "unchecked": "couldn't check it",
    "in_flight": "at a running stop",
    "switching": "its account is being switched",
    "watched": "it's the one you're looking at",
    "pinned": "you pinned it",
    "move_asked": "you asked to move it",
    "boot_asleep": "asleep since the computer was turned off",
    "too_much_waiting": "too much waiting for it to carry",
    "target_refused": "that computer can't take it by itself",
}


def stays(title: str) -> str:
    """ "" when ``title`` may move by itself now, else why it stays, in a few
    words ("dev server on :5173", "works in your own folder"). Blocking (it
    reads git and the ports)."""
    try:
        checks(title, auto=True)
    except Refusal as r:
        return str(r.extra.get("stays") or STAYS_WORDS.get(r.code) or r.message)
    return ""


async def _refuse_bundle_only(inst, title: str, dev: dict, run) -> None:
    """An automatic move travels only the git way: refuse one that would
    need the bundle path (no remote, or the device has no checkout)."""
    from backend.web.core import send_session as _send

    facts = await run(lambda: _send.local_facts(inst, title, allow_dirty=True))
    path = ""
    if facts.get("url"):
        try:
            path, _there, _matched = await _send.find_repo(dev, facts)
        except Refusal as r:
            if r.code != "repo_missing":
                raise
            path = ""
    if not path:
        raise Refusal(
            409,
            "bundle_only",
            "%s could reach %s only as a bundle (%s), so it doesn't move by "
            "itself; move it by hand and it arrives as its own folder there"
            % (
                title,
                dev.get("host") or dev["key"],
                (
                    "its repository has no remote"
                    if not facts.get("url")
                    else "that computer has no copy of its repository"
                ),
            ),
            stays="needs the bundle path",
        )


def _refuse_switching(title: str) -> None:
    """Refuse a move while ``title``'s account is being switched
    (``limit_switch.in_flight``: relaunched on the new account, its
    continue line not typed yet): the switch's record and line stay with
    the session here."""
    from backend.web.core import limit_switch as _switch

    if _switch.in_flight(title):
        raise Refusal(
            409,
            "switching",
            "%s is switching to another account — move it once the switch is "
            "done" % title,
        )


def checks(
    title: str, *, auto: bool = False, unchecked_ok: bool = False
) -> Tuple[Any, Dict[str, Any]]:
    """Refuse a move that is not safe now → ``(inst, row)``.

    What can't be checked fails closed: a fence or a prompt box that can't
    be read refuses an automatic move outright, and a manual one with
    ``unchecked`` (what could not be checked) until the person says move
    anyway (``unchecked_ok``).

    What waits for an asleep or memory-waiting session must fit the copy's
    first prompt (:func:`carry_refusal`, for its real state). A session
    whose whole first prompt a move measured too long (:func:`move`, before
    anything was sent) stays refused for an automatic move while what waits
    for it is unchanged (:func:`prompt_refused`); by hand it is measured
    again.

    An automatic move (``auto``) also never takes a session that works in
    the person's own folder (in place), was moved here in the last hour,
    could travel only as a bundle, or serves a port (SPEC §13.1); each
    refusal carries ``stays``, the few words This computer shows. By hand, an
    in-place session is asked about (``code: "in_place", ask: true``) until
    the person says move anyway (``unchecked_ok``)."""
    srv = _srv()
    if "::" in title:
        raise Refusal(
            409, "remote", "%s runs on another computer: move it from there" % title
        )
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        raise Refusal(404, "unknown_session", "no session %s here" % title)
    if _peer_guard.is_peer_session(inst):
        # Another person writes in this folder, and only the sandbox here
        # holds what runs in it: the copy there would run as you.
        raise Refusal(
            409,
            "peer_share",
            "%s is a folder shared with another person: it stays on this "
            "computer" % title,
            stays="shared with another person",
        )
    with _LOCK:
        cur = _MOVES.get(title)
        if cur and cur.get("state") in ("running",):
            raise Refusal(409, "moving", "%s is already being moved" % title)
    if _pending():
        raise Refusal(
            409,
            "recovering",
            "a move cut short by a restart is still being resolved — try again in a moment",
        )
    _refuse_switching(title)
    unknown: List[str] = []
    fenced = _fenced(inst, title)
    if fenced:
        raise Refusal(
            409,
            "fenced",
            "%s has a fence (red zones, its worker order or its team run) that "
            "holds only on this computer — clear it first, or keep it here" % title,
        )
    if fenced is None:
        unknown.append("whether it has a fence (red zones) that holds only here")
    idle = _not_running(inst, title)
    if idle:
        raise Refusal(
            409,
            "not_running",
            "%s can't move now: %s — move it once its agent runs" % (title, idle),
        )
    dorm = dormant(title)
    if auto and dorm == DORMANT_ASLEEP and _boot_asleep(title):
        # Only a person wakes a session asleep since a shutdown (core.sleep):
        # a move would start its agent there by the back door.
        raise Refusal(
            409,
            "boot_asleep",
            "%s is asleep since the computer was turned off: only you wake it, "
            "so it doesn't move by itself" % title,
        )
    row = _row(title)
    why = turn_boundary(row, dorm)
    if why:
        raise Refusal(
            409,
            "not_at_turn_boundary",
            "%s can't move now: %s — try again when it is idle" % (title, why),
        )
    # Asleep or waiting for memory: no agent, so no prompt box to hold text.
    draft = False if dorm else _draft_in_box(inst, title)
    if draft:
        # The move closes this session: what a person typed into its prompt
        # box and did not send would go with it.
        raise Refusal(
            409,
            "draft",
            "%s has text typed in its prompt box that was not sent — send or "
            "clear it first" % title,
        )
    if draft is None:
        unknown.append("whether its prompt box holds text you typed and did not send")
    carried = carried_input(title) if dorm else None
    if dorm:
        # What waits for it travels whole in the brief, or it does not move.
        _refuse_carry(title, carried, dorm)
    if auto:
        # Its first prompt was measured too long and nothing it carries has
        # changed since: an automatic mover does not pick it again.
        said = prompt_refused(title, carried, dorm)
        if said:
            raise Refusal(409, "too_much_waiting", said)
    if row.get("flight") and str((row.get("flight") or {}).get("state") or "") in (
        "running",
        "flying",
        "active",
    ):
        raise Refusal(409, "in_flight", "%s is on a route — pause it first" % title)
    if auto and row.get("viewers"):
        raise Refusal(
            409,
            "watched",
            "%s is open on screen; only sessions nobody is looking at move by themselves"
            % title,
        )
    try:
        from backend.web.core import placement_store as _store

        key = _store.repo_key_for_path(str(getattr(inst, "Path", "") or ""))
        rule = _store.repo_rule(key) or {}
    except Exception:  # noqa: BLE001
        rule = {}
    if rule.get("stays") or rule.get("pin") == "here":
        raise Refusal(
            409,
            "pinned",
            "%s's repository is pinned to this computer (Settings → Your computers → Placement)"
            % title,
        )
    # "Never move this one" (core.move_wait): no move of any kind; and an
    # automatic one leaves a session a person already asked to move.
    from backend.web.core import move_wait as _move_wait

    _move_wait.refuse(title, inst, auto=auto)
    own = _own_folder(inst)
    if auto:
        _never_by_itself(inst, title, own, unknown, dorm)
    if unknown and (auto or not unchecked_ok):
        what = "; ".join(unknown)
        if auto:
            raise Refusal(
                409,
                "unchecked",
                "%s does not move by itself: couldn't check %s" % (title, what),
                unchecked=unknown,
            )
        if own:
            raise _in_place_ask(inst, title, unknown)
        raise Refusal(
            409,
            "unchecked",
            "Couldn't check %s for %s. Move it anyway?" % (what, title),
            unchecked=unknown,
            ask=True,
        )
    if own and not unchecked_ok:
        raise _in_place_ask(inst, title, [])
    return inst, row


def _in_place_ask(inst, title: str, unknown: List[str]) -> Refusal:
    """A person moving an in-place session is asked first: the move pushes
    the branch of THEIR folder and closes the session here."""
    msg = (
        "%s works in your own folder (%s), not in a worktree of its own. "
        "Moving it pushes its branch and closes it here; your folder and its "
        "files stay as they are." % (title, getattr(inst, "Path", "") or "?")
    )
    if unknown:
        msg += " MindFlock also couldn't check %s." % "; ".join(unknown)
    return Refusal(
        409,
        "in_place",
        msg + " Move it anyway?",
        ask=True,
        in_place=True,
        stays="works in your own folder",
        **({"unchecked": unknown} if unknown else {}),
    )


def _never_by_itself(
    inst, title: str, own: bool, unknown: List[str], dorm: str = ""
) -> None:
    """The rules only an automatic move has (SPEC §13.1): in place, moved
    here in the last hour, the bundle path, serving a port. What can't be
    read goes to ``unknown`` (the caller refuses it). Cheap reads first; the
    port scan only when nothing else already said no. ``dorm``
    (:func:`dormant`): its agent's processes are gone, so they listen on
    nothing (the port scan reads only the agent's panes)."""
    if own:
        raise Refusal(
            409,
            "in_place",
            "%s works in your own folder, not in a worktree of its own: it never "
            "moves by itself (you can move it by hand)" % title,
            in_place=True,
            stays="works in your own folder",
        )
    ago = moved_ago(inst, title)
    if ago is not None:
        raise Refusal(
            409,
            "moved_recently",
            "%s was moved here %d min ago: a session moved in the last hour "
            "doesn't move by itself" % (title, int(ago // 60)),
            stays="moved here in the last hour",
        )
    remote = _has_remote(inst)
    if remote is False:
        raise Refusal(
            409,
            "bundle_only",
            "%s's repository has no remote, so it could travel only as a bundle "
            "(its own folder on the other computer): it doesn't move by itself; "
            "move it by hand" % title,
            stays="needs the bundle path",
        )
    if remote is None:
        unknown.append("whether its repository has a remote to push to")
    if unknown:
        return
    ports = [] if dorm else serving_ports(title)
    if ports is None:
        unknown.append("whether it serves a port")
    elif ports:
        raise Refusal(
            409,
            "serving",
            "%s serves %s: a session serving a port never moves by itself. Move "
            "it by hand if you like; its server stops here and you start it "
            "again there" % (title, ", ".join(":%d" % p for p in ports)),
            ports=ports,
            stays=ports_phrase(ports),
        )


async def _wait_verified(
    dev: dict, hid: str, timeout: float = VERIFY_TIMEOUT
) -> Dict[str, Any]:
    from backend.web.core import remote as _remote

    path = "/api/placement/handoff/" + urllib.parse.quote(hid, safe="")
    deadline = time.monotonic() + timeout
    heard = time.monotonic()
    missing = 0.0  # since when it answers, but knows no such move
    while time.monotonic() < deadline:
        status, body = await _remote.get_json(dev, path, 6.0)
        if status != 404:
            missing = 0.0
        elif not missing:
            # Its silence while it restarted is not part of this wait.
            missing = heard = time.monotonic()
        if status == 200 and isinstance(body, dict):
            heard = time.monotonic()
            if body.get("state") in ("ok", "failed", "expired", "cancelled"):
                if body.get("state") == "cancelled":
                    return {
                        "state": "failed",
                        "error": "a person on %s cancelled the move" % dev["key"],
                    }
                return body
        elif status in (0, 404):
            # Not answering (asleep, restarting: its record survives), or no
            # record of this move any more (it restarted before the copy was
            # saved, and closed that copy): give up after the same wait.
            if time.monotonic() - heard >= VERIFY_SILENCE_S:
                return {
                    "state": "failed",
                    "error": (
                        "%s stopped answering" % dev["key"]
                        if status == 0
                        else "%s lost the copy (it restarted)" % dev["key"]
                    ),
                }
        await asyncio.sleep(VERIFY_POLL)
    return {
        "state": "failed",
        "error": "%s did not confirm the work within %d s" % (dev["key"], timeout),
    }


def _requeue(keep_into: str, body: dict) -> None:
    """The prompts a person queued on a copy that was closed (``queued`` in
    the device's answer to the abort; it leaves out this move's brief) go
    into ``keep_into``'s queue here. Never raises."""
    if not keep_into:
        return
    for text in body.get("queued") or []:
        if isinstance(text, str) and text.strip():
            try:
                _srv()._prompt_queue.enqueue(keep_into, text)
            except Exception:  # noqa: BLE001
                pass


async def _rollback_remote(
    dev: dict,
    name: str,
    hid: str = "",
    keep_into: str = "",
    transfers: Optional[List[str]] = None,
) -> str:
    """Close the half-made session there — by its move id (the device closes
    the copy it made for THIS move; works with no name, after a restart) and
    by name. Prompts a person queued there meanwhile come back into
    ``keep_into``'s queue here (the brief excepted). ``transfers``: the inbox
    transfers this move sent there; when the device made no copy for it,
    it drops them (:func:`discard_sent`). → "" or what to do by hand."""
    from backend.web.core import remote as _remote

    if hid:
        st, body = await _remote.post_json(
            dev,
            "/api/placement/handoff/%s/abort" % urllib.parse.quote(hid, safe=""),
            {"transfers": list(transfers)} if transfers else {},
            ABORT_ASK_S,
        )
        if st == 200 and isinstance(body, dict) and not body.get("gone"):
            name = name or str(body.get("title") or "")
            _requeue(keep_into, body)
            return ""  # the device closed the copy it made for this move
        if st == 409 and isinstance(body, dict) and body.get("code") == "close_failed":
            # The device could not close its copy: it keeps running there,
            # held, on the conversation placed for it. The original here
            # stays as it is.
            there = str(body.get("title") or name or "the copy")
            if body.get("closing"):
                # Closed, but its agent was still stopping when it answered:
                # its conversation is put back there once it has stopped.
                _requeue(keep_into, body)
                return (
                    "%s was still stopping the copy of %s there: its "
                    "conversation is put back once it has stopped; %s here is "
                    "unchanged" % (dev["key"], there, keep_into or "the original")
                )
            return (
                "%s could not close the copy of %s there: it keeps running "
                "there, held — close it there; %s here is unchanged"
                % (dev["key"], there, keep_into or "the original")
            )
        if st == 409 and isinstance(body, dict) and body.get("code") == "in_use":
            # A person there took the copy over (its brief went to its agent,
            # its queue resumed, someone typed into it): nothing is closed —
            # both exist now, and the person is told where.
            there = str(body.get("title") or name or "the copy")
            return _both_exist(dev, there, keep_into, str(body.get("why") or ""))
        if st == 200 and isinstance(body, dict) and body.get("gone"):
            # The device has no record of this move: it never made the copy,
            # or settled it itself (closed, or parked with a To-do there).
            # NOTHING is closed by name — a session of that name there now
            # may be a person's own. What was sent for it is dropped there.
            return _left_in_inbox(dev, transfers, body.get("discarded"))
    # Not answered: nothing is closed by name. The copy there (if any) is
    # still held by its record, and is parked with a To-do when it expires.
    if not name and transfers:
        return _left_in_inbox(dev, transfers, [])
    return (
        "%s could not be asked to close the copy of %s: if it is there, it "
        "waits, parked, with a To-do on %s — close it there"
        % (dev["key"], name or "this session", dev["key"])
    )


def _left_in_inbox(dev: dict, transfers: Optional[List[str]], discarded: Any) -> str:
    """ "" when every transfer this move sent was dropped there, else the
    sentence for the person: they wait in that device's inbox (an older
    MindFlock there does not drop them; its inbox clean-up does, later)."""
    gone = set(discarded) if isinstance(discarded, list) else set()
    left = [t for t in transfers or [] if t not in gone]
    if not left:
        return ""
    return (
        "%d file transfer%s sent for this move stayed in %s's inbox (Files "
        "received there); nothing was started from them"
        % (len(left), "" if len(left) == 1 else "s", dev.get("host") or dev["key"])
    )


#: The To-do key of a move that left the session on both devices.
BOTH_TODO_KEY = "handoff-both:"


def _both_exist(dev: dict, there: str, here: str, why: str) -> str:
    """A rollback found the copy there taken over: say plainly that both
    exist and where (the rollback's message, and a To-do here). → that
    sentence."""
    where = str(dev.get("host") or dev.get("key") or "the other computer")
    msg = (
        "%s on %s was taken over there (%s), so it was not closed: the session "
        "now exists twice — %s here and %s on %s; close the one you don't want"
        % (there, where, why or "it is in use", here or "the original", there, where)
    )
    try:
        from backend.web.addons.todo import store as _todos

        _todos.add_items(
            [
                {
                    "text": "%s runs on two computers: here and on %s"
                    % (here or there, where),
                    "details": msg,
                    "kind": "needs_you",
                    "session": str(here or ""),
                    "source": "placement",
                    "key": BOTH_TODO_KEY + str(here or there),
                }
            ]
        )
    except Exception:  # noqa: BLE001
        pass
    return msg


async def _still_wanted_there(dev: dict, hid: str) -> str:
    """Right before the close here: the copy there is still verified and
    waiting (a person there may have cancelled the move meanwhile). "" or
    why not. Waits for a computer that is restarting (up to
    :data:`VERIFY_SILENCE_S`)."""
    from backend.web.core import remote as _remote

    path = "/api/placement/handoff/" + urllib.parse.quote(hid, safe="")
    heard = time.monotonic()
    while True:
        status, body = await _remote.get_json(dev, path, 6.0)
        state = str((body or {}).get("state") or "") if isinstance(body, dict) else ""
        if status == 200 and state == "ok":
            return ""
        if state == "cancelled":
            return "a person on %s cancelled the move" % dev["key"]
        # No answer at all: it may only be restarting, and its record of the
        # copy outlives that. Given up on at once, the move is undone while
        # nothing there can be asked to close the copy, which stays.
        # "pending": it is back, and starting the copy's agent again.
        waits = status == 0 or (status == 200 and state == "pending")
        if not waits or time.monotonic() - heard >= VERIFY_SILENCE_S:
            break
        await asyncio.sleep(VERIFY_POLL)
    return "%s stopped confirming the copy (%s)" % (
        dev["key"],
        state or ("HTTP %d" % status if status else "no answer"),
    )


def _set(title: str, **kw: Any) -> Dict[str, Any]:
    with _LOCK:
        cur = _MOVES.setdefault(title, {})
        cur.update(kw)
        steps = cur.setdefault("steps", [])
        if kw.get("step"):
            steps.append({"at": time.time(), "step": kw["step"]})
        _persist()
        return dict(cur)


def moving(title: str) -> bool:
    """Whether ``title`` is being moved out, or received and not released:
    the one input hold (core.input_hold) every typing path checks."""
    return bool(_input_hold.reason(title))


#: :func:`dormant`'s answers.
DORMANT_ASLEEP = "asleep"
DORMANT_WAITING = "waiting for memory"


def dormant(title: str) -> str:
    """Why ``title``'s agent is not running here ON PURPOSE, so it may move
    without a live process (SPEC §13.1 step 3: memory pressure makes exactly
    these): :data:`DORMANT_WAITING` while its start waits in the launch gate
    (core.launch_gate), :data:`DORMANT_ASLEEP` while it is asleep
    (core.sleep), else "". Its worktree, branch and conversation are all
    here; only the agent process is missing, and a move never needed it: the
    snapshot reads git, and the copy there launches its own agent. Never
    raises."""
    try:
        from backend.web.core import launch_gate as _gate

        if _gate.waiting(title) is not None:
            return DORMANT_WAITING
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import sleep as _sleep

        if _sleep.is_sleeping(title):
            return DORMANT_ASLEEP
    except Exception:  # noqa: BLE001
        pass
    return ""


def _boot_asleep(title: str) -> bool:
    try:
        from backend.web.core import sleep as _sleep

        return bool(_sleep.boot_asleep(title))
    except Exception:  # noqa: BLE001
        return False


def _agent_live(title: str) -> Optional[bool]:
    """Whether ``title``'s agent tmux session exists now (None: can't tell)."""
    from backend.session import tmux as _tmux

    try:
        return bool(_srv()._live_session_name(_tmux.to_mindflock_tmux_name(title)))
    except Exception:  # noqa: BLE001
        return None


#: At most this many unread messages travel with a dormant session's move;
#: with more waiting it does not move (:func:`carry_refusal`).
CARRY_MAX_MESSAGES = 50
#: At most this many characters of queued prompts and unread messages,
#: together, travel in the copy's brief; with more it does not move. The
#: brief becomes one prompt typed into the copy's agent, held to
#: ``session_handoff.FIRST_PROMPT_MAX_BYTES`` in BYTES (the house cap on a
#: generated prompt): text under this count can still be over that, so the
#: carried text is measured in bytes too, and the whole first prompt before
#: anything is sent (:func:`first_prompt_refusal`).
CARRY_MAX_CHARS = 100_000


def carried_input(title: str) -> Dict[str, Any]:
    """What waits for a dormant ``title`` and so travels with its move:
    ``{"queue": [{id, text}], "mail": [{id, from, text}], "unread": n}`` —
    its queued prompts and its unread messages, oldest first, and how many
    messages are unread in all (more than ``mail`` holds when over
    :data:`CARRY_MAX_MESSAGES`). The copy's brief carries each one whole
    (:func:`carried_text`); a move refuses what it can't carry whole
    (:func:`carry_refusal`); once the move is done the carried ones are
    taken off here (:func:`_consume_carried`), so a reopened original never
    sends them twice. A queue or inbox that can't be read sets ``error``:
    the move then refuses (it can't tell what would be left behind). Never
    raises."""
    out: Dict[str, Any] = {"queue": [], "mail": [], "unread": 0}
    try:
        for it in _srv()._prompt_queue.list_queue(title) or []:
            text = str((it or {}).get("text") or "")
            if text.strip():
                out["queue"].append({"id": str(it.get("id") or ""), "text": text})
    except Exception as err:  # noqa: BLE001
        out["error"] = "its queue could not be read (%s)" % (err,)
    try:
        from backend.web.core import mailbox as _mailbox

        got = _mailbox.fetch(title, unread_only=True, limit=CARRY_MAX_MESSAGES)
        out["unread"] = int(got.get("unread") or 0)
        for m in got.get("messages") or []:
            out["mail"].append(
                {
                    "id": str(m.get("id") or ""),
                    "from": str(m.get("from") or ""),
                    "text": str(m.get("text") or ""),
                }
            )
    except Exception as err:  # noqa: BLE001
        out["error"] = "its inbox could not be read (%s)" % (err,)
    return out


def carry_refusal(carried: Optional[Dict[str, Any]], dorm: str) -> str:
    """Why what waits for a dormant session can't travel whole in the copy's
    brief ("" when it can): more unread messages than a move carries, or
    more text than one brief holds. Nothing a person or agent wrote may be
    cut or left behind by a move, so then it doesn't move. ``dorm``: its
    state now (:func:`dormant`): the text measured is the one that would
    travel for it (:func:`carried_text`)."""
    c = carried or {}
    if c.get("error"):
        return "MindFlock couldn't tell what waits for it: %s" % c["error"]
    mail = c.get("mail") or []
    unread = int(c.get("unread") or 0)
    if unread > len(mail):
        return "%d unread messages wait for it, more than a move carries (%d)" % (
            unread,
            CARRY_MAX_MESSAGES,
        )
    size = sum(len(str(q.get("text") or "")) for q in c.get("queue") or []) + sum(
        len(str(m.get("text") or "")) for m in mail
    )
    if size > CARRY_MAX_CHARS:
        return (
            "its queued prompts and unread messages come to %s characters, more "
            "than a move carries (%s)"
            % (format(size, ","), format(CARRY_MAX_CHARS, ","))
        )
    # The limit the copy's first prompt is held to is in BYTES (and control
    # characters are escaped): text under the character count can still be
    # over it. Measured here, in checks(); the whole first prompt around it
    # is measured before anything is sent (:func:`first_prompt_refusal`).
    from backend.web.core import session_handoff as _handoff_conv

    nbytes = _handoff_conv.prompt_bytes(carried_text(c, dorm))
    if nbytes > _handoff_conv.FIRST_PROMPT_MAX_BYTES:
        return (
            "its queued prompts and unread messages come to %s bytes, more than "
            "one prompt holds (%s)"
            % (format(nbytes, ","), format(_handoff_conv.FIRST_PROMPT_MAX_BYTES, ","))
        )
    return ""


def _refuse_carry(title: str, carried: Optional[Dict[str, Any]], dorm: str) -> None:
    why = carry_refusal(carried, dorm)
    if why and (carried or {}).get("error"):
        raise Refusal(
            409,
            "too_much_waiting",
            "%s can't move now: %s — try again in a moment" % (title, why),
            stays="couldn't read what waits for it",
        )
    if why:
        raise Refusal(
            409,
            "too_much_waiting",
            "%s can't move now: %s — wake it here so it reads them, or shorten "
            "its queue, then move it" % (title, why),
        )


# -- the copy's first prompt, whole ------------------------------------------ #
#: A conversation that could not travel puts its reason in the first
#: prompt's head ("Continued from a summary (<reason>)."), cut to this many
#: characters. It is known only once the conversation was sent, so the
#: measure before sending allows for its longest.
CONV_REASON_CHARS = 300
#: The bundle way's brief names files known only once the bundle exists and
#: the device unpacked it (what was left out as secrets, what lost its
#: executable bit): each list is ``send_session.name_list(names, 20)`` with
#: names cut to 120 characters, so at most this many characters
#: (20 names, 19 separators, " and N more"), each at most 4 UTF-8 bytes.
_NAME_LIST_CHARS = 20 * 120 + 19 * 2 + len(" and 1000000000 more")
#: The draft's stand-ins for those lists: one short name each, so the
#: sentences around them are counted exactly.
_BUNDLE_DRAFT = {"scope": "", "left_out": ["?"], "exec_stripped": ["?"]}


def first_prompt_headroom(bundle_way: bool) -> int:
    """Bytes the brief may still grow by after the measure made before
    anything is sent: the conversation's reason (:data:`CONV_REASON_CHARS`)
    and, the bundle way, the two file lists only the bundle and the device
    know. A bound, never a guess: the measure refuses what could be over."""
    room = 4 * CONV_REASON_CHARS + len(" ()")
    if bundle_way:
        room += 2 * 4 * _NAME_LIST_CHARS
    return room


def first_prompts(
    core: str,
    snap: Dict[str, Any],
    carried: Optional[Dict[str, Any]],
    dorm: str,
    here: str,
    there: str,
    kind: str,
    summary: str,
    reason: str = "",
) -> Tuple[str, str]:
    """The copy's two possible first prompts → ``(brief, continued)``: the
    brief (``core`` = ``send_session.build_brief``'s text, then what was
    restored, what waited for it, the conversation's summary) and the
    continued line that takes its place there when the conversation
    continues. Pure: the same pieces give the same text, so what is measured
    before anything is sent is what is sent."""
    from backend.web.core import session_handoff as _handoff_conv

    waited = carried_text(carried, dorm)
    brief = (
        _handoff_conv.summary_brief(
            None, core + _brief_tail(snap) + waited, here, reason, summary=False
        )
        + summary
    )
    continued = (
        _handoff_conv.continued_prompt(here, there, kind) + _secrets_note(snap) + waited
    )
    return brief, continued


def first_prompt_refusal(brief: str, continued: str, headroom: int = 0) -> str:
    """Why the copy's first prompt can't be sent ("" when it can): the
    brief, with ``headroom`` bytes for what is known only once sent
    (:func:`first_prompt_headroom`), or the continued line, over
    :data:`session_handoff.FIRST_PROMPT_MAX_BYTES`. The receiver refuses one
    over it rather than cut it (session_create.handoff_prompt_refusal)."""
    from backend.web.core import session_handoff as _handoff_conv

    limit = _handoff_conv.FIRST_PROMPT_MAX_BYTES
    n = _handoff_conv.prompt_bytes(brief) + max(int(headroom), 0)
    if n > limit:
        return (
            "its first prompt would be %s%s bytes, more than one prompt holds (%s)"
            % (
                "up to " if headroom > 0 else "",
                format(n, ","),
                format(limit, ","),
            )
        )
    return _handoff_conv.too_long(continued)


def _prompt_refusal(title: str, why: str) -> Refusal:
    return Refusal(
        409,
        "too_much_waiting",
        "%s can't move now: %s — wake it here so it reads what waits for it, "
        "or shorten its queue, then move it" % (title, why),
        first_prompt=True,
    )


#: A move refused because the copy's first prompt won't fit is remembered
#: for this long, or until what waits for the session changes: an automatic
#: move (offload, wake it there) does not pick it again meanwhile (checks
#: refuses it, stays says why). A move by hand always measures again; the
#: refusal sends nothing, so trying costs a snapshot, never an upload.
PROMPT_REFUSED_S = 3600.0
_PROMPT_REFUSED: Dict[str, Dict[str, Any]] = {}


def _waiting_key(carried: Optional[Dict[str, Any]], dorm: str) -> str:
    import hashlib

    text = carried_text(carried, dorm)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()


def _remember_prompt_refused(
    title: str, carried: Optional[Dict[str, Any]], dorm: str, message: str
) -> None:
    with _LOCK:
        _PROMPT_REFUSED[title] = {
            "at": time.time(),
            "key": _waiting_key(carried, dorm),
            "message": message,
        }


def prompt_refused(title: str, carried: Optional[Dict[str, Any]], dorm: str) -> str:
    """The remembered first-prompt refusal of ``title`` ("" when none, when
    it is older than :data:`PROMPT_REFUSED_S`, or when what waits for it is
    no longer what was measured)."""
    with _LOCK:
        rec = _PROMPT_REFUSED.get(title)
        if rec is None:
            return ""
        if time.time() - float(rec.get("at") or 0) > PROMPT_REFUSED_S or rec.get(
            "key"
        ) != _waiting_key(carried, dorm):
            _PROMPT_REFUSED.pop(title, None)
            return ""
        return str(rec.get("message") or "")


def carried_text(carried: Optional[Dict[str, Any]], dorm: str) -> str:
    """The brief's part for what waited for a dormant session ("" when
    nothing did): each queued prompt and message whole — a move refused
    what is too much to carry (:func:`carry_refusal`). Control characters
    are escaped, never dropped."""
    from backend.web.core.send_session import clean_text

    def whole(text: Any) -> str:
        raw = str(text or "")
        return clean_text(raw, 6 * len(raw))  # an escape is at most 6 chars

    if not carried or not (carried.get("queue") or carried.get("mail")):
        return ""
    lines = [
        "\n\nWhile you were %s on the other device, this arrived for you; it "
        "is yours to act on now:"
        % ("asleep" if dorm == DORMANT_ASLEEP else "waiting for memory")
    ]
    for q in carried.get("queue") or []:
        lines.append("- Queued prompt: %s" % whole(q.get("text")))
    for m in carried.get("mail") or []:
        lines.append(
            "- Message from %s: %s"
            % (m.get("from") or "MindFlock", whole(m.get("text")))
        )
    return "\n".join(lines)


def _consume_carried(title: str, carried: Optional[Dict[str, Any]]) -> None:
    """After the close here: what travelled in the brief is taken off the
    original (its queue survives a close, for Recently closed), and its
    launch-gate wait and sleep record end. A queue item is removed only
    while its text is still what the brief carried. Never raises."""
    sent = {
        q["id"]: q["text"] for q in (carried or {}).get("queue") or [] if q.get("id")
    }
    items: List[Dict[str, Any]] = []
    if sent:
        try:
            items = _srv()._prompt_queue.list_queue(title) or []
        except Exception:  # noqa: BLE001
            pass
    for it in items:
        iid = str((it or {}).get("id") or "")
        if iid in sent and str(it.get("text") or "") == sent[iid]:
            try:
                _srv()._prompt_queue.remove_item(title, iid)
            except Exception:  # noqa: BLE001
                pass
    ids = [m["id"] for m in (carried or {}).get("mail") or [] if m.get("id")]
    if ids:
        try:
            from backend.web.core import mailbox as _mailbox

            _mailbox.mark_read(title, ids)
        except Exception:  # noqa: BLE001
            pass
    try:
        from backend.web.core import launch_gate as _gate

        _gate.cancel(title)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import sleep as _sleep

        _sleep.drop(title)
    except Exception:  # noqa: BLE001
        pass


def _not_running(inst, title: str) -> str:
    """Why ``title``'s agent isn't running here and so it can't move ("" when
    it may): a paused session, one waiting its turn in its worker order, or
    one whose agent simply isn't there. An ASLEEP session and one WAITING
    FOR MEMORY (:func:`dormant`) may move: nothing of theirs needs a live
    process, and the copy there starts its agent (T-102)."""
    from backend.session import tmux as _tmux

    try:
        if inst.Paused():
            return "it is paused"
    except Exception:  # noqa: BLE001
        pass
    if dormant(title):
        return ""
    try:
        live = _srv()._live_session_name(_tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001
        return "MindFlock couldn't tell whether its agent runs"
    if not live:
        try:
            if _srv()._worker_order_driver.agent_deferred(inst):
                return "it is waiting its turn in its worker order"
        except Exception:  # noqa: BLE001
            pass
        return "its agent isn't running (not started yet)"
    return ""


def _fenced(inst, title: str) -> Optional[bool]:
    """Whether ``title`` has a fence of its own here: one written to red
    zones (``red_zones.session_fences`` — where the worker order's and a
    team run's fences land), one its worker order keeps for a folder not
    made yet, or a team run's (its plan fences it). None when that can't be
    read: the caller fails closed."""
    try:
        from backend.config import red_zones as _rz
        from backend.session.tmux import tmux as _tmux
        from backend.web.core import worker_order as _order

        wt = inst.GetWorktreePath() if inst.Started() else str(inst.Path or "")
        key = _rz._session_key(_tmux.to_mindflock_tmux_name(title))
        if key in (_rz.session_fences(wt) or {}):
            return True
        parent = str(getattr(inst, "Parent", "") or "")
        if parent:
            rec = _order.parent_rec(_order.load(), parent, None)
            if ((_order.worker_rec(rec, title) or {}).get("fence")) is not None:
                return True
        from backend.web.core import autopilot_driver as _ap

        if _ap._run_member(title):
            return True
        return False
    except Exception:  # noqa: BLE001 — can't tell: fail closed
        return None


def _live_row(title: str) -> Dict[str, Any]:
    """``title``'s row read NOW (the sessions snapshot lags): the agent's
    activity off its screen, its status, its queue."""
    srv = _srv()
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return {}
    row = dict(_row(title)) or {"title": title}
    from backend.web.core import agent_state as _agent_state

    act = _agent_state._agent_activity(inst, title)
    row["activity"] = act
    row["asking"] = act == "clarify"
    row["status"] = getattr(
        getattr(inst, "Status", None), "name", ""
    ).lower() or row.get("status", "")
    row["queue"] = {"pending": len(srv._prompt_queue.list_queue(title))}
    return row


def _draft_in_box(inst, title: str) -> Optional[bool]:
    """Whether ``title``'s prompt box holds text a person typed and did not
    send, read off its screen NOW (``BaseProvider.input_draft``). None when
    it can't be told — a CLI that can't read its box, no screen, an error:
    the caller fails closed."""
    try:
        from backend import providers
        from backend.web.core import draft as _draft

        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if not provider.reads_input_box():
            return None
        screen = _draft._capture(title)
        if not screen:
            return None
        got = provider.input_draft(screen)
        return None if got is None else bool(got)
    except Exception:  # noqa: BLE001
        return None


def _unread(title: str) -> int:
    try:
        from backend.web.core import mailbox as _mailbox

        return int(_mailbox.unread_count(title))
    except Exception:  # noqa: BLE001
        return 0


def _still_quiet(
    title: str,
    wt: str,
    snap: Dict[str, Any],
    head: str,
    unchecked_ok: bool = False,
    carried: Optional[Dict[str, Any]] = None,
) -> str:
    """Right before the close: "" when nothing reached the session during
    the move (still at a turn boundary, nothing queued, no unread message,
    no unsent text in its box, the same work), else why it stays here. A box
    that can't be read keeps it here unless the person said move anyway.

    ``carried`` (:func:`carried_input`): the session was dormant when the
    move began. Then its agent must still not run here, and only what was
    queued or unread THEN may be waiting (it travels in the brief); anything
    newer keeps it here."""
    if carried is not None:
        return _still_dormant(title, wt, snap, head, carried)
    why = turn_boundary(_live_row(title))
    if why:
        return "%s is no longer at a turn boundary (%s)" % (title, why)
    try:
        if _srv()._prompt_queue.list_queue(title):
            return "%s got a queued prompt during the move" % title
    except Exception:  # noqa: BLE001
        pass
    if _unread(title):
        return "%s got a message during the move" % title
    inst = _srv().ENGINE.instances.get(title)
    if inst is not None:
        draft = _draft_in_box(inst, title)
        if draft:
            return "%s has unsent text in its prompt box" % title
        if draft is None and not unchecked_ok:
            return "%s's prompt box could not be read" % title
    if tree_of(wt) != snap["full_tree"]:
        return "%s changed while it was being moved" % title
    if _out(wt, "rev-parse", "HEAD") != head:
        return "%s committed while it was being moved" % title
    return ""


def _still_dormant(
    title: str, wt: str, snap: Dict[str, Any], head: str, carried: Dict[str, Any]
) -> str:
    live = _agent_live(title)
    if live is None:
        return "MindFlock couldn't tell whether %s's agent started here" % title
    if live:
        return "%s's agent started here during the move" % title
    now = carried_input(title)
    if now.get("error"):
        return "MindFlock couldn't read what waits for %s: %s" % (title, now["error"])
    had_q = {q["id"] for q in carried.get("queue") or []}
    had_m = {m["id"] for m in carried.get("mail") or []}
    if any(q["id"] not in had_q for q in now["queue"]):
        return "%s got a queued prompt during the move" % title
    # The brief carries the text read at the start: one edited since then
    # would be removed here in a form the copy never got.
    was = {q["id"]: q["text"] for q in carried.get("queue") or []}
    if any(q["text"] != was[q["id"]] for q in now["queue"]):
        return "%s's queued prompt was edited during the move" % title
    if any(m["id"] not in had_m for m in now["mail"]) or now["unread"] > len(had_m):
        return "%s got a message during the move" % title
    if tree_of(wt) != snap["full_tree"]:
        return "%s changed while it was being moved" % title
    if _out(wt, "rev-parse", "HEAD") != head:
        return "%s committed while it was being moved" % title
    return ""


def _refuse_target(inst, title: str, dev: dict, run) -> None:
    """An automatic move goes only to a device that passes the target rules
    (placement.auto_target_refusal: Can take sessions on, memory ok, room,
    not on battery, the agent's pool has room) and is connected. Step 3
    already asked placement (``automatic_move``); this is the same check
    again, at the move itself, so no automatic path can skip it."""
    from backend.web.core import placement as _placement

    key = str(dev.get("key") or "")
    label = str(dev.get("host") or key)
    why = ""
    try:
        cands = _placement.candidates()
        c = next(
            (c for c in cands if not c.get("here") and c.get("device") == key), None
        )
        if c is None:
            why = "has sent no capability report"
        elif not c.get("linked", True):
            why = "is not one of your linked computers"
        elif c.get("stale"):
            why = "is offline or not answering"
        else:
            task = {
                "program": str(getattr(inst, "Program", "") or ""),
                "automatic": True,
            }
            why = _placement.auto_target_refusal(task, c)
    except Exception as err:  # noqa: BLE001 — can't tell: fail closed
        why = "couldn't be checked (%s)" % (err,)
    if why:
        raise Refusal(
            409,
            "target_refused",
            "%s doesn't move to %s by itself: %s %s" % (title, label, label, why),
            device=key,
            label=label,
            why=why,
        )


def moves() -> List[Dict[str, Any]]:
    from backend.web.core import placement_moves as _moves_store

    _moves_store.ensure_loaded()
    with _LOCK:
        live = [dict(m) for m in _MOVES.values()]
        done = [dict(m) for m in _DONE.values() if m.get("title") not in _MOVES]
    return sorted(live + done, key=lambda m: -float(m.get("started") or 0))[:50]


def finished_moves() -> List[Dict[str, Any]]:
    """Every finished move this computer keeps (copies)."""
    from backend.web.core import placement_moves as _moves_store

    _moves_store.ensure_loaded()
    with _LOCK:
        return [dict(m) for m in _DONE.values()]


def note_move(mid: str, **fields: Any) -> bool:
    """Write ``fields`` onto the finished move ``mid`` (kept across a
    restart) → whether it is here. core.come_home: what a return is about
    to try, and where the session's folder stands after it."""
    from backend.web.core import placement_moves as _moves_store

    if not mid:
        return False
    _moves_store.ensure_loaded()
    with _LOCK:
        m = _DONE.get(mid)
        if m is None:
            return False
        m.update(fields)
        _moves_store.save(done=_DONE)
    return True


def _live_in(folder: str) -> str:
    """The title of a live session here that works in ``folder``, else ""."""
    try:
        want = os.path.realpath(folder)
        for t, inst in list(_srv().ENGINE.instances.items()):
            try:
                wt = inst.GetWorktreePath() or getattr(inst, "Path", "") or ""
            except Exception:  # noqa: BLE001
                wt = getattr(inst, "Path", "") or ""
            if wt and os.path.realpath(wt) == want:
                return str(t)
    except Exception:  # noqa: BLE001
        pass
    return ""


def still_away(title: str, folder: str = "") -> Optional[Dict[str, Any]]:
    """The finished move that took the closed session ``title`` (closed here
    at ``folder``) to another computer, while that computer still lists it
    → the move, else None. What keeps Reopen from starting a second copy
    of a session that lives on there: one live copy, always. None when it
    can't be told (that computer is not answering, or no longer has it):
    then the folder here is the only copy left, and Reopen is the way out."""
    from backend.web.core import placement_moves as _moves_store
    from backend.web.core import remote as _remote

    _moves_store.ensure_loaded()
    want = os.path.realpath(folder) if folder else ""
    best: Optional[Dict[str, Any]] = None
    with _LOCK:
        done = [dict(m) for m in _DONE.values() if m.get("state") == "done"]
    for m in done:
        left = str(m.get("left_folder") or "")
        if want and left:
            # Also a folder a return of it made here (core.come_home) whose
            # copy closed before the move finished: but for the folder it
            # came home into, where it lives on.
            home_at = str((m.get("came_home") or {}).get("folder") or "")
            made = {
                os.path.realpath(str(f)) for f in _home_folders(m) if f and f != home_at
            }
            if os.path.realpath(left) != want and want not in made:
                continue
        elif m.get("title") != title:
            continue
        if best is None or float(m.get("finished") or 0) > float(
            best.get("finished") or 0
        ):
            best = m
    if best is None:
        return None
    home = best.get("came_home")
    if isinstance(home, dict):
        # It came back to this computer into a new folder (core.come_home):
        # it lives on there, as the session that came back. A Reopen of the
        # closed one, in the folder it left from, would be a second agent
        # for one session, running or not. Unless that folder is gone with
        # nothing kept of it (the old one is then the only copy left), or
        # the session moved on from it again (then wherever it went says).
        at = str(home.get("folder") or "")
        if at and want and os.path.realpath(at) == want:
            return None  # it came home into this very folder (an older record)
        again = left_from(at) if at else None
        if again is not None and again.get("id") != best.get("id"):
            return still_away(str(home.get("title") or title), at)
        if not at or not (os.path.isdir(at) or _tidied_here(best, at)):
            return None
        me = _remote.self_identity()
        return dict(
            best,
            device="",
            remote_title="",
            here_as=_live_in(str(home.get("folder") or ""))
            or str(home.get("title") or ""),
            here_folder=str(home.get("folder") or ""),
            here_live=bool(_live_in(str(home.get("folder") or ""))),
            where=str(me.get("host") or me.get("key") or "this computer"),
        )
    # A return of it that stopped before the move finished, whose copy runs
    # here all the same (resumed by the person): it lives on there.
    for at in _home_folders(best):
        who = _live_in(at) if at and os.path.realpath(at) != want else ""
        if who:
            me = _remote.self_identity()
            return dict(
                best,
                device="",
                remote_title="",
                here_as=who,
                here_folder=at,
                here_live=True,
                where=str(me.get("host") or me.get("key") or "this computer"),
            )
    dev = _remote._DEVICES.get(str(best.get("device") or "")) or {}
    if not dev.get("reachable") or not dev.get("instances_ok"):
        return None
    there = {str((i or {}).get("title") or "") for i in dev.get("instances") or []}
    if str(best.get("remote_title") or "") not in there:
        return None
    return dict(best, where=str(dev.get("host") or best.get("device") or ""))


def _home_folders(m: Dict[str, Any]) -> List[str]:
    """Every folder a return of move ``m`` made here (core.come_home)."""
    tries = [t for t in m.get("home_tries") or [] if isinstance(t, dict)]
    return [str(t.get("folder") or "") for t in tries if t.get("folder")] + [
        str(f) for f in m.get("home_folders") or [] if f
    ]


def _tidied_here(m: Dict[str, Any], folder: str) -> bool:
    """``folder`` was tidied away with its work kept (finished_tidy's pin)."""
    try:
        from backend.web.core import finished_tidy as _ft

        from backend.web.core import worktree_gc as _gc

        repo = str(m.get("left_repo") or "") or _gc.main_repo_of(
            str(m.get("left_folder") or "")
        )
        return _ft._pinned(repo, folder)
    except Exception:  # noqa: BLE001
        return False


def left_from(folder: str) -> Optional[Dict[str, Any]]:
    """The newest finished move that left the folder ``folder`` here (its
    ``left_folder``, with the tree it had as it went: ``left_tree``) → the
    move, else None, also when it came back since into a new folder of its
    own (core.come_home: the folder it left was never touched). Whether the
    session still lives on elsewhere is :func:`still_away`'s to say."""
    from backend.web.core import placement_moves as _moves_store

    if not folder:
        return None
    _moves_store.ensure_loaded()
    want = os.path.realpath(folder)
    best: Optional[Dict[str, Any]] = None
    with _LOCK:
        done = [dict(m) for m in _DONE.values() if m.get("state") == "done"]
    for m in done:
        left = str(m.get("left_folder") or "")
        if not left or os.path.realpath(left) != want:
            continue
        if best is None or float(m.get("finished") or 0) > float(
            best.get("finished") or 0
        ):
            best = m
    return best


def came_home_from(folder: str) -> Optional[Dict[str, Any]]:
    """The newest finished move that left the folder ``folder`` here and
    whose session came back into another, new folder (core.come_home) →
    the move (``came_home``: ``folder``, the new one; ``branch``), else None.
    What lets the tidy and Disk cleanup keep the folder left behind while it
    holds something nowhere else (finished_tidy.unseen_work). Read-only;
    never raises."""
    try:
        from backend.web.core import placement_moves as _moves_store

        if not folder:
            return None
        _moves_store.ensure_loaded()
        want = os.path.realpath(folder)
        best: Optional[Dict[str, Any]] = None
        with _LOCK:
            done = [dict(m) for m in _DONE.values() if m.get("state") == "done"]
        for m in done:
            left = str(m.get("left_folder") or "")
            if not left or os.path.realpath(left) != want:
                continue
            if best is None or float(m.get("finished") or 0) > float(
                best.get("finished") or 0
            ):
                best = m
        home = (best or {}).get("came_home")
        if not isinstance(home, dict) or not home.get("folder"):
            return None
        if os.path.realpath(str(home["folder"])) == want:
            return None
        return best
    except Exception:  # noqa: BLE001
        return None


def still_away_words(m: Dict[str, Any]) -> str:
    """Why a moved session is not reopened here, and what to do instead."""
    if m.get("here_folder") or m.get("here_as"):
        return "%s came back to this computer as %s, in a new folder, %s: %s" % (
            m.get("title") or "it",
            m.get("here_as") or "another session",
            m.get("here_folder") or "?",
            (
                "open that one"
                if m.get("here_live")
                else "reopen that one from Recently closed"
            ),
        )
    return (
        "%s moved to %s and runs there now: open it there, or Bring it back "
        "to work on it here" % (m.get("title") or "it", m.get("where") or "")
    )


def move_by_id(mid: str) -> Optional[Dict[str, Any]]:
    from backend.web.core import placement_moves as _moves_store

    _moves_store.ensure_loaded()
    with _LOCK:
        m = _DONE.get(mid)
        if m:
            return dict(m)
        for m in _MOVES.values():
            if m.get("id") == mid:
                return dict(m)
    return None


def measure(wt: str, classify: Optional[Callable[[str], Optional[str]]] = None) -> int:
    """The bytes a move of ``wt`` would carry, from sizes on disk — no
    hashing, no patch built: every changed tracked file and every untracked
    one (not ignored), secrets excluded. An upper bound of the patch."""
    names = set(_names(wt, "diff", "--name-only", "-z", "--no-renames", "HEAD"))
    names |= set(_names(wt, "ls-files", "-z", "--others", "--exclude-standard"))
    total = 0
    for rel in names:
        if classify is not None and classify(rel):
            continue
        try:
            st = os.lstat(os.path.join(wt, rel))
        except OSError:
            continue
        if __import__("stat").S_ISREG(st.st_mode):
            total += st.st_size
    return total


def _too_big(title: str, size: int) -> Refusal:
    from backend.web.core import send_files as _send_files

    return Refusal(
        413,
        "too_big",
        "%s's uncommitted work is %s, more than a move carries (%s) — "
        "commit it, or add the big files to .gitignore, and move again"
        % (title, _send_files.human(size), _send_files.human(max_patch_bytes())),
    )


async def _release_there(dev: dict, mid: str) -> str:
    """Tell the device the source is closed: its copy may start. A few
    tries. → "" or the warning for the person."""
    from backend.web.core import remote as _remote

    path = "/api/placement/handoff/%s/release" % urllib.parse.quote(mid, safe="")
    for delay in RELEASE_TRIES:
        if delay:
            await asyncio.sleep(delay)
        st, rel = await _remote.post_json(dev, path, {}, 30.0)
        if st == 200 and isinstance(rel, dict) and rel.get("ok"):
            return ""
    return (
        "%s did not confirm it started the copy: its brief waits there, parked "
        "in its queue — it does NOT start by itself; resume that queue on %s "
        "(the original here is closed)" % (dev["key"], dev["key"])
    )


async def move(
    title: str,
    device: str,
    *,
    auto: bool = False,
    reason: str = "",
    note: str = "",
    run=None,
    last_reply: Callable[[], str] = lambda: "",
    unchecked_ok: bool = False,
) -> Dict[str, Any]:
    """Run the whole protocol (see the module docstring) → the finished move
    ``{id, title, device, state: "done"|"rolled_back"|"refused", ...}``.
    Raises nothing but a cancellation (whose move is resolved by
    :func:`_resolve_one`): a refusal is ``state: "refused"`` with ``code``.

    A first prompt too long for the copy is refused after the snapshot,
    BEFORE anything is sent (nothing there to undo, nothing taken off
    here). Refused later (the exact re-measure, or the device's own 413),
    the move is ``rolled_back`` and the device is asked to drop what it was
    sent for it (:func:`_rollback_remote` with ``transfers``); either way
    the refusal is remembered (:func:`prompt_refused`)."""
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote
    from backend.web.core import send_files as _send_files
    from backend.web.core import send_session as _send
    from backend.web.core import session_handoff as _handoff_conv

    run = run or asyncio.to_thread
    mid = uuid.uuid4().hex[:12]
    base = {
        "id": mid,
        "title": title,
        "device": device,
        "auto": bool(auto),
        "reason": reason,
        "started": time.time(),
    }
    remember_loop()
    try:
        inst, _row_now = checks(title, auto=auto, unchecked_ok=unchecked_ok)
        dev = _send.resolve_device(device)
        if auto:
            await _refuse_bundle_only(inst, title, dev, run)
            await run(_refuse_target, inst, title, dev, run)
        # Asleep or waiting for memory (T-102): moves without its agent, and
        # what waits for it travels in the brief.
        dorm = dormant(title)
        carried = await run(carried_input, title) if dorm else None
        if dorm:
            _refuse_carry(title, carried, dorm)
        # The last look, with no await between it and the hold below: a
        # switch that started during the checks keeps the session here.
        _refuse_switching(title)
    except Refusal as r:
        # With what couldn't be checked (``unchecked``, ``ask``): a move back
        # asked over the device link carries the question to that device.
        extra = {k: v for k, v in (r.extra or {}).items() if k in ("unchecked", "ask")}
        res = dict(base, state="refused", code=r.code, error=r.message, **extra)
        _log.record("move.refused", title, device, r.message, auto=auto, id=mid)
        return res
    with _LOCK:
        _MOVES[title] = dict(base, state="running", steps=[])
        _persist()
    # From here to the end, input waits (core.input_hold): nothing is typed
    # into it, what is sent waits in its queue or inbox.
    _input_hold.hold(title, "being moved to %s" % (dev.get("host") or dev["key"]))
    res: Optional[Dict[str, Any]] = None
    made_there = ""
    closed_here = ""
    brief = ""
    # The inbox transfers this move sent there (patch, bundle, conversation):
    # a move stopped before a copy was made asks the device to drop them.
    sent_there: List[str] = []
    try:
        _set(
            title,
            step=(
                "checked: %s, moves without its agent" % dorm
                if dorm
                else "checked: at a turn boundary"
            ),
        )
        _log.record(
            "move.started",
            title,
            dev["key"],
            reason or "moved by hand",
            auto=auto,
            id=mid,
        )
        facts = await run(lambda: _send.local_facts(inst, title, allow_dirty=True))
        wt = facts["wt"]
        top = await run(_send._out, wt, "rev-parse", "--show-toplevel")
        # The repository the folder belongs to: what lets it come home into
        # a new worktree if the folder is tidied away meanwhile (come_home).
        common = await run(
            _send._out, wt, "rev-parse", "--path-format=absolute", "--git-common-dir"
        )
        extra = await run(_send_files.baseline_paths, top or wt)

        def classify(rel: str) -> Optional[str]:
            return _send_files.classify(rel, extra)

        # Too big? Measured from sizes on disk BEFORE anything is hashed or
        # built in memory.
        size = await run(measure, wt, classify)
        if size > max_patch_bytes():
            raise _too_big(title, size)
        snap = await run(snapshot, wt, classify)
        if len(snap["patch"]) > max_patch_bytes():  # binary diffs can grow
            raise _too_big(title, len(snap["patch"]))
        # The copy's first prompt, measured whole BEFORE anything is sent:
        # every piece of it is read now (its reply, its work, the
        # conversation's summary), and what only sending can tell (the
        # bundle's file lists, why a conversation didn't travel) gets its
        # longest as headroom. Too long = refused here, nothing sent.
        found = await _find_checkout(dev, facts)
        work = await run(_send.work_summary, facts)
        try:
            reply = await run(last_reply)
        except Exception:  # noqa: BLE001 — the brief says "(no reply recorded)"
            reply = ""
        here = str(
            _remote.self_identity().get("host")
            or _remote.self_identity().get("key")
            or "the other computer"
        )
        there = str(dev.get("host") or dev["key"])
        kind = _remote.move_kind(reason, auto)
        summary = await run(_handoff_conv.summary_part, inst, here)
        core = await _send._brief(
            inst,
            title,
            facts,
            work,
            note,
            lambda: reply,
            run,
            bundle=None if found[0] else dict(_BUNDLE_DRAFT),
        )
        draft, continued = first_prompts(
            core, snap, carried, dorm, here, there, kind, summary
        )
        why = first_prompt_refusal(
            draft, continued, first_prompt_headroom(not found[0])
        )
        if why:
            raise _prompt_refusal(title, why)
        _set(
            title,
            step="snapshot: %d uncommitted file%s%s"
            % (
                len(snap["changed"]),
                "" if len(snap["changed"]) == 1 else "s",
                (
                    (", %d left here as secrets" % len(snap["left_out"]))
                    if snap["left_out"]
                    else ""
                ),
            ),
        )
        # 4. the patch, first: a device that can't take a small file can't
        # take the session.
        transfer_id = ""
        if snap["patch"]:
            tmp = tempfile.mkdtemp(prefix="mf-handoff-")
            try:
                ppath = os.path.join(tmp, PATCH_NAME)
                with open(ppath, "wb") as f:
                    f.write(snap["patch"])
                sha, size = await run(_send_files._sha256, ppath)
                wire = [
                    {"path": PATCH_NAME, "size": size, "sha256": sha, "exec": False}
                ]
                manifest = {
                    "v": 1,
                    "kind": "files",
                    "from_device": str(_remote.self_identity().get("key") or ""),
                    "from_session": title,
                    "note": "uncommitted work of %s, moving here" % title,
                    "to_session": "",
                    "files": wire,
                    "total_size": size,
                    "total_sha256": _send_files.total_sha256(wire),
                }
                landed = await _send_files.transfer(dev, manifest, [ppath])
                transfer_id = str(landed.get("id") or "")
                if transfer_id:
                    sent_there.append(transfer_id)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            _set(title, step="patch sent (%s)" % _send_files.human(len(snap["patch"])))
        # 3 + 5. the branch, and the session started on it.
        via, body = await _ship_branch(
            inst, title, dev, dict(facts, left_out=snap["left_out"]), run, found
        )
        if body.get("_transfer"):
            sent_there.append(str(body.pop("_transfer")))
        _set(title, step="branch sent as %s" % via)
        # T-103: the conversation itself, when it can travel (else the copy
        # continues from a summary; core.session_handoff).
        conv = await _handoff_conv.send_conversation(dev, inst, title, run)
        conv_sent = str((conv.get("handoff") or {}).get("transfer") or "")
        if conv_sent:
            sent_there.append(conv_sent)
        _set(
            title,
            step=(
                "conversation sent"
                if conv["ok"]
                else "conversation stays here: %s" % conv["reason"]
            ),
        )
        # The same pieces as the measure above, now with what sending told
        # (the bundle's lists, the conversation's reason).
        core = await _send._brief(
            inst,
            title,
            facts,
            work,
            note,
            lambda: reply,
            run,
            bundle=body.pop("_bundle", None),
        )
        brief, continued = first_prompts(
            core,
            snap,
            carried,
            dorm,
            here,
            there,
            kind,
            summary,
            "" if conv["ok"] else str(conv["reason"] or "")[:CONV_REASON_CHARS],
        )
        handoff = {
            "id": mid,
            "transfer": transfer_id,
            "file": PATCH_NAME,
            "tree": snap["tree"],
        }
        if conv["ok"]:
            handoff["conversation"] = dict(conv["handoff"], prompt=continued)
        elif conv.get("handoff"):
            handoff["conversation"] = conv["handoff"]  # landed damaged: dropped there
        # Again, exactly, against the receiver's limit: the measure before
        # sending allowed for the parts known only now, so this refuses only
        # if that bound was wrong — and then what was sent is dropped there
        # (the rollback below).
        why = first_prompt_refusal(brief, continued if conv["ok"] else "")
        if why:
            raise _prompt_refusal(title, why)
        body.update(
            prompt=brief,
            handoff=handoff,
            spawned=bool(getattr(inst, "Spawned", False)),
            placed_by={
                "from": str(_remote.self_identity().get("key") or ""),
                "reason": reason or "moved by hand",
                "auto": bool(auto),
                "kind": _remote.move_kind(reason, auto),
            },
            # The copy there is the same session (remote.carried_identity).
            lineage_id=str(getattr(inst, "LineageId", "") or ""),
        )
        program = str(getattr(inst, "Program", "") or "")
        if program:
            body["program"] = program
        # Written down BEFORE asking: a restart from here on aborts the copy
        # there by this move's id, whether or not its name came back.
        _set(title, step="starting it there", creating=True)
        name, resp = await _send._create(dev, title, body, "Nothing here was closed")
        made_there = name
        _set(title, step="started there as %s" % name, remote_title=name)
        if isinstance(resp, dict) and (resp.get("queued") or resp.get("position")):
            # A handoff is never queued there (session_create); a device
            # that does anyway did not start it — rolled back below.
            raise Refusal(
                409,
                "queued",
                "%s queued the session instead of starting it (%s)"
                % (dev["key"], resp.get("status") or resp.get("reason") or "busy"),
            )
        from backend.web.core import remote_origin as _remote_origin

        await run(_remote_origin.note_placed_out, dev["key"], name)
        # 6. proof.
        if conv["ok"]:
            # What the move shows while the target waits for its agent's
            # sign that the conversation really resumed (status_of).
            _set(title, step="started there as %s; %s" % (name, _handoff_conv.WAITING))
        got = await _wait_verified(dev, mid)
        if got.get("state") != "ok":
            raise Refusal(
                502,
                "verify_failed",
                "%s could not restore the work: %s"
                % (dev["key"], got.get("error") or "unknown"),
            )
        # The proof is the tree WE sent, not what the device says it wanted.
        if str(got.get("tree") or "") != snap["tree"]:
            raise Refusal(
                502,
                "verify_failed",
                "%s's work differs from what was sent (%s ≠ %s)"
                % (dev["key"], str(got.get("tree") or "")[:10], snap["tree"][:10]),
            )
        _set(title, step="verified there: tree %s" % str(got.get("tree") or "")[:10])
        continued = conv["ok"] and got.get("conversation") == "continued"
        conversation = {
            "conversation": "continued" if continued else "summary",
            "conversation_label": (
                _handoff_conv.CONTINUED if continued else _handoff_conv.FROM_SUMMARY
            ),
        }
        if not continued:
            conversation["conversation_reason"] = (
                conv["reason"]
                or str(got.get("conversation_reason") or "")
                or "the other computer could not continue it"
            )[:300]
        # 7. nothing reached it meanwhile? Read live, right before the close
        # (after a settle, when set: input already on its way lands first).
        settle = _settle_s()
        if settle:
            await asyncio.sleep(settle)
        while True:
            why = await run(
                _still_quiet,
                title,
                wt,
                snap,
                facts["head"],
                unchecked_ok and not auto,
                carried,
            )
            if not why and conv["ok"]:
                # The conversation that went is still the whole of it.
                why = await run(_handoff_conv.conversation_changed, conv["sent"])
            if why:
                raise Refusal(409, "changed", why + " — it stays here")
            asked = time.monotonic()
            gone = await _still_wanted_there(dev, mid)
            if gone:
                by_person = gone.endswith("cancelled the move")
                code = "cancelled_there" if by_person else "not_confirmed"
                raise Refusal(409, code, gone + " — it stays here")
            if time.monotonic() - asked < 6.0:
                break
            # It was restarting: look here once more, so nothing that came
            # meanwhile is left behind.
        # The intent, written before the close: a restart that finds it and
        # no session here knows the copy there is the one that lives.
        _set(title, closing=True)
        closed = await _srv()._end_session_response(title, wipe=False)
        if getattr(closed, "status_code", 500) != 200:
            _set(title, closing=False)
            raise Refusal(
                409,
                "close_failed",
                "%s could not be closed here (HTTP %s) — the copy there is closed "
                "again so only one agent works on the branch"
                % (title, getattr(closed, "status_code", "?")),
            )
        # The move is done from here on: the session lives THERE now, and no
        # later failure may roll it back (that would leave it nowhere).
        closed_here, made_there = made_there, ""
        _set(title, closed_here=closed_here)
        # A close answers at its commit and stops tmux on the teardown pool:
        # wait (bounded, copy_stopped) for this copy's agent to really stop,
        # so that "done" means one copy, there. The teardown first reads the
        # pane's process trees, so the stop could come after the answer had
        # reached the other computer (move_pair's gone-home saw both running).
        await run(copy_stopped, title)
        try:  # its "Ready to review" went with it
            from backend.web.addons.todo import review as _review

            await run(_review.on_moved, title, there)
        except Exception:  # noqa: BLE001 — a card never stops a finished move
            pass
        if dorm:
            await run(_consume_carried, title, carried)
        # Only now may the agent there start on its brief.
        release_warning = await _release_there(dev, mid)
        try:
            await _remote.refresh_instances(dev["key"])
        except Exception:  # noqa: BLE001
            pass
        res = dict(
            base,
            state="done",
            remote_title=name,
            namespaced=_remote.join_title(dev["key"], name),
            **({"warning": release_warning} if release_warning else {}),
            via=via,
            changed=snap["changed"],
            left_out=snap["left_out"],
            tree=snap["tree"],
            # What this side keeps of it: the folder it left (closed, not
            # wiped) and that folder's tree as it went, all of it now on the
            # other computer. The finished-session cleanup may take a folder
            # still at this tree (its work is there); one changed since is
            # someone's.
            left_folder=wt,
            left_tree=snap["full_tree"],
            # Where its branch was and which repository it is in: a return
            # by bundle lands back on that branch only if it is still there
            # (core.come_home).
            left_head=facts["head"],
            left_branch=facts["branch"],
            left_repo=common,
            finished=time.time(),
            **conversation,
        )
        _log.record(
            "move.done",
            title,
            dev["key"],
            (reason or "moved by hand")
            + " — now %s there; %s" % (name, conversation["conversation_label"]),
            auto=auto,
            id=mid,
            via=via,
            left_out=snap["left_out"],
            conversation=conversation["conversation"],
        )
        try:
            from backend.web.core import events as _events

            _events.BUS.emit(
                "placement.moved",
                session=title,
                data={
                    "id": mid,
                    "title": title,
                    "device": dev["key"],
                    "label": str(dev.get("host") or dev["key"]),
                    "remote_title": name,
                    "auto": bool(auto),
                    "reason": reason,
                    "left_out": snap["left_out"],
                },
            )
        except Exception:  # noqa: BLE001
            pass
    except Exception as err:  # noqa: BLE001 — every failure rolls back
        msg = getattr(err, "message", "") or str(err) or type(err).__name__
        code = getattr(err, "code", "failed")
        if closed_here:
            # Closed here already: it lives THERE now. Never roll that back
            # (it would leave the session nowhere); say done, and what failed.
            res = dict(
                base,
                state="done",
                remote_title=closed_here,
                warning=msg,
                finished=time.time(),
            )
        else:
            extra = getattr(err, "extra", None) or {}
            prompt_said = ""
            if extra.get("first_prompt"):
                prompt_said = msg
            elif code == "device_refused" and extra.get("device_status") == 413:
                # The device's own limit refused the first prompt.
                prompt_said = _prompt_refusal(
                    title,
                    "%s refused its first prompt (%s)"
                    % (dev["key"], extra.get("device_error") or "too long"),
                ).message
            if prompt_said:
                # Remembered, so an automatic mover does not pick it again
                # while what waits for it is unchanged (checks, stays).
                _remember_prompt_refused(title, carried, dorm, prompt_said)
            creating = bool(_MOVES.get(title, {}).get("creating"))
            if extra.get("first_prompt") and not (made_there or creating or sent_there):
                # Measured too long before anything was sent: a refusal,
                # with nothing to undo there or here.
                res = dict(base, state="refused", code=code, error=msg)
                _log.record("move.refused", title, dev["key"], msg, auto=auto, id=mid)
            else:
                hand = ""
                if made_there or creating or sent_there:
                    # The copy there, or (none made) what was sent for it.
                    try:
                        hand = await _rollback_remote(
                            dev,
                            made_there,
                            hid=mid,
                            keep_into=title,
                            transfers=list(sent_there),
                        )
                    except Exception:  # noqa: BLE001
                        hand = "close %s on %s by hand" % (
                            made_there or "the copy",
                            dev["key"],
                        )
                res = dict(
                    base,
                    state="rolled_back",
                    code=code,
                    error=msg,
                    remote_title=made_there,
                    cleanup=hand,
                    finished=time.time(),
                )
                _log.record(
                    "move.rolled_back",
                    title,
                    dev["key"],
                    "%s — %s stays here, nothing lost%s"
                    % (msg, title, ("; " + hand) if hand else ""),
                    auto=auto,
                    id=mid,
                )
    except BaseException:
        # Cancelled (a shutdown, a dropped task): left for _resolve_one, now
        # in this process and, written down, after a restart.
        with _LOCK:
            rec = dict(_MOVES.get(title) or base)
            _load_pending()[title] = rec
        _spawn_resolve(rec)
        raise
    finally:
        _input_hold.release(title)
        from backend.web.core import placement_moves as _moves_store

        _moves_store.ensure_loaded()
        with _LOCK:
            _MOVES.pop(title, None)
            _persist()
            if res is not None:
                _remember_done(res)
    return res


def _secrets_note(snap: Dict[str, Any]) -> str:
    """The continued line's word on the files left behind as secrets."""
    from backend.web.core.send_session import name_list

    if not snap["left_out"]:
        return ""
    return (
        " Left on the other device because they look like secrets: %s — ask "
        "your user if you need them." % name_list(snap["left_out"], 10)
    )


def _brief_tail(snap: Dict[str, Any]) -> str:
    from backend.web.core.send_session import name_list

    parts = []
    if snap["changed"]:
        parts.append(
            "\n\nUncommitted work came across too and is restored in this "
            "worktree, uncommitted as it was: %s." % name_list(snap["changed"], 15)
        )
    if snap["left_out"]:
        parts.append(
            " Left on the other device because they look like secrets: %s — "
            "ask your user if you need them." % name_list(snap["left_out"], 10)
        )
    parts.append(
        "\nYour previous conversation did not move (it stays with the other "
        "device's agent); this brief is what you have."
    )
    return "".join(parts)


async def _find_checkout(dev: dict, facts: dict) -> Tuple[str, str]:
    """``(path there, its remote's name)`` when ``dev`` has a checkout of the
    session's repository (the branch travels the git way), else ``("", "")``
    (the bundle way). Only asks: nothing is sent."""
    from backend.web.core import send_session as _send

    if not facts.get("url"):
        return "", ""
    try:
        path, there_remote, _matched = await _send.find_repo(dev, facts)
    except Refusal as r:
        if r.code != "repo_missing":
            raise
        return "", ""
    return (str(path), str(there_remote)) if path else ("", "")


async def _ship_branch(
    inst, title: str, dev: dict, facts: dict, run, found: Tuple[str, str]
) -> Tuple[str, Dict[str, Any]]:
    """Push (``found``: the device's checkout, :func:`_find_checkout`) or
    bundle → ``(via, create body)``; the bundle's inbox transfer is
    ``body["_transfer"]``. ``facts["left_out"]``: the secrets held back."""
    from backend.web.core import send_files as _send_files
    from backend.web.core import send_session as _send
    from backend.web.core import session_bundle as _bundle
    from backend.web.core import remote as _remote

    path, there_remote = found
    if path:
        await run(_send.push, facts)
        return "git", {
            "repo_path": path,
            "base_ref": "%s/%s" % (there_remote, facts["branch"]),
            "continue_branch": facts["branch"],
        }
    # The bundle way.
    top = await run(_send._out, facts["wt"], "rev-parse", "--show-toplevel")
    extra = await run(_send_files.baseline_paths, top or facts["wt"])
    tmp = tempfile.mkdtemp(prefix="mf-handoff-b-")
    try:
        exp = await run(
            lambda: _bundle.export(
                facts["wt"],
                facts["branch"],
                _send._fork_point(facts),
                tmp,
                paths=None,
                classify=lambda rel: _send_files.classify(rel, extra),
            )
        )
        sha, size = await run(_send_files._sha256, exp["path"])
        wire = [
            {
                "path": exp["name"] + ".bundle",
                "size": size,
                "sha256": sha,
                "exec": False,
            }
        ]
        manifest = {
            "v": 1,
            "kind": "bundle",
            "from_device": str(_remote.self_identity().get("key") or ""),
            "from_session": title,
            "note": "moving %s here" % title,
            "to_session": "",
            "files": wire,
            "total_size": size,
            "total_sha256": _send_files.total_sha256(wire),
            "bundle": {
                "branch": facts["branch"],
                "name": exp["name"],
                "merges": int(exp.get("merges") or 0),
                "stays": _stays(facts["wt"], facts.get("left_out")),
            },
        }
        landed = await _send_files.transfer(dev, manifest, [exp["path"]])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    exp["exec_stripped"] = landed.get("exec_stripped") or []
    return "bundle", {
        "repo_path": str(landed.get("path") or ""),
        "in_place": True,
        "_bundle": exp,
        "_transfer": str(landed.get("id") or ""),
    }


#: At most this many names of what stays, of each kind (:func:`_stays`).
STAYS_MAX = 20


def _stays(wt: str, left_out: Optional[List[str]]) -> Dict[str, Any]:
    """What stays here when the session leaves by bundle, by name only,
    never contents: files git ignores that are nowhere else, and the
    secrets held back. A return names them there (core.come_home)."""
    secrets = [str(p) for p in left_out or []]
    out: Dict[str, Any] = {
        "secrets": secrets[:STAYS_MAX],
        "secrets_more": max(0, len(secrets) - STAYS_MAX),
        "complete": False,
    }
    try:
        from backend.web.core import worktree_gc as _gc

        risk = _gc.at_risk_ignored(wt, _gc.main_repo_of(wt))
        out["ignored"] = [str(f) for f in risk["files"][:STAYS_MAX]]
        out["ignored_more"] = max(0, int(risk["count"]) - len(out["ignored"]))
        out["complete"] = bool(risk["complete"])
    except Exception:  # noqa: BLE001 — "perhaps more" there
        pass
    return out


#: The server's event loop, for a move started from a worker thread (a wake
#: that moves the session instead, core.sleep.ensure_awake).
_LOOP: Dict[str, Any] = {"loop": None}


def remember_loop() -> None:
    """Note the running event loop (called from the server's own tasks)."""
    try:
        _LOOP["loop"] = asyncio.get_running_loop()
    except RuntimeError:
        pass


def _on_loop(coro_fn: Callable[[], Any]) -> bool:
    """Start ``coro_fn()`` as a server task: here when on the loop, else
    handed to the remembered loop. False when there is no loop to run it."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        loop = _LOOP["loop"]
        if loop is None or loop.is_closed() or not loop.is_running():
            return False

        def _start() -> None:
            try:
                _srv()._register_task(coro_fn())
            except Exception:  # noqa: BLE001
                asyncio.get_running_loop().create_task(coro_fn())

        loop.call_soon_threadsafe(_start)
        return True
    try:
        _srv()._register_task(coro_fn())
    except Exception:  # noqa: BLE001 — no server loop helper: plain task
        asyncio.get_running_loop().create_task(coro_fn())
    return True


def start_background(title: str, device: str, **kw: Any) -> Dict[str, Any]:
    """Run :func:`move` as a background task → ``{id?, title, state:
    "running"}`` at once (the UI follows ``GET /api/placement/moves``).
    Callable from a worker thread too, once the server's loop is known
    (:func:`remember_loop`); without one → ``state: "refused"``."""

    async def _go() -> None:
        await move(title, device, **kw)

    if not _on_loop(_go):
        return {
            "title": title,
            "device": device,
            "state": "refused",
            "code": "no_loop",
            "error": "the server's event loop isn't known yet",
        }
    return {"title": title, "device": device, "state": "running"}


def start_wake_there(title: str, device: str, reason: str) -> Dict[str, Any]:
    """An asleep ``title`` got a message while memory is tight: move it to
    ``device`` (automatic, every rule of :func:`move` with ``auto``) instead
    of waking it here. Its input is held from NOW (core.input_hold), so the
    path that wanted to wake it can't relaunch its agent here meanwhile;
    the move's own end, or its refusal, frees it. If the move does not
    happen the message still waits, and the next wake attempt wakes it
    here (placement_offload's cooldown). → as :func:`start_background`."""
    label = device
    try:
        from backend.web.core import send_session as _send

        dev = _send.resolve_device(device)
        label = str(dev.get("host") or dev.get("key") or device)
    except Exception:  # noqa: BLE001 — the move itself says why
        pass
    _input_hold.hold(title, "being moved to %s" % label)

    async def _go() -> None:
        try:
            await move(title, device, auto=True, reason=reason)
        finally:
            _input_hold.release(title)

    if not _on_loop(_go):
        _input_hold.release(title)
        return {
            "title": title,
            "device": device,
            "state": "refused",
            "code": "no_loop",
            "error": "the server's event loop isn't known yet",
        }
    return {"title": title, "device": device, "state": "running"}


async def undo(mid: str, *, unchecked_ok: bool = False) -> Dict[str, Any]:
    """ "Move it back": the finished move ``mid``'s session, from where it went
    back to this device, by the same protocol run THERE (its own
    ``/handoff`` route, through the device link). ``unchecked_ok``: the
    person HERE said move anyway to what that device couldn't check (it
    honours it only from the verified device the session came from)."""
    from backend.web.core import remote as _remote
    from backend.web.core import send_session as _send

    m = move_by_id(mid)
    if not m or m.get("state") != "done":
        return {
            "ok": False,
            "code": "no_move",
            "error": (
                "that move did not finish, so it never went there"
                if m
                else "this computer has no record of moving it there"
            ),
        }
    try:
        dev = _send.resolve_device(m["device"])
    except Refusal as r:
        return {"ok": False, "code": r.code, "error": r.message}
    me = str(_remote.self_identity().get("key") or "")
    from backend.web.core import come_home as _come_home

    # The return this causes is the one this computer asked for: it may land
    # back in the session's own folder (core.come_home).
    asked_at = time.time()
    _come_home.expect(m)
    status, body = await _remote.post_json(
        dev,
        "/api/instances/%s/handoff" % urllib.parse.quote(m["remote_title"], safe=""),
        dict(
            {"device": me, "reason": "moved back (undo)", "wait": True},
            **({"unchecked_ok": True} if unchecked_ok else {}),
        ),
        VERIFY_TIMEOUT + 60.0,
    )
    from backend.web.core import placement_log as _log

    if (
        unchecked_ok
        and isinstance(body, dict)
        and body.get("code") == "unchecked"
        and body.get("ask")
    ):
        # Move anyway was sent, and that device asked again: it can't tell
        # this device is the one the session came from (a pasted-token link
        # is never verified), so it can't take Move anyway from here.
        # Asking again would loop: say why, and the way out.
        where = str(dev.get("host") or m["device"])
        body = dict(
            body,
            ask=False,
            code="unchecked_unverified",
            error="%s can't take Move anyway from this computer: the link to it "
            "isn't verified (a pasted-token link), so it can't tell this is "
            "the computer %s came from. Move %s back from %s itself (it moves "
            "only by hand there)" % (where, m["title"], m["remote_title"], where),
        )
    ok = status == 200 and isinstance(body, dict) and body.get("state") == "done"
    why = "" if ok else undo_why(status, body, str(dev.get("host") or m["device"]))
    # The newest word on it here: back (only once the sender let go of its
    # copy), still coming back, stopped and put back, or a separate copy.
    home = _come_home.outcome(mid, since=asked_at)
    if not ok and home and home.get("state") != "stopped":
        home = None
    _log.record(
        "move.undone" if ok else "move.undo_failed",
        m["title"],
        m["device"],
        ("moved back from %s" % m["device"] if ok else "could not move it back: " + why)
        + (" — " + str(home.get("words") or "") if home else ""),
        id=mid,
        **(
            {"came_home": str(home.get("state") or home.get("into") or "")}
            if home
            else {}
        ),
    )
    out: Dict[str, Any] = {"ok": ok, "status": status, "move": body}
    if home:
        # Where it landed: its own repository in a new folder, or a separate
        # copy and why.
        out["home"] = {
            k: home.get(k)
            for k in (
                "into",
                "state",
                "folder",
                "copy",
                "own",
                "branch",
                "added",
                "why",
            )
            if home.get(k) not in (None, "")
        }
        out["note"] = str(home.get("words") or "")
        out["short"] = str(home.get("short") or "")
    if not ok:
        # Bring back can be pressed again: the move it undoes stays done.
        out["error"] = why
    return out


def undo_why(status: int, body: Any, where: str) -> str:
    """Why a Bring back did not happen, in plain words, from what the other
    computer answered (``status`` 0: it did not answer at all). Its own
    words when it gave any; never a bare "could not move it back" (judge
    4, daily 3: the stand-in answered 501 with no words, and that was all
    the person saw)."""
    if isinstance(body, dict) and str(body.get("error") or "").strip():
        return str(body["error"]).strip()
    if status == 0:
        return "%s isn't answering: it may be off or asleep" % where
    if status in (404, 405, 501):
        return "%s's MindFlock is too old to send it back" % where
    if isinstance(body, dict) and body.get("state") == "rolled_back":
        return "it could not be moved and stays on %s, untouched" % where
    return "%s couldn't do it (error %d)" % (where, status)


async def _resolve_one(m: Dict[str, Any]) -> Dict[str, Any]:
    """Settle one move that never finished (a restart, a cancellation):

    * the source is gone here and the close was under way or done → the copy
      there is the one that lives: release it (its agent starts);
    * otherwise the source stays: the copy there is aborted by this move's
      id (no name needed) — whatever a person queued there comes back here.

    → ``{title, state, reason}``; logged."""
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote
    from backend.web.core import send_session as _send

    title = str(m.get("title") or "")
    device = str(m.get("device") or "")
    mid = str(m.get("id") or "")
    there = str(m.get("remote_title") or "")
    try:
        here = title in _srv().ENGINE.instances
    except Exception:  # noqa: BLE001
        here = True
    try:
        dev = _send.resolve_device(device)
    except Exception:  # noqa: BLE001 — offline or unlinked: say what to do
        dev = None
    if (m.get("closed_here") or m.get("closing")) and not here:
        warn = (
            await _release_there(dev, mid)
            if dev is not None and mid
            else "start it there by hand (resume its queue on %s)" % device
        )
        msg = "%s lives on %s now (MindFlock restarted after its close)%s" % (
            title,
            device,
            ("; " + warn) if warn else "",
        )
        _log.record("move.done", title, device, msg, id=mid)
        return {"title": title, "state": "done", "reason": msg}
    hand = ""
    if m.get("creating") or there:
        if dev is None:
            hand = "close %s on %s by hand" % (there or "the copy", device)
        else:
            try:
                hand = await _rollback_remote(
                    dev, there, hid=mid, keep_into=title if here else ""
                )
            except Exception:  # noqa: BLE001
                hand = "close %s on %s by hand" % (there or "the copy", device)
    if dev is not None:
        try:
            await _remote.refresh_instances(dev["key"])
        except Exception:  # noqa: BLE001
            pass
    msg = "the move was cut short — %s stays here, nothing lost%s" % (
        title,
        ("; " + hand) if hand else "",
    )
    _log.record("move.rolled_back", title, device, msg, id=mid)
    return {"title": title, "state": "rolled_back", "reason": msg}


def _spawn_resolve(m: Dict[str, Any]) -> None:
    """Resolve a cancelled move now, in the background, then forget it —
    only once it is RESOLVED: a resolve that is itself cancelled (a
    shutdown) leaves the written record for the next start's recover()."""

    async def _go() -> None:
        try:
            await _resolve_one(m)
        except Exception:  # noqa: BLE001 — resolved as far as it can be
            pass
        with _LOCK:
            _load_pending().pop(str(m.get("title") or ""), None)
            _persist()

    try:
        asyncio.get_running_loop().create_task(_go())
    except RuntimeError:  # no loop: the file keeps it for the next start
        pass


async def recover() -> List[Dict[str, Any]]:
    """After a restart: settle every move the file says was under way
    (:func:`_resolve_one`). New moves wait until this ran (checks refuse
    while any is pending). → what was resolved."""
    from backend.web.core import placement_moves as _moves_store

    _moves_store.ensure_loaded()
    out = []
    for title, m in sorted(_pending().items()):
        rec = dict(m, title=m.get("title") or title)
        try:
            got = await _resolve_one(rec)
        except Exception as err:  # noqa: BLE001
            got = {"title": title, "state": "failed", "reason": str(err)}
        out.append(got)
        if got.get("state") == "done" and rec.get("id") and rec.get("remote_title"):
            # It lives there now: "Move it back" is offered as after any move.
            with _LOCK:
                _remember_done(
                    dict(
                        rec,
                        state="done",
                        reason=got.get("reason") or rec.get("reason") or "",
                        finished=time.time(),
                    )
                )
        elif got.get("state") == "rolled_back" and rec.get("id"):
            # Listed as a move rolled back while running is: the moves list
            # says it was cut short and stayed here (never undone). A disk
            # walk stopped the sending computer mid-move and, after its
            # restart, the list said nothing of the move (2027-01-02).
            with _LOCK:
                _remember_done(
                    dict(
                        rec,
                        state="rolled_back",
                        error=got.get("reason") or "",
                        finished=time.time(),
                    )
                )
        # Reached only once resolved: a cancel (shutdown) mid-resolve keeps
        # the record written down for the next start.
        with _LOCK:
            _load_pending().pop(title, None)
            _persist()
    return out


def _reset_for_tests() -> None:
    global _PENDING, _RECEIVED_LOADED
    with _LOCK:
        _MOVES.clear()
        _DONE.clear()
        _RECEIVED.clear()
        _RECEIVED_INST.clear()
        _START_FAILED.clear()
        _ELSEWHERE.clear()
        _DROPPED_TODO.clear()
        _PROMPT_REFUSED.clear()
        _PENDING = None
        _RECEIVED_LOADED = False
    _input_hold._reset_for_tests()
    from backend.web.core import placement_moves as _moves_store

    _moves_store._reset_for_tests()
