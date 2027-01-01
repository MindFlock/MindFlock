"""Leftovers, next: what came after the merge (PR 636).

1. Commits kept counted what only each pin holds with one ``rev-list`` per
   pin, plus one more git command to find its repository: a person who sent
   100 folders to the Trash ran about 300 git commands each time Left over
   was listed (the hammer test in test_holding_doors took 240 s, 373 of
   its 477 s profiled in kept_pins). One walk per repository now
   (holding._pins_only), with the same answers as the pin-by-pin count."""

import os
import random
import subprocess

import pytest

from backend.web.core import holding
from backend.web.core import worktree_gc as gc
from tests.unit.test_finished_tidy import env  # noqa: F401

ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="t",
    GIT_AUTHOR_EMAIL="t@mindflock.invalid",
    GIT_COMMITTER_NAME="t",
    GIT_COMMITTER_EMAIL="t@mindflock.invalid",
    GIT_CONFIG_NOSYSTEM="1",
)


def _git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, *args], env=ENV, capture_output=True, text=True, check=True
    ).stdout.strip()


def _history(repo, rnd, n=40):
    """``n`` commits: each on one or two (a merge) earlier ones."""
    _git(repo, "init", "-q", "-b", "main")
    shas = []
    for i in range(n):
        tree = _git(repo, "write-tree")
        parents = rnd.sample(shas, min(len(shas), rnd.choice([1, 1, 1, 2])))
        if shas and not parents:
            parents = [shas[-1]]
        args = ["commit-tree", tree, "-m", "c%d" % i]
        for p in parents:
            args += ["-p", p]
        shas.append(_git(repo, *args))
    return shas


def _pins(repo, rnd, shas, k):
    pins = []
    for j in range(k):
        sha = rnd.choice(shas)
        ref = "refs/mindflock/kept/t-%d" % j
        _git(repo, "update-ref", ref, sha)
        pins.append({"ref": ref, "repo": repo, "sha": sha})
    return pins


@pytest.mark.parametrize("seed", range(12))
def test_one_walk_counts_what_the_pin_by_pin_count_does(tmp_path, seed):
    rnd = random.Random(seed)
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    shas = _history(repo, rnd)
    pins = _pins(repo, rnd, shas, rnd.randint(1, 9))
    # A branch and a tag hold some of it; two pins may share a commit.
    _git(repo, "update-ref", "refs/heads/main", rnd.choice(shas))
    if rnd.random() < 0.5:
        _git(repo, "update-ref", "refs/tags/v1", rnd.choice(shas))
    if len(pins) > 1 and rnd.random() < 0.5:
        _git(repo, "update-ref", pins[1]["ref"], pins[0]["sha"])
        pins[1]["sha"] = pins[0]["sha"]
    want = [holding._pin_only(p) for p in pins]
    assert holding._pins_only(pins) == want
    assert any(want) or seed != 0  # the first seed has a pin of its own


def test_a_pin_git_cant_read_is_cant_tell_and_the_others_still_count(tmp_path):
    rnd = random.Random(1)
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    shas = _history(repo, rnd, 10)
    pins = _pins(repo, rnd, shas, 3)
    pins.append({"ref": "refs/mindflock/kept/gone", "repo": str(tmp_path / "no")})
    pins.append({"ref": "refs/mindflock/kept/nosha", "repo": repo, "sha": ""})
    got = holding._pins_only(pins)
    assert got[3:] == [-1, -1]
    assert got[:3] == [holding._pin_only(p) for p in pins[:3]]


def test_a_listing_runs_one_walk_per_repository_not_per_pin(tmp_path, monkeypatch):
    rnd = random.Random(2)
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    shas = _history(repo, rnd, 30)
    pins = _pins(repo, rnd, shas, 25)
    calls = []
    real = gc._git
    monkeypatch.setattr(gc, "_git", lambda *a, **kw: calls.append(a) or real(*a, **kw))
    got = holding._pins_only(pins)
    assert len(calls) <= 3, calls  # where its git is, its refs, one walk
    assert [a for a in calls if "rev-list" in a] == [calls[-1]]
    assert got == [holding._pin_only(p) for p in pins]


def test_no_pin_is_named_on_the_command_line(tmp_path, monkeypatch):
    """A thousand pins don't fit a Windows command line: the walk reads
    them on stdin."""
    rnd = random.Random(3)
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    shas = _history(repo, rnd, 12)
    pins = _pins(repo, rnd, shas, 6)
    calls = []
    real = gc._git
    monkeypatch.setattr(gc, "_git", lambda *a, **kw: calls.append(a) or real(*a, **kw))
    holding._pins_only(pins)
    flat = " ".join(" ".join(a) for a in calls)
    assert not any(p["ref"] in flat or p["sha"] in flat for p in pins), calls


def test_a_ref_listed_twice_is_one_pin(tmp_path):
    rnd = random.Random(4)
    repo = str(tmp_path / "r")
    os.makedirs(repo)
    shas = _history(repo, rnd, 8)
    pins = _pins(repo, rnd, shas, 1)
    twice = pins + [dict(pins[0])]
    n = holding._pin_only(pins[0])
    assert n > 0 and holding._pins_only(twice) == [n, n]


# 2. A submodule's repository lives outside the folder (the superproject's
#    .git/modules) and names its checkout in core.worktree. Put and Put back
#    told git where it went; Move to Trash didn't: in the Trash every git
#    command in it failed ("cannot chdir") until the folder came back.


def _held_with_submodule(env):
    from tests.unit.test_finished_tidy import closed, commit, git, write

    sub = os.path.join(str(env["tmp"]), "sub-origin")
    git(env["tmp"], "init", "-q", "-b", "main", sub)
    commit(sub, "lib.txt", "a library\n")
    allow = ["-c", "protocol.file.allow=always"]
    git(env["repo"], *allow, "submodule", "add", "-q", sub, "lib")
    git(env["repo"], "commit", "-qm", "add lib")
    _entry, path = closed(env, "w1")
    git(path, *allow, "submodule", "update", "-q", "--init")
    lib = os.path.join(path, "lib")
    write(os.path.join(lib, "edit.txt"), "an edit in the submodule\n")
    git(lib, "add", "edit.txt")
    rec, err = holding.put(path, "a test", repo=env["repo"], kind="put_away")
    assert rec and not err, err
    return rec, path


def _staged(at):
    from tests.unit.test_finished_tidy import git

    return git(at, "diff", "--cached", "--name-only")


def test_a_submodule_works_in_the_trash_and_after_it_comes_back(env):
    from backend.web.core import removals
    from tests.unit.test_finished_tidy import git

    rec, path = _held_with_submodule(env)
    assert holding.empty(rec["id"])[1] == ""
    trash = holding._load(os.path.basename(os.path.dirname(rec["folder"])))[
        "trash_path"
    ]
    assert trash and os.path.isdir(trash)
    # In the Trash: git works in the submodule, its staged edit there.
    assert "edit.txt" in _staged(os.path.join(trash, "lib"))
    # The Trash's Put Back, then MindFlock sees it came back: held again,
    # and git is told where the submodule is again.
    assert removals.move(trash, rec["folder"], "the Trash's Put Back") == ""
    holding.clear_stuck()
    assert [i["id"] for i in holding.summary()["items"]] == [rec["id"]]
    assert "edit.txt" in _staged(os.path.join(rec["folder"], "lib"))
    # Put back: where it was, the submodule's own words back.
    assert holding.put_back(rec["id"])[0] == path
    lib = os.path.join(path, "lib")
    assert "edit.txt" in _staged(lib)
    assert os.path.realpath(git(lib, "rev-parse", "--show-toplevel")) == (
        os.path.realpath(lib)
    )


def test_a_held_worktree_note_still_names_the_holding_folder_in_the_trash(env):
    """Judge 12 is unchanged: only a submodule is told about the Trash."""
    from tests.unit.test_finished_tidy import git

    rec, _path = _held_with_submodule(env)
    assert holding.empty(rec["id"])[1] == ""
    listing = git(env["repo"], "worktree", "list", "--porcelain")
    assert "worktree " + rec["folder"] in listing, listing


# 3. ``nano <folder>/notes.txt`` run from elsewhere reads the file and
#    closes it: no working folder and no open file was in the folder, so
#    nothing held it while nano held the unsaved text for that path. An
#    editor's arguments are the files it edits and count now; any other
#    program's argument is still a name only (judge 19: the tmux server's
#    line names the first session's folder as long as any session lives).


def _fake_proc(root, pid, comm, cwd, argv, environ=()):
    base = os.path.join(root, str(pid))
    os.makedirs(os.path.join(base, "fd"))
    with open(os.path.join(base, "comm"), "w") as f:
        f.write(comm + "\n")
    os.symlink(cwd, os.path.join(base, "cwd"))
    with open(os.path.join(base, "cmdline"), "wb") as f:
        f.write(b"\0".join(a.encode() for a in argv) + b"\0")
    with open(os.path.join(base, "environ"), "wb") as f:
        f.write(b"\0".join(e.encode() for e in environ) + b"\0")


def test_an_editor_holds_the_folder_of_the_file_it_edits(tmp_path):
    from backend.web.core import disk_ledger as dl

    folder = tmp_path / "closed-one"
    folder.mkdir()
    root = str(tmp_path / "proc")
    _fake_proc(root, 812, "nano", str(tmp_path), ["nano", str(folder / "notes.txt")])
    why = dl.Procs.scan(proc_root=root).using(str(folder))
    assert why == "process 812 (nano) is editing a file in it", why


def test_a_relative_path_and_debians_vim_basic_count_too(tmp_path):
    from backend.web.core import disk_ledger as dl

    folder = tmp_path / "closed-one"
    folder.mkdir()
    root = str(tmp_path / "proc")
    _fake_proc(root, 813, "vim.basic", str(tmp_path), ["vim", "closed-one/a.py"])
    why = dl.Procs.scan(proc_root=root).using(str(folder))
    assert why == "process 813 (vim.basic) is editing a file in it", why


def test_no_other_program_is_held_by_a_name_in_its_arguments(tmp_path):
    from backend.web.core import disk_ledger as dl

    folder = tmp_path / "closed-one"
    folder.mkdir()
    root = str(tmp_path / "proc")
    _fake_proc(root, 900, "tmux", "/", ["tmux", "new", "-c", str(folder)])
    _fake_proc(root, 901, "cat", "/", ["cat", str(folder / "notes.txt")])
    # An editor's environment is a name too, and so is its own program file.
    _fake_proc(
        root,
        902,
        "nano",
        "/",
        [str(folder / "bin" / "nano")],
        ["NOTES=%s" % (folder / "notes.txt")],
    )
    procs = dl.Procs.scan(proc_root=root)
    assert procs.using(str(folder)) == "", procs.procs
    # Still whose it is (judge 19: names tell who a folder belongs to).
    assert {h["pid"] for h in procs.holders(str(folder))} == {900, 901, 902}


def test_a_running_editor_started_elsewhere_keeps_the_folder(tmp_path):
    """The real reading of this system (/proc on Linux, lsof and ps on a
    Mac) on a running program named nano, started from another folder, that
    has no file open; the same program named otherwise holds nothing."""
    import shutil
    import time

    from backend.web.core import disk_ledger as dl

    if not shutil.which("cc"):
        pytest.skip("no C compiler to make a stand-in program")
    if not os.path.isdir("/proc/self") and not shutil.which("lsof"):
        pytest.skip("neither /proc nor lsof: this system's programs can't be read")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    exe = str(bin_ / "sleeper")
    with open(exe + ".c", "w") as f:
        f.write("#include <unistd.h>\nint main(void){sleep(300);return 0;}\n")
    subprocess.run(["cc", "-o", exe, exe + ".c"], check=True, capture_output=True)
    os.symlink("sleeper", str(bin_ / "nano"))
    folder = tmp_path / "closed-one"
    folder.mkdir()
    away = tmp_path / "elsewhere"
    away.mkdir()
    target = str(folder / "notes.txt")
    procs_ = [
        subprocess.Popen([str(bin_ / name), target], cwd=str(away))
        for name in ("nano", "sleeper")
    ]
    try:
        time.sleep(0.3)
        got = dl.Procs.scan()
        mine = {p.pid for p in procs_}
        why = [h for h in got.holders(str(folder), names=False) if h["pid"] in mine]
        assert [(h["pid"], h["via"]) for h in why] == [(procs_[0].pid, "edit")], why
        assert "is editing a file in it" in got.using(str(folder))
    finally:
        for p in procs_:
            p.kill()
            p.wait(timeout=10)


# 4. PR 638's Linux run: a close listed the pane's shell as left running,
#    "MindFlock couldn't tell whether it serves a port". It was still in the
#    tree when the processes were found and ended on its SIGHUP before its
#    sockets were read (/proc/<pid>/fd gone): it is in neither list now.


def test_a_process_that_ended_before_its_ports_were_read_is_not_left_running(
    monkeypatch,
):
    from backend.web.core import session_reap as sr

    p = subprocess.Popen(["sleep", "30"])
    start = sr._start_now(p.pid)
    assert start is not None
    captured = {"tree": [{"pid": p.pid, "start": start, "exe": "/bin/sleep"}]}
    p.kill()
    p.wait(timeout=10)
    monkeypatch.setattr(sr, "listening", lambda pids: {q: None for q in pids})
    ok, left = sr.judge([(p.pid, start)], captured)
    assert left == [] and ok == [], (ok, left)


def test_a_zombie_is_ended_and_one_still_running_is_still_unsure(monkeypatch):
    """A zombie (exited, not yet waited for) serves nothing; a live process
    whose sockets can't be read is still "couldn't tell"."""
    import time

    from backend.web.core import session_reap as sr

    z = subprocess.Popen(["sh", "-c", "exit 0"])
    live = subprocess.Popen(["sleep", "30"])
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not sr._ended(
            z.pid, sr._start_now(z.pid) or 0
        ):
            time.sleep(0.05)
        zs = sr._start_now(z.pid)
        ls = sr._start_now(live.pid)
        assert zs is not None and ls is not None  # the zombie is still listed
        assert sr._ended(z.pid, zs) and not sr._ended(live.pid, ls)
        monkeypatch.setattr(sr, "listening", lambda pids: {q: None for q in pids})
        tree = [
            {"pid": z.pid, "start": zs, "exe": "/bin/sh"},
            {"pid": live.pid, "start": ls, "exe": "/bin/sleep"},
        ]
        ok, left = sr.judge([(z.pid, zs), (live.pid, ls)], {"tree": tree})
        assert ok == [] and [(r["pid"], r["why"]) for r in left] == [
            (live.pid, sr.W_UNSURE)
        ], left
    finally:
        live.kill()
        live.wait(timeout=10)
        z.wait(timeout=10)
