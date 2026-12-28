"""Dispatch's placer: where a piece of text goes, the session it belongs to.

``POST /api/router/route {text}`` (routes/router.py) answers with
:func:`route`'s pick; ``POST /api/router/send`` types the prompt into that
session through ``/send`` (or starts a new session) and keeps a line of
history here (the top box's Recently sent). docs/web-api.md and
docs/web-ui.md "Sending to a session".

:func:`route` → ``{"target": <title> | None, "new": bool, "confidence":
"high" | "low", "reason", "choices": [≤ 3 titles], "how": "name" | "model" |
"words" | "none", "text"}`` — ``text`` is what gets sent (the addressing
words taken off). Three steps, the first that answers wins:

1. **A name** (instant, no model): ``@login-fix run the tests``, ``tell
   sitecheck to …``, ``ask docs: …``, ``for the voice session: …``,
   ``sitecheck: …``. The name is matched with the voice router's own matcher
   (:func:`backend.web.core.voice_router.find_sessions`): the same names a
   person can SAY reach the same sessions when TYPED. One match is high
   confidence; several are low, and listed.
2. **A small model** picks among the live sessions from each one's title,
   repo or folder, branch, task headline and the tail of its last reply. It
   runs through the one-shot path every MindFlock helper uses
   (``commit_message.pick_argv`` + ``_run``: the provider owns the CLI
   flags), on the CLI's cheapest model, with a timeout. It answers strict
   JSON; anything else falls through.
3. **Word overlap**, deterministic: the prompt's content words
   (``repo_guess.words``) against each session's title, repo, branch and
   headline, rarer words worth more. Shared words alone never pick a
   session that waits on you or is mid-turn (:func:`busy_words`): the text
   reads as new work (``new: true``, ``busy`` says why) and that session is
   the ``target`` offered as a choice, never the default.

``new: true`` means the prompt reads like new work no session is on — the
top box then starts a new session for it. Everything above but the model call is pure; tests pass
their own ``ask``.

The history store (``<config dir>/router.json``, ``$MINDFLOCK_ROUTER_FILE``
in tests) keeps the last :data:`HISTORY_MAX` sends and the "Always ask
before sending" switch, so Recently sent survives a reload.

**Dispatch** (SPEC §8.3, ``routes/dispatch.py``): :func:`split` turns a
stream of thoughts into placed pieces with ONE model call (names still win
per piece; a deterministic sentence split, the cues and the word overlap
when the model is off or fails), and the same store keeps the last
:data:`BATCHES_MAX` dispatched messages (``batches``) and Dispatch's
settings (``dispatch``). Every change to a piece goes through
:func:`change_piece` under the store's lock, so a piece is claimed for
sending (or taking back) by one caller only. :func:`undo_words` says what
Undo can honestly do: a prompt typed into an agent cannot be taken back.
docs/web-api.md "Dispatch".
"""

from __future__ import annotations

import difflib
import json
import math
import os
import re
import threading
import time
import uuid
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json
from backend.web.core import repo_guess as _repo_guess
from backend.web.core import voice_router as _voice_router

#: Seconds the model gets before the word overlap answers instead.
MODEL_TIMEOUT_S = 15.0
#: Choices shown when the pick is not sure.
CHOICES_MAX = 3
#: Sessions described to the model (the most recently active first).
MODEL_SESSIONS_MAX = 30
#: Characters of a session's last reply the model sees.
REPLY_TAIL_CHARS = 160
#: Longest prompt routed or sent.
TEXT_MAX = 20000
#: Least word-overlap score that points at a session (one rare word).
MIN_SCORE = 0.9
#: History lines kept.
HISTORY_MAX = 200

#: ``ask(prompt) -> raw text``: the model call, or a test's stand-in.
Ask = Callable[[str], str]


# --------------------------------------------------------------------------- #
# Sessions
# --------------------------------------------------------------------------- #
def candidates(rows: Iterable) -> List[dict]:
    """The rows a prompt may go to: this device's titled sessions, not
    pending, not hidden by a feature (a Verify checklist), not a quiet
    agent check — the ones a person types to."""
    out = []
    for r in _voice_router._listed(rows):
        title = str(r.get("title") or "")
        if r.get("device") or "::" in title or r.get("pending") or r.get("quiet"):
            continue
        out.append(r)
    return out


def _folder(row: dict) -> str:
    path = str(row.get("path") or row.get("folder") or "").rstrip("/\\")
    return re.split(r"[\\/]", path)[-1] if path else ""


def _repo(row: dict) -> str:
    return str(row.get("repo") or "") or _folder(row)


def _headline(row: dict) -> str:
    return str(row.get("task_headline") or row.get("purpose") or row.get("task") or "")


def _reply_tail(row: dict) -> str:
    text = " ".join(str(row.get("last_turn") or row.get("last_say") or "").split())
    return text[-REPLY_TAIL_CHARS:]


def _name(row: dict) -> str:
    return str(row.get("title") or "")


# --------------------------------------------------------------------------- #
# Step 1: a name
# --------------------------------------------------------------------------- #
_AT_RE = re.compile(r"^@(?P<name>[^\s:,]+)[\s:,]+(?P<body>\S.*)$", re.S)
_TELL_RE = re.compile(r"^(?:please\s+)?(?:tell|ask)\s+(?P<rest>.+)$", re.S | re.I)
_FOR_RE = re.compile(
    r"^(?:for|to)\s+(?P<name>[^:\n]{1,60}?)\s*[:\u2014]\s*(?P<body>\S.*)$", re.S | re.I
)
_COLON_RE = re.compile(
    r"^(?P<name>[A-Za-z0-9][\w .\-]{0,40}?)\s*:\s+(?P<body>\S.*)$", re.S
)
#: Where a ``tell <name> …`` name may end: before "to", or a colon / comma.
_TELL_SPLIT_RE = re.compile(r"\s+to\s+|\s*[:,]\s+")
#: Most words a name may have.
_NAME_WORDS = 6


def _body(text: str) -> str:
    """The prompt as sent: trimmed, its first letter capitalised when the
    addressing words took the sentence's start ("tell x to fix it" → "Fix
    it")."""
    t = text.strip()
    return t[:1].upper() + t[1:] if t else t


def _match(
    name: str, rows: List[dict], strict: bool
) -> Tuple[Optional[dict], List[dict]]:
    if not name.strip() or len(name.split()) > _NAME_WORDS:
        return None, []
    hit, cands = _voice_router.find_sessions(
        name, rows, mode="strict" if strict else ""
    )
    # The voice matcher takes the closest name, for a misheard word. Typed
    # words must all be in the name: "@login-page" went to
    # make-small-web-page-keeps-to-do for its one "page" (judge 7 newcomer 1).
    if hit is not None and not _names_it(name, hit):
        hit = None
    return hit, [r for r in cands or [] if _names_it(name, r)]


#: Words around a typed name that are no part of it ("the docs session").
_AROUND_NAME = frozenset("the my our this that session agent one".split())


def _names_it(name: str, row: dict) -> bool:
    """Whether every word of the typed ``name`` is in ``row``'s name, or
    starts one of its words ("flaky" and "ci flaky" name flaky-ci), or it is
    the name written as one word ("flakyci")."""
    said = _voice_router._toks(name)
    said = [w for w in said if w not in _AROUND_NAME] or said
    joined = "".join(said)
    for title in (_name(row), str(row.get("title") or "")):
        words = _voice_router._toks(title)
        if not words:
            continue
        if "".join(words).startswith(joined):
            return True
        if all(any(w.startswith(s) for w in words) for s in said):
            return True
    return False


#: Two or more leading "@name"s ("@a @b text", "@a, @b: text", "@a and @b
#: text"): one message for several sessions.
_AT_MANY_RE = re.compile(
    r"^(?P<names>@[^\s:,]+(?:(?:\s*,\s*|\s+and\s+|\s+)@[^\s:,]+)+)[\s:,]+(?P<body>\S.*)$",
    re.S | re.I,
)


def addressed_many(text: str, rows: Iterable) -> Optional[dict]:
    """Several sessions ``text`` names with "@" → ``{"rows", "missing",
    "body"}``, or None when it names fewer than two. ``rows``: the sessions
    found, in the order named, each once. ``missing``: the names that are no
    session (or more than one). "@a @b text" used to go to a only, with
    "@b" left inside the text."""
    t = str(text or "").strip()
    listed = candidates(rows)
    m = _AT_MANY_RE.match(t)
    if not m or not listed:
        return None
    found: List[dict] = []
    missing: List[str] = []
    for name in re.findall(r"@([^\s:,]+)", m.group("names")):
        hit, _cands = _match(name, listed, False)
        if hit is None:
            missing.append(name)
        elif all(_name(hit) != _name(r) for r in found):
            found.append(hit)
    return {"rows": found, "missing": missing, "body": _body(m.group("body"))}


def addressed(text: str, rows: Iterable) -> Optional[dict]:
    """The session ``text`` names itself → ``{"row" | None, "cands",
    "body", "name"}``, or None when it names none. ``row`` set: one session
    matched; else ``cands`` lists the tied ones. ``body`` is the prompt
    without the addressing words."""
    t = str(text or "").strip()
    listed = candidates(rows)
    if not t or not listed:
        return None
    tries: List[Tuple[str, str, bool]] = []
    m = _AT_RE.match(t)
    if m:
        tries.append((m.group("name"), m.group("body"), False))
    m = _TELL_RE.match(t)
    if m:
        rest = m.group("rest")
        for sm in _TELL_SPLIT_RE.finditer(rest):
            tries.append((rest[: sm.start()], rest[sm.end() :], False))
    m = _FOR_RE.match(t)
    if m:
        tries.append(
            (
                re.sub(r"\s+session$", "", m.group("name").strip(), flags=re.I),
                m.group("body"),
                False,
            )
        )
    m = _COLON_RE.match(t)
    if m:
        tries.append((m.group("name"), m.group("body"), True))
    tied: Optional[dict] = None
    for name, body, strict in tries:
        if not body.strip():
            continue
        hit, cands = _match(name, listed, strict)
        if hit is not None:
            return {"row": hit, "cands": [], "body": _body(body), "name": name.strip()}
        if cands and tied is None:
            tied = {
                "row": None,
                "cands": cands,
                "body": _body(body),
                "name": name.strip(),
            }
    return tied


# --------------------------------------------------------------------------- #
# Step 2: a small model
# --------------------------------------------------------------------------- #
def describe(row: dict) -> dict:
    """What the model is told about one session."""
    out = {"title": _name(row)}
    for key, val in (
        ("repo", _repo(row)),
        ("branch", str(row.get("branch") or "")),
        ("task", _headline(row)),
        ("last_reply", _reply_tail(row)),
    ):
        if val:
            out[key] = val
    return out


def _recent_first(rows: List[dict]) -> List[dict]:
    def at(r: dict) -> float:
        try:
            return float(r.get("activity_since") or r.get("created_at") or 0)
        except (TypeError, ValueError):
            return 0.0

    return sorted(rows, key=at, reverse=True)


def build_prompt(text: str, rows: List[dict]) -> str:
    """The question put to the model: the sessions as JSON lines, then the
    prompt, then the answer's exact shape."""
    lines = [json.dumps(describe(r), ensure_ascii=False) for r in rows]
    return (
        "You route a person's message to one of their running coding-agent "
        "sessions. Each session, one JSON object per line:\n"
        + "\n".join(lines)
        + "\n\nThe message:\n<<<\n"
        + text[:4000]
        + "\n>>>\n\n"
        "Pick the session this message is meant for. If it is clearly a new "
        "piece of work none of them is doing, answer new. Answer with ONLY "
        'this JSON, nothing else: {"pick": "<exact title>" or "new", '
        '"confidence": "high" or "low", "why": "<at most 12 words>", '
        '"others": ["<title>", ...]} — "high" only when the message plainly '
        'belongs there; "others" lists up to 2 other likely titles.'
    )


def parse_answer(raw: str, rows: List[dict]) -> Optional[dict]:
    """The model's reply → ``{"target", "new", "confidence", "why",
    "others"}``, or None when it is not the asked-for JSON or names no
    session. A title must be one of ``rows``' (case aside)."""
    s = str(raw or "")
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(s[start : end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    by_title = {_name(r).lower(): _name(r) for r in rows}
    pick = str(data.get("pick") or "").strip()
    conf = "high" if str(data.get("confidence") or "").lower() == "high" else "low"
    why = " ".join(str(data.get("why") or "").split())[:160]
    others = []
    for o in data.get("others") or []:
        t = by_title.get(str(o or "").strip().lower())
        if t and t not in others:
            others.append(t)
    if pick.lower() == "new":
        return {
            "target": None,
            "new": True,
            "confidence": conf,
            "why": why,
            "others": others,
        }
    target = by_title.get(pick.lower())
    if not target:
        return None
    return {
        "target": target,
        "new": False,
        "confidence": conf,
        "why": why,
        "others": [o for o in others if o != target],
    }


def _guarded() -> bool:
    """Under pytest the real CLI is never run (``home_guard.active``)."""
    try:
        from backend.config import home_guard

        return home_guard.active()
    except Exception:  # noqa: BLE001
        return False


def _program() -> Tuple[str, str]:
    try:
        from backend.web import server as srv

        return srv.ENGINE.default_program() or "", "claude"
    except Exception:  # noqa: BLE001
        return "", "claude"


def _argv(prompt: str) -> List[str]:
    """The one-shot argv on the CLI's cheapest model (the last rung of its
    ``model_ladder``), as ``session_purpose`` asks: the provider's own flags."""
    from backend import providers
    from backend.web.core import commit_message as _cm

    default, fallback = _program()
    argv = _cm.pick_argv(prompt, default, fallback, purpose="a session to send to")
    for name in (default, fallback):
        provider = providers.resolve(name)
        own = provider.oneshot_argv(prompt)
        if own is None or own[0] != argv[0]:
            continue
        ladder = tuple(provider.model_ladder() or ())
        if ladder:
            argv = list(argv) + list(provider.model_launch_args(ladder[-1]) or ())
        break
    return argv


def ask_model(prompt: str) -> str:
    """Ask the flock's default CLI ``prompt`` headlessly → its stdout.
    Raises on any failure (none installed, a timeout, an exit code)."""
    from backend.web.core import commit_message as _cm

    if _guarded():
        raise RuntimeError("the real model is not run under tests")
    argv = _argv(prompt)
    return _cm._ANSI_RE.sub("", _cm._run(argv, _cm.neutral_cwd(), MODEL_TIMEOUT_S))


def words_only(prompt: str) -> str:
    """The ``ask`` for a lookup made while the person types: never an agent
    CLI (each one is a whole process, for up to :data:`MODEL_TIMEOUT_S`, at
    every pause); names and shared words decide at once."""
    raise RuntimeError("asked while typing: the words decide")


# --------------------------------------------------------------------------- #
# Step 3: word overlap
# --------------------------------------------------------------------------- #
def _row_words(row: dict) -> set:
    parts = [
        " ".join(_voice_router._toks(_name(row))),
        _repo(row),
        str(row.get("branch") or "")
        .replace("/", " ")
        .replace("-", " ")
        .replace("_", " "),
        _headline(row),
        str(row.get("purpose") or ""),
    ]
    return set(_repo_guess.words(" ".join(parts)))


def overlap(text: str, rows: List[dict]) -> List[Tuple[float, dict]]:
    """``[(score, row)]`` best first: the prompt's content words found in each
    session's title, repo, branch and headline, each worth its rarity across
    the sessions: ``log2((n + 1) / df)`` — 1 with one session, about 2.3 for
    a word only one of four has, about 0.3 for one all four share. Stable
    for equal scores."""
    said = set(_repo_guess.words(text))
    docs = [_row_words(r) for r in rows]
    n = len(rows)
    scored = []
    for i, (r, d) in enumerate(zip(rows, docs)):
        s = 0.0
        for w in said & d:
            df = sum(1 for x in docs if w in x)
            s += math.log((n + 1) / df, 2) if df else 0.0
        scored.append((round(s, 4), i, r))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(s, r) for s, _, r in scored]


#: Words almost every task says ("write", "api", "tests"): they never tie a
#: task to a running session on their own. Two of them in common ("write,
#: api") is no match at all, and a new session starts in the project named or
#: the one you are in (daily judge D4). The words of a task are stemmed
#: (repo_guess.words), so are these.
COMMON_WORDS = frozenset(_repo_guess._stem(w) for w in """
    write rewrite create run rerun check review improve implement support
    handle show build make add remove clean tidy bump api apis test tests
    bug bugs code doc docs readme small quick simple better proper today
    tonight tomorrow daily weekly monthly
    """.split())


def _telling(text: str, row: dict) -> List[str]:
    """The words ``text`` shares with ``row``'s task that are not
    :data:`COMMON_WORDS`: the ones that can say which session it is."""
    return [w for w in _shared(text, row) if w not in COMMON_WORDS]


#: Activities of a session that is waiting on the person (a question, a
#: permission, a dialog on its screen).
WAITING_ACTIVITIES = frozenset({"asking", "clarify", "dialog"})


def busy_words(row: dict) -> str:
    """Why shared words alone may not hand ``row`` new work (judge 5 daily
    2), or "": it is waiting on you (a question, a permission, a dialog) or
    in the middle of a turn. New work that only shares words with such a
    session starts a new one, and the session is offered as a choice. Its
    name, an @name or a pick by hand still sends to it."""
    if not isinstance(row, dict):
        return ""
    act = str(row.get("activity") or "")
    if row.get("asking") or row.get("dialog") or act in WAITING_ACTIVITIES:
        return "waiting on you"
    if act == "working":
        return "in the middle of a turn"
    return ""


def _as_written(text: str, stems: List[str]) -> List[str]:
    """The words of ``text`` as typed whose stems are ``stems`` ("invoices",
    not "invoic"), in the text's order."""
    want, out = set(stems), []
    for raw in _repo_guess._WORD_RE.findall(str(text or "")):
        w = raw.lower()
        if _repo_guess._stem(w) in want and w not in out:
            out.append(w)
    return out


#: What :func:`_busy_reason` says comes of it; a row that offers the busy
#: session itself leaves it out (routes/work.py).
SO_NEW = ", so this starts a new session"


def _busy_reason(text: str, row: dict, busy: str) -> str:
    shared = ", ".join(_as_written(text, _shared(text, row))[:3])
    return "%s is %s%s%s." % (
        _name(row),
        busy,
        SO_NEW,
        " (shares: %s)" % shared if shared else "",
    )


def _by_words(text: str, rows: List[dict]) -> dict:
    ranked = overlap(text, rows)
    # A word most sessions share (their common repo's name) names none, and
    # neither do words every task says: a session must share a telling word.
    hits = [(s, r) for s, r in ranked if s >= MIN_SCORE and _telling(text, r)]
    if not hits:
        return {
            "target": None,
            "new": True,
            "confidence": "low",
            "reason": "No session is on this. Start a new one?",
            "choices": [_name(r) for r in _recent_first(rows)[:CHOICES_MAX]],
        }
    top, row = hits[0]
    second = hits[1][0] if len(hits) > 1 else 0.0
    # One rare word in common ("tests" in "run the tests" against "Write
    # tests for the delete button") is a weak match, never a sure one: a sure
    # pick shares at least WORDS_SURE content words with the session's task,
    # so a plain task defaults to a new session and the match is offered
    # second.
    # Common words (write, api) never count towards a sure pick.
    sure = top >= 2.0 and top >= 2 * second and len(_telling(text, row)) >= WORDS_SURE
    busy = busy_words(row)
    if busy:
        # Shared words alone never put new work into a session that waits on
        # you or is mid-turn: a new session, the match offered as a choice.
        return {
            "target": _name(row),
            "new": True,
            "confidence": "low",
            "busy": busy,
            "reason": _busy_reason(text, row, busy),
            "choices": [_name(r) for _, r in hits[:CHOICES_MAX]],
        }
    return {
        "target": _name(row),
        "new": False,
        "confidence": "high" if sure else "low",
        "reason": "Shares words with its task: " + ", ".join(_shared(text, row)[:3]),
        "choices": [_name(r) for _, r in hits[:CHOICES_MAX]],
    }


def _shared(text: str, row: dict) -> List[str]:
    d = _row_words(row)
    out = []
    for w in _repo_guess.words(text):
        if w in d and w not in out:
            out.append(w)
    return out


# --------------------------------------------------------------------------- #
# route
# --------------------------------------------------------------------------- #
def _fill(choices: List[str], rows: List[dict], text: str) -> List[str]:
    """``choices`` topped up to :data:`CHOICES_MAX` with the best word-overlap
    rows, then the most recently active."""
    out = [c for i, c in enumerate(choices) if c and c not in choices[:i]]
    pool = [r for s, r in overlap(text, rows) if s >= MIN_SCORE] + _recent_first(rows)
    for r in pool:
        if len(out) >= CHOICES_MAX:
            break
        if _name(r) not in out:
            out.append(_name(r))
    return out[:CHOICES_MAX]


def waits_note(row: dict, now: Optional[float] = None, reset_at=None) -> Optional[dict]:
    """``{"title", "until", "line"}`` when ``row``'s session is stopped at its
    usage limit (SPEC §8.5: the work box's "waits until 3:40 pm"), else None.
    ``until`` is the queue's own hold (``queue.limited_until``), else when
    the session's OWN account (its pool account, ``profile_effective``) has
    room again (``usage_api.limit_reset_at``: file reads only); None when
    neither is known. ``reset_at(agent, profile_id, now)`` is for tests."""
    if not isinstance(row, dict) or str(row.get("activity") or "") != "limit":
        return None
    now = time.time() if now is None else now
    title = _name(row)
    q = row.get("queue") if isinstance(row.get("queue"), dict) else {}
    try:
        until = float(q.get("limited_until") or 0.0)
    except (TypeError, ValueError):
        until = 0.0
    if until <= now:
        try:
            if reset_at is None:
                from backend.web.core import usage_api

                reset_at = usage_api.limit_reset_at
            until = float(
                reset_at(
                    str(row.get("provider") or ""),
                    str(row.get("profile_effective") or ""),
                    now,
                )
                or 0.0
            )
        except Exception:  # noqa: BLE001 — an unknown reset is said plainly
            until = 0.0
    if until > now:
        from backend.web.core import usage_api

        return {
            "title": title,
            "until": until,
            "line": "%s waits until %s, when its account's limit resets."
            % (title, usage_api.clock(until)),
        }
    return {
        "title": title,
        "until": None,
        "line": "%s is at its usage limit and waits for it to reset." % title,
    }


def route(text: str, sessions: Iterable, ask: Optional[Ask] = None) -> dict:
    """Where ``text`` should go (module docstring). ``sessions``: ``GET
    /api/instances`` rows. ``ask``: the model call (default
    :func:`ask_model`); one that raises leaves the pick to the words.
    A target stopped at its usage limit adds ``waits``: one
    :func:`waits_note` per such target."""
    sessions = list(sessions or [])
    out = _route(text, sessions, ask)
    names = list(out.get("targets") or []) or (
        [out["target"]] if out.get("target") else []
    )
    if names:
        by_title = {_name(r): r for r in sessions if isinstance(r, dict)}
        notes = [waits_note(by_title.get(n) or {}) for n in names]
        notes = [n for n in notes if n]
        if notes:
            out["waits"] = notes
    return out


def _route(text: str, sessions: List, ask: Optional[Ask] = None) -> dict:
    text = str(text or "").strip()[:TEXT_MAX]
    rows = candidates(sessions)
    base = {"text": text, "how": "none"}
    if not text:
        return dict(
            base,
            target=None,
            new=False,
            confidence="low",
            reason="Nothing to send.",
            choices=[],
        )
    if not rows:
        return dict(
            base,
            target=None,
            new=True,
            confidence="low",
            reason="No sessions are open.",
            choices=[],
        )
    many = addressed_many(text, rows)
    if many is not None:
        names = [_name(r) for r in many["rows"]]
        if many["missing"]:
            # Never a silent send to some of them: say which name is wrong.
            return {
                "text": many["body"],
                "how": "name",
                "target": None,
                "targets": [],
                "new": False,
                "confidence": "low",
                "reason": "No session is called %s. Nothing was sent."
                % " or ".join("“%s”" % n for n in many["missing"]),
                "choices": names[:CHOICES_MAX],
            }
        if len(names) > 1:
            return {
                "text": many["body"],
                "how": "name",
                "target": names[0],
                "targets": names,
                "new": False,
                "confidence": "high",
                "reason": "You named them.",
                "choices": names[:CHOICES_MAX],
            }
        text = "@%s %s" % (names[0], many["body"])  # one session named twice
    got = addressed(text, rows)
    if got is not None:
        if got["row"] is not None:
            return {
                "text": got["body"],
                "how": "name",
                "target": _name(got["row"]),
                "new": False,
                "confidence": "high",
                "reason": "You named it.",
                "choices": _fill([_name(got["row"])], rows, got["body"]),
            }
        names = [_name(r) for r in got["cands"]]
        return {
            "text": got["body"],
            "how": "name",
            "target": names[0],
            "new": False,
            "confidence": "low",
            "reason": "More than one session is called “%s”." % got["name"],
            "choices": _fill(names[:CHOICES_MAX], rows, got["body"]),
        }
    at = _AT_RE.match(text)
    if at:
        # "@name" that is no session: nothing goes anywhere until the person
        # picks (SPEC §8.4.1); the names spelled like it are offered.
        return {
            "text": _body(at.group("body")),
            "how": "none",
            "target": None,
            "new": False,
            "confidence": "low",
            "reason": unknown_name_words(at.group("name")),
            "choices": closest_names(at.group("name"), rows, CHOICES_MAX),
        }
    shown = _recent_first(rows)[:MODEL_SESSIONS_MAX]
    picked = None
    try:
        raw = (ask or ask_model)(build_prompt(text, shown))
        picked = parse_answer(raw, shown)
    except Exception:  # noqa: BLE001 — no model, a timeout: the words decide
        picked = None
    if picked is not None:
        if picked["new"]:
            return dict(
                base,
                how="model",
                target=None,
                new=True,
                confidence="low",
                reason=picked["why"] or "Looks like new work.",
                choices=_fill(picked["others"], rows, text),
            )
        return dict(
            base,
            how="model",
            target=picked["target"],
            new=False,
            confidence=picked["confidence"],
            reason=picked["why"] or "Best fit for its task.",
            choices=_fill([picked["target"]] + picked["others"], rows, text),
        )
    out = _by_words(text, rows)
    out.update(base, how="words")
    return out


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #
_FileName = "router.json"
_LOCK = threading.Lock()


def store_path() -> str:
    env = os.environ.get("MINDFLOCK_ROUTER_FILE")
    if env:
        return guard(env, "router history")
    return os.path.join(GetConfigDir(), _FileName)


def _load() -> dict:
    """The store as read: the send history and its switch, with Dispatch's
    ``batches`` and ``dispatch`` settings carried through untouched, so a
    history write never drops them."""
    data = read_json(store_path(), {}, expect=dict)
    items = [
        i for i in (data.get("items") or []) if isinstance(i, dict) and i.get("id")
    ]
    out = {"items": items, "ask_first": data.get("ask_first") is True}
    for key in ("batches", "dispatch", "stops", "requests"):
        if key in data:
            out[key] = data[key]
    return out


def _save(data: dict) -> None:
    atomic_write_json(store_path(), data, prefix=".router.")


def state() -> dict:
    """``{"items": [oldest … newest], "ask_first"}``."""
    with _LOCK:
        data = _load()
        return {"items": data["items"], "ask_first": data["ask_first"]}


def set_ask_first(on: bool) -> dict:
    with _LOCK:
        data = _load()
        data["ask_first"] = bool(on)
        _save(data)
        return {"items": data["items"], "ask_first": data["ask_first"]}


#: Fields a history line keeps.
_ENTRY_KEYS = (
    "text",
    "target",
    "new",
    "how",
    "reason",
    "confidence",
    "status",
    "error",
    "corrects",
    "wrong",
    "repo",
)


def record(entry: dict, now: Optional[float] = None) -> dict:
    """Add one line → it with its ``id`` and ``at``. A ``corrects: <id>``
    marks that older line ``wrong: true`` (the person said it went to the
    wrong session)."""
    item = {
        k: entry[k] for k in _ENTRY_KEYS if k in entry and entry[k] not in (None, "")
    }
    item["text"] = str(item.get("text") or "")[:TEXT_MAX]
    item["id"] = uuid.uuid4().hex[:12]
    item["at"] = time.time() if now is None else now
    with _LOCK:
        data = _load()
        fixed = item.get("corrects")
        for old in data["items"]:
            if fixed and old.get("id") == fixed:
                old["wrong"] = True
        data["items"].append(item)
        data["items"] = data["items"][-HISTORY_MAX:]
        _save(data)
    return item


def rename_session(old: str, new: str) -> int:
    """A renamed session: the history's lines that went to it name it by its
    new title (core.rename_stores). → lines changed."""
    if not old or not new or old == new:
        return 0
    with _LOCK:
        data = _load()
        n = 0
        for item in data["items"]:
            if item.get("target") == old:
                item["target"] = new
                n += 1
        if n:
            _save(data)
    return n + rename_in_batches(old, new)


def clear() -> dict:
    with _LOCK:
        data = _load()
        data["items"] = []
        _save(data)
        return {"items": data["items"], "ask_first": data["ask_first"]}


# --------------------------------------------------------------------------- #
# Dispatch: split a stream of thoughts, place each piece (SPEC §8.3)
# --------------------------------------------------------------------------- #
#: Most pieces one message becomes: past it, the first PIECES_MAX - 1 go
#: as usual and the last piece holds the rest of the message, for the person
#: to place (never dropped).
PIECES_MAX = 12
#: Batches kept in the history (``router.json``'s ``batches``).
BATCHES_MAX = 50
#: Sender's ids remembered (:func:`seen_request`), newest kept.
REQUESTS_MAX = 500
#: Seconds a piece waits before it goes (Undo stops it), by default.
GRACE_DEFAULT_S = 5
#: Longest grace the setting takes.
GRACE_MAX_S = 60
#: Share of the message's content words the model's pieces must keep, or
#: its split is not trusted (a thought must never be dropped silently).
SPLIT_KEEPS = 0.6
#: Words a piece must share with one session's task for the words alone to
#: send it there; fewer is held with its two best places.
WORDS_SURE = 2

#: Dispatch's settings (Settings › New work › Dispatch) and their defaults.
DISPATCH_DEFAULTS = {
    "grace_s": GRACE_DEFAULT_S,
    # Off turns every *new* piece into a held one.
    "start_new": True,
    # On holds a piece for a session that is working.
    "ask_if_working": False,
    # "auto": the small model; "words": names, cues and word overlap only.
    "model": "auto",
}

#: Where a piece may go.
PLACE_KINDS = ("session", "new", "idea", "schedule", "ticket")

#: A piece's states. ``waiting``: its grace runs (Undo stops it); ``held``:
#: waits for a person to pick a place; ``sending`` / ``undoing``: claimed by
#: one caller, so nothing goes twice; ``sent``: it reached its place (for a
#: session: typed in); ``queued``: in the session's queue, not typed yet;
#: ``failed``: it never went; ``undone``: taken back.
PIECE_STATES = (
    "waiting",
    "held",
    "sending",
    "sent",
    "queued",
    "failed",
    "undoing",
    "stopping",
    "undone",
)

_IDEA_RE = re.compile(
    r"\b(eventually|someday|some day|one day|maybe|at some point)\b", re.I
)
_DAY_NUM = {
    "sunday": 0,
    "monday": 1,
    "tuesday": 2,
    "wednesday": 3,
    "thursday": 4,
    "friday": 5,
    "saturday": 6,
}
_DAYS = "|".join(_DAY_NUM)
_SCHEDULE_RE = re.compile(
    r"\b(?:(?:every|each)\s+(day|weekday|morning|evening|night|week|%s)s?"
    r"|on\s+(%s)s)\b(?:\s+(?:morning|evening|night|afternoon))?"
    r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?" % (_DAYS, _DAYS),
    re.I,
)
#: A one-off: "tonight", "tomorrow (morning)", "this evening", "today at 3"
#: (the quick schedule's Once; frontend work/quickSchedule reads the same).
_ONCE_RE = re.compile(
    r"\b(tonight|tomorrow|this\s+(?:morning|afternoon|evening)|today(?=\s+at\s+\d))\b"
    r"(?:\s+(?:in\s+the\s+)?(morning|afternoon|evening|night))?"
    r"(?:\s+at\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b)?",
    re.I,
)
#: The hour a part of the day starts a one-off at.
_PART_AT = {"morning": 9, "afternoon": 14, "evening": 18, "night": 21, "tonight": 21}
_CLOCK_RE = re.compile(
    r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b|\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b",
    re.I,
)
_LEAD_RE = re.compile(r"^(?:and|also|plus)\s+", re.I)


def _tidy(text: str) -> str:
    """A thought as a piece quotes it: trimmed, its first letter capitalised
    (its lines kept: a pasted snippet goes as written)."""
    t = str(text or "").strip()
    return t[:1].upper() + t[1:] if t else t


#: A line that starts a fenced block (or ends one).
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
#: A list item: "- x", "* x", "• x", "1. x", "2) x".
_BULLET_RE = re.compile(r"^\s*(?:[-*\u2022+]|\d{1,3}[.)])\s+\S")
#: A line that reads as code, a command, a log or a stack trace, not as an
#: instruction of its own.
_CODEISH_RE = re.compile(
    r"^(?:Traceback \(most recent call last\)|File \"|at \S+\(|\w*(?:Error|Exception|"
    r"Warning)\b[:(]|\$ |>>> |\.\.\. |[{}\[\]()<>#=|/\\@`~;]|\d+\s*[:|] )"
    r"|[{};]\s*$|=>|->|::|==|!=|\w\(\)"
)
#: A line that carries on the sentence before it.
_CARRY_RE = re.compile(
    r"^(?:because|since|so that|which|that|but|or|with|where|when|while|"
    r"unless|until|e\.g\.|i\.e\.|for example)\b",
    re.I,
)
#: A line ending like this asks for what follows (a list, a snippet).
_OPENS_RE = re.compile(r"[:,(\[{\\-]\s*$")


def _blocks(text: str) -> List[List[str]]:
    """The message's lines, grouped: each group is one line that reads as a
    thought of its own, then the lines that belong to it — a fenced block,
    indented lines, code / log / stack-trace lines, the list after a line
    ending in ":", a line that carries the sentence on ("because …", "which
    …"). A blank line ends a group unless what follows is indented or code."""
    groups: List[List[str]] = []
    fenced = False
    blank = False
    intro = False
    for raw in str(text or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if _FENCE_RE.match(line):
            if not groups:
                groups.append([])
            groups[-1].append(line)
            fenced = not fenced
            blank = False
            continue
        if fenced:
            groups[-1].append(line)
            continue
        if not line.strip():
            blank = True
            continue
        prev = groups[-1][-1] if groups and groups[-1] else ""
        indented = line[:1] in (" ", "\t")
        bullet = bool(_BULLET_RE.match(line))
        carries = bool(groups) and (
            indented
            or bool(_CODEISH_RE.search(line.strip()))
            or (bullet and intro)
            or (
                not blank
                and not bullet
                and (bool(_OPENS_RE.search(prev)) or bool(_CARRY_RE.match(line)))
            )
        )
        if carries:
            if blank:
                groups[-1].append("")
            groups[-1].append(line)
        else:
            groups.append([line])
            intro = line.endswith(":")
        if line.endswith(":"):
            intro = True
        blank = False
    return [g for g in groups if any(x.strip() for x in g)]


def sentences(text: str) -> List[str]:
    """The no-model split. A line on its own is split by sentence; a line
    with lines that belong to it (:func:`_blocks`: a snippet, a stack
    trace, its list) stays whole with them, newlines kept. A leading "and",
    "also" or "plus" is taken off; empty pieces are dropped. When in doubt
    lines stay together: one long prompt beats ten wrong ones."""
    out = []
    for group in _blocks(text):
        if len(group) == 1:
            parts = [p for p in re.split(r"(?<=[.!?])\s+", group[0].strip())]
        else:
            parts = ["\n".join(group).strip("\n")]
        for part in parts:
            t = _LEAD_RE.sub("", part.strip()) if "\n" not in part else part
            if re.search(r"[A-Za-z0-9]", t):
                out.append(_tidy(t))
    return out


def _over_cap(quotes: List[str]) -> Optional[str]:
    """The rest of a message past :data:`PIECES_MAX` pieces, as one text, or
    None when it fits."""
    if len(quotes) <= PIECES_MAX:
        return None
    return "\n".join(q for q in quotes[PIECES_MAX - 1 :] if q)


def _rest_piece(rest: str, guess) -> dict:
    return _held(
        rest,
        "Dispatch sends %d thoughts at a time; the rest waits here as one "
        "piece. Place it, or send it again on its own." % (PIECES_MAX - 1),
        "words",
        [place_new(rest, guess(rest)), place_idea()],
    )


def is_idea(text: str) -> bool:
    """ "eventually", "someday", "maybe": a thought for later."""
    return bool(_IDEA_RE.search(str(text or "")))


def _clock(words: str) -> str:
    m = _CLOCK_RE.search(words)
    if m:
        h = int(m.group(1) or m.group(4))
        mins = m.group(2) or m.group(5) or "00"
        ap = (m.group(3) or m.group(6) or "").lower()
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
        if h <= 23:
            return "%d:%s" % (h, mins)
    low = words.lower()
    if "evening" in low:
        return "18:00"
    if re.search(r"\b(night|nightly|tonight)\b", low):
        return "21:00"
    if "noon" in low:
        return "12:00"
    return "9:00"


def _once_hour(h: int, ap: str, part: str) -> int:
    """An hour said with a part of the day: "tonight at 9" is 21:00."""
    if ap == "pm" and h < 12:
        return h + 12
    if ap == "am":
        return 0 if h == 12 else h
    if h < 12 and (
        part in ("evening", "night", "tonight") or (part == "afternoon" and h <= 7)
    ):
        return h + 12
    return h


def once_cue(text: str, now: Optional[float] = None) -> Optional[dict]:
    """A one-off in the thought ("tonight", "tomorrow morning", "this
    evening", "today at 3") → ``{"when", "schedule": {"once"}, "prompt"}``,
    or None. A time already behind the clock today moves to tomorrow."""
    import datetime as _dt

    t = str(text or "")
    m = _ONCE_RE.search(t)
    if not m:
        return None
    word = re.sub(r"\s+", " ", m.group(1).lower())
    part = (m.group(2) or "").lower()
    if not part:
        if word == "tonight":
            part = "tonight"
        elif word.startswith("this "):
            part = word[5:]
        elif word == "today":
            part = "afternoon"
    h, mi = _PART_AT.get(part, 9), 0
    if m.group(3):
        h = _once_hour(int(m.group(3)), (m.group(5) or "").lower(), part)
        mi = int(m.group(4) or 0)
    if h > 23 or mi > 59:
        return None
    base = _dt.datetime.fromtimestamp(time.time() if now is None else now)
    day = base.date() + _dt.timedelta(days=1 if word == "tomorrow" else 0)
    at = _dt.datetime(day.year, day.month, day.day, h, mi)
    if word != "tomorrow" and at <= base:
        at += _dt.timedelta(days=1)
    if at.date() == base.date():
        say = "tonight" if h >= 17 else "today"
    elif at.date() == base.date() + _dt.timedelta(days=1):
        say = "tomorrow"
    else:
        say = "on " + at.strftime("%a %d %b").replace(" 0", " ")
    rest = (t[: m.start()] + " " + t[m.end() :]).strip(" ,;:-\u2014")
    prompt = _tidy(re.sub(r"\s{2,}", " ", rest).strip(" ,;:-")) or _tidy(t)
    return {
        "when": "Once %s at %d:%02d" % (say, h, mi),
        "schedule": {"once": at.strftime("%Y-%m-%dT%H:%M")},
        "prompt": prompt,
    }


def schedule_cue(text: str, now: Optional[float] = None) -> Optional[dict]:
    """A schedule in the thought ("every Friday morning", "each weekday at 8",
    "on Mondays", and once: "tonight", "tomorrow morning") → ``{"when",
    "schedule", "prompt"}``, or None. ``schedule`` is a template schedule
    (``{"cron"}``, ``{"at", "days"}`` or ``{"once"}``); ``prompt`` is the
    task without the cue. "on Friday" alone is a date, not a schedule, and
    "at 9" alone is no cue (it may be "look at 3 tests")."""
    t = str(text or "")
    m = _SCHEDULE_RE.search(t)
    if not m:
        return once_cue(t, now)
    unit = (m.group(1) or m.group(2)).lower()
    at = _clock(m.group(0))
    h, mi = (int(x) for x in at.split(":"))
    rest = (t[: m.start()] + " " + t[m.end() :]).strip(" ,;:-\u2014")
    prompt = _tidy(re.sub(r"^[\s,;:-]+|[\s,;:-]+$", "", rest)) or _tidy(t)
    hhmm = "%02d:%02d" % (h, mi)
    if unit in _DAY_NUM:
        when = "%ss at %s" % (unit.capitalize(), at)
        sched = {"cron": "%d %d * * %d" % (mi, h, _DAY_NUM[unit])}
    elif unit == "weekday":
        when, sched = "Every weekday at " + at, {"at": hhmm, "days": "weekdays"}
    elif unit == "week":
        when, sched = "Mondays at " + at, {"cron": "%d %d * * 1" % (mi, h)}
    else:
        when, sched = "Every day at " + at, {"at": hhmm, "days": "daily"}
    return {"when": when, "schedule": sched, "prompt": prompt}


def _distinct(title: str) -> bool:
    """A name distinct enough to be found inside a sentence: two words or
    more, or one with a digit ("api-auth", "bot7"); never a lone "docs"."""
    toks = [w for w in re.split(r"[-_\s./]+", title) if w]
    return len(toks) >= 2 or bool(re.search(r"\d", title))


def named_inside(text: str, rows: List[dict]) -> Tuple[Optional[dict], str]:
    """A session whose distinct name stands inside ``text`` → ``(row,
    how)``: ``"name"`` when written as named ("flaky-ci"), ``"words"`` when
    its words stand together ("the csv export" ↔ csv-export). One row only:
    two found is no answer. Longest names first."""
    low = " " + re.sub(r"\s+", " ", str(text or "").lower()) + " "
    spaced = " " + re.sub(r"[^a-z0-9]+", " ", low).strip() + " "
    exact, loose = [], []
    for r in sorted(rows, key=lambda r: -len(_name(r))):
        title = _name(r)
        if not title or not _distinct(title):
            continue
        t = title.lower()
        if re.search(r"(?<![\w-])@?%s(?![\w-])" % re.escape(t), low):
            exact.append(r)
            continue
        words = re.sub(r"[^a-z0-9]+", " ", t).strip()
        if words and (" %s " % words) in spaced:
            loose.append(r)
    for found, how in ((exact, "name"), (loose, "words")):
        if len(found) == 1:
            return found[0], how
        if len(found) > 1:
            return None, ""
    return None, ""


# --- places ------------------------------------------------------------------- #
def place_session(title: str, also: Optional[List[str]] = None) -> dict:
    out = {"kind": "session", "title": title}
    if also:
        out["also"] = list(also)
    return out


def place_new(text: str, repo: Optional[dict] = None) -> dict:
    from backend.web.core import session_create as _sc

    out = {"kind": "new", "title": _sc.title_from_prompt(text) or "untitled"}
    if repo and repo.get("path"):
        out["repo_path"] = str(repo["path"])
        out["repo_name"] = str(repo.get("name") or _folder({"path": repo["path"]}))
    return out


def place_idea() -> dict:
    return {"kind": "idea"}


def place_ticket(t: dict) -> dict:
    return {
        "kind": "ticket",
        "source": str(t.get("source") or ""),
        "id": str(t.get("id") or ""),
        "title": str(t.get("title") or ""),
    }


def place_words(p: Optional[dict]) -> str:
    """Where a place is, as the trail says it: "api-auth", "a new session",
    "your ideas", "the schedule", "SC-1443"."""
    if not p:
        return "anyone"
    kind = p.get("kind")
    if kind == "session":
        return ", ".join([p.get("title") or ""] + list(p.get("also") or []))
    if kind == "new":
        return "a new session"
    if kind == "idea":
        return "your ideas"
    if kind == "schedule":
        return "the schedule"
    if kind == "ticket":
        return p.get("id") or "the ticket"
    return "anyone"


def _same_place(a: Optional[dict], b: Optional[dict]) -> bool:
    if not a or not b or a.get("kind") != b.get("kind"):
        return False
    kind = a.get("kind")
    if kind == "session":
        return a.get("title") == b.get("title")
    if kind == "ticket":
        return a.get("id") == b.get("id")
    return True


def _two(choices: List[dict], fill: List[dict]) -> List[dict]:
    """The two best places: ``choices`` first, then ``fill``, no repeats."""
    out: List[dict] = []
    for c in list(choices) + list(fill):
        if c and not any(_same_place(c, o) for o in out):
            out.append(c)
        if len(out) == 2:
            break
    return out


# --- the model ---------------------------------------------------------------- #
def _describe_ticket(t: dict) -> dict:
    return {"ticket": str(t.get("id") or ""), "title": str(t.get("title") or "")}


def build_split_prompt(text: str, rows: List[dict], tickets: List[dict]) -> str:
    """The one question that splits AND places: the sessions and the
    tickets waiting to be started as JSON lines, the message, the answer's
    exact shape."""
    lines = [json.dumps(describe(r), ensure_ascii=False) for r in rows]
    tick = [json.dumps(_describe_ticket(t), ensure_ascii=False) for t in tickets]
    return (
        "A person wrote several thoughts at once for their coding-agent "
        "sessions. Split the message into separate thoughts (sentences that "
        "belong together stay one thought) and say where each goes.\n\n"
        "Running sessions, one JSON object per line:\n"
        + ("\n".join(lines) or "(none)")
        + "\n\nTickets waiting to be started:\n"
        + ("\n".join(tick) or "(none)")
        + "\n\nThe message:\n<<<\n"
        + text[:6000]
        + "\n>>>\n\n"
        "For each thought, place is one of: the exact title of the session "
        'already on it; "new" (work no session is on: start one); "idea" '
        '("eventually", "someday", "maybe": keep it for later); "schedule" '
        '("every Friday", "each morning": it repeats; give when); '
        '"ticket:<id>" (one of the tickets above asks for it). Answer with '
        'ONLY this JSON: {"pieces": [{"text": "<the thought, tidied>", '
        '"place": "...", "confidence": "high" or "low", "why": "<at most 14 '
        'words>", "others": ["<another likely place>"], "when": "<for a '
        'schedule: e.g. every Friday at 9:00>"}]}. "high" only when the '
        "thought plainly belongs there; others lists at most 2 more places."
    )


def _model_place(word: str, by_title: dict, by_ticket: dict) -> Optional[dict]:
    w = str(word or "").strip()
    low = w.lower()
    if low == "new":
        return {"kind": "new"}
    if low == "idea":
        return place_idea()
    if low == "schedule":
        return {"kind": "schedule"}
    if low.startswith("ticket:"):
        t = by_ticket.get(w.split(":", 1)[1].strip().lower())
        return place_ticket(t) if t else None
    title = by_title.get(low)
    return place_session(title) if title else None


def parse_split(raw: str, rows: List[dict], tickets: List[dict]) -> Optional[list]:
    """The model's answer → ``[{"text", "to", "confidence", "why",
    "others", "when"}]``, or None when it is not the asked-for JSON. A piece
    whose place names nothing known keeps ``to: None`` (the words decide
    it)."""
    s = str(raw or "")
    start, end = s.find("{"), s.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(s[start : end + 1])
    except ValueError:
        return None
    items = data.get("pieces") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None
    by_title = {_name(r).lower(): _name(r) for r in rows}
    by_ticket = {str(t.get("id") or "").lower(): t for t in tickets if t.get("id")}
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        text = _tidy(it.get("text") or "")
        if not text:
            continue
        others = []
        for o in it.get("others") or []:
            p = _model_place(o, by_title, by_ticket)
            if p:
                others.append(p)
        out.append(
            {
                "text": text[:TEXT_MAX],
                "to": _model_place(it.get("place"), by_title, by_ticket),
                "confidence": (
                    "high"
                    if str(it.get("confidence") or "").lower() == "high"
                    else "low"
                ),
                "why": " ".join(str(it.get("why") or "").split())[:200],
                "others": others,
                "when": " ".join(str(it.get("when") or "").split())[:80],
            }
        )
    return out or None


def _keeps_the_message(text: str, pieces: List[dict]) -> bool:
    """Whether the model's pieces keep enough of the message's words."""
    said = set(_repo_guess.words(text))
    if not said:
        return True
    kept = set(_repo_guess.words(" ".join(p["text"] for p in pieces)))
    return len(said & kept) >= SPLIT_KEEPS * len(said)


# --- placing one piece -------------------------------------------------------- #
def _no_model(prompt: str) -> str:
    raise RuntimeError("words only")


def _piece(text, to, confidence, why, how, choices=None, quote=None) -> dict:
    return {
        "quote": quote or text,
        "text": text,
        "to": to,
        "confidence": confidence,
        "why": why,
        "how": how,
        "choices": list(choices or []),
    }


def _held(text, why, how, choices, quote=None) -> dict:
    return _piece(text, None, "low", why, how, choices, quote)


def _by_name(text: str, rows: List[dict]) -> Optional[dict]:
    """Step 1, per piece: a session the piece names. None: it names none."""
    if not rows:
        return None
    many = addressed_many(text, rows)
    if many is not None and many["rows"] and not many["missing"]:
        names = [_name(r) for r in many["rows"]]
        return _piece(
            many["body"],
            place_session(names[0], names[1:]),
            "high",
            "You named %s." % " and ".join(names),
            "name",
            quote=text,
        )
    got = addressed(text, rows)
    if got is not None:
        if got["row"] is not None:
            title = _name(got["row"])
            typed = str(got.get("name") or "")
            # A near match is not "You named it": say what was typed
            # (newcomer judge 5: "You named add-dark-mode-toggle." for
            # @add-dark-mod-tog).
            why = (
                "You named %s." % title
                if not typed or typed.lower() == title.lower()
                else "Closest to “%s”: %s." % (typed, title)
            )
            return _piece(
                got["body"],
                place_session(title),
                "high",
                why,
                "name",
                quote=text,
            )
        names = [_name(r) for r in got["cands"]][:2]
        return _held(
            got["body"],
            "More than one session is called “%s”." % got["name"],
            "name",
            [place_session(n) for n in names],
            quote=text,
        )
    row, how = named_inside(text, rows)
    if row is not None and how == "name":
        title = _name(row)
        return _piece(
            text, place_session(title), "high", "You named %s." % title, "name"
        )
    return None


def closest_names(name: str, rows: List[dict], n: int = 1) -> List[str]:
    """The ``n`` session names spelled most like ``name``, closest first: to
    offer, never to send to."""
    titles = [_name(r) for r in _recent_first(rows)]
    close = difflib.get_close_matches(
        name.lower(), [t.lower() for t in titles], n=n, cutoff=0
    )
    return [t for c in close for t in titles if t.lower() == c][:n] or titles[:n]


def _unknown_name(text: str, rows: List[dict], guess) -> Optional[dict]:
    """An "@name" that is no session ("@zebra fix the header"), after
    :func:`_by_name` found none: held, never sent and never a new session
    on its own. Its two places are the session whose name is closest, then a
    new session (newcomer judge 4, finding 4). A near miss ("@flaky-cl") is
    held too, with the name it is near as its first place."""
    m = _AT_RE.match(str(text or "").strip())
    if not m:
        return None
    name, body = m.group("name"), _body(m.group("body"))
    first = closest_names(name, rows)
    choices = [place_session(t) for t in first] + [place_new(body, guess(body))]
    return _held(body, unknown_name_words(name), "name", choices, quote=text)


def unknown_name_words(name: str) -> str:
    """What a held "@name" that is no session says."""
    return "No session called %s." % name


def _by_cue(text: str) -> Optional[dict]:
    """The cues, before any word overlap: a schedule, then an idea."""
    sched = schedule_cue(text)
    if sched is not None:
        return _piece(
            sched["prompt"],
            dict({"kind": "schedule"}, **sched),
            "high",
            "It says when: %s." % sched["when"].lower(),
            "cue",
            quote=text,
        )
    m = _IDEA_RE.search(text)
    if m:
        return _piece(
            text,
            place_idea(),
            "high",
            "“%s” reads like an idea for later." % m.group(1).lower(),
            "cue",
        )
    return None


def _without_projects(text: str, rows: List[dict]) -> str:
    """``text`` without the project names in it ("add a /health endpoint to
    acme-api"): a project says where new work runs, not which session is
    on it, so its words never pick a session."""
    out = str(text or "")
    for repo in sorted({_repo(r) for r in rows if _repo(r)}, key=len, reverse=True):
        if _distinct(repo):
            out = re.sub(
                r"(?<![\w-])%s(?![\w-])" % re.escape(repo), " ", out, flags=re.I
            )
    return out


def _piece_by_words(text: str, rows: List[dict], guess) -> dict:
    """Step 3, per piece: the session's name in the words, then the router's
    word overlap. A sure session takes it; nothing that fits is a new
    session; an unsure pick is held with its two best places."""
    if not rows:
        return _piece(
            text, place_new(text, guess(text)), "high", "No sessions are open.", "words"
        )
    row, how = named_inside(text, rows)
    if row is not None:
        title = _name(row)
        return _piece(
            text,
            place_session(title),
            "high",
            "Its name is in what you wrote.",
            "words",
        )
    said = _without_projects(text, rows)
    pick = route(said, rows, ask=_no_model)
    sessions = [place_session(c) for c in pick.get("choices") or [] if c]
    by_title = {_name(r): r for r in rows}
    target = pick.get("target")
    if (
        target
        and pick.get("confidence") == "high"
        and len(_shared(said, by_title.get(target) or {})) >= WORDS_SURE
    ):
        return _piece(
            text,
            place_session(target),
            "high",
            pick.get("reason") or "Shares words with its task.",
            "words",
        )
    if pick.get("new") and not pick.get("target"):
        return _piece(
            text,
            place_new(text, guess(text)),
            "high",
            "New work no session is on.",
            "words",
        )
    if target and pick.get("how") == "words":
        # A weak word match is not enough to hand a task to a running agent,
        # nor is any word match to one that waits on you or is mid-turn: it
        # starts a new session, and the match is the second place.
        shared = _shared(said, by_title.get(target) or {})
        why = (
            pick.get("reason")
            if pick.get("busy")
            else (
                "Only “%s” matches %s's task, so it starts a new session."
                % (", ".join(shared), target)
                if shared
                else "No session is sure to be on this, so it starts a new one."
            )
        )
        return _piece(
            text,
            place_new(text, guess(text)),
            "low",
            why,
            "words",
            choices=[place_session(target)],
        )
    why = pick.get("reason") or "Not sure where this goes."
    if target and pick.get("confidence") == "high":
        shared = _shared(said, by_title.get(target) or {})
        why = "Only “%s” matches %s's task." % (", ".join(shared), target)
    return _held(
        text,
        why,
        "words",
        _two(sessions, [place_new(text, guess(text)), place_idea()]),
    )


def _schedule_place(
    to: dict, text: str, when: str, rows: List[dict], guess
) -> Optional[dict]:
    """A schedule place with its timing and folder, or None when neither the
    model's ``when`` nor the thought says when it runs."""
    cue = schedule_cue(when) if when else None
    own = schedule_cue(text)
    got = cue or own
    if got is None:
        return None
    prompt = own["prompt"] if own else text
    return dict(to, when=got["when"], schedule=got["schedule"], prompt=prompt)


def _folder_for(prompt: str, rows: List[dict], guess) -> str:
    """Where a scheduled run starts: the router's guess for its task, else
    the folder of the session its words point at, else ""."""
    g = guess(prompt) or {}
    if g.get("path"):
        return str(g["path"])
    ranked = [r for s, r in overlap(prompt, rows) if s >= MIN_SCORE]
    for r in ranked:
        path = str(r.get("path") or "")
        if path:
            return path
    return ""


def _usual_folder(rows: List[dict]) -> Tuple[str, str]:
    """The project most open sessions run in (ties: the most recently
    active) → ``(path, name)``; ``("", "")`` with no sessions."""
    counts: Dict[str, int] = {}
    for r in rows:
        path = str(r.get("path") or "")
        if path:
            counts[path] = counts.get(path, 0) + 1
    if not counts:
        return "", ""
    order = {}
    for i, r in enumerate(_recent_first(rows)):
        order.setdefault(str(r.get("path") or ""), i)
    best = sorted(counts, key=lambda p: (-counts[p], order.get(p, 0)))[0]
    name = next((_repo(r) for r in rows if str(r.get("path") or "") == best), "")
    return best, name or _folder({"path": best})


def _finish(piece: dict, rows: List[dict], guess) -> dict:
    """Fill in what sending needs (a new session's name and folder, a
    schedule's folder) and hold what cannot go as placed."""
    to = piece.get("to")
    if to and to.get("kind") == "new" and "title" not in to:
        piece["to"] = to = place_new(piece["text"], guess(piece["text"]))
    if to and to.get("kind") == "schedule" and not to.get("repo_path"):
        folder = _folder_for(to.get("prompt") or piece["text"], rows, guess)
        if not folder:
            folder, name = _usual_folder(rows)
            if folder:
                to["repo_why"] = "Runs in %s, where most of your sessions are." % name
        if folder:
            to["repo_path"] = folder
        else:
            return _held(
                piece["text"],
                "A schedule needs a folder to run in, and none fits.",
                piece["how"],
                [place_idea(), place_new(piece["text"], guess(piece["text"]))],
                quote=piece["quote"],
            )
    for c in piece.get("choices") or []:
        if c.get("kind") == "new" and "title" not in c:
            c.update(place_new(piece["text"], guess(piece["text"])))
    return piece


def _apply_settings(piece: dict, rows: List[dict], settings: dict, guess) -> dict:
    """ "Start new sessions without asking" off holds every new piece; "Ask
    before sending to a session that is working" on holds one for a working
    session."""
    to = piece.get("to")
    if not to:
        return piece
    if to.get("kind") == "new" and not settings.get("start_new", True):
        best = [
            place_session(_name(r))
            for s, r in overlap(piece["text"], rows)
            if s >= MIN_SCORE
        ]
        return _held(
            piece["text"],
            "New work: you asked to be asked before a new session starts.",
            piece["how"],
            _two([to], best + [place_idea()]),
            quote=piece["quote"],
        )
    if to.get("kind") == "session" and settings.get("ask_if_working"):
        by_title = {_name(r): r for r in rows}
        row = by_title.get(to.get("title")) or {}
        if str(row.get("activity") or row.get("status") or "") == "working":
            return _held(
                piece["text"],
                "%s is working: you asked to be asked first." % to["title"],
                piece["how"],
                _two([to], [place_new(piece["text"], guess(piece["text"]))]),
                quote=piece["quote"],
            )
    return piece


def _from_model(item: dict, rows: List[dict], guess) -> Optional[dict]:
    """One model piece as a placed piece, or None when its place is unknown
    (the words then decide it)."""
    text, to = item["text"], item["to"]
    if to is None:
        return None
    if to["kind"] == "schedule":
        to = _schedule_place(to, text, item.get("when") or "", rows, guess)
        if to is None:
            return None
        text = to.get("prompt") or text
    why = item["why"] or {
        "session": "Best fit for its task.",
        "new": "New work no session is on.",
        "idea": "It reads like an idea for later.",
        "schedule": "It says when.",
        "ticket": "A ticket asks for the same thing.",
    }.get(to["kind"], "")
    if item["confidence"] == "high":
        return _piece(text, to, "high", why, "model", quote=item["text"])
    fill = [place_new(text, guess(text)), place_idea()]
    return _held(text, why, "model", _two([to] + item["others"], fill), item["text"])


def split(
    text: str,
    sessions: Iterable,
    ask: Optional[Ask] = None,
    tickets: Optional[List[dict]] = None,
    settings: Optional[dict] = None,
    guess=None,
) -> List[dict]:
    """A stream of thoughts → its pieces, each placed (SPEC §8.3)::

        [{"quote", "text", "to": place | None, "confidence": "high" | "low",
          "why", "how": "name" | "model" | "cue" | "words", "choices": [≤ 2]}]

    ``to`` is a place (``{"kind": "session", "title", "also"?}``, ``{"kind":
    "new", "title", "repo_path"?}``, ``{"kind": "idea"}``, ``{"kind":
    "schedule", "when", "schedule", "prompt", "repo_path"}``, ``{"kind":
    "ticket", "source", "id", "title"}``); None = held, with its two best
    places in ``choices``. ``text`` is what goes (the addressing words taken
    off); ``quote`` is the thought as split.

    ONE model call splits and places (``ask``, default :func:`ask_model`:
    the router's one-shot path, cheapest model, :data:`MODEL_TIMEOUT_S`).
    Per piece, a name always wins over the model (:func:`addressed`); a
    place the model names that is no session or offered ticket goes to the
    cues and the words. When the model is off, fails, times out, answers
    something else or drops words, the deterministic fallback splits by
    line and sentence, keeping a snippet, a stack trace or a list with the
    line before it (:func:`sentences`), and places each piece: names, then the cues ("eventually /
    someday / maybe" → idea, "every <day | morning …>" → schedule), then
    word overlap. ``tickets``: ``[{source, id, title}]`` a piece may start
    (the caller's Incoming). ``guess(text)``: where a new session would run
    (``{"path", "name"}`` or None). A message of more than
    :data:`PIECES_MAX` pieces keeps its first ``PIECES_MAX - 1``; the last
    piece holds the rest, for the person to place."""
    text = str(text or "").strip()[:TEXT_MAX]
    if not text:
        return []
    rows = candidates(list(sessions or []))
    tickets = [t for t in (tickets or []) if isinstance(t, dict) and t.get("id")]
    settings = dict(DISPATCH_DEFAULTS, **(settings or {}))
    guess = guess or (lambda _t: None)
    items = None
    if settings.get("model") != "words":
        shown = _recent_first(rows)[:MODEL_SESSIONS_MAX]
        try:
            raw = (ask or ask_model)(build_split_prompt(text, shown, tickets))
            items = parse_split(raw, shown, tickets)
        except Exception:  # noqa: BLE001 — no model, a timeout: the fallback
            items = None
        if items is not None and not _keeps_the_message(text, items):
            items = None
    pieces = []
    if items is not None:
        rest = _over_cap([it["text"] for it in items])
        for it in items[: PIECES_MAX - 1] if rest is not None else items:
            p = (
                _by_name(it["text"], rows)
                or _unknown_name(it["text"], rows, guess)
                or _from_model(it, rows, guess)
            )
            p = p or _by_cue(it["text"]) or _piece_by_words(it["text"], rows, guess)
            pieces.append(p)
    else:
        thoughts = sentences(text)
        rest = _over_cap(thoughts)
        for t in thoughts[: PIECES_MAX - 1] if rest is not None else thoughts:
            p = _by_name(t, rows) or _unknown_name(t, rows, guess)
            p = p or _by_cue(t) or _piece_by_words(t, rows, guess)
            pieces.append(p)
    out = []
    for p in pieces:
        p = _finish(p, rows, guess)
        out.append(_apply_settings(p, rows, settings, guess))
    if rest is not None:
        out.append(_rest_piece(rest, guess))
    return out


def split_as_given(
    lines: Iterable[str],
    sessions: Iterable,
    settings: Optional[dict] = None,
    guess=None,
) -> List[dict]:
    """The pieces of a message the person has already seen split: the top
    box's preview, sent as it is once a line's place was changed by hand.
    One piece per line, in order: never split again, merged or reworded (no
    model call), each placed the way :func:`split` places a line it split
    itself (a name, then the cues, then word overlap). Past
    :data:`PIECES_MAX` lines the last piece holds the rest, as in split."""
    rows = candidates(list(sessions or []))
    settings = dict(DISPATCH_DEFAULTS, **(settings or {}))
    guess = guess or (lambda _t: None)
    lines = [str(t or "").strip()[:TEXT_MAX] for t in lines]
    rest = _over_cap(lines)
    out = []
    for t in lines[: PIECES_MAX - 1] if rest is not None else lines:
        p = _by_name(t, rows) or _unknown_name(t, rows, guess)
        p = p or _by_cue(t) or _piece_by_words(t, rows, guess)
        p["quote"] = t
        p = _finish(p, rows, guess)
        out.append(_apply_settings(p, rows, settings, guess))
    if rest is not None:
        out.append(_rest_piece(rest, guess))
    return out


# --------------------------------------------------------------------------- #
# Dispatch: batches (the history, the grace queue's state)
# --------------------------------------------------------------------------- #
#: This process: a piece left ``waiting`` or ``sending`` by another process
#: (a restart) is held, never sent blind or twice.
_PROCESS = uuid.uuid4().hex[:12]


class DispatchError(Exception):
    """A batch or piece that is not there, or not in a state for the
    asked-for change. ``status`` is the HTTP answer."""

    def __init__(self, msg: str, status: int = 409, **extra) -> None:
        super().__init__(msg)
        self.status = status
        self.extra = extra


def _norm_dispatch_settings(raw) -> dict:
    out = dict(DISPATCH_DEFAULTS)
    raw = raw if isinstance(raw, dict) else {}
    try:
        g = int(raw.get("grace_s", out["grace_s"]))
        out["grace_s"] = max(0, min(GRACE_MAX_S, g))
    except (TypeError, ValueError):
        pass
    for k in ("start_new", "ask_if_working"):
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    if raw.get("model") in ("auto", "words"):
        out["model"] = raw["model"]
    return out


def _load_all() -> dict:
    """The whole store: the send history, its switch, the batches and the
    dispatch settings. A piece another process left going is held."""
    base = _load()
    batches = [
        b
        for b in (base.get("batches") or [])
        if isinstance(b, dict) and b.get("id") and isinstance(b.get("pieces"), list)
    ]
    for b in batches:
        if b.get("process") == _PROCESS:
            continue
        for p in b["pieces"]:
            if p.get("state") in ("waiting", "sending"):
                if p.get("to"):
                    p["choices"] = [p["to"]]
                p["to"] = None
                p["state"] = "held"
                p["goes_at"] = None
                p["why"] = "MindFlock restarted before this went. Pick where it goes."
            elif p.get("state") == "undoing":
                p["state"] = "sent"
        b["process"] = _PROCESS
    base["batches"] = batches[-BATCHES_MAX:]
    base["dispatch"] = _norm_dispatch_settings(base.get("dispatch"))
    base["stops"] = [
        s for s in (base.get("stops") or []) if isinstance(s, dict) and s.get("id")
    ]
    return base


def dispatch_settings() -> dict:
    with _LOCK:
        return _load_all()["dispatch"]


def set_dispatch_settings(patch: dict) -> dict:
    """Change some of Dispatch's settings → all of them. Unknown keys and
    bad values are ignored; the grace is 0–:data:`GRACE_MAX_S` seconds."""
    with _LOCK:
        data = _load_all()
        merged = dict(data["dispatch"])
        merged.update({k: v for k, v in (patch or {}).items() if k in merged})
        data["dispatch"] = _norm_dispatch_settings(merged)
        _save(data)
        return data["dispatch"]


class RepeatedRequest(Exception):
    """The sender's id was already used: ``batch_id`` is what it became."""

    def __init__(self, batch_id: str) -> None:
        super().__init__(batch_id)
        self.batch_id = batch_id


def clean_request_id(value: object) -> str:
    """The sender's id for one message, or "" when it gave none. Raises
    ValueError for one that is not 8 to 64 letters, digits or ``-``."""
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9-]{8,64}", value):
        raise ValueError("request_id")
    return value


def _find_request(data: dict, request_id: str, person: str) -> str:
    for r in data.get("requests") or []:
        if (
            isinstance(r, dict)
            and r.get("id") == request_id
            and str(r.get("person") or "") == person
        ):
            return str(r.get("batch") or "")
    return ""


def seen_request(request_id: str, person: str = "") -> str:
    """The batch a message with this id already became, or "". Kept apart
    from the batches, so clearing the list does not forget it."""
    if not request_id:
        return ""
    with _LOCK:
        return _find_request(_load(), request_id, str(person or ""))


def new_batch(
    text: str,
    pieces: List[dict],
    grace_s: float,
    person: str = "",
    now: Optional[float] = None,
    request_id: str = "",
) -> dict:
    """Keep a dispatched message and its pieces: a placed piece waits
    ``grace_s`` (0: it is due at once), a held one waits for a pick. A
    ``request_id`` this person already used raises :class:`RepeatedRequest`
    and keeps nothing."""
    now = time.time() if now is None else now
    if len(pieces) > PIECES_MAX:
        raise DispatchError(
            "That is %d thoughts; Dispatch takes %d at a time."
            % (len(pieces), PIECES_MAX),
            status=400,
        )
    batch = {
        "id": "b" + uuid.uuid4().hex[:10],
        "at": now,
        "text": str(text or "")[:TEXT_MAX],
        "person": str(person or ""),
        "process": _PROCESS,
        "pieces": [],
    }
    for i, p in enumerate(pieces):
        item = dict(p, id="p%d" % (i + 1))
        if item.get("to"):
            item["state"], item["goes_at"] = "waiting", now + max(0.0, grace_s)
        else:
            item["state"], item["goes_at"] = "held", None
        batch["pieces"].append(item)
    with _LOCK:
        data = _load_all()
        if request_id:
            before = _find_request(data, request_id, batch["person"])
            if before:
                raise RepeatedRequest(before)
            kept = [r for r in data.get("requests") or [] if isinstance(r, dict)]
            kept.append(
                {"id": request_id, "person": batch["person"], "batch": batch["id"]}
            )
            data["requests"] = kept[-REQUESTS_MAX:]
        data["batches"].append(batch)
        data["batches"] = data["batches"][-BATCHES_MAX:]
        _save(data)
    return batch


def batches() -> List[dict]:
    """The kept batches, oldest first."""
    with _LOCK:
        return _load_all()["batches"]


def get_batch(batch_id: str) -> dict:
    for b in batches():
        if b["id"] == batch_id:
            return b
    raise DispatchError("No such message: %s" % batch_id, status=404)


def clear_batches() -> None:
    """Empty the history, but keep a batch with a piece still going (its
    timer and its Undo need it)."""
    with _LOCK:
        data = _load_all()
        data["batches"] = [
            b
            for b in data["batches"]
            if any(
                p.get("state") in ("waiting", "sending", "undoing", "stopping")
                or p.get("stopping")
                for p in b["pieces"]
            )
        ]
        _save(data)


def change_piece(batch_id: str, piece_id: str, fn) -> dict:
    """Apply ``fn(piece, batch)`` to one piece under the store's lock and
    keep the result → ``(batch, piece)`` as stored. ``fn`` raises
    :class:`DispatchError` to refuse (nothing is written). This is the one
    door every state change goes through, so two callers never both claim a
    piece."""
    with _LOCK:
        data = _load_all()
        batch = next((b for b in data["batches"] if b["id"] == batch_id), None)
        if batch is None:
            raise DispatchError("No such message: %s" % batch_id, status=404)
        piece = next((p for p in batch["pieces"] if p.get("id") == piece_id), None)
        if piece is None:
            raise DispatchError("No such piece: %s" % piece_id, status=404)
        fn(piece, batch)
        _save(data)
        return {"batch": batch, "piece": dict(piece)}


def claim(batch_id: str, piece_id: str, now: Optional[float] = None) -> Optional[dict]:
    """Claim a waiting piece whose grace is over for sending (``sending``)
    → the piece, or None when it is not due, was undone or is gone. Only
    one caller ever gets it."""
    now = time.time() if now is None else now
    got = {}

    def fn(p, _b):
        if p.get("state") == "waiting" and float(p.get("goes_at") or 0) <= now:
            p["state"] = "sending"
            got["piece"] = dict(p)

    try:
        change_piece(batch_id, piece_id, fn)
    except DispatchError:
        return None
    return got.get("piece")


def due(now: Optional[float] = None) -> List[Tuple[str, str]]:
    """``[(batch id, piece id)]`` of every waiting piece whose grace is over."""
    now = time.time() if now is None else now
    return [
        (b["id"], p["id"])
        for b in batches()
        for p in b["pieces"]
        if p.get("state") == "waiting" and float(p.get("goes_at") or 0) <= now
    ]


def settle(batch_id: str, piece_id: str, state: str, **fields) -> dict:
    """A claimed piece's outcome: ``sent`` / ``queued`` / ``failed`` /
    ``undone`` / back to ``sent`` (an undo that could not), with what it
    left (``result``) or why not (``error``)."""
    if state not in PIECE_STATES:
        raise ValueError(state)

    def fn(p, _b):
        p["state"] = state
        p["goes_at"] = None
        for k, v in fields.items():
            if v is None:
                p.pop(k, None)
            else:
                p[k] = v

    return change_piece(batch_id, piece_id, fn)["piece"]


def rename_in_batches(old: str, new: str) -> int:
    """A renamed session: the batches' places name it by its new title."""
    n = 0

    def fix(place):
        nonlocal n
        if not isinstance(place, dict):
            return
        if place.get("kind") == "session":
            if place.get("title") == old:
                place["title"] = new
                n += 1
            place["also"] = [new if a == old else a for a in place.get("also") or []]
            if not place["also"]:
                place.pop("also")
        res = place.get("session")
        if res == old:
            place["session"] = new
            n += 1

    with _LOCK:
        data = _load_all()
        for b in data["batches"]:
            for p in b["pieces"]:
                fix(p.get("to"))
                for c in p.get("choices") or []:
                    fix(c)
                fix(p.get("result"))
        if n:
            _save(data)
    return n


# --- sessions Undo asked to stop (still starting when it was pressed) ------- #
def add_stop(batch_id: str, piece_id: str, mode: str, result: dict) -> dict:
    """Remember a session to stop once it appears: a new session or a
    ticket's that was still starting when Undo (``mode: "undo"``) or a move
    away (``"move"``) took the piece back. ``result`` is what the piece's
    landing left (its ``session`` title, the create's ``lineage_id`` or,
    for a start that names none, ``since``). Kept in the store, so a
    restart still stops it."""
    stop = {
        "id": "s" + uuid.uuid4().hex[:10],
        "batch": batch_id,
        "piece": piece_id,
        "mode": mode,
        "result": dict(result or {}),
        "at": time.time(),
        "tries": 0,
    }
    with _LOCK:
        data = _load_all()
        data["stops"].append(stop)
        _save(data)
    return stop


def stops() -> List[dict]:
    """The sessions still to stop, oldest first."""
    with _LOCK:
        return _load_all()["stops"]


def update_stop(stop_id: str, **fields) -> None:
    """Note an attempt on a stop (``tries``, ``error``) or the session's id
    once it is first seen (``lineage_id``)."""
    with _LOCK:
        data = _load_all()
        for s in data["stops"]:
            if s["id"] == stop_id:
                for k, v in fields.items():
                    if k == "lineage_id":
                        s["result"]["lineage_id"] = v
                    else:
                        s[k] = v
        _save(data)


def finish_stop(stop_id: str, failed: str = "") -> Optional[dict]:
    """The session is gone (or never started): drop the stop and settle its
    piece: an Undo is ``undone`` now, a move loses its ``stopping`` note.
    ``failed``: it could not be stopped (the words why): an Undo's piece is
    ``sent`` again with ``undo_error``, a move's says so in ``kept_by``.
    → the stop, or None when it was finished already."""
    with _LOCK:
        data = _load_all()
        stop = next((s for s in data["stops"] if s["id"] == stop_id), None)
        if stop is None:
            return None
        data["stops"] = [s for s in data["stops"] if s["id"] != stop_id]
        batch = next((b for b in data["batches"] if b["id"] == stop["batch"]), None)
        for p in (batch or {}).get("pieces") or []:
            if p.get("id") != stop["piece"]:
                continue
            note = p.pop("stopping", None) or {}
            if failed and stop["mode"] == "move":
                p["kept_by"] = {"place": note.get("place"), "words": failed}
            if stop["mode"] == "undo" and p.get("state") == "stopping":
                if failed:
                    p["state"], p["undo_error"] = "sent", failed
                else:
                    p["state"], p["reached"] = "undone", True
        _save(data)
        return stop


# --- what Undo can honestly do ------------------------------------------------ #
def undo_words(piece: dict) -> dict:
    """``{"can": bool, "words"}``: whether Undo can take this piece back
    now, and what it does (or why it cannot), in the trail's words. A prompt
    typed into an agent cannot be taken back: the agent has read it."""
    state = piece.get("state")
    to = piece.get("to") or {}
    res = piece.get("result") or {}
    where = place_words(to)
    if state == "waiting":
        return {"can": True, "words": "Undo now and it never reaches %s." % where}
    if state == "held":
        return {"can": False, "words": "Nothing was sent. Pick where it goes."}
    if state == "sending":
        return {"can": False, "words": "It is going to %s now." % where}
    if state == "undoing":
        return {"can": False, "words": "Taking it back from %s." % where}
    if state == "stopping":
        return {
            "can": False,
            "words": "Stopping %s: it was still starting. It is removed as soon "
            "as it appears." % (res.get("session") or "the new session"),
        }
    if state == "failed":
        return {"can": False, "words": "It never went: %s" % (piece.get("error") or "")}
    if state == "undone":
        if piece.get("reached"):
            return {"can": False, "words": "Taken back from %s." % where}
        return {"can": False, "words": "Taken back · it never reached %s." % where}
    if state == "queued":
        return {
            "can": True,
            "words": "It waits in %s's queue. Undo takes it out before it is typed."
            % where,
        }
    kind = to.get("kind")
    title = res.get("session") or to.get("title") or ""
    if kind == "session":
        return {
            "can": False,
            "words": "%s already has it: a prompt typed into an agent can't be "
            "taken back. Send a correction instead." % where,
        }
    if kind == "new":
        return {
            "can": True,
            "words": "Undo stops %s and removes it with its branch. Anything it "
            "already pushed or opened stays." % (title or "the new session"),
        }
    if kind == "idea":
        return {"can": True, "words": "Undo takes it off Your list."}
    if kind == "schedule":
        return {
            "can": True,
            "words": "Undo removes the schedule. A run it already started keeps going.",
        }
    if kind == "ticket":
        return {
            "can": True,
            "words": "Undo stops %s and removes it. The ticket keeps the state it "
            "moved to in its tracker." % (title or "its session"),
        }
    return {"can": False, "words": ""}


def batch_head(b: dict) -> str:
    """ "6 thoughts · 5 sent · 1 needs you": a batch's head line. A waiting
    piece counts as sent (Undo still stops it)."""
    ps = b.get("pieces") or []
    sent = sum(
        1
        for p in ps
        if p.get("state") in ("waiting", "sending", "sent", "queued", "undoing")
    )
    held = sum(1 for p in ps if p.get("state") == "held")
    failed = sum(1 for p in ps if p.get("state") == "failed")
    if sent == len(ps) and not held and not failed:
        # Everything went: say so, not "1 thought · 1 sent" (newcomer
        # judge 5 read that twice).
        return "Sent" if sent == 1 else "All %d sent" % sent
    head = "%d thought%s · %d sent" % (len(ps), "" if len(ps) == 1 else "s", sent)
    if held:
        head += " · %d needs you" % held if held == 1 else " · %d need you" % held
    if failed:
        head += " · %d didn't go" % failed
    return head


def view_batch(b: dict, now: Optional[float] = None) -> dict:
    """A batch as the API answers it: its head line, and per piece what Undo
    can do and the seconds left in its grace."""
    now = time.time() if now is None else now
    out = {k: v for k, v in b.items() if k != "process"}
    out["head"] = batch_head(b)
    pieces = []
    for p in b.get("pieces") or []:
        v = dict(p)
        v["undo"] = undo_words(p)
        if p.get("state") == "waiting" and p.get("goes_at"):
            v["seconds_left"] = max(0.0, round(float(p["goes_at"]) - now, 1))
        pieces.append(v)
    out["pieces"] = pieces
    return out


__all__ = [
    "DispatchError",
    "add_stop",
    "finish_stop",
    "stops",
    "update_stop",
    "addressed",
    "batches",
    "change_piece",
    "claim",
    "dispatch_settings",
    "due",
    "get_batch",
    "new_batch",
    "set_dispatch_settings",
    "settle",
    "split",
    "undo_words",
    "view_batch",
    "ask_model",
    "build_prompt",
    "candidates",
    "clear",
    "overlap",
    "parse_answer",
    "record",
    "rename_session",
    "route",
    "set_ask_first",
    "state",
    "store_path",
]
