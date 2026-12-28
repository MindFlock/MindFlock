"""The JSON-lines stores behind the Usage Optimizer and the Workflow report
(addons/jsonl_store.py): compaction that fires on the file's own size and
age (also on the first use after a start), reads that parse only what was
appended, and the workflow timeline keeping its commit rows."""

from __future__ import annotations

import json
import os
import time

import pytest

from backend.web.addons import jsonl_store
from backend.web.addons.jsonl_store import Tail
from backend.web.addons.optimizer import store as uo
from backend.web.addons.workflow import store as wf

DAY = 86400.0


def _tail(max_bytes=10_000_000, retention=35 * DAY):
    return Tail(lambda o: "t" in o, retention, max_bytes, ".t.")


def _write(p, rows):
    with open(p, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def _file_rows(p):
    with open(p, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# ---- compaction ------------------------------------------------------------- #


def test_the_first_use_in_a_process_compacts_a_file_with_rows_past_retention(tmp_path):
    """The rule that never fired needed 6,000 rows appended since the process
    started. A file whose oldest row is long past retention is compacted the
    first time a fresh process touches it."""
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    _write(
        p,
        [
            {"t": now - 72 * DAY, "n": 1},
            {"t": now - 40 * DAY, "n": 2},
            {"t": now - 3 * DAY, "n": 3},
            {"t": now, "n": 4},
        ],
    )
    t = _tail()  # a fresh process
    assert [r["n"] for r in t.rows(p)] == [1, 2, 3, 4]
    assert t.maybe_compact(p) is True
    assert [r["n"] for r in _file_rows(p)] == [3, 4]
    assert [r["n"] for r in t.rows(p)] == [3, 4]
    assert t.maybe_compact(p) is False  # asked once at boot, then by count


def test_the_first_append_in_a_process_compacts_too(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    _write(p, [{"t": now - 72 * DAY, "n": 1}, {"t": now - 1, "n": 2}])
    t = _tail()
    t.append(p, [{"t": now, "n": 3}])
    assert [r["n"] for r in _file_rows(p)] == [2, 3]


def test_a_file_over_the_size_line_is_compacted_but_not_over_and_over(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    pad = "x" * 200
    _write(
        p,
        [{"t": now - 60 * DAY + i, "pad": pad} for i in range(100)]
        + [{"t": now - 300 + i, "pad": pad} for i in range(200)],
    )
    t = _tail(max_bytes=10_000)
    assert t.maybe_compact(p) is True
    assert len(_file_rows(p)) == 200
    # Still over the line, and everything left is within retention: the next
    # check must not rewrite it again...
    size, ino = os.stat(p).st_size, os.stat(p).st_ino
    assert size > 10_000
    # (Wide enough that two of them pass the line however many digits the
    # clock shows: without the "k" it came down to a few hundred bytes.)
    small = [{"t": now, "k": "12345678"}] * jsonl_store.CHECK_EVERY
    t.append(p, small)
    assert size < os.stat(p).st_size < size * 1.5
    assert os.stat(p).st_ino == ino
    # ...until it has grown by half again. The link keeps the old file alive:
    # Linux may otherwise give its number to the new one.
    os.link(p, p + ".old")
    t.append(p, small)
    assert os.stat(p).st_ino != ino
    assert len(_file_rows(p)) == 200 + 2 * jsonl_store.CHECK_EVERY


def test_rows_within_retention_and_a_small_file_are_left_alone(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    _write(p, [{"t": now - 35 * DAY - 3600, "n": 1}, {"t": now, "n": 2}])
    t = _tail()
    before = os.stat(p).st_ino
    assert t.maybe_compact(p) is False  # an hour past retention: within slack
    assert os.stat(p).st_ino == before


def test_the_check_is_one_line_not_a_parse(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    _write(p, [{"t": now - 10, "n": i} for i in range(1000)])
    t = _tail()
    assert t.wants_compact(p) is False
    assert t.parses == 0


def test_the_check_runs_again_every_check_every_rows(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    later = now + 20 * DAY  # by then the first row is long past retention
    t = _tail(retention=10 * DAY)
    t.append(p, [{"t": now - 5 * DAY, "n": 0}])  # the boot check: nothing old
    t.append(p, [{"t": now + 15 * DAY, "n": 1}] * (jsonl_store.CHECK_EVERY - 1))
    assert t.maybe_compact(p, later) is False  # not asked yet: 499 rows since
    t.append(p, [{"t": now + 15 * DAY, "n": 1}])  # the 500th: asked (real clock)
    assert len(_file_rows(p)) == jsonl_store.CHECK_EVERY + 1
    t._since_check = jsonl_store.CHECK_EVERY
    assert t.maybe_compact(p, later) is True
    assert len(_file_rows(p)) == jsonl_store.CHECK_EVERY
    assert {r["n"] for r in t.rows(p)} == {1}


# ---- incremental reads ------------------------------------------------------- #


def test_a_read_after_an_append_parses_only_the_new_lines(tmp_path, monkeypatch):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    t = _tail()
    t.append(p, [{"t": now + i, "n": i} for i in range(1000)])
    assert len(t.rows(p)) == 1000 and t.parses == 1
    seen = []
    real = t._parse_bytes
    monkeypatch.setattr(
        t, "_parse_bytes", lambda data, out: seen.append(len(data)) or real(data, out)
    )
    for i in range(5):  # a sample a minute, a dashboard read after each
        t.append(p, [{"t": now + 2000 + i, "n": 1000 + i}])
        assert len(t.rows(p)) == 1001 + i
        assert len(t.rows(p)) == 1001 + i  # nothing new: nothing read
    assert t.parses == 1  # the whole file: once
    assert len(seen) == 5 and max(seen) < 100  # each time, one line


def test_a_torn_last_line_waits_for_its_newline(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    t = _tail()
    t.append(p, [{"t": now, "n": 1}])
    with open(p, "a") as f:
        f.write('{"t": %r, "n"' % (now + 1))
    assert [r["n"] for r in t.rows(p)] == [1]
    with open(p, "a") as f:
        f.write(": 2}\n")
    assert [r["n"] for r in t.rows(p)] == [1, 2]
    assert t.parses == 1


def test_a_file_replaced_or_cut_underneath_is_parsed_again(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    t = _tail()
    t.append(p, [{"t": now + i, "n": i} for i in range(10)])
    assert len(t.rows(p)) == 10
    tmp = p + ".new"  # another process compacted it: a new inode
    _write(tmp, [{"t": now + 100, "n": 100}])
    os.replace(tmp, p)
    assert [r["n"] for r in t.rows(p)] == [100]
    with open(p, "w"):
        pass  # cut to nothing
    assert t.rows(p) == []
    os.unlink(p)
    assert t.rows(p) == []


def test_rows_appended_out_of_order_still_read_sorted(tmp_path):
    p = str(tmp_path / "s.jsonl")
    now = time.time()
    t = _tail()
    t.append(p, [{"t": now + 20, "n": 2}])
    assert len(t.rows(p)) == 1
    t.append(p, [{"t": now + 10, "n": 1}, {"t": now + 30, "n": 3}])
    assert [r["n"] for r in t.rows(p)] == [1, 2, 3]


# ---- the two stores ---------------------------------------------------------- #


def test_usage_optimizer_reads_do_not_reparse_after_each_sample(tmp_path, monkeypatch):
    p = tmp_path / "uo.jsonl"
    monkeypatch.setenv("MINDFLOCK_OPTIMIZER_FILE", str(p))
    monkeypatch.setattr(
        uo,
        "_TAIL",
        Tail(
            lambda o: "t" in o and "p" in o, uo.RETENTION_S, uo._COMPACT_BYTES, ".uo."
        ),
    )
    now = time.time()
    uo.append([{"t": now + i, "p": "claude"} for i in range(50)])
    assert len(uo.read()) == 50
    for i in range(10):
        uo.append([{"t": now + 100 + i, "p": "codex"}])
        assert len(uo.read(provider="codex")) == i + 1
    assert uo._TAIL.parses == 1
    assert uo.last_by_provider()["codex"]["t"] == now + 109


def test_usage_optimizer_compacts_at_boot(tmp_path, monkeypatch):
    p = tmp_path / "uo.jsonl"
    monkeypatch.setenv("MINDFLOCK_OPTIMIZER_FILE", str(p))
    now = time.time()
    _write(p, [{"t": now - 71 * DAY, "p": "claude"}, {"t": now - 60, "p": "claude"}])
    monkeypatch.setattr(
        uo,
        "_TAIL",
        Tail(
            lambda o: "t" in o and "p" in o, uo.RETENTION_S, uo._COMPACT_BYTES, ".uo."
        ),
    )
    assert len(uo.read()) == 1  # the first read after a start
    assert len(_file_rows(p)) == 1
    assert oct(os.stat(p).st_mode & 0o777) == oct(0o600)


@pytest.fixture
def workflow_file(tmp_path, monkeypatch):
    p = tmp_path / "wf.jsonl"
    monkeypatch.setenv("MINDFLOCK_WORKFLOW_FILE", str(p))
    monkeypatch.setattr(
        wf,
        "_TAIL",
        Tail(
            lambda o: "t" in o and o.get("k") in wf._KINDS,
            wf.RETENTION_S,
            wf._COMPACT_BYTES,
            ".wfo.",
        ),
    )
    return p


def test_workflow_commit_rows_survive_a_round_trip(workflow_file):
    """The recorder writes ``head`` and ``commit`` rows and the analysis
    counts them, but the store's kind filter left them out: every read
    dropped them and a compaction deleted them from the file."""
    now = time.time()
    rows = [
        {"t": now, "k": "ph", "s": "a", "ph": "agent", "a": False},
        {"t": now + 1, "k": "head", "s": "a", "sha": "abc"},
        {"t": now + 2, "k": "commit", "s": "a", "sha": "def", "n": 2, "merge": 0},
        {"t": now + 3, "k": "hb"},
        {"t": now + 4, "k": "nonsense"},
    ]
    wf.append(rows)
    assert [r["k"] for r in wf.read()] == ["ph", "head", "commit", "hb"]
    assert wf.compact() == 4
    assert [r["k"] for r in _file_rows(workflow_file)] == ["ph", "head", "commit", "hb"]
    assert wf.read()[2] == rows[2]


def test_every_kind_the_recorder_writes_is_a_kind_the_store_keeps():
    import inspect
    import re

    from backend.web.addons.workflow import recorder

    written = set(re.findall(r'"k": "([a-z]+)"', inspect.getsource(recorder)))
    assert written and written <= set(wf._KINDS)


def test_the_analysis_sees_commits_read_back_from_the_store(workflow_file):
    from backend.web.addons.workflow import analysis

    src = __import__("inspect").getsource(analysis)
    assert '"head", "commit"' in src  # what it expects to find in read()
    now = time.time()
    wf.append([{"t": now, "k": "commit", "s": "a", "sha": "x", "n": 1, "merge": 0}])
    assert any(r.get("k") == "commit" for r in wf.read(since=now - 1))
