"""The phone turned sideways, one needs-you count, one words table, and the
light theme (backend/web/static/mobile-flock.js layout/columns/words, and
their wiring in mobile.js / mobile.css / mobile.html).

The moment: open MindFlock on the phone, turn it sideways, and in one look see
each device's sessions, each with a plain sentence of what it is doing, and
the ones that need you lit. The rules pinned here:

* the layout is chosen by width and orientation, never by height alone;
* a column per device, this device first; what needs you sits at the top of
  its OWN device's column; a worker that needs you is never folded away;
* every needs-you number on Home is one count: Offline is not in it;
* the chip and button words are the shared table, with no ellipsis on a
  button that does its thing in one tap.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
FLOCK = STATIC / "mobile-flock.js"
JS = STATIC / "mobile.js"
CSS = STATIC / "mobile.css"
HTML = STATIC / "mobile.html"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def run(expr: str):
    code = f"const F = require({json.dumps(str(FLOCK))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def row(title, needs="", state="idle", parent="", device="", label=""):
    return {
        "title": title,
        "needs": needs,
        "state": state,
        "parent": parent,
        "device": device,
        "deviceLabel": label,
    }


# The fleet scenario's shape: a lead with three workers (one asking) and four
# more needing you here, an offline one, quiet ones; the Mac mini with one
# asking, a lead with two workers, two quiet.
def fleet():
    mac = ("mac", "ethans-mac-mini")
    return [
        row("billing-export", "asking", "needs_you"),
        row("worker-charts", "asking", "needs_you", parent="orchestrator"),
        row("android-release", "asking", "needs_you", device=mac[0], label=mac[1]),
        row("docs-refresh", "wait_for_me", "needs_you"),
        row("search-index", "wait_for_me", "needs_you"),
        row("flaky-ci", "halted", "needs_you"),
        row("orchestrator", state="working"),
        row("w-ui", state="working", parent="orchestrator"),
        row("w-api", state="idle", parent="orchestrator"),
        row("api-auth", state="working"),
        row("db-migration", state="offline"),
        row("release-notes"),
        row("ios-push", state="working", device=mac[0], label=mac[1]),
        row("ios-w1", state="working", parent="ios-push", device=mac[0], label=mac[1]),
        row("ios-w2", state="idle", parent="ios-push", device=mac[0], label=mac[1]),
        row("nightly-backup", device=mac[0], label=mac[1]),
    ]


# --- layout: width and orientation, never height alone ----------------------


@needs_node
def test_landscape_phones_get_columns_whatever_their_height():
    got = run(
        "[[844,390],[932,430],[844,600],[1440,900],[390,844],[430,932],[500,300],[820,1180]]"
        ".map(function (s) { return F.layout(s[0], s[1]); })"
    )
    assert got == [
        "columns",
        "columns",
        "columns",
        "columns",
        "list",
        "list",
        "list",
        "list",
    ]
    # Garbage in: the list (the layout that works everywhere).
    assert run("[F.layout(), F.layout('x', null), F.layout(0, 0)]") == ["list"] * 3


# --- columns: a column per device, needs-you on top of its own --------------


@needs_node
def test_a_column_per_device_with_what_needs_you_on_top_of_its_own():
    c = run(f"F.columns({json.dumps(fleet())})")
    assert [col["label"] for col in c["cols"]] == ["This computer", "ethans-mac-mini"]
    here, mac = c["cols"]
    tops = [e["row"]["title"] for e in here["entries"]]
    # This device's five that need you first, in the order they came…
    assert tops[:5] == [
        "billing-export",
        "worker-charts",
        "docs-refresh",
        "search-index",
        "flaky-ci",
    ]
    # …and the Mac's one at the top of the Mac's column, nowhere else.
    assert [e["row"]["title"] for e in mac["entries"]][0] == "android-release"
    assert "android-release" not in tops
    # Offline is a row of its device, not a needs-you one.
    assert "db-migration" in tops[5:]


@needs_node
def test_planted_a_worker_that_asks_is_a_row_of_its_own_and_marks_its_parent():
    c = run(f"F.columns({json.dumps(fleet())})")
    here = c["cols"][0]
    by = {e["row"]["title"]: e for e in here["entries"]}
    assert "worker-charts" in by and by["worker-charts"]["row"]["needs"] == "asking"
    lead = by["orchestrator"]
    assert [k["title"] for k in lead["kids"]] == ["worker-charts", "w-ui", "w-api"]
    assert lead["kidsNeed"] == 1 and lead["open"] is False
    assert run(f"F.kidsWords({json.dumps(lead)})") == "3 workers · 1 needs you"
    # The rule over every fold: nothing that needs you is missing.
    assert (
        run(f"F.hidden({json.dumps(fleet())}, F.columns({json.dumps(fleet())}))") == []
    )


@needs_node
def test_control_hidden_finds_a_needs_you_row_a_column_lost():
    # The check is real: drop a lit row from a column and hidden() names it.
    rows = json.dumps(fleet())
    got = run(
        f"(function () {{ var c = F.columns({rows});"
        " c.cols[0].entries = c.cols[0].entries.filter(function (e) { return e.row.title !== 'flaky-ci'; });"
        f" return F.hidden({rows}, c); }})()"
    )
    assert got == ["flaky-ci"]


@needs_node
def test_one_device_is_one_column():
    rows = [r for r in fleet() if not r["device"]]
    c = run(f"F.columns({json.dumps(rows)})")
    assert len(c["cols"]) == 1 and c["cols"][0]["label"] == "This computer"
    assert c["count"] == 5


# --- one needs-you count ----------------------------------------------------


@needs_node
def test_every_needs_you_number_on_home_is_one_count():
    rows = json.dumps(fleet())
    got = run(
        f"(function () {{ var rows = {rows}; var h = F.home(rows), f = F.fold(rows), c = F.columns(rows);"
        " return { header: h.count, needsList: f.needs.length, fold: f.count, columns: c.count,"
        " devices: f.sections.reduce(function (a, s) { return a + s.needs; }, 0),"
        " cols: c.cols.reduce(function (a, s) { return a + s.needs; }, 0) }; })()"
    )
    assert set(got.values()) == {6}, got


@needs_node
def test_offline_is_not_needs_you_through_the_real_classifier():
    """The phone's own classifier (mobile.js sessionState + needsYouKind, as
    flockRows calls them) over raw rows: Offline is red and restartable, and
    counted nowhere."""
    js = JS.read_text()
    src = js[js.index("  var SESSION_STATES = {") : js.index("  function poll() {")]
    insts = [
        {
            "title": "ask",
            "status": "running",
            "activity": "idle",
            "asking": {"kind": "dialog", "text": "Run?", "ts": 1},
        },
        {"title": "down", "status": "running", "activity": "offline"},
        {
            "title": "held",
            "status": "running",
            "activity": "offline",
            "held_offline": True,
        },
        {"title": "work", "status": "running", "activity": "working"},
    ]
    script = (
        "var localStorage = { getItem: function () { return null; }, setItem: function () {} };\n"
        + src
        + "\nvar FL = require("
        + json.dumps(str(FLOCK))
        + ");\nvar insts = "
        + json.dumps(insts)
        + ";\nvar rows = insts.map(function (i) { var ss = sessionState(i);"
        " return { title: i.title, needs: needsYouKind(i), state: ss.state, tone: ss.tone,"
        " w: FL.words({ needs: needsYouKind(i), reason: ss.reason || '', offline: ss.state === 'offline',"
        " dialog: !!(i.asking && i.asking.kind === 'dialog') }) }; });\n"
        "console.log(JSON.stringify({ rows: rows, count: FL.home(rows).count }));\n"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    by = {r["title"]: r for r in out["rows"]}
    assert out["count"] == 1
    for t in ("down", "held"):
        assert by[t]["needs"] == "" and by[t]["tone"] == "broken"
        assert by[t]["w"] == {
            "chip": "Agent closed",
            "tone": "failed",
            "act": "restart",
            "verb": "Restart",
        }
    assert by["ask"]["w"]["chip"] == "Asks you" and by["ask"]["w"]["verb"] == "Answer"


@needs_node
def test_the_to_do_mark_never_says_needs_you():
    for you, todo, want in (
        (1, 1, "(1 waiting on you)"),
        (2, 5, "(2 waiting on you)"),
    ):
        mark = run(f"F.digest({{you: {you}, todo: {todo}}}).mark")
        assert mark == want and "need" not in mark


# --- the words table --------------------------------------------------------


@needs_node
def test_the_words_table():
    cases = {
        "permission": (
            {"needs": "asking", "dialog": True},
            ["Asks you", "attention", "Answer"],
        ),
        "question": ({"needs": "asking"}, ["Asks you", "attention", "Answer"]),
        "your step": (
            {"needs": "wait_for_me", "reason": "flight_you"},
            ["Asks you", "attention", "Done"],
        ),
        "verify stop": (
            {"needs": "wait_for_me", "verifyStop": True},
            ["Asks you", "attention", "Open"],
        ),
        "paused": (
            {"needs": "wait_for_me", "reason": "flight_paused"},
            ["Paused", "attention", "Carry on"],
        ),
        "halted": (
            {"needs": "halted", "reason": "flight_halted"},
            ["Failed", "failed", "Run it again"],
        ),
        "offline": ({"offline": True}, ["Agent closed", "failed", "Restart"]),
    }
    got = run(
        "(function () { var c = "
        + json.dumps({k: v[0] for k, v in cases.items()})
        + "; var o = {}; for (var k in c) { var w = F.words(c[k]); o[k] = [w.chip, w.tone, w.verb]; } return o; })()"
    )
    assert got == {k: v[1] for k, v in cases.items()}
    # Every one of these acts in one tap: no ellipsis.
    assert all("…" not in v[2] for v in got.values())
    # Not one of the table's states: the caller keeps its own words.
    assert run(
        "[F.words({state: 'working'}), F.words({needs: 'ready'}), F.words(null)]"
    ) == [None, None, None]


def test_the_phone_buttons_lost_their_ellipses():
    js = JS.read_text()
    table = js.split("  var FLOCK_NEEDS_WORDS = {")[1].split("};")[0]
    for gone in ('"Mark done…"', '"Retry…"', '"Carry on…"', '"Restart…"'):
        assert gone not in js
    assert 'wait_for_me: "Done"' in table and 'halted: "Run it again"' in table
    # Done / Carry on / Retry / Restart act from Home, not through a sheet.
    needs = js.split("  function flockNeeds(title, needs) {")[1].split("\n  }\n")[0]
    for key in (
        'done: "route_done"',
        'carry_on: "route_resume"',
        'retry: "route_retry"',
        "restartSession(title, ro.how)",
    ):
        assert key in needs


# --- wiring -----------------------------------------------------------------


def test_home_draws_columns_when_wide_and_hides_the_composer():
    js, css = JS.read_text(), CSS.read_text()
    home = js.split("  function flockHome(force) {")[1].split("\n  }\n")[0]
    assert (
        "if (flockWide()) { flockColumns(rows, list, seen, placed, all); return; }"
        in home
    )
    assert (
        'return FL.layout(window.innerWidth, window.innerHeight) === "columns";' in js
    )
    # Turning the phone redraws Home in the other layout.
    assert "var wide = flockWide();" in js and "if (wide === wasWide) return;" in js
    # The composer is behind the header's +, and the strip is in the header.
    assert '#app.flock.fl-wide[data-screen="home"] > #composer' in css
    assert "if (wide && btn.parentNode !== head) head.appendChild(btn);" in js


def test_portrait_needs_you_cards_put_the_button_on_the_name_row():
    js, css = JS.read_text(), CSS.read_text()
    card = js.split("  function flockCard(r, seen, slim) {")[1].split("\n  }\n")[0]
    assert "var actTop = compact && !!(r.needs || r.offline);" in card
    assert "#app.flock .fl-card.fl-act-top > .fl-go { position: absolute;" in css
    assert (
        "-webkit-line-clamp: 2;"
        in css.split("#app.flock .fl-card.fl-why2 .fl-line {")[1].split("}")[0]
    )
    # The device is a whole line of its own under what the card waits on
    # (never squeezed beside the name and cut to "ethans-ma…").
    tag = js.split("  function flockDeviceTag(card, r) {")[1].split("\n  }\n")[0]
    assert 'line.className = "fl-dev-line";' in tag
    assert 'body.insertBefore(line, body.querySelector(".fl-meta"));' in tag


def test_light_theme_follows_the_desktops_rule():
    html, js, css = HTML.read_text(), JS.read_text(), CSS.read_text()
    # Before first paint: the very script the desktop runs (dark on a new
    # phone, the phone's own setting on one MindFlock already used).
    desktop = (HTML.parents[3] / "frontend" / "index.html").read_text()
    rule = desktop.split("<script>try{", 1)[1].split("var _a=")[0]
    assert "cs_theme_default" in rule and "classList.add('light')" in rule
    assert rule in html
    # The live rule says the same once the server's answer is in.
    assert 'localStorage.getItem("cs_theme_default") === "os"' in js
    assert 'var light = choice === "light" ||' in js
    # Then the server's prefs.theme (chosen on any device) wins.
    assert 'fetch("/api/prefs")' in js and "applyTheme(t);" in js
    # The light half of the desktop's tokens (frontend/src/styles/tokens.css .light).
    light = css.split("html.light {")[1].split("}")[0]
    for tok in (
        "--bg: #f4f5f8;",
        "--panel: #ffffff;",
        "--text: #1b2030;",
        "--tone-attention: #c48a00;",
        "--tone-broken: #c73c15;",
    ):
        assert tok in light
    assert "has no light mode" not in css.split("*/")[0]
    # The terminal turns light too (termPalette.ts ANSI_LIGHT).
    assert "if (isLight()) return {" in js and 'black: "#24292f"' in js


def test_at_desktop_width_home_and_its_thread_share_one_column():
    """A walk at 1440 px saw the phone page's head in a 720 px column over a
    Home thread and say-it bar that ran the whole window: every part of the
    page keeps the one centred column on a tablet or desktop."""
    css = CSS.read_text(encoding="utf-8")
    start = css.index("@media (min-width: 760px) and (min-height: 521px) {")
    block = css[start : css.index("\n}\n", start)]
    for part in (
        "#home-bar",
        "#home-list > *",
        "#hth > .hth-head",
        "#hth > .hth-top",
        "#hth > .hth-log",
        "#hth > .hth-box",
        "#dsp-bar",
    ):
        assert part in block, part
    assert block.count("max-width: 720px;") == 2
