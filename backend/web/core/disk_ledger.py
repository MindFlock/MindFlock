"""The disk ledger: what sessions' agents leave on disk outside MindFlock's
own folders, who left it, how much it really takes, and whether it can go.

Why: the worktree garbage collector (:mod:`backend.web.core.worktree_gc`)
knew MindFlock's own worktrees and clones, but agents leave more behind, and
on the owner's machine it piled up unseen: Claude Code's temp folders under
``/tmp/claude-<uid>/`` (a few hundred MB), crashed UI-preview sandboxes
(``/tmp/mfpv-*``) and their run folders, throwaway clones in the temp dir,
worktrees an agent made with ``git worktree add`` or Claude Code's Agent tool
(``<repo>/.claude/worktrees/*``, listed as "not MindFlock's" and never
removed), GitNexus code indexes (~1.3 GB per checkout) and ``node_modules`` /
pytest caches inside every checkout. This module finds them, ties each to a
session, and hands the provably safe ones to the same pass that collects
worktrees (``worktree_gc_driver.collect_now``), under the same Cleanup
setting.

**Kinds** this module adds to the report (``item["kind"]``), each an item in
the same shape as a worktree item (``state``, ``safe``, ``kept`` +
``blockers``, ``reasons``, sizes from the same hard-link-honest walk):

* ``scratch`` — a folder of Claude Code's temp dir: ``/tmp/claude-<uid>/s/<id>``
  (a session's scratchpad) and ``/tmp/claude-<uid>/<cwd slug>`` (its task
  output, per working directory).
* ``preview`` — a ``scripts/preview.py`` sandbox (``/tmp/mfpv-*``) or run
  folder (``$XDG_RUNTIME_DIR/mindflock-preview*``,
  ``/tmp/mindflock-preview-<uid>*``).
* ``tmp_clone`` — a git clone directly in the temp dir.
* ``gitnexus`` — a GitNexus index (``~/.gitnexus/registry.json``) whose
  checkout is gone but whose index folder is still there.

**Live processes** (:class:`Procs`): one read of ``/proc`` per scan — each
process of this user, its working directory, its open files, the paths in
its arguments and environment. A process with any of those inside a folder
keeps that folder (worktrees included: ``Usage.procs``). A preview run
folder whose ``lock`` is held (``/proc/locks``) or whose recorded server or
supervisor is alive is in use, and so is the sandbox it names.

**Safe** (for these kinds): not in use (a live session's folder around it, a
live process, a live preview), no item of the report inside it (a worktree
an agent put in its scratchpad goes through the worktree rules first), no
git checkout inside it with uncommitted files, commits on no remote, or a
stash (a preview sandbox's seeded fixture repositories — no remote, or only
remotes inside the same sandbox — are the sandbox's own and don't count),
and untouched (newest file) for the age line — a preview for
:data:`PREVIEW_IDLE_S` only, it is never work. A walk that runs out of time
keeps the folder. Removal re-checks first and deletes fd-relative, never
through a symlink or onto another filesystem (``removals.remove``),
and only strictly under the roots above.

**Who left it** (:func:`attribute`), strongest first: MindFlock's own record
of the item (a session's worktree), its place inside a session's folder,
Claude Code's per-folder slug naming a session's folder, a live process
whose working directory is in a session's folder or whose port block
(``MINDFLOCK_PORT_BASE``, ``ports.json``) is a session's, and last the
ledger's own history: a path first seen while exactly one session was
running. A worktree tied to a session that way is an agent's worktree
(``Usage.agent_made``) and goes only once merged. An owner, once found,
sticks.

**The ledger file** (``<config>/disk_ledger.json``): every path seen (kind,
session, how it was tied, first/last seen, its size and verdict at the last
scan, when it went), the sessions' live windows, and the log of what was
removed and how much space came back (:func:`log_removed`). Snapshots run on
every scan and, a little after, on ``session.created`` /
``session.deleted`` (:func:`subscribe`).

Off under pytest unless a test sets :data:`ROOTS` (a test never scans or
deletes the real temp dir), and with ``MINDFLOCK_DISK_LEDGER=0``. Only this
process's own temp dir (``$TMPDIR``) is looked at, so a sandboxed server
(``scripts/preview.py`` redirects it) never sees the machine's real one.
"""

from __future__ import annotations

import bisect
import fnmatch
import json
import os
import re
import sys
import tempfile
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set

from backend.web.core import worktree_gc as gc

KIND_SCRATCH = "scratch"
KIND_PREVIEW = "preview"
KIND_TMP_CLONE = "tmp_clone"
KIND_GITNEXUS = "gitnexus"
LEDGER_KINDS = (KIND_SCRATCH, KIND_PREVIEW, KIND_TMP_CLONE, KIND_GITNEXUS)

#: Every item's place in the breakdown (``item["category"]``).
CAT_WORKTREE = "worktree"  # a session's worktree MindFlock made
CAT_AGENT_WORKTREE = "agent_worktree"  # one a session's agent made
CAT_CLONE = "clone"
CAT_ORPHAN = "orphan"
CAT_OTHER = "other_worktree"  # made by hand: listed, never removed
#: Folders INSIDE the items above, counted on their own (they go with the
#: item around them, never alone).
INSIDE_NAMES = {
    "node_modules": "node_modules",
    ".pytest_cache": "pytest_cache",
    ".gitnexus": "gitnexus_inside",
}

#: A preview sandbox is never work: untouched this long, it may go.
PREVIEW_IDLE_S = 3600.0
#: A content walk (newest file, checkouts inside) stops here; past it the
#: folder is kept (couldn't finish checking).
WALK_TIMEOUT = 20.0
WALK_MAX_ENTRIES = 200_000
#: Checkouts inside one folder checked at most; more keeps it.
MAX_NESTED = 40
#: Removal log entries kept.
MAX_LOG = 300
#: A gone path's ledger entry is forgotten after this long.
FORGET_AFTER_S = 30 * gc.DAY
#: Event snapshots at most this often.
SNAPSHOT_MIN_GAP_S = 20.0

LEDGER_FILE = "disk_ledger.json"
INSIDE_SIZES_FILE = "disk_ledger_sizes.json"

#: Test seam: ``{"claude": [...], "tmp": [...], "runs": [...],
#: "gitnexus_registry": path}``. None = the real places, except under
#: pytest (nothing).
ROOTS: Optional[dict] = None
#: Test seam: the proc filesystem to read.
PROC_ROOT = "/proc"
#: Where there is no ``/proc``, the one ``lsof`` call that reads processes
#: may take this long; past it the reading is blind.
LSOF_TIMEOUT_S = 20.0
#: What a blind process reading says of every folder: not "nothing runs".
BLIND_WHY = "MindFlock can't see which programs are running on this computer"
#: What a process whose own reading was cut or failed says of every folder
#: (rule 5: a reading that was cut can't tell) — with its pid, name, why.
#: :data:`CUT_WHY`'s end for an editor whose arguments ``ps`` couldn't read.
K_NO_ARGS = "ps couldn't read which files it was opened on"
CUT_WHY = "MindFlock can't tell whether process %d (%s) holds a file in it: %s"
#: The open files read per process; one with more is read as cut.
FDS_MAX = 4000


#: A reading of THIS user's processes only (``/proc`` read by uid, ``lsof
#: -u``): blind to what other users run. Its ``blind`` is this (truthy):
#: a folder where another user owns a file reads as "can't tell"
#: (:data:`OTHERS_WHY`); one that is all this user's is read as usual.
OTHERS = "other users"
OTHERS_WHY = "another user owns %s in it, and MindFlock can't see that user's programs"


def cant_tell(why: str) -> bool:
    """``why`` (from :meth:`Procs.using`) says the reading can't tell."""
    return (
        why == BLIND_WHY
        or why.startswith(CUT_WHY.split("%d")[0])
        or why.startswith(OTHERS_WHY.split("%s")[0])
    )


def fully_blind(procs) -> bool:
    """The reading can't tell for any folder (not only for other users')."""
    return getattr(procs, "blind", False) is True


def foreign_owned(path: str, limit: int = 200000) -> str:
    """The first file or folder in ``path`` another user owns → its path
    relative to ``path`` ("" when every one is this user's; "?" past
    ``limit`` entries or when a folder can't be read: can't tell)."""
    me = os.getuid()
    seen = 0
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            if os.lstat(d).st_uid != me:
                return os.path.relpath(d, path)
            with os.scandir(d) as it:
                for e in it:
                    seen += 1
                    if seen > limit:
                        return "?"
                    st = e.stat(follow_symlinks=False)
                    if st.st_uid != me:
                        return os.path.relpath(e.path, path)
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
        except OSError:
            return "?"
    return ""


_lock = threading.RLock()
_snap_lock = threading.Lock()
_last_snapshot = [0.0]


# ------------------------------------------------------------------ roots


def _under_pytest() -> bool:
    from backend.web.core import restart as _restart

    return _restart._under_pytest()


def _uniq(xs: Iterable[str]) -> List[str]:
    out: List[str] = []
    for x in xs:
        if x and gc.norm(x) not in [gc.norm(o) for o in out]:
            out.append(x)
    return out


def roots() -> dict:
    """Where agents' leftovers are looked for (see :data:`ROOTS`)."""
    if ROOTS is not None:
        return ROOTS
    if _under_pytest() or os.environ.get("MINDFLOCK_DISK_LEDGER", "1") == "0":
        return {"claude": [], "tmp": [], "runs": [], "gitnexus_registry": ""}
    uid = os.getuid()
    # The temp dir THIS process uses ($TMPDIR), never a hard-coded /tmp: a
    # sandboxed server (scripts/preview.py points TMPDIR, XDG_* and HOME
    # into its scratch dir) must never list, let alone delete, the real
    # machine's temp folders.
    tmps = [tempfile.gettempdir()]
    runs: List[str] = []
    xdg = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if xdg:
        runs.append(xdg)
    runs += tmps
    gn_home = os.environ.get("GITNEXUS_HOME", "").strip() or os.path.join(
        os.path.expanduser("~"), ".gitnexus"
    )
    return {
        "claude": [os.path.join(t, "claude-%d" % uid) for t in tmps],
        "tmp": tmps,
        "runs": _uniq(runs),
        "gitnexus_registry": os.path.join(gn_home, "registry.json"),
    }


def removable_roots() -> List[str]:
    """The folders a ledger item must lie strictly under to be deleted."""
    r = roots()
    return [
        p
        for p in list(r.get("claude") or [])
        + list(r.get("tmp") or [])
        + list(r.get("runs") or [])
        if p
    ]


# --------------------------------------------------------- live processes


def _held_lock_inodes(proc_root: str) -> Set[int]:
    """Inodes of files a process holds a lock on now (``/proc/locks``)."""
    out: Set[int] = set()
    try:
        with open(os.path.join(proc_root, "locks"), encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                # "1: FLOCK  ADVISORY  WRITE 1234 00:1f:5678 0 EOF" (a "->"
                # marks a blocked waiter: one more field before the type).
                if "->" in parts:
                    parts.remove("->")
                if len(parts) >= 6 and parts[5].count(":") == 2:
                    try:
                        out.add(int(parts[5].rsplit(":", 1)[1]))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


def _paths_in(text: str) -> List[str]:
    """Absolute paths in one argument or environment value (``a=/x:/y``)."""
    out = []
    for chunk in re.split(r"[=:,;\s]", text):
        if chunk.startswith("/") and len(chunk) > 1:
            out.append(chunk.rstrip("/"))
    return out


def _arg_paths(arg: str, cwd: str) -> List[str]:
    """Paths one argument names: absolute ones (:func:`_paths_in`), and a
    relative one with a slash in it (``../x/notes.txt``, ``./src``) or ``.``
    as it is from the process's working folder ``cwd``."""
    out = _paths_in(arg)
    if cwd.startswith("/"):
        for chunk in re.split(r"[=:,;\s]", arg):
            if (
                chunk
                and not chunk.startswith(("/", "-", "~"))
                and ("/" in chunk or chunk in (".", ".."))
            ):
                out.append(os.path.normpath(os.path.join(cwd, chunk)))
    return out


def _edits(rec: dict, arg_paths: List[str], argv0: str) -> None:
    """An editor's argument paths are files it is editing (``edits``): it
    read them and may have closed them, and it holds their unsaved text.
    Any other program's argument is a name only (judge 19, B1). An editor
    by its command name or by the name it was started as (a Mac's lsof
    names a link's target: ``vi`` runs as vim): a program that only says
    it is one keeps a folder, the safe side."""
    from backend.web.core import session_reap

    if arg_paths and (
        session_reap.is_editor(str(rec.get("comm") or ""))
        or session_reap.is_editor(argv0)
    ):
        rec.setdefault("edits", []).extend(arg_paths)


def _ps_args(pids: Sequence[int]) -> Optional[Dict[int, str]]:
    """Each of ``pids``'s arguments as one line (``ps -o args``: joined by
    spaces), for a reader that has no ``/proc`` → None when ``ps`` can't be
    run or fails. A pid missing from the answer has ended."""
    import subprocess

    want = [int(p) for p in pids]
    for _try in range(2):
        if not want:
            return {}
        try:
            r = subprocess.run(
                ["ps", "-ww", "-o", "pid=,args=", "-p", ",".join(str(p) for p in want)],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=LSOF_TIMEOUT_S,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        err = (r.stderr or "").strip()
        # 1 with nothing said: the pids asked about had all ended.
        if r.returncode == 0 or (r.returncode == 1 and not err):
            out: Dict[int, str] = {}
            for line in r.stdout.splitlines():
                pid, _, args = line.strip().partition(" ")
                if pid.isdigit():
                    out[int(pid)] = args.strip()
            return out
        # ps refuses the whole call for a pid that can't exist ("process id
        # too large: N"): that one isn't running; asked again without it.
        bad = {int(n) for n in re.findall(r"\b(\d+)\s*$", err, re.M)}
        if not bad & set(want):
            return None
        want = [p for p in want if p not in bad]
    return None


def _on_disk(path: str) -> str:
    """``path`` in the case the disk has it (macOS: ``F_GETPATH`` of the
    folder itself; a case-insensitive disk takes any case), else as given."""
    if sys.platform != "darwin" or not path:
        return path
    try:
        import fcntl

        fd = os.open(path, os.O_RDONLY)
        try:
            got = fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024)
        finally:
            os.close(fd)
        real = got.split(b"\0", 1)[0].decode("utf-8", "surrogateescape")
        return real if real and os.path.samefile(real, path) else path
    except (OSError, AttributeError, ValueError):
        return path


def own_servers() -> Set[int]:
    """MindFlock's own long-lived processes that are never "a program
    running in" a folder (judge 19, B1): its tmux server, asked by pid
    through :mod:`backend.session.mux` (the same server its sessions live
    on). That server was started by the first session's ``new-session -c
    <folder>`` and may have started in a session's folder; neither makes
    it a program of that folder: what runs there runs in its panes, which
    are read as any process. Empty when there is no server or it can't be
    asked. The MindFlock server itself is this process (always skipped)."""
    try:
        from backend.session import mux

        if mux.IS_WINDOWS or not mux.available():
            return set()
        cp = mux.run(
            ["tmux", "display-message", "-p", "#{pid}"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        pid = (cp.stdout or "").strip() if cp.returncode == 0 else ""
        return {int(pid)} if pid.isdigit() else set()
    except Exception:  # noqa: BLE001 — no server, no tmux: nothing to leave out
        return set()


def _without_own_servers(out: List[dict]) -> List[dict]:
    """``out`` but MindFlock's own tmux server (:func:`own_servers`): left
    out only when the pid still reads as a tmux (a reused pid is kept)."""
    own = own_servers()
    if not own:
        return out
    return [
        r
        for r in out
        if not (r.get("pid") in own and (r.get("comm") or "").startswith("tmux"))
    ]


class Procs:
    """The live processes of this user, as the paths they hold: working
    directory and open files (what makes a folder in use), plus the paths
    named in their arguments and environment (``refs``: who a folder
    belongs to, never that it is in use — judge 19, B1), but an editor's
    (``edits``): ``nano <folder>/notes.txt`` run from elsewhere reads the
    file and closes it, and holds its unsaved text for that path.
    ``using(p)`` answers "why is ``p`` in use" in O(log n)."""

    def __init__(
        self, procs: Optional[List[dict]] = None, locks: Optional[Set[int]] = None
    ):
        self.procs = list(procs or [])
        self.locks: Set[int] = set(locks or ())
        # True when this system has no ``/proc`` to read (macOS, Windows): an
        # empty list then means "can't tell", never "nothing is running", so
        # no leftover may read as safe on it.
        self.blind = False
        # This user's processes whose folder and files the kernel refused to
        # show: left out, as another user's are.
        self.shielded: List[int] = []
        keys = []
        for i, p in enumerate(self.procs):
            if p.get("cwd"):
                keys.append((p["cwd"], i, "cwd"))
            for r in p.get("files") or ():
                keys.append((r, i, "file"))
            for r in p.get("refs") or ():
                keys.append((r, i, "ref"))
            for r in p.get("edits") or ():
                keys.append((r, i, "edit"))
        keys.sort()
        self._keys = keys
        self._paths = [k[0] for k in keys]

    @classmethod
    def scan(
        cls, proc_root: Optional[str] = None, *, skip: Sequence[int] = ()
    ) -> "Procs":
        """One read of ``/proc``: this user's processes but ``skip`` (and
        this process). Never raises; an unreadable process is left out.
        With no ``/proc`` (macOS) one ``lsof`` call reads the working folder
        and open files instead (:meth:`scan_lsof`); a system where neither
        can be read is ``blind``."""
        root = proc_root or PROC_ROOT
        try:
            pids = [int(n) for n in os.listdir(root) if n.isdigit()]
        except OSError:
            if proc_root is None:
                return cls.scan_lsof(skip=skip)
            blind = cls()
            blind.blind = True
            return blind
        me = os.getuid()
        skipped = {os.getpid(), *skip}
        out: List[dict] = []
        shielded: List[int] = []
        for pid in pids:
            if pid in skipped:
                continue
            base = os.path.join(root, str(pid))
            try:
                if os.stat(base).st_uid != me:
                    continue
            except OSError:
                continue
            rec: dict = {
                "pid": pid,
                "comm": "",
                "cwd": "",
                "files": [],
                "refs": [],
                "env": {},
            }
            try:
                with open(
                    os.path.join(base, "comm"), encoding="utf-8", errors="replace"
                ) as f:
                    rec["comm"] = f.read().strip()
            except OSError:
                pass
            try:
                rec["cwd"] = os.readlink(os.path.join(base, "cwd")).rstrip("/") or "/"
            except FileNotFoundError:
                continue  # it ended meanwhile
            except PermissionError:
                # The kernel won't show this process to its own user: it holds
                # powers (capabilities) this user's programs lack, as a
                # systemd --user does on many Linux systems. Its folder and
                # files can't be read at all, as another user's can't (a
                # process that isn't dumpable is owned by root here, and
                # skipped above). Left out like another user's (OTHERS; the
                # Left over page says MindFlock sees only your own programs),
                # not read as holding every folder: that one process, always
                # running, kept every leftover on a Linux runner.
                shielded.append(pid)
                continue
            except OSError as exc:
                rec["cut"] = "its working folder couldn't be read (%s)" % exc.strerror
            if rec["cwd"].endswith(" (deleted)"):
                rec["cwd"] = rec["cwd"][: -len(" (deleted)")]
            try:
                fds = os.listdir(os.path.join(base, "fd"))
            except FileNotFoundError:
                continue  # it ended meanwhile
            except PermissionError:
                shielded.append(pid)  # as its working folder above
                continue
            except OSError as exc:
                fds = []
                rec["cut"] = "its open files couldn't be read (%s)" % exc.strerror
            if len(fds) > FDS_MAX:
                rec["cut"] = "it has %d files open, more than MindFlock reads" % len(
                    fds
                )
                fds = fds[:FDS_MAX]
            for fd in fds:
                try:
                    t = os.readlink(os.path.join(base, "fd", fd))
                except FileNotFoundError:
                    continue  # closed meanwhile
                except OSError as exc:
                    rec["cut"] = (
                        "one of its open files couldn't be read (%s)" % exc.strerror
                    )
                    continue
                if t.startswith("/") and not t.startswith(("/dev/", "/proc/")):
                    rec["files"].append(
                        t[: -len(" (deleted)")] if t.endswith(" (deleted)") else t
                    )
            try:
                with open(os.path.join(base, "cmdline"), "rb") as f:
                    argv = [a.decode("utf-8", "replace") for a in f.read().split(b"\0")]
                for n, a in enumerate(argv):
                    got = _arg_paths(a, rec["cwd"])
                    rec["refs"] += got
                    if n:  # not the program's own path
                        _edits(rec, got, argv[0])
            except OSError:
                pass
            try:
                with open(os.path.join(base, "environ"), "rb") as f:
                    for kv in f.read().split(b"\0"):
                        k, _, v = kv.decode("utf-8", "replace").partition("=")
                        if k == "MINDFLOCK_PORT_BASE":
                            rec["env"][k] = v
                        rec["refs"] += _paths_in(v)
            except OSError:
                pass
            out.append(rec)
        if proc_root is None:
            out = _without_own_servers(out)
        found = cls(out, _held_lock_inodes(root))
        found.blind = OTHERS  # other users' processes were skipped (by uid)
        found.shielded = shielded  # and this user's the kernel won't show
        return found

    @classmethod
    def scan_lsof(
        cls, *, skip: Sequence[int] = (), lsof: Optional[str] = None
    ) -> "Procs":
        """This user's processes as one ``lsof`` call reads them (macOS, or
        any system with no ``/proc``): each one's working folder and open
        files; then one ``ps`` reads the same processes' arguments (the
        paths they name: whose a folder is, never that it is in use). The
        environment is not read here. MindFlock's own tmux server is left
        out (:func:`own_servers`). No ``lsof``, a failure, or a call past
        :data:`LSOF_TIMEOUT_S` → ``blind``. Arguments ``ps`` couldn't read
        leave only a running editor unable to tell (:data:`K_NO_ARGS`)."""
        import shutil
        import subprocess
        import sys

        def _blind() -> "Procs":
            b = cls()
            b.blind = True
            return b

        exe = lsof if lsof is not None else shutil.which("lsof")
        if not exe or sys.platform == "win32":
            return _blind()
        try:
            r = subprocess.run(
                [exe, "-w", "-n", "-P", "-F", "pcfn", "-u", str(os.getuid())],
                capture_output=True,
                text=True,
                errors="replace",
                timeout=LSOF_TIMEOUT_S,
            )
        except (OSError, subprocess.SubprocessError):
            return _blind()
        # 1 = something could not be read, and lsof doesn't say which
        # process: a reading that failed can't tell (rule 5).
        if r.returncode != 0 or not r.stdout.strip():
            return _blind()
        skipped = {os.getpid(), *skip}
        out: List[dict] = []
        rec: Optional[dict] = None
        fd = ""
        for line in r.stdout.splitlines():
            tag, val = line[:1], line[1:]
            if tag == "p":
                rec = None
                try:
                    pid = int(val)
                except ValueError:
                    continue
                if pid in skipped:
                    continue
                rec = {
                    "pid": pid,
                    "comm": "",
                    "cwd": "",
                    "files": [],
                    "refs": [],
                    "env": {},
                    "n": 0,
                }
                out.append(rec)
                fd = ""
            elif rec is None:
                continue
            elif tag == "c":
                rec["comm"] = val
            elif tag == "f":
                fd = val
            elif tag == "n" and "Permission denied" in val:
                rec["cut"] = (
                    "one of its open files couldn't be read (Permission denied)"
                )
            elif tag == "n" and val.startswith("/"):
                path = val[: -len(" (deleted)")] if val.endswith(" (deleted)") else val
                # lsof -F writes a newline (tab, return) in a name as "\n":
                # read back, so that folder is seen, never "nothing runs".
                path = (
                    path.replace("\\n", "\n").replace("\\t", "\t").replace("\\r", "\r")
                )
                if fd == "cwd":
                    rec["cwd"] = path.rstrip("/") or "/"
                elif not path.startswith("/dev/"):
                    rec["n"] += 1
                    if len(rec["files"]) < FDS_MAX:
                        rec["files"].append(path)
                    else:
                        rec["cut"] = (
                            "it has %d files open, more than MindFlock reads" % rec["n"]
                        )
        if not out:
            return _blind()
        args = _ps_args([r["pid"] for r in out])
        if args is None:
            # Arguments only say whose a folder is, but an editor's name the
            # files it edits: with no ps, only a running editor can't tell
            # (the rest of lsof's reading stands).
            from backend.web.core import session_reap

            for r in out:
                if session_reap.is_editor(r["comm"]) and not r.get("cut"):
                    r["cut"] = K_NO_ARGS
            args = {}
        for r in out:
            line = args.get(r["pid"])
            if line is None:
                continue  # ended between the two readings
            r["argline"] = line
            r["refs"] += _arg_paths(line, r["cwd"])
            # ps joins the arguments with spaces: the first word is the
            # program (a path with a space in it reads as two words here).
            first, _sp, rest = line.partition(" ")
            _edits(r, _arg_paths(rest, r["cwd"]), first)
        if lsof is None:
            out = _without_own_servers(out)
        found = cls(out)
        found.blind = OTHERS  # ``lsof -u <me>``: other users' are not read
        return found

    def holders(self, path: str, names: bool = True) -> List[dict]:
        """Processes holding ``path`` or anything under it (``path`` as the
        disk spells it: a Mac's folder typed in another case is the same).
        ``names`` False: only a working folder or an open file there counts,
        not a path in a process's arguments or environment."""
        p = _on_disk(path).rstrip("/") or "/"
        i = bisect.bisect_left(self._paths, p)
        seen: Set[int] = set()
        out: List[dict] = []
        while i < len(self._paths):
            k = self._paths[i]
            if not k.startswith(p):
                break
            if (k == p or k[len(p)] == "/") and (names or self._keys[i][2] != "ref"):
                idx = self._keys[i][1]
                if idx not in seen:
                    seen.add(idx)
                    out.append(dict(self.procs[idx], via=self._keys[i][2]))
            i += 1
        return out

    def using(self, path: str) -> str:
        """Why a live process uses ``path`` ("" = none). A blind reading
        answers :data:`BLIND_WHY`: it can't tell, so the folder is kept. A
        reading of this user's processes only (``blind`` = :data:`OTHERS`)
        can't tell for a folder where another user owns a file
        (:data:`OTHERS_WHY`)."""
        if self.blind is True and path:
            return BLIND_WHY
        if self.blind == OTHERS and path and os.path.isdir(path):
            cache = self.__dict__.setdefault("_foreign", {})
            key = gc.norm(path)
            if key not in cache:
                cache[key] = foreign_owned(path)
            if cache[key]:
                return OTHERS_WHY % ("something" if cache[key] == "?" else cache[key])
        # In use only by a process whose working folder or an open file is
        # in it (judge 19, B1): a path in an argument line is a name, not a
        # program running there (the tmux server's own line names the first
        # session's folder for as long as any session lives). An editor's
        # arguments are the files it edits: they count.
        hs = self.holders(gc.norm(path), names=False) if path else []
        if not hs:
            # A process whose reading was cut (more open files than are
            # read, a file that couldn't be read) may hold one here.
            cut = [p for p in self.procs if p.get("cut")] if path else []
            if cut:
                p = cut[0]
                return CUT_WHY % (p["pid"], p.get("comm") or "?", p["cut"])
            return ""
        h = hs[0]
        how = {
            "cwd": "is running in it",
            "file": "has a file in it open",
            "edit": "is editing a file in it",
        }[h["via"]]
        more = " (and %d more)" % (len(hs) - 1) if len(hs) > 1 else ""
        return "process %d (%s) %s%s" % (h["pid"], h.get("comm") or "?", how, more)

    def pid_alive(self, pid) -> bool:
        try:
            pid = int(pid)
        except (TypeError, ValueError):
            return False
        if pid <= 0:
            return False
        if any(p["pid"] == pid for p in self.procs):
            return True
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except OSError:
            return False


# ------------------------------------------------------------- discovery


def _children(d: str) -> List[os.DirEntry]:
    try:
        with os.scandir(d) as it:
            return sorted(
                (e for e in it if e.is_dir(follow_symlinks=False)), key=lambda e: e.name
            )
    except OSError:
        return []


def _mine(path: str) -> bool:
    try:
        return os.lstat(path).st_uid == os.getuid()
    except OSError:
        return False


def _rec(path: str, kind: str, **kw) -> dict:
    r = gc._record(path, kind, "")
    r.update(kw)
    return r


def read_registry(path: Optional[str] = None) -> List[dict]:
    """GitNexus's registry entries ([] when there is none)."""
    path = roots().get("gitnexus_registry") if path is None else path
    if not path:
        return []
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [e for e in d if isinstance(e, dict)] if isinstance(d, list) else []


def discover() -> List[dict]:
    """Raw records of every ledger-kind item (see the module docstring)."""
    r = roots()
    out: List[dict] = []
    seen: Set[str] = set()

    def add(rec: dict) -> None:
        if rec["path"] not in seen:
            seen.add(rec["path"])
            out.append(rec)

    claude_roots = [gc.norm(c) for c in r.get("claude") or [] if c]
    for c in claude_roots:
        for e in _children(c):
            if e.name == "s":
                for s in _children(e.path):
                    add(_rec(s.path, KIND_SCRATCH, scratch="scratchpad"))
            else:
                add(_rec(e.path, KIND_SCRATCH, scratch="tasks", slug=e.name))
    for t in r.get("tmp") or []:
        for e in _children(t):
            p = gc.norm(e.path)
            if p in claude_roots or not _mine(e.path):
                continue
            if e.name.startswith("mfpv-"):
                add(_rec(e.path, KIND_PREVIEW, preview="sandbox"))
            elif e.name.startswith("mindflock-preview"):
                continue  # a run folder: below
            elif os.path.isdir(os.path.join(e.path, ".git")):
                add(_rec(e.path, KIND_TMP_CLONE))
    for d in r.get("runs") or []:
        for e in _children(d):
            if fnmatch.fnmatch(e.name, "mindflock-preview*") and _mine(e.path):
                add(_rec(e.path, KIND_PREVIEW, preview="run"))
    for ent in read_registry(r.get("gitnexus_registry") or ""):
        src = str(ent.get("path") or "")
        store = str(ent.get("storagePath") or "")
        if not src or not store or os.path.exists(src):
            continue
        if not os.path.basename(store.rstrip("/")).startswith(".gitnexus"):
            continue
        if os.path.isdir(store) and not os.path.islink(store):
            add(_rec(store, KIND_GITNEXUS, indexed=gc.norm(src)))
    return out


# --------------------------------------------------------- what is inside


def _walk(path: str, timeout: float = WALK_TIMEOUT) -> dict:
    """One bounded walk: the newest change (files and folders), the git
    checkouts inside (a ``.git`` folder or file; their insides skipped),
    whether it finished."""
    deadline = time.monotonic() + timeout
    newest = 0.0
    nested: List[str] = []
    n = 0
    complete = True
    try:
        newest = os.lstat(path).st_mtime
    except OSError:
        return {"newest": 0.0, "nested": [], "complete": False}
    for root, dirs, files in os.walk(path):
        n += len(dirs) + len(files)
        if n > WALK_MAX_ENTRIES or time.monotonic() > deadline:
            complete = False
            break
        if ".git" in dirs or ".git" in files:
            nested.append(root)
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files + dirs:
            try:
                m = os.lstat(os.path.join(root, name)).st_mtime
            except OSError:
                continue
            if m > newest:
                newest = m
    return {"newest": newest, "nested": nested, "complete": complete}


def _remote_paths(repo: str) -> Optional[List[str]]:
    """Each remote's URL ([] = no remote), None when git can't say."""
    out = gc._out(repo, "remote", "-v")
    if out is None:
        return None
    urls = []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            urls.append(parts[1])
    return urls


def _inside_url(url: str, repo: str, sandbox: str) -> bool:
    u = url[len("file://") :] if url.startswith("file://") else url
    if "://" in u or (":" in u.split("/", 1)[0] and not u.startswith("/")):
        return False  # ssh/https: somewhere else
    p = u if os.path.isabs(u) else os.path.join(repo, u)
    return gc.norm(p) == gc.norm(sandbox) or gc.strictly_under(p, sandbox)


def checkout_work(repo: str, *, sandbox: str = "") -> List[tuple]:
    """What in one checkout would be lost: ``[(blocker, words)]`` ([] =
    nothing). Uncommitted or untracked files, commits on no remote (a
    clone's every branch; a linked worktree's HEAD), a stash. ``sandbox``:
    a preview sandbox — a repository whose remotes are all inside it (or
    none) is one of its seeded fixtures and holds nothing of anyone's."""
    rel = os.path.basename(repo)
    out: List[tuple] = []
    remotes = _remote_paths(repo)
    if remotes is None:
        return [(gc.B_STATUS_UNREADABLE, "couldn't read the checkout %s" % rel)]
    if sandbox and all(_inside_url(u, repo, sandbox) for u in remotes):
        return []
    sc = gc.status_counts(repo)
    if sc is None:
        out.append((gc.B_STATUS_UNREADABLE, "couldn't read git status of %s" % rel))
    else:
        if sc["tracked"]:
            out.append(
                (
                    gc.B_UNCOMMITTED,
                    "%s in %s" % (gc._plural(sc["tracked"], "uncommitted change"), rel),
                )
            )
        if sc["untracked"]:
            out.append(
                (
                    gc.B_UNTRACKED,
                    "%s in %s" % (gc._plural(sc["untracked"], "untracked file"), rel),
                )
            )
    # What only this checkout holds, read from it (judge 10): its HEAD,
    # detached or not, what a stopped merge or rebase needs, and in a clone
    # every local branch, tag and stash entry — against its remotes (a
    # clone) or every ref outside it (a linked worktree).
    from backend.web.core import holding

    n = holding.only_here(repo, nested=False)["n"]
    n = None if n < 0 else n
    if n is None:
        out.append(
            (gc.B_UNKNOWN, "couldn't tell whether the commits in %s are pushed" % rel)
        )
    elif n:
        out.append(
            (
                gc.B_UNPUSHED,
                "%s in %s on no remote%s"
                % (
                    gc._plural(n, "commit"),
                    rel,
                    "" if remotes else " (it has no remote)",
                ),
            )
        )
    stash = gc._out(repo, "stash", "list")
    if stash is None:
        out.append((gc.B_UNKNOWN, "couldn't read the stash of %s" % rel))
    elif stash.strip():
        k = len(stash.splitlines())
        out.append(
            (
                gc.B_STASH,
                "%d stash %s in %s" % (k, "entry" if k == 1 else "entries", rel),
            )
        )
    # What git status never says (judge 9): a gitignored file that exists
    # nowhere else (a hand-made ``keys.local``, a ``.env``), and a tracked
    # file marked skip-worktree or assume-unchanged that holds other bytes.
    risk = gc.at_risk_ignored(repo, "", output=True)
    if not risk.get("complete"):
        out.append(
            (
                gc.B_IGNORED_FILES,
                "couldn't finish checking the gitignored files of %s" % rel,
            )
        )
    elif risk.get("count"):
        out.append(
            (
                gc.B_IGNORED_FILES,
                "%s in %s exist nowhere else"
                % (gc._plural(int(risk["count"]), "gitignored file"), rel),
            )
        )
    from backend.web.core import finished_tidy as _ft

    if _ft._hidden_edits(repo):
        out.append(
            (
                gc.B_UNCOMMITTED,
                "%s has edits git hides from status (skip-worktree or "
                "assume-unchanged)" % rel,
            )
        )
    return out


def preview_run_state(path: str) -> dict:
    """A preview run folder's ``state.json`` ({} when unreadable)."""
    try:
        with open(os.path.join(path, "state.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def live_previews(recs: Sequence[dict], procs: Procs) -> Dict[str, str]:
    """Preview run folders and the sandboxes they name that are live now:
    path → why. A run is live while its ``lock`` is held or its recorded
    server or supervisor runs."""
    out: Dict[str, str] = {}
    for r in recs:
        if r.get("kind") != KIND_PREVIEW or r.get("preview") != "run":
            continue
        p = r["path"]
        why = ""
        try:
            ino = os.stat(os.path.join(p, "lock")).st_ino
            if ino in procs.locks:
                why = "a preview holds its lock"
        except OSError:
            pass
        st = preview_run_state(p)
        for k in ("server_pid", "supervisor_pid"):
            if not why and st.get(k) and procs.pid_alive(st.get(k)):
                why = "its preview %s (pid %s) is running" % (k.split("_")[0], st[k])
        if why:
            out[gc.norm(p)] = why
            if st.get("scratch"):
                out[gc.norm(str(st["scratch"]))] = (
                    "a live preview uses it (%s)" % os.path.basename(p)
                )
    return out


# ------------------------------------------------------------ classifier


def classify(
    rec: dict,
    usage: gc.Usage,
    procs: Procs,
    *,
    after_days: float = gc.DEFAULT_AFTER_DAYS,
    now: Optional[float] = None,
    previews: Optional[Dict[str, str]] = None,
    nested_items: Sequence[str] = (),
) -> dict:
    """One ledger-kind item, in the worktree item's shape. ``previews``:
    :func:`live_previews`; ``nested_items``: other report items inside it
    (they keep it, and go first by their own rules)."""
    now = time.time() if now is None else now
    path = rec["path"]
    kind = rec["kind"]
    item = dict(rec)
    item.update(
        id=gc.item_id(path),
        name=_name(rec),
        ours=False,
        agent=True,
        in_use="",
        session="",
        tracked_changes=0,
        untracked_files=0,
        unsaved_commits=0,
        stashes=0,
        merged="",
        merged_into="",
        last_used=0.0,
        size_bytes=None,
        free_bytes=None,
        kept=[],
        blockers=[],
        reasons=[],
        at_risk={"files": [], "count": 0, "complete": True},
        safe=False,
        safe_reason="",
        state=gc.UNKNOWN,
    )
    kept, blockers = item["kept"], item["blockers"]

    def keep(code: str, text: str) -> None:
        kept.append(text)
        blockers.append(code)

    if not os.path.isdir(path) or os.path.islink(path):
        item["state"] = gc.MISSING
        keep(gc.B_MISSING, "it is already gone")
        return item
    why = (
        (previews or {}).get(path)
        or usage.using(path, inherit=True)
        or procs.using(path)
    )
    if (
        why == BLIND_WHY
        or why.startswith(OTHERS_WHY.split("%s")[0])
        or (not why and fully_blind(procs))
    ):
        keep(gc.B_UNKNOWN, "can't see which programs are running on this system")
    elif why:
        item["in_use"] = why
        keep(gc.B_IN_USE, why)
    if nested_items:
        keep(
            gc.B_NESTED,
            "%s inside it go first (%s)"
            % (
                gc._plural(len(nested_items), "other leftover"),
                ", ".join(os.path.relpath(n, path) for n in list(nested_items)[:3]),
            ),
        )
    w = _walk(path)
    item["last_used"] = w["newest"]
    holds = False
    if not w["complete"]:
        keep(gc.B_UNKNOWN, "couldn't finish looking through it")
        holds = True
    if len(w["nested"]) > MAX_NESTED:
        keep(
            gc.B_UNKNOWN,
            "%d git checkouts inside it, too many to check" % len(w["nested"]),
        )
        holds = True
    else:
        sandbox = path if kind == KIND_PREVIEW else ""
        for repo in w["nested"]:
            for code, text in checkout_work(repo, sandbox=sandbox):
                keep(code, text)
                holds = True
                if code == gc.B_UNPUSHED:
                    item["unsaved_commits"] += 1
                elif code in (gc.B_UNCOMMITTED,):
                    item["tracked_changes"] += 1
                elif code == gc.B_UNTRACKED:
                    item["untracked_files"] += 1
                elif code == gc.B_STASH:
                    item["stashes"] += 1
    idle = PREVIEW_IDLE_S if kind == KIND_PREVIEW else after_days * gc.DAY
    if kind == KIND_GITNEXUS:
        idle = 0.0  # its checkout is gone: nothing can use it again
    recent = bool(w["newest"]) and now - w["newest"] < idle
    if recent:
        keep(gc.B_RECENT, "changed " + gc._ago(now - w["newest"]))
    item["safe"] = not kept
    if item["in_use"]:
        item["state"] = gc.IN_USE
    elif holds:
        item["state"] = gc.HOLDS_WORK
    elif recent:
        item["state"] = gc.RECENT
    else:
        item["state"] = gc.SAFE if not kept else gc.UNKNOWN
    if item["safe"]:
        item["safe_reason"] = SAFE_WORDS.get(kind, "nothing in it would be lost")
        item["reasons"] = [gc.R_CLEAN, gc.R_IDLE]
    elif not holds and item["state"] != gc.MISSING:
        item["reasons"] = [gc.R_CLEAN]
    return item


SAFE_WORDS = {
    KIND_SCRATCH: "an agent's temp folder: no checkout in it holds work, no process uses it",
    KIND_PREVIEW: "a preview sandbox nothing runs in",
    KIND_TMP_CLONE: "a throwaway clone: nothing uncommitted, every commit pushed",
    KIND_GITNEXUS: "a code index of a checkout that is gone",
}


def _name(rec: dict) -> str:
    p = rec["path"]
    kind = rec.get("kind")
    if kind == KIND_SCRATCH and rec.get("scratch") == "scratchpad":
        return "scratchpad " + os.path.basename(p)
    if kind == KIND_GITNEXUS:
        return "index of " + (rec.get("indexed") or os.path.dirname(p))
    return os.path.basename(p)


def classify_all(
    recs: Sequence[dict],
    usage: gc.Usage,
    procs: Procs,
    *,
    after_days: float = gc.DEFAULT_AFTER_DAYS,
    now: Optional[float] = None,
    other_paths: Iterable[str] = (),
) -> List[dict]:
    """Every ledger record classified. ``other_paths``: the report's other
    items (one inside a ledger folder keeps it)."""
    previews = live_previews(recs, procs)
    others = [gc.norm(p) for p in other_paths] + [r["path"] for r in recs]
    out = []
    for r in recs:
        inner = [o for o in others if gc.strictly_under(o, r["path"])]
        try:
            out.append(
                classify(
                    r,
                    usage,
                    procs,
                    after_days=after_days,
                    now=now,
                    previews=previews,
                    nested_items=inner,
                )
            )
        except Exception as exc:  # noqa: BLE001 — one item never stops a scan
            it = dict(r)
            it.update(
                id=gc.item_id(r["path"]),
                name=_name(r),
                ours=False,
                agent=True,
                in_use="",
                kept=["couldn't check: %s" % exc],
                blockers=[gc.B_UNKNOWN],
                reasons=[],
                safe=False,
                state=gc.UNKNOWN,
                size_bytes=None,
                free_bytes=None,
                last_used=0.0,
            )
            out.append(it)
    return out


def refresh_one(item: dict, usage: gc.Usage, after_days: float) -> dict:
    """``item`` classified again right before a removal (fresh processes,
    fresh walk). Raises LookupError when it is gone."""
    if not os.path.isdir(item["path"]):
        raise LookupError("its folder is gone")
    procs = Procs.scan()
    extra = {k: item[k] for k in ("scratch", "slug", "preview", "indexed") if k in item}
    rec = _rec(item["path"], item["kind"], **extra)
    siblings = [rec]
    if item["kind"] == KIND_PREVIEW:
        siblings = [rec] + [x for x in discover() if x.get("preview") == "run"]
    others = [r["path"] for r in gc.discover(usage)]
    fresh = classify_all(
        siblings, usage, procs, after_days=after_days, other_paths=others
    )[0]
    for k in ("size_bytes", "free_bytes", "session", "owner_how"):
        if fresh.get(k) in (None, "") and item.get(k) not in (None, ""):
            fresh[k] = item.get(k)
    return fresh


# --------------------------------------------------------------- removal


def remove(item: dict) -> str:
    """Delete one ledger-kind folder: only strictly under the ledger's
    roots (a GitNexus index: only a ``.gitnexus*`` folder whose checkout is
    gone), never a mount point or through a symlink. "" when it is gone,
    else why not."""
    path = gc.norm(item["path"])
    kind = item.get("kind")
    if kind not in LEDGER_KINDS:
        return "not a ledger item"
    raw = item["path"]
    if os.path.islink(raw):
        return "it is a symlink"
    if kind == KIND_GITNEXUS:
        if not os.path.basename(path).startswith(".gitnexus"):
            return "it is not a GitNexus index folder"
        if item.get("indexed") and os.path.exists(item["indexed"]):
            return "its checkout is there again"
    elif not any(gc.strictly_under(path, r) for r in removable_roots()):
        return "it is outside the folders the ledger cleans"
    if os.path.ismount(path):
        return "it is a mount point"
    from backend.web.core import removals

    # A working folder (a temp clone) is moved to the holding folder
    # there, never deleted: Put back brings it back, Move to Trash sends it to the Trash.
    return removals.remove(
        path, "Disk cleanup: an agent's leftover (%s)" % kind, kind=gc.HOLD_KIND.get()
    )


def prune_registry(gone: Iterable[str] = (), registry: Optional[str] = None) -> int:
    """Drop GitNexus registry entries whose checkout AND index are both gone
    and whose checkout was one the collector cleans (under the worktrees
    root, a clone root, a ``.claude/worktrees`` folder, the temp dir, or one
    of ``gone``). Nothing is lost: they point at nothing. Returns how many."""
    registry = roots().get("gitnexus_registry") if registry is None else registry
    if not registry or not os.path.isfile(registry):
        return 0
    try:
        with open(registry, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return 0
    if not isinstance(data, list):
        return 0
    gone_set = {gc.norm(g) for g in gone if g}
    cleanable = [gc.worktrees_root()] + list(roots().get("tmp") or [])
    keep, dropped = [], 0
    for e in data:
        src = str(e.get("path") or "") if isinstance(e, dict) else ""
        store = str(e.get("storagePath") or "") if isinstance(e, dict) else ""
        dead = (
            bool(src)
            and not os.path.exists(src)
            and not (store and os.path.exists(store))
        )
        ours = (
            gc.norm(src) in gone_set
            or gc.is_agent_worktree(src)
            or any(gc.strictly_under(src, r) for r in cleanable if r)
        )
        if dead and ours:
            dropped += 1
        else:
            keep.append(e)
    if not dropped:
        return 0
    try:
        from backend import fsutil

        mode = os.stat(registry).st_mode & 0o777  # GitNexus's file: its own mode
        fsutil.atomic_write_json(registry, keep, newline=False, mode=mode)
    except OSError:
        return 0
    return dropped


# ---------------------------------------------------------------- the file


def _path() -> str:
    return os.path.join(gc.config_dir(), LEDGER_FILE)


def load() -> dict:
    try:
        with open(_path(), encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and d.get("v") == 1:
            d.setdefault("entries", {})
            d.setdefault("sessions", {})
            d.setdefault("log", [])
            return d
    except (OSError, ValueError):
        pass
    return {
        "v": 1,
        "started": 0.0,
        "last_snapshot": 0.0,
        "entries": {},
        "sessions": {},
        "log": [],
        "repos": [],
    }


def save(d: dict) -> None:
    p = _path()
    try:
        from backend import fsutil

        fsutil.atomic_write_json(
            p, d, indent=None, newline=False, separators=(",", ":")
        )
    except OSError:
        pass


# ------------------------------------------------------------ attribution


def claude_slug(path: str) -> str:
    """Claude Code's name for a working directory's temp folder: every
    character but letters and digits becomes ``-``."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def _port_titles() -> Dict[str, str]:
    try:
        from backend.web.core import ports as _ports

        return {str(v): k for k, v in _ports._load().items()}
    except Exception:  # noqa: BLE001
        return {}


def _folder_owner(path: str, folders: Dict[str, str]) -> str:
    """The session whose folder ``path`` lies strictly inside (the deepest)."""
    best, best_len = "", -1
    for title, folder in folders.items():
        if folder and gc.strictly_under(path, folder) and len(folder) > best_len:
            best, best_len = title, len(folder)
    return best


def attribute(
    item: dict,
    usage: gc.Usage,
    procs: Procs,
    ledger: dict,
    port_titles: Optional[Dict[str, str]] = None,
) -> tuple:
    """``(session, how)`` for one item ("" when no rule says). See the
    module docstring for the order."""
    path = item["path"]
    entry = (ledger.get("entries") or {}).get(path) or {}
    if entry.get("session"):
        return entry["session"], entry.get("how") or "ledger"
    if item.get("session"):
        return item["session"], "session"
    folders = {t: gc.norm(f) for t, f in (usage.folders or {}).items() if f}
    for info_path, info in usage.branch_info.items():
        if info.get("title"):
            folders.setdefault(info["title"], info_path)
    owner = _folder_owner(path, folders)
    if owner:
        return owner, "inside"
    if item.get("kind") == KIND_SCRATCH and item.get("slug"):
        for title, folder in folders.items():
            if claude_slug(folder) == item["slug"]:
                return title, "slug"
    ports = _port_titles() if port_titles is None else port_titles
    for h in procs.holders(path):
        owner = _folder_owner(h.get("cwd") or "", folders) or (
            next(
                (t for t, f in folders.items() if f == gc.norm(h.get("cwd") or "")), ""
            )
        )
        if not owner:
            owner = ports.get(
                str((h.get("env") or {}).get("MINDFLOCK_PORT_BASE") or ""), ""
            )
        if owner:
            return owner, "process"
    first = float(entry.get("first_seen") or 0.0)
    if first and first > float(ledger.get("started") or 0.0):
        prev = float(entry.get("seen_after") or 0.0)
        live = [
            t
            for t, s in (ledger.get("sessions") or {}).items()
            if float(s.get("first") or 0) <= first
            and (not s.get("ended") or float(s["ended"]) >= prev)
        ]
        if len(live) == 1:
            return live[0], "window"
    return "", ""


def category(item: dict) -> str:
    kind = item.get("kind")
    if kind in LEDGER_KINDS:
        return kind
    if kind == gc.KIND_WORKTREE:
        if item.get("ours"):
            return CAT_WORKTREE
        return CAT_AGENT_WORKTREE if item.get("agent") else CAT_OTHER
    if kind == gc.KIND_CLONE:
        return CAT_CLONE
    return CAT_ORPHAN


def note_sessions(
    ledger: dict,
    live: Iterable[str],
    now: float,
    folders: Optional[Dict[str, str]] = None,
) -> None:
    """The sessions alive now: windows opened, and closed for those gone."""
    live = set(live)
    ss = ledger.setdefault("sessions", {})
    for t in live:
        s = ss.setdefault(t, {"first": now, "last": now, "ended": None})
        s["last"] = now
        s["ended"] = None
        if folders and folders.get(t):
            s["folder"] = folders[t]
    for t, s in ss.items():
        if t not in live and not s.get("ended"):
            s["ended"] = float(s.get("last") or now)
    # Forget long-ended sessions.
    for t in [
        t
        for t, s in ss.items()
        if s.get("ended") and now - float(s["ended"]) > FORGET_AFTER_S
    ]:
        del ss[t]


def observe_paths(ledger: dict, paths: Dict[str, str], now: float) -> None:
    """First/last seen for every path now present (``path → kind``); gone
    ones get ``gone_at``. The very first snapshot marks what was already
    there (never tied to a session by the window rule)."""
    if not ledger.get("started"):
        ledger["started"] = now
    prev = float(ledger.get("last_snapshot") or 0.0)
    ents = ledger.setdefault("entries", {})
    for p, kind in paths.items():
        e = ents.get(p)
        if e is None or e.get("gone_at"):
            e = ents[p] = {
                "kind": kind,
                "first_seen": now,
                "seen_after": prev,
                "session": "",
                "how": "",
            }
        e["last_seen"] = now
        e["kind"] = kind
    for p, e in list(ents.items()):
        if p not in paths and not e.get("gone_at"):
            e["gone_at"] = now
        if e.get("gone_at") and now - float(e["gone_at"]) > FORGET_AFTER_S:
            del ents[p]
    ledger["last_snapshot"] = now


def update(
    items: Sequence[dict],
    usage: gc.Usage,
    procs: Procs,
    *,
    now: Optional[float] = None,
    port_titles: Optional[Dict[str, str]] = None,
) -> dict:
    """The scan's ledger step: note the live sessions and every item's path,
    tie each item to a session (``item["session"]``, ``item["owner_how"]``,
    ``item["category"]``), remember its size and verdict. Returns the
    ledger."""
    now = time.time() if now is None else now
    with _lock:
        led = load()
        note_sessions(led, usage.live_titles, now, usage.folders)
        observe_paths(led, {i["path"]: i.get("kind") or "" for i in items}, now)
        led["repos"] = sorted(usage.repos)
        led["clone_roots"] = list(usage.clone_roots)
        ents = led["entries"]
        for it in items:
            it["category"] = category(it)
            who, how = attribute(it, usage, procs, led, port_titles)
            if who and not it.get("session"):
                it["session"] = who
            it["owner_how"] = how
            e = ents.get(it["path"])
            if e is not None:
                if who and not e.get("session"):
                    e["session"], e["how"] = who, how
                e.update(
                    category=it["category"],
                    bytes=(
                        it.get("free_bytes")
                        if it.get("free_bytes") is not None
                        else it.get("size_bytes")
                    ),
                    state=it.get("state") or "",
                    safe=bool(it.get("safe")),
                )
        save(led)
        return led


def agent_made() -> Set[str]:
    """Worktree paths the ledger tied to a session by its own history (the
    window rule or a process): an agent's, not the person's."""
    led = load()
    return {
        p
        for p, e in (led.get("entries") or {}).items()
        if e.get("session")
        and e.get("how") in ("window", "process", "inside")
        and e.get("kind") == gc.KIND_WORKTREE
        and not e.get("gone_at")
    }


def rename_session(old: str, new: str) -> bool:
    """A renamed session keeps its leftovers: its live window and every
    entry tied to it move to ``new`` (``core.rename_stores``). The removal
    log keeps the name each row was removed under, like Recently closed.
    True when anything changed."""
    if not old or not new or old == new:
        return False
    with _lock:
        led = load()
        changed = False
        ss = led.get("sessions") or {}
        if old in ss:
            moved = ss.pop(old)
            if new not in ss:
                ss[new] = moved
            changed = True
        for e in (led.get("entries") or {}).values():
            if e.get("session") == old:
                e["session"] = new
                changed = True
        if changed:
            save(led)
        return changed


def log_removed(removed: Sequence[dict], by: str, now: Optional[float] = None) -> None:
    """Append removals to the ledger's log: what went, whose, how much came
    back, by the pass (``auto``) or a person (``person``)."""
    if not removed:
        return
    now = time.time() if now is None else now
    with _lock:
        led = load()
        ents = led.setdefault("entries", {})
        log = led.setdefault("log", [])
        for r in removed:
            p = gc.norm(r.get("path") or "")
            e = ents.get(p) or {}
            log.append(
                {
                    "at": now,
                    "path": p,
                    "kind": r.get("kind") or e.get("kind") or "",
                    "category": r.get("category") or e.get("category") or "",
                    "session": r.get("session") or e.get("session") or "",
                    "bytes": (
                        r.get("freed_bytes")
                        if r.get("freed_bytes") is not None
                        else e.get("bytes")
                    ),
                    "by": by,
                }
            )
            if e:
                e["gone_at"] = now
                e["removed"] = True
        del log[:-MAX_LOG]
        save(led)


def recent_log(limit: int = 50) -> List[dict]:
    log = list(load().get("log") or [])
    return list(reversed(log[-limit:]))


def freed_total() -> int:
    return int(sum(int(e.get("bytes") or 0) for e in load().get("log") or []))


# --------------------------------------------------------- what's inside


def find_inside(items: Sequence[dict], depth: int = 3) -> List[dict]:
    """``node_modules``, ``.pytest_cache`` and ``.gitnexus`` folders inside
    the report's items (at most ``depth`` levels down; never inside one of
    them, ``.git`` or a virtualenv), each ``{"path", "kind", "parent",
    "session"}``. A symlinked ``node_modules`` is not a copy and is skipped."""
    out: List[dict] = []
    skip = {".git", ".venv", "venv", "__pycache__"} | set(INSIDE_NAMES)
    for it in items:
        top = it.get("path") or ""
        if it.get("state") == gc.MISSING or not os.path.isdir(top):
            continue
        nested = {gc.norm(n) for n in it.get("nested") or ()}

        def walk(d: str, level: int) -> None:
            try:
                entries = list(os.scandir(d))
            except OSError:
                return
            for e in entries:
                try:
                    if not e.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                if e.name in INSIDE_NAMES:
                    out.append(
                        {
                            "path": gc.norm(e.path),
                            "kind": INSIDE_NAMES[e.name],
                            "parent": top,
                            "session": it.get("session") or "",
                        }
                    )
                    continue
                if e.name in skip or gc.norm(e.path) in nested or level >= depth:
                    continue
                walk(e.path, level + 1)

        walk(top, 1)
    return out


def inside_cache() -> gc.SizeCache:
    p = os.path.join(gc.state_dir(), INSIDE_SIZES_FILE)
    with _lock:
        c = gc._caches.get(p)
        if c is None:
            c = gc._caches[p] = gc.SizeCache(p)
        return c


def measure_inside(
    found: List[dict], *, now: Optional[float] = None, walk: bool = True
) -> None:
    """Sizes for :func:`find_inside`'s folders (their own cache, never the
    report's)."""
    if not found:
        return
    gc.measure_sizes(
        found, now=now, walk=walk, keep_only_these=True, cache=inside_cache()
    )


# -------------------------------------------------------------- breakdown


def _union(
    paths: List[str], items_by_path: Dict[str, dict], cache: gc.SizeCache
) -> Optional[int]:
    xs = [p for p in paths if os.path.isdir(p)]
    if not xs:
        return 0
    if any(items_by_path[p].get("size_bytes") is None for p in xs):
        return None
    return cache.union_bytes(xs)


def breakdown(
    items: Sequence[dict],
    inside: Sequence[dict] = (),
    cache: Optional[gc.SizeCache] = None,
) -> dict:
    """The Cleanup screen's ledger view: disk by kind and by session (every
    file once, however many items hard-link it; None while one is
    unmeasured), what the next pass removes and what needs a person."""
    cache = cache or gc.size_cache()
    by_path = {i["path"]: i for i in items}

    def group(key: Callable[[dict], str]) -> List[dict]:
        buckets: Dict[str, List[dict]] = {}
        for i in items:
            buckets.setdefault(key(i), []).append(i)
        rows = []
        for k, xs in buckets.items():
            safe = [x for x in xs if x.get("safe")]
            person = [x for x in xs if x.get("state") in (gc.HOLDS_WORK, gc.UNCHECKED)]
            rows.append(
                {
                    "key": k,
                    "count": len(xs),
                    "bytes": _union([x["path"] for x in xs], by_path, cache),
                    "safe_count": len(safe),
                    "safe_bytes": _freed(safe),
                    "person_count": len(person),
                    "in_use_count": sum(1 for x in xs if x.get("state") == gc.IN_USE),
                }
            )
        rows.sort(key=lambda r: (-(r["bytes"] or 0), r["key"]))
        return rows

    kinds = group(lambda i: i.get("category") or category(i))
    sessions = group(lambda i: i.get("session") or "")
    inside_rows: List[dict] = []
    ic = inside_cache()
    by_kind: Dict[str, List[dict]] = {}
    for f in inside:
        by_kind.setdefault(f["kind"], []).append(f)
    for k, xs in sorted(by_kind.items()):
        measured = [x for x in xs if x.get("size_bytes") is not None]
        inside_rows.append(
            {
                "key": k,
                "count": len(xs),
                "bytes": (
                    ic.union_bytes([x["path"] for x in xs])
                    if len(measured) == len(xs)
                    else None
                ),
            }
        )
    safe = [i for i in items if i.get("safe")]
    person = [i for i in items if i.get("state") in (gc.HOLDS_WORK, gc.UNCHECKED)]
    return {
        "by_kind": kinds,
        "by_session": sessions,
        "inside": inside_rows,
        "next_pass": {
            "count": len(safe),
            "bytes": _freed(safe),
        },
        "needs_person": {"count": len(person), "bytes": _freed(person)},
    }


def _freed(xs: Sequence[dict]) -> Optional[int]:
    n = 0
    for x in xs:
        v = x.get("free_bytes")
        if v is None:
            v = x.get("size_bytes")
        if v is None:
            if gc._sizable(x):
                return None
            v = 0
        n += int(v)
    return n


# ------------------------------------------------------------- snapshots


def snapshot(srv=None, *, now: Optional[float] = None) -> None:
    """A light snapshot for the window rule (no classification): every
    path a scan would list, and the sessions alive now. Coalesced to one per
    :data:`SNAPSHOT_MIN_GAP_S`. Never raises."""
    now = time.time() if now is None else now
    if not _snap_lock.acquire(blocking=False):
        return
    try:
        if now - _last_snapshot[0] < SNAPSHOT_MIN_GAP_S:
            return
        _last_snapshot[0] = now
        with _lock:
            led = load()
        live: Set[str] = set()
        folders: Dict[str, str] = {}
        engine = getattr(srv, "ENGINE", None)
        for title, inst in list(getattr(engine, "instances", {}).items()):
            live.add(title)
            try:
                folders[title] = gc.norm(inst.GetWorktreePath() or "")
            except Exception:  # noqa: BLE001
                pass
        u = gc.Usage(
            repos=led.get("repos") or [], clone_roots=led.get("clone_roots") or []
        )
        paths = {r["path"]: r["kind"] for r in gc.discover(u)}
        paths.update({r["path"]: r["kind"] for r in discover()})
        with _lock:
            led = load()
            note_sessions(led, live, now, folders)
            observe_paths(led, paths, now)
            save(led)
    except Exception:  # noqa: BLE001 — a snapshot never breaks an event
        pass
    finally:
        _snap_lock.release()


_unsub: List[Callable[[], None]] = []


def subscribe(srv) -> None:
    """Snapshot shortly after a session starts or ends (off the emitting
    thread). Idempotent."""
    if _unsub:
        return
    try:
        from backend.web.core import events as _events
    except Exception:  # noqa: BLE001
        return

    def on_event(env: dict) -> None:
        if env.get("event") not in ("session.created", "session.deleted"):
            return
        t = threading.Timer(5.0, snapshot, args=(srv,))
        t.daemon = True
        t.start()

    _unsub.append(_events.BUS.subscribe(on_event))
