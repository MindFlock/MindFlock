"""Start right: how big is the request, and for a feature, the interview way
(docs/flights.md "Start right", docs/web-ui.md "Home › Start right").

When work starts from Home's field or from a ticket, :func:`size` decides
whether the words ask for a **small fix** (it just starts, as before) or a
**feature** (it is offered the fuller way). The decision is rules over the
words: no model, no disk, well under a millisecond. Its reason is one line
that can be shown under the offer: "This looks like a feature: a new screen
and a setting".

The fuller way rides on what already exists:

1. the Dispatch piece's own Undo grace is the offer ("Just start" skips it);
   when the grace ends with no answer, the default for the size happens: a
   feature's piece keeps waiting, now as a short **interview** (at most
   :data:`QUESTIONS`, each with picks and a free line, "Skip the rest" at any
   question), and a small one starts;
2. the answers become three **notes** (what it is for, how it looks, what
   must stay safe), shown for one Yes and kept per repository
   (:func:`keep_notes`);
3. the session starts on the built-in route :data:`ROUTE_ID`
   (``core.flights``): the agent writes its checks first, a test stop sees
   them fail, the agent builds, the route's existing review stop has a
   second agent review, and a last stop writes the page that shows it
   working (:data:`PROOF_FILE`), linked from the start's line in Home.

Never blocking: an interview nobody answers starts by itself after
:data:`INTERVIEW_WAIT_S` (2 minutes), with notes written from what it has,
and says so on its leg (:data:`LATE_WORDS`); the questions left stay on the
leg, and each answer given later is typed to the running agent
(:func:`late_answer`). Undo works the whole time it waits.

The state lives on the piece as ``piece["start"]`` (``routes/dispatch.py``
reads and writes it under the store's lock); this module only computes.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Dict, List, Optional, Tuple

#: The built-in route the fuller way flies (defined in core.flights).
ROUTE_ID = "builtin:startright"
ROUTE_NAME = "Start right"

#: How long an opened interview (or the notes waiting for Yes) waits for the
#: person before the work starts by itself with what it has.
# MINDFLOCK_INTERVIEW_WAIT_S: a journey test's shorter wait (the e2e run
# waited the two minutes out in real time); unset, two minutes.
INTERVIEW_WAIT_S = float(os.environ.get("MINDFLOCK_INTERVIEW_WAIT_S") or 120.0)

#: The page the route's last stop writes in the session's worktree
#: (``.mindflock_*`` is ignored by git and allowed by every fence).
PROOF_FILE = os.path.join(".mindflock_proof", "index.html")

SMALL = "small"
FEATURE = "feature"

#: How a person steered one start: ``auto`` (MindFlock decides), ``just``
#: (Just start: never the interview), ``full`` (Plan it first: always it).
WAYS = ("auto", "just", "full")

#: Where a start is: the offer (inside the Undo grace), the interview, the
#: notes waiting for Yes.
STEPS = ("offer", "asking", "notes")

# --------------------------------------------------------------------------- #
# Sizing
# --------------------------------------------------------------------------- #
_NUM = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
}
_WORD_OF = {1: "a", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}

#: The parts a feature is made of: (kind, noun pattern, singular, plural).
_PARTS: Tuple[Tuple[str, str, str, str], ...] = (
    (
        "screen",
        r"(?:page|screen|view|dashboard|panel|tab|dialog|modal|wizard|form|"
        r"site|table)s?",
        "screen",
        "screens",
    ),
    (
        "setting",
        r"(?:setting|settings|option|toggle|preference|preferences)",
        "setting",
        "settings",
    ),
    (
        "endpoint",
        r"(?:endpoint|api|webhook|webhooks|integration|integrate|sync)s?",
        "connection",
        "connections",
    ),
    (
        "look",
        r"(?:(?:dark|light|night|high[ -]contrast) mode|themes?|theming)",
        "new look",
        "new looks",
    ),
    (
        "flow",
        r"(?:flow|onboarding|sign(?:ing)?[ -]?in|log(?:ging)?[ -]?in|"
        r"authentication|checkout|export|import|search|notifications?|"
        r"audit log|command palette|workspaces?|calendars?|reordering|"
        r"comments?|scheduling|offline|archive|meter|status page|log)",
        "new flow",
        "new flows",
    ),
)

#: A verb that makes something new, at the start of the request.
_MAKE_RE = re.compile(
    r"^(?:(?:please|pls|can you|could you|we need|i(?:'d| would) like|"
    r"i want|let'?s|ok|so)\s+)*"
    r"(?:add|build|create|implement|introduce|support|design|redesign|"
    r"we need (?:a|an)|i need (?:a|an)|"
    r"integrate|make|let|allow|enable|set up|setup|a way to|way to|"
    r"users can|people can|guests can)\b",
    re.I,
)
#: "a new X", "a way to", "users can": new behaviour said in other words.
_NEW_RE = re.compile(
    r"\b(?:a new|new (?:setting|page|screen|flow|feature|option)|a way to|"
    r"users? can|people can|guests? can|let (?:users|people|guests|me)|"
    r"allow (?:users|people|guests)|feature|from scratch|end to end|"
    r"so (?:that )?(?:users|people|posts|we))\b",
    re.I,
)
#: Words of a fix anywhere: something is wrong.
_FIX_RE = re.compile(
    r"\b(?:fix(?:es|ed)?|typo|spelling|crash(?:es)?|broken|bug|errors?|"
    r"fail(?:s|ing)?|flaky|wrong|misaligned|off by one|null check|unreadable|"
    r"loses|double space|why does|why is|500)\b",
    re.I,
)
#: Verbs of one small change, counted only when they open the request
#: ("document the flag"; not "comment on a document").
_FIX_LEAD_RE = re.compile(
    r"^(?:(?:please|pls|can you|could you|just)\s+)*"
    r"(?:rename|bump|upgrade|pin|revert|run the linter|lint|format|remove|"
    r"delete|hide|increase|decrease|move|document|update|change|"
    r"make the \w+(?: \w+)? (?:a bit )?(?:bigger|smaller))\b",
    re.I,
)
#: The person saying it is small: "just the button", "the theme already
#: exists", "nothing else", "a quick tweak". Unsure errs small.
_SAYS_SMALL_RE = re.compile(
    r"\b(?:just (?:the|a|one)|only (?:the|a|one)|already (?:exists?|there|has|have|in)|"
    r"nothing else|nothing more|a quick|quick (?:fix|tweak|change)|tiny|one-line|one line change)\b",
    re.I,
)
#: A ticket type or label that says what kind of work it is.
_TICKET_FEATURE = {"story", "feature", "epic", "enhancement", "new feature"}
_TICKET_SMALL = {"bug", "chore", "deps", "dependencies", "copy", "typo", "defect"}


def _words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9][a-z0-9'-]*", str(text or "").lower())


#: A screen named as the place the work goes ("a spinner to the dashboard",
#: "the typo on the pricing page"): where, not a screen to make. Screens
#: only: "book a slot from our calendar" names the calendar to build.
_PLACE_RE = re.compile(
    r"\b(?:to|on|in|into|onto|at|from|under|inside)\s+"
    r"(?:the|this|that|our|my|your|its|their)\s+(?:[\w-]+\s+)?$"
)


#: A part's noun naming another thing, not a part to make: before a small
#: piece of a screen ("the export button", "a log line": the button, the
#: line), or after "the / this / our" before another word ("the sync job",
#: an existing job). "build the search page" still has its page.
_SMALL_THING_RE = re.compile(
    r"^\s+(?:button|buttons|line|lines|label|labels|link|links|icon|icons|"
    r"message|messages|text|column|columns|field|fields|entry|entries|badge|"
    r"tooltip|placeholder|spinner|banner|count|counter|title|heading|row|rows)\b"
)
_THE_RE = re.compile(r"\b(?:the|this|that|our|my|your|its|their)\s+$")
_NEXT_WORD_RE = re.compile(r"^\s+(?!and\b|or\b|to\b|for\b|with\b|in\b|on\b)[a-z][\w-]*")


def _names_another(low: str, start: int, end: int) -> bool:
    """The noun at ``low[start:end]`` names another thing (see above)."""
    after = low[end : end + 24]
    if _SMALL_THING_RE.match(after):
        return True
    return bool(
        _THE_RE.search(low[max(0, start - 8) : start]) and _NEXT_WORD_RE.match(after)
    )


def _parts(text: str) -> Dict[str, int]:
    """``{kind: how many}`` of the parts the words name ("three screens and
    a new setting" → screen 3, setting 1). A screen named only as where the
    work goes ("add a loading spinner to the dashboard") is not counted."""
    low = str(text or "").lower()
    out: Dict[str, int] = {}
    for kind, noun, _one, _many in _PARTS:
        # Whole words only: "acme-api" is a name, not an API.
        found = re.finditer(r"(?:\b(\w+)\s+)?(?<![\w/-])(" + noun + r")(?![\w-])", low)
        hits = [
            (m.group(1), m.group(2))
            for m in found
            if (
                kind != "screen"
                or not _PLACE_RE.search(low[max(0, m.start(2) - 40) : m.start(2)])
            )
            and not _names_another(low, m.start(2), m.end(2))
        ]
        if not hits:
            continue
        n = 0
        for before, _w in hits:
            n = max(n, _NUM.get(before, 0))
        out[kind] = max(n, len(hits))
    # "list, search, disable and change roles": a list of things it does.
    items = len(re.findall(r",", low)) + len(re.findall(r"\band\b", low))
    lines = len([l for l in str(text or "").splitlines() if l.strip()])
    if items >= 2 or lines >= 3:
        out["many"] = max(items + 1, lines)
    return out


def _part_words(parts: Dict[str, int]) -> str:
    """ "a new screen and a setting", "three screens", "four parts"."""
    said: List[str] = []
    for kind, _noun, one, many in _PARTS:
        n = parts.get(kind, 0)
        if not n:
            continue
        if n == 1:
            said.append(("a " if one[0] not in "aeiou" else "an ") + one)
        else:
            said.append("%s %s" % (_WORD_OF.get(n, str(n)), many))
    if not said and parts.get("many"):
        n = parts["many"]
        return "%s parts" % _WORD_OF.get(n, str(n))
    if len(said) > 2:
        said = said[:2]
    return " and ".join(said)


def size(text: str, ticket: Optional[dict] = None) -> dict:
    """How big the request is → ``{size, why, score, ms}``.

    ``size`` is :data:`SMALL` or :data:`FEATURE`; ``why`` the one line shown
    under the offer. ``ticket`` (``{type, labels}``) is a tracker's own
    word for the work and counts for more than the title. Pure: no model,
    no disk."""
    t0 = time.perf_counter()
    raw = " ".join(str(text or "").split())
    low = raw.lower()
    words = _words(raw)
    parts = _parts(raw)
    score = 0.0
    made = bool(_MAKE_RE.search(low))
    if made:
        score += 2
    if _NEW_RE.search(low):
        score += 1.5
    named = sum(v for k, v in parts.items() if k != "many")
    score += min(3.0, named * 1.0)
    if parts.get("many", 0) >= 3:
        score += 1
    if len(words) > 18:
        score += 1
    if len(words) <= 4 and not named:
        score -= 1
    fixes = len(_FIX_RE.findall(low)) + (1 if _FIX_LEAD_RE.search(low) else 0)
    score -= 2.5 * min(2, fixes)
    if _SAYS_SMALL_RE.search(low):
        score -= 2.5
    if low.rstrip().endswith("?") or re.match(r"^(?:why|how|what|where)\b", low):
        score -= 3
    if ticket:
        kinds = {str(ticket.get("type") or "").lower()} | {
            str(l).lower() for l in (ticket.get("labels") or []) if l
        }
        if kinds & _TICKET_FEATURE:
            score += 2.5
        if kinds & _TICKET_SMALL:
            score -= 3
        # A ticket is planned work: it leans to the fuller way.
        score += 1
    big = score >= 2.5
    if big:
        what = _part_words(parts)
        if not what:
            what = "it adds something new" if made else "it asks for new behaviour"
        why = "This looks like a feature: " + what
    else:
        why = "This looks like a small fix"
        if fixes:
            why += ": one thing to change"
    return {
        "size": FEATURE if big else SMALL,
        "why": why,
        "score": round(score, 2),
        "ms": round((time.perf_counter() - t0) * 1000.0, 3),
    }


# --------------------------------------------------------------------------- #
# The interview
# --------------------------------------------------------------------------- #
#: At most five questions, one thing asked in each; each has picks and a
#: free line. ``note`` says which of the three notes the answer feeds. Two
#: sets, picked from what the sizer saw (:func:`asks_for`): work that shows
#: something (a screen, a setting, a new look, or nothing said) is asked how
#: it should look; work behind the scenes (a webhook, a sync, an export with
#: no screen) is asked what should happen when it fails.
_FOR = {
    "id": "for",
    "ask": "Who is it for?",
    "picks": ["Me, for my own work", "My team", "Everyone who uses it"],
    "note": "for",
}
_SAFE = {
    "id": "safe",
    "ask": "What must stay safe?",
    "picks": [
        "People's data and settings",
        "Everything that works today",
        "Nothing special",
    ],
    "note": "safe",
}
_DONE = {
    "id": "done",
    "ask": "How will we know it works?",
    "picks": [
        "Its tests pass",
        "A page shows it working",
        "I try it myself",
    ],
    "note": "for",
}
QUESTIONS: Tuple[dict, ...] = (
    _FOR,
    {
        "id": "look",
        "ask": "How should it look?",
        "picks": [
            "Like the rest of the app",
            "A new screen of its own",
            "A small addition to a screen that exists",
        ],
        "note": "look",
    },
    _SAFE,
    _DONE,
)
#: Work with no screen: what it does when something goes wrong is its look.
WORK_QUESTIONS: Tuple[dict, ...] = (
    _FOR,
    {
        "id": "fails",
        "ask": "What should happen when it fails?",
        "picks": [
            "Try again, then tell someone",
            "Stop and tell me",
            "Write it to the log and carry on",
        ],
        "note": "look",
    },
    _SAFE,
    _DONE,
)
#: Which set a start is asked (``start["asks"]``).
ASKS = {"look": QUESTIONS, "work": WORK_QUESTIONS}

#: Words of work behind the scenes; with no screen named, it is asked the
#: :data:`WORK_QUESTIONS`.
_WORK_RE = re.compile(
    r"\b(?:webhooks?|api|apis|endpoints?|integrat\w*|sync\w*|jobs?|cron|queues?|"
    r"exports?|imports?|notif\w*|e-?mails?|emailed|slack|retr(?:y|ies)|"
    r"migrations?|workers?|backend|server|database|db|cache|caching|"
    r"backups?|pipeline|batch|events?|logs?|logging|metrics?)\b",
    re.I,
)


def asks_for(text: str) -> str:
    """The question set for ``text`` (a key of :data:`ASKS`): ``work`` when
    the words are about work behind the scenes and name nothing a person
    sees, else ``look``."""
    parts = _parts(text)
    if parts.get("screen") or parts.get("setting") or parts.get("look"):
        return "look"
    return "work" if _WORK_RE.search(str(text or "")) else "look"


def _set(asks: Optional[str]) -> Tuple[dict, ...]:
    return ASKS.get(str(asks or ""), QUESTIONS)


FREE_MAX = 400


def question(i: int, asks: Optional[str] = None) -> Optional[dict]:
    """The ``i``-th question of the ``asks`` set as a page draws it, or None
    past the last."""
    qs = _set(asks)
    if not 0 <= i < len(qs):
        return None
    q = qs[i]
    return {
        "id": q["id"],
        "ask": q["ask"],
        "picks": list(q["picks"]),
        "n": i + 1,
        "of": len(qs),
    }


def _clean(text) -> str:
    return " ".join(str(text or "").split())[:FREE_MAX]


def notes(
    text: str, answers: Dict[str, str], asks: Optional[str] = None
) -> Dict[str, str]:
    """The three notes, written from the request and the answers: what it is
    for, how it looks, what must stay safe. A question left unanswered is
    written from the request alone ("the agent decides, and says so"). For
    work behind the scenes (``asks`` ``work``) how it looks is what it does
    when it fails."""
    a = {k: _clean(v) for k, v in (answers or {}).items() if _clean(v)}
    req = _clean(text)[:200]
    for_ = "%s." % req.rstrip(".")
    if a.get("for"):
        for_ += " For: %s." % a["for"].rstrip(".")
    if a.get("done"):
        for_ += " Done when: %s." % a["done"].rstrip(".")
    if asks == "work":
        look = "No new screen. When it fails: %s." % (
            a["fails"].rstrip(".")
            if a.get("fails")
            else "the agent decides and says why"
        )
    elif a.get("look"):
        look = "%s." % a["look"].rstrip(".")
    else:
        look = "Like the rest of the app; the agent decides and says why."
    safe = (
        "%s." % a["safe"].rstrip(".")
        if a.get("safe")
        else "Everything that works today keeps working."
    )
    if "nothing special" in safe.lower():
        safe = "Nothing special beyond what works today."
    return {"for": for_, "look": look, "safe": safe}


NOTE_TITLES = (
    ("for", "What it is for"),
    ("look", "How it looks"),
    ("safe", "What must stay safe"),
)


#: On a leg that started by itself before the questions were answered.
LATE_WORDS = "Started without the notes: answer any time and the agent is told"


def first_prompt(text: str, kept: Dict[str, str], late: bool = False) -> str:
    """The session's first prompt on the fuller way: the request, the three
    notes, and the first stop of the route (write the checks, not yet the
    feature). ``late``: it started before the person answered, so answers
    may still come while the agent works."""
    lines = [str(text or "").strip(), "", "Three notes for this work:"]
    for key, title in NOTE_TITLES:
        lines.append("- %s: %s" % (title, kept.get(key) or ""))
    if late:
        lines += [
            "",
            "The person has not answered the questions behind these notes "
            "yet. Their answers may arrive while you work: when one does, "
            "take it into the notes and the checks.",
        ]
    lines += [
        "",
        "First write the checks for this, before the feature: tests (or a "
        "script) that say what working means, following the notes. Run them "
        "and see them fail, then stop; MindFlock's route tells you when to "
        "build it. Do not build the feature yet.",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The state on a piece (``piece["start"]``)
# --------------------------------------------------------------------------- #
def fresh(text: str, ticket: Optional[dict] = None) -> dict:
    """The ``start`` a new piece carries: its size and the offer step."""
    got = size(text, ticket)
    return {
        "size": got["size"],
        "why": got["why"],
        "way": "auto",
        "step": "offer",
        "q": 0,
        "answers": {},
        "asks": asks_for(text),
    }


def wants_interview(st: Optional[dict]) -> bool:
    """Whether this start goes the fuller way: a feature not told Just
    start, or anything told Plan it first."""
    if not isinstance(st, dict):
        return False
    way = st.get("way") or "auto"
    if way == "just":
        return False
    return way == "full" or st.get("size") == FEATURE


def opens_now(st: Optional[dict]) -> bool:
    """At the end of the Undo grace: whether the interview opens instead of
    the work starting (the default for a feature)."""
    return wants_interview(st) and (st or {}).get("step") == "offer"


def open_interview(st: dict) -> dict:
    st["step"] = "asking"
    st["q"] = 0
    st.setdefault("answers", {})
    return st


def answer(st: dict, qid: str, text: str, request: str = "") -> dict:
    """The answer to the current question; the next one, or the notes after
    the last. A question id that is not the current one is refused."""
    q = question(int(st.get("q") or 0), st.get("asks"))
    if st.get("step") != "asking" or q is None:
        raise ValueError("There is no question waiting.")
    if qid and qid != q["id"]:
        raise ValueError("That question was already answered.")
    said = _clean(text)
    if said:
        st.setdefault("answers", {})[q["id"]] = said
    st["q"] = int(st.get("q") or 0) + 1
    if question(st["q"], st.get("asks")) is None:
        to_notes(st, request)
    return st


def to_notes(st: dict, text: str) -> dict:
    st["step"] = "notes"
    st["notes"] = notes(text, st.get("answers") or {}, st.get("asks"))
    return st


def full_way(st: Optional[dict]) -> bool:
    """When the piece is finally sent: whether it starts on the route."""
    if not isinstance(st, dict) or (st.get("way") == "just"):
        return False
    return st.get("step") in ("asking", "notes") or wants_interview(st)


def final_notes(st: dict, text: str) -> Dict[str, str]:
    kept = st.get("notes")
    if isinstance(kept, dict) and kept.get("for"):
        return kept
    return notes(text, st.get("answers") or {}, st.get("asks"))


def is_late(st: Optional[dict], piece: dict) -> bool:
    """It started on the route by itself while a question was still open
    (Yes always moves it to the notes first): the questions left stay on
    its leg, answered into the running session."""
    res = piece.get("result") or {}
    return (
        isinstance(st, dict)
        and piece.get("state") != "waiting"
        and bool(res.get("start_right"))
        and st.get("step") == "asking"
        and question(int(st.get("q") or 0), st.get("asks")) is not None
    )


def late_answer(st: dict, qid: str, text: str, request: str = "") -> str:
    """An answer given after it started (:func:`is_late`): recorded as
    :func:`answer` does → the words typed to the running agent ("" when
    there is nothing to tell: an empty answer). After the last question the
    three notes go with it."""
    q = question(int(st.get("q") or 0), st.get("asks"))
    answer(st, qid, text, request)
    said = _clean(text)
    lines = []
    if said and q:
        lines.append(
            "An answer to a question behind your notes (%d of %d). %s %s"
            % (q["n"], q["of"], q["ask"], said)
        )
    if st.get("step") == "notes":
        lines.append("The three notes now read:")
        n = st.get("notes") or {}
        for key, title in NOTE_TITLES:
            lines.append("- %s: %s" % (title, n.get(key) or ""))
    if lines:
        lines.append("Take this into the notes and the checks; carry on.")
    return "\n".join(lines)


def leg_view(
    st: Optional[dict], piece: dict, now: Optional[float] = None
) -> Optional[dict]:
    """What the page draws for a start under its leg, or None (no start, or
    a small one nobody steered: nothing new on screen)."""
    if not isinstance(st, dict):
        return None
    now = time.time() if now is None else now
    state = str(piece.get("state") or "")
    step = st.get("step") or "offer"
    out = {
        "size": st.get("size") or SMALL,
        "why": st.get("why") or "",
        "way": st.get("way") or "auto",
        "step": step,
        "questions": len(_set(st.get("asks"))),
    }
    if state != "waiting":
        res = piece.get("result") or {}
        if not res.get("start_right"):
            return None
        out["step"] = "started"
        out["route"] = ROUTE_NAME
        out["session"] = str(res.get("session") or "")
        if is_late(st, piece):
            out["late"] = True
            out["words"] = LATE_WORDS
            out["question"] = question(int(st.get("q") or 0), st.get("asks"))
        return out
    if step == "offer":
        if not wants_interview(st):
            return None
        return out
    goes = float(piece.get("goes_at") or 0)
    out["starts_in"] = max(0, int(round(goes - now)))
    if step == "asking":
        out["question"] = question(int(st.get("q") or 0), st.get("asks"))
    elif step == "notes":
        n = st.get("notes") or {}
        out["notes"] = [
            {"key": k, "title": t, "text": str(n.get(k) or "")} for k, t in NOTE_TITLES
        ]
    return out


# --------------------------------------------------------------------------- #
# A detail sent while it waits: it joins the waiting start
# --------------------------------------------------------------------------- #
#: The most details one waiting start takes.
DETAILS_MAX = 10


def is_waiting_start(piece: Optional[dict]) -> bool:
    """A piece that waits as a start that is not just starting: a feature's
    offer, its interview, its notes (or anything told Plan it first). It is
    a place a detail about the same work goes (routes/dispatch.py
    ``_to_waiting_starts``), never a reason for a second session."""
    if not isinstance(piece, dict) or piece.get("state") != "waiting":
        return False
    to = piece.get("to") or {}
    if to.get("kind") not in ("new", "ticket") or to.get("device"):
        return False
    st = piece.get("start")
    if not isinstance(st, dict) or st.get("way") == "just":
        return False
    return st.get("step") in ("asking", "notes") or wants_interview(st)


def join_detail(st: dict, text: str, key: str) -> None:
    """Keep a detail on the waiting start ``st`` under ``key`` (the detail's
    own token): it goes into the first prompt when it starts
    (:func:`with_details`)."""
    said = _clean(text)
    if not said:
        return
    rows = [d for d in st.get("details") or [] if isinstance(d, dict)]
    rows.append({"text": said, "key": str(key)})
    st["details"] = rows[-DETAILS_MAX:]


def drop_detail(st: dict, key: str) -> bool:
    """Take back the detail kept under ``key`` → whether it was there."""
    rows = [d for d in st.get("details") or [] if isinstance(d, dict)]
    kept = [d for d in rows if d.get("key") != str(key)]
    st["details"] = kept
    return len(kept) != len(rows)


def with_details(text: str, st: Optional[dict]) -> str:
    """The request with the details sent while it waited, as the agent reads
    it ("" details: ``text`` unchanged)."""
    rows = [
        d
        for d in ((st or {}).get("details") or [])
        if isinstance(d, dict) and d.get("text")
    ]
    if not rows:
        return str(text or "")
    lines = [str(text or "").rstrip(), "", "Added while it waited to start:"]
    lines += ["- %s" % d["text"] for d in rows]
    return "\n".join(lines)


def joined_words(title: str) -> str:
    """The why on a detail that joined a waiting start."""
    return "%s has not started yet: this goes in with it." % (title or "It")


# --------------------------------------------------------------------------- #
# A route that never left its first stop
# --------------------------------------------------------------------------- #
#: How long the route's first stop may wait for its agent to begin before
#: Home's line and Needs you say so. An agent begins its first prompt in
#: seconds; a cold start (a clone, a long setup) in a minute or two.
STALL_S = 300.0


def stalled(flight: Optional[dict], now: Optional[float] = None) -> str:
    """What a Start right route whose agent has not begun its first stop
    after :data:`STALL_S` says ("<name> has not started: …"), else ""."""
    if not isinstance(flight, dict) or flight.get("plan_id") != ROUTE_ID:
        return ""
    if flight.get("state") != "running" or int(flight.get("cursor") or 0) != 0:
        return ""
    steps = flight.get("steps") or []
    if not steps:
        return ""
    ss = (flight.get("step_states") or {}).get(steps[0].get("id")) or {}
    if ss.get("state") not in ("pending", "running"):
        return ""
    detail = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
    if detail.get("worked_at"):
        return ""
    now = time.time() if now is None else now
    since = float(ss.get("since") or flight.get("started") or 0)
    if not since or now - since < STALL_S:
        return ""
    name = str(flight.get("session") or "").split("::")[-1] or "It"
    return "%s has not started: its agent has not begun the first stop in %d min" % (
        name,
        int((now - since) // 60),
    )


#: What to do about it, under the words.
STALL_HOW = (
    "Open it and look at its window: the agent may be waiting at a question, "
    "a sign-in or a trust prompt. Answer it there and the route carries on."
)


def stall_of(session: str, flights: Optional[List[dict]] = None, now=None) -> str:
    """:func:`stalled` for the unfinished route of ``session`` ("" when it
    has none, or it is under way)."""
    if not session:
        return ""
    if flights is None:
        from backend.web.core import flights as _flights

        flights = _flights.list_flights(include_finished=False)
    for f in flights or ():
        if str(f.get("session") or "") == session:
            got = stalled(f, now)
            if got:
                return got
    return ""


def stalled_cards(ctx, flights, dismissed=()) -> List[dict]:
    """A Needs you card for each stalled route (:func:`stalled`), in
    core.decisions' contract (``ctx`` is its ``_Ctx``): Open it, or stop
    the route (the session stays, as a plain session). It goes by itself
    once the agent begins."""
    from backend.web.core import decisions as D

    gone = set(dismissed or ())
    out: List[dict] = []
    for f in flights or ():
        words = stalled(f, ctx.now)
        if not words:
            continue
        title = str(f.get("session") or "")
        fid = str(f.get("id") or "")
        ss = (f.get("step_states") or {}).get(
            (f.get("steps") or [{}])[0].get("id")
        ) or {}
        since = float(ss.get("since") or f.get("started") or ctx.now)
        card = D._card(
            ctx,
            "couldnt_start",
            "stalled:%s" % fid,
            title,
            since,
            words,
            "trouble",
            yes=D._yes("Open it", "Shows its window, where the agent waits"),
            no=D._no(
                "Stop the route",
                "Ends %s here; the session stays and you work in it as usual"
                % ROUTE_NAME,
            ),
            acts={
                "yes": [D._open(title)],
                "no": [D._post("/api/flights/%s/cancel" % D._enc(fid))],
                "open": [D._open(title)],
            },
            look_at={"text": STALL_HOW},
            folds=[D._details(ctx.by_title.get(title) or {}, [("Route", ROUTE_NAME)])],
            subject=title,
        )
        if card["id"] not in gone:
            out.append(card)
    return out


# --------------------------------------------------------------------------- #
# Notes kept per repository
# --------------------------------------------------------------------------- #
_LOCK = threading.Lock()
_FILE = "start_right.json"
KEEP_MAX = 200


def store_path() -> str:
    env = os.environ.get("MINDFLOCK_START_RIGHT_FILE")
    if env:
        from backend.config.home_guard import guard

        return guard(env, "start right notes")
    from backend.config.config import GetConfigDir

    return os.path.join(GetConfigDir(), _FILE)


def keep_notes(
    session: str,
    repo: str,
    text: str,
    kept: Dict[str, str],
    now: Optional[float] = None,
) -> dict:
    """Keep a start's three notes with its project (by repository), newest
    last → the record. Never raises on a bad store (it is rewritten)."""
    from backend.fsutil import atomic_write_json, read_json

    rec = {
        "at": time.time() if now is None else now,
        "session": str(session or ""),
        "repo": str(repo or ""),
        "text": _clean(text),
        "notes": {k: str(kept.get(k) or "") for k, _t in NOTE_TITLES},
    }
    with _LOCK:
        data = read_json(store_path(), {}, expect=dict) or {}
        rows = [r for r in data.get("notes") or [] if isinstance(r, dict)]
        rows.append(rec)
        data["notes"] = rows[-KEEP_MAX:]
        atomic_write_json(store_path(), data)
    return rec


def rename_session(old: str, new: str) -> int:
    """A renamed session keeps its notes: the records kept under ``old``
    name ``new`` (core.rename's registry) → records changed. The interview
    itself lives on its Dispatch piece, which Dispatch's own rename moves."""
    from backend.fsutil import atomic_write_json, read_json

    if not old or not new or old == new:
        return 0
    with _LOCK:
        path = store_path()
        if not os.path.exists(path):
            return 0
        data = read_json(path, {}, expect=dict) or {}
        n = 0
        for r in data.get("notes") or []:
            if isinstance(r, dict) and r.get("session") == old:
                r["session"] = new
                n += 1
        if n:
            atomic_write_json(path, data)
    return n


def _register_rename() -> None:
    """In core.rename's registry, with its file: a session's notes follow
    its rename. Registered here, where the store lives, at import (the
    server imports this module through routes/dispatch.py at boot)."""
    from backend.web.core import rename as _rename

    _rename.register("start_right_notes", rename_session, files=(_FILE,))


def kept_notes(repo: str = "", session: str = "") -> List[dict]:
    """The notes kept, newest first, for one repository or session."""
    from backend.fsutil import read_json

    with _LOCK:
        data = read_json(store_path(), {}, expect=dict) or {}
    rows = [r for r in data.get("notes") or [] if isinstance(r, dict)]
    if repo:
        rows = [r for r in rows if r.get("repo") == repo]
    if session:
        rows = [r for r in rows if r.get("session") == session]
    return list(reversed(rows))


def folder_of(row: Optional[dict]) -> str:
    """A session row's working folder: its worktree, else its folder."""
    row = row if isinstance(row, dict) else {}
    wt = row.get("worktree") if isinstance(row.get("worktree"), dict) else {}
    return str(wt.get("worktree_path") or row.get("folder") or row.get("path") or "")


def session_row(title: str) -> dict:
    """The live session row titled ``title``, {} when there is none."""
    from backend.web.core import events as _events

    for r in _events.sessions_snapshot():
        if str(r.get("title") or "") == title:
            return r
    return {}


def proof_path(folder: str) -> str:
    """The page that shows it working, in a session's folder; "" when the
    route has not written it."""
    if not folder:
        return ""
    p = os.path.join(folder, PROOF_FILE)
    if not os.path.isfile(p):
        return ""
    # A link out of the folder is not the route's page.
    base = os.path.realpath(folder)
    real = os.path.realpath(p)
    return p if real.startswith(base.rstrip(os.sep) + os.sep) else ""


def corpus_report(items: List[dict]) -> dict:
    """``{right, wrong_small_as_feature, wrong_feature_as_small, total,
    ms_mean, ms_max, misses}`` of :func:`size` over labelled items (the
    corpus in tests/fixtures/start_right_corpus.json)."""
    right = fa = fb = 0
    times: List[float] = []
    misses = []
    for it in items:
        t0 = time.perf_counter()
        got = size(it["text"], it.get("ticket"))
        times.append((time.perf_counter() - t0) * 1000.0)
        if got["size"] == it["want"]:
            right += 1
            continue
        if it["want"] == SMALL:
            fa += 1
        else:
            fb += 1
        misses.append({"text": it["text"], "want": it["want"], "score": got["score"]})
    return {
        "total": len(items),
        "right": right,
        "small_called_feature": fa,
        "feature_called_small": fb,
        "ms_mean": round(sum(times) / max(1, len(times)), 4),
        "ms_max": round(max(times or [0.0]), 4),
        "misses": misses,
    }


__all__ = [
    "ASKS",
    "FEATURE",
    "STALL_S",
    "WORK_QUESTIONS",
    "asks_for",
    "drop_detail",
    "is_waiting_start",
    "join_detail",
    "stall_of",
    "stalled",
    "stalled_cards",
    "with_details",
    "INTERVIEW_WAIT_S",
    "LATE_WORDS",
    "PROOF_FILE",
    "QUESTIONS",
    "ROUTE_ID",
    "SMALL",
    "answer",
    "corpus_report",
    "first_prompt",
    "fresh",
    "full_way",
    "keep_notes",
    "kept_notes",
    "leg_view",
    "notes",
    "open_interview",
    "opens_now",
    "question",
    "size",
    "to_notes",
    "wants_interview",
]

_register_rename()


if __name__ == "__main__":  # pragma: no cover - a person's quick look
    import sys

    path = (
        sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/start_right_corpus.json"
    )
    with open(path, encoding="utf-8") as fh:
        print(json.dumps(corpus_report(json.load(fh)["items"]), indent=2))
