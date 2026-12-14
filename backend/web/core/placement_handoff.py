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
from backend.web.core.send_session import Refusal

PATCH_NAME = "handoff.patch"
#: How long the device has to create the worktree, apply and verify.
VERIFY_TIMEOUT = 180.0
VERIFY_POLL = 1.0
GIT_TIMEOUT = 120.0

#: title → the move under way / just finished ({id, title, device, state, ...})
_MOVES: Dict[str, Dict[str, Any]] = {}
#: move id → the finished move (for undo and the UI)
_DONE: Dict[str, Dict[str, Any]] = {}
#: (receiving side) title → {"state": "pending"|"ok"|"failed", "tree", "want", "error", "at"}
_RECEIVED: Dict[str, Dict[str, Any]] = {}
_LOCK = threading.Lock()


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
    changed = [
        p
        for p in _out(
            wt, "diff", "--name-only", "--no-renames", "HEAD", snap
        ).splitlines()
        if p
    ]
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
                    _out(wt, "rm", "--cached", "-q", "--", p, env=env)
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


def _head_entry(wt: str, path: str) -> str:
    """``mode,sha,path`` of ``path`` in HEAD (for update-index --cacheinfo)."""
    line = _out(wt, "ls-tree", "HEAD", "--", path)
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


def _received(title: str, **kw: Any) -> None:
    with _LOCK:
        cur = dict(_RECEIVED.get(title) or {})
        cur.update(kw, at=time.time())
        _RECEIVED[title] = cur


def receive_now(title: str, wt: str, handoff: Dict[str, Any]) -> Dict[str, Any]:
    """Apply + verify in ``wt`` (blocking). Records and returns the state."""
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
        _received(title, state="failed", error=str(err)[:300], want=want, tree="")
        return dict(_RECEIVED[title])
    ok = bool(want) and got == want
    _received(
        title,
        state="ok" if ok else "failed",
        tree=got,
        want=want,
        error=(
            ""
            if ok
            else "the work here differs from what was sent (%s ≠ %s)"
            % (got[:10], want[:10])
        ),
    )
    return dict(_RECEIVED[title])


def arm_receive(
    inst, title: str, handoff: Any, *, in_place: bool, repo_path: str
) -> str:
    """Called by ``session_create`` for a create carrying ``handoff``: arm the
    patch for the worktree-ready moment (or apply it now for an in-place
    session). → "" or a refusal sentence."""
    if not isinstance(handoff, dict) or not isinstance(handoff.get("tree"), str):
        return "handoff must be {transfer, file, tree}"
    if handoff.get("transfer"):
        try:
            _patch_path(
                str(handoff["transfer"]), str(handoff.get("file") or PATCH_NAME)
            )
        except ValueError as err:
            return str(err)
    _received(title, state="pending", tree="", want=handoff["tree"], error="")
    if in_place:
        st = receive_now(title, repo_path, handoff)
        return "" if st["state"] == "ok" else st["error"]
    prev = getattr(inst, "OnWorktreeReady", None)

    def _hook(wt: str, _prev=prev) -> None:
        receive_now(str(getattr(inst, "Title", title) or title), wt, handoff)
        if _prev is not None:
            _prev(wt)

    inst.OnWorktreeReady = _hook
    return ""


def received(title: str) -> Optional[Dict[str, Any]]:
    with _LOCK:
        r = _RECEIVED.get(title)
        return dict(r) if r else None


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


def checks(title: str, *, auto: bool = False) -> Tuple[Any, Dict[str, Any]]:
    """Refuse a move that is not safe now → ``(inst, row)``."""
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
    row = _row(title)
    why = turn_boundary(row)
    if why:
        raise Refusal(
            409,
            "not_at_turn_boundary",
            "%s can't move now: %s — try again when it is idle" % (title, why),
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
    dev: dict, name: str, timeout: float = VERIFY_TIMEOUT
) -> Dict[str, Any]:
    from backend.web.core import remote as _remote

    path = "/api/placement/handoff/" + urllib.parse.quote(name, safe="")
    deadline = time.monotonic() + timeout
    misses = 0
    while time.monotonic() < deadline:
        status, body = await _remote.get_json(dev, path, 6.0)
        if status == 200 and isinstance(body, dict):
            misses = 0
            if body.get("state") in ("ok", "failed"):
                return body
        elif status == 0:
            misses += 1
            if misses >= 8:
                return {"state": "failed", "error": "%s stopped answering" % dev["key"]}
        await asyncio.sleep(VERIFY_POLL)
    return {
        "state": "failed",
        "error": "%s did not confirm the work within %d s" % (dev["key"], timeout),
    }


async def _rollback_remote(dev: dict, name: str) -> str:
    """Close the half-made session there. → "" or what to do by hand."""
    from backend.web.core import remote as _remote

    status, _ = await _remote.post_json(
        dev, "/api/instances/%s/close" % urllib.parse.quote(name, safe=""), {}, 30.0
    )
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
        return dict(cur)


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


async def move(
    title: str,
    device: str,
    *,
    auto: bool = False,
    reason: str = "",
    note: str = "",
    run=None,
    last_reply: Callable[[], str] = lambda: "",
) -> Dict[str, Any]:
    """Run the whole protocol (see the module docstring) → the finished move
    ``{id, title, device, state: "done"|"rolled_back"|"refused", ...}``.
    Raises nothing: a refusal is ``state: "refused"`` with ``code``."""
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
        inst, _row_now = checks(title, auto=auto)
        dev = _send.resolve_device(device)
    except Refusal as r:
        res = dict(base, state="refused", code=r.code, error=r.message)
        _log.record("move.refused", title, device, r.message, auto=auto)
        return res
    with _LOCK:
        _MOVES[title] = dict(base, state="running", steps=[])
    _set(title, step="checked: at a turn boundary")
    _log.record(
        "move.started", title, dev["key"], reason or "moved by hand", auto=auto, id=mid
    )
    made_there = ""
    closed_here = ""
    try:
        facts = await run(lambda: _send.local_facts(inst, title, allow_dirty=True))
        wt = facts["wt"]
        top = await run(_send._out, wt, "rev-parse", "--show-toplevel")
        extra = await run(_send_files.baseline_paths, top or wt)
        snap = await run(snapshot, wt, lambda rel: _send_files.classify(rel, extra))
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
            handoff={"transfer": transfer_id, "file": PATCH_NAME, "tree": snap["tree"]},
            spawned=bool(getattr(inst, "Spawned", False)),
            placed_by={
                "from": str(_remote.self_identity().get("key") or ""),
                "reason": reason or "moved by hand",
            },
        )
        program = str(getattr(inst, "Program", "") or "")
        if program:
            body["program"] = program
        name, _resp = await _send._create(dev, title, body, "Nothing here was closed")
        made_there = name
        from backend.web.core import remote_origin as _remote_origin

        await run(_remote_origin.note_placed_out, dev["key"], name)
        _set(title, step="started there as %s" % name, remote_title=name)
        # 6. proof.
        got = await _wait_verified(dev, name)
        if got.get("state") != "ok":
            raise Refusal(
                502,
                "verify_failed",
                "%s could not restore the work: %s"
                % (dev["key"], got.get("error") or "unknown"),
            )
        _set(title, step="verified there: tree %s" % str(got.get("tree") or "")[:10])
        # 7. nothing changed here meanwhile?
        now_tree = await run(tree_of, wt)
        now_head = await run(_send._out, wt, "rev-parse", "HEAD")
        if now_tree != snap["full_tree"]:
            raise Refusal(
                409,
                "changed",
                "%s changed while it was being moved — it stays here" % title,
            )
        if now_head != facts["head"]:
            raise Refusal(
                409,
                "changed",
                "%s committed while it was being moved — it stays here" % title,
            )
        await _srv()._end_session_response(title, wipe=False)
        # The move is done from here on: the session lives THERE now, and no
        # later failure may roll it back (that would leave it nowhere).
        closed_here, made_there = made_there, ""
        try:
            await _remote.refresh_instances(dev["key"])
        except Exception:  # noqa: BLE001
            pass
        res = dict(
            base,
            state="done",
            remote_title=name,
            namespaced=_remote.join_title(dev["key"], name),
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
            if made_there:
                try:
                    hand = await _rollback_remote(dev, made_there)
                except Exception:  # noqa: BLE001
                    hand = "close %s on %s by hand" % (made_there, dev["key"])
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
    with _LOCK:
        _MOVES.pop(title, None)
        _DONE[mid] = dict(res, steps=list((res.get("steps") or [])))
        if len(_DONE) > 100:
            for k in sorted(_DONE, key=lambda k: _DONE[k].get("started") or 0)[:-100]:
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


def _reset_for_tests() -> None:
    with _LOCK:
        _MOVES.clear()
        _DONE.clear()
        _RECEIVED.clear()
