"""Help names Settings pages as they are called now (newcomer judge N4).

Help › Ask how something works answers from the docs (core.help_ask over
every ``docs/*.md``, core.voice_help's index), in their own words. The
newcomer asked how to connect GitHub and was sent to "Settings →
Connections → GitHub", a page the Settings list does not have: Connections
is a part of Health now. So every Settings page a doc names must be one of
the Settings list's pages today, read from the list itself
(``frontend/src/components/settings/SettingsDialog.tsx``, ``SECTIONS``).
The links Help draws are checked against the same list in the frontend's
``helpPlaces.test.ts``.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
SETTINGS = ROOT / "frontend" / "src" / "components" / "settings" / "SettingsDialog.tsx"
NAV = SETTINGS.with_name("SettingsNav.tsx")

#: Another program's Settings, not MindFlock's: the phone's, Windows' and
#: macOS's own (file, the words after "Settings ").
NOT_OURS = {
    ("ios-bridge.md", "MindFlock"),
    ("ios-privacy.md", "About"),
    ("iphone.md", "MindFlock"),
    ("push-relay.md", "About"),
    ("desktop-update-test.md", "Apps"),
}

#: "Settings →" that is MindFlock's: not "System Settings →" (macOS) nor a
#: website's ("github.com → Settings →").
_NAMED = re.compile(
    r"(?<!System )(?<!→ )(?<!› )Settings\*{0,2} ?(?:→|›) ?\*{0,2}([^\n]{0,60})"
)


def pages() -> list:
    src = SETTINGS.read_text(encoding="utf-8")
    body = src[src.index("export const SECTIONS") :]
    body = body[: body.index("];")]
    out = re.findall(r'group: "[^"]+",\s*label: "([^"]+)"', body)
    # The group of one page per repo under them (SettingsNav: "Projects").
    if re.search(
        r'className="set-nav-group"[^>]*>\s*Projects\s*<',
        NAV.read_text(encoding="utf-8"),
    ):
        out.append("Projects")
    return out


def named(text: str):
    """Every ``(line, words after "Settings →")`` in ``text``, a line wrapped
    after the arrow read on. A config key after the arrow (`` `key` ``, the
    settings file's own name for it) or the palette's "Settings → …" names
    no page."""
    flat = re.sub(r"[ \t]*\n[ \t>]*", " ", text)
    for m in _NAMED.finditer(flat):
        words = m.group(1).lstrip("*_ ")
        if words[:1] in ("`", "…", "") or words.startswith("..."):
            continue
        yield text.count("\n", 0, _offset(text, m.start())) + 1, words


def _offset(text: str, flat_at: int) -> int:
    """Where ``flat_at`` (an offset into the text with its line breaks
    folded) falls in ``text``: close enough to name the line."""
    seen = 0
    for i, ch in enumerate(text):
        if seen >= flat_at:
            return i
        if ch != "\n":
            seen += 1
    return len(text)


def stale() -> list:
    known = sorted(pages(), key=len, reverse=True)
    out = []
    for doc in sorted(DOCS.glob("*.md")):
        for line, words in named(doc.read_text(encoding="utf-8")):
            if any(doc.name == f and words.startswith(w) for f, w in NOT_OURS):
                continue
            hit = next((p for p in known if words.startswith(p)), None)
            if hit is None or re.match(r"[A-Za-z]", words[len(hit) : len(hit) + 1]):
                out.append("%s:%d Settings → %s" % (doc.name, line, words[:40]))
    return out


def test_the_settings_list_is_read():
    got = pages()
    assert "Health" in got and "Projects & git" in got and len(got) >= 15


def test_every_settings_page_a_doc_names_is_one_the_list_has():
    assert stale() == []
