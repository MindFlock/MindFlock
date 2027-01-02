"""``mindflock leftovers``: Left over's Put away from a terminal (docs/cli.md).

What MindFlock moved whole into its holding folder (a deleted session's
folder, one ``mindflock clean`` took, one Left over put away) is listed with
its size and age; ``put-back ID`` moves one back to where it was and
``trash ID`` sends one to your Trash, asking first (``--yes`` for scripts).
A folder MindFlock sent to the Trash and no longer sees there is listed
under No longer in the Trash, as in the app; ``forget ID`` drops its row
(its commits stay in the repository, asking first).
MindFlock deletes nothing: a folder leaves the disk only when you empty the
Trash.

Through the running server only (``GET /api/leftovers``, ``POST
/api/leftovers/put-back``, ``POST /api/leftovers/empty``, ``POST
/api/leftovers/forget``): it holds the
holding folder's lock, and the same checks the app's buttons get.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
import textwrap
import time
from typing import List, Optional, Tuple

from backend import client

#: Output fits this many columns.
WIDTH = 80
#: A move to the Trash of a big folder can take a while.
TRASH_TIMEOUT_S = 600.0

K_NONE = (
    "Nothing is put away. A folder is listed here, whole, when a session "
    "is deleted, or when `mindflock clean` or Left over moves it."
)
K_ID = "the ID the list shows, the folder's name, or the full id"
K_HOW = (
    "Put back:      mindflock leftovers put-back ID\n"
    "Move to Trash: mindflock leftovers trash ID"
)
K_FORGET_HOW = "Forget:        mindflock leftovers forget ID"
K_SPACE = (
    "MindFlock deleted none of them. The space comes back only when a folder "
    "is moved to the Trash and you empty the Trash."
)


def add_parser(sub, server_opts, server_opts_nested) -> None:
    p = sub.add_parser(
        "leftovers",
        parents=[server_opts],
        help="list the folders MindFlock put away; put one back or move it to the Trash",
        description=(
            "The folders MindFlock moved whole to Left over (a deleted "
            "session's, one `mindflock clean` took, one put away there), with "
            "their size and age: the app lists them under Put away. MindFlock "
            "deletes nothing: put-back moves a folder back to where it was, "
            "and trash sends it to your Trash, where you can still get it "
            "back; it leaves the disk when you empty the Trash. ID is the one "
            "the list shows, the folder's name when no other has it, or the "
            "full id. Needs the running server."
        ),
    )
    lsub = p.add_subparsers(dest="leftovers_cmd", metavar="ACTION")
    ls = lsub.add_parser(
        "list",
        parents=[server_opts_nested],
        help="list the folders put away (the default)",
    )
    ls.add_argument(
        "--json", action="store_true", dest="as_json", help="print the list as JSON"
    )
    pb = lsub.add_parser(
        "put-back",
        parents=[server_opts_nested],
        help="move folders back to where they were",
    )
    pb.add_argument("ids", nargs="+", metavar="ID", help=K_ID)
    tr = lsub.add_parser(
        "trash",
        parents=[server_opts_nested],
        help="move folders to your Trash (asks first)",
    )
    tr.add_argument("ids", nargs="+", metavar="ID", help=K_ID)
    tr.add_argument(
        "--yes", "-y", action="store_true", help="don't ask first (for scripts)"
    )
    tr.add_argument(
        "--anyway",
        action="store_true",
        help="move it even while a program works in it (the app's Move anyway)",
    )
    fg = lsub.add_parser(
        "forget",
        parents=[server_opts_nested],
        help="drop the row of a folder no longer in the Trash (asks first)",
    )
    fg.add_argument("ids", nargs="+", metavar="ID", help=K_ID)
    fg.add_argument(
        "--yes", "-y", action="store_true", help="don't ask first (for scripts)"
    )
    p.add_argument(
        "--json", action="store_true", dest="as_json", help=argparse.SUPPRESS
    )


# ---------------------------------------------------------------- formatting


def human(n) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024
    return "%d B" % n


#: The clock the list reads, once per list (tests pin it).
_clock = time.time

#: The age's units, largest first.
_UNITS = ((86400, "day"), (3600, "hour"), (60, "min"))


def ago(ts, now: Optional[float] = None) -> str:
    """How long ago ``ts`` was, in whole units, always rounded DOWN (never
    "1 day ago" before a full day): under a minute "just now", then minutes,
    hours, days. Only the difference of two clock readings counts, so no
    timezone or day boundary moves it. A time after ``now`` (the server's
    clock ahead of this one) is "just now"; no readable time is "-"."""
    try:
        t = float(ts)
    except (TypeError, ValueError):
        return "-"
    if not t or t != t:  # 0 or NaN: never recorded
        return "-"
    s = max(0, int((now if now is not None else _clock()) - t))
    for size, unit in _UNITS:
        if s >= size:
            k = s // size
            return "%d %s%s ago" % (k, unit, "" if k == 1 or unit == "min" else "s")
    return "just now"


def short_id(hid: str) -> str:
    """The list's ID: the record's random end (``<time>_<item>_<hex>``)."""
    return hid.rsplit("_", 1)[-1] if "_" in hid else hid


def name_of(h: dict) -> str:
    path = str(h.get("path") or "")
    return str(h.get("title") or "") or os.path.basename(path.rstrip("/\\")) or h["id"]


def row_line(h: dict) -> str:
    """What the app's row says under the name (tidyModel heldLine)."""
    out = str(h.get("why") or "Moved here") + "."
    if h.get("commits"):
        out += " " + str(h["commits"]) + "."
    if h.get("trash") is False and h.get("trash_words"):
        out += " " + str(h["trash_words"]) + "."
    return out


def render(held: dict, now: Optional[float] = None) -> str:
    # One reading for the whole list: two rows never straddle a boundary.
    now = _clock() if now is None else now
    items = held.get("items") or []
    lost = held.get("lost") or []
    if not items and not lost:
        return textwrap.fill(K_NONE, WIDTH)
    n = len(items)
    out = (
        [
            "Put away: %d folder%s, %s."
            % (n, "" if n == 1 else "s", human(held.get("bytes"))),
            "",
        ]
        if items
        else []
    )
    wrap = textwrap.TextWrapper(
        width=WIDTH,
        initial_indent=" " * 10,
        subsequent_indent=" " * 10,
        break_on_hyphens=False,
        break_long_words=False,
    )
    for h in items:
        size, age = human(h.get("bytes")), ago(h.get("at"), now)
        name = name_of(h)
        room = WIDTH - 2 - 8 - len(size) - 2 - len(age) - 2
        if len(name) > room:
            name = name[: max(8, room - 1)] + "…"
        out.append("  %-6s  %-*s  %s  %s" % (short_id(h["id"]), room, name, size, age))
        out.append(wrap.fill(row_line(h)))
        path = str(h.get("path") or "")
        if path:
            out.append(" " * 10 + "Was at " + cut_middle(home_short(path), WIDTH - 17))
    if items:
        out += ["", textwrap.fill(K_SPACE, WIDTH)]
    if lost:
        # The app's "No longer in the Trash" group: moved to the Trash by
        # MindFlock, no longer where it put it there.
        out += ["" if items else "", "No longer in the Trash: %d." % len(lost), ""]
        for f in lost:
            out.append("  %-6s  %s" % (short_id(f["id"]), name_of(f)))
            out.append(wrap.fill(lost_line(f)))
    out += [""] + ([K_HOW] if items else []) + ([K_FORGET_HOW] if lost else [])
    return "\n".join(out).lstrip("\n")


def lost_line(f: dict) -> str:
    """A "No longer in the Trash" row's words: why it is listed, and where
    its commits stay."""
    words = str(f.get("words") or "")
    name = str(f.get("name") or "")
    if name and words.startswith(name + ": "):
        words = words[len(name) + 2 :]
    words = (words[:1].upper() + words[1:]) if words else "Not where MindFlock put it"
    return "%s. Its commits stay in %s." % (words, repo_words(f))


def repo_words(f: dict) -> str:
    repo = str(f.get("repo") or "")
    return (
        "the %s repository" % os.path.basename(repo.rstrip("/\\"))
        if repo
        else "its repository"
    )


def forget_body(f: dict) -> str:
    """The app's Forget it question (tidyModel forgetBody), for a terminal."""
    return (
        "If the folder still exists (in the Trash, or moved somewhere), it "
        "stops being a git checkout when git next cleans up its worktrees. Its "
        "files stay as they are. Its commits and what was staged stay in %s "
        "(the app lists them under Commits kept)." % repo_words(f)
    )


def cut_middle(s: str, room: int) -> str:
    """A path that fits ``room`` characters: cut in the middle, so the start
    says where it lives and the end names it (the app's shownPath)."""
    if len(s) <= room:
        return s
    head = (room - 1) * 2 // 5
    return s[:head] + "…" + s[len(s) - (room - 1 - head) :]


def pick(items: List[dict], needle: str) -> Tuple[Optional[dict], str]:
    """The held folder ``needle`` names: its full id, the list's ID, or its
    name when no other folder has it → ``(item, "")`` or ``(None, why)``."""
    for h in items:
        if needle == h["id"]:
            return h, ""
    by_short = [h for h in items if short_id(h["id"]) == needle]
    if len(by_short) == 1:
        return by_short[0], ""
    by_name = [h for h in items if name_of(h) == needle]
    if len(by_name) == 1:
        return by_name[0], ""
    if len(by_name) > 1:
        return None, "%d folders are named %s: use the ID the list shows" % (
            len(by_name),
            needle,
        )
    return None, "nothing put away matches %s (mindflock leftovers lists them)" % needle


def trash_body(h: dict) -> str:
    """The app's Move to Trash question (tidyModel emptyBody), shortened."""
    if h.get("clone"):
        return (
            "It is a whole clone: commits in it that were never pushed exist "
            "only in it, and leave with it when you empty the Trash."
        )
    return "It goes whole to your Trash; it leaves your disk when you empty the Trash."


def home_short(path: str) -> str:
    """``path`` as the person spells it (``cli_clean.plain_path``: /var, not
    /private/var), the home folder as ``~``."""
    from backend.cli_clean import plain_path

    path = plain_path(path)
    home = os.path.expanduser("~")
    if home and (path == home or path.startswith(home + os.sep)):
        return "~" + path[len(home) :]
    return path


# ---------------------------------------------------------------- commands


def _held(base: str) -> dict:
    return (client.get(base, "/api/leftovers") or {}).get("held") or {}


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(prompt + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def _forget(base: str, args: argparse.Namespace, lost: List[dict]) -> int:
    picked = _resolve(lost, list(args.ids))
    if picked is None:
        return 1
    if not args.yes:
        for f in picked:
            print(name_of(f))
            print(
                textwrap.fill(
                    forget_body(f), WIDTH, initial_indent="  ", subsequent_indent="  "
                )
            )
        q = (
            "Forget %s?" % name_of(picked[0])
            if len(picked) == 1
            else "Forget these %d folders?" % len(picked)
        )
        if not _confirm(q):
            print(
                "Nothing forgotten."
                + ("" if sys.stdin.isatty() else " (No terminal to ask: add --yes.)")
            )
            return 1
    res = client.post(
        base,
        "/api/leftovers/forget",
        {
            "ids": [f["id"] for f in picked],
            # The name each row showed: the server forgets only that one.
            "seen": {f["id"]: str(f.get("name") or "") for f in picked},
        },
    )
    names = {f["id"]: name_of(f) for f in picked}
    for hid in res.get("forgot") or []:
        f = next(x for x in picked if x["id"] == hid)
        print("Forgot %s. Its commits stay in %s." % (names[hid], repo_words(f)))
    for hid, why in (res.get("kept") or {}).items():
        print("%s stays listed: %s." % (names.get(hid, hid), why), file=sys.stderr)
    return 1 if res.get("kept") else 0


def _resolve(items: List[dict], needles: List[str]) -> Optional[List[dict]]:
    got, bad = [], False
    for nd in needles:
        h, why = pick(items, nd)
        if h is None:
            print("error: " + why, file=sys.stderr)
            bad = True
        elif h not in got:
            got.append(h)
    return None if bad else got


def cmd_leftovers(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    action = getattr(args, "leftovers_cmd", None) or "list"
    held = _held(base)
    items = held.get("items") or []
    if action == "list":
        if getattr(args, "as_json", False):
            print(json.dumps(held, indent=2, default=str))
        else:
            print(render(held))
        return 0
    if action == "forget":
        return _forget(base, args, held.get("lost") or [])
    picked = _resolve(items, list(args.ids))
    if picked is None:
        return 1
    names = {h["id"]: name_of(h) for h in picked}
    ids = [h["id"] for h in picked]
    if action == "put-back":
        res = client.post(base, "/api/leftovers/put-back", {"ids": ids})
        for b in res.get("back") or []:
            where = str(b.get("shown") or "") or home_short(str(b.get("path") or ""))
            line = "%s is back in %s." % (names.get(b.get("id"), b.get("id")), where)
            print(line + (" " + b["note"] if b.get("note") else ""))
            row = b.get("reopen") if isinstance(b.get("reopen"), dict) else None
            if row and row.get("title"):
                # Its Recently closed row is still there: Reopen resumes its
                # agent, as the app's result line offers.
                print(
                    "To carry on with its agent: mindflock reopen %s"
                    % shlex.quote(str(row["title"]))
                )
            elif b.get("start"):
                # Its session was deleted and its row is gone too: the one
                # next step, as the app's Start a session here.
                print(
                    "Its session is no longer in Recently closed. To carry on "
                    "there: mindflock new --in-place -t %s %s"
                    % (
                        shlex.quote(str(b.get("title") or names.get(b.get("id"), ""))),
                        (
                            shlex.quote(where)
                            if not where.startswith("~/")
                            else "~/" + shlex.quote(where[2:])
                        ),
                    )
                )
        for hid, why in (res.get("kept") or {}).items():
            print(
                "%s stays put away: %s." % (names.get(hid, hid), why), file=sys.stderr
            )
        return 1 if res.get("kept") else 0
    # trash
    cant = [h for h in picked if h.get("trash") is False]
    for h in cant:
        print("%s: %s." % (name_of(h), h.get("trash_words")), file=sys.stderr)
    picked = [h for h in picked if h.get("trash") is not False]
    if not picked:
        return 1
    if not args.yes:
        for h in picked:
            print("%s  (%s)" % (name_of(h), human(h.get("bytes"))))
            print(
                textwrap.fill(
                    trash_body(h), WIDTH, initial_indent="  ", subsequent_indent="  "
                )
            )
        q = (
            "Move %s to the Trash?" % name_of(picked[0])
            if len(picked) == 1
            else "Move these %d folders to the Trash?" % len(picked)
        )
        if not _confirm(q):
            print(
                "Nothing moved."
                + ("" if sys.stdin.isatty() else " (No terminal to ask: add --yes.)")
            )
            return 1
    body = {"ids": [h["id"] for h in picked], "seen": {h["id"]: 0 for h in picked}}
    if args.anyway:
        body["anyway"] = True
    try:
        res = client.post(base, "/api/leftovers/empty", body, timeout=TRASH_TIMEOUT_S)
    except client.ApiError as err:
        p = err.payload if isinstance(err.payload, dict) else {}
        if p.get("error") == "in use":
            print(
                "Nothing moved: %s %s working in it. Close %s, or add --anyway."
                % (
                    ", ".join(p.get("others") or []),
                    "is" if len(p.get("others") or []) == 1 else "are",
                    "it" if len(p.get("others") or []) == 1 else "them",
                ),
                file=sys.stderr,
            )
            return 1
        raise
    gone = res.get("emptied") or []
    if len(gone) == 1:
        print(
            "Moved %s to the Trash (%s). It leaves your disk when you empty the Trash."
            % (
                names.get(gone[0].get("id"), gone[0].get("id")),
                human(gone[0].get("bytes")),
            )
        )
    elif gone:
        print(
            "Moved %d folders to the Trash (%s). They leave your disk when you empty the Trash."
            % (len(gone), human(res.get("bytes")))
        )
    for hid, why in (res.get("kept") or {}).items():
        print("%s stays put away: %s." % (names.get(hid, hid), why), file=sys.stderr)
    return 1 if res.get("kept") or cant else 0
