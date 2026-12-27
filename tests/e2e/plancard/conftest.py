"""Fixtures for the plan card's walk (``tests/e2e/plancard``).

One sealed scratch MindFlock for the package: the preview's ``plan-card``
scenario (two plans waiting for your go: rate-limit-plan, short, with a
heading, a list and code; billing-rewrite-plan, 120 lines), booted by
``scripts/mfpreview`` with its own home, tmux socket and port. The parent
conftest decides whether the package runs (targeted, Chrome and Playwright
present); a failing test leaves a screenshot per page under
``tests/e2e/_artifacts/plancard/<test>/``.
"""

from __future__ import annotations

import json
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

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "plancard"
SCENARIO = "plan-card"
SIZES = {"desk": (1440, 900), "phone": (390, 844)}

#: What a person who has used the app has in the browser: the tour seen, no
#: tips (the preview's shots set the same keys).
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


@pytest.fixture(scope="package")
def fleet():
    """The plan-card preview, seeded; stopped after the package."""
    import atexit

    from mfpreview import scenarios
    from mfpreview.sandbox import Sandbox, call
    from mfpreview.shots import seen_floor

    parent = tempfile.gettempdir()
    run_dir = Path(tempfile.mkdtemp(prefix="mfplan-run-", dir=parent))
    sb = Sandbox(scenario=SCENARIO, scratch_parent=parent, run_dir=run_dir)
    atexit.register(sb.stop)
    sb.start(timeout=90)
    try:
        sb.made = scenarios.seed(sb, SCENARIO)
        # As the preview's shots do: What moved and What's new stay shut.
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
def surface(request, _browser, fleet):
    """``surface(kind, where="")``: a fresh page of ``kind`` (desk or phone)
    at ``where`` (a hash; the phone opens ``/m``), once the boot screen is
    gone."""
    from playwright.sync_api import expect

    opened = []

    def _open(kind: str, where: str = ""):
        w, h = SIZES[kind]
        phone = kind == "phone"
        ctx = _browser.new_context(
            viewport={"width": w, "height": h},
            is_mobile=phone,
            has_touch=phone,
            color_scheme="dark",
        )
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try {"
            " localStorage.setItem(k, kv[k]); } catch (e) {} } })();"
            % json.dumps(_LOCAL)
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(fleet.base_url + ("/m" if phone else "/" + where))
        if not phone:
            expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        opened.append((kind, ctx, page, errors))
        return page

    yield _open
    rep = getattr(request.node, "rep_call", None)
    keep = (rep is not None and rep.failed) or os.environ.get(
        "MINDFLOCK_E2E_SHOTS"
    ) == "1"
    for i, (kind, ctx, page, errors) in enumerate(opened):
        if keep:
            out = ARTIFACTS / _name(request)
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(out / ("%d-%s.png" % (i, kind))))
            except Exception:  # noqa: BLE001
                pass
            (out / ("%d-%s-errors.txt" % (i, kind))).write_text("\n".join(errors))
        ctx.close()
