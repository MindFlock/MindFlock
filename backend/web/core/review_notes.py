"""Review notes on the Diff tab: the person's comments on lines, line ranges
and whole files of a session's diff, kept per session until they are sent to
its agent as ONE batch (docs/web-ui.md "Review notes", docs/web-api.md).

Stored in ``<config dir>/review_notes.json`` (``$MINDFLOCK_REVIEW_NOTES_FILE``
overrides it; tests point it at a tmp file), ``{"<title>": [Note]}``, every
write atomic (temp file + ``os.replace``) under the module lock, like the
prompt queue's store. A Note::

    {"id", "file", "side": "new"|"old"|"", "start", "end",
     "quote": [str], "text", "image", "base": "fork"|"head",
     "created", "updated", "sent": epoch|None, "sent_via": "send"|"pulled"|""}

``side`` is the diff side the line numbers count on (``new`` = the file as
the session has it, ``old`` = the base's lines, i.e. a removed line); a
whole-file note has ``side`` "" and no lines. ``quote`` is the code on those
lines when the note was left. Nothing re-anchors a note: when the code under
it changes, :func:`anchor_status` says ``outdated`` and the note keeps its
original line numbers and quote, so the agent (and the person) find the spot
by the quoted code instead of trusting a line that now holds something else.

Delivery is the session's own prompt queue (``routes/review_notes.py``): the
notes go out as one prompt built by :func:`format_notes`, typed between turns,
and are marked sent. The agent can also pull them itself (the MCP tool
``list_review_notes``), which marks them sent ``via: "pulled"``.

The text contract (:func:`format_notes`) is deterministic: notes in file /
line / creation order, per note ``File:``, ``Line:`` or ``Lines:`` (or
``Scope: whole file``), the quoted code in a backtick fence longer than any
backtick run inside it, and ``Comment:`` as a JSON string literal (quotes,
backslashes and newlines escaped). The comment is the person's own words to
their agent, so it is not fenced as third-party text; the code is quoted as
code. The idea and the field names follow Orca's diff-comment format
(stablyai/orca ``src/shared/file-review/diff-comments-format.ts``); the code
is MindFlock's own.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

__all__ = [
    "NotesError",
    "notes_path",
    "list_notes",
    "add_note",
    "update_note",
    "delete_note",
    "mark_sent",
    "unsent",
    "counts",
    "rename",
    "drop",
    "prune",
    "anchor_status",
    "format_notes",
    "plan_batch",
]

_FileName = "review_notes.json"
_LOCK = threading.Lock()

#: Per session, so a runaway client can't grow the file without bound.
MAX_NOTES = 200
#: The person's comment.
MAX_TEXT = 4000
#: Lines one note may cover (a bigger range is a file note).
MAX_RANGE = 200
#: Characters kept per quoted line (stored and compared at this length).
MAX_QUOTE_LINE = 500
#: Quoted lines a prompt shows per note (the rest is counted, not shown).
SHOW_QUOTE_LINES = 30
#: Characters per quoted line a prompt shows.
SHOW_QUOTE_CHARS = 300
#: A path, an image path.
MAX_PATH = 1000
#: The most notes and characters one prompt carries; what does not fit stays
#: unsent for the next send (or pull).
MAX_BATCH_NOTES = 50
MAX_BATCH_CHARS = 24000

SIDES = ("new", "old", "")
BASES = ("fork", "head")


class NotesError(ValueError):
    """A note that can't be stored as given (the message says why)."""


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def notes_path() -> str:
    env = os.environ.get("MINDFLOCK_REVIEW_NOTES_FILE")
    if env:
        return guard(env, "review notes")
    return os.path.join(GetConfigDir(), _FileName)


def _load() -> dict:
    return read_json(notes_path(), {}, expect=dict)


def _save(data: dict) -> None:
    path = notes_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, data, prefix=".rn.")


def _new_id() -> str:
    return "rn_" + secrets.token_hex(6)


def _str(v: Any, limit: int) -> str:
    return v[:limit] if isinstance(v, str) else ""


def _num(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _line_no(v: Any) -> Optional[int]:
    if isinstance(v, bool):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if n >= 1 else None


def _quote_lines(v: Any) -> List[str]:
    if isinstance(v, str):
        v = v.split("\n")
    if not isinstance(v, list):
        return []
    return [
        (s.rstrip("\r") if isinstance(s, str) else "")[:MAX_QUOTE_LINE]
        for s in v[:MAX_RANGE]
    ]


def _clean_path(v: Any) -> str:
    p = _str(v, MAX_PATH).strip()
    if not p:
        raise NotesError("file is required")
    if "\x00" in p:
        raise NotesError("file has a NUL byte")
    return p


def _normalize(raw: Any) -> Optional[dict]:
    """A stored note in canonical shape, or None for junk (on the way out of
    the file: a hand-edited or older entry never breaks the list)."""
    if not isinstance(raw, dict):
        return None
    try:
        return _checked(raw, keep=True)
    except NotesError:
        return None


def _checked(raw: dict, keep: bool = False, now: Optional[float] = None) -> dict:
    """``raw`` as a note, or :class:`NotesError`. ``keep``: an already-stored
    note (keeps id, times and sent state)."""
    now = time.time() if now is None else now
    file = _clean_path(raw.get("file"))
    side = raw.get("side") if raw.get("side") in SIDES else ""
    start = _line_no(raw.get("start"))
    end = _line_no(raw.get("end"))
    if side:
        if start is None:
            raise NotesError("a line note needs start (a line number from 1)")
        end = start if end is None else end
        if end < start:
            start, end = end, start
        if end - start + 1 > MAX_RANGE:
            raise NotesError("a note covers at most %d lines" % MAX_RANGE)
    else:
        start = end = None
    text = _str(raw.get("text"), MAX_TEXT + 1).strip()
    if not text:
        raise NotesError("text is required")
    if len(text) > MAX_TEXT:
        raise NotesError("a note is at most %d characters" % MAX_TEXT)
    quote = _quote_lines(raw.get("quote")) if side else []
    base = raw.get("base") if raw.get("base") in BASES else "fork"
    note = {
        "id": (_str(raw.get("id"), 64).strip() if keep else "") or _new_id(),
        "file": file,
        "side": side,
        "start": start,
        "end": end,
        "quote": quote,
        "text": text,
        "image": _str(raw.get("image"), MAX_PATH).strip(),
        "base": base,
        "created": (_num(raw.get("created")) if keep else None) or now,
        "updated": (_num(raw.get("updated")) if keep else None) or now,
        "sent": _num(raw.get("sent")) if keep else None,
        "sent_via": (
            raw.get("sent_via")
            if keep and raw.get("sent_via") in ("send", "pulled")
            else ""
        ),
    }
    if not note["sent"]:
        note["sent"], note["sent_via"] = None, ""
    return note


def _notes_of(data: dict, title: str) -> List[dict]:
    raw = data.get(title)
    if not isinstance(raw, list):
        return []
    return [n for n in (_normalize(r) for r in raw) if n is not None]


def _sort_key(n: dict):
    return (n["file"], n["start"] or 0, n["end"] or 0, n["created"], n["id"])


def list_notes(title: str) -> List[dict]:
    """``title``'s notes, sent ones included, in file / line / creation order."""
    with _LOCK:
        return sorted(_notes_of(_load(), title), key=_sort_key)


def unsent(title: str) -> List[dict]:
    return [n for n in list_notes(title) if not n["sent"]]


def add_note(title: str, raw: Any, now: Optional[float] = None) -> dict:
    """Store a new note on ``title``; returns it. :class:`NotesError` when it
    is not a note, or the session already holds :data:`MAX_NOTES`."""
    if not isinstance(raw, dict):
        raise NotesError("a note is an object")
    note = _checked(raw, now=now)
    with _LOCK:
        data = _load()
        notes = _notes_of(data, title)
        if len(notes) >= MAX_NOTES:
            raise NotesError(
                "this session already has %d notes: send or delete some" % MAX_NOTES
            )
        notes.append(note)
        data[title] = notes
        _save(data)
    return note


def update_note(
    title: str, note_id: str, raw: Any, now: Optional[float] = None
) -> Optional[dict]:
    """Change a note's ``text`` and/or ``image``; None when there is no such
    note. A changed note is a new comment, so it reads as unsent again."""
    if not isinstance(raw, dict):
        raise NotesError("a change is an object")
    now = time.time() if now is None else now
    with _LOCK:
        data = _load()
        notes = _notes_of(data, title)
        for i, n in enumerate(notes):
            if n["id"] != note_id:
                continue
            changed = dict(n)
            if "text" in raw:
                changed["text"] = raw.get("text")
            if "image" in raw:
                changed["image"] = raw.get("image")
            fresh = _checked(changed, keep=True, now=now)
            if (fresh["text"], fresh["image"]) != (n["text"], n["image"]):
                fresh["updated"] = now
                fresh["sent"], fresh["sent_via"] = None, ""
            notes[i] = fresh
            data[title] = notes
            _save(data)
            return fresh
    return None


def delete_note(title: str, note_id: str) -> bool:
    with _LOCK:
        data = _load()
        notes = _notes_of(data, title)
        kept = [n for n in notes if n["id"] != note_id]
        if len(kept) == len(notes):
            return False
        if kept:
            data[title] = kept
        else:
            data.pop(title, None)
        _save(data)
        return True


def mark_sent(
    title: str, ids: Iterable[str], via: str = "send", now: Optional[float] = None
) -> List[dict]:
    """Stamp the notes ``ids`` sent (``via`` "send" or "pulled"); returns the
    ones it stamped."""
    now = time.time() if now is None else now
    via = via if via in ("send", "pulled") else "send"
    want = {str(i) for i in ids}
    out: List[dict] = []
    with _LOCK:
        data = _load()
        notes = _notes_of(data, title)
        for n in notes:
            if n["id"] in want:
                n["sent"], n["sent_via"] = now, via
                out.append(n)
        if out:
            data[title] = notes
            _save(data)
    return out


def counts() -> Dict[str, int]:
    """``{title: unsent notes}`` for every session that has any."""
    with _LOCK:
        data = _load()
    out = {}
    for title in data:
        n = sum(1 for x in _notes_of(data, title) if not x["sent"])
        if n:
            out[title] = n
    return out


def rename(old: str, new: str) -> None:
    """A renamed session keeps its notes (``core.rename_stores`` entry)."""
    with _LOCK:
        data = _load()
        if old not in data:
            return
        moved = data.pop(old)
        if new in data and isinstance(data[new], list) and isinstance(moved, list):
            moved = data[new] + moved
        data[new] = moved
        _save(data)


def drop(title: str) -> None:
    """A deleted session's notes go with it (a reused title starts clean)."""
    with _LOCK:
        data = _load()
        if data.pop(title, None) is not None:
            _save(data)


def prune(live_titles: Iterable[str]) -> None:
    """Drop the notes of sessions that no longer exist."""
    live = set(live_titles or ())
    with _LOCK:
        data = _load()
        dead = [t for t in data if t not in live]
        for t in dead:
            data.pop(t, None)
        if dead:
            _save(data)


# --------------------------------------------------------------------------- #
# Is the note still on its code?
# --------------------------------------------------------------------------- #
#: ``reader(side, file)`` -> the file's lines on that side, or None when the
#: file is not there (or can't be read).
Reader = Callable[[str, str], Optional[Sequence[str]]]


def anchor_status(note: dict, reader: Reader) -> str:
    """``current`` (the quoted code is still on those lines), ``outdated``
    (it is not, or the file is gone) or ``unknown`` (no way to tell). A
    whole-file note is always ``current``. Never moves the note."""
    if not note.get("side"):
        return "current"
    try:
        lines = reader(note["side"], note["file"])
    except Exception:  # noqa: BLE001 — a read failure is "can't tell"
        return "unknown"
    if lines is None:
        return "outdated"
    start, end = note["start"], note["end"]
    if end > len(lines):
        return "outdated"
    now = [str(s).rstrip("\r")[:MAX_QUOTE_LINE] for s in lines[start - 1 : end]]
    quote = note.get("quote") or []
    if len(quote) != len(now):
        # An old note's quote may have been cut at MAX_RANGE lines; compare
        # what it has.
        now = now[: len(quote)]
    return "current" if now == list(quote) else "outdated"


def with_status(notes: List[dict], reader: Optional[Reader]) -> List[dict]:
    """``notes`` with ``status`` filled in (one read per side and file)."""
    if reader is None:
        return [dict(n, status="unknown") for n in notes]
    cache: Dict[tuple, Any] = {}

    def cached(side: str, file: str):
        key = (side, file)
        if key not in cache:
            try:
                cache[key] = ("ok", reader(side, file))
            except Exception as err:  # noqa: BLE001
                cache[key] = ("err", err)
        kind, val = cache[key]
        if kind == "err":
            raise val
        return val

    return [dict(n, status=anchor_status(n, cached)) for n in notes]


# --------------------------------------------------------------------------- #
# The text contract
# --------------------------------------------------------------------------- #
_PLAIN = re.compile(r"^[^\x00-\x1f\x7f\"\\]+$")


def _inline(s: str) -> str:
    """A path as typed when it is plain; else a JSON string literal, so a
    newline or quote in a file name can't break the format."""
    return (
        s if _PLAIN.match(s) and s == s.strip() else json.dumps(s, ensure_ascii=False)
    )


def _fence(lines: List[str]) -> str:
    """``lines`` in a backtick fence longer than any backtick run in them."""
    longest = max((len(m) for s in lines for m in re.findall(r"`+", s)), default=0)
    bar = "`" * max(3, longest + 1)
    return "\n".join([bar] + lines + [bar])


def _note_block(n: dict, i: int, total: int) -> str:
    out = ["Note %d of %d" % (i, total), "File: " + _inline(n["file"])]
    if n["side"]:
        where = (
            "Line: %d" % n["start"]
            if n["start"] == n["end"]
            else "Lines: %d-%d" % (n["start"], n["end"])
        )
        if n["side"] == "old":
            where += " (removed: numbered as in the base, before this change)"
        out.append(where)
        if n.get("status") == "outdated":
            out.append(
                "Status: outdated (the code there has changed since this note; "
                "find the spot by the quoted code)"
            )
        quote = list(n.get("quote") or [])
        shown = [
            s if len(s) <= SHOW_QUOTE_CHARS else s[: SHOW_QUOTE_CHARS - 1] + "…"
            for s in quote[:SHOW_QUOTE_LINES]
        ]
        out.append("Code:")
        out.append(_fence(shown))
        if len(quote) > SHOW_QUOTE_LINES:
            out.append("(%d more lines not shown)" % (len(quote) - SHOW_QUOTE_LINES))
    else:
        out.append("Scope: whole file")
    out.append("Comment: " + json.dumps(n["text"], ensure_ascii=False))
    if n.get("image"):
        out.append("Image: " + _inline(n["image"]))
    return "\n".join(out)


def _header(count: int) -> str:
    return (
        "Review notes from the person reading your diff in MindFlock (%d). "
        "Each names a place in the code, quotes the code as it was when the "
        "note was left, and gives their comment as a JSON string. Work "
        "through every note." % count
    )


def format_notes(notes: List[dict]) -> str:
    """The prompt for ``notes`` (already chosen and ordered by the caller)."""
    total = len(notes)
    blocks = [_note_block(n, i + 1, total) for i, n in enumerate(notes)]
    return "\n\n".join([_header(total)] + blocks)


def plan_batch(notes: List[dict]) -> tuple:
    """``(batch, text, left)``: the notes one prompt carries (in order, at
    most :data:`MAX_BATCH_NOTES` and about :data:`MAX_BATCH_CHARS`; always the
    first one), that prompt, and how many did not fit."""
    ordered = sorted(notes, key=_sort_key)
    batch: List[dict] = []
    for n in ordered[:MAX_BATCH_NOTES]:
        trial = batch + [n]
        if batch and len(format_notes(trial)) > MAX_BATCH_CHARS:
            break
        batch = trial
    return batch, (format_notes(batch) if batch else ""), len(ordered) - len(batch)
