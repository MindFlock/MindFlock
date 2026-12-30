"""The ledger's checks catch what they promise to catch (tests/parity/checks.py)."""

from __future__ import annotations

import pytest

from tests.parity import checks


def _row(**kw):
    base = {
        "id": "V1",
        "area": "Views",
        "was": "Terminals view",
        "status": "works",
        "way": "Lower bar › Terminals",
        "where": ["frontend/src/lib/keymap.ts"],
        "walked": "code",
        "checks": [{"kind": "keymap", "id": "palette"}],
    }
    base.update(kw)
    return base


def test_a_sound_row_has_no_problems():
    assert checks.problems(_row()) == []


def test_two_rows_with_one_id_are_caught():
    assert checks.duplicates([_row(), _row(), _row(id="V2")]) == ["V1"]


def test_a_row_with_no_way_is_caught():
    assert "no way to it in 1.0" in checks.problems(_row(way="  "))


def test_a_gone_file_is_caught():
    found = checks.problems(_row(where=["frontend/src/lib/no_such_file.ts"]))
    assert any("is gone" in p for p in found)


@pytest.mark.parametrize(
    "check",
    [
        {"kind": "keymap", "id": "no-such-key"},
        {"kind": "action", "id": "noSuchVerb"},
        {"kind": "menu", "key": "no-such-row"},
        {"kind": "experiment", "id": "no-such-switch"},
        {"kind": "row_item", "id": "no-such-item"},
        {"kind": "bar_item", "id": "upper.no-such-item"},
        {"kind": "setting", "id": "general.no_such_setting"},
        {"kind": "mcp", "name": "no_such_tool"},
        {"kind": "cli", "command": "no-such-command"},
        {"kind": "api", "path": "/api/no-such-route", "method": "GET"},
        {"kind": "extension", "id": "no-such-extension"},
        {"kind": "word", "id": "no-such-word"},
        {
            "kind": "ident",
            "path": "frontend/src/components/TopBar.tsx",
            "name": "no-such-id",
        },
        {
            "kind": "symbol",
            "path": "frontend/src/components/TopBar.tsx",
            "name": "noSuchSymbol",
        },
        {
            "kind": "words",
            "path": "frontend/src/components/TopBar.tsx",
            "text": "No such words",
        },
        {"kind": "file", "path": "frontend/src/no/such/file.ts"},
    ],
    ids=lambda c: c["kind"],
)
def test_a_gone_thing_fails_its_check(check):
    assert not checks.run_check(check).ok


@pytest.mark.parametrize(
    "check",
    [
        {"kind": "keymap", "id": "palette"},
        {"kind": "action", "id": "commit"},
        {"kind": "menu", "key": "setup-log"},
        {"kind": "experiment", "id": "loops"},
        {"kind": "row_item", "id": "state-word"},
        {"kind": "bar_item", "id": "lower.projects.pages"},
        {"kind": "setting", "id": "general.session_search"},
        {"kind": "mcp", "name": "report_issue"},
        {"kind": "cli", "command": "hub ls"},
        {"kind": "api", "path": "/api/ports", "method": "GET"},
        {"kind": "extension", "id": "dbclient"},
        {"kind": "word", "id": "working"},
        {
            "kind": "ident",
            "path": "frontend/src/components/TopBar.tsx",
            "name": "shared",
        },
        {
            "kind": "symbol",
            "path": "frontend/src/components/TopBar.tsx",
            "name": "moreEntries",
        },
        {"kind": "file", "path": "frontend/src/components/TopBar.tsx"},
    ],
    ids=lambda c: c["kind"],
)
def test_a_real_thing_passes_its_check(check):
    assert checks.run_check(check).ok, checks.run_check(check).why


def test_left_out_needs_its_owner_decision():
    row = _row(status="left_out")
    assert any("owner decision" in p for p in checks.problems(row))
    assert checks.problems(dict(row, decision="OD-16: the bird leaves controls")) == []


def test_harder_needs_the_clicks_then_and_now():
    row = _row(status="harder")
    assert any("then and now" in p for p in checks.problems(row))
    assert checks.problems(dict(row, then="1 click", now="2 clicks")) == []


def test_missing_needs_where_spec_puts_it():
    row = _row(status="missing", way="", checks=[])
    assert any("SPEC" in p for p in checks.problems(row))
    assert checks.problems(dict(row, spec="§12.2(b) U5")) == []


def test_an_unknown_field_or_kind_is_caught():
    assert any("unknown fields" in p for p in checks.problems(_row(colour="red")))
    assert not checks.run_check({"kind": "vibes"}).ok
