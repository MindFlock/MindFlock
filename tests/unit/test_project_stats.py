"""Reports › Projects and Work's project filter (core/project_stats.py):
the project name every store joins on, this computer's counts from the
Workflow units, Sent back / Verify verdicts and Couldn't do items, several
computers' counts merged, the rows (with and without GitHub), the Work
report narrowed to one project, and the two routes. GitHub is stubbed at
github_pr's seams; nothing reads the real engine or the network.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import workflow
from backend.web.core import github_pr
from backend.web.core import project_stats as PS
from backend.web.core import rework

client = TestClient(server.app)

NOW = 1_800_000_000.0
DAY = 86400.0


@pytest.fixture(autouse=True)
def _no_cache():
    PS._GH_CACHE.clear()
    yield
    PS._GH_CACHE.clear()


@pytest.mark.parametrize(
    "raw, name",
    [
        ("/Users/me/code/acme-api", "acme-api"),
        ("/Users/me/code/acme-api/", "acme-api"),
        ("C:\\code\\acme-web", "acme-web"),
        ("acme-docs", "acme-docs"),
        ("git@github.com:acme/acme-api.git", "acme-api"),
        ("https://github.com/acme/acme-api", "acme-api"),
        ("", ""),
    ],
)
def test_a_project_is_named_the_way_the_sidebar_names_it(raw, name):
    assert PS.project_name(raw) == name


def _counts():
    out: dict = {}
    PS.count_items(
        out,
        [
            # committed this week: counts its lead time
            {
                "repo": "acme-api",
                "commit_at": NOW - DAY,
                "lead_to_commit": 600.0,
                "active_to_commit": 400.0,
                "status": "committed",
                "end": NOW - DAY,
            },
            {
                "repo": "acme-api",
                "commit_at": NOW - 2 * DAY,
                "lead_to_commit": 1800.0,
                "active_to_commit": 900.0,
                "status": "committed",
                "end": NOW - 2 * DAY,
            },
            # committed before the week: not counted
            {
                "repo": "acme-api",
                "commit_at": NOW - 9 * DAY,
                "lead_to_commit": 99999.0,
                "status": "committed",
                "end": NOW - 9 * DAY,
            },
            {
                "repo": "acme-web",
                "commit_at": None,
                "lead_to_commit": None,
                "status": "in_progress",
                "end": NOW,
            },
            {
                "repo": "",
                "commit_at": NOW,
                "lead_to_commit": 5.0,
                "status": "committed",
                "end": NOW,
            },
        ],
        NOW,
    )
    PS.count_verdicts(
        out,
        [
            {"ts": NOW - DAY, "kind": "sent_back", "repo": "/src/acme-api"},
            {"ts": NOW - DAY, "kind": "looks_good", "repo": "/src/acme-api"},
            {"ts": NOW - 2 * DAY, "kind": "verified", "repo": "/src/acme-api"},
            {"ts": NOW - 3 * DAY, "kind": "not_verified", "repo": "/src/acme-api"},
            {"ts": NOW - DAY, "kind": "merged", "repo": "/src/acme-api"},
            # an old merge: in the weekly bars, not this week's verdicts
            {"ts": NOW - 20 * DAY, "kind": "merged", "repo": "/src/acme-api"},
            {"ts": NOW - 10 * DAY, "kind": "sent_back", "repo": "/src/acme-web"},
        ],
        NOW,
    )
    PS.count_couldnt(
        out,
        [
            {"state": "open", "repo": "/src/acme-web"},
            {"state": "open", "repo": "/src/acme-web"},
            {"state": "done", "repo": "/src/acme-web"},
        ],
    )
    return out


def test_this_computers_counts_per_project():
    c = _counts()
    api, web = c["acme-api"], c["acme-web"]
    assert api["leads"] == [600.0, 1800.0] and api["actives"] == [400.0, 900.0]
    # sent_back, looks_good, verified, not_verified, merged this week
    assert (api["rejected"], api["judged"]) == (2, 5)
    assert (api["verify_passed"], api["verify_failed"]) == (1, 1)
    assert api["merged_weeks"][-1] == 1 and api["merged_weeks"][-3] == 1
    assert api["last_merge"] == {"at": NOW - DAY, "number": None, "url": None}
    assert api["paths"] == ["/src/acme-api"]
    assert web["in_progress"] == 1 and web["couldnt_do"] == 2
    # last week's verdict is not this week's
    assert web["judged"] == 0
    assert "" not in c


def test_rows_without_github_say_so_and_count_merges_mindflock_saw():
    rows = PS.build_rows(_counts(), NOW)
    assert [r["name"] for r in rows] == ["acme-api", "acme-web"]
    api = rows[0]
    assert api["checks"] is None and api["github"]["state"] == "unknown"
    assert api["merges_from"] == "mindflock" and api["merged_week"] == 1
    assert api["median_to_commit"] == 1200.0 and api["p90_to_commit"] == 1800.0
    assert api["median_active_to_commit"] == 650.0 and api["committed"] == 2
    assert api["sent_back"] == {"rejected": 2, "judged": 5}
    assert api["verify"] == {"passed": 1, "failed": 1}
    assert api["prs_failing"] is None
    web = rows[1]
    assert web["median_to_commit"] is None and web["couldnt_do"] == 2


def test_rows_with_github_take_its_merges_checks_and_failing_prs():
    c = _counts()
    c["acme-api"]["gh"] = {
        "state": "connected",
        "slug": "acme/acme-api",
        "url": "https://github.com/acme/acme-api",
        "branch": "main",
        "checks": "failed",
        "checks_why": "",
        "last_merge": {
            "at": NOW - 3600,
            "number": 318,
            "url": "https://github.com/acme/acme-api/pull/318",
        },
        "merged_weeks": [3, 4, 2, 5, 4, 6, 5, 6],
        "prs_open": 4,
        "prs_failing": 1,
    }
    api = PS.build_rows(c, NOW)[0]
    assert api["checks"] == "failed" and api["branch"] == "main"
    assert api["merges_from"] == "github" and api["merged_week"] == 6
    assert api["last_merge"]["number"] == 318
    assert (api["prs_open"], api["prs_failing"]) == (4, 1)


def test_counts_from_several_computers_add_up():
    a = _counts()
    b = {
        "acme-api": {
            **PS._blank("acme-api"),
            "leads": [3000.0],
            "rejected": 1,
            "judged": 1,
            "merged_weeks": [0, 0, 0, 0, 0, 0, 0, 2],
            "last_merge": {"at": NOW - 60, "number": None, "url": None},
        },
        "acme-docs": {**PS._blank("acme-docs"), "couldnt_do": 1},
    }
    m = PS.merge_counts([a, b])
    api = m["acme-api"]
    assert sorted(api["leads"]) == [600.0, 1800.0, 3000.0]
    assert (api["rejected"], api["judged"]) == (3, 6)
    assert api["merged_weeks"][-1] == 3
    assert api["last_merge"]["at"] == NOW - 60
    assert m["acme-docs"]["couldnt_do"] == 1
    row = next(r for r in PS.build_rows(m, NOW) if r["name"] == "acme-api")
    assert row["median_to_commit"] == 1800.0


def _scenario():
    """Two sessions, one per project, each committing once."""
    rows = []
    for s, repo in (("a", "acme-api"), ("w", "acme-web")):
        rows.append(
            {"t": NOW - 5000, "k": "meta", "s": s, "repo": repo, "branch": "feat/" + s}
        )
        rows.append({"t": NOW - 5000, "k": "head", "s": s, "sha": "0" * 40})
        rows.append({"t": NOW - 5000, "k": "ph", "s": s, "ph": "agent", "a": False})
        rows.append(
            {
                "t": NOW - 3000,
                "k": "commit",
                "s": s,
                "sha": "1" * 40,
                "n": 1,
                "merge": 0,
            }
        )
        rows.append({"t": NOW - 3000, "k": "ph", "s": s, "ph": "committed", "a": False})
    rows += [{"t": NOW - 5000 + x, "k": "hb"} for x in range(0, 5001, 300)]
    return rows


def test_rows_for_a_project_keep_its_sessions_and_the_heartbeats():
    rows = PS.rows_for_project(_scenario(), "/src/acme-api")
    assert {r.get("s") for r in rows} == {"a", None}
    assert sum(1 for r in rows if r["k"] == "hb") == 17


def test_work_narrowed_to_one_project_is_the_reports_own_numbers(tmp_path, monkeypatch):
    p = tmp_path / "wf.jsonl"
    monkeypatch.setenv("MINDFLOCK_WORKFLOW_FILE", str(p))
    monkeypatch.setattr(workflow, "_live_titles", lambda: ["a", "w"])
    shift = time.time() - NOW
    p.write_text(
        "".join(json.dumps({**r, "t": r["t"] + shift}) + "\n" for r in _scenario())
    )
    every = client.get("/api/reports/work?range=7d").json()
    assert every["project"] == "" and every["kpi"]["committed"] == 2
    assert every["kpi"] == client.get("/api/workflow/summary?range=7d").json()["kpi"]
    one = client.get(
        "/api/reports/work", params={"range": "7d", "project": "acme-api"}
    ).json()
    assert one["project"] == "acme-api" and one["kpi"]["committed"] == 1
    assert {it["repo"] for it in one["items"]} == {"acme-api"}
    assert all("timeline" not in it for it in one["items"])
    none = client.get("/api/reports/work", params={"project": "nope"}).json()
    assert none["kpi"]["committed"] == 0 and none["items"] == []


def _git_repo(path, origin):
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(
        ["git", "-C", str(path), "remote", "add", "origin", origin], check=True
    )
    return str(path)


def test_projects_route_without_a_github_token_says_connect_and_does_not_error(
    tmp_path, monkeypatch
):
    repo = _git_repo(tmp_path / "acme-api", "https://github.com/acme/acme-api.git")
    rework.record("sent_back", "s1", repo=repo, branch="feat/x")
    rework.record("looks_good", "s2", repo=repo, branch="feat/y")

    async def no_token():
        return ""

    monkeypatch.setattr(github_pr, "api_token", no_token)
    monkeypatch.setattr(PS, "_known_locations", lambda: {})
    body = client.get("/api/reports/projects").json()
    assert "error" not in body
    row = next(r for r in body["projects"] if r["name"] == "acme-api")
    assert row["github"] == {
        "state": "no_token",
        "why": "Connect GitHub to see checks",
        "url": "",
        "slug": "",
    }
    assert row["checks"] is None and row["sent_back"] == {"rejected": 1, "judged": 2}
    assert body["weeks"] == PS.WEEKS and body["devices"]


@pytest.mark.parametrize(
    "token, state, why",
    [
        ("", "no_token", "Connect GitHub to see checks"),
        ("t0ken", "no_copy", "Not on this computer, so GitHub can't be read for it"),
    ],
)
def test_a_project_with_no_copy_here_still_says_why_it_has_no_checks(
    monkeypatch, token, state, why
):
    # Known only from its history (the checkout is gone or elsewhere).
    rework.record("sent_back", "s1", repo="/gone/acme-docs", branch="b")

    async def api_token():
        return token

    monkeypatch.setattr(github_pr, "api_token", api_token)
    monkeypatch.setattr(PS, "_known_locations", lambda: {})
    body = client.get("/api/reports/projects").json()
    row = next(r for r in body["projects"] if r["name"] == "acme-docs")
    assert (row["github"]["state"], row["github"]["why"]) == (state, why)
    assert row["checks"] is None


def test_projects_route_here_gives_raw_counts_for_another_computer(
    tmp_path, monkeypatch
):
    repo = _git_repo(tmp_path / "acme-web", "/no/remote/here")
    rework.record("verified", "s1", repo=repo, branch="b")
    monkeypatch.setattr(PS, "_known_locations", lambda: {})
    body = client.get("/api/reports/projects?here=1").json()
    c = body["counts"]["acme-web"]
    assert c["verify_passed"] == 1 and c["gh"]["state"] == "no_remote"
    assert "projects" not in body


def test_github_facts_read_checks_merges_and_failing_prs(tmp_path, monkeypatch):
    repo = _git_repo(tmp_path / "acme-api", "git@github.com:acme/acme-api.git")
    now = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))  # noqa: E731

    async def token():
        return "t0k"

    async def request(method, path, *, token, params=None, body=None):
        assert token == "t0k" and method == "GET"
        if path == "/repos/acme/acme-api":
            return 200, {
                "default_branch": "trunk",
                "html_url": "https://github.com/acme/acme-api",
            }
        if params and params.get("state") == "closed":
            return 200, [
                {"number": 318, "merged_at": iso(now - 3600), "html_url": "u318"},
                {"number": 317, "merged_at": None},
                {"number": 300, "merged_at": iso(now - 15 * DAY), "html_url": "u300"},
            ]
        if params and params.get("state") == "open":
            return 200, [{"head": {"sha": "aaa"}}, {"head": {"sha": "bbb"}}]
        raise AssertionError(path)

    async def checks_why(wt, ref):
        return {"trunk": ("ok", ""), "aaa": ("failed", ""), "bbb": ("pending", "")}[ref]

    monkeypatch.setattr(github_pr, "api_token", token)
    monkeypatch.setattr(github_pr, "_request", request)
    monkeypatch.setattr(github_pr, "pr_checks_why", checks_why)
    facts = asyncio.run(PS.github_facts(repo, now))
    assert facts["state"] == "connected" and facts["branch"] == "trunk"
    assert facts["checks"] == "ok"
    assert facts["last_merge"] == {
        "at": pytest.approx(now - 3600, abs=1),
        "number": 318,
        "url": "u318",
    }
    assert facts["merged_weeks"][-1] == 1 and facts["merged_weeks"][-3] == 1
    assert (facts["prs_open"], facts["prs_failing"]) == (2, 1)
    # cached: a second read asks nothing
    monkeypatch.setattr(github_pr, "_request", None)
    assert asyncio.run(PS.github_facts(repo, now + 10)) is facts


def test_a_guest_link_is_refused(monkeypatch):
    from backend.web.core import guests

    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"id": "g"})
    assert client.get("/api/reports/projects").status_code == 403
    assert client.get("/api/reports/work").status_code == 403
