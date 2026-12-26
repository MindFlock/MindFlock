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
  ``// sprite:begin`` and ``// sprite:end``.

The agent logos and the fonts need no stamp: the page links the shared files
(``/agents/<file>``, ``/fonts/<file>``, from ``frontend/public``).

Usage::

    python3 scripts/phone_shared.py           # check: exit 1 when a stamp is stale
    python3 scripts/phone_shared.py --write   # rewrite the stamps

``tests/unit/test_phone_shell.py`` runs the check. Stdlib only.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "frontend" / "src" / "styles" / "tokens.css"
SPRITE = ROOT / "frontend" / "src" / "icons" / "sprite.svg"
CSS = ROOT / "backend" / "web" / "static" / "mobile.css"
HOME_JS = ROOT / "backend" / "web" / "static" / "mobile-home.js"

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
    print("phone_shared: the phone's tokens and icons are current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
