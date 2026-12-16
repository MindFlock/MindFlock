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
* ``approval``: the to-do's own verb (at the start of a clause, outside the
  trigger clause) changes something outside the checkout — deploy, publish,
  delete, forget, send, post, push, release, file a ticket, run … on
  production — so the person approves that one action once.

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
#: An outward verb at the start of a clause.
_OUTWARD = re.compile(
    r"(?:^|[,;:.!?]\s*|\b(?:and|then|please|also)\s+)"
    r"(deploy|publish|delete|forget|send|post|push|release|purge|drop|remove|"
    r"email|rejudge|merge|file\s+(?:a|an|the)\s+(?:ticket|issue|bug)|"
    r"run\b[^,;.]*\b(?:on|in|against)\s+prod(?:uction)?)\b",
    re.I,
)
_PR_URL = re.compile(r"https?://(?:www\.)?github\.com/[^/\s]+/[^/\s]+/pulls?/\d+", re.I)


def _event_clause(text: str):
    """The first "after/once/when …" clause that names an event, or None."""
    for m in _TRIGGER.finditer(text):
        if _EVENT.search(m.group(2)):
            return m
    return None


def outward_action(text: str) -> str:
    """The to-do's own outward verb (deploy, publish, delete, forget, send,
    post, push, file a ticket, run … on production …) at the start of one of
    its clauses — the "after/once/when …" clause taken out — or ``""``. The
    store gates a wait on it: such a to-do always asks the person before an
    agent does it (``store._gate``)."""
    text = str(text or "")
    m = _event_clause(text)
    rest = text if m is None else text[: m.start()] + " , " + text[m.end() :]
    found = _OUTWARD.search(rest)
    return " ".join(found.group(1).split()[:3]).lower() if found else ""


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
    # The to-do's own verbs: its words with the trigger clause taken out.
    rest = words[: m.start()] + " , " + words[m.end() :]
    outward = _OUTWARD.search(rest)
    if outward is None and words is details:
        outward = _OUTWARD.search(text)
    out: dict = {"on": on, "approval": outward is not None}
    pr_url = str(item.get("pr_url") or "")
    if not pr_url:
        found = _PR_URL.search(text) or _PR_URL.search(details)
        pr_url = found.group(0) if found else ""
    if pr_url:
        out["pr_url"] = pr_url
    when = "it merges" if on == "pr_merged" else "it is live"
    why = 'It says "%s": an agent can check it once %s.' % (clause, when)
    if outward is not None:
        verb = " ".join(outward.group(1).split()[:3]).lower()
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
