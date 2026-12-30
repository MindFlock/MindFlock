"""Fixtures for the keyboard and screen-reader walks (``tests/e2e/a11y``).

One sealed scratch MindFlock for the whole package: the preview's
``v1-fleet`` scenario (thirteen sessions, one per state of SPEC §5.3, four on
routes, one on another computer), booted by ``scripts/mfpreview`` with its own
home, tmux socket and port. Every walk opens a fresh page on it with
``kb(where, ...)`` and drives it with keys only.

The parent conftest decides whether the package runs (targeted, Chrome and
Playwright present). A failing walk leaves a screenshot and the page's errors
under ``tests/e2e/_artifacts/a11y/<test>/``.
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

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "a11y"

#: What a person who has used the app has in the browser: the tour seen, no
#: tips (the preview's shots set the same keys).
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


#: The scenario the walks use: v1-fleet without its one slow step, the wait
#: (up to 90 s) for the server's PR poll to read theme-toggle's PR as merged.
#: No walk needs a landed session, and the package has two minutes in all.
SCENARIO = "v1-fleet-keys"


def _register_scenario() -> None:
    from mfpreview import scenarios

    if SCENARIO in scenarios.SCENARIOS:
        return
    spec = dict(scenarios.SCENARIOS["v1-fleet"])
    spec["after"] = [
        fn
        for fn in spec.get("after") or ()
        if not getattr(fn, "__name__", "").startswith("land_")
    ]
    spec["summary"] = "v1-fleet without the landed session (the keyboard walks')"
    scenarios.SCENARIOS[SCENARIO] = spec


@pytest.fixture(scope="package")
def fleet():
    """The v1-fleet preview, seeded; stopped after the package."""
    import atexit

    from mfpreview import scenarios
    from mfpreview.sandbox import Sandbox

    _register_scenario()
    parent = tempfile.gettempdir()
    run_dir = Path(tempfile.mkdtemp(prefix="mfa11y-run-", dir=parent))
    sb = Sandbox(scenario=SCENARIO, scratch_parent=parent, run_dir=run_dir)
    atexit.register(sb.stop)
    sb.start(timeout=90)
    try:
        made = scenarios.seed(sb, SCENARIO)
        sb.made = made
        # As the preview's shots do: the person is on 1.0 already, so What
        # moved and What's new do not open over a walk and take its focus.
        from mfpreview.sandbox import call
        from mfpreview.shots import seen_floor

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
        # The sandbox removes its scratch home; its run folder (a lock) is ours.
        shutil.rmtree(run_dir, ignore_errors=True)


@pytest.fixture
def kb(request, _browser, fleet):
    """``kb(where="", view=None, w=1280, h=800, reduce=False, phone=False,
    local=None, scale=1)``: a fresh page at ``where`` (a hash; the phone opens
    ``/m``), once the boot screen is gone. ``view`` seeds the main view the
    app opens on; ``local`` more of the browser's saved keys (the app's own
    Reduce motion switch is ``mf_reduce_motion``); ``scale`` the device pixel
    ratio (2 with a 640 x 400 window is 1280 x 800 at 200 % zoom). No
    ``where`` with the grid view is Terminals' own address (``#terminals``):
    a bare address lands on Home now, over the view these walks are about."""
    from playwright.sync_api import expect

    opened = []

    def _open(
        where: str = "",
        view: str = "grid",
        w: int = 1280,
        h: int = 800,
        reduce: bool = False,
        phone: bool = False,
        local: dict | None = None,
        scale: float = 1,
    ):
        ctx = _browser.new_context(
            viewport={"width": w, "height": h},
            is_mobile=phone,
            has_touch=phone,
            color_scheme="dark",
            reduced_motion="reduce" if reduce else "no-preference",
            device_scale_factor=scale,
        )
        kv = dict(_LOCAL)
        kv.update(local or {})
        if view:
            kv["mf_view"] = view
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try {"
            " if (!sessionStorage.getItem('a11y:' + k)) { localStorage.setItem(k, kv[k]);"
            " sessionStorage.setItem('a11y:' + k, '1'); } } catch (e) {} } })();"
            % json.dumps(kv)
        )
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        if not where and view == "grid":
            where = "#terminals"
        page.goto(fleet.base_url + ("/m" if phone else "/" + where))
        if not phone:
            expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        opened.append((ctx, page, errors))
        return page

    yield _open
    rep = getattr(request.node, "rep_call", None)
    keep = (rep is not None and rep.failed) or os.environ.get(
        "MINDFLOCK_E2E_SHOTS"
    ) == "1"
    for i, (ctx, page, errors) in enumerate(opened):
        if keep:
            out = ARTIFACTS / _name(request)
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(out / ("%d.png" % i)))
            except Exception:  # noqa: BLE001
                pass
            (out / ("%d-errors.txt" % i)).write_text("\n".join(errors))
        ctx.close()
