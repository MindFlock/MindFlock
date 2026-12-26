"""What a conversation carried from another device shares across CLIs
(T-103, ``core.session_handoff``; docs/placement.md "The conversation").

Two things, one rule each, used by both :mod:`backend.providers.claude` and
:mod:`backend.providers.codex`:

- **Names from the other device.** Every name in a carried bundle (a
  conversation id, a file or folder name) came from another machine, and the
  receiving one may be native Windows. :func:`valid_id` and :func:`portable`
  are full matches (a trailing newline never passes) and refuse what Windows
  cannot hold: its reserved device names (``CON``, ``PRN``, ``AUX``, ``NUL``,
  ``COM1``-``COM9``, ``LPT1``-``LPT9``, with or without an extension, any
  case), a trailing dot or space, and control characters.
  :func:`case_clash` finds two names of one bundle that differ only by case
  (one file on a case-insensitive disk).

- **The moved session's record.** ``<session>.<suffix>`` beside the thread
  markers names the conversation a session moved here continues (each CLI
  its own suffix). It is on disk, so a restart between the placement and the
  first launch keeps it; it lives in the thread-marker folder, so a rename
  moves it with the markers (``core.rename._move_named_files``). It counts
  only while the session's current thread marker names the same id: a
  window that left the conversation drops it. Building a launch command
  that resumes it is noted (:func:`mark_launched`, read by
  :func:`launched`): a copy whose launch went fresh has no such note. The
  note is not proof that the agent resumed: that is the provider's runtime
  signal (``moved_resume_seen``, ``core.session_handoff.decide``).
"""

from __future__ import annotations

import json
import re

#: A conversation id as the CLIs write them (a UUID); anything else is
#: refused, so an id is never a path.
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,127}")
#: Windows' reserved device names (the part before the first dot).
_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", re.IGNORECASE)


def portable(name) -> bool:
    """Whether ``name`` (one path part from another device) can be written
    on any of the person's computers: not empty, not ``.``/``..``, no
    control character, no trailing dot or space, not a Windows device
    name."""
    if not isinstance(name, str) or not name or name in (".", ".."):
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in name):
        return False
    if name[-1] in ". ":
        return False
    return not _RESERVED.fullmatch(name.split(".", 1)[0].rstrip(" "))


def valid_id(session_id) -> bool:
    """A conversation id: a full match of the id shape, and portable."""
    return (
        isinstance(session_id, str)
        and _ID.fullmatch(session_id) is not None
        and portable(session_id)
    )


def case_clash(paths) -> str:
    """The first of ``paths`` (``/``-separated) that differs only by case
    from an earlier one, else ``""``."""
    seen = set()
    for p in paths:
        key = str(p).casefold()
        if key in seen:
            return str(p)
        seen.add(key)
    return ""


# -- the moved session's record ---------------------------------------------- #
def _path(session_name: str, suffix: str):
    from . import thread_markers

    return thread_markers.marker_dir() / (thread_markers._safe(session_name) + suffix)


def _read(session_name: str, suffix: str) -> dict:
    try:
        doc = json.loads(_path(session_name, suffix).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(session_name: str, suffix: str, doc: dict) -> None:
    p = _path(session_name, suffix)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")


def expect(session_name: str, thread_id: str, suffix: str) -> None:
    """``session_name`` here continues conversation ``thread_id`` (carried
    from another device). Only the id is kept. Never raises."""
    if not session_name or not valid_id(thread_id):
        return
    try:
        _write(session_name, suffix, {"id": thread_id})
    except OSError:
        pass


def forget(session_name: str, suffix: str) -> None:
    try:
        if session_name:
            _path(session_name, suffix).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def current(session_name: str, suffix: str) -> str:
    """The carried conversation's id while ``session_name``'s current thread
    is that conversation, else ``""`` (and a record the window has left is
    dropped). Never raises."""
    try:
        if not session_name or not _path(session_name, suffix).is_file():
            return ""
        tid = str(_read(session_name, suffix).get("id") or "")
        from . import thread_markers

        if not valid_id(tid) or thread_markers.read(session_name) != tid:
            forget(session_name, suffix)
            return ""
        return tid
    except Exception:  # noqa: BLE001
        return ""


def mark_launched(session_name: str, suffix: str) -> None:
    """A launch command that resumes the carried conversation was built for
    ``session_name`` (only that: whether the agent really resumed it is
    the provider's runtime signal). Never raises."""
    try:
        doc = _read(session_name, suffix)
        if doc.get("id") and not doc.get("launched"):
            doc["launched"] = True
            _write(session_name, suffix, doc)
    except Exception:  # noqa: BLE001
        pass


def launched(session_name: str, suffix: str) -> str:
    """The carried conversation's id once a launch command resuming it was
    built (and its thread is still that conversation), else ``""``."""
    tid = current(session_name, suffix)
    return tid if tid and _read(session_name, suffix).get("launched") else ""
