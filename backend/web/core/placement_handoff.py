"""Move a RUNNING session to another of your devices — live handoff
(``POST /api/instances/{title}/handoff``; docs/placement.md "Moving a
running session").

The safe protocol, in order. Nothing on THIS device is touched until the
other device has proved it holds exactly the same work:

1. **Only at a turn boundary.** The session is idle (its agent ended its
   turn), not asking anything, nothing queued, no background job, not in a
   flight, not already moving, and not one the person is looking at when the
   move is automatic. Its repository is not pinned here ("stays on this
   device").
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
6. **The conversation does not travel.** A transcript is the agent CLI's
   private state and a login is never copied (a Claude refresh token rotates:
   a copied one logs the real install out). The new session's first prompt
   is a handoff brief: what the session was for, its commits, its last reply,
   and that its uncommitted work was restored.
7. **Then, and only then, the session here is closed** — agent stopped,
   worktree KEPT (Recently closed can reopen it) — after checking that
   nothing changed here while the move ran (same HEAD, same tree). Changed =
   abort.
8. **Any failure rolls back**: the half-made session there is closed; this
   one keeps running as if nothing happened. The device dying mid-move is
   such a failure (a timeout).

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
from backend.web.core.send_session import Refusal

PATCH_NAME = "handoff.patch"
#: How long the device has to create the worktree, apply and verify.
VERIFY_TIMEOUT = 180.0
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
    the moves under way, so a restart mid-move resolves (:func:`recover`)."""
    env = os.environ.get("MINDFLOCK_PLACEMENT_MOVES_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    from backend.config import home_guard
    from backend.config.config import GetConfigDir

    return home_guard.guard(
        os.path.join(GetConfigDir(), "placement_moves.json"), "placement moves"
    )


#: Moves a previous run left unresolved (read from the file before this
#: process writes it), keyed by title; resolved by :func:`recover`. None =
#: not loaded yet.
_PENDING: Optional[Dict[str, Dict[str, Any]]] = None


def _load_pending() -> Dict[str, Dict[str, Any]]:
    """(with _LOCK held) The file's moves, read once, before any write."""
    global _PENDING
    if _PENDING is None:
        import json

        try:
            with open(moves_path(), encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            got = {}
        _PENDING = {
            str(t): dict(m)
            for t, m in (got.items() if isinstance(got, dict) else [])
            if isinstance(m, dict)
        }
    return _PENDING


def _pending() -> Dict[str, Dict[str, Any]]:
    with _LOCK:
        return dict(_load_pending())


def _persist() -> None:
    """(with _LOCK held) Write this process's running moves AND the earlier
    ones still unresolved, so a write never drops what a restart left."""
    import json

    try:
        pending = _load_pending()
        running = {t: m for t, m in _MOVES.items() if m.get("state") == "running"}
        out = dict(pending)
        out.update(running)
        path = moves_path()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f)
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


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
        ["diff", "--binary", "--full-index", "--no-renames", "HEAD", snap],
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
        _input_hold.hold(title, "being handed over from another of your devices")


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


def _active(rec: Dict[str, Any]) -> bool:
    """Whether a received record still holds its session (not expired)."""
    return rec.get("state") != "expired"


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
        _input_hold.hold(title, "being handed over from another of your devices")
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

        there = sender or "the device it came from"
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
    hold sweeper, run before every read):

    * its session is not the one that was armed any more (the create
      failed, or it closed) — nothing to hold, the record goes. After a
      restart a record binds to the session of its title, if there is one;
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
        title = str(rec.get("title") or "")
        if inst is None and rec.get("restored"):
            inst = instances.get(title)
            if inst is not None:
                with _LOCK:
                    _RECEIVED_INST[hid] = inst
            else:
                # This device restarted before the copy was saved: no session
                # came back, but its agent may still run in tmux. It was made
                # for a move never released — the sender can't have closed its
                # own (that needs this record) — so it ends here.
                _end_orphan(hid, rec)
                continue
        if inst is None or instances.get(title) is not inst:
            _drop_received(hid)
            continue
        if not _active(rec):
            if now - float(rec.get("expired_at") or now) > EXPIRED_KEEP_S:
                with _LOCK:
                    _RECEIVED.pop(hid, None)
                    _RECEIVED_INST.pop(hid, None)
                    _save_received()
            continue
        if now - float(rec.get("armed_at") or now) <= RECEIVED_TTL:
            continue
        # Parked BEFORE the hold goes: nothing can drain in between.
        try:
            _park(title)
        except Exception:  # noqa: BLE001 — keep holding rather than risk it
            continue
        sender = str(rec.get("from") or "")
        _received(hid, state="expired", expired_at=now)
        _rehold(title)
        _raise_parked_todo(title, sender)
        try:
            from backend.web.core import placement_log as _log

            _log.record(
                "move.expired",
                title,
                sender,
                "%s was handed over here but never released: its brief waits in "
                "its queue (parked) — the original may still be running on %s; "
                "check there before you resume it" % (title, sender or "its device"),
                id=hid,
            )
        except Exception:  # noqa: BLE001
            pass


def _end_orphan(hid: str, rec: Dict[str, Any]) -> None:
    """A copy whose session did not come back after a restart of this
    device: its agent and shell (tmux) end, its brief leaves the queue, and
    the record goes (logged). Never raises."""
    title = str(rec.get("title") or "")
    try:
        srv = _srv()
        srv._kill_agent_session(title)
        srv._kill_named_session(srv._shell_tmux_name(title))
    except Exception:  # noqa: BLE001
        pass
    for item_id in rec.get("brief_ids") or []:
        try:
            _srv()._prompt_queue.remove_item(title, str(item_id))
        except Exception:  # noqa: BLE001
            pass
    _drop_received(hid)
    try:
        from backend.web.core import placement_log as _log

        _log.record(
            "move.orphan_closed",
            title,
            str(rec.get("from") or ""),
            "%s was being handed over when MindFlock restarted here, before the "
            "session was saved: its half-made copy was closed; the original "
            "stays on %s" % (title, rec.get("from") or "the device it came from"),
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
    _received(
        hid,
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
    inst, title: str, handoff: Any, *, in_place: bool, repo_path: str, sender: str = ""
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
    _received(
        hid,
        title=title,
        state="pending",
        tree="",
        want=handoff["tree"],
        error="",
        **({"from": sender[:63]} if sender else {}),
    )
    with _LOCK:
        _RECEIVED_INST[hid] = inst
    _input_hold.hold(title, "being handed over from another of your devices")
    if in_place:
        st = receive_now(hid, repo_path, handoff)
        if st.get("state") != "applied":
            _drop_received(hid)
            return str(st.get("error") or "the handoff did not apply")
        return ""
    prev = getattr(inst, "OnWorktreeReady", None)

    def _hook(wt: str, _prev=prev) -> None:
        receive_now(hid, wt, handoff)
        if _prev is not None:
            _prev(wt)

    inst.OnWorktreeReady = _hook
    return ""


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


def status_of(hid: str) -> Optional[Dict[str, Any]]:
    """What the sender polls: "ok" only once the tree matched AND the agent
    has launched (its brief still held); "failed" with the reason; "expired"
    once it waited too long (parked here)."""
    rec = received(hid)
    if rec is None:
        return None
    out = {k: rec.get(k) for k in ("state", "tree", "want", "error", "title")}
    if rec.get("state") == "applied":
        out["state"] = (
            "ok" if _agent_launched(str(rec.get("title") or "")) else "pending"
        )
    return out


def release(hid: str) -> Dict[str, Any]:
    """The sender closed its copy: the brief is unparked (unless a worker
    order parked it), then the hold ends, so the agent here starts on it, and
    the record is dropped. Works on a record that expired meanwhile (the
    sender came back): its parked copy starts the same way. Only the sender
    of THIS move may ask (routes.placement_moves)."""
    rec = received(hid)
    ok_states = ("applied", "expired")
    if rec is None or rec.get("state") not in ok_states or not rec.get("verified"):
        return {"ok": False, "error": "no verified handoff %s to release" % hid}
    title = str(rec.get("title") or "")
    if not rec.get("order_held"):
        try:
            _unpark(title)
        except Exception as err:  # noqa: BLE001 — still held: say so
            return {"ok": False, "error": "could not start its queue: %s" % err}
    _drop_received(hid)
    return {"ok": True, "title": title}


def abort(hid: str) -> Dict[str, Any]:
    """The sender rolled back (or restarted mid-move): what a person queued
    on the copy made here for ``hid`` — never its brief (the items tagged on
    the record) — so the sender keeps it. The caller closes the copy WHILE it
    is still held, then the record goes (:func:`forget_received`, also run
    by the close itself)."""
    rec = received(hid)
    if rec is None:
        return {"ok": True, "gone": True}
    title = str(rec.get("title") or "")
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


def forget_received(title: str) -> None:
    """A received session closed: its handoff record (and hold) goes too."""
    _load_received()
    with _LOCK:
        hids = [k for k, r in _RECEIVED.items() if r.get("title") == title]
    for k in hids:
        _drop_received(k)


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


def turn_boundary(row: Dict[str, Any]) -> str:
    """ "" when the row is at a turn boundary, else why not (one phrase)."""
    if not row:
        return "it is not listed yet"
    if row.get("asking"):
        return "it is asking something"
    act = str(row.get("activity") or "")
    if act and act not in ("idle", "done", "waiting"):
        return "its agent is mid-turn (%s)" % act
    q = row.get("queue") or {}
    if isinstance(q, dict) and int(q.get("pending") or 0) > 0:
        return "it has queued prompts"
    jobs = row.get("background_jobs") or row.get("jobs") or []
    if isinstance(jobs, list) and any(
        isinstance(j, dict) and j.get("state") in ("running", "stuck") for j in jobs
    ):
        return "it has a background job running"
    st = str(row.get("status") or "")
    if st in ("loading", "starting"):
        return "it is still starting"
    return ""


def checks(
    title: str, *, auto: bool = False, unchecked_ok: bool = False
) -> Tuple[Any, Dict[str, Any]]:
    """Refuse a move that is not safe now → ``(inst, row)``.

    What can't be checked fails closed: a fence or a prompt box that can't
    be read refuses an automatic move outright, and a manual one with
    ``unchecked`` (what could not be checked) until the person says move
    anyway (``unchecked_ok``)."""
    srv = _srv()
    if "::" in title:
        raise Refusal(
            409, "remote", "%s runs on another device: move it from there" % title
        )
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        raise Refusal(404, "unknown_session", "no session %s here" % title)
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
    unknown: List[str] = []
    fenced = _fenced(inst, title)
    if fenced:
        raise Refusal(
            409,
            "fenced",
            "%s has a fence (red zones, its worker order or its team run) that "
            "holds only on this device — clear it first, or keep it here" % title,
        )
    if fenced is None:
        unknown.append("whether it has a fence (red zones) that holds only here")
    row = _row(title)
    why = turn_boundary(row)
    if why:
        raise Refusal(
            409,
            "not_at_turn_boundary",
            "%s can't move now: %s — try again when it is idle" % (title, why),
        )
    draft = _draft_in_box(inst, title)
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
    if unknown and (auto or not unchecked_ok):
        what = "; ".join(unknown)
        if auto:
            raise Refusal(
                409,
                "unchecked",
                "%s does not move by itself: couldn't check %s" % (title, what),
                unchecked=unknown,
            )
        raise Refusal(
            409,
            "unchecked",
            "Couldn't check %s for %s. Move it anyway?" % (what, title),
            unchecked=unknown,
            ask=True,
        )
    if row.get("flight") and str((row.get("flight") or {}).get("state") or "") in (
        "running",
        "flying",
        "active",
    ):
        raise Refusal(409, "in_flight", "%s is flying a route — pause it first" % title)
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
            "%s's repository is pinned to this device (Settings → Your devices → Placement)"
            % title,
        )
    return inst, row


async def _wait_verified(
    dev: dict, hid: str, timeout: float = VERIFY_TIMEOUT
) -> Dict[str, Any]:
    from backend.web.core import remote as _remote

    path = "/api/placement/handoff/" + urllib.parse.quote(hid, safe="")
    deadline = time.monotonic() + timeout
    heard = time.monotonic()
    while time.monotonic() < deadline:
        status, body = await _remote.get_json(dev, path, 6.0)
        if status == 200 and isinstance(body, dict):
            heard = time.monotonic()
            if body.get("state") in ("ok", "failed", "expired"):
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


async def _rollback_remote(
    dev: dict, name: str, hid: str = "", keep_into: str = ""
) -> str:
    """Close the half-made session there — by its move id (the device closes
    the copy it made for THIS move; works with no name, after a restart) and
    by name. Prompts a person queued there meanwhile come back into
    ``keep_into``'s queue here (the brief excepted). → "" or what to do by
    hand."""
    from backend.web.core import remote as _remote

    if hid:
        st, body = await _remote.post_json(
            dev,
            "/api/placement/handoff/%s/abort" % urllib.parse.quote(hid, safe=""),
            {},
            30.0,
        )
        if st == 200 and isinstance(body, dict) and not body.get("gone"):
            name = name or str(body.get("title") or "")
            if keep_into:
                # The device leaves out this move's brief (tagged by id).
                for text in body.get("queued") or []:
                    if isinstance(text, str) and text.strip():
                        try:
                            _srv()._prompt_queue.enqueue(keep_into, text)
                        except Exception:  # noqa: BLE001
                            pass
            return ""  # the device closed the copy it made for this move
        # "gone": the device has no record of this move (it never made the
        # copy, or forgot it) — a copy by that name may still be there: it
        # is closed by name below, never assumed closed.
    if not name:
        return ""
    q = urllib.parse.quote(name, safe="")
    status, _ = await _remote.post_json(dev, "/api/instances/%s/close" % q, {}, 30.0)
    if status in (200, 404):
        return ""
    return "close %s on %s by hand when it is back" % (name, dev["key"])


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
        from backend.providers.base import BaseProvider
        from backend.web.core import draft as _draft

        provider = providers.resolve(getattr(inst, "Program", "") or "")
        if type(provider).input_draft is BaseProvider.input_draft:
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
) -> str:
    """Right before the close: "" when nothing reached the session during
    the move (still at a turn boundary, nothing queued, no unread message,
    no unsent text in its box, the same work), else why it stays here. A box
    that can't be read keeps it here unless the person said move anyway."""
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


def moves() -> List[Dict[str, Any]]:
    with _LOCK:
        live = [dict(m) for m in _MOVES.values()]
        done = [dict(m) for m in _DONE.values() if m.get("title") not in _MOVES]
    return sorted(live + done, key=lambda m: -float(m.get("started") or 0))[:50]


def move_by_id(mid: str) -> Optional[Dict[str, Any]]:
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
    :func:`_resolve_one`): a refusal is ``state: "refused"`` with ``code``."""
    from backend.web.core import placement_log as _log
    from backend.web.core import remote as _remote
    from backend.web.core import send_files as _send_files
    from backend.web.core import send_session as _send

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
    try:
        inst, _row_now = checks(title, auto=auto, unchecked_ok=unchecked_ok)
        dev = _send.resolve_device(device)
    except Refusal as r:
        res = dict(base, state="refused", code=r.code, error=r.message)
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
    try:
        _set(title, step="checked: at a turn boundary")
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
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            _set(title, step="patch sent (%s)" % _send_files.human(len(snap["patch"])))
        # 3 + 5. the branch, and the session started on it.
        via, body = await _ship_branch(inst, title, dev, facts, run)
        _set(title, step="branch sent as %s" % via)
        work = await run(_send.work_summary, facts)
        brief = await _send._brief(
            inst,
            title,
            facts,
            work,
            note,
            last_reply,
            run,
            bundle=body.pop("_bundle", None),
        )
        brief += _brief_tail(snap)
        body.update(
            prompt=brief,
            handoff={
                "id": mid,
                "transfer": transfer_id,
                "file": PATCH_NAME,
                "tree": snap["tree"],
            },
            spawned=bool(getattr(inst, "Spawned", False)),
            placed_by={
                "from": str(_remote.self_identity().get("key") or ""),
                "reason": reason or "moved by hand",
            },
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
        # 7. nothing reached it meanwhile? Read live, right before the close
        # (after a settle, when set: input already on its way lands first).
        settle = _settle_s()
        if settle:
            await asyncio.sleep(settle)
        why = await run(
            _still_quiet, title, wt, snap, facts["head"], unchecked_ok and not auto
        )
        if why:
            raise Refusal(409, "changed", why + " — it stays here")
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
            finished=time.time(),
        )
        _log.record(
            "move.done",
            title,
            dev["key"],
            (reason or "moved by hand") + " — now %s there" % name,
            auto=auto,
            id=mid,
            via=via,
            left_out=snap["left_out"],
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
            hand = ""
            if made_there or _MOVES.get(title, {}).get("creating"):
                try:
                    hand = await _rollback_remote(
                        dev, made_there, hid=mid, keep_into=title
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
        with _LOCK:
            _MOVES.pop(title, None)
            _persist()
            if res is not None:
                _DONE[mid] = dict(res, steps=list((res.get("steps") or [])))
                if len(_DONE) > 100:
                    for k in sorted(_DONE, key=lambda k: _DONE[k].get("started") or 0)[
                        :-100
                    ]:
                        _DONE.pop(k, None)
    return res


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


async def _ship_branch(
    inst, title: str, dev: dict, facts: dict, run
) -> Tuple[str, Dict[str, Any]]:
    """Push (the device has a checkout) or bundle → ``(via, create body)``."""
    from backend.web.core import send_files as _send_files
    from backend.web.core import send_session as _send
    from backend.web.core import session_bundle as _bundle
    from backend.web.core import remote as _remote

    if facts.get("url"):
        try:
            path, there_remote, _matched = await _send.find_repo(dev, facts)
        except Refusal as r:
            if r.code != "repo_missing":
                raise
            path = ""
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
            "bundle": {"branch": facts["branch"], "name": exp["name"]},
        }
        landed = await _send_files.transfer(dev, manifest, [exp["path"]])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    exp["exec_stripped"] = landed.get("exec_stripped") or []
    return "bundle", {
        "repo_path": str(landed.get("path") or ""),
        "in_place": True,
        "_bundle": exp,
    }


def start_background(title: str, device: str, **kw: Any) -> Dict[str, Any]:
    """Run :func:`move` as a background task → ``{id?, title, state:
    "running"}`` at once (the UI follows ``GET /api/placement/moves``)."""

    async def _go() -> None:
        await move(title, device, **kw)

    try:
        _srv()._register_task(_go())
    except Exception:  # noqa: BLE001 — no server loop helper: plain task
        asyncio.get_event_loop().create_task(_go())
    return {"title": title, "device": device, "state": "running"}


async def undo(mid: str) -> Dict[str, Any]:
    """ "Move it back": the finished move ``mid``'s session, from where it went
    back to this device, by the same protocol run THERE (its own
    ``/handoff`` route, through the device link)."""
    from backend.web.core import remote as _remote
    from backend.web.core import send_session as _send

    m = move_by_id(mid)
    if not m or m.get("state") != "done":
        return {"ok": False, "error": "no finished move %s to undo" % mid}
    try:
        dev = _send.resolve_device(m["device"])
    except Refusal as r:
        return {"ok": False, "error": r.message}
    me = str(_remote.self_identity().get("key") or "")
    status, body = await _remote.post_json(
        dev,
        "/api/instances/%s/handoff" % urllib.parse.quote(m["remote_title"], safe=""),
        {"device": me, "reason": "moved back (undo)", "wait": True},
        VERIFY_TIMEOUT + 60.0,
    )
    from backend.web.core import placement_log as _log

    ok = status == 200 and isinstance(body, dict) and body.get("state") == "done"
    _log.record(
        "move.undone" if ok else "move.undo_failed",
        m["title"],
        m["device"],
        (
            "moved back from %s" % m["device"]
            if ok
            else "could not move it back: %s"
            % (
                (body or {}).get("error")
                if isinstance(body, dict)
                else "HTTP %d" % status
            )
        ),
        id=mid,
    )
    return {"ok": ok, "status": status, "move": body}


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
    out = []
    for title, m in sorted(_pending().items()):
        rec = dict(m, title=m.get("title") or title)
        try:
            out.append(await _resolve_one(rec))
        except Exception as err:  # noqa: BLE001
            out.append({"title": title, "state": "failed", "reason": str(err)})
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
        _PENDING = None
        _RECEIVED_LOADED = False
    _input_hold._reset_for_tests()
