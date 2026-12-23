"""WSL: notice a Windows drive mount that has gone bad, and remount it.

**The failure.** Under WSL 2 a Windows drive (``C:``) is a 9p "drvfs" mount
(``/mnt/c``). After the distro has been up a long time the mount can go bad:
every path under it answers ``EIO`` instead of its real answer, including
``ENOENT`` for a file that was never there. Claude Code reads its
administrator policy file there before it starts
(``/mnt/c/Program Files/ClaudeCode/managed-settings.json``); it accepts
"no such file" and treats ``EIO`` as fatal, so no session starts until the
mount is replaced. It does not clear by itself.

**The repair** is a lazy unmount and a fresh mount with the options the mount
had (run as root)::

    umount -l /mnt/c && mount -t drvfs 'C:\\' /mnt/c -o metadata,uid=1000,gid=1000

Sessions keep running through it. ``wsl.exe`` can't be asked to do it: it
lives on the drive that is broken.

**How it gets root.** ``mindflock wsl-drive install`` (and ``mindflock doctor
--fix``) installs two root-owned files, asking for the password once:

* :data:`HELPER_PATH` — :data:`HELPER_SCRIPT`, a POSIX shell script that takes
  ONE argument, a drive letter. It finds that drive's mount in
  ``/proc/mounts``, does nothing when the mount answers, and otherwise
  remounts it with the options read from the mount itself (only the option
  names drvfs has, checked one by one). It runs no other command and mounts
  nothing else, so allowing it without a password allows only this.
* :data:`SUDOERS_PATH` — one line letting the installing user run exactly
  that script, with a single letter, without a password.

**Who calls it.** :func:`ensure` probes every mounted Windows drive (a
``stat`` of a name that does not exist: a good drive says ``ENOENT``) and
remounts the ones that answer with an I/O error. The server calls it before
each agent launch (``core.terminal._wrap_launch_cmd``), when a start failure's
path still fails its probe (``core.start_guard``) and once a minute
(``core.drive_watch``).

A drive whose ``stat`` does not answer at all (a stall, not an error) is left
alone: that is the state that clears by itself, and unmounting under it would
only lose the mount.

Everything here answers "nothing to do" off WSL. Stdlib only.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from backend import osenv
from backend.providers import start_failures as _sf

HELPER_PATH = "/usr/local/sbin/mindflock-drvfs-remount"
SUDOERS_PATH = "/etc/sudoers.d/mindflock-drvfs-remount"
#: The name probed on each drive. It must not exist: ENOENT is the good answer.
PROBE_NAME = ".mindflock-drive-probe"

#: How long one probe waits for the drive to answer.
PROBE_TIMEOUT_S = 3.0
#: A drive found healthy is not probed again for this long (launches come in
#: bursts; one ``stat`` covers the burst).
OK_FRESH_S = 5.0
#: A drive whose repair just failed is not tried again for this long.
RETRY_AFTER_S = 20.0
#: How long the helper may take (it waits up to 30 s for another run of
#: itself, then unmounts and mounts).
HELPER_TIMEOUT_S = 50.0

#: States of a drive (:class:`Drive.state`).
HEALTHY = "healthy"
REMOUNTED = "remounted"
STALLED = "stalled"
BROKEN = "broken"  # answers with an I/O error and was not repaired
#: Why a broken drive was not repaired (:class:`Drive.why`).
NOT_INSTALLED = "not_installed"
FAILED = "failed"
WAITING = "waiting"  # a repair failed moments ago; not tried again yet

#: The version of :data:`HELPER_SCRIPT` (its ``# helper-version:`` line). An
#: installed helper with a lower number is stale: version 1 checked that the
#: mount point was a directory BEFORE unmounting, which fails on a mount that
#: has gone completely dead (every ``stat`` answers EIO, the mount point's own
#: included), so it could never repair that case.
HELPER_VERSION = 2
#: What a person runs, in a terminal, to install or update the helper.
INSTALL_HINT = "mindflock wsl-drive install"

HELPER_SCRIPT = r"""#!/bin/sh
# mindflock-drvfs-remount: installed by MindFlock (mindflock wsl-drive install).
# helper-version: 2
#
# Remounts a WSL Windows-drive mount (/mnt/c) that has stopped answering:
# after a long uptime every path under it can return EIO. Takes ONE argument,
# a drive letter. Does nothing when the drive answers. The mount options are
# read from the mount itself and checked one by one; nothing else is mounted
# and no other command is run.
#
# Prints one line: "healthy <mount>", "remounted <mount> <options>" or what
# went wrong. Exit: 0 healthy or remounted, 1 the remount failed, 2 the drive
# does not answer at all (left alone), 3 not WSL or no such drive, 64 usage,
# 75 another run is in progress.
PATH=/usr/sbin:/usr/bin:/sbin:/bin
export PATH
LC_ALL=C
export LC_ALL
umask 022
set -u

[ "$#" -eq 1 ] || { echo "usage: mindflock-drvfs-remount <drive letter>" >&2; exit 64; }
case "$1" in
  [a-z]) letter=$1 ;;
  *) echo "usage: mindflock-drvfs-remount <drive letter>" >&2; exit 64 ;;
esac
[ "$(id -u)" -eq 0 ] || { echo "run it as root (sudo)" >&2; exit 64; }
grep -qi microsoft /proc/sys/kernel/osrelease 2>/dev/null || { echo "not WSL"; exit 3; }

upper=$(printf '%s' "$letter" | tr 'a-z' 'A-Z')
state=/run/mindflock-drvfs
mkdir -p "$state" || exit 1
chown root:root "$state" && chmod 0755 "$state" || exit 1

exec 9>"$state/lock"
flock -w 30 9 || { echo "another remount is in progress"; exit 75; }

# 0 the drive answers (a name that is not there says so), 2 no answer in
# time, 1 anything else (EIO).
probe() {
  err=$(timeout -s KILL 5 stat -- "$1/.mindflock-drive-probe" 2>&1 >/dev/null 9>&-)
  rc=$?
  [ "$rc" -eq 0 ] && return 0
  [ "$rc" -ge 124 ] && return 2
  case "$err" in
    *"No such file or directory"*) return 0 ;;
  esac
  return 1
}

# The drive's mount, as WSL made it: "<mountpoint> <options>" for the 9p
# drvfs mount of this drive whose mountpoint ends in the drive letter.
find_mount() {
  awk -v d="$upper" -v l="$letter" '
    $3 == "9p" && index($4, "aname=drvfs;path=" d ":") {
      n = split($2, parts, "/")
      if (parts[n] == l) { mp = $2; o = $4 }
    }
    END { if (mp != "") print mp " " o }' /proc/mounts
}
found=$(find_mount)

if [ -n "$found" ]; then
  mp=${found%% *}
  raw=${found#* }
  # Only the options drvfs has, each checked.
  opts=$(printf '%s\n' "$raw" | awk '
    { n = split($0, items, ","); for (i = 1; i <= n; i++) if (index(items[i], "aname=drvfs;") == 1) seg = items[i] }
    END {
      m = split(seg, kv, ";"); out = ""
      for (j = 1; j <= m; j++) {
        k = kv[j]
        if (k == "metadata" || k ~ /^(uid|gid)=[0-9]+$/ || k ~ /^(umask|fmask|dmask)=[0-7]+$/ || k ~ /^case=(dir|off|force)$/)
          out = out (out == "" ? "" : ",") k
      }
      print out
    }')
  mounted=1
elif [ -r "$state/$letter" ]; then
  # An earlier run unmounted it and could not mount it again.
  mp=$(sed -n 1p "$state/$letter")
  opts=$(sed -n 2p "$state/$letter")
  mounted=0
else
  echo "drive $upper: is not mounted"
  exit 3
fi

printf '%s' "$mp" | grep -Eq '^/[A-Za-z0-9_./-]+$' || { echo "unexpected mount point"; exit 1; }
printf '%s' "$opts" | grep -Eq '^[a-z0-9=,]*$' || { echo "unexpected mount options"; exit 1; }
# While the drive is mounted its mount point is NOT looked at: on a mount
# that has gone bad every stat fails, the mount point's own included, so
# "is it a directory" has no answer until the mount is off it.
[ "$mounted" -eq 1 ] || [ -d "$mp" ] || { echo "$mp is not a directory"; exit 1; }

if [ "$mounted" -eq 1 ]; then
  probe "$mp"
  case $? in
    0) echo "healthy $mp"; exit 0 ;;
    2) echo "stalled $mp"; exit 2 ;;
  esac
  printf '%s\n%s\n' "$mp" "$opts" > "$state/$letter"
  # A lazy unmount needs no answer from the drive. The same drive can be
  # mounted there more than once (someone mounted over the dead one): take
  # each off, so the fresh mount does not sit on a dead one.
  n=0
  while :; do
    umount -l "$mp" 9>&- || { echo "could not unmount $mp"; exit 1; }
    n=$((n + 1))
    [ "$n" -lt 4 ] || break
    again=$(find_mount)
    [ "${again%% *}" = "$mp" ] || break
  done
  [ -d "$mp" ] || { echo "$mp is not a directory"; exit 1; }
fi

domount() {
  if [ -n "$opts" ]; then
    mount -t drvfs "${upper}:\\" "$mp" -o "$opts" 9>&-
  else
    mount -t drvfs "${upper}:\\" "$mp" 9>&-
  fi
}
domount || { sleep 1; domount; } || { echo "could not mount $upper: on $mp"; exit 1; }

probe "$mp"
if [ $? -eq 0 ]; then
  rm -f "$state/$letter"
  echo "remounted $mp $opts"
  exit 0
fi
echo "remounted $mp but it still does not answer"
exit 1
"""


@dataclass(frozen=True)
class Drive:
    """One Windows drive, as :func:`ensure` left it."""

    letter: str
    mount: str
    state: str
    #: The errno a broken drive answered with (``"EIO"``), or the helper's line.
    detail: str = ""
    #: Why a broken drive was not repaired.
    why: str = ""

    @property
    def ok(self) -> bool:
        return self.state in (HEALTHY, REMOUNTED)

    def to_dict(self) -> dict:
        return {
            "letter": self.letter,
            "mount": self.mount,
            "state": self.state,
            "detail": self.detail,
            "why": self.why,
        }


_LOCK = threading.RLock()
#: letter -> monotonic time it was last found healthy.
_OK_AT: Dict[str, float] = {}
#: letter -> monotonic time a repair last failed.
_FAILED_AT: Dict[str, float] = {}
#: letter -> mount point of a drive a failed repair left unmounted: it is no
#: longer in /proc/mounts, and only the helper (its own record) can put it back.
_LOST: Dict[str, str] = {}
#: letter -> (monotonic time, the newest :class:`Drive`), for the words other
#: modules show.
_LAST: Dict[str, Tuple[float, Drive]] = {}
#: How long a :func:`last` answer is worth repeating.
LAST_FRESH_S = 180.0
#: Serializes repairs: ten launches finding the drive broken make one remount.
_REPAIR_LOCK = threading.Lock()
#: (monotonic time, answer) of the last :func:`can_repair`.
_CAN: Optional[Tuple[float, bool]] = None
_CAN_FRESH_S = 300.0

_DRVFS_RE = re.compile(r"aname=drvfs;path=([A-Za-z]):")


def _reset_for_tests() -> None:
    global _CAN
    with _LOCK:
        _OK_AT.clear()
        _FAILED_AT.clear()
        _LOST.clear()
        _LAST.clear()
        _CAN = None


def applies() -> bool:
    """Whether this host is WSL (everything here is a no-op elsewhere)."""
    try:
        return osenv.os_kind() == "wsl"
    except Exception:  # noqa: BLE001
        return False


def parse_mounts(text: str) -> List[Tuple[str, str]]:
    """``[(letter, mount point)]`` for the Windows drives in a
    ``/proc/mounts`` text: 9p drvfs mounts whose mount point ends in the
    drive's letter (``C:`` on ``/mnt/c``), the way WSL's automount names
    them. A later line for the same letter wins (it is the one on top)."""
    found: Dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[2] != "9p":
            continue
        m = _DRVFS_RE.search(parts[3])
        if not m:
            continue
        letter = m.group(1).lower()
        mount = parts[1]
        if mount.rsplit("/", 1)[-1] != letter or "\\" in mount:
            continue
        found[letter] = mount
    return sorted(found.items())


def mounts() -> List[Tuple[str, str]]:
    """The Windows drives mounted now (:func:`parse_mounts`); ``[]`` off WSL."""
    if not applies():
        return []
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as fh:
            return parse_mounts(fh.read())
    except OSError:
        return []


def drive_of(path: str) -> str:
    """The lower-case letter of the mounted Windows drive ``path`` is on, or
    ``""``."""
    best = ("", "")
    for letter, mount in mounts():
        if (path == mount or path.startswith(mount.rstrip("/") + "/")) and len(
            mount
        ) > len(best[1]):
            best = (letter, mount)
    return best[0]


def probe(mount: str, timeout: float = PROBE_TIMEOUT_S) -> Tuple[str, str]:
    """``(state, detail)`` for one mount: :data:`HEALTHY`, :data:`BROKEN`
    (detail = the errno) or :data:`STALLED`. An error a retry can't fix
    (a permission) reads healthy: the drive answered."""
    path = mount.rstrip("/") + "/" + PROBE_NAME
    state, detail = _sf.probe_paths([path], timeout).get(path) or (
        _sf.PROBE_STALLED,
        "",
    )
    if state == _sf.PROBE_STALLED:
        return STALLED, ""
    if state == _sf.PROBE_ERROR and _sf.probe_failing(state, detail):
        return BROKEN, detail
    return HEALTHY, ""


# --------------------------------------------------------------------------- #
# The helper: installed? run it
# --------------------------------------------------------------------------- #
def helper_state() -> str:
    """``"current"``, ``"outdated"`` (an older helper is installed),
    ``"unsafe"`` (not root's, or writable by others: never run) or
    ``"missing"``."""
    try:
        st = os.stat(HELPER_PATH)
    except OSError:
        return "missing"
    if st.st_uid != 0 or st.st_mode & 0o022:
        return "unsafe"
    try:
        with open(HELPER_PATH, encoding="utf-8") as fh:
            return "current" if fh.read() == HELPER_SCRIPT else "outdated"
    except OSError:
        return "outdated"


_VERSION_RE = re.compile(r"^# helper-version:\s*(\d+)\s*$", re.M)


def installed_version() -> int:
    """The ``# helper-version:`` of the installed helper; 0 when there is no
    helper, it can't be read, or it has no such line."""
    try:
        with open(HELPER_PATH, encoding="utf-8", errors="replace") as fh:
            m = _VERSION_RE.search(fh.read(4096))
    except OSError:
        return 0
    return int(m.group(1)) if m else 0


def _sudo(args: List[str], timeout: float) -> Tuple[Optional[int], str]:
    """Run ``sudo -n <args>`` (never asks) → ``(exit code or None, output)``."""
    sudo = shutil.which("sudo")
    argv = list(args) if os.geteuid() == 0 else ([sudo, "-n"] + list(args))
    if argv[0] is None:
        return None, "sudo is not installed"
    try:
        proc = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            text=True,
            errors="replace",
        )
    except subprocess.TimeoutExpired:
        return None, "it did not finish in %ds" % timeout
    except OSError as err:
        return None, str(err)
    return proc.returncode, (proc.stdout or "").strip()


def can_repair(fresh: bool = False) -> bool:
    """Whether the helper is installed and may be run without a password
    (``sudo -n -l``). Cached five minutes; ``fresh`` asks again."""
    global _CAN
    now = time.monotonic()
    with _LOCK:
        if not fresh and _CAN is not None and now - _CAN[0] < _CAN_FRESH_S:
            return _CAN[1]
    ok = False
    if helper_state() in ("current", "outdated"):
        if os.geteuid() == 0:
            ok = True
        else:
            code, _out = _sudo(["-l", HELPER_PATH, "c"], 10.0)
            ok = code == 0
    with _LOCK:
        _CAN = (now, ok)
    return ok


#: What :func:`helper_problem` answers.
MISSING = "missing"
OUTDATED = "outdated"
UNSAFE = "unsafe"
PASSWORD = "password"  # installed, but sudo asks for a password to run it


def helper_problem(fresh: bool = False) -> str:
    """Why this WSL machine's repair is not ready: :data:`MISSING`,
    :data:`UNSAFE`, :data:`PASSWORD` or :data:`OUTDATED`; ``""`` when it is
    ready, and always off WSL. ``fresh`` asks sudo again
    (:func:`can_repair`)."""
    if not applies():
        return ""
    state = helper_state()
    if state in (MISSING, UNSAFE):
        return state
    if not can_repair(fresh=fresh):
        return PASSWORD
    return OUTDATED if state == "outdated" else ""


def _versions() -> str:
    have = installed_version()
    return "version %s; this MindFlock comes with version %d" % (
        have or "unknown",
        HELPER_VERSION,
    )


def helper_sentence(problem: str) -> str:
    """What is wrong with the repair helper, for a person (no command)."""
    if problem == MISSING:
        return (
            "MindFlock's Windows drive repair is not installed on this WSL "
            "machine. When a Windows drive stops answering here (every path "
            "returns an I/O error after WSL has been up a long time), no "
            "Claude Code session starts until the drive is remounted, and "
            "MindFlock cannot remount it without this."
        )
    if problem == OUTDATED:
        return (
            "The installed Windows drive repair is older than the one this "
            "MindFlock comes with (%s). The old one can fail to remount a "
            "drive that has stopped answering, so the drive stays broken." % _versions()
        )
    if problem == UNSAFE:
        return (
            "%s is not owned by root or is writable by others, so MindFlock "
            "will not run it and cannot remount a Windows drive that stops "
            "answering." % HELPER_PATH
        )
    if problem == PASSWORD:
        return (
            "The Windows drive repair is installed, but sudo asks for a "
            "password to run it, so MindFlock cannot remount a Windows drive "
            "that stops answering."
        )
    return ""


def install_ask() -> str:
    """Where and how to install or update the helper, in one sentence."""
    return (
        "Run `%s` once in a real terminal on this computer. It needs your "
        "password once." % INSTALL_HINT
    )


def notice_lines() -> List[str]:
    """What an install or an update prints on a WSL machine whose repair is
    missing or stale; ``[]`` when it is ready, and always off WSL."""
    try:
        problem = helper_problem(fresh=True)
    except Exception:  # noqa: BLE001 — an installer's last lines must not crash
        return []
    if not problem:
        return []
    return [
        "ACTION NEEDED (WSL): " + helper_sentence(problem),
        "It needs your password once. In a real terminal on this computer, run:",
        "",
        "    " + INSTALL_HINT,
    ]


def remount(letter: str) -> Tuple[str, str]:
    """Run the helper for one drive → ``(state, detail)``: :data:`HEALTHY`,
    :data:`REMOUNTED`, :data:`STALLED`, or :data:`BROKEN` with what the
    helper said. Blocking (up to :data:`HELPER_TIMEOUT_S`)."""
    letter = str(letter or "").lower()
    if not re.fullmatch(r"[a-z]", letter):
        return BROKEN, "not a drive letter"
    code, out = _sudo([HELPER_PATH, letter], HELPER_TIMEOUT_S)
    line = (out.splitlines() or [""])[-1].strip()
    if code == 0:
        return (REMOUNTED if line.startswith("remounted") else HEALTHY), line
    if code == 2:
        return STALLED, line
    if code is not None and "password is required" in out:
        return BROKEN, "sudo asked for a password"
    return BROKEN, line or "the remount failed"


# --------------------------------------------------------------------------- #
# Check, and repair what is broken
# --------------------------------------------------------------------------- #
def _repair(letter: str, mount: str, detail: str) -> Drive:
    now = time.monotonic()
    with _LOCK:
        failed = _FAILED_AT.get(letter)
    if failed is not None and now - failed < RETRY_AFTER_S:
        return Drive(letter, mount, BROKEN, detail, WAITING)
    if not can_repair():
        return Drive(letter, mount, BROKEN, detail, NOT_INSTALLED)
    with _REPAIR_LOCK:
        # Whoever held the lock may have just fixed it.
        state, again = probe(mount)
        if state == HEALTHY and letter not in _LOST:
            return Drive(letter, mount, HEALTHY)
        state, said = remount(letter)
    with _LOCK:
        if state in (HEALTHY, REMOUNTED):
            _FAILED_AT.pop(letter, None)
            _LOST.pop(letter, None)
        else:
            _FAILED_AT[letter] = time.monotonic()
            if state == BROKEN:
                _LOST[letter] = mount
    if state == BROKEN:
        return Drive(letter, mount, BROKEN, said or detail, FAILED)
    return Drive(letter, mount, state, said)


def ensure(force: bool = False, repair: bool = True) -> List[Drive]:
    """Probe every mounted Windows drive and remount the ones that answer
    with an I/O error → one :class:`Drive` per drive (``[]`` off WSL, and
    for drives found healthy in the last :data:`OK_FRESH_S` seconds unless
    ``force``). ``repair`` False only looks. Blocking: a ``stat`` per drive
    (at most :data:`PROBE_TIMEOUT_S`), plus the remount when one is needed.
    Never raises."""
    out: List[Drive] = []
    try:
        if not applies():
            return out
        now = time.monotonic()
        drives = dict(mounts())
        with _LOCK:
            lost = dict(_LOST)
        for letter, mount in lost.items():
            drives.setdefault(letter, mount)
        for letter, mount in sorted(drives.items()):
            with _LOCK:
                ok_at = _OK_AT.get(letter)
            if not force and ok_at is not None and now - ok_at < OK_FRESH_S:
                continue
            if letter in lost and letter not in dict(mounts()):
                # Unmounted by a failed repair: only the helper can mount it.
                drive = (
                    _repair(letter, mount, "not mounted")
                    if repair
                    else Drive(letter, mount, BROKEN, "not mounted", FAILED)
                )
            else:
                state, detail = probe(mount)
                if state == BROKEN and repair:
                    drive = _repair(letter, mount, detail)
                else:
                    drive = Drive(letter, mount, state, detail)
            with _LOCK:
                if drive.ok:
                    _OK_AT[letter] = time.monotonic()
                else:
                    _OK_AT.pop(letter, None)
                _LAST[letter] = (time.monotonic(), drive)
            out.append(drive)
    except Exception:  # noqa: BLE001 — a launch never fails on its health check
        return out
    return out


def last(letter: str) -> Optional[Drive]:
    """The newest :class:`Drive` :func:`ensure` saw for ``letter``, when it
    is at most :data:`LAST_FRESH_S` old."""
    with _LOCK:
        rec = _LAST.get(str(letter or "").lower())
    if rec is None or time.monotonic() - rec[0] > LAST_FRESH_S:
        return None
    return rec[1]


def repair_sentence(drive: Optional[Drive]) -> str:
    """One sentence for a person about a drive that is not answering: what
    MindFlock did about it, or how to let it."""
    if drive is None or drive.ok:
        return ""
    name = drive.letter.upper() + ":"
    if drive.state == STALLED:
        return (
            "Drive %s is not answering at all; that usually clears by itself, "
            "so MindFlock left the mount alone." % name
        )
    if drive.why == NOT_INSTALLED:
        return (
            "MindFlock can remount the drive by itself when this happens: run "
            "`mindflock wsl-drive install` once in a real terminal on this "
            "computer (it asks for your password once)."
        )
    if drive.why in (FAILED, WAITING):
        if helper_state() == "outdated":
            return (
                "MindFlock tried to remount drive %s and it still isn't "
                "answering (%s). The installed repair is older than the one "
                "this MindFlock comes with (%s) and can fail on a drive in "
                "this state: run `%s` in a real terminal on this computer (it "
                "asks for your password once), then `mindflock wsl-drive "
                "repair`."
                % (
                    name,
                    drive.detail or "the remount failed",
                    _versions(),
                    INSTALL_HINT,
                )
            )
        return (
            "MindFlock tried to remount drive %s and it still isn't answering "
            "(%s). Run `wsl --shutdown` from Windows and reopen MindFlock."
            % (name, drive.detail or "the remount failed")
        )
    return ""


# --------------------------------------------------------------------------- #
# Install / remove (asks for the password: run from a terminal)
# --------------------------------------------------------------------------- #
def sudoers_line(uid: Optional[int] = None) -> str:
    """The one sudoers rule: this user (by number, so no name needs
    escaping) may run the helper with a single letter, without a password."""
    uid = os.getuid() if uid is None else int(uid)
    return "#%d ALL=(root) NOPASSWD: %s [a-z]\n" % (uid, HELPER_PATH)


def install_command() -> str:
    """The shell command that installs the repair (for ``doctor --fix``)."""
    import shlex

    return "%s -m backend.wsl_drvfs install" % shlex.quote(sys.executable)


def _has_terminal() -> bool:
    """Whether this process has a terminal sudo can ask for a password on
    (sudo reads it from ``/dev/tty``, not from stdin)."""
    try:
        fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY)
    except OSError:
        return False
    os.close(fd)
    return True


def _sudo_needs_no_password() -> bool:
    """``sudo -n true``: passwordless sudo, or a password it still remembers."""
    code, _out = _sudo(["true"], 10.0)
    return code == 0


def no_terminal_lines(action: str = "install") -> List[str]:
    """What ``install`` / ``remove`` print when sudo could not ask for the
    password here."""
    return [
        "This needs your password, and there is no terminal here to type it in.",
        "Open a real terminal on this computer and run:",
        "",
        "    mindflock wsl-drive %s" % action,
        "",
        "It asks for your password once. Nothing was changed.",
    ]


def _as_root(script: str, action: str = "install") -> int:
    argv = ["sh", "-c", script]
    if os.geteuid() != 0:
        if not shutil.which("sudo"):
            print("sudo is not installed; run this as root")
            return 1
        # sudo without a terminal fails with "a terminal is required to read
        # the password": say where to run it instead.
        if not _has_terminal() and not _sudo_needs_no_password():
            print("\n".join(no_terminal_lines(action)))
            return 1
        argv = ["sudo"] + argv
    return subprocess.run(argv).returncode


def install() -> int:
    """Install (or update) the helper and its sudoers rule. Asks for the
    password through ``sudo``. → an exit code."""
    global _CAN
    import shlex

    if not applies():
        print("Not WSL: there is no Windows drive mount to repair. Nothing installed.")
        return 0
    uid = os.getuid()
    if uid == 0:
        uid = int(os.environ.get("SUDO_UID") or 0)
    tmp = tempfile.mkdtemp(prefix="mindflock-drvfs-")
    try:
        helper = os.path.join(tmp, "helper")
        rule = os.path.join(tmp, "sudoers")
        with open(helper, "w", encoding="utf-8") as fh:
            fh.write(HELPER_SCRIPT)
        steps = [
            "set -e",
            "install -D -o root -g root -m 0755 %s %s"
            % (shlex.quote(helper), HELPER_PATH),
        ]
        if uid:
            with open(rule, "w", encoding="utf-8") as fh:
                fh.write(
                    "# Installed by MindFlock: remount a WSL Windows drive that "
                    "stopped answering.\n" + sudoers_line(uid)
                )
            steps += [
                "visudo -cf %s >/dev/null" % shlex.quote(rule),
                "install -D -o root -g root -m 0440 %s %s"
                % (shlex.quote(rule), SUDOERS_PATH),
            ]
        code = _as_root("\n".join(steps))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    with _LOCK:
        _CAN = None
    if code != 0:
        print("Not installed (exit %d)." % code)
        return code
    if can_repair(fresh=True):
        print(
            "Installed (version %d). MindFlock now remounts a Windows drive "
            "that stops answering inside WSL." % HELPER_VERSION
        )
        return 0
    print(
        "The helper is installed, but sudo still asks for a password to run it. "
        "Check that /etc/sudoers includes /etc/sudoers.d."
    )
    return 1


def remove() -> int:
    """Remove the helper and its sudoers rule (asks for the password)."""
    global _CAN
    code = _as_root("rm -f %s %s" % (SUDOERS_PATH, HELPER_PATH), "remove")
    with _LOCK:
        _CAN = None
    print("Removed." if code == 0 else "Not removed (exit %d)." % code)
    return code


def status_lines() -> List[str]:
    """What ``mindflock wsl-drive`` prints."""
    if not applies():
        return ["Not WSL: nothing to do on this machine."]
    problem = helper_problem(fresh=True)
    if problem:
        lines = [
            "Repair: NOT READY. " + helper_sentence(problem),
            install_ask(),
        ]
    else:
        lines = ["Repair: installed (version %d)." % HELPER_VERSION]
    drives = ensure(force=True, repair=False)
    if not drives:
        lines.append("No Windows drive is mounted.")
    for d in drives:
        word = {
            HEALTHY: "answers",
            STALLED: "is not answering at all",
            BROKEN: "answers with %s" % (d.detail or "an I/O error"),
        }.get(d.state, d.state)
        lines.append("Drive %s: on %s %s." % (d.letter.upper(), d.mount, word))
    return lines


def main(argv: Optional[List[str]] = None) -> int:
    """``python -m backend.wsl_drvfs [status|install|remove|repair|notice]``
    (``notice``: what an update prints, :func:`notice_lines`)."""
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "status"
    if cmd == "notice":
        lines = notice_lines()
        if lines:
            print("\n".join([""] + lines))
        return 0
    if cmd == "install":
        return install()
    if cmd == "remove":
        return remove()
    if cmd == "repair":
        if not applies():
            print("Not WSL: nothing to do on this machine.")
            return 0
        drives = ensure(force=True)
        if not drives:
            print("No Windows drive is mounted.")
        bad = 0
        for d in drives:
            if d.state == REMOUNTED:
                print("Drive %s: remounted on %s." % (d.letter.upper(), d.mount))
            elif d.ok:
                print("Drive %s: answers; nothing to do." % d.letter.upper())
            else:
                bad = 1
                print("Drive %s: %s" % (d.letter.upper(), repair_sentence(d)))
        return bad
    if cmd == "status":
        print("\n".join(status_lines()))
        return 0
    print("usage: mindflock wsl-drive [status|install|remove|repair]")
    return 64


if __name__ == "__main__":
    raise SystemExit(main())
