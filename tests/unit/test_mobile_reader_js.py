"""The reader's rows from the structured transcript (backend/web/static/mobile-reader.js), under node.

The fixture is a /conversation answer in the shape core/transcript_blocks.py
serves (docs/web-api.md "Structured transcript"): it pins what the phone
draws from it, and the incremental merge by offset.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
READER = ROOT / "backend" / "web" / "static" / "mobile-reader.js"
HTML = ROOT / "backend" / "web" / "static" / "mobile.html"
JS = ROOT / "backend" / "web" / "static" / "mobile.js"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)

BLOCKS = [
    {"kind": "user", "offset": 0, "ts": 1, "text": "fix the login bug"},
    {"kind": "assistant", "offset": 100, "ts": 2, "text": "Let me look."},
    {
        "kind": "tool_call",
        "offset": 200,
        "ts": 3,
        "id": "t1",
        "tool": "Bash",
        "summary": "pytest -q tests/test_login.py",
    },
    {
        "kind": "tool_result",
        "offset": 300,
        "ts": 4,
        "id": "t1",
        "is_error": True,
        "summary": "1 failed",
        "chars": 900,
    },
    {
        "kind": "tool_call",
        "offset": 400,
        "ts": 5,
        "id": "t2",
        "tool": "Edit",
        "summary": "src/login.py",
    },
    {
        "kind": "edit",
        "offset": 400,
        "ts": 5,
        "id": "t2",
        "tool": "Edit",
        "path": "src/login.py",
        "hunks": [
            {
                "old_start": 3,
                "old_lines": 1,
                "new_start": 3,
                "new_lines": 1,
                "lines": [
                    " def login(u):",
                    "-    return u.ok",
                    "+    return u.ok and u.active",
                ],
            }
        ],
    },
    {
        "kind": "todo",
        "offset": 500,
        "ts": 6,
        "id": "t3",
        "items": [
            {"text": "Find the bug", "status": "completed"},
            {"text": "Run the tests", "status": "in_progress"},
        ],
    },
    {
        "kind": "tool_result",
        "offset": 600,
        "ts": 7,
        "id": "t2",
        "is_error": False,
        "summary": "ok",
        "chars": 2,
    },
    {
        "kind": "assistant",
        "offset": 700,
        "ts": 8,
        "text": "Fixed: inactive users can no longer log in.",
    },
    {"kind": "user", "offset": 800, "ts": 9, "text": "now the docs", "queued": True},
    {
        "kind": "tool_call",
        "offset": 900,
        "ts": 10,
        "id": "t4",
        "tool": "Read",
        "summary": "README.md",
    },
]


def run(expr: str):
    code = (
        f"const R = require({json.dumps(str(READER))});\n"
        f"const B = {json.dumps(BLOCKS)};\n"
        f"process.stdout.write(JSON.stringify(({expr})));"
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def shape(rows):
    return [(r["type"], r.get("summary") or r.get("text") or "") for r in rows]


def test_a_finished_turn_is_its_question_one_work_row_its_checklist_and_its_answer():
    rows = run("R.rows(B, false)")
    assert shape(rows) == [
        ("you", "fix the login bug"),
        ("work", "2 steps · 1 file edited · 1 failed"),
        ("checklist", ""),
        ("answer", "Fixed: inactive users can no longer log in."),
        ("you", "now the docs"),
        ("work", "1 step"),
    ]
    work = rows[1]["items"]
    # The note said between steps stays inside the work row; the edit
    # replaced its own tool call (one item, not two).
    assert [i["type"] for i in work] == ["note", "call", "edit"]
    assert work[1]["error"] is True and work[1]["result"] == "1 failed"
    assert work[2]["path"] == "src/login.py"
    assert rows[2]["items"][1]["status"] == "in_progress"
    assert rows[4]["queued"] is True


def test_the_newest_turn_while_working_shows_each_run_as_it_comes():
    blocks = BLOCKS[:5]
    rows = run(f"R.rows({json.dumps(blocks)}, true)")
    assert shape(rows) == [
        ("you", "fix the login bug"),
        ("answer", "Let me look."),
        ("work", "2 steps · 1 failed"),
    ]
    assert rows[2]["live"] is True


def test_a_reply_before_any_message_and_an_empty_conversation():
    assert shape(
        run('R.rows([{kind: "assistant", offset: 0, text: "hi"}], false)')
    ) == [("answer", "hi")]
    assert run("R.rows([], false)") == []


def test_merge_appends_by_offset_and_starts_over_on_a_new_conversation():
    st = run(
        'R.merge(R.merge(null, {conversation_id: "c1", offset: 450, blocks: B.slice(0, 6), more: true, provider: "claude"}),'
        ' {conversation_id: "c1", offset: 1000, blocks: B.slice(5), provider: "claude"})'
    )
    assert (
        len(st["blocks"]) == len(BLOCKS) and st["offset"] == 1000 and st["cid"] == "c1"
    )
    again = run(
        'R.merge(R.merge(null, {conversation_id: "c1", offset: 450, blocks: B.slice(0, 6), provider: "claude"}),'
        ' {conversation_id: "c2", offset: 10, blocks: [B[0]], provider: "claude", reset: true})'
    )
    assert len(again["blocks"]) == 1 and again["cid"] == "c2"
    # A non-answer leaves the state as it was.
    assert run("R.merge(R.start(), null)") == run("R.start()")


def test_diffs_are_capped_and_counted():
    hunk = {"lines": ["+x%d" % i for i in range(50)]}
    d = run(f"R.diffLines([{json.dumps(hunk)}], 40)")
    assert len(d["lines"]) == 40 and d["dropped"] == 10
    assert run(f"R.diffCounts([{json.dumps(BLOCKS[5]['hunks'][0])}])") == {
        "add": 1,
        "del": 1,
    }


def test_the_reader_uses_the_rows_and_falls_back_to_the_flat_text():
    html = HTML.read_text()
    assert html.index("/mobile-reader.js") < html.index('<script src="/mobile.js">')
    js = JS.read_text()
    load = js.split("function readerLoad(first) {")[1].split("\n  }\n")[0]
    assert "if (readerStructured()) { readerLoadBlocks(first); return; }" in load
    # The flat fallback is still /history, as before.
    assert '"/history?pane=" + pane' in load
    # A missing endpoint (a 404 that isn't the route's own "instance not
    # found") is remembered for the page; any other failure falls back for
    # this open only.
    assert "readerConvOk = false" in js and "reader.flat = true" in js
    # Incremental: the offset and the conversation id go back to the server.
    assert '"/conversation?after="' in js


def test_the_real_transcript_paged_by_offset_draws_the_same_rows(tmp_path):
    """The rows from what core/transcript_blocks.py really serves: a Claude
    transcript read in small pages and merged as the phone does gives the
    same rows as one read, and a picture pasted with a message sits on that
    message, not in the agent's work."""
    from tests.unit import test_transcript_blocks as tbt

    from backend.web.core import transcript_blocks as tb

    path = tmp_path / "abc-123.jsonl"
    path.write_text("".join(tbt._line(r) for r in tbt.claude_records()))
    pages, after = [], 0
    while True:
        got = tb.read_blocks(str(path), "claude", after, 400)
        pages.append(dict(got, provider="claude", conversation_id="abc-123"))
        if not got.get("more") or got["offset"] <= after:
            break
        after = got["offset"]
    whole = dict(
        tb.read_blocks(str(path), "claude", 0, 10**7),
        provider="claude",
        conversation_id="abc-123",
    )
    assert len(pages) > 1
    got = run(
        f"(() => {{ let st = null; for (const p of {json.dumps(pages)}) st = R.merge(st, p);"
        f" return [R.rows(st.blocks, false), R.rows(R.merge(null, {json.dumps(whole)}).blocks, false)]; }})()"
    )
    paged, one = got
    assert paged == one
    assert [r["type"] for r in one] == [
        "you",
        "work",
        "checklist",
        "answer",
        "you",
        "you",
    ]
    assert one[1]["summary"] == "2 steps · 1 file edited"
    assert one[4]["pictures"] == 1


def test_a_session_without_a_transcript_reads_flat():
    # The route answers provider "claude" with no conversation id and no
    # blocks before the CLI has written a transcript: that is the flat text.
    js = JS.read_text()
    assert "!j.conversation_id && !j.blocks.length" in js
