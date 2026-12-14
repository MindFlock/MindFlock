"""Session purposes: one plain sentence saying what each session is FOR.

The rows' ``task_headline`` (:mod:`backend.task_headline`) reads ONE prompt
with rules, so a session whose newest real prompt is a side remark reads as
that remark, and twenty sessions spawned from one brief can read alike. The
purpose is written by the cheapest model of the flock's own one-shot CLI
(``claude -p --model haiku``, the plumbing of :mod:`core.commit_message`:
:func:`pick_argv`, :func:`_run`, :func:`neutral_cwd`), from what the session
was asked: its creation task, its first meaningful prompt, its latest
meaningful prompt, its title, branch and repo. MindFlock's own envelopes,
"continue"/"yes", status reports and compaction banners are not read
(:func:`backend.task_headline.task_text`).

Rows never wait for a model. :func:`row_fields` is a dict read; when the
inputs changed it may hand ONE job to a small background pool and return the
last purpose it has (or the rule headline) at once:

* at most one call per (session, hash of the meaningful prompts): a poll, a
  tick, a "continue" or a restart never asks again for the same inputs;
* :data:`MAX_PER_MINUTE` calls a minute and :data:`MAX_IN_FLIGHT` at once,
  across all sessions, each with a :data:`TIMEOUT_S` timeout — a session over
  budget simply asks again on a later tick;
* a failure backs off per session (:data:`BACKOFF_BASE_S` doubling to
  :data:`BACKOFF_MAX_S`), and :data:`GLOBAL_FAILS` failures in a row back off
  every session, so a broken CLI costs a call every few minutes, not a call
  a tick;
* answers persist in ``<config dir>/session-purposes.json``.

No model path (no CLI with a headless mode, the CLI not installed) or the
switch off: purpose is the rule headline, ``purpose_source: "prompt"``. The
switch: ``MINDFLOCK_SESSION_PURPOSES`` (``0``/``1``) wins, else the stored
choice (``PUT /api/session-purposes/settings``), else on exactly when a model
path is available. Nothing here reads, copies or refreshes a login token: the
CLI runs with its own.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import threading
import time
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from backend import task_headline as _th

__all__ = [
    "Inputs",
    "row_fields",
    "build_prompt",
    "clean_purpose",
    "settings",
    "set_enabled",
    "enabled",
    "MAX_CHARS",
]

#: The sentence's ceiling: a rail line on a phone.
MAX_CHARS = 70
#: Each prompt handed to the model is cut to this many characters.
INPUT_CHARS = 600
#: One call's budget: a cold CLI start plus a small model's turn is a few
#: seconds; past this the call is a failure and backs off.
TIMEOUT_S = 45.0
#: Calls started per rolling minute, across all sessions.
MAX_PER_MINUTE = 6
#: Calls running at once (each is a CLI process).
MAX_IN_FLIGHT = 2
#: Per-session backoff after a failure: 60 s, 120 s, 240 s … capped.
BACKOFF_BASE_S = 60.0
BACKOFF_MAX_S = 3600.0
#: Failures in a row (any sessions) after which every session backs off.
GLOBAL_FAILS = 3
#: How long "no model path" is believed before it is checked again.
AVAILABLE_TTL_S = 600.0
#: Entries of sessions not seen for this long are dropped on load.
FORGET_AFTER_S = 7 * 86400.0
#: How often a changed-but-unsaved store (first prompts, seen times) is saved.
FLUSH_EVERY_S = 600.0

_FILE = "session-purposes.json"
_ENV = "MINDFLOCK_SESSION_PURPOSES"


class Inputs(NamedTuple):
    """What a session was asked, raw: each prompt goes through
    :func:`backend.task_headline.task_text` before it is read."""

    title: str = ""
    repo: str = ""
    branch: str = ""
    task: str = ""
    latest: str = ""
    #: When the session was created: a namesake (same title, new session)
    #: starts from nothing instead of inheriting the old one's purpose.
    born: str = ""


class _Entry:
    """One session: ``hash``/``purpose``/``at`` = the inputs answered and
    the answer; ``want`` = the inputs last asked that FAILED, with
    ``fails``/``retry_at`` its backoff; ``first`` = the first meaningful
    prompt seen (the provider only exposes the newest one); ``last`` = the
    latest meaningful prompt, kept while newer prompts say nothing
    ("continue")."""

    __slots__ = (
        "hash",
        "purpose",
        "at",
        "first",
        "want",
        "fails",
        "retry_at",
        "seen",
        "born",
        "last",
    )

    def __init__(self, d: Optional[dict] = None) -> None:
        d = d or {}
        self.hash = str(d.get("hash") or "")
        self.purpose = str(d.get("purpose") or "")
        self.at = _num(d.get("at"))
        self.first = str(d.get("first") or "")
        self.want = str(d.get("want") or "")
        self.born = str(d.get("born") or "")
        self.last = str(d.get("last") or "")
        self.fails = int(_num(d.get("fails")))
        self.retry_at = _num(d.get("retry_at"))
        self.seen = _num(d.get("seen"))

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__slots__}


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------- #
# State (module globals under one lock; the pool runs the calls)
# --------------------------------------------------------------------------- #

_LOCK = threading.Lock()
_ENTRIES: Dict[str, _Entry] = {}
_SETTING: List[Optional[bool]] = [None]  # the stored switch; None = default
_LOADED = [False]
_DIRTY = [False]
_FLUSHED_AT = [0.0]
_IN_FLIGHT: Dict[str, str] = {}  # title -> hash being asked
_CALLS: List[float] = []  # start times inside the rolling minute
_GLOBAL = {"fails": 0, "retry_at": 0.0}
_AVAILABLE: List[Optional[Tuple[bool, float]]] = [None]
_POOL: List[Optional[concurrent.futures.ThreadPoolExecutor]] = [None]

#: ``runner(prompt) -> answer`` — raises on any failure. Replaced in tests.
_RUNNER: Optional[Callable[[str], str]] = None
#: ``() -> bool`` — whether a model path exists. Replaced in tests.
_PROBE: Optional[Callable[[], bool]] = None


def _path() -> str:
    override = os.environ.get("MINDFLOCK_SESSION_PURPOSES_FILE", "").strip()
    if override:
        return override
    from backend.config import config

    return os.path.join(config.GetConfigDir(), _FILE)


def _load_locked() -> None:
    if _LOADED[0]:
        return
    _LOADED[0] = True
    try:
        from backend.fsutil import read_json

        doc = read_json(_path(), None, expect=dict) or {}
    except Exception:  # noqa: BLE001 — a bad file is an empty store
        doc = {}
    stored = doc.get("enabled")
    _SETTING[0] = stored if isinstance(stored, bool) else None
    now = time.time()
    rows = doc.get("sessions") if isinstance(doc.get("sessions"), dict) else {}
    for title, d in rows.items():
        if isinstance(d, dict):
            e = _Entry(d)
            if now - max(e.seen, e.at) <= FORGET_AFTER_S:
                _ENTRIES[str(title)] = e


def _save_locked() -> None:
    doc = {
        "enabled": _SETTING[0],
        "sessions": {t: e.to_dict() for t, e in _ENTRIES.items()},
    }
    _DIRTY[0] = False
    _FLUSHED_AT[0] = time.time()
    try:
        from backend.fsutil import atomic_write_json

        atomic_write_json(_path(), doc, indent=None, newline=False, ensure_ascii=True)
    except Exception:  # noqa: BLE001 — a failed save keeps the old file
        pass


def _reset_for_tests() -> None:
    """Forget everything in memory (the file is the caller's temp path)."""
    pool = _POOL[0]
    if pool is not None:
        pool.shutdown(wait=True)
    with _LOCK:
        _ENTRIES.clear()
        _SETTING[0] = None
        _LOADED[0] = False
        _DIRTY[0] = False
        _FLUSHED_AT[0] = 0.0
        _IN_FLIGHT.clear()
        del _CALLS[:]
        _GLOBAL.update(fails=0, retry_at=0.0)
        _AVAILABLE[0] = None
        _POOL[0] = None


def wait_idle(timeout: float = 10.0) -> bool:
    """Block until no call is running (tests). True when idle."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        with _LOCK:
            if not _IN_FLIGHT:
                return True
        time.sleep(0.01)
    return False


# --------------------------------------------------------------------------- #
# The switch and the model path
# --------------------------------------------------------------------------- #


def available() -> bool:
    """Whether a model path exists: the flock's default CLI (else claude) has
    a headless mode and its binary is installed. Cached
    :data:`AVAILABLE_TTL_S`; a failed call that says the CLI is missing
    clears it early."""
    now = time.time()
    with _LOCK:
        hit = _AVAILABLE[0]
        if hit is not None and now - hit[1] < AVAILABLE_TTL_S:
            return hit[0]
    probe = _PROBE or _model_path_exists
    try:
        ok = bool(probe())
        if _PROBE is None and _guarded():
            ok = False  # a test never starts the real CLI
    except Exception:  # noqa: BLE001
        ok = False
    with _LOCK:
        _AVAILABLE[0] = (ok, now)
    return ok


def enabled() -> bool:
    """The env override, else the stored choice, else :func:`available`."""
    env = os.environ.get(_ENV, "").strip().lower()
    if env in ("0", "off", "false", "no"):
        return False
    with _LOCK:
        _load_locked()
        stored = _SETTING[0]
    if env in ("1", "on", "true", "yes") or stored is True:
        return available()  # on, but there must still be something to ask
    if stored is False:
        return False
    return available()


def settings() -> dict:
    """``GET /api/session-purposes/settings``: ``{"enabled", "setting",
    "available", "env"}`` — the effective switch, the stored choice
    (``null`` = default), whether a model path exists, and the env override
    (``""`` when unset)."""
    with _LOCK:
        _load_locked()
        stored = _SETTING[0]
    return {
        "enabled": enabled(),
        "setting": stored,
        "available": available(),
        "env": os.environ.get(_ENV, "").strip(),
    }


def set_enabled(value: Optional[bool]) -> dict:
    """Store the switch (``None`` = back to the default) and return
    :func:`settings`. Turning it off keeps the written purposes on disk but
    the rows stop showing them."""
    with _LOCK:
        _load_locked()
        _SETTING[0] = value if isinstance(value, bool) else None
        _save_locked()
    return settings()


def _program() -> Tuple[str, str]:
    try:
        from backend.web import server as srv

        default = srv.ENGINE.default_program() or ""
    except Exception:  # noqa: BLE001
        default = ""
    return default, "claude"


def _argv(prompt: str) -> List[str]:
    """The one-shot argv on the CLI's cheapest model: the provider's own
    ``oneshot_argv`` plus its own ``model_launch_args`` for the last rung of
    its ``model_ladder`` (claude: ``--model haiku``). A CLI with no ladder
    runs on its default model."""
    from backend import providers
    from backend.web.core import commit_message as _cm

    default, fallback = _program()
    argv = _cm.pick_argv(prompt, default, fallback, purpose="a session purpose")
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


def _model_path_exists() -> bool:
    try:
        argv = _argv("ping")
    except Exception:  # noqa: BLE001 — CommitMessageError: no headless CLI
        return False
    exe = argv[0] if argv else ""
    return bool(exe) and (os.path.isfile(exe) or shutil.which(exe) is not None)


def _guarded() -> bool:
    """Under pytest (:func:`backend.config.home_guard.active`) the real CLI
    is never run: a test that builds a row without a fake runner gets the
    rule headline, not a model call on the developer's account."""
    try:
        from backend.config import home_guard

        return home_guard.active()
    except Exception:  # noqa: BLE001
        return False


def _run_model(prompt: str) -> str:
    from backend.web.core import commit_message as _cm

    if _guarded():
        raise RuntimeError("the real model is not run under tests")

    argv = _argv(prompt)
    return _cm._ANSI_RE.sub("", _cm._run(argv, _cm.neutral_cwd(), TIMEOUT_S))


# --------------------------------------------------------------------------- #
# Prompt and answer
# --------------------------------------------------------------------------- #


def _cut(text: str, n: int = INPUT_CHARS) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _texts(inputs: Inputs, first: str, last: str = "") -> Tuple[str, str, str]:
    """(task, first, latest) as the model reads them: human text only,
    deduplicated (a session whose first prompt IS its task says it once).
    A latest prompt that says nothing ("continue") leaves ``last``."""
    task = _cut(_th.task_text(inputs.task))
    latest = _cut(_th.task_text(inputs.latest)) or _cut(last)
    first = _cut(first)
    if first in (task, latest):
        first = ""
    if latest == task:
        latest = ""
    return task, first, latest


def _hash(task: str, first: str, latest: str) -> str:
    doc = json.dumps([task, first, latest], ensure_ascii=True)
    return hashlib.sha1(doc.encode("utf-8")).hexdigest()[:16]


def build_prompt(inputs: Inputs, first: str = "", last: str = "") -> str:
    """The one-shot prompt: the rules, then what the session was asked."""
    task, first, latest = _texts(inputs, first, last)
    lines = [
        "You label coding-agent sessions in a list of 20-40 sessions. Write "
        "what THIS session is for, as one plain sentence: at most %d "
        "characters, sentence case, no trailing period, no quotes, no session "
        "name, no 'This session'. Say the goal, not the latest step." % MAX_CHARS,
        "Shape: a verb, then the concrete thing it acts on, then where — e.g. "
        "'Add a password reset flow to the auth service', 'Export invoices "
        "as CSV files'. Name the thing itself: never 'it', 'them', 'this', "
        "'that' or 'things' in place of it; spell out what a short name "
        "means ('Turn the brand colours into design tokens', not 'Colours "
        "as design tokens').",
        "Leave out progress and bookkeeping: no route stop or step numbers "
        "('stop 2 of 3'), no diff stats ('+4 -0'), no branch, ticket or "
        "status words.",
        "Reply with the sentence only.",
        "",
    ]
    for label, value in (
        ("Session name", inputs.title),
        ("Repository", inputs.repo),
        ("Branch", inputs.branch),
        ("Created to", task),
        ("First request", first),
        ("Latest request", latest),
    ):
        if value:
            lines.append("%s: %s" % (label, _cut(value)))
    return "\n".join(lines)


_REFUSAL = re.compile(
    r"^(i |i'm |im |sorry|as an |i can|i cannot|i can't|unfortunately|"
    r"here is|here's|sure|this session|the session|session name)",
    re.I,
)


#: Bookkeeping a model sometimes copies from the list it is shown: a route's
#: "stop 2 of 3: Let CI settle" (to the end of the line) and a diff stat
#: "· +4 −0". The sentence is the goal; these live in the session view.
_STOP_NUMBER = re.compile(r"\s*[·•|,;:\-–—(]?\s*\bstop \d+ of \d+\b.*$", re.I)
_DIFF_STAT = re.compile(r"\s*[·•|,;:(]?\s*\+\d+\s*[−–-]\s*\d+\)?\s*$")

#: A sentence whose object is a bare pronoun ("Split it across workers")
#: says nothing in a list of 40: a failure, so the rule headline stands in.
_PRONOUN_OBJECT = re.compile(r"\b(?:it|them)\b", re.I)


_DANGLING = re.compile(
    r"[\s,;:]+(?:and|or|but|the|a|an|of|to|for|with|by|in|on|at|from|that|"
    r"so|as|into)$",
    re.I,
)


def clean_purpose(raw: str) -> str:
    """The model's answer as a row line, or "" when it is not one: first
    non-empty line, labels/quotes/bullets/trailing period gone, route stop
    numbers and diff stats gone, sentence case, cut at a word to
    :data:`MAX_CHARS`. A refusal, a question, a chatty preamble or a sentence
    about "it" / "them" is "" (a failure, which backs off)."""
    text = ""
    for line in str(raw or "").splitlines():
        if line.strip():
            text = line.strip()
            break
    text = re.sub(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)", "", text)
    text = re.sub(r"^(?:purpose|sentence|answer|label)\s*:\s*", "", text, flags=re.I)
    text = text.strip().strip("\"'`“”‘’*_ ").strip()
    text = re.sub(r"\s+", " ", text)
    # Bookkeeping off the end: "… · stop 2 of 3: Let CI settle · +4 −0".
    for _ in range(3):
        bare = _DIFF_STAT.sub("", _STOP_NUMBER.sub("", text)).strip()
        if bare == text:
            break
        text = bare
    text = re.sub(r"[.\s·•|,;:\-–—]+$", "", text)
    if not text or "?" in text or _REFUSAL.match(text) or len(text) > 3 * MAX_CHARS:
        return ""
    if len(text) > MAX_CHARS:
        cut = text[: MAX_CHARS + 1].rsplit(" ", 1)[0]
        text = re.sub(r"[\s,;:\-–—]+$", "", cut if len(cut) >= 20 else text[:MAX_CHARS])
        # Never end on a joiner: "…cutting the tables and" → "…cutting the tables".
        while True:
            short = _DANGLING.sub("", text)
            if short == text or len(short) < 20:
                break
            text = short
    if _PRONOUN_OBJECT.search(text):
        return ""
    return text[:1].upper() + text[1:]


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #


def row_fields(
    title: str,
    headline: Optional[str],
    inputs: Optional[Inputs] = None,
    schedule: bool = True,
) -> dict:
    """``{"purpose", "purpose_source"}`` for one row — never blocks on a model.

    The written purpose when there is one (``"model"``), else ``headline``
    (``"prompt"``; ``None`` when that is empty too). With ``inputs`` and
    ``schedule``, a session whose meaningful prompts changed since its last
    answer gets ONE background call, budget permitting; the row shows the
    previous purpose until the new one lands."""
    fallback = {"purpose": headline or None, "purpose_source": "prompt"}
    if not title or not enabled():
        return fallback
    now = time.time()
    job = None
    with _LOCK:
        _load_locked()
        e = _ENTRIES.get(title)
        if inputs is not None:
            if e is None or (inputs.born and e.born and e.born != inputs.born):
                e = _ENTRIES[title] = _Entry({"born": inputs.born})
                _DIRTY[0] = True
            elif inputs.born and not e.born:
                e.born = inputs.born
            e.seen = now
            latest = _cut(_th.task_text(inputs.latest))
            if latest and latest != _cut(_th.task_text(inputs.task)):
                if not e.first:
                    e.first = latest  # the first prompt after the creation task
                    _DIRTY[0] = True
                if latest != e.last:
                    e.last = latest
                    _DIRTY[0] = True
            if schedule:
                job = _claim_locked(title, e, inputs, now)
        if _DIRTY[0] and now - _FLUSHED_AT[0] >= FLUSH_EVERY_S:
            _save_locked()
        out = (
            {"purpose": e.purpose, "purpose_source": "model"}
            if e is not None and e.purpose
            else fallback
        )
    if job is not None:
        _submit(*job)
    return out


def _claim_locked(title: str, e: _Entry, inputs: Inputs, now: float) -> Optional[tuple]:
    """The call to start for this session now, or None (already answered for
    these inputs, nothing to read, in flight, backing off, over budget)."""
    task, first, latest = _texts(inputs, e.first, e.last)
    if not (task or first or latest):
        return None  # only machine text so far: the rule headline stands
    h = _hash(task, first, latest)
    if e.hash == h and e.purpose:
        return None  # answered for exactly these prompts
    if e.want == h and e.retry_at > now:
        return None  # these inputs failed: this session's backoff
    if title in _IN_FLIGHT or len(_IN_FLIGHT) >= MAX_IN_FLIGHT:
        return None
    if _GLOBAL["retry_at"] > now:
        return None  # the model keeps failing: everyone waits
    while _CALLS and now - _CALLS[0] >= 60.0:
        _CALLS.pop(0)
    if len(_CALLS) >= MAX_PER_MINUTE:
        return None
    if e.want != h:
        e.fails, e.retry_at = 0, 0.0  # new prompts: a fresh per-session budget
    _CALLS.append(now)
    _IN_FLIGHT[title] = h
    return title, h, build_prompt(inputs, e.first, e.last)


def _submit(title: str, h: str, prompt: str) -> None:
    with _LOCK:
        pool = _POOL[0]
        if pool is None:
            pool = _POOL[0] = concurrent.futures.ThreadPoolExecutor(
                max_workers=MAX_IN_FLIGHT, thread_name_prefix="session-purpose"
            )
    try:
        pool.submit(_work, title, h, prompt)
    except RuntimeError:  # interpreter shutting down
        with _LOCK:
            _IN_FLIGHT.pop(title, None)


def _work(title: str, h: str, prompt: str) -> None:
    runner = _RUNNER or _run_model
    try:
        purpose = clean_purpose(runner(prompt))
        err = None if purpose else "no usable answer"
    except Exception as exc:  # noqa: BLE001 — every failure backs off
        purpose, err = "", str(exc) or exc.__class__.__name__
    now = time.time()
    with _LOCK:
        _IN_FLIGHT.pop(title, None)
        e = _ENTRIES.get(title)
        if e is None:
            e = _ENTRIES[title] = _Entry()
        if purpose:
            e.hash, e.purpose, e.at = h, purpose, now
            e.want, e.fails, e.retry_at = "", 0, 0.0
            _GLOBAL.update(fails=0, retry_at=0.0)
        else:
            # The old purpose (if any) stays shown; these inputs back off.
            if e.want != h:
                e.want, e.fails = h, 0
            e.fails += 1
            e.retry_at = now + min(BACKOFF_BASE_S * (2 ** (e.fails - 1)), BACKOFF_MAX_S)
            _GLOBAL["fails"] += 1
            if _GLOBAL["fails"] >= GLOBAL_FAILS:
                over = _GLOBAL["fails"] - GLOBAL_FAILS
                _GLOBAL["retry_at"] = now + min(
                    BACKOFF_BASE_S * (2**over), BACKOFF_MAX_S
                )
            if err and ("not installed" in err or "headless mode" in err):
                _AVAILABLE[0] = (False, now)
        _save_locked()


def forget(title: str) -> None:
    """Drop one session's purpose (a removed session; a namesake starts
    fresh)."""
    with _LOCK:
        _load_locked()
        if _ENTRIES.pop(title, None) is not None:
            _DIRTY[0] = True
