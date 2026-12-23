"""Start failures: an agent CLI that refuses to start for a reason outside
the task — it could not read a file it needs (an I/O error on a stalled
drive, a full disk, too many open files) — read from the text it left on
its screen.

A provider DECLARES its start-failure patterns as data
(:class:`StartFailurePattern`: a regex, and optionally the cause and whether
a retry can help); :func:`match` reads a screen against them and answers a
:class:`StartFailure` — the machine-readable ``cause``, whether it is worth
``retry``-ing, the ``errno`` and the ``path`` the CLI named. The web layer
(:mod:`backend.web.core.start_guard`) decides what to do with it; nothing
CLI-specific lives there.

A pattern's regex names what it found with named groups:

- ``errno`` — the error code, as a name (``EIO``) or a number (``5``, as
  Python's ``[Errno 5]`` and Rust's ``(os error 5)`` print it);
- ``path`` — the file the CLI could not read (optional).

``cause`` and ``retry`` left unset are read from the errno
(:data:`ERRNO_CAUSES`): EIO, ETIMEDOUT, ESTALE, ENOTCONN, EAGAIN, EBUSY are a
drive or a filesystem that is not answering right now — retry; EACCES is a
permission — no retry; ENOENT a file that is not there — no retry; ENOSPC a
full disk — no retry; EMFILE/ENFILE too many open files — retry (the
process or system table frees up).

Stdlib only. The one I/O is :func:`probe_paths` (a ``stat`` per path on a
thread, under a timeout), shared by ``mindflock doctor`` and the server.
"""

from __future__ import annotations

import errno as _errno
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

#: The machine-readable causes.
IO_ERROR = "io_error"
PERMISSION = "permission"
MISSING = "missing"
NO_SPACE = "no_space"
TOO_MANY_FILES = "too_many_files"
OTHER = "other"
CAUSES = (IO_ERROR, PERMISSION, MISSING, NO_SPACE, TOO_MANY_FILES, OTHER)

#: errno name -> (cause, worth retrying).
ERRNO_CAUSES = {
    # A drive or a network filesystem not answering right now (a stalled
    # WSL /mnt/c, a sleeping host, a 9p server under memory pressure).
    "EIO": (IO_ERROR, True),
    "EREMOTEIO": (IO_ERROR, True),
    "ETIMEDOUT": (IO_ERROR, True),
    "ESTALE": (IO_ERROR, True),
    "ENOTCONN": (IO_ERROR, True),
    "EAGAIN": (IO_ERROR, True),
    "EWOULDBLOCK": (IO_ERROR, True),
    "EBUSY": (IO_ERROR, True),
    "EHOSTDOWN": (IO_ERROR, True),
    "EINTR": (IO_ERROR, True),
    # Needs a person: the file's permissions, its absence, a link loop.
    "EACCES": (PERMISSION, False),
    "EPERM": (PERMISSION, False),
    "EROFS": (PERMISSION, False),
    "ENOENT": (MISSING, False),
    "ENOTDIR": (MISSING, False),
    "ELOOP": (MISSING, False),
    # A full disk does not empty itself in two minutes.
    "ENOSPC": (NO_SPACE, False),
    "EDQUOT": (NO_SPACE, False),
    # Too many open files: the table frees up as other programs close theirs.
    "EMFILE": (TOO_MANY_FILES, True),
    "ENFILE": (TOO_MANY_FILES, True),
}

#: How many of the screen's last non-blank lines a pattern is matched in: a
#: start failure is what the CLI printed LAST, never something deep in the
#: scrollback of a long session.
TAIL_LINES = 80

#: When a pattern is read (``StartFailurePattern.on``):
#: ``"exit"`` — what a CLI prints as it exits: read only once its process is
#: gone (the screen the launch wrapper saved at a non-zero exit, or the pane a
#: provisioned launcher's shell took over). ``"dialog"`` — a CLI that stays up
#: on an error question: read on the live pane, and only when the match is the
#: question at the bottom of the screen.
EXIT = "exit"
DIALOG = "dialog"
WHENS = (EXIT, DIALOG)
#: An exit failure is the last thing the CLI printed: at most this many
#: non-blank lines may follow the match (a launcher's shell prompt, a runtime's
#: version line). A prompt that QUOTES the error text sits above the CLI's own
#: input box and status lines, so it never qualifies.
EXIT_AFTER_LINES = 3
#: A dialog failure is the question on screen now: at most this many
#: non-blank lines (its keys hint) may follow the match.
DIALOG_AFTER_LINES = 6


@dataclass(frozen=True)
class StartFailurePattern:
    """One way a CLI says it could not start. ``pattern`` is a Python regex
    (searched with MULTILINE; ``(?s)`` inside it to span lines) naming
    ``errno`` and optionally ``path``. ``cause`` / ``retry`` override what the
    errno says (``""`` / ``None`` = read them from the errno)."""

    pattern: str
    cause: str = ""
    retry: Optional[bool] = None
    #: A short name for logs and tests ("managed-policy", "config-read").
    name: str = ""
    #: :data:`EXIT` (the CLI exits) or :data:`DIALOG` (it stays up on a
    #: question): which screen the pattern is read on.
    on: str = EXIT


@dataclass(frozen=True)
class StartFailure:
    """What :func:`match` found."""

    cause: str
    retry: bool
    errno: str = ""
    path: str = ""
    #: The pattern's name.
    kind: str = ""
    #: The matched text, trimmed (for logs and the needs-you item's detail).
    excerpt: str = ""

    def to_dict(self) -> dict:
        return {
            "cause": self.cause,
            "retry": self.retry,
            "errno": self.errno,
            "path": self.path,
            "kind": self.kind,
            "excerpt": self.excerpt,
        }


def errno_name(raw: str) -> str:
    """``"EIO"`` for ``"EIO"``, ``"5"`` or ``"errno 5"``; ``""`` when unknown."""
    text = (raw or "").strip()
    named = re.match(r"E[A-Z0-9]+", text)
    if named:
        return named.group(0)
    digits = re.search(r"\d+", text)
    return _errno.errorcode.get(int(digits.group(0)), "") if digits else ""


def cause_of(errno_text: str) -> Tuple[str, bool]:
    """``(cause, retry)`` for an errno name or number: :data:`ERRNO_CAUSES`,
    else ``(OTHER, False)``."""
    return ERRNO_CAUSES.get(errno_name(errno_text), (OTHER, False))


def tail(text: str, lines: int = TAIL_LINES) -> str:
    """The last ``lines`` non-blank lines of ``text`` (right-stripped)."""
    kept = [ln.rstrip() for ln in (text or "").splitlines() if ln.strip()]
    return "\n".join(kept[-lines:])


def _clean_path(raw: str) -> str:
    # A path a terminal wrapped mid-name comes back with a line break in it.
    return re.sub(r"\s*\n\s*", "", raw or "").strip()


def _lines_after(screen: str, end: int) -> int:
    return sum(1 for ln in screen[end:].splitlines() if ln.strip())


def match(
    patterns: Iterable[StartFailurePattern],
    text: str,
    lines: int = TAIL_LINES,
    *,
    live: bool = False,
) -> Optional[StartFailure]:
    """The first declared start failure found in the last ``lines`` non-blank
    lines of ``text``, or None.

    ``live`` False: the CLI's process is gone and ``text`` is what it left;
    only :data:`EXIT` patterns are read, and a match must be the end of the
    screen (:data:`EXIT_AFTER_LINES`). ``live`` True: the CLI is up and
    ``text`` is its pane; only :data:`DIALOG` patterns are read, and a match
    must be the question at the bottom (:data:`DIALOG_AFTER_LINES`). So an
    error message a person pasted into a prompt — echoed in the transcript,
    above the CLI's input box — never reads as a start failure.

    A pattern is read at its last match on the screen (a CLI that was run
    twice printed its error twice). A pattern whose regex does not compile is
    skipped (TOML patterns are validated at load; this is the backstop)."""
    screen = tail(text, lines)
    if not screen:
        return None
    want = DIALOG if live else EXIT
    after_max = DIALOG_AFTER_LINES if live else EXIT_AFTER_LINES
    for pat in patterns or ():
        if (pat.on or EXIT) != want:
            continue
        # The LAST place the pattern matches: a resume chain runs the CLI
        # twice, so the same error is on the screen twice, and the first
        # copy is never the end of the screen.
        m = None
        try:
            for m in re.finditer(pat.pattern, screen, re.MULTILINE):
                pass
        except re.error:
            continue
        if m is None or _lines_after(screen, m.end()) > after_max:
            continue
        return _found(pat, m)
    return None


def _found(pat: StartFailurePattern, m) -> StartFailure:
    groups = m.groupdict()
    code = errno_name(groups.get("errno") or "")
    cause, retry = cause_of(code)
    if pat.cause:
        cause = pat.cause
    if pat.retry is not None:
        retry = bool(pat.retry)
    excerpt = " ".join(m.group(0).split())
    return StartFailure(
        cause=cause,
        retry=retry,
        errno=code,
        path=_clean_path(groups.get("path") or ""),
        kind=pat.name,
        excerpt=excerpt[:400],
    )


def find(patterns: Iterable[StartFailurePattern], text: str) -> Optional[StartFailure]:
    """The first declared failure found ANYWHERE in ``text`` — for text that
    is the CLI's own report of an error (what its failed turn said), not a
    screen: nothing a person typed is in it, so where the match sits does not
    matter and ``on`` is ignored. Used for a provider's turn faults
    (``BaseProvider.turn_fault_patterns``). A pattern whose regex does not
    compile is skipped."""
    if not text:
        return None
    for pat in patterns or ():
        try:
            m = re.search(pat.pattern, text, re.MULTILINE)
        except re.error:
            continue
        if m is not None:
            return _found(pat, m)
    return None


# --------------------------------------------------------------------------- #
# TOML: [[classify.start_failures]]
# --------------------------------------------------------------------------- #
def parse_patterns(raw) -> Tuple[StartFailurePattern, ...]:
    """``[[classify.start_failures]]`` (a list of tables with ``pattern``,
    optional ``cause``, ``retry``, ``name``) → patterns. Raises ValueError on
    a bad entry (the loader skips the file and lists the error)."""
    if raw in (None, (), []):
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ValueError("[classify] start_failures must be a list of tables")
    out = []
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError("[classify] start_failures[%d] must be a table" % i)
        pattern = str(entry.get("pattern") or "")
        if not pattern:
            raise ValueError("[classify] start_failures[%d] needs a pattern" % i)
        try:
            compiled = re.compile(pattern, re.MULTILINE)
        except re.error as err:
            raise ValueError(
                "[classify] start_failures[%d] pattern: %s" % (i, err)
            ) from err
        if "errno" not in compiled.groupindex and not entry.get("cause"):
            raise ValueError(
                "[classify] start_failures[%d]: name the error with a (?P<errno>…) "
                "group, or give a cause" % i
            )
        cause = str(entry.get("cause") or "")
        if cause and cause not in CAUSES:
            raise ValueError(
                "[classify] start_failures[%d] cause must be one of %s"
                % (i, ", ".join(CAUSES))
            )
        retry = entry.get("retry")
        if retry is not None and not isinstance(retry, bool):
            raise ValueError(
                "[classify] start_failures[%d] retry must be true/false" % i
            )
        on = str(entry.get("on") or EXIT)
        if on not in WHENS:
            raise ValueError(
                "[classify] start_failures[%d] on must be one of %s"
                % (i, ", ".join(WHENS))
            )
        out.append(
            StartFailurePattern(
                pattern=pattern,
                cause=cause,
                retry=retry,
                name=str(entry.get("name") or ""),
                on=on,
            )
        )
    return tuple(out)


_ABSOLUTE = re.compile(r"^(?:/|[A-Za-z]:[\\/]|\\\\)")


def parse_paths(raw) -> Tuple[str, ...]:
    """``[classify] start_paths``: absolute paths the CLI reads at start
    (doctor and the launch hold stat them) — POSIX (``/x``) or Windows
    (``C:\\x``, ``C:/x``, ``\\\\server\\share``). A path that is not
    absolute is skipped with a warning, never a reason to refuse the whole
    provider. Raises ValueError only when the value is not a list."""
    if raw in (None, (), []):
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ValueError("[classify] start_paths must be a list of paths")
    out = []
    for p in raw:
        s = str(p or "").strip()
        if not s:
            continue
        if not _ABSOLUTE.match(s):
            _warn("[classify] start_paths: %r is not an absolute path; skipped" % s)
            continue
        out.append(s)
    return tuple(out)


def _warn(msg: str) -> None:
    try:
        from backend import log

        logger = log.ErrorLog or log.InfoLog
        if logger is not None:
            logger.Printf("%s", msg)
    except Exception:  # noqa: BLE001
        pass


# --------------------------------------------------------------------------- #
# Plain words
# --------------------------------------------------------------------------- #
_WINDOWS_DRIVE = re.compile(r"^/mnt/([a-zA-Z])(/|$)")


def windows_drive(path: str) -> str:
    """``"C"`` when ``path`` is on a Windows drive as WSL mounts it
    (``/mnt/c/…``), else ``""``."""
    m = _WINDOWS_DRIVE.match(path or "")
    return m.group(1).upper() if m else ""


def short_reason(f: StartFailure) -> str:
    """A few words for a session row: what is wrong, not what to do."""
    if f.cause == IO_ERROR:
        if windows_drive(f.path):
            return "Windows drive not answering"
        return "drive not answering"
    if f.cause == TOO_MANY_FILES:
        return "too many open files"
    if f.cause == NO_SPACE:
        return "disk full"
    name = (f.path.rsplit("/", 1)[-1] if f.path else "") or "a file it needs"
    if f.cause == PERMISSION:
        return "not allowed to read %s" % name
    if f.cause == MISSING:
        return "%s is missing" % name
    return "couldn't read %s" % name


def meaning(f: StartFailure) -> str:
    """One sentence: what the failure means."""
    where = f.path or "a file it needs"
    if f.cause == IO_ERROR:
        if windows_drive(f.path):
            return (
                "It could not read %s. The Windows drive isn't answering inside "
                "WSL." % where
            )
        return (
            "It could not read %s because the drive it is on isn't answering." % where
        )
    if f.cause == TOO_MANY_FILES:
        return "It could not open %s because too many files are open." % where
    if f.cause == NO_SPACE:
        return "It could not use %s because the disk is full." % where
    if f.cause == PERMISSION:
        return "It is not allowed to read %s." % where
    if f.cause == MISSING:
        return "It could not find %s." % where
    return "It could not read %s (%s)." % (where, f.errno or "an error")


def fix(f: StartFailure) -> str:
    """What a person can do about it, for the cause."""
    if f.cause == IO_ERROR:
        if windows_drive(f.path):
            return (
                "This usually clears by itself; if it doesn't, close heavy "
                "programs or run `wsl --shutdown` from Windows and reopen MindFlock."
            )
        return "Check that the drive is connected and answering, then try again."
    if f.cause == TOO_MANY_FILES:
        return "Close programs you don't need, then try again."
    if f.cause == NO_SPACE:
        return "Free some space on that disk, then try again."
    if f.cause == PERMISSION:
        return "Make the file readable by your user (or remove it if it isn't needed), then try again."
    if f.cause == MISSING:
        return "Put the file back, or fix the link that points to it, then try again."
    return "Check the file, then try again."


# --------------------------------------------------------------------------- #
# Probing a path
# --------------------------------------------------------------------------- #
#: Probe answers.
PROBE_OK = "ok"
PROBE_ERROR = "error"
PROBE_STALLED = "stalled"


def _stat_into(path: str, box: dict) -> None:
    try:
        os.stat(path)
        box[path] = (PROBE_OK, "")
    except FileNotFoundError:
        box[path] = (PROBE_OK, "ENOENT")  # plainly absent: the drive answered
    except OSError as err:
        box[path] = (PROBE_ERROR, _errno.errorcode.get(err.errno or 0, str(err)))


def probe_paths(paths: Sequence[str], timeout: float = 3.0) -> dict:
    """``stat`` each path on its own daemon thread, all at once, waiting at
    most ``timeout`` in all → ``{path: (state, detail)}``: ``"ok"`` (it
    answered — present, or plainly absent: ENOENT is a working drive),
    ``"error"`` (detail = the errno name) or ``"stalled"`` (no answer in time;
    the thread is left behind — a ``stat`` stuck in the kernel on a hung 9p
    mount cannot be interrupted, so nobody waits on it)."""
    box: dict = {}
    threads = []
    for p in known_paths(paths):
        t = threading.Thread(
            target=_stat_into, args=(p, box), daemon=True, name="start-probe"
        )
        t.start()
        threads.append((p, t))
    deadline = time.monotonic() + max(0.0, timeout)
    for _p, t in threads:
        t.join(max(0.0, deadline - time.monotonic()))
    return {p: box.get(p) or (PROBE_STALLED, "") for p, _t in threads}


def probe_failing(state: str, detail: str) -> bool:
    """Whether a probe answer means the path still can't be read for a reason
    a retry can fix (no answer, or a retryable errno)."""
    if state == PROBE_STALLED:
        return True
    if state == PROBE_ERROR:
        return cause_of(detail)[1]
    return False


def known_paths(paths: Sequence[str]) -> Tuple[str, ...]:
    """``paths`` without blanks and duplicates, in order."""
    seen = []
    for p in paths or ():
        if p and p not in seen:
            seen.append(p)
    return tuple(seen)


__all__ = [
    "CAUSES",
    "ERRNO_CAUSES",
    "IO_ERROR",
    "MISSING",
    "NO_SPACE",
    "OTHER",
    "PERMISSION",
    "TOO_MANY_FILES",
    "StartFailure",
    "StartFailurePattern",
    "cause_of",
    "errno_name",
    "find",
    "fix",
    "known_paths",
    "match",
    "meaning",
    "probe_failing",
    "probe_paths",
    "parse_paths",
    "parse_patterns",
    "short_reason",
    "tail",
    "windows_drive",
]
