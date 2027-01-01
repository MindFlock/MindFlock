"""The disk ledger (backend/web/core/disk_ledger.py) and the agents'
leftovers it hands to the cleanup pass (worktree_gc_driver.collect_now):
what is found, who left it, what keeps it (in use, a live process, work in a
checkout inside it, recent), what the pass removes and logs, and an agent's
own worktree (``.claude/worktrees``) going only once merged.

Every folder here lives under the test's tmp_path: ``disk_ledger.ROOTS``
points the ledger at it, ``MINDFLOCK_HOME`` / ``MINDFLOCK_SETTINGS_FILE`` /
``HOME`` keep the real ~/.mindflock and settings out of reach."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import time
from types import SimpleNamespace

import pytest

from backend.web.core import disk_ledger as dl
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as drv

DAY = 24 * 3600.0
LATER = time.time() + 60 * DAY


def git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def commit(cwd, name, text="x\n"):
    p = os.path.join(str(cwd), name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)
    git(cwd, "add", name)
    git(cwd, "commit", "-q", "-m", "add " + name)


def write(path, text="x"):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as f:
        f.write(text)


def age(path, days=30.0):
    """Every file and folder under ``path`` last changed ``days`` ago."""
    t = time.time() - days * DAY
    for root, dirs, files in os.walk(str(path)):
        for n in dirs + files:
            try:
                os.utime(os.path.join(root, n), (t, t), follow_symlinks=False)
            except OSError:
                pass
    os.utime(str(path), (t, t))


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "mfhome"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("")
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(home / "settings.json"))
    monkeypatch.setenv("HOME", str(tmp_path / "userhome"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k, v in {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }.items():
        monkeypatch.setenv(k, v)
    tmp = tmp_path / "tmp"
    claude = tmp / "claude-1000"
    runs = tmp_path / "run"
    for d in (tmp, claude, runs):
        d.mkdir(parents=True, exist_ok=True)
    registry = tmp_path / "gitnexus" / "registry.json"
    monkeypatch.setattr(
        dl,
        "ROOTS",
        {
            "claude": [str(claude)],
            "tmp": [str(tmp)],
            "runs": [str(runs)],
            "gitnexus_registry": str(registry),
        },
    )
    monkeypatch.setattr(drv, "_disk_instances", lambda: [])
    monkeypatch.setattr(drv, "_sleeping", lambda: set())
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])
    from backend.web.core import cursor_windows

    monkeypatch.setattr(cursor_windows, "_close_cursor_window", lambda path: None)
    drv._report.clear()
    drv._procs_cache[:] = [0.0, None]
    gc._caches.clear()
    dl._last_snapshot[0] = 0.0
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    return SimpleNamespace(
        tmp_path=tmp_path,
        home=home,
        tmp=tmp,
        claude=claude,
        runs=runs,
        registry=registry,
        remote=str(remote),
    )


def _srv(instances=None):
    return SimpleNamespace(
        ENGINE=SimpleNamespace(instances=instances or {}),
        _load_recently_closed=lambda: [],
        log=SimpleNamespace(InfoLog=None, ErrorLog=None),
    )


class _Inst:
    def __init__(self, title, path):
        import datetime as dt

        self.Title, self._path, self.Status = title, path, 0
        self.UpdatedAt = dt.datetime.now(dt.timezone.utc)
        self.base_branch = "main"

    def GetWorktreePath(self):
        return self._path

    def GetGitWorktree(self):
        raise RuntimeError("no git here")


def clone(env, dest, *, push=True):
    """A clone of the bare remote at ``dest`` with one commit, pushed or not."""
    git(env.tmp_path, "clone", "-q", env.remote, str(dest))
    commit(dest, "a.txt")
    if push:
        git(dest, "push", "-q", "origin", "HEAD:main")
    return str(dest)


def one(path, usage=None, procs=None, **kw):
    """Classify the ledger item at ``path`` (discovered as the scan does)."""
    recs = [r for r in dl.discover() if r["path"] == gc.norm(str(path))]
    assert recs, "not discovered: %s" % path
    kw.setdefault("now", LATER)
    items = dl.classify_all(
        dl.discover(), usage or gc.Usage(), procs or dl.Procs(), **kw
    )
    return next(i for i in items if i["path"] == recs[0]["path"])


# ---------------------------------------------------------------- discovery


def test_discovers_every_kind_of_agent_leftover(env):
    pad = env.claude / "s" / "123456"
    write(pad / "notes.md")
    tasks = env.claude / "-home-u-proj"
    write(tasks / "abc" / "tasks" / "x.output")
    sandbox = env.tmp / "mfpv-abc123"
    write(sandbox / "server.log")
    run = env.runs / "mindflock-preview-1"
    write(run / "state.json", "{}")
    clone(env, env.tmp / "throwaway")
    (env.tmp / "plain-folder").mkdir()
    gone = env.tmp_path / "gone-checkout"
    index = env.tmp_path / "indexes" / ".gitnexus"
    write(index / "kuzu.db")
    write(
        env.registry,
        json.dumps(
            [
                {"name": "x", "path": str(gone), "storagePath": str(index)},
                {
                    "name": "y",
                    "path": str(env.tmp_path),
                    "storagePath": str(env.tmp_path / ".gitnexus"),
                },
            ]
        ),
    )
    found = {r["path"]: r for r in dl.discover()}
    kinds = {os.path.basename(p): r["kind"] for p, r in found.items()}
    assert kinds == {
        "123456": dl.KIND_SCRATCH,
        "-home-u-proj": dl.KIND_SCRATCH,
        "mfpv-abc123": dl.KIND_PREVIEW,
        "mindflock-preview-1": dl.KIND_PREVIEW,
        "throwaway": dl.KIND_TMP_CLONE,
        ".gitnexus": dl.KIND_GITNEXUS,
    }
    assert found[gc.norm(str(tasks))]["slug"] == "-home-u-proj"
    assert found[gc.norm(str(index))]["indexed"] == gc.norm(str(gone))


def test_nothing_is_scanned_under_pytest_without_the_seam(monkeypatch):
    monkeypatch.setattr(dl, "ROOTS", None)
    assert dl.roots() == {"claude": [], "tmp": [], "runs": [], "gitnexus_registry": ""}
    assert dl.discover() == []


def test_only_this_processs_own_temp_dir_is_looked_at(tmp_path, monkeypatch):
    """A sandboxed server (the preview tool sets TMPDIR, XDG_RUNTIME_DIR and
    HOME inside its scratch dir) never sees the machine's real /tmp."""
    import tempfile

    monkeypatch.setattr(dl, "ROOTS", None)
    monkeypatch.setattr(dl, "_under_pytest", lambda: False)
    monkeypatch.setattr(tempfile, "tempdir", None)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GITNEXUS_HOME", raising=False)
    r = dl.roots()
    assert r["tmp"] == [str(tmp_path)]
    assert r["claude"] == [str(tmp_path / ("claude-%d" % os.getuid()))]
    assert r["runs"] == [str(tmp_path / "xdg"), str(tmp_path)]
    assert r["gitnexus_registry"] == str(
        tmp_path / "home" / ".gitnexus" / "registry.json"
    )
    assert all(p.startswith(str(tmp_path)) for p in dl.removable_roots())
    monkeypatch.setenv("MINDFLOCK_DISK_LEDGER", "0")
    assert dl.removable_roots() == []


# ----------------------------------------------------------- live processes


def _fake_proc(root, pid, *, cwd="/", files=(), cmd=(), env_vars=None, comm="tool"):
    d = root / str(pid)
    (d / "fd").mkdir(parents=True)
    (d / "comm").write_text(comm + "\n")
    os.symlink(cwd, str(d / "cwd"))
    for i, f in enumerate(files):
        os.symlink(f, str(d / "fd" / str(i)))
    (d / "cmdline").write_bytes(b"\0".join(c.encode() for c in cmd) + b"\0")
    env_vars = env_vars or {}
    (d / "environ").write_bytes(
        b"\0".join(("%s=%s" % kv).encode() for kv in env_vars.items()) + b"\0"
    )


def test_procs_reads_cwd_open_files_arguments_and_environment(tmp_path):
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "locks").write_text("1: FLOCK  ADVISORY  WRITE 11 00:1f:4242 0 EOF\n")
    _fake_proc(proc, 11, cwd="/work/a/src", comm="node")
    _fake_proc(proc, 12, files=["/work/b/db.sqlite", "/dev/null"])
    _fake_proc(
        proc, 13, cmd=["python", "--dir=/work/c/x"], env_vars={"TMPDIR": "/work/d"}
    )
    _fake_proc(
        proc,
        14,
        env_vars={"PATH": "/usr/bin:/work/e/bin", "MINDFLOCK_PORT_BASE": "3110"},
    )
    p = dl.Procs.scan(str(proc))
    assert p.using("/work/a") == "process 11 (node) is running in it"
    assert "has a file in it open" in p.using("/work/b")
    # A path in the arguments or the environment is a name, never "in use"
    # (judge 19, B1); it still says whose a folder is (holders, names=True).
    assert p.using("/work/c") == "" and p.using("/work/d") == ""
    assert p.using("/work/e") == ""
    assert [h["pid"] for h in p.holders("/work/c")] == [13]
    assert p.holders("/work/c", names=False) == []
    # A name that only STARTS the same is another folder.
    assert p.using("/work/a/s") == "" and p.using("/work/ab") == ""
    assert p.using("/elsewhere") == ""
    assert 4242 in p.locks
    assert [h["env"]["MINDFLOCK_PORT_BASE"] for h in p.holders("/work/e")] == ["3110"]


@pytest.mark.skipif(
    not os.path.isdir("/proc"), reason="reads live processes from /proc"
)
def test_a_real_process_running_in_a_scratch_folder_keeps_it(env):
    pad = env.claude / "s" / "777"
    write(pad / "f.txt")
    age(pad)
    sleeper = subprocess.Popen(["sleep", "60"], cwd=str(pad))
    try:
        it = one(pad, procs=dl.Procs.scan())
        assert it["state"] == gc.IN_USE and not it["safe"]
        assert "process %d (sleep) is running in it" % sleeper.pid in it["in_use"]
    finally:
        sleeper.kill()
        sleeper.wait()
    assert one(pad, procs=dl.Procs.scan())["safe"]


def test_with_no_proc_to_read_nothing_reads_as_safe(env, tmp_path):
    # macOS and Windows have no /proc: an empty process list there means
    # "can't tell", so an idle, empty scratch folder is kept, never removed.
    pad = env.claude / "s" / "778"
    write(pad / "f.txt")
    age(pad)
    blind = dl.Procs.scan(str(tmp_path / "no-proc-here"))
    assert blind.blind and blind.procs == []
    it = one(pad, procs=blind)
    assert not it["safe"] and it["state"] != gc.SAFE
    assert "can't see which programs are running" in " ".join(it["kept"])
    assert one(pad, procs=dl.Procs())["safe"]  # a plain empty list still reads


# -------------------------------------------------------------- safety rules


def test_an_old_scratch_folder_with_nothing_in_it_is_safe(env):
    pad = env.claude / "s" / "1"
    write(pad / "notes.md")
    write(pad / "node_modules" / "left-pad" / "index.js")
    age(pad)
    it = one(pad)
    assert it["safe"] and it["state"] == gc.SAFE and it["kept"] == []
    assert it["agent"] and not it["ours"]


def test_uncommitted_work_in_a_checkout_inside_keeps_it(env):
    pad = env.claude / "s" / "2"
    repo = clone(env, pad / "proj")
    write(os.path.join(repo, "a.txt"), "changed\n")
    age(pad)
    it = one(pad)
    assert not it["safe"] and it["state"] == gc.HOLDS_WORK
    assert gc.B_UNCOMMITTED in it["blockers"]


def test_untracked_files_in_a_checkout_inside_keep_it(env):
    pad = env.claude / "s" / "3"
    repo = clone(env, pad / "proj")
    write(os.path.join(repo, "new.txt"))
    age(pad)
    it = one(pad)
    assert not it["safe"] and gc.B_UNTRACKED in it["blockers"]


def test_unpushed_commits_in_a_checkout_inside_keep_it(env):
    pad = env.claude / "s" / "4"
    clone(env, pad / "proj", push=False)
    age(pad)
    it = one(pad)
    assert not it["safe"] and it["state"] == gc.HOLDS_WORK
    assert gc.B_UNPUSHED in it["blockers"]


def test_commits_in_a_repository_with_no_remote_keep_it(env):
    pad = env.claude / "s" / "5"
    (pad / "proj").mkdir(parents=True)
    git(pad / "proj", "init", "-q", "-b", "main")
    commit(pad / "proj", "a.txt")
    age(pad)
    it = one(pad)
    assert not it["safe"] and gc.B_UNPUSHED in it["blockers"]
    assert "no remote" in " ".join(it["kept"])


def test_a_stash_in_a_checkout_inside_keeps_it(env):
    pad = env.claude / "s" / "6"
    repo = clone(env, pad / "proj")
    write(os.path.join(repo, "a.txt"), "stashed\n")
    git(repo, "stash", "-q")
    age(pad)
    it = one(pad)
    assert not it["safe"] and gc.B_STASH in it["blockers"]


def test_a_pushed_clean_checkout_inside_does_not_keep_it(env):
    pad = env.claude / "s" / "7"
    clone(env, pad / "proj")
    age(pad)
    assert one(pad)["safe"]


def test_a_recently_changed_scratch_folder_is_kept(env):
    pad = env.claude / "s" / "8"
    write(pad / "notes.md")
    it = one(pad, now=time.time())
    assert not it["safe"] and it["state"] == gc.RECENT
    assert gc.B_RECENT in it["blockers"]


def test_a_live_sessions_folder_around_it_keeps_it(env):
    u = gc.Usage(in_use={str(env.claude): "session 'x' (running)"})
    pad = env.claude / "s" / "9"
    write(pad / "f")
    age(pad)
    it = one(pad, usage=u)
    assert it["state"] == gc.IN_USE and "session 'x'" in it["in_use"]


def test_a_preview_sandboxs_fixture_repositories_are_its_own(env):
    sandbox = env.tmp / "mfpv-fix"
    bare = sandbox / "repos" / "web.git"
    git(env.tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    git(env.tmp_path, "clone", "-q", str(bare), str(sandbox / "repos" / "web"))
    commit(sandbox / "repos" / "web", "seed.txt")  # unpushed, but to its own remote
    (sandbox / "repos" / "api").mkdir()
    git(sandbox / "repos" / "api", "init", "-q", "-b", "main")
    commit(sandbox / "repos" / "api", "seed.txt")  # no remote at all
    write(sandbox / "repos" / "api" / "dirty.txt")
    age(sandbox, days=1)
    it = one(sandbox, now=time.time())
    assert it["safe"], it["kept"]


def test_a_real_clone_with_unpushed_work_in_a_preview_sandbox_keeps_it(env):
    sandbox = env.tmp / "mfpv-real"
    clone(env, sandbox / "work", push=False)
    age(sandbox, days=1)
    it = one(sandbox, now=time.time())
    assert not it["safe"] and gc.B_UNPUSHED in it["blockers"]


def test_a_preview_is_kept_for_an_hour_only(env):
    sandbox = env.tmp / "mfpv-new"
    write(sandbox / "server.log")
    assert one(sandbox, now=time.time())["state"] == gc.RECENT
    assert one(sandbox, now=time.time() + 2 * dl.PREVIEW_IDLE_S)["safe"]


@pytest.mark.skipif(
    not os.path.isdir("/proc"), reason="reads live processes from /proc"
)
def test_a_preview_run_whose_lock_is_held_keeps_it_and_its_sandbox(env):
    sandbox = env.tmp / "mfpv-live"
    write(sandbox / "server.log")
    run = env.runs / "mindflock-preview-live"
    write(run / "state.json", json.dumps({"scratch": str(sandbox)}))
    write(run / "lock", "")
    age(sandbox, days=2)
    age(run, days=2)
    fd = os.open(str(run / "lock"), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        procs = dl.Procs.scan()
        assert one(run, procs=procs)["state"] == gc.IN_USE
        assert one(sandbox, procs=procs)["in_use"].startswith("a live preview uses it")
    finally:
        os.close(fd)
    procs = dl.Procs.scan()
    assert one(run, procs=procs)["safe"] and one(sandbox, procs=procs)["safe"]


def test_a_throwaway_clone_goes_only_when_pushed_and_clean(env):
    c = clone(env, env.tmp / "scratch-clone")
    age(c)
    assert one(c)["safe"]
    write(os.path.join(c, "b.txt"))
    git(c, "add", "b.txt")
    git(c, "commit", "-q", "-m", "local only")
    age(c)
    it = one(c)
    assert not it["safe"] and gc.B_UNPUSHED in it["blockers"]


def test_a_worktree_inside_a_scratch_folder_goes_first(env):
    pad = env.claude / "s" / "10"
    write(pad / "f")
    age(pad)
    inner = gc.norm(str(pad / "wt"))
    items = dl.classify_all(
        dl.discover(), gc.Usage(), dl.Procs(), now=LATER, other_paths=[inner]
    )
    it = next(i for i in items if i["path"] == gc.norm(str(pad)))
    assert not it["safe"] and gc.B_NESTED in it["blockers"]


def test_an_index_whose_checkout_is_gone_is_safe_one_still_used_is_not(env):
    index = env.tmp_path / "idx" / ".gitnexus"
    write(index / "db")
    write(
        env.registry,
        json.dumps([{"path": str(env.tmp_path / "gone"), "storagePath": str(index)}]),
    )
    assert one(index, now=time.time())["safe"]
    assert dl.remove(one(index, now=time.time())) == "" and not index.exists()


def test_removal_refuses_outside_the_ledgers_roots(env, tmp_path):
    outside = tmp_path / "elsewhere"
    write(outside / "f")
    fake = {"path": gc.norm(str(outside)), "kind": dl.KIND_SCRATCH}
    assert dl.remove(fake) == "it is outside the folders the ledger cleans"
    assert outside.is_dir()
    link = env.claude / "s" / "link"
    link.parent.mkdir(parents=True, exist_ok=True)
    os.symlink(str(outside), str(link))
    assert dl.remove({"path": str(link), "kind": dl.KIND_SCRATCH}) == "it is a symlink"
    assert (outside / "f").exists()


def test_prune_registry_drops_only_dead_entries_the_collector_owns(env):
    gone_tmp = env.tmp / "gone-wt"
    gone_hand = env.tmp_path / "usb-drive" / "repo"
    live = env.tmp / "live"
    live.mkdir()
    write(
        env.registry,
        json.dumps(
            [
                {"path": str(gone_tmp), "storagePath": str(gone_tmp / ".gitnexus")},
                {"path": str(gone_hand), "storagePath": str(gone_hand / ".gitnexus")},
                {"path": str(live), "storagePath": str(live / ".gitnexus")},
            ]
        ),
    )
    assert dl.prune_registry() == 1
    left = [e["path"] for e in json.loads(env.registry.read_text())]
    assert left == [str(gone_hand), str(live)]


# ------------------------------------------------------ agents' worktrees


@pytest.fixture
def repo(env):
    r = env.tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    commit(r, "README")
    git(r, "remote", "add", "origin", env.remote)
    git(r, "push", "-q", "origin", "main")
    return str(r)


def agent_items(env, repo, usage=None, now=LATER):
    usage = usage or gc.Usage(repos=[repo])
    return {
        os.path.basename(i["path"]): i
        for i in gc.inventory(
            usage, root=str(env.home / "worktrees"), now=now, fetch=None
        )
    }


def test_an_agents_merged_clean_worktree_is_listed_but_never_collected(env, repo):
    """An agent CLI's own worktree (``.claude/worktrees``): merged and clean,
    listed safe, yet collection never removes it — MindFlock didn't make it
    (finished_tidy.may_go, the one rule); the person's Remove does."""
    wt = os.path.join(repo, ".claude", "worktrees", "agent-a")
    git(repo, "worktree", "add", "-q", "-b", "agent-a", wt)
    it = agent_items(env, repo)["agent-a"]
    assert it["agent"] and not it["ours"] and it["safe"] and it["state"] == gc.SAFE
    usage = gc.Usage(repos=[repo])

    def recheck(x):
        return gc.classify(
            gc._record(
                x["path"], x["kind"], x["repo"], branch=x["branch"], head=x["head"]
            ),
            usage,
            now=LATER,
            root=str(env.home / "worktrees"),
            measure=False,
        )

    res = gc.collect([it], recheck, usage=usage, root=str(env.home / "worktrees"))
    assert res["removed"] == [] and os.path.isdir(wt)
    assert [x["reason"] for x in res["skipped"]] == [
        "MindFlock didn't make this folder"
    ]
    # Not MindFlock's branch: it stays.
    assert "agent-a" in git(repo, "branch", "--list", "agent-a")


def test_an_agents_pushed_but_unmerged_worktree_is_kept(env, repo):
    wt = os.path.join(repo, ".claude", "worktrees", "agent-b")
    git(repo, "worktree", "add", "-q", "-b", "agent-b", wt)
    commit(wt, "feature.txt")
    git(wt, "push", "-q", "origin", "agent-b")
    it = agent_items(env, repo)["agent-b"]
    assert not it["safe"] and it["state"] == gc.HOLDS_WORK
    assert gc.B_NOT_MERGED in it["blockers"]


def test_an_agents_dirty_worktree_is_kept(env, repo):
    wt = os.path.join(repo, ".claude", "worktrees", "agent-c")
    git(repo, "worktree", "add", "-q", "-b", "agent-c", wt)
    write(os.path.join(wt, "README"), "edited\n")
    it = agent_items(env, repo)["agent-c"]
    assert not it["safe"] and gc.B_UNCOMMITTED in it["blockers"]


def test_an_agents_worktree_with_a_process_in_it_is_in_use(env, repo):
    wt = os.path.join(repo, ".claude", "worktrees", "agent-d")
    git(repo, "worktree", "add", "-q", "-b", "agent-d", wt)
    u = gc.Usage(repos=[repo])
    u.procs = dl.Procs([{"pid": 99, "comm": "node", "cwd": gc.norm(wt)}]).using
    it = agent_items(env, repo, usage=u)["agent-d"]
    assert it["state"] == gc.IN_USE and "process 99 (node)" in it["in_use"]


def test_an_agents_worktree_inside_a_live_session_folder_is_in_use(env, repo):
    wt = os.path.join(repo, ".claude", "worktrees", "agent-e")
    git(repo, "worktree", "add", "-q", "-b", "agent-e", wt)
    u = gc.Usage(repos=[repo], in_use={repo: "session 'lead' (running)"})
    it = agent_items(env, repo, usage=u)["agent-e"]
    assert it["state"] == gc.IN_USE and "session 'lead'" in it["in_use"]


def test_a_session_run_in_place_at_home_does_not_lock_everything_under_it(
    env, repo, monkeypatch
):
    """Only an agent's leftover inherits "in use" from a folder around it,
    and never from the home folder (a session run in place there)."""
    monkeypatch.setenv("HOME", str(env.tmp_path))
    wt = os.path.join(repo, ".claude", "worktrees", "agent-f")
    git(repo, "worktree", "add", "-q", "-b", "agent-f", wt)
    u = gc.Usage(repos=[repo], in_use={str(env.tmp_path): "session 'home' (running)"})
    assert agent_items(env, repo, usage=u)["agent-f"]["safe"]
    assert u.using(wt) == "" and u.using(wt, inherit=True) == ""
    u.use(repo, "session 'lead' (running)")
    assert "session 'lead'" in u.using(wt, inherit=True) and u.using(wt) == ""


def test_a_worktree_the_ledger_tied_to_a_session_counts_as_an_agents(env, repo):
    wt = str(env.tmp_path / "side" / "wt")
    git(repo, "worktree", "add", "-q", "-b", "side", wt)
    assert agent_items(env, repo)["wt"]["state"] == gc.NOT_OURS
    u = gc.Usage(repos=[repo])
    u.agent_made = {gc.norm(wt)}
    assert agent_items(env, repo, usage=u)["wt"]["safe"]


# ---------------------------------------------------------------- the ledger


def test_attribution_inside_slug_process_and_window(env):
    led = dl.load()
    u = gc.Usage()
    u.folders = {"alpha": "/w/alpha", "beta": "/w/beta"}
    inside = {"path": "/w/alpha/node_modules", "kind": dl.KIND_SCRATCH}
    assert dl.attribute(inside, u, dl.Procs(), led, {}) == ("alpha", "inside")
    slug = {"path": "/tmp/claude-1/-w-beta", "kind": dl.KIND_SCRATCH, "slug": "-w-beta"}
    assert dl.attribute(slug, u, dl.Procs(), led, {}) == ("beta", "slug")
    procs = dl.Procs([{"pid": 5, "cwd": "/w/alpha/src", "refs": ["/tmp/x/pad"]}])
    pad = {"path": "/tmp/x/pad", "kind": dl.KIND_SCRATCH}
    assert dl.attribute(pad, u, procs, led, {}) == ("alpha", "process")
    port = dl.Procs(
        [
            {
                "pid": 6,
                "cwd": "/",
                "refs": ["/tmp/y"],
                "env": {"MINDFLOCK_PORT_BASE": "3120"},
            }
        ]
    )
    assert dl.attribute(
        {"path": "/tmp/y", "kind": "scratch"}, u, port, led, {"3120": "beta"}
    ) == ("beta", "process")
    # The window rule: first seen while only one session ran.
    t0 = 1000.0
    dl.note_sessions(led, ["alpha"], t0)
    dl.observe_paths(led, {"/tmp/old": "scratch"}, t0)  # was there before
    dl.note_sessions(led, ["alpha"], t0 + 10)
    dl.observe_paths(led, {"/tmp/old": "scratch", "/tmp/new": "scratch"}, t0 + 10)
    assert dl.attribute(
        {"path": "/tmp/new", "kind": "scratch"}, gc.Usage(), dl.Procs(), led, {}
    ) == ("alpha", "window")
    assert dl.attribute(
        {"path": "/tmp/old", "kind": "scratch"}, gc.Usage(), dl.Procs(), led, {}
    ) == ("", "")
    dl.note_sessions(led, ["alpha", "beta"], t0 + 20)
    dl.observe_paths(led, {"/tmp/old": "s", "/tmp/new": "s", "/tmp/both": "s"}, t0 + 20)
    assert dl.attribute(
        {"path": "/tmp/both", "kind": "scratch"}, gc.Usage(), dl.Procs(), led, {}
    ) == ("", "")


def test_the_ledger_file_remembers_owners_and_gone_paths(env):
    pad = env.claude / "s" / "11"
    write(pad / "f")
    u = gc.Usage()
    u.live_titles = {"solo"}
    u.folders = {"solo": gc.norm(str(env.claude))}
    items = dl.classify_all(dl.discover(), u, dl.Procs(), now=time.time())
    dl.update(items, u, dl.Procs(), now=100.0)
    led = json.loads((env.home / dl.LEDGER_FILE).read_text())
    e = led["entries"][gc.norm(str(pad))]
    assert (
        e["session"] == "solo" and e["how"] == "inside" and e["category"] == "scratch"
    )
    assert led["sessions"]["solo"]["ended"] is None
    u.live_titles = set()
    dl.update([], u, dl.Procs(), now=200.0)
    led = dl.load()
    assert led["entries"][gc.norm(str(pad))]["gone_at"] == 200.0
    assert led["sessions"]["solo"]["ended"] == 100.0


def test_a_renamed_session_keeps_its_leftovers(env):
    """core.rename moves the ledger's title keys (rename_stores "disk
    ledger"); the removal log keeps the name it was written under."""
    from backend.web.core import rename

    pad = env.claude / "s" / "12"
    write(pad / "f")
    u = gc.Usage()
    u.live_titles = {"old-name"}
    u.folders = {"old-name": gc.norm(str(env.claude))}
    items = dl.classify_all(dl.discover(), u, dl.Procs(), now=time.time())
    dl.update(items, u, dl.Procs(), now=100.0)
    dl.log_removed(
        [{"path": "/gone", "kind": "scratch", "session": "old-name", "freed_bytes": 1}],
        "auto",
    )
    assert "disk_ledger.json" in rename.registered_files()
    from backend.web.core import rename_stores

    rename_stores._disk_ledger("old-name", "new-name")
    led = dl.load()
    assert led["entries"][gc.norm(str(pad))]["session"] == "new-name"
    assert "new-name" in led["sessions"] and "old-name" not in led["sessions"]
    assert led["log"][-1]["session"] == "old-name"
    assert dl.rename_session("nobody", "x") is False


def test_find_inside_lists_dependency_copies_and_caches(env, tmp_path):
    top = tmp_path / "wt"
    write(top / "frontend" / "node_modules" / "a.js")
    write(top / ".pytest_cache" / "v")
    write(top / ".gitnexus" / "db")
    os.symlink(str(top / "frontend" / "node_modules"), str(top / "node_modules"))
    found = dl.find_inside(
        [{"path": gc.norm(str(top)), "session": "s", "state": gc.SAFE}]
    )
    assert sorted(
        (os.path.relpath(f["path"], gc.norm(str(top))), f["kind"]) for f in found
    ) == [
        (".gitnexus", "gitnexus_inside"),
        (".pytest_cache", "pytest_cache"),
        ("frontend/node_modules", "node_modules"),
    ]


# ------------------------------------------------------------------ the pass


@pytest.fixture
def readable_procs(tmp_path, monkeypatch):
    """The pass tests are about the report, the removal and the log, not
    about reading processes. Where there is no ``/proc`` (macOS), the scan is
    blind and keeps every leftover by design
    (test_with_no_proc_to_read_nothing_reads_as_safe); there, stand in an
    empty but READABLE process table. A host with ``/proc`` reads the real
    one, which holds none of these folders."""
    if not os.path.isdir("/proc"):
        empty = tmp_path / "empty-proc"
        empty.mkdir()
        monkeypatch.setattr(dl, "PROC_ROOT", str(empty))


def test_the_pass_reports_removes_the_safe_and_logs_space_back(env, readable_procs):
    keep = env.claude / "s" / "work"
    clone(env, keep / "proj", push=False)
    gone = env.claude / "s" / "junk"
    write(gone / "big.bin", "y" * 50_000)
    sandbox = env.tmp / "mfpv-dead"
    write(sandbox / "server.log")
    for p in (keep, gone, sandbox):
        age(p)
    rep = drv.scan(_srv(), fetch=False)
    by = {os.path.basename(i["path"]): i for i in rep["items"]}
    assert by["junk"]["safe"] and by["mfpv-dead"]["safe"]
    assert by["work"]["state"] == gc.HOLDS_WORK
    kinds = {r["key"]: r for r in rep["ledger"]["by_kind"]}
    assert kinds["scratch"]["count"] == 2 and kinds["scratch"]["person_count"] == 1
    assert kinds["preview"]["safe_count"] == 1
    assert rep["ledger"]["next_pass"]["count"] == 2
    assert rep["ledger"]["needs_person"]["count"] == 1
    assert rep["summary"]["agent_count"] == 3

    res = drv.collect_now(_srv())
    removed = sorted(os.path.basename(r["path"]) for r in res["removed"])
    assert removed == ["junk", "mfpv-dead"]
    assert not gone.exists() and not sandbox.exists()
    assert (keep / "proj" / "a.txt").exists()  # the unpushed work is untouched
    assert res["freed_bytes"] >= 50_000
    log = dl.recent_log()
    assert {e["kind"] for e in log} == {"scratch", "preview"}
    assert all(e["by"] == "person" for e in log)
    assert dl.freed_total() == res["freed_bytes"]
    # The cached report the screen reads says so at once, without a rescan.
    view = drv._report["ledger"]
    assert len(view["log"]) == 2 and view["freed_total"] == res["freed_bytes"]
    assert view["next_pass"]["count"] == 0
    assert {r["key"] for r in view["by_kind"]} == {"scratch"}


def test_a_person_can_never_remove_a_leftover_that_holds_work(env):
    pad = env.claude / "s" / "held"
    repo = clone(env, pad / "proj")
    write(os.path.join(repo, "a.txt"), "edited\n")
    age(pad)
    rep = drv.scan(_srv(), fetch=False)
    it = next(i for i in rep["items"] if i["path"] == gc.norm(str(pad)))
    res = drv.remove_item(_srv(), it["id"], confirm=True)
    assert not res["ok"] and "never deleted" in res["error"]
    assert (pad / "proj" / "a.txt").read_text() == "edited\n"


def test_a_recent_leftover_goes_on_request_only_after_a_yes(env, readable_procs):
    pad = env.claude / "s" / "fresh"
    write(pad / "f")
    rep = drv.scan(_srv(), fetch=False)
    it = next(i for i in rep["items"] if i["path"] == gc.norm(str(pad)))
    assert it["state"] == gc.RECENT
    res = drv.remove_item(_srv(), it["id"], confirm=False)
    assert res.get("needs_confirm") and pad.exists()
    res = drv.remove_item(_srv(), it["id"], confirm=True)
    assert res["ok"] and not pad.exists()
    assert dl.recent_log()[0]["path"] == gc.norm(str(pad))


def test_scan_ties_a_leftover_to_the_live_session_whose_folder_it_names(env):
    folder = env.tmp_path / "wts" / "fix_bug"
    folder.mkdir(parents=True)
    tasks = env.claude / dl.claude_slug(gc.norm(str(folder)))
    write(tasks / "x" / "tasks" / "o.output")
    rep = drv.scan(_srv({"fix-bug": _Inst("fix-bug", str(folder))}), fetch=False)
    it = next(i for i in rep["items"] if i["path"] == gc.norm(str(tasks)))
    assert it["session"] == "fix-bug" and it["owner_how"] == "slug"
    sessions = {r["key"]: r for r in rep["ledger"]["by_session"]}
    assert sessions["fix-bug"]["count"] == 1
