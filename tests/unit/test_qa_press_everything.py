"""scripts/qa/press_everything.py: the crawl that presses every control (T-124).

The browser part needs a scratch app and Chrome (run it by hand, see
docs/qa/1.0-ux-sweep.md); these tests pin the parts that decide what it is
allowed to do: nothing that leaves the computer or restarts the server is
sent, controls that change the fleet are pressed last, a setting a press
wrote is put back, and the summary counts what the runs say.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "qa" / "press_everything.py"
_spec = importlib.util.spec_from_file_location("qa_press_everything", _SCRIPT)
qa = importlib.util.module_from_spec(_spec)
sys.modules["qa_press_everything"] = qa
_spec.loader.exec_module(qa)


@pytest.mark.parametrize(
    "path",
    [
        "/api/server/restart",
        "/api/self/restart/engine",
        "/api/update/start",
        "/fleet/update/apply",
        "/api/voice/install-local",
        "/drivers/install",
        "/api/setup/agent",
        "/github/device/start",
        "/api/remote-login",
        "/api/feedback/send",
        "/api/peer/join",
        "/api/devices/anywhere/invite",
        "/api/instances/flaky-ci/push-branch",
        "/api/instances/flaky-ci/make-pr",
        "/api/instances/flaky-ci/merge-pr",
        "/api/tickets/merge",
        "/api/mobile/push/test",
    ],
)
def test_requests_that_leave_the_computer_are_stopped(path):
    assert qa.OUTWARD.search(path), path


@pytest.mark.parametrize(
    "path",
    ["/api/settings", "/api/prefs", "/api/instances/flaky-ci/send", "/api/away/here"],
)
def test_local_requests_go_through(path):
    assert not qa.OUTWARD.search(path), path


@pytest.mark.parametrize(
    "name",
    [
        "Close session",
        "Put away folders unused for a week",
        "Put it away",
        "Put back",
        "Sleep idle sessions",
        "Wake",
        "Restart",
        "Start anyway",
        "Sure, just this once",
    ],
)
def test_controls_that_change_the_fleet_are_pressed_last(name):
    assert qa.DESTRUCTIVE.search(name), name


@pytest.mark.parametrize(
    "name", ["New session", "Open Settings", "Display", "Notifications", "Close"]
)
def test_ordinary_controls_are_pressed_in_the_first_pass(name):
    assert not qa.DESTRUCTIVE.search(name), name


@pytest.mark.parametrize(
    "name",
    [
        "Push",
        "Open a PR",
        "Merge and delete sc-41",
        "Sign in",
        "Install",
        "Send feedback",
    ],
)
def test_outward_controls_stop_at_their_confirm_step(name):
    assert qa.OUTWARD_NAME.search(name), name


def test_a_setting_a_press_wrote_is_put_back():
    snap = {
        "ui": {"accent": "", "surface": "swallow"},
        "general": {"serve_mode": "local"},
    }
    body = {
        "ui": {"accent": "oriole", "font": "big"},
        "general": {"serve_mode": "tailscale"},
    }
    assert qa.put_back(body, snap) == {
        "ui": {"accent": "", "font": ""},
        "general": {"serve_mode": "local"},
    }


def test_names_lose_their_clocks_and_session_titles():
    assert (
        qa.norm("billing-export, waiting 3 minutes", ["billing-export"])
        == "‹s›, waiting # minutes"
    )


def test_the_summary_counts_runs_and_lists_the_marked_presses(tmp_path):
    run = {
        "scenario": "v1-fleet",
        "width": 1440,
        "surface": "web",
        "found": 7,
        "presses": [
            {
                "view": "terminals",
                "via": [],
                "role": "button",
                "name": "New session",
                "cls": "btn btn-primary",
                "outcome": "layer",
                "marks": [],
            },
            {
                "view": "terminals",
                "via": ["More"],
                "role": "menuitem",
                "name": "Refresh",
                "cls": "mf-mrow",
                "outcome": "nothing",
                "marks": ["a"],
                "detail": "nothing visible",
            },
            {
                "view": "terminals",
                "via": [],
                "role": "button",
                "name": "Refresh",
                "cls": "btn btn-ghost",
                "outcome": "changed",
                "marks": ["b"],
                "errors": ["HTTP 404 GET /x"],
            },
            {
                "view": "terminals",
                "via": [],
                "role": "button",
                "name": "Close session",
                "cls": "kill",
                "outcome": "skipped",
                "marks": [],
            },
        ],
    }
    p = tmp_path / "run.json"
    p.write_text(json.dumps(run))
    md = qa.summarize([str(p)])
    assert "| v1-fleet 1440 px | 1 | 7 | 4 | 3 | 1 | 1 | 1 | 0 | 0 | 0 |" in md
    assert "More › Refresh | a |" in md
    assert "HTTP 404 GET /x" in md
    # The same name drawn two ways is a candidate for "looks different elsewhere".
    assert "| Refresh | btn btn-ghost, mf-mrow |" in md


class _Page:
    """A page whose helper a press dropped (a reload): evaluate records."""

    def __init__(self, has_helper: bool):
        self.has = has_helper
        self.calls = []

    def evaluate(self, js, *arg):
        self.calls.append(js)
        if js == "!!window.__qa":
            return self.has
        if js == qa.JS_LIB:
            self.has = True
            return None
        assert self.has, "read window.__qa before the helper was back"
        return {"count": 3}

    def wait_for_load_state(self, *_a, **_k):
        return None


def test_a_press_that_reloads_the_page_gets_the_helper_back():
    page = _Page(has_helper=False)
    assert qa._qa(page, "window.__qa.seen()") == {"count": 3}
    assert page.calls.count(qa.JS_LIB) == 1
    # Still there: not put in twice.
    page.calls.clear()
    qa._qa(page, "window.__qa.seen()")
    assert qa.JS_LIB not in page.calls


def test_every_read_of_the_helper_goes_through_qa():
    src = Path(_SCRIPT).read_text()
    assert 'page.evaluate("window.__qa.' not in src
    assert 'page.evaluate("(s) => window.__qa.' not in src
    assert 'page.evaluate_handle("(s) => window.__qa.' not in src


@pytest.mark.parametrize(
    "spec",
    [
        {"role": "button", "name": "More", "haspopup": None},
        {"role": "button", "name": "Session menu", "haspopup": "menu"},
        {"role": "button", "name": "Recently closed", "expanded": "false"},
        {"role": "button", "name": "Prompts…"},
        {"role": "tab", "name": "Diff"},
    ],
)
def test_the_last_pass_alone_presses_what_opens_more_controls(spec):
    assert qa.is_opener(spec)


@pytest.mark.parametrize("name", ["Copy", "Send", "Pin", "Mark as read"])
def test_the_last_pass_alone_leaves_ordinary_presses(name):
    assert not qa.is_opener({"role": "button", "name": name})


def test_a_confirm_step_is_pressed_through_its_verb():
    kids = [
        {"role": "button", "name": "Cancel", "cls": "btn ui-dlg-cancel"},
        {"role": "button", "name": "Delete 3 sessions", "cls": "btn ui-dlg-verb"},
    ]
    assert qa.confirm_verb(kids)["name"] == "Delete 3 sessions"
    # No ui-dlg-verb: the destructive button that is not the way back.
    kids = [
        {"role": "button", "name": "Keep it", "cls": "btn"},
        {"role": "button", "name": "Close session", "cls": "btn"},
    ]
    assert qa.confirm_verb(kids)["name"] == "Close session"
    # A disabled verb or only ways back: nothing to press.
    assert qa.confirm_verb([{"role": "button", "name": "Cancel", "cls": ""}]) is None
    assert (
        qa.confirm_verb(
            [
                {
                    "role": "button",
                    "name": "Delete",
                    "cls": "ui-dlg-verb",
                    "disabled": True,
                }
            ]
        )
        is None
    )


def test_a_press_writes_what_the_page_said():
    src = _SCRIPT.read_text()
    assert (
        "const said = () =>" in src
        and "'.ui-toast, [role=status], [role=alert]'" in src
    )
    assert 'rec["said"] = said[:3]' in src


def test_fake_tickets_answer_only_the_two_reads_in_the_browser():
    listing = qa.fake_answer("GET", "/api/tickets?fresh=1")
    assert listing["sources"] == ["acme"]
    assert {t["bucket"] for t in listing["tickets"]} <= set(listing["buckets"])
    assert len(listing["tickets"]) == 5
    # A list per source, as core/ticket_start.py answers: a bare string broke
    # the page (Incoming's listNames got "Todo").
    assert listing["ingest_states"] == {"acme": ["Todo"]}
    sources = qa.fake_answer("GET", "/api/settings/ticketing/sources")
    assert sources["sources"][0]["id"] == "acme"
    # Writes and everything else go to the server as usual.
    assert qa.fake_answer("POST", "/api/tickets/start") is None
    assert qa.fake_answer("GET", "/api/tickets/claims") is None
    assert qa.fake_answer("GET", "/api/instances") is None


def test_fake_tickets_turn_incoming_on_in_the_real_config():
    """The app hides Incoming unless /api/config's caps say ticketing is
    connected: the stand-in source must say so too, keeping the rest."""
    real = {"caps": {"ticketing": False, "tmux": True}, "version": "1.0"}
    seen = qa.fake_config(real)
    assert seen["caps"] == {"ticketing": True, "tmux": True}
    assert seen["version"] == "1.0"
    assert real["caps"]["ticketing"] is False  # the server's answer untouched
    src = _SCRIPT.read_text()
    assert 'bare == "/api/config"' in src and "r.fetch()" in src


def test_a_resumed_run_keeps_to_max_views():
    """--resume walks into what an earlier run reached; the addresses it
    navigated to count against --max-views like new ones."""
    src = _SCRIPT.read_text()
    resumed = src.split("if kkey in self.resumed:")[1].split("continue")[0]
    assert "self.a.max_views" in resumed
