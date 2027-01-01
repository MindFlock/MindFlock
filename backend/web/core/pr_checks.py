"""A session's pull request, check by check: rows, failed-job log tails, the
"Fix checks" and "Resolve comments" prompts, and the one next step.

:mod:`backend.web.core.github_pr` answers ONE word about a PR's CI
(``ok | failed | pending | none | unknown``) — what the stage chip, the merge
gate and a route's CI checks stop need. This module answers the question
that word leaves open, "which check, and why": one row per check (name,
state, duration, link) and, for a failed GitHub Actions job, the end of its
log. From those it builds the prompt behind **Fix checks**, and from the
PR's unresolved review threads the prompt behind **Resolve comments**; both
go to the session through its prompt queue (:mod:`prompt_queue`), so they
land between turns, never inside one.

Auth is the one GitHub chain MindFlock already has
(:func:`github_pr.api_token`: Settings → ``$GH_TOKEN``/``$GITHUB_TOKEN`` →
``gh auth token`` → config.toml): a logged-in ``gh`` is used through its
token, nothing new is asked for. Reading a job log needs the token's
``actions: read`` (a classic token's ``repo`` scope has it); without it the
row says so and the prompt falls back to the check's own summary.

Limits, and why:

* :data:`FIX_MAX_CHECKS` = 5 failed checks per prompt. Past five the cause
  is almost always shared (a broken build fails every job after it), and the
  agent fixes the first ones and pushes again anyway.
* :data:`TAIL_LINES` = 100 lines, :data:`TAIL_CHARS` = 6,000 characters per
  check. Timestamps are stripped first (GitHub prefixes every line with 29
  characters of one), and the window ENDS a few lines after the last
  ``##[error]`` marker, so the post-job cleanup GitHub prints after a
  failure does not push the error out of it. 100 such lines hold a pytest
  short summary or a tsc error list; 5 × 6,000 characters keep the whole
  prompt near 30 KB, which a paste delivers reliably and which leaves the
  agent's context for the fix.
* :data:`SCAN_BYTES` = 256 KiB: only the end of a log is downloaded (an
  HTTP range request); a server that ignores the range is read to at most
  :data:`MAX_READ_BYTES` and then given up on rather than buffered whole.

Politeness: rows are cached per (repo, ref) for :data:`PENDING_TTL_S`
while something runs and :data:`DONE_TTL_S` once all finished; a finished
job's log never changes, so tails are cached by job id; review threads for
:data:`COMMENTS_TTL_S`. A rate-limit answer (403/429 with no requests left,
or ``Retry-After``) stops every call here until GitHub's reset time and the
last good answer is served with ``rate_limited_until``.

Everything taken from GitHub is third-party text (check names, summaries,
log lines, review comments): it reaches a prompt only through
:func:`backend.untrusted_text.fence` / :func:`~backend.untrusted_text.inline`.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import OrderedDict
from typing import Any, Dict, List, Mapping, Optional, Tuple

from backend import untrusted_text
from backend import gitutil as _gitutil

_logger = logging.getLogger(__name__)

__all__ = [
    "FIX_MAX_CHECKS",
    "TAIL_LINES",
    "TAIL_CHARS",
    "SCAN_BYTES",
    "NEXT_STEPS",
    "read_checks",
    "log_tail",
    "unresolved_threads",
    "tail_lines",
    "fix_checks_prompt",
    "resolve_comments_prompt",
    "next_step",
    "summarize",
    "router",
]

_API = "https://api.github.com"
_HTTP_TIMEOUT_S = 30

#: Failed checks one Fix checks prompt carries.
FIX_MAX_CHECKS = 5
#: Lines of one failed job's log kept (after timestamps are stripped).
TAIL_LINES = 100
#: Characters of one failed job's log kept (the end of the tail).
TAIL_CHARS = 6000
#: Bytes of a job log downloaded (the end of it).
SCAN_BYTES = 256 * 1024
#: A log server that ignores the range request is read this far, no further.
MAX_READ_BYTES = 8 * 1024 * 1024
#: Lines kept after the last ``##[error]`` marker.
_AFTER_ERROR_LINES = 3
#: Review threads one Resolve comments prompt carries, and the characters
#: of one comment it quotes.
RESOLVE_MAX_THREADS = 20
COMMENT_CHARS = 3000

#: Row cache lifetimes: short while a check is still running, longer once
#: every check finished (only a re-run changes those).
PENDING_TTL_S = 15.0
DONE_TTL_S = 120.0
#: Review threads change at human speed.
COMMENTS_TTL_S = 120.0
#: A forced refresh (the person pressed ↻) is still at most this often.
FORCE_MIN_S = 5.0
#: Finished-job log tails kept in memory.
_LOG_CACHE_MAX = 64

#: Check-run conclusions that mean "this check failed" — github_pr's list,
#: so a row and the one-word verdict never disagree.
_FAILED = (
    "failure",
    "timed_out",
    "cancelled",
    "action_required",
    "startup_failure",
    "stale",
)
_SKIPPED = ("skipped", "neutral")
#: Row order: what needs someone first.
_ORDER = {"failed": 0, "pending": 1, "passed": 2, "skipped": 3}

# Module state: caches and the rate-limit gate (one per process; the server
# is the only caller).
_ROWS: Dict[Tuple[str, str], Tuple[float, float, dict]] = {}
_LOGS: "OrderedDict[Tuple[str, int], dict]" = OrderedDict()
_THREADS: Dict[Tuple[str, int], Tuple[float, float, dict]] = {}
_RATE_UNTIL = 0.0


def _now() -> float:
    return time.time()


# --------------------------------------------------------------------------- #
# HTTP (the one seam tests stub)
# --------------------------------------------------------------------------- #
def _rate_limit_until(status: int, headers: Mapping[str, str]) -> float:
    """The epoch to wait until when ``status``/``headers`` say "rate limited",
    else 0."""
    if status not in (403, 429):
        return 0.0
    h = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    retry = h.get("retry-after", "")
    if retry.isdigit():
        return _now() + max(1, int(retry))
    if h.get("x-ratelimit-remaining") == "0":
        reset = h.get("x-ratelimit-reset", "")
        if reset.isdigit():
            return max(_now() + 1, float(reset))
        return _now() + 60
    if status == 429:
        return _now() + 60
    return 0.0


async def _api(
    path: str, *, token: str, params: Optional[dict] = None
) -> Tuple[int, Any, Dict[str, str]]:
    """``GET`` one GitHub API path → ``(status, json_or_text, headers)``;
    ``(0, error, {})`` when it never completed."""
    import aiohttp

    headers = {
        "Authorization": "Bearer {}".format(token),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        timeout = aiohttp.ClientTimeout(total=_HTTP_TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(_API + path, headers=headers, params=params) as resp:
                try:
                    data = await resp.json(content_type=None)
                except Exception:  # noqa: BLE001 — non-JSON error page
                    data = await resp.text()
                return resp.status, data, dict(resp.headers)
    except Exception as err:  # noqa: BLE001 — network faults are a normal outcome
        return 0, str(err), {}


async def _read_end(resp, keep: int, cap: int) -> Optional[bytes]:
    """The last ``keep`` bytes of a response body, reading at most ``cap``;
    None when the body is longer than ``cap``."""
    buf = bytearray()
    total = 0
    async for chunk in resp.content.iter_chunked(64 * 1024):
        total += len(chunk)
        if total > cap:
            return None
        buf.extend(chunk)
        if len(buf) > keep * 2:
            del buf[: len(buf) - keep]
    return bytes(buf[-keep:])


async def _fetch_job_log(slug: str, job_id: int, token: str) -> Tuple[str, str]:
    """``(text, error)``: the end of GitHub Actions job ``job_id``'s log.

    The logs endpoint answers with a redirect to a short-lived download URL;
    that URL is asked for its last :data:`SCAN_BYTES` only (a range request,
    without the token: it is pre-signed and belongs to another host)."""
    import aiohttp

    url = "{}/repos/{}/actions/jobs/{}/logs".format(_API, slug, int(job_id))
    auth = {
        "Authorization": "Bearer {}".format(token),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        timeout = aiohttp.ClientTimeout(total=_HTTP_TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url, headers=auth, allow_redirects=False) as resp:
                until = _rate_limit_until(resp.status, dict(resp.headers))
                if until:
                    _set_rate_limit(until)
                    return "", "GitHub's rate limit is reached"
                if resp.status in (301, 302, 303, 307, 308):
                    where = resp.headers.get("Location") or ""
                elif resp.status == 200:
                    raw = await _read_end(resp, SCAN_BYTES, MAX_READ_BYTES)
                    if raw is None:
                        return "", "the log is too large to read"
                    return raw.decode("utf-8", "replace"), ""
                elif resp.status in (401, 403):
                    return "", (
                        "the GitHub token can't read Actions logs "
                        "(it needs actions: read)"
                    )
                elif resp.status in (404, 410):
                    return (
                        "",
                        "GitHub has no log for this job (expired or not an Actions job)",
                    )
                else:
                    return "", "GitHub answered HTTP %d for the log" % resp.status
            if not where:
                return "", "GitHub gave no log address"
            rng = {"Range": "bytes=-%d" % SCAN_BYTES}
            async with session.get(where, headers=rng) as resp:
                if resp.status in (404, 410):
                    return (
                        "",
                        "GitHub kept no log for this job (a cancelled job often has none)",
                    )
                if resp.status not in (200, 206):
                    return "", "the log download answered HTTP %d" % resp.status
                raw = await _read_end(resp, SCAN_BYTES, MAX_READ_BYTES)
                if raw is None:
                    return "", "the log is too large to read"
                text = raw.decode("utf-8", "replace")
                if resp.status == 206 and "\n" in text:
                    # A range starts mid-line: drop the partial first line.
                    text = text.split("\n", 1)[1]
                return text, ""
    except Exception as err:  # noqa: BLE001 — offline, TLS, timeout
        return "", "couldn't download the log: %s" % (str(err) or type(err).__name__)


def _set_rate_limit(until: float) -> None:
    global _RATE_UNTIL
    _RATE_UNTIL = max(_RATE_UNTIL, float(until))


def rate_limited_until() -> float:
    """The epoch GitHub's rate limit lifts (0 when not limited)."""
    return _RATE_UNTIL if _RATE_UNTIL > _now() else 0.0


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
def _iso(ts: Any) -> Optional[float]:
    if not ts or not isinstance(ts, str):
        return None
    try:
        from datetime import datetime

        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


_JOB_RE = re.compile(r"/job/(\d+)")


def _job_id(run: dict) -> Optional[int]:
    """The Actions job behind a check run: the ``/job/<id>`` in its details
    link, else the run's own id when GitHub Actions made it (the two are the
    same number there). None for any other app's check."""
    m = _JOB_RE.search(str(run.get("details_url") or run.get("html_url") or ""))
    if m:
        return int(m.group(1))
    app = run.get("app") if isinstance(run.get("app"), dict) else {}
    if str(app.get("slug") or "") == "github-actions" and isinstance(
        run.get("id"), int
    ):
        return int(run["id"])
    return None


def _run_row(run: dict, now: float) -> dict:
    status = str(run.get("status") or "")
    conclusion = str(run.get("conclusion") or "")
    if status != "completed":
        state = "pending"
    elif conclusion in _FAILED:
        state = "failed"
    elif conclusion in _SKIPPED:
        state = "skipped"
    else:
        state = "passed"
    started = _iso(run.get("started_at"))
    ended = _iso(run.get("completed_at"))
    seconds: Optional[float] = None
    if started is not None:
        seconds = max(0.0, (ended if ended is not None else now) - started)
    app = run.get("app") if isinstance(run.get("app"), dict) else {}
    output = run.get("output") if isinstance(run.get("output"), dict) else {}
    row = {
        "id": "c%s" % run.get("id"),
        "kind": "check",
        "name": str(run.get("name") or "check"),
        "state": state,
        "conclusion": conclusion or status,
        "seconds": round(seconds, 1) if seconds is not None else None,
        "url": str(run.get("html_url") or run.get("details_url") or ""),
        "app": str(app.get("name") or ""),
        "job_id": _job_id(run),
        "summary": str(output.get("title") or "")[:300],
    }
    text = str(output.get("summary") or "")
    if text and state == "failed":
        row["detail"] = text[:4000]
    return row


def _status_row(st: dict) -> dict:
    s = str(st.get("state") or "")
    state = {"success": "passed", "failure": "failed", "error": "failed"}.get(
        s, "pending"
    )
    return {
        "id": "s%s" % st.get("id", st.get("context", "")),
        "kind": "status",
        "name": str(st.get("context") or "status"),
        "state": state,
        "conclusion": s,
        "seconds": None,
        "url": str(st.get("target_url") or ""),
        "app": "",
        "job_id": None,
        "summary": str(st.get("description") or "")[:300],
    }


def summarize(rows: List[dict]) -> dict:
    """``{verdict, total, failed, pending, passed, skipped}`` for check rows —
    the same verdict :func:`github_pr.pr_checks` gives (failed outranks
    pending outranks ok; no rows is ``none``)."""
    count = {k: 0 for k in ("failed", "pending", "passed", "skipped")}
    for r in rows:
        count[r.get("state", "pending")] = count.get(r.get("state", "pending"), 0) + 1
    if count["failed"]:
        verdict = "failed"
    elif count["pending"]:
        verdict = "pending"
    elif rows:
        verdict = "ok"
    else:
        verdict = "none"
    return dict(count, verdict=verdict, total=len(rows))


def _sort(rows: List[dict]) -> List[dict]:
    return sorted(rows, key=lambda r: (_ORDER.get(r["state"], 9), r["name"].lower()))


async def _token_and_slug(wt: str) -> Tuple[str, str, str]:
    """``(token, slug, why_not)`` for the workspace's GitHub repo."""
    from backend.web.core import github_pr as _gh

    ref = await asyncio.to_thread(_gh.repo_ref, wt) if wt else None
    if ref is None:
        return "", "", "this repo has no GitHub remote"
    token = await _gh.api_token()
    if not token:
        return "", ref.slug, "no GitHub token is set up"
    return token, ref.slug, ""


async def read_checks(wt: str, ref: str, *, force: bool = False) -> dict:
    """Every check on ``ref`` (a head sha, else the branch) in ``wt``'s
    GitHub repo — ``{"checks": [row], "summary", "head_sha", "fetched_at",
    "why", "rate_limited_until"}``. Cached (see the module docstring); never
    raises. ``why`` is set when the checks could not be read at all."""
    out: Dict[str, Any] = {
        "checks": [],
        "summary": summarize([]),
        "head_sha": "",
        "fetched_at": 0.0,
        "why": "",
        "rate_limited_until": 0.0,
    }
    if not ref:
        out["summary"]["verdict"] = "unknown"
        out["why"] = "the session is not on a branch"
        return out
    token, slug, why = await _token_and_slug(wt)
    if why:
        out["summary"]["verdict"] = "unknown"
        out["why"] = why
        return out
    key = (slug, ref)
    now = _now()
    cached = _ROWS.get(key)
    if cached is not None:
        expires, fetched, doc = cached
        fresh = now < expires
        if (fresh and not force) or (force and now - fetched < FORCE_MIN_S):
            return dict(doc, rate_limited_until=rate_limited_until())
    if rate_limited_until():
        doc = dict(cached[2]) if cached else dict(out)
        if not cached:
            doc["summary"] = dict(doc["summary"], verdict="unknown")
            doc["why"] = "GitHub's rate limit is reached"
        doc["rate_limited_until"] = rate_limited_until()
        return doc

    rows: List[dict] = []
    head = ""
    status, data, headers = await _api(
        "/repos/{}/commits/{}/check-runs".format(slug, ref),
        token=token,
        params={"per_page": "100"},
    )
    until = _rate_limit_until(status, headers)
    if until:
        _set_rate_limit(until)
        return await read_checks(wt, ref)
    if status == 200 and isinstance(data, dict):
        for run in data.get("check_runs") or []:
            if isinstance(run, dict):
                rows.append(_run_row(run, now))
                head = head or str(run.get("head_sha") or "")
    elif status not in (200, 404, 422):
        from backend.web.core.github_pr import _api_message

        out["summary"]["verdict"] = "unknown"
        out["why"] = "GitHub answered: %s" % _api_message(status, data)
        return out

    status, data, headers = await _api(
        "/repos/{}/commits/{}/status".format(slug, ref), token=token
    )
    until = _rate_limit_until(status, headers)
    if until:
        _set_rate_limit(until)
    elif status == 200 and isinstance(data, dict):
        head = head or str(data.get("sha") or "")
        for st in data.get("statuses") or []:
            if isinstance(st, dict):
                rows.append(_status_row(st))

    rows = _sort(rows)
    summary = summarize(rows)
    doc = {
        "checks": rows,
        "summary": summary,
        "head_sha": head or (ref if re.fullmatch(r"[0-9a-f]{40}", ref) else ""),
        "fetched_at": now,
        "why": "",
        "rate_limited_until": 0.0,
    }
    ttl = PENDING_TTL_S if summary["pending"] else DONE_TTL_S
    _ROWS[key] = (now + ttl, now, doc)
    return dict(doc)


# --------------------------------------------------------------------------- #
# Log tails
# --------------------------------------------------------------------------- #
_STAMP_RE = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")


def tail_lines(raw: str, lines: int = TAIL_LINES, chars: int = TAIL_CHARS) -> str:
    """The useful end of a CI log: timestamps stripped, the window ending a
    few lines after the last ``##[error]`` marker (else at the end), at most
    ``lines`` lines and ``chars`` characters (keeping the end)."""
    rows = [_STAMP_RE.sub("", ln) for ln in (raw or "").splitlines()]
    while rows and not rows[-1].strip():
        rows.pop()
    if not rows:
        return ""
    end = len(rows)
    for i in range(len(rows) - 1, -1, -1):
        if "##[error]" in rows[i]:
            end = min(len(rows), i + 1 + _AFTER_ERROR_LINES)
            break
    keep = rows[max(0, end - max(1, int(lines))) : end]
    text = "\n".join(keep)
    if chars > 0 and len(text) > chars:
        text = text[-chars:]
        if "\n" in text:
            text = text.split("\n", 1)[1]
    return text


async def log_tail(wt: str, row: dict) -> dict:
    """``{"tail": str, "error": str}`` for one failed check row: the end of
    its Actions job log (cached by job id), or why there is none."""
    job = row.get("job_id")
    if not isinstance(job, int):
        return {
            "tail": "",
            "error": "this check is not a GitHub Actions job; open it on GitHub",
        }
    token, slug, why = await _token_and_slug(wt)
    if why:
        return {"tail": "", "error": why}
    key = (slug, job)
    hit = _LOGS.get(key)
    if hit is not None:
        _LOGS.move_to_end(key)
        return dict(hit)
    if rate_limited_until():
        return {"tail": "", "error": "GitHub's rate limit is reached"}
    raw, err = await _fetch_job_log(slug, job, token)
    out = {"tail": tail_lines(raw) if raw else "", "error": err}
    if raw and not err and row.get("state") != "pending":
        _LOGS[key] = out
        while len(_LOGS) > _LOG_CACHE_MAX:
            _LOGS.popitem(last=False)
    return dict(out)


# --------------------------------------------------------------------------- #
# Review threads
# --------------------------------------------------------------------------- #
async def unresolved_threads(
    wt: str, number: Optional[int], author: str = "", *, force: bool = False
) -> dict:
    """``{"threads": [{id, path, line, url, comments: [{author, body, url}]}],
    "error": str}`` — the PR's unresolved, not-outdated review threads,
    without the PR author's own comments, through the PR monitor's GraphQL
    read (:func:`backend.ticket_ingestion.pr_comments.fetch_actionable_comments`,
    which also lifts CodeRabbit's "Prompt for AI Agents"). Cached."""
    if not number:
        return {"threads": [], "error": "the session has no pull request"}
    token, slug, why = await _token_and_slug(wt)
    if why:
        return {"threads": [], "error": why}
    key = (slug, int(number))
    now = _now()
    hit = _THREADS.get(key)
    if hit is not None:
        expires, fetched, doc = hit
        if rate_limited_until() or (now < expires and not force):
            return dict(doc)
        if force and now - fetched < FORCE_MIN_S:
            return dict(doc)
    try:
        from datetime import datetime, timezone

        from backend.ticket_ingestion.models import PullRequest
        from backend.ticket_ingestion.pr_comments import fetch_actionable_comments
        from backend.web.core.github_pr import _github_config

        pr = PullRequest(
            number=int(number),
            head_ref="",
            head_sha="",
            base_ref="",
            title="",
            url="",
            author=author or "",
            created_at=datetime.now(timezone.utc),
            repo=slug,
        )
        comments = await fetch_actionable_comments(pr, _github_config())
    except Exception as err:  # noqa: BLE001 — fetch error, no config, offline
        msg = str(err) or type(err).__name__
        return {
            "threads": [],
            "error": "couldn't read the review threads: %s" % msg[:300],
        }
    threads: "OrderedDict[Any, dict]" = OrderedDict()
    for c in comments:
        root = c.reply_to if c.reply_to is not None else c.id
        t = threads.get(root)
        if t is None:
            t = {
                "id": root,
                "path": c.path or "",
                "line": c.line,
                "url": c.url,
                "comments": [],
            }
            threads[root] = t
        t["comments"].append({"author": c.author, "body": c.body, "url": c.url})
    out = {"threads": list(threads.values()), "error": ""}
    _THREADS[key] = (now + COMMENTS_TTL_S, now, out)
    return dict(out)


#: Review threads listed on the checks strip (the rest are counted).
THREADS_SHOWN = 5


def thread_rows(threads: List[dict]) -> List[dict]:
    """The strip's rows for unresolved review threads: ``{path, line, url,
    author, text}`` each — where the thread is in the code (the file view
    opens there), its page on the code host, and the first words of its
    first comment. At most :data:`THREADS_SHOWN`. Pure."""
    out = []
    for t in threads[:THREADS_SHOWN]:
        first = (t.get("comments") or [{}])[0] or {}
        body = " ".join(str(first.get("body") or "").split())
        line = t.get("line")
        out.append(
            {
                "path": str(t.get("path") or ""),
                "line": line if isinstance(line, int) and line > 0 else None,
                "url": str(t.get("url") or first.get("url") or ""),
                "author": str(first.get("author") or ""),
                "text": body[:160] + ("…" if len(body) > 160 else ""),
            }
        )
    return out


# --------------------------------------------------------------------------- #
# Prompts (pure)
# --------------------------------------------------------------------------- #
def _dur(seconds: Any) -> str:
    if not isinstance(seconds, (int, float)):
        return ""
    s = int(seconds)
    if s < 60:
        return "%ds" % s
    if s < 3600:
        return "%dm %02ds" % (s // 60, s % 60)
    return "%dh %02dm" % (s // 3600, (s % 3600) // 60)


def _pr_words(pr: Optional[Mapping[str, Any]], head: str) -> str:
    n = (pr or {}).get("number")
    words = "this branch's pull request" + (" #%s" % n if n else "")
    if head:
        words += " (head %s)" % head[:7]
    return words


def fix_checks_prompt(
    pr: Optional[Mapping[str, Any]],
    failed: List[Mapping[str, Any]],
    head: str = "",
) -> str:
    """The Fix checks prompt: the first :data:`FIX_MAX_CHECKS` failed checks,
    each with its link and its log tail (or the check's own summary) quoted
    as data. ``failed`` rows may carry ``tail`` / ``tail_error``. ``""`` when
    nothing failed."""
    if not failed:
        return ""
    shown = list(failed)[:FIX_MAX_CHECKS]
    more = len(failed) - len(shown)
    lines = [
        "CI checks failed on %s. Find the cause of each failure below, fix it, "
        "run the same check locally where you can, then commit and push."
        % _pr_words(pr, head),
        "",
        "Failed checks (%d%s):"
        % (len(failed), "; the first %d are below" % len(shown) if more else ""),
    ]
    for i, row in enumerate(shown, 1):
        name = untrusted_text.inline(row.get("name") or "check", 120)
        bits = [str(row.get("conclusion") or "failed")]
        if _dur(row.get("seconds")):
            bits.append("after " + _dur(row.get("seconds")))
        lines += ["", "%d. %s (%s)" % (i, name, ", ".join(bits))]
        if row.get("url"):
            lines.append("   " + untrusted_text.inline(row["url"], 300))
        tail = str(row.get("tail") or "")
        if tail:
            lines.append(
                untrusted_text.fence(
                    tail,
                    "the CI log of check %s (its last lines)" % name,
                    max_chars=TAIL_CHARS + 200,
                )
            )
            continue
        said = "\n".join(
            s
            for s in (str(row.get("summary") or ""), str(row.get("detail") or ""))
            if s
        )
        if said.strip():
            lines.append(
                untrusted_text.fence(
                    said, "check %s's own summary" % name, max_chars=TAIL_CHARS
                )
            )
        if row.get("tail_error"):
            lines.append(
                "   (no log: %s)" % untrusted_text.inline(row["tail_error"], 200)
            )
    if more:
        lines += [
            "",
            "%d more failed check(s) not shown: fix these first, push, "
            "and see what is still red." % more,
        ]
    lines += [
        "",
        "Do not skip, disable or loosen a check to make it pass. If a failure is "
        "not caused by this branch (a flaky test, an outage), say so instead of "
        "changing code.",
    ]
    return "\n".join(lines)


def resolve_comments_prompt(
    pr: Optional[Mapping[str, Any]], threads: List[Mapping[str, Any]]
) -> str:
    """The Resolve comments prompt: each unresolved review thread (file,
    line, link, its comments quoted as data), at most
    :data:`RESOLVE_MAX_THREADS`. ``""`` when there are none."""
    if not threads:
        return ""
    shown = list(threads)[:RESOLVE_MAX_THREADS]
    more = len(threads) - len(shown)
    lines = [
        "Reviewers left %d unresolved comment thread%s on %s. For each one: "
        "change the code if the comment is right, or decide it should stay "
        "as it is and say why. Then commit and push, and list what you did "
        "for each thread in your reply."
        % (len(threads), "" if len(threads) == 1 else "s", _pr_words(pr, "")),
    ]
    for i, t in enumerate(shown, 1):
        where = untrusted_text.inline(t.get("path") or "", 200)
        if where and isinstance(t.get("line"), int):
            where += ":%d" % t["line"]
        lines += ["", "%d. %s" % (i, where or "(the PR as a whole)")]
        if t.get("url"):
            lines.append("   " + untrusted_text.inline(t["url"], 300))
        for c in t.get("comments") or []:
            who = untrusted_text.inline(c.get("author") or "someone", 60)
            block = untrusted_text.fence(
                c.get("body") or "",
                "a review comment by %s" % who,
                max_chars=COMMENT_CHARS,
            )
            if block:
                lines.append(block)
    if more:
        lines += ["", "%d more thread(s) not shown; they come next time." % more]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# The one next step (pure)
# --------------------------------------------------------------------------- #
#: Every answer :func:`next_step` can give — a closed set, so each surface
#: maps an id to its own words and never parses a sentence.
NEXT_STEPS = (
    "none",  # nothing to do on the branch (the agent is at work, or no git)
    "wait",  # something is running (a commit, CI): nothing to press
    "resolve_conflicts",
    "fix_commit",  # a pre-commit hook blocked the commit
    "commit",
    "add_remote",
    "pull",  # the remote branch has commits this one lacks
    "push",
    "open_pr",
    "update_branch",  # the base moved and the repo wants an up-to-date branch
    "fix_checks",
    "resolve_comments",
    "merge",
    "done",
)

_LABELS = {
    "none": "",
    "wait": "Wait",
    "resolve_conflicts": "Resolve conflicts",
    "fix_commit": "Fix the commit",
    "commit": "Commit",
    "add_remote": "Add a remote",
    "pull": "Pull",
    "push": "Push",
    "open_pr": "Open PR",
    "update_branch": "Update branch",
    "fix_checks": "Fix checks",
    "resolve_comments": "Resolve comments",
    "merge": "Merge",
    "done": "Merged",
}


def _step(step: str, why: str = "") -> dict:
    return {"step": step, "label": _LABELS[step], "why": why}


def _n(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    if isinstance(value, (list, tuple)):
        return len(value)
    return 0


def next_step(session: Mapping[str, Any]) -> dict:
    """The one thing to do next on a session's branch:
    ``{"step": <one of NEXT_STEPS>, "label": str, "why": str}``.

    Pure: it reads only what it is handed. A ``/api/instances`` row works as
    it is (``stage``, ``has_origin``, ``behind``, ``pr_url``,
    ``merge_state``, ``diff_stat``); a caller that knows more adds it:

    * ``conflicts`` — files with unresolved merge conflicts in the worktree
      (a list or a count),
    * ``checks`` — this module's ``summary`` (``verdict``, ``failed``…),
      which outranks ``merge_state.checks``,
    * ``comments`` — the number of unresolved review threads (None: unknown).

    Order: conflicts → a blocked commit → commit → remote / pull /
    push → open PR → PR conflicts → fix checks → resolve comments → wait for
    checks → update branch → merge → merged.
    """
    s = session or {}
    stage = str(s.get("stage") or "")
    if _n(s.get("conflicts")):
        n = _n(s.get("conflicts"))
        return _step(
            "resolve_conflicts",
            "%d file%s with merge conflicts" % (n, "" if n == 1 else "s"),
        )
    if stage in ("", "provisioning", "loading"):
        return _step("none")
    if stage == "interrupt":
        return _step("fix_commit", "a pre-commit hook blocked the commit")
    if stage == "precommit":
        return _step("wait", "the commit is running its hooks")
    if stage == "agent":
        ds = s.get("diff_stat") if isinstance(s.get("diff_stat"), Mapping) else {}
        if _n(ds.get("files")) or _n(ds.get("additions")) or _n(ds.get("deletions")):
            return _step("commit", "uncommitted changes")
        return _step("none")
    if stage == "committed":
        if s.get("has_origin") is False:
            return _step("add_remote", "this repo has no origin to push to")
        if _n(s.get("behind")):
            return _step(
                "pull",
                "the remote branch has %d commit(s) this one lacks" % _n(s["behind"]),
            )
        return _step("push", "commits not on the remote yet")
    if stage == "pushed":
        return _step("open_pr", "pushed, no pull request open")
    if stage == "merged":
        return _step("done", "the pull request is merged")
    if stage != "pr":
        return _step("none")

    ms = s.get("merge_state") if isinstance(s.get("merge_state"), Mapping) else {}
    checks = s.get("checks") if isinstance(s.get("checks"), Mapping) else {}
    verdict = str(checks.get("verdict") or ms.get("checks") or "unknown")
    gh_state = str(ms.get("state") or "")
    if gh_state == "dirty":
        return _step("resolve_conflicts", "the branch conflicts with its base")
    if verdict == "failed":
        n = _n(checks.get("failed"))
        return _step(
            "fix_checks",
            "%s failing"
            % ("%d check%s" % (n, "" if n == 1 else "s") if n else "a check is"),
        )
    comments = s.get("comments")
    if isinstance(comments, int) and not isinstance(comments, bool) and comments > 0:
        return _step(
            "resolve_comments",
            "%d unresolved review thread%s" % (comments, "" if comments == 1 else "s"),
        )
    if verdict == "pending":
        return _step("wait", "checks are still running")
    if gh_state == "behind":
        return _step(
            "update_branch", "the base moved ahead; the repo wants it merged in"
        )
    if ms and ms.get("can_merge") is False:
        blockers = [str(b) for b in ms.get("blockers") or [] if b]
        return _step("wait", blockers[0] if blockers else "GitHub won't merge it yet")
    return _step(
        "merge", "checks green" if verdict == "ok" else "the pull request is open"
    )


# --------------------------------------------------------------------------- #
# The session side (server-backed; blocking parts in threads)
# --------------------------------------------------------------------------- #
def _server():
    from backend.web import server

    return server


def _number_from_url(url: str) -> Optional[int]:
    """A PR's number from its ``/pull/<n>`` URL (None when absent)."""
    m = re.search(r"/pull/(\d+)", url or "")
    return int(m.group(1)) if m else None


def _conflicted(wt: str) -> List[str]:
    """Files with unresolved merge conflicts in ``wt`` (local git only)."""
    import subprocess

    try:
        cp = subprocess.run(
            ["git", "-C", wt, "diff", "--name-only", "--diff-filter=U"],
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if cp.returncode != 0:
        return []
    return [p for p in cp.stdout.decode("utf-8", "replace").splitlines() if p][:50]


def _session_facts(title: str) -> dict:
    """``{wt, branch, pr, row}`` for a live session (blocking: git + the
    stage probe's cached PR lookup). Raises LookupError when it is gone."""
    srv = _server()
    inst = srv.ENGINE.instances.get(title)
    if inst is None:
        raise LookupError("no such session")
    wt = inst.GetWorktreePath() or ""
    branch = (
        (srv._current_branch(wt) if wt else "") or getattr(inst, "Branch", "") or ""
    )
    info = srv._pr_info(wt, branch) if wt and branch else None
    pr = None
    if isinstance(info, dict):
        pr = {
            "number": srv._pr_number(info),
            "url": info.get("url") or "",
            "state": str(info.get("state") or ""),
            "head": str(info.get("head") or ""),
            "base": str(info.get("base") or ""),
            "author": str(info.get("author") or ""),
        }
    row: dict = {}
    try:
        from backend.web.core import events as _events

        for r in _events.sessions_snapshot():
            if isinstance(r, dict) and r.get("title") == title:
                row = r
                break
    except Exception:  # noqa: BLE001
        row = {}
    return {
        "wt": wt,
        "branch": branch,
        "pr": pr,
        "row": row,
        "conflicts": _conflicted(wt) if wt else [],
    }


async def session_checks(title: str, *, force: bool = False) -> dict:
    """The ``GET /pr-checks`` document for ``title`` (see docs/web-api.md)."""
    facts = await asyncio.to_thread(_session_facts, title)
    pr = facts["pr"]
    is_open = bool(pr and pr.get("state") == "OPEN")
    ref = (pr or {}).get("head") if is_open else ""
    ref = ref or facts["branch"]
    doc = (
        await read_checks(facts["wt"], ref, force=force)
        if pr
        else {
            "checks": [],
            "summary": dict(summarize([]), verdict="none"),
            "head_sha": "",
            "fetched_at": 0.0,
            "why": "",
            "rate_limited_until": 0.0,
        }
    )
    comments: Optional[dict] = None
    if is_open:
        th = await unresolved_threads(
            facts["wt"], pr.get("number"), pr.get("author") or "", force=force
        )
        comments = {
            "unresolved": len(th["threads"]),
            "error": th["error"],
            "threads": thread_rows(th["threads"]),
        }
        if th["error"]:
            comments["unresolved"] = None
    facts_for_step = dict(facts["row"] or {})
    facts_for_step["conflicts"] = facts["conflicts"]
    if pr:
        facts_for_step["checks"] = doc["summary"]
    if comments is not None:
        facts_for_step["comments"] = comments["unresolved"]
    try:
        from backend.web.core import pr_watch as _pr_watch

        watch = _pr_watch.status(title)
    except Exception:  # noqa: BLE001
        watch = None
    return dict(
        doc,
        title=title,
        branch=facts["branch"],
        pr=pr,
        conflicts=facts["conflicts"],
        comments=comments,
        next_step=next_step(facts_for_step),
        watch=watch,
    )


async def failed_with_tails(wt: str, rows: List[dict]) -> List[dict]:
    """The failed rows, the first :data:`FIX_MAX_CHECKS` with ``tail`` /
    ``tail_error`` filled in (fetched one after another: politeness)."""
    failed = [dict(r) for r in rows if r.get("state") == "failed"]
    for row in failed[:FIX_MAX_CHECKS]:
        got = await log_tail(wt, row)
        row["tail"], row["tail_error"] = got["tail"], got["error"]
    return failed


def _enqueue(title: str, text: str) -> dict:
    """Put ``text`` on ``title``'s prompt queue (delivered when it is idle).
    Blocking."""
    from backend.web.core import events as _events
    from backend.web.core import prompt_queue as _pq

    entry = _pq.enqueue(title, text)
    item = entry["items"][-1] if entry["items"] else {}
    try:
        _events.BUS.emit(
            "session.queue_changed",
            session=title,
            data={
                "pending": len(entry["items"]),
                "enabled": entry["enabled"],
                "loop": entry["loop"],
            },
        )
    except Exception:  # noqa: BLE001
        pass
    return {
        "queued": True,
        "id": item.get("id", ""),
        "pending": len(entry["items"]),
        "held": bool(entry.get("held")) or not entry["enabled"],
    }


async def fix_checks(title: str) -> dict:
    """Build the Fix checks prompt for ``title``'s PR and queue it.
    ``{"queued", "id", "checks", "chars"}``; raises ValueError (400) when
    there is nothing to fix and LookupError (404) when the session is gone."""
    facts = await asyncio.to_thread(_session_facts, title)
    pr = facts["pr"]
    if not pr or pr.get("state") != "OPEN":
        raise ValueError("the session has no open pull request")
    doc = await read_checks(facts["wt"], pr.get("head") or facts["branch"], force=True)
    failed = await failed_with_tails(facts["wt"], doc["checks"])
    if not failed:
        why = doc.get("why") or "no check is failing"
        raise ValueError(why)
    text = fix_checks_prompt(pr, failed, doc.get("head_sha") or "")
    out = await asyncio.to_thread(_enqueue, title, text)
    return dict(out, checks=len(failed), chars=len(text))


async def resolve_comments(title: str) -> dict:
    """Build the Resolve comments prompt for ``title``'s PR and queue it."""
    facts = await asyncio.to_thread(_session_facts, title)
    pr = facts["pr"]
    if not pr or pr.get("state") != "OPEN":
        raise ValueError("the session has no open pull request")
    th = await unresolved_threads(
        facts["wt"], pr.get("number"), pr.get("author") or "", force=True
    )
    if th["error"]:
        raise ValueError(th["error"])
    if not th["threads"]:
        raise ValueError("no unresolved review threads")
    text = resolve_comments_prompt(pr, th["threads"])
    out = await asyncio.to_thread(_enqueue, title, text)
    return dict(out, threads=len(th["threads"]), chars=len(text))


async def check_log(title: str, check_id: str) -> dict:
    """``{"id", "tail", "error"}`` for one of the session's CURRENT check
    rows (an id the rows do not list is refused: no arbitrary job reads)."""
    facts = await asyncio.to_thread(_session_facts, title)
    pr = facts["pr"]
    if not pr:
        raise ValueError("the session has no pull request")
    doc = await read_checks(facts["wt"], pr.get("head") or facts["branch"])
    row = next((r for r in doc["checks"] if r.get("id") == check_id), None)
    if row is None:
        raise LookupError("no such check on this pull request")
    got = await log_tail(facts["wt"], row)
    return {"id": check_id, "tail": got["tail"], "error": got["error"]}


# --------------------------------------------------------------------------- #
# Routes (server.py includes this router; see docs/web-api.md)
# --------------------------------------------------------------------------- #
def _build_router():
    from fastapi import APIRouter
    from fastapi.responses import JSONResponse

    r = APIRouter()

    def _refused(title: str):
        if "::" in title:
            return JSONResponse(
                {"error": "that session's checks are on its own computer"},
                status_code=409,
            )
        if title not in _server().ENGINE.instances:
            return JSONResponse({"error": "no such session"}, status_code=404)
        return None

    async def _run(title: str, coro_fn, *args):
        refused = _refused(title)
        if refused is not None:
            return refused
        try:
            return JSONResponse(await coro_fn(title, *args))
        except LookupError as err:
            return JSONResponse({"error": str(err)}, status_code=404)
        except ValueError as err:
            return JSONResponse({"error": str(err)}, status_code=400)

    @r.get("/api/instances/{title}/pr-checks")
    async def get_pr_checks(title: str, force: int = 0):
        """The session's PR checks, one row each, its unresolved review
        threads count and its next step."""

        async def _doc(t: str):
            return await session_checks(t, force=bool(force))

        return await _run(title, _doc)

    @r.get("/api/instances/{title}/pr-checks/log")
    async def get_pr_check_log(title: str, id: str = ""):
        """The end of one failed check's job log."""
        return await _run(title, check_log, id)

    @r.post("/api/instances/{title}/pr-checks/fix")
    async def post_fix_checks(title: str):
        """Queue the Fix checks prompt (failed checks + log tails)."""
        return await _run(title, fix_checks)

    @r.post("/api/instances/{title}/pr-comments/resolve")
    async def post_resolve_comments(title: str):
        """Queue the Resolve comments prompt (unresolved review threads)."""
        return await _run(title, resolve_comments)

    return r


try:
    router = _build_router()
except Exception:  # noqa: BLE001 — fastapi absent (stdlib-only callers)
    router = None
