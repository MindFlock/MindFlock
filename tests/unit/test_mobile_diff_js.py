"""The phone's diff, one file at a time (backend/web/static/mobile-diff.js), under node.

A unified diff read into its files (path, added, removed, lines), git's
header lines dropped, a file's lines capped; the steps between files and the
file kept across a reload.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
DIFF = STATIC / "mobile-diff.js"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)

TWO = "\n".join(
    [
        "diff --git a/src/app.py b/src/app.py",
        "index 1111111..2222222 100644",
        "--- a/src/app.py",
        "+++ b/src/app.py",
        "@@ -1,3 +1,3 @@",
        " def main():",
        "-    return 1",
        "+    return 2",
        "",
        "diff --git a/old/name.md b/docs/name.md",
        "similarity index 90%",
        "rename from old/name.md",
        "rename to docs/name.md",
        "new file mode 100644",
        "@@ -0,0 +1,2 @@",
        "+# Name",
        "+--- not a header inside a file",
        "",
    ]
)


def run(expr: str):
    code = f"const D = require({json.dumps(str(DIFF))});\nprocess.stdout.write(JSON.stringify(({expr})));"
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_loads_the_diff_before_mobile_js():
    html = (STATIC / "mobile.html").read_text()
    assert html.index("/mobile-diff.js") < html.index('<script src="/mobile.js">')


def test_a_diff_reads_into_its_files_with_their_counts():
    files = run(f"D.parse({json.dumps(TWO)})")
    assert [f["path"] for f in files] == ["src/app.py", "docs/name.md"]
    a, b = files
    assert (a["added"], a["removed"]) == (1, 1)
    assert [ln["cls"] for ln in a["lines"]] == ["hunk", "", "del", "add", ""]
    # git's header lines are gone; an empty context line keeps a box.
    assert not any(
        ln["text"].startswith(("index ", "--- ", "+++ ")) for ln in a["lines"]
    )
    assert a["lines"][-1]["text"] == " "
    # A line that only looks like a header, inside a file, is a line.
    assert (b["added"], b["removed"]) == (2, 0)
    assert b["lines"][-1]["text"] == "+--- not a header inside a file"
    assert b["lines"][0]["cls"] == "hunk"


def test_a_long_file_is_cut_and_says_how_much_more():
    big = "diff --git a/x b/x\n@@ -0,0 +1 @@\n" + "\n".join(
        "+l%d" % i for i in range(4100)
    )
    f = run(f"D.parse({json.dumps(big)})")[0]
    assert len(f["lines"]) == run("D.MAX_LINES")
    assert f["more"] == 4101 - run("D.MAX_LINES")
    assert f["added"] == 4100


def test_no_diff_header_is_one_file_without_a_name():
    f = run('D.parse("@@ -1 +1 @@\\n-a\\n+b\\n")')
    assert (
        len(f) == 1
        and f[0]["path"] == ""
        and (f[0]["added"], f[0]["removed"]) == (1, 1)
    )
    assert run('D.parse("")') == []


def test_the_steps_between_files_hold_at_the_ends():
    assert run(
        "[D.step(0, 3, -1), D.step(0, 3, 1), D.step(2, 3, 1), D.step(5, 0, 1)]"
    ) == [0, 1, 2, 0]
    assert run("[D.counter(0, 3), D.counter(2, 3), D.counter(0, 1)]") == [
        "1 of 3",
        "3 of 3",
        "",
    ]
    assert run('D.baseName("src/lib/a.ts")') == "a.ts"


def test_a_reload_keeps_the_file_being_read():
    files = run(f"D.parse({json.dumps(TWO)})")
    assert run(f'D.keep({json.dumps(files)}, "docs/name.md", 0)') == 1
    # Gone: the same place in the list, held at the end.
    assert run(f'D.keep({json.dumps(files)}, "gone.py", 5)') == 1
    assert run(f'D.keep({json.dumps(files)}, "", 0)') == 0


def test_the_whole_file_opens_at_the_first_change():
    files = run(f"D.parse({json.dumps(TWO)})")
    assert run(f"D.firstLine({json.dumps(files[0])})") == 1
    hunk = "diff --git a/x b/x\n@@ -40,6 +42,7 @@ def f():\n ctx\n+new\n"
    assert run(f"D.firstLine(D.parse({json.dumps(hunk)})[0])") == 42
    assert run("D.firstLine({lines: []})") == 1 and run("D.firstLine(null)") == 1


def test_the_whole_file_is_a_layer_over_the_diff():
    """mobile.js: one row per diff file opens it; Back closes it like a
    sheet (onto the same diff file); what lands during a press waits."""
    js = (STATIC / "mobile.js").read_text()
    html = (STATIC / "mobile.html").read_text()
    assert 'open.className = "df-open";' in js and "phoneFile(f.path, at)" in js
    assert 'FLOCK_SHEET_CLOSE["file-view"] = "file-back";' in js
    assert 'id="file-view" class="hidden"' in html and 'id="file-back"' in html
    assert js.count('fileLater("file", function () {') == 2
    assert 'fileLater("file-search", function () {' in js
    # The old file heads the one-file diff no longer draws: nothing listens for them.
    assert ".file[data-path]" not in js
    assert "renderPhoneFile" not in js


def test_a_deleted_file_is_marked_and_offers_no_whole_file():
    gone = "diff --git a/old.py b/old.py\ndeleted file mode 100644\nindex 1..0\n--- a/old.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-a\n-b\n"
    trimmed = "diff --git a/k.py b/k.py\n--- a/k.py\n+++ b/k.py\n@@ -1,3 +1,1 @@\n a\n-b\n-c\n"
    got = run(f"D.parse({json.dumps(gone + trimmed)})")
    assert got[0]["path"] == "old.py" and got[0].get("deleted") is True
    # Lines only taken out of a file that stays: it can still be read.
    assert got[1]["removed"] == 2 and got[1]["added"] == 0 and not got[1].get("deleted")
    js = (STATIC / "mobile.js").read_text()
    assert "if (f && f.path && !f.deleted && fileEls.view) {" in js
