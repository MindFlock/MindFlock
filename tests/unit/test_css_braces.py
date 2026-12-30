"""Every stylesheet of the page closes what it opens. The build concatenates
them into one style.css: one missing ``}`` turns every rule after it into a
nested rule of the unclosed one, in that file and in the next — Home's
first-start line drew with none of its own styles because home.css left
``.home-keep-problem {`` open."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "frontend" / "src"
SHEETS = sorted(ROOT.rglob("*.css"))


def _depth_errors(text: str) -> list:
    """Where the braces go wrong: a ``}`` with nothing open, or what is still
    open at the end (comments and strings skipped)."""
    text = re.sub(
        r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S
    )
    text = re.sub(
        r"\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'", lambda m: " " * len(m.group(0)), text
    )
    stack, errors = [], []
    for i, ch in enumerate(text):
        if ch == "{":
            stack.append(text.count("\n", 0, i) + 1)
        elif ch == "}":
            if not stack:
                errors.append(
                    "line %d: } closes nothing" % (text.count("\n", 0, i) + 1)
                )
            else:
                stack.pop()
    errors += ["line %d: { never closed" % n for n in stack]
    return errors


def test_there_are_stylesheets():
    assert len(SHEETS) > 50


@pytest.mark.parametrize("sheet", SHEETS, ids=lambda p: str(p.relative_to(ROOT)))
def test_braces_balance(sheet):
    assert _depth_errors(sheet.read_text(encoding="utf-8")) == []
