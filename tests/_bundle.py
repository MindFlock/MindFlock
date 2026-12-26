"""Matching helpers for assertions against the built frontend bundle.

``backend/web/static/app.js`` is generated, and its whitespace is the bundler's
business rather than ours. Rollup + esbuild indented with spaces and packed short
object literals onto a single line; Rolldown + Oxc (Vite 8) indents with tabs and
breaks those same literals across lines. Both emit the same program. Assertions
that quote a run of bundle source therefore have to be written against the tokens,
not the layout — otherwise every toolchain bump turns into a day of re-typing
string literals, and the pressure is to delete the check rather than fix it.

``squash`` collapses each whitespace run to one space. That is deliberately the
*only* thing it forgives: token order, punctuation, quoting and identifier
spelling all still have to match exactly, so a snippet that no longer describes
the shipped code still fails.
"""

import re


def squash(text):
    """Collapse every whitespace run in ``text`` to a single space."""
    return re.sub(r"\s+", " ", text)


def in_bundle(needle, js):
    """Is ``needle`` present in ``js``, ignoring how the bundler laid it out?"""
    return squash(needle) in squash(js)


# --------------------------------------------------------------------------- #
# The whole bundle: app.js and the chunk of pages that load on first open
# --------------------------------------------------------------------------- #
from pathlib import Path  # noqa: E402

STATIC = Path(__file__).resolve().parents[1] / "backend" / "web" / "static"
_CHUNK = re.compile(r"js/chunks/([\w.-]+\.js)")


def _chunk_names(app_js):
    """The chunks app.js loads (its imports and preload map name them)."""
    return sorted(set(_CHUNK.findall(app_js)))


def bundle_text(static=STATIC):
    """The web UI's code as built: ``app.js`` and every chunk it loads
    (``js/chunks/*.js``: Settings, the Canvas, the Code map and the first run
    load on first open, SPEC §16). A check that "the bundle does X" reads
    this, not app.js alone, so moving a page into the lazy chunk keeps the
    check. A stale chunk file that app.js no longer names is left out."""
    app = (static / "app.js").read_text(encoding="utf-8")
    parts = [app]
    for name in _chunk_names(app):
        p = static / "js" / "chunks" / name
        if p.exists():
            parts.append(p.read_text(encoding="utf-8"))
    return "\n".join(parts)


def served_bundle(client):
    """``bundle_text`` as the server serves it: GET /app.js and each chunk."""
    app = client.get("/app.js").text
    parts = [app]
    for name in _chunk_names(app):
        r = client.get("/js/chunks/" + name)
        assert r.status_code == 200, name
        parts.append(r.text)
    return "\n".join(parts)
