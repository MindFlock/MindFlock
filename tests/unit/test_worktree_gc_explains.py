"""Cleanup that explains itself (backend/web/core/worktree_gc.py and
worktree_gc_driver.py): gitignored files that exist only in a worktree are
named and saved before it goes, every reason is also a closed code, and
"ignore this one" lasts until the item changes. Throwaway repositories only."""

from __future__ import annotations

import os

from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as drv
from tests.unit.test_worktree_gc import (
    LATER,
    add_wt,
    commit,
    env,
    git,
    items,
    recheck_with,
)  # noqa: F401


def _ignore(env_, text=".env*\nnode_modules/\n*.log\nlocal/\n"):
    commit(env_["repo"], ".gitignore", text)


def test_at_risk_lists_only_files_that_exist_nowhere_else(env):
    _ignore(env)
    with open(os.path.join(env["repo"], ".env.shared"), "w") as f:
        f.write("SAME=1\n")
    wt = add_wt(env, "risky")
    for rel, text in {
        ".env": "SECRET=only-here\n",
        ".env.shared": "SAME=1\n",  # byte-identical in the main checkout
        "node_modules/x/index.js": "dep\n",  # rebuilt by a tool
        "debug.log": "noise\n",
        "local/config.json": "{}\n",
        ".mindflock_setup.json": "{}\n",  # MindFlock's own
    }.items():
        p = os.path.join(wt, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)
    risk = gc.at_risk_ignored(wt, env["repo"])
    assert risk["complete"] is True
    assert risk["files"] == [".env", "local/config.json"]  # .env first
    assert risk["count"] == 2 and risk["bytes"] > 0


def test_a_clone_has_nothing_to_compare_with(env):
    _ignore(env)
    wt = add_wt(env, "c")
    with open(os.path.join(wt, ".env"), "w") as f:
        f.write("A=1\n")
    assert gc.at_risk_ignored(wt, "")["files"] == [".env"]


def test_kept_reasons_carry_closed_codes_index_for_index(env):
    wt = add_wt(env, "busy")
    with open(os.path.join(wt, "README"), "a") as f:
        f.write("edit\n")
    with open(os.path.join(wt, "new.txt"), "w") as f:
        f.write("n\n")
    usage = gc.Usage(
        repos=[env["repo"]], in_use={gc.norm(wt): "session 'busy' (running)"}
    )
    it = items(env, usage)["busy"]
    assert len(it["blockers"]) == len(it["kept"])
    assert set(it["blockers"]) >= {gc.B_IN_USE, gc.B_UNCOMMITTED, gc.B_UNTRACKED}
    assert all(b in gc.BLOCKERS for b in it["blockers"])


def test_a_safe_item_carries_its_reasons(env):
    add_wt(env, "done")
    it = items(env)["done"]
    assert it["safe"] and it["blockers"] == [] and it["kept"] == []
    assert gc.R_MERGED in it["reasons"] and gc.R_CLEAN in it["reasons"]
    assert gc.R_IDLE in it["reasons"]
    assert all(r in gc.REASONS for r in it["reasons"])


def test_ignored_files_that_exist_only_here_keep_it_from_clear(env, monkeypatch):
    """Clear takes only what may_go lets go (it used to save a folder's own
    .env aside and remove the folder): one that holds an ignored file that
    exists nowhere else stays, skipped with that reason and offered; the
    person's Remove of the one item saves it with the patch (below)."""
    from backend.web.core import finished_tidy as ft

    monkeypatch.setattr(ft, "_using_now", lambda path, usage: "")  # nothing runs
    _ignore(env)
    wt = add_wt(env, "withenv")
    with open(os.path.join(wt, ".env"), "w") as f:
        f.write("TOKEN=abc\n")
    it = items(env)["withenv"]
    assert it["safe"], it["kept"]  # listed by Disk cleanup's own rules
    assert it["at_risk"]["files"] == [".env"]
    res = gc.collect([it], recheck_with(env), root=env["root"])
    assert res["removed"] == [] and os.path.isfile(os.path.join(wt, ".env"))
    assert ".env" in res["skipped"][0]["reason"], res


def test_too_many_bytes_to_save_keeps_the_item(env, monkeypatch):
    _ignore(env)
    wt = add_wt(env, "huge")
    with open(os.path.join(wt, ".env"), "w") as f:
        f.write("x" * 100)
    monkeypatch.setattr(gc, "AT_RISK_SAVE_MAX", 10)
    it = items(env)["huge"]
    assert not it["safe"] and gc.B_IGNORED_FILES in it["blockers"]
    assert it["state"] == gc.HOLDS_WORK


def test_remove_on_request_moves_ignored_files_with_the_folder(env):
    _ignore(env)
    wt = add_wt(env, "wip")
    with open(os.path.join(wt, "README"), "a") as f:
        f.write("edit\n")
    with open(os.path.join(wt, ".env"), "w") as f:
        f.write("K=v\n")
    it = items(env)["wip"]
    res = gc.remove_one(it, confirmed=True, root=env["root"])
    assert res["ok"], res
    from backend.web.core import holding

    held = holding.find(wt)["folder"]
    assert open(os.path.join(held, ".env")).read() == "K=v\n"
    assert open(os.path.join(held, "README")).read().endswith("edit\n")


# ------------------------------------------------------------- dismissals


def _report_with(it):
    drv._publish({"items": [it], "summary": gc.summarize([it])})


def test_ignore_lasts_until_the_item_changes(env):
    _ignore(env)
    wt = add_wt(env, "keepme")
    it = items(env)["keepme"]
    assert it["safe"]
    _report_with(it)
    assert drv.dismiss(it["id"])["ok"]
    # The same state again: still ignored, never collected.
    again = items(env)["keepme"]
    drv.apply_dismissals([again])
    assert again["dismissed"] and not again["safe"]
    assert gc.B_DISMISSED in again["blockers"]
    plain = recheck_with(env)

    def recheck(x):  # what collect_now's re-check does
        fresh = plain(x)
        drv.apply_dismissals([fresh])
        return fresh

    res = gc.collect([it], recheck, root=env["root"])
    assert res["removed"] == [] and os.path.isdir(wt)
    # It changes (a new local-only file): it comes back.
    with open(os.path.join(wt, ".env"), "w") as f:
        f.write("NEW=1\n")
    changed = items(env)["keepme"]
    drv.apply_dismissals([changed])
    assert not changed.get("dismissed") and changed["safe"]


def test_ignore_ignores_age_and_size(env):
    add_wt(env, "aging")
    it = items(env)["aging"]
    later = dict(it, last_used=it["last_used"] + 999, size_bytes=12345)
    assert drv.fingerprint(it) == drv.fingerprint(later)
    moved = dict(it, head="0" * 40)
    assert drv.fingerprint(it) != drv.fingerprint(moved)


def test_show_again_undoes_ignore(env):
    add_wt(env, "back")
    it = items(env)["back"]
    _report_with(it)
    drv.dismiss(it["id"])
    drv.dismiss(it["id"], undo=True)
    fresh = items(env)["back"]
    drv.apply_dismissals([fresh])
    assert not fresh.get("dismissed") and fresh["safe"]


def test_dismiss_unknown_id_is_missing(env):
    _report_with({"id": "x", "path": "/nope"})
    assert drv.dismiss("nope")["missing"]


def _local():
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(
        server.app, client=("127.0.0.1", 50000), headers={"host": "127.0.0.1"}
    )


def test_dismiss_route(env):
    add_wt(env, "viaroute")
    it = items(env)["viaroute"]
    _report_with(it)
    c = _local()
    assert (
        c.post("/api/cleanup/dismiss", json={"id": it["id"]}).json()["dismissed"]
        is True
    )
    assert c.post("/api/cleanup/dismiss", json={"id": "zzz"}).status_code == 404
    assert c.post("/api/cleanup/dismiss", json={}).status_code == 400


def test_only_the_owner_can_dismiss(env):
    """A remote caller (not this device's owner) is refused, like every
    other cleanup route."""
    from fastapi.testclient import TestClient

    from backend.web import server

    add_wt(env, "notmine")
    it = items(env)["notmine"]
    _report_with(it)
    r = TestClient(server.app).post("/api/cleanup/dismiss", json={"id": it["id"]})
    assert r.status_code == 403
    assert not drv.dismissals()
