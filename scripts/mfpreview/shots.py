"""Screenshots of a running preview: Playwright (the dev group's
``playwright`` package) driving the system Chrome — the journey tests'
recipe, so no ``playwright install`` download is needed.

``--view`` names a place in the app:

* ``sky`` (default: the Sky's "All" tab), ``sky/<session>`` (that
  session's route), ``grid``;
* ``settings`` or ``settings/<screen>`` (general, appearance, providers, …);
* ``intake``, ``schedule``, ``new``, ``hub`` (Shared files open);
* 1.0: ``needs-you`` (0.24: Decisions), ``routes`` / ``routes/<tab>``,
  ``routes-canvas`` / ``routes-canvas/<session>`` (0.24: the Sky),
  ``settings/<section>`` (SPEC §9.3), ``firstrun/<agent|project|task>``
  (``#first-run/<step>``, its welcome tour kept);
* ``phone`` — the phone page ``/m`` (390 px wide unless ``--width``);
* ``#<anything>`` — a raw URL hash.

``--theme`` is ``dark`` / ``light`` (or ``all`` = both, or ``own`` = leave the
scenario home's own theme, surface and accent alone); ``--surface`` is a
surface set from Settings → Appearance (or ``all``). Several combinations
make several files: ``-o shot.png`` becomes ``shot-dark-oriole.png`` and so on.

The app pops a "needs you" card for a waiting session; the shot presses its
Later first (``--keep-popups`` keeps it). ``--click SELECTOR`` (repeatable,
Playwright selector syntax such as ``text=Stops``) clicks before shooting, to
open a menu or a dialog.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from mfpreview.sandbox import PreviewError, call

#: Settings → Appearance's surfaces ("" = Swallow, the default) — kept in
#: step with frontend/src/components/settings/screens/Appearance.tsx by
#: tests/unit/test_preview_sandbox.py.
SURFACES = (
    "",
    "raven",
    "heron",
    "owl",
    "wren",
    "magpie",
    "cardinal",
    "macaw",
    "pheasant",
    "oriole",
    "lorikeet",
    "roller",
    "goldfinch",
    "toucan",
    "quetzal",
    "greenjay",
    "gouldian",
    "mallard",
    "kingfisher",
    "peacock",
    "bluejay",
    "bunting",
    "violetear",
    "mandarin",
    "flamingo",
)
THEMES = ("dark", "light")
#: ``--theme own``: leave the scenario home's theme as it is.
OWN = "own"
SETTINGS_SCREENS = (
    "general",
    "connections",
    "notifications",
    "coding",
    "providers",
    "accounts",
    "localmodel",
    "orchestration",
    "workspace",
    "ide",
    "cleanup",
    "security",
    "appearance",
    "devices",
    "mobile",
    "voice",
    "peer",
    "extensions",
    "doctor",
    "logs",
    "advanced",
)
#: The 1.0 Settings page's sections (SPEC §9.3; ``#settings/<section>``).
#: The 0.24 screens above stay valid: 1.0 redirects them (SPEC §14.1).
SETTINGS_SECTIONS_1_0 = (
    "general",
    "appearance",
    "notifications",
    "voice",
    "keyboard",
    "agents",
    "accounts",
    "teams",
    "new-work",
    "routes",
    "projects",
    "cleanup",
    "computers",
    "phone",
    "people",
    "access",
    "health",
    "updates",
    "extensions",
    "experimental",
)
#: The first run's three steps (SPEC §10.1): ``--view firstrun/<step>``.
FIRSTRUN_STEPS = ("agent", "project", "task")
VIEWS = (
    "sky",
    "sky/<session>",
    "grid",
    "settings",
    "settings/<section>",
    "intake",
    "schedule",
    "new",
    "hub",
    "decisions",
    "needs-you",
    "routes",
    "routes-canvas",
    "firstrun/<agent|project|task>",
    "phone",
    "#<hash>",
)


def chrome_binary() -> Optional[str]:
    env = os.environ.get("MINDFLOCK_CHROME", "").strip()
    if env and os.access(env, os.X_OK):
        return env
    for name in (
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
    ):
        p = shutil.which(name)
        if p:
            return p
    # macOS keeps Chrome in its app bundle, off PATH.
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    if os.access(mac, os.X_OK):
        return mac
    return None


def missing() -> Optional[str]:
    """Why shots cannot run here, or None."""
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:  # noqa: BLE001
        return (
            "screenshots need the playwright package from the dev group: "
            "`uv sync --group dev --group web`, then run through `uv run`"
        )
    if chrome_binary() is None:
        return "screenshots need Chrome or Chromium on PATH (or $MINDFLOCK_CHROME)"
    return None


def resolve_view(view: str) -> Dict[str, Any]:
    """``view`` → ``{"path", "hash", "local": {...}, "phone": bool}``."""
    v = (view or "sky").strip()
    local: Dict[str, str] = {}
    if v == "phone" or v == "m" or v == "/m":
        return {"path": "/m", "hash": "", "local": local, "phone": True}
    if v.startswith("#"):
        return {"path": "/", "hash": v, "local": local, "phone": False}
    head, _, rest = v.partition("/")
    if head == "sky":
        local["mf_view"] = "sky"
        # The Sky's own tab: every route ("all"), or one session's.
        local["mf_sky_view"] = "one" if rest else "all"
        return {
            "path": "/",
            "hash": "#sky" + ("/" + rest if rest else ""),
            "local": local,
            "phone": False,
        }
    if head == "decisions":
        local["mf_view"] = "decisions"
        return {"path": "/", "hash": "#decisions", "local": local, "phone": False}
    if head == "needs-you":
        # 1.0's name for Decisions (SPEC §14.1); the 0.24 app opens its
        # Decisions view from the same stored view.
        local["mf_view"] = "decisions"
        return {
            "path": "/",
            "hash": "#needs-you" + ("/" + rest if rest else ""),
            "local": local,
            "phone": False,
        }
    if head in ("routes", "routes-canvas"):
        # Routes (``#routes``, ``#routes/running``…) and its Canvas, which
        # is the 0.24 Overview (``#sky``): ``routes-canvas[/<session>]``.
        sub, _, after = rest.partition("/")
        if head == "routes-canvas" or sub == "canvas":
            one = rest if head == "routes-canvas" else after
            local["mf_view"] = "sky"
            local["mf_sky_view"] = "one" if one else "all"
            return {
                "path": "/",
                "hash": "#routes/canvas" + ("/" + one if one else ""),
                "local": local,
                "phone": False,
            }
        return {
            "path": "/",
            "hash": "#routes" + ("/" + rest if rest else ""),
            "local": local,
            "phone": False,
        }
    if head in ("firstrun", "first-run"):
        step = rest or FIRSTRUN_STEPS[0]
        if step not in FIRSTRUN_STEPS:
            raise PreviewError(
                "unknown first-run step %r; one of: %s"
                % (step, ", ".join(FIRSTRUN_STEPS))
            )
        return {
            "path": "/",
            "hash": "#first-run/" + step,
            "local": local,
            "phone": False,
            "first_run": True,
        }
    if head == "grid":
        local["mf_view"] = "grid"
        return {"path": "/", "hash": "", "local": local, "phone": False}
    if head == "settings":
        screen = rest or "general"
        known = SETTINGS_SCREENS + tuple(
            s for s in SETTINGS_SECTIONS_1_0 if s not in SETTINGS_SCREENS
        )
        if screen.partition("/")[0] not in known:
            raise PreviewError(
                "unknown settings section %r; one of: %s" % (screen, ", ".join(known))
            )
        return {
            "path": "/",
            "hash": "#settings/" + screen,
            "local": local,
            "phone": False,
        }
    if head == "intake":
        return {
            "path": "/",
            "hash": "#intake/" + (rest or "tickets"),
            "local": local,
            "phone": False,
        }
    if head in ("schedule", "new", "hub"):
        return {"path": "/", "hash": "#" + head, "local": local, "phone": False}
    raise PreviewError("unknown view %r; one of: %s" % (view, ", ".join(VIEWS)))


def expand(themes: str, surfaces: str) -> List[tuple]:
    ts = (
        list(THEMES)
        if themes == "all"
        else [t.strip() for t in themes.split(",") if t.strip()]
    )
    for t in ts:
        if t not in THEMES + (OWN,):
            raise PreviewError("unknown theme %r; one of: dark, light, all, own" % t)
    if OWN in ts:
        if len(ts) > 1 or surfaces.strip() not in ("", "default", "swallow"):
            raise PreviewError(
                "--theme own shows the scenario's own look: no other theme "
                "and no --surface with it"
            )
        return [(OWN, "")]
    if surfaces == "all":
        ss = list(SURFACES)
    else:
        ss = [
            ("" if s.strip() in ("", "default", "swallow") else s.strip())
            for s in surfaces.split(",")
        ]
    for s in ss:
        if s not in SURFACES:
            raise PreviewError(
                "unknown surface %r; one of: default, %s"
                % (s, ", ".join(x for x in SURFACES if x))
            )
    return [(t, s) for s in ss for t in ts]


#: The 1.0 UI never records a seen version below this: a 0.x one is how it
#: knows somebody updating from 0.x (frontend/src/lib/whatMoved.ts V1_SEEN).
V1_SEEN = (1, 0, 0)


def seen_floor(version: str) -> str:
    """The What's new version a shot marks seen: the server's, never below
    1.0.0, so the 1.0 UI reads the person as already on 1.0 (no What moved)."""
    parts = re.match(r"^(\d+)\.(\d+)\.(\d+)", version.strip())
    if parts and tuple(int(x) for x in parts.groups()) >= V1_SEEN:
        return version.strip()
    return "%d.%d.%d" % V1_SEEN


def out_name(out: Path, theme: str, surface: str, many: bool) -> Path:
    if not many:
        return out
    return out.with_name(
        "%s-%s-%s%s" % (out.stem, theme, surface or "default", out.suffix or ".png")
    )


def take(
    base_url: str,
    view: str,
    out: Path,
    themes: str = "dark",
    surfaces: str = "",
    width: int = 0,
    height: int = 0,
    full_page: bool = False,
    settle: float = 2.0,
    scale: float = 1.0,
    clicks: Sequence[str] = (),
    keep_popups: bool = False,
    first_run: bool = False,
    fills: Sequence[Tuple[str, str]] = (),
    updating: bool = False,
) -> List[Dict[str, Any]]:
    """Shoot ``view`` once per (theme, surface); returns one record per file
    with the page errors the browser reported."""
    why = missing()
    if why:
        raise PreviewError(why)
    from playwright.sync_api import sync_playwright

    spec = resolve_view(view)
    first_run = first_run or bool(spec.get("first_run"))
    combos = expand(themes, surfaces)
    many = len(combos) > 1
    if not width:
        width = 390 if spec["phone"] else 1440
    if not height:
        height = 844 if width <= 500 else 900
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    results = []
    try:
        version = str(
            call(base_url, "GET", "/api/remote/hello")[1].get("version") or ""
        )
    except Exception:  # noqa: BLE001
        version = ""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chrome_binary(),
            headless=True,
            args=["--no-sandbox", "--disable-gpu"],
        )
        try:
            for theme, surface in combos:
                # The server is the source of truth for the theme (synced
                # prefs) and the surface (ui.surface): the app adopts them
                # over localStorage, so set them there. "What's new" is marked
                # seen and the tours done, so no modal covers the view.
                # A first-run scenario keeps its welcome tour, and an updating
                # one (updater-0.24) its own 0.x seen version, so its first
                # launch shows What moved (SPEC §14.4).
                # Theme "own": the scenario home's own theme, surface and
                # accent (an updating user keeps theirs, SPEC §10.6).
                own = theme == OWN
                prefs: Dict[str, Any] = {} if own else {"theme": theme}
                if not first_run:
                    prefs.update(welcome_tour=True, hints=False)
                    if version and not updating:
                        prefs["whats_new_seen"] = seen_floor(version)
                if prefs:
                    call(base_url, "POST", "/api/prefs", prefs)
                if not own:
                    call(
                        base_url, "POST", "/api/settings", {"ui": {"surface": surface}}
                    )
                local = dict(spec["local"])
                if not own:
                    local.update({"cs_theme": theme, "cs_surface": surface})
                if not first_run:
                    local.update({"mf_welcome_tour": "true", "mf_hints": "false"})
                ctx = browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=scale,
                    is_mobile=spec["phone"],
                    has_touch=spec["phone"],
                    color_scheme="dark" if own else theme,
                )
                ctx.add_init_script(
                    "(() => { const kv = %s; for (const k in kv) {"
                    " try { if (!sessionStorage.getItem('mfpv:' + k)) {"
                    " localStorage.setItem(k, kv[k]); sessionStorage.setItem('mfpv:' + k, '1'); } }"
                    " catch (e) {} } })();" % _js(local)
                )
                page = ctx.new_page()
                errors: List[str] = []
                page.on("pageerror", lambda exc, errors=errors: errors.append(str(exc)))
                page.on(
                    "console",
                    lambda msg, errors=errors: (
                        errors.append("console: " + msg.text)
                        if msg.type == "error"
                        else None
                    ),
                )
                page.goto(base_url + spec["path"] + spec["hash"], wait_until="load")
                if not spec["phone"]:
                    try:
                        page.locator("#boot-loading").wait_for(
                            state="detached", timeout=30_000
                        )
                    except Exception:  # noqa: BLE001 — shoot what is there
                        errors.append("boot screen still up after 30 s")
                time.sleep(settle)
                if not keep_popups:
                    _dismiss_asks(page)
                for sel in clicks:
                    try:
                        page.locator(sel).first.click(timeout=10_000)
                    except Exception as err:  # noqa: BLE001 — say so, shoot anyway
                        errors.append(
                            "--click %r: %s" % (sel, str(err).splitlines()[0])
                        )
                    time.sleep(0.8)
                for sel, text in fills:
                    try:
                        page.locator(sel).first.fill(text, timeout=10_000)
                    except Exception as err:  # noqa: BLE001 — say so, shoot anyway
                        errors.append("fill %r: %s" % (sel, str(err).splitlines()[0]))
                    time.sleep(2.5)  # what the page does with it (debounced)
                path = out_name(out, theme, surface, many)
                page.screenshot(path=str(path), full_page=full_page)
                results.append(
                    {
                        "file": str(path),
                        "theme": theme,
                        "surface": surface or "default",
                        "errors": errors,
                    }
                )
                ctx.close()
        finally:
            browser.close()
            if any(t != OWN for t, _ in combos):
                call(base_url, "POST", "/api/settings", {"ui": {"surface": ""}})
    return results


def _dismiss_asks(page) -> None:
    """Put off the "needs you" pop-up the app raises for a waiting session
    (the desktop's ``.ask-modal``, the phone page's card: both have a Later
    button) so it does not cover the view being shot; ``--keep-popups``
    shoots it instead."""
    for _ in range(4):
        later = page.get_by_role("button", name="Later", exact=True)
        try:
            visible = [b for b in later.all() if b.is_visible()]
            if not visible:
                return
            visible[0].click(timeout=3_000)
        except Exception:  # noqa: BLE001
            return
        time.sleep(0.6)


def _js(d: Dict[str, str]) -> str:
    import json

    return json.dumps(d)
