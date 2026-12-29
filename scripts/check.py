#!/usr/bin/env python3
"""One command for what a change needs, before you commit or hand it on.

    uv run python scripts/check.py            # what you changed vs the base
    uv run python scripts/check.py --dry-run  # say what would run, run nothing
    uv run python scripts/check.py --base origin/main --workers 2

It finds the files you changed (commits since the base, plus staged,
unstaged and new files), picks the tests that cover them, and runs, side by
side within this machine's memory:

* pytest over the Python tests that import a changed module, are named after
  it, or mention a changed file by name (and every changed test file);
* vitest over the page tests that import or read a changed frontend file;
* black on changed Python files, tsc when frontend code changed, the words
  lint, docs/llms.txt and the schemas when docs or the backend changed, and
  the bundle check when frontend/src changed.

The base, when --base is not given: the branch's upstream, else origin/main,
else main; with none of them, only the uncommitted changes. A change to
something every test depends on (tests/conftest.py, pyproject.toml, the
vitest config) is reported with the full command to run; this script stays
the quick check for an ordinary change (target: under 2 minutes).

Exit status: 0 when everything that ran passed, 1 otherwise.
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONT = ROOT / "frontend"
TESTS = ROOT / "tests"
PAGE_TESTS = FRONT / "src"
# Files every test leans on: a change here wants the whole suite.
PY_EVERYTHING = {
    "tests/conftest.py",
    "pyproject.toml",
    "uv.lock",
    "tests/unit/conftest.py",
}
FRONT_EVERYTHING = {
    "frontend/vitest.config.ts",
    "frontend/vitest.isolation.ts",
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/src/__tests__/setup.ts",
    "frontend/src/__tests__/sourceText.ts",
    "frontend/tsconfig.json",
}
WORDS_INPUTS = re.compile(
    r"^(frontend/src/(?!__tests__/)|backend/web/static/mobile[^/]*\.js$|backend/cli(_plain)?\.py$|backend/words\.py$|docs/vocabulary\.md$)"
)


# --------------------------------------------------------------------------- #
# What changed


def _git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def default_base() -> str:
    for ref in ("@{upstream}", "origin/main", "main"):
        if _git("rev-parse", "--verify", "-q", ref).strip():
            return ref
    return ""


def changed_files(base: str) -> list[str]:
    """Repo-relative paths changed since *base* (merge-base), plus staged,
    unstaged and untracked files. Deleted files are left out."""
    names: set[str] = set()
    if base:
        mb = _git("merge-base", "HEAD", base).strip()
        if mb:
            names |= set(_git("diff", "--name-only", mb, "HEAD").split())
    names |= set(_git("diff", "--name-only", "HEAD").split())
    names |= set(_git("ls-files", "--others", "--exclude-standard").split())
    return sorted(n for n in names if (ROOT / n).is_file())


# --------------------------------------------------------------------------- #
# Which tests cover it


def _module_of(path: str) -> str | None:
    """``backend/web/core/x.py`` → ``backend.web.core.x`` (packages: the
    package itself)."""
    if not path.endswith(".py") or not path.startswith(("backend/", "relay/")):
        return None
    mod = path[:-3].replace("/", ".")
    return mod[: -len(".__init__")] if mod.endswith(".__init__") else mod


def _imports(text: str) -> set[str]:
    """Every module a Python file imports, anywhere in it (lazy imports in a
    test body count), with ``from a import b`` also giving ``a.b``."""
    out: set[str] = set()
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return out
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.add(node.module)
            out.update(f"{node.module}.{a.name}" for a in node.names)
    return out


@dataclass
class Selection:
    python: set[str] = field(default_factory=set)
    page: set[str] = field(default_factory=set)
    why: dict[str, str] = field(default_factory=dict)
    everything: list[str] = field(default_factory=list)


def python_tests() -> dict[str, str]:
    return {
        p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8", errors="replace")
        for p in TESTS.rglob("test_*.py")
        if "__pycache__" not in p.parts and "_artifacts" not in p.parts
    }


def page_tests() -> dict[str, str]:
    return {
        p.relative_to(ROOT).as_posix(): p.read_text(encoding="utf-8", errors="replace")
        for p in PAGE_TESTS.rglob("*.test.ts")
    }


def select(changed: list[str], py: dict[str, str], page: dict[str, str]) -> Selection:
    sel = Selection()
    imports = {f: _imports(t) for f, t in py.items()}

    def add(kind: set[str], test: str, why: str) -> None:
        if test not in kind:
            kind.add(test)
            sel.why[test] = why

    for path in changed:
        name = Path(path).name
        if path in PY_EVERYTHING or path in FRONT_EVERYTHING:
            sel.everything.append(path)
        if path in py:
            add(sel.python, path, "changed")
            continue
        if path in page:
            add(sel.page, path, "changed")
            continue
        if path.startswith("tests/") and path.endswith(".py"):
            # A helper module of the suite: the tests that import it.
            mod = path[:-3].replace("/", ".")
            for f, mods in imports.items():
                if mod in mods or any(m.startswith(mod + ".") for m in mods):
                    add(sel.python, f, f"imports {mod}")
            continue
        mod = _module_of(path)
        if mod:
            stem = mod.rsplit(".", 1)[-1]
            for f, mods in imports.items():
                if mod in mods or any(m.startswith(mod + ".") for m in mods):
                    add(sel.python, f, f"imports {mod}")
                elif Path(f).stem.startswith(f"test_{stem}"):
                    add(sel.python, f, f"named after {stem}")
        if path.startswith("frontend/src/"):
            under = path[len("frontend/src/") :]
            key = re.sub(r"\.(tsx?|css)$", "", under)
            for f, t in page.items():
                if key in t:
                    add(sel.page, f, f"imports or reads {under}")
        # Any file a test names (a script, the phone page, an installer, a
        # provider TOML, a frontend file the Python suite reads).
        if not mod or path.startswith("scripts/"):
            for f, t in py.items():
                if path in t or (len(name) > 6 and name in t):
                    add(sel.python, f, f"mentions {name}")
    return sel


# --------------------------------------------------------------------------- #
# Running


def workers(requested: int | None) -> int:
    """Parallel workers that fit: about one per 1.2 GB of memory available
    now, at most one per core less one, at most 4."""
    if requested:
        return max(1, requested)
    avail_gb = 4.0
    try:
        import psutil

        avail_gb = psutil.virtual_memory().available / 2**30
    except Exception:  # noqa: BLE001 — psutil is a runtime dep; be safe anyway
        pass
    cores = max(1, (os.cpu_count() or 2) - 1)
    return max(1, min(4, cores, int(avail_gb / 1.2)))


@dataclass
class Job:
    name: str
    argv: list[str]
    cwd: Path = ROOT
    env: dict[str, str] | None = None
    proc: subprocess.Popen | None = None
    log: Path | None = None
    started: float = 0.0
    took: float = 0.0
    rc: int | None = None


def _test_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop("CS_WEB_MODE", None)
    env["MINDFLOCK_AUTH"] = "0"
    return env


def plan_jobs(changed: list[str], sel: Selection, n: int, tmp: Path) -> list[Job]:
    jobs: list[Job] = []
    if sel.python:
        jobs.append(
            Job(
                f"pytest ({len(sel.python)} files)",
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--timeout=300",
                    f"--basetemp={tmp / 'pytest'}",
                ]
                + (
                    ["-n", str(n), "--dist", "worksteal"]
                    if n > 1 and len(sel.python) > 1
                    else []
                )
                + sorted(sel.python),
                env=_test_env(),
            )
        )
    if sel.page:
        rel = [p[len("frontend/") :] for p in sorted(sel.page)]
        jobs.append(
            Job(
                f"vitest ({len(rel)} files)",
                ["npx", "vitest", "run", f"--maxWorkers={n}", *rel],
                cwd=FRONT,
            )
        )
    py_changed = [
        f
        for f in changed
        if f.endswith(".py") and f.startswith(("backend/", "tests/", "relay/"))
    ]
    if py_changed:
        black = [shutil.which("black")] if shutil.which("black") else ["uvx", "black"]
        jobs.append(
            Job(
                "black",
                black + ["--check", "-q", "--target-version", "py312", *py_changed],
            )
        )
    front_code = [
        f
        for f in changed
        if f.startswith("frontend/src/") and f.endswith((".ts", ".tsx"))
    ]
    bundle = [
        f for f in changed if f.startswith("frontend/src/") and "/__tests__/" not in f
    ]
    if bundle:
        # Rebuilds (tsc included) and diffs backend/web/static against it.
        jobs.append(
            Job("bundle (tsc + build)", ["sh", "scripts/check-bundle-fresh.sh"])
        )
    elif front_code or any(f in FRONT_EVERYTHING for f in changed):
        jobs.append(Job("tsc", ["npx", "tsc", "--noEmit"], cwd=FRONT))
    if any(WORDS_INPUTS.match(f) for f in changed):
        jobs.append(Job("words", [sys.executable, "scripts/check_words.py", "-q"]))
    if any(f.startswith("docs/") for f in changed):
        jobs.append(
            Job(
                "docs (llms.txt)",
                [sys.executable, "scripts/build_docs_site.py", "--check"],
            )
        )
    if any(f.startswith("backend/") and f.endswith(".py") for f in changed):
        jobs.append(
            Job("schemas", [sys.executable, "scripts/gen_schemas.py", "--check"])
        )
    return jobs


def run(jobs: list[Job], tmp: Path) -> int:
    for i, job in enumerate(jobs):
        job.log = tmp / f"{i}.log"
        job.started = time.monotonic()
        with open(job.log, "w") as fh:
            job.proc = subprocess.Popen(
                job.argv, cwd=job.cwd, env=job.env, stdout=fh, stderr=subprocess.STDOUT
            )
    failed = 0
    pending = list(jobs)
    try:
        failed = _wait(pending)
    except BaseException:
        for job in pending:
            job.proc.terminate()
        raise
    return failed


def _wait(pending: list[Job]) -> int:
    failed = 0
    while pending:
        for job in list(pending):
            rc = job.proc.poll()
            if rc is None:
                continue
            job.rc, job.took = rc, time.monotonic() - job.started
            pending.remove(job)
            mark = "ok  " if rc == 0 else "FAIL"
            print(f"{mark} {job.name:28} {job.took:6.1f} s")
            if rc:
                failed += 1
                text = job.log.read_text(errors="replace").splitlines()
                print("\n".join("     " + line for line in text[-40:]))
        time.sleep(0.2)
    return failed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument(
        "--base",
        default=None,
        help="compare with this ref (default: upstream, origin/main, main)",
    )
    ap.add_argument(
        "--workers",
        type=int,
        default=None,
        help="parallel workers (default: from free memory)",
    )
    ap.add_argument(
        "--dry-run", action="store_true", help="say what would run, run nothing"
    )
    ap.add_argument(
        "files", nargs="*", help="check these files instead of the git changes"
    )
    a = ap.parse_args(argv)

    base = default_base() if a.base is None else a.base
    changed = sorted(a.files) if a.files else changed_files(base)
    if not changed:
        print(f"nothing changed (base: {base or 'none, uncommitted only'})")
        return 0
    sel = select(changed, python_tests(), page_tests())
    n = workers(a.workers)
    against = "(given)" if a.files else "vs " + (base or "HEAD")
    print(f"{len(changed)} changed file(s) {against}; {n} worker(s)")
    for path in sel.everything:
        cmd = (
            "uv run pytest -n auto"
            if not path.startswith("frontend/")
            else "cd frontend && npm test"
        )
        print(f"  note: {path} touches every test; before merging run: {cmd}")
    tmp = Path(
        tempfile.mkdtemp(
            prefix="mf-check-", dir="/private/tmp" if sys.platform == "darwin" else None
        )
    )
    jobs = plan_jobs(changed, sel, n, tmp)
    if a.dry_run:
        for t in sorted(sel.python | sel.page):
            print(f"  {t}  ({sel.why[t]})")
        for job in jobs:
            print(
                f"would run: {job.name}: {' '.join(job.argv[:8])}{' …' if len(job.argv) > 8 else ''}"
            )
        shutil.rmtree(tmp, ignore_errors=True)
        return 0
    started = time.monotonic()
    try:
        failed = run(jobs, tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    total = time.monotonic() - started
    print(f"{'all passed' if not failed else f'{failed} failed'} in {total:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
