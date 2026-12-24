"""The card button words are ONE table (SPEC §6.2): the web UI's
``frontend/src/lib/buttonWords.ts`` and the server's
``backend/web/core/decisions.py`` (``GET /api/decisions``) say the same words
in every set, so a card reads the same on every surface."""

from __future__ import annotations

import re
from pathlib import Path

from backend.web.core import decisions

TS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "buttonWords.ts"


def _block(src: str, name: str) -> str:
    """The object literal assigned to ``export const <name>``."""
    m = re.search(r"export const %s\b[^=]*=\s*\{" % re.escape(name), src)
    assert m, name
    depth, i = 1, m.end()
    while depth:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.end() : i - 1]


def _pairs(body: str) -> dict:
    """``kind: { set: ["Yes", "No"], … }`` → {kind: {set: (yes, no)}}."""
    out: dict = {}
    for kind, inner in re.findall(r"(\w+):\s*\{([^{}]*)\}", body):
        out[kind] = {
            s: (y, n)
            for s, y, n in re.findall(r'(\w+):\s*\["([^"]*)",\s*"([^"]*)"\]', inner)
        }
    return out


def _strings(body: str) -> dict:
    return {k: v for k, v in re.findall(r'"?(\w*)"?:\s*"([^"]*)"', body)}


def test_the_set_table_is_the_servers():
    src = TS.read_text(encoding="utf-8")
    assert _pairs(_block(src, "BUTTON_WORDS")) == decisions.BUTTON_WORDS


def test_the_review_words_are_the_servers():
    src = TS.read_text(encoding="utf-8")
    assert (
        _strings(_block(src, "REVIEW_NOTHING_SHIPS")) == decisions.REVIEW_NOTHING_SHIPS
    )
    assert _strings(_block(src, "FAR_WORDS")) == decisions.FAR_WORDS


def test_the_sets_and_the_default_are_the_servers():
    src = TS.read_text(encoding="utf-8")
    sets = re.search(r"export const WORD_SETS[^=]*=\s*\[([^\]]*)\]", src)
    assert sets and tuple(re.findall(r'"(\w+)"', sets.group(1))) == decisions.WORD_SETS
    assert (
        'export const DEFAULT_WORD_SET: WordSet = "%s"' % decisions.DEFAULT_WORDS in src
    )
