"""Fixtures for the journeys of "when will it be done" and "how far it goes
by itself" (``tests/e2e/projects_finish``).

Unlike ``tests/e2e/projects`` (whose answers come from a stand-in), these
run on the REAL ``core.projects``: a sealed scratch MindFlock (the preview's
``v1-fleet`` scenario through ``scripts/mfpreview``: its own home, tmux
socket and port) whose projects store and open-work store are seeded with
invented projects, and one real route held by its project's limit before
its merge. Every estimate and every limit sentence on screen is the real
server's. The parent conftest decides whether the package runs.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "projects_finish"
D = 86400
INVOICE = "p-1111111111"
THEME = "p-2222222222"
NOTES = "p-3333333333"


def _seed(sb) -> None:
    from mfpreview.sandbox import call

    now = time.time()
    rows = call(sb.base_url, "GET", "/api/instances")[1]
    lids = {r["title"]: r["lineage_id"] for r in rows if r.get("lineage_id")}

    def st(n, text, kinds, sess):
        return {
            "id": "s-%08x" % (0xA0 + n),
            "text": text,
            "proof_kinds": kinds,
            "sessions": [lids[s] for s in sess],
        }

    def proj(name, made, stmts, people, members, limit):
        return (
            {
                "name": name,
                "made": {"at": made, "from": "you"},
                "finish": {
                    "statements": stmts,
                    "agreed": True,
                    "agreed_at": made + 3600,
                    "edits": [],
                },
                "people": [{"name": n, "cares": [], "from": "you"} for n in people],
                "links": {},
                **({"limit": limit} if limit else {}),
            },
            {lids[m]: {"how": "person", "at": made} for m in members},
        )

    projects = {
        INVOICE: proj(
            "Invoice export",
            now - 4 * D,
            [
                st(
                    1,
                    "Finance can pick a month and get one CSV",
                    ["merged"],
                    ["search-index"],
                ),
                st(2, "Amounts keep two decimals", ["merged"], ["api-docs"]),
                st(
                    3,
                    "A month downloads in under a minute",
                    ["merged"],
                    ["billing-export"],
                ),
                st(4, "The export is in the API docs", ["merged"], ["billing-export"]),
                st(5, "Old exports are kept for a year", ["merged"], ["usage-report"]),
                st(
                    6,
                    "Finance signs off on a real month",
                    ["you_said"],
                    ["usage-report"],
                ),
            ],
            ["Sam Field"],
            ["search-index", "api-docs", "billing-export", "usage-report"],
            {"to": "ask", "track": 5},
        ),
        THEME: proj(
            "Dark theme",
            now - 2 * D,
            [st(7, "The docs show both themes", ["merged"], ["docs-refresh"])],
            [],
            ["docs-refresh"],
            {"to": "merge", "track": 5},
        ),
        # No level chosen: how every project starts, and every project made
        # before limits existed.
        NOTES: proj(
            "Release notes page",
            now - 3 * D,
            [st(8, "Each release has a page", ["merged"], ["release-notes"])],
            [],
            ["release-notes"],
            None,
        ),
    }
    path = sb.mf_home / "projects.json"
    data = json.loads(path.read_text()) if path.exists() else {"v": 1}
    for key in ("projects", "members"):
        data.setdefault(key, {})
    for pid, (p, ms) in projects.items():
        data["projects"][pid] = dict(p, id=pid)
        data["members"][pid] = ms
    path.write_text(json.dumps(data))
    wpath = sb.mf_home / "work_open.json"
    wo = (
        json.loads(wpath.read_text()) if wpath.exists() else {"version": 1, "items": {}}
    )
    wo.setdefault("items", {})
    for title, ago, n in (("search-index", 3.2, 311), ("api-docs", 1.5, 312)):
        at = now - ago * D
        wo["items"][lids[title]] = {
            "title": title,
            "repo": "acme-api",
            "merged_at": at,
            "seen_at": at,
            "pr_url": "https://example.test/acme/pull/%d" % n,
            "stage": "done",
            "done_at": at + 600,
            "check": {"state": "passed", "at": at + 600},
        }
    wpath.write_text(json.dumps(wo))
    status, _ = call(
        sb.base_url,
        "POST",
        "/api/flights/start",
        {
            "title": "api-docs",
            "steps": [
                {
                    "kind": "ship",
                    "config": {"lane": "merge"},
                    "title": "Merge when green",
                }
            ],
        },
    )
    assert status == 202, status


@pytest.fixture(scope="package")
def real():
    """The seeded scratch MindFlock; stopped after the package."""
    import atexit

    from mfpreview import scenarios
    from mfpreview.sandbox import Sandbox, call
    from mfpreview.shots import seen_floor

    parent = tempfile.gettempdir()
    run_dir = Path(tempfile.mkdtemp(prefix="mfpf-run-", dir=parent))
    sb = Sandbox(scenario="v1-fleet", scratch_parent=parent, run_dir=run_dir)
    atexit.register(sb.stop)
    sb.start(timeout=120)
    try:
        sb.made = scenarios.seed(sb, "v1-fleet")
        version = str(
            call(sb.base_url, "GET", "/api/remote/hello")[1].get("version") or ""
        )
        call(
            sb.base_url,
            "POST",
            "/api/prefs",
            {
                "welcome_tour": True,
                "hints": False,
                "whats_new_seen": seen_floor(version),
            },
        )
        _seed(sb)
        sb.call = lambda method, path, body=None: call(sb.base_url, method, path, body)
        yield sb
    finally:
        try:
            ARTIFACTS.mkdir(parents=True, exist_ok=True)
            (ARTIFACTS / "server.log").write_text(sb.log_tail(200_000))
        except OSError:
            pass
        sb.stop()
        shutil.rmtree(run_dir, ignore_errors=True)


@pytest.fixture
def open_page(request, _browser, real):
    """``open_page(path, w, h, theme)``: a fresh page once the boot screen is
    gone (``path`` "/#projects…" or "/m#projects…")."""
    from playwright.sync_api import expect

    opened = []

    def _open(path: str, w: int = 1280, h: int = 900, theme: str = "dark"):
        ctx = _browser.new_context(
            viewport={"width": w, "height": h}, color_scheme=theme
        )
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try { localStorage.setItem(k, kv[k]); } catch (e) {} } })();"
            % json.dumps(
                {"mf_welcome_tour": "true", "mf_hints": "false", "cs_theme": theme}
            )
        )
        page = ctx.new_page()
        errors: list = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(real.base_url + path)
        if not path.startswith("/m"):
            expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        opened.append((ctx, page))
        page.errors = errors
        return page

    yield _open
    rep = getattr(request.node, "rep_call", None)
    for i, (ctx, page) in enumerate(opened):
        if rep is not None and rep.failed:
            out = ARTIFACTS / request.node.name
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(out / ("page-%d.png" % i)), full_page=True)
            except Exception:  # noqa: BLE001
                pass
        ctx.close()
