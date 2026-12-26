"""The parity ledger's loader and its checks (T-169, SPEC §12.0 and §12.2).

``ledger.toml`` has one ``[[row]]`` per user-facing thing 0.24 had (the
round-5 audit's 465 items). Each row says what 0.24 did, the 1.0 way to it
(a click path, a key or a command), where that lives in the code, and one
or more checks that read the real thing behind the way:

    file        {path}             the file exists
    symbol      {path, name}       a code name (function, component, const)
                                   is defined or used in the file
    ident       {path, name}       a quoted id or key in the file: a menu
                                   row's id, a hash, a pref key ("shared",
                                   "#reports", "setup-log")
    words       {path, text}       visible words in the file; only where no
                                   registry names the thing
    action      {id}               an entry of the session action table
                                   (frontend/src/lib/sessionActionTable.ts)
    menu        {key}              a row of THE session menu
                                   (frontend/src/lib/sessionMenu.ts)
    keymap      {id}               a bindable key (frontend/src/lib/keymap.ts)
    experiment  {id}               a Settings › Experimental switch, in both
                                   the web's and the server's lists
    row_item    {id}               an Appearance › Layout row item
    bar_item    {id}               a bar item registered with registerBarItem
    setting     {id}               a setting in docs/schemas/settings.registry.json
    mcp         {name}             an MCP tool the agents get
    cli         {command}          a `mindflock` command ("hub ls" for a sub-command)
    api         {path, method?}    a route of the web server
    extension   {id}               a bundled extension (backend/web/addons/<id>/)
    word        {id}               a state or action in frontend/src/words/words.json

Every lookup is cached per run, so the whole ledger checks in a few seconds.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set

ROOT = Path(__file__).resolve().parents[2]
LEDGER = Path(__file__).with_name("ledger.toml")

STATUSES = ("works", "harder", "missing", "left_out")
WALKS = ("desktop", "phone", "both", "code")
ROW_FIELDS = {
    "id",
    "area",
    "was",
    "status",
    "way",
    "where",
    "checks",
    "walked",
    "spec",
    "decision",
    "then",
    "now",
    "note",
}
ID_RE = re.compile(r"^[A-Z]{1,3}\d{1,3}$")
AUDIT_SIZE = 465


def load(path: Path = LEDGER) -> List[Dict[str, Any]]:
    with open(path, "rb") as f:
        return tomllib.load(f).get("row", [])


# ---- what the checks read ---------------------------------------------------


@functools.lru_cache(maxsize=None)
def text(rel: str) -> str:
    p = ROOT / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def _ts_array(rel: str, name: str) -> Set[str]:
    m = re.search(r"\b%s\s*=\s*\[(.*?)\]" % re.escape(name), text(rel), re.S)
    return set(re.findall(r'"([^"]+)"', m.group(1))) if m else set()


@functools.lru_cache(maxsize=None)
def action_ids() -> Set[str]:
    src = text("frontend/src/lib/sessionActionTable.ts")
    return set(re.findall(r"^  ([A-Za-z]+): \{", src, re.M))


@functools.lru_cache(maxsize=None)
def menu_keys() -> Set[str]:
    return set(
        re.findall(r'\bkey:\s*"([^"]+)"', text("frontend/src/lib/sessionMenu.ts"))
    )


@functools.lru_cache(maxsize=None)
def keymap_ids() -> Set[str]:
    return set(
        re.findall(r'\b(?:id|aliasOf):\s*"([^"]+)"', text("frontend/src/lib/keymap.ts"))
    )


@functools.lru_cache(maxsize=None)
def experiment_ids() -> Set[str]:
    web = _ts_array("frontend/src/lib/experiments.ts", "EXPERIMENT_IDS")
    try:
        from backend.web.core import experimental

        server = set(experimental.EXPERIMENT_IDS)
    except Exception:  # pragma: no cover: the server list moved
        server = set()
    return web & server


@functools.lru_cache(maxsize=None)
def row_item_ids() -> Set[str]:
    return _ts_array("frontend/src/lib/experiments.ts", "ROW_ITEM_IDS")


@functools.lru_cache(maxsize=None)
def bar_item_ids() -> Set[str]:
    """Every quoted "upper./lower./bottom." id in a file that registers bar
    items, plus the optional items' table (they register in a loop)."""
    out: Set[str] = set()
    for p in (ROOT / "frontend/src").rglob("*.ts*"):
        if "__tests__" in p.parts:
            continue
        src = p.read_text(encoding="utf-8", errors="replace")
        if "registerBarItem" not in src:
            continue
        out |= set(re.findall(r'"((?:upper|lower|bottom)\.[A-Za-z0-9._-]+)"', src))
    return out


@functools.lru_cache(maxsize=None)
def setting_ids() -> Set[str]:
    reg = json.loads(text("docs/schemas/settings.registry.json") or "{}")
    return {s["id"] for s in reg.get("settings", []) if "id" in s}


@functools.lru_cache(maxsize=None)
def mcp_names() -> Set[str]:
    from backend.mcp.tools import build_tools
    from tests.unit._mcp_fakes import make_box

    box = make_box([])[0]
    names = {t.name for t in build_tools(box)}
    try:  # peer mode adds its own
        from backend.mcp import peer_tools

        names |= set(
            re.findall(r'Tool\(\s*"([a-z_]+)"', text("backend/mcp/peer_tools.py"))
        )
        del peer_tools
    except Exception:  # pragma: no cover
        pass
    return names


@functools.lru_cache(maxsize=None)
def cli_commands() -> Set[str]:
    from backend.cli import _build_parser

    out: Set[str] = set()

    def walk(p: argparse.ArgumentParser, prefix: str) -> None:
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                for name, sub in a.choices.items():
                    full = (prefix + " " + name).strip()
                    out.add(full)
                    walk(sub, full)

    walk(_build_parser(), "")
    return out


@functools.lru_cache(maxsize=None)
def api_routes() -> Set[str]:
    from backend.web.server import app

    out: Set[str] = set()

    def add(path: Optional[str], methods: Any) -> None:
        if not path:
            return
        for m in methods or {"WS"}:
            out.add("%s %s" % (m, path))
        out.add("* " + path)

    for r in app.routes:
        # An included router is kept whole (its routes resolve lazily):
        # ask it for its effective routes.
        eff = getattr(r, "effective_candidates", None)
        if callable(eff):
            for c in eff():
                add(getattr(c, "path", None), getattr(c, "methods", None))
            continue
        add(getattr(r, "path", None), getattr(r, "methods", None))
    return out


@functools.lru_cache(maxsize=None)
def extension_ids() -> Set[str]:
    """An addon package with its own web half (backend/web/static/extensions/<id>/)."""
    base = ROOT / "backend/web/addons"
    web = ROOT / "backend/web/static/extensions"
    return {
        p.name
        for p in base.iterdir()
        if (p / "__init__.py").is_file() and (web / p.name).is_dir()
    }


@functools.lru_cache(maxsize=None)
def word_ids() -> Set[str]:
    words = json.loads(text("frontend/src/words/words.json") or "{}")
    out: Set[str] = set()
    for k in ("states", "actions", "groups"):
        for w in words.get(k, []) or []:
            if isinstance(w, dict) and "id" in w:
                out.add(w["id"])
    return out


# ---- the checks -------------------------------------------------------------


@dataclass
class Result:
    ok: bool
    why: str = ""


def _need(check: Dict[str, Any], *keys: str) -> Optional[str]:
    for k in keys:
        if not check.get(k):
            return "the %s check needs %r" % (check.get("kind"), k)
    return None


def _in(kind: str, value: str, have: Set[str], where: str) -> Result:
    return (
        Result(True)
        if value in have
        else Result(False, "%s %r is not in %s" % (kind, value, where))
    )


def run_check(check: Dict[str, Any]) -> Result:
    kind = check.get("kind", "")
    if kind == "file":
        bad = _need(check, "path")
        if bad:
            return Result(False, bad)
        return Result((ROOT / check["path"]).exists(), "%s is gone" % check["path"])
    if kind in ("symbol", "ident", "words"):
        bad = _need(check, "path", "text" if kind == "words" else "name")
        if bad:
            return Result(False, bad)
        src = text(check["path"])
        if not src:
            return Result(False, "%s is gone" % check["path"])
        if kind == "words":
            return Result(
                check["text"] in src,
                "%s no longer says %r" % (check["path"], check["text"]),
            )
        name = check["name"]
        if kind == "symbol":
            ok = re.search(r"(?<![\w$])%s(?![\w$])" % re.escape(name), src) is not None
        else:
            ok = re.search(r"""(["'`])%s\1""" % re.escape(name), src) is not None
        return Result(ok, "%s has no %s %r" % (check["path"], kind, name))
    simple: Dict[str, tuple] = {
        "action": ("id", action_ids, "the session action table"),
        "menu": ("key", menu_keys, "the session menu"),
        "keymap": ("id", keymap_ids, "the keymap"),
        "experiment": (
            "id",
            experiment_ids,
            "Settings › Experimental (web and server)",
        ),
        "row_item": ("id", row_item_ids, "Layout's row items"),
        "bar_item": ("id", bar_item_ids, "the registered bar items"),
        "setting": ("id", setting_ids, "the settings registry"),
        "mcp": ("name", mcp_names, "the MCP tools"),
        "cli": ("command", cli_commands, "the mindflock commands"),
        "extension": ("id", extension_ids, "the bundled extensions"),
        "word": ("id", word_ids, "the words table"),
    }
    if kind in simple:
        field, have, where = simple[kind]
        bad = _need(check, field)
        if bad:
            return Result(False, bad)
        return _in(kind, check[field], have(), where)
    if kind == "api":
        bad = _need(check, "path")
        if bad:
            return Result(False, bad)
        key = "%s %s" % (check.get("method", "*").upper(), check["path"])
        return _in("route", key, api_routes(), "the web server")
    return Result(False, "unknown check kind %r" % kind)


def problems(row: Dict[str, Any]) -> List[str]:
    """What is wrong with one row: its shape, its way, its files, its checks."""
    out: List[str] = []
    rid = row.get("id", "?")
    extra = set(row) - ROW_FIELDS
    if extra:
        out.append("unknown fields %s" % sorted(extra))
    if not ID_RE.match(str(rid)):
        out.append("id %r is not an audit id" % rid)
    for f in ("area", "was", "status", "walked"):
        if not row.get(f):
            out.append("no %s" % f)
    status = row.get("status")
    if status not in STATUSES:
        out.append("status %r is not one of %s" % (status, STATUSES))
    if row.get("walked") and row["walked"] not in WALKS:
        out.append("walked %r is not one of %s" % (row["walked"], WALKS))
    if status == "left_out" and not re.match(r"^OD-\d+", str(row.get("decision", ""))):
        out.append("left out on purpose needs the owner decision that says so (OD-n)")
    if status == "harder" and not (row.get("then") and row.get("now")):
        out.append("harder needs the clicks then and now")
    if status == "missing":
        if not row.get("spec"):
            out.append("missing needs where SPEC says it should be")
        return out
    if not str(row.get("way", "")).strip():
        out.append("no way to it in 1.0")
    for rel in row.get("where", []) or []:
        if not (ROOT / rel).exists():
            out.append("where: %s is gone" % rel)
    if not row.get("where"):
        out.append("no where")
    checks = row.get("checks", []) or []
    if not checks and status != "left_out":
        out.append("no check")
    for c in checks:
        r = run_check(c)
        if not r.ok:
            out.append(r.why)
    return out


def duplicates(rows: Iterable[Dict[str, Any]]) -> List[str]:
    seen: Set[str] = set()
    dup: List[str] = []
    for r in rows:
        rid = r.get("id")
        if rid in seen:
            dup.append(rid)
        seen.add(rid)
    return dup


def main(argv: Optional[List[str]] = None) -> int:
    """`python -m tests.parity.checks [ledger.toml|rows.json]`: print every row
    with a problem, and the totals."""
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default=str(LEDGER))
    a = ap.parse_args(argv)
    p = Path(a.path)
    rows = json.loads(p.read_text()) if p.suffix == ".json" else load(p)
    bad = 0
    for r in rows:
        for why in problems(r):
            bad += 1
            print("%s: %s" % (r.get("id"), why))
    for d in duplicates(rows):
        print("%s: id used twice" % d)
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r.get("status", "?")] = counts.get(r.get("status", "?"), 0) + 1
    print("%d rows, %d problems; %s" % (len(rows), bad, counts))
    return 1 if bad else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
