"""Shared-file codes through the top box's router (core.prompt_router).

A picture pasted into the top box is a code in its words (``file:k7m2``,
core.hub). The router splits the words into thoughts and places each one;
a code must never take part in that: it is no topic word, it never changes
where the words go, and it is never cut or "corrected". So the codes are
taken OUT before the split (:func:`take_out`) and put BACK into the pieces
after (:func:`put_back`):

* one thought: every code goes with it;
* several: a code goes with the thought it stands in, or the one it sits
  right after (or before) on the same line; when that isn't clear (a code
  on a line of its own, a thought the router reworded past finding), with
  all of them;
* inside a piece, at the place it was typed when the words are still the
  ones typed, else at the end;
* an idea, a reminder and a schedule keep it too (the reminder's words, the
  schedule's prompt);
* only codes, no words: one piece, held — the person says where it goes
  (:data:`ALONE_WHY`); nothing guesses.

:func:`split_keeping` and :func:`given_keeping` wrap a split (routes/dispatch.py
``_split`` / ``_split_given``). Nothing here reads Shared files: a code is
kept whatever it names (the session's send expands it, core.hub).
"""

from __future__ import annotations

import re
from typing import Callable, List, Optional, Tuple

#: The held piece's reason when the message is only pictures or files.
ALONE_WHY = "Only a picture or file, no words: where should it go?"


def _handle_re():
    from backend.web.core import hub as _hub

    return _hub.HANDLE_RE


def _is_code(m: "re.Match") -> bool:
    from backend.web.core import hub as _hub

    return _hub._code_match(m)


class Code:
    """A code as typed and where it stood in the code-free words."""

    __slots__ = ("raw", "at", "line")

    def __init__(self, raw: str, at: int, line: int) -> None:
        self.raw = raw
        self.at = at  # offset in the code-free text
        self.line = line  # its line number (0-based)

    def __repr__(self) -> str:  # pragma: no cover — debugging only
        return "Code(%r, %d, %d)" % (self.raw, self.at, self.line)


#: A pasted file's path (Home adds the paths of what was attached; a
#: screenshot dragged in types its own): ``/Users/…/Screenshot 2026-12-29 at
#: 10.15.02.png``. Like a code it takes no part in the split: its words (a
#: date, "Screenshot") are no topic and no time.
_PATH_RE = re.compile(
    r"(?:(?<=\s)|^)(?:~|/(?:Users|home|tmp|private|var|mnt|Volumes))/[^\n]*?"
    r"\.(?:png|jpe?g|gif|webp|heic|bmp|tiff?|pdf|txt|log|csv|json|zip|mov|mp4)"
    r"(?=$|[\s,;)\]])",
    re.I,
)


def _matches(text: str):
    """The codes and pasted paths in ``text``, in order, none overlapping."""
    found = [m for m in _handle_re().finditer(text) if _is_code(m)]
    found += list(_PATH_RE.finditer(text))
    found.sort(key=lambda m: m.start())
    out, end = [], -1
    for m in found:
        if m.start() >= end:
            out.append(m)
            end = m.end()
    return out


def take_out(text: str) -> Tuple[str, List[Code]]:
    """``(the words without their codes, the codes)``. Each code goes with
    one space beside it, so the words close up the way they were typed. A
    pasted file's path counts as a code (:data:`_PATH_RE`)."""
    text = str(text or "")
    codes: List[Code] = []
    out: List[str] = []
    last = 0
    for m in _matches(text):
        before = text[last : m.start()]
        after_from = m.end()
        # Swallow one space: before it when there is one, else after it.
        if before.endswith((" ", "\t")):
            before = before[:-1]
        elif text[after_from : after_from + 1] in (" ", "\t"):
            after_from += 1
        out.append(before)
        so_far = "".join(out)
        codes.append(Code(m.group(0), len(so_far), so_far.count("\n")))
        last = after_from
    if not codes:
        return text, []
    out.append(text[last:])
    return "".join(out), codes


def _spans(clean: str, pieces: List[dict]) -> Optional[List[Tuple[int, int]]]:
    """Where each piece's quote stands in ``clean`` (in order), or None
    when one can't be found (the router reworded it)."""
    spans: List[Tuple[int, int]] = []
    cur = 0
    for p in pieces:
        q = str(p.get("quote") or p.get("text") or "")
        at = clean.find(q, cur) if q else -1
        if at < 0:
            # Whitespace the router closed up: one more try, loosely.
            words = [re.escape(w) for w in q.split()]
            m = re.compile(r"\s+".join(words)).search(clean, cur) if words else None
            if m is None:
                return None
            spans.append((m.start(), m.end()))
            cur = m.end()
            continue
        spans.append((at, at + len(q)))
        cur = at + len(q)
    return spans


def _owner(code: Code, clean: str, spans: List[Tuple[int, int]]) -> Optional[int]:
    """The piece ``code`` belongs to, or None: not clear."""
    for i, (s, e) in enumerate(spans):
        if s <= code.at <= e:
            return i
    same_line = lambda a, b: "\n" not in clean[min(a, b) : max(a, b)]  # noqa: E731
    before = [
        i for i, (_s, e) in enumerate(spans) if e <= code.at and same_line(e, code.at)
    ]
    if before:
        return before[-1]
    after = [
        i for i, (s, _e) in enumerate(spans) if s >= code.at and same_line(code.at, s)
    ]
    if after:
        return after[0]
    return None


def _insert(words: str, at: int, raw: str) -> str:
    """``raw`` into ``words`` at ``at``, a space on each side where words
    touch it."""
    at = max(0, min(at, len(words)))
    left, right = words[:at], words[at:]
    if left and not left[-1].isspace():
        left += " "
    if right and not right[0].isspace() and right[0] not in ".,;:!?)]}":
        right = " " + right
    return left + raw + right


def _with_codes(words: str, base: str, codes: List[Tuple[int, str]]) -> str:
    """``words`` with ``codes`` back in: ``(offset in base, code)``. At the
    offset when ``words`` is ``base`` or a piece of it, else at the end."""
    if not codes:
        return words
    off = base.find(words) if words else -1
    if off < 0:
        return (words.rstrip() + " " + " ".join(c for _o, c in codes)).strip()
    out = words
    for at, raw in sorted(codes, key=lambda c: c[0], reverse=True):
        out = _insert(out, at - off, raw)
    return out


def _give(piece: dict, codes: List[Tuple[int, str]], quote_at: int, clean: str) -> dict:
    """``piece`` with ``codes`` (offsets in ``clean``) back in its quote,
    its text and the words its place keeps (a reminder's text, a
    schedule's prompt)."""
    if not codes:
        return piece
    q = str(piece.get("quote") or piece.get("text") or "")
    rel = [(at - quote_at, raw) for at, raw in codes]
    out = dict(piece)
    old_text = str(piece.get("text") or "")
    out["quote"] = _with_codes(q, q, rel)
    out["text"] = _with_codes(old_text, q, rel)
    to = piece.get("to")
    if isinstance(to, dict):
        to = dict(to)
        for key in ("text", "prompt"):
            v = to.get(key)
            if isinstance(v, str) and v:
                to[key] = out["text"] if v == old_text else _with_codes(v, q, rel)
        out["to"] = to
    return out


def put_back(clean: str, codes: List[Code], pieces: List[dict]) -> List[dict]:
    """The pieces of ``clean`` with ``codes`` back in (the rules above)."""
    if not codes or not pieces:
        return pieces
    spans = _spans(clean, pieces) if len(pieces) > 1 else [(0, len(clean))]
    if spans is None:
        everywhere = [(len(clean), c.raw) for c in codes]
        return [_give(p, everywhere, 0, clean + " ") for p in pieces]
    mine: List[List[Tuple[int, str]]] = [[] for _ in pieces]
    for c in codes:
        i = _owner(c, clean, spans) if len(pieces) > 1 else 0
        if i is None:
            for j, (s, e) in enumerate(spans):
                mine[j].append((e, c.raw))  # at the end of each
        else:
            s, e = spans[i]
            mine[i].append((min(max(c.at, s), e), c.raw))
    if len(pieces) == 1:
        q = str(pieces[0].get("quote") or pieces[0].get("text") or "")
        at = clean.find(q) if q else -1
        if at < 0:
            return [_give(pieces[0], [(len(q), c.raw) for c in codes], 0, clean)]
        return [_give(pieces[0], mine[0], at, clean)]
    return [_give(p, mine[i], spans[i][0], clean) for i, p in enumerate(pieces)]


def _alone(text: str) -> List[dict]:
    from backend.web.core import prompt_router as _pr

    return [_pr._held(text.strip(), ALONE_WHY, "words", [])]


def split_keeping(text: str, split: Callable[[str], List[dict]]) -> List[dict]:
    """``split(words)`` on ``text`` without its codes, the codes put back."""
    clean, codes = take_out(text)
    if not codes:
        return split(text)
    if not clean.strip():
        return _alone(text)
    return put_back(clean, codes, split(clean))


def given_keeping(
    lines: List[str], split: Callable[[List[str]], List[dict]]
) -> List[dict]:
    """The person's own split (a piece per line): each line's codes stay on
    it; a line of codes alone is held."""
    lines = [str(t or "") for t in lines]
    taken = [take_out(t) for t in lines]
    if not any(codes for _c, codes in taken):
        return split(lines)
    pieces = split([c if c.strip() else t for (c, _codes), t in zip(taken, lines)])
    out: List[dict] = []
    for i, p in enumerate(pieces):
        if i >= len(taken):
            out.append(p)
            continue
        clean, codes = taken[i]
        if codes and not clean.strip():
            out.extend(_alone(lines[i]))
        else:
            out.extend(put_back(clean, codes, [p]))
    return out
