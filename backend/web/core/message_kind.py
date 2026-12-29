"""What KIND of message the top box got, decided once, in one order (SPEC
§6.11, brief w130: "nothing starts and nothing is sent unless the words
clearly ask for that").

:func:`kind_of` reads one piece of text and answers the first kind that
holds, in this order; :mod:`prompt_router` then finds its place:

1. ``command``  — a command to MindFlock: stop, pause, resume, restart,
   close, reopen, move a session ("restart it" after a named session is
   that session). Never typed into an agent.
2. ``help``     — a question about MindFlock itself ("how do i connect
   github?"): Ask how something works.
3. ``status``   — a question about a session or its work ("whats the status
   of theme toggle", "is flaky ci done?"): that session's state, opened;
   never the docs, never a send.
4. ``remind``   — "remind me …": the person's own list, with its date;
   never an agent run.
5. ``idea``     — later / for later / not now / someday / eventually.
6. ``schedule`` — a time word with work ("friday at 3pm", "next week", "in
   2 hours", "on the 5th"): a schedule with the date on its line; a time
   that can't be read is ``unclear`` (asked). Never started now.

Anything else is None: a session named in the words, an answer, shared
words or new work (steps 7–10, :func:`prompt_router.split`).

Pure and fast: no model, no disk; the rows are the router's candidates.
"""

from __future__ import annotations

import datetime as _dt
import difflib
import re
import time
from typing import Iterable, List, Optional, Tuple

# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #


def _title(row: dict) -> str:
    return str(row.get("title") or "")


def _toks(s: str) -> List[str]:
    return [w for w in re.split(r"[^a-z0-9]+", str(s or "").lower()) if w]


def _distinct(title: str) -> bool:
    toks = _toks(title)
    return len(toks) >= 2 or bool(re.search(r"\d", title))


#: Letters a word of a name may have for a slip in it to still name it.
_TYPO_MIN = 4


def _close(a: str, b: str) -> bool:
    """One typed word is a slip of a name's word ("wroker" ↔ "worker"):
    the same word, or 4+ letters and very alike."""
    if a == b:
        return True
    if min(len(a), len(b)) < _TYPO_MIN:
        return False
    if sorted(a) == sorted(b):
        return True  # letters swapped
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def slip(win: List[str], parts: List[str]) -> bool:
    """Typed words ``win`` are a name's words ``parts`` with a slip: each
    alike and one really mistyped ("wroker schema"), or all but one exact
    and that one cut short ("mobile pus")."""
    if len(win) != len(parts):
        return False
    if all(_close(a, b) for a, b in zip(win, parts)) and any(
        len(a) >= _TYPO_MIN and a != b for a, b in zip(win, parts)
    ):
        return True
    return (
        len(parts) >= 2
        and sum(a == b for a, b in zip(win, parts)) == len(parts) - 1
        and all(a == b or (len(a) >= 3 and b.startswith(a)) for a, b in zip(win, parts))
    )


def named(text: str, rows: Iterable[dict]) -> Tuple[Optional[dict], str]:
    """The ONE session a piece of text names → ``(row, how)``: ``"name"``
    (written as named, "flaky-ci"), ``"words"`` (its words together in any
    spacing, "flaky ci", "nightly deps"), ``"typo"`` (a slip in it,
    "wroker-schema"). Two found is no answer: ``(None, "many")``. A name
    must be distinct (two words or a digit): a lone "docs" names nothing.
    Remote rows (``computer::name``) are matched on their name."""
    low = str(text or "").lower()
    words = _toks(low)
    if not words:
        return None, ""
    joined = " " + " ".join(words) + " "
    hits = {"name": [], "words": [], "typo": []}
    for r in rows:
        title = _title(r)
        name = title.split("::", 1)[-1]
        if not name or not _distinct(name):
            continue
        n = name.lower()
        if re.search(r"(?<![\w-])@?%s(?![\w-])" % re.escape(n), low):
            hits["name"].append(r)
            continue
        parts = _toks(n)
        if (" %s " % " ".join(parts)) in joined:
            hits["words"].append(r)
            continue
        k = len(parts)
        for i in range(0, len(words) - k + 1):
            if slip(words[i : i + k], parts):
                hits["typo"].append(r)
                break
        else:
            # Written as one word: "flakyci", "workerschema".
            one = "".join(parts)
            if len(one) >= 8 and any(
                len(w) >= len(one) - 1 and _close(w, one) for w in words
            ):
                hits["typo"].append(r)
    for how in ("name", "words", "typo"):
        found = hits[how]
        # The longest name wins over one inside it ("api-auth-v2" ⊃ "api-auth").
        found = [
            r
            for r in found
            if not any(
                r is not o and _title(r).lower() in _title(o).lower() for o in found
            )
        ]
        if len(found) == 1:
            return found[0], how
        if len(found) > 1:
            return None, "many"
    return None, ""


# --------------------------------------------------------------------------- #
# 1. Commands
# --------------------------------------------------------------------------- #
#: The verbs MindFlock itself does to a session.
_VERBS = {
    "stop": "stop",
    "pause": "pause",
    "resume": "resume",
    "unpause": "resume",
    "continue": "resume",
    "restart": "restart",
    "reboot": "restart",
    "relaunch": "restart",
    "close": "close",
    "kill": "close",
    "end": "close",
    "reopen": "reopen",
    "wake": "resume",
    "move": "move",
}
_VERB_RE = "|".join(sorted(_VERBS, key=len, reverse=True))
#: Words around a session in a command that are no part of it.
_CMD_FILLER = frozenset(
    "the a my our this that session sessions agent agents one please now up "
    "it down again back over pls thanks".split()
)
_ALL_RE = re.compile(
    r"^(?:please\s+)?(?:stop|pause)\s+(?:all|everything|every\s+(?:session|agent)|"
    r"all\s+(?:the\s+)?(?:sessions|agents))\b",
    re.I,
)
_CMD_START_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+)?(?P<verb>%s)\s+(?P<rest>.+?)[\s.!]*$"
    % _VERB_RE,
    re.I | re.S,
)
#: "… restart it", "… stop it", "close that one": the verb on what was named.
_CMD_IT_RE = re.compile(
    r"(?:^|[.?!,;:]\s*|\s(?:so|then|and|pls|please)\s+)(?:please\s+)?"
    r"(?P<verb>%s)\s+(?:it|that|this|that one|this one|him|her|them)\b[\s.!]*$"
    % _VERB_RE,
    re.I,
)
#: "… to mac-mini": a move names where.
_MOVE_TO_RE = re.compile(r"\s+to\s+(?P<to>[\w.\- ]{2,40})$", re.I)


def command(text: str, rows: List[dict]) -> Optional[dict]:
    """A command to MindFlock → ``{"verb", "title"?, "to"?}``, or None. The
    verb must stand first and what follows must be a session's name (or
    "all", "everything"); or the words name a session and end in "restart
    it". "move the button left" and "close the modal" are work, not
    commands: what follows names no session."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    if _ALL_RE.match(t):
        return {"verb": "stop", "title": "", "all": True}
    m = _CMD_IT_RE.search(t)
    if m:
        row, how = named(t[: m.start()] or t, rows)
        if row is not None:
            return {"verb": _VERBS[m.group("verb").lower()], "title": _title(row)}
    m = _CMD_START_RE.match(t)
    if not m:
        return None
    verb = _VERBS[m.group("verb").lower()]
    rest = m.group("rest")
    dest = ""
    if verb == "move":
        mm = _MOVE_TO_RE.search(rest)
        if not mm:
            return None
        dest, rest = mm.group("to").strip(), rest[: mm.start()]
    left = [w for w in _toks(rest) if w not in _CMD_FILLER]
    if not left:
        return None
    row, how = named(" ".join(left), rows)
    if row is None:
        return None
    # Every word left must belong to the name: "stop the flaky-ci retries
    # from timing out" is work for flaky-ci, not a stop.
    name_words = _toks(_title(row).split("::", 1)[-1])
    if any(not any(_close(w, n) for n in name_words) for w in left):
        return None
    out = {"verb": verb, "title": _title(row)}
    if dest:
        out["to"] = dest
    return out


# --------------------------------------------------------------------------- #
# 2–3. Questions: about MindFlock, about a session
# --------------------------------------------------------------------------- #
#: How a question opens. "can you …", "could you …": a request, not this.
_QUESTION_RE = re.compile(
    r"^(?:how|hows|how's|where|wheres|where's|what|whats|what's|which|who|why|"
    r"when|is|are|was|were|did|does|do|has|have|had|can i|could i|should i|"
    r"any (?:news|update|progress)|status of|is there)\b",
    re.I,
)
_REQUEST_RE = re.compile(
    r"^(?:(?:can|could|would|will)\s+(?:you|u|we)|please|pls|let'?s)\b", re.I
)
#: A question that asks how to do something in the app.
_HOWTO_RE = re.compile(
    r"^(?:how\s+(?:do|can|could|should|would)\s+(?:i|we|you)|how\s+to|"
    r"where\s+(?:do|can)\s+i|where\s+(?:is|are)\s+(?:the|my)?|can\s+i|could\s+i|"
    r"is\s+there\s+a\s+way|what\s+(?:does|do)\s+(?:the|a|an|this|that)?|"
    r"why\s+(?:can'?t|cant|won'?t|doesn'?t|isn'?t)\s+(?:i|my|the|it))\b",
    re.I,
)
#: MindFlock's own words, and the services it connects to: a question that
#: holds one asks about the app.
_APP_RE = re.compile(
    r"\b(?:mindflock|this app|the app|top box|sidebar|needs you|your list|"
    r"routes?|settings?|preferences|phone|mobile|iphone|android|ipad|tailscale|"
    r"ntfy|notifications?|bell|shortcuts?|hotkeys?|keyboard|theme|dark mode|"
    r"light mode|canvas|incoming|intake|schedules?|scheduled|dispatch|"
    r"recently (?:closed|sent)|stop all|worktrees?|another computer|"
    r"my computers?|pair|invite|accounts?|usage limits?|github|gitlab|jira|"
    r"linear|shortcut|asana|slack|connect|link|sign in|log in|login to|"
    r"new session|new route|autopilot|flock|agents?|sessions?|projects?|repos?|folders?)\b",
    re.I,
)
#: A word that reads as code: a path, a dotted name, camelCase, backticks.
_CODE_RE = re.compile(r"`|\b[a-z][a-z0-9]*(?:[./][a-z0-9]+)+\b|\b[a-z]+[A-Z]\w*\b")
#: How work under way goes.
_PROGRESS_RE = re.compile(
    r"\b(?:status|progress|done|finished|ready|working|stuck|happening|going|"
    r"up to|doing|merged|shipped|closed|alive|running|broken|yet|how far|"
    r"any news|update)\b",
    re.I,
)


def is_question(text: str) -> bool:
    """A question, not a request ("can you …" asks for work)."""
    t = str(text or "").strip()
    if not t or _REQUEST_RE.match(t):
        return False
    return t.endswith("?") or bool(_QUESTION_RE.match(t))


def asks_help(text: str, rows: List[dict], projects: Iterable[str] = ()) -> bool:
    """A question about MindFlock itself: it reads as a question, names no
    session nor project, holds no word that reads as code, and asks how
    something is done ("how do i …", "where is …") or holds one of the
    app's words."""
    t = " ".join(str(text or "").split())
    if not is_question(t) or "\n" in str(text) or len(t) > 200:
        return False
    if _CODE_RE.search(t) or re.search(r"https?://", t):
        return False
    low = t.lower()
    for p in projects:
        if p and re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(p.lower()), low):
            return False
    if named(t, rows)[0] is not None:
        return False
    if _APP_RE.search(t):
        return bool(_HOWTO_RE.match(t)) or bool(
            re.match(r"^(?:what|whats|what's|where|wheres|where's|why)\b", low)
        )
    return False


def asks_status(text: str, rows: List[dict], strong) -> Optional[dict]:
    """A question about a session or its work → that row, or None: it reads
    as a question, and names one session (its name in any spacing, a slip
    in it) or shares strong words with one session's task (``strong(text)``
    → a row or None)."""
    t = " ".join(str(text or "").split())
    if not is_question(t):
        return None
    if _HOWTO_RE.match(t):
        return None  # "how do i …" asks how, not how it goes
    row, how = named(t, rows)
    if row is None and how != "many":
        if not _PROGRESS_RE.search(t):
            return None
        row = strong(t)
    return row


# --------------------------------------------------------------------------- #
# 4. Remind me
# --------------------------------------------------------------------------- #
_REMIND_RE = re.compile(
    r"\b(?:remind\s+me|set\s+a\s+reminder|reminder|remember\s+to|"
    r"don'?t\s+let\s+me\s+forget|note\s+to\s+self)\b(?:\s+(?:to|that|about))?",
    re.I,
)


def remind(text: str) -> Optional[str]:
    """ "remind me to …" → what to be reminded of (the words without "remind
    me"), or None."""
    t = str(text or "")
    m = _REMIND_RE.search(t)
    if not m:
        return None
    rest = (t[: m.start()] + " " + t[m.end() :]).strip(" ,;:-")
    return re.sub(r"\s{2,}", " ", rest)


# --------------------------------------------------------------------------- #
# 5. Ideas
# --------------------------------------------------------------------------- #
_IDEA_RE = re.compile(
    r"^\s*(idea)\s*[:,\u2013\u2014-]"
    r"|^\s*((?:for|maybe|save (?:it |this |that )?for)\s+later|later|not now|"
    r"someday|some day|one day|eventually|at some point|maybe|down the line|"
    r"in the future|nice to have|low priority)(?![\w-])"
    r"|\b(for later|not now|someday|some day|one day|eventually|at some point|"
    r"down the line|nice to have|low priority|save (?:it |this |that )?for later)"
    r"\s*[.!]?\s*$"
    r"|\b(someday|some day|eventually|at some point|for later)\b",
    re.I,
)


def idea(text: str) -> Optional[str]:
    """The cue that makes ``text`` an idea ("for later", "someday"), or None."""
    m = _IDEA_RE.search(str(text or ""))
    if not m:
        return None
    return next(g for g in m.groups() if g).lower()


# --------------------------------------------------------------------------- #
# 6. Time words
# --------------------------------------------------------------------------- #
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAY_ABBR = {d[:3]: d for d in _DAYS}
_DAY_ABBR.update(
    {"tues": "tuesday", "weds": "wednesday", "thur": "thursday", "thurs": "thursday"}
)
_DAY_WORD = r"(?:%s|%s)" % (
    "|".join(_DAYS),
    "|".join(sorted(_DAY_ABBR, key=len, reverse=True)),
)
_MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
_MON_WORD = r"(?:%s|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)" % "|".join(
    _MONTHS
)
_CLOCK = r"(?:\s*(?:at|@|around|by)?\s*(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm|a\.m\.|p\.m\.)?)"
_PART = (
    r"(?:\s+(?:in\s+the\s+)?(?P<part>morning|afternoon|evening|night|noon|lunchtime))"
)
_PART_AT = {
    "morning": 9,
    "afternoon": 14,
    "evening": 18,
    "night": 21,
    "noon": 12,
    "lunchtime": 12,
}

#: Repeating: "every monday", "each weekday at 8", "every morning", "on mondays".
_EVERY_RE = re.compile(
    r"\b(?:(?:every|each)\s+(?P<unit>day|weekday|morning|evening|night|week|month|"
    r"%s)s?|on\s+(?P<plural>%s)s)\b" % ("|".join(_DAYS), "|".join(_DAYS)),
    re.I,
)
_TOMORROW_RE = re.compile(
    r"\b(?P<w>tonight|tomorrow|tmrw|tmr|this\s+(?:morning|afternoon|evening)|"
    r"today|later\s+today|end\s+of\s+(?:the\s+)?day|eod)\b",
    re.I,
)
_WEEKDAY_RE = re.compile(
    r"\b(?:(?P<pre>on|this|next|by|coming|this\s+coming)\s+)?(?P<day>%s)\b" % _DAY_WORD,
    re.I,
)
_NEXT_WEEK_RE = re.compile(
    r"\b(?:next\s+week|the\s+week\s+after|this\s+weekend|over\s+the\s+weekend|next\s+weekend)\b",
    re.I,
)
_IN_RE = re.compile(
    r"\bin\s+(?P<n>\d{1,3}|an?|one|two|three|four|five|ten|half\s+an)\s+"
    r"(?P<u>min(?:ute)?s?|hours?|hrs?|days?|weeks?)\b",
    re.I,
)
_ON_DATE_RE = re.compile(
    r"\b(?:on\s+)?(?:the\s+)?(?P<d>\d{1,2})(?:st|nd|rd|th)(?:\s+of\s+(?P<mon>%s))?\b"
    r"|\bon\s+(?P<mon2>%s)\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?\b"
    r"|\bon\s+(?P<d3>\d{1,2})\s+(?P<mon3>%s)\b" % (_MON_WORD, _MON_WORD, _MON_WORD),
    re.I,
)
#: "write a script that …": what is built runs at that time, not the task.
_BUILDS_RE = re.compile(
    r"^(?:please\s+)?(?:add|create|write|build|make|set up|setup|implement|"
    r"configure|install)\b.*\b(?:that|which|to|so)\b",
    re.I | re.S,
)
#: Times that can't be read to a date: asked.
_UNCLEAR_RE = re.compile(
    r"\b(?:next\s+month|sometime\s+(?:this|next)\s+(?:week|month)|end\s+of\s+"
    r"(?:the\s+)?(?:week|month|sprint|quarter|year)|after\s+lunch|in\s+a\s+(?:bit|while)|"
    r"in\s+a\s+(?:few|couple(?:\s+of)?)\s+(?:minutes|hours|days|weeks)|"
    r"before\s+the\s+(?:release|demo|weekend)|when\s+i'?m\s+back|after\s+the\s+"
    r"(?:release|demo|meeting|standup))\b",
    re.I,
)
#: The time is of the past ("the deploy failed on friday", "we talked about
#: it this morning"): no schedule.
_PAST_RE = re.compile(
    r"\b(?:talked|discussed|said|did|was|were|had|happened|broke|saw|ago|"
    r"yesterday|earlier|last|since|\w{3,}ed\s+(?:on|this|last))\b",
    re.I,
)
_NUM = {
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "ten": 10,
    "half an": 0.5,
}


def _hour(h: int, ap: str, part: str) -> int:
    ap = (ap or "").replace(".", "").lower()
    if ap == "pm" and h < 12:
        return h + 12
    if ap == "am":
        return 0 if h == 12 else h
    if h < 12 and (
        part in ("evening", "night", "tonight") or (part == "afternoon" and h <= 7)
    ):
        return h + 12
    if not ap and not part and 1 <= h <= 6:
        return h + 12  # "friday at 3" is the afternoon
    return h


def _clock_after(t: str, start: int) -> Tuple[Optional[Tuple[int, int]], str, int]:
    """The time of day said with a day word → ``((h, m) | None, part,
    end)``: a part of the day and a clock right after ``start`` (" morning",
    " at 3pm", ", 9:30"), else a clock with am/pm anywhere ("9am tomorrow",
    "friday, 3pm"). ``end``: where the words right after stop."""
    tail = t[start:]
    part, hm, end = "", None, start
    m = re.match(
        r"(?:\s+(?:in\s+the\s+)?(morning|afternoon|evening|night|noon|lunchtime))?",
        tail,
        re.I,
    )
    if m and m.group(1):
        part, end = m.group(1).lower(), start + m.end()
    c = re.match(
        r"(?:\s*,)?\s*(?:(at|@|around|by)\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?(?![\w:])",
        t[end:],
        re.I,
    )
    if c and (c.group(1) or c.group(3) or c.group(4)):
        hm = (int(c.group(2)), int(c.group(3) or 0), c.group(4) or "")
        end += c.end()
    if hm is None:
        c = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", t, re.I)
        if c:
            hm = (int(c.group(1)), int(c.group(2) or 0), c.group(3))
    if hm is None or hm[0] > 23 or hm[1] > 59:
        return None, part, end
    return (_hour(hm[0], hm[2], part), hm[1]), part, end


def _say(at: _dt.datetime, base: _dt.datetime) -> str:
    """ "today at 15:00", "tomorrow at 9:00", "Fri 2 Jan at 15:00"."""
    clock = "%d:%02d" % (at.hour, at.minute)
    if at.date() == base.date():
        return ("tonight" if at.hour >= 17 else "today") + " at " + clock
    if at.date() == base.date() + _dt.timedelta(days=1):
        return "tomorrow at " + clock
    return at.strftime("%a %d %b").replace(" 0", " ") + " at " + clock


def _strip(t: str, spans: List[Tuple[int, int]]) -> str:
    merged: List[List[int]] = []
    for a, b in sorted(x for x in spans if x[1] > x[0]):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    out = t
    for a, b in reversed(merged):
        out = out[:a] + " " + out[b:]
    out = re.sub(r"\s{2,}", " ", out)
    out = re.sub(r"^[\s,;:\-\u2014]+|[\s,;:\-\u2014]+$", "", out)
    out = re.sub(r"^(?:at|on|by|in)\s+(?=\d)", "", out)
    return out[:1].upper() + out[1:] if out else out


def when(text: str, now: Optional[float] = None) -> Optional[dict]:
    """The time words in ``text`` → ``{"when", "schedule", "prompt", "due"}``
    (``schedule``: ``{"once": "YYYY-MM-DDTHH:MM"}``, ``{"cron"}`` or
    ``{"at", "days"}``; ``due``: the first run, local "YYYY-MM-DDTHH:MM"),
    ``{"unclear": phrase}`` for a time that can't be read, or None when it
    says no time. "next week" without a day is Monday at 9:00. A time
    already past today moves on a day; "at 9" alone is no time ("look at 3
    tests")."""
    t = str(text or "")
    base = _dt.datetime.fromtimestamp(time.time() if now is None else now).replace(
        second=0, microsecond=0
    )
    m = _UNCLEAR_RE.search(t)
    if m and not _EVERY_RE.search(t):
        return {"unclear": m.group(0)}
    if _PAST_RE.search(t) and not _EVERY_RE.search(t):
        return None
    m = _EVERY_RE.search(t)
    if m:
        unit = (m.group("unit") or m.group("plural") or "").lower()
        hm, part, end = _clock_after(t, m.end())
        if hm is None:
            p = (
                part
                or (unit if unit in _PART_AT else "")
                or ("night" if unit == "night" else "")
            ).lower()
            hm = (_PART_AT.get(p, 9), 0)
        h, mi = hm
        clock = "%d:%02d" % (h, mi)
        hhmm = "%02d:%02d" % (h, mi)
        if unit in _DAYS:
            dn = (_DAYS.index(unit) + 1) % 7
            sched, say = {"cron": "%d %d * * %d" % (mi, h, dn)}, "%ss at %s" % (
                unit.capitalize(),
                clock,
            )
        elif unit == "weekday":
            sched, say = {"at": hhmm, "days": "weekdays"}, "Every weekday at " + clock
        elif unit == "week":
            sched, say = {"cron": "%d %d * * 1" % (mi, h)}, "Mondays at " + clock
        elif unit == "month":
            sched, say = {
                "cron": "%d %d 1 * *" % (mi, h)
            }, "The 1st of each month at " + clock
        else:
            sched, say = {"at": hhmm, "days": "daily"}, "Every day at " + clock
        return {
            "when": say,
            "schedule": sched,
            "prompt": _strip(t, [(m.start(), max(end, m.end()))]),
            "due": "",
        }

    def once(at: _dt.datetime, spans) -> dict:
        return {
            "when": "Once " + _say(at, base),
            "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
            "prompt": _strip(t, spans),
            "due": at.strftime("%Y-%m-%dT%H:%M"),
        }

    m = _IN_RE.search(t)
    if m and not (
        not t[: m.start()].strip()
        or re.search(r"[,:;\-\u2014]\s*$", t[: m.start()])
        or (not t[m.end() :].strip(" .!") and re.search(r",\s*$", t[: m.start()]))
    ):
        m = None  # "the link should expire in 15 minutes": how long, not when
    if m:
        n = _NUM.get(m.group("n").lower().replace("  ", " "))
        n = float(m.group("n")) if n is None else n
        u = m.group("u").lower()
        delta = (
            _dt.timedelta(minutes=n)
            if u.startswith("min")
            else (
                _dt.timedelta(hours=n)
                if u.startswith("h")
                else (
                    _dt.timedelta(days=n)
                    if u.startswith("d")
                    else _dt.timedelta(weeks=n)
                )
            )
        )
        at = base + delta
        if delta >= _dt.timedelta(days=1):
            hm, part, _e = _clock_after(t, m.end())
            at = at.replace(hour=hm[0] if hm else 9, minute=hm[1] if hm else 0)
        return once(at, [m.span()])
    m = _TOMORROW_RE.search(t)
    if m:
        w = re.sub(r"\s+", " ", m.group("w").lower())
        if w in ("later today", "end of day", "end of the day", "eod"):
            return (
                {"unclear": m.group(0)}
                if w == "later today"
                else once(
                    max(
                        base + _dt.timedelta(minutes=1), base.replace(hour=17, minute=0)
                    ),
                    [m.span()],
                )
            )
        hm, part, end = _clock_after(t, m.end())
        if w == "tonight":
            part = part or "tonight"
        elif w.startswith("this "):
            part = w[5:]
        if hm is None:
            if w == "today":
                return None  # "today" alone: work for now, said casually
            hm = (_PART_AT.get(part, 21 if part == "tonight" else 9), 0)
        day = base.date() + _dt.timedelta(
            days=1 if w in ("tomorrow", "tmrw", "tmr") else 0
        )
        at = _dt.datetime(day.year, day.month, day.day, hm[0], hm[1])
        if at <= base and w not in ("tomorrow", "tmrw", "tmr"):
            at += _dt.timedelta(days=1)
        return once(at, [(m.start(), end), _clock_span(t)])
    m = _NEXT_WEEK_RE.search(t)
    day_m = _WEEKDAY_RE.search(t)
    if day_m and _day_meant(t, day_m):
        name = day_m.group("day").lower()
        name = (
            _DAY_ABBR.get(
                name[:5], _DAY_ABBR.get(name[:4], _DAY_ABBR.get(name[:3], name))
            )
            if name not in _DAYS
            else name
        )
        pre = (day_m.group("pre") or "").lower()
        hm, part, end = _clock_after(t, day_m.end())
        if hm is None:
            hm = (_PART_AT.get(part, 9), 0)
        ahead = (_DAYS.index(name) - base.weekday()) % 7
        at = (base + _dt.timedelta(days=ahead)).replace(hour=hm[0], minute=hm[1])
        if at <= base:
            at += _dt.timedelta(days=7)
        if pre == "next" or (m and m.start() > day_m.start()):
            # "next friday": the one in next week
            monday = base.date() + _dt.timedelta(days=7 - base.weekday())
            if at.date() < monday:
                at += _dt.timedelta(days=7)
        spans = [(day_m.start(), end)]
        if m:
            spans.append(m.span())
        return once(at, spans + [_clock_span(t)])
    if m:
        w = m.group(0).lower()
        hm, part, end = _clock_after(t, m.end())
        if "weekend" in w:
            ahead = (5 - base.weekday()) % 7 or (7 if w.startswith("next") else 0)
            day = base.date() + _dt.timedelta(days=ahead)
        else:
            day = base.date() + _dt.timedelta(days=7 - base.weekday())
        if hm is None:
            hm = (_PART_AT.get(part, 9), 0)
        at = _dt.datetime(day.year, day.month, day.day, hm[0], hm[1])
        if at <= base:
            at += _dt.timedelta(days=7)
        return once(at, [(m.start(), end), _clock_span(t)])
    m = _ON_DATE_RE.search(t)
    if m:
        d = int(m.group("d") or m.group("d2") or m.group("d3"))
        mon = (m.group("mon") or m.group("mon2") or m.group("mon3") or "").lower()
        if not 1 <= d <= 31:
            return None
        hm, part, end = _clock_after(t, m.end())
        if hm is None:
            hm = (_PART_AT.get(part, 9), 0)
        try:
            if mon:
                mi = next(i for i, x in enumerate(_MONTHS) if x.startswith(mon[:3])) + 1
                at = _dt.datetime(base.year, mi, d, hm[0], hm[1])
                if at <= base:
                    at = at.replace(year=base.year + 1)
            else:
                at = _dt.datetime(base.year, base.month, d, hm[0], hm[1])
                if at <= base:
                    y, mo = (
                        (base.year + 1, 1)
                        if base.month == 12
                        else (base.year, base.month + 1)
                    )
                    at = _dt.datetime(y, mo, d, hm[0], hm[1])
        except ValueError:
            return {"unclear": m.group(0)}
        return once(at, [(m.start(), end), _clock_span(t)])
    return None


def _clock_span(t: str) -> Tuple[int, int]:
    """Where a clock with am/pm stands in ``t`` (to take it off the task)."""
    c = re.search(
        r"(?:\b(?:at|@|around|by)\s+)?\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b", t, re.I
    )
    return c.span() if c else (0, 0)


def _day_meant(t: str, m: "re.Match") -> bool:
    """A weekday that is a time ("on friday", "friday at 3pm", "next tue",
    "…, friday"), not a name in a task ("the friday report")."""
    if m.group("pre"):
        return True
    after = t[m.end() :]
    if re.match(
        r"\s*(?:at\b|@|morning|afternoon|evening|night|,|\d{1,2}\s*(?:am|pm)|$)",
        after,
        re.I,
    ):
        return True
    before = t[: m.start()]
    if not before.strip() or re.search(r"[,:;\-\u2014]\s*$", before):
        return not re.match(r"\s*'?s\b", after)
    return False


# --------------------------------------------------------------------------- #
# The one decision
# --------------------------------------------------------------------------- #
def kind_of(
    text: str,
    rows: List[dict],
    *,
    strong=None,
    projects: Iterable[str] = (),
    explicit: bool = False,
    now: Optional[float] = None,
) -> Optional[dict]:
    """The kind of ``text`` among steps 1–6 → ``{"kind", …}``, or None (a
    name, an answer, shared words or new work decide it).

    ``rows``: the sessions (remote ones too, ``computer::name``);
    ``strong(text)``: the one session whose task shares strong words with
    the text, or None; ``explicit``: the words address a session themselves
    ("@x …", "tell x …", "x: …"), so a question in them is for it, not the
    app nor its status."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    cmd = command(t, rows)
    if cmd is not None:
        return dict(cmd, kind="command")
    if not explicit and asks_help(t, rows, projects):
        return {"kind": "help"}
    if not explicit:
        row = asks_status(t, rows, strong or (lambda _t: None))
        if row is not None:
            return {"kind": "status", "title": _title(row)}
    what = remind(t)
    if what is not None:
        got = when(what, now) or when(t, now)
        if got and got.get("unclear"):
            return {
                "kind": "remind",
                "text": what or t,
                "due": "",
                "when": "",
                "unclear": got["unclear"],
            }
        if got:
            return {
                "kind": "remind",
                "text": got["prompt"] or what or t,
                "due": got["due"] or "",
                "when": got["when"],
            }
        return {"kind": "remind", "text": what or t, "due": "", "when": ""}
    cue = idea(t)
    if cue is not None:
        return {"kind": "idea", "cue": cue}
    got = when(t, now)
    if got is not None and "once" not in got.get("schedule", {"once": 1}):
        cue = _EVERY_RE.search(t)
        if cue and _BUILDS_RE.match(t[: cue.start()]):
            got = None  # "write a script that backs up the db every night"
    if got is not None:
        if got.get("unclear"):
            return {"kind": "schedule", "unclear": got["unclear"]}
        return dict(got, kind="schedule")
    return None
