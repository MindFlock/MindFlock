"""The New box splits its lines into tasks by the Dispatch engine's own rule
(prompt_router._blocks). The web client mirrors that rule
(frontend/src/components/work/ManyLines.tsx: lineBlocks); both run the same
table of cases, frontend/src/__tests__/fixtures/line_blocks.json, so the two
can never drift apart (manyLines.test.ts runs it through the mirror)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.web.core.prompt_router import _blocks

CASES = json.loads(
    (
        Path(__file__).resolve().parents[2]
        / "frontend/src/__tests__/fixtures/line_blocks.json"
    ).read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_engine_groups_each_case_as_the_table_says(case):
    assert _blocks(case["text"]) == case["groups"]


def test_the_table_covers_code_lists_and_plain_lines():
    names = {c["name"] for c in CASES}
    assert {
        "three typed lines",
        "a fenced block stays with its line",
        "a list after a colon",
        "a 12-line prompt with a code block",
    } <= names
