"""When text: the natural-language times a follow-up is checked at.

``parse_when(text, now)`` turns "tomorrow 2pm, then fri" into epoch seconds;
``parse_every("6h")`` into minutes. Both run in LOCAL time — the person typed
"9am" meaning their nine o'clock — and both raise ``ValueError`` naming the
piece that failed, so the 400 says which word to fix rather than "bad input".

The grammar is docs/followups.md "When text", no more: a small fixed grammar
the UI can preview (``GET /api/followups/when``) beats a clever parser whose
guesses nobody can predict.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import List, Optional, Tuple

#: The repeat interval floor: a check every few minutes is a loop, not a
#: follow-up (and each agent check is a whole session).
MIN_EVERY_MIN = 15

#: Default hours of the named times.
MORNING = 9
TONIGHT = 21
END_OF_DAY = 17

_SPLIT_RE = re.compile(r"\s*(?:,|;|\bthen\b)\s*", re.IGNORECASE)

_UNITS = {
    "m": 1,
    "min": 1,
    "mins": 1,
    "minute": 1,
    "minutes": 1,
    "h": 60,
    "hr": 60,
    "hrs": 60,
    "hour": 60,
    "hours": 60,
    "d": 1440,
    "day": 1440,
    "days": 1440,
    "w": 10080,
    "wk": 10080,
    "wks": 10080,
    "week": 10080,
    "weeks": 10080,
}
_DURATION_RE = re.compile(r"^(?:in\s+)?(\d{1,5})\s*([a-z]+)$")

_WEEKDAYS = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}

# "9am", "9 am", "14:00", "5:30pm", "noon" — a bare number is NOT a time
# ("9" could be either half of the day; say which).
_TIME_RE = re.compile(r"^(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$")
_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:(?:t|\s+(?:at\s+)?)(.+))?$")


def _clock(text: str) -> Optional[Tuple[int, int]]:
    """``"5:30pm"`` → ``(17, 30)``; None when it is not a time."""
    text = text.strip()
    if text in ("noon", "at noon"):
        return 12, 0
    if text in ("midnight", "at midnight"):
        return 0, 0
    m = _TIME_RE.match(text)
    if not m:
        return None
    hour, minute, half = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if m.group(2) is None and half is None:
        return None
    if minute > 59:
        return None
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "pm" else 0)
    elif hour > 23:
        return None
    return hour, minute


def _at(day: _dt.date, hm: Tuple[int, int]) -> float:
    return _dt.datetime(day.year, day.month, day.day, hm[0], hm[1]).timestamp()


def _today_or_tomorrow(now: float, hm: Tuple[int, int]) -> float:
    """``hm`` today when still ahead, else tomorrow."""
    today = _dt.datetime.fromtimestamp(now).date()
    at = _at(today, hm)
    if at <= now:
        at = _at(today + _dt.timedelta(days=1), hm)
    return at


def _time_after(rest: str, piece: str) -> Tuple[int, int]:
    """The optional time after a day word ("tomorrow 2pm") — 09:00 when none."""
    rest = rest.strip()
    if not rest:
        return MORNING, 0
    hm = _clock(rest)
    if hm is None:
        raise ValueError("couldn't read the time in %r" % piece)
    return hm


def _piece(piece: str, now: float) -> float:
    """One checkpoint → epoch seconds (raises ``ValueError`` naming it)."""
    text = " ".join(piece.lower().split())
    if not text:
        raise ValueError("empty time")
    today = _dt.datetime.fromtimestamp(now).date()

    if text == "now":
        return now

    m = _DURATION_RE.match(text)
    if m and m.group(2) in _UNITS:
        n = int(m.group(1))
        if n <= 0:
            raise ValueError("%r is not ahead of now" % piece)
        return now + n * _UNITS[m.group(2)] * 60.0

    if text == "tonight":
        return _today_or_tomorrow(now, (TONIGHT, 0))
    if text in ("eod", "end of day"):
        return _today_or_tomorrow(now, (END_OF_DAY, 0))
    if text == "next week":
        ahead = 7 - today.weekday()  # Monday → the Monday after
        return _at(today + _dt.timedelta(days=ahead), (MORNING, 0))
    if text == "tomorrow" or text.startswith("tomorrow "):
        hm = _time_after(text[len("tomorrow") :], piece)
        return _at(today + _dt.timedelta(days=1), hm)

    head, _, rest = text.partition(" ")
    if head in _WEEKDAYS:
        hm = _time_after(rest, piece)
        ahead = (_WEEKDAYS[head] - today.weekday()) % 7
        at = _at(today + _dt.timedelta(days=ahead), hm)
        if at <= now:  # today counts only while its time is still ahead
            at = _at(today + _dt.timedelta(days=ahead or 7), hm)
        return at

    m = _DATE_RE.match(text)
    if m:
        try:
            day = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            raise ValueError("%r is not a real date" % piece) from None
        hm = _time_after(m.group(4) or "", piece)
        at = _at(day, hm)
        if at <= now:
            raise ValueError("%r is in the past" % piece)
        return at

    hm = _clock(text)
    if hm is not None:
        return _today_or_tomorrow(now, hm)

    raise ValueError("couldn't read %r as a time" % piece)


def parse_when(text: str, now: float) -> List[float]:
    """``text`` → its checkpoints as epoch seconds, ascending, de-duplicated.

    Pieces are separated by ``,`` ``;`` or ``then``; each is one of the forms
    in docs/followups.md "When text". Raises ``ValueError`` naming the first
    piece that fails."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("say when (for example: tomorrow 9am, or in 3h)")
    times = []
    for piece in _SPLIT_RE.split(text.strip()):
        if not piece.strip():
            continue
        times.append(_piece(piece, now))
    if not times:
        raise ValueError("say when (for example: tomorrow 9am, or in 3h)")
    return sorted(set(times))


def parse_every(text: str) -> int:
    """``"6h"`` (or ``"every 6 hours"``) → 360 minutes. At least
    :data:`MIN_EVERY_MIN`; raises ``ValueError`` otherwise."""
    raw = " ".join(str(text or "").lower().split())
    if raw.startswith("every "):
        raw = raw[len("every ") :]
    m = _DURATION_RE.match(raw)
    if not m or m.group(2) not in _UNITS or raw.startswith("in "):
        raise ValueError("couldn't read %r as an interval (like 6h or 1d)" % text)
    minutes = int(m.group(1)) * _UNITS[m.group(2)]
    if minutes < MIN_EVERY_MIN:
        raise ValueError("every must be at least %d minutes" % MIN_EVERY_MIN)
    return minutes


def label(at: float, now: float) -> str:
    """A checkpoint as a person reads it: "today 14:00", "tomorrow 09:00",
    "Fri 12 Dec 16:00" (the year only when it is not this year's)."""
    stamp = _dt.datetime.fromtimestamp(at)
    today = _dt.datetime.fromtimestamp(now).date()
    clock = stamp.strftime("%H:%M")
    if stamp.date() == today:
        return "today " + clock
    if stamp.date() == today + _dt.timedelta(days=1):
        return "tomorrow " + clock
    fmt = "%a %d %b" if stamp.year == today.year else "%a %d %b %Y"
    return "%s %s" % (stamp.strftime(fmt), clock)


def every_label(minutes: Optional[int]) -> str:
    """360 → "every 6 h"; "" for none."""
    if not minutes:
        return ""
    for unit, size in (("w", 10080), ("d", 1440), ("h", 60)):
        if minutes % size == 0:
            return "every %d %s" % (minutes // size, unit)
    return "every %d min" % minutes
