"""The phone's Home, pass 3 of the UX-unity run: the plain sentence is never
the part that is cut, one chip, one button family, and a clean light amber
(backend/web/static/mobile-flock.js lines/colWeight/words, their wiring in
mobile.js, mobile-review.js sessions, and mobile.css).

The moment: turn the phone sideways and in one look see each device's
sessions, each with a plain sentence of what it is doing, and the ones that
need you lit up. The rules pinned here:

* a lit row (needs you, or Offline) gives its purpose a line of its own, the
  full width, with its button on the name's line and what it waits on below;
  a quiet row is one line whose purpose takes what the chip does not need;
* a device column is never so narrow that a row's purpose has no room;
* the last landscape row is never cut by the screen's edge;
* a portrait needs-you card says name, chip, purpose, then what it waits on,
  then (on another device) which device, whole;
* the chips are the shared words table, and "N to check" leads to rows that
  say "Ready to check";
* light-theme amber, as words, is AA (4.5:1) on every fill it sits on.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
FLOCK = STATIC / "mobile-flock.js"
REVIEW = STATIC / "mobile-review.js"
JS = STATIC / "mobile.js"
CSS = STATIC / "mobile.css"
STATE_WORDS_TS = ROOT / "frontend" / "src" / "lib" / "stateWords.ts"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def run(expr: str):
    code = f"const F = require({json.dumps(str(FLOCK))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def fn(src: str, head: str) -> str:
    """The body of one top-level function of mobile.js."""
    return src.split(head)[1].split("\n  }\n")[0]


# --- what a row says under its name (mobile-flock.js lines) -----------------


@needs_node
def test_a_row_that_needs_you_is_lit_with_its_purpose_and_what_it_waits_on():
    got = run(
        'F.lines({ needs: "asking", purpose: "  Export invoices\\n as CSV ", why: "uv add redis" })'
    )
    assert got == {
        "lit": True,
        "purpose": "Export invoices as CSV",
        "why": "uv add redis",
    }


@needs_node
def test_offline_is_lit_for_its_button_but_says_no_reason():
    got = run('F.lines({ offline: true, purpose: "Migrate invoices", why: "crashed" })')
    assert got == {"lit": True, "purpose": "Migrate invoices", "why": ""}


@needs_node
def test_a_quiet_row_is_its_purpose_and_nothing_else():
    got = run('F.lines({ purpose: "Draft release notes", why: "something" })')
    assert got == {"lit": False, "purpose": "Draft release notes", "why": ""}


@needs_node
def test_no_purpose_falls_back_to_the_task_headline_and_never_repeats():
    assert run('F.lines({ needs: "halted", headline: "Fix CI", why: "Fix CI" })') == {
        "lit": True,
        "purpose": "Fix CI",
        "why": "",
    }
    assert run("F.lines(null)") == {"lit": False, "purpose": "", "why": ""}


# --- a column per device: room for every purpose ----------------------------


@needs_node
def test_column_weight_is_clamped_so_a_small_device_keeps_a_readable_column():
    assert run("[0, 1, 3, 4, 5, 15, 40].map(F.colWeight)") == [3, 3, 3, 4, 5, 5, 5]
    rows = (
        "["
        + ",".join(f'{{ title: "l{k}", state: "idle" }}' for k in range(15))
        + ',{ title: "r1", device: "mac", deviceLabel: "mac", state: "idle" }]'
    )
    cols = run(
        f"F.columns({rows}).cols.map(function (c) {{ return [c.key, c.weight]; }})"
    )
    assert cols == [["", 5], ["mac", 3]]


def test_a_second_sub_column_only_where_a_row_still_has_room():
    css = CSS.read_text()
    rule = css.split(".fl-col-rows {")[1].split("}")[0]
    assert "grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));" in rule
    js = JS.read_text()
    cols = fn(js, "  function flockColumns(rows, list, seen, placed, all) {")
    assert 'sec.style.setProperty("--fl-n", String(col.weight));' in cols


# --- the landscape row (mobile.js flockLineRow) ------------------------------


def test_a_lit_row_puts_its_purpose_on_a_line_of_its_own():
    js, css = JS.read_text(), CSS.read_text()
    row = fn(js, "  function flockLineRow(r, seen) {")
    assert "var said = FL.lines({" in row
    # Lit: the purpose goes in the body, under the name line; quiet: beside it.
    assert "(said.lit ? body : top).appendChild(p);" in row
    assert '(said.lit ? " fl-lit" : "")' in row
    # What it waits on is a line of its own too, and the button's tooltip.
    assert 'l.className = "fl-line fl-why"' in row
    assert "go.title = said.why;" in row
    # The button sits on the name's line (top right), never on the purpose's.
    assert (
        "#app.flock .fl-row.fl-lit > .fl-go, #app.flock .fl-row.fl-lit > .fl-row-acts "
        "{ position: absolute; top: 4px; right: 6px; }" in css
    )
    lit = css.split("#app.flock .fl-row.fl-lit .fl-purpose {")[1].split("}")[0]
    # flex 0 0 auto: in the column body a 0 basis would fold it to no height.
    assert "flex: 0 0 auto;" in lit and "-webkit-line-clamp: 2;" in lit
    assert "white-space: normal;" in lit
    # A long name gives way on a quiet row, never on a lit one.
    assert "#app.flock .fl-row.fl-lit .fl-name { max-width: none; }" in css


def test_the_last_landscape_row_is_never_cut_by_the_screen_edge():
    css = CSS.read_text()
    rule = css.split("#app.fl-wide #home-list {")[1].split("}")[0]
    assert "padding-bottom: calc(44px + env(safe-area-inset-bottom));" in rule
    assert (
        "mask-image: linear-gradient(to bottom, #000 calc(100% - 24px), transparent);"
        in rule
    )


# --- the portrait card (mobile.js flockCard) ---------------------------------


def test_a_portrait_needs_you_card_says_its_purpose_then_what_it_waits_on():
    js = JS.read_text()
    card = fn(js, "  function flockCard(r, seen, slim) {")
    purpose = card.index('pp.className = "fl-purpose";')
    why = card.index('l.className = "fl-line" + (r.needs ? " fl-why" : "")')
    assert purpose < why
    # The chip is on the name's line on every card, first or not.
    assert "top.appendChild(state);" in card
    assert "body.appendChild(state)" not in card


def test_a_one_line_row_drops_the_route_glued_after_its_purpose():
    js = JS.read_text()
    meta = fn(js, "  function flockMeta(inst, needs, compact) {")
    assert 'if (fl && fl.id && fl.state !== "done" && !routeSaid && !compact) {' in meta


# --- the words: one table, and "N to check" leads somewhere ------------------


def table_labels() -> set[str]:
    ts = STATE_WORDS_TS.read_text()
    body = ts.split("export const STATE_WORDS")[1].split("};")[0]
    labels = set(re.findall(r'label: "([^"]+)"', body))
    # A label looked up in the words table (frontend/src/words/words.json).
    words = json.loads((STATE_WORDS_TS.parents[1] / "words" / "words.json").read_text())
    by_id = {st["id"]: st["word"] for st in words["states"]}
    for state_id in re.findall(r'label: stateWord\("(\w+)"\)', body):
        labels.add(by_id[state_id])
    return labels


@needs_node
def test_every_chip_the_phone_draws_from_the_table_is_a_desktop_word():
    got = run("""[
        F.words({ needs: "asking", dialog: true }),
        F.words({ needs: "asking" }),
        F.words({ needs: "wait_for_me" }),
        F.words({ needs: "wait_for_me", reason: "flight_paused" }),
        F.words({ needs: "halted" }),
        F.words({ offline: true }),
        F.words({ checkable: true, state: "idle" }),
      ].map(function (w) { return w.chip; })""")
    assert got == [
        "Asks permission",
        "Question",
        "Your turn",
        "Paused",
        "Step failed",
        "Agent closed",
        "Ready to check",
    ]
    assert set(got) <= table_labels()


@needs_node
def test_ready_to_check_is_a_finished_session_with_an_open_check_card():
    assert run('F.words({ checkable: true, state: "idle" })') == {
        "chip": "Ready to check",
        "tone": "quiet",
        "act": "open",
        "verb": "Open",
    }
    # Back at work, or stopped on you: that state's word wins.
    assert run('F.words({ checkable: true, state: "working" })') is None
    assert (
        run('F.words({ checkable: true, needs: "wait_for_me" })')["chip"] == "Your turn"
    )
    assert run("F.words({ checkable: true, offline: true })")["chip"] == "Agent closed"


@needs_node
def test_the_review_list_names_the_sessions_it_counts():
    code = f"""
      global.fetch = function () {{
        return Promise.resolve({{ ok: true, json: function () {{ return {{ cards: [
          {{ id: "a", session: "release-notes", verdict: {{ state: "open" }} }},
          {{ id: "b", session: "search-index" }},
          {{ id: "c", session: "docs-refresh", verdict: {{ state: "passed" }} }},
          {{ id: "d" }},
        ] }}; }} }});
      }};
      const R = require({json.dumps(str(REVIEW))});
      R.refresh(true);
      setTimeout(function () {{
        process.stdout.write(JSON.stringify([R.count(), R.sessions().sort()]));
      }}, 20);
    """
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [3, ["release-notes", "search-index"]]


def test_home_rows_read_ready_to_check_from_the_review_list():
    js = JS.read_text()
    words = fn(js, "  function flockWordsOf(inst, ss, needs) {")
    assert (
        "checkable: !!(inst && flockToCheck()[inst.title]), state: ss.state," in words
    )
    assert "if (R && R.sessions) R.sessions().forEach(" in js
    # Home redraws when the label changes, not only the server's state word.
    assert "r.ss.label, flockLabel(r), flockLine(r)," in js


# --- one chip, one button family ---------------------------------------------


def test_one_chip_a_pill_tinted_in_its_tone():
    css = CSS.read_text()
    chip = css.split("#app.flock .fl-card .fl-state {")[1].split("}")[0]
    assert "border-radius: var(--radius-pill);" in chip
    assert (
        "background: var(--tone-fill, color-mix(in srgb, var(--tone, var(--tone-neutral)) 16%, transparent));"
        in chip
    )
    assert "color: var(--tone-text, var(--tone, var(--muted)));" in chip


def test_one_button_family_first_action_filled_second_outlined():
    css = CSS.read_text()
    go = css.split("#app.flock .fl-card .fl-go {\n  border-radius")[1].split("}")[0]
    assert "background: var(--accent);" in go and "color: var(--accent-ink);" in go
    no = css.split("#app.flock .fl-card .fl-go.fl-no {")[1].split("}")[0]
    assert "background: transparent;" in no and "inset 0 0 0 1.5px" in no
    # One radius for every Home button: the pill, as the chips.
    assert ".fl-go { border-radius: var(--radius-pill); }" in css
    assert (
        ".fl-go.fl-go-sm { min-height: 36px; padding: 0 14px; border-radius: var(--radius-pill);"
        in css
    )


# --- light amber: AA as words ------------------------------------------------


def lum(hexc: str) -> float:
    h = hexc.lstrip("#")
    ch = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    ch = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in ch]
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2]


def contrast(a: str, b: str) -> float:
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def mix(a: str, b: str, p: float) -> str:
    """color-mix(in srgb, a p, b)."""
    a, b = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join(
        "%02x" % round(int(a[i : i + 2], 16) * p + int(b[i : i + 2], 16) * (1 - p))
        for i in (0, 2, 4)
    )


def tokens(block: str) -> dict[str, str]:
    return dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))


def test_light_attention_words_are_aa_on_every_fill_they_sit_on():
    css = CSS.read_text()
    light = tokens(css.split("html.light {")[1].split("}")[0])
    text = light["--tone-attention-text"]
    for bg in (
        "#ffffff",
        light["--bg"],
        light["--tone-attention-fill"],  # the chip
        light["--tone-attention-wash"],  # a lit landscape row
        mix(light["--tone-attention"], "#ffffff", 0.10),
    ):
        assert contrast(text, bg) >= 4.5, (text, bg, contrast(text, bg))
    # The edge is amber, not olive: clearly yellow-orange (R > G > B, bright).
    r, g, b = (int(light["--tone-attention"][i : i + 2], 16) for i in (1, 3, 5))
    assert r > g > b and r >= 0xB0
    # The need-you count badge: dark ink on the amber fill.
    assert contrast("#141414", light["--tone-attention"]) >= 4.5


def test_light_chip_words_of_every_tone_are_aa_on_their_tint():
    css = CSS.read_text()
    light = tokens(css.split("html.light {")[1].split("}")[0])
    for text, tone in (
        (light["--tone-working-text"], light["--tone-working"]),
        (light["--tone-broken-text"], light["--tone-broken"]),
        (light["--muted"], light["--tone-neutral"]),
    ):
        bg = mix(tone, "#ffffff", 0.16)
        assert contrast(text, bg) >= 4.5, (text, bg, contrast(text, bg))


def test_dark_chips_are_aa_on_their_tint():
    css = CSS.read_text()
    dark = tokens(css.split(":root {")[1].split("}")[0])
    panel = dark["--panel"]
    for tone, text in (
        ("--tone-attention", "--tone-attention"),
        ("--tone-working", "--tone-working"),
        ("--tone-broken", "--tone-broken-text"),
    ):
        for bg in (
            mix(dark[tone], mix(dark[tone], panel, 0.10), 0.16),  # chip on a lit row
            mix(dark[tone], panel, 0.16),  # chip on a plain row
        ):
            assert contrast(dark[text], bg) >= 4.5, (tone, bg, contrast(dark[text], bg))


def test_amber_as_words_uses_the_text_token_everywhere_on_home():
    css = CSS.read_text()
    for sel in (
        ".fl-g-needs .fl-head {",
        ".fl-todo-high .fl-todo-meta {",
        "#app.flock.fl-offline #home-note {",
    ):
        rule = css.split(sel)[1].split("}")[0]
        assert "color: var(--tone-attention-text, var(--tone-attention));" in rule, sel
    mark = css.split("\n.fl-need-mark {")[1].split("}")[0]
    assert "color: var(--tone-attention-text, var(--tone-attention));" in mark
    assert "color: var(--tone-attention);" not in mark
