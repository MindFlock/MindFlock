#!/usr/bin/env python3
"""The one table of words (SPEC §17): copy it everywhere, and lint for strays.

``frontend/src/words/words.json`` holds the states and actions with their
words. The web imports it; everything else gets a copy from this script:

* ``backend/words.py``: the block between its ``generated`` lines (the CLI
  and the server read it).
* the phone files and any other source file: a string followed by a stamp,
  ``"Agent closed" /*w:state.offline*/``, is rewritten to the table's word
  (``state.<id>`` · ``action.<id>`` · ``group.<id>``, then optionally
  ``.word`` · ``.cli`` · ``.short`` · ``.consequence``; ``.word`` when
  left out). The phone has no build step, so its words are stamped in.
* ``docs/vocabulary.md``: the tables between ``<!-- words:NAME ... -->`` and
  ``<!-- /words:NAME -->``.

And it lints the UI strings of the web (``frontend/src``, tests left out),
the phone (``backend/web/static/mobile*.js``) and the CLI (``backend/cli.py``,
``backend/cli_plain.py``):

* a word of the table's ``banned`` list (SPEC §17.4, "Say this, not that"),
  matched as written (case and whole words), in a string or in JSX text;
* a state's word written out as a whole string instead of looked up (or
  stamped);
* a short label that starts with a state's word written by hand, one of the
  state's ``handwritten`` forms in the table ("Sleeping" for Asleep,
  "Waiting on limit" or "Queued" for Waits): it says the table's word first,
  then why ("Waits · account limit", :func:`wait_word`).

An old word kept on purpose so a search still finds it (a settings search
term such as "your devices") is marked ``"your devices" /*w:old*/``; the
lint skips it. The mark is allowed only under :data:`OLD_WORDS_OK` (the
search's own files), so it never hides a word a person reads.

Strings that were there when the table landed are counted in
``frontend/src/words/lint-baseline.json``; a file fails when it holds MORE
of a word than the baseline allows, so new strays fail and old ones can be
moved to the table bit by bit (then ``--update-baseline`` shrinks the list).

Usage::

    python3 scripts/check_words.py              # check: copies current, lint clean
    python3 scripts/check_words.py --write      # write the copies (npm run build runs this)
    python3 scripts/check_words.py --update-baseline   # accept today's strays

Stdlib only: CI runs it with a bare python3.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent

TABLE_REL = "frontend/src/words/words.json"
BASELINE_REL = "frontend/src/words/lint-baseline.json"
PY_REL = "backend/words.py"
DOCS_REL = "docs/vocabulary.md"

STATE_ICONS = {
    "st-working",
    "st-asks",
    "st-review",
    "st-paused",
    "st-failed",
    "st-offline",
    "st-waiting",
    "st-idle",
    "st-landed",
}

#: Where ``/*w:old*/`` (an old word kept so search finds it) may stand:
#: search terms and keywords, which a person types and never reads.
OLD_WORDS_OK = ("frontend/src/components/palette/",)
OLD_MARK = re.compile(r"/\*w:old\*/")

PY_BEGIN = "# --- generated from frontend/src/words/words.json by scripts/check_words.py --write; do not edit ---\n"
PY_END = "# --- end generated ---"

STAMP = re.compile(
    r'"((?:[^"\\\n]|\\.)*)"(\s*)/\*w:(state|action|group|wait|pressure)\.([a-z-]+)(?:\.(word|cli|short|consequence|why))?\*/'
)
DOC_BLOCK = re.compile(
    r"(<!-- words:([a-z]+)\b[^>]*-->\n)(.*?)(<!-- /words:\2 -->)", re.S
)


# --------------------------------------------------------------------------- #
# The table
# --------------------------------------------------------------------------- #
class TableError(ValueError):
    pass


def load_table(root: Path) -> dict:
    path = root / TABLE_REL
    try:
        table = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise TableError("%s: %s" % (TABLE_REL, e)) from e
    validate(table)
    return table


def validate(table: dict) -> None:
    """Raise TableError on a table the readers would choke on."""

    def need(cond: bool, what: str) -> None:
        if not cond:
            raise TableError("%s: %s" % (TABLE_REL, what))

    for part in ("states", "groups", "actions", "banned"):
        need(isinstance(table.get(part), list) and table[part], "no %s" % part)
    groups = set()
    for g in table["groups"]:
        for k in ("id", "word", "short", "band"):
            need(isinstance(g.get(k), str) and g[k], "group %r lacks %s" % (g, k))
        need(g["id"] not in groups, "group %s twice" % g["id"])
        groups.add(g["id"])
    seen = set()
    for s in table["states"]:
        for k in ("id", "word", "cli", "icon", "means"):
            need(isinstance(s.get(k), str) and s[k], "state %r lacks %s" % (s, k))
        need(s["id"] not in seen, "state %s twice" % s["id"])
        need(s["icon"] in STATE_ICONS, "state %s: no icon %s" % (s["id"], s["icon"]))
        need(
            s.get("group") is None or s["group"] in groups,
            "state %s: no group %r" % (s["id"], s.get("group")),
        )
        need(s["cli"] != "running", "state %s: the CLI never says running" % s["id"])
        seen.add(s["id"])
    words = [s["word"] for s in table["states"]]
    need(len(set(words)) == len(words), "two states share a word")
    seen = set()
    for a in table["actions"]:
        for k in ("id", "word", "cli"):
            need(isinstance(a.get(k), str) and a[k], "action %r lacks %s" % (a, k))
        need(a["id"] not in seen, "action %s twice" % a["id"])
        seen.add(a["id"])
    said = set(words) | {a["word"] for a in table["actions"]}
    for b in table["banned"]:
        need(
            isinstance(b.get("not"), str)
            and b["not"]
            and isinstance(b.get("say"), str),
            "banned %r" % b,
        )
        need(b["not"] not in said, "%r is both a word and banned" % b["not"])
    waits = table.get("waits")
    need(isinstance(waits, list) and waits, "no waits")
    seen = set()
    for w in waits:
        for k in ("id", "why", "means"):
            need(isinstance(w.get(k), str) and w[k], "wait %r lacks %s" % (w, k))
        need(w["id"] not in seen, "wait %s twice" % w["id"])
        # A wait's own word still says the state first ("Waits its turn"),
        # so every surface reads one state.
        need(
            w.get("word") is None
            or (
                isinstance(w["word"], str)
                and w["word"].startswith(_waiting_word(table) + " ")
            ),
            "wait %s: its word starts with the waiting state's word" % w["id"],
        )
        seen.add(w["id"])
    pressure = table.get("pressure")
    need(isinstance(pressure, list) and pressure, "no pressure")
    for p in pressure:
        for k in ("id", "word", "short", "means"):
            need(isinstance(p.get(k), str) and p[k], "pressure %r lacks %s" % (p, k))
    for s in table["states"]:
        forms = s.get("handwritten", [])
        need(
            isinstance(forms, list) and all(isinstance(f, str) and f for f in forms),
            "state %s: handwritten is a list of words" % s["id"],
        )
    validate_pages(table, need)
    need('"""' not in json.dumps(table, ensure_ascii=False), "three quotes in a row")


def _waiting_word(table: dict) -> str:
    return next((s["word"] for s in table["states"] if s["id"] == "waiting"), "")


#: The views that have an About this page card (SPEC §5.1, §10.3; T-181).
PAGE_IDS = (
    "terminals",
    "incoming",
    "routes",
    "canvas",
    "needs-you",
    "your-list",
    "projects",
    "reports",
)
#: A route dot's tones (frontend/src/lib/routeLine.ts StopTone).
STOP_TONES = {"done", "working", "attn", "danger", "skipped", "future"}


def validate_pages(table: dict, need) -> None:
    """The About this page texts: one entry per view, each with what the page
    is for, its one rule, where its numbers come from and its docs page."""
    pages = table.get("pages")
    need(isinstance(pages, list) and pages, "no pages")
    ids = [p.get("id") for p in pages]
    need(sorted(ids) == sorted(PAGE_IDS), "pages must be %s" % ", ".join(PAGE_IDS))
    for p in pages:
        for k in ("id", "name", "for", "rule", "numbers", "docs"):
            need(
                isinstance(p.get(k), str) and p[k],
                "page %r lacks %s" % (p.get("id"), k),
            )
        need(p["docs"].endswith(".md"), "page %s: docs is a docs/ file" % p["id"])
        leg = p.get("legend")
        if leg is None:
            continue
        for k in ("signs", "dots", "usage"):
            need(
                isinstance(leg.get(k), str) and leg[k],
                "page %s legend lacks %s" % (p["id"], k),
            )
        for t in leg.get("tones") or []:
            need(
                t.get("tone") in STOP_TONES,
                "page %s: no route tone %r" % (p["id"], t.get("tone")),
            )
            need(
                isinstance(t.get("word"), str) and t["word"],
                "page %s: a tone lacks its word" % p["id"],
            )


def wait_word(table: dict, ident: str) -> str:
    """ "Waits · account limit": the state's word, then why; or the wait's
    own ``word`` when it has one ("Waits its turn")."""
    own = {w["id"]: w for w in table["waits"]}.get(ident, {}).get("word")
    if own:
        return own
    word = lookup(table, "state", "waiting", "word")
    return "%s · %s" % (word, lookup(table, "wait", ident, "why"))


def lookup(table: dict, kind: str, ident: str, field: Optional[str]) -> str:
    if kind == "wait" and field in (None, "word"):
        return wait_word(table, ident)
    rows = {r["id"]: r for r in table[kind if kind == "pressure" else kind + "s"]}
    if ident not in rows:
        raise TableError("no %s %r in %s" % (kind, ident, TABLE_REL))
    value = rows[ident].get(field or "word")
    if not isinstance(value, str):
        raise TableError("%s %s has no %s" % (kind, ident, field))
    return value


# --------------------------------------------------------------------------- #
# The copies
# --------------------------------------------------------------------------- #
def render_py(table: dict, current: str) -> str:
    start = current.index(PY_BEGIN) + len(PY_BEGIN)
    end = current.index(PY_END, start)
    body = '_TABLE_JSON = r"""\n%s\n"""\n' % json.dumps(
        table, indent=2, ensure_ascii=False
    )
    return current[:start] + body + current[end:]


def _cell(text: Optional[str]) -> str:
    return str(text).replace("|", "\\|") if text else "—"


def _code(text: str) -> str:
    return "`%s`" % text.replace("|", "\\|")


def doc_blocks(table: dict) -> Dict[str, str]:
    groups = {g["id"]: g["word"] for g in table["groups"]}
    states = [
        "| id | Word (UI, phone) | CLI (`mindflock ls`, `--json` `state`) | Means | Group in Needs you |",
        "|---|---|---|---|---|",
    ]
    for s in table["states"]:
        states.append(
            "| `%s` | %s | `%s` | %s | %s |"
            % (
                s["id"],
                _cell(s["word"]),
                s["cli"],
                _cell(s["means"]),
                groups.get(s.get("group") or "", "—"),
            )
        )
    actions = ["| id | Word | Key | Consequence line | CLI |", "|---|---|---|---|---|"]
    for a in table["actions"]:
        cons = a.get("consequence")
        note = a.get("note")
        cons_cell = '"%s"' % _cell(cons) if cons else _cell(note)
        cli_cell = _code(a["cli"]) + (" (%s)" % _cell(note) if cons and note else "")
        actions.append(
            "| `%s` | %s | %s | %s | %s |"
            % (a["id"], _cell(a["word"]), _cell(a.get("key")), cons_cell, cli_cell)
        )
    banned = ["| Not | Say |", "|---|---|"]
    for b in table["banned"]:
        banned.append("| %s | %s |" % (_cell(b["not"]), _cell(b["say"])))
    pages = [
        "| Page | What it is for | Its one rule | Where its numbers come from | Docs |",
        "|---|---|---|---|---|",
    ]
    for p in table.get("pages") or []:
        pages.append(
            "| %s | %s | %s | %s | %s |"
            % (
                _cell(p["name"]),
                _cell(p["for"]),
                _cell(p["rule"]),
                _cell(p["numbers"]),
                _code(p["docs"]),
            )
        )
        leg = p.get("legend")
        if leg:
            tones = " · ".join(
                "%s %s" % (t["tone"], t["word"]) for t in leg.get("tones") or []
            )
            pages.append(
                "| %s (legend) | %s every state above. %s %s | — | %s | — |"
                % (
                    _cell(p["name"]),
                    _cell(leg["signs"]),
                    _cell(leg["dots"]),
                    _cell(tones),
                    _cell(leg["usage"]),
                )
            )
    waits = ["| id | Word (UI, phone, Canvas) | Means |", "|---|---|---|"]
    for w in table.get("waits") or []:
        waits.append(
            "| `%s` | %s | %s |"
            % (w["id"], _cell(wait_word(table, w["id"])), _cell(w["means"]))
        )
    pressure = ["| id | Word | In a sentence | Means |", "|---|---|---|---|"]
    for p in table.get("pressure") or []:
        pressure.append(
            "| `%s` | %s | %s | %s |"
            % (p["id"], _cell(p["word"]), _cell(p["short"]), _cell(p["means"]))
        )
    return {
        name: "\n".join(rows) + "\n"
        for name, rows in (
            ("states", states),
            ("waits", waits),
            ("pressure", pressure),
            ("actions", actions),
            ("banned", banned),
            ("pages", pages),
        )
    }


def render_docs(table: dict, current: str) -> str:
    blocks = doc_blocks(table)
    found = set()

    def sub(m: re.Match) -> str:
        name = m.group(2)
        if name not in blocks:
            raise TableError("%s: no table called %s" % (DOCS_REL, name))
        found.add(name)
        return m.group(1) + blocks[name] + m.group(4)

    out = DOC_BLOCK.sub(sub, current)
    missing = set(blocks) - found
    if missing:
        raise TableError("%s: no block for %s" % (DOCS_REL, ", ".join(sorted(missing))))
    return out


def _js_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)[1:-1]


def render_stamps(table: dict, current: str) -> str:
    def sub(m: re.Match) -> str:
        value = lookup(table, m.group(3), m.group(4), m.group(5))
        return '"%s"%s%s' % (
            _js_string(value),
            m.group(2),
            m.group(0)[m.group(0).index("/*w:") :],
        )

    return STAMP.sub(sub, current)


def stamp_files(root: Path) -> Iterator[Path]:
    src = root / "frontend" / "src"
    for path in sorted(src.rglob("*")):
        if path.suffix in (".ts", ".tsx", ".js") and "node_modules" not in path.parts:
            yield path
    yield from sorted((root / "backend" / "web" / "static").glob("mobile*.js"))


def copies(root: Path, table: dict) -> List[Tuple[Path, str, str]]:
    """``(path, current text, the text it should have)`` for every copy."""
    out = []
    py = root / PY_REL
    cur = py.read_text(encoding="utf-8")
    out.append((py, cur, render_py(table, cur)))
    docs = root / DOCS_REL
    if docs.exists():
        cur = docs.read_text(encoding="utf-8")
        out.append((docs, cur, render_docs(table, cur)))
    for path in stamp_files(root):
        cur = path.read_text(encoding="utf-8")
        if "/*w:" in cur:
            out.append((path, cur, render_stamps(table, cur)))
    return out


# --------------------------------------------------------------------------- #
# The lint
# --------------------------------------------------------------------------- #
def lint_files(root: Path) -> Iterator[Path]:
    src = root / "frontend" / "src"
    for path in sorted(src.rglob("*")):
        if path.suffix not in (".ts", ".tsx"):
            continue
        rel = path.relative_to(src).as_posix()
        if (
            rel.startswith(("words/", "__tests__/"))
            or ".test." in path.name
            or path.name.endswith(".d.ts")
        ):
            continue
        yield path
    yield from sorted((root / "backend" / "web" / "static").glob("mobile*.js"))
    for name in ("cli.py", "cli_plain.py"):
        cli = root / "backend" / name
        if cli.exists():
            yield cli


def _line_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def js_strings(text: str, jsx: bool) -> List[Tuple[int, str]]:
    """``(offset, content)`` of every string literal, template text and (in
    TSX) JSX text of a JS/TS source, comments skipped. A stamped string is
    the table's own word and is left out."""
    out: List[Tuple[int, str]] = []
    code = []  # the source with comments and strings blanked, for JSX text
    i, n = 0, len(text)
    stack: List[int] = []  # brace depth at each open ${ of a template
    depth = 0

    def blank(s: str) -> str:
        return re.sub(r"[^\n]", " ", s)

    def template(start: int) -> int:
        """Reads template text from ``start`` (just after ` or }) to the
        closing ` or to ${; returns the index after it."""
        j = start
        buf = []
        while j < n:
            c = text[j]
            if c == "\\":
                buf.append(text[j : j + 2])
                j += 2
                continue
            if c == "`":
                out.append((start, "".join(buf)))
                code.append(blank(text[start - 1 : j + 1]))
                return j + 1
            if c == "$" and j + 1 < n and text[j + 1] == "{":
                out.append((start, "".join(buf)))
                code.append(blank(text[start - 1 : j + 2]))
                stack.append(depth)
                return j + 2
            buf.append(c)
            j += 1
        code.append(blank(text[start - 1 :]))
        return n

    while i < n:
        c = text[i]
        if c == "/" and text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            code.append(blank(text[i:j]))
            i = j
        elif c == "/" and text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            code.append(blank(text[i:j]))
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            content = text[i + 1 : j]
            stamped = c == '"' and re.match(r"\s*/\*w:", text[j + 1 : j + 40] or "")
            if not stamped:
                out.append((i + 1, content))
            code.append(blank(text[i : j + 1]))
            i = j + 1
        elif c == "`":
            i = template(i + 1)
        elif c == "{":
            depth += 1
            code.append(c)
            i += 1
        elif c == "}":
            if stack and stack[-1] == depth:
                stack.pop()
                i = template(i + 1)
            else:
                depth -= 1
                code.append(c)
                i += 1
        else:
            code.append(c)
            i += 1
    if jsx:
        blanked = "".join(code)
        # Text between a tag's > and the next < or {, with no code marks in it.
        for m in re.finditer(
            r">([^<>{}=;()&|]*?[A-Za-z][^<>{}=;()&|]*?)(?=[<{])", blanked
        ):
            out.append((m.start(1), m.group(1)))
    return out


PY_STRING = re.compile(
    r"#[^\n]*|(?P<q>[rRbBuUfF]{0,2}(?:\"\"\"(?:\\.|[^\\])*?\"\"\"|'''(?:\\.|[^\\])*?'''|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'))"
)


def py_strings(text: str) -> List[Tuple[int, str]]:
    out = []
    for m in PY_STRING.finditer(text):
        if m.group("q"):
            s = m.group("q").lstrip("rRbBuUfF")
            k = 3 if s[:3] in ('"""', "'''") else 1
            out.append((m.start("q") + (len(m.group("q")) - len(s)) + k, s[k:-k]))
    return out


def _bound(word: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])")


#: A label is short; a hand-written form at the start of a longer sentence
#: ("Waiting its turn, the agent starts when…") is prose, not a state's word.
LABEL_MAX = 48


def handwritten(table: dict):
    """A function that names the hand-written form a UI label starts with
    ("Sleeping", "Waiting on limit", "Queued — 2 ahead"), or None. The forms
    are each state's ``handwritten`` list in the table: a state's word written
    another way, which a person then reads as a different state (the Canvas
    said "Sleeping" in a lane's head and "Asleep" under its stop). A string
    that starts with a word the table says (a group's "Waiting on you") is
    the table's own and passes."""
    forms = []
    for s in table["states"]:
        for f in s.get("handwritten") or []:
            forms.append(
                (f, s["id"], re.compile(r"^" + re.escape(f) + r"(?![A-Za-z0-9_])"))
            )
    said = [g["word"] for g in table["groups"]] + [s["word"] for s in table["states"]]
    said += [p["name"] for p in table.get("pages") or []]

    def check(content: str) -> Optional[str]:
        text = content.strip()
        if not text or len(text) > LABEL_MAX:
            return None
        if any(text.startswith(w) for w in said):
            return None
        for f, ident, rx in forms:
            if rx.match(text):
                return "%s=%s" % (f, ident)
        return None

    return check


def findings(root: Path, table: dict) -> Dict[str, Dict[str, List[int]]]:
    """``{relative path: {rule: [line, ...]}}`` for every stray in the tree.
    A rule is ``not:<word>`` (a banned word), ``state:<word>`` (a state's
    word written out) or ``form:<form>=<state>`` (a label that starts with a
    state's word written by hand: "Sleeping" for Asleep)."""
    banned = [(b["not"], _bound(b["not"])) for b in table["banned"]]
    state_words = {s["word"] for s in table["states"]}
    by_hand = handwritten(table)
    found: Dict[str, Dict[str, List[int]]] = {}
    for path in lint_files(root):
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".py":
            strings = py_strings(text)
        else:
            strings = js_strings(text, jsx=path.suffix == ".tsx")
        rel = path.relative_to(root).as_posix()
        for offset, content in strings:
            if not re.search(r"[A-Za-z]", content):
                continue
            if re.match(r"^[./@][^\s]*$", content):  # an import or a path
                continue
            if re.fullmatch(r"[\w.\-/:#@]+", content) and re.search(
                r"[-_./:#@]", content
            ):
                continue  # an id, a class, a key: code, not copy
            hits = [w for w, rx in banned if rx.search(content)]
            if content.strip() in state_words:
                hits.append(None)
            form = by_hand(content)
            if form:
                hits.append("form:" + form)
            for w in hits:
                if w and w.startswith("form:"):
                    rule = w
                else:
                    rule = ("not:" + w) if w else ("state:" + content.strip())
                found.setdefault(rel, {}).setdefault(rule, []).append(
                    _line_at(text, offset)
                )
    return found


def load_baseline(root: Path) -> Dict[str, Dict[str, int]]:
    path = root / BASELINE_REL
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("counts", {})


def write_baseline(root: Path, found: Dict[str, Dict[str, List[int]]]) -> None:
    counts = {
        rel: {rule: len(lines) for rule, lines in sorted(rules.items())}
        for rel, rules in sorted(found.items())
    }
    data = {
        "about": "Strays that were in the tree when the table landed (T-171), counted per file. "
        "A file may hold this many and no more; move them to the table, then run "
        "scripts/check_words.py --update-baseline to shrink this list.",
        "counts": counts,
    }
    (root / BASELINE_REL).write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def lint(root: Path, table: dict) -> Tuple[List[str], int]:
    """``(errors, how many baseline entries could shrink)``."""
    found = findings(root, table)
    base = load_baseline(root)
    say = {b["not"]: b["say"] for b in table["banned"]}
    errors: List[str] = []
    for rel, rules in sorted(found.items()):
        for rule, lines in sorted(rules.items()):
            allowed = int(base.get(rel, {}).get(rule, 0))
            if len(lines) <= allowed:
                continue
            kind, word = rule.split(":", 1)
            if kind == "not":
                why = '"%s" is not a word of the table: say "%s"' % (word, say[word])
            elif kind == "form":
                form, ident = word.split("=", 1)
                why = (
                    '"%s" is the state %s written by hand: start the label with its word, "%s" (words/index.ts stateWord / waitWord, backend/words.py state_word / wait_word, or a stamp)'
                    % (form, ident, lookup(table, "state", ident, "word"))
                )
            else:
                why = (
                    '"%s" is a state\'s word: look it up (words/index.ts stateWord, backend/words.py state_word) or stamp it'
                    % word
                )
            extra = " (%d here, %d allowed)" % (len(lines), allowed) if allowed else ""
            errors.append("%s:%s: %s%s" % (rel, ",".join(map(str, lines)), why, extra))
    for path in lint_files(root):
        rel = path.relative_to(root).as_posix()
        if rel.startswith(OLD_WORDS_OK):
            continue
        text = path.read_text(encoding="utf-8")
        lines = [_line_at(text, m.start()) for m in OLD_MARK.finditer(text)]
        if lines:
            errors.append(
                "%s:%s: /*w:old*/ keeps an old word for search only; it belongs in %s"
                % (rel, ",".join(map(str, lines)), " or ".join(OLD_WORDS_OK))
            )
    shrink = 0
    for rel, rules in base.items():
        for rule, n in rules.items():
            if len(found.get(rel, {}).get(rule, [])) < n:
                shrink += 1
    return errors, shrink


# --------------------------------------------------------------------------- #
def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="The one table of words: write its copies, check them, lint for strays."
    )
    ap.add_argument(
        "--write",
        action="store_true",
        help="write the copies (backend/words.py, stamped words, docs tables)",
    )
    ap.add_argument(
        "--update-baseline",
        action="store_true",
        help="accept the strays in the tree today",
    )
    ap.add_argument("--root", default=str(ROOT), help=argparse.SUPPRESS)
    ap.add_argument("-q", "--quiet", action="store_true", help="say nothing on success")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()

    try:
        table = load_table(root)
        planned = copies(root, table)
    except (TableError, OSError, ValueError) as e:
        print("check_words: %s" % e, file=sys.stderr)
        return 1

    if args.write:
        changed = [p for p, cur, want in planned if cur != want]
        for path, cur, want in planned:
            if cur != want:
                path.write_text(want, encoding="utf-8")
        if not args.quiet:
            for p in changed:
                print("check_words: wrote %s" % p.relative_to(root).as_posix())
            if not changed:
                print("check_words: the copies are current")
        if not args.update_baseline:
            return 0

    if args.update_baseline:
        write_baseline(root, findings(root, table))
        if not args.quiet:
            print("check_words: wrote %s" % BASELINE_REL)
        return 0

    stale = [p.relative_to(root).as_posix() for p, cur, want in planned if cur != want]
    errors, shrink = lint(root, table)
    for rel in stale:
        print(
            "%s: out of step with %s — run python3 scripts/check_words.py --write"
            % (rel, TABLE_REL),
            file=sys.stderr,
        )
    for e in errors:
        print(e, file=sys.stderr)
    if stale or errors:
        return 1
    if not args.quiet:
        msg = "check_words: the copies are current and no new strays"
        if shrink:
            msg += " (%d baseline entries can shrink: --update-baseline)" % shrink
        print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
