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
from typing import Dict, List, Optional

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


# --------------------------------------------------------------------------- #
# The allowlist: does the action only look?
# --------------------------------------------------------------------------- #
#: Outward verbs (base forms). Every form counts: deletes, deleted,
#: deleting, re-deploying … (:func:`_outward_form`).
_OUTWARD_BASES = (
    "deploy publish delete remove drop purge wipe truncate forget send email "
    "e-mail slack message post notify tell announce push merge release ship "
    "roll rollback revert restart reboot stop kill apply migrate kick trigger "
    "backfill reindex rebuild rotate revoke reset tag cut terraform kubectl helm "
    "scale turn enable disable flip toggle upgrade downgrade install uninstall "
    "update change create file close archive pay charge refund invite grant "
    "judge rejudge approve cancel launch rename edit write commit fire execute "
    "run ask decide talk discuss call meet ping remind"
).split()
#: Irregular forms.
_IRREGULAR = {
    "sent": "send",
    "ran": "run",
    "told": "tell",
    "wrote": "write",
    "written": "write",
    "cutting": "cut",
    "running": "run",
    "shipping": "ship",
    "shipped": "ship",
    "dropping": "drop",
    "dropped": "drop",
    "tagging": "tag",
    "tagged": "tag",
    "flipping": "flip",
    "flipped": "flip",
    "forgetting": "forget",
    "forgot": "forget",
    "forgotten": "forget",
    "setting": "set",
    "met": "meet",
    "cancelling": "cancel",
    "cancelled": "cancel",
    "committing": "commit",
    "committed": "commit",
    "paid": "pay",
}
#: Verbs whose object decides: running tests is looking, running a
#: script is not.
_RUNS = {"run", "execute"}
_TEST_OBJECT = re.compile(
    r"\b(tests?|suites?|specs?|lint\w*|linters?|benchmarks?|smoke\w*|checks?|"
    r"queries|query|ci|playwright|pytest|vitest|jest)\b",
    re.I,
)
#: A checking action at the head of a clause (never "check with / in /
#: out" — talking to someone, git — nor "confirm with").
_CHECK_HEAD = re.compile(
    r"^(?:confirm(?!\s+with\b)|check(?!\s+(?:with|in|out)\b)|verify|validate|test|"
    r"smoke-test|double-check|watch|monitor|review|inspect|compare|measure|count|read|"
    r"grep|query|report|ensure|make\s+sure|see\s+(?:whether|if|that|how)|"
    r"look\s+(?:at|whether|if|for|into)|follow\s+up\s+on\s+(?:whether|if))"
    r"(?![-\w])",
    re.I,
)
#: "make sure / ensure / see that <state>": a check only when no state
#: change follows ("is deleted", "is on for everyone", "gets purged").
_STATE_HEAD = re.compile(r"^(?:make\s+sure|ensure|see\s+that)\b", re.I)
_STATE_CHANGE = re.compile(
    r"\b(?:is|are|was|were|be|been|gets?|got|stays?)\s+(?:now\s+)?(?:on|off|live|"
    r"enabled|disabled|turned\s+\w+)\b",
    re.I,
)
#: A question as the action ("do the producers fire on schedule").
_ASK = re.compile(r"^(?:do|does|did|is|are|was|were|has|have|had)\b", re.I)
#: Words after which a verb is the action itself: "by rolling back", "to
#: email", "you delete", "we send".
_SLOT = {"by", "to", "you", "we", "please", "then", "and", "so", "i"}
#: Before an -ing a progressive state, not an act ("the job is running").
_STATE_ING = {
    "is",
    "are",
    "was",
    "were",
    "still",
    "keeps",
    "stopped",
    "started",
    "be",
    "been",
}
#: Labels before the action ("Post-merge: …").
_POST_LABEL = re.compile(
    r"^(?:post|pre)-(?:merge|deploy|release|launch|ship)\b\s*:?\s*", re.I
)
#: Clause breaks (a "." only when it ends a sentence; " - " is a dash).
_BREAKS = re.compile(
    r"\s*(?:[;:,!?()\[\]]+|\.(?=\s|$)|\s[-–—]\s|\band\b|\bthen\b|\bor\b|\bbut\b)\s*",
    re.I,
)
#: Before a clause's verb: fillers and polite askings ("can you …").
_LEAD = re.compile(
    r"^(?:(?:please|we\s+should|we\s+need\s+to|we\s+must|let'?s|let\s+us|you\s+should|"
    r"can\s+you|could\s+you|will\s+you|would\s+you|also|then|and|so|now|just|"
    r"great|ok(?:ay)?|good|if\s+so|if\s+not|otherwise|if\s+(?:it\s+is\s+)?fine|"
    r"if\s+needed)\b[\s,]*)+",
    re.I,
)


def _forms() -> Dict[str, str]:
    out: Dict[str, str] = dict(_IRREGULAR)
    for base in _OUTWARD_BASES:
        stem = base[:-1] if base.endswith("e") else base
        for form in (
            base,
            base + "s",
            base + "es",
            stem + "ed",
            base + "d",
            stem + "ing",
            base + "ing",
        ):
            out.setdefault(form, base)
    return out


_FORMS = _forms()


def _outward_form(word: str) -> str:
    """``word``'s outward base verb ("re-deploying" → "deploy"), or ""."""
    w = word.lower().strip("'\"`.,;:!?()[]")
    w = re.sub(r"^(?:re|pre)-?(?=[a-z]{3})", "", w) if w not in _FORMS else w
    if w in _FORMS:
        return _FORMS[w]
    if "-" in w:  # "test-fire": any outward part
        for part in w.split("-"):
            if part in _FORMS and part not in ("test", "smoke", "double"):
                return _FORMS[part]
    return ""


def _runs_tests(words: List[str], i: int) -> bool:
    return bool(_TEST_OBJECT.search(" ".join(words[i + 1 : i + 6])))


def _clause_outward(clause: str, is_head_checking: bool) -> bool:
    """``clause`` has an outward act in it, anywhere: as its own verb, after
    "by / to / you / we", as an -ing form, after "if …", or — after "make
    sure / ensure / see that" — as a state change."""
    words = clause.split()
    if not words:
        return False
    conditional = words[0].lower() == "if"
    for i, word in enumerate(words):
        base = _outward_form(word)
        if not base:
            continue
        if base in _RUNS and _runs_tests(words, i):
            continue  # running tests is looking
        lower = word.lower().strip("'\"`.,;:!?()")
        prev = words[i - 1].lower() if i else ""
        if i == 0 and not is_head_checking:
            return True  # its own verb
        if prev in _SLOT:
            return True  # "by rolling back", "to email", "you delete"
        if conditional and base not in _RUNS and not lower.endswith(("ed", "en")):
            return True  # "if errors spike roll it back"
        if lower.endswith("ing") and prev not in _STATE_ING and base not in ("fire",):
            return True  # "deleting duplicates", "tagging v2.0"
    if _STATE_HEAD.match(clause):
        for word in words[1:]:
            low = word.lower().strip("'\"`.,;:!?()")
            if low.endswith(("ed", "en")) and _outward_form(word):
                return True  # "is deleted", "gets purged", "is scaled"
        if _STATE_CHANGE.search(clause):
            return True  # "is on for everyone"
    return False


def is_checking(text: str) -> bool:
    """``text``'s action only looks: some clause of it is a checking action
    (confirm, check, verify, look at, make sure … or a question) and no
    clause anywhere does something outward (see :func:`_clause_outward`).
    Ambiguous means ask: anything else needs the person's approval."""
    act = _POST_LABEL.sub("", action(text))
    if not act:
        return False
    looks = False
    for clause in _BREAKS.split(act):
        clause = _LEAD.sub("", (clause or "").strip()).strip()
        clause = re.sub(r"^(?:\d+[.)]|[-*•])\s*", "", clause)
        if not clause:
            continue
        head_checks = bool(_CHECK_HEAD.match(clause))
        if head_checks and re.match(r"^(?:run|re-?run|execute)\b", clause, re.I):
            head_checks = _runs_tests(clause.split(), 0)
        if re.match(r"^(?:run|re-?run)\b", clause, re.I) and _runs_tests(
            clause.split(), 0
        ):
            head_checks = True  # "re-run the flaky test 20 times"
        asks = bool(_ASK.match(clause)) and not re.match(
            r"^\w+\s+(?:you|we|i)\b", clause, re.I
        )
        if _clause_outward(clause, head_checks or asks):
            return False
        looks = looks or head_checks or asks
    return looks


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
