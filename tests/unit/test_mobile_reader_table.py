"""Markdown tables in the phone's Chat reader (mobile-reader.js parseTable,
mobile.js readerMarkdown), under node.

An agent's GitHub-style pipe table is drawn as a real ``<table>`` (header row,
the alignment row honoured, ``code`` / **bold** in cells built as DOM); a block
that is not a table a person could read as one stays the monospace ``<pre>``
it always was.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
READER = STATIC / "mobile-reader.js"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _whole(js: str, name: str) -> str:
    start = js.index("  function " + name + "(")
    end = js.index("\n  }\n", start) + len("\n  }\n")
    return js[start:end]


def _node(script: str):
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def parse(text: str):
    """parseTable over the block tableAt finds at line 0 (None when none)."""
    return _node(
        f"const R = require({json.dumps(str(READER))});\n"
        f"const L = {json.dumps(text)}.split('\\n');\n"
        "const end = R.tableAt(L, 0);\n"
        "process.stdout.write(JSON.stringify(end > 0 ? R.parseTable(L.slice(0, end)) : null));"
    )


# A fake DOM just big enough for readerMarkdown + renderTable.
FAKE_DOM = r"""
function node(tag) { return { tag: tag, className: "", style: {}, kids: [], text: "", attrs: {},
  setAttribute: function (k, v) { this.attrs[k] = v; },
  appendChild: function (k) { this.kids.push(k); return k; },
  set textContent(v) { this.text = v; }, get textContent() { return this.text; } }; }
var document = { createElement: node, createTextNode: function (t) { return { tag: "#text", text: t }; } };
function dump(n) {
  if (n.tag === "#text") return n.text;
  var o = { tag: n.tag, cls: n.className, text: n.text, kids: n.kids.map(dump) };
  if (n.style.textAlign) o.align = n.style.textAlign;
  return o;
}
"""


def markdown(text: str):
    js = (STATIC / "mobile.js").read_text()
    script = (
        f"var MindFlockReader = require({json.dumps(str(READER))});\n"
        + FAKE_DOM
        + _whole(js, "readerInline")
        + _whole(js, "readerMarkdown")
        + f"var box = node('div'); readerMarkdown(box, {json.dumps(text)});\n"
        "console.log(JSON.stringify(box.kids.map(dump)));"
    )
    return _node(script)


def cells(tr):
    """A row's cells as plain text (code and bold flattened)."""

    def flat(n):
        if isinstance(n, str):
            return n
        return n["text"] + "".join(flat(k) for k in n["kids"])

    return [flat(c) for c in tr["kids"]]


# --------------------------------------------------------------------------- #
# The parser
# --------------------------------------------------------------------------- #
def test_a_plain_table_parses_with_its_header_and_rows():
    t = parse("| File | Lines |\n|---|---|\n| a.py | 12 |\n| b.py | 3 |")
    assert t == {
        "head": ["File", "Lines"],
        "align": ["", ""],
        "rows": [["a.py", "12"], ["b.py", "3"]],
    }


def test_the_alignment_row_is_honoured():
    t = parse("| L | C | R | N |\n|:---|:---:|---:|---|\n| 1 | 2 | 3 | 4 |")
    assert t["align"] == ["left", "center", "right", ""]


def test_outer_pipes_are_optional():
    t = parse("Name | Size\n--- | ---:\nx | 1")
    assert t["head"] == ["Name", "Size"] and t["align"] == ["", "right"]
    assert t["rows"] == [["x", "1"]]


def test_escaped_pipes_and_pipes_in_code_stay_in_their_cell():
    t = parse(
        "| Command | Note |\n|---|---|\n"
        "| `grep a|b file` | or \\| either |\n"
        "| `x \\| y` | ``a|`b`` |"
    )
    assert t["rows"] == [
        ["`grep a|b file`", "or | either"],
        ["`x | y`", "``a|`b``"],
    ]


def test_a_stray_backtick_does_not_swallow_the_row():
    t = parse("| a | b |\n|---|---|\n| it`s | 2 |")
    assert t["rows"] == [["it`s", "2"]]


def test_a_short_row_is_padded_and_a_long_row_is_not_a_table():
    t = parse("| a | b | c |\n|---|---|---|\n| 1 |")
    assert t["rows"] == [["1", "", ""]]
    # More cells than the header: its words would be lost — keep the text.
    assert parse("| a | b |\n|---|---|\n| 1 | 2 | 3 |") is None


def test_malformed_blocks_are_not_tables():
    # No alignment row.
    assert parse("| a | b |\n| 1 | 2 |") is None
    # Header and alignment row disagree.
    assert parse("| a | b |\n|---|---|---|\n| 1 | 2 |") is None
    # Not a dash in the alignment row.
    assert parse("| a | b |\n| x | y |\n| 1 | 2 |") is None
    # A rule under prose is a heading underline / rule, not a table.
    assert parse("Some text\n---") is None
    assert parse("") is None


def test_the_table_ends_at_a_blank_line_or_a_line_without_a_pipe():
    lines = "| a | b |\n|---|---|\n| 1 | 2 |\n\nAfter."
    end = _node(
        f"const R = require({json.dumps(str(READER))});"
        f"process.stdout.write(JSON.stringify(R.tableAt({json.dumps(lines)}.split('\\n'), 0)));"
    )
    assert end == 3
    lines = "| a | b |\n|---|---|\n| 1 | 2 |\nprose right after"
    end = _node(
        f"const R = require({json.dumps(str(READER))});"
        f"process.stdout.write(JSON.stringify(R.tableAt({json.dumps(lines)}.split('\\n'), 0)));"
    )
    assert end == 3


def test_a_twelve_column_table():
    head = "| " + " | ".join("col%d" % i for i in range(12)) + " |"
    sep = "|" + "|".join(["---"] * 11 + ["--:"]) + "|"
    row = "| " + " | ".join(str(i * 100) for i in range(12)) + " |"
    t = parse("\n".join([head, sep, row, row]))
    assert len(t["head"]) == 12 and len(t["rows"]) == 2
    assert all(len(r) == 12 for r in t["rows"])
    assert t["align"][-1] == "right" and t["align"][0] == ""


# --------------------------------------------------------------------------- #
# What the reader draws
# --------------------------------------------------------------------------- #
def test_the_reader_draws_a_table_with_code_and_bold_cells():
    out = markdown(
        "Here is the summary:\n\n"
        "| File | Change | Lines |\n|:---|:---:|---:|\n"
        "| `src/a.py` | **new** | 12 |\n| `a|b` | fix | 3 |\n\nDone."
    )
    assert [o["tag"] for o in out] == ["p", "div", "p"]
    wrap = out[1]
    assert wrap["cls"] == "rd-table-wrap"
    table = wrap["kids"][0]
    assert table["tag"] == "table" and table["cls"] == "rd-table"
    thead, tbody = table["kids"]
    head_row = thead["kids"][0]
    assert [c["tag"] for c in head_row["kids"]] == ["th", "th", "th"]
    assert cells(head_row) == ["File", "Change", "Lines"]
    assert [c.get("align") for c in head_row["kids"]] == ["left", "center", "right"]
    first = tbody["kids"][0]
    # Each cell's words sit in one .rd-cell box; `code` and **bold** are
    # elements, built as DOM.
    box0, box1 = first["kids"][0]["kids"][0], first["kids"][1]["kids"][0]
    assert box0["cls"] == "rd-cell" and box1["cls"] == "rd-cell"
    assert box0["kids"] == [{"tag": "code", "cls": "", "text": "src/a.py", "kids": []}]
    assert box1["kids"] == [{"tag": "strong", "cls": "", "text": "new", "kids": []}]
    assert cells(tbody["kids"][1]) == ["a|b", "fix", "3"]


def test_a_cell_is_text_never_markup():
    out = markdown("| a | b |\n|---|---|\n| <img src=x onerror=alert(1)> | <b>x</b> |")
    td = out[0]["kids"][0]["kids"][1]["kids"][0]["kids"][0]
    assert td["kids"][0]["kids"] == ["<img src=x onerror=alert(1)>"]


def test_a_planted_non_table_stays_monospace():
    # Pipes on both ends but no alignment row: a pre, as before.
    out = markdown("| not | a | table |\n| just | pipes | here |")
    assert out == [
        {
            "tag": "pre",
            "cls": "rd-code",
            "text": "| not | a | table |\n| just | pipes | here |",
            "kids": [],
        }
    ]
    # Ragged beyond repair (a row wider than the header): a pre too.
    out = markdown("| a | b |\n|---|---|\n| 1 | 2 | 3 |")
    assert [o["tag"] for o in out] == ["pre"]
    # A table inside a fenced block is code, not a table.
    out = markdown("```\n| a | b |\n|---|---|\n| 1 | 2 |\n```")
    assert [o["tag"] for o in out] == ["pre"]


def test_without_mobile_reader_the_table_is_the_old_monospace_block():
    js = (STATIC / "mobile.js").read_text()
    script = (
        FAKE_DOM
        + _whole(js, "readerInline")
        + _whole(js, "readerMarkdown")
        + "var box = node('div'); readerMarkdown(box, '| a | b |\\n|---|---|\\n| 1 | 2 |');\n"
        "console.log(JSON.stringify(box.kids.map(dump)));"
    )
    out = _node(script)
    assert [o["tag"] for o in out] == ["pre"]


def test_the_structured_reader_draws_answers_through_the_same_markdown():
    # mobile-reader.js renders an answer row's text with deps.markdown, which
    # mobile.js passes as readerMarkdown: one table renderer for both readers.
    js = (STATIC / "mobile.js").read_text()
    assert "markdown: readerMarkdown," in js
    reader = READER.read_text()
    assert reader.count("deps.markdown(") == 2  # answers and notes between steps


def test_the_table_css_uses_existing_variables_only():
    css = (STATIC / "mobile.css").read_text()
    start = css.index("/* --- Reader tables")
    block = css[start : css.index("/* --- end reader tables --- */")]
    # No new colours: every colour is a var().
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgb\(|hsl\(", block)
    assert "overflow-x: auto" in block and "position: sticky" in block
