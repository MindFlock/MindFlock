"""Fixtures for the live round (``tests/e2e/liveround``).

Each test boots its own sandbox (:mod:`._round`: a scratch MindFlock, the
acting stand-in agent, the project ``shop-web`` and its live page on
127.0.0.1) and opens the pages a person has: the desk (1280 x 800, Needs
you > Not done yet open) and the phone (``/m`` at 390 x 844). The parent
conftest decides whether the package runs at all (targeted, Chrome and
Playwright present). A failing test leaves screenshots, the server log, the
stand-in's log and the prompts it was sent under
``tests/e2e/_artifacts/liveround/<test>/``; the prompts are kept for a
passing test too (``prompts.txt``).
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from tests.e2e.liveround import _round

ARTIFACTS = Path(__file__).resolve().parents[1] / "_artifacts" / "liveround"
_LOCAL = {"mf_welcome_tour": "true", "mf_hints": "false"}
_INIT = (
    "(() => { const kv = %s; for (const k in kv) { try {"
    " if (!sessionStorage.getItem('lr:' + k)) { localStorage.setItem(k, kv[k]);"
    " sessionStorage.setItem('lr:' + k, '1'); } } catch (e) {} } })();"
    % json.dumps(_LOCAL)
)


def _name(request) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.nodeid.split("::", 1)[-1])


@pytest.fixture
def live(request):
    """A booted :class:`_round.LiveSandbox` with its live page served."""
    import atexit

    sb = _round.boot()
    atexit.register(sb.stop)
    try:
        yield sb
    finally:
        out = ARTIFACTS / _name(request)
        out.mkdir(parents=True, exist_ok=True)
        try:
            (out / "prompts.txt").write_text(
                "\n\n".join(
                    "===== %s =====\n%s" % (p.name, p.read_text())
                    for p in sorted((sb.scratch / "prompts").glob("*.txt"))
                )
                if (sb.scratch / "prompts").is_dir()
                else ""
            )
            (out / "agent.log").write_text(sb.agent_log())
            shutil.copy(sb.log_path, out / "server.log")
            (out / "timeline.json").write_text(
                json.dumps(getattr(sb, "timeline", []), indent=1, default=str)
            )
        except OSError:
            pass
        sb.stop()


@pytest.fixture
def pages(request, _browser, live):
    """``(desk, phone)``: the desk on Needs you > Not done yet, the phone on
    ``/m`` Home."""
    from playwright.sync_api import expect

    opened = []

    def _open(kind: str):
        phone = kind == "phone"
        ctx = _browser.new_context(
            viewport=(
                {"width": 390, "height": 844}
                if phone
                else {"width": 1280, "height": 800}
            ),
            is_mobile=phone,
            has_touch=phone,
            color_scheme="dark",
        )
        ctx.add_init_script(_INIT)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(live.base_url + ("/m" if phone else "/"))
        if not phone:
            expect(page.locator("#boot-loading")).to_have_count(0, timeout=30_000)
        opened.append((kind, ctx, page, errors))
        return page

    desk = _open("desk")
    phone = _open("phone")
    yield desk, phone
    rep = getattr(request.node, "rep_call", None)
    keep = (rep is not None and rep.failed) or os.environ.get(
        "MINDFLOCK_E2E_SHOTS"
    ) == "1"
    for kind, ctx, page, errors in opened:
        if keep:
            out = ARTIFACTS / _name(request)
            out.mkdir(parents=True, exist_ok=True)
            try:
                page.screenshot(path=str(out / ("end-%s.png" % kind)))
            except Exception:  # noqa: BLE001
                pass
            (out / ("%s-errors.txt" % kind)).write_text("\n".join(errors))
        ctx.close()
