"""The phone page's space and reading polish (/m, hand-written mobile.*).

- No update banner: updating devices is not a phone chore (Settings on a
  computer does it); the banner and its "Update" / "Update all" buttons are
  gone, with the code that fed them.
- The voice ⚙ does not hold a row of its own: it sits on the key bar while
  voice is on, and the strip is a row only while it has something to say
  (``voiceStripSync``).
- The reader: "Aa" at the terminal's top right opens the session's whole
  text (``/history``) full screen — transcript turns, or wrapped scrollback —
  with the compose box still under it, to type into while reading.
The pure pieces run under node.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _js() -> str:
    return (STATIC / "mobile.js").read_text()


def _html() -> str:
    return (STATIC / "mobile.html").read_text()


def _css() -> str:
    return (STATIC / "mobile.css").read_text()


def _whole(js: str, name: str) -> str:
    start = js.index("  function " + name + "(")
    end = js.index("\n  }\n", start) + len("\n  }\n")
    return js[start:end]


def _run(script: str):
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


# --------------------------------------------------------------------------- #
# No update banner
# --------------------------------------------------------------------------- #
def test_no_update_banner_on_the_phone():
    html, js, css = _html(), _js(), _css()
    for gone in ("upd-banner", "upd-btn", "upd-text"):
        assert gone not in html and gone not in js and gone not in css, gone
    assert "/api/fleet/update" not in js
    assert "/api/update/start" not in js


# --------------------------------------------------------------------------- #
# The ⚙ on the key bar; the strip only when it has something
# --------------------------------------------------------------------------- #
def test_voice_gear_lives_on_the_key_bar():
    html = _html()
    keys = html.split('<div id="keys">')[1].split("</div>")[0]
    assert 'id="voice-gear" class="hidden"' in keys
    strip = html.split('<div id="voice-strip"')[1].split(
        '<div id="voice-safari-banner"'
    )[0]
    assert "voice-gear" not in strip
    # Not a .key: the soft-key handler would swallow its pointerdown.
    assert 'class="key' not in keys.split('id="voice-gear"')[0].rsplit("<button", 1)[1]
    css = _css()
    assert "#voice-gear {" in css
    assert "min-width: 36px;" in css.split(".key {")[1].split("}")[0]


@needs_node
def test_voice_strip_sync_takes_a_row_only_with_something_to_say():
    js = _js()
    script = (
        """
function cl(h) { var s = { h: !!h }; return { contains: function () { return s.h; },
  toggle: function (_, v) { s.h = !!v; } }; }
function el(h, text) { return { classList: cl(h), textContent: text || "" }; }
var fits = 0; function fitSoon() { fits++; }
function run(state, caption, opts) {
  opts = opts || {};
  voice = { state: state, hearPending: opts.hear || null };
  voiceSpeech = { playing: opts.playing || null };
  voiceCaptionEl = el(false, caption);
  voiceHushBtn = el(!opts.hush); voiceCancelBtn = el(!opts.cancel); voiceErrEl = el(!opts.err);
  voiceGearBtn = el(true); voiceStrip = el(true); fits = 0;
  voiceStripSync();
  return { strip: !voiceStrip.classList.contains("hidden"), gear: !voiceGearBtn.classList.contains("hidden"), fits: fits };
}
var voice, voiceSpeech, voiceCaptionEl, voiceHushBtn, voiceCancelBtn, voiceErrEl, voiceGearBtn, voiceStrip;
"""
        + _whole(js, "voiceStripSync")
        + """
console.log(JSON.stringify({
  off: run("off", ""),
  quiet: run("idle", ""),
  listening: run("listening", "Listening…", { cancel: true }),
  working: run("working", "", { cancel: true }),
  note: run("idle", "Quiet."),
  offErr: run("off", "", { err: true }),
  offSpeaking: run("off", "", { playing: {}, hush: true }),
  hear: run("off", "", { hear: function () {} }),
}));
"""
    )
    out = _run(script)
    assert out["off"] == {"strip": False, "gear": False, "fits": 0}
    # Voice on and quiet: no row at all, the ⚙ on the key bar.
    assert out["quiet"] == {"strip": False, "gear": True, "fits": 0}
    assert out["listening"] == {"strip": True, "gear": True, "fits": 1}
    assert out["working"]["strip"] is True
    assert out["note"]["strip"] is True
    # Voice off: a stale error never holds a row.
    assert out["offErr"]["strip"] is False
    assert out["offSpeaking"]["strip"] is True
    # "Tap to hear …" alone is a chip in the message row now, not a strip
    # row (the owner: the listen control "takes up too much space").
    assert out["hear"]["strip"] is False


# --------------------------------------------------------------------------- #
# The reader
# --------------------------------------------------------------------------- #
def test_reader_markup_and_wiring():
    html, js = _html(), _js()
    term_wrap = html.split('<div id="term-wrap">')[1].split('<div id="diff-wrap"')[0]
    assert 'id="read-btn" class="hidden"' in term_wrap
    for el in (
        "reader",
        "reader-title",
        "reader-smaller",
        "reader-bigger",
        "reader-done",
        "reader-body",
        "reader-latest",
    ):
        assert 'id="%s"' % el in html, el
    assert 'id="reader" class="hidden" role="region"' in html
    # The whole history (the provider transcript, else tmux scrollback), the
    # pane following the tab the terminal is on.
    assert '"/history?pane=" + pane' in js
    assert 'reader.pane = tab === "shell" ? "shell" : "agent";' in js
    # Back closes it; the button follows the selection.
    assert "history.pushState({ mfReader: true }" in js
    assert "readerSyncBtn();\n    if (!title) {" in js
    # Agent text is never innerHTML.
    reader = js.split("// ---- Reader:")[1].split("  applyViewport();")[0]
    assert ".innerHTML" not in reader
    css = _css()
    assert "#read-btn {" in css and "#reader {" in css
    # A row of the app, not an overlay: the sheets (absolute, z 50) still
    # come up over it.
    assert "position: absolute" not in css.split("#reader {")[1].split("}")[0]


def test_reader_leaves_the_compose_box_to_type_into():
    html, js, css = _html(), _js(), _css()
    # The compose box stays: reading hides what is above it (and the key
    # bar), never the box itself, its 📎 chips or the voice strip.
    hidden = css.split("#app.reading > #bar,")[1].split("{ display: none; }")[0]
    hidden = "#app.reading > #bar," + hidden
    for gone in ("#bar", "#actions", "#term-wrap", "#diff-wrap", "#keys"):
        assert "#app.reading > %s" % gone in hidden, gone
    for kept in ("#composer", "#hub-chips", "#voice-strip"):
        assert kept not in hidden, kept
    # With the key bar gone, the compose box holds the home-bar inset.
    assert (
        "#app.reading > #composer { padding-bottom: calc(6px + "
        "env(safe-area-inset-bottom)); }" in css
    )
    assert html.index('id="reader"') < html.index('id="composer"')
    opener = _whole(js, "readerOpen")
    assert 'appEl.classList.add("reading");' in opener
    closer = _whole(js, "readerClose")
    assert 'appEl.classList.remove("reading");' in closer
    assert "fitSoon();" in closer
    # Every Send path (typed, voice, Everything) brings the page down to the
    # newest line and reads again.
    send = _whole(js, "sendCompose")
    assert send.count("readerAfterSend();") == 3
    after = _whole(js, "readerAfterSend")
    assert "if (!reader.open) return;" in after
    assert "readerLoad(false)" in after
    # The keyboard shrinking the page keeps a reader at the bottom there.
    assert "new ResizeObserver(" in js and "reader.stick" in js


@needs_node
def test_reader_turns_and_plain_lines():
    js = _js()
    script = _whole(js, "readerTurns") + _whole(js, "readerPlainLines") + r"""
var t = "## User\nfix the bug\n\n## Claude\nDone.\n\nTwo paragraphs.\n\n## User\nthanks\n";
console.log(JSON.stringify({
  turns: readerTurns(t),
  plain: readerTurns("$ ls\nfoo\n"),
  lines: readerPlainLines("a  \n\n\n\nb\r\n\n\n"),
}));
"""
    out = _run(script)
    assert out["turns"] == [
        {"who": "User", "text": "fix the bug"},
        {"who": "Claude", "text": "Done.\n\nTwo paragraphs."},
        {"who": "User", "text": "thanks"},
    ]
    assert out["plain"] is None
    assert out["lines"] == ["a", "", "b"]


@needs_node
def test_reader_markdown_builds_safe_blocks():
    js = _js()
    script = (
        r"""
function node(tag) { return { tag: tag, className: "", style: {}, kids: [], text: "",
  appendChild: function (k) { this.kids.push(k); },
  set textContent(v) { this.text = v; }, get textContent() { return this.text; } }; }
var document = { createElement: node, createTextNode: function (t) { return { tag: "#text", text: t }; } };
function dump(n) { return n.tag === "#text" ? n.text : { tag: n.tag, cls: n.className, text: n.text, kids: n.kids.map(dump) }; }
"""
        + _whole(js, "readerInline")
        + _whole(js, "readerMarkdown")
        + r"""
var box = node("div");
readerMarkdown(box, "# Title\nSome `code` and **bold** <b>x</b>\n\n- one\n- two\n```\nraw <i>\n```\n| a | b |\n| - | - |");
console.log(JSON.stringify(box.kids.map(dump)));
"""
    )
    out = _run(script)
    assert out[0]["cls"] == "rd-h"
    para = out[1]
    assert para["tag"] == "p"
    assert {"tag": "code", "cls": "", "text": "code", "kids": []} in para["kids"]
    assert {"tag": "strong", "cls": "", "text": "bold", "kids": []} in para["kids"]
    assert " <b>x</b>" in para["kids"]  # a text node: shown, never parsed
    assert [k["cls"] for k in out[2:4]] == ["rd-li", "rd-li"]
    assert out[4] == {"tag": "pre", "cls": "rd-code", "text": "raw <i>", "kids": []}
    assert out[5]["cls"] == "rd-code" and out[5]["text"].count("\n") == 1


# --------------------------------------------------------------------------- #
# Shared files: Download on the phone
# --------------------------------------------------------------------------- #
def test_hub_rows_download_to_the_phone():
    js = _js()
    row = _whole(js, "hubRow")
    assert 'dl.textContent = "Download";' in row
    assert 'hubDownload(it, dl, dl.dataset.secret === "1")' in row
    save = _whole(js, "hubSave")
    # Always the attachment form: the phone saves it, never renders it here.
    assert '"/raw?download=1"' in save
    assert "a.download = name" in save
    dl = _whole(js, "hubDownload")
    # Another device's item is brought here first, then saved by its LOCAL id.
    assert '"/api/hub/devices/fetch"' in dl
    assert "secret_ok: !!secretOk" in dl
    assert "hubSave(rec.id, rec.name || it.name);" in dl
    # A secret asks on the button, never a native dialog.
    assert 'btn.textContent = "Download anyway";' in dl
    assert "confirm(" not in dl


# --------------------------------------------------------------------------- #
# A sleeping session opened on the Reader says it is asleep
# --------------------------------------------------------------------------- #
def test_select_says_asleep_whichever_tab_opens():
    """A finished session opens on the Reader, where connect() returns before
    its own asleep line (the terminal is off screen): select() says it, like
    loading and paused, so the phone never opens a sleeper in silence (e2e
    test_the_phone_opens_a_sleeping_session_without_waking_it)."""
    js = _js()
    sel = js.split("  function select(title) {")[1].split("\n  }\n")[0]
    asleep = sel.index("} else if (agentAsleep(title)) {")
    assert sel.index("agentPaused(title)") < asleep < sel.index("\n      connect();")
    branch = sel[asleep : sel.index("} else {", asleep)]
    assert "awaitingReady = title;" in branch
    assert "setStatus(ASLEEP_LINE);" in branch


@needs_node
def test_a_sleeper_woken_on_the_reader_lets_its_asleep_line_go():
    js = _js()
    script = (
        r"""
var ASLEEP_LINE = "Asleep. Wakes on your next message";
var RESTART_LINE = "Stopped when MindFlock restarted \u00b7 wakes on your next message";
var statusEl = { textContent: "" };
var awaitingReady, current, asleep, onScreen, connects;
function isLoading() { return false; }
function agentPaused() { return false; }
function agentAsleep() { return asleep; }
function termOnScreen() { return onScreen; }
function connect() { connects++; }
function setStatus(m) { statusEl.textContent = m; }
"""
        + _whole(js, "attachWhenReady")
        + r"""
function run(o) {
  current = "docs-refresh"; awaitingReady = "docs-refresh"; connects = 0;
  statusEl.textContent = o.line; asleep = o.asleep; onScreen = o.onScreen;
  attachWhenReady();
  return { line: statusEl.textContent, waiting: awaitingReady, connects: connects };
}
console.log(JSON.stringify({
  still: run({ line: ASLEEP_LINE, asleep: true, onScreen: false }),
  reader: run({ line: ASLEEP_LINE, asleep: false, onScreen: false }),
  term: run({ line: ASLEEP_LINE, asleep: false, onScreen: true }),
  other: run({ line: "pushed", asleep: false, onScreen: false }),
  restart: run({ line: RESTART_LINE, asleep: false, onScreen: false }),
}));
"""
    )
    out = _run(script)
    line = "Asleep. Wakes on your next message"
    # Still asleep: the line stays and it keeps waiting.
    assert out["still"] == {"line": line, "waiting": "docs-refresh", "connects": 0}
    # Woken on the Reader: nothing attaches to clear it, so the wait does.
    assert out["reader"]["line"] == "" and out["reader"]["waiting"] == ""
    # On the terminal the socket's onopen clears it, as before.
    assert out["term"] == {"line": line, "waiting": "", "connects": 1}
    # Only its own line: another message is left alone.
    assert out["other"]["line"] == "pushed"
    # A session the restart stopped says so in the asleep line's place: woken
    # on the Reader, that wording goes too.
    assert out["restart"]["line"] == "" and out["restart"]["waiting"] == ""
