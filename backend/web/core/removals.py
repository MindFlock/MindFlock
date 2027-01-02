"""The one door of every removal and every kill of the leftover cleanup.

Each function takes the reason, does one thing, and writes one line to
``<home>/logs/removals.log`` (what, where, why, and how it went): the
answer to "what did MindFlock remove, and why" is one file.

* :func:`remove` — a file, an empty folder (``empty_only``: ``rmdir``, which
  refuses one with anything in it), or a folder and everything in it,
  fd-relative all the way down (a link is removed as a link and never
  followed, another filesystem is never entered);
* :func:`git` — a git command that removes something (``worktree remove``,
  ``update-ref -d``, ``branch -D``, ``reset --hard``, ``clean``);
* :func:`forget` — git's registration of ONE worktree the caller has just
  removed itself, by its name: never one whose folder is merely missing
  (an unplugged drive), never a locked one, never a repository-wide prune;
* :func:`end` — a signal to one process;
* :func:`away` — a worktree (or an empty folder) that nobody asked to
  remove: only with the :class:`Pass` ``finished_tidy.may_go`` gave for it;
* :func:`move` — one ``os.rename`` on the same volume: how a folder goes into
  MindFlock's holding folder and comes back (``core/holding.py``).

1.0's rule (the owner, after judge 8): no press and no pass deletes the
person's bytes in place. A folder that "goes" is MOVED whole into the
holding folder by one rename (:func:`away` does that for a worktree, and so
does every press: Remove, Put it away, Clear, Delete); nothing is copied and
then deleted. MindFlock never deletes a person's folder at all: the holding
folder's Move to Trash, pressed by its owner (``holding.empty``), moves it
whole into the system's Trash (``os_trash``); it leaves the disk when the
person empties the Trash.

:func:`remove` is that rule's door for every caller (judge 10): whatever it
is given — a worktree, a clone, a plain folder, a file — is MOVED into the
holding folder (``holding.put``, ``kind``: why, as the list says it), and
when it can't be moved it stays and the answer says why. Nothing in the
holding folder is ever deleted (judge 12: its Move to Trash moves a folder
into the system's Trash, ``os_trash``). It deletes in place only a path
the same call made and proves untouched (``proof``: a :class:`Made` from :func:`mkdtemp`, from
:func:`made` taken right after the caller's own last write, or from
:func:`pristine_checkout`). :func:`drop_state` deletes one of MindFlock's
own state FILES, by where it lies, never a folder. :func:`git` refuses
``worktree remove`` unless the call says ``pressed_by_person=True``.
``tests/unit/test_one_delete.py`` scans the whole backend for any other
delete (``rmtree``, ``unlink``, ``rmdir``, ``git clean``, ``worktree
remove``, ``branch -D``) and fails on one its short list doesn't name.
``tests/unit/test_removals.py`` and ``tests/unit/test_holding.py`` check
that the cleanup's modules hold no other removal or kill, that only
``may_go`` grants a pass, and which functions may say
``pressed_by_person=True`` or ``scratch=True``.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import time
from typing import Callable, List, Optional, Tuple
from backend import gitutil as _gitutil

#: The log is cut to its newer half past this size.
LOG_MAX = 512 * 1024


def _log(what: str, target: str, why: str, result: str) -> None:
    try:
        from backend.config import config

        d = os.path.join(config.GetConfigDir(), "logs")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "removals.log")
        line = "%s %s %s: %s -> %s\n" % (
            time.strftime("%Y-%m-%dT%H:%M:%S"),
            what,
            target.replace("\n", "\\n"),
            why.replace("\n", " "),
            result.replace("\n", " ") or "done",
        )
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
            big = f.tell() > LOG_MAX
        if big:
            with open(path, "rb") as f:
                f.seek(-LOG_MAX // 2, os.SEEK_END)
                tail = f.read()
            with open(path, "wb") as f:
                f.write(tail[tail.find(b"\n") + 1 :])
    except Exception:  # noqa: BLE001 — the log never stops a removal
        pass


#: What :func:`git` and :func:`remove` answer to a worktree removal no
#: pass and no press asked for.
NO_PASS = (
    "a worktree goes by itself only with finished_tidy.may_go's pass (removals.away)"
)


def is_link(path: str) -> bool:
    """``path`` is a link: a symlink, or on Windows a junction, which
    ``os.path.islink`` says is not one. A walk that entered a junction would
    count, and read, the folder it points to (a whole other drive's folder
    in a held folder's size)."""
    if os.path.islink(path):
        return True
    isj = getattr(os.path, "isjunction", None)
    return bool(isj and isj(path))


def entry_is_link(e: "os.DirEntry") -> bool:
    """:func:`is_link` of a directory entry, without another stat."""
    try:
        if e.is_symlink():
            return True
        isj = getattr(e, "is_junction", None)
        return bool(isj and isj())
    except OSError:
        return True  # unreadable: never entered


#: Why a rename failed on Windows, in words (its ``winerror``): what the
#: system says ("Access is denied") reads as a permission fault, when it
#: is most often a program that has the folder, or a file in it, open;
#: Windows moves no folder while one does.
K_WIN_IN_USE = (
    "a program has it or a file in it open, and Windows moves no folder while one does"
)
K_WIN_DENIED = (
    "Windows said access is denied, which most often means a program has it or "
    "a file in it open (an editor, a terminal whose folder it is)"
)
K_WIN_LONG = "a path in it is longer than Windows allows (260 characters)"
K_WIN_ALL = (K_WIN_IN_USE, K_WIN_DENIED, K_WIN_LONG)
#: ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION; ERROR_ACCESS_DENIED;
#: ERROR_FILENAME_EXCED_RANGE.
WIN_IN_USE, WIN_DENIED, WIN_LONG, WIN_NO_PATH = (32, 33), 5, 206, 3


def rename_words(exc: OSError, *paths: str) -> str:
    """Why a rename failed, as a person reads it: Windows' own errors in
    true words (:data:`K_WIN_IN_USE`, :data:`K_WIN_DENIED`,
    :data:`K_WIN_LONG`), any other as the system says it."""
    w = getattr(exc, "winerror", None)
    if w in WIN_IN_USE:
        return K_WIN_IN_USE
    if w == WIN_DENIED:
        return K_WIN_DENIED
    if w == WIN_LONG or (w == WIN_NO_PATH and any(len(p) >= 260 for p in paths)):
        return K_WIN_LONG
    return exc.strerror or str(exc)


def move(src: str, dst: str, why: str) -> str:
    """Move ``src`` to ``dst`` by ONE ``os.rename`` → "" when it moved, else
    why not (nothing changed then; :func:`rename_words`). ``dst`` must not
    exist; a rename that would cross a volume fails (EXDEV) and nothing is
    copied instead."""
    if os.path.lexists(dst):
        err = "%s is there already" % dst
    else:
        try:
            os.rename(src, dst)
            err = ""
        except OSError as exc:
            err = rename_words(exc, src, dst)
    _log("move to " + dst, src, why, err)
    return err


#: What :func:`remove` answers to a folder in the holding folder that the
#: owner's Empty didn't ask for.
ONLY_EMPTY = (
    "nothing in the holding folder is deleted: Move to Trash moves it into "
    "the system's Trash"
)


def _in_holding(path: str) -> bool:
    try:
        from backend.web.core import holding

        return holding.inside(path)
    except Exception:  # noqa: BLE001 — unsure: it is
        return True


_MADE = object()


def _shape(path: str):
    """What ``path`` is now, entry by entry (never following a link): to
    tell that nobody touched it since."""
    st = os.lstat(path)
    top = (st.st_mode, st.st_ino, st.st_size, st.st_mtime_ns)
    if not stat.S_ISDIR(st.st_mode):
        return (top,)
    out = [top]
    for d, dirs, files in os.walk(path, followlinks=False):
        for n in sorted(dirs + files):
            full = os.path.join(d, n)
            try:
                e = os.lstat(full)
            except OSError:
                continue
            out.append(
                (
                    os.path.relpath(full, path),
                    e.st_mode,
                    e.st_ino,
                    e.st_size,
                    e.st_mtime_ns,
                )
            )
        dirs[:] = [x for x in dirs if not is_link(os.path.join(d, x))]
    return tuple(out)


class Made:
    """Proof that the caller made ``path`` in this very call and nobody has
    touched it since: the only key besides the owner's Empty that lets
    :func:`remove` delete in place. Made only by :func:`mkdtemp` (a private
    folder: mode 0700, a name nobody else knows, so what is in it is the
    caller's own), :func:`made` (taken right after the caller's own last
    write: any change since and it moves instead) and
    :func:`pristine_checkout`."""

    def __init__(self, path: str, key: object, private: bool = False) -> None:
        if key is not _MADE:
            raise TypeError("only removals.mkdtemp/made/pristine_checkout make a proof")
        st = os.lstat(path)
        self.path = os.path.abspath(path)
        self.dev, self.ino = st.st_dev, st.st_ino
        self.private = private
        self.shape = None if private else _shape(path)

    def holds(self, path: str) -> bool:
        """``path`` is the very thing made, unchanged (a private folder:
        the same folder, whatever the caller put in it)."""
        try:
            st = os.lstat(path)
            if os.path.abspath(path) != self.path or (st.st_dev, st.st_ino) != (
                self.dev,
                self.ino,
            ):
                return False
            if self.private:
                return (
                    stat.S_ISDIR(st.st_mode) and stat.S_IMODE(st.st_mode) & 0o077 == 0
                )
            return _shape(path) == self.shape
        except OSError:
            return False


def mkdtemp(prefix: str = "mindflock-", dir: Optional[str] = None) -> Tuple[str, Made]:
    """A new private folder (``tempfile.mkdtemp``: mode 0700, a random name)
    → ``(path, proof)``: :func:`remove` with that proof deletes it in place,
    with whatever the caller put in it."""
    import tempfile

    path = tempfile.mkdtemp(prefix=prefix, dir=dir)
    return path, Made(path, _MADE, private=True)


def made(path: str) -> Made:
    """Proof of a file or folder the caller has just made and written,
    taken right after its last write: anything that changes it after this
    makes :func:`remove` move it instead."""
    return Made(path, _MADE)


def pristine_checkout(path: str, repo: str) -> Optional[Made]:
    """A proof for the checkout of ``repo`` at ``path`` that the caller's
    own ``worktree add`` has just made, only while git sees nothing changed,
    untracked, ignored or hidden (skip-worktree, assume-unchanged) in it and
    nothing nested: what git itself wrote → its :class:`Made`, else None."""
    if not os.path.isfile(os.path.join(path, ".git")):
        return None
    # Its shape first, then git's checks, then the shape again (judge 11):
    # a file written while git looked makes the proof fail, so it moves.
    try:
        proof = Made(path, _MADE)
    except OSError:
        return None

    def run(cwd, *args):
        return subprocess.run(
            _gitutil.pin_argv(["git", "-C", cwd, *args]),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            stdin=subprocess.DEVNULL,
        )

    try:
        mine = run(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
        theirs = run(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if (
            mine.returncode
            or theirs.returncode
            or os.path.realpath(mine.stdout.strip())
            != os.path.realpath(theirs.stdout.strip())
        ):
            return None
        st = run(path, "status", "--porcelain", "--ignored", "--untracked-files=all")
        hidden = run(path, "ls-files", "-v")
    except (OSError, subprocess.SubprocessError):
        return None
    if st.returncode or st.stdout.strip() or hidden.returncode:
        return None
    if any(ln[:1] == "S" or ln[:1].islower() for ln in hidden.stdout.splitlines()):
        return None
    for d, dirs, files in os.walk(path):
        if d != path and (".git" in dirs or ".git" in files):
            return None
        dirs[:] = [x for x in dirs if x != ".git" and not is_link(os.path.join(d, x))]
    return proof if proof.holds(path) else None


def _state_dirs() -> List[str]:
    """The folders that hold only MindFlock's own state files."""
    out = []
    try:
        from backend.web.core import holding

        out.append(holding.root())
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.providers import activity_markers
        from backend.web.core import marker_sweep

        out.append(activity_markers.marker_dir())
        # The per-session folders the marker sweep also bounds.
        out += [d for d, _s in marker_sweep.named_dirs()]
    except Exception:  # noqa: BLE001
        pass
    return [os.path.realpath(d) for d in out if d]


def drop_state(path: str, why: str) -> str:
    """Delete one of MindFlock's OWN state files in place → "" or why not:
    a plain file (never a folder, a link is removed as a link) lying
    directly in the holding folder (a note), in a record folder of it (the
    record itself, never the held folder's content), or in the activity
    markers' folder. Anything else is refused: use :func:`remove`."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return ""
    except OSError as exc:
        return str(exc)
    if stat.S_ISDIR(st.st_mode):
        err = "a folder is not a state file"
    else:
        parent = os.path.realpath(os.path.dirname(os.path.abspath(path)))
        name = os.path.basename(path)
        ok = False
        dirs = _state_dirs()
        if dirs:
            hroot = dirs[0]
            ok = parent == hroot or (
                os.path.dirname(parent) == hroot
                and (name.endswith(".json") or name.endswith(".tmp"))
                and not name.startswith(".emptying-")
            )
        ok = ok or any(parent == d or parent.startswith(d + os.sep) for d in dirs[1:])
        err = "" if ok else "not one of MindFlock's own state files"
        if ok:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                err = exc.strerror or str(exc)
    _log("drop state file", path, why, err)
    return err


def remove(
    path: str,
    why: str,
    *,
    empty_only: bool = False,
    aside: str = "",
    pressed_by_person: bool = False,
    proof: Optional[Made] = None,
    kind: str = "removed",
) -> str:
    """Take ``path`` out of its place → "" when it is (or was never there),
    else why it stays. It is MOVED whole into the holding folder (a worktree,
    a clone, a plain folder, a file; ``kind``: why, as the list says it);
    with ``aside`` it is moved there instead (a place that must not exist
    yet); ``empty_only``: ``rmdir``, which refuses a folder with anything
    in it. Deleted in place only with ``proof`` that this call made it and
    nobody touched it since (:class:`Made`), never in the holding folder.
    ``pressed_by_person`` is read by :func:`git` only."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return ""
    except OSError as exc:
        err = str(exc)
    else:
        held = _in_holding(path)
        own = proof is not None and not held and proof.holds(path)
        if held and not (empty_only or aside):
            err = ONLY_EMPTY
        elif not (held or aside or empty_only or own):
            from backend.web.core import holding

            _rec, err = holding.put(path, why, kind=kind)
            _log("move to the holding folder", path, why, err)
            return err
        elif aside:
            if os.path.lexists(aside):
                err = "%s is there already" % aside
            else:
                try:
                    os.rename(path, aside)  # one rename: never copy-then-delete
                    err = ""
                except OSError as exc:
                    err = exc.strerror or str(exc)
        elif empty_only:
            try:
                os.rmdir(path)
                err = ""
            except OSError as exc:
                err = exc.strerror or str(exc)
        elif stat.S_ISDIR(st.st_mode):
            err = _tree(path, st)
        else:
            try:
                os.unlink(path)
                err = ""
            except OSError as exc:
                err = exc.strerror or str(exc)
    what = "move aside to " + aside if aside else "rmdir" if empty_only else "remove"
    _log(what, path, why, err)
    return err


def _tree(path: str, st: os.stat_result) -> str:
    dev = st.st_dev
    left: List[str] = []

    def retry(fn, dfd: int) -> None:
        try:
            fn()
        except PermissionError:
            os.fchmod(dfd, (os.fstat(dfd).st_mode & 0o7777) | 0o700)
            fn()

    def open_dir(name: str, dfd: Optional[int], want) -> int:
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd)
        fst = os.fstat(fd)
        if (fst.st_dev, fst.st_ino) != (want.st_dev, want.st_ino):
            os.close(fd)
            raise OSError("it changed while being deleted")
        return fd

    def clear(dfd: int, rel: str) -> None:
        with os.scandir(dfd) as it:
            names = [e.name for e in it]
        for name in names:
            r = os.path.join(rel, name)
            try:
                est = os.stat(name, dir_fd=dfd, follow_symlinks=False)
                if stat.S_ISDIR(est.st_mode):
                    if est.st_dev != dev:
                        left.append("%s (another filesystem)" % r)
                        continue
                    try:
                        fd = open_dir(name, dfd, est)
                    except PermissionError:
                        os.chmod(name, 0o700, dir_fd=dfd, follow_symlinks=False)
                        fd = open_dir(name, dfd, est)
                    try:
                        clear(fd, r)
                    finally:
                        os.close(fd)
                    retry(lambda: os.rmdir(name, dir_fd=dfd), dfd)
                else:
                    retry(lambda: os.unlink(name, dir_fd=dfd), dfd)
            except FileNotFoundError:
                continue
            except (OSError, NotImplementedError) as exc:
                left.append("%s (%s)" % (r, getattr(exc, "strerror", None) or exc))
            except RecursionError:
                left.append("%s (nested too deep)" % r)

    try:
        pfd = os.open(os.path.dirname(path) or ".", os.O_RDONLY | os.O_DIRECTORY)
    except OSError as exc:
        return "couldn't open the folder it is in (%s)" % exc
    try:
        base = os.path.basename(path)
        try:
            fd = open_dir(base, pfd, st)
        except OSError as exc:
            return "couldn't open it (%s)" % exc
        try:
            clear(fd, "")
        finally:
            os.close(fd)
        if not left:
            try:
                os.rmdir(base, dir_fd=pfd)
            except OSError as exc:
                left.append("%s (%s)" % (base, exc.strerror or exc))
    finally:
        os.close(pfd)
    if not left:
        return ""
    return "%d thing%s could not be deleted: %s" % (
        len(left),
        "" if len(left) == 1 else "s",
        ", ".join(left[:3]) + ("…" if len(left) > 3 else ""),
    )


def git(
    repo: str,
    args: List[str],
    why: str,
    timeout: float = 600,
    *,
    pressed_by_person: bool = False,
) -> subprocess.CompletedProcess:
    """Run ``git -C repo <args>`` (a command that removes something) → its
    result; returncode 1 when git couldn't be run. ``worktree remove`` only
    on the person's press (module docstring)."""
    if list(args[:2]) == ["worktree", "remove"] and not pressed_by_person:
        _log("git " + " ".join(args), repo, why, "refused: " + NO_PASS)
        return subprocess.CompletedProcess(args, 1, "", NO_PASS)
    return _git(repo, args, why, timeout)


def _git(
    repo: str, args: List[str], why: str, timeout: float
) -> subprocess.CompletedProcess:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(["git", "-C", repo, *args]),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env=_gitutil.safe_env(
                {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
            ),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        cp = subprocess.CompletedProcess(args, 1, "", str(exc))
    err = "" if cp.returncode == 0 else (cp.stderr or cp.stdout or "failed").strip()
    _log("git " + " ".join(args), repo, why, err)
    return cp


def forget(repo: str, path: str, why: str, stand_in: bool = False) -> bool:
    """Make git forget the worktree ``path`` that the caller has just
    removed → whether it did. Nothing when the folder is there, or git
    lists it locked.

    ``stand_in``: the folder at ``path`` is something else now (it has no
    ``.git``; git itself refuses ``worktree remove`` then): only git's own
    admin folder for that entry goes — never the folder standing there."""
    if stand_in:
        return _forget_stand_in(repo, path, why)
    if not repo or not path or os.path.lexists(path) or not os.path.isdir(repo):
        return False
    try:
        out = subprocess.run(
            ["git", "-C", repo, "worktree", "list", "--porcelain"],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            stdin=subprocess.DEVNULL,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    want = os.path.realpath(path)
    for block in out.split("\n\n"):
        lines = block.splitlines()
        if not lines or not lines[0].startswith("worktree "):
            continue
        p = lines[0][len("worktree ") :]
        if os.path.realpath(p) == want:
            if any(ln == "locked" or ln.startswith("locked ") for ln in lines):
                return False
            # Its folder is gone already (checked above): only git's note goes.
            return (
                _git(repo, ["worktree", "remove", "--force", p], why, 60).returncode
                == 0
            )
    return False


def _forget_stand_in(repo: str, path: str, why: str) -> bool:
    """:func:`forget` for a folder at ``path`` that isn't the worktree git
    lists there (no ``.git`` in it): git's admin folder for it goes, found
    by its ``gitdir`` file naming ``<path>/.git``; not when locked."""
    if not repo or not path or not os.path.isdir(repo):
        return False
    if not os.path.isdir(path) or os.path.lexists(os.path.join(path, ".git")):
        return False
    try:
        common = subprocess.run(
            [
                "git",
                "-C",
                repo,
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=60,
            stdin=subprocess.DEVNULL,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    admin_root = os.path.join(common, "worktrees") if common else ""
    if not admin_root or not os.path.isdir(admin_root):
        return False
    want = os.path.join(os.path.realpath(path), ".git")
    for name in sorted(os.listdir(admin_root)):
        admin = os.path.join(admin_root, name)
        try:
            with open(os.path.join(admin, "gitdir"), encoding="utf-8") as f:
                gd = f.read().strip()
        except OSError:
            continue
        if (
            not gd
            or os.path.join(os.path.realpath(os.path.dirname(gd)), ".git") != want
        ):
            continue
        if os.path.lexists(os.path.join(admin, "locked")) or os.path.islink(admin):
            return False
        err = ""
        try:
            shutil.rmtree(admin)
        except OSError as exc:
            err = exc.strerror or str(exc)
        _log("forget worktree note", admin, why, err)
        return not err
    return False


def end(pid: int, sig: int, why: str) -> bool:
    """Send ``sig`` to ``pid`` → whether it was sent."""
    try:
        os.kill(pid, sig)
        err = ""
    except OSError as exc:
        err = exc.strerror or str(exc)
    _log("signal %d" % sig, "pid %d" % pid, why, err)
    return not err


_KEY = object()


class Pass(str):
    """``finished_tidy.may_go``'s "" (it may go) for one folder: the only key
    :func:`away` takes. It is "" and falsy, so ``why = may_go(p); if why:``
    reads as a reason; only :func:`grant` makes one, and only ``may_go``
    calls that (tests/unit/test_removals.py).

    Frozen (its folder and repository can't be changed after the grant)
    and short-lived: :func:`away` takes it once, within
    :data:`PASS_TTL_S` of the grant; past that the folder is asked again.
    ``recheck`` (may_go's): reads the programs in the folder once more,
    right before :func:`away` removes it → why it stays ("" = none)."""

    def __new__(
        cls,
        path: str,
        repo: str,
        key: object,
        recheck: Optional[Callable[[], str]] = None,
    ) -> "Pass":
        if key is not _KEY:
            raise TypeError("only finished_tidy.may_go grants a removal")
        self = super().__new__(cls, "")
        object.__setattr__(
            self, "_granted", (str(path), str(repo), time.monotonic(), recheck)
        )
        object.__setattr__(self, "_spent", [False])
        return self

    @property
    def path(self) -> str:
        return self._granted[0]

    @property
    def repo(self) -> str:
        return self._granted[1]

    def __setattr__(self, name, value):
        raise AttributeError("a pass can't be changed after it is granted")

    def __delattr__(self, name):
        raise AttributeError("a pass can't be changed after it is granted")

    def __reduce__(self):
        raise TypeError("a pass can't be copied")

    def __copy__(self):
        raise TypeError("a pass can't be copied")

    def __deepcopy__(self, memo):
        raise TypeError("a pass can't be copied")


#: A pass is good this long after its grant (it is cheap: ask again).
PASS_TTL_S = 60.0


def grant(path: str, repo: str, recheck: Optional[Callable[[], str]] = None) -> Pass:
    return Pass(path, repo, _KEY, recheck)


def away(ok: Pass, why: str, timeout: float = 600, kind: str = "removed") -> str:
    """Take away what ``finished_tidy.may_go`` let go → "" when it is out of
    its place, else why it stays: a worktree is MOVED whole into the holding
    folder (``holding.put``: one rename, git told where it went, nothing
    deleted), an empty folder goes by ``rmdir``. The pass's ``recheck`` runs
    first (the programs read once more, then the ignored files compared
    again): anything that started or changed since the grant keeps it."""
    if not isinstance(ok, Pass):
        raise TypeError("away() takes only finished_tidy.may_go's pass")
    if ok._spent[0]:
        return "that pass was used already: MindFlock asks again"
    if time.monotonic() - ok._granted[2] > PASS_TTL_S:
        return "that pass is too old: MindFlock asks again"
    ok._spent[0] = True
    recheck = ok._granted[3]
    if recheck is not None:
        try:
            late = recheck()
        except Exception as exc:  # noqa: BLE001 — can't tell: it stays
            late = "MindFlock couldn't read the programs again (%s)" % exc
        if late:
            return "%s: it stays" % late
    if not ok.repo:
        return remove(ok.path, why, empty_only=True)
    from backend.web.core import holding

    _rec, err = holding.put(ok.path, why, repo=ok.repo, kind=kind)
    return err
