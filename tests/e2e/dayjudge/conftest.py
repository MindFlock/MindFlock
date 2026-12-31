"""Fixtures for the whole-day judge's journeys (``tests/e2e/dayjudge``).

Each journey here is a fault the judge of the assembled 1.0 build found while
walking one continuous day in a scratch MindFlock; it fails until the fault
is fixed. They run on the round-8 fleet (:mod:`tests.e2e.round8._fleet`:
sixteen sessions in two projects on a sealed scratch MindFlock with the stub
agent, the agent cap raised past the fleet), booted once for the package.

Pages come at the sizes a person uses: ``desk`` (1280 x 800) and ``phone``
(``/m`` at 390 x 844, touch). A failing test leaves a screenshot per page it
opened under ``tests/e2e/_artifacts/dayjudge/<test>/``.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from tests.e2e.round8 import _fleet

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "dayjudge"
SIZES = {"desk": (1280, 800), "phone": (390, 844)}

#: A person who has used the app: the tour seen, no tips.
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}
_INIT = (
    "(() => { const kv = %s; for (const k in kv) { try {"
    " if (!sessionStorage.getItem('dj:' + k)) { localStorage.setItem(k, kv[k]);"
    " sessionStorage.setItem('dj:' + k, '1'); } } catch (e) {} } })();"
    % json.dumps(_LOCAL)
)


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


@pytest.fixture(scope="package")
def fleet():
    """The seeded round-8 fleet (a :class:`_fleet.FleetSandbox`)."""
    import atexit

    sb = _fleet.boot()
    atexit.register(sb.stop)
    try:
        made = _fleet.seed(sb)
        sb.made = made
        assert not made["problems"], "the fleet did not seed: %s" % made["problems"]
        yield sb
    finally:
        try:
            ARTIFACTS.mkdir(parents=True, exist_ok=True)
            shutil.copy(sb.log_path, ARTIFACTS / "server.log")
        except OSError:
            pass
        sb.stop()
        _fleet.leftovers(sb)


@pytest.fixture
def surface(request, _browser, fleet):
    """``surface(kind, where="#home")``: a fresh page of ``kind`` (desk or
    phone) at ``where``; the phone opens ``/m``. Returns the page once the
    boot screen is gone."""
    from playwright.sync_api import expect

    opened = []

    def _open(kind: str, where: str = "#home"):
        w, h = SIZES[kind]
        phone = kind == "phone"
        ctx = _browser.new_context(
            viewport={"width": w, "height": h},
            is_mobile=phone,
            has_touch=phone,
            color_scheme="dark",
        )
        ctx.add_init_script(_INIT)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        url = fleet.base_url + ("/m" if phone else "/" + where)
        page.goto(url)
        if not phone:
            expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
            got = page.get_by_role("button", name="Got it")
            try:
                got.click(timeout=4_000)
            except Exception:  # noqa: BLE001 — "What moved" is not always shown
                pass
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
