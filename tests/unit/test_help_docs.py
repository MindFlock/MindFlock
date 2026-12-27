"""Help answers only from text written for people using MindFlock
(``core.help_docs``; newcomer judge 4, blocker 1).

The newcomer asked "what do the colours mean" and Help read them the rules
for whoever changes the screens (``docs/ui-rules.md`` §5: ``var(--accent-ink)``,
a test file's path). Written help, voice help and the voice assistant search
one index; only what ``help_docs.HELP_DOCS`` names goes into it, and every
doc under ``docs/`` must be named there, so a new doc is never served by
accident.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.web.core import help_ask as ha
from backend.web.core import help_docs as hd
from backend.web.core import voice_help as vh

DOCS = Path(__file__).resolve().parents[2] / "docs"


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv("MINDFLOCK_DOCS_DIR", raising=False)
    monkeypatch.setattr(vh, "_INDEX", None)
    ha._reset_for_tests()
    vh._CACHE.clear()
    yield
    ha._reset_for_tests()
    vh._CACHE.clear()


def _headings(doc: str) -> list:
    out = []
    fenced = False
    for line in (DOCS / doc).read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        m = None if fenced else re.match(r"^(#{2,6})\s+(.*?)\s*#*\s*$", line)
        if m:
            out.append(" ".join(m.group(2).split()).casefold())
    return out


# --- the list ---------------------------------------------------------------------
def test_every_doc_is_classified():
    on_disk = {p.name for p in DOCS.glob("*.md")}
    assert on_disk, DOCS
    missing = sorted(on_disk - set(hd.HELP_DOCS))
    assert missing == [], (
        "say in core/help_docs.py HELP_DOCS whether help may answer from these "
        "(ALL, a list of their sections for users, or NONE): %s" % missing
    )
    gone = sorted(set(hd.HELP_DOCS) - on_disk)
    assert gone == [], "HELP_DOCS names docs that are gone: %s" % gone


def test_every_listed_section_is_in_its_doc():
    for doc, rule in hd.HELP_DOCS.items():
        if isinstance(rule, str):
            assert rule == hd.ALL, (doc, rule)
            continue
        have = _headings(doc)
        for h in rule:
            if h == hd.INTRO:
                continue
            assert " ".join(h.split()).casefold() in have, (doc, h)


def test_every_served_doc_gives_help_something():
    idx = vh._index()
    served = {p.doc for p in idx.passages}
    for doc, rule in hd.HELP_DOCS.items():
        assert (doc in served) == bool(rule), doc


def test_nothing_served_names_a_source_file_or_a_css_token():
    pat = re.compile(r"[\w/.-]+\.(?:py|tsx?|css|js)\b|var\(--|--[a-z]+-ink")
    for p in vh._index().passages:
        assert not pat.search(p.text), (p.doc, p.headings, pat.findall(p.text))


def test_the_rules_for_builders_are_never_served():
    docs = {p.doc for p in vh._index().passages}
    for doc in ("ui-rules.md", "web-api.md", "development.md", "vocabulary.md"):
        assert doc not in docs
    # web-ui.md: the tour, never its reference
    heads = {
        p.headings[1]
        for p in vh._index().passages
        if p.doc == "web-ui.md" and len(p.headings) > 1
    }
    assert "Reference: how each screen is built" not in heads
    assert "Design system" not in heads and "Layout" not in heads


def test_a_builder_subsection_inside_a_served_section_is_left_out():
    assert hd.served("web-ui.md", ("Web UI guide", "Needs you"))
    assert not hd.served(
        "web-ui.md", ("Web UI guide", "Needs you", "As built: the cards")
    )
    assert not hd.served(
        "web-ui.md", ("Web UI guide", "Needs you", "`AnswerStrip.tsx`")
    )
    assert hd.served("web-ui.md", ("Web UI guide",))  # its opening
    assert not hd.served("flights.md", ("Routes", "Reference for developers and tests"))


def test_a_doc_nobody_classified_is_not_served(monkeypatch, tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "web-ui.md").write_text(
        "# Web UI guide\n\nThe zebra page.\n", encoding="utf-8"
    )
    (d / "brand-new.md").write_text("# New\n\nZebra zebra zebra.\n", encoding="utf-8")
    monkeypatch.setenv("MINDFLOCK_DOCS_DIR", str(d))
    assert {p.doc for p in vh._index().passages} == {"web-ui.md"}


# --- the colours ------------------------------------------------------------------
@pytest.mark.parametrize(
    "question",
    ["what do the colours mean", "What do the colors mean?", "what do the icons mean"],
)
def test_the_colours_question_gets_the_legend(question):
    hits = ha.search(question, 3)
    assert hits, question
    best = hits[0][1]
    assert best.doc == "web-ui.md"
    assert best.headings[-1] == "What the colours and icons mean"
    got = ha.answer(question)
    assert (
        got["found"] and got["source"]["heading"] == "What the colours and icons mean"
    )
    assert "Amber" in got["text"] and "var(" not in got["text"]


def test_voice_help_searches_the_same_text():
    hits = vh.search("what do the colours mean", 1)
    assert hits[0][1].headings[-1] == "What the colours and icons mean"
    assert all(
        p["doc"] != "ui-rules.md" for p in vh.passages("what do the colours mean")
    )


def test_the_legend_in_the_docs_names_every_state():
    """The docs' legend says what the app's About this page says: every
    state's word, from the words table."""
    import json

    words = json.loads(
        (DOCS.parent / "frontend/src/words/words.json").read_text(encoding="utf-8")
    )
    text = (DOCS / "web-ui.md").read_text(encoding="utf-8")
    sec = text[text.index("## What the colours and icons mean") :]
    sec = sec[: sec.index("\n## ", 5)]
    for st in words["states"]:
        assert "**%s:**" % st["word"] in sec, st["word"]


# --- what a newcomer asks ---------------------------------------------------------
NEWCOMER = [
    ("how do I connect GitHub", "Connect GitHub and your tracker"),
    ("how do I use it from my phone", "Your phone: the phone page and the iPhone app"),
    ("how do I stop everything", None),
    ("what is a route", None),
    ("how do I undo a close", "The window"),
    (
        "how do I move a session to another computer",
        "Your computers: adding one, and moving a session",
    ),
    ("why is my session asleep", None),
    ("how do I change the theme", "Light or dark, and themes"),
    (
        "how do I add another computer",
        "Your computers: adding one, and moving a session",
    ),
    ("how do I report a problem", "Help, and telling us about a problem"),
    ("what are the keyboard shortcuts", "Keys and keyboard shortcuts"),
    ("how do I connect jira", "Connect GitHub and your tracker"),
]


@pytest.mark.parametrize("question, heading", NEWCOMER)
def test_a_newcomers_question_finds_a_users_page(question, heading):
    hits = ha.search(question, 3)
    assert hits, question
    if heading:
        assert heading in [p.headings[-1] for _, p in hits], [
            (p.doc, p.headings[-1]) for _, p in hits
        ]
    for _, p in hits:
        assert hd.served(p.doc, p.headings)
