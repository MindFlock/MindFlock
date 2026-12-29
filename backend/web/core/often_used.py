"""The projects a person uses often: the "Often used" row of Recently closed.

``GET /api/often-used`` answers with up to :data:`LIMIT` project folders, best
first. Best means used most AND most lately: every session the person started
is an event, and so is the last time they worked in it; each event counts
less the older it is (half its weight every :data:`HALF_LIFE_DAYS`) and
nothing older than :data:`WINDOW_DAYS` counts at all. So a project used every
day last month gives way to the one used three times this week.

What counts:

* live sessions on this server (started: ``CreatedAt``; worked: ``UpdatedAt``);
* the Recently closed store (started: ``data.created_at``; worked:
  ``closed_at``);
* ``worktrees_created.jsonl``, for a session whose closed entry was forgotten
  (its title is in neither list above);
* ``settings.general.last_repo_path``, only to break a tie.

What does not: a session an agent started (``spawned`` — an orchestrator's
twelve workers must not push its project up), a shared folder from another
person (``peer_share``), a General folder, anything under MindFlock's own
folder (the inbox, the base clones, the copies), a temp folder, and a folder
that is not there now. A worktree counts for the main checkout it was cut
from: the project is that folder, never one of its copies.

Split as the rest of ``core`` is: :func:`gather_events`, :func:`score` and
:func:`rank` are pure (dicts and numbers in, list out — the tests drive them
with no disk); :func:`read` is the thin reader, blocking, run off the loop.

A folder on a drive that is not mounted must not hold the page: every disk
look (does it exist, is it a worktree) runs in a daemon thread of its own and
:func:`read` waits :data:`PROBE_DEADLINE_S` in all, then leaves out whatever
has not answered. A folder whose look is still stuck from last time is left
out at once, without a new thread.
"""

from __future__ import annotations

import datetime as _dt
import math
import os
import tempfile
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

#: Most projects the route returns. The window shows 5; the rest let a
#: "Don't show" (remembered in the browser) fill the row from below.
LIMIT = 12
#: An event's weight halves every this many days.
HALF_LIFE_DAYS = 7.0
#: Events older than this count for nothing.
WINDOW_DAYS = 42.0
#: Weight of "the person started a session there".
START_WEIGHT = 1.0
#: Weight of "the person last worked in it then" (live: last update; closed:
#: when it closed).
WORK_WEIGHT = 0.5
#: Added to the last folder New used, so a tie goes to it.
LAST_BONUS = 0.01
#: How many folders get a disk look, best first by their raw score.
PROBE_MAX = 24
#: How long :func:`read` waits for all the disk looks together.
PROBE_DEADLINE_S = 0.4
#: How long the route keeps an answer.
CACHE_S = 20.0

Event = Tuple[str, float, float]  # (folder as recorded, epoch seconds, weight)


# --------------------------------------------------------------------------- #
# pure
# --------------------------------------------------------------------------- #
def fade(age_s: float, half_life_days: float = HALF_LIFE_DAYS) -> float:
    """What an event ``age_s`` seconds old still weighs (1 now, 0.5 one half
    life ago, 0 past :data:`WINDOW_DAYS`). A time in the future counts as now."""
    age = max(0.0, float(age_s))
    if age > WINDOW_DAYS * 86400:
        return 0.0
    return math.pow(0.5, age / (half_life_days * 86400))


def _epoch(value) -> float:
    """Epoch seconds from a datetime, a number or an ISO/RFC 3339 string; 0
    when there is none or it cannot be read."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, _dt.datetime):
        try:
            if value.year < 1971:
                return 0.0
            return value.timestamp()
        except (OverflowError, OSError, ValueError):
            return 0.0
    try:
        text = str(value).strip().replace("Z", "+00:00")
        d = _dt.datetime.fromisoformat(text)
        return 0.0 if d.year < 1971 else d.timestamp()
    except ValueError:
        return 0.0


def gather_events(
    live: Iterable[dict],
    closed: Iterable[dict],
    created: Iterable[dict] = (),
) -> List[Event]:
    """Every event the person made, from plain dicts.

    ``live``: ``{title, path, created, updated, spawned, peer_share}`` per live
    session. ``closed``: Recently closed entries as stored. ``created``: the
    ``worktrees_created.jsonl`` records. An agent's session adds nothing, and
    neither does a created record of a session already counted (or of one an
    agent started)."""
    out: List[Event] = []
    seen: set = set()
    agents: set = set()
    for s in live:
        title = str(s.get("title") or "")
        seen.add(title)
        if s.get("spawned") or s.get("peer_share"):
            agents.add(title)
            continue
        path = str(s.get("path") or "")
        if not path:
            continue
        out.append((path, _epoch(s.get("created")), START_WEIGHT))
        out.append((path, _epoch(s.get("updated")), WORK_WEIGHT))
    for e in closed:
        if not isinstance(e, dict):
            continue
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        title = str(e.get("title") or data.get("title") or "")
        if title:
            seen.add(title)
        if data.get("spawned") or data.get("peer_share") or e.get("peer_share"):
            agents.add(title)
            continue
        # The session's project is its serialized ``path`` (else its
        # worktree's ``repo_path``); the top-level ``folder`` is its worktree
        # (the same only for an in-place one).
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        path = str(
            data.get("path")
            or wt.get("repo_path")
            or e.get("repo")
            or e.get("folder")
            or ""
        )
        if not path:
            continue
        out.append((path, _epoch(data.get("created_at")), START_WEIGHT))
        out.append((path, _epoch(e.get("closed_at")), WORK_WEIGHT))
    for r in created:
        if not isinstance(r, dict):
            continue
        title = str(r.get("title") or "")
        if title in agents or (title and title in seen):
            continue
        path = str(r.get("repo") or "")
        if path:
            out.append((path, _epoch(r.get("ts")), START_WEIGHT))
    return [(p, ts, w) for p, ts, w in out if ts > 0]


def score(events: Iterable[Event], now: float) -> Dict[str, float]:
    """Each folder's fading score: the sum of its events' weights, each faded
    by its age. Folders whose events are all past the window are left out."""
    out: Dict[str, float] = {}
    for path, ts, weight in events:
        w = weight * fade(now - ts)
        if w > 0:
            out[path] = out.get(path, 0.0) + w
    return out


def norm(path: str) -> str:
    """``path`` made absolute and tidy WITHOUT touching the disk (no
    realpath: that stats every component, and one on a dead mount hangs)."""
    p = os.path.normpath(os.path.abspath(os.path.expanduser(str(path))))
    return p


def _under(path: str, root: str) -> bool:
    if not root:
        return False
    root = os.path.normpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def excluded(
    path: str,
    *,
    config_dir: str = "",
    temp_dirs: Iterable[str] = (),
    home: str = "",
    homes: Iterable[str] = (),
) -> bool:
    """Whether ``path`` (normalized) is never a project to offer: anything
    under MindFlock's own folder (General sessions, the inbox, base clones,
    the copies), a temp folder, or the home folder itself and the root. A
    folder under the home folder is never taken for a temp one, even when
    the home folder itself sits in one (a sandbox). ``homes``: the home
    folder's other spellings (its realpath)."""
    all_homes = [h for h in [home or norm("~"), *homes] if h]
    if not path or path == os.sep or path in all_homes:
        return True
    if _under(path, config_dir):
        return True
    if any(h != os.sep and _under(path, h) for h in all_homes):
        return False
    return any(_under(path, t) for t in temp_dirs if t)


def main_checkout(path: str, git_text: Optional[str]) -> str:
    """The main checkout of the folder at ``path``, given what its ``.git``
    holds: None when ``.git`` is a directory (or absent) — the folder is its
    own project — else the text of the ``.git`` FILE. A linked worktree's says
    ``gitdir: <main>/.git/worktrees/<name>``, whose main checkout is
    ``<main>``. Anything else (a submodule, a bare repo) stays ``path``."""
    if not git_text:
        return path
    line = git_text.strip().splitlines()[0] if git_text.strip() else ""
    if not line.startswith("gitdir:"):
        return path
    gitdir = line[len("gitdir:") :].strip()
    if not gitdir:
        return path
    if not os.path.isabs(gitdir):
        gitdir = os.path.join(path, gitdir)
    gitdir = os.path.normpath(gitdir)
    parent = os.path.dirname(gitdir)
    if (
        os.path.basename(parent) == "worktrees"
        and os.path.basename(os.path.dirname(parent)) == ".git"
    ):
        return os.path.dirname(os.path.dirname(parent))
    return path


def label_names(paths: List[str]) -> Dict[str, str]:
    """A name for each folder: its own name, and when two share it, the
    folder above too ("acme/api", "rig/api") so the two can be told apart."""
    base = {p: os.path.basename(p.rstrip(os.sep)) or p for p in paths}
    count: Dict[str, int] = {}
    for b in base.values():
        count[b] = count.get(b, 0) + 1
    out = {}
    for p, b in base.items():
        if count[b] > 1:
            up = os.path.basename(os.path.dirname(p.rstrip(os.sep)))
            out[p] = (up + "/" + b) if up else b
        else:
            out[p] = b
    return out


def short_path(path: str, home: str) -> str:
    """``~/code/api`` for a folder under the home folder; as is otherwise."""
    home = os.path.normpath(home) if home else ""
    if home and _under(path, home):
        rest = path[len(home) :].lstrip(os.sep)
        return "~" + (os.sep + rest if rest else "")
    return path


def _short_any(path: str, homes: List[str]) -> str:
    for h in homes:
        if h:
            got = short_path(path, h)
            if got != path:
                return got
    return path


def rank(
    events: Iterable[Event],
    now: float,
    *,
    probe: Callable[[List[str]], Dict[str, Optional[str]]],
    config_dir: str = "",
    temp_dirs: Iterable[str] = (),
    last_path: str = "",
    home: str = "",
    homes: Iterable[str] = (),
    limit: int = LIMIT,
) -> List[dict]:
    """The ranked projects as ``{path, name, short, score, also}``, best
    first. ``also``: the other folders that counted for it (a worktree, the
    same folder spelled through a link), so a list can match them too.

    ``probe`` takes the candidate folders and returns, per folder, its main
    checkout (a string) or None when it is not there (or did not answer in
    time); a folder missing from the answer is not there either."""
    temp_dirs = list(temp_dirs)
    homes = [h for h in homes if h and h != home]
    raw: Dict[str, float] = {}
    for path, s in score(events, now).items():
        p = norm(path)
        if excluded(
            p, config_dir=config_dir, temp_dirs=temp_dirs, home=home, homes=homes
        ):
            continue
        raw[p] = raw.get(p, 0.0) + s
    if not raw:
        return []
    last = norm(last_path) if last_path else ""
    if last in raw:
        raw[last] += LAST_BONUS
    cands = sorted(raw, key=lambda p: (-raw[p], p))[:PROBE_MAX]
    found = probe(cands)
    merged: Dict[str, float] = {}
    also: Dict[str, List[str]] = {}
    for p in cands:
        main = found.get(p)
        if not main:
            continue
        main = norm(main)
        if excluded(
            main, config_dir=config_dir, temp_dirs=temp_dirs, home=home, homes=homes
        ):
            continue
        merged[main] = merged.get(main, 0.0) + raw[p]
        if p != main:
            also.setdefault(main, []).append(p)
    best = sorted(merged, key=lambda p: (-merged[p], p))[: max(0, limit)]
    names = label_names(best)
    return [
        {
            "path": p,
            "name": names[p],
            "short": _short_any(p, [home, *homes]),
            "score": round(merged[p], 4),
            "also": sorted(also.get(p, [])),
        }
        for p in best
    ]


# --------------------------------------------------------------------------- #
# the disk looks, each with a deadline
# --------------------------------------------------------------------------- #
#: Folders whose look has not come back yet (a dead mount): left out at once
#: next time instead of starting another stuck thread.
_STUCK: set = set()
_STUCK_LOCK = threading.Lock()


def _look(path: str) -> Optional[str]:
    """The main checkout of ``path`` when it is a folder there now, else
    None. Blocking: a dead mount hangs here, in its own thread."""
    if not os.path.isdir(path):
        return None
    dot = os.path.join(path, ".git")
    text = None
    if os.path.isfile(dot):
        try:
            with open(dot, encoding="utf-8", errors="replace") as f:
                text = f.read(4096)
        except OSError:
            text = None
    main = main_checkout(path, text)
    if main != path and not os.path.isdir(main):
        main = path
    # Links resolved, so one folder reached two ways is one project (the
    # engine stores a live session's folder resolved, a closed entry may not
    # be); the home folder is matched both ways (:func:`rank`'s ``homes``).
    try:
        return os.path.realpath(main)
    except (OSError, ValueError):
        return main


def probe_paths(
    paths: List[str], deadline_s: float = PROBE_DEADLINE_S
) -> Dict[str, Optional[str]]:
    """:func:`_look` for every path at once, each in a daemon thread; waits
    ``deadline_s`` for them all, and what has not answered by then is left
    out (None). Never raises."""
    out: Dict[str, Optional[str]] = {}
    threads: List[Tuple[str, threading.Thread]] = []

    def run(p: str) -> None:
        try:
            out[p] = _look(p)
        except Exception:  # noqa: BLE001 — an odd folder is simply not there
            out[p] = None
        finally:
            with _STUCK_LOCK:
                _STUCK.discard(p)

    for p in paths:
        with _STUCK_LOCK:
            if p in _STUCK:
                continue
            _STUCK.add(p)
        t = threading.Thread(target=run, args=(p,), name="often-used-look", daemon=True)
        t.start()
        threads.append((p, t))
    end = time.monotonic() + max(0.0, deadline_s)
    for _p, t in threads:
        t.join(max(0.0, end - time.monotonic()))
    return {p: out.get(p) for p in paths}


# --------------------------------------------------------------------------- #
# the reader
# --------------------------------------------------------------------------- #
def _live_rows() -> List[dict]:
    try:
        from backend.web import server as srv

        insts = list(srv.ENGINE.instances.values())
    except Exception:  # noqa: BLE001 — no engine (tests of the pure half)
        return []
    rows = []
    for inst in insts:
        rows.append(
            {
                "title": getattr(inst, "Title", "") or "",
                "path": getattr(inst, "Path", "") or "",
                "created": getattr(inst, "CreatedAt", None),
                "updated": getattr(inst, "UpdatedAt", None),
                "spawned": bool(getattr(inst, "Spawned", False)),
                "peer_share": bool(getattr(inst, "PeerShare", "") or ""),
            }
        )
    return rows


def _closed_rows() -> List[dict]:
    try:
        from backend.web import server as srv

        return [e for e in srv._load_recently_closed() if isinstance(e, dict)]
    except Exception:  # noqa: BLE001
        return []


def _created_rows() -> List[dict]:
    try:
        from backend.session.git import created

        return list(created.load_records().values())
    except Exception:  # noqa: BLE001
        return []


def _last_path() -> str:
    try:
        from backend.config import settings as _settings

        return str(_settings.load_settings().general.last_repo_path or "")
    except Exception:  # noqa: BLE001
        return ""


def _config_dir() -> str:
    try:
        from backend import config

        return norm(config.GetConfigDir())
    except Exception:  # noqa: BLE001
        return ""


def _real_home() -> str:
    """The home folder with links resolved (/var → /private/var): local,
    never a network drive."""
    try:
        return os.path.realpath(norm("~"))
    except (OSError, ValueError):
        return ""


def _temp_dirs() -> List[str]:
    out = {
        norm(tempfile.gettempdir()),
        "/tmp",
        "/private/tmp",
        "/var/tmp",
        "/private/var/folders",
        "/var/folders",
    }
    return sorted(out)


def read(now: Optional[float] = None, probe: Optional[Callable] = None) -> List[dict]:
    """The ranked projects for this server's person. Blocking (a store
    read and the disk looks, which wait :data:`PROBE_DEADLINE_S` at most);
    call it off the loop. Never raises."""
    try:
        now = time.time() if now is None else now
        events = gather_events(_live_rows(), _closed_rows(), _created_rows())
        return rank(
            events,
            now,
            probe=probe or probe_paths,
            config_dir=_config_dir(),
            temp_dirs=_temp_dirs(),
            last_path=_last_path(),
            home=norm("~"),
            homes=[_real_home()],
        )
    except Exception:  # noqa: BLE001 — no row is better than a broken window
        return []


_CACHE: Dict[str, object] = {"at": 0.0, "rows": None}
_CACHE_LOCK = threading.Lock()


def cached(
    read_fn: Callable[[], List[dict]] = read, ttl: float = CACHE_S
) -> List[dict]:
    """:func:`read`, kept for ``ttl`` seconds. Blocking on a miss."""
    with _CACHE_LOCK:
        rows = _CACHE["rows"]
        if rows is not None and time.monotonic() - float(_CACHE["at"]) < ttl:  # type: ignore[arg-type]
            return list(rows)  # type: ignore[arg-type]
    rows = read_fn()
    with _CACHE_LOCK:
        _CACHE["rows"] = list(rows)
        _CACHE["at"] = time.monotonic()
    return list(rows)


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE["rows"] = None
        _CACHE["at"] = 0.0


__all__ = [
    "LIMIT",
    "cached",
    "clear_cache",
    "excluded",
    "fade",
    "gather_events",
    "label_names",
    "main_checkout",
    "probe_paths",
    "rank",
    "read",
    "score",
    "short_path",
]
