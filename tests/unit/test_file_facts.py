"""A changed file's facts for the Diff tab (core/file_facts.py, OD-82):
``also_changed_by`` across two worktrees of one repo, ``imported_by`` off the
import index, and ``GET /api/instances/{title}/diff/facts``.

Hermetic: ``server.ENGINE.instances`` is replaced with fake sessions over
real throwaway git repos (one repo, two worktrees, the way two sessions sit).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.session.storage import Status
from backend.web import server
from backend.web.core import code_map
from backend.web.core import file_facts

client = TestClient(server.app)


def _git(cwd, *args) -> str:
    cp = subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0, cp.stderr + cp.stdout
    return cp.stdout.strip()


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


class _FakeInst:
    InPlace = False

    def __init__(self, title: str, wt: str, started: bool = True):
        self.Title = title
        self.Branch = title
        self.Path = wt
        self.Status = Status.Running
        self.Program = "claude"
        self.ExtraEnv: dict = {}
        self._wt = wt
        self._started = started

    def Started(self):  # noqa: N802
        return self._started

    def GetWorktreePath(self):  # noqa: N802
        return self._wt


@pytest.fixture(autouse=True)
def _hermetic(monkeypatch):
    monkeypatch.setattr(server.ENGINE, "instances", {}, raising=False)
    monkeypatch.setattr(server.ENGINE, "save", lambda **kw: None)
    # The change lists are cached per worktree on its fingerprint; each test
    # builds fresh repos, but keep the caches from leaking across tests.
    code_map._CHANGED_CACHE.clear()


@pytest.fixture
def two(tmp_path, monkeypatch):
    """One repo, two worktrees (csv-export, billing-export) forked at the
    same commit, as two sessions sit."""
    main = tmp_path / "repo"
    main.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(main)], check=True)
    _write(main, "src/billing/export_csv.py", "ROWS = 1\n")
    _write(main, "src/billing/report.py", "from src.billing import export_csv\n")
    _write(main, "src/billing/invoice.py", "from src.billing.export_csv import ROWS\n")
    _write(main, "src/other.py", "X = 1\n")
    _write(main, "README.md", "hi\n")
    _git(main, "add", "-A")
    _git(main, "commit", "-qm", "init")
    base = _git(main, "rev-parse", "HEAD")
    a = tmp_path / "csv-export"
    b = tmp_path / "billing-export"
    _git(main, "worktree", "add", "-q", "-b", "csv-export", str(a), base)
    _git(main, "worktree", "add", "-q", "-b", "billing-export", str(b), base)
    monkeypatch.setattr(server, "_session_fork_point", lambda inst, wt: base)
    ia = _FakeInst("csv-export", str(a))
    ib = _FakeInst("billing-export", str(b))
    server.ENGINE.instances.update({"csv-export": ia, "billing-export": ib})
    return {"a": a, "b": b, "ia": ia, "ib": ib, "main": main, "base": base}


def _row(out: dict, path: str) -> dict:
    return next(f for f in out["files"] if f["path"] == path)


def test_each_session_names_the_other_on_the_file_both_changed(two):
    # csv-export commits its change (unmerged); billing-export leaves its
    # uncommitted: both count.
    _write(two["a"], "src/billing/export_csv.py", "ROWS = 2\n")
    _git(two["a"], "commit", "-qam", "csv")
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    _write(two["b"], "src/other.py", "X = 2\n")

    fa = file_facts.facts(two["ia"], str(two["a"]))
    fb = file_facts.facts(two["ib"], str(two["b"]))

    assert [f["path"] for f in fa["files"]] == ["src/billing/export_csv.py"]
    assert _row(fa, "src/billing/export_csv.py")["also_changed_by"] == [
        "billing-export"
    ]
    assert _row(fb, "src/billing/export_csv.py")["also_changed_by"] == ["csv-export"]
    # a file only one session changed names nobody
    assert _row(fb, "src/other.py")["also_changed_by"] == []
    assert _row(fb, "src/other.py")["also_more"] == 0


def test_imported_by_counts_the_files_that_import_it(two):
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    _write(two["b"], "src/other.py", "X = 2\n")
    out = file_facts.facts(two["ib"], str(two["b"]))
    # report.py and invoice.py import export_csv; nothing imports other.py
    assert _row(out, "src/billing/export_csv.py")["imported_by"] == 2
    assert _row(out, "src/other.py")["imported_by"] == 0
    assert out["imports_partial"] is False
    row = _row(out, "src/billing/export_csv.py")
    assert row["status"] == "M" and row["added"] == 1 and row["removed"] == 1


def test_a_session_that_is_not_started_or_on_another_repo_is_not_named(two, tmp_path):
    _write(two["a"], "src/billing/export_csv.py", "ROWS = 2\n")
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    two["ia"]._started = False
    out = file_facts.facts(two["ib"], str(two["b"]))
    assert _row(out, "src/billing/export_csv.py")["also_changed_by"] == []

    # another repo with the same relative path is a different file
    other = tmp_path / "elsewhere"
    other.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(other)], check=True)
    _write(other, "src/billing/export_csv.py", "A = 1\n")
    _git(other, "add", "-A")
    _git(other, "commit", "-qm", "x")
    _write(other, "src/billing/export_csv.py", "A = 2\n")
    server.ENGINE.instances["elsewhere"] = _FakeInst("elsewhere", str(other))
    out = file_facts.facts(two["ib"], str(two["b"]))
    assert _row(out, "src/billing/export_csv.py")["also_changed_by"] == []


def test_a_session_sharing_this_folder_is_not_named(two):
    # two in-place sessions on one working tree: nothing lands second
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    server.ENGINE.instances["twin"] = _FakeInst("twin", str(two["b"]))
    out = file_facts.facts(two["ib"], str(two["b"]))
    assert _row(out, "src/billing/export_csv.py")["also_changed_by"] == []


def test_names_are_capped_and_the_rest_counted(two, monkeypatch):
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    names = ["s%02d" % i for i in range(file_facts.MAX_NAMES + 3)]
    monkeypatch.setattr(
        file_facts,
        "others_changed",
        lambda inst, wt, instances=None: {
            n: {"src/billing/export_csv.py"} for n in names
        },
    )
    row = _row(file_facts.facts(two["ib"], str(two["b"])), "src/billing/export_csv.py")
    assert row["also_changed_by"] == names[: file_facts.MAX_NAMES]
    assert row["also_more"] == 3


def test_no_changes_is_an_empty_list(two):
    assert file_facts.facts(two["ib"], str(two["b"]))["files"] == []


def test_for_guest_drops_names_outside_the_reach():
    out = {
        "files": [
            {"path": "a.py", "also_changed_by": ["mine", "theirs"], "also_more": 4},
        ],
        "imports_partial": False,
    }
    g = file_facts.for_guest(out, ["mine"])
    assert g["files"][0]["also_changed_by"] == ["mine"]
    assert g["files"][0]["also_more"] == 0
    # the original is untouched
    assert out["files"][0]["also_changed_by"] == ["mine", "theirs"]


def test_route_answers_the_facts(two):
    _write(two["a"], "src/billing/export_csv.py", "ROWS = 2\n")
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    r = client.get("/api/instances/billing-export/diff/facts")
    assert r.status_code == 200, r.text
    body = r.json()
    row = _row(body, "src/billing/export_csv.py")
    assert row["also_changed_by"] == ["csv-export"]
    assert row["imported_by"] == 2
    assert isinstance(body["at"], float)


def test_route_404_for_an_unknown_session():
    r = client.get("/api/instances/nobody/diff/facts")
    assert r.status_code == 404


def test_route_409_without_a_workspace(tmp_path):
    server.ENGINE.instances["gone"] = _FakeInst("gone", str(tmp_path / "missing"))
    r = client.get("/api/instances/gone/diff/facts")
    assert r.status_code == 409


def test_route_filters_names_for_a_guest(two, monkeypatch):
    _write(two["a"], "src/billing/export_csv.py", "ROWS = 2\n")
    _write(two["b"], "src/billing/export_csv.py", "ROWS = 3\n")
    from backend.web.core import guests

    monkeypatch.setattr(guests, "scope_guest", lambda scope: {"label": "g"})
    monkeypatch.setattr(guests, "reach", lambda g: ["billing-export"])
    r = client.get("/api/instances/billing-export/diff/facts")
    assert r.status_code == 200, r.text
    assert _row(r.json(), "src/billing/export_csv.py")["also_changed_by"] == []
