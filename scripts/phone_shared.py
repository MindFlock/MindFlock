#!/usr/bin/env python3
"""The phone page's share of the desktop's design files (T-090, SPEC §11).

The phone page (``backend/web/static/mobile*``) is hand-written and has no
build step, so it cannot import ``frontend/src``. Two things it must not hold
a copy of its own of:

* the 1.0 tokens: the ``:root`` and ``.light`` blocks of
  ``frontend/src/styles/tokens.css`` (the calm palette, type, space, radius),
  stamped into ``mobile.css`` between ``/* tokens:begin`` and
  ``/* tokens:end */`` as ``html.v1`` and ``html.v1.light`` (the 1.0 page;
  ``?layout=classic`` keeps 0.24's palette for its release);
* the icons it draws: the glyphs of :data:`ICONS` from
  ``frontend/src/icons/sprite.svg``, stamped into ``mobile-home.js`` between
  ``// sprite:begin`` and ``// sprite:end``;
* the answer guard: for half a second after what a place shows appears or
  becomes another question, a press takes nothing, and when it replaced one
  not answered there the place says so. Its numbers, its sentence and its
  prompt kinds are read from ``frontend/src/lib/askGuard.ts`` and
  ``frontend/src/lib/deckHold.ts``; the identity (``sameAsk``,
  ``nextShowing``, ``pressVerdict``) is deckHold's, written out in ES5 below
  (:data:`GUARD_JS`), and the same case table
  (``frontend/src/__tests__/answerGuardCases.json``) is run against both.
  Stamped between ``// guard:begin`` and ``// guard:end`` into every phone
  file that answers (:data:`GUARD_FILES`).

The agent logos and the fonts need no stamp: the page links the shared files
(``/agents/<file>``, ``/fonts/<file>``, from ``frontend/public``).

Usage::

    python3 scripts/phone_shared.py           # check: exit 1 when a stamp is stale
    python3 scripts/phone_shared.py --write   # rewrite the stamps

``tests/unit/test_phone_shell.py`` runs the check. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "frontend" / "src" / "styles" / "tokens.css"
SPRITE = ROOT / "frontend" / "src" / "icons" / "sprite.svg"
CSS = ROOT / "backend" / "web" / "static" / "mobile.css"
HOME_JS = ROOT / "backend" / "web" / "static" / "mobile-home.js"
ASK_GUARD = ROOT / "frontend" / "src" / "lib" / "askGuard.ts"
DECK_HOLD = ROOT / "frontend" / "src" / "lib" / "deckHold.ts"
STATIC = ROOT / "backend" / "web" / "static"

#: The phone files that answer a question, each with its own copy of the
#: guard (none of them can import another): the card stack, the session
#: page's card, the agent's keys under the terminal, and mobile.js (the ask
#: sheet).
GUARD_FILES = (
    STATIC / "mobile-stack.js",
    STATIC / "mobile-work.js",
    STATIC / "mobile-keys.js",
    STATIC / "mobile.js",
)

#: The glyphs the phone page draws, by sprite id.
ICONS = (
    "check",
    "chev-l",
    "chev-r",
    "idea",
    "mic",
    "more",
    "plus",
    "schedule",
    "send",
    "st-asks",
    "st-failed",
    "st-idle",
    "st-landed",
    "st-offline",
    "st-paused",
    "st-review",
    "st-waiting",
    "st-working",
    # The card on the stack (mobile-stack.js, T-091): its kind when it is
    # about no session, Look at, the two buttons, the overlap, the folds.
    "chev-d",
    "external",
    "k-account",
    "k-failed",
    "k-followup",
    "k-move",
    "k-paused",
    "k-permission",
    "k-plan",
    "k-question",
    "k-review",
    "k-ship",
    "k-stop",
    "merge",
    "push",
    "send-back",
    "x",
    # Dispatch's paperclip (mobile-dispatch.js, T-168): the desktop's
    # "Attach from Shared files" glyph.
    "shared",
    # The paper clip on Home's and New's attach buttons (u10).
    "attach",
    # The session page's full route line (mobile-work.js, T-092): a stop's
    # glyph by its kind (frontend/src/icons/names.ts "Route stops").
    "stop-add",
    "stop-agent",
    "stop-budget",
    "stop-call",
    "stop-checkpoint",
    "stop-checks",
    "stop-command",
    "stop-flown",
    "stop-join",
    "stop-judge",
    "stop-land",
    "stop-listen",
    "stop-loop",
    "stop-notify",
    "stop-other",
    "stop-preview",
    "stop-review",
    "stop-reviews",
    "stop-screenshot",
    "stop-session",
    "stop-ship",
    "stop-someone",
    "stop-split",
    "stop-sync",
    "stop-task",
    "stop-test",
    "stop-ticket",
    "stop-verify",
    "stop-wait",
    "stop-you",
)

CSS_BEGIN = "/* tokens:begin (scripts/phone_shared.py --write copies these from frontend/src/styles/tokens.css; do not edit) */\n"
CSS_END = "/* tokens:end */"
JS_BEGIN = "  // sprite:begin (scripts/phone_shared.py --write copies these from frontend/src/icons/sprite.svg; do not edit)\n"
JS_END = "  // sprite:end"


def _block(css: str, head: str) -> str:
    """The body of the rule whose selector list starts with ``head``."""
    at = css.index(head)
    start = css.index("{", at) + 1
    depth, i = 1, start
    while depth:
        c = css[i]
        depth += c == "{"
        depth -= c == "}"
        i += 1
    return css[start : i - 1].strip("\n")


def tokens_stamp() -> str:
    css = TOKENS.read_text(encoding="utf-8")
    root = _block(css, ":root,\n.theme-preview {")
    light = _block(css, ".light,\n.theme-preview[data-mode")
    return "".join(
        [
            CSS_BEGIN,
            "html.v1 {\n",
            root,
            "\n}\nhtml.v1.light {\n",
            light,
            "\n}\n",
            CSS_END,
        ]
    )


def glyphs() -> Dict[str, str]:
    svg = SPRITE.read_text(encoding="utf-8")
    out: Dict[str, str] = {}
    for m in re.finditer(
        r'<symbol id="([a-z0-9-]+)" viewBox="0 0 24 24">(.*?)</symbol>', svg, re.S
    ):
        out[m.group(1)] = m.group(2).strip()
    return out


def sprite_stamp() -> str:
    found = glyphs()
    missing = [i for i in ICONS if i not in found]
    if missing:
        raise SystemExit("phone_shared: not in sprite.svg: %s" % ", ".join(missing))
    lines = [JS_BEGIN, "  var GLYPHS = {\n"]
    for name in ICONS:
        body = found[name]
        if "'" in body or "\n" in body:
            raise SystemExit(
                "phone_shared: %s needs quoting this script does not do" % name
            )
        lines.append("    \"%s\": '%s',\n" % (name, body))
    lines.append("  };\n")
    lines.append(JS_END)
    return "".join(lines)


GUARD_BEGIN = "  // guard:begin (scripts/phone_shared.py --write copies this from frontend/src/lib/deckHold.ts; do not edit)\n"
GUARD_END = "  // guard:end"

#: deckHold's identity in ES5. ``%(...)s`` are filled from the desktop's
#: source (:func:`guard_values`).
GUARD_JS = """\
  // A press in the first ANSWER_GUARD_MS after the question shown appeared,
  // or became another one, takes nothing; when it replaced a question not
  // answered here, the place says CHANGED_NOW (the desktop's lib/deckHold).
  // A face: {key, title, kind, want, loading}; a Showing: {face, id, at,
  // changed}. Re-reading the same question keeps its clock.
  var ANSWER_GUARD_MS = %(ms)s;
  var CHANGED_NOW = %(now)s;
  var CHANGED_SIGN_MS = %(sign_ms)s;
  var GUARD_PROMPT_KINDS = %(kinds)s;
  var NOTHING_SHOWN = { face: null, id: "", at: 0, changed: false };
  function guardNumbered(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") >= 0; }
  function guardOldKey(k) { return String(k).indexOf("ask:") === 0 && String(k).indexOf("#") < 0; }
  function sameAsk(was, now, ids) {
    ids = ids || {};
    if (was.key === now.key) return true;
    if (!was.title || was.title !== now.title) return false;
    if (was.loading && GUARD_PROMPT_KINDS.indexOf(now.kind) >= 0) return true;
    if (ids.was && ids.was === ids.now) return true;
    if (was.kind !== now.kind) return false;
    if (guardNumbered(was.key) && guardNumbered(now.key)) return false;
    if (guardOldKey(was.key) !== guardOldKey(now.key) && !was.want) return false;
    return (was.want || "") === (now.want || "");
  }
  function nextShowing(prev, face, o) {
    o = o || {};
    if (!face) return prev.face ? NOTHING_SHOWN : prev;
    if (prev.face && sameAsk(prev.face, face, { was: prev.id, now: o.id })) return { face: face, id: o.id, at: prev.at, changed: prev.changed };
    var changed = !!prev.face && !(o.acted && o.acted(prev.face.key));
    return { face: face, id: o.id, at: o.now != null ? o.now : Date.now(), changed: changed };
  }
  function pressVerdict(s, now) {
    if (!s.face) return "settling";
    if ((now != null ? now : Date.now()) - s.at >= ANSWER_GUARD_MS) return "take";
    return s.changed ? "changed" : "settling";
  }
  // A card of GET /api/decisions as the guard knows it (the desktop's corner
  // card agrees): its id names the ask, so another question is another id;
  // a prompt not read yet (`unreadable`) that is read now is the same one.
  function guardCardFace(c) {
    if (!c) return null;
    return { key: String(c.id || ""), title: String((c.session && c.session.title) || ""), kind: String(c.kind || ""), want: String(c.headline || ""), loading: !!c.unreadable };
  }
  // A dialog read from the screen (GET /dialog, /keys) as the guard knows
  // it: the ask's number when the server gave one, else its id; its words.
  function guardDialogFace(title, d) {
    if (!d) return null;
    var n = d.seq;
    return { key: "ask:" + title + (n !== undefined && n !== null ? "#" + n : "@" + (d.id || "")), title: title, kind: "permission", want: [d.question || "", d.command || ""].join("\\n") };
  }
"""


def guard_values() -> Dict[str, str]:
    """The guard's numbers, sentence and prompt kinds, from the desktop."""
    ask = ASK_GUARD.read_text(encoding="utf-8")
    deck = DECK_HOLD.read_text(encoding="utf-8")

    def one(src: str, pat: str, name: str) -> str:
        m = re.search(pat, src)
        if not m:
            raise SystemExit("phone_shared: %s not found" % name)
        return m.group(1)

    kinds = one(deck, r"PROMPT_KINDS[^=]*= new Set\((\[[^\]]*\])\)", "PROMPT_KINDS")
    return {
        "ms": one(ask, r"export const ANSWER_GUARD_MS = (\d+);", "ANSWER_GUARD_MS"),
        "now": one(deck, r'export const CHANGED_NOW = ("[^"]*");', "CHANGED_NOW"),
        "sign_ms": one(
            deck, r"export const CHANGED_SIGN_MS = (\d+);", "CHANGED_SIGN_MS"
        ),
        "kinds": json.dumps(json.loads(kinds)),
    }


def guard_stamp() -> str:
    return GUARD_BEGIN + GUARD_JS % guard_values() + GUARD_END


def _swap(text: str, begin: str, end: str, stamp: str, where: Path) -> str:
    b = text.find(begin)
    e = text.find(end, b)
    if b < 0 or e < 0:
        raise SystemExit(
            "phone_shared: no stamp markers in %s" % where.relative_to(ROOT)
        )
    return text[:b] + stamp + text[e + len(end) :]


def plan() -> List[Tuple[Path, str, str]]:
    """``[(file, current text, wanted text)]``."""
    out = []
    css = CSS.read_text(encoding="utf-8")
    out.append((CSS, css, _swap(css, CSS_BEGIN, CSS_END, tokens_stamp(), CSS)))
    js = HOME_JS.read_text(encoding="utf-8")
    out.append((HOME_JS, js, _swap(js, JS_BEGIN, JS_END, sprite_stamp(), HOME_JS)))
    guard = guard_stamp()
    for p in GUARD_FILES:
        t = p.read_text(encoding="utf-8")
        out.append((p, t, _swap(t, GUARD_BEGIN, GUARD_END, guard, p)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--write", action="store_true", help="rewrite the stamps")
    args = ap.parse_args(argv)
    stale = [(p, want) for p, have, want in plan() if have != want]
    if args.write:
        for p, want in stale:
            p.write_text(want, encoding="utf-8")
            print("phone_shared: wrote %s" % p.relative_to(ROOT))
        return 0
    if stale:
        for p, _ in stale:
            print(
                "phone_shared: %s is stale; run python3 scripts/phone_shared.py --write"
                % p.relative_to(ROOT)
            )
        return 1
    print("phone_shared: the phone's tokens, icons and answer guard are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
