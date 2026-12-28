"""Settings say one short thing per row, in the screen's words (T-072).

Every setting's label is at most 6 words and its help one line of at most 80
characters that says what it does (SPEC §9.1). That holds for the registry
(``backend/config/settings_schema.py``: what search, Changed from default and
``mindflock settings`` show, notification rules included) and for every row a
Settings screen writes by hand (``frontend/src/components/settings``). Where a
screen row stands for a registry entry, both say the same label and help, so
search names a row the way the screen does (the registry follows the screen).
A label that changed keeps its old words as an alias, so search still finds
the row by them.

An exception is listed here, each with its reason.
"""

from __future__ import annotations

import glob
import os
import re

import pytest

from backend.config import settings_schema as R
from backend.web.addons import notify

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCREENS = os.path.join(ROOT, "frontend", "src", "components", "settings")

#: Registry ids allowed past the row grammar, each with why.
LONG_IN_REGISTRY: dict[str, str] = {}

#: (file under components/settings, label or help) allowed past the row
#: grammar on a screen, each with why.
LONG_ON_SCREEN: dict[tuple[str, str], str] = {}

#: (file, registry id): a screen row that may word a registry entry its own
#: way, each with why. Rows on a project's page are not listed: there a row
#: is one field of a per-project map (``Branches per project`` is drawn as
#: Base branch and PR base branch), so it never matches the map's words.
OWN_WORDS: dict[tuple[str, str], str] = {
    (
        "screens/Security.tsx",
        "general.serve_mode",
    ): "a summary of who may reach MindFlock, beside the access gate; the "
    "setting itself is changed in Your computers, under its own label",
    (
        "screens/Project.tsx",
        "repository.verify_repos",
    ): "one project's place on the list of repos checked after they ship: "
    "whether this project is on it, so it says so of the one project",
}

#: The labels 0.24 used for a row whose label changed, by registry id: search
#: must still find each by these words.
OLD_LABELS = {
    "prefs.break_on": "Take a break",
    "prefs.idle_flock": "Idle flock",
    "notifications.ntfy_server": "ntfy server",
    "notifications.ntfy_topic": "ntfy topic",
    "notifications.ntfy_token": "ntfy token",
    "voice.approve_dialogs": "Approve by voice",
    "voice.tts_voice": "Voice",
    "voice.assistant_talk": "How much it says back",
    "prefs.keymap": "Your shortcuts",
    "prefs.theme": "Mode",
    "general.auto_close_grace_minutes": "Close workers after",
    "repository.verify_repos": "Repos to verify",
    "repository.workspace_dir": "Folder for ticket copies",
    "repository.pr_base_branch": "Branch PRs go into",
    "cleanup.after_days": "Remove copies unused for",
    "peer.listen_port": "Invite port",
    "peer.egress_allow": "Extra sites shared agents reach",
    "peer.relay": "Relay",
    "peer.relay_url": "Your own relay",
    "general.serve_mode": "Who may open MindFlock",
    "general.max_live_agents": "Agents running at once",
}

_DEFAULT = re.compile(r" · Default: .*$")
_ROW = re.compile(r"<(\w*Row)\b((?:[^<>]|=>|\{[^{}]*\})*?)/?>", re.S)


def _attr(attrs: str, name: str):
    m = re.search(r"\b" + name + r'=(?:"([^"]*)"|\{"([^"]*)"\})', attrs)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def _screen_rows():
    """(file, registry id or None, label, help) of every hand-written row
    whose label or help is a plain string."""
    ids = {d.id for d in R.registry()}
    out = []
    for path in sorted(glob.glob(os.path.join(SCREENS, "**", "*.tsx"), recursive=True)):
        rel = os.path.relpath(path, SCREENS)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for m in _ROW.finditer(text):
            attrs = m.group(2)
            sid = _attr(attrs, "setting")
            if not sid and _attr(attrs, "group") and _attr(attrs, "field"):
                sid = _attr(attrs, "group") + "." + _attr(attrs, "field")
            if not sid and _attr(attrs, "id") in ids:
                sid = _attr(attrs, "id")
            out.append(
                (
                    rel,
                    sid if sid in ids else None,
                    _attr(attrs, "label"),
                    _attr(attrs, "help"),
                )
            )
    return out


def _grammar(label: str, help_: str) -> list[str]:
    why = []
    if len(label.split()) > 6:
        why.append("label over 6 words: %r" % label)
    if help_ is not None and (len(help_) > 80 or "\n" in help_):
        why.append("help over 80 characters: %r (%d)" % (help_, len(help_)))
    return why


@pytest.mark.parametrize("d", R.registry(), ids=lambda d: d.id)
def test_every_registry_entry_is_short(d):
    if d.id in LONG_IN_REGISTRY:
        return
    assert not _grammar(d.label, d.help), _grammar(d.label, d.help)
    assert d.help.strip(), d.id


def test_every_notification_rule_is_short():
    # The rules' words come from notify.py; the screen draws them as rows.
    for rule in notify.NOTIFY_RULES:
        assert not _grammar(rule["label"], rule.get("description", "")), rule["id"]


def test_the_exceptions_name_real_places_and_say_why():
    ids = {d.id for d in R.registry()}
    for rid, why in LONG_IN_REGISTRY.items():
        assert rid in ids and why.strip()
    for (rel, sid), why in OWN_WORDS.items():
        assert os.path.isfile(os.path.join(SCREENS, rel)) and sid in ids and why.strip()
    for (rel, _), why in LONG_ON_SCREEN.items():
        assert os.path.isfile(os.path.join(SCREENS, rel)) and why.strip()


def test_the_scan_sees_the_screens():
    rows = _screen_rows()
    assert len(rows) > 150
    assert len({sid for _, sid, _, _ in rows if sid}) > 60


def test_every_screen_row_is_short():
    bad = []
    for rel, _sid, label, help_ in _screen_rows():
        for text, why in (
            (label, _grammar(label or "", None)),
            (help_, _grammar("", help_)),
        ):
            if why and (rel, text) not in LONG_ON_SCREEN:
                bad.append("%s: %s" % (rel, why[0]))
    assert not bad, "\n".join(bad)


def test_a_screen_row_says_its_registry_entry_s_words():
    reg = {d.id: d for d in R.registry()}
    bad = []
    for rel, sid, label, help_ in _screen_rows():
        if not sid or reg[sid].section == "projects" or (rel, sid) in OWN_WORDS:
            continue
        d = reg[sid]
        if label is not None and label != d.label:
            bad.append("%s %s: screen %r, registry %r" % (rel, sid, label, d.label))
        if help_ is not None and help_ not in (d.help, _DEFAULT.sub("", d.help)):
            bad.append("%s %s: screen help %r, registry %r" % (rel, sid, help_, d.help))
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("rid", sorted(OLD_LABELS))
def test_search_still_finds_a_renamed_row_by_its_old_words(rid):
    d = R.get_def(rid)
    old = OLD_LABELS[rid].lower()
    assert old in [a.lower() for a in d.aliases] or old == d.label.lower(), (
        rid,
        d.aliases,
    )


def test_a_renamed_notification_rule_keeps_its_old_name_for_search():
    for rule in notify.NOTIFY_RULES:
        d = R.get_def("notifications.rule." + rule["id"])
        for was in rule.get("was", ()):
            assert was in d.aliases, (rule["id"], was)


def test_no_registry_card_is_one_no_screen_shows():
    # The registry's card is the line under a search hit ("Appearance ·
    # Sidebar"): it names a card the screen draws. "Layout" was one no
    # screen showed; its rows sit on Sidebar, Tile head, Bars and Optional
    # items now.
    cards = {(d.section, d.card) for d in R.registry()}
    assert ("appearance", "Layout") not in cards
    for rid, card in (
        ("prefs.hidden_bars", "Sidebar"),
        ("prefs.bar_order", "Sidebar"),
        ("prefs.pane_header", "Tile head"),
        ("ui.bars", "Bars"),
        ("ui.row_items", "Optional items"),
    ):
        assert R.get_def(rid).card == card
    with open(os.path.join(SCREENS, "screens", "Layout.tsx"), encoding="utf-8") as fh:
        layout = fh.read()
    for sid in ("prefs.hidden_bars", "prefs.bar_order", "prefs.pane_header", "ui.bars"):
        assert ('setting="%s"' % sid) in layout or (
            'data-setting="%s"' % sid
        ) in layout, sid
