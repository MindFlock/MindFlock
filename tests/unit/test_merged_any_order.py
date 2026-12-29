"""Work merged in any order is merged everywhere and goes on to its live
check (judge 11, finding 2).

The owner's case: the agent finishes, the owner merges its branch in a
terminal, then looks at the card. It read "Looks great: commit", the Yes said
"Shipping failed … the agent finished without changing anything", the row
"Not committed", the item left Not done yet and the live check never ran.
The cause: the merge came before a pass of open work noted the session's own
commits (``work_head``), so "nothing beyond the base" read as "no work" and
the item was hidden; the autopilot read it the same way.

One table over the orders, with real git repositories (a session worktree
on ``feat``; a bare ``origin`` where the case has one) and a stand-in server
whose sessions are those worktrees: merge then look, merge then Yes, Yes
then merge, merge while the Yes is under way; by a merge commit, a
fast-forward, a squash and a pull request; the session closed in between;
the work committed by its agent or left for the person to commit.
"""

from __future__ import annotations

import asyncio
import datetime
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.config import settings as settings_mod
from backend.web.core import autopilot as ap
from backend.web.core import autopilot_driver as apd
from backend.web.core import git_ops
from backend.web.core import test_plans as tp
from backend.web.core import work_open as wo
from backend.web.core import work_open_driver as drv


def _git(cwd, *args) -> str:
    env = dict(os.environ)
    env.update(
        GIT_AUTHOR_NAME="t",
        GIT_AUTHOR_EMAIL="t@example.invalid",
        GIT_COMMITTER_NAME="t",
        GIT_COMMITTER_EMAIL="t@example.invalid",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_SYSTEM=os.devnull,
    )
    out = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return out.stdout.decode().strip()


def _write(cwd, name, text) -> None:
    Path(cwd, name).write_text(text)


def _commit_all(cwd, msg) -> str:
    _git(cwd, "add", "-A")
    _git(cwd, "commit", "-q", "-m", msg)
    return _git(cwd, "rev-parse", "HEAD")


class _Inst:
    def __init__(self, wt: str, root: str, lid: str):
        self._wt, self._root = wt, root
        self.lineage_id = lid
        self.BaseBranch = "main"
        # Made before its branch: commits older than this are not its own.
        self.CreatedAt = datetime.datetime.now() - datetime.timedelta(seconds=2)
        self.InPlace = False
        self.Program = "claude"

    def GetWorktreePath(self):
        return self._wt

    def GetGitWorktree(self):
        return SimpleNamespace(GetRepoPath=lambda: self._root)


class _Srv:
    """The few server reads open work and the autopilot make, over real git."""

    def __init__(self):
        self.ENGINE = SimpleNamespace(instances={})

    @staticmethod
    def _session_base_branch(inst):
        return inst.BaseBranch

    _commits_beyond_base = staticmethod(git_ops._commits_beyond_base)
    _is_dirty = staticmethod(git_ops._is_dirty)
    _current_branch = staticmethod(git_ops._current_branch)

    @staticmethod
    def _load_recently_closed():
        return []


@pytest.fixture
def srv(monkeypatch):
    settings_mod.invalidate()
    for memo in (drv._MERGE_NEXT, drv._PR_CACHE, drv._CONTAINS, drv._NEW_WORK):
        memo.clear()
    drv._REF_MOVED.clear()
    drv._OFFLINE.update(until=0.0, wait=0.0)
    tp._SLUG_MEMO.clear()
    tp._HEADS_FETCHED.clear()
    s = _Srv()
    monkeypatch.setattr(drv, "_server", lambda: s)

    async def no_github(path):
        return -1, "no GitHub token is set up"

    monkeypatch.setattr(drv, "_github", no_github)
    monkeypatch.setattr(drv, "_gh_view", lambda url: (-1, {}))
    # Every item is in a project that runs somewhere, so merged work goes on
    # to its live check (deploy first, then checking).
    monkeypatch.setattr(
        wo,
        "production",
        lambda slug, settings=None: {
            "kind": "runs",
            "reach": "https://app.test",
            "ready": "minutes",
            "deploy_minutes": 30,
            "version_url": "",
        },
    )
    yield s
    settings_mod.invalidate()


class Trip:
    """One session's work in one repository, driven step by step."""

    def __init__(self, tmp: Path, srv: _Srv, origin: bool):
        self.srv = srv
        self.title = "trip-export"
        self.lid = "L-trip"
        self.root = tmp / "app"
        self.root.mkdir()
        self.origin = None
        if origin:
            self.origin = tmp / "origin.git"
            _git(tmp, "init", "-q", "--bare", "-b", "main", str(self.origin))
            _git(tmp, "clone", "-q", str(self.origin), str(self.root))
            _git(self.root, "checkout", "-q", "-b", "main")
        else:
            _git(self.root, "init", "-q", "-b", "main")
        _write(self.root, "README", "base\n")
        _commit_all(self.root, "base")
        if origin:
            _git(self.root, "push", "-q", "origin", "main")
        self.wt = tmp / "wt"
        _git(self.root, "worktree", "add", "-q", "-b", "feat", str(self.wt), "main")
        self.inst = _Inst(str(self.wt), str(self.root), self.lid)
        self.open = True
        srv.ENGINE.instances[self.title] = self.inst
        self.pr_url = ""
        # The store's baseline is before this trip.
        wo.mutate(lambda d: d.update(baseline_at=time.time() - 3600))

    # --- what the agent and the person do -------------------------------- #
    def agent_writes(self):
        _write(self.wt, "audit_csv.py", "def audit_csv(rows):\n    return rows\n")

    def commit_in_session(self, msg="CSV export of the audit log"):
        """The agent's own commit, the person's by hand, or a Yes's."""
        return _commit_all(self.wt, msg)

    def merge(self, how: str):
        if self.origin is None:
            where, ref = self.root, "feat"
        else:
            # Merged on the forge (a pull request) and pulled here.
            if how != "pr":
                _git(self.wt, "push", "-q", "origin", "feat")
            hub = self.root.parent / "hub"
            if not hub.exists():
                _git(self.root.parent, "clone", "-q", str(self.origin), str(hub))
            _git(hub, "fetch", "-q", "origin")
            _git(hub, "checkout", "-q", "main")
            where, ref = hub, "origin/feat"
        if how == "squash":
            _git(where, "merge", "-q", "--squash", ref)
            _git(where, "commit", "-q", "-m", "trip-export (#1)")
        elif how == "ff":
            _git(where, "merge", "-q", "--ff-only", ref)
        else:  # "merge", "pr"
            _git(where, "merge", "-q", "--no-ff", "-m", "Merge feat", ref)
        if self.origin is not None:
            _git(where, "push", "-q", "origin", "main")
            _git(self.root, "fetch", "-q", "origin")
            _git(self.wt, "fetch", "-q", "origin")

    def close(self):
        self.open = False
        self.srv.ENGINE.instances.pop(self.title, None)

    # --- what MindFlock does --------------------------------------------- #
    def rows(self):
        if not self.open:
            return []
        return [
            {
                "title": self.title,
                "branch": "feat",
                "lineage_id": self.lid,
                "repo": "app",
                "task": "Add a CSV export of the audit log",
                "pr_url": self.pr_url,
            }
        ]

    def open_work_pass(self):
        drv.sync(self.rows())
        drv._REF_MOVED.add(self.lid)  # the local ref watch (watch_refs)
        drv._MERGE_NEXT.clear()
        tp._HEADS_FETCHED.clear()
        asyncio.run(drv._resolve_merges(wo.all_items(), time.time(), 10))

    def item(self):
        return wo.get(self.lid)

    def autopilot_says(self) -> str:
        """What a Yes that commits decides now (core.autopilot): the agent
        settled idle, this run has seen it work, nothing committed by it."""
        wt = str(self.wt)
        base = "main"
        snap = {
            "activity": "idle",
            "now": 1000.0,
            "dirty": git_ops._is_dirty(wt),
            "beyond_base": git_ops._commits_beyond_base(wt, base),
            "work_committed": apd._work_committed(self.inst, wt),
            "branch": "feat",
            "stage": "agent",
        }
        rec = {"state": "running", "depth": "commit", "idle_since": 0.0}
        rec["worked_at"] = 1.0
        action, detail = ap._agent_action(rec, snap, "commit")
        return action if action != "stop" else "stop: " + detail.get("reason", "")


def _listed(trip: Trip) -> dict:
    out = wo.listing(rows=[], with_done=True)
    got = [v for v in out["items"] if v["id"] == trip.lid]
    return got[0] if got else {}


#: Each case: (name, origin, steps). Steps run in order; "look" is a pass of
#: open work, "yes" a Yes that commits (the autopilot's decision, then its
#: commit when it would make one).
CASES = [
    ("committed, merge, look", False, ["write", "commit", "merge", "look"]),
    (
        "committed, look, merge, look",
        False,
        ["write", "commit", "look", "merge", "look"],
    ),
    ("committed, merge, yes, look", False, ["write", "commit", "merge", "yes", "look"]),
    ("committed, yes, merge, look", False, ["write", "commit", "yes", "merge", "look"]),
    ("committed, ff, look", False, ["write", "commit", "merge:ff", "look"]),
    (
        "committed, squash, look",
        False,
        ["write", "commit", "look", "merge:squash", "look"],
    ),
    (
        "committed, squash before any look",
        False,
        ["write", "commit", "merge:squash", "look"],
    ),
    (
        "not committed, yes, merge, look",
        False,
        ["write", "look", "yes", "merge", "look"],
    ),
    (
        "not committed, person commits and merges, look",
        False,
        ["write", "look", "commit", "merge", "look"],
    ),
    (
        "not committed, person commits and merges before any look",
        False,
        ["write", "commit", "merge", "look"],
    ),
    (
        # Seen once (a session lives longer than one pass), then merged and
        # closed before the next pass.
        "committed, look, merge, closed, look",
        False,
        ["write", "commit", "look", "merge", "close", "look"],
    ),
    (
        "committed, look, closed, merge, look",
        False,
        ["write", "commit", "look", "close", "merge", "look"],
    ),
    (
        "committed, merge while the yes runs",
        False,
        ["write", "commit", "merge", "yes", "look"],
    ),
    ("origin: merge commit, look", True, ["write", "commit", "merge", "look"]),
    ("origin: ff, look", True, ["write", "commit", "merge:ff", "look"]),
    ("origin: squash, look", True, ["write", "commit", "look", "merge:squash", "look"]),
    (
        "origin: closed before the merge",
        True,
        ["write", "commit", "look", "close", "merge", "look"],
    ),
    (
        "origin: pull request, merge, yes",
        True,
        ["write", "commit", "pr", "look", "merge:pr", "yes", "look"],
    ),
]


@pytest.mark.parametrize("name,origin,steps", CASES, ids=[c[0] for c in CASES])
def test_merged_work_is_merged_and_goes_on_to_its_live_check(
    tmp_path, srv, monkeypatch, name, origin, steps
):
    trip = Trip(tmp_path, srv, origin)
    yes_said = []
    for step in steps:
        if step == "write":
            trip.agent_writes()
        elif step == "commit":
            trip.commit_in_session()
        elif step == "look":
            trip.open_work_pass()
        elif step == "close":
            trip.close()
        elif step == "pr":
            _git(trip.wt, "push", "-q", "origin", "feat")
            trip.pr_url = "https://github.com/acme/app/pull/7"

            async def github(path, merged=lambda: trip_merged(trip)):
                if merged():
                    return 200, {
                        "state": "closed",
                        "merged": True,
                        "merged_at": "2026-12-28T10:00:00Z",
                        "merge_commit_sha": "",
                        "head": {"sha": _git(trip.wt, "rev-parse", "HEAD")},
                    }
                return 200, {
                    "state": "open",
                    "head": {"sha": _git(trip.wt, "rev-parse", "HEAD")},
                }

            monkeypatch.setattr(drv, "_github", github)
        elif step.startswith("merge"):
            trip.merge(step.partition(":")[2] or "merge")
        elif step == "yes":
            said = trip.autopilot_says()
            yes_said.append(said)
            if said == "commit":
                trip.commit_in_session("Yes: commit")
        else:  # pragma: no cover
            raise AssertionError(step)

    # Never "the agent finished without changing anything" over this work.
    assert not any(s.startswith("stop") for s in yes_said), yes_said
    item = trip.item()
    assert item is not None, "the work fell out of the store"
    assert wo.visible(item, {item["id"]: item}), "the work is hidden: %r" % item
    assert item["merged_at"] > 0, "the merge was not seen: %r" % item
    listed = _listed(trip)
    assert listed, "the work is not in Not done yet"
    # Merged in a project that runs somewhere: on to the deploy and the live
    # check, never "Ready to review" / "Not merged yet" / done.
    assert listed["stage"] in ("deploy", "checking", "you"), listed
    assert listed["line"] not in (wo.LINE_NOT_MERGED, wo.LINE_BUILDING), listed
    # Every place reads the one fact (row "work", the card, the phone).
    from backend import words as _words

    assert _words._work_merged(wo.view(item, {"kind": "runs"}, None)), listed
    # A Yes now has nothing to commit: the autopilot finishes, it does not
    # stop with "nothing changed" (also when the session is closed: no Yes).
    if trip.open:
        assert trip.autopilot_says() == "done"


def trip_merged(trip: Trip) -> bool:
    if trip.origin is None:
        return False
    head = _git(trip.wt, "rev-parse", "HEAD")
    code = subprocess.run(
        [
            "git",
            "-C",
            str(trip.root),
            "merge-base",
            "--is-ancestor",
            head,
            "origin/main",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode
    return code == 0


def test_a_session_with_no_work_of_its_own_is_still_no_work(tmp_path, srv):
    """The fix does not list a session that only took its base in: a pull of
    main into its branch is no commit made on it."""
    trip = Trip(tmp_path, srv, origin=False)
    trip.open_work_pass()
    _write(trip.root, "OTHER", "someone else\n")
    _commit_all(trip.root, "someone else's work")
    _git(trip.wt, "merge", "-q", "--ff-only", "main")
    trip.open_work_pass()
    item = trip.item()
    assert item is None or not wo.visible(item, {item["id"]: item})
    assert git_ops._own_work_head(str(trip.wt), since=time.time() - 60) == ""
    assert drv.merged_here(trip.title) is False


def test_merged_here_says_it_and_the_yes_words(tmp_path, srv):
    trip = Trip(tmp_path, srv, origin=False)
    trip.agent_writes()
    assert drv.merged_here(trip.title) is False  # not committed
    trip.commit_in_session()
    assert drv.merged_here(trip.title) is False  # not merged
    trip.merge("merge")
    assert drv.merged_here(trip.title) is True
    assert trip.lid in drv._REF_MOVED  # looked at on the next pass
    trip.open_work_pass()
    line = drv.already_merged_line(trip.title)
    assert line == "Already merged: trip-export goes on to its live check"


def test_a_pull_request_merged_is_merged_everywhere_before_the_driver_looks():
    """Judge 11, finding 7: the row read its PR merged (gh) while the live
    branch here did not have it yet: "Landed" in Needs you, "Merged" in the
    sidebar, "PR open, not merged yet" in Not done yet and on the phone. One truth:
    the merged pull request. The row's ``work``, the list's item and the
    card read the same fact."""
    from backend import words as _words
    from backend.web.core import decisions as _decisions

    pr = "https://github.com/acme/acme-web/pull/312"
    item = {
        "id": "L-theme",
        "title": "theme-toggle",
        "pr_url": pr,
        "merged_at": 0.0,
        "session_open": True,
        "has_work": True,
        "created_at": time.time() - 600,
    }
    row = {"title": "theme-toggle", "lineage_id": "L-theme", "pr_url": pr}
    prod = {"kind": "runs", "ready": "minutes", "deploy_minutes": 30}
    assert wo.merged_at_of(item, row) == 0.0
    assert wo.decide(item, prod, row)["line"] == "PR open, not merged yet"
    row["pr_merged"] = True
    assert wo.merged_at_of(item, row) > 0
    listed = wo.view(item, prod, row)
    assert listed["merged"] is True and listed["stage"] == "deploy"
    assert "not merged" not in listed["line"].lower()
    # The row's work (overlay) and the card read the same fact.
    wo.mutate(lambda d: d["items"].update({"L-theme": dict(item)}))
    rows = wo.overlay([dict(row)])
    assert rows[0]["work"]["merged"] is True
    assert _decisions.merged(rows[0]) is True
    assert _words._work_merged(listed) is True
    # A pull request answered closed, or an earlier round's, is not merged.
    assert wo.merged_at_of(dict(item, pr_state="closed"), row) == 0.0
    assert wo.merged_at_of(dict(item, old_prs=[pr]), row) == 0.0


# --------------------------------------------------------------------------- #
# The lead's checks on the reflog reading (git_ops._own_work_head)
# --------------------------------------------------------------------------- #
def _bare_repo(tmp_path):
    root = tmp_path / "app"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _write(root, "README", "base\n")
    _commit_all(root, "base")
    return root


def _age_reflog(path: Path, by: float) -> None:
    """Every entry of a reflog file made ``by`` seconds older (work done
    long before the session)."""
    out = []
    for line in path.read_text().splitlines():
        head, tab, what = line.partition("\t")
        parts = head.split(" ")
        parts[-2] = str(int(parts[-2]) - int(by))
        out.append(" ".join(parts) + tab + what)
    path.write_text("\n".join(out) + "\n")


def test_a_session_in_place_on_main_is_never_work(tmp_path):
    root = _bare_repo(tmp_path)
    since = time.time() - 5
    _write(root, "x", "1\n")
    _commit_all(root, "on main")
    assert git_ops._own_work_head(str(root), since=since, base="main") == ""
    # Even a base named otherwise: the trunks are never a session's work.
    assert git_ops._own_work_head(str(root), since=since, base="") == ""


def test_old_work_on_a_reused_branch_is_not_this_sessions(tmp_path):
    """A session opened on an existing branch whose old work was merged long
    ago, or a branch reused: its reflog has old commit entries; only those
    since the session began count."""
    root = _bare_repo(tmp_path)
    _git(root, "checkout", "-q", "-b", "feat")
    _write(root, "old", "1\n")
    _commit_all(root, "old work")
    _git(root, "checkout", "-q", "main")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge old", "feat")
    for log in (root / ".git/logs/refs/heads/feat", root / ".git/logs/HEAD"):
        _age_reflog(log, 30 * 86400)
    wt = tmp_path / "wt"
    _git(root, "worktree", "add", "-q", str(wt), "feat")
    since = time.time() - 1
    # The new session did nothing: no work, so no live check either.
    assert git_ops._own_work_head(str(wt), since=since, base="main") == ""
    # Its own commit counts, once merged too.
    _write(wt, "new", "1\n")
    mine = _commit_all(wt, "new work")
    assert git_ops._own_work_head(str(wt), since=since, base="main") == mine


def test_a_reopened_session_keeps_its_own_work(tmp_path, srv):
    """Reopened: the same session, its creation time unchanged; the work it
    did before it closed is its own."""
    trip = Trip(tmp_path, srv, origin=False)
    trip.agent_writes()
    mine = trip.commit_in_session()
    trip.merge("merge")
    since = git_ops._created_ts(trip.inst)
    assert git_ops._own_work_head(str(trip.wt), since=since, base="main") == mine


@pytest.mark.parametrize("how", ["rebase", "amend"])
def test_work_rebased_or_amended_then_merged_before_any_look_counts(tmp_path, srv, how):
    trip = Trip(tmp_path, srv, origin=False)
    trip.agent_writes()
    trip.commit_in_session()
    if how == "amend":
        _write(trip.wt, "audit_csv.py", "def audit_csv(rows):\n    return list(rows)\n")
        _git(trip.wt, "commit", "-q", "-a", "--amend", "-m", "amended")
    else:
        _write(trip.root, "OTHER", "someone else\n")
        _commit_all(trip.root, "someone else's work")
        _git(trip.wt, "rebase", "-q", "main")
    trip.merge("merge")
    trip.open_work_pass()
    item = trip.item()
    assert item and wo.visible(item, {item["id"]: item}) and item["merged_at"] > 0
    assert trip.autopilot_says() == "done"


def test_an_idle_session_starts_no_git_process_once_it_is_known(
    tmp_path, srv, monkeypatch
):
    """Cost: the reflogs are read from disk; git is asked only when one
    changed. An idle fleet asks nothing on each pass."""
    trip = Trip(tmp_path, srv, origin=False)
    trip.agent_writes()
    trip.commit_in_session()
    trip.merge("merge")
    since = git_ops._created_ts(trip.inst)
    first = git_ops._own_work_head(str(trip.wt), since=since, base="main")
    assert first
    calls = []
    real = git_ops._run_git
    monkeypatch.setattr(
        git_ops, "_run_git", lambda args, **kw: calls.append(args) or real(args, **kw)
    )
    for _ in range(25):
        assert git_ops._own_work_head(str(trip.wt), since=since, base="main") == first
    assert calls == []
    # A session with no commit of its own asks git nothing at all.
    other = tmp_path / "wt2"
    _git(trip.root, "worktree", "add", "-q", "-b", "idle", str(other), "main")
    assert git_ops._own_work_head(str(other), since=time.time() - 1) == ""
    assert calls == []


def test_a_sessions_first_commit_is_looked_at_now_not_on_the_next_pass(srv):
    """The lead (live-round): work merged within a minute of its first commit
    was looked at only on the next pass. The rows move (a commit) and the
    watch asks for a pass now, from memory, with no git."""
    drv._ROW_SIG.clear()
    row = {"title": "t", "lineage_id": "L-new", "branch": "feat", "stage": "agent"}
    row["diff_stat"] = {"files": 0}
    assert drv.rows_moved([row]) is False  # nothing of its own yet
    row = dict(row, stage="committed", diff_stat={"files": 2})
    assert drv.rows_moved([row]) is True  # its first commit
    assert drv.rows_moved([row]) is False  # then only when it moves again
    # New to the watch with work but no item yet: due once.
    other = dict(row, lineage_id="L-other")
    assert drv.rows_moved([row, other]) is True
    assert drv.rows_moved([row, other]) is False
    # Already an item: being new to the watch is not a reason by itself.
    drv._ROW_SIG.clear()
    wo.mutate(lambda d: d["items"].update({"L-new": {"id": "L-new"}}))
    assert drv.rows_moved([row]) is False
    # Another computer's rows are its own business.
    assert drv.rows_moved([dict(row, lineage_id="L-r", device="mac-mini")]) is False


def test_merged_work_ready_to_review_keeps_work_on_every_row(tmp_path, srv):
    """Judge 12 recheck 4: `work` in GET /api/instances was null for 4 to
    13 s after a merge while the sidebar said Ready to review. A merged row
    still marked ready_to_check, with no verify, raised in the overlay and
    every row after it lost its work."""
    trip = Trip(tmp_path, srv, origin=False)
    trip.agent_writes()
    trip.commit_in_session()
    trip.open_work_pass()
    trip.merge("merge")
    trip.open_work_pass()
    assert trip.item()["merged_at"] > 0
    first = {"title": trip.title, "lineage_id": trip.lid, "ready_to_check": True}
    after = {"title": "next", "lineage_id": trip.lid, "verify": None}
    wo.overlay([first, after])
    for row in (first, after):
        assert row["work"] and row["work"]["merged"] is True, row
        assert row["work"]["stage"] in ("deploy", "checking"), row
