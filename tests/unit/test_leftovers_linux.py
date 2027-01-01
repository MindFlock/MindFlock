"""What the first Linux run (GitHub, PR 636) found.

1. The runner's ``systemd --user`` runs as the runner's user but holds
   capabilities that user's other programs lack, so the kernel refuses to
   show its working folder and open files (EACCES on /proc/<pid>/cwd and
   its fd links). The reading took it for a process that may hold every
   folder: no leftover could go anywhere on that machine. It is left out
   now, as another user's process is (the Left over page says MindFlock
   sees only your own programs); a reading cut part way still can't tell.
2. Tests named a macOS-only temp root (/private/tmp): one helper,
   tests/short_tmp.py, gives the short root on every system."""

import os
import re
from pathlib import Path

from backend.web.core import disk_ledger as dl
from tests import short_tmp

ROOT = Path(__file__).resolve().parents[2]


def _proc(root, pid, cwd, files=()):
    base = os.path.join(root, str(pid))
    os.makedirs(os.path.join(base, "fd"))
    with open(os.path.join(base, "comm"), "w") as f:
        f.write("systemd\n" if pid == 1179 else "worker\n")
    os.symlink(cwd, os.path.join(base, "cwd"))
    for i, t in enumerate(files):
        os.symlink(t, os.path.join(base, "fd", str(i + 3)))
    return base


def _refuse(monkeypatch, base, what=("cwd", "fd")):
    """The kernel's answer for a process with powers this user lacks."""
    real = os.readlink

    def readlink(p, *a, **kw):
        s = os.fspath(p)
        if s.startswith(base + os.sep) and s[len(base) + 1 :].split(os.sep)[0] in what:
            raise PermissionError(13, "Permission denied", s)
        return real(p, *a, **kw)

    monkeypatch.setattr(dl.os, "readlink", readlink)


def test_a_process_the_kernel_wont_show_holds_no_folder(tmp_path, monkeypatch):
    folder = tmp_path / "closed-one"
    folder.mkdir()
    root = str(tmp_path / "proc")
    base = _proc(root, 1179, "/", ["/etc/hosts"])
    _refuse(monkeypatch, base)
    procs = dl.Procs.scan(proc_root=root)
    assert procs.using(str(folder)) == "", procs.procs
    assert procs.shielded == [1179]
    assert all(p["pid"] != 1179 for p in procs.procs)


def test_one_running_in_the_folder_still_holds_it(tmp_path, monkeypatch):
    folder = tmp_path / "in-use"
    folder.mkdir()
    root = str(tmp_path / "proc")
    _refuse(monkeypatch, _proc(root, 1179, "/"))
    _proc(root, 4321, str(folder))
    why = dl.Procs.scan(proc_root=root).using(str(folder))
    assert "4321" in why and "is running in it" in why, why


def test_a_reading_cut_part_way_still_cant_tell(tmp_path, monkeypatch):
    """Its folder could be read, one of its open files not: that one may be
    in the folder, so the folder stays (judge 6, rule 5)."""
    folder = tmp_path / "maybe"
    folder.mkdir()
    root = str(tmp_path / "proc")
    _refuse(monkeypatch, _proc(root, 4242, "/", ["/etc/hosts"]), what=("fd",))
    procs = dl.Procs.scan(proc_root=root)
    why = procs.using(str(folder))
    assert dl.cant_tell(why) and "4242" in why, why
    assert procs.shielded == []


def test_the_short_root_goes_where_it_is_pointed(tmp_path, monkeypatch):
    monkeypatch.setenv(short_tmp.ENV, str(tmp_path))
    assert short_tmp.root() == os.path.realpath(str(tmp_path))
    made = short_tmp.mkdtemp("x-")
    assert os.path.dirname(made) == os.path.realpath(str(tmp_path))
    assert short_tmp.path("a", "b") == os.path.join(short_tmp.root(), "a", "b")


# Folders a test really makes under a literal temp root (Linux has no
# /private; Windows has no /tmp). Names in data are not folders and stay.
_MAKES = re.compile(
    r"""(?:mkdtemp|TemporaryDirectory|mkstemp)\([^)]*dir\s*=\s*["']/(?:private/)?tmp["']"""
    r"""|makedirs\(\s*["']/(?:private/)?tmp"""
    r"""|["']/private/tmp"""
)
# test_made_by_us scans MindFlock's own source for path literals, so it names
# them; the seatbelt probe proves a sandbox can't write to /tmp itself.
_NAMES_THEM = {
    "tests/short_tmp.py",
    "tests/unit/test_made_by_us.py",
    "tests/unit/test_leftovers_linux.py",
}


def test_no_test_makes_a_folder_under_a_literal_temp_root():
    bad = []
    for p in sorted((ROOT / "tests").rglob("*.py")):
        rel = p.relative_to(ROOT).as_posix()
        if rel in _NAMES_THEM:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            if _MAKES.search(code):
                bad.append("%s:%d: %s" % (rel, n, line.strip()))
    assert not bad, "use tests/short_tmp.py:\n" + "\n".join(bad)


# 3. On Debian and Ubuntu ``vim`` is a link to ``vim.basic`` (``python3`` to
#    python3.13, ``editor`` to vim.basic): a card said "vim.basic", a word a
#    person doesn't know. It says what was typed when the program file is
#    only that word's link target; the file still decides what it is.


def _stand_in(d, real="vim.basic"):
    """A program file ``real`` with the links ``vim`` → it and ``editor`` →
    ``vim``, as Debian's alternatives make them."""
    import shutil
    import subprocess

    import pytest

    if not shutil.which("cc"):
        pytest.skip("no C compiler to make a stand-in program")
    exe = os.path.join(d, real)
    with open(exe + ".c", "w") as f:
        f.write("#include <unistd.h>\nint main(void){sleep(300);return 0;}\n")
    subprocess.run(["cc", "-o", exe, exe + ".c"], check=True, capture_output=True)
    os.symlink(real, os.path.join(d, "vim"))
    os.symlink("vim", os.path.join(d, "editor"))
    return os.path.realpath(exe)


def test_a_linked_name_is_shown_as_typed(tmp_path, monkeypatch):
    from backend.web.core import session_reap as sr

    d = str(tmp_path)
    exe = _stand_in(d)
    monkeypatch.setenv("PATH", d + os.pathsep + os.environ.get("PATH", ""))
    assert sr.shown_name(exe, "vim -u NONE -N") == "vim"
    assert sr.shown_name(exe, "editor notes.txt") == "editor"
    assert sr.shown_name(exe, os.path.join(d, "vim") + " x") == "vim"
    assert sr.shown_name(exe, "vim.basic") == "vim.basic"
    assert sr.shown_name(exe, "") == "vim.basic"
    # A command line that only says vim names nothing it doesn't lead to.
    other = os.path.join(d, "other")
    os.symlink("/bin/sh", other)
    assert sr.shown_name(exe, other) == "vim.basic"
    assert sr.shown_name(exe, "nano x") == "vim.basic"
    assert sr.shown_name("", "vim") == ""


def _orphan(argv0):
    """Start ``argv0`` with no parent of ours (as a pane's program is) → pid."""
    import subprocess

    out = subprocess.run(
        ["sh", "-c", '"$0" >/dev/null 2>&1 </dev/null & echo $!', argv0],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return int(out.strip())


def _gone(pid):
    import signal

    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


def test_a_running_linked_editor_is_spared_by_its_file_and_shown_as_typed(tmp_path):
    import subprocess
    import time

    from backend.web.core import session_reap as sr

    d = str(tmp_path)
    _stand_in(d)
    pid = _orphan(os.path.join(d, "vim"))
    try:
        deadline = time.time() + 5
        # Until it runs the stand-in: right after the fork it is still sh.
        while sr.command(pid) != "vim.basic" and time.time() < deadline:
            time.sleep(0.05)
        assert sr.command(pid) == "vim.basic"  # the program file
        why = sr.never_ended([pid])[pid]
        assert why == sr.W_KEPT % ("an editor", "vim"), why
    finally:
        _gone(pid)


def test_a_program_named_vim_basic_typed_as_such_keeps_its_name(tmp_path):
    import subprocess
    import time

    from backend.web.core import session_reap as sr

    d = str(tmp_path)
    exe = _stand_in(d)
    pid = _orphan(exe)
    try:
        deadline = time.time() + 5
        # Until it runs the stand-in: right after the fork it is still sh.
        while sr.command(pid) != "vim.basic" and time.time() < deadline:
            time.sleep(0.05)
        assert sr.never_ended([pid])[pid] == sr.W_KEPT % ("an editor", "vim.basic")
    finally:
        _gone(pid)


def test_a_close_lists_a_linked_editor_as_typed(tmp_path):
    """The capture a close makes records the typed name beside the program
    file; the row left running and its why show the typed one."""
    import subprocess
    import time

    from backend.web.core import session_reap as sr

    d = str(tmp_path)
    exe = _stand_in(d)
    p = subprocess.Popen([os.path.join(d, "vim")], stdin=subprocess.DEVNULL)
    try:
        deadline = time.time() + 5
        while sr.command(p.pid) != "vim.basic" and time.time() < deadline:
            time.sleep(0.05)
        start = 0.0
        name = sr.shown_name(exe, os.path.join(d, "vim"))
        tree = [{"pid": p.pid, "start": start, "exe": exe, "name": name}]
        ok, left = sr.judge([(p.pid, start)], {"tree": tree})
        assert ok == [] and len(left) == 1, left
        assert left[0]["command"] == "vim"
        assert left[0]["why"] == sr.W_KEPT % ("an editor", "vim")
    finally:
        p.kill()
        p.wait(timeout=10)
