"""The phone page's side of the iPhone app's bridge and the install basics
(T-154, SPEC §11.1, docs/ios-bridge.md): mobile-bridge.js's rules run under
node with a fake window, and the page's wiring read as text.

The contract the page is built from: test ``caps``, never a version; every
call has a page-only fallback; the page is complete with no bridge at all.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
BRIDGE = STATIC / "mobile-bridge.js"
HTML = STATIC / "mobile.html"
MOBILE = STATIC / "mobile.js"
STACK = STATIC / "mobile-stack.js"
WORK = STATIC / "mobile-work.js"
DISPATCH = STATIC / "mobile-dispatch.js"
MANIFEST = STATIC / "mobile.webmanifest"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)

# A fake iPhone app shell, as ios/MindFlock/App/Bridge.swift writes it: each
# call is recorded and answers {ok: true} (scan answers what SCAN says).
SHELL = r"""
function makeShell(caps, extra) {
  const calls = [];
  const listeners = {};
  const answer = (name, args) => { calls.push([name, args]); return Promise.resolve(Object.assign({ ok: true }, (extra || {})[name] || {})); };
  return {
    calls, listeners,
    shell: Object.freeze({
      kind: "ios", platform: "ios", v: 1, app: { version: "1.0 (1)" },
      computer: { name: "ethan-laptop", computers: 2 },
      caps: Object.freeze(caps),
      haptic: (kind) => caps.haptics ? answer("haptic", { kind }) : Promise.resolve({ ok: false, error: "unsupported" }),
      scan: () => answer("scan", {}),
      speech: { start: (o) => answer("speech.start", o), stop: () => answer("speech.stop", {}) },
      shareIn: { take: () => answer("shareIn.take", {}) },
      follow: (s) => answer("follow", { session: s }),
      unfollow: () => answer("unfollow", {}),
      openComputers: () => answer("openComputers", {}),
      on: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); return () => {}; },
    }),
  };
}
"""


def run(setup: str, expr: str):
    """Load mobile-bridge.js with a fake ``window`` built by ``setup`` (which
    defines ``win``), then print ``expr`` (awaited) as JSON."""
    code = (
        SHELL
        + "global.window = {};\n"
        + setup
        + "\nObject.assign(global.window, win); global.navigator = win.navigator || {};\n"
        + f"const B = require({json.dumps(str(BRIDGE))});\n"
        + f"Promise.resolve().then(async () => {{ const out = await ({expr}); process.stdout.write(JSON.stringify(out)); }})"
        + ".catch(e => { console.error(e); process.exit(1); });"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


ALL_ON = "{haptics: true, scan: true, speech: false, shareIn: false, follow: false, computers: true}"


# --------------------------------------------------------------------------- #
# Caps, never a version
# --------------------------------------------------------------------------- #
@needs_node
def test_only_the_iphone_apps_shell_counts_and_only_by_its_caps():
    got = run(
        "const win = {};",
        """[
          B.shellOf({}) === null,
          B.shellOf({ mfshell: { caps: { haptics: true }, v: 1 } }) === null,           // the desktop app's: no kind
          B.shellOf({ mfshell: { kind: "ios", v: 0, caps: {} } }) === null,             // no contract
          B.shellOf({ mfshell: { kind: "ios", v: 1 } }) === null,                       // no caps
          !!B.shellOf({ mfshell: { kind: "ios", v: 1, caps: {} } }),
          !!B.shellOf({ mfshell: { kind: "ios", v: 7, caps: {} } }),                    // a later contract is still read by caps
          B.canIn({ mfshell: { kind: "ios", v: 1, caps: { haptics: true }, haptic: () => 0 } }, "haptics"),
          B.canIn({ mfshell: { kind: "ios", v: 1, caps: { haptics: false }, haptic: () => 0 } }, "haptics"),
          B.canIn({ mfshell: { kind: "ios", v: 1, caps: { haptics: true } } }, "haptics"),  // a cap without its call
          B.canIn({ mfshell: { kind: "ios", v: 1, caps: { haptics: "yes" }, haptic: () => 0 } }, "haptics"),
        ]""",
    )
    assert got == [True, True, True, True, True, True, True, False, False, False]


@needs_node
def test_the_bridge_code_never_reads_a_version_or_the_platform():
    src = BRIDGE.read_text()
    code = re.sub(r"/\*.*?\*/|//[^\n]*", "", src, flags=re.S)
    assert "app.version" not in code and ".app." not in code
    assert "s.v ===" not in code and "s.v >" not in code.replace("s.v < 1", "")
    assert "platform ===" not in code.replace('nav.platform === "MacIntel"', "")


# --------------------------------------------------------------------------- #
# Every call has a page-only fallback
# --------------------------------------------------------------------------- #
@needs_node
def test_no_bridge_every_call_answers_unsupported_and_nothing_throws():
    got = run(
        "const win = {};",
        """(async () => [
          await B.haptic("success"),
          await B.scan(),
          await B.startSpeech("en-US", () => {}),
          await B.stopSpeech(),
          await B.follow("api-auth"),
          await B.unfollow(),
          await B.openComputers(),
          B.appComputer(),
          B.can("haptics"),
        ])()""",
    )
    unsupported = {"ok": False, "error": "unsupported"}
    assert got == [False] + [unsupported] * 6 + [None, False]


@needs_node
def test_without_the_app_haptics_fall_back_to_vibrate_where_the_browser_has_it():
    got = run(
        "const buzz = []; const win = { navigator: { vibrate: (p) => { buzz.push(p); return true; } } };",
        """(async () => [await B.haptic("tap"), await B.haptic("success"), await B.haptic("warning"), await B.haptic("nonsense"), buzz])()""",
    )
    assert got == [True, True, True, True, [10, [14, 60, 22], [40, 60, 40], 10]]


@needs_node
def test_in_the_app_yes_buzzes_through_the_shell_not_vibrate():
    got = run(
        "const S = makeShell(" + ALL_ON + "); const buzz = [];"
        "const win = { mfshell: S.shell, navigator: { vibrate: (p) => { buzz.push(p); return true; } } };",
        """(async () => { const a = await B.haptic("success"); return [a, S.calls, buzz]; })()""",
    )
    assert got == [True, [["haptic", {"kind": "success"}]], []]


@needs_node
def test_scan_opens_the_apps_scanner_and_passes_its_reply_through():
    got = run(
        "const S = makeShell("
        + ALL_ON
        + ", { scan: { kind: 'pair' } }); const win = { mfshell: S.shell };",
        "(async () => [await B.scan(), S.calls])()",
    )
    assert got == [{"ok": True, "kind": "pair"}, [["scan", {}]]]


@needs_node
def test_a_refused_call_settles_as_a_reply_never_a_throw():
    got = run(
        "const win = { mfshell: { kind: 'ios', v: 1, caps: { scan: true }, scan: () => Promise.reject(new Error('refused')) } };",
        "B.scan()",
    )
    assert got == {"ok": False, "error": "refused"}


@needs_node
def test_a_cap_that_is_off_never_reaches_the_app():
    got = run(
        "const S = makeShell({haptics: false, scan: false, speech: false, shareIn: false, follow: false, computers: false});"
        "const win = { mfshell: S.shell };",
        "(async () => [await B.scan(), await B.follow('x'), await B.openComputers(), await B.startSpeech('', () => 0), S.calls])()",
    )
    off = {"ok": False, "error": "unsupported"}
    assert got == [off, off, off, off, []]


@needs_node
def test_speech_events_reach_the_caller_once_the_app_has_speech():
    got = run(
        "const S = makeShell({haptics: true, scan: true, speech: true, shareIn: false, follow: false, computers: true});"
        "const win = { mfshell: S.shell, navigator: { language: 'en-GB' } };",
        """(async () => {
          const words = [];
          const r = await B.startSpeech("", (t, f) => words.push([t, f]));
          S.listeners.speech.forEach((fn) => fn({ type: "speech", text: "tell api-auth", final: true }));
          return [r, S.calls, words];
        })()""",
    )
    assert got == [
        {"ok": True},
        [["speech.start", {"lang": "en-GB"}]],
        [["tell api-auth", True]],
    ]


# --------------------------------------------------------------------------- #
# Shared text: the manifest's share_target, or the app's share sheet
# --------------------------------------------------------------------------- #
@needs_node
def test_shared_text_from_the_address_and_from_the_app():
    got = run(
        "const win = {};",
        """[
          B.sharedFromSearch("?text=fix%20the%20login&url=https%3A%2F%2Fx.test%2Fa"),
          B.sharedFromSearch("?title=Bug&text=Bug%20in%20login"),
          B.sharedFromSearch("?layout=classic"),
          B.sharedFromItems(["one", { text: "two" }, { url: "https://x.test" }, { kind: "image" }]),
          B.withoutShared("https://h.test/m?text=a&layout=classic#x"),
          B.withoutShared("https://h.test/m?layout=classic"),
        ]""",
    )
    assert got == [
        "fix the login\nhttps://x.test/a",
        "Bug in login",
        "",
        {"text": "one\ntwo\nhttps://x.test", "skipped": 1},
        "/m?layout=classic#x",
        "",
    ]


# --------------------------------------------------------------------------- #
# "Open in the app": Safari on an iPhone only
# --------------------------------------------------------------------------- #
@needs_node
def test_the_open_in_the_app_banner_shows_only_in_safari_on_an_iphone():
    got = run(
        "const win = {};",
        """(() => {
          const safari = { navigator: { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1" }, matchMedia: () => ({ matches: false }) };
          const home = { navigator: { userAgent: safari.navigator.userAgent, standalone: true }, matchMedia: () => ({ matches: false }) };
          const ipad = { navigator: { userAgent: "Mozilla/5.0 (Macintosh)", platform: "MacIntel", maxTouchPoints: 5 }, matchMedia: () => ({ matches: false }) };
          const android = { navigator: { userAgent: "Mozilla/5.0 (Linux; Android 14) Chrome/120" }, matchMedia: () => ({ matches: false }) };
          const app = Object.assign({ mfshell: { kind: "ios", v: 1, caps: {} } }, safari);
          return [
            B.bannerWanted(safari, ""), B.bannerWanted(safari, "no"), B.bannerWanted(home, ""),
            B.bannerWanted(ipad, ""), B.bannerWanted(android, ""), B.bannerWanted(app, ""),
          ];
        })()""",
    )
    assert got == [True, False, False, True, False, False]


# --------------------------------------------------------------------------- #
# The page's wiring
# --------------------------------------------------------------------------- #
def test_the_page_links_the_manifest_and_loads_the_bridge():
    html = HTML.read_text()
    assert (
        '<link rel="manifest" href="/mobile.webmanifest" crossorigin="use-credentials" />'
        in html
    )
    assert '<script src="/mobile-bridge.js"></script>' in html
    assert '<script src="/mobile-computers.js"></script>' in html
    # Before mobile.js, which mounts them.
    assert html.index("/mobile-bridge.js") < html.index('<script src="/mobile.js">')


def test_the_manifest_installs_standalone_with_icons_and_a_share_target():
    m = json.loads(MANIFEST.read_text())
    assert (
        m["start_url"] == "/m" and m["scope"] == "/m" and m["display"] == "standalone"
    )
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for i in m["icons"]:
        assert (STATIC / i["src"].lstrip("/")).is_file(), i["src"]
    assert m["share_target"] == {
        "action": "/m",
        "method": "GET",
        "params": {"title": "title", "text": "text", "url": "url"},
    }


def test_an_answer_only_phone_may_load_the_manifest_icons_and_bridge():
    for path in (
        "/mobile.webmanifest",
        "/mobile-icon-192.png",
        "/mobile-icon-512.png",
        "/mobile-bridge.js",
        "/mobile-computers.js",
    ):
        assert phone_gate.answer_only_allowed("http", "GET", path), path


def test_yes_buzzes_success_a_failure_warns_and_a_swipe_taps_at_the_line():
    stack = STACK.read_text()
    work = WORK.read_text()
    for src in (stack, work):
        assert 'buzz(yf.yes && yf.yes.op === op ? "success" : "tap");' in src
        assert 'buzz("warning");' in src
    assert 'if (words) buzz("tap");' in stack


def test_dispatch_takes_shared_text_and_the_apps_dictation():
    src = DISPATCH.read_text()
    assert "prefill: prefill" in src
    assert 'B.can("speech")' in src
    # The page's own recognition stays the fallback.
    assert "function canSpeak() { return !!(appSpeech() || Recognizer()); }" in src
    mob = MOBILE.read_text()
    assert "window.MindFlockDispatch.prefill(text, note)" in mob


def test_text_from_the_app_goes_in_as_text_never_markup():
    for path in (STATIC / "mobile-bridge.js", STATIC / "mobile-computers.js"):
        code = re.sub(r"/\*.*?\*/|//[^\n]*", "", path.read_text(), flags=re.S)
        assert "innerHTML" not in code, path.name
        assert "insertAdjacentHTML" not in code, path.name
