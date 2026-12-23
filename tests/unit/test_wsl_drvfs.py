"""WSL drive repair (``backend.wsl_drvfs``, ``core.drive_watch``): a Windows
drive mount that answers EIO is remounted with the options it had; nothing
happens off WSL; the helper runs for real against a faked drive."""

import os
import shutil
import subprocess
import textwrap

import pytest

from backend import doctor, osenv, wsl_drvfs as W
from backend.web.core import drive_watch, start_guard

MOUNTS = (
    "none /usr/lib/wsl/drivers 9p ro,aname=drivers;fmask=222;dmask=222,cache=5 0 0\n"
    "C:\\134 /mnt/c 9p rw,relatime,aname=drvfs;path=C:\\;metadata;uid=1000;"
    "gid=1000;symlinkroot=/mnt/,cache=5,access=client,msize=65536,trans=fd,"
    "rfd=3,wfd=3 0 0\n"
    "D:\\134 /mnt/d 9p rw,noatime,aname=drvfs;path=D:\\;uid=1000;gid=1000;"
    "umask=22;case=off;symlinkroot=/mnt/,mmap 0 0\n"
    "C:\\134 /Docker/host 9p rw,aname=drvfs;path=C:\\;uid=0;gid=0 0 0\n"
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    W._reset_for_tests()
    drive_watch._BAD.clear()
    drive_watch._OPEN.clear()
    drive_watch._HELPER_SAID = None
    monkeypatch.setattr(osenv, "os_kind", lambda: "wsl")
    yield
    W._reset_for_tests()


def test_the_windows_drives_are_read_from_proc_mounts():
    assert W.parse_mounts(MOUNTS) == [("c", "/mnt/c"), ("d", "/mnt/d")]
    assert W.parse_mounts("/dev/sdc / ext4 rw 0 0\n") == []


def test_nothing_happens_off_wsl(monkeypatch):
    for kind in ("linux", "macos", "windows"):
        monkeypatch.setattr(osenv, "os_kind", lambda k=kind: k)
        monkeypatch.setattr(W, "probe", lambda *a, **k: pytest.fail("probed"))
        monkeypatch.setattr(W, "remount", lambda *a, **k: pytest.fail("remounted"))
        assert W.applies() is False
        assert W.mounts() == [] and W.ensure(force=True) == []
        assert doctor.check_windows_drive_repair() is None
        start_guard.before_launch()
        assert drive_watch.tick() == []
        # The helper is never looked at, asked for or announced either.
        monkeypatch.setattr(W, "helper_state", lambda: pytest.fail("looked"))
        monkeypatch.setattr(W, "_sudo", lambda *a, **k: pytest.fail("sudo"))
        assert W.helper_problem(fresh=True) == "" and W.notice_lines() == []
        assert drive_watch.check_helper() == ""
        assert drive_watch._HELPER_SAID is None
        assert W.main(["notice"]) == 0


def _drive(monkeypatch, answers, helper=None, installed=True):
    """One drive C whose probe gives ``answers`` in turn (the last repeats)."""
    calls = {"probe": 0, "remount": []}

    def probe(mount, timeout=3.0):
        i = min(calls["probe"], len(answers) - 1)
        calls["probe"] += 1
        return answers[i]

    def remount(letter):
        calls["remount"].append(letter)
        return helper or (W.REMOUNTED, "remounted /mnt/c metadata,uid=1000,gid=1000")

    monkeypatch.setattr(W, "mounts", lambda: [("c", "/mnt/c")])
    monkeypatch.setattr(W, "probe", probe)
    monkeypatch.setattr(W, "remount", remount)
    monkeypatch.setattr(W, "can_repair", lambda fresh=False: installed)
    return calls


def test_a_healthy_drive_is_left_alone_and_not_probed_again_at_once(monkeypatch):
    calls = _drive(monkeypatch, [(W.HEALTHY, "")])
    (d,) = W.ensure()
    assert d.state == W.HEALTHY and d.ok and calls["remount"] == []
    assert W.ensure() == [] and calls["probe"] == 1  # a burst of launches: one stat
    assert len(W.ensure(force=True)) == 1


def test_a_drive_answering_eio_is_remounted(monkeypatch):
    calls = _drive(monkeypatch, [(W.BROKEN, "EIO")])
    (d,) = W.ensure()
    assert d.state == W.REMOUNTED and d.ok and calls["remount"] == ["c"]
    assert W.repair_sentence(d) == ""


def test_a_stalled_drive_is_not_unmounted(monkeypatch):
    calls = _drive(monkeypatch, [(W.STALLED, "")])
    (d,) = W.ensure()
    assert d.state == W.STALLED and calls["remount"] == []
    assert "left the mount alone" in W.repair_sentence(d)


def test_without_the_helper_it_says_how_to_install_it(monkeypatch):
    calls = _drive(monkeypatch, [(W.BROKEN, "EIO")], installed=False)
    (d,) = W.ensure()
    assert d.state == W.BROKEN and d.why == W.NOT_INSTALLED and calls["remount"] == []
    assert "mindflock wsl-drive install" in W.repair_sentence(d)
    assert W.last("c") == d


def test_a_failed_remount_is_said_and_not_hammered(monkeypatch):
    calls = _drive(
        monkeypatch, [(W.BROKEN, "EIO")], helper=(W.BROKEN, "could not mount C:")
    )
    (d,) = W.ensure()
    assert d.why == W.FAILED and "could not mount C:" in W.repair_sentence(d)
    assert "wsl --shutdown" in W.repair_sentence(d)
    (again,) = W.ensure(force=True)
    assert again.why == W.WAITING and calls["remount"] == ["c"]


def test_a_drive_left_unmounted_by_a_failed_repair_is_tried_again(monkeypatch):
    calls = _drive(monkeypatch, [(W.BROKEN, "EIO")], helper=(W.BROKEN, "no"))
    W.ensure()
    # It is gone from /proc/mounts now; only the helper can put it back.
    monkeypatch.setattr(W, "mounts", lambda: [])
    monkeypatch.setattr(W, "RETRY_AFTER_S", 0.0)
    monkeypatch.setattr(W, "remount", lambda letter: (W.REMOUNTED, "remounted /mnt/c"))
    (d,) = W.ensure(force=True)
    assert d.state == W.REMOUNTED and d.mount == "/mnt/c"
    assert calls["remount"] == ["c"]


def test_the_helper_is_only_run_when_root_owns_it(monkeypatch, tmp_path):
    helper = tmp_path / "helper"
    helper.write_text(W.HELPER_SCRIPT)
    monkeypatch.setattr(W, "HELPER_PATH", str(helper))
    assert W.helper_state() == "unsafe"  # ours, not root's
    assert W.can_repair(fresh=True) is False
    monkeypatch.setattr(W, "HELPER_PATH", str(tmp_path / "nope"))
    assert W.helper_state() == "missing"


def test_the_sudoers_rule_allows_one_script_with_one_letter():
    line = W.sudoers_line(1000)
    assert line == "#1000 ALL=(root) NOPASSWD: %s [a-z]\n" % W.HELPER_PATH
    assert "ALL=(ALL" not in line and "*" not in line


# --- the doctor ---------------------------------------------------------------


def test_doctor_offers_the_install_in_the_one_shot_plan(monkeypatch):
    monkeypatch.setattr(W, "helper_state", lambda: "missing")
    c = doctor.check_windows_drive_repair()
    assert c.id == "windows-drive-repair" and c.status == "warn" and c.install
    assert c.group == doctor.GROUP_RUN and "backend.wsl_drvfs install" in c.cmd
    assert (
        doctor.CHECKS_BY_ID["windows-drive-repair"] is doctor.check_windows_drive_repair
    )
    plan = doctor.install_plan([c])
    assert [s["id"] for s in plan["steps"]] == ["windows-drive-repair"]
    monkeypatch.setattr(W, "helper_state", lambda: "current")
    monkeypatch.setattr(W, "can_repair", lambda fresh=False: True)
    assert doctor.check_windows_drive_repair().status == "ok"


# --- before a launch, in the guard's probe, once a minute ----------------------


def test_before_a_launch_a_broken_drive_is_remounted(monkeypatch):
    calls = _drive(monkeypatch, [(W.BROKEN, "EIO")])
    start_guard.before_launch()
    assert calls["remount"] == ["c"]


def test_the_guard_repairs_only_paths_on_a_windows_drive(monkeypatch):
    calls = _drive(monkeypatch, [(W.BROKEN, "EIO")])
    assert start_guard._repair_drive("/home/me/.claude.json") is False
    assert calls["remount"] == []
    assert start_guard._repair_drive("/mnt/c/Program Files/x.json") is True


def test_the_watch_raises_one_todo_and_closes_it_when_the_drive_answers(monkeypatch):
    raised, closed = [], []
    monkeypatch.setattr(
        drive_watch,
        "_raise_todo",
        lambda d: (raised.append(d), drive_watch._OPEN.add(d.letter)),
    )
    monkeypatch.setattr(
        drive_watch,
        "_close_todo",
        lambda l: (closed.append(l), drive_watch._OPEN.discard(l)),
    )
    _drive(monkeypatch, [(W.BROKEN, "EIO")], installed=False)
    drive_watch.tick()
    assert raised == []  # once is not announced
    drive_watch.tick()
    drive_watch.tick()
    assert [d.letter for d in raised] == ["c"]
    item = drive_watch.todo_item(raised[0])
    assert item["key"] == "wsl-drive:c" and item["kind"] == "needs_you"
    assert "mindflock wsl-drive install" in item["details"]
    monkeypatch.setattr(W, "probe", lambda *a, **k: (W.HEALTHY, ""))
    drive_watch.tick()
    assert closed == ["c"]


def test_the_start_failure_todo_names_the_repair(monkeypatch):
    _drive(monkeypatch, [(W.BROKEN, "EIO")], installed=False)
    W.ensure()
    rec = {
        "program": "claude",
        "tries": 2,
        "failure": {
            "cause": "io_error",
            "retry": True,
            "errno": "EIO",
            "path": "/mnt/c/Program Files/ClaudeCode/managed-settings.json",
        },
    }
    details = start_guard.todo_item("w1", rec)["details"]
    assert "mindflock wsl-drive install" in details


# --- the helper itself, run against a faked drive ------------------------------

needs_sh = pytest.mark.skipif(
    os.name != "posix"
    or not all(shutil.which(t) for t in ("sh", "awk", "sed", "grep")),
    reason="needs a POSIX shell",
)


def _fake_host(tmp_path, mounts, stat_says, dead=False, script=None):
    """The helper with its fixed paths pointed into ``tmp_path`` and
    ``id``/``stat``/``umount``/``mount``/``flock``/``chown``/``timeout`` faked.
    ``stat_says``: lines of what stat answers, one per call (the last repeats).

    ``dead``: the mount point itself cannot be looked at while the drive is
    mounted, as on a mount that has gone completely bad (every ``stat`` of
    ``/mnt/c`` answers EIO, so the shell's own ``[ -d /mnt/c ]`` is false).
    Here it is a link to itself (a ``stat`` of it fails with ELOOP, for root
    too); the fake ``umount`` puts a plain directory back once the last mount
    of it is gone from the mounts file."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (tmp_path / "mounts").write_text(mounts)
    (tmp_path / "osrelease").write_text("6.6.87.2-microsoft-standard-WSL2\n")
    (tmp_path / "stat_says").write_text("\n".join(stat_says) + "\n")
    (tmp_path / "mnt" / "c").mkdir(parents=True)
    if dead:
        (tmp_path / "mnt" / "c").rmdir()
        os.symlink("c", tmp_path / "mnt" / "c")
        assert not os.path.isdir(tmp_path / "mnt" / "c")
    fakes = {
        "id": "echo 0",
        "flock": "exit 0",
        "chown": "exit 0",
        "timeout": 'shift; shift; shift; exec "$@"',
        "stat": textwrap.dedent("""\
            n=$(cat "$T/stat_n" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$T/stat_n"
            say=$(sed -n "${n}p" "$T/stat_says"); [ -n "$say" ] || say=$(tail -n 1 "$T/stat_says")
            case "$say" in
              enoent) echo "stat: cannot statx 'x': No such file or directory" >&2; exit 1 ;;
              eio) echo "stat: cannot statx 'x': Input/output error" >&2; exit 1 ;;
              hang) exit 137 ;;
            esac
            """),
        # Takes the top (last) mount of the mount point off, like the real one.
        "umount": textwrap.dedent("""\
            echo "umount $*" >> "$T/calls"
            awk -v mp="$2" '{ l[NR] = $0; if ($2 == mp && $3 == "9p") top = NR }
              END { for (i = 1; i <= NR; i++) if (i != top) print l[i] }' "$T/mounts" > "$T/m2"
            mv "$T/m2" "$T/mounts"
            if [ -L "$2" ] && ! grep -q " $2 9p " "$T/mounts"; then rm "$2"; mkdir "$2"; fi
            """),
        "mount": 'echo "mount $*" >> "$T/calls"; [ ! -e "$T/mount_fails" ]',
    }
    for name, body in fakes.items():
        p = bin_ / name
        p.write_text("#!/bin/sh\nT=%s\n%s\n" % (tmp_path, body))
        p.chmod(0o755)
    script = (
        (script or W.HELPER_SCRIPT)
        .replace("PATH=/usr/sbin:/usr/bin:/sbin:/bin", "PATH=%s:/usr/bin:/bin" % bin_)
        .replace("/proc/sys/kernel/osrelease", str(tmp_path / "osrelease"))
        .replace("/proc/mounts", str(tmp_path / "mounts"))
        .replace("state=/run/mindflock-drvfs", "state=%s" % (tmp_path / "state"))
    )
    helper = tmp_path / "helper"
    helper.write_text(script)
    helper.chmod(0o755)

    def run(*args):
        p = subprocess.run(
            [str(helper), *args], capture_output=True, text=True, timeout=30
        )
        calls = tmp_path / "calls"
        return (
            p.returncode,
            (p.stdout + p.stderr).strip(),
            (calls.read_text().splitlines() if calls.exists() else []),
        )

    return run


def _mounts_for(tmp_path, opts="metadata;uid=1000;gid=1000"):
    return (
        "C:\\134 %s/mnt/c 9p rw,relatime,aname=drvfs;path=C:\\;%s;"
        "symlinkroot=/mnt/,cache=5,access=client 0 0\n" % (tmp_path, opts)
    )


@needs_sh
def test_helper_leaves_a_drive_that_answers_alone(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["enoent"])
    code, out, calls = run("c")
    assert (code, calls) == (0, []) and out == "healthy %s/mnt/c" % tmp_path


@needs_sh
def test_helper_remounts_a_drive_answering_eio_with_the_options_it_had(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio", "enoent"])
    code, out, calls = run("c")
    mp = "%s/mnt/c" % tmp_path
    assert code == 0 and out == "remounted %s metadata,uid=1000,gid=1000" % mp
    assert calls == [
        "umount -l %s" % mp,
        "mount -t drvfs C:\\ %s -o metadata,uid=1000,gid=1000" % mp,
    ]


@needs_sh
def test_helper_remounts_a_dead_drive_whose_mount_point_cannot_be_looked_at(tmp_path):
    # The 17-hour outage: /mnt/c answered EIO to everything, `[ -d /mnt/c ]`
    # was false, and helper version 1 gave up with "/mnt/c is not a
    # directory" before it ever unmounted.
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio", "enoent"], dead=True)
    code, out, calls = run("c")
    mp = "%s/mnt/c" % tmp_path
    assert "is not a directory" not in out
    assert calls == [
        "umount -l %s" % mp,
        "mount -t drvfs C:\\ %s -o metadata,uid=1000,gid=1000" % mp,
    ]
    assert code == 0 and out == "remounted %s metadata,uid=1000,gid=1000" % mp


@needs_sh
def test_helper_version_1_could_not_repair_a_dead_drive(tmp_path):
    # The fake shows the fault: the old order (look at the mount point, then
    # unmount) never reaches umount.
    new = (
        '[ "$mounted" -eq 1 ] || [ -d "$mp" ] || '
        '{ echo "$mp is not a directory"; exit 1; }'
    )
    assert new in W.HELPER_SCRIPT
    old = W.HELPER_SCRIPT.replace(
        new, '[ -d "$mp" ] || { echo "$mp is not a directory"; exit 1; }'
    )
    run = _fake_host(
        tmp_path, _mounts_for(tmp_path), ["eio", "enoent"], dead=True, script=old
    )
    code, out, calls = run("c")
    assert code == 1 and calls == [] and out.endswith("/mnt/c is not a directory")


@needs_sh
def test_helper_takes_every_dead_mount_of_the_drive_off_before_mounting(tmp_path):
    # Someone mounted the drive over the dead mount, and that one died too.
    run = _fake_host(tmp_path, _mounts_for(tmp_path) * 2, ["eio", "enoent"], dead=True)
    code, out, calls = run("c")
    mp = "%s/mnt/c" % tmp_path
    assert code == 0 and out.startswith("remounted")
    assert calls == ["umount -l %s" % mp] * 2 + [
        "mount -t drvfs C:\\ %s -o metadata,uid=1000,gid=1000" % mp
    ]


@needs_sh
def test_helper_leaves_a_dead_drive_that_does_not_answer_at_all_alone(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["hang"], dead=True)
    code, out, calls = run("c")
    assert code == 2 and calls == [] and out.startswith("stalled")


@needs_sh
def test_helper_will_not_mount_on_something_that_is_not_a_directory(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio", "enoent"])
    (tmp_path / "mnt" / "c").rmdir()
    (tmp_path / "mnt" / "c").write_text("a file")
    code, out, calls = run("c")
    mp = "%s/mnt/c" % tmp_path
    assert code == 1 and out == "%s is not a directory" % mp
    assert calls == ["umount -l %s" % mp]  # looked at only once it was off
    code, out, calls = run("c")  # its own record now: still refused
    assert code == 1 and not any(c.startswith("mount") for c in calls)


@needs_sh
def test_helper_keeps_only_drvfs_options_it_knows(tmp_path):
    odd = "uid=1000;gid=1000;umask=22;case=off;evil=1;exec=/bin/sh;uid=x"
    run = _fake_host(tmp_path, _mounts_for(tmp_path, odd), ["eio", "enoent"])
    code, _out, calls = run("c")
    assert code == 0
    assert calls[1].endswith("-o uid=1000,gid=1000,umask=22,case=off")


@needs_sh
def test_helper_does_not_unmount_a_drive_that_does_not_answer_at_all(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["hang"])
    code, out, calls = run("c")
    assert code == 2 and calls == [] and out.startswith("stalled")


@needs_sh
def test_helper_that_could_not_mount_finishes_the_job_next_time(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio", "enoent"])
    (tmp_path / "mount_fails").write_text("")
    code, out, calls = run("c")
    assert code == 1 and "could not mount C:" in out
    (tmp_path / "mount_fails").unlink()
    code, out, calls = run("c")  # no longer in the mounts file: its own record
    assert code == 0 and out.startswith("remounted")
    assert calls[-1].endswith("-o metadata,uid=1000,gid=1000")
    assert sum(c.startswith("umount") for c in calls) == 1


@needs_sh
@pytest.mark.parametrize(
    "args", [[], ["cc"], ["C"], ["/"], ["c", "d"], ["c;id"], ["*"]]
)
def test_helper_takes_one_lower_case_letter_and_nothing_else(tmp_path, args):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio"])
    code, _out, calls = run(*args)
    assert code == 64 and calls == []


@needs_sh
def test_helper_ignores_a_drive_that_is_not_mounted(tmp_path):
    run = _fake_host(tmp_path, _mounts_for(tmp_path), ["eio"])
    code, out, calls = run("z")
    assert code == 3 and calls == [] and "not mounted" in out


# --- a dead mount, as the server sees it ---------------------------------------


def test_a_dead_mount_probes_as_broken_not_healthy_or_stalled(monkeypatch):
    import errno

    def stat(path, *a, **k):
        raise OSError(errno.EIO, "Input/output error", path)

    monkeypatch.setattr(os, "stat", stat)
    assert W.probe("/mnt/c") == (W.BROKEN, "EIO")


# --- the helper's version ------------------------------------------------------


def _installed(monkeypatch, tmp_path, text, state="outdated", sudo_ok=True):
    helper = tmp_path / "installed-helper"
    helper.write_text(text)
    monkeypatch.setattr(W, "HELPER_PATH", str(helper))
    monkeypatch.setattr(W, "helper_state", lambda: state)
    monkeypatch.setattr(W, "can_repair", lambda fresh=False: sudo_ok)
    monkeypatch.setattr(W, "ensure", lambda **k: [])


def test_the_bundled_helper_says_its_version():
    assert W.HELPER_VERSION == 2
    assert "\n# helper-version: %d\n" % W.HELPER_VERSION in W.HELPER_SCRIPT


def test_an_older_installed_helper_is_said_plainly_with_the_command(
    monkeypatch, tmp_path
):
    v1 = W.HELPER_SCRIPT.replace("# helper-version: 2", "# helper-version: 1")
    _installed(monkeypatch, tmp_path, v1)
    assert W.installed_version() == 1 and W.helper_problem() == W.OUTDATED
    status = "\n".join(W.status_lines())
    c = doctor.check_windows_drive_repair()
    for text in (status, c.detail + " " + c.fix):
        assert "older than the one this MindFlock comes with" in text
        assert "version 1" in text and "version 2" in text
        assert "mindflock wsl-drive install" in text
        assert "real terminal on this computer" in text and "password once" in text
    assert status.startswith("Repair: NOT READY.") and c.status == "warn"
    # A remount the old helper failed at says to update it, not to restart WSL.
    said = W.repair_sentence(W.Drive("c", "/mnt/c", W.BROKEN, "no", W.FAILED))
    assert "mindflock wsl-drive install" in said and "wsl --shutdown" not in said


def test_a_current_helper_is_ready(monkeypatch, tmp_path):
    _installed(monkeypatch, tmp_path, W.HELPER_SCRIPT, state="current")
    assert W.installed_version() == 2 and W.helper_problem() == ""
    assert W.status_lines()[0] == "Repair: installed (version 2)."
    assert W.notice_lines() == []
    _installed(monkeypatch, tmp_path, W.HELPER_SCRIPT, state="current", sudo_ok=False)
    assert W.helper_problem() == W.PASSWORD
    assert W.installed_version() == 2
    monkeypatch.setattr(W, "HELPER_PATH", str(tmp_path / "nope"))
    assert W.installed_version() == 0


# --- a helper that is not ready is a To-do, and said at install and update -----


class _Todos:
    def __init__(self):
        self.items = []

    def add_items(self, entries):
        for e in entries:
            hit = [i for i in self.items if not i["done"] and i["key"] == e["key"]]
            if hit:
                hit[0].update(e)
            else:
                self.items.append(dict(e, id="t%d" % len(self.items), done=False))
        return [], []

    def list_items(self):
        return self.items

    def patch_item(self, item_id, changes):
        for i in self.items:
            if i["id"] == item_id:
                i.update(changes)

    def open(self):
        return [i for i in self.items if not i["done"]]


def test_a_helper_that_is_not_ready_is_one_needs_you_todo_until_it_is(monkeypatch):
    from backend.web.addons import todo

    store = _Todos()
    monkeypatch.setattr(todo, "store", store, raising=False)
    problem = {"now": W.MISSING}
    monkeypatch.setattr(W, "helper_problem", lambda fresh=False: problem["now"])
    monkeypatch.setattr(W, "installed_version", lambda: 1)
    assert drive_watch.check_helper() == W.MISSING
    (item,) = store.open()
    assert item["key"] == "wsl-drive:helper" and item["kind"] == "needs_you"
    assert item["text"] == "Install MindFlock's Windows drive repair (WSL)"
    for words in (
        "`mindflock wsl-drive install`",
        "real terminal on this computer",
        "password once",
    ):
        assert words in item["details"]
    # Closed by hand: it is not raised again every minute.
    store.patch_item(item["id"], {"done": True})
    drive_watch.check_helper()
    assert store.open() == []
    # A different problem is a new To-do; a restarted server says it again.
    problem["now"] = W.OUTDATED
    drive_watch.check_helper()
    (item,) = store.open()
    assert item["text"] == "Update MindFlock's Windows drive repair (WSL)"
    assert "version 1" in item["details"] and "version 2" in item["details"]
    drive_watch._HELPER_SAID = None
    drive_watch.check_helper()
    assert len(store.open()) == 1
    # Installed: closed by itself, also one left open by an earlier server run.
    problem["now"] = ""
    drive_watch._HELPER_SAID = None
    assert drive_watch.check_helper() == ""
    assert store.open() == []


def test_an_install_and_an_update_say_it(monkeypatch, capsys):
    import io

    from backend import init_wizard

    monkeypatch.setattr(W, "helper_state", lambda: "missing")
    lines = W.notice_lines()
    text = "\n".join(lines)
    assert lines[0].startswith("ACTION NEEDED (WSL): ")
    assert "password once" in text and "real terminal on this computer" in text
    assert lines[-1].strip() == "mindflock wsl-drive install"
    # install.sh ends on `mindflock init --steps`.
    monkeypatch.setattr(init_wizard, "_doctor_checks", lambda group="": [])
    out = io.StringIO()
    assert init_wizard.print_steps("install", out) == 0
    assert text in out.getvalue()
    # `mindflock update` asks the new engine: `python -m backend.wsl_drvfs notice`.
    assert W.main(["notice"]) == 0
    assert text in capsys.readouterr().out


def test_the_update_notice_is_asked_of_the_new_engine_on_wsl_only(monkeypatch, capsys):
    from backend import cli_update

    ran = []

    def run(argv, **kw):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0, "\nACTION NEEDED (WSL): x\n", "")

    monkeypatch.setattr(cli_update.subprocess, "run", run)
    cli_update._wsl_drive_notice()
    assert ran[0][1:] == ["-m", "backend.wsl_drvfs", "notice"]
    assert "ACTION NEEDED (WSL): x" in capsys.readouterr().out
    monkeypatch.setattr(osenv, "os_kind", lambda: "linux")
    cli_update._wsl_drive_notice()
    assert len(ran) == 1 and capsys.readouterr().out == ""


# --- install without a terminal ------------------------------------------------


def _no_root(monkeypatch, terminal, sudo_n):
    ran = []
    monkeypatch.setattr(os, "geteuid", lambda: 1000)
    monkeypatch.setattr(os, "getuid", lambda: 1000)
    monkeypatch.setattr(W.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(W, "_has_terminal", lambda: terminal)

    def sudo(args, timeout):
        assert args == ["true"]
        return (0 if sudo_n else 1), "" if sudo_n else "sudo: a password is required"

    monkeypatch.setattr(W, "_sudo", sudo)

    def run(argv, **kw):
        ran.append(argv)
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(W.subprocess, "run", run)
    monkeypatch.setattr(W, "can_repair", lambda fresh=False: True)
    return ran


def test_install_without_a_terminal_says_where_to_run_it(monkeypatch, capsys):
    ran = _no_root(monkeypatch, terminal=False, sudo_n=False)
    assert W.main(["install"]) == 1
    out = capsys.readouterr().out
    assert ran == []  # sudo was never asked to prompt
    assert "no terminal here" in out and "a real terminal on this computer" in out
    assert "\n    mindflock wsl-drive install\n" in out
    assert "password once" in out and "Nothing was changed." in out
    assert W.main(["remove"]) == 1
    assert "\n    mindflock wsl-drive remove\n" in capsys.readouterr().out


@pytest.mark.parametrize("terminal,sudo_n", [(True, False), (False, True)])
def test_install_goes_ahead_with_a_terminal_or_sudo_that_does_not_ask(
    monkeypatch, capsys, terminal, sudo_n
):
    ran = _no_root(monkeypatch, terminal=terminal, sudo_n=sudo_n)
    assert W.main(["install"]) == 0
    assert len(ran) == 1 and ran[0][:3] == ["sudo", "sh", "-c"]
    assert "Installed (version 2)." in capsys.readouterr().out
