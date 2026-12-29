"""The words in a tile's agent input box, as text (wave 1.36, router-moment).

A person types straight into a session's terminal. When they pause, the tile
asks the router whether those words belong to another session (``POST
/api/router/fits`` with ``want: "tile"``); to ask, it needs the words. The
page sees only keys (arrows, history recall and pastes make them a poor
copy), so the server reads them off the agent's input box instead.

* :func:`read` — the box's typed text, or None. The provider decides whether
  the box holds typed text at all (``input_draft``: Claude Code tells its dim
  placeholder from typed text by colour; a CLI that can't read its box
  answers None and gets no hint). The text itself is read here, the same way
  the providers find the box: the rows under the last box rule (between the
  last two for a CLI that closes its box with one), the prompt glyph off the
  first row, only what is not drawn dim. Where the provider can say whether
  the box holds given words (``input_holds``), it must agree.
* :func:`take` — take exactly those words back out of the box, only when it
  is safe: the box still holds exactly them, on one row, the cursor right
  after the last of them, and no dialog on screen. Then one tmux call erases
  them (the voice path's ``send_dictation``: BSpace × their length) and a
  fresh read must find the box empty. Anything else: nothing is erased and
  the caller copies the words instead, saying so.
* :func:`put` — type words back into the box, no Enter (Undo).

Nothing here logs the words, and nothing is read unless a person asked: the
route is called only after their own keys in that tile.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, List, Optional, Tuple

#: Longest box text read or taken (characters); a longer box gets no hint.
TEXT_MAX = 2000
#: The prompt glyphs a CLI draws at the start of its box's first row.
_GLYPHS = "❯>›»$%#!│┃"
#: A box rule: a run of line-drawing characters across the row.
_RULE = re.compile(r"^[─━╌┄┈═]{8,}(?:\s.*)?$")
#: What a CLI draws in place of a paste or a picture: not the words.
_PLACEHOLDER = re.compile(r"\[(?:Pasted text|Image)\b[^\]]*\]")

_TMUX_TIMEOUT = 10


def _server():
    from backend.web import server

    return server


def _width(text: str) -> int:
    """Terminal cells ``text`` takes (wide characters count two)."""
    n = 0
    for ch in text:
        if unicodedata.combining(ch):
            continue
        n += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return n


def box_text(screen_ansi: str) -> Optional[dict]:
    """The input box on ``screen_ansi`` (``capture-pane -e``, wrapped lines
    NOT joined, so a row is a screen row) → ``{"text", "row", "rows",
    "end_col"}`` or None when no box with typed text is found. ``row``: the
    screen row of the box's first line; ``rows``: how many rows the typed
    text takes; ``end_col``: the cell right after the last typed character
    (meaningful when ``rows`` is 1). Pure."""
    from backend.providers import dialogs

    raw = (screen_ansi or "").replace("\r", "").split("\n")
    plain = [dialogs.strip_ansi(ln) for ln in raw]
    rules = [i for i, ln in enumerate(plain) if _RULE.match(ln.strip())]
    if not rules:
        return None
    if len(rules) >= 2 and rules[-1] - rules[-2] >= 2:
        lo, hi = rules[-2] + 1, rules[-1]
    else:
        lo, hi = rules[-1] + 1, len(raw)
    if lo >= hi:
        return None
    first = plain[lo].lstrip()
    if not first or first[0] not in _GLYPHS:
        return None
    glyph = first[0]
    rows: List[str] = []
    for k in range(lo, hi):
        t = dialogs.undimmed_text(raw[k], grey=True).replace("\xa0", " ")
        if k == lo:
            t = t.lstrip()
            if t.startswith(glyph):
                t = t[1:]
        rows.append(t.strip())
    typed = [r for r in rows if r]
    text = " ".join(typed)
    if not text or len(text) > TEXT_MAX:
        return None
    # A paste or a picture drawn as a placeholder: the words aren't on screen.
    if _PLACEHOLDER.search(text):
        return None
    # The cell after the last typed character, on the first row.
    line = plain[lo].replace("\xa0", " ").rstrip()
    return {
        "text": text,
        "row": lo,
        "rows": len(typed),
        "end_col": _width(line) if len(typed) == 1 and rows[0] else -1,
    }


def _capture(name: str) -> Optional[str]:
    """The visible screen of tmux session ``name`` with colours, one screen
    row per line (no ``-J``: a row index is a cursor row), or None."""
    from backend.session.tmux.tmux import exact_pane_target
    from backend.web.core import proc as _proc

    out = _proc.run_capped(
        ["tmux", "capture-pane", "-p", "-e", "-t", exact_pane_target(name)],
        capture_output=True,
        text=True,
        timeout=_TMUX_TIMEOUT,
    )
    if out.returncode != 0:
        return None
    return out.stdout or ""


def _cursor(name: str) -> Optional[Tuple[int, int]]:
    """``(x, y)`` of the cursor in tmux session ``name``'s pane, or None."""
    from backend.session.tmux.tmux import exact_pane_target
    from backend.web.core import proc as _proc

    out = _proc.run_capped(
        [
            "tmux",
            "display-message",
            "-p",
            "-t",
            exact_pane_target(name),
            "#{cursor_x} #{cursor_y}",
        ],
        capture_output=True,
        text=True,
        timeout=_TMUX_TIMEOUT,
    )
    if out.returncode != 0:
        return None
    try:
        x, y = (int(v) for v in (out.stdout or "").split()[:2])
    except ValueError:
        return None
    return x, y


def _plain(screen_ansi: str) -> str:
    from backend.providers import dialogs

    return "\n".join(dialogs.strip_ansi(ln) for ln in (screen_ansi or "").split("\n"))


def _provider_agrees(provider, screen: str, text: str) -> bool:
    """The provider says the box holds typed text, and — where it can say
    whether the box holds given words — that it holds these."""
    try:
        if provider.input_draft(screen) is not True:
            return False
        held = provider.input_holds(_plain(screen), text)
    except Exception:  # noqa: BLE001 — evidence we can't read is no evidence
        return False
    return held is not False


def _resolve(inst):
    from backend import providers

    return providers.resolve(getattr(inst, "Program", "") or "")


def _name(title: str) -> Optional[str]:
    """The live tmux session of ``title``, or None (asleep, not running)."""
    from backend.session import tmux

    srv = _server()
    try:
        if srv._sleep.is_sleeping(title):
            return None
        return srv._live_session_name(tmux.to_mindflock_tmux_name(title))
    except Exception:  # noqa: BLE001
        return None


def read(
    title: str,
    inst,
    capture: Callable[[str], Optional[str]] = _capture,
) -> Optional[str]:
    """What ``title``'s agent input box holds, typed and not sent, or None
    (no box, empty, a CLI that can't read its box, asleep, not running).
    Never raises."""
    try:
        provider = _resolve(inst)
        if not provider.reads_input_box():
            return None
        name = _name(title)
        if not name:
            return None
        screen = capture(name)
        if not screen:
            return None
        box = box_text(screen)
        if not box or not _provider_agrees(provider, screen, box["text"]):
            return None
        return box["text"]
    except Exception:  # noqa: BLE001 — a hint is never worth an error
        return None


def _same(a: str, b: str) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def take(
    title: str,
    inst,
    text: str,
    capture: Callable[[str], Optional[str]] = _capture,
    cursor: Callable[[str], Optional[Tuple[int, int]]] = _cursor,
    erase: Optional[Callable[[str, int], bool]] = None,
) -> Tuple[bool, str]:
    """Take ``text`` out of ``title``'s input box → ``(taken, why)``. Only
    when the box still holds exactly ``text`` on one row with the cursor
    right after it, and no dialog is on screen; ``why`` says, in a person's
    words, why it was left (empty when taken). Never raises."""
    try:
        provider = _resolve(inst)
        if not provider.reads_input_box():
            return False, "this agent's box can't be read"
        name = _name(title)
        if not name:
            return False, "it isn't running"
        srv = _server()
        try:
            if srv._dialog_or_limit_on_screen(inst, name):
                return False, "it is showing a question"
        except Exception:  # noqa: BLE001 — unknown is not safe
            return False, "its screen couldn't be read"
        screen = capture(name)
        box = box_text(screen or "")
        if not box or not _same(box["text"], text):
            return False, "the words in its box changed"
        if not _provider_agrees(provider, screen or "", box["text"]):
            return False, "the words in its box changed"
        if box["rows"] != 1 or box["end_col"] < 0:
            return False, "they take more than one line"
        at = cursor(name)
        if at is None or at[1] != box["row"] or at[0] != box["end_col"]:
            return False, "the cursor isn't at the end of them"
        n = len(box["text"])
        try:
            srv._note_human_input(title)
        except Exception:  # noqa: BLE001
            pass
        if erase is None:
            from backend.web.core import agent_io

            ok = agent_io.send_dictation(name, n, "")
        else:
            ok = erase(name, n)
        if not ok:
            return False, "its terminal didn't take the keys"
        after = box_text(capture(name) or "")
        if after is not None:
            return False, "part of them is still in its box"
        return True, ""
    except Exception:  # noqa: BLE001
        return False, "its terminal couldn't be read"


def put(title: str, text: str) -> bool:
    """Type ``text`` back into ``title``'s input box, no Enter (Undo of a
    take). One line only; never into a dialog. Never raises."""
    try:
        t = " ".join(str(text or "").split())
        if not t or len(t) > TEXT_MAX:
            return False
        name = _name(title)
        if not name:
            return False
        srv = _server()
        inst = srv.ENGINE.instances.get(title)
        if inst is None or srv._dialog_or_limit_on_screen(inst, name):
            return False
        from backend.web.core import agent_io

        srv._note_human_input(title)
        return agent_io.send_dictation(name, 0, t)
    except Exception:  # noqa: BLE001
        return False


__all__ = ["box_text", "read", "take", "put", "TEXT_MAX"]
