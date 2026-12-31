"""Where should a new session run? A cheap, local guess from its prompt.

``POST /api/repo-guess {prompt}`` (the New dialog's pre-selected place), and
every create that names no folder but asks for a guess (``guess_place: true``
on ``POST /api/instances``: voice, the To-do list, MCP ``spawn_session`` from
a General session) answer with the same :func:`guess`:

    {"kind": "repo" | "general", "path": "/abs/repo" | "", "name": "app",
     "why": "named in the prompt", "confident": true,
     "alternatives": [{"kind", "path", "name", "why"}, …]}

NO MODEL, NO NETWORK, NO GIT: keyword scoring over things already on disk —

* the repos MindFlock knows (recent folders: the last pick, live sessions,
  the recently-closed store; the dialog's suggestion ladder);
* what past sessions in each repo were about (their titles and tasks, live
  and recently closed), and which past sessions were General;
* each repo's folder name and the words of its README (first few KB, cached
  by mtime).

Each candidate gets a score from four signals, each worth a few words of
"why": the repo is NAMED in the prompt (its folder name, or a word of it);
the prompt is LIKE past sessions there (shared rare words, IDF-weighted, a
little recency); its README MENTIONS the prompt's rare words; and a small
prior for the most recently used repos. General competes on the same terms:
its "history" is past General sessions, and a prompt that reads like a
question or a chore about the computer (``how do I``, ``what is``, ``disk``,
``install``, ``download``…) with nothing that points at a repo leans General.

Being wrong is cheap — the dialog shows the guess with its reason and one
click changes it, and "Move to repo…" moves a session that started in the
wrong place — so the guesser prefers a quick honest answer to a slow clever
one. When nothing stands out it says General ("no project folder"),
never a random repo.
"""

from __future__ import annotations

import functools
import math
import os
import re
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple

#: Bytes of a README read for its keywords.
README_BYTES = 6000
#: Most README keywords kept per repo.
README_WORDS = 80
#: Most candidate repos scored.
MAX_REPOS = 30
#: Most history records read.
MAX_HISTORY = 400
#: A repo must score at least this to be guessed over General.
REPO_FLOOR = 1.5
#: General's reason when nothing at all points anywhere: no clue either way
#: (``core.work_place`` reads it as "not plainly about something else").
NOTHING_WHY = "no project folder"
#: Half-life of a past session's weight (days).
HALF_LIFE_DAYS = 21.0

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]+")

STOPWORDS = frozenset("""
    a about above after again against all also am an and any are as at be
    because been before being below between both but by can could did do does
    doing done down during each few for from further get got had has have
    having he her here hers him his how i if in into is it its itself just
    let lets like make me more most my myself need no nor not now of off on
    once only or other our out over own please same she should so some such
    than that the their them then there these they this those through to too
    under until up us very want was we were what when where which while who
    why will with would you your yours yourself thing things stuff way new
    use using used one two also really maybe something anything everything
    look looks see sure ok okay still want wants try trying add fix make
    work working works change changes update file files code session
    sessions please thanks thank help hey hi can't don't it's i'm i've
    """.split())

#: Words that say "this is about the computer / the world, not a codebase".
GENERAL_WORDS = frozenset("""
    computer laptop machine disk disks space storage memory ram cpu battery
    wifi network internet download downloads install uninstall upgrade
    printer bluetooth screen monitor display desktop windows mac macos
    linux wsl ubuntu brew apt homebrew folder folders photos pictures music
    videos documents email emails calendar weather news recipe recipes
    explain meaning define definition translate summarize summary article
    paper book travel flight flights hotel price prices buy shopping compare
    research question questions learn learning idea ideas plan trip
    convert pdf spreadsheet excel csv backup backups clean cleanup zip unzip
    password passwords browser chrome firefox safari ssh vpn dns
    """.split())

#: The part of GENERAL_WORDS that is about THIS computer (the why says "about
#: the computer"); the rest is about the world ("not about code").
COMPUTER_WORDS = frozenset("""
    computer laptop machine disk disks space storage memory ram cpu battery
    wifi network internet download downloads install uninstall upgrade
    printer bluetooth screen monitor display desktop windows mac macos
    linux wsl ubuntu brew apt homebrew folder folders photos pictures music
    videos documents backup backups clean cleanup zip unzip browser chrome
    firefox safari ssh vpn dns
    """.split())

#: Phrases that open a question rather than a task in a codebase.
_QUESTION_RE = re.compile(
    r"^\s*(what|whats|what's|why|who|when|where|which|how|is|are|can|could|"
    r"should|does|do|explain|tell me|teach me|help me understand|compare)\b",
    re.I,
)

#: Words that point at code (a repo task) even with no repo named.
CODE_WORDS = frozenset("""
    bug bugs test tests failing flaky refactor function class module
    endpoint api route routes component frontend backend build lint
    typescript python react commit commits branch merge pr pull ci
    deploy migration schema database query handler server client
    """.split())


def _stem(word: str) -> str:
    w = word.lower()
    for suf in ("ing", "ies", "ed", "es", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def words(text: str) -> List[str]:
    """Lower-cased, lightly stemmed content words of ``text`` (stopwords and
    one/two-letter words dropped). ``camelCase`` and ``snake_case`` split.
    (Kept for the texts seen lately: every session's task and name is read
    again for each typed line.)"""
    return list(_words(str(text or "")))


@functools.lru_cache(maxsize=8192)
def _words(text: str) -> tuple:
    out: List[str] = []
    for raw in _WORD_RE.findall(re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")):
        w = raw.lower()
        if len(w) < 3 or w in STOPWORDS:
            continue
        out.append(_stem(w))
    return tuple(out)


#: Parent folders whose name says nothing about the repo inside.
_CONTAINER_DIRS = frozenset(
    "code projects project src dev work repos git github development home "
    "users workspace workspaces documents".split()
)


def parent_name(path: str) -> str:
    """The repo's parent folder name when it says something about the repo
    (``~/MindFlock/app`` → ``MindFlock``), "" for ``$HOME`` and generic
    containers (``~/code``, ``~/projects``…)."""
    norm = os.path.normpath(path or "")
    parent = os.path.dirname(norm)
    if not parent or parent == norm:
        return ""
    home = os.path.normpath(os.path.expanduser("~"))
    name = os.path.basename(parent)
    if parent == home or os.path.dirname(parent) == os.path.dirname(home) == parent:
        return ""
    if not name or name.lower() in _CONTAINER_DIRS or parent == os.sep:
        return ""
    return name


def name_parts(path: str) -> List[str]:
    """The words of a repo folder's name: ``sitecheck-bot7`` → ``sitecheck``,
    ``bot7``, ``bot``; ``MindFlock`` → ``mind``, ``flock``, ``mindflock``."""
    base = os.path.basename(os.path.normpath(path or "")) or ""
    parts = set()
    whole = re.sub(r"[^a-z0-9]", "", base.lower())
    if len(whole) >= 3:
        parts.add(whole)
    for piece in re.split(r"[-_.\s]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", base)):
        p = piece.lower()
        if len(p) >= 3 and p not in STOPWORDS:
            parts.add(p)
            alpha = re.sub(r"\d+$", "", p)
            if len(alpha) >= 3:
                parts.add(alpha)
    return sorted(parts)


# --- README keywords (cached by mtime) ------------------------------------ #
_README_CACHE: Dict[str, tuple] = {}
_README_LOCK = threading.Lock()
_README_NAMES = ("README.md", "README.rst", "README.txt", "README", "readme.md")


def readme_words(repo: str) -> List[str]:
    """The most frequent content words of ``repo``'s README (first
    :data:`README_BYTES`), cached until the file changes. ``[]`` without one."""
    for name in _README_NAMES:
        path = os.path.join(repo, name)
        try:
            mtime = os.stat(path).st_mtime
        except OSError:
            continue
        with _README_LOCK:
            hit = _README_CACHE.get(path)
        if hit is not None and hit[0] == mtime:
            return list(hit[1])
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read(README_BYTES)
        except OSError:
            return []
        counts: Dict[str, int] = {}
        for w in words(text):
            counts[w] = counts.get(w, 0) + 1
        top = [w for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        top = top[:README_WORDS]
        with _README_LOCK:
            _README_CACHE[path] = (mtime, tuple(top))
        return top
    return []


# --- scoring ---------------------------------------------------------------- #
def _idf(docs: Iterable[Iterable[str]]) -> Callable[[str], float]:
    df: Dict[str, int] = {}
    n = 0
    for doc in docs:
        n += 1
        for w in set(doc):
            df[w] = df.get(w, 0) + 1

    def idf(w: str) -> float:
        return math.log((n + 1.0) / (df.get(w, 0) + 0.5)) + 0.2

    return idf


@functools.lru_cache(maxsize=4096)
def _real(path: str) -> str:
    """``os.path.realpath``, kept: the same folders come back every line."""
    return os.path.realpath(path)


def _history_rows(history: List[dict]) -> Tuple[tuple, Dict[str, int], dict]:
    """``history`` as ``((row, words), …)``, in how many rows each word is,
    and the rows each word is in (their places, in order): worked out once
    while the history stays the same (every typed line asks again)."""
    key = tuple(
        (
            str(h.get("title") or ""),
            str(h.get("task") or ""),
            str(h.get("repo") or ""),
            bool(h.get("general")),
            float(h.get("at") or 0),
        )
        for h in history[:MAX_HISTORY]
    )
    return _prepared_history(key)


@functools.lru_cache(maxsize=16)
def _prepared_history(key: tuple) -> Tuple[tuple, Dict[str, int], dict]:
    rows, df, holders = [], {}, {}
    for title, task, repo, general, at in key:
        ws = frozenset(words(("%s %s" % (title, task)).replace("-", " ")))
        if not ws:
            continue
        h = {
            "title": title,
            "task": task,
            "repo": _real(repo) if repo else "",
            "general": general,
            "at": at,
        }
        for w in ws:
            df[w] = df.get(w, 0) + 1
            holders.setdefault(w, []).append(len(rows))
        rows.append((h, ws))
    return tuple(rows), df, {w: tuple(i) for w, i in holders.items()}


def _sharing(rows: tuple, at: dict, pset: set) -> Tuple[Dict[str, list], list]:
    """The history rows that share a word with the prompt, in their order:
    by repo, and the General ones. A row sharing none adds nothing to any
    score, so only these are looked at (400 rows for each of 30 repos was
    most of a guess, and a guess is asked per piece of a typed line)."""
    hits = set()
    for w in pset:
        hits.update(at.get(w, ()))
    by_repo: Dict[str, list] = {}
    general: list = []
    for i in sorted(hits):
        h, ws = rows[i]
        if h.get("general"):
            general.append((h, ws))
        else:
            by_repo.setdefault(h["repo"], []).append((h, ws))
    return by_repo, general


def _idf_with(
    df: Dict[str, int], n: int, more: Iterable[Iterable[str]]
) -> Callable[[str], float]:
    """:func:`_idf` over ``n`` documents counted in ``df`` and ``more``
    (``df`` is the history's, kept between lines: read, never copied)."""
    extra: Dict[str, int] = {}
    for doc in more:
        n += 1
        for w in set(doc):
            extra[w] = extra.get(w, 0) + 1

    def idf(w: str) -> float:
        return math.log((n + 1.0) / (df.get(w, 0) + extra.get(w, 0) + 0.5)) + 0.2

    return idf


def _decay(at: float, now: float) -> float:
    if not at:
        return 0.5
    days = max(0.0, (now - at) / 86400.0)
    return 0.5 ** (days / HALF_LIFE_DAYS)


def _quote(text: str, limit: int = 32) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _written(path: str, lowered: str) -> bool:
    """Whether the folder's own name stands in ``lowered`` as written,
    hyphens and dots kept ("acme-web" in "bump the deps in acme-web"): the
    whole name, not just its words (judge 10 newcomer 2: "acme" alone made
    acme-api as likely, and its history won)."""
    base = os.path.basename(os.path.normpath(path or "")).lower() if path else ""
    if len(base) < 4:
        return False
    return bool(
        re.search(r"(?<![a-z0-9_.-])%s(?![a-z0-9_-])" % re.escape(base), lowered)
    )


def guess(
    prompt: str,
    repos: List[str],
    history: List[dict],
    readme_of: Optional[Callable[[str], List[str]]] = None,
    now: Optional[float] = None,
) -> dict:
    """Score every repo in ``repos`` (newest-used first) and General for
    ``prompt``; return the best with its reason (see the module docstring).

    ``history`` rows: ``{"title", "task", "repo", "general": bool, "at":
    epoch}`` — the repo a past session worked in ("" for a General one).
    ``readme_of(repo)`` returns README keywords (default :func:`readme_words`).
    Pure but for ``readme_of``.
    """
    now = time.time() if now is None else now
    readme_of = readme_of or readme_words
    seen = set()
    cands: List[str] = []
    for r in repos:
        if not r:
            continue
        key = _real(r)
        if key in seen:
            continue
        seen.add(key)
        cands.append(key)
        if len(cands) >= MAX_REPOS:
            break

    pwords = words(prompt)
    pset = set(pwords)
    rows, hist_df, hist_at = _history_rows(history)
    sharing, sharing_general = _sharing(rows, hist_at, pset)
    readmes = {r: set(readme_of(r)) for r in cands}
    idf = _idf_with(hist_df, len(rows), readmes.values())

    results = []
    for rank, repo in enumerate(cands):
        score = 0.0
        why = ""
        # 1. Named in the prompt: the folder's whole name (or its parent's,
        # for ~/MindFlock/app) counts more than one word of it.
        lowered = (prompt or "").lower()
        squashed = re.sub(r"[^a-z0-9]", "", lowered)

        def _said(part: str) -> bool:
            return part in pset or (
                part in lowered
                and bool(
                    re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(part), lowered)
                )
            )

        named: List[str] = []
        name_score = 0.0
        for parts, whole_w, part_w in (
            (name_parts(repo), 5.0, 2.0),
            (name_parts(parent_name(repo)) if parent_name(repo) else [], 3.5, 1.0),
        ):
            if not parts:
                continue
            whole = max(parts, key=len)
            if (
                len(whole) >= 4
                and whole in squashed
                and (_said(whole) or _written(repo if whole_w == 5.0 else "", lowered))
            ):
                name_score += whole_w
                named.append(whole)
                continue
            for p in parts:
                if p == whole or not _said(p):
                    continue
                # A short part ("bot", "app", "lab") is a hint, never the reason.
                if len(p) <= 3:
                    name_score += part_w * 0.4
                else:
                    name_score += part_w
                    named.append(p)
        score += name_score
        if named:
            why = "“%s” is named in the prompt" % max(named, key=len)
        # 2. Like past sessions there.
        best_row, best_sim, hist, best_n = None, 0.0, 0.0, 0
        for h, ws in sharing.get(repo, ()):
            shared = pset & ws
            sim = sum(idf(w) for w in shared) * _decay(float(h.get("at") or 0), now)
            hist += sim
            if sim > best_sim:
                best_row, best_sim = h, sim
            best_n = max(best_n, len(shared))
        hist_score = min(hist, 6.0) * 0.6
        # One shared word ("test") is a hint, not a reason: a past session
        # counts as evidence when it shares two words with the prompt.
        hist_evidence = hist_score >= 0.8 and best_n >= 2
        score += hist_score
        if best_row is not None and not why and hist_evidence:
            why = "like “%s”" % _quote(best_row.get("task") or best_row.get("title"))
        # 3. The README mentions the prompt's words.
        shared_rd = pset & readmes.get(repo, set())
        rd_score = min(sum(idf(w) for w in shared_rd), 5.0) * 0.4
        score += rd_score
        if shared_rd and not why and rd_score >= 0.8:
            top = max(shared_rd, key=idf)
            why = "its README mentions “%s”" % top
        # 4. Recently used (a tie-breaker, never a reason on its own).
        score += max(0.0, 0.6 - 0.1 * rank)
        results.append(
            {
                "kind": "repo",
                "path": repo,
                "name": os.path.basename(repo) or repo,
                "score": round(score, 3),
                "why": why or "recently used",
                "evidence": bool(named or hist_evidence or rd_score >= 0.8),
            }
        )

    # General: past General sessions, the computer/question vocabulary.
    g_score, g_why = 0.0, ""
    g_hist, g_best, g_row, g_n = 0.0, 0.0, None, 0
    for h, ws in sharing_general:
        shared = pset & ws
        sim = sum(idf(w) for w in shared) * _decay(float(h.get("at") or 0), now)
        g_hist += sim
        if sim > g_best:
            g_best, g_row, g_n = sim, h, len(shared)
    g_score += min(g_hist, 6.0) * 0.6
    # As for a repo: one shared word is a coincidence, not a "like …".
    if g_row is not None and g_score >= 0.8 and g_n >= 2:
        g_why = "like “%s”" % _quote(g_row.get("task") or g_row.get("title"))
    gw = [w for w in pwords if w in GENERAL_WORDS]
    code = [w for w in pwords if w in CODE_WORDS]
    if _QUESTION_RE.search(prompt or "") and not code:
        g_score += 1.2
        g_why = g_why or "a general question"
    if gw:
        g_score += 1.0 + 0.5 * len(set(gw))
        cw = [w for w in gw if w in COMPUTER_WORDS]
        g_why = g_why or (
            "about the computer (“%s”)" % cw[0]
            if cw
            else "not about code (“%s”)" % gw[0]
        )
    general = {
        "kind": "general",
        "path": "",
        "name": "General",
        "score": round(g_score, 3),
        "why": g_why or NOTHING_WHY,
    }

    results.sort(key=lambda r: -r["score"])
    best = results[0] if results else None
    if (
        best is not None
        and best["evidence"]
        and best["score"] >= REPO_FLOOR
        and (best["score"] > g_score)
    ):
        pick = best
        runner = results[1]["score"] if len(results) > 1 else 0.0
        confident = best["score"] - max(runner, g_score) >= 1.0
    elif best is not None and code and not best["evidence"] and g_score < 1.0:
        # A code task with no clue which repo: the most recent one, said so.
        pick = dict(best, why="a code task; your most recent repo")
        confident = False
    else:
        pick = general
        confident = g_score >= 1.0 and (best is None or g_score - best["score"] >= 1.0)
    alts = [general] + results
    alternatives = [
        {k: a[k] for k in ("kind", "path", "name", "why")}
        for a in alts
        if not (a["kind"] == pick["kind"] and a["path"] == pick["path"])
    ][:4]
    return {
        "kind": pick["kind"],
        "path": pick["path"],
        "name": pick["name"],
        "why": pick["why"],
        "confident": bool(confident),
        "alternatives": alternatives,
    }


# --- inputs from the running server ---------------------------------------- #
def _epoch(value) -> float:
    try:
        if hasattr(value, "timestamp"):
            return float(value.timestamp())
        if isinstance(value, str) and value:
            import datetime as _dt

            return _dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def history_rows(instances: Iterable, closed: Iterable[dict]) -> List[dict]:
    """Past and present sessions as :func:`guess` history rows: live engine
    instances (their repo: the worktree's repo, else the folder) and
    recently-closed entries (their stored instance data)."""
    from backend.session import general as _general

    rows: List[dict] = []
    for inst in instances:
        try:
            wt = getattr(inst, "_git_worktree", None)
            repo = (wt.GetRepoPath() if wt is not None else "") or inst.Path or ""
            gen = bool(getattr(inst, "General", False)) or _general.IsGeneralFolder(
                repo
            )
            rows.append(
                {
                    "title": inst.Title,
                    "task": getattr(inst, "Task", "") or "",
                    "repo": "" if gen else repo,
                    "general": gen,
                    "at": _epoch(getattr(inst, "UpdatedAt", None)),
                }
            )
        except Exception:  # noqa: BLE001 — one odd row is skipped
            continue
    for entry in closed:
        if not isinstance(entry, dict):
            continue
        data = entry.get("data") if isinstance(entry.get("data"), dict) else {}
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        repo = str(wt.get("repo_path") or data.get("path") or entry.get("folder") or "")
        gen = bool(data.get("general")) or _general.IsGeneralFolder(repo)
        rows.append(
            {
                "title": str(entry.get("title") or ""),
                "task": str(data.get("task") or ""),
                "repo": "" if gen else repo,
                "general": gen,
                "at": _epoch(entry.get("closed_at")),
            }
        )
    return rows


def guess_now(prompt: str) -> dict:
    """:func:`guess` over the running server's repos and history. Blocking
    (a settings read, the closed store, a few README stats): call off the
    loop."""
    from backend.session import general as _general
    from backend.web import server as srv
    from backend.web.core import recently_closed as _rc

    repos: List[str] = []
    try:
        repos = [p for p in srv._recent_repo_paths() if p]
    except Exception:  # noqa: BLE001
        repos = []
    closed: list = []
    try:
        closed = _rc._load_recently_closed()
    except Exception:  # noqa: BLE001
        closed = []
    try:
        live = list(srv.ENGINE.instances.values())
    except Exception:  # noqa: BLE001
        live = []
    rows = history_rows(live, closed)
    # Repos past sessions used that fell off the recent ladder still count.
    for r in rows:
        if r["repo"] and r["repo"] not in repos:
            repos.append(r["repo"])
    repos = [
        r
        for r in repos
        if os.path.isdir(r)
        and not _general.IsGeneralFolder(r)
        and os.path.exists(os.path.join(r, ".git"))
    ]
    return guess(prompt, repos, rows)


__all__ = ["guess", "guess_now", "history_rows", "name_parts", "readme_words", "words"]
