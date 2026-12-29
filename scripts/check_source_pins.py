#!/usr/bin/env python3
"""Inventory of the page tests that read the app's SOURCE TEXT.

Many page tests (``frontend/src/__tests__``) assert on the text of a source
file through ``sourceText.ts`` (``code("components/X.tsx")``, ``css(...)``)
instead of on what the code does. Some of those protect a real rule ("no
file uses a raw colour", "every button has a known class"): those are lints
and belong together. Most only pin how a line is written
(``expect(code(f)).toContain('page === "settings" ? ...')``): a harmless
rename breaks them while the app is fine, and a behaviour test (render the
component, call the function) would hold the same thing.

This script counts each kind per file so the move from pins to behaviour
can be planned and watched (docs/development.md, "Source-text page tests").
It never fails a build; ``--json`` gives the numbers to other tools.

Kinds of assertion, read from each ``expect(...)`` whose subject is source
text (a reader call, or a variable assigned from one):

* ``rule``: runs over every app file (``ALL_CODE``, ``ALL_CSS``,
  ``allCode()``, ``codeFilesWith``, ``filesWith``, a loop over ``SOURCES``):
  a lint;
* ``gone``: ``.not.toContain`` / ``.not.toMatch`` on one file: "X is gone";
* ``css``: a stylesheet's text (``css()``, ``cssRule()``, ``cssRules()``);
* ``line``: a code snippet (punctuation, JSX, an operator): pins how a line
  is written;
* ``words``: a plain-words snippet (UI text in the source).

Heuristic, by design: it reads text with regular expressions. A wrong kind
costs a line in a report, nothing else.

Usage::

    python3 scripts/check_source_pins.py            # table, worst files first
    python3 scripts/check_source_pins.py --json     # machine-readable
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "frontend" / "src" / "__tests__"

_READERS = (
    r"code|src|normCode|css|cssRule|cssRules|squash|norm|fn|blockFrom|"
    r"stripComments|dropComments|allCode|codeFilesWith|filesWith|cssFilesWith"
)
_ASSIGN = re.compile(
    r"\b(?:const|let)\s+(\w+)\s*=\s*(?:(?:"
    + _READERS
    + r")\(|ALL_CODE|ALL_CSS|SOURCES|SRC|CSS)"
)
_EXPECT = re.compile(
    r"expect\(\s*(.*?)\)\s*\.(not\.)?(toContain|toMatch|toBe|toEqual)\(\s*(.*)"
)
_RULE = re.compile(
    r"\b(ALL_CODE|ALL_CSS|allCode\(|codeFilesWith|filesWith|cssFilesWith|SOURCES|SRC\b|CSS\b)"
)
_CSS = re.compile(r"\b(css|cssRule|cssRules)\(")
_CODE_LIKE = re.compile(
    r"[(){}<>=;?]|=>|&&|\|\||\bclassName\b|\bconst\b|\breturn\b|\w\.\w"
)


def classify(text: str) -> dict[str, int]:
    """Counts of each kind of source-text assertion in one test file."""
    counts = {"rule": 0, "gone": 0, "css": 0, "line": 0, "words": 0}
    if "sourceText" not in text and "?raw" not in text:
        return counts
    tracked = set(_ASSIGN.findall(text))
    rule_vars = {
        m.group(1)
        for m in _ASSIGN.finditer(text)
        if _RULE.search(text[m.start() : text.find("\n", m.start())])
    }
    css_vars = {
        m.group(1)
        for m in _ASSIGN.finditer(text)
        if _CSS.search(text[m.start() : text.find("\n", m.start())])
    }
    loops_over_all = bool(
        re.search(
            r"for\s*\(\s*const\s+\[?\w+.*\bof\s+(Object\.\w+\()?(SOURCES|SRC|CSS|TS_FILES)",
            text,
        )
    )
    for m in _EXPECT.finditer(text):
        subject, negated, _matcher, arg = m.groups()
        head = re.match(r"\s*(\w+)", subject)
        name = head.group(1) if head else ""
        from_reader = (
            bool(re.match(r"\s*(" + _READERS + r")\(", subject)) or name in tracked
        )
        if not from_reader and not _RULE.search(subject):
            continue
        if (
            _RULE.search(subject)
            or name in rule_vars
            or (loops_over_all and name not in tracked)
        ):
            counts["rule"] += 1
        elif negated:
            counts["gone"] += 1
        elif _CSS.search(subject) or name in css_vars:
            counts["css"] += 1
        elif _CODE_LIKE.search(
            arg.split(")", 1)[0] if arg.startswith(("'", '"', "`")) else arg
        ):
            counts["line"] += 1
        else:
            counts["words"] += 1
    return counts


def inventory() -> dict[str, dict[str, int]]:
    out = {}
    for p in sorted(TESTS.rglob("*.test.ts")):
        c = classify(p.read_text(encoding="utf-8"))
        if any(c.values()):
            out[p.relative_to(ROOT).as_posix()] = c
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--top", type=int, default=40, help="files to list (table)")
    a = ap.parse_args(argv)
    inv = inventory()
    total = {
        k: sum(c[k] for c in inv.values())
        for k in ("rule", "gone", "css", "line", "words")
    }
    all_files = len(list(TESTS.rglob("*.test.ts")))
    if a.json:
        print(
            json.dumps(
                {"files": inv, "total": total, "test_files": all_files}, indent=1
            )
        )
        return 0
    print(f"{len(inv)} of {all_files} page-test files assert on source text")
    print("total: " + ", ".join(f"{k} {v}" for k, v in total.items()))
    only_pins = [f for f, c in inv.items() if c["rule"] == 0]
    print(f"files with no rule at all (only pins): {len(only_pins)}")
    print()
    print(f"{'file':60} {'rule':>5} {'gone':>5} {'css':>5} {'line':>5} {'words':>5}")
    rows = sorted(inv.items(), key=lambda kv: (-kv[1]["line"], kv[0]))
    for f, c in rows[: a.top]:
        name = f.replace("frontend/src/__tests__/", "")
        print(
            f"{name:60} {c['rule']:5} {c['gone']:5} {c['css']:5} {c['line']:5} {c['words']:5}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
