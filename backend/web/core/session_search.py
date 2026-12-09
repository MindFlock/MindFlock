"""Search past sessions: a local full-text index over agent transcripts.

"Where did an agent already solve this?" — this module indexes the
conversations of MindFlock's sessions, live and closed, and answers word
queries with the session's title, repo, date, a snippet around the match and
what it takes to open or resume it. People reach it from the command palette
(Ctrl+P), agents through the ``search_sessions`` MCP tool, scripts through
``mindflock search``; all three call ``GET /api/session-search``.

**Opt-in, off by default.** Indexing copies conversation text into a second
file (``<config dir>/session-search/index.sqlite3``). Nothing is read until a
person turns it on (``PUT /api/session-search/settings {"enabled": true}``);
turning it off deletes that file. The switch is a per-device preference kept
beside the index (``prefs.json``), because the index is per device too.

**What is indexed.** Only user and assistant turns (never tool output, which
is where pasted secrets and fetched pages live), for the providers whose
transcripts MindFlock can already find (:mod:`transcript_blocks`): Claude
Code and Codex. A session's conversations are the ids its thread markers
recorded (``thread_markers.history``), which outlive the window, so a closed
session's history is found too. A worktree session with no markers yet
falls back to every Claude transcript in its own worktree's project dir.

**Incremental and bounded.** Each file keeps a cursor: the byte offset
indexed so far, its inode, and a fingerprint of the indexed prefix — the
SHA-256 of its length plus its first and last 64 KiB (:func:`fingerprint`).
An append-only file (every transcript, normally) is read only past the
offset: the bytes before it are never parsed again, and at most 128 KiB of
them are re-read to prove the prefix. A file whose inode, length or
fingerprint changed was rewritten and is re-indexed from 0. A rewrite that
keeps the inode, grows the file and leaves both 64 KiB windows unchanged
would be missed; for append-only JSONL that does not happen. Each pass reads
at most :data:`PASS_BYTES`, runs in a background thread (never the event
loop), pauses briefly between chunks, and stops writing once the database
reaches :data:`MAX_DB_BYTES`.

The schema follows Orca's ``src/main/ai-vault-search/storage/
session-search-schema.ts`` (tables ``meta``/``sessions``/``files``/
``messages`` and the FTS5 tokenizer ``unicode61 tokenchars '_.-/+'``, which
keeps paths and identifiers whole) and its per-file ``byte_offset`` +
``prefix_hash`` cursor (MIT, Copyright (c) 2026 Lovecast Inc.). This is a
smaller Python reimplementation with stdlib ``sqlite3``; where SQLite was
built without FTS5 the feature reports itself unavailable instead.
"""

from __future__ import annotations

import datetime as _datetime
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from backend.web.core import transcript_blocks as tb

#: Bump to discard the index and rebuild it.
SCHEMA_VERSION = 1
#: Keeps paths, dotted names and C++ intact (Orca's choice).
TOKENIZER = "unicode61 tokenchars '_.-/+'"
#: Bytes one refresh pass reads across all files; the rest waits a pass.
PASS_BYTES = 32 * 1024 * 1024
#: Bytes read from one file per pass (a huge first index is spread out).
FILE_BYTES = 8 * 1024 * 1024
#: Index size past which no more text is added (status says "full").
MAX_DB_BYTES = 512 * 1024 * 1024
#: Characters of one turn that are indexed.
MAX_MESSAGE_CHARS = 8_000
#: Seconds between background passes while enabled.
INTERVAL_S = 120.0
#: Pause after each chunk of reading, so a first index doesn't hog a core.
YIELD_EVERY_BYTES = 1024 * 1024
YIELD_S = 0.01
#: Fingerprint window at each end of the indexed prefix.
FINGERPRINT_WINDOW = 64 * 1024
#: Results returned at most.
MAX_LIMIT = 100

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  path TEXT NOT NULL UNIQUE,
  provider TEXT NOT NULL,
  conversation_id TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  repo TEXT NOT NULL DEFAULT '',
  folder TEXT NOT NULL DEFAULT '',
  branch TEXT NOT NULL DEFAULT '',
  program TEXT NOT NULL DEFAULT '',
  first_prompt TEXT NOT NULL DEFAULT '',
  started_at REAL,
  updated_at REAL,
  message_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_updated ON sessions(updated_at);
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY,
  session_row_id INTEGER NOT NULL,
  ino INTEGER,
  byte_offset INTEGER NOT NULL DEFAULT 0,
  size_bytes INTEGER NOT NULL DEFAULT 0,
  mtime_ns INTEGER NOT NULL DEFAULT 0,
  prefix_hash TEXT,
  failed_mtime_ns INTEGER
);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY,
  session_row_id INTEGER NOT NULL,
  role TEXT NOT NULL,
  ts REAL,
  offset INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS messages_session ON messages(session_row_id);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
  text, tokenize="%s"
);
""" % TOKENIZER


# --------------------------------------------------------------------------- #
# Where it lives, and the switch
# --------------------------------------------------------------------------- #
def store_dir() -> str:
    """``$MINDFLOCK_SESSION_SEARCH_DIR`` (tests), else
    ``<config dir>/session-search``."""
    env = os.environ.get("MINDFLOCK_SESSION_SEARCH_DIR", "").strip()
    if env:
        from backend.config.home_guard import guard

        return guard(env, "session-search dir")
    from backend import config

    return os.path.join(config.GetConfigDir(), "session-search")


def db_path() -> str:
    return os.path.join(store_dir(), "index.sqlite3")


_FTS5: Optional[bool] = None


def fts5_available() -> bool:
    """Whether this Python's SQLite was built with FTS5 (cached)."""
    global _FTS5
    if _FTS5 is None:
        try:
            con = sqlite3.connect(":memory:")
            try:
                con.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
                _FTS5 = True
            finally:
                con.close()
        except sqlite3.Error:
            _FTS5 = False
    return _FTS5


UNAVAILABLE = (
    "Session search needs SQLite with FTS5, and this Python's SQLite "
    "(%s) was built without it." % sqlite3.sqlite_version
)


def enabled() -> bool:
    """The person's switch: ``general.session_search`` in settings.json
    (default off; per device, never synced). Never raises."""
    try:
        from backend.config.settings import load_settings

        return load_settings().general.session_search is True
    except Exception:  # noqa: BLE001 — an unreadable store reads as off
        return False


def set_enabled(on: bool) -> None:
    """Turn indexing on (and start it) or off (and delete the index).
    Raises ``settings.SettingsUnreadable`` (and changes nothing) when
    settings.json exists but can't be read."""
    from backend.config import settings as settings_store

    settings_store.update_settings(general={"session_search": bool(on)})
    if on:
        kick()
    else:
        with _WRITE_LOCK:
            drop_index()


def drop_index() -> None:
    """Delete the index files (the switch turned off, or a schema bump)."""
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            os.unlink(db_path() + suffix)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# The database
# --------------------------------------------------------------------------- #
def _connect() -> sqlite3.Connection:
    os.makedirs(store_dir(), mode=0o700, exist_ok=True)
    path = db_path()
    fresh = not os.path.exists(path)
    con = sqlite3.connect(path, timeout=10)
    if fresh:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(_SCHEMA)
    row = con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
    if row is None:
        con.execute(
            "INSERT INTO meta(key, value) VALUES('schema', ?)", (str(SCHEMA_VERSION),)
        )
        con.commit()
    elif row["value"] != str(SCHEMA_VERSION):
        con.close()
        drop_index()
        return _connect()
    return con


def fingerprint(path: str, offset: int) -> str:
    """SHA-256 of ``offset`` plus the first and last :data:`FINGERPRINT_WINDOW`
    bytes of ``path[0:offset]`` — the prefix proof that reads at most 128 KiB
    instead of the whole prefix. Raises OSError."""
    h = hashlib.sha256(b"%d:" % offset)
    with open(path, "rb") as f:
        head = f.read(min(FINGERPRINT_WINDOW, offset))
        h.update(head)
        if offset > FINGERPRINT_WINDOW:
            start = max(FINGERPRINT_WINDOW, offset - FINGERPRINT_WINDOW)
            f.seek(start)
            h.update(f.read(offset - start))
    return h.hexdigest()


# --------------------------------------------------------------------------- #
# What to index
# --------------------------------------------------------------------------- #
def _iso(ts: Optional[float]) -> str:
    if not ts:
        return ""
    return (
        _datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
    )


def _tmux_name(title: str) -> str:
    from backend.session import tmux

    return tmux.to_mindflock_tmux_name(title)


def _conversation_files(meta: dict) -> List[str]:
    """Transcript files of one session (live or closed): its recorded
    conversations; for a worktree session without any, its own worktree's
    Claude transcripts."""
    kind = tb.provider_kind(meta.get("program") or "")
    folder = meta.get("folder") or ""
    if not kind or not folder:
        return []
    files = tb.window_transcripts(
        meta.get("program") or "", folder, _tmux_name(meta["title"])
    )
    if files or kind != "claude" or meta.get("in_place"):
        return files
    try:
        from backend.providers.claude import _claude_project_dirs

        out = []
        for proj in _claude_project_dirs(folder):
            for fn in os.listdir(proj):
                if fn.endswith(".jsonl"):
                    out.append(os.path.join(proj, fn))
        return out
    except Exception:  # noqa: BLE001
        return []


def gather_sources() -> List[dict]:
    """Every transcript to index, with its session's details: one dict per
    file ``{path, provider, conversation_id, title, repo, folder, branch,
    program, in_place}``. Live sessions first; a file two sessions share
    (a window and its copy) belongs to the first. Never raises."""
    metas: List[dict] = []
    try:
        from backend.web import server as srv

        for inst in list(srv.ENGINE.instances.values()):
            try:
                folder = inst.GetWorktreePath() or inst.Path or ""
            except Exception:  # noqa: BLE001
                folder = getattr(inst, "Path", "") or ""
            metas.append(
                {
                    "title": inst.Title,
                    "repo": getattr(inst, "Path", "") or "",
                    "folder": folder,
                    "branch": getattr(inst, "Branch", "") or "",
                    "program": getattr(inst, "Program", "") or "",
                    "in_place": bool(getattr(inst, "InPlace", False)),
                }
            )
        closed = srv._load_recently_closed()
    except Exception:  # noqa: BLE001 — no server: closed store only
        try:
            from backend.web.core.recently_closed import _load_recently_closed

            closed = _load_recently_closed()
        except Exception:  # noqa: BLE001
            closed = []
    for e in closed:
        if not isinstance(e, dict) or not e.get("title"):
            continue
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        metas.append(
            {
                "title": str(e.get("title") or ""),
                "repo": str(data.get("path") or ""),
                "folder": str(e.get("folder") or ""),
                "branch": str(e.get("branch") or ""),
                "program": str(data.get("program") or ""),
                "in_place": bool(e.get("in_place")),
            }
        )
    seen = set()
    out = []
    for m in metas:
        kind = tb.provider_kind(m["program"])
        for p in _conversation_files(m):
            if p in seen:
                continue
            seen.add(p)
            cid = os.path.basename(p)[: -len(".jsonl")] if p.endswith(".jsonl") else p
            if kind == "codex":
                # rollout-<stamp>-<uuid>.jsonl → the uuid (last five dash parts)
                cid = "-".join(cid.split("-")[-5:])
            out.append(dict(m, path=p, provider=kind, conversation_id=cid))
    return out


# --------------------------------------------------------------------------- #
# Indexing
# --------------------------------------------------------------------------- #
_WRITE_LOCK = threading.Lock()
_STATUS: Dict[str, Any] = {
    "indexing": False,
    "last_pass": None,
    "last_error": "",
    "full": False,
}


def _skip_line(kind: str):
    """A cheap byte-level pre-filter: records that can hold no user or
    assistant TEXT are dropped before ``json.loads`` (tool results are the
    bulk of a transcript's bytes)."""
    if kind == "claude":
        return lambda line: b'"toolUseResult":' in line or (
            b'"type":"user"' not in line
            and b'"type":"assistant"' not in line
            and b'"queue-operation"' not in line
        )
    if kind == "codex":
        return lambda line: b'"type":"message"' not in line
    return None


def _session_row(con: sqlite3.Connection, src: dict) -> int:
    row = con.execute("SELECT id FROM sessions WHERE path=?", (src["path"],)).fetchone()
    vals = (
        src["provider"],
        src["conversation_id"],
        src.get("title") or "",
        src.get("repo") or "",
        src.get("folder") or "",
        src.get("branch") or "",
        src.get("program") or "",
    )
    if row:
        con.execute(
            "UPDATE sessions SET provider=?, conversation_id=?, title=?, repo=?,"
            " folder=?, branch=?, program=? WHERE id=?",
            vals + (row["id"],),
        )
        return int(row["id"])
    cur = con.execute(
        "INSERT INTO sessions(provider, conversation_id, title, repo, folder,"
        " branch, program, path) VALUES(?,?,?,?,?,?,?,?)",
        vals + (src["path"],),
    )
    return int(cur.lastrowid)


def _clear_session_messages(con: sqlite3.Connection, sid: int) -> None:
    con.execute(
        "DELETE FROM messages_fts WHERE rowid IN"
        " (SELECT id FROM messages WHERE session_row_id=?)",
        (sid,),
    )
    con.execute("DELETE FROM messages WHERE session_row_id=?", (sid,))
    con.execute(
        "UPDATE sessions SET message_count=0, first_prompt='', started_at=NULL,"
        " updated_at=NULL WHERE id=?",
        (sid,),
    )


def _db_bytes() -> int:
    total = 0
    for suffix in ("", "-wal"):
        try:
            total += os.path.getsize(db_path() + suffix)
        except OSError:
            pass
    return total


def _index_file(con: sqlite3.Connection, src: dict, budget: int, sleep) -> int:
    """Bring one file's rows up to date; returns bytes read."""
    path = src["path"]
    try:
        st = os.stat(path)
    except OSError:
        return 0
    sid = _session_row(con, src)
    f = con.execute("SELECT * FROM files WHERE path=?", (path,)).fetchone()
    if (
        f is not None
        and f["mtime_ns"] == st.st_mtime_ns
        and f["size_bytes"] == st.st_size
        and f["byte_offset"] >= st.st_size
    ):
        return 0  # nothing new
    if f is not None and f["failed_mtime_ns"] == st.st_mtime_ns:
        return 0  # failed on this very content: wait for a change
    start = 0
    if f is not None:
        off = int(f["byte_offset"] or 0)
        resumable = (
            off > 0
            and f["ino"] == st.st_ino
            and st.st_size >= off
            and f["prefix_hash"]
            and fingerprint(path, off) == f["prefix_hash"]
        )
        if resumable:
            start = off
        else:
            _clear_session_messages(con, sid)
    decode = tb.DECODERS[src["provider"]]
    read = 0
    next_off = start
    since_yield = 0
    first_ts = None
    last_ts = None
    added = 0
    first_prompt = ""
    try:
        for off, obj, end in tb.iter_records(
            path, start, min(budget, FILE_BYTES), skip=_skip_line(src["provider"])
        ):
            read += end - off
            since_yield += end - off
            next_off = end
            if obj is not None:
                for blk in decode(obj, off, text_only=True):
                    text = blk["text"][:MAX_MESSAGE_CHARS]
                    cur = con.execute(
                        "INSERT INTO messages(session_row_id, role, ts, offset) VALUES(?,?,?,?)",
                        (sid, blk["kind"], blk.get("ts"), off),
                    )
                    con.execute(
                        "INSERT INTO messages_fts(rowid, text) VALUES(?,?)",
                        (cur.lastrowid, text),
                    )
                    added += 1
                    ts = blk.get("ts")
                    if ts:
                        first_ts = first_ts or ts
                        last_ts = ts
                    if blk["kind"] == "user" and not first_prompt:
                        first_prompt = " ".join(text.split())[:300]
            if since_yield >= YIELD_EVERY_BYTES:
                since_yield = 0
                sleep(YIELD_S)
    except OSError as err:
        con.execute(
            "INSERT INTO files(path, session_row_id, failed_mtime_ns) VALUES(?,?,?)"
            " ON CONFLICT(path) DO UPDATE SET failed_mtime_ns=excluded.failed_mtime_ns",
            (path, sid, st.st_mtime_ns),
        )
        _STATUS["last_error"] = "%s: %s" % (os.path.basename(path), err)
        return read
    prefix = fingerprint(path, next_off) if next_off else ""
    con.execute(
        "INSERT INTO files(path, session_row_id, ino, byte_offset, size_bytes,"
        " mtime_ns, prefix_hash, failed_mtime_ns) VALUES(?,?,?,?,?,?,?,NULL)"
        " ON CONFLICT(path) DO UPDATE SET session_row_id=excluded.session_row_id,"
        " ino=excluded.ino, byte_offset=excluded.byte_offset,"
        " size_bytes=excluded.size_bytes, mtime_ns=excluded.mtime_ns,"
        " prefix_hash=excluded.prefix_hash, failed_mtime_ns=NULL",
        (path, sid, st.st_ino, next_off, st.st_size, st.st_mtime_ns, prefix),
    )
    con.execute(
        "UPDATE sessions SET message_count=message_count+?,"
        " started_at=COALESCE(started_at, ?), updated_at=COALESCE(?, updated_at, ?),"
        " first_prompt=CASE WHEN first_prompt='' THEN ? ELSE first_prompt END"
        " WHERE id=?",
        (added, first_ts, last_ts, st.st_mtime, first_prompt, sid),
    )
    return read


def refresh(
    sources: Optional[Iterable[dict]] = None,
    budget: int = PASS_BYTES,
    sleep=time.sleep,
) -> dict:
    """One indexing pass (blocking — run it off the event loop). ``sources``
    defaults to :func:`gather_sources`. Files that vanished are dropped.
    Returns the pass summary ``{files, bytes, full}``."""
    if not fts5_available():
        raise RuntimeError(UNAVAILABLE)
    srcs = list(gather_sources() if sources is None else sources)
    read_total = 0
    files = 0
    with _WRITE_LOCK:
        if not enabled():
            # Turned off while this pass waited for the lock: don't rebuild
            # what set_enabled(False) just deleted.
            return {"files": 0, "bytes": 0, "full": False}
        _STATUS["indexing"] = True
        con = _connect()
        try:
            # Vanished files: their rows go (the conversation can't be opened).
            for row in con.execute("SELECT id, path FROM sessions").fetchall():
                if not os.path.exists(row["path"]):
                    _clear_session_messages(con, row["id"])
                    con.execute("DELETE FROM files WHERE path=?", (row["path"],))
                    con.execute("DELETE FROM sessions WHERE id=?", (row["id"],))
            con.commit()
            full = False
            for src in srcs:
                if src.get("provider") not in tb.DECODERS:
                    continue
                if read_total >= budget:
                    break
                if _db_bytes() >= MAX_DB_BYTES:
                    full = True
                    break
                n = _index_file(con, src, budget - read_total, sleep)
                con.commit()
                read_total += n
                files += 1 if n else 0
            _STATUS["full"] = full
            _STATUS["last_pass"] = time.time()
            _STATUS["more"] = read_total >= budget
            return {"files": files, "bytes": read_total, "full": full}
        finally:
            con.close()
            _STATUS["indexing"] = False


# --------------------------------------------------------------------------- #
# The background thread
# --------------------------------------------------------------------------- #
_WAKE = threading.Event()
_THREAD: Optional[threading.Thread] = None
_THREAD_LOCK = threading.Lock()


def _step() -> float:
    """One turn of the background thread: index (switch on) or delete a
    leftover index (switch off). Returns how long to wait before the next."""
    if not enabled():
        # Turned off some other way than set_enabled (a plain settings save,
        # settings.json edited by hand): the copy goes all the same.
        if os.path.exists(db_path()):
            with _WRITE_LOCK:
                drop_index()
        return INTERVAL_S
    if not fts5_available():
        return INTERVAL_S
    try:
        refresh()
        _STATUS["last_error"] = ""
    except Exception as err:  # noqa: BLE001 — keep the loop alive
        _STATUS["last_error"] = str(err)
    # A pass that hit its byte budget continues soon, not in 2 min.
    return 5.0 if _STATUS.get("more") else INTERVAL_S


def _loop() -> None:
    while True:
        wait = _step()
        _WAKE.wait(wait)
        _WAKE.clear()


def kick() -> None:
    """Start the background indexer if needed and ask for a pass now."""
    global _THREAD
    with _THREAD_LOCK:
        if _THREAD is None or not _THREAD.is_alive():
            _THREAD = threading.Thread(target=_loop, name="session-search", daemon=True)
            _THREAD.start()
    _WAKE.set()


def ensure_running() -> None:
    """Start the background indexer when enabled (idempotent, cheap). Off
    with an index still on disk, it wakes the thread to delete it (never on
    the caller's thread: a pass may hold the write lock)."""
    if enabled():
        if _THREAD is None or not _THREAD.is_alive():
            kick()
    elif os.path.exists(db_path()):
        kick()


# --------------------------------------------------------------------------- #
# Status
# --------------------------------------------------------------------------- #
def status() -> dict:
    """``{available, enabled, indexing, sessions, messages, bytes, last_pass,
    full, error, path}`` — what Settings and the palette show."""
    out = {
        "available": fts5_available(),
        "enabled": enabled(),
        "indexing": bool(_STATUS.get("indexing")),
        "sessions": 0,
        "messages": 0,
        "bytes": 0,
        "last_pass": _iso(_STATUS.get("last_pass")) or None,
        "full": bool(_STATUS.get("full")),
        "error": _STATUS.get("last_error") or "",
        "path": "",
    }
    if not out["available"]:
        out["error"] = UNAVAILABLE
        return out
    try:
        out["path"] = db_path()
        if os.path.exists(db_path()):
            con = sqlite3.connect(db_path(), timeout=5)
            try:
                out["sessions"] = con.execute(
                    "SELECT COUNT(*) FROM sessions"
                ).fetchone()[0]
                out["messages"] = con.execute(
                    "SELECT COUNT(*) FROM messages"
                ).fetchone()[0]
            finally:
                con.close()
            out["bytes"] = _db_bytes()
    except (OSError, sqlite3.Error) as err:
        out["error"] = str(err)
    return out


# --------------------------------------------------------------------------- #
# Query
# --------------------------------------------------------------------------- #
_OPERATORS = ("repo", "title", "agent", "branch")
_TERM_RE = re.compile(r'(\w+):("[^"]*"|\S+)|"([^"]*)"|(\S+)')


def parse_query(q: str) -> dict:
    """``q`` → ``{"words": [...], "phrases": [...], "repo", "title", "agent",
    "branch"}``. ``repo:x`` / ``title:x`` / ``agent:codex`` / ``branch:x``
    filter (substring, case-insensitive); ``"a b"`` is a phrase."""
    out: Dict[str, Any] = {"words": [], "phrases": []}
    for m in _TERM_RE.finditer(q or ""):
        op, val, phrase, word = m.groups()
        if op and op.lower() in _OPERATORS:
            out[op.lower()] = val.strip('"')
        elif op:
            out["words"].append(m.group(0))
        elif phrase is not None:
            if phrase.strip():
                out["phrases"].append(phrase.strip())
        elif word:
            out["words"].append(word)
    return out


def _quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def _fts_queries(parsed: dict) -> List[str]:
    """The match expressions to try, strictest first: the whole text as a
    phrase, then every word (prefix-matched), then any word."""
    words = [w for w in parsed["words"] if w.strip()]
    phrases = parsed["phrases"]
    if not words and not phrases:
        return []
    musts = [_quote(p) for p in phrases]
    out = []
    if len(words) > 1:
        out.append(" AND ".join(musts + [_quote(" ".join(words))]))
    out.append(" AND ".join(musts + [_quote(w) + "*" for w in words]))
    if len(words) > 1:
        anyw = "(" + " OR ".join(_quote(w) + "*" for w in words) + ")"
        out.append(" AND ".join(musts + [anyw]))
    seen, uniq = set(), []
    for q in out:
        if q not in seen:
            seen.add(q)
            uniq.append(q)
    return uniq


def _marks(snippet: str):
    """Split FTS5's \\x02…\\x03 markers into plain text + ``[[start, end]]``."""
    text, marks, i = [], [], 0
    pos = 0
    start = None
    while i < len(snippet):
        ch = snippet[i]
        if ch == "\x02":
            start = pos
        elif ch == "\x03":
            if start is not None:
                marks.append([start, pos])
            start = None
        else:
            text.append(ch)
            pos += 1
        i += 1
    return "".join(text), marks


def _live_and_closed() -> tuple:
    """(live titles, {title: newest closed entry}) for the open/resume
    hints; empty when the server isn't loaded."""
    live, closed = set(), {}
    try:
        from backend.web import server as srv

        live = set(srv.ENGINE.instances.keys())
        for e in srv._load_recently_closed():
            t = e.get("title") if isinstance(e, dict) else None
            if t and (
                t not in closed
                or str(e.get("closed_at") or "") > str(closed[t].get("closed_at") or "")
            ):
                closed[t] = e
    except Exception:  # noqa: BLE001
        pass
    return live, closed


def resume_command(provider: str, conversation_id: str) -> str:
    """The shell command that resumes ``conversation_id`` in its folder, from
    the provider's declared ``resume_id_flag``; "" when the provider declares
    none (MindFlock's Reopen resumes it instead)."""
    try:
        import shlex

        from backend import providers

        prov = providers.resolve(provider)
        cfg = getattr(prov, "cfg", None)
        flag = getattr(cfg, "resume_id_flag", "") if cfg is not None else ""
        if not flag or not conversation_id:
            return ""
        return "%s %s" % (
            cfg.resolved_binary(),
            flag.format(id=shlex.quote(conversation_id)),
        )
    except Exception:  # noqa: BLE001
        return ""


def _open_hint(row, live: set, closed: dict) -> dict:
    """What opening this result does: select the live session, reopen the
    closed one, or (gone from both) resume the conversation by hand."""
    title = row["title"]
    if title in live:
        return {"kind": "select", "title": title}
    entry = closed.get(title)
    if entry and os.path.realpath(entry.get("folder") or "") == os.path.realpath(
        row["folder"] or ""
    ):
        return {
            "kind": "reopen",
            "closed_id": entry.get("id") or "",
            "title": title,
            "exists": bool(entry.get("folder") and os.path.isdir(entry["folder"])),
        }
    return {
        "kind": "resume",
        "folder": row["folder"],
        "command": resume_command(row["provider"], row["conversation_id"]),
    }


def search(
    q: str,
    limit: int = 20,
    sort: str = "relevance",
    path_ok: bool = True,
) -> dict:
    """Search the index. ``{"results": [...], "query", "status"}``; each
    result is one conversation: ``{key, title, repo, folder, branch,
    provider, conversation_id, started_at, updated_at, role, snippet, marks,
    hits, first_prompt, state, open}``. ``path_ok=False`` withholds paths and
    resume commands (a request from another device)."""
    limit = max(1, min(int(limit or 20), MAX_LIMIT))
    st = status()
    out: Dict[str, Any] = {"query": q, "results": [], "status": st}
    if not st["available"] or not st["enabled"] or not os.path.exists(db_path()):
        return out
    parsed = parse_query(q)
    queries = _fts_queries(parsed)
    con = sqlite3.connect(db_path(), timeout=5)
    con.row_factory = sqlite3.Row
    best: Dict[int, dict] = {}
    try:
        filters, params = [], []
        for op in ("repo", "title", "branch"):
            if parsed.get(op):
                col = "s.repo || ' ' || s.folder" if op == "repo" else "s." + op
                filters.append("lower(%s) LIKE ?" % col)
                params.append("%" + parsed[op].lower() + "%")
        if parsed.get("agent"):
            filters.append("s.provider = ?")
            params.append(parsed["agent"].lower())
        where = (" AND " + " AND ".join(filters)) if filters else ""
        if not queries:
            # Filters only: newest conversations that match them.
            rows = con.execute(
                "SELECT s.*, '' AS snip, NULL AS role, 0 AS score FROM sessions s"
                " WHERE 1=1" + where + " ORDER BY s.updated_at DESC LIMIT ?",
                params + [limit],
            ).fetchall()
            for r in rows:
                best[r["id"]] = {
                    "row": r,
                    "snip": r["first_prompt"],
                    "role": "user",
                    "score": (0, 0.0),
                    "hits": 0,
                }
        for stage, fq in enumerate(queries):
            if len(best) >= limit:
                break
            try:
                rows = con.execute(
                    "SELECT s.*, m.role AS role, m.ts AS mts,"
                    " snippet(messages_fts, 0, char(2), char(3), '…', 16) AS snip,"
                    " bm25(messages_fts) AS score"
                    " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid"
                    " JOIN sessions s ON s.id = m.session_row_id"
                    " WHERE messages_fts MATCH ?" + where + " ORDER BY score LIMIT 400",
                    [fq] + params,
                ).fetchall()
            except sqlite3.OperationalError:
                continue  # a query FTS5 can't parse: try the looser one
            for r in rows:
                sid = r["id"]
                cur = best.get(sid)
                if cur is None:
                    if len(best) >= limit:
                        continue
                    best[sid] = {
                        "row": r,
                        "snip": r["snip"],
                        "role": r["role"],
                        "score": (stage, r["score"]),
                        "hits": 1,
                    }
                else:
                    cur["hits"] += 1
    finally:
        con.close()
    live, closed = _live_and_closed()
    results = []
    for sid, b in best.items():
        r = b["row"]
        snippet, marks = _marks(b["snip"] or "")
        res = {
            "key": int(sid),
            "title": r["title"],
            "repo": os.path.basename(r["repo"].rstrip("/")) if r["repo"] else "",
            "branch": r["branch"],
            "provider": r["provider"],
            "conversation_id": r["conversation_id"],
            "started_at": _iso(r["started_at"]) or None,
            "updated_at": _iso(r["updated_at"]) or None,
            "role": b["role"],
            "snippet": snippet,
            "marks": marks,
            "hits": b["hits"],
            "first_prompt": r["first_prompt"],
            "state": (
                "live"
                if r["title"] in live
                else ("closed" if r["title"] in closed else "gone")
            ),
            "_score": b["score"],
            "_updated": r["updated_at"] or 0,
        }
        hint = _open_hint(r, live, closed)
        if path_ok:
            res["repo_path"] = r["repo"]
            res["folder"] = r["folder"]
            res["transcript"] = r["path"]
        else:
            hint.pop("folder", None)
            hint.pop("command", None)
        res["open"] = hint
        results.append(res)
    if sort == "newest":
        results.sort(key=lambda x: -x["_updated"])
    else:
        results.sort(key=lambda x: (x["_score"], -x["_updated"]))
    for r in results:
        r.pop("_score", None)
        r.pop("_updated", None)
    out["results"] = results[:limit]
    return out


def conversation(key: int) -> Optional[dict]:
    """One indexed conversation's details (for the hand-off), or None."""
    if not os.path.exists(db_path()):
        return None
    con = sqlite3.connect(db_path(), timeout=5)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT * FROM sessions WHERE id=?", (int(key),)).fetchone()
    finally:
        con.close()
    return dict(r) if r else None
