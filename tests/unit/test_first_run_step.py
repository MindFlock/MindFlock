"""The first-run card's place (T-080): ``setup_steps.set_first_run`` keeps
which of its three steps the person is on, so quitting on step 2 opens step 2
again, and whether it was finished or skipped, after which it stays closed.
It rides in ``general.setup`` beside the checklist steps without disturbing
them, and ``GET /api/setup`` / ``POST /api/setup/first-run`` carry it."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from backend import doctor
from backend.config import settings as S
from backend.web import server
from backend.web.core import setup_steps


class TestStore:
    def test_a_new_install_is_on_step_one_and_open(self):
        assert setup_steps.first_run_state() == {
            "step": 1,
            "done": False,
            "skipped": False,
        }
        # Nothing is written for "step 1, open": an untouched store stays empty.
        assert setup_steps.compact(setup_steps.state()) == {}

    def test_the_step_is_kept_across_a_reload(self):
        setup_steps.set_first_run(2)
        assert S.load_settings().general.setup["first_run"] == {
            "step": 2,
            "done": False,
            "skipped": False,
        }
        assert setup_steps.first_run_state()["step"] == 2
        # Back works: the step can go down again, and step 1 drops the entry.
        setup_steps.set_first_run(1)
        assert "first_run" not in S.load_settings().general.setup

    def test_odd_steps_are_clamped(self):
        assert setup_steps.set_first_run(9)["step"] == 3
        assert setup_steps.set_first_run(-4)["step"] == 1
        assert setup_steps.set_first_run("x")["step"] == 1
        assert setup_steps.normalize({"first_run": "nope"}) == setup_steps.empty_state()

    def test_skip_closes_it_for_good(self):
        setup_steps.set_first_run(2)
        fr = setup_steps.set_first_run(skipped=True)
        assert fr == {"step": 2, "done": True, "skipped": True}
        # Closed is forward only: a later step or reopen changes nothing.
        assert setup_steps.set_first_run(3) == fr
        assert setup_steps.first_run_state() == fr

    def test_start_finishes_it_not_skipped(self):
        setup_steps.set_first_run(3)
        assert setup_steps.set_first_run(done=True) == {
            "step": 3,
            "done": True,
            "skipped": False,
        }

    def test_it_never_disturbs_the_checklist(self):
        setup_steps.set_first_run(2)
        assert setup_steps.mark("tools") is True
        assert setup_steps.first_run_state()["step"] == 2
        assert setup_steps.state()["tools"]["done"] is True
        assert [r["id"] for r in setup_steps.checklist()] == list(setup_steps.STEP_IDS)
        # onboarded still follows the repo step alone.
        assert S.load_settings().general.onboarded is False


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(doctor, "run_checks", lambda: [])
    monkeypatch.setattr(server, "ADDONS", [])
    monkeypatch.setattr(setup_steps, "provider_logins", lambda: [])
    monkeypatch.setattr(setup_steps, "github_connected", lambda checks=(): False)
    return TestClient(server.app)


class TestRoutes:
    def test_get_setup_carries_the_place(self, client):
        assert client.get("/api/setup").json()["first_run"] == {
            "step": 1,
            "done": False,
            "skipped": False,
        }
        r = client.post("/api/setup/first-run", json={"step": 2})
        assert r.status_code == 200
        assert r.json()["first_run"]["step"] == 2
        assert client.get("/api/setup").json()["first_run"]["step"] == 2

    def test_skip_and_odd_bodies(self, client):
        assert client.post("/api/setup/first-run", content=b"nope").status_code == 200
        r = client.post("/api/setup/first-run", json={"skipped": True})
        assert r.json()["first_run"] == {"step": 1, "done": True, "skipped": True}

    def test_owner_only(self, client, monkeypatch):
        async def no(scope):
            return False

        monkeypatch.setattr(server._auth, "may_configure", no)
        r = client.post("/api/setup/first-run", json={"step": 3})
        assert r.status_code == 403
        assert setup_steps.first_run_state()["step"] == 1


def test_a_step_and_a_skip_at_once_never_reopen_the_card(monkeypatch):
    """Continue then Esc a moment later: two requests at once. The store's
    writers take turns, so the skip is never overwritten by the step that
    read the store before it."""
    import threading
    import time

    real_state = setup_steps.state
    stepped = threading.Event()

    def slow_state():
        cur = real_state()
        if threading.current_thread().name == "step":
            stepped.set()
            time.sleep(0.2)  # the step's read, held open while the skip runs
        return cur

    monkeypatch.setattr(setup_steps, "state", slow_state)
    t = threading.Thread(target=setup_steps.set_first_run, args=(2,), name="step")
    t.start()
    stepped.wait(2)
    setup_steps.set_first_run(skipped=True)
    t.join()
    assert real_state()["first_run"]["done"] is True
