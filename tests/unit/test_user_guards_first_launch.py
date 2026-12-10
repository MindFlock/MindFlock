"""The guard hooks at the last four first-launch sites: Intake's issue start
(core/issue_start.py), the server's PR-review start (core/pr_review.py), an
epic's lead (core/epic_start.py) and a route opening a left-over folder in
place (core/flight_driver.py ``_open_in_place``).

Each runs the real start with a real hook script; the background launch is
captured and run by hand (test_flights_intake's ``launch`` fixture), and
``NewInstance`` only records — so "nothing was made" is ``launch.opts == []``.
"""

# ruff: noqa: F811 — the shared fixtures are imported, then named as arguments

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import epic_start as E
from backend.web.core import flight_driver as D
from backend.web.core import flights as F
from tests.unit.test_epic_start import wired  # noqa: F401 — fixture
from tests.unit.test_flights_intake import (  # noqa: F401 — fixtures
    _isolated,
    _settings,
    _stub_issue,
    _stub_pr,
    launch,
)
from tests.unit.test_user_guards_wiring import _configure, _script
from tests.unit.test_user_guards_wiring import store  # noqa: F401 — fixture

client = TestClient(server.app)


@pytest.fixture
def deny(tmp_path):
    """A session.create hook that keeps what it was shown and refuses."""
    seen = tmp_path / "doc.json"
    _configure(
        {
            "event": "session.create",
            "name": "policy",
            "command": _script(
                tmp_path,
                "open(%r, 'w').write(sys.stdin.read())\n"
                "print('repo frozen', file=sys.stderr)\nsys.exit(2)\n" % str(seen),
            ),
        }
    )
    return lambda: json.loads(seen.read_text())


REFUSAL = "Session refused by your guard hook “policy”: repo frozen"


def test_an_issue_start_is_refused_before_anything_is_made(launch, deny, monkeypatch):
    _stub_issue(monkeypatch)
    r = client.post("/api/github/issues/start", json={"repo": "o/r", "number": 9})
    assert r.status_code == 202
    launch.run()
    assert launch.opts == []
    assert ("session.create_failed", "issue-r-9") in launch.events
    doc = deny()
    assert doc["source"] == "issue" and doc["title"] == "issue-r-9"
    assert doc["prompt"].startswith("do the issue")


def test_a_pr_review_is_refused_and_its_route_says_why(launch, deny, monkeypatch):
    _stub_pr(monkeypatch)
    _settings({"github": {"repo_settings": {"o/r": {"plan": "builtin:pr"}}}})
    r = client.post("/api/github/prs/review", json={"repo": "o/r", "number": 7})
    assert r.status_code == 202
    f = F.for_session("pr-repo-7")
    launch.run()
    assert launch.opts == []
    after = F.get(f["id"])
    assert after["state"] == "cancelled" and REFUSAL in after["reason"]
    assert deny()["source"] == "pr_review"


def test_with_no_hooks_the_pr_review_starts_as_before(launch, monkeypatch):
    _stub_pr(monkeypatch)
    assert (
        client.post(
            "/api/github/prs/review", json={"repo": "o/r", "number": 7}
        ).status_code
        == 202
    )
    launch.run()
    assert len(launch.opts) == 1  # reached NewInstance (the stub stops there)


def test_an_epic_lead_is_refused_and_its_claim_released(
    wired, launch, deny, monkeypatch
):
    monkeypatch.setattr(E, "_lead_pr_base", lambda url: "main")
    from backend.ticket_ingestion import repo_routing

    monkeypatch.setattr(
        repo_routing, "targets_of", lambda src: [SimpleNamespace(url="git@x:o/r.git")]
    )
    failed = []
    monkeypatch.setattr(
        server, "_note_create_failure", lambda t, err: failed.append((t, err))
    )
    out = asyncio.run(E.launch("sc", "500"))
    assert out["started"] and E._claim_path("sc-epic-500").exists()
    launch.run()
    assert launch.opts == []
    assert failed == [("sc-epic-500", REFUSAL)]
    assert not E._claim_path("sc-epic-500").exists()
    assert deny()["source"] == "epic"


def test_a_route_open_in_place_is_refused_with_the_reason(launch, deny, tmp_path):
    with pytest.raises(D.CarryOnRefused, match="repo frozen"):
        asyncio.run(D._open_in_place("sc-1", str(tmp_path)))
    assert launch.opts == [] and "sc-1" not in server.ENGINE.instances
    doc = deny()
    assert doc["source"] == "route_reopen" and doc["repo"] == str(tmp_path)


def test_a_route_open_in_place_allowed_goes_on(launch, tmp_path):
    _configure({"event": "agent.launch", "command": _script(tmp_path, "sys.exit(0)\n")})
    # The NewInstance stub raises, which this site reports as "".
    assert asyncio.run(D._open_in_place("sc-1", str(tmp_path))) == ""
    assert len(launch.opts) == 1
