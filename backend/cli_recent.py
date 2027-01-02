"""``mindflock recent``, ``mindflock put-away TITLE`` and the list ``mindflock
reopen`` prints with no title: Recently closed from the terminal.

Recently closed is one list on every page (the app's dialog, the phone's
sheet): each closed session with when it closed and where its folder is,
there, in Left over, in the Trash or gone. Reopen brings one back where it
left off; Put away moves its folder whole to Left over and keeps the row.
All through the running server (``GET /api/recent``, ``GET /api/leftovers``,
``POST /api/kept-work/{id}/put-away``).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.parse
from typing import List, Optional, Set

from backend import client
from backend.cli_leftovers import ago, cut_middle, home_short


def add_parser(sub, server_opts) -> None:
    p = sub.add_parser(
        "recent",
        parents=[server_opts],
        help="list Recently closed: each session, when it closed and where its folder is",
        description=(
            "Recently closed, as the app lists it: each closed session, newest "
            "first, with when it closed and where its folder is now: where it "
            "was, in Left over, in the Trash, or gone. Reopen one with "
            "`mindflock reopen TITLE`; put one's folder away with `mindflock "
            "put-away TITLE`. Needs the running server."
        ),
    )
    p.add_argument(
        "--json", action="store_true", dest="as_json", help="print the list as JSON"
    )
    pa = sub.add_parser(
        "put-away",
        parents=[server_opts],
        help="put a closed session's folder away in Left over; Reopen brings it back",
        description=(
            "Moves the folder of the most recently closed session called TITLE "
            "whole to Left over, as it is, uncommitted changes and all. The "
            "session stays in Recently closed, and `mindflock reopen TITLE` "
            "brings it all back; `mindflock leftovers` lists the folder. Asks "
            "first unless --yes (`POST /api/kept-work/{id}/put-away`)."
        ),
    )
    pa.add_argument("title", metavar="TITLE")
    pa.add_argument("--yes", action="store_true", help="don't ask first")


def closed_rows(base: str) -> List[dict]:
    """Recently closed, newest first: the closed rows of ``GET /api/recent``
    (the app's list; its on-disk rows are not closed sessions)."""
    got = client.get(base, "/api/recent") or {}
    rows = [
        r
        for r in (got.get("rows") if isinstance(got, dict) else None) or []
        if isinstance(r, dict) and r.get("source") == "closed"
    ]
    return sorted(rows, key=lambda r: closed_ts(r), reverse=True)


def held_paths(base: str) -> Set[str]:
    """Where each folder waiting in Left over was (its ``path``)."""
    try:
        got = client.get(base, "/api/leftovers") or {}
    except client.ClientError:
        return set()
    held = got.get("held") if isinstance(got, dict) else None
    items = (held or {}).get("items") if isinstance(held, dict) else None
    return {
        _norm(str(i.get("path") or ""))
        for i in items or []
        if isinstance(i, dict) and i.get("path")
    }


def _norm(path: str) -> str:
    return os.path.normpath(path) if path else ""


def closed_ts(row: dict) -> float:
    raw = str(row.get("closed_at") or "")
    if not raw:
        return 0.0
    try:
        return datetime.datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def where(row: dict, held: Set[str]) -> str:
    """Where the row's folder is, in the app's words."""
    path = str(row.get("path") or row.get("folder") or "")
    if row.get("held") or (path and _norm(path) in held):
        return "in Left over"
    if row.get("in_trash"):
        return "in the Trash"
    if row.get("tidied"):
        # Put away, and no longer in Left over: Reopen makes it again.
        return "put away; Reopen makes it again from git"
    if row.get("exists"):
        shown = home_short(path) if path else "here"
        return shown + (" (in place)" if row.get("in_place") else "")
    if row.get("wiped") and "in_trash" not in row:
        # A server that doesn't say whether it went on to the Trash.
        return "in the Trash or gone"
    return "gone"


def reopenable(row: dict) -> bool:
    """Reopen can bring it back (the server counts a folder in Left over)."""
    return bool(row.get("exists"))


def render(rows: List[dict], held: Set[str], now: Optional[float] = None) -> str:
    if not rows:
        return "Nothing in Recently closed."
    width = min(28, max(len(str(r.get("title") or "")) for r in rows))
    lines = [
        "Recently closed: %d session%s." % (len(rows), "" if len(rows) == 1 else "s"),
        "",
    ]
    for r in rows:
        title = str(r.get("title") or "")
        when = "closed " + ago(closed_ts(r), now) if closed_ts(r) else "closed"
        lines.append(
            "  %s  %-18s %s"
            % (cut_middle(title, width).ljust(width), when, where(r, held))
        )
    lines += [
        "",
        "Reopen one:          mindflock reopen TITLE",
        "Put its folder away: mindflock put-away TITLE",
    ]
    return "\n".join(lines)


def cmd_recent(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    rows = closed_rows(base)
    held = held_paths(base)
    if args.as_json:
        print(
            json.dumps(
                [
                    {
                        "id": r.get("id"),
                        "title": r.get("title"),
                        "closed_at": r.get("closed_at"),
                        "folder": r.get("path") or r.get("folder") or "",
                        "where": where(r, held),
                        "reopenable": reopenable(r),
                    }
                    for r in rows
                ],
                indent=2,
            )
        )
        return 0
    print(render(rows, held))
    return 0


def print_reopenable(base: str) -> int:
    """``mindflock reopen`` with no title: what Reopen can bring back."""
    rows = [r for r in closed_rows(base) if reopenable(r)]
    if not rows:
        print(
            "Nothing in Recently closed can be reopened (`mindflock recent` lists it)."
        )
        return 0
    held = held_paths(base)
    width = min(28, max(len(str(r.get("title") or "")) for r in rows))
    print("Can be reopened:")
    print()
    for r in rows:
        title = str(r.get("title") or "")
        when = "closed " + ago(closed_ts(r)) if closed_ts(r) else "closed"
        print(
            "  %s  %-18s %s"
            % (cut_middle(title, width).ljust(width), when, where(r, held))
        )
    print()
    print("Reopen one: mindflock reopen TITLE")
    return 0


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(prompt + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def cmd_put_away(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    rows = [r for r in closed_rows(base) if str(r.get("title") or "") == args.title]
    if not rows:
        print(
            "error: nothing called %r in Recently closed (`mindflock recent` "
            "lists it)" % args.title,
            file=sys.stderr,
        )
        return 1
    row = rows[0]  # the newest
    held = held_paths(base)
    now_at = where(row, held)
    if row.get("in_place"):
        print(
            "error: %s worked in your own folder (in place): it is never put "
            "away" % args.title,
            file=sys.stderr,
        )
        return 1
    if (
        not row.get("exists")
        or row.get("held")
        or row.get("tidied")
        or now_at
        in (
            "in Left over",
            "in the Trash",
        )
    ):
        print("Nothing moved: the folder of %s is %s." % (args.title, now_at))
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("Nothing moved. (No terminal to ask: add --yes.)")
            return 1
        if not _confirm(
            "Put away the folder of %s? It moves whole to Left over, as it is; "
            "the session stays in Recently closed, and Reopen brings it all "
            "back." % args.title
        ):
            print("Nothing moved.")
            return 0
    try:
        client.post(
            base,
            "/api/kept-work/%s/put-away"
            % urllib.parse.quote(str(row.get("id") or ""), safe=""),
            {},
            timeout=120.0,
        )
    except client.ApiError as err:
        print(
            "error: could not put %s away: %s" % (args.title, err.message),
            file=sys.stderr,
        )
        return 1
    print(
        "put away %s: its folder is in Left over (`mindflock leftovers`); "
        "`mindflock reopen %s` brings it all back" % (args.title, args.title)
    )
    return 0
