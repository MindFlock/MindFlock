"""Force PR review (Intake → Pull requests → Open pull requests).

Covers the three layers of the feature without touching the network:

* ``pr_review.skip_reasons`` — mirrors the auto monitor's filters exactly, so
  the UI's "why isn't this PR being reviewed?" chips are truthful;
* the ``/api/github/prs`` + ``/api/github/prs/review`` routes are registered
  ahead of the static mount;
* the frontend ships the panel (ids + API paths present in the static files).
"""

from __future__ import annotations

import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.ticket_ingestion.config import GithubConfig
from backend.ticket_ingestion.models import PullRequest
from backend.ticket_ingestion.state import load_processed_prs
from backend.web.core import pr_review


def _gh(**over) -> GithubConfig:
    base = dict(
        base_branch="",
        min_age_minutes=15,
        poll_interval_seconds=60,
        enabled=True,
        skip_authors=[],
        repos=["acme/app"],
    )
    base.update(over)
    return GithubConfig(**base)


def _pr(**over) -> PullRequest:
    base = dict(
        number=7,
        head_ref="feature/x",
        head_sha="abc123",
        base_ref="main",
        title="Fix the thing",
        url="https://github.com/acme/app/pull/7",
        author="me",
        created_at=datetime.now(timezone.utc) - timedelta(hours=2),
        repo="acme/app",
        clone_url="https://github.com/acme/app.git",
    )
    base.update(over)
    return PullRequest(**base)


def test_eligible_pr_has_no_skip_reasons():
    assert pr_review.skip_reasons(_pr(), set(), "me", _gh()) == []


def test_processed_pr_is_flagged():
    reasons = pr_review.skip_reasons(_pr(), {("acme/app", 7)}, "me", _gh())
    assert any("already handled before" in r for r in reasons)


def test_processed_entry_is_repo_scoped():
    # acme/app#7 in the ledger must not flag other/repo#7.
    processed = {("acme/app", 7)}
    other = _pr(repo="other/repo")
    assert not any(
        "already handled before" in r
        for r in pr_review.skip_reasons(other, processed, "me", _gh())
    )


def test_foreign_author_is_flagged_only_when_login_known():
    pr = _pr(author="teammate")
    assert any("teammate" in r for r in pr_review.skip_reasons(pr, set(), "me", _gh()))
    # Unknown login (no token yet): don't accuse the PR of being someone else's.
    assert pr_review.skip_reasons(pr, set(), "", _gh()) == []


def test_min_age_grace_is_flagged_with_minutes_left():
    pr = _pr(created_at=datetime.now(timezone.utc) - timedelta(minutes=5))
    reasons = pr_review.skip_reasons(pr, set(), "me", _gh(min_age_minutes=15))
    assert any("too new" in r for r in reasons)


# --------------------------------------------------------------------------- #
# session_title / _resolve_repo_root / _load_config
# --------------------------------------------------------------------------- #
def test_session_title_is_pr_prefixed_slug():
    # pr-<repo-name>-<number>, so #7 in two repos never collide.
    assert pr_review.session_title(_pr(repo="acme/app", number=7)) == "pr-app-7"


def test_resolve_repo_root_honors_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_REPO_ROOT", str(tmp_path))
    assert pr_review._resolve_repo_root() == tmp_path.resolve()


def test_resolve_repo_root_finds_config_toml_ancestor(monkeypatch, tmp_path):
    # The resolver walks the module file's ancestors for a config.toml. Point the
    # module __file__ at a synthetic tree so the test verifies the walk itself,
    # not whether the checkout happens to carry a (gitignored) config.toml.
    monkeypatch.delenv("MINDFLOCK_REPO_ROOT", raising=False)
    root = tmp_path / "repo"
    (root / "pkg").mkdir(parents=True)
    (root / "config.toml").write_text("[ticketing]\n")
    monkeypatch.setattr(pr_review, "__file__", str(root / "pkg" / "pr_review.py"))
    assert pr_review._resolve_repo_root() == root.resolve()


def test_load_config_reanchors_relative_workspace_dir(monkeypatch, tmp_path):
    import backend.ticket_ingestion.config as cfg_mod

    monkeypatch.setattr(pr_review, "_REPO_ROOT", tmp_path)
    fake = types.SimpleNamespace(workspace_dir=Path("workspaces"))
    monkeypatch.setattr(cfg_mod, "load_config", lambda: fake)
    assert pr_review._load_config().workspace_dir == tmp_path / "workspaces"


# --------------------------------------------------------------------------- #
# list_open_prs (async; PRMonitor mocked)
# --------------------------------------------------------------------------- #
class _FakeMonitor:
    """A PRMonitor stand-in with scripted login + PR listing."""

    login = "me"
    login_exc = None
    prs: list = []
    last_all_bases = None

    def __init__(self, gh):
        pass

    async def _authenticated_user_login(self):
        if type(self).login_exc:
            raise type(self).login_exc
        return type(self).login

    # all_bases mirrors the real signature: the panel and force-review both pass
    # it so a base-branch filter can't hide a row they promise to explain.
    async def _list_prs(self, repo, *, all_bases=False):
        type(self).last_all_bases = all_bases
        return list(type(self).prs)


def _patch_monitor(monkeypatch, *, login="me", login_exc=None, prs=None):
    from backend.ticket_ingestion import pr_monitor

    _FakeMonitor.login = login
    _FakeMonitor.login_exc = login_exc
    _FakeMonitor.prs = prs or []
    monkeypatch.setattr(pr_monitor, "PRMonitor", _FakeMonitor)


async def test_list_open_prs_disabled_when_no_repos(monkeypatch):
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh(repos=[]))
    )
    out = await pr_review.list_open_prs()
    assert out == {"repos": [], "enabled": False, "login": "", "prs": []}


async def test_list_open_prs_annotates_eligibility(monkeypatch, tmp_path):
    monkeypatch.setattr(pr_review, "_REPO_ROOT", tmp_path)  # empty processed ledger
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh())
    )
    _patch_monitor(monkeypatch, login="me", prs=[_pr(number=1, author="me")])
    out = await pr_review.list_open_prs()
    assert out["login"] == "me"
    assert out["prs"][0]["eligible"] is True
    assert out["prs"][0]["session"] == "pr-app-1"
    assert out.get("login_error", "") == ""


async def test_list_open_prs_reports_login_error_but_still_lists(monkeypatch, tmp_path):
    monkeypatch.setattr(pr_review, "_REPO_ROOT", tmp_path)
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh())
    )
    _patch_monitor(
        monkeypatch, login_exc=RuntimeError("no token"), prs=[_pr(author="me")]
    )
    out = await pr_review.list_open_prs()
    assert out["login"] == ""
    assert out["login_error"] == "no token"
    # Unknown login: the foreign-author chip is suppressed, so it stays eligible.
    assert out["prs"][0]["eligible"] is True


# --------------------------------------------------------------------------- #
# find_pr (async)
# --------------------------------------------------------------------------- #
async def test_find_pr_returns_matching_number(monkeypatch):
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh())
    )
    _patch_monitor(monkeypatch, prs=[_pr(number=3), _pr(number=7)])
    pr = await pr_review.find_pr("acme/app", 7)
    assert pr.number == 7


async def test_find_pr_missing_raises(monkeypatch):
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh())
    )
    _patch_monitor(monkeypatch, prs=[_pr(number=3)])
    with pytest.raises(LookupError, match="No open PR #99"):
        await pr_review.find_pr("acme/app", 99)


async def test_find_pr_unconfigured_raises(monkeypatch):
    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=None)
    )
    with pytest.raises(LookupError, match="not configured"):
        await pr_review.find_pr("acme/app", 1)


# --------------------------------------------------------------------------- #
# prepare_review (async)
# --------------------------------------------------------------------------- #
def _patch_prepare(monkeypatch, comments, fast=True):
    """Stub the GitHub + git halves of prepare_review. ``fast=False`` makes
    the base-clone path unavailable, so the PR's own clone is used."""
    from backend.ticket_ingestion import pr_comments, pr_provisioner, pr_runner
    from backend.web.core import ticket_start

    monkeypatch.setattr(
        pr_review, "_load_config", lambda: types.SimpleNamespace(github=_gh())
    )
    monkeypatch.setattr(pr_review, "review_repo_url", lambda pr, cfg: pr.clone_url)
    monkeypatch.setattr(ticket_start, "workspace_mode", lambda: "worktree")
    monkeypatch.setattr(
        pr_comments, "fetch_actionable_comments", AsyncMock(return_value=comments)
    )
    calls = types.SimpleNamespace(clone=[], fast=[])

    def _fast(pr, *, repo_url="", is_live=None, exact=False):
        calls.fast.append(repo_url)
        if not fast:
            raise pr_provisioner.PRWorktreeUnavailable("held by a live session")
        return pr_provisioner.PRWorktree(
            base_repo="/ws/_base_app",
            branch=pr.head_ref,
            head_sha=pr.head_sha,
            base_branch=pr.base_ref,
        )

    class _FakeProv:
        def __init__(self, cfg):
            pass

        async def provision(self, pr, launch_cursor=False, run_setup=True, exact=False):
            calls.clone.append(run_setup)
            return types.SimpleNamespace(directory=Path("/ws/pr-app-7"))

    monkeypatch.setattr(pr_provisioner, "prepare_pr_worktree", _fast)
    monkeypatch.setattr(pr_provisioner, "PRProvisioner", _FakeProv)
    monkeypatch.setattr(
        pr_runner,
        "build_consolidated_pr_prompt",
        lambda pr, cs, d: "CONSOLIDATED in `%s`" % d,
    )
    return calls


async def test_prepare_review_with_comments_uses_the_base_clone(monkeypatch):
    calls = _patch_prepare(monkeypatch, comments=["c1", "c2"])
    prepared = await pr_review.prepare_review(_pr())
    assert prepared.strategy == "worktree"
    assert prepared.workspace_path == ""  # the engine adds the worktree at Start
    assert prepared.repo_url == "https://github.com/acme/app.git"
    assert calls.fast == ["https://github.com/acme/app.git"] and calls.clone == []
    # The worktree's path is not known yet: the prompt says it in words.
    assert prepared.prompt == "CONSOLIDATED in " + pr_review._HERE_TEXT
    assert prepared.n_comments == 2


async def test_prepare_review_without_comments_uses_self_review(monkeypatch):
    _patch_prepare(monkeypatch, comments=[])
    prepared = await pr_review.prepare_review(_pr())
    assert prepared.n_comments == 0
    # the self-review prompt, not comments
    assert "git diff origin/main...HEAD" in prepared.prompt
    assert pr_review._HERE not in prepared.prompt


async def test_prepare_review_falls_back_to_the_prs_own_clone(monkeypatch):
    calls = _patch_prepare(monkeypatch, comments=["c1"], fast=False)
    prepared = await pr_review.prepare_review(_pr(base_ref="develop"))
    assert prepared.strategy == "clone"
    assert prepared.workspace_path == "/ws/pr-app-7"
    assert prepared.base_branch == "develop"
    assert "live session" in prepared.fallback_reason
    # Setup commands run once, in the session's own Setup — not here too.
    assert calls.clone == [False]
    assert prepared.prompt == "CONSOLIDATED in `/ws/pr-app-7`"


async def test_clone_mode_skips_the_base_clone(monkeypatch):
    from backend.web.core import ticket_start

    calls = _patch_prepare(monkeypatch, comments=[])
    monkeypatch.setattr(ticket_start, "workspace_mode", lambda: "clone")
    prepared = await pr_review.prepare_review(_pr())
    assert prepared.strategy == "clone" and calls.fast == []
    assert "clone" in prepared.fallback_reason


# --------------------------------------------------------------------------- #
# record_reviewed ledger round-trip
# --------------------------------------------------------------------------- #
def test_record_reviewed_marks_and_is_idempotent(monkeypatch, tmp_path):
    monkeypatch.setattr(pr_review, "_REPO_ROOT", tmp_path)
    pr = _pr(number=7, repo="acme/app")
    pr_review.record_reviewed(pr)
    assert ("acme/app", 7) in load_processed_prs(tmp_path)
    before = len(load_processed_prs(tmp_path))
    pr_review.record_reviewed(pr)  # second call short-circuits (already present)
    assert len(load_processed_prs(tmp_path)) == before


def test_self_review_prompt_targets_the_diff_not_comments():
    prompt = pr_review._self_review_prompt(_pr(), "/tmp/ws/pr-app-7")
    assert "git diff origin/main...HEAD" in prompt
    assert "unstaged" in prompt
    # Same no-commit contract as the comment-driven prompt.
    assert "git push" in prompt


def test_routes_registered():
    from backend.web import server

    paths = {getattr(r, "path", "") for r in server.app.routes}
    assert "/api/github/prs" in paths
    assert "/api/github/prs/review" in paths


def test_frontend_calls_the_open_pr_routes_the_server_serves():
    """The backend<->frontend contract: the shipped bundle calls both routes and
    the server serves them. The panel itself (list, refresh, Begin review, its
    stylesheet) is pinned against the source in
    frontend/src/__tests__/prReviewTabUi.test.ts."""
    from fastapi.testclient import TestClient

    from backend.web import server

    js = TestClient(server.app).get("/app.js").text
    assert '"/api/github/prs"' in js
    assert '"/api/github/prs/review"' in js
    paths = server.app.openapi()["paths"]
    assert "/api/github/prs" in paths
    assert "/api/github/prs/review" in paths
