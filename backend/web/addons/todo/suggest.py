"""Which open to-dos read like they wait on an event — a hint, never a write.

``GET /api/todo`` adds a computed ``suggest`` to an open item with no
``wait`` whose text (+ details) says it should happen "after / once / when
… merges | ships | is deployed | goes live | is in production | runs a few
cycles": ``{on, pr_url?, approval, why}``. The To-do window offers it as
"Wait for it" (``POST /api/todo/items/<id>/wait``); nothing is armed here.

* ``on``: ``live`` when the clause after the trigger word talks about
  shipping, deploying, production, going live or running for a while; else
  ``pr_merged``. A clock time is never guessed (``time`` is the person's).
* ``pr_url``: the item's own, else a GitHub PR URL in its text or details.
* ``approval``: :func:`approval_what` — the same test the store applies
  when a wait is armed (``store._gate``). It is an ALLOWLIST: a to-do needs
  no approval only when its action (the "after/once/when …" clause taken
  out) is a checking action — it starts with confirm, check, verify, see
  whether, look at, make sure, ensure, test, watch, review, compare,
  measure, count, read … or is a question ("do the jobs fire on
  schedule") — and no later clause starts with an outward verb ("confirm
  X; publish it if …"). Anything else (deploy, restart, rotate, roll out,
  Slack someone, terraform apply …) is the person's to approve, once.

Items that read like asking or deciding ("Ask <Name>", "Decide", "Send
<Name>", "Talk to") are the person's and get no suggestion. Plain Python, no
model call; ``tests/unit/test_todo_suggest.py`` pins the examples.
"""

from __future__ import annotations

import re
from typing import Optional

#: The trigger word and the clause it opens (up to the next , ; : . or ")").
_TRIGGER = re.compile(r"\b(after|once|when)\b([^,;:.()]*)", re.I)
#: What the clause must say for the to-do to be waiting on an event.
_EVENT = re.compile(
    r"\b(merge[sd]?|merging|lands?|landed|ships?|shipped|shipping|deploy(?:s|ed|ment)?"
    r"|goes live|is live|go live|in production|to production|on production|in prod"
    r"|runs? (?:a few|some|several) (?:cycles|times|days|hours|runs))\b",
    re.I,
)
#: A clause that is past the merge: it runs, so "live".
_LIVE = re.compile(
    r"\b(ships?|shipped|shipping|deploy\w*|live|production|prod|cycles|runs?)\b",
    re.I,
)
#: The person's own kind of to-do: asking, deciding, talking to someone.
_PERSON = re.compile(
    r"^\s*(ask|decide|talk to|discuss|check with|confirm with|call|meet)\b", re.I
)
#: "Send <Name> …" (a capitalised name right after it).
_SEND_NAME = re.compile(r"^\s*[Ss]end\s+[A-Z][a-z]+\b")
#: A topic label before the action ("Cron schedules (PR #3931): …").
_LABEL = re.compile(r"^\s*[^:]{1,80}:(?!//)\s*(?=\S)")
#: What may come before the action's verb: a list marker, "please", "we
#: should" and the like.
_FILLER = re.compile(
    r"^(?:\s*(?:\d+[.)]|[-*\u2022]|\(\w\))\s*|\s*(?:please|we\s+should|we\s+need\s+to|"
    r"we\s+must|let'?s|let\s+us|you\s+should|can\s+you|could\s+you|also|then|and|"
    r"so|now|just)\b[\s,]*)+",
    re.I,
)
#: A checking action: the allowlist (never "check with" / "confirm with":
#: that is talking to someone).
_CHECKING = re.compile(
    r"^(?:confirm|check|verify|validate|test|watch|monitor|review|inspect|compare|"
    r"measure|count|read|ensure|make\s+sure|see\s+(?:whether|if|that|how)|"
    r"look\s+(?:at|whether|if|for|into))\b(?!\s+with\b)",
    re.I,
)
#: A question asked as the action ("do the producers fire on schedule").
_QUESTION = re.compile(
    r"^(?:do|does|did|is|are|was|were|has|have|had|can|will|would)\b", re.I
)
#: The clauses of an action (a "." only when it ends a sentence: v2.1 stays).
_CLAUSES = re.compile(
    r"\s*(?:[;:,!?]+|\.(?=\s|$)|\band\b|\bthen\b|\bor\b|\bbut\b)\s*", re.I
)
#: An outward verb starting a later clause ("…; publish it if …").
_OUTWARD = re.compile(
    r"^(?:re-?)?(?:deploy|publish|delete|remove|drop|purge|wipe|truncate|forget|send|"
    r"email|e-mail|slack|message|post|notify|tell|announce|push|merge|release|ship|"
    r"roll|rollback|revert|restart|reboot|stop|kill|apply|migrate|run|kick|trigger|"
    r"backfill|index|build|rotate|revoke|reset|tag|cut|terraform|kubectl|helm|scale|"
    r"turn|enable|disable|flip|toggle|upgrade|downgrade|install|uninstall|update|"
    r"change|set|create|open|file|close|archive|pay|charge|refund|invite|grant|"
    r"judge|approve|cancel|start|launch|move|rename|edit|write|commit|fix)\w*\b",
    re.I,
)
_PR_URL = re.compile(r"https?://(?:www\.)?github\.com/[^/\s]+/[^/\s]+/pulls?/\d+", re.I)


def _event_clause(text: str):
    """The first "after/once/when …" clause that names an event, or None."""
    for m in _TRIGGER.finditer(text):
        if _EVENT.search(m.group(2)):
            return m
    return None


def _event_spans(text: str):
    """Where each "after/once/when <event>" clause is: from its trigger word
    to the end of its last event word, plus what follows up to the next
    and / then / but / or ("once it is live and restart the workers" keeps
    "and restart the workers")."""
    spans = []
    for m in _TRIGGER.finditer(text):
        events = list(_EVENT.finditer(m.group(2)))
        if not events:
            continue
        end = m.start(2) + events[-1].end()
        cut = re.search(r"\b(?:and|then|but|or)\b", text[end : m.end()], re.I)
        spans.append((m.start(), end + cut.start() if cut else m.end()))
    return spans


#: approval.what is at most this long (store.MAX_APPROVAL).
MAX_WHAT = 300


def _strip_filler(text: str) -> str:
    return _FILLER.sub("", text, count=1).strip()


def action(text: str) -> str:
    """``text``'s action: every "after/once/when <event>" clause taken out,
    then a topic label ("Cron (PR #1): …"), a list marker, "please", "we
    should" … — one line, no dangling punctuation."""
    text = " ".join(str(text or "").split())
    for start, end in reversed(_event_spans(text)):
        text = text[:start] + " , " + text[end:]
    text = re.sub(r"\s+([,;:.!?])", r"\1", " ".join(text.split()))
    text = re.sub(r",+\s*([,;:.!?])", r"\1", text)
    text = re.sub(r"([;:])\s*,", r"\1", text)
    text = re.sub(r",\s+(and|then|but|or)\b", r" \1", text, flags=re.I)
    text = re.sub(r"(?:^[\s,;:.\-\u2013\u2014]+)|(?:[\s,;:\-\u2013\u2014]+$)", "", text)
    text = re.sub(r"\s+\b(?:and|or|then)$", "", text, flags=re.I)
    text = _strip_filler(text)
    label = _LABEL.match(text)
    head = text[: label.end()] if label else ""
    if (
        label
        and not _CHECKING.match(text)
        and not _QUESTION.match(text)
        # "Ask Dana: …", "Decide: …", "Deploy: …" are the action, not a label.
        and not _PERSON.match(head)
        and not _OUTWARD.match(head)
    ):
        rest = _strip_filler(re.sub(r"^[\s,;:.]+", "", text[label.end() :]))
        if rest:
            text = rest
    return text.strip()


def is_checking(text: str) -> bool:
    """``text``'s action only looks (see the module docstring): it needs no
    approval."""
    act = action(text)
    if not act:
        return False
    clauses = [c for c in _CLAUSES.split(act) if c and c.strip()]
    first = clauses[0] if clauses else act
    if not (_CHECKING.match(first) or _QUESTION.match(first)):
        return False
    for clause in clauses[1:]:
        clause = _strip_filler(
            re.sub(r"^(?:if\s+so|if\s+not|otherwise)\b\s*", "", clause, flags=re.I)
        )
        if _OUTWARD.match(clause):
            return False
    return True


def approval_what(text: str) -> str:
    """The one action the person must approve before an agent does
    ``text`` — its :func:`action`, first letter lower-cased, at most
    :data:`MAX_WHAT` characters (cut at a word) — or ``""`` when it is a
    checking action (:func:`is_checking`). The store gates every wait it
    arms on this (``store._gate``); :func:`suggest` uses it for its
    ``approval``."""
    text = str(text or "")
    if is_checking(text):
        return ""
    what = action(text) or " ".join(text.split())
    words = what.split(" ", 1)
    if words and not (len(words[0]) > 1 and words[0].isupper()):
        what = what[:1].lower() + what[1:]
    if len(what) > MAX_WHAT:
        what = what[: MAX_WHAT - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "\u2026"
    return what


def suggest(item: dict) -> Optional[dict]:
    """``item``'s suggested wait, or None (done, already has a wait, the
    person's own kind of to-do, or no event in its words)."""
    if not isinstance(item, dict) or item.get("done") or item.get("wait"):
        return None
    text = str(item.get("text") or "")
    details = str(item.get("details") or "")
    if _PERSON.search(text) or _SEND_NAME.search(text):
        return None
    m = _event_clause(text)
    words = text
    if m is None:
        m = _event_clause(details)
        words = details
    if m is None:
        return None
    clause = m.group(0).strip()
    on = "live" if _LIVE.search(m.group(2)) else "pr_merged"
    # The same test the store gates an armed wait on.
    what = approval_what(text)
    out: dict = {"on": on, "approval": bool(what)}
    pr_url = str(item.get("pr_url") or "")
    if not pr_url:
        found = _PR_URL.search(text) or _PR_URL.search(details)
        pr_url = found.group(0) if found else ""
    if pr_url:
        out["pr_url"] = pr_url
    when = "it merges" if on == "pr_merged" else "it is live"
    why = 'It says "%s": an agent can check it once %s.' % (clause, when)
    if what:
        verb = what if len(what) <= 60 else what[:59].rsplit(" ", 1)[0] + "\u2026"
        why += " It would %s, so you approve that once." % verb
    out["why"] = why
    return out


def overlay(items) -> None:
    """Set ``suggest`` on each item it applies to (in place; a computed
    field, never stored). Never raises."""
    for item in items or []:
        try:
            hint = suggest(item)
        except Exception:  # noqa: BLE001 — a hint never fails the list
            hint = None
        if hint:
            item["suggest"] = hint
        elif isinstance(item, dict):
            item.pop("suggest", None)
