"""Fixtures for the round-8 rules (``tests/e2e/round8``).

One fleet for the whole package (:mod:`._fleet`: sixteen sessions on a sealed
scratch MindFlock, seeded in about ten seconds), and pages on it at the two
sizes a person uses: ``desk`` (1280 x 800) and ``narrow`` (the web app at
390 x 844), plus ``phone`` (``/m`` at 390 x 844, touch). The parent conftest
decides whether the package runs at all (targeted, Chrome and Playwright
present); a failing test leaves a screenshot per page it opened under
``tests/e2e/_artifacts/round8/<test>/``.

The modules run in their file order and share the fleet: ``test_r8_1_rules``
reads before it changes anything, ``test_r8_2_walk`` ships three sessions and
starts three, ``test_r8_3_stop_all`` stops everything last.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from tests.e2e.round8 import _fleet

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "round8"
SIZES = {"desk": (1280, 800), "narrow": (390, 844), "phone": (390, 844)}

#: What a person who has used the app has in the browser: the tour seen, no
#: tips (the preview's shots set the same keys).
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}
_INIT = (
    "(() => { const kv = %s; for (const k in kv) { try {"
    " if (!sessionStorage.getItem('r8:' + k)) { localStorage.setItem(k, kv[k]);"
    " sessionStorage.setItem('r8:' + k, '1'); } } catch (e) {} } })();"
    % json.dumps(_LOCAL)
)


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


@pytest.fixture(scope="package")
def fleet():
    """The seeded fleet (a :class:`_fleet.FleetSandbox`); ``fleet.made`` is
    the seed's summary. Seeding problems fail every test that uses it, with
    the problems in the message."""
    import atexit

    sb = _fleet.boot()
    # Also on Ctrl+C, when pytest may skip fixture teardown; a SIGKILL is the
    # watchdog's (_fleet.boot). stop() is safe twice.
    atexit.register(sb.stop)
    try:
        made = _fleet.seed(sb)
        sb.made = made
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        (ARTIFACTS / "fleet.json").write_text(json.dumps(made, indent=1, default=str))
        assert not made["problems"], "the fleet did not seed: %s" % made["problems"]
        sb.timeline = _fleet.Timeline(sb)
        yield sb
    finally:
        try:
            ARTIFACTS.mkdir(parents=True, exist_ok=True)
            shutil.copy(sb.log_path, ARTIFACTS / "server.log")
            (ARTIFACTS / "gh-calls.json").write_text(
                json.dumps(sb.gh_calls(), indent=1)
            )
            if getattr(sb, "timeline", None) is not None:
                (ARTIFACTS / "decisions-timeline.json").write_text(
                    json.dumps(sb.timeline.stop(), indent=1)
                )
        except OSError:
            pass
        sb.stop()
        # The end-of-run check: nothing of the fleet is left running.
        left = _fleet.leftovers(sb)
        if left:
            pytest.fail(
                "the fleet's teardown left %s (removed now)" % ", ".join(left),
                pytrace=False,
            )


@pytest.fixture
def surface(request, _browser, fleet):
    """``surface(kind, where="")``: a fresh page of ``kind`` (desk, narrow or
    phone) opened at ``where`` (a hash such as ``#needs-you``; the phone
    opens ``/m``), once the boot screen is gone. No ``where`` is Terminals
    (``#terminals``), the place these journeys start from: a bare address
    lands on Home now (test_leaving_and_returning.py opens one)."""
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
        ctx.add_init_script(_INIT)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        where = where or "#terminals"
        url = fleet.base_url + ("/m" if phone else "/") + (where if not phone else "")
        page.goto(url)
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
