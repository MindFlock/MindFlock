"""Judge 10 (bbc8677ff, "the move sits at the door that deletes; Empty
waits its turn"): each test is one fault, written to FAIL on that commit
and to pass once it is fixed. No app code is changed here.

The promise under test (the brief, holding.py, removals.py, the explainer
"Leftovers: nothing is deleted in place"): no press and no pass deletes the
person's bytes in place; a folder that goes is MOVED whole into the holding
folder; the in-place deletes are exactly Empty (the owner's press, which
says what goes) and ``scratch=True`` from four named callers.

Everything runs on throwaway repositories in a scratch MindFlock home (the
``env`` fixture of test_finished_tidy: its own MINDFLOCK_HOME, its own
holding folder from tests/conftest.py). Nothing here talks to tmux.
"""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import holding
from backend.web.core import worktree_gc as gc

from tests.unit.test_finished_tidy import (  # noqa: F401
    commit,
    env,
    git,
    usage,
    write,
)

LATER = 15 * 86400  # a fortnight on: past every age line


def _survives(path, rel):
    """The file ``rel`` of the folder that was at ``path`` still exists:
    where it was, or in the holding folder."""
    if os.path.exists(os.path.join(path, rel)):
        return True
    rec = holding.find(path)
    return bool(rec) and os.path.exists(os.path.join(rec["folder"], rel))


def _bare_with_main(env):
    bare = os.path.join(str(env["tmp"]), "origin.git")
    git(env["tmp"], "init", "-q", "--bare", "-b", "main", bare)
    git(env["repo"], "push", "-q", bare, "main")
    return bare


def _detached_commit(clone):
    """A commit on the clone's detached HEAD: on no branch, no tag, no
    remote (an agent's ``git checkout --detach`` + commit, or a rebase
    stopped half way) → its sha."""
    git(clone, "checkout", "-q", "--detach")
    return commit(clone, "only-here.txt", "a commit that exists nowhere else\n")


def _scratchpad(env, monkeypatch):
    """A Claude Code scratchpad as Disk cleanup finds it: ``<tmp>/claude-
    <uid>/s/<id>`` → (its path, the ledger's temp root)."""
    from backend.web.core import disk_ledger as dl

    tmp = os.path.join(str(env["tmp"]), "TMPDIR")
    claude = os.path.join(tmp, "claude-%d" % os.getuid())
    pad = os.path.join(claude, "s", "1234abcd")
    os.makedirs(pad)
    monkeypatch.setattr(
        dl,
        "ROOTS",
        {"claude": [claude], "tmp": [tmp], "runs": [], "gitnexus_registry": ""},
    )
    return pad


def _classified(env, path):
    from backend.web.core import disk_ledger as dl

    recs = [r for r in dl.discover() if gc.norm(r["path"]) == gc.norm(path)]
    assert recs, dl.discover()
    return dl.classify_all(
        recs, usage(env), dl.Procs([]), after_days=14, now=time.time() + LATER
    )[0]


def _press_or_pass(env, monkeypatch, item, how):
    """Disk cleanup takes ``item``: its button (``disk_ledger.remove``) or
    the background pass under cleanup.mode = auto (``_collect_ledger``,
    nobody pressed anything)."""
    from backend.web.core import disk_ledger as dl
    from backend.web.core import worktree_gc_driver as wgd

    if how == "button":
        return dl.remove(item)
    monkeypatch.setattr(wgd, "build_usage", lambda srv, after_days: usage(env))
    monkeypatch.setattr(dl, "refresh_one", lambda it, u, d: dict(it))
    res = wgd._collect_ledger(None, [item], {"after_days": 14}, 5)
    return "" if res["removed"] else str(res["skipped"])


# ---------------------------------------------------------------- fault 1


@pytest.mark.parametrize("how", ["button", "pass"])
def test_1_disk_cleanup_deletes_a_scratchpad_with_a_detached_commit_in_place(
    env, monkeypatch, how
):
    """Loses the person's work. Disk cleanup's agents' leftovers of kind
    ``scratch`` (a Claude Code scratchpad, ``/tmp/claude-<uid>/s/<id>``)
    have no ``.git`` at their top, so ``removals.remove`` deletes them in
    place (``_tree``): no move, no Put back. Judge 9's fault 5 was answered
    for ``tmp_clone`` only. And the scratchpad's "safe" misses a clone in it
    whose HEAD is detached on a commit of its own: ``checkout_work`` counts
    ``--branches --tags --not --remotes`` for a clone, never HEAD.

    Steps: an agent clones a repository into its scratchpad, checks out
    detached and commits there (or a rebase stops half way); a fortnight
    later Disk cleanup lists the scratchpad "safe" ("no checkout in it
    holds work"); press Remove — or let cleanup.mode = auto do it with
    nobody pressing anything: the folder and the commit are gone for good.
    """
    pad = _scratchpad(env, monkeypatch)
    clone = os.path.join(pad, "proj")
    git(env["tmp"], "clone", "-q", _bare_with_main(env), clone)
    sha = _detached_commit(clone)
    item = _classified(env, pad)
    if not item["safe"]:
        return  # held back: nothing is deleted, the fault is gone
    assert _press_or_pass(env, monkeypatch, item, how) == ""
    assert _survives(pad, os.path.join("proj", "only-here.txt")), (
        "Disk cleanup (%s) deleted the scratchpad %s in place with commit %s "
        "on its clone's detached HEAD (safe: %s)"
        % (how, pad, sha[:8], item.get("safe_reason"))
    )


# ---------------------------------------------------------------- fault 2


@pytest.mark.parametrize("how", ["button", "pass"])
def test_2_disk_cleanup_deletes_a_scratchpads_files_in_place_not_moved(
    env, monkeypatch, how
):
    """Loses the person's bytes outside Empty. "Every removal MOVES the
    folder"; "the in-place deletes are exactly Empty and scratch=True from
    four named callers". Disk cleanup's removal of a scratchpad (and of a
    preview sandbox, ``/tmp/mfpv-*``) is a fifth: ``disk_ledger.remove`` →
    ``removals.remove`` → ``_tree``, because the folder has no ``.git`` at
    its top. Whatever an agent wrote there for the person (a report, a
    data file, a script it was asked to keep) is deleted, not held — by
    the button, and by the background pass under cleanup.mode = auto with
    no press at all.

    Steps: an agent writes report.md in its scratchpad; a fortnight later
    press Remove on it in Disk cleanup (or leave cleanup.mode = auto on):
    Left over → Put away has no row for it; report.md is gone for good.
    """
    pad = _scratchpad(env, monkeypatch)
    write(os.path.join(pad, "report.md"), "what the agent found, for you\n")
    item = _classified(env, pad)
    if not item["safe"]:
        return
    assert _press_or_pass(env, monkeypatch, item, how) == ""
    assert _survives(pad, "report.md"), (
        "Disk cleanup (%s) deleted %s in place: nothing in the holding "
        "folder, no Put back" % (how, pad)
    )


# ---------------------------------------------------------------- fault 3


def test_3_empty_of_a_held_clone_says_nothing_goes_and_takes_a_detached_commit(
    env,
):
    """Loses the person's work behind a wrong count. A held clone (its git
    inside it: a clone-strategy session, a PR review clone, a temp clone)
    has no pin; ``holding.loose`` counts ``--branches --tags --not
    --remotes`` for it, never HEAD. A commit on its detached HEAD (or a
    rebase in progress) is not counted, so the row says nothing of it and
    ``empty(id, seen=0)`` — the press made against that row — passes the
    "more than the dialog said" check and deletes it.

    Steps: a clone-strategy session's agent checks out detached and
    commits (or stops mid-rebase); Delete the session (its clone is put
    away); Left over → Put away: no "commit on no branch" on its row;
    Empty: the commit is gone for good."""
    clone = os.path.join(env["root"], "clone-session")
    git(env["tmp"], "clone", "-q", _bare_with_main(env), clone)
    sha = _detached_commit(clone)
    rec, err = holding.put(clone, "its session was deleted", kind="deleted")
    assert err == "" and rec, err
    # Rewritten for today (round 20, the lead's ruling): there is no count
    # and no Empty that deletes. Move to Trash takes the held clone whole, by
    # one rename, into the Trash: its detached commit is in it, readable,
    # and the Trash's Put Back brings the clone back.
    freed, why = holding.empty(rec["id"])
    assert freed and not why, why
    there = _in_trash("clone-session")
    assert git(there, "cat-file", "-t", sha) == "commit"
    assert git(there, "rev-parse", "HEAD") == sha


def _in_trash(name):
    """The folder named ``name`` in this test's own Trash (tests/conftest.py
    names one: never the owner's)."""
    import glob

    root = os.path.join(os.environ["MINDFLOCK_TRASH_DIR"], "files")
    found = sorted(glob.glob(os.path.join(root, glob.escape(name) + "*")))
    assert found, "%s is not in the Trash (%s)" % (name, os.listdir(root))
    return found[-1]


# ---------------------------------------------------------------- fault 4


def test_4_delete_moves_the_folder_under_a_live_agent_and_empty_takes_its_last_commit(
    env, monkeypatch
):
    """Loses the person's work behind a wrong count. A Delete now moves the
    folder (``session_teardown._wipe`` → ``holding.put``: rename, detach
    HEAD, pin HEAD) BEFORE ``inst.Kill()``, and Kill is what closes the
    agent's tmux session. The agent is still running while its folder is
    moved and its HEAD detached; a ``git commit`` it finishes then (one
    that started before the press, a pre-commit hook still running) lands
    on the detached HEAD, after the pin was taken. Kill's Cleanup deletes
    the branch (the pin holds its old tip). ``holding.loose`` counts only
    the pinned commits, so the Put away row and the Empty check both miss
    the agent's last commit, and Empty takes it.

    Steps: an agent is committing (its pre-commit hook takes a few
    seconds); press Delete (with its branch) meanwhile; Left over → Put
    away says "1 commit here is on no branch"; Empty: the agent's last
    commit, on no branch and in no pin, is gone for good."""
    from backend.session.git.worktree import GitWorktree
    from backend.web.core import session_teardown as st
    from tests.unit.test_finished_tidy import closed

    _entry, path = closed(env, "w1")
    late = {}

    class _Inst:
        Branch = "u/w1"

        def Kill(self):  # noqa: N802 — the engine's spelling
            # The agent is alive until here. Its process works where its
            # folder is (a cwd follows the folder): its commit lands there.
            rec = holding.find(path)
            assert rec, "Delete did not move the folder before Kill"
            late["sha"] = commit(rec["folder"], "last.txt", "the agent's last commit\n")
            # tmux closes, then the engine's Cleanup (branch delete).
            GitWorktree(
                repoPath=env["repo"],
                worktreePath=path,
                sessionName="w1",
                branchName="u/w1",
            ).Cleanup()

    class _Zones:
        def forget(self, *a, **kw):
            pass

        def after_kill(self, *a, **kw):
            pass

    class _Srv:
        _red_zone_monitor = _Zones()

        def _kill_agent_session(self, t):
            pass

        def _workspace_roots(self):
            return [env["root"]]

    rec = st.Teardown(title="w1", worktree=path, wipe=True, delete_branch=True)
    monkeypatch.setattr(st, "_instance_of", lambda r: _Inst())
    monkeypatch.setattr(st, "_folder_users", lambda r: [])
    monkeypatch.setattr(st, "_reopenable_elsewhere", lambda r: False)
    st._wipe(rec, _Srv(), False)
    held = holding.find(path)
    assert held and late.get("sha")
    # Rewritten for today (round 20, the lead's ruling): no count, no Empty
    # that deletes. Move to Trash takes the folder whole; git's note of the
    # worktree stays (its HEAD names the agent's last commit) and the pins
    # stay under Commits kept, so the commit is still held.
    freed, why = holding.empty(held["id"])
    assert freed and not why, why
    keeps = git(env["repo"], "for-each-ref", "--contains", late["sha"])
    listed = git(env["repo"], "worktree", "list", "--porcelain")
    assert keeps or late["sha"] in listed, (
        "after Move to Trash the agent's last commit %s is held by no ref and "
        "no worktree note" % late["sha"][:8]
    )
    assert git(env["repo"], "cat-file", "-t", late["sha"]) == "commit"


# ---------------------------------------------------------------- fault 5


def test_5_pins_pile_up_after_put_back_and_no_row_or_empty_reaches_them(env):
    """Leaves junk. A Put back keeps its pin when no branch holds the
    commit (``_put_back``: "a pin goes only with an Empty"), then drops the
    record: the pin ``refs/mindflock/held/<id>`` is named by nothing —
    ``holding.pins()`` and the list read only held records — so no Empty
    can ever remove it. Each put away / put back of a folder whose HEAD is
    on no branch adds one for ever (git log --all, every git GUI, and the
    commits it holds never go).

    Steps: a worktree on a detached commit; Put it away, Put back, Put it
    away again; Empty everything Left over lists: a refs/mindflock/held/
    ref is still in the repository, and nothing lists it."""
    path = os.path.join(env["root"], "u", "d1")
    git(env["repo"], "worktree", "add", "-q", "--detach", path, "main")
    commit(path, "mine.txt", "a commit on no branch\n")
    rec, err = holding.put(path, "you put it away", kind="put_away")
    assert err == "", err
    holding.put_back(rec["id"])
    rec2, err = holding.put(path, "you put it away", kind="put_away")
    assert err == "", err
    res = holding.empty_many(holding.all_ids())
    assert not res["kept"], res
    left = git(env["repo"], "for-each-ref", "--format=%(refname)", holding.PIN_PREFIX)
    assert not left or set(left.splitlines()) <= set(holding.pins()), (
        "Left over is empty, yet %s still pins commits, and no row names it"
        % left.replace("\n", ", ")
    )


# ---------------------------------------------------------------- fault 6


def test_6_empty_takes_a_nested_clones_unpushed_commits_it_never_counted(env):
    """Loses the person's work behind a wrong count. A held worktree's row
    counts only what its pins hold (``holding.loose``); a full clone inside
    it (an agent's ``git clone`` of a library it patched, its git folder
    inside the worktree, so ``_nested`` skips it: "those inside it move
    with it, untouched") is never asked. Its unpushed commits are in no
    count, so Empty with the row's count takes them.

    Steps: in a session, the agent clones a library into vendor/lib and
    commits a fix there (not pushed); Delete the session; Left over → Put
    away says "1 commit here is on no branch"; Empty: the library fix is
    gone for good."""
    from tests.unit.test_finished_tidy import closed

    _entry, path = closed(env, "w2")
    lib = os.path.join(path, "vendor", "lib")
    git(env["tmp"], "clone", "-q", _bare_with_main(env), lib)
    sha = commit(lib, "fix.txt", "the library fix, not pushed\n")
    assert git(lib, "rev-list", "--count", "HEAD", "--not", "--remotes") == "1"
    rec, err = holding.put(path, "its session was deleted", kind="deleted")
    assert err == "", err
    git(env["repo"], "branch", "-D", "u/w2")  # Delete took its branch (pinned)
    # Rewritten for today (round 20, the lead's ruling): no count, no Empty
    # that deletes. Move to Trash takes the worktree whole, the clone inside
    # it too: the library fix is in the Trash, readable, not pushed.
    freed, why = holding.empty(rec["id"])
    assert freed and not why, why
    lib_there = os.path.join(_in_trash("w2"), "vendor", "lib")
    assert git(lib_there, "cat-file", "-t", sha) == "commit"
    assert git(lib_there, "rev-parse", "HEAD") == sha


# ---------------------------------------------------------------- fault 7


def test_7_a_reclone_moves_the_old_folder_beside_it_not_into_put_away(env):
    """Leaves junk and a wrong word. "Every removal MOVES the folder into
    the holding folder"; the ticket pipeline's re-clone (``make_room``:
    a story's re-provision, a PR review's re-clone after a failed refresh,
    the refresher's workspace) instead renames a folder that holds work to
    ``<path>.kept-<time>`` beside it: no Put away row, no Put back, no
    Empty, and the next failed refresh adds another.

    Steps: a PR review clone with an uncommitted note in it; its refresh
    fails (the PR was force-pushed past what a fetch can reach); the
    review is provisioned again: the old clone sits at
    pr-<n>.kept-<time> next to the new one; Left over → Put away doesn't
    list it."""
    from backend.ticket_ingestion.make_room import make_room
    from pathlib import Path

    ws = os.path.join(str(env["tmp"]), "workspaces")
    os.makedirs(ws)
    clone = os.path.join(ws, "pr-7")
    git(env["tmp"], "clone", "-q", _bare_with_main(env), clone)
    write(os.path.join(clone, "review-notes.md"), "what I found so far\n")
    went = make_room(Path(clone), "PR #7")
    assert not os.path.lexists(clone), went
    assert holding.find(clone), (
        "the old clone went to %s, beside it: Left over's Put away doesn't "
        "list it (%d rows), so it can't be put back or emptied"
        % (went, holding.summary()["count"])
    )


# ---------------------------------------------------------------- fault 8


def test_8_a_pr_clone_that_fails_deletes_what_was_written_at_its_path(
    env, monkeypatch
):
    """Can lose the person's file: ``scratch=True`` points at a folder that
    is not only the failed clone. ``PRProvisioner._clone`` clones straight
    into ``pr-<slug>`` (the ticket path clones into ``.clone-tmp`` for
    exactly this reason: "background processes (e.g. Excalidraw MCP,
    Cursor) that may recreate `directory` mid-clone and drop files into
    it"). When the blobless clone fails it deletes ``pr-<slug>`` in place,
    trusting that only git wrote there; but git removes the folder it made
    when a clone fails, so whatever is left there is someone else's: a
    file the person saved from the editor MindFlock opened on that review
    the last time, which recreated the folder after it was moved aside.

    Steps: a PR review is open in Cursor (MindFlock launched it); its
    refresh fails and the folder is moved aside for a re-clone; while the
    clone runs, the person saves review-notes.md in Cursor; git refuses
    the non-empty folder; MindFlock deletes pr-<slug> with
    review-notes.md in it."""
    import asyncio
    from pathlib import Path
    from types import SimpleNamespace

    from backend.ticket_ingestion import pr_provisioner as pp

    ws = os.path.join(str(env["tmp"]), "workspaces")
    directory = Path(ws) / "pr-8"
    calls = []

    async def fake_network(*argv, timeout=None, **kw):
        calls.append(argv)
        if len(calls) == 1:
            # Meanwhile the editor saves into the path (recreating it), so
            # git refuses it, as it does a non-empty folder.
            write(str(directory / "review-notes.md"), "what I found so far\n")
            return 128, b"", b"fatal: destination path already exists"
        return 128, b"", b"fatal: the full clone fails too"

    monkeypatch.setattr(pp, "_run_network", fake_network)
    monkeypatch.setattr(pp, "apply_transport", lambda url, t: url)
    monkeypatch.setattr(pp, "resolve_transport", lambda cfg: "")
    prov = pp.PRProvisioner(SimpleNamespace(workspace_dir=ws))
    pr = SimpleNamespace(number=8, clone_url="https://example.invalid/r.git")
    with pytest.raises(pp.PRProvisioningError):
        asyncio.run(prov._clone(pr, directory))
    assert _survives(str(directory), "review-notes.md"), (
        "the PR clone's failure deleted %s in place, review-notes.md with it"
        % directory
    )


# ---------------------------------------------------------------- fault 9


def test_9_the_stray_sweep_deletes_a_kept_folder_named_clone_tmp_in_place(env):
    """Unlikely, but an in-place delete of a session's folder: the
    ``scratch=True`` of ``finished_tidy.sweep_strays`` trusts a NAME.
    Every direct child of a workspace root called ``*.clone-tmp`` that sat
    an hour is deleted in place, and ``keep`` ("the folders a session, a
    closed entry or a creation record names (never removed or looked
    into)") is not asked for those. A clone-strategy session's folder is
    ``<workspace>/<sanitized title>``, and the sanitizer keeps dots.

    Steps: start a clone-strategy session titled "notes.clone-tmp"; it
    commits; close it; an hour later the tidy pass runs sweep_strays: the
    closed session's clone and its commit are deleted for good."""
    from backend.web.core import finished_tidy as ft

    ws = os.path.join(str(env["tmp"]), "workspaces")
    os.makedirs(ws)
    clone = os.path.join(ws, "notes.clone-tmp")
    git(env["tmp"], "clone", "-q", _bare_with_main(env), clone)
    commit(clone, "mine.txt", "a commit not pushed\n")
    out = ft.sweep_strays([ws], keep=[clone], now=time.time() + 2 * 3600)
    assert _survives(clone, "mine.txt"), (
        "sweep_strays deleted %s in place though keep named it (%s)" % (clone, out)
    )
