#!/usr/bin/env python3
"""Split the test suite into balanced parts that run side by side, and prove
that the parts together ran every test.

CI's Linux suite used to be one job of ~39 minutes. It now runs as N parts
(``.github/workflows/ci.yml``, ``test-linux``), each a separate runner, and
one final job named ``test (ubuntu-latest)`` (the required check) passes only
when every part passed AND the parts' tests, put together, are exactly the
tests a full collection finds: none dropped, none run twice.

Stdlib only (CI calls it before ``uv sync``).

Usage::

    # the files of part 2 of 4, one per line (what the CI part passes pytest)
    python3 scripts/check_parts.py plan --part 2/6
    python3 scripts/check_parts.py plan --part 1/6 --under tests/e2e \\
        --exclude tests/e2e/liveround

    # after a full run with --junitxml: refresh the per-file seconds
    python3 scripts/check_parts.py durations run.xml [more.xml ...]

    # in the final job: every collected id ran in exactly one part
    python3 scripts/check_parts.py verify --collected all.txt part-*.txt

How the split works: whole files, never a file cut in two (module fixtures
and a file's own order stay as they are). Each file weighs its seconds from
``tests/durations.json``; a file not in it yet weighs the median, so a new
file can never upset the balance much and is always planned. Files go,
heaviest first, to the part with the least weight so far (ties: lower part
number), which is deterministic: every runner computes the same plan.
Within a part the files are listed sorted, so each directory's files stay
together (pytest drops a directory's conftest for a file passed after another
directory's file that itself followed one from the first: see
docs/development.md).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DURATIONS = ROOT / "tests" / "durations.json"
# Directories pytest never enters (its default norecursedirs plus ours).
_SKIP_DIRS = {"__pycache__", "node_modules", "_artifacts", "build", "dist", "venv"}


def test_files(under: str = "tests", exclude: tuple[str, ...] = ()) -> list[str]:
    """Every file pytest collects under *under*, as repo-relative posix paths,
    sorted: ``test_*.py`` / ``*_test.py`` outside hidden and skipped dirs."""
    base = ROOT / under
    if base.is_file():
        return [under]
    out = []
    for p in base.rglob("*.py"):
        rel = p.relative_to(ROOT)
        if any(part.startswith(".") or part in _SKIP_DIRS for part in rel.parts):
            continue
        if not (p.name.startswith("test_") or p.name.endswith("_test.py")):
            continue
        s = rel.as_posix()
        if any(s == e or s.startswith(e.rstrip("/") + "/") for e in exclude):
            continue
        out.append(s)
    return sorted(out)


def load_durations(path: Path = DURATIONS) -> dict[str, float]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): float(v) for k, v in data.get("files", data).items()}


def plan(files: list[str], durations: dict[str, float], n: int) -> list[list[str]]:
    """*files* in *n* parts of about equal seconds (see the module doc)."""
    if n < 1:
        raise ValueError("need at least one part")
    # A file with no seconds yet, or 0 (every test skipped in the run the
    # numbers came from: the journeys in a plain run) weighs the median, so
    # such files still spread over the parts.
    known = [durations[f] for f in files if durations.get(f, 0.0) > 0]
    default = statistics.median(known) if known else 1.0
    weight = {f: durations.get(f, 0.0) or default for f in files}
    parts: list[list[str]] = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(files, key=lambda f: (-weight[f], f)):
        i = min(range(n), key=lambda k: (load[k], k))
        parts[i].append(f)
        load[i] += weight[f]
    return [sorted(p) for p in parts]


def _parse_part(text: str) -> tuple[int, int]:
    k, _, n = text.partition("/")
    k, n = int(k), int(n)
    if not 1 <= k <= n:
        raise argparse.ArgumentTypeError("part must be K/N with 1 <= K <= N")
    return k, n


def _junit_file(classname: str, file_attr: str | None) -> str | None:
    """The test file of one junit ``testcase``: its ``file`` attribute when
    pytest wrote one, else the longest dotted prefix of *classname* that is a
    file under the repo (``tests.unit.test_x.TestY`` → tests/unit/test_x.py)."""
    if file_attr:
        return Path(file_attr).as_posix()
    bits = classname.split(".")
    for cut in range(len(bits), 0, -1):
        cand = "/".join(bits[:cut]) + ".py"
        if (ROOT / cand).is_file():
            return cand
    return None


def durations_from_junit(paths: list[str]) -> dict[str, float]:
    per_file: dict[str, float] = {}
    for path in paths:
        for case in ET.parse(path).iter("testcase"):
            f = _junit_file(case.get("classname", ""), case.get("file"))
            if f is None:
                continue
            per_file[f] = per_file.get(f, 0.0) + float(case.get("time") or 0.0)
    return per_file


def verify(collected: list[str], parts: dict[str, list[str]]) -> list[str]:
    """Problems with *parts* (part name → the ids it ran) against the ids a
    full collection found; empty when every id ran exactly once."""
    want = set(collected)
    seen: dict[str, str] = {}
    problems = []
    for name, ids in parts.items():
        for i in ids:
            if i in seen:
                problems.append(f"ran twice ({seen[i]} and {name}): {i}")
            seen[i] = name
    missing = sorted(want - set(seen))
    extra = sorted(set(seen) - want)
    problems += [f"collected but run in no part: {i}" for i in missing]
    problems += [f"run but not in the full collection: {i}" for i in extra]
    return problems


def _ids(path: str) -> list[str]:
    """Node ids from a ``--collect-only -q`` output or a recorded id list."""
    return [
        line.strip()
        for line in Path(path).read_text().splitlines()
        if "::" in line and not line.startswith(" ")
    ]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", help="print the files of one part")
    p.add_argument("--part", type=_parse_part, required=True, metavar="K/N")
    p.add_argument("--under", default="tests")
    p.add_argument("--exclude", action="append", default=[])
    p.add_argument("--show", action="store_true", help="every part's seconds")
    d = sub.add_parser("durations", help="refresh tests/durations.json")
    d.add_argument("junit", nargs="+")
    d.add_argument("--out", default=str(DURATIONS))
    v = sub.add_parser("verify", help="every collected id ran exactly once")
    v.add_argument("--collected", required=True)
    v.add_argument("parts", nargs="+")
    a = ap.parse_args(argv)

    if a.cmd == "plan":
        k, n = a.part
        files = test_files(a.under, tuple(a.exclude))
        durations = load_durations()
        parts = plan(files, durations, n)
        if a.show:
            for i, part in enumerate(parts, 1):
                secs = sum(durations.get(f, 0.0) for f in part)
                print(
                    f"part {i}/{n}: {len(part)} files, ~{secs:.0f} s", file=sys.stderr
                )
        print("\n".join(parts[k - 1]))
        return 0
    if a.cmd == "durations":
        # Merged into what is there: a run of some files (the Linux parts
        # leave out tests/e2e) refreshes those and keeps the rest. A file
        # that no longer exists is dropped.
        per_file = durations_from_junit(a.junit)
        merged = {
            f: s
            for f, s in {**load_durations(Path(a.out)), **per_file}.items()
            if (ROOT / f).is_file()
        }
        out = {
            "note": "seconds per test file, summed over its tests, from "
            "full runs' junit xml: python3 scripts/check_parts.py durations run.xml",
            "files": {f: round(s, 2) for f, s in sorted(merged.items())},
        }
        Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
        print(
            f"{len(per_file)} files from the run, {len(merged)} in all, "
            f"{sum(per_file.values()):.0f} s -> {a.out}"
        )
        return 0
    collected = _ids(a.collected)
    if not collected:
        print(f"no test ids in {a.collected}", file=sys.stderr)
        return 1
    problems = verify(collected, {p: _ids(p) for p in a.parts})
    for line in problems[:200]:
        print(line)
    if problems:
        print(
            f"{len(problems)} problem(s): the parts did not run the suite exactly once"
        )
        return 1
    print(
        f"ok: {len(collected)} tests, each run in exactly one of {len(a.parts)} parts"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
