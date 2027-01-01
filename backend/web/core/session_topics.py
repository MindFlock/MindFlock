"""What each session is about, and how well a prompt fits it.

A person thinks "the one where I asked about the header", not "csv-export".
So the router keeps, per session (open, asleep, and closed for
:data:`KEEP_DAYS` days), a small bounded record of what came up there:

``{"words": {stem: [times, at]}, "said": {stem: [times, at]},
"asked": [[at, "csv header wrong order"]], "files": {path: [op, times, at]},
"pr": [number, title], "at"}``

* the person's own prompts to it, as WORDS (the content words, and a gist of
  the first few as typed); never the text, never a secret (core.feedback's
  ``scrub`` runs first and key-like tokens are dropped);
* what the agent said it did when a turn ended (``said``), as words too;
* the files it changed (``e``) or read (``r``) most, from the tool feed the
  hooks already write (core.code_map ``read_feed``);
* its pull request, from its row. (Its branch, computer, team and state
  are on the row already; to-dos and tickets were tried and moved nothing.)

It is updated when a turn ends (``session.turn_ended`` on the event bus;
never a poll), renamed with its session (core.rename_stores), kept
:data:`KEEP_DAYS` days when it is closed and dropped when it is deleted.
Bounded: :data:`WORDS_MAX` common and :data:`RARE_MAX` rare words of each
kind, :data:`ASKED_MAX` gists, :data:`FILES_MAX` files a session,
:data:`RECORDS_MAX` sessions, in memory and in
``<config dir>/session_topics.json`` (``$MINDFLOCK_TOPICS_FILE`` in tests).
Another computer's server sends its records inside the rows it serves over
the device link (``topics``); a row without one (an older server) is scored
on its title, task line, branch and last reply, as before.

The same file keeps the person's corrections (:func:`learn`): a prompt moved
from one session to another, "start new anyway", a hint closed. Each is a
small signal on the words of that prompt for those sessions, bounded
(:data:`SIGNALS_MAX`) and cleared with Recently sent.

:func:`rank` is the one scorer behind ``POST /api/router/fits``,
``/elsewhere``, Dispatch's split and the top box (core.prompt_router): rare
words over common ones, files and symbols named, the PR number, recency,
"it / that / also / again" as a sign of the session in focus, a typo-tolerant
match, the person's corrections. Its ``why`` is a fact from the record. No
model, no network, no text logged.
"""

from __future__ import annotations

import atexit
import contextlib
import contextvars
import difflib
import math
import os
import re
import threading
import time
from typing import Dict, Iterable, List, Optional, Tuple

from backend.web.core import repo_guess as _rg

KEEP_DAYS = 14
#: Common words (in more than :data:`COMMON_SHARE` of the records) go first;
#: rare ones (a file, a feature, an error, a name) are kept for the session's
#: life, up to :data:`RARE_MAX`. The same for what the agent said. Every word
#: fades with age (``_recent``): an old rare word kept at full weight beat
#: the session in focus with 40 sessions open (the replay's last 30 days,
#: follow-ups 71% right first against 78% fading; seen after that part was
#: scored, so it is no longer untouched).
#: As large as still answers in about 20 ms for 30 full sessions (the bar is
#: 50 ms: tests/unit/test_session_topics.py).
WORDS_MAX = 120
RARE_MAX = 400
COMMON_SHARE = 0.15
ASKED_MAX = 20
GIST_WORDS = 6
SAID_CHARS = 2000
FILES_MAX = 30
RECORDS_MAX = 300
SIGNALS_MAX = 400
#: A pick this strong, this far ahead, with two facts behind it: "yes".
SURE_MIN = 3.0
SURE_AHEAD = 1.7
#: ...or this far ahead by evidence alone, recency left out: a session used
#: lately leads a tie, never a clear fit's lead.
SURE_AHEAD_EVIDENCE = 2.0
#: A runner-up fitting at least this share as well as the top one is its
#: twin: then the top one must have facts of its own to be sure.
TWIN_SHARE = 0.6
#: ...or half as well, when it fits by its own name or task line (report-csv
#: for "that csv thing", beside export-csv).
TWIN_SHARE_NAMED = 0.5
#: Below this the words fit no session: new work, or ask.
LIKELY_MIN = 1.5
#: One word only one session has is worth this much at most: a pick needs
#: two facts, or one file, PR or name, to be sure.
IDF_MAX = 2.0
#: A session used lately leads a tie: this much, halving every few hours.
RECENT_WEIGHT = 1.0
RECENT_HALF_H = 3.0
#: What each fact is worth, before the word's rarity: a word of the
#: session's name or task line, of its last reply, of the gist of a prompt
#: the person typed there, any word of those prompts, a file it changed
#: (named in the prompt) and a word of that file's path, its PR's number;
#: ``typo``: a word one slip away from one of those; ``here``: the session
#: in focus. Each one earns its place on the replay (scripts/qa/
#: router_replay.py); branch words, the project's name, the PR's title, the
#: to-dos and "also / it" as a bonus moved nothing, and went.
W = {
    "name": 1.0,
    "task": 1.0,
    "reply": 0.5,
    "asked": 1.1,
    "words": 1.0,
    "file": 3.0,
    "file_words": 0.8,
    "pr": 4.0,
    "typo": 0.8,
    "here": 0.8,
    "said": 0.5,
}

_FileName = "session_topics.json"
_LOCK = threading.Lock()
_DATA: Optional[dict] = None
#: Each record's changes, counted (:func:`doc_of` builds a row's doc again
#: when its record's count moves), and the store's reloads.
_REC_GEN: Dict[str, int] = {}
_GEN = [0]
#: How many records each word went into, and how many records there are:
#: what makes a word common (:func:`common`). Rebuilt when the file loads.
_DF: Dict[str, int] = {}
_NRECS = [0]


# --------------------------------------------------------------------------- #
# Words
# --------------------------------------------------------------------------- #
#: Words that say nothing about which work it is (stems).
WEAK = frozenset(_rg._stem(w) for w in """
    write rewrite create run rerun check review improve implement support handle
    show build make add remove clean tidy bump test tests bug bugs code doc docs
    small quick simple better proper today tonight tomorrow error errors fix
    fixes change changes update file files work working broken break still again
    look need want get got lot thing things stuff issue issues problem problems
    help start new old one ones some time times please thank thanks good great
    nice right wrong done yes yeah okay sure maybe also now then just think try
    see can could would should will mean said say tell ask know going let
    open close push pull merge commit pass fail fails failing left right last
    first next end top bottom same different everything something
    status progress long taking slow far going doing happening
    set setup per include instead much too way app site
    """.split())
#: Words a session's name often holds without saying what it works on
#: ("docs-refresh", "rate-limit-plan"): from the name alone they say nothing;
#: in its task they count.
GENERIC_TITLE_WORDS = frozenset(_rg._stem(w) for w in """
    refresh update updates polish plan plans report notes note cleanup fix
    fixes tweak tweaks misc stuff spike wip followup
    """.split())
_KEYISH_RE = re.compile(r"^(?=.*\d)[a-z0-9]{20,}$")
_FILE_RE = re.compile(
    r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+\.[A-Za-z][A-Za-z0-9]{0,6})(?![\w/])"
)
_SYMBOL_RE = re.compile(r"\b([A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+|[a-z]+_[a-z_]+)\b")
_PR_RE = re.compile(r"(?:\bpr\s*#?\s*|#)(\d{1,6})\b", re.I)
#: A prompt that opens like this goes on with what is in focus.
_GOES_ON_RE = re.compile(
    r"^\s*(?:it|its|it's|that|this|those|these|they|also|and|plus|again|now|ok|"
    r"okay|yes|yeah|yep|no|nope|sure|still|same|then|so|but|great|nice|perfect|"
    r"cool|thanks|go|do|keep|commit|push|merge|continue|try|run|what|whats|"
    r"how|why|can|could|did|does|is|are)\b",
    re.I,
)
_POINTS_RE = re.compile(r"\b(?:it|again|also|same|still|too)\b", re.I)
_MAKES_RE = re.compile(
    r"^\s*(?:please\s+)?(?:add|create|write|build|make|set up|setup|implement|draft|design|start)\s+(?:a|an|another|new|some)\b",
    re.I,
)


def _scrub(text: str) -> str:
    try:
        from backend.web.core import feedback

        return feedback.scrub(text)[0]
    except Exception:  # noqa: BLE001 — words only, below
        return str(text or "")


#: Short forms people type for a word a session knows in full ("8 min").
_SAME_WORD = {"min": "minute", "mins": "minute", "sec": "second", "secs": "second"}
#: Two-letter words that are no name ("of", "to"): any other two letters a
#: session's name holds ("ci" in gpu-ci, "ui" in admin-ui) is a key.
_NOT_SHORT_NAMES = frozenset(
    "of to in on at is it an my me up do go no so or as be by we us if am "
    "he ok vs".split()
)
_SHORT_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2})(?![A-Za-z0-9])")


def terms(text: str) -> List[str]:
    """The content words of ``text``, stemmed, no key-like tokens."""
    return [
        _SAME_WORD.get(w, w) for w in _rg.words(text or "") if not _KEYISH_RE.match(w)
    ]


def _short_names(text: str) -> List[str]:
    """``name2:`` keys for the two-letter words of ``text`` ("ci")."""
    return [
        "name2:" + m.group(1).lower()
        for m in _SHORT_RE.finditer(text or "")
        if m.group(1).lower() not in _NOT_SHORT_NAMES
    ]


def _file_keys(path: str) -> List[str]:
    base = re.split(r"[\\/]", str(path or ""))[-1].lower()
    stem = base.rsplit(".", 1)[0]
    return [k for k in {base, stem} if len(k) >= 3]


def _gist(text: str) -> str:
    """The first :data:`GIST_WORDS` content words as typed, lower-cased."""
    out = []
    for raw in _rg._WORD_RE.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")):
        w = raw.lower()
        if len(w) < 3 or w in _rg.STOPWORDS or _KEYISH_RE.match(w):
            continue
        if _rg._stem(w) in WEAK:
            continue
        if w not in out:
            out.append(w)
        if len(out) >= GIST_WORDS:
            break
    return " ".join(out)


# --------------------------------------------------------------------------- #
# A record
# --------------------------------------------------------------------------- #
def blank() -> dict:
    return {"words": {}, "asked": [], "files": {}, "at": 0.0}


def common(w: str) -> bool:
    """Whether ``w`` is in more than :data:`COMMON_SHARE` of the records."""
    return _DF.get(w, 0) > max(3, COMMON_SHARE * _NRECS[0])


def _count(rec: dict, w: str) -> None:
    if not (rec.get("words") or rec.get("said")):
        _NRECS[0] += 1
    if w not in (rec.get("words") or {}) and w not in (rec.get("said") or {}):
        _DF[w] = _DF.get(w, 0) + 1


def _keep(words: dict) -> dict:
    """At most :data:`WORDS_MAX` common words, the newest, and
    :data:`RARE_MAX` rare ones, the newest."""
    if len(words) <= WORDS_MAX:
        return words
    rare = [kv for kv in words.items() if not common(kv[0])]
    usual = [kv for kv in words.items() if common(kv[0])]
    if len(rare) <= RARE_MAX and len(usual) <= WORDS_MAX:
        return words
    newest = lambda kv: (-kv[1][1], -kv[1][0])  # noqa: E731
    return dict(
        sorted(rare, key=newest)[:RARE_MAX] + sorted(usual, key=newest)[:WORDS_MAX]
    )


def _note_words(rec: dict, key: str, text: str, at: float) -> None:
    words = rec.setdefault(key, {})
    for w in set(terms(text)):
        _count(rec, w)
        n = words.get(w, [0, 0])[0]
        words[w] = [n + 1, at]
    rec[key] = _keep(words)


def note_prompt(rec: dict, text: str, at: float) -> dict:
    """The person's prompt ``text`` at ``at``, as words and a gist."""
    clean = _scrub(text)
    _note_words(rec, "words", clean, at)
    gist = _gist(clean)
    if gist:
        asked = [a for a in rec.setdefault("asked", []) if a[1] != gist]
        asked.append([at, gist])
        rec["asked"] = asked[-ASKED_MAX:]
    rec["at"] = max(float(rec.get("at") or 0), at)
    return rec


def note_said(rec: dict, text: str, at: float) -> dict:
    """What the agent said it did when its turn ended, as words (the end of
    it: :data:`SAID_CHARS`)."""
    clean = _scrub(str(text or "")[-SAID_CHARS:])
    _note_words(rec, "said", clean, at)
    rec["at"] = max(float(rec.get("at") or 0), at)
    return rec


def note_file(rec: dict, op: str, path: str, at: float) -> dict:
    """A file the session changed (``op`` "e") or read ("r")."""
    path = _scrub(str(path or "")).strip()
    if not path:
        return rec
    files = rec.setdefault("files", {})
    old = files.get(path) or ["r", 0, 0]
    files[path] = ["e" if "e" in (op[:1], old[0]) else "r", old[1] + 1, at]
    if len(files) > FILES_MAX:
        keep = sorted(
            files.items(), key=lambda kv: (kv[1][0] != "e", -kv[1][2], -kv[1][1])
        )[:FILES_MAX]
        rec["files"] = dict(keep)
    return rec


def note_pr(rec: dict, number, title: str = "") -> dict:
    """Its pull request: number and title."""
    if str(number or "").isdigit():
        rec["pr"] = [int(number), _scrub(str(title or ""))[:120]]
    return rec


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    env = os.environ.get("MINDFLOCK_TOPICS_FILE")
    if env:
        return env
    from backend.config.config import GetConfigDir

    return os.path.join(GetConfigDir(), _FileName)


def _load() -> dict:
    global _DATA
    if _DATA is None:
        data = {}
        try:
            from backend.fsutil import read_json

            data = read_json(store_path()) or {}
        except Exception:  # noqa: BLE001 — a lost file is an empty memory
            data = {}
        if not isinstance(data, dict):
            data = {}
        _GEN[0] += 1
        data.setdefault("records", {})
        data.setdefault("signals", {})
        data.setdefault("picks", [])
        _DATA = data
        _DF.clear()
        _NRECS[0] = 0
        for r in data["records"].values():
            seen = set(r.get("words") or {}) | set(r.get("said") or {})
            _NRECS[0] += bool(seen)
            for w in seen:
                _DF[w] = _DF.get(w, 0) + 1
    return _DATA


#: The store is written at most this often (seconds). Every send and every
#: turn's end changes it, and the whole file (two hundred records, tens of
#: thousands of words: about 1.5 MB) was serialised each time under
#: :data:`_LOCK`, the lock every preview reads under (test_router_scale:
#: 68 of its 110 s; past 300 s on a slow runner). A change waits at most
#: this long on disk; memory is a help, never a failure.
SAVE_EVERY_S = 2.0
#: The write waiting for its turn: ``{"timer", "path"}``; and when the last
#: write was (monotonic). Never yet: long ago, so the first change is written
#: at once. Not 0: the monotonic clock counts from the machine's start, and a
#: machine (a CI runner) started less than :data:`SAVE_EVERY_S` ago held even
#: the first change back.
_PENDING: dict = {"timer": None, "path": None}
_LAST_WRITE = [float("-inf")]


def _write(path: str) -> None:
    """Write the store to ``path`` now (``_LOCK`` held)."""
    _LAST_WRITE[0] = time.monotonic()
    try:
        from backend.config.home_guard import guard
        from backend.fsutil import atomic_write_json

        guard(path)
        atomic_write_json(path, _load())
    except Exception:  # noqa: BLE001 — memory is a help, never a failure
        pass


def _flush_locked() -> None:
    """The waiting write, now (``_LOCK`` held)."""
    timer, path = _PENDING["timer"], _PENDING["path"]
    _PENDING["timer"] = _PENDING["path"] = None
    if timer is not None:
        timer.cancel()
    if path:
        _write(path)


def flush() -> None:
    """Write a change still waiting for its turn (at exit, before a reset)."""
    with _LOCK:
        _flush_locked()


def _on_timer() -> None:
    with _LOCK:
        if _PENDING["timer"] is not None:
            _PENDING["timer"] = None
            path = _PENDING["path"]
            _PENDING["path"] = None
            if path:
                _write(path)


def _save(at_once: bool = False) -> None:
    """Write the store: at most every :data:`SAVE_EVERY_S` for the derived
    words a send or a turn adds (a burst of sends is one write), but ``at_once``
    for what a person did and the index can't read back — a correction, a
    pick, a rename, a removal (a crash in those 2 s would lose it)."""
    data = _load()
    now = time.time()
    recs = data["records"]
    for t in [
        t
        for t, r in recs.items()
        if r.get("closed_at") and now - float(r["closed_at"]) > KEEP_DAYS * 86400
    ]:
        recs.pop(t, None)
    if len(recs) > RECORDS_MAX:
        keep = sorted(recs.items(), key=lambda kv: -float(kv[1].get("at") or 0))
        data["records"] = dict(keep[:RECORDS_MAX])
    path = store_path()
    if path == os.devnull:
        return
    if _PENDING["path"] and _PENDING["path"] != path:
        _flush_locked()  # another store (a test's): the old one first
    if at_once:
        # Whatever waits goes with it: one write.
        timer = _PENDING["timer"]
        _PENDING["timer"] = _PENDING["path"] = None
        if timer is not None:
            timer.cancel()
        _write(path)
        return
    wait = SAVE_EVERY_S - (time.monotonic() - _LAST_WRITE[0])
    if wait <= 0 and _PENDING["timer"] is None:
        _write(path)
        return
    _PENDING["path"] = path
    if _PENDING["timer"] is None:
        t = threading.Timer(max(wait, 0.05), _on_timer)
        t.daemon = True
        _PENDING["timer"] = t
        t.start()


def reset() -> None:
    """Forget what was loaded (tests)."""
    global _DATA
    with _LOCK:
        _flush_locked()
        _LAST_WRITE[0] = float("-inf")
        _DATA = None
        _DF.clear()
        _NRECS[0] = 0
        _GEN[0] += 1
        _DOCS.clear()
        _INDEX.clear()


def record(title: str) -> Optional[dict]:
    """The record of the session called ``title`` here, or None."""
    with _LOCK:
        r = _load()["records"].get(str(title or ""))
        return dict(r) if r else None


def update(title: str, fn) -> dict:
    """``fn(record)`` under the lock, then saved. Returns the record."""
    title = str(title or "")
    with _LOCK:
        recs = _load()["records"]
        rec = recs.get(title) or blank()
        rec.pop("closed_at", None)
        fn(rec)
        recs[title] = rec
        _REC_GEN[title] = _REC_GEN.get(title, 0) + 1
        _save()
        return dict(rec)


#: Most former names one record keeps (newest kept).
WAS_MAX = 8


def rename_session(old: str, new: str) -> None:
    """The record follows the session's new title, and keeps the old one in
    ``was`` for as long as the record lives: an old name keeps reaching the
    session for good (the lead's ruling, brief w155)."""
    with _LOCK:
        data = _load()
        _REC_GEN[old] = _REC_GEN.get(old, 0) + 1
        _REC_GEN[new] = _REC_GEN.get(new, 0) + 1
        if old in data["records"]:
            rec = data["records"][new] = data["records"].pop(old)
            was = [w for w in (rec.get("was") or []) if w not in (old, new)]
            rec["was"] = (was + [old])[-WAS_MAX:]
        sig = data["signals"]
        for k in [k for k in sig if k.split("\t", 1)[0] == old]:
            sig[new + "\t" + k.split("\t", 1)[1]] = sig.pop(k)
        _save(at_once=True)


def on_removed(title: str, kept: Optional[bool] = None) -> None:
    """A session left: closed, its record stays :data:`KEEP_DAYS` days (a
    follow-up reopens it); deleted, it goes."""
    if kept is None:
        try:
            from backend.web.core import session_removal

            kept = session_removal._closed_just_now(title)
        except Exception:  # noqa: BLE001
            kept = True
    with _LOCK:
        recs = _load()["records"]
        if title not in recs:
            return
        if kept:
            recs[title]["closed_at"] = time.time()
        else:
            recs.pop(title, None)
        _save(at_once=True)


def attach(rows: Iterable) -> List[dict]:
    """``rows`` (this computer's) as copies carrying ``topics``: what the
    device link sends, so another computer's router knows them too."""
    with _LOCK:
        recs = _load()["records"]
        out = []
        for r in rows or []:
            if (
                isinstance(r, dict)
                and r.get("title") in recs
                and "::" not in str(r["title"])
            ):
                r = dict(r, topics=recs[r["title"]])
            out.append(r)
        return out


def facts(row: dict, now: Optional[float] = None) -> dict:
    """What the model step is told of ``row``'s record (words, never text):
    what the person asked there lately, the files it changed most, its PR."""
    t = _topics_of(row)
    now = time.time() if now is None else now
    out = {}
    asked = ["%s (%s)" % (g, _ago(at, now)) for at, g in (t.get("asked") or [])[-3:]]
    if asked:
        out["you_asked"] = asked
    files = sorted(
        (t.get("files") or {}).items(), key=lambda kv: (kv[1][0] != "e", -kv[1][1])
    )
    if files:
        out["files"] = [p for p, _v in files[:5]]
    if t.get("pr"):
        out["pr"] = "#%s %s" % tuple(t["pr"][:2])
    return out


def without(rows: Iterable) -> List[dict]:
    """``rows`` with no ``topics`` (what a browser gets: the records of
    another computer's sessions came over the device link for the router
    only)."""
    return [
        (
            {k: v for k, v in r.items() if k != "topics"}
            if isinstance(r, dict) and "topics" in r
            else r
        )
        for r in rows or []
    ]


def _linked() -> Dict[str, dict]:
    """``{"<device>::<title>": record}`` from the linked computers' last
    session lists (core.remote's cache: no network)."""
    try:
        from backend.web.core import remote

        return {
            str(r.get("title")): r["topics"]
            for r in remote.merged_instances()
            if isinstance(r.get("topics"), dict)
        }
    except Exception:  # noqa: BLE001 — none known: today's facts
        return {}


# --------------------------------------------------------------------------- #
# Updating when a turn ends
# --------------------------------------------------------------------------- #
_UNSUB = None
_FEED_SEEN: Dict[str, float] = {}


def refresh(title: str, now: Optional[float] = None) -> None:
    """Read what the server already has for ``title`` after a turn: its last
    prompt, the tool feed since the last read, its row's branch and PR."""
    from backend.web import server as srv
    from backend.web.core import code_map
    from backend.session import tmux

    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        return
    now = time.time() if now is None else now
    prompt = said = None
    try:
        prompt = srv._session_last_prompt_full_cached(inst)
    except Exception:  # noqa: BLE001
        prompt = None
    try:
        said = srv._session_last_turn_cached(inst)
    except Exception:  # noqa: BLE001
        said = None
    since = _FEED_SEEN.get(title, 0.0)
    feed = code_map.read_feed(
        tmux.to_mindflock_tmux_name(title), since=since, limit=300
    )
    if feed:
        _FEED_SEEN[title] = float(feed[-1].get("ts") or since)
    wt = str(getattr(inst, "Path", "") or "")
    row = next(
        (r for r in srv._events.sessions_snapshot() if r.get("title") == title), {}
    )

    def fill(rec: dict) -> None:
        if prompt and rec.get("last_prompt") != hash(prompt):
            note_prompt(rec, prompt, now)
            rec["last_prompt"] = hash(prompt)
        if said and rec.get("last_said") != hash(said):
            note_said(rec, said, now)
            rec["last_said"] = hash(said)
        for f in feed:
            at = float(f.get("ts") or now)
            for op, key in (("e", "writes"), ("r", "reads")):
                for p in f.get(key) or []:
                    rel = code_map._rel_in_wt(p, wt) if wt else None
                    if rel:
                        note_file(rec, op, rel, at)
        m = re.search(r"/pull/(\d+)", str(row.get("pr_url") or ""))
        if m:
            note_pr(rec, m.group(1), row.get("pr_title") or "")

    update(title, fill)


def _on_event(env: dict) -> None:
    try:
        if env.get("event") != "session.turn_ended":
            return
        title = str(env.get("session") or "")
        if title and "::" not in title:
            threading.Thread(
                target=_refresh_quietly, args=(title,), daemon=True, name="topics"
            ).start()
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


def _refresh_quietly(title: str) -> None:
    try:
        refresh(title)
    except Exception:  # noqa: BLE001 — memory is a help, never a failure
        pass


def subscribe() -> None:
    """Tap the bus (idempotent). The lifespan calls it."""
    global _UNSUB
    if _UNSUB is None:
        from backend.web.core import events

        _UNSUB = events.BUS.subscribe(_on_event)


# --------------------------------------------------------------------------- #
# Corrections the person makes
# --------------------------------------------------------------------------- #
SIGNAL_STEP = 0.6
SIGNAL_CAP = 2.0


def learn(text: str, away: str = "", to: str = "") -> None:
    """A correction: ``text`` did not belong in ``away`` (Change, Move, a
    hint closed, "start new anyway") and did in ``to``. Each telling word of
    it weighs a little less for ``away`` and more for ``to`` next time."""
    ws = [w for w in set(terms(_scrub(text))) if w not in WEAK][:12]
    if not ws or not (away or to):
        return
    with _LOCK:
        sig = _load()["signals"]
        for w in ws:
            for title, step in ((away, -SIGNAL_STEP), (to, SIGNAL_STEP)):
                if not title:
                    continue
                k = "%s\t%s" % (title, w)
                v = max(-SIGNAL_CAP, min(SIGNAL_CAP, float(sig.get(k, 0)) + step))
                sig.pop(k, None)
                sig[k] = v  # newest last: the oldest go first
        while len(sig) > SIGNALS_MAX:
            sig.pop(next(iter(sig)))
        _save(at_once=True)


#: Picks remembered (a question answered by hand), newest last, at most
#: this many and for this long: the same doubt is not asked twice.
PICKS_MAX = 200
PICK_DAYS = 30.0


def _pick_terms(text: str) -> List[str]:
    return sorted({w for w in terms(_scrub(text)) if w not in WEAK})[:12]


def _same_doubt(mine: List[str], theirs: List[str]) -> bool:
    """Two questions' telling words are one doubt: they share one at least,
    and half of the shorter's ("that csv thing is slow" and "the csv thing
    again": csv)."""
    a, b = set(mine), set(theirs)
    common = a & b
    return bool(common) and len(common) * 2 >= min(len(a), len(b))


def remember_pick(
    text: str, offered: List[str], picked: str, now: Optional[float] = None
) -> None:
    """A question answered by hand: ``text`` was held with ``offered`` (its
    places, as :func:`place_key` names them, best first) and the person
    picked ``picked``. The same doubt again (:func:`picked_before`) goes
    where they picked, unasked. A later pick of the same doubt replaces it."""
    ws = _pick_terms(text)
    offered = [o for o in offered if o][:4]
    if not ws or not picked or picked not in offered or len(offered) < 2:
        return
    now = time.time() if now is None else now
    with _LOCK:
        picks = _load()["picks"]
        picks[:] = [
            p
            for p in picks
            if not (
                set(p.get("offered") or ()) == set(offered)
                and _same_doubt(ws, p.get("terms") or [])
            )
        ]
        picks.append({"terms": ws, "offered": offered, "pick": picked, "at": now})
        del picks[: max(0, len(picks) - PICKS_MAX)]
        _save(at_once=True)


def picked_before(
    text: str, offered: List[str], now: Optional[float] = None
) -> Optional[dict]:
    """The pick a person made for the same doubt before → ``{"pick", "at"}``,
    or None. The same doubt: its pick and the place it was preferred over
    (the first other one offered then) are both offered now, and the words
    are one doubt (:func:`_same_doubt`). Newest first; older than
    :data:`PICK_DAYS`, forgotten."""
    ws = _pick_terms(text)
    if not ws or len(offered) < 2:
        return None
    now = time.time() if now is None else now
    here = set(o for o in offered if o)
    with _LOCK:
        picks = list(_load()["picks"])
    for p in reversed(picks):
        if now - float(p.get("at") or 0) > PICK_DAYS * 86400:
            continue
        pick = str(p.get("pick") or "")
        over = next((o for o in p.get("offered") or [] if o != pick), "")
        if pick in here and over in here and _same_doubt(ws, p.get("terms") or []):
            return {"pick": pick, "at": float(p.get("at") or 0)}
    return None


def clear_picks() -> None:
    with _LOCK:
        _load()["picks"] = []
        _save(at_once=True)


def place_key(place: Optional[dict]) -> str:
    """A place as a pick names it: ``s:<title>`` for a session, ``new:<repo
    path>@<computer>`` for new work, its kind otherwise."""
    if not isinstance(place, dict):
        return ""
    kind = str(place.get("kind") or "")
    if kind == "session":
        return "s:" + str(place.get("title") or "")
    if kind == "new":
        return "new:%s@%s" % (
            place.get("repo_path") or place.get("repo_name") or "",
            place.get("device") or "",
        )
    return kind


def clear_signals() -> None:
    with _LOCK:
        _load()["signals"] = {}
        _save(at_once=True)


def signals() -> Dict[str, float]:
    with _LOCK:
        return dict(_load()["signals"])


# --------------------------------------------------------------------------- #
# The scorer
# --------------------------------------------------------------------------- #
_CTX: contextvars.ContextVar = contextvars.ContextVar("topics_ctx", default=None)


@contextlib.contextmanager
def context(
    here: str = "",
    now: Optional[float] = None,
    signals_: Optional[dict] = None,
    sent_at: Optional[float] = None,
    sent_text: str = "",
    recent: Optional[List[str]] = None,
    words: bool = True,
    sent_started: bool = False,
):
    """Who is in focus and what time it is, for every :func:`rank` inside
    (Dispatch's split passes them through many helpers). ``sent_at``: the
    focus is not the session on screen but the one the person's last
    message went to, this long ago (a follow-up goes where that went).
    ``sent_started``: that last message started the session (its first
    task). ``words=False``: no session fits by shared words (:func:`rank` is
    empty): while Home talks to one session, words never take a line
    elsewhere, so they are not worked out."""
    tok = _CTX.set(
        {
            "here": here or "",
            "now": now,
            "signals": signals_,
            "sent_at": sent_at,
            "sent_text": sent_text or "",
            "recent": list(recent or []),
            "words": bool(words),
            "sent_started": bool(sent_started),
        }
    )
    try:
        yield
    finally:
        _CTX.reset(tok)


def here_now() -> str:
    c = _CTX.get()
    return (c or {}).get("here") or ""


def recent_now() -> List[str]:
    """The sessions the person's messages went to lately, newest first
    (``context(recent=)``): the first places a question with no clue offers."""
    c = _CTX.get()
    return list((c or {}).get("recent") or [])


def sent_text_now() -> str:
    """The words of that last message (``context(sent_text=)``), or ""."""
    c = _CTX.get()
    return str((c or {}).get("sent_text") or "")


def sent_started_now() -> bool:
    """Whether that last message started the session it went to
    (``context(sent_started=)``): its first task, nothing sent since."""
    c = _CTX.get()
    return bool((c or {}).get("sent_started"))


def now_now() -> float:
    """The context's clock (``context(now=)``), else the time now."""
    c = _CTX.get()
    at = (c or {}).get("now")
    return float(at) if at else time.time()


def sent_at_now() -> Optional[float]:
    """When the last message went to the session in focus, when that (not
    the screen) is what put it in focus; None otherwise."""
    c = _CTX.get()
    at = (c or {}).get("sent_at")
    return float(at) if at else None


def _ago(at: float, now: float) -> str:
    secs = max(0, int(now - float(at or 0)))
    if secs < 120:
        return "just now"
    if secs < 7200:
        return "%d min ago" % (secs // 60)
    if secs < 2 * 86400:
        return "%d h ago" % (secs // 3600)
    return "%d days ago" % (secs // 86400)


def _recent(at: float, now: float, half_h: float = 12.0) -> float:
    if not at:
        return 0.5
    return 0.5 + 0.5 * math.exp(-max(0.0, now - float(at)) / (half_h * 3600))


def _put(
    doc: dict,
    key: str,
    weight: float,
    fact: tuple,
    at: Optional[float] = None,
    now: float = 0.0,
) -> None:
    """``doc[key] = (weight, fact, at)``, the strongest fact kept. ``at``:
    when it was said, for how far it has faded with age (:func:`faded`);
    None for what never fades (a name, a task)."""
    old = doc.get(key)
    if old is None or weight * faded(at, now) > old[0] * faded(old[2], now):
        doc[key] = (weight, fact, at)


def faded(at: Optional[float], now: float) -> float:
    """How much of a doc entry's weight is left at ``now`` (1: all)."""
    return 1.0 if at is None else _recent(at, now)


def _name_of(row: dict) -> str:
    return str(row.get("name") or str(row.get("title") or "").split("::")[-1])


def _topics_of(row: dict, linked: Optional[dict] = None) -> dict:
    """``row``'s record: carried on it, else this computer's store, else
    (``linked``) what its own computer sent over the device link. A row
    from a server that sends none: {} (its title, task and reply still
    count)."""
    t = row.get("topics")
    if isinstance(t, dict):
        return t
    title = str(row.get("title") or "")
    if title and "::" not in title and not row.get("device"):
        with _LOCK:
            return _load()["records"].get(title) or {}
    return (linked or {}).get(title) or {}


def former_names(row: dict, linked: Optional[dict] = None) -> List[str]:
    """The names ``row``'s session had before (its record's ``was``, and the
    server's ``renamed_from`` while it lists one), newest last."""
    out: List[str] = []
    for w in list(_topics_of(row, linked).get("was") or []) + list(
        row.get("renamed_from") or []
    ):
        w = str(w or "").split("::")[-1]
        if w and w not in out and w != _name_of(row):
            out.append(w)
    return out


#: Docs built, kept across typed lines (the preview asks at every pause,
#: over every session): ``key → (record, doc)``.
_DOCS: Dict[tuple, tuple] = {}
DOCS_MAX = 4096
#: A row with no record: one empty one, so its doc is kept too.
_NO_RECORD: dict = {}


def doc_of(row: dict, now: float, linked: Optional[dict] = None) -> dict:
    """``{term: (weight, fact, at)}``: what ``row`` is known by. Built once
    while the row's own fields and its record stay the same (how far a word
    has faded is read at ranking, :func:`faded`): rebuilding every
    session's doc for every typed line was most of a line's time with 200
    sessions."""
    # Within one typed line the same row is ranked many times: by itself.
    c = _CTX.get()
    near = c.setdefault("_docs", {}) if c is not None else None
    if near is not None:
        got = near.get(id(row))
        if got is not None and got[0] is row:
            return got[1]
    doc = _doc_kept(row, now, linked)
    if near is not None:
        near[id(row)] = (row, doc)
    return doc


def _rows_known(
    rows: List[dict], now: float, linked: Optional[dict]
) -> Tuple[List[dict], List[float]]:
    """Each row's doc and when it was last used (its record's time or its
    activity's): once per set of rows within one typed line. A line ranks
    the same sessions many times over (each piece, with and without a
    project's name, ...), often as fresh copies of the rows."""
    c = _CTX.get()
    if c is None:
        return _rows_docs(rows, now, linked)
    # The same dicts again (most asks within a line): by who they are.
    same = c.setdefault("_rowids", {})
    ids = (tuple(map(id, rows)), id(linked) if linked else 0)
    hit = same.get(ids)
    if hit is not None and all(a is b for a, b in zip(hit[0], rows)):
        return hit[1]
    # Else by what the doc is made of, not by the dicts: callers rank copies.
    key = (tuple(map(_row_sig, rows)), id(linked) if linked else 0)
    near = c.setdefault("_rowsets", {})
    got = near.get(key)
    if got is None:
        got = near[key] = _rows_docs(rows, now, linked)
    same[ids] = (list(rows), got)
    return got


def _row_sig(r: dict) -> tuple:
    """What a row's doc and its time last used are made of (with its record,
    the same all through one typed line)."""
    t = r.get("topics")
    return (
        r.get("title"),
        r.get("name"),
        r.get("device"),
        r.get("task_headline"),
        r.get("purpose"),
        r.get("task"),
        r.get("last_turn"),
        r.get("last_say"),
        r.get("pr_url"),
        r.get("activity_since"),
        id(t) if isinstance(t, dict) else None,
    )


def _rows_docs(
    rows: List[dict], now: float, linked: Optional[dict]
) -> Tuple[List[dict], List[float]]:
    docs = [doc_of(r, now, linked) for r in rows]
    lasts = []
    for r in rows:
        t = _record_now(r, linked)
        lasts.append(max(float(t.get("at") or 0), float(r.get("activity_since") or 0)))
    return docs, lasts


def _record_now(row: dict, linked: Optional[dict]) -> dict:
    """:func:`_topics_of`, once per row within one typed line."""
    c = _CTX.get()
    near = c.setdefault("_recs", {}) if c is not None else None
    if near is not None:
        got = near.get(id(row))
        if got is not None and got[0] is row:
            return got[1]
    t = _topics_of(row, linked)
    if near is not None:
        near[id(row)] = (row, t)
    return t


def _doc_kept(row: dict, now: float, linked: Optional[dict]) -> dict:
    t = _topics_of(row, linked) or _NO_RECORD
    title = str(row.get("title") or "")
    key = (
        title,
        _name_of(row),
        str(row.get("task_headline") or row.get("purpose") or row.get("task") or ""),
        str(row.get("last_turn") or row.get("last_say") or ""),
        str(row.get("pr_url") or ""),
        _GEN[0],
        _REC_GEN.get(title, 0),
        id(t),
        id(t.get("words")),
        id(t.get("said")),
        id(t.get("files")),
        id(t.get("asked")),
        len(t.get("words") or ()),
        len(t.get("said") or ()),
        len(t.get("files") or ()),
        len(t.get("asked") or ()),
        str(t.get("pr") or ""),
    )
    got = _DOCS.get(key)
    # The record is kept with its doc: its id names no other record meanwhile.
    if got is not None and got[0] is t:
        return got[1]
    doc = _doc_of(row, now, linked)
    if len(_DOCS) >= DOCS_MAX:
        _DOCS.clear()
    _DOCS[key] = (t, doc)
    return doc


def _doc_of(row: dict, now: float, linked: Optional[dict] = None) -> dict:
    doc: dict = {}
    name = _name_of(row)
    for w in terms(name.replace("-", " ").replace("_", " ")):
        if w not in GENERIC_TITLE_WORDS:
            _put(doc, w, W["name"], ("name",))
    for k in _short_names(name.replace("-", " ").replace("_", " ")):
        _put(doc, k, W["name"], ("name",))
    head = str(row.get("task_headline") or row.get("purpose") or row.get("task") or "")
    for w in terms(head):
        _put(doc, w, W["task"], ("task", head))
    reply = " ".join(str(row.get("last_turn") or row.get("last_say") or "").split())[
        -400:
    ]
    for w in terms(reply):
        _put(doc, w, W["reply"], ("reply",))
    t = _topics_of(row, linked)
    for at, gist in t.get("asked") or []:
        for w in terms(gist):
            _put(doc, w, W["asked"], ("asked", at, gist), at, now)
    # Most of a record's words are new to its doc: those go straight in (as
    # _put does with no entry yet), the rest through _put's comparison.
    weight = W["words"]
    for w, (n, at) in (t.get("words") or {}).items():
        if w in doc:
            _put(doc, w, weight * min(1.0, 0.6 + 0.2 * n), ("asked", at, ""), at, now)
        else:
            doc[w] = (weight * min(1.0, 0.6 + 0.2 * n), ("asked", at, ""), at)
    weight = W["said"]
    for w, (n, at) in (t.get("said") or {}).items():
        if w in doc:
            _put(doc, w, weight * min(1.0, 0.6 + 0.2 * n), ("said", at), at, now)
        else:
            doc[w] = (weight * min(1.0, 0.6 + 0.2 * n), ("said", at), at)
    for path, (op, n, at) in (t.get("files") or {}).items():
        for k in _file_keys(path):
            _put(
                doc,
                "file:" + k,
                W["file"] * (1.0 if op == "e" else 0.67),
                ("file", path, op, at),
            )
        for w in terms(re.sub(r"[/_.-]", " ", path.rsplit(".", 1)[0])):
            _put(
                doc,
                w,
                W["file_words"] * (1.0 if op == "e" else 0.6),
                ("file", path, op, at),
            )
    pr = t.get("pr")
    m = re.search(r"/pull/(\d+)", str(row.get("pr_url") or ""))
    if not pr and m:
        pr = [int(m.group(1)), ""]
    if pr:
        _put(doc, "pr:%s" % pr[0], W["pr"], ("pr", pr[0], pr[1] if len(pr) > 1 else ""))
    return doc


def _said(text: str) -> List[str]:
    """The prompt's terms plus ``file:`` and ``pr:`` keys."""
    out = terms(text)
    for m in _FILE_RE.finditer(text or ""):
        out += ["file:" + k for k in _file_keys(m.group(1))]
    for m in _SYMBOL_RE.finditer(text or ""):
        out.append("file:" + m.group(1).lower())
    for m in _PR_RE.finditer(text or ""):
        out.append("pr:%s" % int(m.group(1)))
    out += _short_names(text)
    seen, keep = set(), []
    for w in out:
        if w not in seen:
            seen.add(w)
            keep.append(w)
    return keep


def goes_on(text: str) -> bool:
    """Words that go on with what is in focus: "also make it faster",
    "commit it", "and the empty case", "whats the val loss now"."""
    t = str(text or "")
    if _MAKES_RE.match(t):
        return False
    return bool(_GOES_ON_RE.match(t)) or (
        len(_rg._WORD_RE.findall(t)) <= 8 and bool(_POINTS_RE.search(t))
    )


def why_line(fact: tuple, now: float, said: str = "") -> str:
    """A fact a person can check."""
    kind = fact[0]
    if kind == "asked":
        # The person's own words now, the ones that message shared: a run of
        # stored keywords ("csv header order customer") reads as nothing.
        what = said or fact[2]
        return ("You wrote to it about “%s” %s" % (what, _ago(fact[1], now))).strip()
    if kind == "file":
        verb = "changed" if fact[2] == "e" else "read"
        return "It %s %s %s" % (verb, fact[1], _ago(fact[3], now))
    if kind == "pr":
        return "Its PR is #%s%s" % (fact[1], ", " + fact[2] if fact[2] else "")
    if kind == "task":
        return task_line(fact[1])
    if kind == "said":
        return ("It wrote about “%s” %s" % (said, _ago(fact[1], now))).strip()
    if kind == "here":
        return "It is the session you have open"
    if kind == "reply":
        return "Its last reply was about “%s”" % said
    if kind == "name":
        return "Its name says “%s”" % said
    return ""


def task_line(head: str) -> str:
    """What a session works on, as a reason: "It works on “Fix the tax
    line at checkout”"."""
    return "It works on “%s”" % str(head or "").strip().rstrip(".")


#: For a set of docs (the rows one rank weighs): which docs hold each key,
#: and their words by first letter (for slips). Kept for the last few sets,
#: so the ranks of one typed line, and the next line's while no session's
#: words changed, count each word once.
_INDEX: Dict[tuple, dict] = {}
INDEX_MAX = 8


def _index(docs: List[dict]) -> dict:
    sig = tuple(map(id, docs))
    idx = _INDEX.get(sig)
    # The docs are kept with it: their ids name no other docs meanwhile.
    if idx is None or any(a is not b for a, b in zip(idx["docs"], docs)):
        if len(_INDEX) >= INDEX_MAX:
            _INDEX.clear()
        idx = _INDEX[sig] = {
            "docs": list(docs),
            "holders": {},
            "by_first": None,
            "slips": {},
        }
    return idx


def _holders(idx: dict, key: str) -> List[int]:
    """The positions of the docs in ``idx`` that hold ``key``."""
    got = idx["holders"].get(key)
    if got is None:
        got = idx["holders"][key] = [i for i, d in enumerate(idx["docs"]) if key in d]
    return got


def _by_first(idx: dict) -> Dict[str, List[str]]:
    """Every word of the docs in ``idx`` (no ``file:`` keys), by its first
    letter."""
    if idx["by_first"] is None:
        vocab = set()
        for d in idx["docs"]:
            vocab.update(k for k in d if ":" not in k)
        by_first: Dict[str, List[str]] = {}
        for v in vocab:
            by_first.setdefault(v[:1], []).append(v)
        idx["by_first"] = by_first
    return idx["by_first"]


def _slip_of(w: str, idx: dict) -> List[str]:
    """The docs' word ``w`` is a slip of (at most one), else []."""
    like = [v for v in _by_first(idx).get(w[:1], ()) if abs(len(v) - len(w)) <= 2]
    # Two letters swapped ("invocie"): a slip difflib's ratio misses.
    swaps = {w[:i] + w[i + 1] + w[i] + w[i + 2 :] for i in range(len(w) - 1)}
    swaps |= {_rg._stem(x) for x in swaps}
    near = [v for v in like if v in swaps or any(x[:-1] == v for x in swaps)][:1] or (
        # A slip, not another real word: "charting" is no "carting"
        # ("chart" read as "cart" named cart-badge). Short words only
        # by a swap.
        difflib.get_close_matches(w, like, n=1, cutoff=0.84)
        if len(w) >= 6
        else []
    )
    return near


def rank(
    text: str,
    rows: List[dict],
    here: Optional[str] = None,
    now: Optional[float] = None,
    learned: Optional[dict] = None,
) -> List[dict]:
    """Every row scored for ``text``, best first: ``[{"row", "score",
    "evidence", "sure", "why", "facts"}]``. ``evidence`` counts the words and
    facts only; ``score`` adds the session in focus (``here``, the
    :func:`context`'s by default), recency and the person's corrections."""
    ctx = _CTX.get() or {}
    if ctx.get("words") is False:
        return []
    here = ctx.get("here", "") if here is None else here
    if now is None:
        # One time for the whole context (one typed line): its ranks are
        # then the same ranks, kept below, not one new clock read each.
        now = ctx.get("now") or ctx.setdefault("_now", time.time())
    if learned is None:
        learned = ctx.get("signals")
        if learned is None:
            # Read once a context too (a copy each read, so its id names it).
            learned = ctx.get("_signals")
            if learned is None:
                learned = ctx["_signals"] = signals()
    rows = [r for r in rows or [] if isinstance(r, dict) and r.get("title")]
    if not rows:
        return []
    # One typed line ranks the same words over the same rows many times
    # (its pieces' fits, near fits, reasons): within one context, once.
    memo = ctx.setdefault("_ranks", {}) if _CTX.get() is not None else None
    key = (str(text or ""), here, now, id(learned), tuple(map(id, rows)))
    if memo is not None:
        got = memo.get(key)
        if got is not None and all(a is b for a, b in zip(got[0], rows)):
            return list(got[1])
    out = _rank(text, rows, here, now, learned)
    if memo is not None:
        # The same entries to each caller in a new list: no caller changes
        # an entry (only its lazy reason and facts fill in, the same each
        # time).
        memo[key] = (rows, out)
        return list(out)
    return out


def _rank(
    text: str, rows: List[dict], here: str, now: float, learned: Optional[dict]
) -> List[dict]:
    linked = (
        _linked()
        if any(
            not isinstance(r.get("topics"), dict) and "::" in str(r["title"])
            for r in rows
        )
        else {}
    )
    docs, lasts = _rows_known(rows, now, linked)
    idx = _index(docs)
    n = len(rows)
    said = _said(text)
    typed = _as_typed(text)
    fixed = []
    for w in said:
        if ":" in w or len(w) < 5 or w in WEAK or _holders(idx, w):
            fixed.append((w, w, 1.0))
            continue
        near = idx["slips"].get(w)
        if near is None:
            near = idx["slips"][w] = _slip_of(w, idx)
        fixed.append((w, near[0], W["typo"]) if near and W["typo"] else (w, w, 1.0))
    # Each word visits only the docs that hold it (in the words' order, so
    # facts and sums come out as a word-by-word pass over every doc would).
    # What a word is worth (its rarity, weak or not) is the same in every
    # doc that holds it: worked out once per word.
    hits_of: List[list] = [[] for _ in rows]
    # How far each time has faded at ``now``: the same for every rank in the
    # line (its time is one), so worked out once a line, not once a rank.
    c = _CTX.get()
    fades: Dict[Optional[float], float] = (
        c.setdefault("_fades", {}).setdefault(now, {}) if c is not None else {}
    )
    # Each row's evidence and telling keys, summed as its hits are found (in
    # the words' order, as a pass over each row's hits afterwards summed
    # them): one pass over the hits, not two.
    evs = [0.0] * len(rows)
    tells_of = [0] * len(rows)
    for w, key, factor in fixed:
        holders = _holders(idx, key)
        df = len(holders)
        if not holders:
            continue
        idf = math.log((n + 1) / df, 2) if df else 0.0
        idf = max(min(idf, IDF_MAX), 0.6 if ":" in key else 0.15)
        weak = 0.25 if key in WEAK else 1.0
        tells = (2 if ":" in key else 1) if weak == 1.0 and idf >= 0.9 else 0
        # The word the fact is on: a slip read as a word of this session
        # ("cahce" for "cache") shows that word, so a reason never says
        # the person wrote what they did not.
        said = w if key == w else key
        said = said[6:] if said.startswith("name2:") else said
        word = (key, factor, idf, weak, tells, said)
        for i in holders:
            hit = docs[i][key]
            hits_of[i].append((word, hit))
            fade = fades.get(hit[2])
            if fade is None:
                fade = fades[hit[2]] = faded(hit[2], now)
            evs[i] += hit[0] * fade * idf * weak * factor
            tells_of[i] += tells
    bonus: Dict[str, float] = {}
    if learned:
        want: Dict[str, int] = {}
        for _w, key, _f in fixed:
            want[key] = want.get(key, 0) + 1
        for k, v in learned.items():
            who, _tab, key = str(k).partition("\t")
            if want.get(key):
                bonus[who] = bonus.get(who, 0.0) + float(v or 0) * want[key]
    # Each row's recency, the same for every rank in the line (the rows'
    # times and the line's time are).
    c = _CTX.get()
    near = c.setdefault("_recency", {}) if c is not None else {}
    got = near.get((id(lasts), now))
    if got is None or got[0] is not lasts:
        got = near[(id(lasts), now)] = (
            lasts,
            [
                (
                    RECENT_WEIGHT
                    * math.exp(-max(0.0, now - last) / (RECENT_HALF_H * 3600))
                    if last
                    else None
                )
                for last in lasts
            ],
        )
    recency = got[1]
    out = []
    for i, (r, hits) in enumerate(zip(rows, hits_of)):
        title = str(r["title"])
        ev, keys = evs[i], tells_of[i]
        mine = bool(title == here and here)
        score = ev
        if mine:
            score += W["here"]
        if recency[i] is not None:
            score += recency[i]
        if bonus:
            score += bonus.get(title, 0.0)
        out.append(
            _Ranked(
                now,
                (hits, fades, mine),
                row=r,
                score=round(score, 3),
                evidence=round(ev, 3),
                keys=keys,
                typed=typed,
            )
        )
    out.sort(key=lambda x: -x["score"])
    for i, f in enumerate(out):
        second = (
            out[1]["score"]
            if len(out) > 1 and i == 0
            else (out[0]["score"] if i else 0.0)
        )
        # Two telling keys at least: one rare word alone (only that session
        # has it) made 3 more false tile hints on the replay for 1 more catch.
        # Ahead by its score, or by its evidence alone: another session's
        # being used lately leads a tie, never a clear fit's lead.
        second_ev = (
            max((g["evidence"] for g in out[1:]), default=0.0) if i == 0 else 0.0
        )
        f["sure"] = bool(
            i == 0
            and f["evidence"] >= SURE_MIN
            and (
                f["score"] >= SURE_AHEAD * max(second, 0.01)
                or f["evidence"] >= SURE_AHEAD_EVIDENCE * max(second_ev, 0.01)
                or _covers(f, out[1:])
            )
            and f["keys"] >= 2
            and (
                # Told from every near twin, not only the runner-up (a named
                # twin may stand third behind a session sharing one word).
                all(
                    _apart_from_twin(f, g)
                    for g in out[1:]
                    if g["evidence"] >= LIKELY_MIN
                )
                # Or it covers them all with three telling words.
                or (f["keys"] >= 3 and _covers(f, out[1:]))
            )
        )
    return out


class _Ranked(dict):
    """An entry of :func:`rank`. Its ``why``, ``facts`` (each word's or
    fact's weight, heaviest first) and ``hits`` (its telling words) are
    worked out when first read: every session gets an entry, few are ever
    shown or compared, and working them all out was most of a long typed
    line's time with 200 sessions."""

    __slots__ = ("_now", "_raw")

    _LAZY = ("why", "facts", "hits")

    def __init__(self, now: float, raw, *args, **kw) -> None:
        super().__init__(*args, **kw)
        self._now = now
        self._raw = raw

    def __missing__(self, key):
        if key == "facts":
            hits, fades, mine = self._raw
            facts = [
                (hit[0] * fades[hit[2]] * idf * weak * factor, hit[1], said)
                for (_key, factor, idf, weak, _tells, said), hit in hits
            ]
            if mine:
                facts.append((W["here"], ("here",), ""))
            facts.sort(key=lambda f: -f[0])
            got = facts
        elif key == "hits":
            got = [w[0] for w, _h in self._raw[0] if w[0] not in WEAK]
        elif key == "why":
            got = _why(self, self._now)
        else:
            raise KeyError(key)
        self[key] = got
        return got

    def get(self, key, default=None):
        if key in self._LAZY:
            return self[key]
        return super().get(key, default)

    def __contains__(self, key) -> bool:
        return key in self._LAZY or super().__contains__(key)

    def copy(self) -> "_Ranked":
        return _Ranked(self._now, self._raw, self)


#: How far ahead a session that covers every runner-up must be (its evidence).
COVER_AHEAD = 1.3


def _covers(top: dict, rest: List[dict]) -> bool:
    """Every runner-up that fits at all fits only by words ``top`` also has,
    and ``top`` has telling words of its own and is ahead: the runners are
    no real choice. "the csv header order is wrong again": export-csv has
    csv, header, order; heron-csv and osprey-csv only csv, header (the
    lead's real try added two csv sessions, and every such line asked)."""
    mine = set(top.get("hits") or ())
    if len(mine) < 2:
        return False
    for g in rest:
        if g["evidence"] < LIKELY_MIN:
            continue
        theirs = set(g.get("hits") or ())
        if not theirs < mine or top["evidence"] < COVER_AHEAD * g["evidence"]:
            return False
    return True


def _apart_from_twin(top: dict, runner: Optional[dict]) -> bool:
    """Whether ``top`` is told from the runner-up by facts of its own: two
    sessions on nearly the same work ("export invoices as CSV", "the
    monthly report as CSV") both fit "that csv thing"; a word only one of
    them has must say which (two telling keys, a file or PR counting two).
    A runner-up that hardly fits, or fits less than :data:`TWIN_SHARE` as
    well, is no twin."""
    if runner is None or runner["evidence"] < LIKELY_MIN:
        return True
    share = runner["evidence"] / max(top["evidence"], 0.01)
    named = bool(runner.get("facts")) and runner["facts"][0][1][0] in ("name", "task")
    if share < TWIN_SHARE_NAMED or (share < TWIN_SHARE and not named):
        return True
    theirs = set(runner.get("hits") or ())
    own = [k for k in top.get("hits") or () if k not in theirs]
    return sum(2 if ":" in k else 1 for k in own) >= 2


def _as_typed(text: str) -> Dict[str, str]:
    """``{stem: the word as typed}``: a reason shows the person's own words
    ("export billing"), never the stems they are compared by."""
    out: Dict[str, str] = {}
    for raw in _rg._WORD_RE.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")):
        stem = _rg._stem(raw.lower())
        out.setdefault(stem, raw.lower())
        out.setdefault(_SAME_WORD.get(stem, stem), raw.lower())  # "min" as typed
    return out


def _facts_as_typed(f: dict) -> list:
    typed = f.get("typed") or {}
    return [(x[0], x[1], typed.get(x[2], x[2])) for x in f["facts"]]


def _why(f: dict, now: float) -> str:
    raw = f["facts"]
    if not raw:
        return ""
    # Only the facts the reason can show are put as typed (every ranked
    # session gets a reason: most are never shown, a list built for each
    # was a tenth of a typed line's time with 200 sessions).
    best = raw[0]
    if best[1][0] in ("reply", "name") and len(raw) > 1:
        better = next((x for x in raw if x[1][0] not in ("reply", "name")), None)
        if better is not None and better[0] >= best[0] * 0.5:
            best = better
    kind = best[1][0]
    facts = _facts_as_typed(
        dict(
            f,
            facts=[
                x
                for x in raw
                if (x[1][0] == kind if kind in ("asked", "said") else x[1] == best[1])
            ],
        )
    )
    best = next(x for x in facts if x[1] == best[1] and x[0] == best[0])
    if best[1][0] == "asked":
        words = [x[2] for x in facts if x[1][0] == "asked" and x[1][1] == best[1][1]]
        words = words or [x[2] for x in facts if x[1][0] == "asked"]
        return why_line(best[1], now, " ".join(words[:3]))
    if best[1][0] == "said":
        words = [x[2] for x in facts if x[1][0] == "said"][:3]
        return why_line(best[1], now, " ".join(words))
    words = " ".join(x[2] for x in facts if x[1] == best[1])[:60]
    return why_line(best[1], now, words)


def apart(offered: List[dict], now: Optional[float] = None) -> Dict[str, str]:
    """For each of ``offered`` (entries of :func:`rank`), the fact that tells
    it from the others: its best fact on a word none of the others has, else
    "you were just typing there", else its task, else when it was last used;
    never a fact another one offered already shows. ``{title: why}``."""
    now = time.time() if now is None else now
    out: Dict[str, str] = {}
    for f in offered:
        row = f["row"]
        others = set()
        for g in offered:
            if g is not f:
                others.update(x[2] for x in g["facts"] if x[2])
        own = [
            x for x in f["facts"] if x[2] and x[2] not in others and x[1][0] != "here"
        ]
        t = row.get("topics") if isinstance(row.get("topics"), dict) else {}
        last = max(float(t.get("at") or 0), float(row.get("activity_since") or 0))
        head = str(row.get("task_headline") or row.get("purpose") or "")
        tries = [
            _why(dict(f, facts=own), now) if own else "",
            (
                why_line(("here",), now)
                if any(x[1][0] == "here" for x in f["facts"])
                else ""
            ),
            task_line(head) if head else "",
            "Last used %s" % _ago(last, now) if last else "",
        ]
        shown = set(out.values())
        out[str(row.get("title") or "")] = next(
            (w for w in tries if w and w not in shown), ""
        )
    return out


def own_rare(text: str, ranked: List[dict]) -> List[str]:
    """Words of ``text`` that could name work (not weak, not short) and that
    no session in ``ranked`` has: when it has some and no session shares a
    rare word, it reads as new."""
    known = set()
    for f in ranked:
        known.update(x[2] for x in f["facts"] if x[2])
    return [w for w in terms(text) if len(w) >= 4 and w not in WEAK and w not in known]


def state_of(row: dict) -> str:
    """working | idle | asleep | closed | waiting, as /fits says it."""
    if row.get("closed"):
        return "closed"
    if row.get("sleeping"):
        return "asleep"
    act = str(row.get("activity") or "")
    if row.get("asking") or row.get("dialog") or act in ("asking", "clarify", "dialog"):
        return "waiting"
    if act in ("working", "starting"):
        return "working"
    return "idle"


def computer_of(row: dict) -> str:
    title = str(row.get("title") or "")
    if not (row.get("device") or "::" in title):
        return ""
    return str(row.get("device_label") or row.get("device") or title.split("::")[0])


def fits(
    text: str,
    rows: List[dict],
    here: str = "",
    want: str = "place",
    now: Optional[float] = None,
) -> dict:
    """``POST /api/router/fits``: the sessions ``text`` fits, at most 3, best
    first, each with a fact; whether ``here`` fits; whether it reads as new.
    ``want``: "place" (the top box), "new" (the New dialog: closed sessions
    count too), "tile" (a terminal: answers only when sure and ``here``
    does not fit)."""
    now = time.time() if now is None else now
    pool = [r for r in rows if want == "new" or not r.get("closed")]
    ranked = rank(text, pool, here=here, now=now)
    here_f = (
        next((f for f in ranked if f["row"].get("title") == here), None)
        if here
        else None
    )
    here_fits = None
    if here:
        here_fits = bool(
            here_f
            and (
                here_f["evidence"] >= LIKELY_MIN
                or (goes_on(text) and here_f["evidence"] >= 0)
            )
        )
        if (
            here_f
            and ranked
            and ranked[0] is not here_f
            and ranked[0]["sure"]
            and here_f["evidence"] < LIKELY_MIN
        ):
            here_fits = False
    good = [
        f for f in ranked if f["evidence"] >= LIKELY_MIN or (f is here_f and here_fits)
    ]
    out = []
    for f in good[:3]:
        r = f["row"]
        out.append(
            {
                "title": str(r["title"]),
                "name": _name_of(r),
                "computer": computer_of(r),
                "state": state_of(r),
                "sure": "yes" if f["sure"] else "likely",
                "why": f["why"],
                "score": f["score"],
            }
        )
    if want == "tile":
        out = (
            []
            if here_fits
            else [f for f in out[:1] if f["sure"] == "yes" and f["title"] != here]
        )
    return {"fits": out, "here_fits": here_fits, "new": not good}


# A change still waiting for its turn is written when the server stops.
atexit.register(flush)
