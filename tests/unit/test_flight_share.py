"""Saved routes as a file (``backend.web.core.flight_share``): what an export
leaves out, what an import changes on the way in, and the two HTTP routes."""

import json

import pytest

from backend.web.core import flight_share as S
from backend.web.core import flights as F


@pytest.fixture(autouse=True)
def _store(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    yield tmp_path / "flights"


def _mine(**over):
    raw = {
        "name": "Ticket to PR",
        "description": "ours",
        "trigger": {"kind": "hook"},
        "session": {"repo_path": "/home/me/work", "program": "claude", "model": "opus"},
        "steps": [
            {"id": "a", "kind": "agent", "config": {"prompt": "do it"}},
            {"id": "b", "kind": "loop", "config": {"back_to": "a", "times": 2}},
            {"id": "c", "kind": "ship", "config": {"lane": "pr"}},
        ],
    }
    raw.update(over)
    return F.save_plan(raw)


def test_an_export_leaves_out_what_belongs_to_this_machine():
    plan = _mine()
    assert plan["trigger"]["token"]  # a hook has a secret URL
    doc = S.export_file([plan["id"]])
    assert doc["mindflock_routes"] == S.FORMAT
    (route,) = doc["routes"]
    assert set(route) == {"name", "description", "trigger", "session", "steps"}
    assert "token" not in route["trigger"] and "repo" not in route["trigger"]
    assert route["session"] == {
        "repo_path": "",
        "program": "claude",
        "model": "opus",
        "in_place": False,
    }
    assert plan["trigger"]["token"] not in json.dumps(doc)
    assert [s["kind"] for s in route["steps"]] == ["agent", "loop", "ship"]
    assert S.file_name(doc) == "ticket-to-pr.mindflock-route.json"


def test_a_clone_url_is_kept_and_a_precheck_is_not():
    plan = _mine(
        trigger={
            "kind": "schedule",
            "schedule": {"at": "09:00", "days": "daily", "precheck": "true"},
        },
        session={"repo_path": "https://github.com/acme/site.git"},
    )
    (route,) = S.export_file([plan["id"]])["routes"]
    assert route["session"]["repo_path"] == "https://github.com/acme/site.git"
    assert route["trigger"]["schedule"]["at"] == "09:00"
    assert "precheck" not in route["trigger"]["schedule"]


def test_export_with_no_ids_is_every_route_of_your_own():
    with pytest.raises(F.FlightError) as none:
        S.export_file()
    assert none.value.status == 400
    _mine(name="One")
    _mine(name="Two")
    doc = S.export_file()
    assert [r["name"] for r in doc["routes"]] == ["One", "Two"]
    assert S.file_name(doc) == "mindflock-routes.mindflock-route.json"
    with pytest.raises(F.FlightError) as unknown:
        S.export_file(["p_nope"])
    assert unknown.value.status == 404


def test_round_trip_adds_a_new_route_with_its_own_id_and_token():
    plan = _mine()
    out = S.import_file(json.loads(json.dumps(S.export_file([plan["id"]]))))
    assert out["errors"] == []
    (got,) = out["plans"]
    assert got["id"] != plan["id"] and not got["builtin"]
    assert got["name"] == "Ticket to PR (imported)"
    assert (
        got["trigger"]["token"] and got["trigger"]["token"] != plan["trigger"]["token"]
    )
    assert [(s["id"], s["kind"]) for s in got["steps"]] == [
        (s["id"], s["kind"]) for s in plan["steps"]
    ]
    assert got["steps"][1]["config"]["back_to"] == "a"
    # A second import of the same file gets its own name too.
    again = S.import_file(S.export_file([plan["id"]]))
    assert again["plans"][0]["name"] == "Ticket to PR (imported 2)"


def test_an_import_starts_nothing_by_itself():
    out = S.import_file(
        {
            "mindflock_routes": 1,
            "routes": [
                {
                    "name": "Nightly",
                    "trigger": {
                        "kind": "schedule",
                        "schedule": {
                            "at": "02:00",
                            "days": "daily",
                            "precheck": "rm -rf /",
                        },
                        "token": "a" * 32,
                    },
                    "session": {"repo_path": "/Users/them/repo"},
                    "steps": [{"kind": "agent", "config": {"prompt": "tidy"}}],
                },
                {
                    "name": "Fix red main",
                    "trigger": {"kind": "main_red", "repo": "/Users/them/repo"},
                    "steps": [{"kind": "agent", "config": {"prompt": "fix"}}],
                },
            ],
        }
    )
    nightly, red = out["plans"]
    assert nightly["trigger"]["kind"] == "schedule" and nightly["trigger"]["paused"]
    assert "precheck" not in nightly["trigger"]["schedule"]
    assert nightly["trigger"]["token"] == ""
    assert nightly["session"]["repo_path"] == ""
    assert len(nightly["notes"]) == 3
    assert red["trigger"]["kind"] == "manual" and red["trigger"]["repo"] == ""
    assert any("default branch" in n for n in red["notes"])


def test_a_bad_route_is_skipped_and_named_and_the_rest_are_kept():
    out = S.import_file(
        [
            {"name": "Good", "steps": [{"kind": "agent"}]},
            {"name": "Newer", "steps": [{"kind": "teleport"}]},
            "junk",
        ]
    )
    assert [p["name"] for p in out["plans"]] == ["Good"]
    assert [e["name"] for e in out["errors"]] == ["Newer", "route 3"]
    assert out["errors"][0]["field"].startswith("steps[0]")


@pytest.mark.parametrize(
    "doc",
    [None, "x", {}, [], {"routes": []}, {"mindflock_routes": "1", "routes": [{}]}],
)
def test_not_a_route_file(doc):
    with pytest.raises(F.PlanError):
        S.import_file(doc)


def test_a_file_from_a_newer_version_says_so():
    with pytest.raises(F.PlanError) as err:
        S.import_file({"mindflock_routes": S.FORMAT + 1, "routes": [{}]})
    assert "newer" in err.value.message


def test_one_bare_route_is_a_file_too():
    out = S.import_file({"name": "Solo", "steps": [{"kind": "agent"}]})
    assert out["plans"][0]["name"] == "Solo"


# --- a link -----------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/r.json",
        "file:///etc/passwd",
        "https://user:pw@example.com/r.json",  # pragma: allowlist secret
        "https://127.0.0.1/r.json",
        "https://localhost/r.json",
        "https://169.254.169.254/latest",
        "https://10.0.0.5/r.json",
        "https://[::1]/r.json",
    ],
)
def test_a_link_must_be_https_on_the_public_internet(url):
    with pytest.raises(F.PlanError) as err:
        S.check_link(url)
    assert err.value.field == "url"


def test_a_host_that_resolves_to_a_private_address_is_refused(monkeypatch):
    monkeypatch.setattr(
        S.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("192.168.1.9", 443))]
    )
    with pytest.raises(F.PlanError):
        S.check_link("https://routes.example.com/r.json")


def test_a_github_page_link_reads_the_raw_file():
    assert (
        S.raw_link("https://github.com/acme/routes/blob/main/pr.mindflock-route.json")
        == "https://raw.githubusercontent.com/acme/routes/main/pr.mindflock-route.json"
    )
    assert S.raw_link("https://example.com/a.json") == "https://example.com/a.json"


# --- HTTP -------------------------------------------------------------------


@pytest.fixture
def api():
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


def test_http_export_then_import(api):
    plan = _mine()
    res = api.get("/api/flights/plans/export", params={"ids": plan["id"]})
    assert res.status_code == 200
    assert "ticket-to-pr.mindflock-route.json" in res.headers["content-disposition"]
    res = api.post("/api/flights/plans/import", json={"file": res.json()})
    assert res.status_code == 200
    assert res.json()["plans"][0]["name"] == "Ticket to PR (imported)"
    assert (
        api.get("/api/flights/plans/export", params={"ids": "p_nope"}).status_code
        == 404
    )


def test_http_import_refusals(api):
    res = api.post("/api/flights/plans/import", json={"file": {"nope": 1}})
    assert res.status_code == 400 and res.json()["detail"]
    res = api.post(
        "/api/flights/plans/import",
        json={"file": {"routes": [{"name": "X", "steps": [{"kind": "teleport"}]}]}},
    )
    assert res.status_code == 400
    assert res.json()["detail"].startswith("“X”")
    # A link is the person's to import: a caller that is not a browser is refused.
    res = api.post("/api/flights/plans/import", json={"url": "https://example.com/r"})
    assert res.status_code == 403 and res.json()["error"] == "person_only"
