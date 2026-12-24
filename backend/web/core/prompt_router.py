"""The Router: one chat box that sends each prompt to the session it belongs to.

``POST /api/router/route {text}`` (routes/router.py) answers with
:func:`route`'s pick; ``POST /api/router/send`` types the prompt into that
session through ``/send`` (or starts a new session) and keeps a line of
history here. docs/web-api.md "Router", docs/web-ui.md "Router".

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
   headline, rarer words worth more.

``new: true`` means the prompt reads like new work no session is on — the
window then offers "Start a new session" (a new session is never started
without a click). Everything above but the model call is pure; tests pass
their own ``ask``.

The history store (``<config dir>/router.json``, ``$MINDFLOCK_ROUTER_FILE``
in tests) keeps the last :data:`HISTORY_MAX` sends and the "Always ask
before sending" switch, so the window survives a reload.
"""

from __future__ import annotations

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
    return hit, list(cands or [])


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


def _by_words(text: str, rows: List[dict]) -> dict:
    ranked = overlap(text, rows)
    # A word most sessions share (their common repo's name) names none.
    hits = [(s, r) for s, r in ranked if s >= MIN_SCORE]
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
    sure = top >= 2.0 and top >= 2 * second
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
    data = read_json(store_path(), {}, expect=dict)
    items = [
        i for i in (data.get("items") or []) if isinstance(i, dict) and i.get("id")
    ]
    return {"items": items, "ask_first": data.get("ask_first") is True}


def _save(data: dict) -> None:
    atomic_write_json(store_path(), data, prefix=".router.")


def state() -> dict:
    """``{"items": [oldest … newest], "ask_first"}``."""
    with _LOCK:
        return _load()


def set_ask_first(on: bool) -> dict:
    with _LOCK:
        data = _load()
        data["ask_first"] = bool(on)
        _save(data)
        return data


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
        return n


def clear() -> dict:
    with _LOCK:
        data = _load()
        data["items"] = []
        _save(data)
        return data


__all__ = [
    "addressed",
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
