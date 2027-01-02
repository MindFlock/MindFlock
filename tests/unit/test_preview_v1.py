"""The 1.0 preview scenarios (scripts/mfpreview/scenarios.py, ticket T-010)
and what they lean on: the scenario options the sandbox honours, the 1.0
views, ``--theme own``, the stub's plan screen, the fake-memory reading
(backend/memory_pressure.py) and the loopback address a fake device is
reached at (backend/web/core/remote.py).

Nothing here boots a server: booting is ``scripts/preview.py up --scenario
<name>`` (see docs/development.md "Seeing a UI change")."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from tests import short_tmp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from mfpreview import sandbox, scenarios, shots, stub_agent  # noqa: E402
from mfpreview.sandbox import PreviewError  # noqa: E402

needs_tmux = pytest.mark.skipif(
    shutil.which("tmux", path=os.pathsep.join(sandbox.SYSTEM_PATH)) is None,
    reason="a Sandbox needs tmux",
)

V1 = (
    "v1-fleet",
    "v1-after-lunch",
    "needs-you-7",
    "plan-card",
    "routes-running",
    "first-run-install",
    "first-run-no-agent",
    "first-run-signed-out",
    "accounts-pool",
    "memory-tight",
    "updater-0.24",
)


# --------------------------------------------------------------------------- #
# the scenario tables
# --------------------------------------------------------------------------- #
def test_every_1_0_scenario_is_registered_and_self_consistent():
    for name in V1:
        sc = scenarios.get(name)
        assert sc["summary"]
        for title in sc["sessions"]:
            spec = scenarios.SESSIONS[title]
            assert spec["repo"] in scenarios.REPOS
            if spec.get("parent"):
                assert spec["parent"] in sc["sessions"], (name, title)
        for key in sc["routes"]:
            sess = scenarios.ROUTES[key]["session"]
            assert sess is None or sess in sc["sessions"], (name, key)
        for title in sc.get("reports") or ():
            assert title in sc["sessions"] and title in scenarios.REPORTS
        assert sc.get("agent", "signed-in") in sandbox.AGENT_STATES
        for fn in sc.get("after") or ():
            assert callable(fn)


def test_after_lunch_is_v1_fleet_with_the_last_input_three_hours_back(tmp_path):
    # The second desktop walk: a person back from lunch sees While you were
    # away on the first page, with everything in the fleet counted in it.
    import time
    from types import SimpleNamespace

    lunch, fleet = scenarios.get("v1-after-lunch"), scenarios.get("v1-fleet")
    assert lunch["sessions"] == fleet["sessions"]
    assert lunch["routes"] == fleet["routes"] and lunch["after"] == fleet["after"]
    scenarios.prepare_after_lunch(SimpleNamespace(mf_home=tmp_path))
    kept = json.loads((tmp_path / "away.json").read_text())
    assert abs(time.time() - scenarios.LUNCH_S - kept["last_input"]) < 60
    assert kept["absence"] is None and kept["landed"] == []


def test_v1_fleet_has_one_session_per_state_and_the_extras():
    sc = scenarios.get("v1-fleet")
    titles = list(scenarios.V1_FLEET_STATES)
    # 13 sessions, one per row of SPEC §5.3 (the queued one starts from the
    # launch queue, so it is made by a step, not with the others).
    assert len(titles) == len(set(titles)) == 13
    assert set(sc["sessions"]) | {"nightly-deps"} == set(titles)
    assert "nightly-deps" in scenarios.V1_QUEUED
    screens = {t: scenarios.SESSIONS[t]["role"]["screen"] for t in sc["sessions"]}
    assert screens["billing-export"] == "ask"
    assert screens["worker-schema"] == "choose"
    assert screens["db-migration"] == "crash"
    assert "limit reached" in " ".join(
        scenarios.SESSIONS["usage-report"]["role"]["lines"]
    )
    # A lead with workers; four on routes (a running, a paused, a waiting and
    # a failed one); a report to review.
    workers = [
        t
        for t in sc["sessions"]
        if scenarios.SESSIONS[t].get("parent") == "orchestrator"
    ]
    assert sorted(workers) == ["worker-api", "worker-schema"]
    assert {scenarios.ROUTES[r]["session"] for r in sc["routes"]} == {
        "orchestrator",
        "search-index",
        "docs-refresh",
        "flaky-ci",
    }
    assert sc["reports"] == ["release-notes"]
    steps = {getattr(f, "__name__", "") for f in sc["after"]}
    assert {
        "switch_orchestrator",
        "asleep_api-docs",
        "land_theme-toggle",
        "other_computers",
        "queue_nightly-deps",
    } <= steps
    assert sc["gh_prs"] is True


def test_needs_you_7_has_one_card_of_each_kind():
    sc = scenarios.get("needs-you-7")
    assert len(sc["sessions"]) == 7
    assert scenarios.SESSIONS["rate-limit-plan"]["role"]["screen"] == "plan"
    assert {scenarios.ROUTES[r]["want"][-1] for r in sc["routes"]} == {
        "halted",
        "waiting_you",
    }
    assert [f.__name__ for f in sc["after"]] == ["scheduled_failure_weekly-digest"]


def test_routes_running_has_a_two_and_a_five_stop_route_and_a_failed_stop():
    sc = scenarios.get("routes-running")
    sizes = sorted(len(scenarios.ROUTES[r]["steps"]) for r in sc["routes"])
    assert sizes == [2, 2, 2, 2, 5]
    assert "failed" in sc["routes"]


def test_routes_running_fills_each_group_of_the_running_list():
    # Seven sessions: Working (2-stop, 5-stop, the Push lane), Needs you (a
    # failed stop, a pause before Push, an Open a PR lane that asks),
    # Finished today (a finished route).
    sc = scenarios.get("routes-running")
    assert len(sc["sessions"]) == 7
    want = {scenarios.ROUTES[r]["want"][-1] for r in sc["routes"]}
    assert want == {"running", "halted", "done"}
    assert [f.__name__ for f in sc["after"]] == [
        "lane_billing-export_pr",
        "lane_orchestrator_push",
        # acme-api's page: base branch develop and Default route Ship it (T-068).
        "project_overrides_acme-api",
    ]
    routed = {scenarios.ROUTES[r]["session"] for r in sc["routes"]}
    laned = {"billing-export", "orchestrator"}
    assert routed | laned == set(sc["sessions"]) and not routed & laned


def test_first_runs_are_not_onboarded_and_differ_in_the_agent():
    agents = {
        n: (scenarios.get(n)["onboarded"], scenarios.get(n)["agent"])
        for n in ("first-run-install", "first-run-no-agent", "first-run-signed-out")
    }
    assert agents == {
        "first-run-install": (False, "missing"),
        "first-run-no-agent": (False, "missing"),
        "first-run-signed-out": (False, "signed-out"),
    }
    assert scenarios.get("first-run-install")["after"] == [scenarios.install_running]


# --------------------------------------------------------------------------- #
# the views and themes
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "view, hash_, mf_view",
    [
        ("needs-you", "#needs-you", "decisions"),
        ("routes", "#routes", None),
        ("routes/running", "#routes/running", None),
        ("routes-canvas", "#routes/canvas", "sky"),
        ("routes-canvas/api-auth", "#routes/canvas/api-auth", "sky"),
        ("routes/canvas/api-auth", "#routes/canvas/api-auth", "sky"),
        ("new", "#new", None),
        ("settings/new-work", "#settings/new-work", None),
        ("settings/accounts", "#settings/accounts", None),
        ("settings/connections", "#settings/connections", None),
        ("firstrun/agent", "#first-run/agent", None),
        ("firstrun/project", "#first-run/project", None),
        ("firstrun/task", "#first-run/task", None),
        ("phone", "", None),
    ],
)
def test_1_0_views_resolve(view, hash_, mf_view):
    got = shots.resolve_view(view)
    assert got["hash"] == hash_
    assert got["local"].get("mf_view") == mf_view
    assert got.get("first_run", False) == view.startswith("firstrun")


def test_unknown_first_run_steps_and_sections_are_refused():
    with pytest.raises(PreviewError, match="first-run step"):
        shots.resolve_view("firstrun/theme")
    with pytest.raises(PreviewError, match="settings section"):
        shots.resolve_view("settings/nope")


def test_theme_own_leaves_the_scenarios_look_alone():
    assert shots.expand("own", "") == [("own", "")]
    with pytest.raises(PreviewError):
        shots.expand("own,dark", "")
    with pytest.raises(PreviewError):
        shots.expand("own", "heron")


# --------------------------------------------------------------------------- #
# the sandbox's scenario options
# --------------------------------------------------------------------------- #
@pytest.fixture
def outside_home():
    d = short_tmp.mkdtemp("mfpv-test-")
    try:
        yield Path(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


@pytest.fixture
def lay(outside_home):
    made = []

    def lay_out(scenario: str):
        sb = sandbox.Sandbox(
            scenario=scenario,
            scratch_parent=str(outside_home),
            run_dir=outside_home / "run",
            onboarded=scenarios.get(scenario).get("onboarded", True),
        )
        sb.port = sandbox.pick_port()
        sb.lay_out()
        env = sb.build_env()
        made.append(sb)
        return sb, env

    yield lay_out
    for sb in made:
        shutil.rmtree(sb.scratch, ignore_errors=True)


@needs_tmux
def test_a_fresh_home_starts_like_a_new_install(lay):
    """No theme, surface or accent is written: the app's own default, dark
    Swallow with the brand violet, is what a new scenario home opens in."""
    sb, env = lay("v1-fleet")
    st = json.loads(sb.settings_path.read_text())
    assert not st.get("prefs", {}).get("theme")
    assert not st.get("ui", {}).get("surface")
    assert not st.get("ui", {}).get("accent")
    sandbox.assert_isolated(env, sb.scratch, sb.port)


@needs_tmux
def test_no_agent_seals_the_machines_own_agents_off(lay):
    sb, env = lay("first-run-no-agent")
    assert not (sb.bin_dir / "claude").exists()
    assert not (sb.home / ".claude.json").exists()
    dirs = env["PATH"].split(os.pathsep)
    assert dirs[0] == str(sb.bin_dir)
    assert tuple(dirs[1:]) == sandbox.SEALED_PATH
    assert "/opt/homebrew/bin" not in dirs and "/usr/local/bin" not in dirs
    assert shutil.which("git", path=env["PATH"])  # git is still there
    sandbox.assert_isolated(env, sb.scratch, sb.port)
    st = json.loads(sb.settings_path.read_text())
    assert st["general"]["onboarded"] is False


@needs_tmux
def test_signed_out_keeps_the_stub_without_a_login(lay):
    sb, env = lay("first-run-signed-out")
    assert (sb.bin_dir / "claude").exists()
    assert not (sb.home / ".claude.json").exists()
    # The Keychain is never asked (it would find the real login).
    out = subprocess.run(
        ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert out.returncode != 0 and "preview sandbox" in out.stderr


@needs_tmux
def test_scenario_env_is_checked(lay, monkeypatch):
    sb, env = lay("memory-tight")
    assert env["MINDFLOCK_MEMORY_GUARD"] == "1"
    assert env["MINDFLOCK_MEMORY_PROC_ROOT"] == str(sb.scratch / "fakeproc")
    assert (sb.scratch / "fakeproc" / "meminfo").exists()
    links = json.loads((sb.mf_home / "remote_devices.json").read_text())
    assert set(links) == set(scenarios.DEVICES)
    for bad, words in (
        ({"PATH": "/x"}, "may not set PATH"),
        ({"HOME": "/x"}, "may not set HOME"),
        ({"MINDFLOCK_MEMORY_PROC_ROOT": "/etc"}, "leaves the scratch dir"),
    ):
        monkeypatch.setitem(sb.spec, "env", bad)
        with pytest.raises(PreviewError, match=words):
            sb.build_env()


@needs_tmux
def test_a_scenario_with_prs_gets_a_gh_that_answers_them(lay):
    sb, env = lay("v1-fleet")
    gh = str(sb.bin_dir / "gh")
    (sb.scratch / "gh-prs.json").write_text(
        json.dumps({"feat/x": [{"state": "MERGED", "headRefOid": "abc"}]})
    )

    def run(*args):
        return subprocess.run([gh, *args], env=env, capture_output=True, text=True)

    assert run("auth", "status").returncode == 0
    got = run("pr", "list", "--head", "feat/x", "--state", "all", "--json", "state")
    assert json.loads(got.stdout) == [{"state": "MERGED", "headRefOid": "abc"}]
    assert json.loads(run("pr", "list", "--head", "other").stdout) == []
    assert run("pr", "create").returncode == 1
    # Accounts were written before boot: three, Personal out.
    st = json.loads(sb.settings_path.read_text())
    assert [p["id"] for p in st["auth_profiles"]["profiles"]] == [
        "personal",
        "work",
        "spare",
    ]
    reading = json.loads(
        (sb.marker_dir / "preview-account-personal.limits.json").read_text()
    )
    assert reading["profile"] == "personal"
    assert reading["rate_limits"]["five_hour"]["used_percentage"] == 100
    assert (
        "accessToken"
        not in (sb.mf_home / "accounts/work/.credentials.json").read_text()
    )


@needs_tmux
def test_the_0_24_home_keeps_its_owners_keys_and_the_isolations(lay):
    sb, env = lay("updater-0.24")
    st = json.loads(sb.settings_path.read_text())
    assert st["prefs"]["theme"] == "light"
    assert st["ui"]["surface"] == "heron" and st["ui"]["accent"] == "oriole"
    assert st["prefs"]["hidden_bars"] == []
    assert st["repository"]["fasttrack_depth"] == "push"
    assert st["prefs"]["whats_new_seen"] == "0.24.0"
    # Their own keys, in 0.24's saved shape (lib/keymap `mf_keymap`): New
    # among them, so the 1.0 app shows a custom New key still works.
    assert st["prefs"]["keymap"]["keys"]["new"] == [
        {"key": "n", "alt": True, "shift": True}
    ]
    assert st["prefs"]["keymap"]["chords"] == {}
    # The isolation's own keys still hold.
    assert st["updates"]["mode"] == "off"
    assert st["general"]["ingestion_autostart"] is False
    assert st["ui"]["cursor_autoadopt"] is False


def test_the_updater_scenario_keeps_its_0x_seen_version_for_what_moved():
    """Every other scenario's shots mark What's new seen at 1.0.0 or above,
    so the 1.0 UI never reads them as an update from 0.x and no What moved
    covers the view; updater-0.24 keeps its own 0.24.0 (SPEC §14.4)."""
    assert shots.seen_floor("0.24.0") == "1.0.0"
    assert shots.seen_floor("1.2.3") == "1.2.3"
    assert shots.seen_floor("") == "1.0.0"
    assert scenarios.SCENARIOS["updater-0.24"].get("updating") is True
    assert not any(
        sc.get("updating")
        for name, sc in scenarios.SCENARIOS.items()
        if name != "updater-0.24"
    )


def test_an_unknown_agent_state_is_refused(monkeypatch, outside_home):
    if shutil.which("tmux", path=os.pathsep.join(sandbox.SYSTEM_PATH)) is None:
        pytest.skip("a Sandbox needs tmux")
    monkeypatch.setitem(
        scenarios.SCENARIOS, "bad", {"sessions": [], "routes": [], "agent": "x"}
    )
    with pytest.raises(PreviewError, match="agent"):
        sandbox.Sandbox(scenario="bad", scratch_parent=str(outside_home))


# --------------------------------------------------------------------------- #
# the fake devices
# --------------------------------------------------------------------------- #
def test_a_moved_session_is_served_from_the_other_computer():
    rows = [
        {"title": "orchestrator", "status": "running", "parent": "", "path": "/x/o"}
    ]
    got = scenarios.device_rows(
        rows,
        "mac-mini",
        [
            (
                "docs-search",
                "orchestrator",
                "Make the docs searchable",
                scenarios._moved("docs-search"),
            )
        ],
    )
    assert len(got) == 1
    r = got[0]
    assert r["title"] == "docs-search" and r["path"].startswith(
        "/Users/preview/mac-mini/"
    )
    assert r["lineage_id"] == "lin-docs-search" and r["moved"]["reason"] == "memory"
    assert rows[0]["title"] == "orchestrator"  # the template is copied, not changed
    doc = scenarios.tailnet_doc("laptop", {"mac-mini": "http://127.0.0.1:5555"})
    (peer,) = doc["Peer"].values()
    assert peer["MindFlockPreviewURL"] == "http://127.0.0.1:5555"
    caps = scenarios.capabilities("work-pc", scenarios.DEVICES["work-pc"], 1)
    assert caps["headroom"]["memory"]["level"] == "low" and caps["power"]["on_battery"]


def test_a_fake_device_answers_hello_rows_and_capabilities():
    import urllib.request

    srv = scenarios.serve_device({"device": "mac-mini"}, [{"title": "a"}], {"v": 1})
    try:
        base = "http://127.0.0.1:%d" % srv.server_address[1]
        for path, want in (
            ("/api/remote/hello", {"device": "mac-mini"}),
            ("/api/instances", [{"title": "a"}]),
            ("/api/placement/capabilities", {"v": 1}),
            # What runs by itself there (judge 8 daily, finding 4: without
            # it Running by itself said "didn't answer" about a computer
            # every other page showed as connected).
            ("/api/unattended/running?mine=1", {"device": "mac-mini", "rows": []}),
        ):
            with urllib.request.urlopen(base + path, timeout=5) as r:
                assert json.load(r) == want
    finally:
        srv.shutdown()
        srv.server_close()


def test_remote_takes_a_loopback_preview_url_and_nothing_else():
    from backend.web.core import remote

    node = {
        "DNSName": "mac-mini.x.ts.net.",
        "HostName": "mac-mini",
        "TailscaleIPs": ["100.64.0.2"],
    }
    assert "base_url" not in remote._node_entry(node)
    ok = remote._node_entry(dict(node, MindFlockPreviewURL="http://127.0.0.1:5555"))
    assert ok["base_url"] == "http://127.0.0.1:5555"
    assert remote._candidate_bases(ok) == ["http://127.0.0.1:5555"]
    for bad in ("http://10.0.0.5:8765", "https://127.0.0.1:1", "http://127.0.0.1:1/x"):
        assert "base_url" not in remote._node_entry(dict(node, MindFlockPreviewURL=bad))


# --------------------------------------------------------------------------- #
# the fake memory reading
# --------------------------------------------------------------------------- #
def test_a_fake_proc_reads_tight_on_any_os(tmp_path, monkeypatch):
    from backend import memory_pressure as mp

    root = tmp_path / "proc"
    (root / "pressure").mkdir(parents=True)
    (root / "meminfo").write_text(
        "".join("%s: %d kB\n" % kv for kv in scenarios.FAKE_MEMINFO_KB.items())
    )
    (root / "pressure" / "memory").write_text(scenarios.FAKE_PSI)
    (root / "vmstat").write_text("pswpin 1000\noom_kill 0\n")
    monkeypatch.setenv("MINDFLOCK_MEMORY_GUARD", "1")
    monkeypatch.setenv("MINDFLOCK_MEMORY_PROC_ROOT", str(root))
    monkeypatch.setattr(mp, "_platform", lambda: "darwin")  # the fake wins on macOS
    now = [1000.0]
    monkeypatch.setattr(mp, "_clock", lambda: now[0])
    mp._reset_for_tests()
    try:
        first = mp.snapshot(fresh=True)
        assert first["total"] == scenarios.FAKE_MEMINFO_KB["MemTotal"] * 1024
        assert first["psi"]["some_avg60"] == 24.0
        assert first["level"] == "ok" and first["pending"] == "low"
        now[0] += mp.SUSTAIN_SECONDS + 1
        snap = mp.snapshot(fresh=True)
        assert snap["level"] == "low", snap
    finally:
        mp._reset_for_tests()


def test_without_the_fake_the_machine_is_read(monkeypatch):
    from backend import memory_pressure as mp

    monkeypatch.delenv("MINDFLOCK_MEMORY_PROC_ROOT", raising=False)
    assert mp._proc_root() == ""


# --------------------------------------------------------------------------- #
# the stub's plan screen
# --------------------------------------------------------------------------- #
def test_the_stub_draws_a_plan_waiting_for_approval():
    src = stub_agent.render(sys.executable, "/r.json", "/m", "/bin/false", "/dev/null")
    compile(src.split("\n", 1)[1], "stub", "exec")
    assert "Would you like to proceed?" in src and "No, keep planning" in src
    # Claude Code 2.1.358's four choices, the plan in a box.
    for choice in (
        "1. Yes, clear context and auto-accept edits (shift+tab)",
        "2. Yes, auto-accept edits",
        "3. Yes, manually approve edits",
        "4. No, keep planning",
    ):
        assert choice in src
    assert "for ln in plan.split(" in src
    assert '"plan": "clarify"' in src


def test_plan_card_shows_a_short_plan_and_one_of_120_lines():
    sc = scenarios.get("plan-card")
    assert sc["sessions"] == ["rate-limit-plan", "billing-rewrite-plan"]
    short = scenarios.SESSIONS["rate-limit-plan"]["role"]["plan"]
    assert short.startswith("# Per-key rate limiter\n") and "```python" in short
    long = scenarios.SESSIONS["billing-rewrite-plan"]["role"]
    assert long["screen"] == "plan" and len(long["plan"].splitlines()) == 120


def test_v1_fleet_is_paired_only_with_the_computer_it_stands_up(tmp_path):
    """A token for work-pc too made Running by itself say "work-pc:
    offline" about a computer no other page shows (judge 8 daily, finding
    4): v1-fleet pairs mac-mini, the one computer it serves."""

    class SB:
        mf_home = tmp_path

    scenarios.prepare_mac_mini_link(SB())
    assert set(json.loads((tmp_path / "remote_devices.json").read_text())) == {
        "mac-mini"
    }
    assert (
        "prepare_mac_mini_link" in scenarios.SCENARIOS["v1-fleet"]["prepare"].__name__
    )


def test_stub_paints_a_recorded_screen_as_the_dialog(tmp_path):
    """Screen ``file`` paints a recording from tests/unit/data/dialogs (the
    answer block's early pictures: an edit, a two-step question, a folder to
    trust), only the dialog from its rule down, so a short pane keeps the
    question; the session reads as asking."""
    import os
    import pty
    import select
    import time

    rec = ROOT / "tests/unit/data/dialogs/claude2_ask_multi_two_w80.screen.txt"
    tmux = tmp_path / "tmux"
    tmux.write_text("#!/bin/sh\necho mindflock_w1\n")
    tmux.chmod(0o755)
    (tmp_path / "roles.json").write_text(
        json.dumps({"w1": {"screen": "file", "file": str(rec)}})
    )
    path = tmp_path / "claude"
    path.write_text(
        stub_agent.render(
            sys.executable,
            str(tmp_path / "roles.json"),
            str(tmp_path / "markers"),
            str(tmux),
            "/dev/null",
        )
    )
    path.chmod(0o755)
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TMUX_PANE"] = "%1"
        os.execv(str(path), [str(path)])
    out = b""
    try:
        end = time.time() + 2.5
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                try:
                    out += os.read(fd, 65536)
                except OSError:
                    break
        frame = out.decode("utf-8", "replace").split("\x1b[2J")[-1]
        assert "Which toppings do you want?" in frame
        assert "Toppings" in frame and "[✔] Cheese" in frame
        assert "#!" not in frame and "real capture" not in frame
        marker = (tmp_path / "markers").glob("*")
        assert any("clarify" in m.read_text() for m in marker)
    finally:
        # Close the terminal before the wait: on macOS a killed child with
        # output still unread in its terminal cannot finish exiting while
        # the other end stays open, and waitpid then waits forever (a whole
        # suite run hung here).
        os.kill(pid, 9)
        os.close(fd)
        os.waitpid(pid, 0)


def test_stub_works_on_the_prompt_it_is_launched_with(tmp_path):
    """A walk through the preview once saw its first prompt vanish: the stub
    ignored ``claude "<prompt>"`` and sat idle. Launched with a prompt and no
    screen of its own, it shows the prompt, works on it, then settles idle
    with the stub's "nothing was really changed"."""
    import os
    import pty
    import select
    import time

    tmux = tmp_path / "tmux"
    tmux.write_text("#!/bin/sh\necho mindflock_w1\n")
    tmux.chmod(0o755)
    (tmp_path / "roles.json").write_text(json.dumps({"w1": {}}))
    path = tmp_path / "claude"
    path.write_text(
        stub_agent.render(
            sys.executable,
            str(tmp_path / "roles.json"),
            str(tmp_path / "markers"),
            str(tmux),
            "/dev/null",
        )
    )
    path.chmod(0o755)
    argv = [str(path), "--dangerously-skip-permissions", "--session-id", "abc"]
    argv.append("Add a dark mode toggle")
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TMUX_PANE"] = "%1"
        os.execv(str(path), argv)

    def frame(secs):
        out = b""
        end = time.time() + secs
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                try:
                    out += os.read(fd, 65536)
                except OSError:
                    break
        return out.decode("utf-8", "replace").split("\x1b[2J")[-1]

    def marker():
        return [
            json.loads(m.read_text())["state"]
            for m in (tmp_path / "markers").glob("*.json")
        ]

    try:
        first = frame(1.5)
        assert "> Add a dark mode toggle" in first and "abc" not in first
        assert "esc to interrupt" in first and marker() == ["working"]
        end = time.time() + 20
        last = first
        while "nothing was really changed" not in last and time.time() < end:
            last = frame(1.0)
        assert "nothing was really changed" in last and "esc to interrupt" not in last
        assert "> Add a dark mode toggle" in last and marker() == ["idle"]
    finally:
        os.kill(pid, 9)
        os.close(fd)
        os.waitpid(pid, 0)


def test_stub_asks_a_question_in_steps_and_goes_on_one_step_per_answer(tmp_path):
    """Screen ``steps``: Claude Code 2.1.358's ask with two questions (the
    recordings claude358_ask_tabs / _review): step 1, a key, step 2 with the
    first ticked, a key, the review (Submit answers), a key, working. The
    browser test of a question in steps answers it from the card."""
    import os
    import pty
    import select
    import time

    tmux = tmp_path / "tmux"
    tmux.write_text("#!/bin/sh\necho mindflock_w1\n")
    tmux.chmod(0o755)
    (tmp_path / "roles.json").write_text(json.dumps({"w1": {"screen": "steps"}}))
    path = tmp_path / "claude"
    path.write_text(
        stub_agent.render(
            sys.executable,
            str(tmp_path / "roles.json"),
            str(tmp_path / "markers"),
            str(tmux),
            "/dev/null",
        )
    )
    path.chmod(0o755)
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["TMUX_PANE"] = "%1"
        os.execv(str(path), [str(path)])

    def frame(secs=1.5):
        out = b""
        end = time.time() + secs
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.1)
            if r:
                try:
                    out += os.read(fd, 65536)
                except OSError:
                    break
        return out.decode("utf-8", "replace").split("\x1b[2J")[-1]

    try:
        one = frame()
        assert "Ask  Color   Size   Submit" in one
        assert "Which colour should the button be?" in one and "1. Blue" in one
        os.write(fd, b"1")
        two = frame()
        assert "Ask  Color ✔   Size   Submit" in two
        assert "How big should it be?" in two and "1. Large" in two
        os.write(fd, b"\r")
        review = frame()
        assert "Color:  Blue" in review and "Size:  Large" in review
        assert "1. Submit answers" in review and "2. Cancel" in review
        os.write(fd, b"1")
        assert "esc to interrupt" in frame()
    finally:
        # Close the terminal before the wait: on macOS a killed child with
        # output still unread in its terminal cannot finish exiting while
        # the other end stays open, and waitpid then waits forever (a whole
        # suite run hung here).
        os.kill(pid, 9)
        os.close(fd)
        os.waitpid(pid, 0)
