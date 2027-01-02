"""The open-work driver: what moves a piece of work along (wave 1.28).

Runs inside the existing test-plans background pass
(``test_plans_driver._test_plans_due_loop`` calls :func:`run_pass` after its
own pass, every minute, and on its fast ticks while a check runs). Each pass:

1. **Sync** the store with the session rows (``core.work_open``): a session
   with a branch becomes a piece of work, keyed by its lineage id; a closed
   or sleeping session keeps its work (``session_open`` false), and work that
   never merged is never dropped; a session on another computer is listed
   once, by lineage, with that computer's name and the stage that computer
   gives it. The very first pass is the baseline: sessions already merged
   then are remembered and never listed.
2. **The merge** is found by the driver itself, from the item, whatever its
   session does (:func:`resolve_merge`): the pull request's state by its
   address (GitHub's API, else ``gh``; a few items a pass, each every few
   minutes, backing off while GitHub cannot be reached), else the branch's
   commit on the live branch (ancestry for a merge commit or a fast-forward,
   the content test ``test_plans`` already has for a squash). The REAL merge
   time is kept; a merge older than the baseline is work finished before the
   update and is dropped. A pull request closed without merging is said so.
3. **A new round.** Commits beyond the merged head on a session that went on
   are new work (:func:`has_new_work`): the finished round stays listed as
   done under its own id and the item starts over.
4. **The deploy**, for merged work in a project that runs somewhere, is seen
   only by what the project chose: minutes passed since the merge; GitHub's
   deployment, or the deploy workflow it names (else one whose name says
   deploy, release or publish), finished with success for the merged commit
   or a later one that has it; or the version address shows the commit or a
   later one that has it. A failed deploy is noted with its reason (stage
   ``failed``); a run cancelled for a newer one is not a failure.
5. **The live check** starts once the deploy is seen, through a test plan
   (``test_plans``, environment ``live``): the session's own while it is open
   (its agent writes its steps); otherwise the plan is WRITTEN from the
   merged change by the existing generator first, session or not. It runs in
   the session's own agent while it is open, else in a separate checker
   session marked quiet (``quiet_sessions``, why ``live_check``) that closes
   itself. Its prompt carries :data:`LOOK_ONLY`. Every step passed with
   evidence and none needs a person = done with no card (it shows in While
   you were away); anything else is the ``live_check`` card; a failed step is
   stage ``failed``. "No live check ran" only when it really could not, with
   the reason.
6. **The person's "Something's wrong"** note is handed to the session, which
   is reopened first when it was closed.

Every step is guarded: one broken item never stops the others, and nothing
here raises into the loop.
"""

from __future__ import annotations

import asyncio
import datetime
import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Dict, List, Optional, Tuple

from backend.web.core import work_open as _wo
from backend import gitutil as _gitutil

#: The live check's standing rules, given to the checker with the project's
#: own notes. A live check only looks.
LOOK_ONLY = (
    "This is a LIVE CHECK of work that is already merged and deployed: look "
    "at the running product and report what you see. Only LOOK. Do not write "
    "or change anything: no sign-ups, no purchases, no messages or emails to "
    "anyone, no deploys, no changes to real data, no commits, no pushes, and "
    "no setting things up for a person's step. The only exception is a step "
    "the repository's standing instructions above allow by name. "
    "Never ask for, use or write down a sign-in, password, token or key: a "
    "step that needs one is a step for the person, say so and move on. Give "
    "evidence for every step (what you opened or ran and what came back). If "
    "you are not sure, say you are not sure: never claim a check you did not "
    "do."
)
#: How long one version-address fetch may take, and how much of it is read.
URL_TIMEOUT_S = 5.0
URL_MAX_BYTES = 64 * 1024
#: How often a deploy signal that talks to the network is asked, per item.
SIGNAL_EVERY_S = 60.0
#: A check that has not shown a run this long after it was started is
#: "unchecked" (the person is asked, with the reason).
START_GRACE_S = 15 * 60
#: A checklist being written longer than this has failed.
WRITE_GRACE_S = 20 * 60
#: Checks started at most this many per pass.
MAX_STARTS = 2
#: Merges looked for at most this many items a pass; each item at most
#: every :data:`MERGE_EVERY_S` (doubling up to :data:`MERGE_EVERY_MAX_S` while
#: nothing changes), and nothing is asked of GitHub while it cannot be reached
#: (:data:`OFFLINE_MIN_S` doubling to :data:`OFFLINE_MAX_S`).
MERGE_BATCH = 8
MERGE_EVERY_S = 5 * 60
MERGE_EVERY_MAX_S = 60 * 60
#: With an open pull request the merge is one cheap question: asked at
#: least this often, however long it has stayed open.
MERGE_EVERY_PR_MAX_S = 10 * 60
#: Opening the list looks at once, at most this often.
LOOK_EVERY_S = 30
OFFLINE_MIN_S = 2 * 60
OFFLINE_MAX_S = 30 * 60
#: Words in a workflow's name that say it deploys.
DEPLOY_WORDS = ("deploy", "release", "publish")

_SIGNAL_AT: Dict[str, float] = {}
_MERGE_NEXT: Dict[str, Tuple[float, float]] = {}
_OFFLINE: Dict[str, float] = {"until": 0.0, "wait": 0.0}
_PR_CACHE: Dict[str, Tuple[float, int, dict]] = {}
_CONTAINS: Dict[Tuple[str, str], bool] = {}
_NEW_WORK: Dict[Tuple[str, str], bool] = {}
_WRITING: Dict[str, threading.Thread] = {}
_WAKE = threading.Event()
_PASS_LOCK = threading.Lock()


def _server():
    from backend.web import server

    return server


def _now() -> float:
    return time.time()


def wake() -> None:
    """Ask for a pass soon (a person answered something)."""
    _WAKE.set()


def _info(msg: str, *args) -> None:
    try:
        from backend.log import log

        if log.InfoLog is not None:
            log.InfoLog.Printf(msg, *args)
    except Exception:  # noqa: BLE001
        pass


def _git(root: str, *args: str, timeout: float = 20.0) -> Tuple[int, str]:
    """``git -C root args`` → ``(returncode, stdout)``; ``(-1, "")`` when git
    could not be run. Never raises."""
    if not root or not os.path.isdir(root):
        return -1, ""
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(["git", "--no-optional-locks", "-C", root, *args]),
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except Exception:  # noqa: BLE001
        return -1, ""
    return cp.returncode, cp.stdout.decode("utf-8", "replace").strip()


def _iso(text) -> float:
    """An ISO time from GitHub → epoch seconds, or 0."""
    try:
        raw = str(text or "").strip()
        if not raw:
            return 0.0
        return datetime.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- #
# 1. Sync with the rows
# --------------------------------------------------------------------------- #
def _is_work_row(row: dict) -> bool:
    """A session whose branch is work: a git session on a branch, not a quiet
    check, not a checker, not a peer's shared folder, not a pending start."""
    if not isinstance(row, dict) or row.get("pending"):
        return False
    if not row.get("branch") or not row.get("lineage_id"):
        return False
    if row.get("quiet") or row.get("peer_share") or row.get("general"):
        return False
    if row.get("git_repo") is False:
        return False
    try:
        from backend.web.core import test_plans as _tp

        title = str(row.get("title") or "")
        plan = _tp.find_by_run_session(title)
        # A checker runs ANOTHER session's checklist. A live check run in
        # the work's own session (its plan is its own, and keeps it as
        # ``run_session`` after) leaves it work: else the work read closed
        # and a note's turn was never seen to end ("Sent back" for good).
        if plan and plan != title:
            return False
    except Exception:  # noqa: BLE001
        pass
    return True


def _repo_root(title: str) -> str:
    try:
        inst = _server().ENGINE.instances.get(title)
    except Exception:  # noqa: BLE001
        return ""
    if inst is None:
        return ""
    root = ""
    try:
        # Not ``GetGitWorktree()``: it raises until the start is done, and
        # the session's own folder must never be taken for its repository
        # (the project would look not set up, for good).
        root = inst._git_worktree.GetRepoPath() or ""
    except Exception:  # noqa: BLE001
        root = ""
    if not root and _started(inst):
        try:
            root = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001
            root = ""
    return _main_of(root)


def _started(inst) -> bool:
    try:
        return bool(inst.Started())
    except Exception:  # noqa: BLE001
        return True


def _main_of(root: str) -> str:
    """``root``, or its main checkout when it is a linked worktree (whose
    ``.git`` is a file)."""
    if root and os.path.isfile(os.path.join(root, ".git")):
        from backend.mcp import gitlocal

        return gitlocal.canonical_repo_root(root) or root
    return root


def _session_head(title: str) -> Tuple[str, str]:
    """An open session's worktree and its HEAD commit → ``(path, sha)``."""
    try:
        inst = _server().ENGINE.instances.get(title)
        wt = inst.GetWorktreePath() if inst is not None else ""
    except Exception:  # noqa: BLE001
        wt = ""
    if not wt:
        return "", ""
    code, sha = _git(wt, "rev-parse", "-q", "--verify", "HEAD^{commit}", timeout=5)
    return wt, (sha if code == 0 else "")


def _as_fn(given, default: Callable[[str], object]) -> Callable[[str], object]:
    if given is None:
        return default
    if isinstance(given, dict):
        blank = {_repo_root: "", _session_signal: {}}.get(default, ("", ""))
        return lambda t: given.get(t, blank)
    return given


def _session_signal(title: str) -> dict:
    """Whether an open session has work of its own → ``{"own": commits
    beyond its base, "dirty": uncommitted changes, "base": its base branch,
    "program", "made": the newest commit made on its branch that HEAD still
    has, when nothing is beyond the base (its work merged before anything
    noted it)}`` (``{}`` when it can't be read: nothing is concluded)."""
    try:
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
        if inst is None:
            return {}
        wt = inst.GetWorktreePath()
        if not wt or not os.path.isdir(wt):
            return {}
        base = srv._session_base_branch(inst)
        own = int(srv._commits_beyond_base(wt, base) or 0)
        made = ""
        if not own:
            # Nothing beyond the base: merged already, or never any work.
            # The branch's own commits tell them apart (git_ops).
            from backend.web.core import git_ops as _git_ops

            made = _git_ops._own_work_head(
                wt, since=_git_ops._created_ts(inst), base=str(base or "")
            )
        return {
            "own": own,
            "dirty": bool(srv._is_dirty(wt)),
            "base": str(base or ""),
            "program": str(getattr(inst, "Program", "") or ""),
            "made": made,
        }
    except Exception:  # noqa: BLE001
        return {}


def _closed_info(item: dict) -> dict:
    """How ``item``'s session ended → ``{"wiped": deleted with its branch}``
    (its Recently closed record; ``{}`` when none is found)."""
    try:
        srv = _server()
        best: dict = {}
        best_at = ""
        for entry in srv._load_recently_closed():
            data = entry.get("data") or {}
            same = str(data.get("lineage_id") or "") == item["id"] or (
                str(entry.get("title") or "") == item.get("title")
                and str(entry.get("branch") or "") == item.get("branch")
            )
            if same and str(entry.get("closed_at") or "") >= best_at:
                best, best_at = entry, str(entry.get("closed_at") or "")
        return {"wiped": bool(best.get("wiped"))} if best else {}
    except Exception:  # noqa: BLE001
        return {}


def _folder_dirty(path: str) -> bool:
    """Uncommitted changes in a (closed session's) folder."""
    if not path or not os.path.isdir(path):
        return False
    code, out = _git(path, "status", "--porcelain", timeout=10)
    return code == 0 and bool(out.strip())


def _cherry_new(root: str, head: str, upstream: str) -> Optional[bool]:
    """Whether ``head`` has a commit whose change ``upstream`` lacks (by
    patch, so a squash or a cherry-pick counts as in), ``None`` unknown."""
    code, out = _git(root, "cherry", upstream, head, timeout=20)
    if code != 0:
        return None
    return any(line.startswith("+") for line in out.splitlines())


def _worker_owns(item: dict, parent: Optional[dict]) -> Optional[bool]:
    """Whether a worker has commits of its own: not in its parent's last
    head and not on the live branch (``None``: can't tell)."""
    root = str(item.get("worktree") or item.get("repo_root") or "")
    head = str(item.get("head_sha") or "")
    if not root or not head or not os.path.isdir(root):
        return None
    for up in (str((parent or {}).get("head_sha") or ""),):
        if up:
            got = _cherry_new(root, head, up)
            if got is False:
                return False
    from backend.web.core import test_plans as _tp

    live = ""
    try:
        live = _tp.resolve_live_branch(str(item.get("repo_root") or root))
    except Exception:  # noqa: BLE001
        pass
    ref = _live_ref(str(item.get("repo_root") or root), live) if live else ""
    if not ref:
        return None
    return _cherry_new(root, head, ref)


def _watch_answer(item: dict, row: Optional[dict], now: float) -> None:
    """A note given to its agent (Something's wrong, Send it back): note when
    the agent works on it, and when its turn ended with no new commit
    (``finished_at``: the item is ``you`` again, with a card). ``row`` is
    None when its session just closed."""
    ans = item.get("answer") or {}
    if ans.get("op") != "wrong" or not ans.get("sent") or ans.get("stuck"):
        return
    if _wo._f(ans.get("finished_at")):
        return
    if row is not None:
        row = _wo.row_for(item, row)
    a = dict(ans)
    head = str(item.get("head_sha") or "")
    if not a.get("sent_head") and head:
        a["sent_head"] = head
    same = head == str(a.get("sent_head") or "")
    if row is None:
        if _wo._f(a.get("worked_at")) and same:
            a["finished_at"] = now
    elif _wo._row_working(row):
        a["worked_at"] = now
    elif not _wo._row_needs_you(row) and same:
        sent_at = _wo._f(a.get("sent_at"))
        since = _wo._f(row.get("activity_since"))
        short_turn = (
            a.get("told") == "sent"
            and not a.get("reopened")
            and sent_at
            and since > sent_at
            and now - since >= _wo.ANSWER_IDLE_S
        )
        if (
            _wo._f(a.get("worked_at"))
            or (sent_at and since >= sent_at + _wo.ANSWER_SETTLE_S)
            or short_turn
        ):
            a["finished_at"] = now
    if a != ans:
        item["answer"] = a


def _watching_notes(items: List[dict], now: float) -> bool:
    """A note just given to an open session whose agent hasn't been seen
    working on it yet: the passes look every few seconds, so a short turn is
    not missed (for :data:`work_open.WATCH_NOTE_S` at most)."""
    for item in items:
        ans = item.get("answer") or {}
        if ans.get("op") != "wrong" or not ans.get("sent"):
            continue
        if _wo._f(ans.get("worked_at")) or _wo._f(ans.get("finished_at")):
            continue
        if (
            item.get("session_open")
            and now - _wo._f(ans.get("sent_at")) < _wo.WATCH_NOTE_S
        ):
            return True
    return False


def sync(
    rows: List[dict],
    now: Optional[float] = None,
    roots=None,
    heads=None,
    signals=None,
    closed=None,
    dirty_of=None,
    owns=None,
) -> dict:
    """Bring the store in line with ``rows`` (the published session rows,
    this computer's and the others'). ``roots``: ``title -> repo root`` and
    ``heads``: ``title -> (worktree, HEAD sha)``, for tests (default: the
    engine's sessions). Returns ``{"added", "hinted", "closed"}`` counts.
    Writes the store once.

    A merge is NOT stamped here: a row's ``pr_merged`` only asks
    :func:`resolve_merge` to look now (``merge_hint_at``), which records the
    real merge time. The very first pass is the baseline.

    No work, no item: an open session's work signal (``signals``: title ->
    ``{"own", "dirty", "base", "program"}``) notes ``has_work``; a session
    closed with none (no commit beyond its base, no uncommitted change in its
    folder, no pull request) leaves the store. An agent's worker (``parent``
    whose branch is its base) is noted ``worker_of`` its parent; once the
    parent is gone it becomes its own item when it has commits of its own
    (``owns``), else it leaves. A session deleted with its branch
    (``closed``: item -> ``{"wiped"}``) is set aside, "You deleted it"
    (a worker's: no item). ``dirty_of``: folder -> uncommitted changes."""
    now = _now() if now is None else now
    root_of = _as_fn(roots, _repo_root)
    head_of = _as_fn(heads, _session_head)
    sig_of = _as_fn(signals, _session_signal)
    closed_of = (
        closed
        if callable(closed)
        else (
            (lambda i: (closed or {}).get(i["id"], {}))
            if closed is not None
            else _closed_info
        )
    )
    dirty_fn = (
        dirty_of
        if callable(dirty_of)
        else (
            (lambda p: bool((dirty_of or {}).get(p)))
            if dirty_of is not None
            else _folder_dirty
        )
    )
    owns_fn = (
        owns
        if callable(owns)
        else (
            (lambda i, p: (owns or {}).get(i["id"]))
            if owns is not None
            else _worker_owns
        )
    )
    local = [r for r in rows if isinstance(r, dict) and not r.get("device")]
    remote = [r for r in rows if isinstance(r, dict) and r.get("device")]
    stats = {"added": 0, "hinted": 0, "closed": 0, "dropped": 0}
    heads_now: Dict[str, Tuple[str, str]] = {}
    sigs: Dict[str, dict] = {}
    work_rows = [r for r in local if _is_work_row(r)]
    for row in work_rows:
        title = str(row.get("title") or "")
        try:
            got = head_of(title)
            heads_now[title] = tuple(got) if got else ("", "")  # type: ignore
        except Exception:  # noqa: BLE001
            heads_now[title] = ("", "")
        try:
            sigs[title] = dict(sig_of(title) or {})
        except Exception:  # noqa: BLE001
            sigs[title] = {}
    # What closing needs from outside the store (git, the closed records),
    # read before the one write.
    snap = _wo.read().get("items") or {}
    carried = {
        str(i["carried_to"]): iid
        for iid, i in snap.items()
        if i.get("carried_to") and not i.get("frozen")
    }
    # Nothing beyond its base any more is not "no work" when the work it had
    # landed in that base (a merge): its head is still that work, or has it.
    kept_work: Dict[str, bool] = {}
    for row in work_rows:
        title = str(row.get("title") or "")
        sig = sigs.get(title) or {}
        if not sig or int(sig.get("own") or 0) > 0 or sig.get("dirty"):
            continue
        prev = snap.get(carried.get(title) or str(row["lineage_id"])) or {}
        # Its work merged before a pass noted it: the commits made on its
        # branch are the work (judge 11, finding 2: the item vanished).
        wh = str(prev.get("work_head") or sig.get("made") or "")
        wt, sha = heads_now.get(title) or ("", "")
        if not wh:
            kept_work[title] = False
        elif wh == sha:
            kept_work[title] = True
        else:
            code, _ = (
                _git(wt, "merge-base", "--is-ancestor", wh, sha)
                if wt and sha
                else (1, "")
            )
            kept_work[title] = code == 0
    open_lids = set()
    for row in work_rows:
        open_lids.add(
            carried.get(str(row.get("title") or "")) or str(row["lineage_id"])
        )
    row_by_title = {str(r.get("title") or ""): r for r in work_rows}
    closing: Dict[str, dict] = {}
    owned: Dict[str, Optional[bool]] = {}
    for iid, item in snap.items():
        if item.get("remote") or item.get("frozen"):
            continue
        if item.get("session_open") and iid not in open_lids:
            info = {}
            try:
                info = dict(closed_of(item) or {})
            except Exception:  # noqa: BLE001
                info = {}
            if not info.get("wiped"):
                try:
                    info["dirty"] = bool(dirty_fn(str(item.get("worktree") or "")))
                except Exception:  # noqa: BLE001
                    info["dirty"] = False
            closing[iid] = info
        parent = str(item.get("worker_of") or "")
        gone = parent not in open_lids or iid in closing
        if parent and gone and not item.get("pr_url"):
            try:
                owned[iid] = owns_fn(item, snap.get(parent))
            except Exception:  # noqa: BLE001
                owned[iid] = None

    def apply(data):
        items = data.setdefault("items", {})
        ignored = data.setdefault("ignored", {})
        first = not _wo._f(data.get("baseline_at"))
        open_ids = set()
        for row in work_rows:
            lid = str(row["lineage_id"])
            title = str(row.get("title") or "")
            merged = bool(row.get("pr_merged"))
            if title in carried and carried[title] in items:
                # A new session carries this work on (its note could not
                # reach the old one): one item, one row.
                items[carried[title]]["carried_lid"] = lid
                lid = carried[title]
            if lid in ignored:
                continue
            item = items.get(lid)
            if item is None:
                if first and merged:
                    ignored[lid] = now
                    continue
                root = str(root_of(title) or "")
                item = {
                    "id": lid,
                    "created_at": now,
                    "repo_root": root,
                    "slug": _wo.project_key(root, str(row.get("repo") or "")),
                    "merged_at": 0.0,
                    "deploy": {},
                    "check": {},
                    "answer": {},
                }
                items[lid] = item
                stats["added"] += 1
            open_ids.add(lid)
            item.pop("remote", None)
            item["device"] = ""
            item["title"] = title
            item["task"] = str(row.get("task") or item.get("task") or "")[:2000]
            item["branch"] = str(row.get("branch") or "")
            item["repo"] = str(row.get("repo") or item.get("repo") or "")
            item["project"] = item["repo"] or _wo.project_name(item.get("slug") or "")
            if not item.get("repo_root"):
                item["repo_root"] = str(root_of(title) or "")
                item["slug"] = ""  # keyed by its name until now
            else:
                main = _main_of(str(item["repo_root"]))
                if main != item["repo_root"]:
                    item["repo_root"], item["slug"] = main, ""
            if not item.get("slug"):
                item["slug"] = _wo.project_key(item["repo_root"], item["repo"])
            pr = str(row.get("pr_url") or "")
            if pr and pr not in (item.get("old_prs") or []):
                if item.get("pr_url") and pr != item["pr_url"]:
                    # Another pull request: its state is asked afresh.
                    item["pr_state"] = ""
                    item["pr_closed_at"] = 0.0
                    item["merge_hint_at"] = now
                item["pr_url"] = pr
            wt, sha = heads_now.get(title) or ("", "")
            if sha:
                item["head_sha"] = sha
                item["worktree"] = wt
            item["session_open"] = True
            item["closed_at"] = 0.0
            item["seen_at"] = now
            _watch_answer(item, row, now)
            sig = sigs.get(title) or {}
            if sig:
                own = int(sig.get("own") or 0)
                item["own_commits"] = own
                item["dirty"] = bool(sig.get("dirty"))
                if own > 0 and sha:
                    item["work_head"] = sha
                elif sig.get("made") and not item.get("work_head"):
                    item["work_head"] = str(sig["made"])
                item["has_work"] = (
                    own > 0 or item["dirty"] or bool(kept_work.get(title))
                )
                if sig.get("program"):
                    item["program"] = str(sig["program"])
            parent_row = row_by_title.get(str(row.get("parent") or ""))
            if parent_row is not None and lid != carried.get(title):
                base = str(sig.get("base") or "")
                same_branch = bool(base) and base == str(parent_row.get("branch") or "")
                # A worker forks from its parent's branch; a separate one
                # (spawn_session separate=true) from the base branch.
                item["worker_of"] = (
                    str(parent_row.get("lineage_id") or "") if same_branch else ""
                )
            if merged and not _wo._f(item.get("merged_at")):
                if not _wo._f(item.get("merge_hint_at")):
                    stats["hinted"] += 1
                item["merge_hint_at"] = _wo._f(item.get("merge_hint_at")) or now
        for row in remote:
            lid = str(row.get("lineage_id") or "")
            if not lid or lid in open_ids or lid in ignored:
                continue
            work = row.get("work")
            item = items.get(lid)
            if not isinstance(work, dict) or not work.get("stage"):
                if item is not None and item.get("remote"):
                    item["remote"] = dict(item["remote"], seen_at=now)
                continue
            if item is None:
                item = {"id": lid, "created_at": now, "merged_at": 0.0}
                items[lid] = item
                stats["added"] += 1
            item["remote"] = {
                "stage": str(work.get("stage") or ""),
                "line": str(work.get("line") or ""),
                "seen_at": now,
            }
            item["device"] = str(row.get("device") or "")
            item["title"] = str(row.get("title") or "").split("::")[-1]
            item["branch"] = str(row.get("branch") or item.get("branch") or "")
            item["repo"] = str(row.get("repo") or item.get("repo") or "")
            item["project"] = item.get("project") or item["repo"]
            item["pr_url"] = str(row.get("pr_url") or item.get("pr_url") or "")
            item["session_open"] = True
            item["seen_at"] = now
        for lid in list(items):
            item = items[lid]
            if lid in open_ids or item.get("remote") or item.get("frozen"):
                continue
            if item.get("session_open"):
                item["session_open"] = False
                item["closed_at"] = now
                stats["closed"] += 1
                _watch_answer(item, None, now)
                info = closing.get(lid) or {}
                kept = (
                    item.get("pr_url")
                    or _wo._f(item.get("merged_at"))
                    or (item.get("answer") or {}).get("op")
                )
                if info.get("wiped"):
                    if item.get("worker_of") or not (
                        kept or item.get("has_work", True)
                    ):
                        items.pop(lid, None)
                        stats["dropped"] += 1
                        continue
                    item["deleted"] = True
                    item["set_aside_at"] = item.get("set_aside_at") or now
                    continue
                if "dirty" in info:
                    item["dirty"] = bool(info["dirty"])
                    if "has_work" in item:
                        item["has_work"] = (
                            int(item.get("own_commits") or 0) > 0
                            or item["dirty"]
                            or bool(item.get("has_work") and item.get("work_head"))
                        )
                if not kept and not item.get("has_work", True):
                    items.pop(lid, None)
                    stats["dropped"] += 1
                    continue
        for lid in list(items):
            item = items[lid]
            parent = str(item.get("worker_of") or "")
            if not parent or lid not in owned:
                continue
            if owned[lid] and parent not in open_ids:
                # Its parent is gone and it has commits of its own: its own
                # item now (nothing lost).
                item["worker_of"] = ""
                item["has_work"] = True
            elif owned[lid] is False and not item.get("session_open"):
                items.pop(lid, None)
                stats["dropped"] += 1
        _prune(items, now)
        if first:
            data["baseline_at"] = now

    _wo.mutate(apply)
    return stats


def _prune(items: dict, now: float) -> None:
    """Done work leaves after :data:`work_open.DONE_KEEP_S`. Nothing else is
    ever dropped here: work that never merged stays, saying its age."""
    for lid in list(items):
        item = items[lid]
        done_at = _wo._f(item.get("done_at"))
        if item.get("stage") == "done" and done_at and now - done_at > _wo.DONE_KEEP_S:
            items.pop(lid, None)


# --------------------------------------------------------------------------- #
# 2. The merge, found from the item
# --------------------------------------------------------------------------- #
_PR_RE = re.compile(r"github\.com/([^/\s]+)/([^/\s]+)/pull/(\d+)", re.I)


def _pr_parts(pr_url: str) -> Optional[Tuple[str, str, str]]:
    m = _PR_RE.search(str(pr_url or ""))
    if not m:
        return None
    repo = m.group(2)[:-4] if m.group(2).endswith(".git") else m.group(2)
    return m.group(1), repo, m.group(3)


async def _github(path: str) -> Tuple[int, object]:
    from backend.web.core import github_pr as _gh

    token = await _gh.api_token()
    if not token:
        return -1, "no GitHub token is set up"
    return await _gh._request("GET", path, token=token)


def _gh_view(pr_url: str) -> Tuple[int, dict]:
    """The ``gh`` rung: ``gh pr view <url>`` → ``(200, pr)`` / ``(0, {})``
    (could not ask) / ``(-1, {})`` (no gh)."""
    try:
        if not _server().gh_available():
            return -1, {}
    except Exception:  # noqa: BLE001
        return -1, {}
    try:
        cp = subprocess.run(
            [
                "gh",
                "pr",
                "view",
                pr_url,
                "--json",
                "state,mergedAt,closedAt,headRefOid,mergeCommit",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
    except Exception:  # noqa: BLE001
        return 0, {}
    if cp.returncode != 0:
        return 0, {}
    try:
        raw = json.loads(cp.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        return 0, {}
    state = str(raw.get("state") or "").lower()
    return 200, {
        "state": state if state in ("open", "closed", "merged") else "open",
        "merged_at": _iso(raw.get("mergedAt")),
        "closed_at": _iso(raw.get("closedAt")),
        "head_sha": str(raw.get("headRefOid") or ""),
        "merge_sha": str((raw.get("mergeCommit") or {}).get("oid") or ""),
    }


async def pr_by_url(pr_url: str, now: Optional[float] = None) -> Tuple[int, dict]:
    """A pull request's state by its address → ``(status, pr)``. ``pr`` is
    ``{"state": "open"|"closed"|"merged", "merged_at", "closed_at",
    "head_sha", "merge_sha"}``. ``status`` 200 answered, 0 GitHub could not
    be reached, -1 nothing to ask with. GitHub's API with the person's token,
    else ``gh``; an answer is kept a few minutes."""
    now = _now() if now is None else now
    hit = _PR_CACHE.get(pr_url)
    if hit and hit[0] > now:
        return hit[1], hit[2]
    parts = _pr_parts(pr_url)
    if parts is None:
        return -1, {}
    status, data = await _github("/repos/%s/%s/pulls/%s" % parts)
    pr: dict = {}
    if status == 200 and isinstance(data, dict):
        merged_at = _iso(data.get("merged_at"))
        state = str(data.get("state") or "open")
        pr = {
            "state": (
                "merged" if merged_at else ("closed" if state == "closed" else "open")
            ),
            "merged_at": merged_at,
            "closed_at": _iso(data.get("closed_at")),
            "head_sha": str((data.get("head") or {}).get("sha") or ""),
            "merge_sha": str(data.get("merge_commit_sha") or "") if merged_at else "",
        }
    elif status in (-1, 401, 403):
        status, pr = await asyncio.to_thread(_gh_view, pr_url)
    elif status != 0:
        status = 0 if status >= 500 else -1
    if status in (0, 200):
        _PR_CACHE[pr_url] = (now + MERGE_EVERY_S, status, pr)
    return status, pr


def _live_ref(root: str, live: str) -> str:
    """``origin/<live>`` when this repository has it, else the local branch,
    else ""."""
    for ref in ("origin/%s" % live, live):
        if (
            live
            and _git(root, "rev-parse", "-q", "--verify", ref + "^{commit}", timeout=5)[
                0
            ]
            == 0
        ):
            return ref
    return ""


def _contained(root: str, sha: str, ref: str) -> Optional[bool]:
    code, _out = _git(root, "merge-base", "--is-ancestor", sha, ref, timeout=10)
    if code == 0:
        return True
    if code == 1:
        return False
    return None


def git_merge(item: dict, fetch: bool = True) -> dict:
    """The merge by the branch's commit, for work with no pull request to
    ask → ``{"merged_at", "merge_sha", "merged_head"}``, ``{"off_live":
    True}`` while its work is not on the live branch, or ``{}``. Blocking.

    Ancestry finds a merge commit and a fast-forward (the time is when the
    commit reached the live branch's mainline); the content test finds a
    squash. Only work seen OFF the live branch first counts: a branch with no
    commits of its own is on it from the start and is not a merge (commits
    of its own beyond its base, ``own_commits``, were off it too).
    ``fetch`` False: the refs this computer has, no network (the local
    watch, :func:`watch_refs`)."""
    from backend.web.core import test_plans as _tp

    root = str(item.get("repo_root") or "")
    head = str(item.get("head_sha") or "") or _local_sha(item)
    if not root or not head:
        return {}
    live = _tp.resolve_live_branch(root)
    if fetch:
        try:
            _tp.fetch_all_heads(root)
        except Exception:  # noqa: BLE001 — offline: the refs we have
            pass
    ref = _live_ref(root, live)
    if not ref:
        return {}
    on = _contained(root, head, ref)
    if on is False:
        shipped = False
        # Off the live branch now, and its commits were its own: a squash
        # made before any look counts too (judge 11, finding 2).
        if (
            item.get("off_live")
            or int(item.get("own_commits") or 0) > 0
            or item.get("work_head")
        ):
            # A squash: the change is there, its commits are not. A
            # repository with no remote is looked at on its own live branch.
            try:
                shipped = _tp.probe_content_shipped(
                    root,
                    head,
                    live,
                    ref="" if ref.startswith("origin/") else "refs/heads/" + ref,
                )
            except Exception:  # noqa: BLE001
                shipped = False
        if not shipped:
            return {"off_live": True}
        code, tip = _git(root, "rev-parse", ref, timeout=5)
        _c, at = _git(root, "log", "-1", "--format=%ct", ref, timeout=5)
        return {
            "merged_at": _wo._f(at) or _now(),
            "merge_sha": tip if code == 0 else "",
            "merged_head": head,
        }
    # Work merged before anything saw it off the live branch: commits made
    # on its branch (``work_head``, core.git_ops) were off it, so it counts.
    seen_off = (
        item.get("off_live")
        or int(item.get("own_commits") or 0) > 0
        or bool(item.get("work_head"))
    )
    if on is None or not seen_off:
        return {}
    try:
        landing, at = _tp._landed_on(root, head, ref)
    except Exception:  # noqa: BLE001
        landing, at = head, 0.0
    return {
        "merged_at": _wo._f(at) or _now(),
        "merge_sha": str(landing or head),
        "merged_head": head,
    }


#: How often the live branches' refs on this computer are looked at (one
#: ``git for-each-ref`` per repository with unmerged work; no network).
REF_EVERY_S = 5.0
#: How long a repository's live branch name is kept between looks.
LIVE_NAME_S = 60.0
_REF_TIPS: Dict[str, str] = {}
_LIVE_NAME: Dict[str, Tuple[float, str]] = {}
#: Items whose repository's live branch moved here: looked at on the next
#: pass, locally, past the network look's wait.
_REF_MOVED: set = set()
#: The items each repository's watch has looked at (repo root → ids).
_REF_SEEN: Dict[str, set] = {}


def _live_name(root: str, now: float) -> str:
    got = _LIVE_NAME.get(root)
    if got and now - got[0] < LIVE_NAME_S:
        return got[1]
    from backend.web.core import test_plans as _tp

    live = _tp.resolve_live_branch(root) or ""
    _LIVE_NAME[root] = (now, live)
    return live


def refs_moved(items: Optional[List[dict]] = None, now: Optional[float] = None) -> set:
    """The unmerged items whose repository's live branch moved on this
    computer since the last look (a merge by hand, a pull): read from the
    refs (``refs/heads/<live>``, ``refs/remotes/origin/<live>``), one git
    call per repository, no network. An item it has not watched before is
    in too, once (its merge may have come first). Never raises."""
    now = _now() if now is None else now
    try:
        items = _wo.all_items() if items is None else items
    except Exception:  # noqa: BLE001
        return set()
    by_id = {i["id"]: i for i in items}
    roots: Dict[str, List[str]] = {}
    for i in items:
        root = str(i.get("repo_root") or "")
        if (
            not root
            or i.get("remote")
            or i.get("frozen")
            or _wo._f(i.get("merged_at"))
            or (_wo._f(i.get("set_aside_at")) and not _wo.pr_still_open(i, 0.0))
            or not _wo.visible(i, by_id)
        ):
            continue
        roots.setdefault(root, []).append(i["id"])
    moved: set = set()
    for root, ids in roots.items():
        try:
            live = _live_name(root, now)
            if not live:
                continue
            code, out = _git(
                root,
                "for-each-ref",
                "--format=%(refname) %(objectname)",
                "refs/heads/" + live,
                "refs/remotes/origin/" + live,
                timeout=5,
            )
        except Exception:  # noqa: BLE001
            continue
        if code != 0:
            continue
        before = _REF_TIPS.get(root)
        _REF_TIPS[root] = out
        seen = _REF_SEEN.get(root) or set()
        _REF_SEEN[root] = set(ids)
        if before is not None and before != out:
            moved.update(ids)
        else:
            # Work it hasn't watched yet gets one local look too: merged
            # just before its item appeared, or while MindFlock was down,
            # the tip had already moved (seen in the scratch app).
            moved.update(set(ids) - seen)
    for root in list(_REF_TIPS):
        if root not in roots:
            _REF_TIPS.pop(root, None)
            _REF_SEEN.pop(root, None)
    return moved


#: Each local work row's last (stage, committed files) seen by the watch.
_ROW_SIG: Dict[str, tuple] = {}


def rows_moved(rows: Optional[List[dict]] = None) -> bool:
    """Whether a session's row moved since the last look in a way open work
    must see now: a session with a branch it has no item for yet, or one
    whose stage changed (a first commit, a push). Read from the published
    rows in memory: no git (the lead, live-round: work merged within a
    minute of its first commit was looked at only on the next pass)."""
    try:
        if rows is None:
            from backend.web.core import events as _events

            rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        return False
    items: Optional[dict] = None
    moved = False
    seen = set()
    for r in rows:
        lid = str(r.get("lineage_id") or "")
        if not lid or r.get("device") or r.get("pending") or not r.get("branch"):
            continue
        if r.get("quiet") or r.get("general") or r.get("git_repo") is False:
            continue
        seen.add(lid)
        d = r.get("diff_stat") if isinstance(r.get("diff_stat"), dict) else {}
        sig = (str(r.get("stage") or ""), int(d.get("files") or 0))
        before = _ROW_SIG.get(lid)
        _ROW_SIG[lid] = sig
        if before is None:
            # New to the watch: due only when open work has no item for it
            # and it has something of its own (a commit, a change).
            if sig[0] not in ("", "agent") or sig[1]:
                if items is None:
                    try:
                        items = _wo.read().get("items") or {}
                    except Exception:  # noqa: BLE001
                        items = {}
                moved = moved or lid not in items
        elif before[0] != sig[0] or bool(before[1]) != bool(sig[1]):
            # Its stage, or its first change: never each file an agent
            # touches (a busy fleet would keep open work looking all day).
            moved = True
    for lid in list(_ROW_SIG):
        if lid not in seen:
            _ROW_SIG.pop(lid, None)
    return moved


def watch_refs() -> bool:
    """The local watch (between passes, every :data:`REF_EVERY_S`): when a
    live branch moved, its items are looked at on a pass now; when a
    session's row moved (:func:`rows_moved`), a pass notes it now → whether
    one is due. Blocking; never raises."""
    moved = refs_moved()
    rows = rows_moved()
    if not moved and not rows:
        return False
    _REF_MOVED.update(moved)
    wake()
    return True


async def nap(seconds: float) -> bool:
    """Sleep ``seconds``, watching the live branches' refs every
    :data:`REF_EVERY_S`; back early (True) when one moved, so a merge made
    on this computer is seen within seconds (judge 10, daily 4: "Ready to
    review" stayed five minutes after a merge by hand)."""
    end = time.monotonic() + max(0.0, seconds)
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return False
        await asyncio.sleep(min(REF_EVERY_S, left))
        if _WAKE.is_set():
            # Asked for a pass (an action, a Yes on merged work): within
            # seconds, not at the next minute (judge 11, finding 2).
            return True
        try:
            if await asyncio.to_thread(watch_refs):
                return True
        except Exception:  # noqa: BLE001 — the loop must never die
            pass


def _local_sha(item: dict) -> str:
    """The work's head commit from its repository's branch (a closed
    session's), or ""."""
    root = str(item.get("repo_root") or "")
    branch = str(item.get("branch") or "")
    if not root or not branch:
        return ""
    try:
        from backend.web.core import landing as _landing

        return _landing.head_of(root, _landing.branch_ref(root, branch))
    except Exception:  # noqa: BLE001
        return ""


def _offline(now: float) -> bool:
    return now < _OFFLINE["until"]


def _went_offline(now: float) -> None:
    wait = min(OFFLINE_MAX_S, max(OFFLINE_MIN_S, _OFFLINE["wait"] * 2))
    _OFFLINE.update(until=now + wait, wait=wait)


def _back_online() -> None:
    _OFFLINE.update(until=0.0, wait=0.0)


def _merge_later(iid: str, now: float, changed: bool, has_pr: bool = False) -> None:
    last = _MERGE_NEXT.get(iid, (0.0, 0.0))[1]
    cap = MERGE_EVERY_PR_MAX_S if has_pr else MERGE_EVERY_MAX_S
    wait = MERGE_EVERY_S if changed or not last else min(cap, last * 2)
    _MERGE_NEXT[iid] = (now + wait, wait)


_LOOK = {"at": 0.0, "due": False}


def look_now(now: Optional[float] = None) -> bool:
    """The person opened the list: look at every open pull request at once
    (past the rate and the cache) on a pass now, at most every
    :data:`LOOK_EVERY_S`. → whether a look was asked."""
    now = _now() if now is None else now
    if now - _LOOK["at"] < LOOK_EVERY_S:
        return False
    _LOOK["at"] = now
    _LOOK["due"] = True
    wake()
    return True


async def resolve_merge(item: dict, now: Optional[float] = None) -> dict:
    """Whether ``item`` merged, from the item → the fields to store
    (``merged_at`` the REAL merge time, ``merge_sha``, ``merged_head``,
    ``pr_state``, ``pr_closed_at``, ``off_live``), or ``{}`` (nothing known
    yet). Its pull request by its address first, else its commit on the live
    branch (:func:`git_merge`). Never raises."""
    now = _now() if now is None else now
    pr_url = str(item.get("pr_url") or "")
    out: dict = {}
    if pr_url and not _offline(now):
        status, pr = await pr_by_url(pr_url, now)
        if status == 0:
            _went_offline(now)
        elif status == 200:
            _back_online()
            # It answered: its state is believed over a row's hint.
            out["_answered"] = True
            if pr.get("state") == "merged":
                return {
                    "merged_at": pr.get("merged_at") or now,
                    "merge_sha": pr.get("merge_sha") or "",
                    "merged_head": pr.get("head_sha") or item.get("head_sha") or "",
                    "pr_state": "merged",
                }
            if pr.get("state") == "closed":
                out.update(pr_state="closed", pr_closed_at=pr.get("closed_at") or now)
            elif item.get("pr_state") == "closed":
                out.update(pr_state="open", pr_closed_at=0.0)
    got = await asyncio.to_thread(git_merge, item)
    if got.get("merged_at"):
        return dict(got, pr_state="merged")
    if got.get("off_live") and not item.get("off_live"):
        out["off_live"] = True
    return out


async def _resolve_merges(
    items: List[dict], now: float, budget: int, look: bool = False
) -> int:
    """Look for the merge of up to ``budget`` unmerged items (those a row
    hinted first) → how many were asked. ``look``: the person opened the
    list: every item with a pull request is asked now, past the rate and the
    cache."""
    by_id = {i["id"]: i for i in items}
    todo = [
        i
        for i in items
        if not i.get("remote")
        and not i.get("frozen")
        and not _wo._f(i.get("merged_at"))
        # A deleted session's open pull request is still watched: it can
        # merge (or close) without its session.
        and (not _wo._f(i.get("set_aside_at")) or _wo.pr_still_open(i, 0.0))
        and _wo.visible(i, by_id)
    ]
    if look:
        for i in todo:
            if i.get("pr_url"):
                _MERGE_NEXT.pop(i["id"], None)
                _PR_CACHE.pop(str(i["pr_url"]), None)
        budget = max(budget, sum(1 for i in todo if i.get("pr_url")))
    todo.sort(key=lambda i: (-_wo._f(i.get("merge_hint_at")), _wo._f(i.get("seen_at"))))
    # Their live branch moved here (watch_refs): looked at now, locally, past
    # the network look's wait and outside its budget.
    local = set(_REF_MOVED)
    _REF_MOVED.difference_update(local)
    for item in todo:
        if item["id"] not in local:
            continue
        got = await asyncio.to_thread(git_merge, item, False)
        if got.get("merged_at"):
            _record_merge(item, dict(got, pr_state="merged"), now)
            _MERGE_NEXT.pop(item["id"], None)
        elif got.get("off_live") and not item.get("off_live"):
            _store_item(item["id"], off_live=True)
    todo = [i for i in todo if not (i["id"] in local and _merged_now(i["id"]))]
    asked = 0
    for item in todo:
        if asked >= budget:
            break
        hinted = _wo._f(item.get("merge_hint_at"))
        nxt = _MERGE_NEXT.get(item["id"])
        if (
            nxt is not None
            and now < nxt[0]
            and not (hinted and hinted >= nxt[0] - nxt[1])
        ):
            continue
        asked += 1
        got = await resolve_merge(item, now)
        answered = bool(got.pop("_answered", False))
        _merge_later(item["id"], now, bool(got), bool(item.get("pr_url")))
        if got.get("merged_at"):
            _record_merge(item, got, now)
        elif hinted and not answered:
            # Its row read its pull request merged (gh) and nothing here
            # could answer otherwise (no pull request state came back: no
            # token, offline): the row's fact is the one fact, so every
            # place agrees (judge 10, daily 7: "Landed" in one place, "Not
            # merged yet" in another). The time it was seen is the best
            # there is.
            _record_merge(item, {"merged_at": hinted, "pr_state": "merged"}, now)
        elif got:
            _store_item(item["id"], **got)
    return asked


def _merged_now(iid: str) -> bool:
    item = _wo.get(iid) or {}
    return bool(_wo._f(item.get("merged_at")))


def _record_merge(item: dict, got: dict, now: float) -> None:
    """Store a found merge. One older than the baseline is work finished
    before the update: it leaves the list (remembered in ``ignored``)."""

    def apply(data):
        items = data.get("items") or {}
        cur = items.get(item["id"])
        if cur is None:
            return
        base = _wo._f(data.get("baseline_at"))
        if base and _wo._f(got.get("merged_at")) < base and not cur.get("round"):
            items.pop(item["id"], None)
            data.setdefault("ignored", {})[item["id"]] = now
            return
        cur.update(got)
        cur["merge_hint_at"] = 0.0

    _wo.mutate(apply)


# --------------------------------------------------------------------------- #
# 3. A new round
# --------------------------------------------------------------------------- #
def has_new_work(item: dict) -> bool:
    """Whether the session has commits beyond its merged head that are not on
    the live branch and change something the live branch does not have.
    Compares commits, so a passing glitch in a row's ``pr_merged`` never
    starts a round. Blocking; cached per (merged head, head)."""
    head = str(item.get("head_sha") or "")
    merged_head = str(item.get("merged_head") or "")
    if not head or not merged_head or head == merged_head:
        return False
    key = (merged_head, head)
    if key in _NEW_WORK:
        return _NEW_WORK[key]
    root = str(item.get("worktree") or item.get("repo_root") or "")
    from backend.web.core import test_plans as _tp

    ref = _live_ref(root, _tp.resolve_live_branch(str(item.get("repo_root") or root)))
    args = ["rev-list", "--count", head, "^" + merged_head]
    if ref:
        args.append("^" + ref)
    code, count = _git(root, *args, timeout=10)
    if code != 0:
        return False  # unknown: never a round on a guess
    new = int(count or 0) > 0
    if new and ref:
        code, _o = _git(root, "diff", "--quiet", ref, head, timeout=10)
        new = code == 1
    _NEW_WORK[key] = new
    return new


def _new_rounds(items: List[dict], now: float) -> int:
    n = 0
    by_id = {i["id"]: i for i in items}
    for item in items:
        if item.get("remote") or item.get("frozen") or not item.get("session_open"):
            continue
        if not _wo.visible(item, by_id):
            continue
        if not _wo._f(item.get("merged_at")):
            continue
        if not has_new_work(item):
            continue
        n += 1

        def apply(data, iid=item["id"]):
            cur = (data.get("items") or {}).get(iid)
            if cur is None:
                return
            old = list(cur.get("old_prs") or [])
            if cur.get("pr_url"):
                old.append(cur["pr_url"])
            _wo.close_round(data, cur, now)
            cur["old_prs"] = old[-5:]
            cur["pr_url"] = ""
            cur["off_live"] = True

        _wo.mutate(apply)
        _MERGE_NEXT.pop(item["id"], None)
    return n


# --------------------------------------------------------------------------- #
# 4. The deploy
# --------------------------------------------------------------------------- #
def _host_ok(host: str, typed_host: str) -> bool:
    """A redirect may go to a public address, or back to the host the person
    typed (which may be private: they chose it)."""
    if host.lower() == typed_host.lower():
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if not ip.is_global:
            return False
    return bool(infos)


class _Guarded(urllib.request.HTTPRedirectHandler):
    def __init__(self, typed_host: str):
        self.typed_host = typed_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme not in ("http", "https") or not _host_ok(
            parts.hostname or "", self.typed_host
        ):
            raise urllib.error.URLError("redirected somewhere not allowed")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_version(url: str) -> Tuple[int, str]:
    """GET the project's version address → ``(status, first bytes as text)``;
    ``(0, why)`` when it could not be read. http(s) only; the address the
    person typed may be private, a redirect elsewhere must be public; short
    timeout; at most :data:`URL_MAX_BYTES` read."""
    parts = urllib.parse.urlsplit(str(url or ""))
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return 0, "the version address must start with http"
    opener = urllib.request.build_opener(_Guarded(parts.hostname))
    req = urllib.request.Request(url, headers={"User-Agent": "MindFlock"})
    try:
        with opener.open(req, timeout=URL_TIMEOUT_S) as resp:
            body = resp.read(URL_MAX_BYTES)
            return int(resp.status or 200), body.decode("utf-8", "replace")
    except urllib.error.HTTPError as err:
        return int(err.code or 0) or 0, "it answered %s" % err.code
    except Exception as err:  # noqa: BLE001 — a fetch never breaks the pass
        return 0, str(getattr(err, "reason", "") or err)[:200]


def shows_commit(text: str, sha: str) -> bool:
    """Whether the version address's answer names commit ``sha`` (its full
    id, or its first 7 or more characters as a word)."""
    sha = str(sha or "").strip().lower()
    if len(sha) < 7:
        return False
    low = str(text or "").lower()
    if sha in low:
        return True
    for m in re.finditer(r"[0-9a-f]{7,40}", low):
        tok = m.group(0)
        if sha.startswith(tok):
            return True
    return False


def shown_commits(text: str) -> List[str]:
    """The commit ids an answer names (7 to 40 hex characters as a word),
    longest first, at most five."""
    found = []
    for m in re.finditer(
        r"(?<![0-9a-f])[0-9a-f]{7,40}(?![0-9a-f])", str(text or "").lower()
    ):
        tok = m.group(0)
        if tok not in found:
            found.append(tok)
    found.sort(key=len, reverse=True)
    return found[:5]


async def contains(root: str, slug: str, ours: str, theirs: str) -> bool:
    """Whether commit ``theirs`` has commit ``ours`` (it is ours, or later and
    built on it): the repository's own history after a fetch, else GitHub's
    compare. Cached."""
    ours, theirs = str(ours or "").lower(), str(theirs or "").lower()
    if not ours or not theirs:
        return False
    if theirs.startswith(ours) or ours.startswith(theirs):
        return True
    key = (ours, theirs)
    if key in _CONTAINS:
        return _CONTAINS[key]
    answer: Optional[bool] = None
    if root:

        def local() -> Optional[bool]:
            have = _git(root, "cat-file", "-e", theirs + "^{commit}", timeout=5)[0] == 0
            if not have:
                try:
                    from backend.web.core import test_plans as _tp

                    _tp.fetch_all_heads(root)
                except Exception:  # noqa: BLE001
                    pass
            return _contained(root, ours, theirs)

        answer = await asyncio.to_thread(local)
    if answer is None and "/" in slug:
        status, data = await _github("/repos/%s/compare/%s...%s" % (slug, ours, theirs))
        if status == 200 and isinstance(data, dict):
            answer = str(data.get("status") or "") in ("ahead", "identical")
    if answer is not None:
        _CONTAINS[key] = answer
    return bool(answer)


def _deploy_named(name: str, want: str) -> bool:
    low = str(name or "").lower()
    if want:
        return low == want.lower()
    return any(w in low for w in DEPLOY_WORDS)


async def github_deploy(
    slug: str, sha: str, root: str = "", deploy_name: str = "", live: str = ""
) -> Tuple[str, str]:
    """GitHub's word on the deploy of ``sha`` → ``("seen"|"waiting"|"failed",
    why)``. A deploy of a LATER commit that has ours counts (ours is live).

    Its deployments first (the environment the project named, else every
    one), newest first, each by its newest status. With none: the workflow
    the project named, else the runs whose name says deploy, release or
    publish, on the live branch, newest first; ordinary CI finishing is not
    a deploy. A run cancelled because a newer one replaced it is not a
    failure. ``why`` names what was believed."""
    if "/" not in slug or not sha:
        return "waiting", "no GitHub repo or commit to ask about"
    path = "/repos/%s/deployments?per_page=20" % slug
    if deploy_name:
        path += "&environment=%s" % urllib.parse.quote(deploy_name)
    status, data = await _github(path)
    if status == 0:
        return "waiting", str(data or "GitHub could not be reached")[:200]
    deps = (
        [d for d in data if isinstance(d, dict) and d.get("id")]
        if (status == 200 and isinstance(data, list))
        else []
    )
    if not deploy_name:
        prod_envs = [
            d
            for d in deps
            if str(d.get("environment") or "").lower() in ("production", "prod", "live")
        ]
        deps = prod_envs or deps
    pending = ""
    for dep in deps[:10]:
        dsha = str(dep.get("sha") or "")
        if not await contains(root, slug, sha, dsha):
            continue
        st, statuses = await _github(
            "/repos/%s/deployments/%s/statuses?per_page=1" % (slug, dep["id"])
        )
        env = str(dep.get("environment") or "the deployment")
        state = (
            str((statuses[0] or {}).get("state") or "")
            if st == 200 and isinstance(statuses, list) and statuses
            else ""
        )
        mine = dsha.lower().startswith(sha.lower()[:7])
        what = "%s deployed %s" % (env, dsha[:7]) + (
            "" if mine else ", which has %s" % sha[:7]
        )
        if state == "success":
            return "seen", what
        if state in ("failure", "error") and not pending:
            desc = str((statuses[0] or {}).get("description") or "")
            return "failed", "%s failed%s" % (env, ": " + desc if desc else "")
        if state in ("inactive",):
            continue
        pending = pending or "%s is deploying %s" % (env, dsha[:7])
    if pending:
        return "waiting", pending
    params = "per_page=30"
    if live:
        params += "&branch=%s" % urllib.parse.quote(live)
    status, data = await _github("/repos/%s/actions/runs?%s" % (slug, params))
    if status == 0:
        return "waiting", str(data or "GitHub could not be reached")[:200]
    if status != 200 or not isinstance(data, dict):
        return "waiting", (
            "GitHub answered %s" % status if status > 0 else str(data or "")[:200]
        )
    runs = [r for r in data.get("workflow_runs") or [] if isinstance(r, dict)]
    chosen = [r for r in runs if _deploy_named(r.get("name") or "", deploy_name)]
    if not chosen:
        if deploy_name:
            return "waiting", "no run of %s on GitHub yet" % deploy_name
        return "waiting", (
            "no workflow here says deploy, release or publish; name the one "
            "that deploys, or choose minutes or a version address"
        )
    chosen.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)
    newer_running = False
    for run in chosen:
        rsha = str(run.get("head_sha") or "")
        if not await contains(root, slug, sha, rsha):
            continue
        name = str(run.get("name") or "the deploy workflow")
        what = "%s for %s" % (name, rsha[:7])
        if str(run.get("status") or "") != "completed":
            newer_running = True
            continue
        concl = str(run.get("conclusion") or "")
        if concl == "success":
            return "seen", "%s finished (believed: %s)" % (what, name)
        if concl in ("cancelled", "skipped", "neutral", "stale"):
            continue  # replaced by a newer run, or never meant to deploy
        if concl in ("failure", "timed_out", "startup_failure") and not newer_running:
            return "failed", "%s failed (believed: %s)" % (what, name)
    if newer_running:
        return "waiting", "%s is still running" % (
            chosen[0].get("name") or "the deploy"
        )
    return "waiting", "%s has not run for %s yet" % (
        chosen[0].get("name") or "the deploy workflow",
        sha[:7],
    )


async def deploy_signal(item: dict, prod: dict, now: float) -> Tuple[str, str]:
    """Whether ``item``'s deploy is seen, by the project's own choice →
    ``("seen"|"waiting"|"failed", why)``."""
    ready = str(prod.get("ready") or "minutes")
    if ready == "minutes":
        due = _wo._f(item.get("merged_at")) + int(prod.get("minutes") or 0) * 60
        if now >= due:
            return "seen", "%d minutes passed" % int(prod.get("minutes") or 0)
        return "waiting", ""
    sha = str(item.get("merge_sha") or "")
    if not sha:
        return "waiting", "the merged commit is not known yet"
    root = str(item.get("repo_root") or "")
    slug = str(item.get("slug") or "")
    if ready == "github":
        live = ""
        try:
            from backend.web.core import test_plans as _tp

            live = _tp.resolve_live_branch(root) if root else ""
        except Exception:  # noqa: BLE001
            live = ""
        return await github_deploy(
            slug, sha, root, str(prod.get("deploy_name") or ""), live
        )
    status, text = await asyncio.to_thread(
        fetch_version, str(prod.get("version_url") or "")
    )
    if status == 0:
        return "waiting", "the version address could not be read: %s" % text
    if status == 200:
        if shows_commit(text, sha):
            return "seen", "the version address shows %s" % sha[:7]
        for shown in shown_commits(text):
            if await contains(root, slug, sha, shown):
                return "seen", "the version address shows %s, which has %s" % (
                    shown[:7],
                    sha[:7],
                )
    return "waiting", "the version address does not show %s yet" % sha[:7]


# --------------------------------------------------------------------------- #
# 5. The live check
# --------------------------------------------------------------------------- #
def live_plan_id(item: dict) -> str:
    """The id of the checklist open work writes for a piece of work whose
    session has none: its own, never a session's title."""
    return "live-check-%s" % re.sub(r"[^A-Za-z0-9_-]", "", item["id"])[:40]


def _steps(plan: Optional[dict]) -> list:
    return [s for s in (plan or {}).get("steps") or [] if isinstance(s, dict)]


def _plan_for(item: dict) -> Tuple[str, str, bool]:
    """The test plan the live check runs on → ``(plan id, why not, needs
    writing)``. Blocking.

    The one already noted; the session's own on this branch, or the one
    covering the branch; while the session is open, its self-verify plan
    (its agent writes the steps as it checks); otherwise a plan of open
    work's own (:func:`live_plan_id`) on the merged commit, to be WRITTEN
    from the merged change by the existing generator."""
    from backend.web.core import test_plans as _tp

    pid = str((item.get("check") or {}).get("plan") or "")
    if pid and _tp.get(pid) is not None:
        return pid, "", not _steps(_tp.get(pid)) and not item.get("session_open")
    title = str(item.get("title") or "")
    root = str(item.get("repo_root") or "")
    branch = str(item.get("branch") or "")
    plan = _tp.get(title) if title else None
    if plan is not None and plan.get("branch") == branch:
        return title, "", not _steps(plan) and not item.get("session_open")
    owner = ""
    if root and branch:
        try:
            owner = _tp.owner_for_branch(title, root, branch) or ""
        except Exception:  # noqa: BLE001
            owner = ""
    if owner and _tp.get(owner) is not None:
        return owner, "", not _steps(_tp.get(owner)) and not item.get("session_open")
    if item.get("session_open") and title:
        from backend.web.core import test_plans_driver as _tpd

        try:
            got, why = _tpd._ensure_verify_plan(title)
        except Exception as err:  # noqa: BLE001
            got, why = "", str(err)
        if got:
            return got, "", False
    if not root or not os.path.isdir(root):
        return "", "its repository is not on this computer", False
    sha = str(
        item.get("merge_sha") or item.get("merged_head") or item.get("head_sha") or ""
    )
    if not sha:
        return "", "the merged commit is not known", False
    pid = live_plan_id(item)
    if _tp.get(pid) is None:
        made = _tp.ensure_plan_for(
            pid,
            branch or "merged",
            sha,
            root,
            _tp.resolve_live_branch(root),
            intent=str(item.get("task") or ""),
        )
        if made is None and _tp.get(pid) is None:
            return "", "a checklist could not be made for it", False
        # The due loop never announces this one to the phone: open work's
        # own card speaks for it.
        try:
            _tp.mark_notified(pid)
        except Exception:  # noqa: BLE001
            pass
    return pid, "", not _steps(_tp.get(pid))


def _write_plan(pid: str) -> None:
    """Write a plan's steps from the merged change, on a thread of its own
    (the generator asks a CLI and may take minutes)."""
    from backend.web.core import test_plans as _tp

    def run():
        try:
            _tp.generate(pid)
        except Exception as err:  # noqa: BLE001 — generate never raises; belt
            _info("open work: writing %s failed (%s)", pid, err)

    t = threading.Thread(target=run, name="work-open-write-%s" % pid, daemon=True)
    _WRITING[pid] = t
    t.start()


def check_notes(prod: dict) -> str:
    where = str(prod.get("where") or "").strip()
    head = ("It runs at: %s. " % where) if where else ""
    return (head + LOOK_ONLY)[:2000]


def _no_check(reason: str, now: float, **extra) -> dict:
    reason = str(reason or "nothing to check with").strip().rstrip(".")
    return dict(
        extra, state="unchecked", detail="%s%s." % (_wo.LINE_NO_CHECK, reason), at=now
    )


async def start_check(item: dict, prod: dict) -> dict:
    """Start the live check of ``item`` → the ``check`` record to store: a
    running check, a checklist being written (``writing``), or, only when it
    really could not, "No live check ran: <why>"."""
    now = _now()
    pid, why, needs_writing = await asyncio.to_thread(_plan_for, item)
    if not pid:
        return _no_check(why, now)
    if needs_writing:
        from backend.web.core import test_plans as _tp

        plan = _tp.get(pid) or {}
        if plan.get("state") == "failed":
            return _no_check(
                "its checklist could not be written: %s"
                % (str(plan.get("error") or "the writer failed")),
                now,
                plan=pid,
            )
        t = _WRITING.get(pid)
        if t is None or not t.is_alive():
            _write_plan(pid)
        return {"plan": pid, "state": "writing", "started_at": now, "at": now}
    srv = _server()
    try:
        resp = await srv.run_test_plan(
            pid,
            None,
            {"environment": "live", "notes": check_notes(prod), "walk": "agent"},
        )
        body = json.loads(resp.body or b"{}")
    except Exception as err:  # noqa: BLE001
        return _no_check(str(err), now, plan=pid)
    body = body if isinstance(body, dict) else {}
    status = int(getattr(resp, "status_code", 500))
    reason = str(body.get("reason") or "")
    if status < 400 or (status == 409 and (reason == "busy" or body.get("session"))):
        session = str(body.get("session") or "")
        if session and not body.get("in_session"):
            _mark_quiet(session)
        return {
            "plan": pid,
            "state": "running",
            "started_at": now,
            "session": session,
            "in_session": bool(body.get("in_session")),
        }
    if reason == "memory":
        return {
            "plan": pid,
            "state": "",
            "waiting": "Waiting for memory to start the live check",
            "at": now,
        }
    return _no_check(
        str(body.get("error") or "") or "the server answered %d" % status, now, plan=pid
    )


def read_writing(check: dict, now: Optional[float] = None) -> dict:
    """A checklist being written → the same record while it is, ``state``
    "" once it has steps (the next pass runs it), or "No live check ran"
    with the writer's reason. Blocking."""
    from backend.web.core import test_plans as _tp

    now = _now() if now is None else now
    pid = str(check.get("plan") or "")
    plan = _tp.get(pid) if pid else None
    if plan is None:
        return _no_check("its checklist was deleted", now)
    if _steps(plan) and plan.get("state") != "generating":
        return {"plan": pid, "state": "", "written_at": now}
    if plan.get("state") == "failed":
        return _no_check(
            "its checklist could not be written: %s"
            % (str(plan.get("error") or "the writer failed")),
            now,
            plan=pid,
        )
    t = _WRITING.get(pid)
    started = _wo._f(check.get("started_at"))
    if (
        (t is None or not t.is_alive())
        and now - started > 60
        and plan.get("state") != "generating"
    ):
        return _no_check("its checklist came back empty", now, plan=pid)
    if now - started > WRITE_GRACE_S:
        return _no_check("writing its checklist took too long", now, plan=pid)
    return check


def _mark_quiet(title: str) -> None:
    try:
        from backend.web.core import quiet_sessions as _quiet

        _quiet.mark(title, "live_check")
    except Exception:  # noqa: BLE001
        pass


def read_check(check: dict, now: Optional[float] = None) -> dict:
    """The running check's answer, from its plan → the new ``check`` record
    (the same one while it still runs). Never raises."""
    from backend.web.core import test_plans as _tp

    now = _now() if now is None else now
    pid = str(check.get("plan") or "")
    plan = _tp.get(pid) if pid else None
    if plan is None:
        return check
    runs = plan.get("runs") or []
    started = _wo._f(check.get("started_at"))
    run = runs[-1] if runs else None
    if run is None or _wo._f(run.get("at")) < started - 60:
        if now - started > START_GRACE_S:
            return dict(
                check,
                state="unchecked",
                detail="No live check ran: the check never started.",
                at=now,
            )
        return check
    try:
        shown, _at, sentence = _tp._shown(plan, run)
    except Exception:  # noqa: BLE001
        return check
    if shown == "verifying":
        return dict(check, state="running")
    steps = plan.get("steps") or []
    results = run.get("results") or {}
    lines: List[str] = []
    complete = bool(steps)
    for s in steps:
        entry = results.get(s.get("id")) or {}
        res = str(entry.get("result") or "")
        note = " ".join(str(entry.get("note") or "").split())
        word = {
            "pass": "Passed",
            "fail": "Failed",
            "blocked": "Needs you",
        }.get(res, "Not checked")
        lines.append(
            "%s: %s%s"
            % (word, str(s.get("text") or "").strip(), (". " + note) if note else "")
        )
        if res != "pass" or not note or s.get("actor") == "human":
            complete = False
    evidence = "\n".join(lines)[: _wo.EVIDENCE_MAX]
    status = None
    try:
        status = _tp.verify_status(plan, now)
    except Exception:  # noqa: BLE001
        status = None
    detail = sentence or str((status or {}).get("detail") or "")
    if shown == "passed":
        state = "passed" if complete else "needs_you"
        if state == "needs_you":
            detail = "Every step it could do passed; one needs you or has no evidence."
    elif shown in ("needs_you", "failed", "blocked"):
        state = shown
    else:
        state = "unchecked"
    return dict(check, state=state, detail=detail, evidence=evidence, at=now)


# --------------------------------------------------------------------------- #
# 6. "Something's wrong": back to the session
# --------------------------------------------------------------------------- #
def wrong_prompt(item: dict, note: str, new_session: bool = False) -> str:
    """The note a session gets for work that does not work live (Send it
    back: what the live check saw, and the person's words if any;
    Something's wrong: the person's words). Read cold it must say what the
    work was for, where it runs, where to commit the fix and how it gets
    out, and what not to touch (the live round, tests/e2e/liveround).
    ``new_session``: it goes to a new session on the live branch, since the
    work's own could not be reopened."""
    answer = item.get("answer") or {}
    saw = str(answer.get("saw") or "").strip()
    branch = str(item.get("branch") or "") or "its branch"
    task = " ".join(str(item.get("task") or "").split())[:500]
    where = ""
    try:
        where = str(_wo.production(str(item.get("slug") or "")).get("where") or "")
    except Exception:  # noqa: BLE001
        where = ""
    where = " ".join(where.split())[:500]
    if answer.get("how") == "send_back":
        head = "was merged, but it does not work live."
        said = "The live check, run on the live site, saw:\n\n%s" % (
            saw or "that it does not work"
        )
        if note:
            said += "\n\nThe person adds:\n\n%s" % note
    else:
        head = "was merged and is live, but something is wrong with it there."
        said = "The person says:\n\n%s" % note
    if new_session:
        parts = [
            "The work on branch %s %s Its own session could not be reopened, "
            "so this new session, on the live branch, carries it on." % (branch, head)
        ]
        commit = (
            "Find the cause and fix it in this worktree. Commit the fix on this "
            "session's branch and open a pull request for it"
        )
    else:
        parts = ["Your work on branch %s %s" % (branch, head)]
        commit = (
            "Find the cause and fix it in this worktree. Commit the fix on %s "
            "and open a new pull request for it from that branch" % branch
        )
    if task:
        parts.append("It was for: %s" % task)
    if where:
        parts.append("It runs at: %s" % where)
    parts += [
        "",
        said,
        "",
        commit + "; if you cannot open one, say so and the person merges it.",
        "Do not deploy the fix yourself and do not change anything on the live "
        "site: once the fix is merged and deployed, MindFlock checks it live "
        "again.",
        "Say plainly what you changed.",
    ]
    return "\n".join(parts)


def _closed_entry_id(item: dict) -> str:
    srv = _server()
    best, best_at = "", ""
    for entry in srv._load_recently_closed():
        data = entry.get("data") or {}
        same = str(data.get("lineage_id") or "") == item["id"] or (
            str(entry.get("title") or "") == item.get("title")
            and str(entry.get("branch") or "") == item.get("branch")
        )
        if same and str(entry.get("closed_at") or "") >= best_at:
            best, best_at = str(entry.get("id") or ""), str(
                entry.get("closed_at") or ""
            )
    return best


async def deliver_wrong(item: dict) -> dict:
    """Hand the person's note to the session, reopening it when it was
    closed → ``{"told": "sent"|"queued"|"", "reopened": bool, "reason"}``."""
    from backend.web.core import test_plans_driver as _tpd

    srv = _server()
    note = str((item.get("answer") or {}).get("note") or "")
    title = str(item.get("title") or "")
    reopened = False
    if title not in srv.ENGINE.instances:
        eid = await asyncio.to_thread(_closed_entry_id, item)
        if not eid:
            return {
                "told": "",
                "reopened": False,
                "reason": "its session can't be reopened",
                "reopen_failed": True,
            }
        resp = await srv._reopen_closed_entry(eid)
        try:
            body = json.loads(resp.body or b"{}")
        except Exception:  # noqa: BLE001
            body = {}
        if int(getattr(resp, "status_code", 500)) >= 400:
            return {
                "told": "",
                "reopened": False,
                "reason": str((body or {}).get("error") or "the reopen failed"),
                "reopen_failed": True,
            }
        title = str((body or {}).get("title") or title)
        reopened = True
    told, reason = await asyncio.to_thread(
        _tpd._deliver_walk, title, wrong_prompt(item, note)
    )
    return {"told": told, "reopened": reopened, "reason": reason, "title": title}


def fix_title(item: dict) -> str:
    """``<title>-fix``, or ``<title>-fix-2``… when that name is taken."""
    base = "%s-fix" % (item.get("title") or "work")
    try:
        taken = set(_server().ENGINE.instances)
    except Exception:  # noqa: BLE001
        taken = set()
    name, n = base, 2
    while name in taken:
        name, n = "%s-%d" % (base, n), n + 1
    return name


async def start_fix_session(item: dict, prompt: str) -> dict:
    """The note's session can't be reopened: start a new one on the live
    branch with the same prompt, through the normal start and its gates
    (``session_create.create_requested``) → ``{"title"}`` or ``{"error"}``."""
    from backend.web.core import session_create as _create
    from backend.web.core import test_plans as _tp

    root = str(item.get("repo_root") or "")
    if not root or not os.path.isdir(root):
        return {"error": "its repository is not on this computer any more"}
    live = ""
    try:
        live = _tp.resolve_live_branch(root)
    except Exception:  # noqa: BLE001
        pass
    title = fix_title(item)
    payload = {"title": title, "repo_path": root, "prompt": prompt}
    if live:
        payload["base_branch"] = live
        ref = _live_ref(root, live)
        if ref:
            payload["base_ref"] = ref
    if item.get("program"):
        payload["program"] = str(item["program"])
    try:
        resp = await _create.create_requested(payload)
    except Exception as err:  # noqa: BLE001
        return {"error": "a new session could not start (%s)" % err}
    try:
        body = json.loads(resp.body or b"{}")
    except Exception:  # noqa: BLE001
        body = {}
    if int(getattr(resp, "status_code", 500)) >= 400:
        why = str((body or {}).get("message") or (body or {}).get("error") or "")
        return {"error": "a new session could not start: %s" % (why or "refused")}
    return {"title": str((body or {}).get("title") or title)}


async def deliver_note(item_id: str, now: Optional[float] = None) -> dict:
    """Hand the person's note (Something's wrong, Send it back) to its
    session, once: claimed in the store first (:func:`work_open.claim_note`),
    so the action's own delivery and a pass never both send it. A session
    that can't be reopened gets a new one on the live branch that carries the
    work on (same item, one row); when that can't start either, the note is
    kept and a card says why. Other failures are tried again later
    (:data:`work_open.RETRY_S`). → what happened (``{}``: nothing to do)."""
    now = _now() if now is None else now
    item = await asyncio.to_thread(_wo.claim_note, item_id, now)
    if item is None:
        return {}
    try:
        got = await deliver_wrong(item)
    except Exception as err:  # noqa: BLE001
        got = {"told": "", "reason": str(err)}
    result = dict(got)
    if not got.get("told") and got.get("reopen_failed"):
        note = str((item.get("answer") or {}).get("note") or "")
        fix = await start_fix_session(item, wrong_prompt(item, note, new_session=True))
        if fix.get("title"):
            result = {"carried_to": fix["title"], "told": "new_session"}
        else:
            result = {"stuck": "%s, and %s" % (got.get("reason"), fix.get("error"))}
    await asyncio.to_thread(_wo.note_handed, item_id, result, now)
    return result


# --------------------------------------------------------------------------- #
# Where a project may run: a suggestion for the question
# --------------------------------------------------------------------------- #
#: A project's suggestion is asked of GitHub once a day at most.
SUGGEST_EVERY_S = 24 * 3600
#: And at most this many projects a pass.
SUGGEST_BATCH = 2


async def suggest_where(slug: str) -> Tuple[str, str]:
    """Where GitHub says ``owner/name`` may run → ``(where, from)``: the
    repository's homepage, else the address its newest successful deployment
    gave. ``("", "")`` when there is none; raises :class:`OSError` when
    GitHub cannot be reached. Only the REST access the driver already has."""
    status, repo = await _github("/repos/%s" % slug)
    if status == 0:
        raise OSError(str(repo))
    if status == 200 and isinstance(repo, dict):
        home = str(repo.get("homepage") or "").strip()
        if re.match(r"^https?://", home, re.I):
            return home, "the repository's homepage"
    status, deps = await _github("/repos/%s/deployments?per_page=5" % slug)
    if status != 200 or not isinstance(deps, list):
        return "", ""
    for dep in deps:
        if not isinstance(dep, dict) or not dep.get("statuses_url"):
            continue
        status, sts = await _github(
            "/repos/%s/deployments/%s/statuses?per_page=5" % (slug, dep.get("id"))
        )
        if status != 200 or not isinstance(sts, list):
            continue
        for st in sts:
            url = str((st or {}).get("environment_url") or "").strip()
            if (st or {}).get("state") == "success" and re.match(
                r"^https?://", url, re.I
            ):
                return url, "its newest successful deployment"
    return "", ""


async def _suggest_pass(now: float) -> int:
    """Fill the suggestion of the projects about to be asked (GitHub
    ``owner/name`` keys only: a path key has nothing to ask GitHub). Rate
    limited per project and per pass; backs off while offline."""
    if _offline(now):
        return 0
    data = await asyncio.to_thread(_wo.read)
    sug = data.get("suggest") or {}
    asked = 0
    for ask in _wo.ask_projects(data, None, now):
        slug = ask["slug"]
        if slug.startswith("/") or "/" not in slug:
            continue
        if now - _wo._f((sug.get(slug) or {}).get("at")) < SUGGEST_EVERY_S:
            continue
        if asked >= SUGGEST_BATCH:
            break
        asked += 1
        try:
            where, source = await suggest_where(slug)
        except OSError:
            _went_offline(now)
            break
        await asyncio.to_thread(_wo.note_suggestion, slug, where, source, now)
    return asked


# --------------------------------------------------------------------------- #
# The pass
# --------------------------------------------------------------------------- #
def _store_item(iid: str, **fields) -> None:
    def apply(data):
        item = (data.get("items") or {}).get(iid)
        if item is not None:
            item.update(fields)

    _wo.mutate(apply)


def _store_deploy_seen(item: dict, deploy: dict, now: float) -> None:
    def apply(data):
        cur = (data.get("items") or {}).get(item["id"])
        if cur is None:
            return
        cur["deploy"] = deploy
        merged = _wo._f(cur.get("merged_at"))
        if merged and deploy.get("how") and "minutes passed" not in deploy["how"]:
            _wo.note_lag(data, str(cur.get("slug") or ""), now - merged)

    _wo.mutate(apply)


def _snapshot() -> List[dict]:
    rows: List[dict] = []
    try:
        from backend.web.core import events as _events

        rows = [r for r in _events.sessions_snapshot() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        rows = []
    try:
        from backend.web.core import remote as _remote

        rows += [r for r in _remote.merged_instances() if isinstance(r, dict)]
    except Exception:  # noqa: BLE001
        pass
    return rows


async def run_pass(full: bool = True) -> bool:
    """One pass (see the module docstring) → whether a live check is
    running or being written (the caller then comes back on its fast
    cadence). Never raises."""
    if not _PASS_LOCK.acquire(blocking=False):
        return False
    try:
        return await _run_pass(full)
    except Exception as err:  # noqa: BLE001 — the loop must never die
        _info("open work: pass failed (%s)", err)
        return False
    finally:
        _PASS_LOCK.release()


async def _run_pass(full: bool) -> bool:
    woke = _WAKE.is_set()
    _WAKE.clear()
    now = _now()
    watch = _watching_notes(await asyncio.to_thread(_wo.all_items), now)
    if full or woke or watch:
        rows = await asyncio.to_thread(_snapshot)
        await asyncio.to_thread(sync, rows, now)
    items = await asyncio.to_thread(_wo.all_items)
    hinted = any(
        _wo._f(i.get("merge_hint_at")) and not _wo._f(i.get("merged_at")) for i in items
    )
    look = bool(_LOOK.get("due"))
    _LOOK["due"] = False
    if full or woke or hinted or look:
        try:
            await _resolve_merges(items, now, MERGE_BATCH, look)
        except Exception as err:  # noqa: BLE001
            _info("open work: merges: %s", err)
        try:
            await asyncio.to_thread(
                _new_rounds, await asyncio.to_thread(_wo.all_items), now
            )
        except Exception as err:  # noqa: BLE001
            _info("open work: rounds: %s", err)
        try:
            await _suggest_pass(now)
        except Exception as err:  # noqa: BLE001
            _info("open work: suggestions: %s", err)
    data = await asyncio.to_thread(_wo.read)
    settings = await asyncio.to_thread(_wo._verify_settings)
    running = watch
    starts = 0
    all_items = data.get("items") or {}
    for item in list(all_items.values()):
        try:
            iid = item["id"]
            if item.get("remote") or item.get("frozen"):
                continue
            if not _wo.visible(item, all_items):
                continue
            answer = item.get("answer") or {}
            if answer.get("op") == "wrong" and not answer.get("sent"):
                await deliver_note(iid, now)
                continue
            if not _wo._f(item.get("merged_at")) or _wo._f(item.get("set_aside_at")):
                continue
            if answer.get("op"):
                continue
            prod = _wo.production_with_usual(item.get("slug") or "", data, settings)
            check = item.get("check") or {}
            if prod["kind"] != "runs" and not check.get("asked_at"):
                continue
            deploy = item.get("deploy") or {}
            state = str(check.get("state") or "")
            if state == "running":
                running = True
                new = await asyncio.to_thread(read_check, check, now)
                if new != check:
                    _store_item(iid, check=new)
                    if new.get("state") == "passed":
                        _note_away(item, now)
                continue
            if state == "writing":
                running = True
                new = await asyncio.to_thread(read_writing, check, now)
                if new != check:
                    if check.get("asked_at"):
                        new["asked_at"] = check["asked_at"]
                    _store_item(iid, check=new)
                if new.get("state") != "":
                    continue
                check, state = new, ""
            if state:
                continue
            if not item.get("merge_sha") and (full or woke):
                sha = _local_sha(item)
                if item.get("pr_url"):
                    _st, pr = await pr_by_url(item["pr_url"], now)
                    sha = pr.get("merge_sha") or sha
                if sha:
                    item["merge_sha"] = sha
                    _store_item(iid, merge_sha=sha)
            if not _wo._f(deploy.get("seen_at")) and not deploy.get("failed"):
                if prod["ready"] != "minutes" and not (full or woke):
                    continue
                if now - _SIGNAL_AT.get(iid, 0.0) < SIGNAL_EVERY_S and not woke:
                    if prod["ready"] != "minutes":
                        continue
                _SIGNAL_AT[iid] = now
                seen, why = await deploy_signal(item, prod, now)
                if seen == "seen":
                    deploy = {"seen_at": now, "how": why}
                    _store_deploy_seen(item, deploy, now)
                elif seen == "failed":
                    _store_item(iid, deploy={"failed": why or "it failed", "at": now})
                    continue
                else:
                    if why != deploy.get("why"):
                        _store_item(iid, deploy=dict(deploy, why=why))
                    continue
            if deploy.get("failed") or starts >= MAX_STARTS:
                continue
            starts += 1
            new = await start_check(item, prod)
            if check.get("asked_at"):
                new["asked_at"] = check["asked_at"]
            _store_item(iid, check=new)
            running = running or new.get("state") in ("running", "writing")
        except Exception as err:  # noqa: BLE001 — one item never stops the rest
            _info("open work: %s: %s", item.get("id"), err)
    return running


def _note_away(item: dict, now: float) -> None:
    try:
        from backend.web.core import away as _away

        _away.note_landed(item.get("title") or "", now, short=_wo.LINE_WORKS)
    except Exception:  # noqa: BLE001
        pass


async def after_action(item_id: str, action: str) -> dict:
    """Right after the person acts (``routes/work_open.py``): a ``wrong``
    note goes to the session now; ``check_now`` starts the check now.
    Returns what happened (``{"told", "reopened", "reason"}`` or
    ``{"check": state}``)."""
    item = _wo.get(item_id)
    if item is None:
        return {}
    if action in ("wrong", "send_back", "resend"):
        return await deliver_note(item_id)
    if action == "check_now":
        prod = _wo.production(item.get("slug") or "")
        if prod["kind"] != "runs":
            # Nothing set up: still check it, on the project's own notes.
            prod = dict(prod, kind="runs")
        new = await start_check(item, prod)
        asked = (item.get("check") or {}).get("asked_at")
        if asked:
            new["asked_at"] = asked
        _store_item(item_id, check=new)
        return {"check": new.get("state") or ""}
    wake()
    return {}


def merged_here(title: str) -> bool:
    """Whether an open session's work is in its base already (merged by hand,
    fast-forward, or a merge commit) while nothing noted it yet: nothing
    beyond its base, nothing uncommitted, and commits made on its branch
    that HEAD still has (core.git_ops). When it is, the merge is looked at
    on a pass now. Blocking; never raises."""
    try:
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
        wt = inst.GetWorktreePath() if inst is not None else ""
        if not wt or not os.path.isdir(wt):
            return False
        base = srv._session_base_branch(inst)
        if not base or srv._commits_beyond_base(wt, base) or srv._is_dirty(wt):
            return False
        from backend.web.core import git_ops as _git_ops

        if not _git_ops._own_work_head(
            wt, since=_git_ops._created_ts(inst), base=str(base or "")
        ):
            return False
        lid = str(getattr(inst, "lineage_id", "") or "")
        if lid:
            _REF_MOVED.add(lid)
        wake()
        return True
    except Exception:  # noqa: BLE001
        return False


def already_merged_line(title: str, item: Optional[dict] = None) -> str:
    """What a Yes on work already merged says: "Already merged", and where it
    goes on to (its live check, or nothing when its project runs nowhere)."""
    name = title or "it"
    try:
        if item is None:
            inst = _server().ENGINE.instances.get(title)
            lid = str(getattr(inst, "lineage_id", "") or "") if inst else ""
            item = _wo.get(lid) if lid else None
        slug = str((item or {}).get("slug") or "")
        kind = _wo.production(slug).get("kind") if slug else ""
    except Exception:  # noqa: BLE001
        kind = ""
    if kind == "runs":
        return "Already merged: %s goes on to its live check" % name
    return "Already merged: %s" % name
