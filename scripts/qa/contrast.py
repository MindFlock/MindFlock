#!/usr/bin/env python3
"""Contrast in every theme, measured from the tokens the app ships (T-120).

SPEC §15.1: text at least 4.5:1 and icons at least 3:1 against the surface they
sit on, in all 25 surface sets, dark and light. This replays the cascade the
browser applies (frontend/src/styles/tokens.css ``:root`` and ``.light``, then
backend/web/static/theme.css's accent and surface blocks, which are unlayered
and so win), resolves every ``var()`` and ``color-mix()`` to a colour, lays a
tint (``--hover``, ``--sel``) over the surface under it, and measures each pair
a person reads.

Pure Python, no browser, well under a second. Exit status 1 when a pair falls
under its floor; the unit test (tests/unit/test_qa_contrast.py) runs it.

    python3 scripts/qa/contrast.py               # failures, then a summary
    python3 scripts/qa/contrast.py --all         # every pair, passing too
    python3 scripts/qa/contrast.py --json        # the same, as JSON
    python3 scripts/qa/contrast.py --look owl/light

What it measures, per look (a surface set, a mode, an accent):

* text: the region's text and secondary text on each of its surfaces (4.5),
  the top box's words included (the window's fill, in the upper bar);
* state words: --attn-text / --danger-text / --done-text, the words a menu's
  destructive row and a status line print, on the window's surfaces (4.5);
* state icons: --attn / --danger / --done on every surface a status icon sits
  on, the window and the sidebar, selected and hovered rows included (3);
* the buttons: --accent-ink on --accent (the primary) and the Danger
  button's ink on its red, resting and hovered as styles/system.css's hover
  filter draws them (4.5);
* an outlined Yes's words, --accent-text, on the window's surfaces (4.5);
* the focus ring: --ring (the accent nudged toward the text) on every
  surface, and --topbar-ring on the upper bar's (3); the active view's
  underline, --accent on the lower bar (3);
* state chips: each tone's chip ink on its chip fill laid over the window's
  surfaces (4.5);
* the terminal: its foreground (4.5) and the ANSI green, yellow and red a CLI
  prints passes, questions and failures in (4.5), from lib/termPalette.ts.

The phone's 1.0 page stamps tokens.css (scripts/phone_shared.py) and draws
the window palette only, so the window's pairs are the phone's pairs.

Failures whose fix lies outside the token files this check's ticket may
edit are listed in OPEN below, each with the file and the fix (and in
docs/qa/1.0-screens.md). They print and count, but only a failure outside
OPEN makes the exit status 1, so a new one cannot hide behind them; and an
OPEN entry that no longer fails is reported as stale, so it goes with its fix.

Hairline control edges (a field's 1 px edge, a secondary button's border) are
listed apart, as "edges": SPEC §4.3 makes them calm hairlines (``--hair`` /
``--border``, about 1.3:1) and §15.1 asks borders for 3:1. The two cannot both
hold; the owner decides (docs/qa/1.0-screens.md). They are reported, never
counted as failures, unless ``--strict-edges`` is given.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOKENS_CSS = ROOT / "frontend" / "src" / "styles" / "tokens.css"
THEME_CSS = ROOT / "backend" / "web" / "static" / "theme.css"
TERM_PALETTE_TS = ROOT / "frontend" / "src" / "lib" / "termPalette.ts"
SYSTEM_CSS = ROOT / "frontend" / "src" / "styles" / "system.css"
REGIONS_CSS = ROOT / "frontend" / "src" / "styles" / "regions.css"

TEXT = 4.5
ICON = 3.0

# ---------------------------------------------------------------------------
# Colour maths
# ---------------------------------------------------------------------------

RGBA = tuple[float, float, float, float]  # 0–255 channels, alpha 0–1
TRANSPARENT: RGBA = (0.0, 0.0, 0.0, 0.0)


def parse_colour(text: str) -> RGBA | None:
    """#rgb, #rgba, #rrggbb, #rrggbbaa, rgb()/rgba() or transparent."""
    t = text.strip().lower()
    if t == "transparent":
        return TRANSPARENT
    m = re.fullmatch(r"#([0-9a-f]{3,8})", t)
    if m:
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8):
            return None
        r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
        a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
        return (float(r), float(g), float(b), a)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", t)
    if m:
        parts = [p.strip() for p in re.split(r"[,/\s]+", m.group(1)) if p.strip()]
        if len(parts) not in (3, 4):
            return None
        try:
            r, g, b = (float(p) for p in parts[:3])
            a = 1.0
            if len(parts) == 4:
                a = (
                    float(parts[3][:-1]) / 100
                    if parts[3].endswith("%")
                    else float(parts[3])
                )
        except ValueError:
            return None
        return (r, g, b, a)
    return None


def to_text(c: RGBA) -> str:
    r, g, b, a = c
    hexed = "#" + "".join(f"{round(max(0, min(255, v))):02x}" for v in (r, g, b))
    return hexed if a >= 0.999 else hexed + f"{round(a * 255):02x}"


def colour_mix(a: RGBA, pa: float | None, b: RGBA, pb: float | None) -> RGBA:
    """CSS color-mix(in srgb, a pa, b pb): premultiplied, percentages
    normalised, and a sum under 100% scales the alpha."""
    if pa is None and pb is None:
        pa = pb = 0.5
    elif pa is None:
        pa = 1 - pb
    elif pb is None:
        pb = 1 - pa
    total = pa + pb
    scale = min(total, 1.0)
    pa, pb = pa / total, pb / total
    alpha = a[3] * pa + b[3] * pb
    if alpha <= 0:
        return TRANSPARENT
    rgb = [(a[i] * a[3] * pa + b[i] * b[3] * pb) / alpha for i in range(3)]
    return (rgb[0], rgb[1], rgb[2], alpha * scale)


def over(top: RGBA, under: RGBA) -> RGBA:
    """Paint ``top`` over an opaque ``under``."""
    a = top[3]
    return (*(top[i] * a + under[i] * (1 - a) for i in range(3)), 1.0)


def brightness(c: RGBA, k: float) -> RGBA:
    """CSS filter: brightness(k)."""
    return (*(min(255.0, c[i] * k) for i in range(3)), c[3])


def luminance(c: RGBA) -> float:
    def lin(v: float) -> float:
        s = v / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = (lin(c[i]) for i in range(3))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: RGBA, b: RGBA) -> float:
    """WCAG 2 contrast ratio, 1–21."""
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# Reading the sheets
# ---------------------------------------------------------------------------

Vars = dict[str, str]


def blocks(css: str) -> list[tuple[list[str], Vars]]:
    """Flat rule blocks and their custom properties (these sheets nest none)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        decls = {
            d.group(1): d.group(2).strip()
            for d in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);?", m.group(2))
        }
        out.append(([s.strip() for s in m.group(1).split(",")], decls))
    return out


def vars_for(sheet: list[tuple[list[str], Vars]], selector: str) -> Vars:
    out: Vars = {}
    for selectors, decls in sheet:
        if selector in selectors:
            out.update(decls)
    return out


def keys(sheet: list[tuple[list[str], Vars]], attr: str) -> list[str]:
    seen: list[str] = []
    for selectors, _ in sheet:
        for s in selectors:
            m = re.fullmatch(rf'html\[data-{attr}="([\w-]+)"\]', s)
            if m and m.group(1) not in seen:
                seen.append(m.group(1))
    return seen


def _split_args(inner: str) -> list[str]:
    parts, depth, cur = [], 0, ""
    for ch in inner:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += ch
    parts.append(cur.strip())
    return parts


def _call_span(text: str, start: int) -> int:
    """Index just past the ``)`` closing the call whose ``(`` is at start."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i + 1
    raise ValueError("unbalanced parentheses: " + text)


class Look:
    """One look's custom properties on <html>, resolved to colours."""

    def __init__(self, raw: Vars):
        self.raw = raw
        self._done: dict[str, str] = {}

    def value(self, name: str, depth: int = 0) -> str:
        if name in self._done:
            return self._done[name]
        if depth > 30:
            raise ValueError("var() cycle at " + name)
        if name not in self.raw:
            return ""
        got = self._evaluate(self.raw[name], depth)
        self._done[name] = got
        return got

    def colour(self, name: str) -> RGBA:
        got = parse_colour(self.value(name))
        if got is None:
            raise ValueError(f"{name} is not a colour: {self.value(name)!r}")
        return got

    def _evaluate(self, text: str, depth: int) -> str:
        # var(--x, fallback), innermost first by scanning left to right.
        while (i := text.find("var(")) >= 0:
            end = _call_span(text, i + 3)
            args = _split_args(text[i + 4 : end - 1])
            got = self.value(args[0], depth + 1)
            if got == "" and len(args) > 1:
                got = self._evaluate(",".join(args[1:]), depth + 1)
            text = text[:i] + got + text[end:]
        # rgba(r, g, b, a) built from --accent-rgb reads as a colour already.
        while (i := text.find("color-mix(")) >= 0:
            # The innermost color-mix first.
            j = text.rfind("color-mix(")
            end = _call_span(text, j + 9)
            args = _split_args(text[j + 10 : end - 1])
            if not args or args[0].replace(" ", "") != "insrgb":
                raise ValueError("only color-mix(in srgb, …) is measured: " + text)
            (ca, pa), (cb, pb) = (self._mix_arg(a) for a in args[1:3])
            text = text[:j] + to_text(colour_mix(ca, pa, cb, pb)) + text[end:]
        return text.strip()

    @staticmethod
    def _mix_arg(arg: str) -> tuple[RGBA, float | None]:
        m = re.fullmatch(r"(.*?)\s+(\d+(?:\.\d+)?)%", arg.strip())
        colour, pct = (m.group(1), float(m.group(2)) / 100) if m else (arg, None)
        got = parse_colour(colour)
        if got is None:
            raise ValueError("not a colour in color-mix(): " + arg)
        return got, pct


@dataclass
class Sheets:
    tokens: list[tuple[list[str], Vars]]
    theme: list[tuple[list[str], Vars]]
    ansi: dict[str, dict[str, str]]
    hover: dict[str, float]  # button class: its hover brightness()
    topbox: tuple[str, str] = ("--topbar-text", "--topbar-muted")  # the top box's words

    @property
    def surfaces(self) -> list[str]:
        """ "" is the built-in default, Swallow."""
        return ["", *keys(self.theme, "surface")]

    @property
    def accents(self) -> list[str]:
        """ "" is the built-in default (the brand violet). "violetear" is
        listed as well: its block sets the dark violet in light mode too."""
        return ["", *keys(self.theme, "accent")]

    def look(self, mode: str, surface: str = "", accent: str = "") -> Look:
        raw: Vars = dict(vars_for(self.tokens, ":root"))
        if mode == "light":
            raw.update(vars_for(self.tokens, ".light"))
        if accent:
            raw.update(vars_for(self.theme, f'html[data-accent="{accent}"]'))
            if mode == "light":
                raw.update(vars_for(self.theme, f'html.light[data-accent="{accent}"]'))
        if surface:
            raw.update(vars_for(self.theme, f'html[data-surface="{surface}"]'))
            if mode == "light":
                raw.update(
                    vars_for(self.theme, f'html.light[data-surface="{surface}"]')
                )
        return Look(raw)


def read_ansi(ts: str) -> dict[str, dict[str, str]]:
    """The terminal's light and dark ANSI palettes from lib/termPalette.ts, and
    the state tokens it reads green, yellow and red from (``"tokens"``)."""
    out = {}
    for mode, name in (("dark", "ANSI_DARK"), ("light", "ANSI_LIGHT")):
        m = re.search(rf"export const {name}\b[^=]*=\s*\{{(.*?)\}};", ts, re.S)
        out[mode] = (
            dict(re.findall(r"(\w+):\s*\"(#[0-9a-fA-F]{6})\"", m.group(1))) if m else {}
        )
    # The tokens the live palette reads for green, yellow and red.
    m = re.search(r"export const ANSI_STATE_TOKENS\s*=\s*\{(.*?)\}", ts, re.S)
    out["tokens"] = (
        dict(re.findall(r"(\w+):\s*\"(--[\w-]+)\"", m.group(1))) if m else {}
    )
    return out


def read_hover(css: str) -> dict[str, float]:
    """The brightness() each filled button wears when hovered (system.css)."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = {}
    for cls in ("btn-primary", "btn-danger"):
        m = re.search(
            rf"\.{cls}:hover[^{{]*\{{[^}}]*filter:\s*brightness\(([\d.]+)\)", css
        )
        out[cls] = float(m.group(1)) if m else 1.0
    return out


def read_topbox(css: str) -> tuple[str, str]:
    """The text tokens the top box's words resolve to (styles/regions.css).

    The box is filled with the window's --bg (TopBar.css), but it sits inside
    #topbar, which rebinds --text and --muted to the bar's. Unless a
    ``#topbar .tb-box`` block gives them back, its words wear the bar's colours
    on the window's fill."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = {"--text": "--topbar-text", "--muted": "--topbar-muted"}
    for m in re.finditer(r"([^{}]*\.tb-box\b[^{}]*)\{([^}]*)\}", css):
        for name, value in re.findall(
            r"(--text|--muted)\s*:\s*var\((--[\w-]+)\)", m.group(2)
        ):
            out[name] = value
    return out["--text"], out["--muted"]


def load(
    tokens: str | None = None,
    theme: str | None = None,
    term: str | None = None,
    system: str | None = None,
    regions: str | None = None,
) -> Sheets:
    """The sheets as shipped, or the given text in their place (tests)."""
    return Sheets(
        tokens=blocks(tokens if tokens is not None else TOKENS_CSS.read_text()),
        theme=blocks(theme if theme is not None else THEME_CSS.read_text()),
        ansi=read_ansi(term if term is not None else TERM_PALETTE_TS.read_text()),
        hover=read_hover(system if system is not None else SYSTEM_CSS.read_text()),
        topbox=read_topbox(regions if regions is not None else REGIONS_CSS.read_text()),
    )


# ---------------------------------------------------------------------------
# The surfaces and what sits on them
# ---------------------------------------------------------------------------

# name: (region, the fill, a tint laid over it or None, where it shows).
# A region rebinds --panel & friends on itself (styles/regions.css), but the
# tints (--hover, --sel) are computed on <html>, so they are the window's.
SURFACES: dict[str, tuple[str, str, str | None, str]] = {
    "page": ("window", "--bg", None, "the page, the lower and bottom bars, fields"),
    "panel": ("window", "--panel", None, "tile heads, cards, Settings rows"),
    "raised": ("window", "--panel-2", None, "raised rows, chips, secondary buttons"),
    "float": ("window", "--float", None, "menus, popovers, pickers, toasts"),
    "dialog": ("window", "--dialog", None, "dialogs, the decision card"),
    "hovered": ("window", "--panel", "--hover", "a hovered row or menu item"),
    "selected": ("window", "--panel", "--sel", "a selected row"),
    "selected-page": ("window", "--bg", "--sel", "a selected item on the page"),
    "sidebar": ("sidebar", "--sidebar-bg", None, "the sidebar"),
    "sidebar-raised": ("sidebar", "--sidebar-hi", None, "the sidebar's raised row"),
    "sidebar-hovered": ("sidebar", "--sidebar-bg", "--hover", "a hovered sidebar row"),
    "sidebar-selected": (
        "sidebar",
        "--sidebar-bg",
        "--sel",
        "the selected sidebar row",
    ),
    "bar": ("topbar", "--topbar-bg", None, "the upper bar"),
    "bar-raised": ("topbar", "--topbar-hi", None, "the upper bar's raised item"),
    "bar-hovered": (
        "topbar",
        "--topbar-bg",
        "--hover",
        "a hovered item in the upper bar",
    ),
    "top-box": (
        "topbox",
        "--bg",
        None,
        "the top box, the window-filled field in the upper bar",
    ),
    "terminal": ("terminal", "--term-bg", None, "a pane's terminal"),
}

REGION_TEXT = {
    "window": ("--text", "--muted"),
    "sidebar": ("--sidebar-text", "--sidebar-muted"),
    "topbar": ("--topbar-text", "--topbar-muted"),
    "terminal": ("--term-fg", None),
}

STATES = ("--attn", "--danger", "--done")
STATE_WORDS = ("--attn-text", "--danger-text", "--done-text")
# Status icons sit in rows, tiles, cards, the queue and the lower and bottom
# bars: the window's and the sidebar's surfaces. The upper bar carries none.
ICON_REGIONS = ("window", "sidebar")
CHIP_TONES = ("attention", "failed", "working", "quiet")
ANSI_STATES = {"green": "done", "yellow": "attn", "red": "danger"}


# Coloured upper bars where no accent's ring clears 3:1 (theme.css sets
# --topbar-bg on these; Goldfinch, Toucan and Pheasant's quiet bars pass).
_RING_BARS = (
    "bluejay bunting cardinal flamingo gouldian greenjay kingfisher lorikeet "
    "macaw mallard mandarin oriole peacock quetzal roller violetear"
).split()


@dataclass(frozen=True)
class Open:
    key: str
    looks: frozenset[str]  # "surface/mode"
    surfaces: frozenset[str]
    roles: frozenset[str]
    fix: str

    def matches(self, p: "Pair") -> bool:
        return (
            p.look.split(" + ")[0] in self.looks
            and p.surface in self.surfaces
            and p.role in self.roles
        )


def _open(
    key: str, looks: list[str], surfaces: list[str], roles: list[str], fix: str
) -> Open:
    return Open(key, frozenset(looks), frozenset(surfaces), frozenset(roles), fix)


OPEN = [
    _open(
        "bar-ring",
        [f"{s}/{m}" for s in _RING_BARS for m in ("dark", "light")],
        ["bar", "bar-raised", "bar-hovered"],
        ["focus ring"],
        "backend/web/static/theme.css: add `--topbar-ring: var(--topbar-text);` to every "
        "html[data-surface] / html.light[data-surface] block that sets --topbar-bg",
    ),
    _open(
        "float-lift",
        ["swallow/dark", "heron/dark", "owl/dark"],
        ["float", "dialog"],
        ["secondary text", "state words", "state chip"],
        "frontend/src/styles/tokens.css --float: panel-2 96% (not 94%) toward --text, with the "
        "pin in frontend/src/__tests__/tokens1.test.ts:92 (SPEC §4.3 says 6%)",
    ),
    _open(
        "owl-light-page",
        ["owl/light"],
        ["selected-page"],
        ["status icon", "state words", "focus ring"],
        "backend/web/static/theme.css html.light[data-surface=owl]: --bg #eef0f2 (was #e7eaee), "
        "--panel #f5f6f8 (was #f0f1f4)",
    ),
    _open(
        "bar-hover-muted",
        [
            "quetzal/dark",
            "gouldian/dark",
            "mallard/dark",
            "mandarin/dark",
            "bluejay/dark",
        ],
        ["bar-hovered"],
        ["secondary text"],
        "backend/web/static/theme.css dark --topbar-muted: quetzal #d5e8da, gouldian #cee8e7, "
        "mallard #d4e8dc, mandarin #d4e8dc, bluejay #f6faff",
    ),
]


@dataclass
class Pair:
    look: str
    surface: str
    role: str
    fg: str
    bg: str
    fg_hex: str
    bg_hex: str
    ratio: float
    floor: float
    kind: str = "check"  # "check" counts; "edge" is the hairline question

    @property
    def ok(self) -> bool:
        return self.ratio + 1e-9 >= self.floor


def look_name(mode: str, surface: str, accent: str = "") -> str:
    name = f"{surface or 'swallow'}/{mode}"
    return f"{name} + {accent}" if accent else name


def surface_colour(look: Look, name: str) -> RGBA:
    _, fill, tint, _ = SURFACES[name]
    base = look.colour(fill)
    if base[3] < 0.999:
        base = over(base, look.colour("--bg"))
    return over(look.colour(tint), base) if tint else base


def _pair(tag, surface, role, fg_name, fg, bg_name, bg, floor, kind="check") -> Pair:
    if fg[3] < 0.999:
        fg = over(fg, bg)
    return Pair(
        tag,
        surface,
        role,
        fg_name,
        bg_name,
        to_text(fg),
        to_text(bg),
        round(contrast(fg, bg), 2),
        floor,
        kind,
    )


def surface_pairs(sheets: Sheets, mode: str, surface: str) -> list[Pair]:
    """Everything that does not depend on the accent, in the default accent."""
    look = sheets.look(mode, surface)
    tag = look_name(mode, surface)
    out: list[Pair] = []
    for name, (region, fill, tint, _) in SURFACES.items():
        bg = surface_colour(look, name)
        bg_name = f"{tint} over {fill}" if tint else fill
        text, muted = sheets.topbox if region == "topbox" else REGION_TEXT[region]
        out.append(_pair(tag, name, "text", text, look.colour(text), bg_name, bg, TEXT))
        if muted:
            out.append(
                _pair(
                    tag,
                    name,
                    "secondary text",
                    muted,
                    look.colour(muted),
                    bg_name,
                    bg,
                    TEXT,
                )
            )
        if region == "window":
            for word in STATE_WORDS:
                out.append(
                    _pair(
                        tag,
                        name,
                        "state words",
                        word,
                        look.colour(word),
                        bg_name,
                        bg,
                        TEXT,
                    )
                )
            for tone in CHIP_TONES:
                chip = over(look.colour(f"--tone-{tone}-chip"), bg)
                ink = f"--tone-{tone}-chip-ink"
                out.append(
                    _pair(
                        tag,
                        name,
                        "state chip",
                        ink,
                        look.colour(ink),
                        f"--tone-{tone}-chip on {name}",
                        chip,
                        TEXT,
                    )
                )
        if region in ICON_REGIONS:
            for state in STATES:
                out.append(
                    _pair(
                        tag,
                        name,
                        "status icon",
                        state,
                        look.colour(state),
                        bg_name,
                        bg,
                        ICON,
                    )
                )
        if region == "window" and name in ("page", "panel", "float"):
            # A field's 1 px edge (ui/form.css --border, ui/dialog.css --hair):
            # the SPEC §4.3 / §15.1 question, reported apart.
            for edge in ("--border", "--hair"):
                out.append(
                    _pair(
                        tag,
                        name,
                        "control edge",
                        edge,
                        look.colour(edge),
                        bg_name,
                        bg,
                        ICON,
                        "edge",
                    )
                )
    # A filled state (a count badge, a Danger button): its ink on its fill.
    for state in STATES:
        out.append(
            _pair(
                tag,
                state,
                "ink on state fill",
                f"{state}-ink",
                look.colour(f"{state}-ink"),
                state,
                look.colour(state),
                TEXT,
            )
        )
    k = sheets.hover["btn-danger"]
    red, ink = look.colour("--tone-broken"), look.colour("--tone-broken-ink")
    out.append(
        _pair(
            tag,
            "danger button",
            "danger button text, hovered",
            "--tone-broken-ink",
            ink,
            f"--tone-broken ×{k:g}",
            brightness(red, k),
            TEXT,
        )
    )
    term = surface_colour(look, "terminal")
    for colour, state in ANSI_STATES.items():
        hexed = sheets.ansi.get(mode, {}).get(colour)
        if hexed:
            out.append(
                _pair(
                    tag,
                    "terminal",
                    f"ANSI {colour} ({state})",
                    f"ANSI {colour}",
                    parse_colour(hexed),
                    "--term-bg",
                    term,
                    TEXT,
                )
            )
        # What the terminal draws: the state word the palette reads instead
        # (termPalette.ts ANSI_STATE_TOKENS); the hex above is its fallback.
        token = sheets.ansi.get("tokens", {}).get(colour)
        if token:
            role = f"ANSI {colour} ({state}, from {token})"
            out.append(
                _pair(
                    tag,
                    "terminal",
                    role,
                    token,
                    look.colour(token),
                    "--term-bg",
                    term,
                    TEXT,
                )
            )
    return out


def accent_pairs(sheets: Sheets, mode: str, surface: str, accent: str) -> list[Pair]:
    """The accent's places, for one accent on one surface set."""
    look = sheets.look(mode, surface, accent)
    tag = look_name(mode, surface, accent or "default")
    acc = look.colour("--accent")
    ink = look.colour("--accent-ink")
    k = sheets.hover["btn-primary"]
    out = [
        _pair(
            tag,
            "primary button",
            "primary button text",
            "--accent-ink",
            ink,
            "--accent",
            acc,
            TEXT,
        ),
        _pair(
            tag,
            "primary button",
            "primary button text, hovered",
            "--accent-ink",
            ink,
            f"--accent ×{k:g}",
            brightness(acc, k),
            TEXT,
        ),
        _pair(
            tag,
            "page",
            "active view underline",
            "--accent",
            acc,
            "--bg",
            surface_colour(look, "page"),
            ICON,
        ),
    ]
    # An outlined Yes's words (the Canvas's Yes, Sky.css) on the window's surfaces.
    if "--accent-text" in look.raw:
        words = look.colour("--accent-text")
        for name in ("page", "panel", "raised", "float", "dialog", "hovered"):
            fill, tint = SURFACES[name][1:3]
            bg_name = f"{tint} over {fill}" if tint else fill
            bg = surface_colour(look, name)
            out.append(
                _pair(
                    tag,
                    name,
                    "outlined Yes text",
                    "--accent-text",
                    words,
                    bg_name,
                    bg,
                    TEXT,
                )
            )
    for name, (region, fill, tint, _) in SURFACES.items():
        if region in ("terminal", "topbox"):
            continue  # the top box's ring is drawn around it, on the bar
        ring = "--topbar-ring" if region == "topbar" else "--ring"
        # Before --ring existed every ring was drawn in the bare accent.
        ring = next(
            (n for n in (ring, "--ring", "--accent") if n in look.raw), "--accent"
        )
        bg_name = f"{tint} over {fill}" if tint else fill
        out.append(
            _pair(
                tag,
                name,
                "focus ring",
                ring,
                look.colour(ring),
                bg_name,
                surface_colour(look, name),
                ICON,
            )
        )
    return out


def run(
    sheets: Sheets | None = None, looks: list[tuple[str, str]] | None = None
) -> list[Pair]:
    """Every pair for every look (or the given (mode, surface) looks)."""
    sheets = sheets or load()
    looks = looks or [(m, s) for s in sheets.surfaces for m in ("dark", "light")]
    pairs: list[Pair] = []
    for mode, surface in looks:
        pairs += surface_pairs(sheets, mode, surface)
        for accent in sheets.accents:
            pairs += accent_pairs(sheets, mode, surface, accent)
    return pairs


def failures(pairs: list[Pair], strict_edges: bool = False) -> list[Pair]:
    return [p for p in pairs if not p.ok and (p.kind == "check" or strict_edges)]


def open_for(p: Pair) -> Open | None:
    return next((o for o in OPEN if o.matches(p)), None)


def new_failures(pairs: list[Pair], strict_edges: bool = False) -> list[Pair]:
    """Failures no OPEN entry names: these fail the check."""
    return [p for p in failures(pairs, strict_edges) if open_for(p) is None]


def stale_open(pairs: list[Pair]) -> list[Open]:
    """OPEN entries that no longer match a failure: remove them."""
    failed = failures(pairs)
    return [o for o in OPEN if not any(o.matches(p) for p in failed)]


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def _row(p: Pair) -> str:
    mark = "ok  " if p.ok else ("edge" if p.kind == "edge" else "FAIL")
    known = open_for(p) if not p.ok and p.kind == "check" else None
    tail = f"  [open: {known.key}]" if known else ""
    return f"{mark} {p.look:<28} {p.surface:<17} {p.role:<30} {p.fg} {p.fg_hex} on {p.bg} {p.bg_hex}: {p.ratio:.2f} (needs {p.floor:g}){tail}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--all", action="store_true", help="print passing pairs too")
    ap.add_argument("--json", action="store_true", help="print the pairs as JSON")
    ap.add_argument("--look", help="one look, e.g. owl/light or swallow/dark")
    ap.add_argument(
        "--strict-edges",
        action="store_true",
        help="count hairline control edges as failures",
    )
    args = ap.parse_args(argv)

    sheets = load()
    looks = None
    if args.look:
        surface, _, mode = args.look.partition("/")
        looks = [(mode or "dark", "" if surface == "swallow" else surface)]
    pairs = run(sheets, looks)
    failed = failures(pairs, args.strict_edges)
    new = new_failures(pairs, args.strict_edges)
    stale = stale_open(pairs) if looks is None else []
    edges = [p for p in pairs if p.kind == "edge" and not p.ok]
    status = 1 if new or stale else 0

    if args.json:
        rows = [
            asdict(p)
            | {"ok": p.ok, "open": (o.key if (o := open_for(p)) and not p.ok else None)}
            for p in pairs
        ]
        print(
            json.dumps(
                {
                    "failures": len(failed),
                    "new": len(new),
                    "stale_open": [o.key for o in stale],
                    "edges_under": len(edges),
                    "pairs": rows,
                },
                indent=1,
            )
        )
        return status

    shown = pairs if args.all else [p for p in pairs if not p.ok and p.kind == "check"]
    for p in shown:
        print(_row(p))
    n_looks = len({p.look.split(" + ")[0] for p in pairs})
    print(
        f"\n{len(pairs)} pairs over {n_looks} looks ({len(sheets.surfaces)} surface sets × dark/light, "
        f"{len(sheets.accents)} accents): {len(failed)} failures, {len(new)} of them new."
    )
    for o in OPEN:
        n = sum(1 for p in failed if o.matches(p))
        if n:
            print(f"  open {o.key}: {n} pairs. Fix: {o.fix}")
    for o in stale:
        print(
            f"  STALE open entry {o.key}: nothing fails any more; remove it from OPEN."
        )
    if edges and not args.strict_edges:
        worst = min(edges, key=lambda p: p.ratio)
        print(
            f"Hairline control edges under 3:1 (SPEC §4.3 vs §15.1, the owner decides): {len(edges)} pairs, "
            f"lowest {worst.ratio:.2f} ({worst.look}, {worst.fg} on {worst.surface}). --strict-edges counts them."
        )
    return status


if __name__ == "__main__":
    sys.exit(main())
