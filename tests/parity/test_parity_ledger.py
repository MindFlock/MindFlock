"""Nothing from 0.24 is unreachable in 1.0 (SPEC §12.0, §12.2; T-169).

The ledger (``ledger.toml``) holds one row per user-facing thing 0.24 had.
These tests fail when:

* two rows share an id, or the ledger no longer has the audit's 465 rows;
* a row has no way to it in 1.0 (no click path, key or command);
* the file a row names is gone, or the real thing its check reads (a menu
  row's key, a bindable key, a setting, an MCP tool, a command, a route) is;
* a row left out on purpose does not name the owner decision that says so.

A row the walk found missing is a known gap, listed in docs/qa/1.0-parity.md:
it is an expected failure here (strict, so giving it a way without updating
the ledger fails too). Set ``MINDFLOCK_PARITY_STRICT=1`` to make every known
gap fail, as the release gate does.
"""

from __future__ import annotations

import os

import pytest

from tests.parity import checks

ROWS = checks.load()
STRICT = os.environ.get("MINDFLOCK_PARITY_STRICT", "") not in ("", "0")


def test_no_two_rows_share_an_id():
    assert checks.duplicates(ROWS) == []


def test_the_ledger_has_every_audit_item():
    assert len(ROWS) == checks.AUDIT_SIZE


def _param(row):
    marks = []
    if row.get("status") == "missing" and not STRICT:
        marks.append(
            pytest.mark.xfail(
                strict=True,
                reason="known gap: %s (SPEC %s)" % (row.get("was"), row.get("spec")),
            )
        )
    return pytest.param(row, id=row.get("id", "?"), marks=marks)


@pytest.mark.parametrize("row", [_param(r) for r in ROWS])
def test_row_has_a_way_that_is_still_there(row):
    found = checks.problems(row)
    if row.get("status") == "missing":
        found.insert(0, "missing in 1.0; SPEC says: %s" % row.get("spec"))
    assert found == [], "%s (%s): %s" % (row["id"], row.get("was"), "; ".join(found))


def test_every_check_kind_is_one_the_engine_reads():
    kinds = {c.get("kind") for r in ROWS for c in r.get("checks", []) or []}
    unknown = {
        k for k in kinds if checks.run_check({"kind": k}).why.startswith("unknown")
    }
    assert unknown == set()
