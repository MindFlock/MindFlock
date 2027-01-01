"""Third judge of the leftover cleanup (emandel2630/leftovers-fix at
e0e9cb4ec): one failing test per fault found. Each test says what the owner
loses, or what is ended that is not the cleanup's own, or what junk / wrong
word is left, and the exact steps. Real git, real processes; scratch homes,
repos and folders under pytest's tmp_path only (never the real ~/.mindflock,
the real tmux server or port 8765)."""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest
from tests import short_tmp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def git(cwd, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check
    )


def _repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.invalid")
    git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "a")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / "worktrees").mkdir(parents=True)
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    return h


# --------------------------------------------------------------------------- #
# The removers list: a removal gets past its lock test today
# --------------------------------------------------------------------------- #
def test_a_cleanup_function_that_removes_through_a_helper_elsewhere_is_listed():
    """Replaced (the removers list is gone; behaviour kept): every removal
    of the cleanup now goes through core/removals.py, and the lock
    (test_removals) reads the helpers sweep_general and _tidy reach
    (general.SweepGeneralFolders, workspaces._prune_empty_worktree_dirs),
    which remove only EMPTY folders, through that door."""
    import test_removals as t

    t.test_the_cleanup_driver_reaches_the_door_for_general_and_tidy()
    t.test_the_cleanup_removes_only_through_its_door()


# --------------------------------------------------------------------------- #
# forget_gone: "gone" is read as "its folder is not at the registered path"
# --------------------------------------------------------------------------- #
def _worktree_with_local_only_work(repo: Path, wt: Path) -> str:
    git(repo, "worktree", "add", "-q", "-b", "feat", str(wt))
    git(wt, "checkout", "-q", "--detach")
    (wt / "c.txt").write_text("c\n")
    git(wt, "add", "c.txt")
    git(wt, "commit", "-qm", "only in this folder's HEAD")
    (wt / "b.txt").write_text("staged, never committed\n")
    git(wt, "add", "b.txt")
    return git(wt, "rev-parse", "HEAD").stdout.strip()


def test_a_folder_renamed_by_hand_keeps_its_git(home, tmp_path):
    """Steps: a session's worktree under ~/.mindflock/worktrees, with a
    commit on a detached HEAD and a staged file. The person renames the
    folder by hand (feat_0123abcd -> feat_0123abcd-mine). The next tidy pass
    (finished_tidy_driver.tidy_pass -> _sweep_strays -> ft.sweep_strays ->
    prune.forget_gone, on by default: cleanup mode blank = ask) sees the
    registered path missing, finds it "MindFlock's own" (under the worktrees
    root) and runs `git worktree remove --force` on it: the folder's admin
    dir goes. In the renamed folder git now says "fatal: not a git
    repository"; the staged file's index and the HEAD that alone held the
    commit are gone (the commit is unreachable, gc takes it). Round 3 said
    folders renamed by hand are an offer, never automatic. Loses work."""
    from backend.web.core import finished_tidy as ft

    repo = _repo(tmp_path / "repo")
    wt_root = home / "worktrees"
    wt = wt_root / "feat_0123abcd"
    head = _worktree_with_local_only_work(repo, wt)
    moved = wt_root / "feat_0123abcd-mine"
    os.rename(wt, moved)

    ft.sweep_strays([str(wt_root)], [str(repo)], None)

    st = git(moved, "status", "--porcelain", check=False)
    assert st.returncode == 0, "the renamed folder lost its git: " + st.stderr
    assert git(moved, "rev-parse", "HEAD").stdout.strip() == head


def test_a_live_sessions_missing_folder_is_not_forgotten(home, tmp_path):
    """Steps: a LIVE session's worktree is missing for a moment (its volume
    is unmounted, a network or cloud folder is offline, it is being moved).
    _sweep_strays passes keep=<every live session's folder> to sweep_strays,
    which uses it for the empty-folder sweep but not for forget_gone: the
    live session's registration is forgotten all the same. When the folder
    is back its git is broken (HEAD, index, its reflog gone). Loses work."""
    from backend.web.core import finished_tidy as ft

    repo = _repo(tmp_path / "repo")
    wt_root = home / "worktrees"
    wt = wt_root / "live_89abcdef"
    head = _worktree_with_local_only_work(repo, wt)
    away = tmp_path / "offline-volume"
    os.rename(wt, away)  # the mount is gone for a moment

    ft.sweep_strays([str(wt_root)], [str(repo)], None, keep=[str(wt)])

    os.rename(away, wt)  # back
    st = git(wt, "status", "--porcelain", check=False)
    assert st.returncode == 0, "a live session's git was forgotten: " + st.stderr
    assert git(wt, "rev-parse", "HEAD").stdout.strip() == head


# --------------------------------------------------------------------------- #
# The mark's "going": a removal killed half way, after its work was pinned
# --------------------------------------------------------------------------- #
from test_finished_tidy import (
    _cut_half_way,
    closed,
    env,
    stored,
    usage,
)  # noqa: E402,F401


def test_a_pinned_removal_killed_half_way_gives_back_the_uncommitted_work(
    env, monkeypatch
):
    """Steps: an agent's session closed 4 days ago with an uncommitted edit
    (w1.txt) and a new file (new.txt): past SAVE_WAIT_S the tidy pins that
    work (refs/mindflock/tidied/<id>), marks "going" and runs `git worktree
    remove --force`. The Mac sleeps / the server is killed half way: w1.txt
    and new.txt are deleted, the .git file is still there. The person
    reopens. _left_behind -> _write_back_missing sees only " D w1.txt" (the
    untracked file left no trace in git) and checks out w1.txt FROM HEAD:
    the committed text, not the edit. Then _finish_there drops the pin, the
    only copy of the edit and of new.txt. Loses work.

    Now: the automatic pass never removes a folder with changes (it keeps
    it and offers it); the pinned removal is the person's "Put it away"
    (person=True), and the same cut is asked of it."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc as gc

    entry, path = closed(env, "w1", ago=4 * 86400.0)
    Path(path, "w1.txt").write_text("the agent's last edit\n")
    Path(path, "new.txt").write_text("a new file, never committed\n")
    assert not ft.tidy(entry, usage(env))["ok"]  # by itself: kept
    # 1.0 (after judge 8): the removal is one rename, so a kill can only
    # come before it (nothing deleted) or after it (the folder whole in the
    # holding folder). Killed at the move:
    from backend.web.core import holding

    real = _cut_half_way(monkeypatch, drop=[])
    with pytest.raises(SystemExit):
        ft.tidy(entry, usage(env), person=True)
    monkeypatch.setattr(holding, "put", real)
    e = stored("w1-1")
    assert e[ft.MARK]["state"] == "going"
    gc._caches.clear()

    ft.bring_back(e, prepare=False)

    assert Path(path, "w1.txt").read_text() == "the agent's last edit\n"
    assert Path(path, "new.txt").is_file(), "new.txt is gone, and so is its pin"


# --------------------------------------------------------------------------- #
# The removers list's lock: spellings it does not see
# --------------------------------------------------------------------------- #
#: Each removes a file / folder / ref / commit, or ends a process. None is
#: seen by test_removers_list._direct, so a new one lands unnamed.
UNSEEN = {
    "rm through a subprocess": 'subprocess.run(["rm", "-rf", path])',
    "git through a shell string": (
        'subprocess.run("git reset --hard && git clean -fdx", shell=True)'
    ),
    "clean --force": 'git(repo, "clean", "--force", "-d")',
    "checkout -f": 'git(path, "checkout", "-f", "HEAD")',
    "checkout -- .": 'git(path, "checkout", "--", ".")',
    "restore": 'git(path, "restore", "--worktree", ".")',
    "reflog expire": 'git(repo, "reflog", "expire", "--expire=now", "--all")',
    "gc --prune=now": 'git(repo, "gc", "--prune=now")',
    "branch --delete": 'git(repo, "branch", "--delete", "--force", b)',
    "branch -f (moves a branch off its commits)": 'git(repo, "branch", "-f", b, "main")',
    "tag -d": 'git(repo, "tag", "-d", t)',
    "push --delete": 'git(repo, "push", "origin", "--delete", b)',
    "the flag in a constant": 'git(path, "reset", HARD)',
    "os.replace over a file": "os.replace(tmp, persons_file)",
    "shutil.move over a file": "shutil.move(src, persons_file)",
    "truncate": "os.truncate(persons_file, 0)",
    "remove imported bare": "remove(persons_file)",
    "unlink passed, not called": "list(map(os.unlink, paths))",
    "kill through a subprocess": 'subprocess.run(["kill", "-9", str(pid)])',
    "pkill": 'subprocess.run(["pkill", "-f", pattern])',
    "psutil": "psutil.Process(pid).terminate()",
    "kill imported bare": "kill(pid, signal.SIGTERM)",
}


def test_the_removers_lock_sees_every_spelling_of_a_removal_or_kill():
    """Steps: add any line below to a function in backend/ (in or out of
    removers.MODULES): test_removers_list still passes, so the list's
    promise "a new removal can't land unnamed" does not hold. (Each is a
    spelling the brief named or a common one.) Now asked of the new lock,
    test_removals._direct (the removers list is gone)."""
    import test_removals as t

    unseen = []
    for what, src in UNSEEN.items():
        tree = ast.parse(src)
        hit = any(
            t._direct(n)
            for n in ast.walk(tree)
            if isinstance(n, (ast.Call, ast.Tuple, ast.List))
        )
        if not hit:
            unseen.append("%s: %s" % (what, src))
    assert not unseen, "removals the lock does not see:\n  " + "\n  ".join(unseen)


# --------------------------------------------------------------------------- #
# The reaper: what it ends that is not the session's
# --------------------------------------------------------------------------- #
def test_never_ended_names_survive_linuxs_short_command_name(tmp_path):
    """On Linux command() read /proc/<pid>/comm, which the kernel cuts to
    15 characters: a ClickHouse server read "clickhouse-serv". Names are the
    executable's full path now (/proc/<pid>/exe, proc_pidpath).

    Judge 5 turned the rule round: no list of names spares a program; one
    that serves a port is never ended, whatever it is called. Asked of a
    real process named past 15 letters that listens on a port."""
    import shutil as _sh
    import time

    from backend.web.core import session_reap as sr

    if not _sh.which("cc"):
        pytest.skip("no C compiler to make a stand-in server")
    exe = str(tmp_path / "clickhouse-server")
    src = exe + ".c"
    with open(src, "w") as fh:
        fh.write(
            "#include <unistd.h>\n#include <string.h>\n#include <sys/socket.h>\n"
            "#include <netinet/in.h>\n#include <arpa/inet.h>\n"
            "int main(void){int s=socket(AF_INET,SOCK_STREAM,0);"
            "struct sockaddr_in a;memset(&a,0,sizeof a);a.sin_family=AF_INET;"
            "a.sin_addr.s_addr=htonl(INADDR_LOOPBACK);a.sin_port=0;"
            "bind(s,(struct sockaddr*)&a,sizeof a);listen(s,1);sleep(300);return 0;}\n"
        )
    subprocess.run(["cc", "-o", exe, src], check=True, capture_output=True)
    p = subprocess.Popen([exe])
    try:
        deadline = time.time() + 10
        while time.time() < deadline and not (sr.listening([p.pid]).get(p.pid) or []):
            time.sleep(0.1)
        assert sr.command(p.pid) == "clickhouse-server"
        assert sr.listening([p.pid])[p.pid][0].startswith("port ")
        tree = {"tree": [{"pid": p.pid, "start": time.time(), "exe": exe}]}
        ok, left = sr.judge([(p.pid, time.time())], tree)
        assert not ok and left[0]["command"] == "clickhouse-server"
        assert left[0]["why"].startswith("it serves port "), left
    finally:
        p.kill()
        p.wait(timeout=10)


def test_a_replayed_teardown_after_a_reboot_never_ends_another_servers_process():
    """Steps: a close is cut by a crash or a reboot; its teardown journal
    keeps the capture {socket, server pid 4242, panes [%1], at}. After the
    reboot a NEW tmux server on the same default socket happens to get pid
    4242 (pids restart low at boot) and its panes restart at %0, %1. The
    clock came up behind (no network yet, a dead RTC) so a program started
    in the new %1 reads as started before `at`. replay() -> find(): socket,
    server pid, pane id and the time rule all pass, and the person's new
    program is ended. The module docstring says "a teardown replayed after a
    reboot never takes another session's process"; nothing in the capture
    names the boot it was made in."""
    from backend.web.core import session_reap as sr

    sock = short_tmp.path("tmux-501", "default")
    at = 1_800_000_000.0
    captured = [{"socket": sock, "server": 4242, "ids": ["%1"], "at": at}]
    after_reboot = [
        {
            "pid": 31337,
            "ppid": 4242,
            "start": at - 600,  # really later; the clock is behind
            "env": {"TMUX": sock + ",4242,0", "TMUX_PANE": "%1"},
            "cgroup": "",
            "cmd": "node server.js",
        }
    ]
    assert sr.find(captured, since=at - 7200, table=after_reboot) == []


# --------------------------------------------------------------------------- #
# The Mac's lsof reading
# --------------------------------------------------------------------------- #
def _case_insensitive(d: Path) -> bool:
    probe = d / "CaseProbe"
    probe.mkdir()
    try:
        return (d / "caseprobe").exists()
    finally:
        probe.rmdir()


@pytest.mark.skipif(
    os.path.isdir("/proc/self") or sys.platform != "darwin",
    reason="the lsof reading on a Mac",
)
def test_a_program_in_the_folder_is_seen_whatever_case_the_path_was_typed_in(
    tmp_path,
):
    """Steps (macOS, case-insensitive APFS, the default): a folder is on
    disk as .../Proj; MindFlock's record names it .../proj (a repo or a home
    typed in another case works everywhere on a Mac). A program runs in it.
    lsof prints the case on disk; gc.norm (realpath) keeps the case typed;
    Procs.holders compares the two strings exactly: "nothing runs in it",
    and every cleanup that asks (the tidy, Throw it away, the ledger) goes
    ahead with a program working in the folder."""
    import shutil

    from backend.web.core import disk_ledger as dl

    if not shutil.which("lsof") or not _case_insensitive(tmp_path):
        pytest.skip("needs lsof and a case-insensitive disk")
    on_disk = tmp_path / "Proj"
    on_disk.mkdir()
    p = subprocess.Popen(
        ["sleep", "60"],
        cwd=str(on_disk),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        import time

        time.sleep(0.3)
        procs = dl.Procs.scan()
        assert (
            procs.blind is not True
        )  # not fully blind; it can't see other users' programs (judge 8)
        assert str(p.pid) in procs.using(str(on_disk))  # the case on disk: seen
        typed = str(tmp_path / "proj")
        assert str(p.pid) in procs.using(typed), "a running program is not seen"
    finally:
        p.kill()
        p.wait(timeout=10)


def test_an_edit_saved_while_the_tidy_measures_the_folder_is_not_forced_away(
    env, monkeypatch
):
    """Steps: an agent's session closed 4 days ago with an uncommitted edit:
    the tidy pins it, checks "right before" (status, processes, the pin
    verified) and THEN measures the folder (_freed: a walk of every file,
    seconds to minutes with node_modules) and names landed commits, and
    only then runs `git worktree remove --force`. The person opens the
    folder in an editor and saves during the walk (the process list it
    asked is up to PROCS_FRESH_S = 20 s old, and no list sees an editor
    that holds no file open): --force removes the save, which no pin
    holds. Loses work."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import worktree_gc as gc

    entry, path = closed(env, "w1", ago=4 * 86400.0)
    Path(path, "w1.txt").write_text("the agent's edit\n")
    real_freed = ft._freed

    def measuring(p):
        n = real_freed(p)
        Path(p, "w1.txt").write_text("the person's save, during the walk\n")
        return n

    monkeypatch.setattr(ft, "_freed", measuring)
    r = ft.tidy(entry, usage(env))
    if r["ok"]:
        mark = stored("w1-1")[ft.MARK]
        gc._caches.clear()
        ft.bring_back(stored("w1-1"), prepare=False)
        got = Path(path, "w1.txt").read_text()
        assert (
            got == "the person's save, during the walk\n"
        ), "the save made during the walk is gone (pin %s gave back %r)" % (
            mark.get("ref"),
            got,
        )


# --------------------------------------------------------------------------- #
# Forget: "Remove from the list" deletes the work the tidy kept
# --------------------------------------------------------------------------- #
def _tidied_with_work(env):
    from backend.web.core import finished_tidy as ft

    entry, path = closed(env, "w1", ago=4 * 86400.0)
    Path(path, "w1.txt").write_text("the agent's last edit\n")
    with open(os.path.join(env["repo"], ".git", "info", "exclude"), "a") as f:
        f.write(".env\n")
    Path(path, ".env").write_text("API_KEY=only-here\n")
    assert not ft.tidy(entry, usage(env))["ok"]  # by itself: kept
    assert ft.tidy(entry, usage(env), person=True)["ok"]  # "Put it away"
    return path, stored("w1-1")


def test_remove_from_the_list_never_deletes_the_work_the_tidy_kept(env):
    """Steps: a closed session's folder was tidied away; its uncommitted
    edit lives only in the pin refs/mindflock/tidied/<id>, its .env only in
    kept-work/finished/<id>. In Recently closed the person clicks "Remove
    from the list" (RecentDialog.tsx: title "Drop this closed session from
    the list (its directory stays on disk)", no confirm; the bulk one says
    "Non-destructive on disk"). The server's forget (wipe=false) calls
    finished_tidy.forget, which deletes the pin and the kept folder: the
    edit and the only copy of the .env are gone, on a word that said the
    opposite. Loses work."""
    from backend.web.core import finished_tidy as ft

    path, e = _tidied_with_work(env)
    mark = e[ft.MARK]

    ft.forget(e)  # what /api/recently-closed/<id>/forget does with wipe=false

    # 1.0 (after judge 8): the edit and the .env are in the held folder,
    # which only the owner's Empty deletes.
    from backend.web.core import holding

    rec = holding.read(mark["held"])
    assert rec, "the held folder was dropped"
    assert Path(rec["folder"], "w1.txt").read_text() == "the agent's last edit\n"
    assert Path(rec["folder"], ".env").is_file(), "the .env was deleted"


def test_forgetting_one_of_two_entries_of_a_folder_leaves_the_other_its_work(env):
    """Steps: two closed sessions share one folder (a session and its copy,
    test_finished_tidy's twin); the tidy marks both entries with the SAME
    pin and kept folder. The person forgets one. forget()'s docstring says
    "once no other entry needs them"; the code never looks: the pin and the
    .env go, and the other entry's Reopen fails ("its saved work can't be
    read"), its edit lost. Loses work."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import recently_closed as rc

    entry, path = closed(env, "w1", ago=4 * 86400.0)
    twin = dict(entry, id="twin-1", title="twin")
    rc.update(lambda items: items + [twin])
    Path(path, "w1.txt").write_text("the agent's last edit\n")
    assert ft.tidy(entry, usage(env), person=True)["ok"]  # "Put it away"

    ft.forget(stored("w1-1"))
    rc.remove("w1-1")
    # Two weeks on, git's own gc prunes what no ref holds.
    git(env["repo"], "gc", "-q", "--prune=now")

    ft.bring_back(stored("twin-1"), prepare=False)
    assert Path(path, "w1.txt").read_text() == "the agent's last edit\n"


@pytest.mark.skipif(
    os.path.isdir("/proc/self") or sys.platform != "darwin",
    reason="the lsof reading on a Mac",
)
def test_a_program_in_a_folder_with_a_newline_in_its_name_is_seen(tmp_path):
    """lsof -F prints a newline in a name escaped ("\\n"): the path never
    matches, and the reading answers "nothing runs" for that folder rather
    than "can't tell" (BLIND_WHY). Junk-or-worse: a folder with such a name
    reads as idle with a program in it."""
    import shutil
    import time

    from backend.web.core import disk_ledger as dl

    if not shutil.which("lsof"):
        pytest.skip("needs lsof")
    d = tmp_path / "two\nlines"
    d.mkdir()
    p = subprocess.Popen(["sleep", "60"], cwd=str(d))
    try:
        time.sleep(0.3)
        why = dl.Procs.scan().using(str(d))
        assert why, "a program runs in it and the reading says nothing does"
    finally:
        p.kill()
        p.wait(timeout=10)


def test_on_a_mac_a_shell_the_session_left_is_found_by_its_pane(tmp_path):
    """Steps (macOS 26.6.2, measured): `ps -E` prints no environment for
    Apple's own programs in /bin (sh, bash, zsh, sleep: SIP), only for
    others. A session's agent leaves `sh -c 'while :; do …; done'` running:
    its row had no TMUX_PANE, find() never named it, and its working folder
    held the session's folder from every cleanup for ever.

    Now the reaper reads no environment to decide: it records the pane's
    own process tree before the close (pid, start time, executable), so a
    shell in that tree is found whatever ps -E prints. Asked of a real
    shell under a stand-in pane process."""
    import time

    from backend.web.core import session_reap as sr

    # Detached like a tmux server's pane: not this process's child (what a
    # MindFlock server started is never ended).
    out = subprocess.run(
        [
            "/bin/sh",
            "-c",
            "/bin/sh -c \"/bin/sh -c 'sleep 60; true' & wait\" >/dev/null 2>&1 & echo $!",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    pane = int(out.strip())
    tree = [pane]
    try:
        time.sleep(0.6)
        cap = sr.capture([pane])
        tree = [r["pid"] for r in cap["tree"]]
        assert pane in tree and len(tree) >= 2, cap
        found = [pid for pid, _s in sr.find([cap], since=time.time() - 60)]
        assert set(tree) <= set(found), "the session's shell is invisible to the reaper"
        assert sr.find([dict(cap, boot="another boot")]) == []  # another boot
    finally:
        for pid in tree:
            try:
                os.kill(pid, 9)
            except OSError:
                pass
