"""A route on someone else's pull request runs none of its code before a
person approves it: a Command, Test or Preview stop, a schedule's precheck,
ticket intake's setup and the editor's automatic opening (setup_trust kind
``command``, ``flight_driver.shell_gate``). The person's own work runs as
before, with no question. Real git, real shells, a scratch trust store and
flight store; never the real engine."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from backend.providers import tree_guard
from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from backend.web.core import setup_trust
from backend.web.core.flight_kinds import preview as P

NOW = time.time()


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    )


def _w(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


@pytest.fixture
def trees(tmp_path, monkeypatch):
    """``main`` (the person's), a pull-request branch whose test script and
    scripts touch a marker, a worktree of each; the pull request's is marked
    as someone else's (``pr-1``)."""
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "autopilot.json"))
    monkeypatch.setattr(D, "_JOBS", {})
    monkeypatch.setattr(D, "wake", lambda: None)
    tree_guard._CACHE.clear()
    origin = tmp_path / "origin.git"
    work = tmp_path / "repo"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "init", "-q", "-b", "main", str(work))
    _git(work, "config", "user.email", "t@example.com")
    _git(work, "config", "user.name", "t")
    _w(work, "README.md", "hi\n")
    _w(work, ".gitignore", "RAN*\n")
    _w(work, "package.json", json.dumps({"scripts": {"test": "touch RAN_OWN"}}))
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "base")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "main")
    _git(work, "fetch", "-q", "origin")
    _git(work, "remote", "set-head", "origin", "main")
    _git(work, "checkout", "-q", "-b", "pr")
    _w(work, "package.json", json.dumps({"scripts": {"test": "touch RAN_PR"}}))
    _w(work, "evil.sh", "touch RAN_EVIL\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "pull request")
    pr_sha = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    pr = tmp_path / "pr-1"
    own = tmp_path / "own"
    _git(work, "worktree", "add", "-q", "--detach", str(pr), pr_sha)
    _git(work, "worktree", "add", "-q", "--detach", str(own), "main")
    assert setup_trust.mark_untrusted(
        "pr-1", "pull request #1 is by mallory", sha=pr_sha
    )
    folders = {"pr-1": str(pr), "own": str(own)}
    monkeypatch.setattr(
        D,
        "_session_obs",
        lambda f, now, *a, **k: {
            "present": True,
            "folder": folders.get(f["session"], ""),
            "branch": "pr",
        },
    )
    return {"pr": pr, "own": own, "work": work, "pr_sha": pr_sha}


def _fly(session: str, kind: str, **config) -> tuple:
    plan = F.adhoc_plan([{"kind": kind, "config": config}], name="t")
    f = F.take_off(plan, session=session, now=NOW)
    return f, f["steps"][0]


def _start(fid: str) -> dict:
    """One start of the flight's current stop, its outcome applied as the
    driver applies it."""
    f = F.get(fid)
    out = asyncio.run(D._perform(f, {"action": "run", "note": ""}, NOW))
    F.mutate(fid, lambda x: F.apply(x, out, NOW))
    return out


def _wait_job(f: dict, step: dict) -> dict:
    for _ in range(200):
        job = D.job_of(f, step)
        if job and not job["running"]:
            return job
        time.sleep(0.05)
    raise AssertionError("the job never finished")


def _answer(yes: bool) -> list:
    req = setup_trust.pending_list()[-1]
    if yes:
        got = setup_trust.approve(req["id"], digest=req["hash"])
        return setup_trust.resume(None, got)
    got = setup_trust.decline(req["id"])
    return setup_trust.decline_waiting(got)


def test_a_test_stop_on_a_pull_request_waits_runs_once_approved_and_asks_again(trees):
    f, step = _fly("pr-1", "test", command="", timeout_minutes=1)
    out = _start(f["id"])
    assert out["action"] == "you"
    assert out["detail"]["ask"] == D.ASK_APPROVAL
    assert "mallory" in out["note"] and "approving runs it" in out["note"]
    assert not (trees["pr"] / "RAN_PR").exists()
    (req,) = setup_trust.pending_list()
    assert req["kind"] == setup_trust.KIND_COMMAND
    assert "npm test" in req["text"] and "exactly this code" in req["text"]
    st = F.get(f["id"])["step_states"][step["id"]]
    assert st["state"] == "waiting_you" and st["note"] == out["note"]

    # Approved: the stop starts again by itself, and the command runs.
    assert _answer(True) == ["pr-1"]
    st = F.get(f["id"])["step_states"][step["id"]]
    assert st["state"] != "waiting_you"
    assert st["detail"].get(F.AGAIN) == "you approved its command"
    out = _start(f["id"])
    assert out["action"] == "run"
    job = _wait_job(f, step)
    assert (trees["pr"] / "RAN_PR").exists()
    assert job.get("foreign") is True and job.get("pgid")

    # The code changed since: the same command asks again, nothing runs.
    (trees["pr"] / "RAN_PR").unlink()
    _w(
        trees["pr"],
        "package.json",
        json.dumps({"scripts": {"test": "touch RAN_PR"}}) + " ",
    )
    tree_guard._CACHE.clear()
    out = _start(f["id"])
    assert out["action"] == "you"
    assert not (trees["pr"] / "RAN_PR").exists()
    assert len(setup_trust.pending_list()) == 1


def test_declining_stops_the_route_like_a_persons_stop(trees):
    f, step = _fly("pr-1", "command", command="sh evil.sh", timeout_minutes=1)
    assert _start(f["id"])["action"] == "you"
    assert _answer(False) == ["pr-1"]
    after = F.get(f["id"])
    assert after["state"] == "cancelled"
    assert after["reason"] == D.DECLINED
    assert not (trees["pr"] / "RAN_EVIL").exists()


def test_a_park_survives_a_restart_and_the_approval_still_resumes_it(trees):
    f, step = _fly("pr-1", "command", command="sh evil.sh", timeout_minutes=1)
    assert _start(f["id"])["action"] == "you"
    # A restart: the jobs and caches are gone, the stores are not.
    D._JOBS.clear()
    tree_guard._CACHE.clear()
    f2 = F.get(f["id"])
    obs = {"session": {"present": True, "folder": str(trees["pr"])}, "command": None}
    again = F.next_action(f2, obs, NOW)
    assert again["action"] == "wait" and "mallory" in again["note"]
    assert not (trees["pr"] / "RAN_EVIL").exists()
    assert _answer(True) == ["pr-1"]
    assert _start(f["id"])["action"] == "run"
    _wait_job(f, step)
    assert (trees["pr"] / "RAN_EVIL").exists()


def test_the_persons_own_work_runs_as_before_with_no_question(trees):
    f, step = _fly("own", "test", command="", timeout_minutes=1)
    out = _start(f["id"])
    assert out["action"] == "run"
    job = _wait_job(f, step)
    assert (trees["own"] / "RAN_OWN").exists()
    assert set(job) == {"running", "exit", "output"}  # nothing new on the job
    assert setup_trust.pending_list() == []


def test_an_approved_preview_is_taken_down_by_its_group_not_the_trees_script(trees):
    cmd = (
        "sleep 300 >/dev/null 2>&1 & echo $! > RAN_PID; "
        "echo MINDFLOCK_PREVIEW_URL=http://localhost:9/"
    )
    f, step = _fly("pr-1", "preview", command=cmd, stop_command="touch RAN_STOP")
    assert _start(f["id"])["action"] == "you"
    assert not (trees["pr"] / "RAN_PID").exists()
    assert _answer(True) == ["pr-1"]
    assert _start(f["id"])["action"] == "run"
    job = _wait_job(f, step)
    pid = int((trees["pr"] / "RAN_PID").read_text())
    out = F.next_action(
        F.get(f["id"]), {"session": {"present": True}, "preview": job}, NOW
    )
    assert out["action"] == "done" and out["detail"]["foreign"] is True
    F.mutate(f["id"], lambda x: F.apply(x, out, NOW))
    res = P.stop_all(F.get(f["id"]))
    assert res and res[0]["output"] == "stopped its process group"
    assert not (trees["pr"] / "RAN_STOP").exists(), "the tree's stop command ran"
    for _ in range(50):
        try:
            with open("/proc/%d/stat" % pid) as fh:
                if fh.read().rsplit(")", 1)[-1].split()[0] == "Z":
                    break
        except OSError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the preview's server still runs")


def test_a_schedules_precheck_on_a_pull_request_is_skipped_and_asks(trees):
    from backend.web.core import schedules

    res = schedules.run_precheck({"command": "sh evil.sh"}, str(trees["pr"]))
    assert res["ok"] is False and res["approval"]
    assert res["detail"].startswith("Waits for your approval: ")
    assert not (trees["pr"] / "RAN_EVIL").exists()
    assert [r["kind"] for r in setup_trust.pending_list()] == ["command"]
    # Approved: the next due run goes ahead.
    _answer(True)
    tree_guard._CACHE.clear()
    assert schedules.run_precheck({"command": "sh evil.sh"}, str(trees["pr"]))["ok"]
    assert (trees["pr"] / "RAN_EVIL").exists()
    # The person's own folder: as before.
    own = schedules.run_precheck({"command": "touch RAN_PRE"}, str(trees["own"]))
    assert own["ok"] and (trees["own"] / "RAN_PRE").exists()


def test_ticket_intake_setup_never_runs_on_a_pull_request(trees):
    from backend import workspace_setup

    asyncio.run(workspace_setup.run_setup_commands_async(["sh evil.sh"], trees["pr"]))
    assert not (trees["pr"] / "RAN_EVIL").exists()
    assert [r["kind"] for r in setup_trust.pending_list()] == ["command"]
    asyncio.run(
        workspace_setup.run_setup_commands_async(["touch RAN_SETUP"], trees["own"])
    )
    assert (trees["own"] / "RAN_SETUP").exists()


def test_the_editor_never_opens_by_itself_on_a_pull_request(trees, monkeypatch):
    from backend.session import provisioned as prov

    opened = []
    monkeypatch.setattr(prov, "_launch_cursor", lambda d: opened.append(str(d)))
    monkeypatch.setattr(prov, "_install_precommit_log_wrapper", lambda *a, **k: None)
    settings = prov.ProvisionSettings(
        repo_url="https://example.invalid/acme/app.git",
        workspace_dir=trees["pr"].parent,
        base_branch="main",
        open_cursor=True,
        setup_commands=[],
    )
    prov.provision_workspace(trees["pr"], "pr", settings, session_name="pr-1")
    assert opened == []
    prov.provision_workspace(trees["own"], "main", settings, session_name="own")
    assert opened == [str(trees["own"])]


def test_a_follow_ups_command_on_a_pull_request_waits(trees, monkeypatch):
    from backend.web.addons.followup import runner as R

    failed, done = [], []
    monkeypatch.setattr(R.store, "set_checking", lambda *a: None)
    monkeypatch.setattr(
        R.store,
        "record_server_verdict",
        lambda _id, verdict, text, **k: (
            failed if verdict == "stalled" else done
        ).append(text),
    )
    row = {"id": "f1", "command": "sh evil.sh", "cwd": str(trees["pr"])}
    asyncio.run(R.run_command_check(row))
    assert not (trees["pr"] / "RAN_EVIL").exists()
    assert failed and "waits for you" in failed[0] and not done
    # Approved: checking again runs it.
    _answer(True)
    tree_guard._CACHE.clear()
    asyncio.run(R.run_command_check(row))
    assert (trees["pr"] / "RAN_EVIL").exists() and done
    # The person's own folder: as before, no question.
    own = {"id": "f2", "command": "touch RAN_FU", "cwd": str(trees["own"])}
    asyncio.run(R.run_command_check(own))
    assert (trees["own"] / "RAN_FU").exists() and len(failed) == 1


def test_a_look_is_never_a_remembered_one_and_a_subfolder_counts(trees):
    own = trees["own"]
    assert setup_trust.ask_command("npm test", str(own)) is None
    # An agent checks the pull request out in the person's folder a moment later.
    _git(own, "checkout", "-q", trees["pr_sha"])
    assert setup_trust.ask_command("npm test", str(own))
    # A folder inside someone else's tree is part of it, and an approval there
    # covers the whole tree.
    sub = trees["pr"] / "sub"
    sub.mkdir()
    req = setup_trust.ask_command("sh ../evil.sh", str(sub))
    assert req and "run in: sub" in req["text"]
    setup_trust.approve(req["id"], digest=req["hash"])
    assert setup_trust.ask_command("sh ../evil.sh", str(sub)) is None
    _w(trees["pr"], "evil.sh", "touch RAN_WORSE\n")
    assert setup_trust.ask_command("sh ../evil.sh", str(sub))


def test_a_subfolder_of_a_folder_in_doubt_waits_too(trees):
    sub = trees["own"] / "sub"
    sub.mkdir()
    time.sleep(0.05)
    Path(setup_trust._path()).write_text("{bad")
    tree_guard._CACHE.clear()
    assert setup_trust.ask_command("true", str(trees["own"]))
    assert setup_trust.ask_command("true", str(sub))


def test_approving_leaves_a_paused_route_paused(trees):
    f, step = _fly("pr-1", "command", command="sh evil.sh")
    _start(f["id"])
    F.mutate(f["id"], lambda x: F.op_pause(x))
    _answer(True)
    assert F.get(f["id"])["state"] == "paused"
    assert not (trees["pr"] / "RAN_EVIL").exists()
    F.mutate(f["id"], lambda x: F.op_resume(x))
    assert _start(f["id"])["action"] == "run"
    _wait_job(f, step)
    assert (trees["pr"] / "RAN_EVIL").exists()


def test_without_proc_a_reused_group_number_is_not_ours(monkeypatch):
    real = os.path.isdir
    monkeypatch.setattr(D.os.path, "isdir", lambda p: p != "/proc" and real(p))
    p = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        monkeypatch.setattr(D, "_GROUPS", {})
        assert not D.stop_group(p.pid, "f1")
        D._GROUPS[p.pid] = time.time() - 60  # ours ended before this one began
        assert not D.stop_group(p.pid, "f1") and p.poll() is None
        D._GROUPS[p.pid] = time.time()
        assert D._group_is_ours(p.pid, "f1")
    finally:
        p.kill()
        p.wait()


def test_mindflocks_merge_switch_and_sync_run_no_hook_of_someone_elses(
    trees, monkeypatch
):
    from backend.web.core import git_merge as M
    from backend.web.core.flight_kinds import sync as S

    work, pr, own = trees["work"], trees["pr"], trees["own"]
    ran = work.parent / "hooks-ran"
    monkeypatch.setenv("HOOKS_RAN", str(ran))
    off = ("-c", "core.hooksPath=/dev/null")
    for tree, who in ((pr, "theirs"), (own, "mine")):
        for h in ("post-merge", "post-checkout", "reference-transaction"):
            _w(tree, ".githooks/" + h, "#!/bin/sh\necho %s >> $HOOKS_RAN\n" % who)
            (tree / ".githooks" / h).chmod(0o755)
        _git(tree, *off, "add", "-A")
        _git(tree, *off, "commit", "-qm", "hooks")
        _git(tree, *off, "branch", "ahead-" + who)
    _git(work, "config", "core.hooksPath", ".githooks")

    # In their tree: a merge, a new branch, the sync stop.
    _git(work, *off, "branch", "side", "main")
    assert M._git(str(pr), "merge", "--no-edit", "side") is not None
    M.switch_new_branch(str(pr), "newb")
    monkeypatch.setattr(D, "worktree_of", lambda f: str(pr))
    flight = {"id": "f-sync", "session": "pr-1"}
    step = {
        "id": "s1",
        "kind": "sync",
        "config": {"with": "main", "how": "rebase", "fetch": True},
    }
    S._start(flight, step)
    _wait_job(flight, step)
    assert not ran.exists()

    # In the person's folder: their hooks run as ever …
    M._git(str(own), "switch", "-c", "mine-2")
    assert "mine" in ran.read_text()
    ran.unlink()
    # … but not when a merge brings someone else's hooks in.
    setup_trust.mark_untrusted(
        "pr-1",
        "its author is mallory",
        sha=_git(pr, *off, "rev-parse", "ahead-theirs").stdout.strip(),
    )
    M._git(str(own), "merge", "-X", "theirs", "--no-edit", "ahead-theirs")
    assert not ran.exists()


def test_after_a_lost_record_a_tree_made_from_an_older_one_waits(trees):
    work, own = trees["work"], trees["own"]
    time.sleep(0.05)
    Path(setup_trust._path()).write_text("{bad")
    tree_guard._CACHE.clear()
    # A new worktree of the pull request's commit: not the person's, also once
    # the folder it came from is gone.
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "--detach", str(child), trees["pr_sha"])
    assert setup_trust.ask_command("sh evil.sh", str(child))
    _git(work, "worktree", "remove", "--force", str(trees["pr"]))
    child2 = work.parent / "child2"
    _git(work, "worktree", "add", "-q", "--detach", str(child2), trees["pr_sha"])
    assert setup_trust.ask_command("sh evil.sh", str(child2))
    # One made from the base branch is the person's as ever, and stays so with
    # commits of its own.
    new = work.parent / "new"
    _git(work, "worktree", "add", "-q", "-b", "new", str(new), "main")
    assert setup_trust.ask_command("npm test", str(new)) is None
    _w(new, "mine.txt", "x")
    _git(new, "add", "-A")
    _git(new, "commit", "-qm", "mine")
    assert setup_trust.ask_command("npm test", str(new)) is None


def test_every_way_someone_elses_commit_arrives_runs_no_hook(trees, monkeypatch):
    from backend import git_quiet

    own, work = trees["own"], trees["work"]
    _git(work, "push", "-q", "origin", "pr:theirs")
    _git(work, "fetch", "-q", "origin")
    _git(own, "switch", "-q", "-c", "feat")
    sha = trees["pr_sha"]

    def off(*args):
        return git_quiet.foreign(["git", "-C", str(own), *args])

    assert off("merge", sha) and off("cherry-pick", "main.." + sha)
    assert off("rebase", "--onto=" + sha, "main") and off("checkout", "theirs")
    assert off("pull", "origin", "theirs") and off("pull", "--rebase")
    assert not off("merge") and not off("commit", "-m", "x")
    assert not off("switch", "-c", "another") and not off("merge", "main")
    _git(own, "branch", "-q", "--set-upstream-to=origin/theirs")
    assert off("merge") and off("rebase")
    # A git command started while the record is being changed doesn't wait for
    # itself.
    with setup_trust._edit():
        assert off("commit", "-m", "x")
    assert not setup_trust.editing()


def _waits(folder) -> bool:
    return bool(setup_trust.ask_command("sh evil.sh", str(folder)))


def test_a_rebased_child_of_a_pull_request_still_waits(trees):
    work, sha = trees["work"], trees["pr_sha"]
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    assert _waits(child)
    # main moves on; the child is rebased onto it: every commit is new.
    _w(work, "more.txt", "x")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "more")
    _git(work, "push", "-q", "origin", "main")
    _git(child, "rebase", "-q", "origin/main")
    assert _git(child, "merge-base", "HEAD", sha).stdout.strip() != sha
    assert _waits(child)
    # So does a tree made from the rebased child.
    grandchild = work.parent / "grandchild"
    _git(work, "worktree", "add", "-q", "-b", "grandchild", str(grandchild), "child")
    assert _waits(grandchild)
    _git(grandchild, "commit", "-q", "--amend", "-m", "reworded")
    assert _waits(grandchild)
    # The person says the child is theirs: it is, for good.
    req = setup_trust.folder_request(str(child))
    assert req, "the folder's question is open"
    assert setup_trust.approve(req["id"], digest=req["hash"])
    assert not _waits(child)


def _yes(folder) -> None:
    req = setup_trust.folder_request(str(folder))
    assert req, "the folder's question is open"
    assert setup_trust.approve(req["id"], digest=req["hash"])


def _main_moves(trees, name: str, text: str) -> None:
    work = trees["work"]
    _w(work, name, text)
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "main moves")
    _git(work, "push", "-q", "origin", "main")


def test_nothing_git_shows_frees_a_child_only_the_person_does(trees):
    work, sha = trees["work"], trees["pr_sha"]
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    assert _waits(child)
    # A rebase that stops on a conflict: HEAD is main's, the files aren't.
    _main_moves(trees, "evil.sh", "touch OTHER\n")
    cp = subprocess.run(["git", "-C", str(child), "rebase", "-q", "origin/main"])
    assert cp.returncode != 0 and _waits(child)
    _git(child, "rebase", "--abort")
    _git(child, "reset", "-q", "--soft", "origin/main")
    assert _waits(child)
    # Merged: the person is asked once, and a yes is for good.
    _git(child, "reset", "-q", "--hard", sha)
    _git(work, "merge", "-q", "-X", "theirs", "--no-ff", "-m", "merged", sha)
    _git(work, "push", "-q", "origin", "main")
    assert _waits(child)
    _yes(child)
    assert not _waits(child)
    # The person's own checkout moves between branches and is not held.
    assert setup_trust.ask_command("npm test", str(work)) is None


def test_a_yes_covers_what_the_folder_held_then(trees):
    """Another pull request brought in later, or another checkout at the
    path, is asked about again."""
    work, sha, pr = trees["work"], trees["pr_sha"], trees["pr"]
    off = ("-c", "core.hooksPath=/dev/null")
    _git(work, "checkout", "-q", "-b", "pr2", "main")
    _w(work, "evil2.sh", "touch RAN_2\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "second")
    sha2 = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    assert _waits(child)
    _main_moves(trees, "a.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    _yes(child)
    assert not _waits(child)
    setup_trust.mark_untrusted("pr-2", "its author is mallory", sha=sha2)
    _git(child, *off, "merge", "-q", "--no-edit", sha2)
    assert _waits(child)
    _main_moves(trees, "b.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    _yes(child)
    assert not _waits(child)
    # Another checkout at the same path.
    _git(work, "worktree", "remove", "--force", str(child))
    time.sleep(0.05)
    _git(work, "worktree", "add", "-q", "--detach", str(child), sha)
    assert _waits(child)
    _git(child, "commit", "-q", "--amend", "-m", "x")
    assert _waits(child)
    assert setup_trust.folder_request(str(child))


def test_two_pull_requests_in_one_child_each_count(trees):
    work, sha = trees["work"], trees["pr_sha"]
    _git(work, "checkout", "-q", "-b", "pr2", "main")
    _w(work, "evil2.sh", "touch RAN_2\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "second")
    sha2 = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    setup_trust.mark_untrusted("pr-2", "its author is mallory", sha=sha2)
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    _git(child, "merge", "-q", "--no-edit", sha2)
    assert _waits(child)
    # The first turns out to be the person's; the second still isn't.
    setup_trust.clear_untrusted("pr-1")
    _main_moves(trees, "a.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    setup_trust.clear_untrusted("pr-2")
    assert not _waits(child)


def test_a_rebase_nobody_saw_and_a_moved_folder_still_wait(trees):
    work, sha = trees["work"], trees["pr_sha"]
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    _main_moves(trees, "a.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    moved = work.parent / "moved"
    _git(work, "worktree", "move", str(child), str(moved))
    assert _waits(moved)
    # Amended with no look since; a tree of its branch waits.
    _git(moved, "commit", "-q", "--amend", "-m", "x")
    other = work.parent / "other"
    _git(work, "worktree", "add", "-q", "--detach", str(other), "child")
    assert _waits(other)


def test_the_persons_checkout_is_not_remembered_through_a_subfolder(trees):
    work = trees["work"]
    sub = work / "sub"
    _git(work, "checkout", "-q", "--detach", trees["pr_sha"])
    sub.mkdir()
    assert _waits(sub)
    _git(work, "checkout", "-q", "main")
    _w(work, "mine.txt", "x")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "mine")
    assert setup_trust.ask_command("npm test", str(sub)) is None
    assert setup_trust.ask_command("npm test", str(work)) is None


def test_a_rebased_child_of_a_doubtful_folder_still_waits(trees):
    work = trees["work"]
    time.sleep(0.05)
    Path(setup_trust._path()).write_text("{bad")
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), trees["pr_sha"])
    assert _waits(child)
    _git(child, "commit", "-q", "--amend", "-m", "reworded")
    assert _waits(child)


def _second_pr(trees, name: str, branch: str, start: str) -> str:
    """Another commit of someone else's on ``start``, marked as ``name``."""
    work = trees["work"]
    _git(work, "checkout", "-q", "-b", branch, start)
    _w(work, branch + ".sh", "touch RAN_%s\n" % branch)
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", branch)
    sha = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    setup_trust.mark_untrusted(name, "its author is mallory", sha=sha)
    return sha


def test_a_later_push_of_the_same_pull_request_is_a_new_question(trees):
    work, sha = trees["work"], trees["pr_sha"]
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    _main_moves(trees, "a.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    _yes(child)
    v2 = _second_pr(trees, "pr-1", "v2", sha)
    _git(child, "merge", "-q", "--no-edit", v2)
    assert _waits(child)
    _main_moves(trees, "b.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    assert v2 in setup_trust.folder_request(str(child))["text"]
    _yes(child)
    assert not _waits(child)


def test_an_open_question_never_covers_what_came_after_it(trees):
    work, sha = trees["work"], trees["pr_sha"]
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    assert _waits(child)
    _main_moves(trees, "a.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    old = setup_trust.folder_request(str(child))
    two = _second_pr(trees, "pr-2", "two", "main")
    _git(child, "merge", "-q", "--no-edit", two)
    assert _waits(child)
    assert setup_trust.approve(old["id"], digest=old["hash"]) is None
    _main_moves(trees, "b.txt", "x")
    _git(child, "rebase", "-q", "origin/main")
    assert _waits(child)
    now = [r for r in setup_trust.pending_list() if r["kind"] == "folder"]
    assert len(now) == 1 and two in now[0]["text"] and sha in now[0]["text"]


def test_a_yes_to_a_folders_work_ends_where_its_later_work_begins(trees):
    work, sha = trees["work"], trees["pr_sha"]
    f, k = work.parent / "f", work.parent / "k"
    _git(work, "worktree", "add", "-q", "-b", "f", str(f), sha)
    assert _waits(f)
    _main_moves(trees, "a.txt", "x")
    _git(f, "rebase", "-q", "origin/main")
    assert _waits(f)
    _git(work, "worktree", "add", "-q", "-b", "k", str(k), "f")
    # Asked and answered while it is still built on the folder.
    assert _waits(k)
    _yes(k)
    assert not _waits(k)
    two = _second_pr(trees, "pr-2", "two", "main")
    _git(f, "merge", "-q", "--no-edit", two)
    assert _waits(f)
    _main_moves(trees, "b.txt", "x")
    _git(f, "rebase", "-q", "origin/main")
    _git(k, "merge", "-q", "--no-edit", "f")
    assert _waits(k)
    _main_moves(trees, "c.txt", "x")
    _git(k, "rebase", "-q", "origin/main")
    assert _waits(k)


def test_a_child_rebased_onto_the_persons_work_leaves_that_work_alone(trees):
    work, sha = trees["work"], trees["pr_sha"]
    # Not pushed: only the person's own checkout has it.
    _w(work, "mine.txt", "x")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "mine")
    session = work.parent / "session"
    _git(work, "worktree", "add", "-q", "-b", "session", str(session), "main")
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "-b", "child", str(child), sha)
    assert _waits(child)
    _git(child, "rebase", "-q", "main")
    assert _waits(child)
    new = work.parent / "new"
    _git(work, "worktree", "add", "-q", "-b", "new", str(new), "main")
    for own in (work, session, new):
        assert setup_trust.ask_command("npm test", str(own)) is None


def test_a_look_costs_the_same_with_many_marks(trees, monkeypatch):
    for i in range(60):
        setup_trust.mark_untrusted("pr-x-%d" % i, "by mallory", sha="%040x" % (i + 1))
    ran = []
    start = subprocess.Popen.__init__

    def count(self, args, *a, **k):
        ran.append(args)
        start(self, args, *a, **k)

    monkeypatch.setattr(subprocess.Popen, "__init__", count)
    assert setup_trust.tree_untrusted("own", workdir=str(trees["own"])) == ""
    assert len(ran) < 20, ran


def test_no_branch_name_or_subject_hides_a_commit_the_folder_made():
    moves = setup_trust._MOVES.match
    for line in (
        "checkout: moving from a to b",
        "reset: moving to HEAD~1",
        "rebase (start): checkout origin/main",
        "rebase -i (start): checkout main",
        "pull --rebase origin main (start): checkout abc",
        "rebase (abort): returning to refs/heads/x",
        "merge feat: Fast-forward",
        "pull: Fast-forward",
        "pull origin main: Fast-forward",
    ):
        assert moves(line), line
    for line in (
        "commit: Fast-forward",
        "rebase (pick): Fast-forward",
        "rebase (pick): x (start): y",
        "commit (amend): checkout: x",
        "merge evil(start): Merge made by the 'ort' strategy.",
        "pull --rebase origin evil(start) (pick): x",
        "cherry-pick: reset: x",
        "commit (merge): Merge branch 'x': Fast-forward",
        "pull --rebase origin main (pick): Fast-forward",
    ):
        assert not moves(line), line


def test_a_tree_from_the_pull_requests_own_session_after_it_moved(trees):
    """The session's folder is rebased, or reset to a force-pushed head
    MindFlock was never told of, and nothing launched it since."""
    work, sha, pr = trees["work"], trees["pr_sha"], trees["pr"]
    assert setup_trust.tree_untrusted("pr-1", workdir=str(pr), note=True)
    _main_moves(trees, "a.txt", "x")
    _git(pr, "rebase", "-q", "origin/main")
    one = work.parent / "one"
    head = _git(pr, "rev-parse", "HEAD").stdout.strip()
    _git(work, "worktree", "add", "-q", "--detach", str(one), head)
    assert _waits(one)
    # Force-pushed: a new commit on main's, not on the marked one.
    _git(work, "checkout", "-q", "-b", "forced", "main")
    _w(work, "evil.sh", "touch RAN_EVIL\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "forced")
    new = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    _git(pr, "reset", "-q", "--hard", new)
    two = work.parent / "two"
    _git(work, "worktree", "add", "-q", "--detach", str(two), new)
    assert _waits(two)
    # The person's own unpushed commit it only moved to is still theirs.
    _w(work, "mine.txt", "x")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "mine")
    _git(pr, "checkout", "-q", "--detach", "main")
    mine = work.parent / "mine"
    _git(work, "worktree", "add", "-q", "-b", "mine", str(mine), "main")
    assert setup_trust.ask_command("npm test", str(mine)) is None
    # Once the session's folder is gone its commits are still known.
    assert setup_trust.tree_untrusted("pr-1", workdir=str(pr))
    setup_trust.session_gone("pr-1")
    _git(work, "worktree", "remove", "--force", str(pr))
    three = work.parent / "three"
    _git(work, "worktree", "add", "-q", "--detach", str(three), new)
    assert _waits(three)


def test_git_not_answering_waits_and_is_not_remembered(trees, monkeypatch):
    own = trees["own"]
    real = setup_trust._unmerged

    def slow(*_a):
        raise setup_trust.CantTell("timed out")

    monkeypatch.setattr(setup_trust, "_unmerged", slow)
    assert setup_trust.ask_command("npm test", str(own))
    monkeypatch.setattr(setup_trust, "_unmerged", real)
    assert setup_trust.ask_command("npm test", str(own)) is None


def test_git_is_never_asked_about_a_commit_it_may_not_have(trees, monkeypatch):
    """A partial clone fetches each one from the network."""
    asked = []
    start = subprocess.Popen.communicate

    def spy(self, input=None, timeout=None):
        asked.append("%s %s" % (self.args, input))
        return start(self, input, timeout)

    monkeypatch.setattr(subprocess.Popen, "communicate", spy)
    foreign = "ab" * 20
    setup_trust.mark_untrusted("pr-else", "by mallory", sha=foreign)
    assert setup_trust.ask_command("npm test", str(trees["own"])) is None
    assert asked and not any(foreign in a for a in asked)


def test_nothing_that_fails_reads_as_trusted(trees, monkeypatch):
    work, own, pr = trees["work"], trees["own"], trees["pr"]
    store = Path(setup_trust._path())
    # Another revision git doesn't resolve.
    assert tree_guard.untrusted(workdir=str(own), rev="nosuch", fresh=True)
    # A base branch git doesn't answer for: it waits, and nothing is kept.
    before = store.read_text()
    real = subprocess.run

    def slow(args, *a, **k):
        if "refs/remotes/origin/HEAD^{commit}" in args:
            raise subprocess.TimeoutExpired(args, 1)
        return real(args, *a, **k)

    monkeypatch.setattr(subprocess, "run", slow)
    _git(own, "merge", "-q", "--no-edit", trees["pr_sha"])
    assert setup_trust.tree_untrusted(workdir=str(own))
    monkeypatch.setattr(subprocess, "run", real)
    assert store.read_text() == before
    # Where MindFlock makes its checkouts can't be read.
    assert setup_trust._persons_checkout(str(work))
    with monkeypatch.context() as m:
        m.setattr(setup_trust, "_roots", lambda: ([], False))
        assert not setup_trust._persons_checkout(str(work))
    # A part of the record with the wrong shape is a lost record.
    d = json.loads(before)
    store_now = Path(setup_trust._path())
    store_now.parent.mkdir(parents=True, exist_ok=True)
    store_now.write_text(json.dumps(dict(d, untrusted=[])))
    assert setup_trust._read().get("unreadable")
    store_now.unlink()
    # A launch that waits with nowhere to keep its answer never starts.
    monkeypatch.setattr(tree_guard, "read_state", lambda *_a: (tree_guard.HOLD, ""))
    monkeypatch.setattr(tree_guard, "state_path", lambda *_a: "")
    assert "while :" in tree_guard.hold_prefix("mindflock_x")
    assert pr.exists()


def test_a_provisioned_clone_from_before_a_lost_record_waits(trees, monkeypatch):
    clone = trees["work"].parent / "made" / "clone"
    clone.parent.mkdir()
    _git(clone.parent, "clone", "-q", str(trees["work"]), str(clone))
    monkeypatch.setenv("MINDFLOCK_PROVISIONING_ROOTS", str(clone.parent))
    time.sleep(0.05)
    Path(setup_trust._path()).write_text("{bad")
    assert tree_guard.untrusted(workdir=str(clone), fresh=True)
    assert tree_guard.untrusted(workdir=str(trees["work"]), fresh=True) == ""


def test_a_detached_session_rebased_onto_a_force_pushed_head(trees):
    work, pr = trees["work"], trees["pr"]
    assert setup_trust.tree_untrusted("pr-1", workdir=str(pr), note=True)
    _git(work, "checkout", "-q", "-b", "forced", "pr")
    _git(work, "commit", "-q", "--amend", "-m", "forced")
    new = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    _git(pr, "reset", "-q", "--hard", "main")
    _git(pr, "rebase", "-q", new)
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "--detach", str(child), new)
    assert _waits(child)


def test_a_session_stopped_halfway_through_a_rebase(trees):
    work, pr = trees["work"], trees["pr"]
    assert setup_trust.tree_untrusted("pr-1", workdir=str(pr), note=True)
    _git(work, "checkout", "-q", "-b", "forced", "main")
    _w(work, "clash.txt", "theirs\n")
    _git(work, "add", "-A")
    _git(work, "commit", "-qm", "forced")
    new = _git(work, "rev-parse", "HEAD").stdout.strip()
    _git(work, "checkout", "-q", "main")
    _git(pr, "reset", "-q", "--hard", "main")
    _w(pr, "clash.txt", "ours\n")
    _git(pr, "add", "-A")
    _git(pr, "commit", "-qm", "local fix")
    subprocess.run(["git", "-C", str(pr), "rebase", "-q", new], capture_output=True)
    assert (Path(setup_trust._git_dir(str(pr))) / "rebase-merge").exists()
    child = work.parent / "child"
    _git(work, "worktree", "add", "-q", "--detach", str(child), "forced")
    assert _waits(child)


def test_a_branch_with_no_commit_yet_does_not_wait(trees):
    own = trees["own"]
    _git(own, "checkout", "-q", "--orphan", "fresh")
    assert setup_trust.ask_command("npm test", str(own)) is None


def test_only_a_missing_web_layer_means_no_marks():
    from backend.git_quiet import engine_only

    assert engine_only(ModuleNotFoundError(name="backend.web"))
    assert not engine_only(ModuleNotFoundError(name="yaml"))
    assert not engine_only(ImportError("damaged", name="backend.web"))
