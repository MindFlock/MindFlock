"""scripts/check_parts.py: CI's Linux suite runs as parts side by side, and
the final job proves the parts ran every collected test exactly once."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "check_parts", ROOT / "scripts" / "check_parts.py"
)
cp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cp)


def test_every_file_lands_in_exactly_one_part():
    files = cp.test_files()
    assert len(files) > 500  # the real tree, not an empty glob
    for n in (1, 2, 4, 7):
        parts = cp.plan(files, cp.load_durations(), n)
        flat = [f for p in parts for f in p]
        assert sorted(flat) == files
        assert len(flat) == len(set(flat))


def test_the_parts_are_balanced_by_seconds():
    files = [f"tests/t{i}.py" for i in range(40)]
    durations = {f: float(i + 1) for i, f in enumerate(files)}
    parts = cp.plan(files, durations, 4)
    loads = [sum(durations[f] for f in p) for p in parts]
    assert max(loads) - min(loads) <= max(durations.values())


def test_a_file_without_seconds_weighs_the_median_and_is_planned():
    files = ["tests/a.py", "tests/b.py", "tests/new.py"]
    parts = cp.plan(files, {"tests/a.py": 10.0, "tests/b.py": 2.0}, 2)
    assert sorted(f for p in parts for f in p) == files


def test_the_plan_is_the_same_on_every_runner():
    files = cp.test_files()
    d = cp.load_durations()
    assert cp.plan(files, d, 4) == cp.plan(list(reversed(files)), d, 4)


def test_each_part_lists_its_files_sorted_so_conftests_hold():
    parts = cp.plan(cp.test_files(), cp.load_durations(), 4)
    assert all(p == sorted(p) for p in parts)


def test_the_files_are_what_pytest_collects():
    # Every file the full collection lists is a file the planner knows (the
    # verify step would catch a miss too, but only after a CI run).
    files = set(cp.test_files())
    assert "tests/unit/test_check_parts.py" in files
    assert "tests/e2e/test_journeys.py" in files
    assert not any("/_artifacts/" in f or "__pycache__" in f for f in files)
    assert "tests/parity/checks.py" not in files


def test_exclude_and_under():
    e2e = cp.test_files("tests/e2e", ("tests/e2e/liveround",))
    assert e2e and all(f.startswith("tests/e2e/") for f in e2e)
    assert not any(f.startswith("tests/e2e/liveround/") for f in e2e)


def test_verify_names_a_dropped_and_a_doubled_test():
    collected = ["t.py::a", "t.py::b", "t.py::c"]
    assert cp.verify(collected, {"p1": ["t.py::a"], "p2": ["t.py::b", "t.py::c"]}) == []
    problems = cp.verify(collected, {"p1": ["t.py::a", "t.py::b"], "p2": ["t.py::b"]})
    assert any("ran twice" in p and "t.py::b" in p for p in problems)
    assert any("run in no part: t.py::c" in p for p in problems)


def test_verify_cli_fails_on_a_missing_test(tmp_path, capsys):
    (tmp_path / "all.txt").write_text("t.py::a\nt.py::b\n\n2 tests collected\n")
    (tmp_path / "p1.txt").write_text("t.py::a\n")
    assert (
        cp.main(
            [
                "verify",
                "--collected",
                str(tmp_path / "all.txt"),
                str(tmp_path / "p1.txt"),
            ]
        )
        == 1
    )
    assert "t.py::b" in capsys.readouterr().out
    (tmp_path / "p2.txt").write_text("t.py::b\n")
    argv = ["verify", "--collected", str(tmp_path / "all.txt")]
    assert cp.main(argv + [str(tmp_path / "p1.txt"), str(tmp_path / "p2.txt")]) == 0


def test_durations_from_junit(tmp_path):
    xml = tmp_path / "run.xml"
    xml.write_text(
        '<testsuites><testsuite name="pytest">'
        '<testcase classname="tests.unit.test_check_parts" name="a" time="1.5"/>'
        '<testcase classname="tests.unit.test_check_parts" name="b" time="0.5"/>'
        '<testcase classname="tests.nowhere.test_gone" name="c" time="9"/>'
        "</testsuite></testsuites>"
    )
    out = tmp_path / "d.json"
    assert cp.main(["durations", str(xml), "--out", str(out)]) == 0
    files = json.loads(out.read_text())["files"]
    assert files == {"tests/unit/test_check_parts.py": 2.0}


def test_bad_part_numbers_are_refused():
    with pytest.raises(SystemExit):
        cp.main(["plan", "--part", "5/4"])


def test_record_ids_writes_what_was_collected(pytester_like_run):
    ids = pytester_like_run
    assert "tests/unit/test_check_parts.py::test_bad_part_numbers_are_refused" in ids


@pytest.fixture
def pytester_like_run(tmp_path):
    """Collect this file in a child pytest with --record-ids and read the list."""
    import subprocess
    import sys

    out = tmp_path / "ids.txt"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "--record-ids",
            str(out),
            "tests/unit/test_check_parts.py",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=120,
    )
    return out.read_text().splitlines()


def test_files_with_zero_seconds_still_spread_over_the_parts():
    # The journeys are skipped in a plain run, so their seconds read 0: they
    # must not all land in part 1.
    files = [f"tests/e2e/test_{i}.py" for i in range(9)]
    parts = cp.plan(files, {f: 0.0 for f in files}, 3)
    assert [len(p) for p in parts] == [3, 3, 3]


def test_durations_merge_into_what_is_there(tmp_path):
    out = tmp_path / "d.json"
    out.write_text(
        json.dumps(
            {
                "files": {
                    "tests/e2e/test_journeys.py": 50.0,
                    "tests/unit/test_check_parts.py": 9.0,
                    "tests/unit/test_gone_long_ago.py": 3.0,
                }
            }
        )
    )
    xml = tmp_path / "run.xml"
    xml.write_text(
        '<testsuites><testsuite name="pytest">'
        '<testcase classname="tests.unit.test_check_parts" name="a" time="1.0"/>'
        "</testsuite></testsuites>"
    )
    assert cp.main(["durations", str(xml), "--out", str(out)]) == 0
    files = json.loads(out.read_text())["files"]
    assert files == {
        "tests/e2e/test_journeys.py": 50.0,
        "tests/unit/test_check_parts.py": 1.0,
    }
