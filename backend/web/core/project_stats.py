"""Reports › Projects: how each project is doing (SPEC §5.8, T-160).

One row per project, joining what MindFlock already counts with what GitHub
knows:

* from MindFlock (this computer, then every linked computer — below):
  median and p90 time to commit over the last 7 days (the Workflow report's
  units, :mod:`backend.web.addons.workflow`, with the same saved settings
  its Work tab uses), Sent back this week (:mod:`backend.web.core.rework`'s
  counted verdicts: rejected of judged), Verify results this week (verified
  against not verified / a failed step), the open Couldn't do items
  (:mod:`backend.web.core.couldnt_do`) and, when GitHub can't say, the merges
  MindFlock saw (``rework``'s ``merged`` records);
* from GitHub, when a token is set up and the project's ``origin`` is on
  GitHub: the default branch's checks right now
  (:func:`backend.web.core.github_pr.pr_checks_why`), the last merged pull
  request, merges this week and per week, and the open pull requests whose
  checks fail. Without a token the row says so in place ("Connect GitHub to
  see checks"); nothing errors. GitHub answers are cached per project for
  :data:`GH_TTL_S`.

A project is a repository, named the way the sidebar names it (the folder
or the remote's repo component: ``snapshot._repo_name``). The name is the
join key because it is what every store already records — the Workflow
report keeps the name, Sent back and Couldn't do keep the checkout's path
(its basename is the name) — and because it is the same on every computer,
where the paths are not.

**Across your computers.** ``GET /api/reports/projects`` asks each linked
computer for its own counts (``?here=1``, which never fans out again) and
adds them up: counts are summed, time to commit is the median of everyone's
raw lead times (each answer carries them), and GitHub's facts are taken from
the first computer that could read them (they are the same repository).
A computer that does not answer within :data:`PEER_TIMEOUT_S` is left out,
and the answer says which ones counted (``devices``).

``GET /api/reports/work`` is the Workflow report (``/api/workflow/summary``,
same parameters, same payload) narrowed to one project (``project=``): the
Work tab's project filter. The rows of the sessions that worked in that
project are kept (plus the recorder's heartbeats, which mark downtime), so
the analysis is exactly the report's own.

Both routes refuse a guest link and never 500: a failure is ``{error}``.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from typing import Dict, Iterable, List, Optional, Tuple

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

__all__ = [
    "WEEKS",
    "project_name",
    "local_counts",
    "merge_counts",
    "build_rows",
    "work_summary",
    "router",
]

WEEK_S = 7 * 86400.0
#: Weeks in the "Merged, by week" bars.
WEEKS = 8
#: How long one project's GitHub answer is reused.
GH_TTL_S = 300.0
#: Open pull requests whose checks are read per project (two calls each).
MAX_OPEN_PRS = 10
#: Closed pull requests read for the merge counts (newest updated first).
CLOSED_PAGE = 50
#: Most projects one answer lists (the most active first).
MAX_PROJECTS = 30
#: How long a linked computer gets to answer.
PEER_TIMEOUT_S = 4.0
#: Verify outcomes in ``rework``: passed, and the person's own "no".
VERIFY_PASSED = ("verified",)
VERIFY_FAILED = ("not_verified", "step_failed")

_GH_CACHE: Dict[str, Tuple[float, dict]] = {}


def _server():
    from backend.web import server

    return server


def project_name(repo: str) -> str:
    """A repository as the sidebar names it: the last path segment of a
    path, a URL or an ``owner/repo`` slug, without ``.git``."""
    repo = str(repo or "").strip().rstrip("/\\").replace("\\", "/")
    tail = repo.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    if tail.endswith(".git"):
        tail = tail[: -len(".git")]
    return tail


def _pct(vals: List[float], q: float) -> Optional[float]:
    if not vals:
        return None
    s = sorted(vals)
    k = max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))
    return round(s[k], 1)


def _week_index(ts: float, now: float) -> int:
    """0 for the oldest of :data:`WEEKS` 7-day spans ending at ``now``,
    ``WEEKS - 1`` for the last 7 days, -1 outside them."""
    back = int((now - ts) // WEEK_S)
    if ts > now + 1.0 or back >= WEEKS:
        return -1
    return WEEKS - 1 - back


def _blank(name: str) -> dict:
    return {
        "name": name,
        "leads": [],
        "actives": [],
        "in_progress": 0,
        "rejected": 0,
        "judged": 0,
        "verify_passed": 0,
        "verify_failed": 0,
        "couldnt_do": 0,
        "merged_weeks": [0] * WEEKS,
        "last_merge": None,
        "paths": [],
    }


# --------------------------------------------------------------------------- #
# This computer's counts (pure over its inputs; local_counts reads the stores)
# --------------------------------------------------------------------------- #
def count_items(out: Dict[str, dict], items: Iterable[dict], now: float) -> None:
    """Workflow units: the committed ones of the last 7 days give the lead
    times; the ones in progress are counted."""
    since = now - WEEK_S
    for it in items:
        name = project_name(it.get("repo") or "")
        if not name:
            continue
        row = out.setdefault(name, _blank(name))
        at = it.get("commit_at")
        if at is not None and at >= since and it.get("lead_to_commit") is not None:
            row["leads"].append(float(it["lead_to_commit"]))
            if it.get("active_to_commit") is not None:
                row["actives"].append(float(it["active_to_commit"]))
        elif it.get("status") == "in_progress" and it.get("end", 0) >= since:
            row["in_progress"] += 1


def count_verdicts(out: Dict[str, dict], counted: Iterable[dict], now: float) -> None:
    """``rework`` records that count: Sent back and Verify this week, every
    merge MindFlock saw in the weeks shown."""
    from backend.web.core import rework

    since = now - WEEK_S
    for r in counted:
        name = project_name(r.get("repo") or "")
        if not name:
            continue
        row = out.setdefault(name, _blank(name))
        path = str(r.get("repo") or "")
        if os.path.isabs(path) and path not in row["paths"]:
            row["paths"].append(path)
        ts = float(r.get("ts") or 0.0)
        kind = r.get("kind")
        if kind == "merged":
            i = _week_index(ts, now)
            if i >= 0:
                row["merged_weeks"][i] += 1
            last = row["last_merge"]
            if last is None or ts > last["at"]:
                row["last_merge"] = {"at": ts, "number": None, "url": None}
        if ts < since or ts > now + 1.0:
            continue
        row["judged"] += 1
        if kind in rework.REJECTED:
            row["rejected"] += 1
        if kind in VERIFY_PASSED:
            row["verify_passed"] += 1
        elif kind in VERIFY_FAILED:
            row["verify_failed"] += 1


def count_couldnt(out: Dict[str, dict], items: Iterable[dict]) -> None:
    for it in items:
        if it.get("state") != "open":
            continue
        name = project_name(it.get("repo") or "")
        if not name:
            continue
        row = out.setdefault(name, _blank(name))
        row["couldnt_do"] += 1
        path = str(it.get("repo") or "")
        if os.path.isabs(path) and path not in row["paths"]:
            row["paths"].append(path)


def _known_locations() -> Dict[str, str]:
    """``{project name: a local checkout}`` from the live sessions and the
    configured repository (``repo_bases._known``)."""
    out: Dict[str, str] = {}
    try:
        from backend.config import settings as _settings
        from backend.web.core import repo_bases

        known = repo_bases._known(_server().ENGINE, _settings.load_settings())
    except Exception:  # noqa: BLE001 — enrichment only
        return out
    for key, loc in known.items():
        if loc and os.path.isdir(loc):
            out.setdefault(project_name(key), loc)
            out.setdefault(project_name(loc), loc)
    return out


def local_counts(now: Optional[float] = None) -> Dict[str, dict]:
    """This computer's counts per project (each store read once; a store
    that can't be read leaves its numbers out rather than failing)."""
    now = time.time() if now is None else now
    out: Dict[str, dict] = {}
    try:
        from backend.web.addons import workflow as wf
        from backend.web.addons.workflow import analysis, store

        rows = store.read(since=now - WEEKS * WEEK_S - 30 * 86400.0)
        mine = wf._include_me(None)
        items = analysis.build_items(
            rows, now, wf._live_titles(), mine, wf._hidden(None), wf._count_after(None)
        )
        count_items(out, items, now)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import rework

        rows = rework.read(since=now - (WEEKS + 1) * WEEK_S - rework.ROUND_S)
        count_verdicts(out, rework.counted(rows), now)
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.web.core import couldnt_do

        count_couldnt(out, couldnt_do.list_items())
    except Exception:  # noqa: BLE001
        pass
    for name, loc in _known_locations().items():
        if name in out and loc not in out[name]["paths"]:
            out[name]["paths"].insert(0, loc)
    return out


def merge_counts(parts: Iterable[Dict[str, dict]]) -> Dict[str, dict]:
    """Several computers' counts as one: sums, lead times joined, the latest
    merge."""
    out: Dict[str, dict] = {}
    for part in parts:
        for name, row in (part or {}).items():
            if not isinstance(row, dict):
                continue
            acc = out.setdefault(name, _blank(name))
            for k in ("leads", "actives"):
                acc[k].extend(float(v) for v in row.get(k) or [] if v is not None)
            for k in (
                "in_progress",
                "rejected",
                "judged",
                "verify_passed",
                "verify_failed",
                "couldnt_do",
            ):
                acc[k] += int(row.get(k) or 0)
            weeks = list(row.get("merged_weeks") or [])[-WEEKS:]
            weeks = [0] * (WEEKS - len(weeks)) + weeks
            acc["merged_weeks"] = [
                a + int(b or 0) for a, b in zip(acc["merged_weeks"], weeks)
            ]
            last = row.get("last_merge")
            if isinstance(last, dict) and last.get("at"):
                if acc["last_merge"] is None or last["at"] > acc["last_merge"]["at"]:
                    acc["last_merge"] = dict(last)
            for p in row.get("paths") or []:
                if p not in acc["paths"]:
                    acc["paths"].append(p)
            gh = row.get("gh")
            if (
                isinstance(gh, dict)
                and gh.get("state") == "connected"
                and "gh" not in acc
            ):
                acc["gh"] = gh
    return out


# --------------------------------------------------------------------------- #
# GitHub
# --------------------------------------------------------------------------- #
def _iso(value) -> float:
    from backend.web.core import github_pr

    return github_pr._iso_epoch(value)


async def github_facts(loc: str, now: float) -> dict:
    """What GitHub says about the project checked out at ``loc``:
    ``{state: connected | no_token | no_remote | error, why, ...}``; with
    ``connected``: ``branch``, ``checks`` (``ok`` / ``failed`` / ``pending`` /
    ``none`` / ``unknown``), ``checks_why``, ``last_merge``, ``merged_weeks``,
    ``prs_open``, ``prs_failing``. Cached per checkout for :data:`GH_TTL_S`."""
    hit = _GH_CACHE.get(loc)
    if hit and now - hit[0] < GH_TTL_S:
        return hit[1]
    facts = await _github_facts(loc, now)
    if facts.get("state") != "error":
        _GH_CACHE[loc] = (now, facts)
    return facts


async def _github_facts(loc: str, now: float) -> dict:
    from backend.web.core import github_pr

    ref = await asyncio.to_thread(github_pr.repo_ref, loc)
    if ref is None:
        return {"state": "no_remote", "why": "This project is not on GitHub"}
    token = await github_pr.api_token()
    if not token:
        return {"state": "no_token", "why": "Connect GitHub to see checks"}
    status, repo = await github_pr._request("GET", "/repos/" + ref.slug, token=token)
    if status != 200 or not isinstance(repo, dict):
        return {"state": "error", "why": github_pr._api_message(status, repo)}
    branch = str(repo.get("default_branch") or "main")
    checks, why = await github_pr.pr_checks_why(loc, branch)
    facts: dict = {
        "state": "connected",
        "slug": ref.slug,
        "url": str(repo.get("html_url") or ""),
        "branch": branch,
        "checks": checks,
        "checks_why": why,
        "last_merge": None,
        "merged_weeks": [0] * WEEKS,
        "prs_open": None,
        "prs_failing": None,
    }
    status, closed = await github_pr._request(
        "GET",
        "/repos/%s/pulls" % ref.slug,
        token=token,
        params={
            "state": "closed",
            "sort": "updated",
            "direction": "desc",
            "per_page": str(CLOSED_PAGE),
        },
    )
    if status == 200 and isinstance(closed, list):
        for pr in closed:
            if not isinstance(pr, dict) or not pr.get("merged_at"):
                continue
            at = _iso(pr.get("merged_at"))
            if not at:
                continue
            i = _week_index(at, now)
            if i >= 0:
                facts["merged_weeks"][i] += 1
            last = facts["last_merge"]
            if last is None or at > last["at"]:
                facts["last_merge"] = {
                    "at": at,
                    "number": pr.get("number"),
                    "url": str(pr.get("html_url") or ""),
                }
    status, opened = await github_pr._request(
        "GET",
        "/repos/%s/pulls" % ref.slug,
        token=token,
        params={"state": "open", "per_page": str(MAX_OPEN_PRS)},
    )
    if status == 200 and isinstance(opened, list):
        shas = [
            str((pr.get("head") or {}).get("sha") or "")
            for pr in opened
            if isinstance(pr, dict)
        ]
        shas = [s for s in shas if s][:MAX_OPEN_PRS]
        verdicts = await asyncio.gather(
            *(github_pr.pr_checks_why(loc, s) for s in shas), return_exceptions=True
        )
        facts["prs_open"] = len(opened)
        facts["prs_failing"] = sum(
            1 for v in verdicts if isinstance(v, tuple) and v[0] == "failed"
        )
    return facts


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #
def build_rows(counts: Dict[str, dict], now: float) -> List[dict]:
    """The table's rows from merged counts (each may carry its ``gh``
    facts). Pure."""
    rows: List[dict] = []
    for name, c in counts.items():
        gh = c.get("gh") if isinstance(c.get("gh"), dict) else None
        connected = bool(gh and gh.get("state") == "connected")
        weeks = list(gh["merged_weeks"]) if connected else list(c["merged_weeks"])
        last = (gh.get("last_merge") if connected else None) or c.get("last_merge")
        leads = c.get("leads") or []
        actives = c.get("actives") or []
        rows.append(
            {
                "name": name,
                "github": {
                    "state": gh.get("state") if gh else "unknown",
                    "why": (gh or {}).get("why", ""),
                    "url": (gh or {}).get("url", ""),
                    "slug": (gh or {}).get("slug", ""),
                },
                "branch": gh.get("branch") if connected else "",
                "checks": gh.get("checks") if connected else None,
                "checks_why": gh.get("checks_why", "") if connected else "",
                "last_merge": last,
                "merged_week": weeks[-1] if weeks else 0,
                "merged_weeks": weeks,
                "merges_from": "github" if connected else "mindflock",
                "sent_back": {"rejected": c["rejected"], "judged": c["judged"]},
                "median_to_commit": (
                    round(statistics.median(leads), 1) if leads else None
                ),
                "p90_to_commit": _pct(leads, 0.9),
                "median_active_to_commit": (
                    round(statistics.median(actives), 1) if actives else None
                ),
                "committed": len(leads),
                "in_progress": c.get("in_progress", 0),
                "prs_open": gh.get("prs_open") if connected else None,
                "prs_failing": gh.get("prs_failing") if connected else None,
                "verify": {"passed": c["verify_passed"], "failed": c["verify_failed"]},
                "couldnt_do": c["couldnt_do"],
            }
        )

    def activity(r: dict) -> tuple:
        return (
            -(
                r["committed"]
                + r["in_progress"]
                + r["sent_back"]["judged"]
                + sum(r["merged_weeks"])
            ),
            r["name"].lower(),
        )

    rows.sort(key=activity)
    return rows[:MAX_PROJECTS]


async def _no_copy() -> dict:
    """The GitHub state of a project with no checkout on this computer."""
    from backend.web.core import github_pr

    if not await github_pr.api_token():
        return {"state": "no_token", "why": "Connect GitHub to see checks"}
    return {
        "state": "no_copy",
        "why": "Not on this computer, so GitHub can't be read for it",
    }


async def _with_github(counts: Dict[str, dict], now: float) -> None:
    """Read GitHub for each project with a local checkout and no facts yet."""

    async def one(name: str, c: dict) -> None:
        if isinstance(c.get("gh"), dict) and c["gh"].get("state") == "connected":
            return
        loc = next((p for p in c.get("paths") or [] if os.path.isdir(p)), "")
        try:
            if not loc:
                # Known only from its history here: still say why no checks.
                c["gh"] = await _no_copy()
                return
            c["gh"] = await github_facts(loc, now)
        except Exception as err:  # noqa: BLE001 — a row says so, nothing errors
            c["gh"] = {"state": "error", "why": str(err)}

    await asyncio.gather(*(one(n, c) for n, c in list(counts.items())[:MAX_PROJECTS]))


async def _peer_counts() -> Tuple[List[Dict[str, dict]], List[str]]:
    """Every linked computer's own counts (``?here=1``) that came back."""
    try:
        from backend.web.core import remote as _remote

        devs = [d for d in _remote.connected_devices() if _remote.token_for(d["key"])]
    except Exception:  # noqa: BLE001
        return [], []

    async def ask(dev: dict):
        status, body = await _remote.get_json(
            dev, "/api/reports/projects?here=1", PEER_TIMEOUT_S
        )
        if (
            status == 200
            and isinstance(body, dict)
            and isinstance(body.get("counts"), dict)
        ):
            return str(dev.get("host") or dev.get("key") or ""), body["counts"]
        return None

    got = await asyncio.gather(*(ask(d) for d in devs), return_exceptions=True)
    parts, names = [], []
    for g in got:
        if isinstance(g, tuple):
            names.append(g[0])
            parts.append(g[1])
    return parts, names


def _self_name() -> str:
    try:
        from backend.web.core import remote as _remote

        me = _remote.self_identity()
        return str(me.get("host") or me.get("key") or "")
    except Exception:  # noqa: BLE001
        return ""


async def projects_answer(here: bool = False, now: Optional[float] = None) -> dict:
    """``GET /api/reports/projects``: ``{now, devices, projects}``; with
    ``here`` this computer's raw ``counts`` (GitHub facts included) for a
    linked computer to merge."""
    now = time.time() if now is None else now
    local = await asyncio.to_thread(local_counts, now)
    if here:
        await _with_github(local, now)
        return {"now": now, "device": _self_name(), "counts": local}
    parts, names = await _peer_counts()
    merged = merge_counts([local, *parts])
    await _with_github(merged, now)
    return {
        "now": now,
        "devices": [n for n in [_self_name(), *names] if n],
        "weeks": WEEKS,
        "projects": build_rows(merged, now),
    }


# --------------------------------------------------------------------------- #
# Work, narrowed to one project
# --------------------------------------------------------------------------- #
def rows_for_project(rows: List[dict], project: str) -> List[dict]:
    """The recorder's rows of the sessions that worked in ``project``
    (their ``meta`` names it), plus the heartbeats (``hb``: no session),
    which mark the recorder's downtime. Pure."""
    want = project_name(project)
    sessions = {
        r.get("s")
        for r in rows
        if r.get("k") == "meta" and project_name(r.get("repo") or "") == want
    }
    return [r for r in rows if r.get("s") in sessions or not r.get("s")]


def work_summary(
    range_key: str = "7d",
    project: str = "",
    now: Optional[float] = None,
    include_me: Optional[bool] = None,
    hidden: Optional[List[str]] = None,
    count_after: Optional[List[str]] = None,
) -> dict:
    """``/api/workflow/summary``'s payload, over one project's units only
    (all of them when ``project`` is empty). Says ``project``."""
    from backend.web.addons import workflow as wf
    from backend.web.addons.workflow import analysis

    if not project:
        out = wf.build_summary(range_key, now, include_me, hidden, count_after)
        out["project"] = ""
        return out
    now = time.time() if now is None else now
    range_key = range_key if range_key in wf.RANGES else "7d"
    period = wf.RANGES[range_key]
    mine = wf._include_me(include_me)
    hide = wf._hidden(hidden)
    add = wf._count_after(count_after)
    rows = rows_for_project(wf._rows(period, now), project)
    rep = analysis.report(rows, now, period, wf._live_titles(), mine, hide, add)
    rep["range"] = range_key
    rep["include_me"] = mine
    rep["hide"] = hide
    rep["count_after"] = add
    rep["items"] = [
        {k: v for k, v in it.items() if k != "timeline"} for it in rep["items"]
    ]
    rep["project"] = project_name(project)
    return rep


# --------------------------------------------------------------------------- #
# Routes (server.py includes this router)
# --------------------------------------------------------------------------- #
def _build_router() -> APIRouter:
    from backend.web.core import guests as _guests

    r = APIRouter()

    def _guest(request: Request):
        if _guests.scope_guest(request) is not None:
            return JSONResponse(
                {"error": "not for a guest link", "code": "guest"}, status_code=403
            )
        return None

    @r.get("/api/reports/projects")
    async def get_projects(request: Request, here: int = 0):
        refused = _guest(request)
        if refused is not None:
            return refused
        try:
            return JSONResponse(await projects_answer(bool(here)))
        except Exception as err:  # noqa: BLE001 — never 500 the page
            return JSONResponse({"error": str(err), "projects": []})

    @r.get("/api/reports/work")
    async def get_work(
        request: Request,
        range: str = "7d",  # noqa: A002
        project: str = "",
        include_me: Optional[str] = None,
        hide: Optional[str] = None,
        count_after: Optional[str] = None,
    ):
        refused = _guest(request)
        if refused is not None:
            return refused
        from backend.web.addons import workflow as wf

        try:
            return JSONResponse(
                await asyncio.to_thread(
                    work_summary,
                    range,
                    project,
                    None,
                    wf._flag(include_me),
                    wf._ids(hide),
                    wf._ids(count_after),
                )
            )
        except Exception as err:  # noqa: BLE001 — never 500 the page
            return JSONResponse({"error": str(err), "items": []})

    return r


router = _build_router()
