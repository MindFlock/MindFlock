"""Fixtures for the rail-row geometry walk (``tests/e2e/railrows``).

The same sealed scratch MindFlock as the keyboard walks (the preview's
``v1-fleet`` scenario, booted by ``scripts/mfpreview``: its own home, tmux
socket and port), and a page opener that can also dress the rows: a long
name, a session whose folder is gone, a window of its own, and the rail at
any width, density, theme and scale.

The parent conftest decides whether the package runs (targeted, Chrome and
Playwright present). A failing walk leaves a screenshot under
``tests/e2e/_artifacts/railrows/<test>/``.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from tests.e2e.a11y.conftest import _LOCAL, fleet  # noqa: F401  (the fixture)

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "railrows"

#: The rows the walk adds to the scenario's, by patching the list the page
#: reads (``GET /api/instances``): nothing on the server changes.
LONG_NAME = "usage-report-for-the-monthly-billing-and-invoice-reconciliation"
DRESS = {
    # A long name: shortened in the middle, never pushing anything off.
    "usage-report": {"display_title": LONG_NAME},
    # Its folder is gone: the row's Delete word, always drawn.
    "theme-toggle": {"workspace_missing": True},
}


def _dress(rows):
    if not isinstance(rows, list):
        return rows
    for r in rows:
        extra = DRESS.get(str(r.get("title") or "")) if isinstance(r, dict) else None
        if extra:
            r.update(extra)
    return rows


@pytest.fixture
def rail(request, _browser, fleet):  # noqa: F811
    """``rail(width=260, density="comfortable", theme="dark", scale=1,
    popout="docs-refresh")``: a fresh page on Terminals with the rail at
    that width (a 220 px rail is below the resizer's floor: drawn by a
    style, as a narrow window's drawer is), once the boot screen is gone.
    Moving and fading are off (Reduce motion), so a measure after a hover
    reads the end state. ``popout`` opens that session in a window of its
    own (a second page, the browser's pop-out) first."""
    from playwright.sync_api import expect

    opened = []

    def _open(
        width: int = 260,
        density: str = "comfortable",
        theme: str = "dark",
        scale: float = 1,
        popout: str | None = "docs-refresh",
    ):
        ctx = _browser.new_context(
            viewport={"width": 1280, "height": 900},
            color_scheme="dark",
            reduced_motion="reduce",
            device_scale_factor=scale,
        )
        kv = dict(_LOCAL)
        kv.update(
            {
                "mf_view": "grid",
                "mf_density": density,
                "cs_theme": theme,
                "mf_reduce_motion": "true",
                "mf_sidebar_w": str(max(260, width)),
            }
        )
        ctx.add_init_script(
            "(() => { const kv = %s; for (const k in kv) { try {"
            " localStorage.setItem(k, kv[k]); } catch (e) {} } })();" % json.dumps(kv)
        )

        def _patch(route):
            # Never let a dropped poll fail the walk: an unpatched answer is
            # still the scenario's list.
            try:
                resp = route.fetch()
            except Exception:  # noqa: BLE001
                try:
                    route.continue_()
                except Exception:  # noqa: BLE001
                    pass
                return
            try:
                body = json.dumps(_dress(resp.json()))
                route.fulfill(response=resp, body=body)
            except Exception:  # noqa: BLE001
                try:
                    route.fulfill(response=resp)
                except Exception:  # noqa: BLE001
                    pass

        ctx.route(re.compile(r".*/api/instances(\?.*)?$"), _patch)

        def _settings(route):
            # The density is the server's ui.density (localStorage is only the
            # first paint): the scratch server says comfortable, so this
            # combo's density is put in its answer, or compact comes and goes.
            try:
                if route.request.method != "GET":
                    route.continue_()
                    return
                resp = route.fetch()
                body = resp.json()
                doc = (
                    body.get("settings")
                    if isinstance(body.get("settings"), dict)
                    else {}
                )
                ui = doc.get("ui") if isinstance(doc.get("ui"), dict) else {}
                body["settings"] = {**doc, "ui": {**ui, "density": density}}
                route.fulfill(response=resp, body=json.dumps(body))
            except Exception:  # noqa: BLE001
                try:
                    route.continue_()
                except Exception:  # noqa: BLE001
                    pass

        ctx.route(re.compile(r".*/api/settings(\?.*)?$"), _settings)

        def _prefs(route):
            # The theme is the synced `theme` pref (cs_theme is only the first
            # paint): the server's answer carries this combo's.
            try:
                if route.request.method != "GET":
                    route.continue_()
                    return
                resp = route.fetch()
                body = resp.json()
                into = (
                    body.get("prefs") if isinstance(body.get("prefs"), dict) else body
                )
                into["theme"] = theme
                into["reduce_motion"] = True
                route.fulfill(response=resp, body=json.dumps(body))
            except Exception:  # noqa: BLE001
                try:
                    route.continue_()
                except Exception:  # noqa: BLE001
                    pass

        ctx.route(re.compile(r".*/api/prefs(\?.*)?$"), _prefs)
        errors = []
        if popout:
            pop = ctx.new_page()
            pop.goto(
                fleet.base_url + "/?popout=" + popout, wait_until="domcontentloaded"
            )
        page = ctx.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(fleet.base_url + "/", wait_until="domcontentloaded")
        expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        if width < 260:
            page.add_style_tag(content="body { --sidebar-w: %dpx !important; }" % width)
        expect(
            page.locator("#sidebar li.inst[data-title='orchestrator']")
        ).to_be_visible(timeout=30_000)
        page.wait_for_timeout(400)
        on = page.evaluate("document.documentElement.dataset.density || 'comfortable'")
        assert on == density, "asked for %s, the page is %s" % (density, on)
        opened.append(
            (ctx, page, errors, "%s-%s-%s-%s" % (width, density, theme, scale))
        )
        return page

    yield _open
    rep = getattr(request.node, "rep_call", None)
    keep = (rep is not None and rep.failed) or os.environ.get(
        "MINDFLOCK_E2E_SHOTS"
    ) == "1"
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])
    for ctx, page, errors, label in opened:
        if keep and not page.is_closed():
            out = ARTIFACTS / name
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.locator("#sidebar").screenshot(path=str(out / (label + ".png")))
            except Exception:  # noqa: BLE001
                pass
            (out / (label + "-errors.txt")).write_text("\n".join(errors))
        ctx.close()
