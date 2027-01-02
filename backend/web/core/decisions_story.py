"""Needs you: the paragraph on every card (``story``), the same on every reader.

A card's headline says what waits, its head how long ago, each button what
it does. Its ``story`` carries only what the person can't see there: what the
work is, why it asks this now, what changes if they agree and what is risky
or can't be undone ("It is exporting invoices as CSV with a background job,
and wants to add redis as a dependency for it. That adds a new package to
the project."). No time, no "left no message", no "Yes: / No:", no sentence
that repeats the headline; one short sentence, or none, is fine. The web
stack, the corner card and the phone print it as the card's body, whole.

Where the words come from, the first that has any:

1. **the worker's report** (``last_report.summary``, a check card's
   ``summary``);
2. **the agent's own last message** before it stopped or asked — its
   transcript, read through the provider (``last_assistant_text``), never
   guessed from screen scraps when the transcript is there (the row's short
   ``last_turn`` snippet only when no transcript can be read: another
   computer's session);
3. **the task it was given** (the row's ``task``).

Every source is cleaned (:func:`clean`): no markdown signs, no file lists,
no tool noise, a key or token masked the way MindFlock masks them elsewhere
(``core.feedback.scrub``).

When neither a report nor a message is there, ONE short call to the small
helper model MindFlock uses for placing prompts (``core.prompt_router``'s
one-shot, the same "Dispatch › model" setting: none when that says
``words``), made once per card and kept. With that off too, or when it fails:
the facts in hand (the work, the agent's why, what the command changes) —
never an invented sentence.

Never waited for: :func:`attach` gives every card its paragraph at once from
what is in hand (a report, or the facts) and reads the transcript (and asks
the model) on one background thread; once a better paragraph is in,
``core.decisions.poke`` rebuilds the list and readers redraw. Kept per card
id (stable for the life of the ask), so each card is read once.

A card about work done (a stop, a review: :data:`CHANGE_KINDS`) says what
was changed — its commits and where, read from git on the same background
thread (:func:`read_change`) — instead of the task it was asked; a stop then
says what the person is deciding. The files themselves stay under the
card's Files.

``story_from`` says where it came from: ``report`` · ``reply`` · ``model`` ·
``change`` · ``facts``. ``topic`` (a few words: what the work is) is what a list row says
for a card whose state word would say nothing ("Ready to review").
"""

from __future__ import annotations

import re
import threading
import time
import contextlib
import contextvars
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional, Tuple

__all__ = [
    "CHANGE_KINDS",
    "attach",
    "change_line",
    "clean",
    "compose",
    "deciding_line",
    "read_change",
    "reset",
    "risk_line",
    "topic_of",
]

#: The most sentences taken from one source, and the most characters.
SOURCE_SENTENCES = 3
SOURCE_CHARS = 420
#: The whole paragraph's ceiling (a source is cut before this is reached).
STORY_CHARS = 900
#: How many cards' paragraphs are kept (a card's id is stable for its ask).
KEEP_MAX = 400

#: Characters of the agent's last message looked at (its tail is where it
#: says what it did or wants).
REPLY_TAIL = 6000

_FENCED_RE = re.compile(r"(^|\n)\s*(```|~~~)[^\n]*\n.*?(\n\s*\2[^\n]*|\Z)", re.S)
#: A line of tool noise: a CLI's tool-call bullets and result rails, a
#: prompt, a diff hunk.
_NOISE_RE = re.compile(
    r"^\s*(?:[⏺⎿●✻✳✶✢·│└├┌┐┘╭╮╯╰]|\$ |> |@@|\+\+\+|---\s|diff --git|"
    r"(?:Read|Bash|Edit|MultiEdit|Write|Update|Grep|Glob|Search|Task|TodoWrite|"
    r"WebFetch|WebSearch|NotebookEdit|LS)\()"
)
#: A line that is (mostly) a file: "src/app.py", "- `docs/x.md` (+12 −3)",
#: "README.md: the intro".
_FILE_LINE_RE = re.compile(
    r"^\s*(?:[-*+•]|\d+[.)])?\s*`?[\w.@~-]*(?:/[\w.@-]+)*\.[A-Za-z][\w]{0,5}`?"
    r"(?::\d+)?\s*(?:\(.*\)|[:—–-].{0,80}|[+−-]\d+.*)?$"
)
_TABLE_RE = re.compile(r"^\s*\|.*\|\s*$")
_HEADING_ONLY_RE = re.compile(r"^\s{0,3}#{1,6}\s+\S.{0,60}$")
# A sentence ends at . ! ? with any closing quotes or brackets kept on it,
# and only before what starts a new one: a question quoted inside a sentence
# ('first "Which language?" with options …') goes on (live run).
_SENTENCE_RE = re.compile(
    r"(?:(?<=[.!?])|(?<=[.!?][\"'”’)])|(?<=[.!?][\"'”’)]{2}))\s+(?=[A-Z0-9\"'“‘(\[*`])"
)
_PROCEED_RE = re.compile(
    r"\s*(?:Do you want to proceed|Would you like to proceed|Proceed)\?\s*$", re.I
)


# --------------------------------------------------------------------------- #
# Cleaning
# --------------------------------------------------------------------------- #
def _mask(text: str) -> str:
    try:
        from backend.web.core import feedback as _feedback

        return _feedback.scrub(text, paths=False)[0]
    except Exception:  # noqa: BLE001 — the masker is a stdlib module
        return text


def _strip_md(text: str) -> str:
    try:
        from backend.web.core.spoken import strip_markdown

        return strip_markdown(text)
    except Exception:  # noqa: BLE001
        return re.sub(r"\s+", " ", text).strip()


def sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE_RE.split(text or "") if s.strip()]


def _cut(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    sp = cut.rfind(" ")
    if sp > limit // 2:
        cut = cut[:sp]
    return cut.rstrip(" ,;:—–-") + "…"


def clean(
    text, max_sentences: int = SOURCE_SENTENCES, max_chars: int = SOURCE_CHARS
) -> str:
    """``text`` as plain sentences a person reads on a card: code blocks,
    tool noise, file lists, tables and bare headings dropped, markdown signs
    taken off, keys and tokens masked, at most ``max_sentences`` sentences
    and ``max_chars`` characters (cut at a word). "" when nothing is left."""
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    if not s.strip():
        return ""
    s = _FENCED_RE.sub("\n", s)
    keep: List[str] = []
    for line in s.split("\n"):
        if not line.strip():
            keep.append("")
            continue
        if _NOISE_RE.match(line) or _TABLE_RE.match(line):
            continue
        if _FILE_LINE_RE.match(line) or _HEADING_ONLY_RE.match(line):
            continue
        keep.append(line)
    # A line that ends without a stop runs into the next one as a sentence.
    joined = []
    for line in "\n".join(keep).split("\n\n"):
        line = line.strip()
        if not line:
            continue
        if not re.search(r"[.!?:…]$", line):
            line += "."
        joined.append(line)
    flat = _strip_md(" ".join(joined))
    flat = _mask(flat)
    flat = re.sub(r"\s+", " ", flat).strip()
    flat = re.sub(r"\s+([.,;:!?])", r"\1", flat)
    flat = re.sub(r"[.]{2,}(?!\.)", ".", flat).replace(":.", ".")
    picked = sentences(flat)[: max(1, max_sentences)]
    return _cut(" ".join(picked), max_chars)


def _lower_first(text: str) -> str:
    """ "Export invoices" → "export invoices" (an imperative read after "to");
    "CSV export" and "API docs" keep their capitals."""
    if len(text) > 1 and text[0].isupper() and text[1].islower():
        return text[0].lower() + text[1:]
    return text


def _end(text: str) -> str:
    text = text.strip()
    return text if not text or re.search(r"[.!?…]$", text) else text + "."


# --------------------------------------------------------------------------- #
# The parts of a paragraph
# --------------------------------------------------------------------------- #
def topic_of(row: Optional[dict], card: Optional[dict] = None) -> str:
    """What the work is, in a few words ("Export invoices as CSV with a
    background job"): a check card's title, else the session's task."""
    card = card or {}
    review = card.get("review") if isinstance(card.get("review"), dict) else {}
    row = row or {}
    for cand in (
        card.get("_topic"),
        row.get("task"),
        row.get("task_headline"),
        row.get("purpose"),
        review.get("title"),
    ):
        text = clean(cand, 1, 120)
        if text:
            return text.rstrip(".")
    return ""


#: The kinds whose builder writes the paragraph itself, from facts only it
#: holds (core.decisions_home: Home's own questions, no session behind them).
OWN_STORY = frozenset({"home_held", "home_interview", "home_confirm"})

#: The kinds whose card is the agent asking (a prompt on its screen).
_ASKS = frozenset({"permission", "choice", "question", "plan", "plan_prompt"})


def _task(row: Optional[dict]) -> str:
    row = row or {}
    return clean(row.get("task") or row.get("task_headline") or "", 2, 240).rstrip(".")


#: A MindFlock message typed into the terminal: who sent it, then its words.
_MF_MSG_RE = re.compile(
    r'^\s*\[MindFlock message \S+(?: \([^)]*\))? from session "([^"]+)"[^\]]*\]\s*',
    re.S,
)
#: The long-message notice's tail ("… (full text: call check_inbox)").
_FULL_TEXT_RE = re.compile(r"\s*…?\s*\(full text: [^)]*\)\s*$")
#: claude's summary after a compaction: a user record, never a prompt.
_CONTINUED_RE = re.compile(
    r"^\s*This session is being continued from a previous conversation", re.I
)
_PLEASE_RE = re.compile(r"^(?:please|pls|ok(?:ay)?|now|also|and|so)[,!]?\s+", re.I)


def latest_prompt(row: Optional[dict]) -> tuple:
    """``(who, text)``: the prompt this turn works on — the newest one typed
    (the row's ``last_prompt_full``, read from the transcript), else the task
    it was started with. ``who`` is the session that sent it (a MindFlock
    message, or the spawn brief: its lead), ``"you"`` for the person, ``""``
    when nobody can be named."""
    row = row or {}
    parent = str(row.get("parent") or "")
    task = str(row.get("task") or row.get("task_headline") or "")
    raw = str(row.get("last_prompt_full") or row.get("last_prompt") or "")
    if raw.strip() and not _CONTINUED_RE.match(raw):
        m = _MF_MSG_RE.match(raw)
        if m:
            who, text = m.group(1), _FULL_TEXT_RE.sub("", raw[m.end() :])
        else:
            who, text = "you", raw
            if parent and task and _norm(text)[:120] == _norm(task)[:120]:
                who = parent  # the brief MindFlock typed for its lead
        text = clean(text, 2, 240)
        if text:
            return who, text
    text = clean(task, 2, 240)
    return (parent if text else ""), text


def _is_order(text: str) -> bool:
    first = _PLEASE_RE.sub("", text).split(" ", 1)[0].lower().strip(",.:;")
    return first in _VERBS


def asked_line(row: Optional[dict]) -> str:
    """What it was last asked, as one sentence: "You asked it to fix the sum
    line." / "lead asked it to delete test/cart.test.js and run the suite."
    for an order; anything else is quoted, never glued onto a verb ("You
    asked: “the --total flag prints a sum line”.")."""
    who, text = latest_prompt(row)
    if not text:
        return ""
    if _is_order(text):
        lead = (
            "You asked it to "
            if who == "you"
            else ("%s asked it to " % who if who else "It was asked to ")
        )
        return lead + _end(_lower_first(_PLEASE_RE.sub("", text)))
    lead = (
        "You asked" if who == "you" else ("%s asked" % who if who else "It was asked")
    )
    q = text if text.endswith(("?", "!", "…")) else text.rstrip(".")
    return "%s: “%s”%s" % (lead, q, "" if q.endswith(("?", "!", "…")) else ".")


#: First words read as an order ("Export invoices…" → "exporting invoices…").
_VERBS = frozenset(
    """add adjust audit build bump change check clean configure convert create
    cut debug delete deploy design document draft drop explore export extract
    find fix generate get give handle hook implement improve install
    investigate keep let look make map measure merge migrate move optimize
    parse pick plan polish port profile prototype publish put read rebuild
    refactor release remove rename render replace research review rewrite run
    set ship show sort speed split start stop support swap teach test tidy
    track translate trim turn update upgrade use validate verify wire wrap
    write push commit revert undo finish continue retry rerun resolve rebase
    close open send report answer explain summarize compare list describe
    try go wait remove ask tell show""".split()
)
_STOP = frozenset(
    "a an and as at by for from in into it its of on or the to with".split()
)


def _stems(text: str) -> set:
    return {w[:4] for w in _norm(text).split() if w not in _STOP}


def repeats(text: str, headline) -> bool:
    """Does ``text`` say what the headline says ("Draft the 1.4 release notes"
    under "Drafted the 1.4.0 release notes from the merged PRs")? Two thirds
    of its words, by their first four letters."""
    mine, head = _stems(text), _stems(headline)
    if not mine or not head:
        return False
    words = [w for w in _norm(text).split() if w not in _STOP]
    # Its first word too: "Add dashboard stats" is not "Which database
    # should the dashboard stats use?".
    return words[0][:4] in head and len(mine & head) * 3 >= len(mine) * 2


def risk_line(card: dict, row: Optional[dict]) -> str:
    """What agreeing changes that the command doesn't say: "That can't be
    undone.", "That sends work off this computer.", "That adds a new package
    to the project." "" for anything else."""
    if str(card.get("kind") or "") not in _ASKS:
        return ""
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    cmd = str(_dialog_of(row).get("command") or "")
    if not cmd and look.get("kind") == "command":
        cmd = str(look.get("text") or "")
    from backend.web.core.answer_block import command_risk

    return command_risk(cmd)


def _dialog_of(row: Optional[dict]) -> dict:
    asking = (row or {}).get("asking")
    asking = asking if isinstance(asking, dict) else {}
    d = asking.get("dialog")
    return d if isinstance(d, dict) else {}


def why_of(card: dict, row: Optional[dict]) -> str:
    """For an ask: the agent's own why, from the dialog's words, without the
    full stop ("add redis as a dependency"). "" none."""
    if str(card.get("kind") or "") not in _ASKS:
        return ""
    d = _dialog_of(row)
    q = str(d.get("question") or "")
    if " — " in q and d.get("command"):
        # Claude's "Bash command — Add redis as a dependency. Do you want to
        # proceed?": the part after the dash is the agent's own why.
        why = _PROCEED_RE.sub("", q.split(" — ", 1)[1]).strip()
        return _lower_first(clean(why, 2, 240)).rstrip(".")
    return ""


def _norm(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def _not_headline(text: str, headline) -> str:
    """``text`` less the sentences the headline already says (a check
    card's headline is its report's summary: not said twice)."""
    head = _norm(headline)
    if not head:
        return text
    kept = [s for s in sentences(str(text or "")) if _norm(s) != head]
    return " ".join(kept)


_YES_NO_RE = re.compile(r"\s*\b(?:Yes|No)\s*:\s*[^.]*\.?", re.I)


def _no_yes_no(text: str) -> str:
    """The model's words less any "Yes: … No: …" (the buttons say that)."""
    return _YES_NO_RE.sub("", str(text or "")).strip()


def _command_of(card: dict, row: Optional[dict]) -> str:
    """The command an ask wants to run (its dialog's, else its look-at line),
    without MindFlock's slot wrapper. "" none."""
    from backend.web.core.command_words import is_tool, real_command

    cmd = str(_dialog_of(row).get("command") or "")
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    if not cmd and look.get("kind") == "command":
        cmd = str(look.get("text") or "")
    # An agent tool's ask ("worker · mindflock — Spawn worker session") is no
    # shell command: its own why says what it wants.
    return "" if is_tool(cmd) else real_command(cmd)


def _work_line(card: dict, row: Optional[dict]) -> str:
    """What it was last asked, unless the headline says it; for an ask, then
    what it wants to do in plain words ("It wants to delete test/cart.test.js,
    then run npm test."), read from the command itself — an unknown program
    said to be unknown, and shown."""
    head = card.get("headline")
    asked = asked_line(row)
    if asked and repeats(latest_prompt(row)[1], head):
        asked = ""
    if str(card.get("kind") or "") not in _ASKS:
        return asked
    wants = ""
    cmd = _command_of(card, row)
    if cmd:
        from backend.web.core.command_words import describe

        does = describe(cmd, str((row or {}).get("worktree") or ""))["do"]
        if does:
            wants = "It wants to %s." % does
    else:
        why = why_of(card, row)
        if why:
            wants = "It wants to %s." % why
    return " ".join(p for p in (asked, wants) if p)


_FAILED_N = re.compile(r"\b(\d+) failed\b", re.I)
_PASSED_N = re.compile(r"\b(\d+) passed\b", re.I)
_FAIL_FILE = re.compile(r"\bFAIL:?\s+([\w./-]+\.\w+)")


def test_cause(text: str) -> str:
    """A test runner's raw line in plain words: "exited 1: FAIL
    src/App.test.tsx: 2 failed, 41 passed" → "2 of 43 tests fail, in
    src/App.test.tsx". "" when it holds no test count (the raw text then
    stays in the card's own look-at, never in the paragraph)."""
    t = str(text or "")
    bad = _FAILED_N.search(t)
    if not bad or int(bad.group(1)) < 1:
        return ""
    n = int(bad.group(1))
    ok = _PASSED_N.search(t)
    if ok:
        out = "%d of %d tests fail" % (n, n + int(ok.group(1)))
    else:
        out = "%d %s" % (n, "test fails" if n == 1 else "tests fail")
    where = _FAIL_FILE.search(t)
    return out + (", in " + where.group(1) if where else "")


def _route(row: Optional[dict]) -> Tuple[str, str]:
    """``(plan, its stop)`` of the session's route, in words: ("Ship the
    dashboard", "“Write the stats tables”, stop 2 of 5 of “Ship the
    dashboard”"). The stop is "" when the row names none; both "" off any
    route. Names are whole, never cut."""
    fl = (row or {}).get("flight")
    fl = fl if isinstance(fl, dict) else {}
    plan = clean(str(fl.get("plan_name") or ""), 1, 200).rstrip(".")
    if not plan:
        return "", ""
    step = fl.get("step") if isinstance(fl.get("step"), dict) else {}
    title = clean(str(step.get("title") or ""), 1, 200).rstrip(".")
    total = int(fl.get("total") or 0)
    at = int(fl.get("cursor") or 0) + 1
    if title and 0 < at <= total:
        return plan, "“%s”, stop %d of %d of “%s”" % (title, at, total, plan)
    return plan, ""


def then_line(card: dict, row: Optional[dict]) -> str:
    """What hangs on the answer, in a person's terms (w152). A choice: what
    the pick lets go on ("Your pick lets it go on with “Write the stats
    tables”, stop 2 of 5 of “Ship the dashboard”."). A failed stop: which
    stop failed and why, in plain words ("“Run the tests”, stop 3 of 4 of
    “Fix flaky CI”, failed: 2 of 43 tests fail, in src/App.test.tsx.").
    "" for other kinds, or when nothing is known. That nothing moves without
    an answer is the card's own "If you don't answer" line."""
    kind = str(card.get("kind") or "")
    plan, stop = _route(row)
    if kind in ("choice", "question"):
        if not plan:
            return ""
        return "Your pick lets it go on with %s." % (stop or "“%s”" % plan)
    if kind == "failed_stop":
        step = ((row or {}).get("flight") or {}).get("step") or {}
        step = step if isinstance(step, dict) else {}
        raw = step.get("failed_reason") or (card.get("look_at") or {}).get("text")
        cause = test_cause(str(raw or ""))
        if stop:
            return "%s, failed%s." % (stop, ": " + cause if cause else "")
        return (cause[:1].upper() + cause[1:] + ".") if cause else ""
    return ""


def compose(
    card: dict,
    row: Optional[dict],
    *,
    report: str = "",
    reply: str = "",
    model: str = "",
    change: Optional[dict] = None,
    now: Optional[float] = None,
    read: bool = True,
) -> Dict[str, str]:
    """The paragraph for ``card`` from what was found → ``{story, from}``.
    Pure: the sources are passed in. ``read`` False: the transcript is not
    read yet (the facts then claim no missing message). ``change``
    (:func:`read_change`): on a card about work done (:data:`CHANGE_KINDS`)
    the paragraph says what was changed instead of what it was asked, and a
    stop says what the person is deciding (judge fault 11)."""
    now = time.time() if now is None else now
    del read  # the facts never speak of a message, read or not
    kind = str(card.get("kind") or "")
    head = card.get("headline")
    parts: List[str] = []
    said = ""
    src = "facts"
    if report:
        said = clean(_not_headline(report, head))
        if said and not repeats(said, head):
            src = "report"
            said = "Its report: " + _end(said)
        else:
            # The report is the headline, word for word: said once, there.
            said = ""
            if clean(report):
                src = "report"
    if not said and reply:
        said = (
            clean(_not_headline(reply, head))
            if kind in _ASKS
            else closing_words(_not_headline(reply, head))
        )
        if said and not repeats(said, head):
            src = "reply"
            lead = "Before asking, it said: " if kind in _ASKS else "Its last message: "
            said = lead + _end(said)
        else:
            said = ""
    if not said and model:
        said = clean(_no_yes_no(model), 4, 520)
        if said:
            src = "model"
            said = _end(said)
    changed = change_line(card, row, change) if kind in CHANGE_KINDS else ""
    if src == "model":
        # The model's own words say what the work is.
        parts.append(said)
    else:
        parts.append(changed or _work_line(card, row))
        if said:
            parts.append(said)
        if changed and src == "facts":
            src = "change"
    parts.append(risk_line(card, row))
    parts.append(then_line(card, row))
    parts.append(deciding_line(card))
    story = _cut(" ".join(p for p in parts if p), STORY_CHARS)
    return {"story": story, "from": src}


# --------------------------------------------------------------------------- #
# The change itself (judge fault 11)
# --------------------------------------------------------------------------- #
#: The kinds whose card decides on work done: their paragraph says what was
#: changed, never only what it was asked (the files stay under Files).
CHANGE_KINDS = frozenset(
    {"stop", "verify_stop", "paused", "review", "finished", "ready_for_pr"}
)
#: The stops where the person looks the work over before the route goes on.
_STOP_KINDS = frozenset({"stop", "verify_stop"})
#: Files named in the sentence at most; more are counted, by folder.
NAMED_FILES = 2


def _lines_words(added: int, removed: int) -> str:
    def n(k: int, word: str) -> str:
        return "%d %s %s" % (k, "line" if k == 1 else "lines", word)

    if added and removed:
        return "%s, %s" % (n(added, "added"), n(removed, "removed"))
    return n(added, "added") if added else n(removed, "removed")


def _where_words(files: List[Tuple[str, int, int]]) -> str:
    """ "docs/guide.md", "a.py and b.py", "7 files, most in src/api and docs"."""
    if len(files) <= NAMED_FILES:
        return " and ".join(f[0] for f in files)
    weight: Dict[str, int] = {}
    for path, a, r in files:
        if "/" in path:
            folder = path.rsplit("/", 1)[0]
            weight[folder] = weight.get(folder, 0) + a + r + 1
    top = sorted(weight, key=lambda k: -weight[k])[:2]
    if not top:
        return "%d files" % len(files)
    return "%d files, most in %s" % (len(files), " and ".join(top))


def change_line(card: dict, row: Optional[dict], change: Optional[dict]) -> str:
    """What was changed, in words: "Its commit “Rewrite the install steps”
    changed docs/getting-started.md: 2 lines added, 1 removed." From
    ``change`` (``{files: [{path, added, removed}], subjects: [...]}``, read
    from git), else the row's diff size alone ("It changed 1 file: …"). ""
    when nothing changed or nothing is known."""
    change = change if isinstance(change, dict) else {}
    files = [
        (str(f.get("path") or ""), int(f.get("added") or 0), int(f.get("removed") or 0))
        for f in change.get("files") or []
        if isinstance(f, dict) and f.get("path")
    ]
    if files:
        added = sum(f[1] for f in files)
        removed = sum(f[2] for f in files)
        where = _where_words(files)
    else:
        ds = (row or {}).get("diff_stat")
        ds = ds if isinstance(ds, dict) else {}
        n = int(ds.get("files") or 0)
        added, removed = int(ds.get("additions") or 0), int(ds.get("deletions") or 0)
        if not n:
            return ""
        where = "%d %s" % (n, "file" if n == 1 else "files")
    size = _lines_words(added, removed) if (added or removed) else ""
    subjects: List[str] = []
    for sub in change.get("subjects") or []:
        t = clean(str(sub or ""), 1, 140).rstrip(".")
        if t and t not in subjects:
            subjects.append(t)
    tail = (": " + size) if size else ""
    if len(subjects) == 1:
        return "Its commit “%s” changed %s%s." % (subjects[0], where, tail)
    if len(subjects) > 1:
        return "In %d commits, the last “%s”, it changed %s%s." % (
            len(subjects),
            subjects[0],
            where,
            tail,
        )
    return "It changed %s%s." % (where, tail)


def deciding_line(card: dict) -> str:
    """What the person decides on a stop: "You are deciding whether this is
    right before it goes on to “Build the docs”." "" off a stop."""
    kind = str(card.get("kind") or "")
    if kind not in _STOP_KINDS:
        return ""
    what = "it works as it should" if kind == "verify_stop" else "this is right"
    effect = str((card.get("yes") or {}).get("effect") or "")
    if effect.startswith("Goes on to "):
        return "You are deciding whether %s before it goes on to %s." % (
            what,
            effect[len("Goes on to ") :],
        )
    return "You are deciding whether %s before the route goes on." % what


def read_change(title: str, row: Optional[dict]) -> Optional[dict]:
    """``{files, subjects}`` of the session's work against its fork point:
    the changed files (the Diff tab's own list, ``core.code_map``) and its
    commit subjects, newest first (at most five). None when it can't be read
    (another computer's session, no worktree). Blocking: the background read
    only."""
    folder = str((row or {}).get("folder") or "")
    if not title or not folder or (row or {}).get("device"):
        return None
    try:
        from backend.web.core import code_map as _code_map
        from backend.web.core import snapshot as _snapshot

        inst = _code_map._server().ENGINE.instances.get(title)
        if inst is None:
            return None
        files = _code_map.changed_files(inst, folder)
        fork = _code_map._rev(_snapshot._session_fork_point(inst, folder))
        subjects: List[str] = []
        if fork:
            out = _code_map._git(
                folder, "log", "--no-merges", "-5", "--format=%s", fork + "..HEAD", "--"
            )
            if out is not None:
                subjects = [
                    l.strip()
                    for l in out.decode("utf-8", "replace").splitlines()
                    if l.strip()
                ]
        return {"files": files, "subjects": subjects}
    except Exception:  # noqa: BLE001 — the row's diff size stands in
        return None


#: A sentence that says what was not done or is not sure: kept from a
#: finished agent's closing words however far down it comes.
_CAVEAT_RE = re.compile(
    r"\b(?:assum\w*|not sure|unsure|did not|didn't|could not|couldn't|cannot|can't"
    r"|was not able|wasn't able|unable|have not|haven't|not (?:run|tested|checked|yet)"
    r"|untested|skipp\w*|left out|todo|caveat|note:|beware|careful|risk\w*|guess\w*)",
    re.I,
)
#: A message longer than this (cleaned) is read from its end: its last
#: paragraphs, up to TAIL_CHARS, after its opening line when that is short.
LONG_CHARS = 1500
TAIL_CHARS = 600


def closing_words(text) -> str:
    """A finished agent's closing words as a person reads them on a card:
    what it did (its first sentences) and every caveat it gave ("The pull
    request step is my assumption…", "I did not run the slow suite."), file
    lists, tables and headings dropped. A long message is read from its end,
    whole sentences only. "" when nothing is left."""
    raw = str(text or "").replace("\r\n", "\n")
    if len(clean(raw, 10_000, 100_000)) > LONG_CHARS:
        paras = [clean(p, 10_000, 100_000) for p in re.split(r"\n\s*\n", raw)]
        paras = [p for p in paras if p]
        tail: List[str] = []
        size = 0
        for p in reversed(paras[1:] if len(paras) > 1 else paras):
            if tail and size + len(p) > TAIL_CHARS:
                break
            if not tail and len(p) > TAIL_CHARS:
                tail = [" ".join(sentences(p)[-3:])]
                break
            tail.insert(0, p)
            size += len(p)
        opener = paras[0] if paras and len(paras[0]) <= 300 and len(paras) > 1 else ""
        flat = " ".join(([sentences(opener)[0]] if opener else []) + tail)
    else:
        flat = clean(raw, 10_000, 100_000)
    every = sentences(flat)
    if not every:
        return ""
    picked = every[:2]
    for x in every[2:]:
        if _CAVEAT_RE.search(x):
            picked.append(x)
    return _cut(" ".join(picked[:6]), 2 * SOURCE_CHARS)


# --------------------------------------------------------------------------- #
# The sources (impure)
# --------------------------------------------------------------------------- #
def report_of(card: dict, row: Optional[dict]) -> str:
    """The worker's report summary for this card ("" none). A check card
    carries its own; any other card the session's latest."""
    review = card.get("review") if isinstance(card.get("review"), dict) else {}
    text = str(card.get("_report") or review.get("summary") or "")
    if not text:
        rep = (row or {}).get("last_report")
        if isinstance(rep, dict) and card.get("kind") in (
            "review",
            "ready_for_pr",
            "agent_closed",
            "finished",
        ):
            text = str(rep.get("summary") or "")
    # "…\n\nDetails:\n…" (addons/todo/review): the details say what it did
    # past the summary (the headline); both are read, cleaned.
    return text.replace("\n\nDetails:\n", "\n\n").strip()


def read_reply(title: str) -> str:
    """The session's newest assistant message through its provider's
    transcript (blocking; "" none or not on this computer)."""
    if not title or "::" in title:
        return ""
    try:
        from backend import providers
        from backend.session.tmux.tmux import to_mindflock_tmux_name
        from backend.web import server as _srv

        inst = _srv.ENGINE.instances.get(title)
        if inst is None:
            return ""
        try:
            folder = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001
            folder = ""
        prov = providers.resolve(getattr(inst, "Program", "") or "")
        text = prov.last_assistant_text(to_mindflock_tmux_name(title), folder)
    except Exception:  # noqa: BLE001 — no transcript: the next source
        return ""
    if not isinstance(text, str):
        return ""
    if len(text) <= REPLY_TAIL:
        return text
    tail = text[-REPLY_TAIL:]
    cut = tail.find("\n\n")
    return tail[cut + 2 :] if 0 <= cut < REPLY_TAIL // 2 else tail


def _model_on() -> bool:
    try:
        from backend.web.core import prompt_router as _router

        return _router.dispatch_settings().get("model") != "words"
    except Exception:  # noqa: BLE001
        return False


def model_prompt(card: dict, row: Optional[dict]) -> str:
    """What the helper model is asked: the facts in hand, nothing more."""
    row = row or {}
    facts = [
        "What it was last asked: %s" % (latest_prompt(row)[1] or "unknown"),
        "What waits on the person: %s" % clean(card.get("headline"), 2, 240),
    ]
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    if look.get("text"):
        facts.append("Detail: %s" % clean(look.get("text"), 2, 240))
    turn = clean(row.get("last_turn"), 2, 200)
    if turn:
        facts.append("Its last words on screen: %s" % turn)
    return (
        "A coding agent is waiting for a person to decide. The person already "
        "sees the line above (what waits), how long ago it started, and what "
        "each button does. Write one or two short plain sentences with only "
        "what they can't see: what the work is, why it asks this now, and what "
        "is risky or can't be undone. Do not repeat what waits, how long ago, "
        "or what Yes and No do. Use ONLY these facts; leave out what is not "
        "known. No markdown, no lists, no file names, no guesses.\n\n"
        + "\n".join(facts)
    )


def facts_key(card: dict, row: Optional[dict]) -> str:
    """What a model paragraph was written from: the prompt it was last given,
    what waits and the card's detail. The same facts keep the paragraph
    (across restarts too); new ones have it written again. The last words on
    screen are left out: read again on every boot, they are not new facts."""
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    parts = [
        latest_prompt(row or {})[1] or "",
        clean(card.get("headline"), 2, 240),
        clean(look.get("text"), 2, 240) if look.get("text") else "",
    ]
    return hashlib.sha1(json.dumps(parts).encode("utf-8")).hexdigest()[:16]


def ask_model(card: dict, row: Optional[dict]) -> str:
    """One call to the helper model ("" when it is off or fails)."""
    if not _model_on():
        return ""
    try:
        from backend.web.core import prompt_router as _router

        return str(_router.ask_model(model_prompt(card, row)) or "")
    except Exception:  # noqa: BLE001 — off, missing or slow: the facts
        return ""


# --------------------------------------------------------------------------- #
# Kept per card, filled in the background
# --------------------------------------------------------------------------- #
_LOCK = threading.Lock()
#: card id → {"story", "from"} once read for good (a reply, a report, the
#: model, or "facts": nothing better will come, the facts are worked out
#: again each time so the minutes stay true).
_KEPT: Dict[str, Dict[str, str]] = {}
_PENDING: set = set()
_POOL: Optional[ThreadPoolExecutor] = None

# The helper model costs the person's account: every paragraph it writes is
# kept on disk with its card (a restart reads them back, asks nothing), it is
# written only for a list someone reads (GET /api/decisions, :func:`reading`;
# the server's own rebuilds after a restart ask nothing) and at most
# MODEL_PER_MIN a minute, one at a time (the one worker).
MODEL_PER_MIN = 6
STORE_NAME = "card-stories.json"
#: Where the paragraphs are kept (tests point it at a scratch file; under
#: pytest without it nothing is kept on disk).
STORE_PATH: Optional[str] = None
#: A kept paragraph older than this is dropped from the file.
STORE_DAYS = 14
_READING: contextvars.ContextVar = contextvars.ContextVar(
    "card_story_reading", default=False
)
_ASKED: List[float] = []
_LOADED = [False]


@contextlib.contextmanager
def reading():
    """A person reads the list (GET /api/decisions): the helper model may
    write the paragraphs its cards still lack."""
    token = _READING.set(True)
    try:
        yield
    finally:
        _READING.reset(token)


class _NotNow(Exception):
    """The minute's model calls are spent, or memory is tight: the card asks
    again later."""


def _room() -> int:
    now = time.time()
    with _LOCK:
        _ASKED[:] = [t for t in _ASKED if now - t < 60.0]
        return max(0, MODEL_PER_MIN - len(_ASKED))


def _memory_tight() -> bool:
    """Whether this computer's memory reads low or critical now (the same
    reading the launch gate holds agents on; its cached snapshot, no fresh
    probe). A helper call is a whole CLI process: on a machine already
    full it waits. Unknown reads as room. Never raises."""
    try:
        from backend import memory_pressure

        return str(memory_pressure.snapshot().get("level") or "") in (
            "low",
            "critical",
        )
    except Exception:  # noqa: BLE001 — no reading: not tight
        return False


def _bounded_ask(card: dict, row: Optional[dict]) -> str:
    """The helper model within the minute's bound (:class:`_NotNow` past it,
    or while memory reads low or critical: the card asks again later); ""
    at once when it is off (words only), which spends nothing."""
    if not _model_on():
        return ""
    if _memory_tight():
        raise _NotNow()
    now = time.time()
    with _LOCK:
        _ASKED[:] = [t for t in _ASKED if now - t < 60.0]
        if len(_ASKED) >= MODEL_PER_MIN:
            raise _NotNow()
        _ASKED.append(now)
    return ask_model(card, row)


def _store_path() -> str:
    if STORE_PATH:
        return STORE_PATH
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return ""
    try:
        from backend.config.config import GetConfigDir

        return os.path.join(GetConfigDir(), STORE_NAME)
    except Exception:  # noqa: BLE001 — no home: nothing kept on disk
        return ""


def _load() -> None:
    """The kept model paragraphs, read back once (after a restart)."""
    with _LOCK:
        if _LOADED[0]:
            return
        _LOADED[0] = True
    path = _store_path()
    if not path:
        return
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    cutoff = time.time() - STORE_DAYS * 86400
    fresh = [
        (str(cid), e)
        for cid, e in data.items()
        if isinstance(e, dict)
        and e.get("story")
        and e.get("facts")
        and float(e.get("ts") or 0.0) >= cutoff
    ]
    # The newest KEEP_MAX (the file's bound: made_by_us THINGS).
    fresh.sort(key=lambda kv: float(kv[1].get("ts") or 0.0))
    fresh = fresh[-KEEP_MAX:]
    with _LOCK:
        for cid, e in fresh:
            _KEPT.setdefault(cid, {k: str(v) for k, v in e.items()})
    # What was dropped (too old, past the bound, unreadable) leaves the file
    # now, not at the next paragraph written.
    if len(fresh) != len(data):
        _save()


def _save() -> None:
    """Write the kept model paragraphs (the worker, after each one)."""
    path = _store_path()
    if not path:
        return
    with _LOCK:
        data = {
            cid: dict(e)
            for cid, e in _KEPT.items()
            if e.get("from") == "model" and e.get("facts") and e.get("story")
        }
    try:
        from backend.fsutil import atomic_write_json

        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        atomic_write_json(path, data, mode=0o600)
    except Exception:  # noqa: BLE001 — kept in memory; asked again next boot
        pass


def _pool() -> ThreadPoolExecutor:
    global _POOL
    with _LOCK:
        if _POOL is None:
            _POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="card-story")
        return _POOL


def reset() -> None:
    """Forget every kept paragraph (tests)."""
    with _LOCK:
        _KEPT.clear()
        _PENDING.clear()
        _ASKED.clear()
        _LOADED[0] = False


def _keep(cid: str, out: Dict[str, str]) -> None:
    with _LOCK:
        _KEPT[cid] = out
        _PENDING.discard(cid)
        if len(_KEPT) > KEEP_MAX:
            for k in list(_KEPT)[: len(_KEPT) - KEEP_MAX]:
                _KEPT.pop(k, None)


def _stop_reply(title: str) -> Optional[tuple]:
    """``(ts, text)`` the Stop hook filed at the end of the session's last
    turn, or None."""
    try:
        from backend.session.tmux.tmux import to_mindflock_tmux_name
        from backend.web.core import spoken

        return spoken.read_reply(to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001 — no file: nothing to compare
        return None


def _last_turns(card: dict, title: str, text: str) -> bool:
    """Whether ``text`` (the transcript's newest words) is the reply of a turn
    that ended before this ask: the Stop hook filed it earlier than the card,
    and an ask only comes in a later turn. Never for a finished card, whose
    reply is exactly that one."""
    if str(card.get("kind") or "") not in _ASKS or not clean(text):
        return False
    filed = _stop_reply(title)
    if not filed:
        return False
    ts, said = filed
    since = float(card.get("since") or 0.0)
    if not said or not since or float(ts or 0.0) >= since:
        return False
    tail = _norm(text)[-160:]
    return bool(tail) and tail in _norm(said)


def _fill(
    card: dict,
    row: Optional[dict],
    reply: Callable[[str], str],
    model: Optional[Callable[[dict, Optional[dict]], str]],
    done: Callable[[], None],
    change: Callable[[str, Optional[dict]], Optional[dict]] = lambda t, r: None,
) -> None:
    """The background read: the transcript, else the model, else facts; on
    a card about work done, the change itself too (:func:`read_change`).
    ``model`` None: no model now (nobody reads the list, or the minute's
    calls are spent): the card is kept as due and asked again later."""
    cid = str(card.get("id") or "")
    try:
        title = str((card.get("session") or {}).get("title") or "")
        moved = (
            change(title, row) if str(card.get("kind") or "") in CHANGE_KINDS else None
        )
        text = reply(title) if title else ""
        if title and _last_turns(card, title, text):
            text = ""
        if not clean(text):
            # Another computer's session: its row's short snippet — never
            # the person's own prompt, which that snippet may hold.
            text = str((row or {}).get("last_turn") or "")
            if _norm(text) and _norm(text) == _norm(latest_prompt(row)[1]):
                text = ""
        out = compose(card, row, reply=text, change=moved)
        due = False
        if out["from"] in ("facts", "change"):
            try:
                said = model(card, row) if model is not None else ""
                due = model is None
            except _NotNow:
                said, due = "", True
            if clean(said):
                out = compose(card, row, model=said, change=moved)
        kept = {
            "story": out["story"] if out["from"] != "facts" else "",
            "from": out["from"],
            # Written from this prompt: a newer one is read again (attach).
            "prompt": latest_prompt(row)[1],
        }
        if out["from"] == "model":
            kept["facts"] = facts_key(card, row)
            kept["ts"] = str(round(time.time()))
        if due:
            kept["due"] = "1"
        _keep(cid, kept)
        if out["from"] == "model":
            _save()
        # Also with nothing found: the facts may now say no message was left.
        done()
    except Exception:  # noqa: BLE001 — a card keeps its facts
        _keep(cid, {"story": "", "from": "facts"})


def _poke() -> None:
    try:
        from backend.web.core import decisions as _decisions

        _decisions.poke()
    except Exception:  # noqa: BLE001
        pass


def attach(
    cards: List[dict],
    by_title: Dict[str, dict],
    *,
    now: Optional[float] = None,
    reply: Callable[[str], str] = read_reply,
    model: Optional[Callable[[dict, Optional[dict]], str]] = None,
    change: Callable[[str, Optional[dict]], Optional[dict]] = read_change,
    background: bool = True,
    done: Callable[[], None] = _poke,
) -> List[dict]:
    """Give every card its ``story``, ``story_from`` and ``topic`` (in
    place; also returned). What is kept is used; a report is used at once;
    anything else shows the facts now and is read on the background thread
    (``background=False`` reads it here: tests). ``model`` None is the helper
    model, asked only for a list someone reads (:func:`reading`), within the
    minute's bound; its paragraphs are kept on disk (:func:`_load`)."""
    now = time.time() if now is None else now
    _load()
    helper = model is None
    ask = model if not helper else (_bounded_ask if _READING.get() else None)
    # Cards kept as due (no model then) are read again only while the
    # minute has room: a long list is written as it is read, not at once.
    room = _room() if helper and ask is not None else 0
    for card in cards:
        if not isinstance(card, dict) or not card.get("id"):
            continue
        if str(card.get("kind") or "") in OWN_STORY:
            continue
        cid = str(card["id"])
        title = str((card.get("session") or {}).get("title") or "")
        row = by_title.get(title) if title else None
        topic = topic_of(row, card)
        if topic:
            card["topic"] = topic
        with _LOCK:
            kept = _KEPT.get(cid)
            pending = cid in _PENDING
            # Read while the row still held an older prompt: read it again.
            if kept and "prompt" in kept and kept["prompt"] != latest_prompt(row)[1]:
                _KEPT.pop(cid, None)
                kept = None
            # A model paragraph written from other facts: written again.
            if kept and kept.get("facts") and kept["facts"] != facts_key(card, row):
                _KEPT.pop(cid, None)
                kept = None
            # Due (no model then): read again now, while the minute has room.
            if kept and kept.get("due") and ask is not None and not pending:
                if room > 0:
                    room -= 1
                    _KEPT.pop(cid, None)
                    kept = None
        if kept and kept.get("story"):
            card["story"], card["story_from"] = kept["story"], kept["from"]
            continue
        rep = report_of(card, row)
        # Read already (kept, empty): the facts may say no message was left.
        out = compose(card, row, report=rep, now=now, read=bool(kept))
        card["story"], card["story_from"] = out["story"], out["from"]
        if out["from"] == "report":
            _keep(cid, out)
            continue
        if kept or pending or not (title or card.get("headline")):
            continue
        with _LOCK:
            _PENDING.add(cid)
        snap = dict(card)
        row_snap = dict(row) if isinstance(row, dict) else None
        if background:
            try:
                _pool().submit(_fill, snap, row_snap, reply, ask, done, change)
            except Exception:  # noqa: BLE001 — shutting down: the facts stay
                with _LOCK:
                    _PENDING.discard(cid)
        else:
            _fill(snap, row_snap, reply, ask, lambda: None, change)
            with _LOCK:
                kept = _KEPT.get(cid)
            if kept and kept.get("story"):
                card["story"], card["story_from"] = kept["story"], kept["from"]
            elif kept:
                out = compose(card, row, report=rep, now=now, read=True)
                card["story"], card["story_from"] = out["story"], out["from"]
    return cards
