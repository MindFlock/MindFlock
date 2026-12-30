"""No source stylesheet is orphaned, and no hook follows an early return.

``frontend/src/styles/index.css`` is a hand-kept, ordered ``@import`` list (the
numbers in its comments ARE the cascade), rather than each component importing
its own CSS. That keeps the order explicit and reviewable, at the cost of one
failure mode with no natural alarm: write ``Foo.tsx`` and ``Foo.css``, forget
the ``@import`` line, and the component compiles, the build succeeds, CI stays
green — and the component renders completely unstyled.

That is exactly how the full-history overlay shipped: ``position: absolute;
inset: 0; z-index: 4`` never reached the page, so opening it produced an
invisible zero-size block, and every route into the feature (the drag gesture,
the header button, Ctrl+Up) looked broken.

Two guards, deliberately at different levels: the overlay's rules and their
``@import`` (frontend/src/__tests__/cssWiring.test.ts, which also pins the
account chip's rules), and — here — no source stylesheet is orphaned.
"""

from __future__ import annotations

from pathlib import Path

_FRONTEND_SRC = Path(__file__).resolve().parents[2] / "frontend" / "src"

#: Sheets a component imports for itself (``import "./Hint.css"``), so they
#: legitimately never appear in the aggregator.
_SELF_IMPORTED = {"Hint.css", "WelcomeTour.css"}


def test_no_orphaned_component_stylesheet():
    """Each src/**/*.css is either in the aggregator or self-imported."""
    index = (_FRONTEND_SRC / "styles" / "index.css").read_text(encoding="utf-8")
    modules = "\n".join(
        p.read_text(encoding="utf-8", errors="replace")
        for p in _FRONTEND_SRC.rglob("*.ts*")
    )
    sheets = [
        p
        for p in _FRONTEND_SRC.rglob("*.css")
        if p != _FRONTEND_SRC / "styles" / "index.css"
    ]
    assert sheets, "no stylesheets found — the glob is wrong, not the wiring"

    orphans = sorted(
        str(p.relative_to(_FRONTEND_SRC))
        for p in sheets
        if p.name not in index and p.name not in _SELF_IMPORTED
        # Imported from its own folder ("./x.css") or a sibling's ("../intake/x.css").
        and ('/%s"' % p.name) not in modules
    )
    assert orphans == [], "stylesheets nothing imports: " + ", ".join(orphans)


# --------------------------------------------------------------------------- #
# Rules of Hooks — pinned by a scan, because nothing else here can catch it
# --------------------------------------------------------------------------- #
def test_no_component_calls_a_hook_after_an_early_return():
    """A hook below an early return is a white screen, not a warning.

    THE BUG THIS PINS. ``VerifyDialog`` returns ``null`` when the dialog is shut,
    and a ``useQuery`` was added below that line. The hook therefore existed only
    on the renders where the dialog was OPEN — so pressing Verify changed the
    hook count between two renders, React threw "rendered more hooks than during
    the previous render", and the whole app unmounted to a blank page.

    Nothing else in this repo could have caught it, which is the reason this
    exists at the same level as the orphaned-stylesheet guard above. ``tsc`` does
    not model the Rules of Hooks; there is no eslint config in this project at
    all, so there is no ``react-hooks/rules-of-hooks``; and vitest runs node-only
    by design — no DOM, so no component is ever actually rendered by a test. A
    source scan is crude, but it is the only thing between this mistake and a
    blank screen, and it is precisely the shape the mistake takes.

    Scoped to the enclosing function: the scan stops at the next top-level ``}``,
    so a helper component declared later in the same file is judged on its own.
    ``useUi.getState()`` and friends do not match — a hook CALL is
    ``useThing(``, and a member access is not.
    """
    import re

    hook = re.compile(r"\buse[A-Z]\w*\(")
    guard = re.compile(r"^\s{2}if \([^)]*\) return null;")
    offenders = []
    for path in sorted((_FRONTEND_SRC / "components").rglob("*.tsx")):
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            if not guard.match(line):
                continue
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("}"):
                    break
                if hook.search(lines[j]):
                    offenders.append(
                        "%s:%d %s" % (path.name, j + 1, lines[j].strip()[:60])
                    )
    assert not offenders, "hook called after an early return:\n" + "\n".join(offenders)


def _unclosed(css: str) -> list:
    """Line numbers of the ``{`` that a stylesheet never closes (comments and
    strings skipped). An unclosed rule makes every rule after it a NESTED rule
    of that one (CSS nesting): the build and the page still load, and none of
    them apply."""
    open_at, line, i, n = [], 1, 0, len(css)
    while i < n:
        c = css[i]
        if c == "\n":
            line += 1
        elif css.startswith("/*", i):
            end = css.find("*/", i + 2)
            end = n if end < 0 else end + 2
            line += css.count("\n", i, end)
            i = end
            continue
        elif c in "\"'":
            end = css.find(c, i + 1)
            end = n if end < 0 else end + 1
            line += css.count("\n", i, end)
            i = end
            continue
        elif c == "{":
            open_at.append(line)
        elif c == "}" and open_at:
            open_at.pop()
        i += 1
    return open_at


def test_no_stylesheet_leaves_a_rule_open():
    """home.css once left ``.home-keep-problem {`` open: the paperclip's,
    the drop target's and Start right's rules all nested under it and never
    reached the page (the free-line input drew as a bare browser box)."""
    assert _unclosed(".a { color: red;\n.b { color: blue; }\n") == [1]
    assert _unclosed(".a { content: '{'; } /* { */\n") == []
    bad = {
        str(p.relative_to(_FRONTEND_SRC)): _unclosed(p.read_text(encoding="utf-8"))
        for p in _FRONTEND_SRC.rglob("*.css")
    }
    assert {k: v for k, v in bad.items() if v} == {}
