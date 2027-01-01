"""Open, merge and look up GitHub pull requests without the GitHub CLI.

``gh`` is the nicest way to do this — it carries the user's own credentials and
needs nothing pasted into MindFlock — so the routes still reach for it first.
But it is OPTIONAL: a contributor whose git config uses SSH remotes and who
never installed ``gh`` must still be able to press "Make PR". This module is
the middle rung of that ladder: plain GitHub REST, authenticated with whatever
token the one GitHub chain resolves (:mod:`backend.web.core.github_auth`:
Settings → ``$GH_TOKEN``/``$GITHUB_TOKEN`` → ``gh auth token`` → config.toml,
deprecated). Below it sits
a browser fallback in the routes, which needs no credentials at all.

Transport-independence is the point. The repo is resolved from the workspace's
own ``origin`` through :func:`~backend.session.git.parse_remote`, so an SSH
remote, an HTTPS remote and an scp-style remote all resolve to the same
``owner/repo``. MindFlock never rewrites the user's remote to make this work —
pushing stays plain ``git push`` over whatever they configured.

Nothing here raises at the caller. These sit behind HTTP routes that must
degrade to the browser fallback rather than 500, so every entry point returns a
typed :class:`PRResult` (or ``None``): ``unavailable`` means "REST could not
even be attempted" (no token, or an origin with no forge behind it), which is
the signal to fall through to the browser.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from backend.session.git import RemoteRef, parse_remote
from backend import gitutil as _gitutil

_logger = logging.getLogger(__name__)

_API = "https://api.github.com"
# Total wall-clock budget for one request/response, matching the ingestion
# monitors. A route that waits longer than this has already lost the user.
_HTTP_TIMEOUT_S = 30
# Git plumbing here is metadata-only (a remote URL, a commit list), so a short
# leash is safe: a wedged git degrades to "no REST path" and the browser
# fallback takes over.
_GIT_TIMEOUT_S = 15


@dataclass(frozen=True)
class PRResult:
    """The outcome of a REST PR operation — never an exception.

    ``unavailable`` is deliberately distinct from a plain failure: it means the
    REST rung could not be tried at all (no token, or ``origin`` names no
    forge), so the caller should offer the browser instead of showing an error.
    """

    ok: bool = False
    url: Optional[str] = None
    number: Optional[int] = None
    state: Optional[str] = None
    error: str = ""
    unavailable: bool = False


# --------------------------------------------------------------------------- #
# Repo resolution — from the workspace's own remote, whatever its spelling
# --------------------------------------------------------------------------- #
def origin_url(wt: str) -> str:
    """The workspace's ``origin`` URL verbatim, or ``""``.

    Verbatim matters: this is the string the user configured, and it is what
    :mod:`backend.session.git.remote_url` turns into browser URLs. We read it,
    we never write it.
    """
    if not wt:
        return ""
    try:
        cp = subprocess.run(
            ["git", "-C", wt, "remote", "get-url", "origin"],
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if cp.returncode != 0:
        return ""
    return cp.stdout.decode("utf-8", "replace").strip()


def repo_ref(wt: str) -> Optional[RemoteRef]:
    """The ``owner/repo`` behind the workspace's origin, or ``None``.

    ``None`` covers both "no origin" and "origin is a local path / some other
    forge" — in every one of those cases there is no GitHub API to call.
    """
    return parse_remote(origin_url(wt))


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
def _github_config():
    """The ingestion ``[github]`` section, or a bare config with no token.

    The web UI's PR buttons must work on a machine that never configured
    ticket ingestion, so a missing/blank section is normal rather than an
    error: the bare config carries no config.toml token and the shared
    resolver walks Settings → env → ``gh auth token`` exactly as elsewhere.
    """
    from backend.ticket_ingestion.config import GithubConfig

    try:
        from backend.ticket_ingestion.config import load_config

        cfg = load_config()
        if cfg.github is not None:
            return cfg.github
    except Exception:  # noqa: BLE001 — ingestion is optional; never break a PR
        pass
    return GithubConfig(
        base_branch="main",
        min_age_minutes=15,
        poll_interval_seconds=60,
        enabled=True,
        skip_authors=[],
    )


async def api_token() -> str:
    """A usable GitHub API token, or ``""`` — never raises.

    ``resolve_token`` raises a long "no token available" message when every
    layer comes up empty; here that is a routine outcome (it just means the
    browser fallback is next), so it is folded into an empty string.

    Public because it is the web layer's one answer to "what token do we call
    GitHub with": Settings → env → ``gh auth token`` → config.toml. Anything
    else in ``backend/web`` that talks to api.github.com calls this rather than
    growing its own copy of the chain.
    """
    from backend.ticket_ingestion.github_auth import resolve_token

    try:
        return (await resolve_token(_github_config())).strip()
    except Exception:  # noqa: BLE001 — "no token" is a normal state here
        return ""


def has_token_sync() -> bool:
    """Whether a token is reachable WITHOUT shelling out — for capability probes.

    The same chain :func:`api_token` resolves (Settings → env → config.toml,
    via :func:`backend.web.core.github_auth.resolve_token`), minus the
    ``gh auth token`` rung: capability probes run on every page load, and a
    subprocess per probe is not worth the extra coverage. The gh rung is
    already represented by ``gh_available()`` on the caller's side, so nothing
    real is lost.
    """
    try:
        from backend.web.core import github_auth

        return bool(github_auth.resolve_full_chain(gh=False)[1])
    except Exception:  # noqa: BLE001 — capability probes must never 500
        return False


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
async def _request(
    method: str,
    path: str,
    *,
    token: str,
    params: Optional[dict] = None,
    body: Optional[dict] = None,
) -> tuple[int, Any]:
    """One GitHub API call -> ``(status, decoded_body)``; ``(0, error_string)``
    when the request never completed (DNS, TLS, timeout, offline).

    The single HTTP seam in this module: every operation below funnels through
    it, which is also what tests stub. ``aiohttp`` is imported lazily so that
    importing the web server does not pay for it on machines that never touch
    GitHub.
    """
    import aiohttp

    headers = {
        "Authorization": "Bearer {}".format(token),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    url = "{}{}".format(_API, path)
    try:
        timeout = aiohttp.ClientTimeout(total=_HTTP_TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.request(
                method, url, headers=headers, params=params, json=body
            ) as resp:
                try:
                    data = await resp.json(content_type=None)
                except Exception:  # noqa: BLE001 — non-JSON error page
                    data = await resp.text()
                return resp.status, data
    except Exception as err:  # noqa: BLE001 — network faults are a normal outcome
        _logger.debug("GitHub %s %s failed: %s", method, path, err)
        return 0, str(err)


def _api_message(status: int, data: Any) -> str:
    """GitHub's own words for a failure, so the UI can repeat them.

    The API puts the useful part in ``message`` plus a list of ``errors`` (that
    is where "No commits between main and feat" lives), and the routes match on
    that text — so both are joined rather than summarised.
    """
    if status == 0:
        return "could not reach api.github.com: {}".format(data)
    if isinstance(data, dict):
        parts = [str(data.get("message") or "").strip()]
        for e in data.get("errors") or []:
            if isinstance(e, dict):
                m = str(e.get("message") or "").strip()
                if m:
                    parts.append(m)
        text = " — ".join(p for p in parts if p)
        if text:
            return text
    if isinstance(data, str) and data.strip():
        return data.strip()
    return "GitHub API returned HTTP {}".format(status)


# --------------------------------------------------------------------------- #
# Filling a PR from the branch's commits (what `gh pr create --fill` does)
# --------------------------------------------------------------------------- #
def _commit_messages(wt: str, base: str, head: str) -> list[str]:
    """Full messages of the commits ``head`` has beyond ``base``, oldest first.

    ``origin/<base>`` is tried before the local ``<base>`` for the same reason
    the stage probe does it: the local base branch is often stale (or absent in
    a worktree), and the PR is measured against the remote anyway.
    """
    for ref in ("origin/" + base, base):
        try:
            cp = subprocess.run(
                [
                    "git",
                    "-C",
                    wt,
                    "log",
                    "--reverse",
                    "--no-merges",
                    # NUL between commits: a commit body may contain anything,
                    # including blank lines, so no textual separator is safe.
                    "--format=%B%x00",
                    "{}..{}".format(ref, head),
                ],
                env=_gitutil.safe_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=_GIT_TIMEOUT_S,
            )
        except (OSError, subprocess.TimeoutExpired):
            return []
        if cp.returncode != 0:
            continue  # unknown ref — try the next spelling
        raw = cp.stdout.decode("utf-8", "replace")
        msgs = [m.strip() for m in raw.split("\0")]
        msgs = [m for m in msgs if m]
        if msgs:
            return msgs
    return []


def _fill(wt: str, base: str, head: str) -> Optional[tuple[str, str]]:
    """``(title, body)`` for the PR, mirroring ``gh pr create --fill``.

    Title is the first commit's SUBJECT; body is everything else the branch's
    commits say — that first commit's own body included, since the common
    one-commit branch keeps its explanation there and dropping it would make
    the REST rung write worse PRs than the gh rung.

    ``None`` when the branch has no commits beyond the base — the caller turns
    that into the same "nothing to PR" message gh's failure produces.
    """
    msgs = _commit_messages(wt, base, head)
    if not msgs:
        return None
    subject, _, first_body = msgs[0].partition("\n")
    parts = [first_body.strip()] + [m.strip() for m in msgs[1:]]
    body = "\n\n".join(p for p in parts if p)
    return subject.strip(), body


# --------------------------------------------------------------------------- #
# Operations
# --------------------------------------------------------------------------- #
async def create_pr(
    wt: str, base: str, head: str, title: str = "", body: str = ""
) -> PRResult:
    """Open a PR from ``head`` into ``base`` over REST.

    ``head`` is sent unqualified (``feat/x``, not ``owner:feat/x``): MindFlock
    pushes branches to the session's own origin, so the head always lives in
    the same repo the PR is opened against.

    ``title`` / ``body``, when given, replace the commit-derived ones (the
    MindFlock MCP passes a worker's report as the body); a branch with no
    commits beyond the base is refused either way.
    """
    ref = repo_ref(wt)
    if ref is None:
        return PRResult(unavailable=True)
    token = await api_token()
    if not token:
        return PRResult(unavailable=True)

    filled = _fill(wt, base, head)
    if filled is None:
        # Same wording GitHub itself uses, so the route's "nothing to PR"
        # mapping fires whether the failure came from git or from the API.
        return PRResult(error="No commits between {} and {}".format(base, head))
    title = (title or "").strip() or filled[0]
    body = (body or "").strip() or filled[1]

    status, data = await _request(
        "POST",
        "/repos/{}/pulls".format(ref.slug),
        token=token,
        body={"title": title, "body": body, "base": base, "head": head},
    )
    if status == 201 and isinstance(data, dict):
        return PRResult(
            ok=True,
            url=data.get("html_url"),
            number=data.get("number"),
            state="OPEN",
        )
    return PRResult(error=_api_message(status, data))


async def merge_pr(wt: str, number: int) -> PRResult:
    """Merge PR ``number`` with a true merge commit (never squash/rebase).

    Matches ``gh pr merge --merge``; a repo that forbids merge commits refuses,
    and its refusal is surfaced verbatim, exactly as gh's was.
    """
    ref = repo_ref(wt)
    if ref is None:
        return PRResult(unavailable=True)
    token = await api_token()
    if not token:
        return PRResult(unavailable=True)

    status, data = await _request(
        "PUT",
        "/repos/{}/pulls/{}/merge".format(ref.slug, number),
        token=token,
        body={"merge_method": "merge"},
    )
    if status == 200 and isinstance(data, dict) and data.get("merged"):
        return PRResult(ok=True, number=number, state="MERGED")
    return PRResult(number=number, error=_api_message(status, data))


async def find_pr(wt: str, branch: str) -> Optional[dict]:
    """The most recent PR whose head is ``branch``, or ``None``.

    Shaped like the ``gh pr list --json url,state,baseRefName`` answer it stands
    in for — ``{"url", "state", "number", "base"}`` with an uppercase
    OPEN/MERGED/CLOSED state — so the stage machine cannot tell which rung
    produced it. REST reports a merged PR as ``state: closed`` plus a
    ``merged_at``, which is folded back into gh's three-way vocabulary here.

    ``base`` is the branch the PR targets, and Verify needs it: a squash merge
    rewrites the commit, so "this branch's PR merged" is the only evidence left
    that the work shipped — and that evidence is only good if the PR merged into
    the branch the checklist is actually waiting for. Without the base, the
    question has to be answered from flock-wide settings instead of from the PR.
    """
    ref = repo_ref(wt)
    if ref is None or not branch:
        return None
    token = await api_token()
    if not token:
        return None

    status, data = await _request(
        "GET",
        "/repos/{}/pulls".format(ref.slug),
        token=token,
        params={
            "head": "{}:{}".format(ref.owner, branch),
            "state": "all",
            "per_page": "1",
        },
    )
    if status != 200 or not isinstance(data, list) or not data:
        return None
    item = data[0]
    if not isinstance(item, dict):
        return None
    state = "MERGED" if item.get("merged_at") else str(item.get("state", "")).upper()
    base = ""
    if isinstance(item.get("base"), dict):
        base = str(item["base"].get("ref") or "")
    head = ""
    if isinstance(item.get("head"), dict):
        head = str(item["head"].get("sha") or "")
    return {
        "url": item.get("html_url"),
        "state": state,
        "number": item.get("number"),
        "base": base,
        # gh's ``headRefOid``: the commit the PR was at (see _gh_pr_info).
        "head": head,
        # Who opened it: a review loop never hands its own replies back.
        "author": str((item.get("user") or {}).get("login") or ""),
    }


async def pr_review_state(wt: str, number: Optional[int]) -> str:
    """Where a pull request's REVIEWS stand: ``"approved"``,
    ``"changes_requested"``, or ``""`` (nobody has decided, or we could not ask).

    GitHub's own one-word verdict (``reviewDecision``) is GraphQL-only, so this
    reads the REST review list and applies the rule the PR page shows: only the
    LATEST review per reviewer counts, a standing "changes requested" outranks
    any approval, and a comment-only review is not a decision. A dismissed
    approval stops counting, which is why DISMISSED overwrites rather than being
    skipped.

    Never asserts an approval it is not sure about: no token, no GitHub remote,
    a rate limit or a bad response all answer ``""``.
    """
    ref = repo_ref(wt)
    if ref is None or not number:
        return ""
    token = await api_token()
    if not token:
        return ""
    status, data = await _request(
        "GET",
        "/repos/{}/pulls/{}/reviews".format(ref.slug, number),
        token=token,
        params={"per_page": "100"},
    )
    if status != 200 or not isinstance(data, list):
        return ""
    # Chronological, so the last write per reviewer IS their current position.
    latest: dict = {}
    for item in data:
        if not isinstance(item, dict):
            continue
        state = str(item.get("state") or "").upper()
        if state not in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            continue  # COMMENTED / PENDING are not a decision
        who = str((item.get("user") or {}).get("login") or "")
        if who:
            latest[who] = state
    states = set(latest.values())
    if "CHANGES_REQUESTED" in states:
        return "changes_requested"
    if "APPROVED" in states:
        return "approved"
    return ""


async def pr_checks(wt: str, branch: str) -> str:
    """Verdict on the CI checks for ``branch``'s head commit.

    Returns one of:

    ``"ok"``       every check that reported has succeeded (or was neutral/skipped)
    ``"failed"``   at least one check failed, errored, timed out, or was cancelled
    ``"pending"``  something is still queued or in progress
    ``"none"``     nothing reports checks for this commit at all
    ``"unknown"``  we could not find out (no token, no remote, API/network fault)

    Both surfaces are consulted, because a repo can use either or both: the Checks
    API (GitHub Actions and most Apps) and the older combined Status API (many
    external CI providers still only post statuses). "unknown" is deliberately
    distinct from "none" — an autopilot must not read "I could not ask" as "there
    is nothing to wait for", which is exactly the class of mistake that merges
    unverified work.
    """
    verdict, _why = await pr_checks_why(wt, branch)
    return verdict


async def pr_checks_why(wt: str, branch: str) -> tuple[str, str]:
    """:func:`pr_checks`'s verdict and, when it is ``"unknown"``, why in plain
    words — "no GitHub token is set up", "this repo has no GitHub remote",
    GitHub's own error — so a waiting Checks stop can say what is wrong
    instead of "could not read the checks yet" forever. ``why`` is "" for
    every other verdict."""
    if not branch:
        return "unknown", "the session is not on a branch"
    ref = repo_ref(wt)
    if ref is None:
        return "unknown", "this repo has no GitHub remote"
    token = await api_token()
    if not token:
        return "unknown", "no GitHub token is set up"

    failed = pending = reported = False

    status, data = await _request(
        "GET",
        "/repos/{}/commits/{}/check-runs".format(ref.slug, branch),
        token=token,
        params={"per_page": "100"},
    )
    if status == 200 and isinstance(data, dict):
        for run in data.get("check_runs") or []:
            if not isinstance(run, dict):
                continue
            reported = True
            if str(run.get("status") or "") != "completed":
                pending = True
                continue
            if str(run.get("conclusion") or "") in (
                "failure",
                "timed_out",
                "cancelled",
                "action_required",
                "startup_failure",
                "stale",
            ):
                failed = True
    elif status not in (200, 404):
        return "unknown", "GitHub answered: %s" % _api_message(status, data)

    status, data = await _request(
        "GET", "/repos/{}/commits/{}/status".format(ref.slug, branch), token=token
    )
    if status == 200 and isinstance(data, dict):
        total = int(data.get("total_count") or 0)
        combined = str(data.get("state") or "")
        if total:
            reported = True
            if combined == "failure":
                failed = True
            elif combined == "pending":
                pending = True
    elif status not in (200, 404):
        return "unknown", "GitHub answered: %s" % _api_message(status, data)

    if failed:
        return "failed", ""
    if pending:
        return "pending", ""
    return ("ok" if reported else "none"), ""


async def pr_merge_state(wt: str, branch: str) -> Optional[dict]:
    """Whether ``branch``'s PR can actually be merged, and what is stopping it.

    Returns ``None`` when we cannot ask at all (no token, no GitHub behind
    ``origin``, no open PR) — the caller should then leave the merge affordance
    alone rather than claim to know. Otherwise::

        {"number": int, "url": str, "state": str, "mergeable": bool|None,
         "checks": "ok"|"failed"|"pending"|"none"|"unknown",
         "can_merge": bool, "blockers": [str], "head": str}

    ``head`` is the commit the PR's head is at (the checks ran on it; "" if
    GitHub did not say).

    ``state`` is GitHub's ``mergeable_state``: ``clean`` (good), ``dirty``
    (conflicts), ``blocked`` (a required review or required check is unsatisfied),
    ``behind`` (base moved ahead and the repo requires up-to-date branches),
    ``unstable`` (a NON-required check is failing — GitHub still allows the merge),
    ``draft``, or ``unknown``.

    ``mergeable`` is computed lazily by GitHub and comes back ``null`` on the first
    ask for a PR it has not evaluated recently. That is reported honestly as "still
    working it out" rather than collapsed into "no": telling someone their PR is
    unmergeable because we asked too early is worse than saying we don't know yet.
    """
    ref = repo_ref(wt)
    if ref is None or not branch:
        return None
    token = await api_token()
    if not token:
        return None

    status, data = await _request(
        "GET",
        "/repos/{}/pulls".format(ref.slug),
        token=token,
        params={
            "head": "{}:{}".format(ref.owner, branch),
            "state": "open",
            "per_page": "1",
        },
    )
    if status != 200 or not isinstance(data, list) or not data:
        return None
    number = (data[0] or {}).get("number")
    if not number:
        return None

    # The LIST payload omits mergeable/mergeable_state — only the single-PR read
    # carries them, and only that read makes GitHub compute them.
    status, pr = await _request(
        "GET", "/repos/{}/pulls/{}".format(ref.slug, number), token=token
    )
    if status != 200 or not isinstance(pr, dict):
        return None

    mergeable = pr.get("mergeable")
    state = str(pr.get("mergeable_state") or "unknown").lower()
    if pr.get("draft"):
        state = "draft"
    checks = await pr_checks(wt, branch)

    blockers: list = []
    if state == "draft":
        blockers.append("the pull request is still a draft")
    elif state == "dirty":
        blockers.append("the branch has merge conflicts with its base")
    elif state == "behind":
        blockers.append("the branch is behind its base and must be updated first")
    elif state == "blocked":
        # "blocked" means a REQUIRED gate is unsatisfied. Name which one, using the
        # check verdict to tell a failing/pending check from a missing review.
        if checks == "failed":
            blockers.append("a required check is failing")
        elif checks == "pending":
            blockers.append("required checks are still running")
        else:
            blockers.append("a required review has not been given")
    elif mergeable is None:
        blockers.append("GitHub is still working out whether this can merge")
    elif mergeable is False:
        blockers.append("GitHub reports this cannot be merged")

    return {
        "number": number,
        "url": pr.get("html_url") or "",
        "state": state,
        "mergeable": mergeable,
        "checks": checks,
        "can_merge": not blockers,
        "blockers": blockers,
        "head": str((pr.get("head") or {}).get("sha") or ""),
    }


# --------------------------------------------------------------------------- #
# A PR by its URL (no workspace needed: the To-do's waits)
# --------------------------------------------------------------------------- #
_PR_URL_RE = re.compile(
    r"^https?://(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+)/pulls?/(\d+)(?:[/?#].*)?$",
    re.I,
)


def _iso_epoch(value: Any) -> float:
    """An ISO 8601 stamp (GitHub's ``2026-12-16T14:02:00Z``) → epoch, or 0."""
    if not value:
        return 0.0
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _gh_pr_by_url(url: str) -> Optional[dict]:
    """The ``gh`` rung: ``gh pr view <url> --json state,mergedAt,number``,
    or None when gh is missing, logged out or fails (REST is next)."""
    gh = shutil.which("gh")
    if not gh:
        return None
    try:
        cp = subprocess.run(
            [gh, "pr", "view", url, "--json", "state,mergedAt,number"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=_HTTP_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode != 0:
        return None
    try:
        data = json.loads(cp.stdout or "")
    except ValueError:
        return None
    if not isinstance(data, dict) or not data.get("state"):
        return None
    return {
        "state": str(data.get("state") or "").upper(),
        "merged_at": _iso_epoch(data.get("mergedAt")),
        "number": data.get("number"),
    }


async def pr_by_url(url: str) -> dict:
    """The state of the GitHub PR at ``url`` → ``{"state": "OPEN" | "MERGED"
    | "CLOSED", "merged_at": epoch or 0, "number"}``, or ``{"error": "…"}``
    (not a GitHub PR URL, no way to ask, GitHub's own words). Never raises.

    The same ladder as the PR buttons: ``gh`` first (the user's own
    credentials), then REST with :func:`api_token`."""
    m = _PR_URL_RE.match(str(url or "").strip())
    if m is None:
        return {"error": "not a GitHub pull request URL"}
    repo = m.group(2)
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    slug, number = "%s/%s" % (m.group(1), repo), int(m.group(3))
    got = await asyncio.to_thread(_gh_pr_by_url, url.strip())
    if got is not None:
        return got
    token = await api_token()
    if not token:
        return {"error": "can't read the PR: no GitHub login (gh or a token)"}
    status, data = await _request(
        "GET", "/repos/{}/pulls/{}".format(slug, number), token=token
    )
    if status != 200 or not isinstance(data, dict):
        return {"error": "can't read the PR: %s" % _api_message(status, data)[:200]}
    merged = _iso_epoch(data.get("merged_at"))
    state = "MERGED" if data.get("merged_at") else str(data.get("state") or "").upper()
    return {"state": state, "merged_at": merged, "number": data.get("number")}


# --------------------------------------------------------------------------- #
# Sync bridge
# --------------------------------------------------------------------------- #
def _run_sync(coro):
    """Await ``coro`` from synchronous code, wherever that code is running.

    The stage probe (``_pr_info``) is synchronous and already runs in a worker
    thread, where ``asyncio.run`` is free. Being called from the event-loop
    thread would be a bug, but a wedged UI is a worse answer than a slow one,
    so that case is handed to a scratch thread instead of raising.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(asyncio.run, coro).result()


def find_pr_sync(wt: str, branch: str) -> Optional[dict]:
    """:func:`find_pr` for synchronous callers (the stage probe)."""
    try:
        return _run_sync(find_pr(wt, branch))
    except Exception:  # noqa: BLE001 — a stage probe never fails a poll
        return None


def pr_merge_state_sync(wt: str, branch: str) -> Optional[dict]:
    """:func:`pr_merge_state` for synchronous callers (the snapshot probe).

    Any failure answers None — "we could not find out", never a claim either way.
    """
    try:
        return _run_sync(pr_merge_state(wt, branch))
    except Exception:  # noqa: BLE001
        return None


def pr_review_state_sync(wt: str, number: Optional[int]) -> str:
    """:func:`pr_review_state` for synchronous callers (the stage probe).

    Any failure answers ``""`` — "we could not find out". An approval is a thing
    the user is TOLD about, so a network blip must never manufacture one.
    """
    try:
        return _run_sync(pr_review_state(wt, number))
    except Exception:  # noqa: BLE001
        return ""
