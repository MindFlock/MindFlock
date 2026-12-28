"""T-171: the one table of words (frontend/src/words/words.json).

* backend/words.py is the table's copy, and reads a row's state the way the
  sidebar does: every row of frontend/src/words/states.fixture.json gives the
  id the fixture names (vitest checks the sidebar against the same file).
* scripts/check_words.py keeps the copies current (CI) and lints for strays:
  it fails on a banned word such as "Retry" added to a button.
* Changing a word in the JSON and running the script changes the CLI's word,
  the phone's stamped words and the docs together.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from backend import words

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / "frontend" / "src" / "words" / "words.json"
FIXTURE = ROOT / "frontend" / "src" / "words" / "states.fixture.json"


def _script():
    spec = importlib.util.spec_from_file_location(
        "check_words", ROOT / "scripts" / "check_words.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


CW = _script()


# --- the copy -----------------------------------------------------------------
def test_backend_words_is_the_tables_copy():
    assert words.TABLE == json.loads(TABLE.read_text(encoding="utf-8"))
    assert words.state_word("offline") == "Agent closed"
    assert words.state_cli("offline") == "closed"
    assert words.action_word("run-again") == "Run it again"
    assert all(s["cli"] != "running" for s in words.STATES.values())


def test_the_tree_is_current_and_lint_clean(capsys):
    """What CI runs: the copies match the JSON and no new strays."""
    assert CW.main(["-q"]) == 0, capsys.readouterr().err


# --- reading a row --------------------------------------------------------------
_ROWS = json.loads(FIXTURE.read_text(encoding="utf-8"))["rows"]


def test_the_fixture_covers_every_state_with_15_sessions_or_more():
    assert len(_ROWS) >= 15
    assert {r["expect"] for r in _ROWS} == set(words.STATES)


@pytest.mark.parametrize("case", _ROWS, ids=[r["row"]["title"] for r in _ROWS])
def test_the_cli_reads_each_row_as_the_sidebar_does(case):
    rs = words.row_status(case["row"])
    assert rs["state"] == case["expect"]
    if case.get("line"):
        assert rs["needs_you"] and rs["line"] == case["line"]


def test_since_and_the_one_count():
    assert words.since_text(0) == ""
    assert words.since_text(1000, now=1030) == "30 s"
    assert words.since_text(1000, now=1000 + 12 * 60) == "12 min"
    assert words.since_text(1000, now=1000 + 3 * 3600) == "3 h"
    assert words.since_text(1000, now=1000 + 2 * 86400) == "2 d"
    groups = words.groups_of_bands(
        {"blocked": 5, "trouble": 3, "to_check": 3, "yours": 1}
    )
    assert words.count_line(groups) == (
        "12 need you: 5 waiting · 3 stopped · 3 to check · 1 from your list"
    )
    assert words.count_line(words.groups_of_bands({"to_check": 1})) == (
        "1 needs you: 1 to check"
    )
    assert words.count_line({}) == "Nothing needs you"
    by_rows = words.groups_of_rows([c["row"] for c in _ROWS])
    # ready, verify-you, and one asleep with work to check (judge 9, finding 3)
    assert by_rows["check"] == 3 and by_rows["yours"] == 0
    assert by_rows["waiting"] == 4  # three that ask, one paused at a halt point


# --- the lint and the copies, on a scratch tree ---------------------------------
def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "frontend" / "src" / "words").mkdir(parents=True)
    (root / "frontend" / "src" / "components").mkdir()
    (root / "backend" / "web" / "static").mkdir(parents=True)
    (root / "docs").mkdir()
    shutil.copy(TABLE, root / "frontend" / "src" / "words" / "words.json")
    shutil.copy(ROOT / "backend" / "words.py", root / "backend" / "words.py")
    shutil.copy(ROOT / "docs" / "vocabulary.md", root / "docs" / "vocabulary.md")
    (root / "frontend" / "src" / "components" / "Card.tsx").write_text(
        'export const Card = () => <button className="mf-btn">Run it again</button>;\n'
    )
    (root / "backend" / "web" / "static" / "mobile.js").write_text(
        'var CHIP = { offline: "Agent closed" /*w:state.offline*/ };\n'
    )
    (root / "backend" / "cli.py").write_text('print("done")\n')
    return root


def _run(root: Path, *args: str) -> int:
    return CW.main(["--root", str(root), "-q", *args])


def test_the_lint_fails_a_button_that_says_retry(tmp_path, capsys):
    root = _tree(tmp_path)
    assert _run(root) == 0, capsys.readouterr().err
    card = root / "frontend" / "src" / "components" / "Card.tsx"
    card.write_text(
        card.read_text() + "export const Again = () => <button>Retry</button>;\n"
    )
    assert _run(root) == 1
    err = capsys.readouterr().err
    assert "frontend/src/components/Card.tsx:2" in err
    assert '"Retry" is not a word of the table: say "Run it again"' in err


@pytest.mark.parametrize(
    "where, text",
    [
        ("frontend/src/components/Tip.tsx", 'export const t = { title: "Retry" };\n'),
        ("frontend/src/components/Tip.tsx", "export const t = `Retry ${n}`;\n"),
        ("backend/web/static/mobile-x.js", 'btn.textContent = "Retry";\n'),
        ("backend/cli.py", 'print("Retry with --yes")\n'),
    ],
)
def test_the_lint_reads_strings_templates_the_phone_and_the_cli(
    tmp_path, capsys, where, text
):
    root = _tree(tmp_path)
    (root / where).write_text(text)
    assert _run(root) == 1
    assert "Retry" in capsys.readouterr().err


def test_the_lint_skips_comments_ids_and_identifiers(tmp_path, capsys):
    root = _tree(tmp_path)
    (root / "frontend" / "src" / "components" / "Ok.tsx").write_text(
        "// Retry used to be the word here\n"
        "/* Halted, Retry */\n"
        'const onRetry = () => api("/api/retry");\n'
        'export const Ok = () => <span id="conn-elapsed" className="halted">x</span>;\n'
    )
    assert _run(root) == 0, capsys.readouterr().err


def test_a_state_word_written_out_fails_until_looked_up(tmp_path, capsys):
    root = _tree(tmp_path)
    chip = root / "frontend" / "src" / "components" / "Chip.tsx"
    chip.write_text('export const label = "Agent closed";\n')
    assert _run(root) == 1
    assert "is a state's word" in capsys.readouterr().err
    chip.write_text('export const label = stateWord("offline");\n')
    assert _run(root) == 0


@pytest.mark.parametrize(
    "where, text, form",
    [
        # The judge's finding 4: the Canvas head said "Sleeping" over a stop
        # that said "Asleep", and "Waiting on limit" / "Waiting for a free
        # agent slot" where the table says Waits.
        ("frontend/src/lib/x.ts", 'export const L = "Sleeping";\n', "Sleeping"),
        ("frontend/src/lib/x.ts", 'export const L = "Waiting on limit";\n', "Waiting"),
        (
            "frontend/src/lib/x.ts",
            "export const L = `Waiting for a free agent slot`;\n",
            "Waiting",
        ),
        (
            "backend/web/static/mobile-x.js",
            'group(list, "Waiting to start", rows);\n',
            "Waiting",
        ),
        ("backend/cli.py", 'print("Sleeping")\n', "Sleeping"),
    ],
)
def test_a_state_word_written_by_hand_fails(tmp_path, capsys, where, text, form):
    root = _tree(tmp_path)
    (root / where).parent.mkdir(parents=True, exist_ok=True)
    (root / where).write_text(text)
    assert _run(root) == 1
    err = capsys.readouterr().err
    assert '"%s" is the state' % form in err and where in err


def test_the_tables_word_then_why_passes(tmp_path, capsys):
    root = _tree(tmp_path)
    (root / "frontend" / "src" / "lib").mkdir(exist_ok=True)
    (root / "frontend" / "src" / "lib" / "ok.ts").write_text(
        'export const a = waitWord("limit");\n'
        'export const b = "Waits · free slot" /*w:wait.slot*/;\n'
        'export const c = "Waiting on you";\n'  # a group's word
        'export const d = "Waiting its turn, the agent starts when the workers before it finish.";\n'
    )
    assert _run(root) == 0, capsys.readouterr().err


def test_the_wait_and_pressure_words_come_from_the_table():
    assert words.wait_word("limit") == "Waits · account limit"
    assert words.wait_word("slot") == "Waits · free slot"
    assert words.pressure_word("memory") == "Memory tight"
    # One word for waiting its turn (judge 2 D7): the wait's own word.
    assert CW.lookup(CW.load_table(ROOT), "wait", "turn", None) == "Waits its turn"
    assert words.wait_word("queue") == "Waits its turn"
    assert words.wait_turn_word(2) == "Waits its turn · 2 ahead"
    assert words.wait_turn_word(0) == "Waits its turn"
    # Short enough for a Canvas lane head (judge finding 4).
    for w in words.WAITS:
        assert len(words.wait_word(w)) <= 24, w


def test_the_baseline_holds_old_strays_and_fails_new_ones(tmp_path, capsys):
    root = _tree(tmp_path)
    old = root / "frontend" / "src" / "components" / "Old.tsx"
    old.write_text('export const a = "Retry";\n')
    assert _run(root, "--update-baseline") == 0
    assert _run(root) == 0
    old.write_text('export const a = "Retry";\nexport const b = "Retry";\n')
    assert _run(root) == 1
    assert "(2 here, 1 allowed)" in capsys.readouterr().err


def test_changing_a_word_moves_the_cli_the_phone_and_the_docs_together(
    tmp_path, capsys
):
    root = _tree(tmp_path)
    path = root / "frontend" / "src" / "words" / "words.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    for s in table["states"]:
        if s["id"] == "offline":
            s["word"] = "Agent stopped"
    path.write_text(json.dumps(table, indent=2, ensure_ascii=False))
    assert _run(root) == 1  # the copies are stale until written
    assert "out of step" in capsys.readouterr().err
    assert _run(root, "--write") == 0
    assert _run(root) == 0, capsys.readouterr().err
    phone = (root / "backend" / "web" / "static" / "mobile.js").read_text()
    assert '"Agent stopped" /*w:state.offline*/' in phone
    docs = (root / "docs" / "vocabulary.md").read_text()
    assert "| `offline` | Agent stopped | `closed` |" in docs
    spec = importlib.util.spec_from_file_location(
        "words_copy", root / "backend" / "words.py"
    )
    copy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copy)
    assert copy.state_word("offline") == "Agent stopped"


def test_a_broken_table_is_refused(tmp_path, capsys):
    root = _tree(tmp_path)
    path = root / "frontend" / "src" / "words" / "words.json"
    table = json.loads(path.read_text(encoding="utf-8"))
    table["states"][0]["cli"] = "running"
    path.write_text(json.dumps(table))
    assert _run(root) == 1
    assert "never says running" in capsys.readouterr().err


@pytest.mark.parametrize(
    "text, word",
    [
        ('export const t = "Open Your devices";\n', "Your devices"),
        ('export const t = "This device";\n', "This device"),
        ('export const t = "Join your devices";\n', "your devices"),
        ('export const t = "Runs on another device";\n', "another device"),
        ('export const t = "Shown on your other devices";\n', "your other devices"),
        ('export const t = "Add to my devices…";\n', "my devices"),
        ('export const t = "one list on every device";\n', "every device"),
        ('export const g = { label: "Devices & people" };\n', "Devices & people"),
    ],
)
def test_a_persons_machine_is_a_computer(tmp_path, capsys, text, word):
    """vocabulary.md: a machine that runs sessions is a computer."""
    root = _tree(tmp_path)
    (root / "frontend" / "src" / "components" / "Where.tsx").write_text(text)
    assert _run(root) == 1
    assert '"%s" is not a word of the table' % word in capsys.readouterr().err


def test_the_cli_metavar_is_computer(tmp_path, capsys):
    root = _tree(tmp_path)
    (root / "backend" / "cli.py").write_text(
        'p.add_argument("device", metavar="DEVICE")\n'
    )
    assert _run(root) == 1
    assert '"DEVICE" is not a word of the table: say "COMPUTER"' in (
        capsys.readouterr().err
    )
    (root / "backend" / "cli.py").write_text(
        'p.add_argument("device", metavar="COMPUTER")\n'
        'print("mindflock devices join COMPUTER CODE")\n'
    )
    assert _run(root) == 0, capsys.readouterr().err


def test_an_old_word_stays_findable_in_search_and_nowhere_else(tmp_path, capsys):
    """Settings search keeps "your devices" as a term (marked /*w:old*/); the
    mark is refused anywhere a person reads the string."""
    root = _tree(tmp_path)
    palette = root / "frontend" / "src" / "components" / "palette"
    palette.mkdir(parents=True)
    search = palette / "settingsSearch.ts"
    search.write_text('export const terms = ["computers", "your devices"];\n')
    assert _run(root) == 1
    assert "your devices" in capsys.readouterr().err
    search.write_text('export const terms = ["computers", "your devices" /*w:old*/];\n')
    assert _run(root) == 0, capsys.readouterr().err
    label = root / "frontend" / "src" / "components" / "Label.tsx"
    label.write_text('export const l = "Your devices" /*w:old*/;\n')
    assert _run(root) == 1
    err = capsys.readouterr().err
    assert "frontend/src/components/Label.tsx:1" in err
    assert "/*w:old*/ keeps an old word for search only" in err


def test_the_tree_has_no_persons_device_left_in_the_new_rules():
    """The repository itself: every new "device" phrase is gone from the UI,
    the phone and the CLI, with no baseline allowance for it."""
    base = json.loads(
        (ROOT / "frontend" / "src" / "words" / "lint-baseline.json").read_text()
    )["counts"]
    new = {
        "not:your devices",
        "not:add a device",
        "not:another device",
        "not:your other devices",
        "not:my devices",
        "not:My devices",
        "not:every device",
        "not:each device",
        "not:device name",
        "not:Devices & people",
        "not:DEVICE",
        "not:Your devices",
        "not:Add a device",
    }
    allowed = {(f, r) for f, rules in base.items() for r in rules if r in new}
    assert allowed == set()


def test_the_phone_desktop_fixture_has_a_card_of_every_kind_the_server_makes():
    """frontend/src/words/parity.fixture.json feeds one card of each kind to
    the desktop's and the phone's headline (vitest phoneDesktopParity): a
    kind the server learns to make joins it, or this fails."""
    from backend.web.core import card_answer, decisions

    made = set(decisions.GLYPHS) | set(card_answer.RELAY_KIND)
    for kinds in decisions.GAP_KINDS.values():
        made |= set(kinds or ())
    fx = json.loads(
        (ROOT / "frontend" / "src" / "words" / "parity.fixture.json").read_text()
    )
    have = {c["kind"] for c in fx["cards"]}
    assert made <= have, sorted(made - have)
    bands = {g["band"] for g in words.GROUPS.values()}
    assert all(c["band"] in bands for c in fx["cards"])


def test_a_review_with_no_summary_asks_the_webs_question():
    """The better of the two texts (judge finding 3): with no summary and no
    report, the server's review headline is the web's own question, which
    the desktop now prints from the server; with a summary, the summary (the
    approved check card's headline)."""
    from backend.web.core import decisions as D

    now = 1798315000.0
    row = {
        "title": "notes",
        "repo": "/src/acme",
        "branch": "feat/notes",
        "provider": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": now - 300,
    }
    rv = {
        "id": "c1",
        "session": "notes",
        "title": "Draft the 1.4 release notes",
        "branch": "feat/notes",
        "base": "main",
        "finished_at": now - 60,
    }
    (card,) = D.build([row], [], now=now, reviews=[rv])
    assert (
        card["headline"]
        == "Finished: Draft the 1.4 release notes — does it look right?"
    )
    (card,) = D.build(
        [row],
        [],
        now=now,
        reviews=[dict(rv, summary="Drafted the 1.4.0 release notes.")],
    )
    assert card["headline"] == "Drafted the 1.4.0 release notes."
