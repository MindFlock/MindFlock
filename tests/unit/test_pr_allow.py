"""Someone else's pull request opens only once the person allowed it
(backend/web/core/pr_allow.py)."""

from __future__ import annotations

import asyncio
import subprocess
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flight_driver, pr_allow, pr_review, setup_trust

client = TestClient(server.app)
SHA, LATER = "a" * 40, "b" * 40


def _pr(**over):
    d = dict(number=7, title="My PR", author="alice", head_sha=SHA, head_ref="x")
    return SimpleNamespace(
        **{**d, "url": "", "repo": "o/r", "base_ref": "main", **over}
    )


@pytest.fixture
def github(monkeypatch):
    """GitHub answers ``box.pr``; ``box.prepared`` counts workspaces made."""
    box = SimpleNamespace(pr=_pr(), login="me", prepared=0, came=SHA, failed=[])

    async def find(repo, number):
        return box.pr

    async def login():
        return box.login

    async def prepare(pr, exact=False):
        box.prepared += 1
        box.exact = exact
        return pr_review.PreparedReview(
            prompt="p", n_comments=0, strategy="worktree", head_sha=box.came
        )

    jobs = []
    monkeypatch.setattr(pr_review, "find_pr", find)
    monkeypatch.setattr(flight_driver, "_own_login", login)
    monkeypatch.setattr(pr_review, "prepare_review", prepare)
    monkeypatch.setattr(pr_review, "session_title", lambda p: "pr-allow-7")
    monkeypatch.setattr(server, "git_available", lambda: True)
    monkeypatch.setattr(server, "_register_task", jobs.append)
    monkeypatch.setattr(
        server.session,
        "NewInstance",
        lambda opts: (_ for _ in ()).throw(RuntimeError("reached the session")),
    )
    monkeypatch.setattr(
        server._events.BUS,
        "emit",
        lambda t, session="", data=None, **kw: (
            box.failed.append(data["error"]) if t == "session.create_failed" else None
        ),
    )

    def start():
        r = client.post("/api/github/prs/review", json={"repo": "o/r", "number": 7})
        while jobs:
            asyncio.run(jobs.pop())
        return r

    box.start = start
    yield box
    for j in jobs:
        j.close()
    server._pending_drop("pr-allow-7")


def _allow(sha=SHA, **body):
    return client.post(
        "/api/github/prs/allow",
        json={"repo": "o/r", "number": 7, "sha": sha, **body},
    )


def test_someone_elses_pull_request_is_not_opened(github):
    r = github.start()
    assert r.status_code == 403 and r.json()["code"] == "allow_pr"
    assert "is by alice, and MindFlock acts on GitHub as me" in r.json()["error"]
    assert "mindflock allow-pr o/r#7" in r.json()["error"]
    assert github.prepared == 0 and not server._pending_has("pr-allow-7")


@pytest.mark.parametrize("author,login", [("", "me"), ("alice", ""), ("", "")])
def test_cant_tell_whose_it_is_counts_as_someone_elses(github, author, login):
    github.pr, github.login = _pr(author=author), login
    assert github.start().status_code == 403
    assert github.prepared == 0


def test_your_own_opens_as_before(github):
    github.pr = _pr(author="Me")
    assert github.start().status_code == 202
    assert github.failed == ["reached the session"]


def test_allowed_at_one_commit_only(github):
    assert _allow().status_code == 200
    assert github.start().status_code == 202 and github.exact
    server._pending_drop("pr-allow-7")
    github.pr = _pr(head_sha=LATER)
    assert github.start().status_code == 403


def test_a_push_while_it_opens_is_not_covered(github):
    _allow()
    github.came = LATER
    assert github.start().status_code == 202
    assert github.exact and "pushed to since" in github.failed[0]


def test_an_allowed_author_covers_their_pull_requests_in_that_repo(github):
    assert _allow(author=True).json()["allowed"] == "pull requests by alice"
    github.pr = _pr(number=7, head_sha=LATER)
    assert github.start().status_code == 202
    assert not github.exact
    for slug, pr in (("other/repo", _pr()), ("o/r", _pr(author="bob"))):
        assert asyncio.run(pr_allow.decide(slug, pr))[0]


def test_an_approved_setup_command_never_counts(github):
    text = pr_allow._one_text(7, SHA)
    for kind in setup_trust.KINDS:
        digest = setup_trust.text_hash(kind, text)
        with setup_trust._edit() as d:
            setup_trust._remember(d, "origin:o/r", kind, digest, {"hash": digest})
    assert github.start().status_code == 403


def test_forgetting_asks_again(github):
    _allow()
    r = client.post(
        "/api/setup-trust/forget", json={"repo": "origin:o/r", "kind": pr_allow.KIND}
    )
    assert r.json()["forgotten"] == 1
    assert github.start().status_code == 403


def test_only_the_person_allows(github, monkeypatch):
    async def no(scope):
        return False

    monkeypatch.setattr(server._auth, "may_configure", no)
    assert _allow().status_code == 403
    assert asyncio.run(pr_allow.decide("o/r", _pr()))[0]


def test_only_what_the_person_saw_is_allowed(github):
    r = _allow(sha="")
    assert r.json()["allowed"] == "" and r.json()["sha"] == SHA
    assert _allow(sha=LATER).status_code == 409
    assert github.start().status_code == 403


def test_the_review_route_action_is_held_too(github, monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))

    async def none(*a):
        return ""

    monkeypatch.setattr(pr_review, "find_pr_session", none)
    r = client.post(
        "/api/pr-review",
        json={"pr_url": "https://github.com/o/r/pull/7", "plan": "builtin:pr"},
    )
    assert r.status_code == 403 and "allow-pr" in r.text
    assert github.prepared == 0


def test_the_clone_fallback_reports_its_commit(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True)

    git("init", "-q")
    git(
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    assert len(pr_review._head_of(str(tmp_path))) == 40


@pytest.fixture
def command(monkeypatch):
    from backend import cli

    box = SimpleNamespace(sent=[], tty=True, answer="y")

    def post(base, path, body, **kw):
        box.sent.append({"path": path, **body})
        return {
            "allowed": "x",
            "title": "t\x1b[2K\u202e\nby me",
            "author": "alice",
            "sha": SHA,
        }

    monkeypatch.setattr(cli.client, "discover", lambda h, p: "base")
    monkeypatch.setattr(cli.client, "post", post)
    monkeypatch.setattr(
        cli.sys, "stdin", SimpleNamespace(isatty=lambda: box.tty), raising=False
    )
    monkeypatch.setattr("builtins.input", lambda q: box.answer)
    box.run = lambda *a: cli.main(["allow-pr", *a])
    return box


@pytest.mark.parametrize("name", ["o/r#7", "https://github.com/o/r/pull/7/files"])
def test_the_command_allows_the_commit_it_showed(command, capsys, name):
    assert command.run(name) == 0
    want = {"path": "/api/github/prs/allow", "repo": "o/r", "number": 7}
    want["author"] = False
    assert command.sent == [want, {**want, "sha": SHA}]
    out = capsys.readouterr().out
    assert "by alice, at " + SHA[:12] in out and "Start it again" in out
    assert "\x1b" not in out and "\u202e" not in out and "\nby me" not in out


def test_the_command_takes_a_no_and_needs_a_terminal(command):
    command.answer = ""
    assert command.run("o/r#7") == 1
    assert [s for s in command.sent if s.get("sha")] == []
    command.tty, command.sent = False, []
    assert command.run("o/r#7", "--author") == 2 and command.sent == []


def _origin(tmp_path):
    """A forge with pull request 7 pushed from A to B, and A gone."""

    def git(d, *a):
        ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
        return subprocess.run(
            ["git", "-C", str(d), *ident, *a],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    forge = tmp_path / "forge"
    forge.mkdir()
    git(forge, "init", "-q", "-b", "main")
    git(forge, "commit", "-q", "--allow-empty", "-m", "base")
    git(forge, "commit", "-q", "--allow-empty", "-m", "A")
    a = git(forge, "rev-parse", "HEAD")
    git(forge, "update-ref", "refs/pull/7/head", a)
    git(forge, "reset", "-q", "--hard", "HEAD~1")
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(forge), str(clone))
    return git, forge, clone, a


def test_the_clone_never_checks_out_a_later_push(tmp_path):
    from backend.ticket_ingestion import pr_provisioner as P

    git, forge, clone, a = _origin(tmp_path)
    prov = P.PRProvisioner(SimpleNamespace())
    pr = _pr(head_sha=a, clone_url=str(forge))
    asyncio.run(prov._checkout_pr_head(pr, clone, exact=True))
    assert git(clone, "rev-parse", "HEAD") == a
    git(forge, "commit", "-q", "--allow-empty", "-m", "B")
    git(forge, "update-ref", "refs/pull/7/head", "HEAD")
    with pytest.raises(P.PRMoved):
        asyncio.run(prov._checkout_pr_head(pr, clone, exact=True))
    assert git(clone, "rev-parse", "HEAD") == a


def test_an_agent_is_told_to_ask_its_user():
    from backend import client as http
    from backend.mcp.flights import FlightTools

    err = http.ApiError(403, "Pull request #7 is by alice", {"code": "allow_pr"})
    text = str(FlightTools()._flight_error(err, "run_pr_review"))
    assert "is by alice" in text and "Tell your user" in text


def test_a_bots_pull_request_says_the_same(github):
    from backend.web.core import pr_allow

    github.pr = _pr(author="dependabot[bot]")
    said, _ = asyncio.run(pr_allow.decide("o/r", github.pr))
    assert "is by dependabot[bot]" in said
    assert "`mindflock allow-pr o/r#7`" in said and "--author" in said
    pr_allow.allow("o/r", 7, "", "dependabot[bot]", every=True)
    assert asyncio.run(pr_allow.decide("o/r", github.pr)) == ("", False)
