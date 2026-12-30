"""Fixtures for Projects' journeys (``tests/e2e/projects``).

A sealed scratch MindFlock (the preview's ``projects`` scenario, booted by
``scripts/mfpreview``: its own home, tmux socket and port), whose
``core.projects`` answers come from the scenario's stand-in
(``scripts/preview_scenarios/projects_fake_ext.py``): invented projects in
every state, offers, forty loose sessions, and Tell and told, which the
real server does not have yet. The real routes still answer, with their
guest and phone checks.

``scene("seven")`` starts a scene afresh before a journey; ``prove(id)``
makes a project's next point true, as a live check would, and sends
``projects.changed``. The parent conftest decides whether the package runs
(targeted, Chrome and Playwright present). A failing journey leaves a
screenshot under ``tests/e2e/_artifacts/projects/<test>/``.
"""

from __future__ import annotations

import itertools
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS = str(REPO_ROOT / "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "projects"
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}
_FRESH = itertools.count(1)


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


@pytest.fixture(scope="package")
def pj():
    """The projects preview; stopped after the package."""
    import atexit

    import preview_scenarios
    from mfpreview import scenarios
    from mfpreview.sandbox import Sandbox, call
    from mfpreview.shots import seen_floor

    if "projects" not in scenarios.SCENARIOS:
        preview_scenarios.register(scenarios)
    parent = tempfile.gettempdir()
    run_dir = Path(tempfile.mkdtemp(prefix="mfpj-run-", dir=parent))
    sb = Sandbox(scenario="projects", scratch_parent=parent, run_dir=run_dir)
    atexit.register(sb.stop)
    sb.start(timeout=90)
    try:
        sb.made = scenarios.seed(sb, "projects")
        try:
            version = str(
                call(sb.base_url, "GET", "/api/remote/hello")[1].get("version") or ""
            )
        except Exception:  # noqa: BLE001
            version = ""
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
def scene(pj):
    """``scene(name)``: the stand-in's scene, started afresh."""

    def _set(name: str) -> None:
        f = pj.scratch / "extensions" / "projects-fake" / "scene.txt"
        # Whole or not at all: the server may read it at any moment.
        tmp = f.with_suffix(".tmp")
        tmp.write_text("%s %d" % (name, next(_FRESH)))
        os.replace(tmp, f)

    return _set


@pytest.fixture
def prove(pj):
    """``prove(project_id)``: its next open point becomes true."""

    def _prove(pid: str) -> None:
        status, _ = pj.call("POST", "/api/_preview/projects/prove", {"id": pid})
        assert status == 200, status

    return _prove


@pytest.fixture
def open_page(request, _browser, pj):
    """``open_page(where="", w=1280, h=800, theme="dark")``: a fresh page on
    the projects preview (``where`` a hash), once the boot screen is gone.
    Copy is allowed (the clipboard permissions), as for a person."""
    import json

    from playwright.sync_api import expect

    opened = []

    def _open(where: str = "", w: int = 1280, h: int = 800, theme: str = "dark"):
        ctx = _browser.new_context(
            viewport={"width": w, "height": h}, color_scheme=theme
        )
        try:
            ctx.grant_permissions(
                ["clipboard-read", "clipboard-write"], origin=pj.base_url
            )
        except Exception:  # noqa: BLE001 — an older Chrome: Copy falls back
            pass
        local = dict(_LOCAL, cs_theme=theme)
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try { localStorage.setItem(k, kv[k]); } catch (e) {} } })();"
            % json.dumps(local)
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(pj.base_url + "/" + where)
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        opened.append((ctx, page, errors))
        page.errors = errors
        return page

    yield _open
    rep = getattr(request.node, "rep_call", None)
    for i, (ctx, page, errors) in enumerate(opened):
        if rep is not None and rep.failed:
            out = ARTIFACTS / _name(request)
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(out / ("page-%d.png" % i)), full_page=True)
            except Exception:  # noqa: BLE001
                pass
            (out / ("errors-%d.txt" % i)).write_text("\n".join(errors))
        ctx.close()
