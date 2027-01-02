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
import functools
import re
import time
from typing import Any, Dict, Iterable, List, Optional, Tuple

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


@functools.lru_cache(maxsize=1 << 16)
def _close(a: str, b: str) -> bool:
    """One typed word is a slip of a name's word ("wroker" ↔ "worker"):
    the same word, or 4+ letters and very alike. (Kept: every typed line
    tries its words against every session's name words.)"""
    if a == b:
        return True
    if min(len(a), len(b)) < _TYPO_MIN:
        return False
    if sorted(a) == sorted(b):
        return True  # letters swapped
    # difflib's ratio is at most 2·shared letters/(both lengths): below 0.8
    # it is never alike, and that is cheaper to see than the ratio.
    if 2 * min(len(a), len(b)) < 0.8 * (len(a) + len(b)):
        return False
    if 2 * sum(min(a.count(c), b.count(c)) for c in set(a)) < 0.8 * (len(a) + len(b)):
        return False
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


def _may_name(low: str, words: List[str], rows: Iterable[dict]) -> List[dict]:
    """The rows :func:`named` may find in ``low``: every word of the name in
    it (as named, or its words together), or a typed word that may be a
    slip of the name's first word (:func:`slip` holds only if the first
    word of the window is alike, the same, or the name's first word cut
    short), or of the name written as one word. The rest it can never find:
    leaving them out changes nothing, and spares a slip test of every name
    at every word (most of a typed line's time with 200 sessions)."""
    rows = list(rows)
    idx = _names_index(tuple(_title(r) for r in rows))
    seen = idx["firsts"]
    if len(seen) > 20000:
        seen.clear()  # each word typed to this fleet, kept within bounds
    firsts: set = set()
    by_len: Dict[int, List[str]] = {}
    for w in set(words):
        got = seen.get(w)
        if got is None:
            got = seen[w] = frozenset(_firsts_for(w, idx))
        firsts |= got
        by_len.setdefault(len(w), []).append(w)
    out = []
    for r, (parts, one) in zip(rows, idx["rows"]):
        if not parts:
            continue
        if parts[0] in firsts or (parts[0] in low and all(x in low for x in parts[1:])):
            out.append(r)
            continue
        n = len(one)
        # The name as one word: a typed word as long, less one, up to the
        # half again longer that :func:`_close` can still find alike.
        if n >= 8 and any(
            _close(w, one)
            for k in range(n - 1, n + n // 2 + 1)
            for w in by_len.get(k, ())
        ):
            out.append(r)
    return out


@functools.lru_cache(maxsize=64)
def _names_index(titles: tuple) -> dict:
    """Each title's name words and the name as one word, and the names'
    first words by length and by their first three letters."""
    rows, by_len, by_start = [], {}, {}
    for title in titles:
        parts = _toks(title.split("::", 1)[-1])
        rows.append((parts, "".join(parts)))
        if parts:
            p = parts[0]
            by_len.setdefault(len(p), set()).add(p)
            by_start.setdefault(p[:3], set()).add(p)
    return {"rows": rows, "by_len": by_len, "by_start": by_start, "firsts": {}}


def _firsts_for(w: str, idx: dict) -> set:
    """The names' first words typed word ``w`` may be in a slip: itself,
    one it starts (3 letters or more), or, 4 letters or more, one alike
    (:func:`_close`)."""
    out = set()
    if len(w) >= 3:
        out |= {p for p in idx["by_start"].get(w[:3], ()) if p.startswith(w)}
    if w in idx["by_len"].get(len(w), ()):
        out.add(w)
    if len(w) < _TYPO_MIN:
        return out
    for lp, ps in idx["by_len"].items():
        if 2 * min(len(w), lp) >= 0.8 * (len(w) + lp):
            out |= {p for p in ps if p not in out and _close(w, p)}
    return out


#: :func:`named`'s last answers: one typed line asks it again of the same
#: words over the same sessions (each piece's kind, command, address).
_NAMED_SEEN: Dict[tuple, tuple] = {}


def named(text: str, rows: Iterable[dict]) -> Tuple[Optional[dict], str]:
    """See :func:`_named`; the same words over the same rows (the same
    dicts, the same titles) answered once."""
    rows = list(rows)
    key = (str(text or ""), tuple(_title(r) for r in rows))
    got = _NAMED_SEEN.get(key)
    if got is not None and all(a is b for a, b in zip(got[0], rows)):
        return got[1]
    out = _named(text, rows)
    if len(_NAMED_SEEN) >= 256:
        _NAMED_SEEN.clear()
    _NAMED_SEEN[key] = (rows, out)
    return out


def _named(text: str, rows: Iterable[dict]) -> Tuple[Optional[dict], str]:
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
    for r in _may_name(low, words, rows):
        title = _title(r)
        name = title.split("::", 1)[-1]
        if not name or not _distinct(name):
            continue
        n = name.lower()
        if n in low and re.search(r"(?<![\w-])@?%s(?![\w-])" % re.escape(n), low):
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
        # The longest name wins over one inside it ("api-auth-v2" ⊃
        # "api-auth"). Names, not titles: "mac-mini::acme-api" holds
        # "acme-api", yet it is the same name on another computer.
        found = [
            r
            for r in found
            if not any(
                r is not o
                and _bare(r).lower() in _bare(o).lower()
                and _bare(r).lower() != _bare(o).lower()
                for o in found
            )
        ]
        if len(found) > 1:
            found = _on_which_computer(low, found)
        if len(found) == 1:
            return found[0], how
        if len(found) > 1:
            return None, "many"
    return None, ""


def _bare(row: dict) -> str:
    """A row's name without its computer (``mac-mini::acme-api`` →
    ``acme-api``)."""
    return _title(row).split("::", 1)[-1]


def _on_which_computer(low: str, found: List[dict]) -> List[dict]:
    """Rows of one name on several computers, narrowed by what the text
    says: "on mac-mini" (its key or host name, dashes or spaces) keeps that
    computer's, "here" / "on this computer" keeps this one's. Said neither
    way, all stay: the name alone does not say which is meant."""
    if len({_bare(r).lower() for r in found}) != 1:
        return found

    def said(name: str) -> bool:
        parts = [re.escape(x) for x in re.split(r"[-_\s]+", name.lower()) if x]
        return bool(parts) and bool(
            re.search(
                r"\bon\s+(?:the\s+)?" + r"[-_\s]+".join(parts) + r"(?![\w-])", low
            )
        )

    there = [
        r
        for r in found
        if "::" in _title(r)
        and (
            said(_title(r).split("::", 1)[0])
            or (r.get("device_label") and said(str(r.get("device_label"))))
        )
    ]
    if there:
        return there
    if re.search(r"\b(?:here|on\s+this\s+(?:computer|machine))\b", low):
        return [r for r in found if "::" not in _title(r)] or found
    return found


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
    "start": "resume",
    "run": "resume",
    "kick off": "resume",
    "move": "move",
    "rename": "rename",
    "delete": "delete",
    "remove": "delete",
    "ship": "ship",
    "merge": "ship",
}
_VERB_RE = "|".join(sorted(_VERBS, key=len, reverse=True))
#: Words around a session in a command that are no part of it.
_CMD_FILLER = frozenset(
    "the a my our this that session sessions agent agents one please now up "
    "it down again back over pls thanks".split()
)
#: "merge X into main", "ship X to main": where it lands is the ship choice's.
_INTO_MAIN_RE = re.compile(
    r"\s+(?:in)?to\s+(?:the\s+)?(?:main|master|trunk|default)(?:\s+branch)?$", re.I
)
_SHOW_ME_RE = re.compile(
    r"^(?:(?:please|pls|can you|could you|ok|so)[\s,]+)*(?:show(?:\s+me)?|let\s+me\s+see|"
    r"can\s+i\s+see|open|view|see|give\s+me|pull\s+up)\b",
    re.I,
)
#: "show me the diff for X", "X's diff", "what did X change", "what has X
#: changed": X's changes, on its Diff tab.
_DIFF_RE = re.compile(
    r"\b(?:diff|diffs|changes|changeset|changed\s+files)\b"
    r"|^(?:so\s+|and\s+|ok\s+)?what\s+(?:did|has|have)\b.*\bchang(?:e|ed)\b",
    re.I,
)
_ALL_RE = re.compile(
    r"^(?:(?:please|pls|ok(?:ay)?|can you|could you)[\s,]+)*"
    r"(?P<verb>stop|pause|un\s*pause|resume|wake(?:\s+up)?|close|restart)\s+"
    r"(?:them\s+all|all(?:\s+of\s+them)?|everything|every\s+(?:session|agent|one)|"
    r"all\s+(?:the\s+)?(?:sessions|agents))\b",
    re.I,
)
#: Where a reason or a detail is tacked on after a command.
_REASON_RE = re.compile(
    r"[.?!;]\s+|,\s*(?=(?:because|since|as|it'?s|its|they'?re|we'?re|i'?m|im)\b)|"
    r"\s+(?=(?:because|since|cause|cos)\b)",
    re.I,
)
_CMD_START_RE = re.compile(
    r"^(?:(?:please|pls|ok(?:ay)?|hey|so|can you|could you|would you)[\s,]+)*"
    r"(?P<verb>%s)\s+(?P<rest>.+?)[\s.!]*$" % _VERB_RE,
    re.I | re.S,
)
#: "… restart it", "… stop it", "close that one": the verb on what was named.
_CMD_IT_RE = re.compile(
    r"(?:^|[.?!,;:]\s*|\s(?:so|then|and|pls|please)\s+)(?:please\s+)?"
    r"(?P<verb>%s)\s+(?:it|that|this|that one|this one|him|her|them)\b[\s.!]*$"
    % _VERB_RE,
    re.I,
)
#: "rename usage-report to finance numbers": the new name, up to three words
#: (joined with dashes, as a session's name is written).
_RENAME_TO_RE = re.compile(
    r"\s+(?:to|as|into)\s+(?!(?:something|anything|sth|smth|be|use|a|an|the|its|match)\b)"
    r"(?P<to>[A-Za-z0-9][\w.-]{0,59}(?:\s+[A-Za-z0-9][\w.-]{0,29}){0,2})$",
    re.I,
)
#: The verbs that may call a session by a part of its name ("kill flaky"):
#: not "run", "start", "end", "move", which are as often work.
_NICK_VERBS = frozenset(
    "stop pause resume unpause restart reboot relaunch close kill reopen wake "
    "rename".split()
)
#: A command, then a tail that only says not to wait ("start nightly-deps
#: now, don't wait for tonight"): the head is the command.
_WAIT_TAIL_RE = re.compile(
    r"^(?P<head>.+?)(?:[,;.]\s*|\s+)(?:and\s+|but\s+)?(?:don'?t|dont|do not|no need to|"
    r"no point|without)\s+wait(?:ing)?\b.*$",
    re.I | re.S,
)
#: "… to mac-mini": a move names where.
_MOVE_TO_RE = re.compile(r"\s+to\s+(?P<to>[\w.\- ]{2,40})$", re.I)
#: "bring back ledger-sync", "bring ledger-sync back": on a session that moved
#: to another computer that is Bring back (the move home); else a reopen.
_BRING_BACK_RE = re.compile(
    r"^(?:please\s+|can you\s+|could you\s+)?bring\s+(?:back\s+(?P<a>.+?)|"
    r"(?P<b>.+?)\s+back)(?:\s+(?:here|home|to\s+this\s+(?:computer|machine|mac|pc)))?"
    r"[\s.!]*$",
    re.I | re.S,
)


def _squash(s: str) -> str:
    """A computer's name with its spaces, dashes and dots taken out: "mac
    mini", "Mac-Mini" and "macmini" all name mac-mini."""
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def computer_called(said: str, rows: Iterable[dict]) -> str:
    """The computer ``said`` names, among the computers the sessions run on
    (``computer::name`` titles), exactly or as squashed; else ``said``
    tidied ("the", a trailing "computer"/"machine"/"mac"/"pc" dropped)."""
    t = " ".join(str(said or "").split())
    t = re.sub(r"^the\s+", "", t, flags=re.I)
    t = re.sub(r"\s+(?:computer|machine|mac|pc)$", "", t, flags=re.I) or t
    want = _squash(t)
    known = {}
    for r in rows:
        title = _title(r)
        if "::" in title:
            dev = title.split("::", 1)[0]
            known.setdefault(_squash(dev), dev)
    if len(want) >= 3 and want in known:
        return known[want]
    return t


def nicknamed(left: List[str], rows: Iterable[dict]) -> Optional[dict]:
    """The ONE session whose name holds every word of ``left`` ("flaky" →
    flaky-ci), or None: two that fit is no answer."""
    if not left or not any(len(w) >= 4 for w in left):
        return None
    fit = [
        r
        for r in rows
        if set(left) <= set(_toks(_title(r).split("::", 1)[-1]))
        and not (
            r.get("closed") and any(_title(o) == _title(r) for o in rows if o is not r)
        )
    ]
    return fit[0] if len(fit) == 1 else None


def _moved_copy_of(away: dict, row: dict) -> bool:
    """Whether ``away`` (a row on another computer) is the copy ``row``'s
    session moved to: it carries a ``moved`` record, and its lineage is
    ``row``'s when both rows carry one."""
    if away is row:
        return True
    if not away.get("moved"):
        return False
    a, b = str(away.get("lineage_id") or ""), str(row.get("lineage_id") or "")
    return not (a and b) or a == b


def _left_here_and_moved(said: str, rows: List[dict]) -> Optional[dict]:
    """The one session meant when a name is both a closed row here and its
    moved copy on another computer (the same session, twice listed): the
    closed one, whose copy :func:`_bring_back` then brings back."""
    want = _toks(said)
    found = [r for r in rows if want and _toks(_bare(r)) == want]
    here = [r for r in found if "::" not in _title(r)]
    there = [r for r in found if "::" in _title(r)]
    if len(here) == 1 and there and all(_moved_copy_of(r, here[0]) for r in there):
        return here[0]
    return None


def _bring_back(t: str, rows: List[dict]) -> Optional[dict]:
    """ "bring back X" → a reopen of X, marked ``back`` when the session named
    moved to another computer (then its moved copy is the one meant)."""
    m = _BRING_BACK_RE.match(t)
    if not m:
        return None
    said = m.group("a") or m.group("b") or ""
    left = [w for w in _toks(said) if w not in _CMD_FILLER]
    if not left or len(left) > 4:
        return None
    row = named(" ".join(left), rows)[0] or nicknamed(left, rows)
    if row is None:
        row = _left_here_and_moved(" ".join(left), rows)
    if row is None:
        return None
    name_words = _toks(_title(row).split("::", 1)[-1])
    if any(not any(_close(w, n) for n in name_words) for w in left):
        return None
    base = _title(row).split("::", 1)[-1]
    # Its moved copy: another computer's session of the same name that
    # MOVED there (and, when both rows say, the same session). An unrelated
    # session that only shares the name on another computer is not it.
    away = [
        r
        for r in rows
        if "::" in _title(r)
        and _title(r).split("::", 1)[-1] == base
        and _moved_copy_of(r, row)
    ]
    if away:
        return {"verb": "reopen", "title": _title(away[0]), "back": True}
    return {"verb": "reopen", "title": _title(row)}


def command(text: str, rows: List[dict]) -> Optional[dict]:
    """A command to MindFlock → ``{"verb", "title"?, "to"?}``, or None. The
    verb must stand first and what follows must be a session's name (or
    "all", "everything"); or the words name a session and end in "restart
    it". "move the button left" and "close the modal" are work, not
    commands: what follows names no session."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    m = _ALL_RE.match(t)
    if m:
        v = re.sub(r"\s+", "", m.group("verb").lower())
        v = {"unpause": "resume", "wake": "resume", "wakeup": "resume"}.get(v, v)
        return {"verb": _VERBS.get(v, v), "title": "", "all": True}
    head = _REASON_RE.split(t, maxsplit=1)[0].strip(" ,")
    if head and head != t and len(head.split()) >= 2:
        got = command(head, rows)  # "close X, please? It's all merged"
        if got is not None:
            return got
    m = _CMD_IT_RE.search(t)
    if m:
        row, how = named(t[: m.start()] or t, rows)
        if row is not None:
            return {"verb": _VERBS[m.group("verb").lower()], "title": _title(row)}
    back = _bring_back(t, rows)
    if back is not None:
        return back
    w = _WAIT_TAIL_RE.match(t)
    if w and w.group("head") != t:
        got = command(w.group("head"), rows)
        if got is not None:
            return got
    m = _CMD_START_RE.match(t)
    if not m:
        return None
    verb = _VERBS[m.group("verb").lower()]
    rest = m.group("rest")
    dest = ""
    if verb == "rename":
        mm = _RENAME_TO_RE.search(rest)
        if not mm:
            return None
        dest, rest = re.sub(r"\s+", "-", mm.group("to")), rest[: mm.start()]
    elif verb == "ship":
        rest = _INTO_MAIN_RE.sub("", rest)
    elif verb == "move":
        mm = _MOVE_TO_RE.search(rest)
        if not mm:
            return None
        dest, rest = computer_called(mm.group("to"), rows), rest[: mm.start()]
    left = [w for w in _toks(rest) if w not in _CMD_FILLER]
    if not left:
        return None
    row = named(" ".join(left), rows)[0]
    if row is None and m.group("verb").lower() in _NICK_VERBS:
        row = nicknamed(left, rows)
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
    r"any (?:news|update|progress|idea|luck|word)|status of|is there|is it|are we|"
    r"(?:i\s+)?wonder(?:ing)?\s+(?:if|whether)|curious\s+(?:if|whether|how|what)|"
    r"tell me (?:if|whether|how|what|where|when|why))\b",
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
#: More of what people ask MindFlock about, once nothing else claimed it.
_APP_LOOSE_RE = re.compile(
    r"\b(?:waiting on me|needs? me|spen[dt]|costs?|laptop|queued|running ones|"
    r"closing|close a|delete the branch|switch(?:ing)? between)\b",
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


#: Words before a question that are no part of it: "sorry to pester, but",
#: "hi!", "quick question:", "do you know roughly where …".
_PREFACE_RE = re.compile(
    r"^(?:(?:sorry(?:\s+to\s+(?:pester|bother|bug|ask)(?:\s+you)?(?:\s+again)?)?|hi|hey|"
    r"hello|ok(?:ay)?|so|um+|uh+|quick question|just wondering|out of curiosity|"
    r"btw|by the way)[\s,!.:\u2013\u2014-]+(?:but\s+)?)+",
    re.I,
)
_DO_YOU_KNOW_RE = re.compile(
    r"^(?:do|does)\s+(?:you|anyone|anybody)\s+(?:happen\s+to\s+)?know\s+"
    r"(?:roughly\s+|by any chance\s+)?(?=(?:if|whether|where|when|what|how|why|who|which)\b)",
    re.I,
)


def unpreface(text: str) -> str:
    """``text`` without the words before its question ("sorry to pester,
    but do you know where …" → "where …")."""
    t = _PREFACE_RE.sub("", " ".join(str(text or "").split()))
    return _DO_YOU_KNOW_RE.sub("", t) or str(text or "")


def is_question(text: str) -> bool:
    """A question, not a request ("can you …" asks for work)."""
    t = unpreface(str(text or "").strip())
    if not t or _REQUEST_RE.match(t):
        return False
    if not t.endswith("?") and re.match(
        r"(?i)^(?:have|get)\s+(?:someone|somebody|an?\s+agent|one\s+of\s+them|it)\s+\w",
        t,
    ):
        return False  # "have someone write the release notes": an order
    if not t.endswith("?") and re.match(r"(?i)^(?:don['\u2019]?t|do\s+not|never)\b", t):
        return False  # "dont merge api-docs yet": an order
    return (
        t.endswith("?")
        or bool(_QUESTION_RE.match(t))
        or bool(
            re.search(
                r"\b(?:yet|so far|by now|still (?:running|going|alive|stuck))\s*\??$",
                t,
                re.I,
            )
        )
    )


def asks_help(
    text: str, rows: List[dict], projects: Iterable[str] = (), loose: bool = False
) -> bool:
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
    if loose and (_APP_RE.search(t) or _APP_LOOSE_RE.search(t)):
        return True  # held anyway: Ask leads
    if _APP_RE.search(t):
        return bool(_HOWTO_RE.match(t)) or bool(
            re.match(r"^(?:what|whats|what's|where|wheres|where's|why)\b", low)
        )
    return False


#: After the question, something to do: "…, it should also export the
#: refunds", "…, could you make it run 50 times", "… and please add a test".
_THEN_ASKS_RE = re.compile(
    r"\w[,;.?!\u2014-]*\s+(?:(?:and|but|also|then|so)\s+)*(?:"
    r"(?:it|that|this|they)\s+(?:should|must|needs?\s+to|has\s+to|ought\s+to)\b"
    r"|(?:could|can|would|will)\s+(?:you|it|u)\s+(?:please\s+|also\s+)?(?!see\b|tell\b|show\b)\w+"
    r"|(?:please|pls)\s+(?!tell\b|show\b)\w+)"
    r"|[,;.?!]\s*(?:and\s+|also\s+|then\s+)*(?:make|add|fix|change|remove|run|write|"
    r"update|use|test|rename|move|check|keep|stop|skip|include|export)\b",
    re.I,
)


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
    if _THEN_ASKS_RE.search(t):
        return None  # "how is x doing, it should also export …": a request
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
    r"don'?t\s+let\s+me\s+forget|note\s+to\s+self)\b(?:\s+(?:to|that|about)\b)?",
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


#: Words before what is to be done: "could someone please", "ok so".
_ASK_LEAD_RE = re.compile(
    r"^(?:(?:ok(?:ay)?|so|um+|uh+|er+|ugh+|argh+|hmm+|well|like|hey|hi|and|also|then|please|pls|kindly|just|"
    r"(?:can|could|would|will)\s+(?:you|u|someone|somebody|anyone|an agent)|"
    r"someone|somebody|i want you to|i'?d like you to|go\s+and|let'?s)[\s,]+)*",
    re.I,
)
#: What an agent does to code and data.
_WORK_VERBS = frozenset(
    "fix add run check update upgrade bump write make build create refactor test "
    "review clean migrate deploy generate go look investigate rebuild remove delete "
    "rename document draft implement improve speed optimize optimise port convert "
    "rewrite split merge move change set configure install audit scan lint format "
    "profile benchmark measure compute export import sync back archive tidy prune "
    "translate summarize summarise analyse analyze compare research find debug trace "
    "repair restore reindex index publish release ship tag bisect retry rerun redo "
    "replace drop pin unpin crawl scrape fetch download upload compile package verify "
    "validate triage label sort dedupe dedup extract parse rename collect gather "
    "prepare draft outline plan explore try use switch enable disable turn rotate "
    "vacuum send re-run rebase cleanup reset seed load backfill notify post open "
    "close start stop restart kill email-the".split()
)
#: The same, but only as the first word (elsewhere they are nouns: "customer
#: support emails", "the rate limit").
_LEAD_WORK_VERBS = frozenset(
    "put hook wire style center centre increase decrease reduce allow support show "
    "hide cache rate limit animate handle log paginate simplify have let align "
    "restyle redesign harden secure teach get throttle batch stream store save".split()
)
#: What only the person does: an agent cannot email Sam or buy milk.
_CHORE_VERBS = frozenset(
    "email call phone text ring buy pay book meet visit renew".split()
)
_TALK_VERBS = frozenset("ask tell remind ping message dm".split())
_NOT_A_PERSON = frozenset(
    "the a an this that these those it its our my your their all every each "
    "everyone everybody nobody noone anyone anybody someone somebody".split()
)
_NOT_A_PERSON_THING = frozenset(
    "link links address addresses field template templates notification "
    "notifications verification confirmation sending service api button list "
    "reminder reminders digest footer header body subject queue job jobs "
    "provider support me us them it".split()
)
_MYSELF_RE = re.compile(
    r"\b(?:myself|i'?ll do (?:it|that|this)|i will do (?:it|that|this)|by hand|"
    r"in person|i have to do (?:it|that)|ive got to do|i've got to do)\b",
    re.I,
)
_I_NEED_RE = re.compile(
    r"^(?:i\s+(?:really\s+)?(?:need|have|got|must|should|gotta|ought)\s+(?:to\s+)?|"
    r"i'?ve\s+got\s+to\s+|ive\s+got\s+to\s+|gotta\s+|got\s+to\s+|need\s+to\s+|"
    r"have\s+to\s+|must\s+|don'?t\s+forget\s+to\s+)",
    re.I,
)


#: "the switch", "my test": a thing, though the word is also a verb.
_ARTICLES = frozenset("the a an my our your this that these those its".split())
#: "make it faster", "go with sqlite": what it is about is not said.
_VAGUE_RE = re.compile(
    r"^(?:(?:make|fix|change|try|do|redo|move|put|keep|turn|let|use)\s+"
    r"(?:it|that|this|them|these|those)\b|go\s+(?:w|with|for|ahead)\b)",
    re.I,
)
#: Why, said after the ask: "…, i need that machine tonight".
_WHY_TAIL_RE = re.compile(
    r"[,;.]\s*(?:(?:because|since|cause|cuz|as|so)\s+)?(?:i|we|they)(?:'?ll|'?m|'?re)?\s+"
    r"(?:need|want|have|use|leave|present|got|am|are|will|must)\b.*$",
    re.I | re.S,
)


def _first_words(text: str) -> List[str]:
    t = re.sub(r"^[\W_]+", "", " ".join(str(text or "").split()))
    t = _ASK_LEAD_RE.sub("", t)
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'-]*", t.lower())]


def agent_work(text: str) -> bool:
    """The words ask for something an agent can do: they open (after "could
    someone please …") with a verb of work on code or data."""
    t = " ".join(str(text or "").split())
    # "in acme-web, upgrade react", "acme-api: rotate the keys": the project
    # first, then the instruction.
    t = re.sub(
        r"^(?:(?:in|for|on)\s+[\w.-]+\s*[,:]?|[\w.-]+\s*:)\s*", "", t, flags=re.I
    )
    w = _first_words(t)
    w = _first_words(_I_NEED_RE.sub("", " ".join(w)))
    if not w or w[0] in _CHORE_VERBS:
        return False
    if _VAGUE_RE.match(" ".join(w)):
        return False
    return w[0] in _LEAD_WORK_VERBS or any(
        x in _WORK_VERBS and not (i and w[i - 1] in _ARTICLES)
        for i, x in enumerate(w[:3])
    )


def chore(text: str, rows: Iterable[dict] = ()) -> bool:
    """A chore of the person, not work for an agent: "i need to email sam",
    "buy milk", "ask Priya about the numbering", "… I'll do that myself"."""
    t = " ".join(str(text or "").split())
    if not t or _MYSELF_RE.search(t):
        return bool(t)
    w = _first_words(_I_NEED_RE.sub("", " ".join(_first_words(t))))
    if len(w) < 2:
        return False
    if w[0] in _CHORE_VERBS:
        if w[0] in ("email", "call", "text", "ring", "meet", "phone"):
            # A person after it ("email sam"), not a thing ("email link").
            return w[1] not in _NOT_A_PERSON and w[1] not in _NOT_A_PERSON_THING
        return True
    if (
        w[0] in _TALK_VERBS
        and w[1] not in _NOT_A_PERSON
        and w[1] not in ("me", "us", "it")
    ):
        # "ask priya about …", not "ask the release notes one to …" nor a
        # session's name.
        rows = list(rows)
        return named(" ".join(w[1:3]), rows)[0] is None and not any(
            _close(w[1], n) for r in rows for n in _toks(_title(r).split("::")[-1])
        )
    return False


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
    r"\b(?P<w>(?:the\s+)?day\s+after\s+(?:tomorrow|tmrw|tmr)|tonight|tomorrow|tmrw|tmr|this\s+(?:morning|afternoon|evening)|"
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
    r"\b(?P<on1>on\s+)?(?:the\s+)?(?P<d>\d{1,2})(?:st|nd|rd|th)(?:\s+of\s+(?P<mon>%s))?\b"
    # "on the 4th failure?", "the 3rd try": an ordinal of a thing that ends
    # the line, not a day ("on the 5th bump the versions" is one). Without
    # "on", an ordinal before a noun is a thing anywhere in the line ("the
    # 6th try should wait 1 minute"); before "to", "at", … it is a day
    # ("remind me the 5th to pay rent").
    r"(?(mon)|(?(on1)(?!\s+(?!(?:of|at|to|by|and|or|in|for|from|until|till)\b)[a-z]+\s*(?:[?.!]|$))"
    r"|(?!\s+(?!(?:of|at|to|by|and|or|in|for|from|until|till)\b)[a-z]+\b)))"
    r"|\b(?P<on>on\s+)?(?P<mon2>%s)\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?\b"
    r"(?(on)|(?=\s*(?:[,:]|to\b|at\b|$)))"
    r"|\b(?P<on3>on\s+)?(?P<d3>\d{1,2})\s+(?P<mon3>%s)\b"
    r"(?(on3)|(?=\s*(?:[,:]|to\b|at\b|$)))" % (_MON_WORD, _MON_WORD, _MON_WORD),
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


def _clock_after(
    t: str, start: int, far: bool = True
) -> Tuple[Optional[Tuple[int, int]], str, int]:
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
    if hm is None and far:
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


#: A start that is a path, a command line or a web address: kept as typed.
AS_TYPED_RE = re.compile(
    r"^(?:https?://|www\.|[\w.-]+\.(?:com|org|net|io|dev|app|sh)\b|[.~]?/|\$\s|"
    r"[\w.-]+/[\w./-]|[\w-]+\.(?:py|ts|tsx|js|jsx|json|md|toml|yml|yaml|sh|go|rs|css|html)\b|"
    r"(?:npm|npx|pnpm|yarn|uv|pip|git|gh|cargo|docker|kubectl|python3?|brew|"
    r"curl|grep|rg|sed|mindflock)\s)",
)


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
    if not out or AS_TYPED_RE.match(out):
        return out
    return out[:1].upper() + out[1:]


#: A clock right after its day: " at 9", ", 9:30", " morning at 10", " 3pm".
_OWN_CLOCK_RE = re.compile(
    r"(?:\s+(?:in\s+the\s+)?(?:morning|afternoon|evening|night))?(?:\s*,)?\s*"
    r"(?:(?:at|@|around|by)\s*\d{1,2}(?::\d{2})?|\d{1,2}:\d{2}|\d{1,2}\s*[ap]\.?m)\b",
    re.I,
)
_FAR_CLOCK_RE = re.compile(
    r"\b(?:at|around|by)\s+(?:(?P<word>noon|midday|midnight)\b|"
    r"(?P<h>\d{1,2})(?P<m>:\d{2})?(?=\s*[.!?]*$))",
    re.I,
)
#: "…that the flight is at 6", "the train leaves from york at 7": the clock
#: is part of what is said. Not "to leave at 7", which is when to do it.
_FACT_RE = re.compile(
    r"\b(?:(?:is|are|was)(?:\s+(?:open|closed|due|on|back|over))?|"
    r"(?:starts|begins|leaves|lands|opens|closes|ends|arrives)(?:\s+\w+){0,3}?)\s+"
    r"(?:(?:at|around|by)\s+)?(?:noon|midday|midnight|\d{1,2}(?::\d{2})?(?:\s*[ap]\.?m)?)\b",
    re.I,
)


def _far_clock(t: str, start: int) -> str:
    """``t`` with the clock its day (ending at ``start``) goes with written
    with am or pm: "at noon", "at midnight" (the end of that day), or a
    clock that ends the words: 1 to 6 is the afternoon, 7 to 11 the morning,
    unless the words name the part of the day; "at 15:00" as it is."""
    m = _FAR_CLOCK_RE.search(t, start)
    if not m:
        return t
    if m.group("word"):
        said = "11:59pm" if m.group("word").lower() == "midnight" else "12pm"
    else:
        h, mi = int(m.group("h")), m.group("m") or ""
        if h > 23:
            return t
        if h > 12 or h == 0:
            said = "%d%s%s" % (h - 12 if h > 12 else 12, mi, "pm" if h > 12 else "am")
        else:
            early = re.search(r"\b(?:morning|wake|get\s+up|breakfast|alarm)\b", t, re.I)
            late = re.search(r"\b(?:tonight|evening|night|afternoon)\b", t, re.I)
            pm = not early and (h == 12 or h <= 6 or bool(late))
            said = "%d%s%s" % (h, mi, "pm" if pm else "am")
    return t[: m.start()] + "at " + said + t[m.end() :]


#: "at 6 tonight", "at 9:30 tomorrow": read as "tonight at 6".
_CLOCK_THEN_DAY_RE = re.compile(
    r"\b(?:at|around|by)\s+(?P<clock>\d{1,2}(?::\d{2})?)\s+"
    r"(?P<day>tonight|this\s+(?:morning|afternoon|evening)|tomorrow(?:\s+(?:morning|afternoon|evening|night))?)\b",
    re.I,
)


#: "at 3 on friday", "noon tomorrow", "4:30 on monday", "at 10 on jan 5".
_CLOCK_BEFORE_DAY_RE = re.compile(
    r"\b(?:(?:at|around|by)\s+)?(?P<clock>noon|midday|midnight|\d{1,2}:\d{2}(?:\s*[ap]\.?m)?|"
    r"\d{1,2}\s*[ap]\.?m|(?<=at )\d{1,2}|(?<=by )\d{1,2}|(?<=around )\d{1,2})\s*,?\s+"
    r"(?P<day>tomorrow|tonight|(?:the\s+)?day\s+after\s+tomorrow|"
    r"(?:(?:on|this|next)\s+)?(?:%s)\b(?!\s+\w+(?:ing|s)?\s+(?:at|@))|"
    r"on\s+(?:%s)\s+\d{1,2}(?:st|nd|rd|th)?|on\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)|"
    r"on\s+\d{1,2}\s+(?:%s))\b" % (_DAY_WORD, _MON_WORD, _MON_WORD),
    re.I,
)


def _day_first(m: "re.Match") -> str:
    clock = m.group("clock").lower()
    clock = {"noon": "12pm", "midday": "12pm", "midnight": "11:59pm"}.get(clock, clock)
    return "%s at %s" % (m.group("day"), clock)


def when(text: str, now: Optional[float] = None) -> Optional[dict]:
    """The time words in ``text`` → ``{"when", "schedule", "prompt", "due"}``
    (``schedule``: ``{"once": "YYYY-MM-DDTHH:MM"}``, ``{"cron"}`` or
    ``{"at", "days"}``; ``due``: the first run, local "YYYY-MM-DDTHH:MM"),
    ``{"unclear": phrase}`` for a time that can't be read, or None when it
    says no time. "next week" without a day is Monday at 9:00. A time
    already past today moves on a day; "at 9" alone is no time ("look at 3
    tests")."""
    t = str(text or "")
    t = _CLOCK_THEN_DAY_RE.sub(r"\g<day> at \g<clock>", t)
    t = _CLOCK_BEFORE_DAY_RE.sub(_day_first, t)
    said = next(
        (
            x
            for r in (_EVERY_RE, _TOMORROW_RE, _WEEKDAY_RE, _ON_DATE_RE, _IN_RE)
            if (x := r.search(t))
        ),
        None,
    )
    own = said is not None and bool(_OWN_CLOCK_RE.match(t[said.end() :]))
    fact = said is not None and not own and bool(_FACT_RE.search(t))
    if said is not None and not own and not fact:
        # "tomorrow at noon", "tomorrow to call at 3", "friday at 18:30":
        # the clock that belongs to the day. A day with its own clock keeps
        # every other word ("tomorrow at 9 to call sam at 3").
        t = _far_clock(t, said.end())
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
        hm, part, end = _clock_after(t, m.end(), not fact)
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
        end = m.end()
        if delta >= _dt.timedelta(days=1):
            hm, part, end = _clock_after(t, m.end(), not fact)
            at = at.replace(hour=hm[0] if hm else 9, minute=hm[1] if hm else 0)
            return once(
                at, [(m.start(), end), (0, 0) if own or fact else _clock_span(t)]
            )
        return once(at, [(m.start(), end)])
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
        hm, part, end = _clock_after(t, m.end(), not fact)
        if w == "tonight":
            part = part or "tonight"
        elif w.startswith("this "):
            part = w[5:]
        if hm and part and not re.search(r"\d\s*[ap]\.?m\b", t, re.I):
            # "tonight at 8", "this evening at 6": the day's word says which
            # half of the day.
            hm = (_hour(hm[0], "", part), hm[1])
        if hm is None:
            if w == "today":
                return None  # "today" alone: work for now, said casually
            hm = (_PART_AT.get(part, 21 if part == "tonight" else 9), 0)
        day = base.date() + _dt.timedelta(
            days=2 if "after" in w else 1 if w in ("tomorrow", "tmrw", "tmr") else 0
        )
        at = _dt.datetime(day.year, day.month, day.day, hm[0], hm[1])
        if at <= base and w not in ("tomorrow", "tmrw", "tmr"):
            at += _dt.timedelta(days=1)
        return once(at, [(m.start(), end), (0, 0) if own or fact else _clock_span(t)])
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
        hm, part, end = _clock_after(t, day_m.end(), not fact)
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
        return once(at, spans + [(0, 0) if own or fact else _clock_span(t)])
    if m:
        w = m.group(0).lower()
        hm, part, end = _clock_after(t, m.end(), not fact)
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
        return once(at, [(m.start(), end), (0, 0) if own or fact else _clock_span(t)])
    m = _ON_DATE_RE.search(t)
    if m:
        d = int(m.group("d") or m.group("d2") or m.group("d3"))
        mon = (m.group("mon") or m.group("mon2") or m.group("mon3") or "").lower()
        if not 1 <= d <= 31:
            return None
        hm, part, end = _clock_after(t, m.end(), not fact)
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
        return once(at, [(m.start(), end), (0, 0) if own or fact else _clock_span(t)])
    return None


#: A clock with no day: "at 3pm", "3pm", "at 15:00", "at noon", "at 5"
#: (a bare hour only after "at"/"@", and not before a noun: "look at 3
#: tests").
_BARE_CLOCK_RE = re.compile(
    r"(?:\b(?:at|@|around|by)\s*)?\b(?P<word>noon|midday|midnight)\b"
    r"|(?:\b(?P<at>at|@|around|by)\s*)?\b(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*"
    r"(?P<ap>am|pm|a\.m\.|p\.m\.)?(?![\w:])",
    re.I,
)
#: Words after a bare "at 5" that leave it a clock.
_AFTER_CLOCK_RE = re.compile(
    r"^\s*(?:$|[,.;:!?\-\u2014]|(?:to|and|then|so|please|pls|sharp|o'?clock|"
    r"today|tonight|tomorrow|ish|or\s+so|remind|run|check|look)\b)",
    re.I,
)


def bare_clock(
    text: str, now: Optional[float] = None, loose: bool = False
) -> Optional[dict]:
    """A clock said with no day ("at 3pm", "at 15:00", "at noon", "at 5")
    → the next time it comes round, as :func:`when` gives it; None when
    there is none. A bare hour 1 to 7 is the afternoon. ``loose``: a bare
    "at 5" counts too (a reminder or a time at the start); otherwise only a
    clock with am/pm or minutes, or noon/midnight."""
    t = str(text or "")
    base = _dt.datetime.fromtimestamp(time.time() if now is None else now).replace(
        second=0, microsecond=0
    )
    for c in _BARE_CLOCK_RE.finditer(t):
        if c.group("word"):
            w = c.group("word").lower()
            h, mi = (0, 0) if w == "midnight" else (12, 0)
        else:
            h, mi = int(c.group("h")), int(c.group("m") or 0)
            ap = (c.group("ap") or "").replace(".", "").lower()
            if h > 23 or mi > 59:
                continue
            if not ap and not c.group("m"):
                if not (loose and c.group("at")) or not _AFTER_CLOCK_RE.match(
                    t[c.end() :]
                ):
                    continue
                if h > 12:
                    continue
            elif not ap and not c.group("at") and not loose:
                continue
            if ap == "pm" and h < 12:
                h += 12
            elif ap == "am" and h == 12:
                h = 0
            elif not ap and 1 <= h <= 7:
                h += 12  # "at 5": the afternoon
        at = base.replace(hour=h, minute=mi)
        if at <= base:
            at += _dt.timedelta(days=1)
        return {
            "when": "Once " + _say(at, base),
            "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
            "prompt": _strip(t, [c.span()]),
            "due": at.strftime("%Y-%m-%dT%H:%M"),
        }
    return None


_BEFORE_DAY_RE = re.compile(
    r"\b(?:before|by)\s+(?:(?:this|next|the|this\s+coming)\s+)?(?P<day>%s)\b"
    % _DAY_WORD,
    re.I,
)


def _before_day(text: str, now: Optional[float] = None) -> Optional[dict]:
    """ "before friday" → the working day before it at 9:00, the words kept
    whole ("Renew the ssl cert before Friday"); None when it says no such
    thing. A day already past moves to that day itself at 9:00."""
    t = str(text or "")
    m = _BEFORE_DAY_RE.search(t)
    if not m or not m.group(0).lower().startswith("before"):
        return None
    base = _dt.datetime.fromtimestamp(time.time() if now is None else now).replace(
        second=0, microsecond=0
    )
    name = m.group("day").lower()
    name = next((d for d in _DAYS if d.startswith(name[:3])), None)
    if name is None:
        return None
    ahead = (_DAYS.index(name) - base.weekday()) % 7 or 7
    day = base.date() + _dt.timedelta(days=ahead)
    prev = day - _dt.timedelta(days=1)
    while prev.weekday() >= 5:
        prev -= _dt.timedelta(days=1)
    at = _dt.datetime(prev.year, prev.month, prev.day, 9, 0)
    if at <= base:
        at = _dt.datetime(day.year, day.month, day.day, 9, 0)
    said = t[: m.start("day")] + name.capitalize() + t[m.end("day") :]
    said = re.sub(
        r"^(?:remind\s+me\s+)?(?:to|that|about)\s+", "", said.strip(), flags=re.I
    )
    return {
        "when": "Once " + _say(at, base),
        "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
        "prompt": said[:1].upper() + said[1:],
        "due": at.strftime("%Y-%m-%dT%H:%M"),
    }


#: A time said first: "at 3pm run the tests", "3pm: deploy".
_CLOCK_FIRST_RE = re.compile(
    r"^(?:(?:ok(?:ay)?|so|um+|please)[\s,]+)*(?:(?:at|@|around)\s*)?"
    r"(?:\d{1,2}(?::\d{2})?\s*(?:am|pm|a\.m\.|p\.m\.)?|noon|midnight)\b",
    re.I,
)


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
        r"\s*(?:at\b|@|(?:around|by)\s+\d|morning|afternoon|evening|night|,|"
        r"\d{1,2}(?::\d{2})?\s*(?:am|pm)|\d{1,2}:\d{2}|$)",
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
#: A time phrase: when one is left over after a time is read (or none was
#: read at all), the time was only half understood.
_TIMEY_RE = re.compile(
    r"\b(?:(?:first|last|end|start|beginning|middle)\s+of\s+(?:the\s+)?(?:month|week|day|year|quarter)|"
    r"noon|midnight|weekdays?|every\s+other|(?<!off\s)(?:at|by|around)\s+(?:like\s+|about\s+|around\s+)?"
    r"(?:\d{1,2}(?::\d{2})?"
    r"(?!\s+(?!(?:am|pm|a\.m|p\.m|o'?clock|tonight|tomorrow|today|and|to|on|or|then|in|"
    r"sharp|please|pls|ish)\b)[a-z]{2,})(?!\s*(?:%%|x\b|ms\b|mb\b|gb\b|kb\b|px\b))"
    r"|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)|after\s+(?:lunch|work|dinner|the\s+meeting)|"
    r"before\s+(?:lunch|eod|end\s+of\s+day)|eod|eow|\d{1,2}\s*h\b|\d{1,2}\s*(?:am|pm)|"
    r"o'?clock|tonight|tomorrow|tmrw|tmr|this\s+(?:morning|afternoon|evening|week|weekend)|"
    r"next\s+(?:month|week|year|weekend|%s)|%s|end\s+of\s+(?:the\s+)?(?:day|week|month))\b"
    % (_DAY_WORD, _DAY_WORD),
    re.I,
)
#: The past, or a span: a question or a report, no time to act on.
_PAST_TIME_RE = re.compile(
    r"\b(?:yesterday|last\s+(?:night|nite|week|month|time|\w+day)|ago|since|earlier|"
    r"this\s+morning|today|tonight'?s)\b",
    re.I,
)


def time_left(text: str) -> Optional[str]:
    """A time phrase in ``text`` that reads as one to act on (not the past),
    or None."""
    if _PAST_TIME_RE.search(text or ""):
        return None
    m = _TIMEY_RE.search(text or "")
    return m.group(0) if m else None


#: A person's own errand by its words: "I need to …", "note to self".
_OWN_ERRAND_RE = re.compile(
    r"^(?:(?:ok|so|um+)[\s,]+)*(?:i\s+(?:really\s+)?(?:need|have|gotta|must)\s+(?:to\s+)?|"
    r"i'?ve\s+got\s+to\s+|ive\s+got\s+to\s+|note\s+to\s+self\b[:,\s]*|"
    r"don'?t\s+let\s+me\s+forget\s+(?:to\s+)?)",
    re.I,
)
#: "note to self: …" at the start, and what weighs up the work after it
#: ("look at", "look into", "try", "explore", "consider", "check out", …).
_NOTE_TO_SELF_RE = re.compile(
    r"^(?:(?:ok|so|um+)[\s,]+)*note\s+to\s+self\b[:,\s]*", re.I
)
_WEIGHS_UP_RE = re.compile(
    r"(?:maybe\s+)?(?:look\s+(?:at|into)|try(?:\s+out)?|explore|consider|check\s+out|"
    r"think\s+about|research|investigate|compare|evaluate)\b",
    re.I,
)
#: "everyone", "all of them", "them all": every session.
_EVERYONE_RE = re.compile(
    r"\b(?:everyone|everybody|every\s+(?:session|agent|one)|all\s+of\s+them|them\s+all|"
    r"all\s+(?:the\s+)?(?:sessions|agents)|all|everything)\b",
    re.I,
)
_HOW_LONG_RE = re.compile(
    r"\s+(?:(?:un)?'?till?\b.*|for\s+(?:the\s+)?(?:night|day|weekend|evening|now|"
    r"(?:an?|\d+)\s+(?:hours?|minutes?|mins?|days?))\b.*|over\s*night)$",
    re.I | re.S,
)
_APP_VERB_RE = re.compile(
    r"^(?:(?:please|pls|ok(?:ay)?|so|can\s+you|could\s+you)[\s,]+)*"
    r"(?P<verb>pause|un\s*pause|stop|resume|wake(?:\s+up)?|close|kill|end|restart|reboot|"
    r"start|run|kick\s+off|reopen|ship|merge|delete|remove)\b(?P<rest>.*)$",
    re.I | re.S,
)


def _timed_order(t: str, rows: List[dict], now: Optional[float]) -> Optional[dict]:
    """A time next to an order for MindFlock or a session, never a reminder
    by itself (the person would think it set): ``{"kind": "command", …,
    "at"}`` for an app command ("pause search-index at 6pm", "at midnight
    stop all of them"), ``{"kind": "timed_name", "title", "at"}`` for a
    session's name with only a time ("tomorrow at 9 flaky-ci"); None
    otherwise (an order to an agent stays a schedule; the person's own
    errand a reminder)."""
    if _REMIND_RE.search(t) or _OWN_ERRAND_RE.match(t) or _TODO_RE.match(t):
        return None
    got = _before_day(t, now) or when(t, now)
    if got is None and _CLOCK_FIRST_RE.match(t):
        got = bare_clock(t, now, loose=True)
    elif got is None:
        got = bare_clock(t, now)
    if not got:
        # "stop everything in an hour": the wait ends the order.
        m = _IN_RE.search(t)
        if m and not t[m.end() :].strip(" .!"):
            got = when(m.group(0) + ", " + t[: m.start()], now)
    if not got or got.get("unclear") or not got.get("when"):
        return None
    left = (got.get("prompt") or "").strip(" ,.;")
    # How long ("till morning", "for the night") is no part of whose it is.
    left = _HOW_LONG_RE.sub("", left).strip(" ,.;") or left
    due = got.get("due") or ""
    m = _APP_VERB_RE.match(left)
    if m:
        v = re.sub(r"\s+", " ", m.group("verb").lower())
        rest = m.group("rest")
        cmd = command(left, rows)
        if cmd is None and _EVERYONE_RE.search(rest) and len(rest.split()) <= 5:
            v = {
                "un pause": "resume",
                "unpause": "resume",
                "wake up": "resume",
                "wake": "resume",
            }.get(v, v)
            cmd = {"verb": _VERBS.get(v, v), "title": "", "all": True}
        if cmd is not None:
            return dict(cmd, kind="command", at=got["when"], due=due, prompt=left)
    row, _how = named(left, rows)
    if row is not None:
        name_words = _toks(_title(row).split("::", 1)[-1])
        extra = [
            w
            for w in _toks(left)
            if w not in _CMD_FILLER and not any(_close(w, n) for n in name_words)
        ]
        if not extra:
            return {
                "kind": "timed_name",
                "title": _title(row),
                "at": got["when"],
                "due": due,
                "prompt": left,
            }
    return None


_TODO_RE = re.compile(
    r"^(?:todo|to\s*-?\s*do)\b\s*[:\-\u2013\u2014]?\s*(?P<rest>\S.*)$", re.I | re.S
)


_CLOCK = r"\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m\b)?"
#: "half past 3", "quarter to 5".
_PAST_TO_RE = re.compile(
    r"\b(half|(?:a\s+)?quarter)\s+(past|to)\s+(\d{1,2})\b(\s*[ap]\.?m\b)?", re.I
)
#: "in an hour and a half", "in 2 and a half hours", "in 1.5 hours".
_AND_HALF_RE = re.compile(
    r"\bin\s+(?:(?P<a>an|one)\s+hour\s+and\s+a\s+half|"
    r"(?P<n>\d{1,2}|two|three|four)\s+(?:hours\s+and\s+a\s+half|and\s+a\s+half\s+hours)|"
    r"(?P<d>\d{1,2})\.5\s*(?:hours?|hrs?|h))\b",
    re.I,
)
#: "an hour before the 3pm standup", "10 min before 3".
_AHEAD_RE = re.compile(
    r"\b(?P<n>\d{1,3}|an?|one|two|three|four|five|ten|half\s+an)\s+"
    r"(?P<u>min(?:ute)?s?|hours?|hrs?|days?|weeks?)\s+(?:before|ahead\s+of|prior\s+to)\b",
    re.I,
)
#: A time that is not one moment: "between 2 and 3", "before 9", "after 5",
#: and a date in figures (1/5 is January or May).
_NOT_A_MOMENT_RE = re.compile(
    r"\bbetween\s+%s\s*(?:and|-)\s*%s|\b(?:before|after|until|till?)\s+%s(?![\w/])|"
    r"(?:^|\bon\s+|\bby\s+|\bme\s+)\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    % (_CLOCK, _CLOCK, _CLOCK),
    re.I,
)
_A_CLOCK_RE = re.compile(
    r"\b(?:at|@)\s*\d|\d\s*[ap]\.?m\b|\b\d{1,2}:\d{2}\b|\b(?:noon|midday|midnight)\b|"
    r"\bin\s+(?:\d+|an?|half\s+an|one|two|three|four|five|ten)\s+(?:min|h)",
    re.I,
)


#: "friday noon": a clock with no "at" ("the noon train" is not one).
_BARE_NOON_RE = re.compile(
    r"(?<!at )(?<!by )(?<!the )(?<!my )(?<!our )(?<!before )(?<!after )(?<!until )"
    r"(?<!till )(?<!around )(?<!every )(?<!a )\b(?:noon|midday|midnight)\b",
    re.I,
)
_IN_DAYS_RE = re.compile(
    r"\bin\s+(?P<n>\d{1,3}|an?|one|two|three|four|five|ten)\s+(?P<u>day|week)s?\b", re.I
)


def _that_date(m: "re.Match", now: Optional[float]) -> str:
    n = _NUM.get(m.group("n").lower())
    n = int(m.group("n")) if n is None else int(n)
    at = _dt.datetime.fromtimestamp(time.time() if now is None else now)
    at += _dt.timedelta(days=n * (7 if m.group("u").lower() == "week" else 1))
    return "on %s %d" % (_MONTHS[at.month - 1], at.day)


#: "… in 20 min", "… in an hour" that ends the words.
_IN_LAST_RE = re.compile(
    r"^(?P<do>.*\S)\s*,?\s+(?P<in>in\s+(?:\d{1,3}|an?|one|two|three|four|five|ten|half\s+an)\s+"
    r"(?:min(?:ute)?s?|hours?|hrs?))\s*[.!]*$",
    re.I | re.S,
)
#: "make the build run in 5 min", "should expire in an hour": how long.
_TAKES_RE = re.compile(
    r"\b(?:should|must|takes?|expires?|finish(?:es)?|loads?|times?\s+out|within|done|"
    r"to\s+run|runs?\s*$|ends?|make|so\s+that|if|when|every)\b",
    re.I,
)


def _wait_first(t: str) -> str:
    """ "call sam in 20 min" → "in 20 min, call sam"."""
    m = _IN_LAST_RE.match(t)
    return "%s, %s" % (m.group("in"), m.group("do")) if m else t


#: "in 1 hour 15 min", "in an hour and 15", "in 2h30", "in 90m".
_HOURS_MIN_RE = re.compile(
    r"\bin\s+(?:(?P<h>\d{1,2}|an?|one|two|three|four|five|ten)\s*(?:hours?|hrs?|h)"
    r"(?:\s*,?\s*(?:and\s+)?(?:(?P<m>\d{1,2})\s*(?:minutes?|mins?|m)?|(?P<q>a\s+quarter)))?"
    r"|(?P<only>\d{1,3})\s*m)(?![\w:./])(?!\s*(?:[ap]m|people|files|tests)\b)",
    re.I,
)


def _in_minutes(m: "re.Match") -> str:
    if m.group("only"):
        return "in %s min" % m.group("only")
    if (
        not m.group("m")
        and not m.group("q")
        and re.search(r"\shours?$|\shrs?$", m.group(0), re.I)
    ):
        return m.group(0)
    h = _NUM.get(m.group("h").lower())
    h = int(m.group("h")) if h is None else int(h)
    return "in %d min" % (h * 60 + (15 if m.group("q") else int(m.group("m") or 0)))


def _plain_times(t: str, now: Optional[float]) -> str:
    """``t`` with the ways of saying a time written the plain way."""

    def past_to(m: "re.Match") -> str:
        h = int(m.group(3))
        mi = 30 if m.group(1).lower() == "half" else 15
        if m.group(2).lower() == "to":
            h, mi = (h - 1) or 12, 60 - mi
        return "%d:%02d%s" % (h, mi, m.group(4) or "")

    def half(m: "re.Match") -> str:
        n = m.group("a") or m.group("n") or m.group("d")
        n = _NUM.get(n.lower()) or (int(n) if n.isdigit() else 1)
        return "in %d min" % (n * 60 + 30)

    t = re.sub(r"\b(at|by|around)\s+(\d{1,2})\.(\d{2})\b", r"\1 \2:\3", t, flags=re.I)
    t = re.sub(r"\b(?:tomm?orr?r?ow|tmrw|tmr)\b", "tomorrow", t, flags=re.I)
    t = re.sub(
        r"\b((?:at|around|by)\s+\d{1,2}(?::\d{2})?)\s*-?ish\b", r"\1", t, flags=re.I
    )
    t = _PAST_TO_RE.sub(past_to, t)
    t = _BARE_NOON_RE.sub(r"at \g<0>", t)
    t = _HOURS_MIN_RE.sub(_in_minutes, t)
    if _ANY_CLOCK_RE.search(t):
        # "in 2 days at 3": that date, so its clock is read with it.
        t = _IN_DAYS_RE.sub(lambda m: _that_date(m, now), t)
    t = _AND_HALF_RE.sub(half, t)
    if not (_TOMORROW_RE.search(t) or _WEEKDAY_RE.search(t) or _ON_DATE_RE.search(t)):
        hour = _dt.datetime.fromtimestamp(time.time() if now is None else now).hour
        t = re.sub(
            r"^in\s+the\s+morning\b",
            "tomorrow morning" if hour >= 4 else "this morning",
            t,
            flags=re.I,
        )
    return t


#: Every clock in the words, to check none is left out.
_ANY_CLOCK_RE = re.compile(
    r"\b(?:(?P<w>noon|midday|midnight)|(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap])\.?m|"
    r"(?P<h2>\d{1,2}):(?P<m2>\d{2})|(?:at|@|by|around)\s+(?P<h3>\d{1,2}))\b(?![/.:]\d)",
    re.I,
)
#: "the 3pm meeting": the name of a thing, not when to be told.
_CLOCK_NAME_RE = re.compile(
    r"\b(?P<the>the|my|our|a|this|that)\s+(?P<c>\d{1,2}(?::\d{2})?\s*(?:[ap]\.?m)?)\s+"
    r"(?=(?!on\b|to\b|tomorrow\b)[a-z]{3,})",
    re.I,
)
_HOLIDAY_RE = re.compile(
    r"\b(?:new\s+year'?s?(?:\s+(?:eve|day))?|christmas(?:\s+(?:eve|day))?|xmas|easter|"
    r"thanksgiving|halloween|valentine'?s)\b",
    re.I,
)


def _clock_kept(t: str, got: dict) -> Optional[str]:
    """The clock in ``t`` the reading does not go by, or None: a reminder's
    time is one of the clocks said, or it is asked."""
    said = list(_ANY_CLOCK_RE.finditer(t))
    if not said or not got.get("due") or _IN_RE.search(t):
        return None
    at = _dt.datetime.fromisoformat(got["due"])
    for m in said:
        if m.group("w"):
            hits = (
                {(12, 0)} if m.group("w").lower() != "midnight" else {(23, 59), (0, 0)}
            )
        else:
            h = int(m.group("h") or m.group("h2") or m.group("h3"))
            mi = int(m.group("m") or m.group("m2") or 0)
            ap = (m.group("ap") or "").lower()
            hits = (
                {(h % 12 + (12 if ap == "p" else 0), mi)}
                if ap
                else {(h, mi), ((h + 12) % 24, mi)}
            )
        if (at.hour, at.minute) in hits:
            return None
    return said[0].group(0)


def own_time(words: str, now: Optional[float] = None, loose: bool = False):
    """:func:`_own_time`, and the check that no clock said was left out."""
    names: List[str] = []

    def aside(m: "re.Match") -> str:
        names.append(m.group("c"))
        return "%s \ue000%s\ue001 " % (m.group("the"), "x" * len(names))

    plain = _IN_DAYS_RE.sub(lambda m: _that_date(m, now), _plain_times(words, now))
    if not _AHEAD_RE.search(plain):
        plain = _wait_first(plain)
    t = plain if _AHEAD_RE.search(plain) else _CLOCK_NAME_RE.sub(aside, plain)
    got = _own_time(t, now, loose)
    if got is None:
        return {"unclear": names[0]} if names else None
    if got.get("unclear"):
        return got
    if not (_TOMORROW_RE.search(t) or _WEEKDAY_RE.search(t) or _ON_DATE_RE.search(t)):
        day = _HOLIDAY_RE.search(t)
        if day and not _IN_RE.search(t):
            return {"unclear": day.group(0)}
    if not _AHEAD_RE.search(t):
        two = re.search(
            r"(?i)\bat\s+\d{1,2}(?::\d{2})?\s*(?:[ap]m)?\s+(?:and|or)\s+(?:at\s+)?\d{1,2}(?::\d{2})?\s*(?:[ap]m)?(?=\s*(?:to\b|$))",
            t,
        )
        left = two.group(0) if two else None
        if left is None and not _FACT_RE.search(t):
            left = _clock_kept(t, got)
        if left:
            return {"unclear": left}
    if names and got.get("prompt"):
        got = dict(got)
        for i, c in enumerate(names, 1):
            got["prompt"] = got["prompt"].replace("\ue000%s\ue001" % ("x" * i), c)
    return got


def _own_time(words: str, now: Optional[float] = None, loose: bool = False):
    """When a reminder is for → as :func:`when`; ``{"unclear": …}`` for a time
    said that is not read whole (judge 14: "an hour before the 3pm standup"
    was kept for 15:00). A time is asked, never guessed."""
    t = words

    def read(x: str):
        return _before_day(x, now) or when(x, now) or bare_clock(x, now, loose=loose)

    ahead = _AHEAD_RE.search(t)
    if ahead:
        n = _NUM.get(re.sub(r"\s+", " ", ahead.group("n").lower()))
        n = float(ahead.group("n")) if n is None else n
        u = ahead.group("u").lower()
        unit = 1 if u.startswith("m") else 60 if u.startswith("h") else 1440
        clocks = re.findall(
            r"(?<![\w/:])(?:\d{1,2}:\d{2}(?:\s*[ap]\.?m)?|\d{1,2}\s*[ap]\.?m)\b"
            r"|(?<=before )\d{1,2}(?![\w:/])",
            t,
            re.I,
        )
        day = _TOMORROW_RE.search(t) or _WEEKDAY_RE.search(t) or _ON_DATE_RE.search(t)
        if unit >= 1440 or len(clocks) != 1:
            return {"unclear": ahead.group(0)}
        got = read("%s at %s to go" % (day.group(0) if day else "", clocks[0]))
        if not got or not got.get("due"):
            return {"unclear": ahead.group(0)}
        base = _dt.datetime.fromtimestamp(time.time() if now is None else now)
        at = _dt.datetime.fromisoformat(got["due"]) - _dt.timedelta(minutes=n * unit)
        if at <= base:
            return {"unclear": ahead.group(0)}
        return {
            "when": "Once " + _say(at, base),
            "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
            "prompt": words,
            "due": at.strftime("%Y-%m-%dT%H:%M"),
        }
    dated = re.match(r"(?:(?:on|by)\s+)?\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", t, re.I)
    if dated:
        return {"unclear": dated.group(0)}
    dayless = not (
        _TOMORROW_RE.search(t) or _WEEKDAY_RE.search(t) or _ON_DATE_RE.search(t)
    )
    told = _FACT_RE.search(t)
    if told and dayless and not _IN_RE.search(t) and not _EVERY_RE.search(t):
        return {"unclear": told.group(0)}  # "that standup is at 10": when to say so?
    odd = _NOT_A_MOMENT_RE.search(t)
    if odd and not _A_CLOCK_RE.search(t[: odd.start()] + " " + t[odd.end() :]):
        return {"unclear": odd.group(0).strip()}
    got = read(t)
    if got and not got.get("unclear") and not got.get("due"):
        return {"unclear": got.get("when") or "", "repeats": True}
    return got


#: "dont remind me about the invoice": not a reminder.
_NO_REMIND_RE = re.compile(
    r"(?i)^(?:please\s+)?(?:don['\u2019]?t|do\s+not|stop|no\s+need\s+to)\s+remind"
)


def _addressed(t: str, rows: List[dict]) -> bool:
    """The words begin with a session: "tell release-notes the date changed
    to monday", "theme-toggle needs to ship by friday". They are for it, not
    for the person's own list."""
    m = re.match(r"(?i)^(?:(?:please|ok|also)[\s,]+)*(?:tell|ask|let)\s+", t)
    rest = t[m.end() :] if m else t
    row, _how = named(" ".join(rest.split()[:4]), rows)
    if row is None:
        return False
    first = re.split(r"[-_\s]+", _title(row).split("::")[-1].lower())[0]
    return re.match(r"(?i)^(?:the\s+)?" + re.escape(first), rest) is not None


#: A day word for the phrases below: a weekday's name or its short form.
_DAY_WORD = r"(?:mon|tue|tues|wed|wednes|thu|thur|thurs|fri|sat|satur|sun)(?:day)?s?\.?"
#: Days the words are ABOUT, never when to run them (u10, the phone walk: a
#: new person's first task, "change the opening hours on the bakery site
#: to Monday to Saturday", was held as "“Monday” is not a time I can
#: read"): a range of days ("Monday to Saturday", "Mon-Fri", "Monday
#: through Friday"), a day the thing is open or closed on ("says open
#: Monday", "closed on Sunday"), and anything in double quotes.
_DAY_RANGE = r"%s(?:\s*(?:to|through|thru|till|until|-|\u2013|\u2014)\s*%s)?" % (
    _DAY_WORD,
    _DAY_WORD,
)
_DAY_CONTENT_RE = re.compile(
    r"(?i)\b(?:open|opens|opened|closed|closes|shut)\s+(?:on\s+)?%s(?!\w)"
    # A range said as when ("from Monday to Friday run the tests") stays a
    # time to read: it is asked about as before, never a guess.
    r"|(?<!from )(?<!every )(?<!each )(?<!on )(?<!between )"
    r"\b%s\s*(?:to|through|thru|till|until|-|\u2013|\u2014)\s*%s(?!\w)"
    r"|\"[^\"]*\"|\u201c[^\u201d]*\u201d" % (_DAY_RANGE, _DAY_WORD, _DAY_WORD)
)


#: A weekday on its own, for :func:`_aside_days`' second pass.
_LONE_DAY_RE = re.compile(r"(?i)\b%s(?!\w)" % _DAY_WORD)
#: The word before a weekday that puts it where a time goes ("every Monday",
#: "on Monday", "by Friday", "next Tuesday", "from Monday").
_DAY_AS_WHEN_BEFORE_RE = re.compile(
    r"(?i)(?:\b(?:every|each|on|by|next|this|coming|until|till|before|after|"
    r"from|between)|\bremind\s+(?:me|us)"
    # a clock just before it: "at 3pm friday", "9:15am friday", "noon friday"
    r"|\b\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\.?|h)?|\bnoon|\bmidnight)\s+$"
)
#: What follows a weekday said as when: a clock or a part of the day
#: ("Monday at 9", "Friday 3pm", "Monday morning").
_DAY_AS_WHEN_AFTER_RE = re.compile(
    r"(?i)^\s*,?\s*(?:(?:at|around|about|by|from)\s+(?:\d|noon|midnight|half|"
    r"quarter|a\s+quarter|ten|twenty|five)|\d{1,2}(?:[:.]\d{2})?\s*(?:[ap]\.?m\b|h\b)|"
    r"morning|afternoon|evening|night|noon|midnight|lunchtime)"
)
#: Words before a sentence's first weekday that still leave it leading.
_LEADING_RE = re.compile(r"(?i)^\s*(?:(?:please|ok|okay|so|and|then|hey)\W*\s*)*$")
#: Between two weekdays of one list or range ("Monday and Thursday", "Mon,
#: Wed", "Monday to Friday"): the second reads as the first did.
_DAY_JOIN_RE = re.compile(
    r"(?i)^\s*(?:,|and|or|&|/|to|through|thru|till|until|-|\u2013|\u2014)"
    r"\s*(?:and\s+)?$"
)


def _aside_days(t: str) -> Tuple[str, List[str]]:
    """``t`` with the days its words are ABOUT set aside as marks no time
    reader knows, and the phrases, in order: every :data:`_DAY_CONTENT_RE`
    phrase, then each weekday that does not sit where a time goes — after
    "every / on / by / next …" (:data:`_DAY_AS_WHEN_BEFORE_RE`), leading
    the sentence, or with a clock after it (:data:`_DAY_AS_WHEN_AFTER_RE`).
    A day listed after another ("and Thursday") reads as that one did.
    When unsure, a day is content: the task runs now, whole, rather than
    be scheduled with its words cut off (the lead, u10: "never wrong")."""
    kept: List[str] = []

    def mark(m: "re.Match") -> str:
        kept.append(m.group(0))
        return "\ue010%d\ue011" % (len(kept) - 1)

    t = _DAY_CONTENT_RE.sub(mark, t)
    out: List[str] = []
    at = 0
    last_end, last_when = -1, False
    for m in _LONE_DAY_RE.finditer(t):
        before, after = t[: m.start()], t[m.end() :]
        if last_end >= 0 and _DAY_JOIN_RE.match(t[last_end : m.start()]):
            when = last_when
        else:
            when = bool(
                _DAY_AS_WHEN_BEFORE_RE.search(before)
                or _LEADING_RE.match(before)
                or _DAY_AS_WHEN_AFTER_RE.match(after)
            )
        out.append(t[at : m.start()])
        out.append(m.group(0) if when else mark(m))
        at = m.end()
        last_end, last_when = m.end(), when
    out.append(t[at:])
    return "".join(out), kept


def _put_back(got: Any, kept: List[str]) -> Any:
    """:func:`_aside_days`'s phrases back in every string of ``got``."""
    if isinstance(got, str):
        return re.sub(r"\ue010(\d+)\ue011", lambda m: kept[int(m.group(1))], got)
    if isinstance(got, dict):
        return {k: _put_back(v, kept) for k, v in got.items()}
    if isinstance(got, list):
        return [_put_back(v, kept) for v in got]
    return got


def kind_of(
    text: str,
    rows: List[dict],
    *,
    strong=None,
    projects: Iterable[str] = (),
    explicit: bool = False,
    now: Optional[float] = None,
) -> Optional[dict]:
    """:func:`_kind_of` with the days the words are about set aside
    (:data:`_DAY_CONTENT_RE`): read as what is asked, never as when."""
    t, kept = _aside_days(" ".join(str(text or "").split()))
    got = _kind_of(
        t, rows, strong=strong, projects=projects, explicit=explicit, now=now
    )
    return _put_back(got, kept) if kept else got


def _kind_of(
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
    timed = _timed_order(t, rows, now) if not explicit else None
    if timed is not None:
        return timed
    cmd = command(t, rows)
    if cmd is not None:
        return dict(cmd, kind="command")
    if not explicit and _DIFF_RE.search(t) and len(t.split()) <= 12:
        row, _how = named(t, rows)
        if row is not None and (not agent_work(t) or _SHOW_ME_RE.match(t)):
            return {"kind": "status", "title": _title(row), "tab": "diff"}
    if not explicit and asks_help(t, rows, projects):
        return {"kind": "help"}
    if not explicit:
        row = asks_status(t, rows, strong or (lambda _t: None))
        if row is not None:
            return {"kind": "status", "title": _title(row)}
    todo = _TODO_RE.match(t)
    if todo and not explicit:
        # "todo: buy milk", "to do: renew passport": the person's own list.
        rest = todo.group("rest").strip()
        cue = idea(rest)
        if cue is not None:
            return {"kind": "idea", "cue": cue}  # "todo: someday try …"
        got = own_time(rest, now, loose=True)
        if got and not got.get("unclear"):
            said = got["prompt"] or rest
            return {
                "kind": "remind",
                "text": said[:1].upper() + said[1:],
                "due": got.get("due") or "",
                "when": got["when"],
            }
        return {
            "kind": "remind",
            "text": rest[:1].upper() + rest[1:],
            "due": "",
            "when": "",
        }
    if _OWN_ERRAND_RE.match(t) and idea(t) is not None:
        # "note to self: try a smaller tokenizer someday": for later, an idea.
        return {"kind": "idea", "cue": idea(t)}
    m = _NOTE_TO_SELF_RE.match(t)
    if m and _WEIGHS_UP_RE.match(t[m.end() :]) and own_time(t, now) is None:
        # "note to self: look at a cheaper carrier api": a thought about the
        # work, for later (an errand, "note to self: buy more runners", and
        # anything with a time stay reminders).
        return {"kind": "idea", "cue": "note to self"}
    what = None if _NO_REMIND_RE.match(t) else remind(t)
    if what is not None:
        got = own_time(what, now, loose=True) or own_time(t, now)
        if got is None and time_left(what):
            got = {"unclear": time_left(what)}
        if got and got.get("unclear"):
            return {
                "kind": "remind",
                "text": what or t,
                "due": "",
                "when": "",
                "unclear": got["unclear"],
                **({"repeats": True} if got.get("repeats") else {}),
            }
        if got:
            said = re.sub(
                r"^(?:remind\s+me\s+)?(?:to|that|about)\s+",
                "",
                got["prompt"] or what or t,
                flags=re.I,
            )
            return {
                "kind": "remind",
                "text": said[:1].upper() + said[1:] if said else t,
                "due": got["due"] or "",
                "when": got["when"],
            }
        return {"kind": "remind", "text": what or t, "due": "", "when": ""}
    addressed = explicit or _addressed(t, rows)
    if not addressed and chore(t, rows):
        got = own_time(t, now)
        if got and not got.get("unclear"):
            return {
                "kind": "remind",
                "text": got["prompt"] or t,
                "due": got.get("due") or "",
                "when": got["when"],
            }
        return {"kind": "remind", "text": t, "due": "", "when": ""}
    cue = idea(t)
    if cue is not None:
        return {"kind": "idea", "cue": cue}
    t = _plain_times(t, now)
    last = _IN_LAST_RE.match(t)
    if (
        last
        and not addressed
        and not is_question(t)
        and not _TAKES_RE.search(last.group("do"))
    ):
        got = when(_wait_first(t), now)
        if got and got.get("due"):
            if not agent_work(got.get("prompt") or ""):
                # "call the bank in 20 min"
                return {
                    "kind": "remind",
                    "text": got["prompt"],
                    "due": got["due"],
                    "when": got["when"],
                }
            return dict(got, kind="schedule")  # "run the tests in an hour"
    got = _before_day(t, now) or when(t, now)
    if got is None and explicit:
        pass  # "tell search-index to run at 2am": words for that session
    elif got is None and _CLOCK_FIRST_RE.match(t):
        got = bare_clock(t, now, loose=True)  # "at 3pm run the tests on acme-api"
    elif got is None and not _PAST_RE.search(t) and not is_question(t):
        got = bare_clock(t, now)  # "run the tests at 3pm", "call the bank at 3pm"
    hour = _dt.datetime.fromtimestamp(now if now is not None else time.time()).hour
    if (
        got is not None
        and not got.get("unclear")
        and re.search(r"\btonight\b", t, re.I)
        and not re.search(r"\d", t)
        and hour >= 21
    ):
        got = {"unclear": "tonight"}  # past nine: say it, don't guess
    if got is not None and not got.get("unclear"):
        why = _WHY_TAIL_RE.search(t)
        if why and when(t[: why.start()], now) is None:
            # The time is in the reason, not in what is asked.
            got = {"unclear": got["when"]}
    if got is not None and got.get("due") and not _FACT_RE.search(t):
        left = _clock_kept(t, got)
        if left:
            got = {"unclear": left}  # another clock than the one said
    if got is not None and not got.get("unclear"):
        left = time_left(got.get("prompt") or "")
        if left:
            got = {"unclear": left}  # read only half of it
    if got is None and not is_question(t):
        left = time_left(t)
        if left and not explicit:
            got = {"unclear": left}
    if got is not None and addressed and not agent_work(got.get("prompt") or t):
        return None  # "tell release-notes the date changed to monday": news
    if (
        got is not None
        and not got.get("unclear")
        and (not agent_work(got.get("prompt") or t) or _OWN_ERRAND_RE.match(t))
    ):
        # A time with nothing an agent does: the person's own list.
        return {
            "kind": "remind",
            "text": got.get("prompt") or t,
            "due": got.get("due") or "",
            "when": got["when"],
        }
    if got is not None and "once" not in got.get("schedule", {"once": 1}):
        cue = _EVERY_RE.search(t)
        if cue and _BUILDS_RE.match(t[: cue.start()]):
            got = None  # "write a script that backs up the db every night"
    if got is not None:
        if got.get("unclear"):
            return {"kind": "schedule", "unclear": got["unclear"]}
        return dict(got, kind="schedule")
    return None
