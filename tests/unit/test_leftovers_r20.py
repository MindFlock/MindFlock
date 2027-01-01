"""Leftovers, round 20: judge 19's rulings B1-B5.

B1  a folder is in use only by a process whose working folder or an open
    file is in it; a path in an argument line is a name. MindFlock's own
    tmux server is never "a program running in it".
B2  no doc or screen says a cleanup deletes in place (judge 19 test 2 holds
    the docs; here the screens' words).
B3  a scratch MindFlock (the preview) names its own Trash; os_trash never
    asks the system Trash for a MindFlock on a scratch home.
B4  the commit kept against is the commit applied: one fetch, then a rebase
    or merge of exactly that commit (Rebase and push, Sync, the lead merge,
    the MCP merge).
B5  the put-back after an abort never writes over a save it didn't see:
    such a file is kept first, in a second commit, and named.
"""

from __future__ import annotations

import re


from tests.unit.test_leftovers_r19 import (  # noqa: F401 - the fixture
    MINE,
    ROOT,
    _branch_tracks_env,
    _git,
    _kept,
    _origin_main_is,
    world,
)


# --------------------------------------------------------------------------- #
# B1
# --------------------------------------------------------------------------- #
def test_a_name_in_arguments_or_environment_never_makes_a_folder_in_use():
    from backend.web.core import disk_ledger as dl

    p = dl.Procs(
        [
            {
                "pid": 11,
                "comm": "tmux",
                "cwd": "/elsewhere",
                "files": [],
                "refs": ["/work/first"],
                "env": {},
                "argline": "tmux new-session -d -s mindflock_first -c /work/first",
            },
            {
                "pid": 12,
                "comm": "node",
                "cwd": "/work/second/src",
                "files": [],
                "refs": [],
                "env": {},
            },
            {
                "pid": 13,
                "comm": "sqlite3",
                "cwd": "/",
                "files": ["/work/third/db.sqlite"],
                "refs": [],
                "env": {},
            },
        ]
    )
    assert p.using("/work/first") == ""
    assert p.using("/work/second") == "process 12 (node) is running in it"
    assert p.using("/work/third") == "process 13 (sqlite3) has a file in it open"
    # Still there for "whose is it" (Disk cleanup's owner column).
    assert [h["pid"] for h in p.holders("/work/first")] == [11]


def test_mindflocks_own_tmux_server_is_left_out_of_the_reading(monkeypatch):
    from backend.web.core import disk_ledger as dl

    recs = [
        {"pid": 500, "comm": "tmux: server", "cwd": "/work/first"},
        {"pid": 501, "comm": "zsh", "cwd": "/work/first"},
        {"pid": 502, "comm": "node", "cwd": "/work/x"},  # a reused pid: kept
    ]
    monkeypatch.setattr(dl, "own_servers", lambda: {500, 502})
    assert [r["pid"] for r in dl._without_own_servers(recs)] == [501, 502]
    monkeypatch.setattr(dl, "own_servers", lambda: set())
    assert len(dl._without_own_servers(recs)) == 3


def test_own_servers_asks_the_mux_for_the_servers_pid(monkeypatch):
    from backend.session import mux
    from backend.web.core import disk_ledger as dl

    calls = []

    class CP:
        returncode = 0
        stdout = "4242\n"

    monkeypatch.setattr(mux, "available", lambda: True)
    monkeypatch.setattr(mux, "run", lambda argv, **k: calls.append(argv) or CP())
    assert dl.own_servers() == {4242}
    assert calls == [["tmux", "display-message", "-p", "#{pid}"]]
    CP.returncode = 1
    assert dl.own_servers() == set()
    monkeypatch.setattr(mux, "run", lambda *a, **k: (_ for _ in ()).throw(OSError()))
    assert dl.own_servers() == set()


def test_a_fake_proc_root_is_never_filtered(tmp_path, monkeypatch):
    """The real reading leaves MindFlock's tmux out; a test's fake /proc
    (proc_root given) is read as it is."""
    from backend.web.core import disk_ledger as dl

    asked = []
    monkeypatch.setattr(dl, "own_servers", lambda: asked.append(1) or set())
    (tmp_path / "proc").mkdir()
    dl.Procs.scan(str(tmp_path / "proc"))
    assert asked == []


# --------------------------------------------------------------------------- #
# B2: the screens' words
# --------------------------------------------------------------------------- #
def test_no_screen_says_a_removal_deletes_in_place():
    said = []
    for path in (ROOT / "frontend" / "src").rglob("*.ts*"):
        if "__tests__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for phrase in (
            "Permanently delete",
            "deleted for good",
            "permanently (",
            "there is no trash",
            "This cannot be undone.",
        ):
            if phrase in text:
                said.append("%s: %r" % (path.relative_to(ROOT), phrase))
    assert not said, said


def test_no_doc_says_a_removal_deletes_in_place():
    """Every doc, not just the two judge 19 reads: a removal moves the folder
    into the holding folder; Move to Trash is the person's, from Left over.
    (CHANGELOG keeps what older versions did.)"""
    words = re.compile(
        r"deleted (\*\*)?permanently|deleted for good|delete(d)? it for good|"
        r"no trash or holding folder|guarded `?rmtree|Delete permanently|"
        r"permanently delete",
        re.I,
    )
    said = []
    for path in [
        ROOT / "README.md",
        ROOT / "AGENTS.md",
        *(ROOT / "docs").rglob("*.md"),
    ]:
        if not path.is_file():
            continue
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if words.search(line):
                said.append("%s:%d: %s" % (path.relative_to(ROOT), n, line.strip()))
    assert not said, said


# --------------------------------------------------------------------------- #
# B3
# --------------------------------------------------------------------------- #
def test_a_scratch_home_never_reaches_the_system_trash(tmp_path, monkeypatch):
    from backend.web.core import os_trash

    monkeypatch.delenv(os_trash.ENV, raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    real = tmp_path / "me"
    (real / ".mindflock").mkdir(parents=True)
    monkeypatch.setattr(os_trash, "_real_home", lambda: str(real))
    asked = []
    for name in ("_where_mac", "_where_windows", "_where_fd"):
        monkeypatch.setattr(
            os_trash, name, lambda p, n=name: asked.append(n) or ("/T", "")
        )
    # A scratch MINDFLOCK_HOME
    monkeypatch.setenv("HOME", str(real))
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "scratch" / "mf"))
    trash, why = os_trash.where(str(tmp_path))
    assert trash == "" and "scratch home" in why and "never uses your Trash" in why
    # A scratch HOME
    monkeypatch.delenv("MINDFLOCK_HOME")
    monkeypatch.setenv("HOME", str(tmp_path / "scratch"))
    trash, why = os_trash.where(str(tmp_path))
    assert trash == "" and "scratch home" in why
    assert asked == []
    # The person's own: asked.
    monkeypatch.setenv("HOME", str(real))
    monkeypatch.setenv("MINDFLOCK_HOME", str(real / ".mindflock"))
    assert os_trash.where(str(tmp_path)) == ("/T", "")
    assert asked
    # A named Trash wins, scratch or not.
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "scratch" / "mf"))
    monkeypatch.setenv(os_trash.ENV, str(tmp_path / "T"))
    assert os_trash.where(str(tmp_path))[0] == str(tmp_path / "T")


def test_a_refused_trash_moves_nothing(tmp_path, monkeypatch):
    from backend.web.core import os_trash

    monkeypatch.delenv(os_trash.ENV, raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "scratch"))
    d = tmp_path / "held"
    d.mkdir()
    (d / "f").write_text("x")
    where, why = os_trash.move(str(d), "a test")
    assert where == "" and "scratch home" in why and (d / "f").read_text() == "x"


def test_the_preview_trash_cannot_be_pointed_elsewhere(tmp_path):
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        from mfpreview import sandbox as sbm
    finally:
        sys.path.pop(0)
    assert "MINDFLOCK_TRASH_DIR" in sbm._RESERVED_ENV


# --------------------------------------------------------------------------- #
# B4: the commit kept against is the commit applied
# --------------------------------------------------------------------------- #
def test_no_site_that_keeps_first_runs_git_pull():
    """``git pull`` fetches again: a site that keeps first must apply what it
    kept against (the person's own printed lines aside)."""
    from backend.web.core import holding
    from tests.unit.test_leftovers_r19 import rewriters

    found = rewriters()
    for key, why in holding.REWRITES.items():
        if why.startswith("the person's own"):
            continue
        kinds = " ".join(found.get(key, ()))
        assert "pull" not in kinds, (key, kinds)


def _before(monkeypatch, module, word, side_effect):
    real = module._git
    done = []

    def wrapped(*args, **kw):
        if word in args and not done:
            done.append(1)
            side_effect()
        return real(*args, **kw)

    monkeypatch.setattr(module, "_git", wrapped)


def test_rebase_and_push_rebases_onto_the_commit_it_kept_against(world, monkeypatch):
    from backend.web.core import shared_branch

    work, o = world["work"], world["origin"]
    (work / ".env").write_text(MINE)
    (work / "b.txt").write_text("b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "mine")
    (o / "c.txt").write_text("c\n")
    _git(o, "add", "c.txt")
    _git(o, "commit", "-q", "-m", "fetched")
    fetched = _git(o, "rev-parse", "HEAD")

    def push():
        _branch_tracks_env(o, "late")
        _origin_main_is(world, "late")

    _before(monkeypatch, shared_branch, "rebase", push)
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 200, body
    assert _git(work, "rev-parse", "HEAD~1") == fetched
    assert (work / ".env").read_text() == MINE


def test_a_fetch_meanwhile_never_changes_what_the_rebase_applies(world, monkeypatch):
    """Another fetch (an editor's background fetch, the branch picker's
    fetch --prune) moves refs/remotes/origin/main between the keep and the
    rebase: the rebase still applies the commit kept against, never the
    remote-tracking ref as it is by then."""
    from backend.web.core import shared_branch

    work, o = world["work"], world["origin"]
    (work / "b.txt").write_text("b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "mine")
    (o / "c.txt").write_text("c\n")
    _git(o, "add", "c.txt")
    _git(o, "commit", "-q", "-m", "fetched")
    fetched = _git(o, "rev-parse", "HEAD")

    def fetch_meanwhile():
        (o / "late.txt").write_text("late\n")
        _git(o, "add", "late.txt")
        _git(o, "commit", "-q", "-m", "late")
        _git(work, "fetch", "-q", "origin")

    _before(monkeypatch, shared_branch, "rebase", fetch_meanwhile)
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 200, body
    late = _git(o, "rev-parse", "HEAD")
    assert _git(work, "rev-parse", "origin/main") == late  # the ref did move
    assert _git(work, "rev-parse", "HEAD~1") == fetched
    assert not (work / "late.txt").exists()


def test_the_sync_job_rebases_or_merges_the_kept_tip():
    from backend.web.core.flight_kinds import sync

    tip = "a" * 40
    for how, verb in (("rebase", "rebase"), ("merge", "merge")):
        text = sync._script({"how": how}, "main", "origin/main", True, tip=tip)
        assert re.search(r"git %s .*%s\b" % (verb, tip), text), text
        assert "git pull" not in text and "fetch" not in text
        off = sync._script({"how": how}, "main", "origin/main", True, False, tip=tip)
        assert "core.hooksPath" in off and tip in off
    assert "Merge origin/main" in sync._script(
        {"how": "merge"}, "m", "origin/main", True, tip=tip
    )


def test_the_sync_step_hands_its_kept_tip_to_the_job(world, monkeypatch):
    from backend.providers import tree_guard
    from backend.web.core import flight_driver
    from backend.web.core.flight_kinds import sync

    work = world["work"]
    _git(work, "checkout", "-q", "-b", "feature")
    (world["origin"] / "c.txt").write_text("c\n")
    _git(world["origin"], "add", "c.txt")
    _git(world["origin"], "commit", "-q", "-m", "upstream")
    ran = []
    monkeypatch.setattr(flight_driver, "worktree_of", lambda f: str(work))
    monkeypatch.setattr(flight_driver, "run_shell", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(tree_guard, "untrusted", lambda **_k: False)
    detail = sync._start(
        {"id": "f", "session": "s"},
        {"id": "st", "config": {"with": "main", "how": "rebase", "fetch": True}},
    )
    tip = _git(work, "rev-parse", "origin/main")
    assert detail["onto"] == tip and tip in ran[0][2]


def test_the_lead_merge_merges_the_commit_it_kept_against(world, monkeypatch):
    from backend.web.core import git_merge

    work = world["work"]
    _git(work, "checkout", "-q", "-b", "piece")
    (work / "p.txt").write_text("p\n")
    _git(work, "add", "p.txt")
    _git(work, "commit", "-q", "-m", "the piece")
    kept_at = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "main")
    late = []

    def worker_commits():
        # The worker commits on its branch while the lead merges.
        tree = _git(work, "rev-parse", "piece^{tree}")
        sha = _git(work, "commit-tree", tree, "-p", "piece", "-m", "late")
        _git(work, "update-ref", "refs/heads/piece", sha)
        late.append(sha)

    real = git_merge._git

    def wrapped(path, *args, **kw):
        if "merge" in args and "--no-ff" in args and not late:
            worker_commits()
        return real(path, *args, **kw)

    monkeypatch.setattr(git_merge, "_git", wrapped)
    res = git_merge.merge_into(str(work), "piece")
    assert res["result"] == "clean", res
    assert _git(work, "rev-parse", "HEAD^2") == kept_at != late[0]
    assert _git(work, "log", "-1", "--format=%s") == "Merge branch 'piece'"


def test_the_mcp_merge_merges_the_commit_it_kept_against(world, monkeypatch):
    from backend.mcp import gitlocal

    work = world["work"]
    _git(work, "checkout", "-q", "-b", "worker")
    (work / "w.txt").write_text("w\n")
    _git(work, "add", "w.txt")
    _git(work, "commit", "-q", "-m", "work")
    kept_at = _git(work, "rev-parse", "HEAD")
    _git(work, "checkout", "-q", "main")
    (work / "m.txt").write_text("m\n")
    _git(work, "add", "m.txt")
    _git(work, "commit", "-q", "-m", "main moves")
    real = gitlocal._RUN
    late = []

    def wrapped(argv, **kw):
        if "merge" in argv and not late:
            tree = _git(work, "rev-parse", "worker^{tree}")
            sha = _git(work, "commit-tree", tree, "-p", "worker", "-m", "late")
            _git(work, "update-ref", "refs/heads/worker", sha)
            late.append(sha)
        return real(argv, **kw)

    monkeypatch.setattr(gitlocal, "_RUN", wrapped)
    assert gitlocal.merge_branch(str(work), "worker") in ("", None)
    assert _git(work, "rev-parse", "HEAD^2") == kept_at
    assert gitlocal.merge_branch(str(work), "nosuch").startswith("there is no branch")


# --------------------------------------------------------------------------- #
# B5
# --------------------------------------------------------------------------- #
def _conflicting(world):
    work, o = world["work"], world["origin"]
    (work / "notes.txt").write_text("first draft\n")
    (work / "a.txt").write_text("mine\n")
    _git(work, "commit", "-q", "-am", "mine")
    (o / "a.txt").write_text("upstream\n")
    _git(o, "commit", "-q", "-am", "upstream")
    return work


def test_a_save_made_while_the_rebase_ran_is_kept_and_named(world, monkeypatch):
    """The twin of judge 19's test 5, the save made right before the
    ``rebase <sha>`` runs."""
    from backend.web.core import shared_branch

    work = _conflicting(world)
    newer = "saved again while the rebase ran\n"
    _before(
        monkeypatch,
        shared_branch,
        "rebase",
        lambda: (work / "notes.txt").write_text(newer),
    )
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 409, body
    assert _kept(work, newer)
    assert body["newer"]["paths"] == ["notes.txt"]
    assert body["newer"]["ref"].startswith("refs/mindflock/kept/rebase-remote-newer-")
    assert "nothing changed" not in body["error"]
    assert "notes.txt was saved while the rebase ran" in body["error"]
    assert body["newer"]["ref"] in body["error"]
    # The checkout is as it was before the rebase; the newer bytes kept.
    assert (work / "notes.txt").read_text() == "first draft\n"
    show = _git(work, "show", body["newer"]["ref"] + ":notes.txt")
    assert show + "\n" == newer
    parent = _git(work, "rev-parse", body["newer"]["ref"] + "^")
    assert parent == _git(work, "rev-parse", body["kept"])


def test_what_git_wrote_is_put_back_without_a_second_keep(world):
    """A file the abort removed or reset is git's doing: put back, no
    second commit, "nothing changed" stays true."""
    from backend.web.core import holding

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "tpl")
    _git(work, "fetch", "-q", "origin")
    tip = _git(work, "rev-parse", "origin/tpl")
    kept = holding.keep_rewrite(str(work), "merge", "w", [tip])
    (work / ".env").write_text("TOKEN=\n")  # the incoming commit's bytes
    newer: dict = {}
    put, still = holding.put_back_kept(str(work), kept["ref"], [tip], newer)
    assert put == [".env"] and still == [] and newer == {}
    assert (work / ".env").read_text() == MINE
    assert holding.newer_words(newer, "merge") == ""


def test_a_save_that_cannot_be_kept_is_never_written_over(world, monkeypatch):
    from backend.web.core import holding

    work = world["work"]
    (work / "notes.txt").write_text("first\n")
    kept = holding.keep_rewrite(
        str(work), "merge", "w", [_git(work, "rev-parse", "HEAD")]
    )
    if not kept["ref"]:
        kept = {"ref": holding.keep_worktree(str(work), "merge", "w", [])[0]}
    (work / "notes.txt").write_text("newer\n")
    monkeypatch.setattr(holding, "_keep_newer", lambda run, ref, paths: "")
    newer: dict = {}
    put, still = holding.put_back_kept(str(work), kept["ref"], [], newer)
    assert still == ["notes.txt"] and put == [] and newer == {}
    assert (work / "notes.txt").read_text() == "newer\n"


def test_the_lead_merge_names_a_save_made_while_it_ran(world, monkeypatch):
    from backend.web.core import git_merge

    work = world["work"]
    (work / "notes.txt").write_text("first\n")
    (work / "a.txt").write_text("lead\n")
    _git(work, "commit", "-q", "-am", "lead")
    _git(work, "checkout", "-q", "-b", "piece", "HEAD~1")
    (work / "a.txt").write_text("piece\n")
    _git(work, "commit", "-q", "-am", "piece")
    _git(work, "checkout", "-q", "main")
    real = git_merge._git
    done = []

    def wrapped(path, *args, **kw):
        if "--no-ff" in args and not done:
            done.append(1)
            (work / "notes.txt").write_text("saved meanwhile\n")
        return real(path, *args, **kw)

    monkeypatch.setattr(git_merge, "_git", wrapped)
    res = git_merge.merge_into(str(work), "piece")
    assert res["result"] == "conflict", res
    assert res["newer"]["paths"] == ["notes.txt"]
    assert "saved while the merge ran" in res["error"]
    assert _kept(work, "saved meanwhile\n")


def test_the_newer_keep_is_listed_under_commits_kept(world):
    from backend.web.core import holding

    work = world["work"]
    (work / "notes.txt").write_text("first\n")
    ref, why = holding.keep_worktree(str(work), "rebase-remote", "w", [])
    assert ref and not why
    (work / "notes.txt").write_text("newer\n")
    newer: dict = {}
    holding.put_back_kept(str(work), ref, [], newer)
    refs = _git(work, "for-each-ref", "--format=%(refname)", holding.KEPT_PREFIX)
    assert newer["ref"] in refs.splitlines()
