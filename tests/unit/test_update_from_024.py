"""SPEC §14 (T-125): updating from 0.24 keeps everything a person set and makes
nothing act further than before.

``tests/fixtures/home-0.24/`` is a MindFlock home written by the v0.24.0
tag's own server (see its README): a person's settings, keys, hidden bars,
accounts, notify rules, placement, the hidden limit swap, ideas starting by
themselves, templates and saved routes on a schedule, notes, a rename and
Recently closed. ``expect-0.24.json`` is what 0.24.0's own API answered about
it. Each test points 1.0's stores at a fresh copy and reads it back through
1.0's API, as the page, the phone and the CLI do. docs/qa/1.0-migration.md
has the whole check (the live run, the page, going back to 0.24)."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from backend.config import settings as S
from backend.web import server
from backend.web.addons import notify
from backend.web.core import carry

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "home-0.24"
EXPECT = json.loads((FIX / "expect-0.24.json").read_text())
client = TestClient(server.app)


def _point_stores_at(home: Path, monkeypatch) -> None:
    """Every store this file reads, at ``home`` (a copy of a 0.24 home)."""
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(home / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_IDEAS_FILE", str(home / "ideas.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(home / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(home / "profile_home.json"))
    monkeypatch.setenv("MINDFLOCK_TEMPLATES_FILE", str(home / "session_templates.json"))
    monkeypatch.setenv("MINDFLOCK_REVIEW_NOTES_FILE", str(home / "review_notes.json"))
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(home / "flights"))
    S.invalidate()


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """A fresh copy of the 0.24 home, read by 1.0 as an updated home (the
    carry seed every test starts with: tests/conftest.py ``_carry_store``)."""
    dst = tmp_path / "mindflock"
    shutil.copytree(FIX / "home", dst)
    _point_stores_at(dst, monkeypatch)
    notify._UPDATED_HOME.clear()
    yield dst
    S.invalidate()


def _subset(want, got, where="") -> list:
    """Every value in ``want`` is in ``got`` unchanged (``got`` may hold more:
    1.0's new keys). Returns the differences, as paths."""
    if isinstance(want, dict):
        if not isinstance(got, dict):
            return [where or "/"]
        out = []
        for k, v in want.items():
            out += _subset(v, got.get(k), "%s/%s" % (where, k))
        return out
    return [] if want == got else ["%s: %r -> %r" % (where, want, got)]


# --------------------------------------------------------------------------- #
# §14.3 Settings keys: every 0.24 key reads the same
# --------------------------------------------------------------------------- #
def test_every_saved_setting_reads_the_same(home):
    """settings.json as 0.24 wrote it: 1.0 parses it and keeps every value
    (theme, accent, keys, bars, budgets, accounts, Goes as far as…)."""
    saved = json.loads((home / "settings.json").read_text())
    got = S.load_settings().to_dict()
    assert _subset(saved, got) == []


def test_saving_one_setting_in_1_0_keeps_the_rest(home):
    """A save through 1.0's own Settings writes the file back: nothing a
    0.24 person saved is dropped by it."""
    saved = json.loads((home / "settings.json").read_text())
    r = client.post("/api/settings", json={"general": {"long_command_minutes": 25}})
    assert r.status_code == 200, r.text
    after = json.loads((home / "settings.json").read_text())
    saved["general"]["long_command_minutes"] = 25
    assert _subset(saved, after) == []


def test_prefs_keys_bars_and_theme_are_what_0_24_said(home):
    """Customize (hidden bars, bar order, pane header), the keymap with its
    chord, prompt presets, light theme: GET /api/prefs answers what 0.24's
    did. (`settings_advanced` is kept, and ignored by the page.)"""
    got = client.get("/api/prefs").json()
    assert _subset(EXPECT["prefs"], got) == []
    assert got["keymap"]["chords"] == {"p": "u"}


def test_the_accent_and_bird_theme_stay(home):
    ui = client.get("/api/settings").json()["settings"]["ui"]
    assert ui["accent"] == "flamingo" and ui["surface"] == "heron"


# --------------------------------------------------------------------------- #
# Notify rules: the same effect, nothing new rings
# --------------------------------------------------------------------------- #
def test_every_notify_rule_does_what_it_did_in_0_24(home):
    got = {
        r["id"]: r["enabled"] for r in client.get("/api/notify/config").json()["rules"]
    }
    assert {k: got.get(k) for k in EXPECT["notify_enabled"]} == EXPECT["notify_enabled"]


def test_a_person_who_never_chose_gets_no_new_notification(tmp_path, monkeypatch):
    """The plain 0.24 home (nothing changed): every rule reads as in 0.24 —
    "Work ready to check" stays off (it is on only for a new install)."""
    dst = tmp_path / "mindflock"
    dst.mkdir()
    shutil.copy(FIX / "plain" / "settings.json", dst / "settings.json")
    _point_stores_at(dst, monkeypatch)
    notify._UPDATED_HOME.clear()
    got = {
        r["id"]: r["enabled"] for r in client.get("/api/notify/config").json()["rules"]
    }
    want = EXPECT["plain_notify_enabled"]
    assert want["todo_review_ready"] is False
    assert {k: got.get(k) for k in want} == want


def test_a_new_install_gets_ready_to_check(tmp_path, monkeypatch):
    """The same empty rules on a NEW install: on (SPEC §6.6, OD-21)."""
    dst = tmp_path / "mindflock"
    dst.mkdir()
    _point_stores_at(dst, monkeypatch)
    carry.store_path().write_text('{"seed": "new", "seed_at": 1}\n')
    notify._UPDATED_HOME.clear()
    got = {
        r["id"]: r["enabled"] for r in client.get("/api/notify/config").json()["rules"]
    }
    assert got["todo_review_ready"] is True


# --------------------------------------------------------------------------- #
# "Goes as far as" → routes; Looks good keeps 0.24's reach
# --------------------------------------------------------------------------- #
def test_goes_as_far_as_reads_as_the_four_routes(home):
    """Global, per repo and per source depths read as the built-in routes;
    nothing is rewritten in settings.json (0.24 reads the file the same)."""
    from backend.web.core import lanes

    before = (home / "settings.json").read_text()
    got = lanes.saved_routes(json.loads(before))
    names = {
        "batches": lanes.route_name(got["batches"]),
        "repos": {k: lanes.route_name(v) for k, v in got["repos"].items()},
        "sources": {k: lanes.route_name(v) for k, v in got["sources"].items()},
    }
    assert names == {
        "batches": "Push",
        "repos": {"acme/api": "Open a PR", "acme/web": "Commit"},
        "sources": {"bugs": "Push"},
    }
    assert (home / "settings.json").read_text() == before


def test_looks_good_goes_no_further_than_in_0_24(home):
    """An updated home: no project rule, so Looks good carries a session's
    work only as far as its own route (0.24's reach); the saved per-repo
    depth is offered, never applied."""
    body = client.get("/api/carry", params={"project": "acme/api"}).json()
    assert body["seed"] == "before"
    assert body["project"]["source"] == "before" and body["project"]["far"] is None
    assert body["project"]["saved_before"] == [
        {"what": "pull requests", "far": "pr", "words": "commit, push, open PR"}
    ]


# --------------------------------------------------------------------------- #
# Accounts, placement: nothing switches or moves by itself
# --------------------------------------------------------------------------- #
def test_the_hidden_limit_swap_reads_as_the_same_choice(home):
    """0.24's hidden ``limit_swap: ask`` (it did nothing then) becomes the
    pool's "Ask me": it asks, it never switches by itself."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    assert ph.limit_swap_mode() == EXPECT["limit_swap"] == "ask"
    assert ap._legacy_on_limit() == "ask"


def test_placement_keeps_moving_off_and_no_computer_takes_sessions(home):
    got = client.get("/api/placement/settings").json()
    assert _subset(EXPECT["placement"], got) == []
    assert got["auto_move"] == "off"
    assert not got.get("targets")  # no linked computer is opted in


# --------------------------------------------------------------------------- #
# Ideas, templates, saved routes, notes, Recently closed
# --------------------------------------------------------------------------- #
def test_ideas_keep_starting_by_themselves_and_say_so(home):
    """0.24 started waiting ideas by itself; 1.0 keeps that for an updater
    who had some waiting, and What moved says so (``auto_kept``)."""
    body = client.get("/api/ideas").json()
    assert [(i["text"], i["status"]) for i in body["ideas"]] == [
        tuple(x) for x in EXPECT["ideas"]
    ]
    assert body["settings"]["auto"] is True
    assert (
        body["settings"]["session_limit"] == EXPECT["ideas_settings"]["session_limit"]
    )
    assert body.get("auto_kept") is True


def test_template_schedules_are_unchanged(home):
    got = {
        t["name"]: t.get("schedule")
        for t in client.get("/api/templates").json()["templates"]
    }
    for name, sched in EXPECT["templates"].items():
        assert _subset(sched or {}, got.get(name) or {}) == [], name


def test_saved_routes_keep_their_triggers(home):
    plans = {p["id"]: p for p in client.get("/api/flights/plans").json()["plans"]}
    for pid, want in EXPECT["plans"].items():
        assert plans[pid]["name"] == want["name"]
        assert _subset(want["trigger"], plans[pid].get("trigger")) == [], pid


def test_notes_rename_and_recently_closed_are_kept(home, monkeypatch):
    from backend.web.core import sky_notes

    monkeypatch.setattr(
        sky_notes, "notes_path", lambda: str(home / "flights" / "sky_notes.json")
    )
    r = client.get("/api/sky/notes")
    assert r.status_code == 200, r.text
    assert [n["text"] for n in r.json()["notes"]] == EXPECT["sky_notes"]
    # The session itself is not in this test's engine: read its notes' store.
    from backend.web.core import review_notes

    notes = review_notes.list_notes("docs-refresh")
    assert [[n["file"], n["text"]] for n in notes] == EXPECT["review_notes"]
    rc = json.loads((home / "recently_closed.json").read_text())
    assert [[e["title"], e["branch"]] for e in rc] == EXPECT["recently_closed"]


def test_what_0_24_1_allowed_is_not_a_yes_to_run_code(tmp_path, monkeypatch):
    """0.24.1's ``allow-pr`` answers sit in the same store (kind
    ``pull_request``): read past without an error, and never a yes to a pull
    request's own commands."""
    from backend.web.core import setup_trust

    store = tmp_path / "setup_trust.json"
    monkeypatch.setenv("MINDFLOCK_SETUP_TRUST_FILE", str(store))
    text = "pull requests by maya"
    digest = hashlib.sha256(("mindflock-pull_request\n" + text).encode()).hexdigest()
    entry = {"hash": digest, "text": text, "at": 1.0, "how": "approved", "by": "person"}
    store.write_text(
        json.dumps({"repos": {"origin:acme/api": {"pull_request": [entry]}}})
    )
    repo = tmp_path / "api"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    url = "https://github.com/acme/api.git"
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", url], check=True)
    assert setup_trust.repo_key(str(repo))[0] == "origin:acme/api"
    assert "pull_request" not in setup_trust.KINDS
    for asked in (text, "npm install"):
        waits = setup_trust.gate("setup", asked, str(repo), title="pr-7")
        assert waits and waits["kind"] == "setup"
    assert len(setup_trust.pending_for("pr-7")) == 2


def test_a_hidden_auto_switch_does_not_start_switching(monkeypatch):
    """0.24's hidden option did nothing; after the update it asks."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    for saved, now in (("auto", "ask"), ("ask", "ask"), ("off", "wait"), ("", "")):
        monkeypatch.setattr(ph, "_load_options", lambda v=saved: {"limit_swap": v})
        assert ap._legacy_on_limit() == now
