"""Session Templates addon: CRUD store + manifest.

Locks that the addon self-registers on the generic slot path and that its
JSON store round-trips (upsert-by-name, delete), with launching left to the
existing POST /api/instances (not re-implemented here).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import templates

client = TestClient(server.app)


@pytest.fixture
def store(monkeypatch, tmp_path):
    """Point the template store at an isolated tmp file for the whole request."""
    path = tmp_path / "session_templates.json"
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(path))
    return path


# --------------------------------------------------------------------------- #
# Registration / manifest
# --------------------------------------------------------------------------- #
def test_templates_registered_on_generic_slot_path():
    data = client.get("/api/addons").json()
    tpl = next(a for a in data["addons"] if a["id"] == "templates")
    fe = tpl["frontend"][0]
    # No sidebar bar and no module: the manager is the SPA's TemplatesDialog
    # (New → Manage…, palette "Templates…"), which calls this router directly.
    assert fe["where"] == "dialog"
    assert fe["module"] is None
    assert fe["builtin_ui"] is True
    assert fe["api_base"] == "/api/templates"


def test_templates_are_a_settings_sync_unit():
    """One Templates list everywhere: the store is registered with settings
    sync (``store:templates``, keyed by name), so a template saved on one
    device is what the New dialog on every other device offers."""
    from backend.web.core import settings_sync
    import backend.web.core.sync_stores  # noqa: F401  (registers at import)

    assert "store:templates" in settings_sync.bases()
    st = settings_sync._stores()["templates"]
    assert st.label == "Session templates"


# --------------------------------------------------------------------------- #
# CRUD over the store
# --------------------------------------------------------------------------- #
def test_create_list_update_delete(store):
    assert client.get("/api/templates").json()["templates"] == []

    # create
    r = client.post(
        "/api/templates",
        json={
            "name": "fix-tests",
            "program": "claude",
            "prompt": "fix the failing tests",
            "provisioned": True,
            "workspace_strategy": "clone",
        },
    )
    assert r.status_code == 200
    saved = r.json()["template"]
    assert saved["name"] == "fix-tests" and saved["provisioned"] is True
    assert saved["workspace_strategy"] == "clone"

    listed = client.get("/api/templates").json()["templates"]
    assert len(listed) == 1 and listed[0]["prompt"] == "fix the failing tests"

    # an edit (``replace``) upserts by name, case aside: no duplicate
    r = client.post(
        "/api/templates",
        json={"name": "Fix-Tests", "prompt": "new prompt", "replace": True},
    )
    assert r.status_code == 200
    listed = r.json()["templates"]
    assert len(listed) == 1
    assert listed[0]["prompt"] == "new prompt"
    assert listed[0]["provisioned"] is False  # a fresh body resets unspecified fields

    # delete
    r = client.delete("/api/templates/fix-tests")
    assert r.json()["deleted"] is True
    assert client.get("/api/templates").json()["templates"] == []
    # deleting a missing one is a false, not an error
    assert client.delete("/api/templates/nope").json()["deleted"] is False


# --------------------------------------------------------------------------- #
# A name is a key, never a merge: two tasks stay two schedules
# --------------------------------------------------------------------------- #
DAILY = {"at": "09:00", "days": "weekdays"}


@pytest.fixture
def agent_here(monkeypatch):
    """The agent is installed: a schedule for a missing one is refused, and
    CI has none."""
    monkeypatch.setattr(templates, "_agent_installed", lambda program: True)


def _schedule(name, prompt, **extra):
    body = {"name": name, "prompt": prompt, "repo_path": "/tmp", "schedule": DAILY}
    body.update(extra)
    return client.post("/api/templates", json=body)


def test_a_different_task_under_a_taken_name_is_a_second_schedule(store, agent_here):
    """The top box, New and Ideas name a schedule after the task's first
    words: two tasks that start alike must not replace each other."""
    a = _schedule("Clean out old", "Clean out old log files")
    b = _schedule("Clean out old", "Clean out old docker images")
    assert a.status_code == 200 and b.status_code == 200
    assert b.json()["template"]["name"] == "Clean out old 2"
    by_name = {
        t["name"]: t["prompt"] for t in client.get("/api/templates").json()["templates"]
    }
    assert by_name == {
        "Clean out old": "Clean out old log files",
        "Clean out old 2": "Clean out old docker images",
    }
    c = _schedule("clean out OLD", "Clean out old caches")
    assert c.json()["template"]["name"] == "clean out OLD 3"


def test_the_same_task_again_updates_its_schedule(store, agent_here):
    _schedule("Clean out old", "Clean out old log files")
    r = _schedule(
        "Clean out old",
        "clean out  old log files",
        schedule={"at": "18:00", "days": "daily"},
    )
    listed = r.json()["templates"]
    assert len(listed) == 1 and listed[0]["schedule"]["at"] == "18:00"


def test_an_edit_still_replaces_that_schedule(store, agent_here):
    """The editors (lib/templates.ts saveTemplate) say ``replace``: a changed
    prompt is the same schedule edited, not a new one."""
    _schedule("Nightly", "Run the slow tests")
    r = _schedule("Nightly", "Run the slow tests and the lint", replace=True)
    listed = r.json()["templates"]
    assert [t["name"] for t in listed] == ["Nightly"]
    assert listed[0]["prompt"] == "Run the slow tests and the lint"
    assert "replace" not in listed[0]  # a flag of the save, never stored


def test_a_numbered_name_still_fits_the_cap(store, agent_here):
    long = "x" * templates._MAX_NAME
    _schedule(long, "one task")
    r = _schedule(long, "another task")
    name = r.json()["template"]["name"]
    assert name.endswith(" 2") and len(name) <= templates._MAX_NAME


def test_save_template_is_still_an_upsert_for_internal_callers(store):
    """Settings sync, Pause/Resume and Dispatch call save_template with a
    name they mean: it keeps replacing."""
    templates.save_template({"name": "A", "prompt": "one"})
    templates.save_template({"name": "a", "prompt": "two"})
    assert [t["prompt"] for t in templates.list_templates()] == ["two"]


def test_validation(store):
    assert client.post("/api/templates", json={"name": "  "}).status_code == 400
    assert (
        client.post(
            "/api/templates", json={"name": "x", "workspace_strategy": "bogus"}
        ).status_code
        == 400
    )


def test_field_size_backstops(store):
    assert client.post("/api/templates", json={"name": "x" * 101}).status_code == 400
    assert (
        client.post(
            "/api/templates", json={"name": "ok", "prompt": "p" * 20001}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/templates", json={"name": "ok", "program": "p" * 1001}
        ).status_code
        == 400
    )
    # a normal, sensibly-sized template still saves
    assert (
        client.post(
            "/api/templates", json={"name": "ok", "prompt": "do the thing"}
        ).status_code
        == 200
    )


def test_clean_drops_unknown_and_coerces(store):
    saved = templates.save_template(
        {"name": " t1 ", "program": " claude ", "junk": "ignored", "provisioned": 1}
    )
    assert saved["name"] == "t1"  # trimmed
    assert saved["program"] == "claude"  # trimmed
    assert "junk" not in saved  # unknown dropped
    assert saved["provisioned"] is True  # coerced to bool
    assert saved["workspace_strategy"] == "worktree"  # invalid/missing -> default
