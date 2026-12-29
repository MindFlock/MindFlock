"""Needs you: the paragraph on every card (``story``), the same on every reader.

A card's headline says what waits; its ``story`` says enough to decide: two
to five plain sentences — what it was asked to do, what the agent did or
wants to do and why, and what Yes and No each do. The web stack, the corner
card and the phone print it as the card's body, whole.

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
honest facts ("It was asked to … It stopped 4 minutes ago without a
message.") — never an invented sentence.

Never waited for: :func:`attach` gives every card its paragraph at once from
what is in hand (a report, or the facts) and reads the transcript (and asks
the model) on one background thread; once a better paragraph is in,
``core.decisions.poke`` rebuilds the list and readers redraw. Kept per card
id (stable for the life of the ask), so each card is read once.

``story_from`` says where it came from: ``report`` · ``reply`` · ``model`` ·
``facts``. ``topic`` (a few words: what the work is) is what a list row says
for a card whose state word would say nothing ("Ready to review").
"""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, List, Optional

__all__ = [
    "attach",
    "clean",
    "compose",
    "facts_line",
    "reset",
    "topic_of",
    "yes_no_line",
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
REPLY_TAIL = 4000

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
_SENTENCE_RE = re.compile(r"(?<=[.!?])[\"'”’)]*\s+")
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


def asked_line(row: Optional[dict]) -> str:
    """ "It was asked to export invoices as CSV with a background job." """
    row = row or {}
    task = clean(row.get("task") or row.get("task_headline") or "", 2, 240)
    if not task:
        return ""
    lead = str(row.get("parent") or "")
    who = ("%s asked it to " % lead) if lead else "It was asked to "
    return who + _end(_lower_first(task))


def _ago_words(since: float, now: float) -> str:
    s = max(0.0, now - float(since or 0.0))
    if not since or s < 60:
        return "just now"
    if s < 3600:
        m = int(s // 60)
        return "%d minute%s ago" % (m, "" if m == 1 else "s")
    if s < 86400:
        h = int(s // 3600)
        return "%d hour%s ago" % (h, "" if h == 1 else "s")
    d = int(s // 86400)
    return "%d day%s ago" % (d, "" if d == 1 else "s")


#: The kinds whose card is the agent asking (a prompt on its screen).
_ASKS = frozenset({"permission", "choice", "question", "plan", "plan_prompt"})


def facts_line(card: dict, now: float) -> str:
    """When nothing it said can be read: what is known, plainly."""
    kind = str(card.get("kind") or "")
    ago = _ago_words(card.get("since") or 0.0, now)
    if kind in _ASKS:
        return (
            "It started waiting for you %s and left no message before it asked." % ago
        )
    if kind == "review":
        return "It finished %s without a report." % ago
    if kind == "agent_closed":
        return "Its agent stopped %s without a message." % ago
    return "It stopped %s without a message." % ago


def _effect(btn: Optional[dict]) -> str:
    b = btn if isinstance(btn, dict) else {}
    return _end(str(b.get("effect") or "").strip())


def yes_no_line(card: dict) -> str:
    """What each answer does, from the card's own buttons: "Yes: Runs this
    one command. No: Answers No and tells it why." "" for a choice (its
    answers say themselves) or a card with neither."""
    if card.get("choice") and not card.get("yes"):
        return "Pick one of its answers below; nothing happens until you do."
    parts = []
    yes, no = _effect(card.get("yes")), _effect(card.get("no"))
    if yes:
        parts.append("Yes: " + yes)
    if no:
        parts.append("No: " + no)
    return " ".join(parts)


def _dialog_of(row: Optional[dict]) -> dict:
    asking = (row or {}).get("asking")
    asking = asking if isinstance(asking, dict) else {}
    d = asking.get("dialog")
    return d if isinstance(d, dict) else {}


def wants_line(card: dict, row: Optional[dict]) -> str:
    """For an ask: what it wants and why, from the dialog's own words ("It
    wants to run the command below. It says why: add redis as a
    dependency.")."""
    kind = str(card.get("kind") or "")
    if kind not in _ASKS:
        return ""
    d = _dialog_of(row)
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    out = []
    if look.get("kind") == "command":
        out.append("It wants to run a command.")
    elif look.get("kind") == "file":
        out.append(
            "It wants to change %s." % clean(look.get("text"), 1, 160).rstrip(".")
        )
    q = str(d.get("question") or "")
    if " — " in q and d.get("command"):
        # Claude's "Bash command — Add redis as a dependency. Do you want to
        # proceed?": the part after the dash is the agent's own why.
        why = _PROCEED_RE.sub("", q.split(" — ", 1)[1]).strip()
        why = clean(why, 2, 240)
        if why:
            out.append("It says why: " + _end(_lower_first(why)))
    return " ".join(out)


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


def compose(
    card: dict,
    row: Optional[dict],
    *,
    report: str = "",
    reply: str = "",
    model: str = "",
    now: Optional[float] = None,
) -> Dict[str, str]:
    """The paragraph for ``card`` from what was found → ``{story, from}``.
    Pure: the sources are passed in."""
    now = time.time() if now is None else now
    parts: List[str] = []
    asked = asked_line(row)
    said = ""
    src = "facts"
    if report:
        said = clean(_not_headline(report, card.get("headline")))
        if said:
            src = "report"
            said = "Its report: " + _end(said)
        elif clean(report):
            # The report is the headline, word for word: said once, there.
            src = "report"
    if not said and reply:
        said = clean(_not_headline(reply, card.get("headline")))
        if said:
            src = "reply"
            lead = (
                "Before asking, it said: "
                if card.get("kind") in _ASKS
                else "Its last message: "
            )
            said = lead + _end(said)
    if not said and model:
        said = clean(model, 4, 520)
        if said:
            src = "model"
            said = _end(said)
    if src == "model":
        # The model's own words say what it was asked; the button line
        # still comes from the card itself.
        parts.append(said)
    else:
        if asked:
            parts.append(asked)
        if said:
            parts.append(said)
        elif src == "facts":
            parts.append(facts_line(card, now))
    want = wants_line(card, row)
    if want:
        parts.append(want)
    yn = yes_no_line(card)
    if yn:
        parts.append(yn)
    story = _cut(" ".join(p for p in parts if p), STORY_CHARS)
    return {"story": story, "from": src}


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
    return str(text or "")[-REPLY_TAIL:] if isinstance(text, str) else ""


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
        "Task it was given: %s" % (clean(row.get("task"), 3, 400) or "unknown"),
        "What waits on the person: %s" % clean(card.get("headline"), 2, 240),
    ]
    look = card.get("look_at") if isinstance(card.get("look_at"), dict) else {}
    if look.get("text"):
        facts.append("Detail: %s" % clean(look.get("text"), 2, 240))
    turn = clean(row.get("last_turn"), 2, 200)
    if turn:
        facts.append("Its last words on screen: %s" % turn)
    return (
        "A coding agent is waiting for a person to decide. Write two or three "
        "short plain sentences that tell the person what the agent was asked "
        "to do and what it is waiting for now. Use ONLY these facts; if a fact "
        "is unknown, say it is not known. No markdown, no lists, no file "
        "names, no guesses.\n\n" + "\n".join(facts)
    )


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


def _keep(cid: str, out: Dict[str, str]) -> None:
    with _LOCK:
        _KEPT[cid] = out
        _PENDING.discard(cid)
        if len(_KEPT) > KEEP_MAX:
            for k in list(_KEPT)[: len(_KEPT) - KEEP_MAX]:
                _KEPT.pop(k, None)


def _fill(
    card: dict,
    row: Optional[dict],
    reply: Callable[[str], str],
    model: Callable[[dict, Optional[dict]], str],
    done: Callable[[], None],
) -> None:
    """The background read: the transcript, else the model, else facts."""
    cid = str(card.get("id") or "")
    try:
        title = str((card.get("session") or {}).get("title") or "")
        text = reply(title) if title else ""
        if not clean(text):
            # Another computer's session: its row's short snippet.
            text = str((row or {}).get("last_turn") or "")
        out = compose(card, row, reply=text)
        if out["from"] == "facts":
            said = model(card, row)
            if clean(said):
                out = compose(card, row, model=said)
        _keep(
            cid,
            {
                "story": out["story"] if out["from"] != "facts" else "",
                "from": out["from"],
            },
        )
        if out["from"] != "facts":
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
    model: Callable[[dict, Optional[dict]], str] = ask_model,
    background: bool = True,
    done: Callable[[], None] = _poke,
) -> List[dict]:
    """Give every card its ``story``, ``story_from`` and ``topic`` (in
    place; also returned). What is kept is used; a report is used at once;
    anything else shows the facts now and is read on the background thread
    (``background=False`` reads it here: tests)."""
    now = time.time() if now is None else now
    for card in cards:
        if not isinstance(card, dict) or not card.get("id"):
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
        if kept and kept.get("story"):
            card["story"], card["story_from"] = kept["story"], kept["from"]
            continue
        rep = report_of(card, row)
        out = compose(card, row, report=rep, now=now)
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
                _pool().submit(_fill, snap, row_snap, reply, model, done)
            except Exception:  # noqa: BLE001 — shutting down: the facts stay
                with _LOCK:
                    _PENDING.discard(cid)
        else:
            _fill(snap, row_snap, reply, model, lambda: None)
            with _LOCK:
                kept = _KEPT.get(cid)
            if kept and kept.get("story"):
                card["story"], card["story_from"] = kept["story"], kept["from"]
    return cards
