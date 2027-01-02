"""``mindflock clean``: the worktree garbage collector from a terminal
(``backend/web/core/worktree_gc_driver.py``; docs/cli.md).

With no option it only LISTS (a dry run): every leftover worktree and session
clone, its size, whether it can go, and why the rest stays. Nothing is
deleted (1.0): ``--collect`` puts the provably safe set away, each folder
whole, in Left over (the holding folder); ``--put-away ITEM`` (``--remove``,
its old name, still works) puts one away, asking first (or ``--yes``) when
it holds work, which goes with it; ``--inspect ITEM`` looks inside a folder
whose files can't be checked (its repository, or git's record of it, is
gone), and ``--put-away ITEM --even-unchecked`` puts one away after printing
the same facts. A folder a Recently closed session names is judged as Left
over judges it, and put away through the tidy: its row stays, and
``mindflock reopen`` brings it back; ``--mode`` / ``--after-days`` set the
background behaviour. Left over's Put back returns a folder; its Move to
Trash sends it to the system's Trash.

It prefers the running server (``--host`` / ``--port``): the server knows its
live sessions, and its own lock serializes removals. With no server (or
``--local``) it does the same work in-process from the files alone — the
sessions in ``state.json``, the recently-closed store, routes, runs and
queues — which is exactly what a stopped server would have used.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Optional

from backend import client

#: How long the CLI waits for a server-side scan (du of a big disk is slow).
SCAN_WAIT_S = 900.0
#: Collection can move dozens of folders: give it time.
COLLECT_TIMEOUT_S = 1800.0

_BADGE = {
    "safe": "can go",
    "recent": "recent",
    "holds_work": "has work",
    "unchecked": "can't check",
    "in_use": "in use",
    "not_ours": "not ours",
    "missing": "missing",
    "unknown": "unknown",
}


def add_parser(sub, server_opts) -> None:
    p = sub.add_parser(
        "clean",
        parents=[server_opts],
        help="list leftover worktrees and which can go to Left over (--collect moves them)",
        description=(
            "Leftover worktrees. With no option it only lists, changing "
            "nothing: every worktree and session clone MindFlock made (and "
            "other worktrees of the same repositories, which it never "
            "touches), how much space each takes, whether it can go and why "
            "the rest stays. Can go = no session, route or run uses it, "
            "nothing uncommitted, every commit is in the base branch or on a "
            "remote (squash and rebase merges count, also after the base "
            "moved on), unused longer than cleanup.after_days. A folder a "
            "session in Recently closed names is judged as Left over judges "
            "it instead: it can go once its wait is over (a day; an agent's, "
            "10 minutes) and nothing in it would be lost, and putting it away "
            "keeps its Recently closed row, so `mindflock reopen` brings it "
            "back. MindFlock deletes nothing: --collect puts exactly that set "
            "away, each folder whole, in Left over, and deletes a branch only "
            "when it is merged. --put-away "
            "ITEM puts one item away; one that holds work asks first, and "
            "its work goes with it. In Left over (`mindflock leftovers`), "
            "put-back returns a folder and trash sends it to your Trash; the "
            "space comes back when you empty the Trash. A folder whose files can't be checked "
            "(its repository, or git's record of it, is gone) is never "
            "collected: --inspect ITEM shows what is in it, and --put-away "
            "ITEM --even-unchecked puts it away too."
        ),
    )
    act = p.add_mutually_exclusive_group()
    act.add_argument(
        "--collect",
        action="store_true",
        help="put every item marked 'can go' away in Left over now",
    )
    act.add_argument(
        "--put-away",
        metavar="ITEM",
        dest="remove",
        default=None,
        help="put one item away in Left over: its path, its name in the list, "
        "or its id",
    )
    # Its old name, for scripts that use it: not shown.
    act.add_argument("--remove", dest="remove", default=None, help=argparse.SUPPRESS)
    act.add_argument(
        "--inspect",
        metavar="ITEM",
        default=None,
        help="look inside one folder whose files can't be checked: counts, "
        "newest change, top-level entries, files that look like work, and "
        "what git can still tell",
    )
    p.add_argument(
        "--even-unchecked",
        action="store_true",
        dest="even_unchecked",
        help="with --put-away: put away a folder whose files can't be "
        "checked, whole (the facts are printed first; asks unless --yes)",
    )
    p.add_argument(
        "--yes", "-y", action="store_true", help="with --put-away: don't ask first"
    )
    p.add_argument(
        "--mode",
        choices=("auto", "ask", "off"),
        default=None,
        help="set the background behaviour: auto moves the safe set to Left over by itself, "
        "ask says once when a lot can go, off (the default) does neither",
    )
    p.add_argument(
        "--after-days",
        type=int,
        default=None,
        metavar="N",
        help="unused this many days before it counts as safe (default 14)",
    )
    p.add_argument(
        "--all",
        action="store_true",
        dest="show_all",
        help="list every item, including ones in use and not MindFlock's",
    )
    p.add_argument(
        "--json", action="store_true", dest="as_json", help="print the report as JSON"
    )
    p.add_argument(
        "--no-fetch",
        action="store_true",
        dest="no_fetch",
        help="don't fetch the base branches first (work merged since the last "
        "fetch then shows as unmerged; the listing says how old they are)",
    )
    p.add_argument(
        "--no-size",
        action="store_true",
        dest="no_size",
        help="list at once with the sizes already known; don't measure the rest",
    )
    p.add_argument(
        "--local",
        action="store_true",
        help="don't use a running server; work from the files",
    )


# ------------------------------------------------------------- formatting


def human(n) -> str:
    if n is None:
        return "?"
    n = float(n)
    for unit in ("B", "K", "M", "G", "T"):
        if n < 1024 or unit == "T":
            return ("%d%s" % (n, unit)) if unit == "B" else ("%.1f%s" % (n, unit))
        n /= 1024
    return "?"


#: Spellings a person sees and types, tried in this order, for a path git or
#: the OS gave resolved (/private/var/… on macOS, a home reached by a link).
_PLAIN_ROOTS = ("MINDFLOCK_HOME", "HOME")
_PLAIN_SYSTEM = ("/var", "/tmp", "/etc")


def plain_path(path: str, *roots: str) -> str:
    """``path`` in the spelling the person sees: git lists a worktree by its
    resolved path (``/private/var/…``), the shell and MindFlock's own records
    say ``/var/…``. The first of ``roots``, ``$MINDFLOCK_HOME``, ``$HOME``,
    /var, /tmp, /etc that is a link to where ``path`` really is lends its
    spelling; anything else comes back as it was."""
    if not path:
        return path
    cands = list(roots) + [os.environ.get(k, "") for k in _PLAIN_ROOTS]
    for alias in cands + list(_PLAIN_SYSTEM):
        alias = (alias or "").rstrip(os.sep)
        if not alias or not os.path.isabs(alias):
            continue
        real = os.path.realpath(alias)
        if real == alias:
            if path == alias or path.startswith(alias + os.sep):
                return path  # already in a spelling the person knows
            continue
        if path == real or path.startswith(real + os.sep):
            return alias + path[len(real) :]
    return path


def _ago(ts) -> str:
    if not ts:
        return "-"
    d = (time.time() - float(ts)) / 86400.0
    return "today" if d < 1 else "%dd ago" % int(d)


def _shown(rep: dict, show_all: bool) -> list:
    return [
        i
        for i in rep.get("items") or []
        if show_all or i.get("state") not in ("in_use", "not_ours")
    ]


def _name(i: dict, root: str) -> str:
    root = plain_path(root)
    path = plain_path(i.get("path") or "", root)
    return (
        os.path.relpath(path, root) if root and path.startswith(root + os.sep) else path
    )


def render_table(rep: dict, show_all: bool = False) -> str:
    """The item table (sizes as known: "?" for one not measured yet)."""
    root = rep.get("worktrees_root") or ""
    days = (rep.get("settings") or {}).get("after_days", 14)
    rows = []
    for i in _shown(rep, show_all):
        why = (
            (i.get("safe_reason") or ("merged" if i.get("merged") else "pushed"))
            if i.get("safe")
            else "; ".join(_why_kept(i, days))
        )
        rows.append(
            [
                _BADGE.get(i.get("state"), i.get("state") or "?"),
                human(i.get("size_bytes")),
                human(i.get("free_bytes")),
                _ago(i.get("last_used")),
                _name(i, root),
                why,
            ]
        )
    if not rows:
        return ""
    from backend.cli import _render_table

    return _render_table(rows, ["STATE", "SIZE", "OWN", "USED", "ITEM", "WHY"])


def _why_kept(i: dict, days) -> list:
    """The reasons an item stays, for the table's WHY. USED already says when
    it was used, so the recent reason says the rule instead ("used in the
    last 14 days"): the age is said once."""
    kept = list(i.get("kept") or [])
    codes = list(i.get("blockers") or [])
    if len(codes) == len(kept):
        kept = [
            ("used in the last %s days" % days) if c == "recent" else k
            for c, k in zip(codes, kept)
        ]
    return kept


def render_sizes(rep: dict, ids, show_all: bool = False) -> str:
    """Sizes of the items in ``ids`` (listed before they were measured)."""
    root = rep.get("worktrees_root") or ""
    rows = [
        [
            _BADGE.get(i.get("state"), i.get("state") or "?"),
            human(i.get("size_bytes")),
            human(i.get("free_bytes")),
            _name(i, root),
        ]
        for i in _shown(rep, show_all)
        if i.get("id") in ids
    ]
    if not rows:
        return ""
    from backend.cli import _render_table

    return "Sizes measured since:\n" + _render_table(
        rows, ["STATE", "SIZE", "OWN", "ITEM"]
    )


def _base_lines(rep: dict) -> list:
    out = []
    bases = rep.get("bases") or []
    now = time.time()
    for b in bases:
        if not b.get("stale"):
            continue
        names = b.get("names") or []
        what = ", ".join("origin/" + n for n in names) or "base branches"
        when = (
            "last fetched %s" % _ago_words(now - float(b["last_fetched"]))
            if b.get("last_fetched")
            else "last fetch unknown"
        )
        why = (
            "not refreshed (--no-fetch)"
            if b.get("status") == "skipped"
            else "couldn't be refreshed"
            + (": %s" % b["error"] if b.get("error") else "")
        )
        out.append(
            "%s of %s: %s, %s. Work merged since then still shows as unmerged."
            % (what, b.get("repo"), when, why)
        )
    fetched = sum(1 for b in bases if b.get("status") == "fetched")
    if fetched:
        out.append(
            "Base branches fetched just now for %d repositor%s."
            % (fetched, "y" if fetched == 1 else "ies")
        )
    return out


def _ago_words(seconds: float) -> str:
    from backend.web.core.worktree_gc import _ago as ago

    return ago(seconds)


def render_summary(rep: dict, show_all: bool = False, no_size: bool = False) -> str:
    items = rep.get("items") or []
    s = rep.get("summary") or {}
    hidden = len(items) - len(_shown(rep, show_all))
    out = []
    if s.get("bytes") is None and s.get("count"):
        out.append(
            "MindFlock made %d of these (their size isn't fully measured%s)."
            % (s.get("count", 0), "; without --no-size it is" if no_size else "")
        )
    else:
        out.append(
            "MindFlock made %d of these: %s on disk."
            % (s.get("count", 0), human(s.get("bytes", 0)))
        )
    if s.get("agent_count"):
        size = s.get("agent_bytes")
        out.append(
            "Sessions' agents left %d more (their worktrees, temp and preview "
            "folders, throwaway clones, orphaned indexes): %s."
            % (
                s["agent_count"],
                human(size) if size is not None else "not fully measured",
            )
        )
    if s.get("other_count"):
        size = s.get("other_bytes")
        out.append(
            "%d other worktree%s of the same repositories (%s) are listed, never touched."
            % (
                s["other_count"],
                "" if s["other_count"] == 1 else "s",
                (
                    human(size)
                    if size is not None
                    else "not measured; --all measures them"
                ),
            )
        )
    if hidden:
        out.append(
            "%d in use or not MindFlock's are hidden; --all shows them." % hidden
        )
    if s.get("unchecked_count"):
        out.append(
            "%d can't be checked (%s): their repository, or git's record of them, is "
            "gone. They never go by themselves; look inside with "
            "mindflock clean --inspect ITEM, put one away with "
            "--put-away ITEM --even-unchecked."
            % (s["unchecked_count"], human(s.get("unchecked_bytes")))
        )
    if s.get("safe_count"):
        out.append(
            "%d can go to Left over (%s): mindflock clean --collect"
            % (s["safe_count"], human(s.get("safe_bytes")))
        )
    else:
        out.append("Nothing can go right now.")
    out += _base_lines(rep)
    cfg = rep.get("settings") or {}
    out.append(
        "Background: %s, after %s days unused."
        % (cfg.get("mode", "ask"), cfg.get("after_days", 14))
    )
    return "\n".join(out)


def render(rep: dict, show_all: bool = False, no_size: bool = False) -> str:
    table = render_table(rep, show_all)
    return "\n".join(
        ([table] if table else []) + ["", render_summary(rep, show_all, no_size)]
    )


class _Progress:
    """One self-rewriting status line on stderr while the scan works (only
    when stderr is a terminal: a pipe or a log gets nothing)."""

    _WHAT = {
        "fetch": ("refreshing base branches", "repositories"),
        "check": ("checking", "worktrees and clones"),
        "size": ("measuring sizes", "folders"),
    }

    def __init__(self, on: bool) -> None:
        import threading

        self.on = on
        self.lock = threading.Lock()
        self.last = 0.0
        self.drawn = False

    def __call__(self, phase, done, total) -> None:
        if not self.on or not total:
            return
        with self.lock:
            now = time.monotonic()
            if done < total and now - self.last < 0.2:
                return
            self.last = now
            what, unit = self._WHAT.get(phase, (str(phase), "items"))
            sys.stderr.write("\r%s… %d/%d %s\033[K" % (what, done, total, unit))
            sys.stderr.flush()
            self.drawn = True

    def clear(self) -> None:
        with self.lock:
            if self.on and self.drawn:
                sys.stderr.write("\r\033[K")
                sys.stderr.flush()
                self.drawn = False


# ---------------------------------------------------------------- routing


class _Server:
    def __init__(self, base: str) -> None:
        self.base = base

    def report(
        self, *, fetch=True, size=True, measure_only=None, on_listed=None, progress=None
    ) -> dict:
        q = "/api/cleanup?refresh=1"
        if not fetch:
            q += "&fetch=0"
        if not size:
            q += "&size=0"
        rep = client.get(self.base, q) or {}
        listed = False
        deadline = time.monotonic() + SCAN_WAIT_S
        while rep.get("scanning") and time.monotonic() < deadline:
            p = rep.get("progress") or {}
            if progress is not None and p:
                progress(p.get("phase"), p.get("done") or 0, p.get("total") or 0)
            if (
                not listed
                and rep.get("sizing")
                and rep.get("items") is not None
                and on_listed is not None
            ):
                listed = True
                on_listed(rep)
            time.sleep(1.0)
            rep = client.get(self.base, "/api/cleanup") or {}
        return rep

    def collect(self) -> dict:
        return client.post(
            self.base,
            "/api/cleanup/collect",
            {"via": "cli"},  # Left over says `mindflock clean` moved them
            timeout=COLLECT_TIMEOUT_S,
        )

    def remove(self, item_id: str, confirm: bool, even_unchecked: bool = False) -> dict:
        body = {"id": item_id, "confirm": confirm, "via": "cli"}
        if even_unchecked:
            body["even_unchecked"] = True
        try:
            return client.post(
                self.base, "/api/cleanup/remove", body, timeout=COLLECT_TIMEOUT_S
            )
        except client.ApiError as err:
            if isinstance(err.payload, dict):
                return err.payload
            return {"ok": False, "error": err.message}

    def inspect(self, item_id: str) -> dict:
        from urllib.parse import quote

        try:
            return client.get(
                self.base,
                "/api/cleanup/inspect?id=" + quote(item_id, safe=""),
                timeout=COLLECT_TIMEOUT_S,
            )
        except client.ApiError as err:
            if isinstance(err.payload, dict):
                return err.payload
            return {"ok": False, "error": err.message}

    def settings(self, mode, days) -> dict:
        return client.post(
            self.base, "/api/cleanup/settings", {"mode": mode, "after_days": days}
        )


class _Local:
    def __init__(self) -> None:
        from backend.web.core import worktree_gc_driver as drv

        self.drv = drv

    def report(
        self, *, fetch=True, size=True, measure_only=None, on_listed=None, progress=None
    ) -> dict:
        rep = self.drv.scan(
            None,
            fetch=fetch,
            measure=size,
            measure_only=measure_only,
            on_listed=on_listed,
            progress=progress,
        )
        rep["settings"] = self.drv.settings()
        return rep

    def collect(self) -> dict:
        return self.drv.collect_now(None, via="cli")

    def remove(self, item_id: str, confirm: bool, even_unchecked: bool = False) -> dict:
        return self.drv.remove_item(
            None, item_id, confirm=confirm, even_unchecked=even_unchecked, via="cli"
        )

    def inspect(self, item_id: str) -> dict:
        return self.drv.inspect_item(None, item_id)

    def settings(self, mode, days) -> dict:
        return self.drv.set_settings(mode, days)


def _backend(args) -> object:
    if not args.local:
        try:
            return _Server(client.discover(args.host, args.port))
        except client.AuthRejected:
            raise
        except client.ServerNotFound:
            pass
    return _Local()


def _find(rep: dict, needle: str) -> Optional[dict]:
    items = rep.get("items") or []
    root = rep.get("worktrees_root") or ""
    full = os.path.realpath(os.path.expanduser(needle)) if needle else ""
    for i in items:
        p = i.get("path") or ""
        rel = os.path.relpath(p, root) if root and p.startswith(root + os.sep) else ""
        if needle in (i.get("id"), p, rel, i.get("name"), plain_path(p)) or (
            full == os.path.realpath(p)
        ):
            return i
    matches = [i for i in items if os.path.basename(i.get("path") or "") == needle]
    return matches[0] if len(matches) == 1 else None


def _when(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(ts))) if ts else "-"


def render_facts(facts: dict) -> str:
    """What a look inside a folder that can't be checked found
    (``worktree_gc.inspect_unchecked``), for a person deciding."""
    out = [plain_path(facts.get("path") or "")]
    out += ["  " + ln for ln in facts.get("summary") or []]
    top = facts.get("top") or []
    if top:
        out.append("  Top level:")
        for t in top:
            what = {"dependency": "  (dependencies/caches)", "git": "  (git's)"}.get(
                t.get("kind"), ""
            )
            n = t.get("files", 0)
            out.append(
                "    %-40s %8s file%s %8s%s"
                % (
                    t.get("name", "") + ("/" if t.get("dir") else ""),
                    n,
                    " " if n == 1 else "s",
                    human(t.get("bytes")),
                    what,
                )
            )
        if facts.get("top_more"):
            out.append("    … and %d more" % facts["top_more"])
    sample = facts.get("work_sample") or []
    if sample:
        out.append("  Files that look like work, newest first:")
        for f in sample:
            out.append(
                "    %s %8s  %s"
                % (_when(f.get("mtime")), human(f.get("bytes")), f.get("path"))
            )
    cmp_ = (facts.get("git") or {}).get("compare") or {}
    for key, label in (
        ("changed", "changed"),
        ("extra", "only here"),
        ("missing", "missing here"),
    ):
        names = cmp_.get(key) or []
        if names:
            n = cmp_.get(key + "_count", len(names))
            out.append(
                "  %s (%d): %s%s"
                % (label, n, ", ".join(names), "…" if n > len(names) else "")
            )
    return "\n".join(out)


def _refusal_head(it: dict) -> str:
    """Why ``--remove`` asks first, in its own words: the folder holds work,
    isn't one MindFlock made, both, or is kept for another reason the lines
    below give (in use, used lately, …)."""
    codes = set(it.get("blockers") or [])
    work = it.get("state") == "holds_work" or bool(codes & _WORK_CODES)
    mine = "not_ours" not in codes and it.get("state") != "not_ours"
    path = plain_path(it.get("path") or "")
    if work and not mine:
        return "%s isn't MindFlock's, and it holds work:" % path
    if work:
        return "%s holds work:" % path
    if not mine:
        return "%s isn't MindFlock's:" % path
    return "%s doesn't go by itself yet:" % path


#: Blocker codes that mean work is in the folder (worktree_gc BLOCKERS).
_WORK_CODES = frozenset(
    ("uncommitted", "untracked", "unpushed_commits", "stash", "ignored_files")
)


def _nothing_moved() -> str:
    """The refusal line; without a terminal the question could not be asked,
    so it says how to go ahead (as `mindflock leftovers trash` does)."""
    return "Nothing put away." + (
        "" if sys.stdin.isatty() else " (No terminal to ask: add --yes.)"
    )


def _remove_unchecked(be, args, it: dict) -> int:
    """``--remove`` of a folder whose files can't be checked: the facts
    first, then only with ``--even-unchecked`` (and a yes) unless nothing in
    it could be lost."""
    res = be.inspect(it["id"])
    if not res.get("ok"):
        print(
            "error: %s" % (res.get("error") or "couldn't look inside"), file=sys.stderr
        )
        return 1
    facts = res.get("facts") or {}
    print(render_facts(facts))
    print("")
    if not facts.get("safe"):
        if not args.even_unchecked:
            print(
                "Its files can't be checked, so it isn't moved without "
                "--even-unchecked. To move it to Left over (Move to Trash "
                "there sends it to your Trash):\n"
                "  mindflock clean --put-away %s --even-unchecked" % args.remove
            )
            return 1
        if not args.yes and not _confirm(
            "Move %s to Left over (%s files, %s, %s that look like work)?"
            % (
                it.get("name") or plain_path(it.get("path") or ""),
                facts.get("files", 0),
                human(facts.get("bytes")),
                facts.get("work_files", 0),
            )
        ):
            print(_nothing_moved())
            return 1
    out = be.remove(it["id"], True, even_unchecked=bool(args.even_unchecked))
    if not out.get("ok"):
        print("error: %s" % (out.get("error") or "not put away"), file=sys.stderr)
        return 1
    d = out.get("deleted") or {}
    print(
        "put away %s in Left over (%s files, %s); Put back there returns it, "
        "Move to Trash sends it to your Trash"
        % (plain_path(it.get("path") or ""), d.get("files", 0), human(d.get("bytes")))
    )
    return 0


def collect_line(n: int, size) -> str:
    """What ``--collect`` did, in one line: moved, never "freed" (the
    folders sit in Left over on the same disk until Move to Trash and an
    emptied Trash)."""
    if not n:
        return "Nothing put away."
    import textwrap

    return textwrap.fill(
        "%d put away in Left over (%s). Nothing is deleted: `mindflock leftovers` "
        "lists them, put-back returns one, trash sends it to your Trash, and "
        "the space comes back when you empty the Trash." % (n, human(size)),
        80,
    )


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    try:
        return input(prompt + " [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def cmd_clean(args: argparse.Namespace) -> int:
    if args.even_unchecked and not args.remove:
        print("error: --even-unchecked goes with --put-away ITEM", file=sys.stderr)
        return 2
    be = _backend(args)
    if args.mode is not None or args.after_days is not None:
        cfg = be.settings(args.mode, args.after_days)
        print(
            "cleanup: %s, after %s days unused"
            % (cfg.get("mode"), cfg.get("after_days"))
        )
        if not (args.collect or args.remove):
            return 0
    if args.collect:
        res = be.collect()
        for r in res.get("removed") or []:
            print(
                "put away %s  (%s)"
                % (plain_path(r.get("path") or ""), human(r.get("freed_bytes")))
            )
        for b in res.get("branches_deleted") or []:
            print("deleted merged branch %s" % b)
        for s in res.get("skipped") or []:
            print(
                "kept     %s  — %s" % (plain_path(s.get("path") or ""), s.get("reason"))
            )
        print(collect_line(len(res.get("removed") or []), res.get("freed_bytes")))
        return 0
    prog = _Progress(sys.stderr.isatty())
    if args.remove or args.inspect:
        needle = args.remove or args.inspect
        try:
            rep = be.report(fetch=not args.no_fetch, size=False, progress=prog)
        finally:
            prog.clear()
        it = _find(rep, needle)
        if it is None:
            print(
                "error: no item matches %r (run `mindflock clean --all` to list them)"
                % needle,
                file=sys.stderr,
            )
            return 1
        if args.inspect:
            if it.get("kind") != "orphan":
                print(
                    "%s can be checked: %s"
                    % (
                        plain_path(it.get("path") or ""),
                        it.get("safe_reason") or "; ".join(it.get("kept") or []),
                    )
                )
                return 0
            res = be.inspect(it["id"])
            if not res.get("ok"):
                print(
                    "error: %s" % (res.get("error") or "couldn't look inside"),
                    file=sys.stderr,
                )
                return 1
            print(render_facts(res.get("facts") or {}))
            return 0
        if it.get("kind") == "orphan":
            return _remove_unchecked(be, args, it)
        confirm = bool(args.yes)
        if not it.get("safe") and not confirm:
            print(_refusal_head(it))
            for why in it.get("kept") or []:
                print("  - " + why)
            print(
                "It moves whole to Left over, its work with it; an unmerged branch is kept."
            )
            if not _confirm("Put it away in Left over anyway?"):
                print(_nothing_moved())
                return 1
            confirm = True
        res = be.remove(it["id"], confirm)
        if not res.get("ok"):
            print("error: %s" % (res.get("error") or "not put away"), file=sys.stderr)
            return 1
        print("put away %s in Left over" % plain_path(it.get("path") or ""))
        print("Put back there returns it; Move to Trash sends it to your Trash.")
        if res.get("branch_deleted"):
            print("deleted merged branch %s" % res["branch_deleted"])
        return 0
    # The list as soon as it is classified (sizes the cache knows, "?" for
    # the rest), progress on stderr while the rest is measured, then the
    # totals. A pipe or --json gets the finished report once.
    early = not args.as_json and sys.stdout.isatty()
    unsized: set = set()

    def on_listed(rep: dict) -> None:
        if not early:
            return
        prog.clear()
        table = render_table(rep, args.show_all)
        if table:
            print(table, flush=True)
        unsized.update(
            i.get("id")
            for i in _shown(rep, args.show_all)
            if i.get("size_bytes") is None
        )
        unsized.add(None)  # marks "the table is out"

    show_all = args.show_all or args.as_json
    try:
        rep = be.report(
            fetch=not args.no_fetch,
            size=not args.no_size,
            # What the listing hides is not worth the walk (--all, --json: all).
            measure_only=(
                None
                if show_all
                else (lambda it: bool(it.get("ours") or it.get("agent")))
            ),
            on_listed=on_listed,
            progress=prog,
        )
    finally:
        prog.clear()
    if args.as_json:
        print(json.dumps(rep, indent=2, default=str))
    elif unsized:
        sizes = render_sizes(rep, unsized, show_all=args.show_all)
        if sizes:
            print("")
            print(sizes)
        print("")
        print(render_summary(rep, show_all=args.show_all, no_size=args.no_size))
    else:
        print(render(rep, show_all=args.show_all, no_size=args.no_size))
    return 0
