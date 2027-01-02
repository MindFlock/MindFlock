"""w200: what a person kept before projects sorted themselves carries over
unchanged. ``fixtures/projects/store-v1-before-w200.json`` was written by
the version before (offers and "Keep / Not one"): one project kept from an
offer, renamed, with an agreed finish line and "reports to" Dana; one made
by hand with a moved session and Lee; one offer answered "Not one". The
store's format did not change: the new version reads that file as it is,
writes nothing to it, and shows every kept field. Names and repositories
are invented."""

from __future__ import annotations

import json
import os
import shutil

import pytest

from backend.web.core import projects as P

FIXTURE = os.path.join(
    os.path.dirname(__file__), "fixtures", "projects", "store-v1-before-w200.json"
)

ROWS = [
    ("inv-1", "lin-inv-1", "acme-app", "Add the invoice export", "inv-export", ""),
    ("inv-2", "lin-inv-2", "acme-app", "", "inv-export", "inv-1"),
    ("theme-1", "lin-theme-1", "acme-web", "Add a theme toggle", "theme", ""),
    ("theme-2", "lin-theme-2", "acme-web", "", "theme", "theme-1"),
    ("docs-1", "lin-docs-1", "acme-docs", "Fix the typo", "typo", ""),
    ("docs-2", "lin-docs-2", "acme-docs", "", "typo", "docs-1"),
]


@pytest.fixture
def stored(monkeypatch):
    path = P.store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(FIXTURE, path)
    P._reset_for_tests()
    rows = [
        {
            "title": t,
            "lineage_id": lid,
            "repo": repo,
            "activity": "idle",
            "created_at": 1000.0 + i,
            "task": task,
            "branch": branch,
            "parent": parent,
        }
        for i, (t, lid, repo, task, branch, parent) in enumerate(ROWS)
    ]
    monkeypatch.setattr(P, "_rows", lambda: list(rows))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    return path


def test_every_kept_field_carries_over_unchanged(stored):
    with open(stored, "rb") as f:
        before = f.read()
    old = json.loads(before)
    listed = {r["id"]: r for r in P.board_list()["projects"]}
    inv, hand = "p-a610ba7c7c", "p-b0fb052541"
    # Both kept projects, under the names the person gave them.
    assert listed[inv]["name"] == "Invoice export for Dana" and listed[inv]["kept"]
    assert listed[hand]["name"] == "Hand made" and listed[hand]["kept"]
    # "reports to" is who waits for it, as kept.
    assert listed[inv]["reports_to"] == ["Dana"]
    assert listed[hand]["reports_to"] == ["Lee"]
    # The agreed finish line, word for word, still agreed.
    page = P.project_view(inv)
    assert [s["text"] for s in page["statements"]] == [
        s["text"] for s in old["projects"][inv]["finish"]["statements"]
    ]
    assert page["finish_line"]["agreed"] is True
    assert (
        page["finish_line"]["agreed_at"] == old["projects"][inv]["finish"]["agreed_at"]
    )
    assert [w["lineage_id"] for w in page["work"]] == ["lin-inv-1", "lin-inv-2"]
    # The moved session stays where the person put it; its branch brings
    # its lead along, as it did before (a certain link).
    assert [w["lineage_id"] for w in P.project_view(hand)["work"]] == [
        "lin-theme-2",
        "lin-theme-1",
    ]
    # "Not one" still holds: the docs effort is in no project.
    everywhere = {
        w["lineage_id"] for pid in listed for w in P.project_view(pid)["work"]
    }
    assert not everywhere & {"lin-docs-1", "lin-docs-2"}
    # Nothing else is left to sort: no derived project, nothing offered.
    assert [r for r in listed.values() if not r["kept"]] == []
    assert P.board_list()["offers"] == []
    # Reading wrote nothing: the file is byte for byte what it was.
    with open(stored, "rb") as f:
        assert f.read() == before
    # Settings sync still carries the same entries.
    assert P.sync_list()["%s~name" % inv] == "Invoice export for Dana"
