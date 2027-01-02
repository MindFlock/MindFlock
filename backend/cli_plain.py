"""The plain CLI verbs (SPEC §17.3, T-172): read a session, wait for it,
answer it.

    mindflock logs NAME... [-n LINES] [--follow] [--since 10m]
    mindflock diff NAME... [--stat] [FILE...]
    mindflock wait NAME... [--for asks|review|idle|landed|any] [--timeout 30m]
    mindflock answer NAME... yes|no [--note TEXT] [--pick N] [--far HOW_FAR]
                                    [--card ID] [--yes]
    mindflock answer [NAME] --undo
    mindflock new --from FILE          (one line of FILE per session)
    mindflock msg NAME... -- TEXT      (each gets it; "2 of 2 sessions got it")

Every verb that reads takes several names (an unambiguous prefix is fine) or
``--state STATE`` (a state of the one table of words, ``backend/words.py``:
``asks``, ``working``, ``idle``, ``asleep``, ``review``…). ``--json`` prints
the table's words and ids: ``state`` is the CLI word, ``state_id`` the id.

``answer`` is the card's own button: it reads the session's card from
``GET /api/decisions?session=NAME`` and sends ``POST
/api/decisions/{id}/{op}``, the same route and the same rules as the app. The
card's id names the question it shows, so the server refuses an answer to a
question that changed since it was read (404 ``gone``); ``--card ID`` pins the
answer to a card read earlier (``wait --json`` prints it). ``answer`` takes
exact names only, never ``--state``: it answers only the questions you name.

Exit codes (the same for every verb here; docs/cli.md lists them):

==== =====================================================================
0    done
1    the server refused or failed (its reason is printed), or no server
2    usage: a bad flag, an unknown or ambiguous name
3    nothing to answer: no card waits there, or it has no such answer
4    the question changed since it was shown; nothing was answered
5    not confirmed: you said no, or work would leave this computer and
     there was no terminal to ask in and no ``--yes``
124  ``wait`` timed out
130  stopped with Ctrl+C
==== =====================================================================
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
import time
import urllib.parse
from typing import Dict, List, Optional, Sequence, Tuple

from backend import client
from backend import words as _words

__all__ = [
    "EXIT_CHANGED",
    "EXIT_NOTHING",
    "EXIT_NOT_CONFIRMED",
    "EXIT_REFUSED",
    "EXIT_TIMEOUT",
    "EXIT_USAGE",
    "add_new_from",
    "add_parsers",
    "add_select",
    "clean_text",
    "cmd_answer",
    "cmd_diff",
    "cmd_logs",
    "cmd_msg",
    "cmd_new",
    "cmd_wait",
    "parse_duration",
]

EXIT_OK = 0
EXIT_REFUSED = 1
EXIT_USAGE = 2
EXIT_NOTHING = 3
EXIT_CHANGED = 4
EXIT_NOT_CONFIRMED = 5
EXIT_TIMEOUT = 124
EXIT_INTERRUPTED = 130

#: How often ``wait`` and ``logs --follow`` read the server again.
POLL_S = 1.0
#: ``logs`` prints this many lines unless ``-n`` says otherwise.
LOGS_LINES = 100

#: ``wait --for`` choices; no ``--for`` = until it needs you.
WAIT_FOR = ("asks", "review", "idle", "landed", "any")
#: States that are still on their way: ``--for any`` waits through them.
_ON_ITS_WAY = ("working", "waiting", "moving")

#: How far a review's Yes carries the work (``--far``), as the card says it
#: (core.decisions ``FAR_WORDS``: "" = mark it reviewed, nothing ships).
FAR = {"review": "", "commit": "commit", "push": "push", "pr": "pr", "merge": "merge"}
_FAR_SAYS = {
    "": "mark it reviewed",
    "commit": "commit",
    "push": "commit, push",
    "pr": "commit, push, open PR",
    "merge": "commit, push, open PR, merge when green",
}


class UsageError(Exception):
    """A bad combination of names and flags: exit 2."""


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _q(title: str) -> str:
    """A title as one URL path segment (titles may contain spaces)."""
    return urllib.parse.quote(title, safe=":@")


def _stdin_is_tty() -> bool:
    try:
        return bool(sys.stdin.isatty())
    except Exception:  # noqa: BLE001 — exotic stdin replacements
        return False


def _err(text: str) -> None:
    print(text, file=sys.stderr)


def _one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def parse_duration(text: str) -> float:
    """``"30m"`` → 1800.0. Units s, m, h, d; a bare number is seconds."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([smhd]?)\s*", str(text or ""))
    if not m:
        raise argparse.ArgumentTypeError(
            "%r is not a duration: say 30s, 10m, 2h or 1d" % text
        )
    return (
        float(m.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
    )


def _say_duration(secs: float) -> str:
    secs = int(secs)
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if secs >= size and secs % size == 0:
            return "%d%s" % (secs // size, unit)
    return "%ds" % secs


#: CSI / OSC / other escape sequences, then the rest of the C0 controls
#: (tab and newline stay).
_ANSI = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"  # CSI: colours, cursor moves
    r"|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC: titles, links
    r"|\x1b[P^_][^\x1b]*\x1b\\"  # DCS / PM / APC
    r"|\x1b[@-Z\\-_]"  # two-byte escapes
)
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_text(text: str) -> str:
    """The terminal as text: no escape sequences, no control codes; a
    carriage return starts a new line."""
    text = _ANSI.sub("", str(text or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _CTRL.sub("", text)


# --------------------------------------------------------------------------- #
# Choosing sessions: names or --state
# --------------------------------------------------------------------------- #
_STATE_BY_WORD: Dict[str, str] = {}
for _sid, _s in _words.STATES.items():
    _STATE_BY_WORD[_sid] = _sid
    _STATE_BY_WORD[_s["cli"]] = _sid


def _state_arg(text: str) -> str:
    sid = _STATE_BY_WORD.get(str(text or "").strip().lower())
    if sid is None:
        raise argparse.ArgumentTypeError(
            "%r is not a state: one of %s"
            % (text, ", ".join(s["cli"] for s in _words.STATES.values()))
        )
    return sid


def add_select(p: argparse.ArgumentParser) -> None:
    """``--state STATE`` (repeatable): every session in that state."""
    p.add_argument(
        "--state",
        action="append",
        type=_state_arg,
        default=None,
        metavar="STATE",
        dest="states",
        help="every session in this state, instead of names: "
        + ", ".join(s["cli"] for s in _words.STATES.values())
        + " (repeat it for several)",
    )


def _resolve(instances: List[dict], needle: str, exact: bool = False) -> dict:
    """A session by exact title, else (unless ``exact``) by unambiguous
    prefix. A miss is a :class:`UsageError`."""
    by_title = {str(i.get("title", "")): i for i in instances if isinstance(i, dict)}
    if needle in by_title:
        return by_title[needle]
    matches = sorted(t for t in by_title if t.startswith(needle))
    if exact:
        hint = " (did you mean %s?)" % ", ".join(matches) if matches else ""
        raise UsageError(
            "no session named exactly %r%s: answer takes whole names" % (needle, hint)
        )
    if len(matches) == 1:
        return by_title[matches[0]]
    if not matches:
        raise UsageError("no session named %r (run `mindflock ls`)" % needle)
    raise UsageError("%r could be any of: %s" % (needle, ", ".join(matches)))


def _instances(base: str) -> List[dict]:
    return [i for i in client.get(base, "/api/instances") or [] if isinstance(i, dict)]


def _select(
    instances: List[dict],
    names: Sequence[str],
    states: Optional[Sequence[str]],
    *,
    exact: bool = False,
) -> List[dict]:
    """The sessions named (all resolved before anything is done, so a typo
    touches nothing), or every one in ``states``; in the sidebar's order."""
    if names and states:
        raise UsageError("name sessions or use --state, not both")
    if states:
        want = set(states)
        rows = [i for i in instances if _words.state_of(i) in want]
        if not rows:
            raise UsageError(
                "no session is %s"
                % " or ".join(_words.state_cli(s) for s in sorted(want))
            )
        return rows
    if not names:
        raise UsageError("name a session (or use --state)")
    out: List[dict] = []
    for needle in names:
        row = _resolve(instances, needle, exact=exact)
        if all(r.get("title") != row.get("title") for r in out):
            out.append(row)
    return out


def _state_fields(row: dict) -> dict:
    sid = _words.state_of(row)
    return {"state": _words.state_cli(sid), "state_id": sid}


def _run(fn, args: argparse.Namespace) -> int:
    """``fn(args)`` with a usage error as exit 2 and Ctrl+C as 130. Server
    errors go up to ``cli.main``, which prints them and exits 1."""
    try:
        return fn(args)
    except UsageError as err:
        _err("error: %s" % err)
        return EXIT_USAGE
    except KeyboardInterrupt:
        return EXIT_INTERRUPTED


# --------------------------------------------------------------------------- #
# Parsers
# --------------------------------------------------------------------------- #
_EXIT_EPILOG = (
    "Exit codes: 0 done · 1 the server refused (its reason is printed) or no "
    "server · 2 usage · 3 nothing to answer · 4 the question changed, nothing "
    "was answered · 5 not confirmed · 124 timed out · 130 Ctrl+C"
)


class _Intermixed(argparse.ArgumentParser):
    """A subparser whose names may come after its flags (``diff a --stat
    src/``): argparse fills a ``*`` positional only once, so the words are
    read intermixed (argparse's own ``parse_known_intermixed_args``, which
    calls back into this method, hence the guard)."""

    _mixing = False

    def parse_known_args(self, args=None, namespace=None):
        if self._mixing:
            return super().parse_known_args(args, namespace)
        self._mixing = True
        try:
            return self.parse_known_intermixed_args(args, namespace)
        finally:
            self._mixing = False


def add_parsers(sub, server_opts: argparse.ArgumentParser) -> None:
    """Register ``logs``, ``diff``, ``wait`` and ``answer``."""
    was = sub._parser_class  # noqa: SLF001 — one class for these four only
    sub._parser_class = _Intermixed  # noqa: SLF001
    try:
        _add_parsers(sub, server_opts)
    finally:
        sub._parser_class = was  # noqa: SLF001


def _wrap(*paragraphs: str) -> str:
    """Help text kept as paragraphs (a line that starts with two spaces is
    an example and stays as written)."""
    import textwrap

    out = []
    for par in paragraphs:
        out.append(par if par.startswith("  ") else textwrap.fill(par, 78))
    return "\n\n".join(out)


def _add_parsers(sub, server_opts: argparse.ArgumentParser) -> None:
    fmt = argparse.RawDescriptionHelpFormatter

    logs = sub.add_parser(
        "logs",
        parents=[server_opts],
        formatter_class=fmt,
        help="print a session's terminal as text",
        description=_wrap(
            "Print a session's terminal as text (the reader view: no "
            "control codes). Several names print one after another under a "
            "`==> name <==` line; with --follow each line starts with its name."
        ),
        epilog=_wrap(_EXIT_EPILOG),
    )
    logs.add_argument("names", nargs="*", metavar="NAME", help="session(s)")
    logs.add_argument(
        "-n",
        "--lines",
        type=int,
        default=None,
        metavar="LINES",
        help="the last LINES lines (default %d, or all of --since; 0 = all)"
        % LOGS_LINES,
    )
    logs.add_argument(
        "-f",
        "--follow",
        action="store_true",
        help="keep printing new lines until Ctrl+C",
    )
    logs.add_argument(
        "--since",
        type=parse_duration,
        default=None,
        metavar="AGO",
        help="only what it said in the last AGO (10m, 2h); read from the "
        "agent's own transcript, so only for agents that keep one",
    )
    logs.add_argument("--json", action="store_true", dest="as_json")
    add_select(logs)

    diff = sub.add_parser(
        "diff",
        parents=[server_opts],
        formatter_class=fmt,
        help="a session's changes against its base branch",
        description=_wrap(
            "A session's changes against its base branch, as a "
            "unified diff (committed and not, new files included). After the "
            "first NAME, a word that is exactly another session's name is one "
            "more session; the rest are files (a path, a folder, or a pattern "
            "like '*.py'). --stat prints the file list with the two facts: "
            '"also changed by <session>" and "N files import it".'
        ),
        epilog=_wrap(_EXIT_EPILOG),
    )
    diff.add_argument(
        "words", nargs="*", metavar="NAME|FILE", help="session(s), then file(s)"
    )
    diff.add_argument(
        "--stat",
        action="store_true",
        help="the changed files with their facts, not the diff",
    )
    diff.add_argument("--json", action="store_true", dest="as_json")
    add_select(diff)

    wait = sub.add_parser(
        "wait",
        parents=[server_opts],
        formatter_class=fmt,
        help="wait until sessions need you (or reach a state)",
        description=_wrap(
            "Wait until each named session needs you (the default) "
            "or reaches the state --for names, and print one line per session "
            'as it does: NAME  STATE  "what it says". A session already there '
            "is printed at once. Returns when every one has; exit 124 when "
            "--timeout runs out first. --for: asks (it asks you something), "
            "review (finished, work to check), idle (nothing to do), landed (its "
            "work is merged), any (wherever it next stops: needs you, idle or "
            "landed)."
        ),
        epilog=_wrap(_EXIT_EPILOG),
    )
    wait.add_argument("names", nargs="*", metavar="NAME", help="session(s)")
    wait.add_argument(
        "--for",
        dest="want",
        choices=WAIT_FOR,
        default=None,
        help="the state to wait for (default: until it needs you)",
    )
    wait.add_argument(
        "--timeout",
        type=parse_duration,
        default=None,
        metavar="AFTER",
        help="give up after AFTER (30s, 30m, 2h) with exit 124",
    )
    wait.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="one JSON object per line, with the card's id to pin `answer --card`",
    )
    add_select(wait)

    answer = sub.add_parser(
        "answer",
        parents=[server_opts],
        formatter_class=fmt,
        help="answer a session's card: the same as its Yes / No button",
        description=_wrap(
            "Answer the card a session shows in Needs you, exactly "
            "as its button does (POST /api/decisions/{id}/{op}). With one name "
            "and no answer it shows the card (a plan card shows the plan) and "
            "each answer it takes, with what that answer sends. It prints the "
            "question, then what the answer did. A No that sends work back needs "
            "--note: the server refuses it without one. A Yes that sends work "
            "off this computer (a push, a PR, a merge) asks first, unless "
            "--yes. If the question changed before the answer got there, nothing "
            "is answered (exit 4). Names must be whole: answer never guesses "
            "which question you mean.",
            "  mindflock answer csv-export yes\n"
            "  mindflock answer billing-export no --note 'keep the old column names'\n"
            "  mindflock answer add-redis --pick 2\n"
            "  mindflock answer rate-limit-plan\n"
            "  mindflock answer csv-export --undo",
        ),
        epilog=_wrap(_EXIT_EPILOG),
    )
    answer.add_argument(
        "words",
        nargs="*",
        metavar="NAME... yes|no",
        help="the session(s), then yes or no",
    )
    answer.add_argument(
        "--note",
        default="",
        metavar="TEXT",
        help="what the agent reads with your No (needed when it sends work back)",
    )
    answer.add_argument(
        "--pick",
        type=int,
        default=None,
        metavar="N",
        help="choose answer N of a card that asks you to choose, or start a "
        "plan another way (the numbers `answer NAME` lists)",
    )
    answer.add_argument(
        "--far",
        choices=tuple(FAR),
        default=None,
        help="say yes and carry the review's work this far, for this card "
        "only, as the card's chip does (review = mark it reviewed, nothing "
        "ships); the project's rule is left as it is",
    )
    answer.add_argument(
        "--card",
        default="",
        metavar="ID",
        help="answer only if the card is still this one (from `wait --json`)",
    )
    answer.add_argument(
        "--undo",
        action="store_true",
        help="take back your last answer, while that is still possible",
    )
    answer.add_argument(
        "-y",
        "--yes",
        dest="assume_yes",
        action="store_true",
        help="don't ask before a Yes that sends work off this computer",
    )
    answer.add_argument("--json", action="store_true", dest="as_json")


def add_new_from(new: argparse.ArgumentParser) -> None:
    """``mindflock new --from FILE``: one session per line of FILE."""
    new.add_argument(
        "--from",
        dest="from_file",
        default=None,
        metavar="FILE",
        help="start one session per line of FILE ('-' = stdin): each line is "
        "its prompt; blank lines and lines starting with # are skipped",
    )


# --------------------------------------------------------------------------- #
# logs
# --------------------------------------------------------------------------- #
def _history_lines(base: str, title: str) -> List[str]:
    """The session's terminal as text lines (``GET /history?pane=agent``:
    the agent's transcript, else the terminal's whole scrollback)."""
    try:
        text = client.get_text(base, "/api/instances/%s/history?pane=agent" % _q(title))
    except client.ApiError as err:
        if err.status == 404:
            raise client.ClientError(
                "%s has no terminal to read now (its agent is not running)" % title
            ) from None
        raise
    lines = clean_text(text).split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def _block_lines(blk: dict) -> List[str]:
    """One transcript block as text lines."""
    kind = blk.get("kind")
    text = clean_text(str(blk.get("text") or "")).rstrip()
    if kind == "user":
        body = text.split("\n") if text else [""]
        return ["> " + body[0]] + ["  " + x for x in body[1:]]
    if kind == "assistant":
        return text.split("\n") if text else []
    if kind == "tool_call":
        return [
            "  [%s] %s" % (blk.get("tool") or "tool", _one_line(blk.get("summary")))
        ]
    if kind == "tool_result" and blk.get("is_error"):
        return ["  [error] %s" % _one_line(blk.get("summary"))]
    if kind == "edit":
        return ["  [edit] %s" % (blk.get("path") or "")]
    return []


def _since_lines(
    base: str, title: str, since: float, now: float
) -> Optional[List[str]]:
    """What the session said in the last ``since`` seconds, from its
    transcript's timed blocks (``GET /conversation``); None when its agent
    keeps no transcript MindFlock reads."""
    path = "/api/instances/%s/conversation" % _q(title)
    after, cid, blocks, kind = 0, "", [], ""
    for _ in range(64):  # 64 × 8 MB: far past any real transcript
        q = "?after=%d&max_bytes=%d" % (after, 8 * 1024 * 1024)
        if cid:
            q += "&conversation=" + urllib.parse.quote(cid)
        got = client.get(base, path + q) or {}
        kind = kind or str(got.get("provider") or "")
        cid = str(got.get("conversation_id") or cid)
        blocks.extend(b for b in got.get("blocks") or [] if isinstance(b, dict))
        nxt = int(got.get("offset") or 0)
        if not got.get("more") or nxt <= after:
            break
        after = nxt
    if not kind:
        return None
    cutoff = now - since
    out: List[str] = []
    for blk in blocks:
        try:
            ts = float(blk.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0.0
        if ts >= cutoff:
            out.extend(_block_lines(blk))
    return out


def _new_lines(old: List[str], new: List[str]) -> List[str]:
    """The lines of ``new`` that come after what ``old`` already printed."""
    if not old:
        return new
    if new[: len(old)] == old:
        return new[len(old) :]
    tail = [x for x in old if x.strip()][-5:]
    for n in range(len(tail), 0, -1):  # the longest old tail found again
        want = tail[-n:]
        for j in range(len(new) - n, -1, -1):
            if new[j : j + n] == want:
                return new[j + n :]
    return new  # redrawn past recognition: print what it shows now


def _tail(lines: List[str], n: int) -> List[str]:
    return lines[-n:] if n and n > 0 else lines


def cmd_logs(args: argparse.Namespace) -> int:
    return _run(_logs, args)


def _logs(args: argparse.Namespace) -> int:
    if args.lines is not None and args.lines < 0:
        raise UsageError("-n takes 0 (all) or more lines")
    base = client.discover(args.host, args.port)
    rows = _select(_instances(base), args.names, args.states)
    many = len(rows) > 1
    now = time.time()
    seen: Dict[str, List[str]] = {}
    out_json = []
    for idx, row in enumerate(rows):
        title = str(row.get("title", ""))
        lines: Optional[List[str]] = None
        if args.since is not None:
            lines = _since_lines(base, title, args.since, now)
            if lines is None:
                _err(
                    "note: %s's agent keeps no transcript with times; printing its "
                    "last lines instead of --since" % title
                )
        hist = _history_lines(base, title) if (lines is None or args.follow) else []
        if lines is None:
            lines = hist
        seen[title] = hist
        n = args.lines
        if n is None:
            n = 0 if args.since is not None else LOGS_LINES
        lines = _tail(lines, n)
        if args.as_json:
            if args.follow:
                for line in lines:
                    print(json.dumps({"session": title, "line": line}))
            else:
                out_json.append(dict(session=title, lines=lines, **_state_fields(row)))
            continue
        if args.follow and many:
            for line in lines:
                print("%s | %s" % (title, line))
            continue
        if many:
            if idx:
                print()
            print("==> %s <==" % title)
        for line in lines:
            print(line)
    if args.as_json and not args.follow:
        print(json.dumps(out_json, indent=2, ensure_ascii=False))
    if not args.follow:
        return EXIT_OK
    sys.stdout.flush()
    while True:
        time.sleep(POLL_S)
        for row in rows:
            title = str(row.get("title", ""))
            try:
                fresh = _history_lines(base, title)
            except client.ClientError:
                continue  # between restarts: try again next round
            new = _new_lines(seen.get(title) or [], fresh)
            seen[title] = fresh
            for line in new:
                if args.as_json:
                    print(json.dumps({"session": title, "line": line}))
                elif many:
                    print("%s | %s" % (title, line))
                else:
                    print(line)
        sys.stdout.flush()


# --------------------------------------------------------------------------- #
# diff
# --------------------------------------------------------------------------- #
def _split_diff_words(
    instances: List[dict], words: List[str], states: Optional[List[str]]
) -> Tuple[List[dict], List[str]]:
    """``(sessions, files)`` of ``diff NAME... FILE...``: the first word is a
    session (a prefix is fine); a following word that is exactly another
    session's name is one more; the rest are files. With ``--state`` every
    word is a file."""
    if states:
        return _select(instances, [], states), list(words)
    if not words:
        raise UsageError("name a session (or use --state)")
    known = {str(i.get("title", "")) for i in instances}
    names, rest = [words[0]], list(words[1:])
    while rest and rest[0] in known:
        names.append(rest.pop(0))
    return _select(instances, names, None), rest


def _file_of(chunk: str) -> str:
    """The path a ``diff --git a/X b/Y`` chunk changes (Y; X for a delete)."""
    head = chunk.split("\n", 1)[0]
    m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?$', head)
    if not m:
        return ""
    return m.group(2) if m.group(2) != "/dev/null" else m.group(1)


def _wanted(path: str, files: List[str]) -> bool:
    if not files:
        return True
    for f in files:
        f = f.rstrip("/")
        if path == f or path.startswith(f + "/") or fnmatch.fnmatch(path, f):
            return True
    return False


def _only_files(content: str, files: List[str]) -> str:
    if not files:
        return content
    chunks = re.split(r"(?m)^(?=diff --git )", content)
    return "".join(c for c in chunks if c and _wanted(_file_of(c), files))


def _fact_text(f: dict) -> str:
    facts = []
    also = [str(x) for x in f.get("also_changed_by") or []]
    if also:
        more = int(f.get("also_more") or 0)
        facts.append(
            "also changed by "
            + ", ".join(also)
            + (" and %d more" % more if more else "")
        )
    n = int(f.get("imported_by") or 0)
    if n:
        facts.append("%d %s import it" % (n, "file" if n == 1 else "files"))
    return " · ".join(facts)


def cmd_diff(args: argparse.Namespace) -> int:
    return _run(_diff, args)


def _diff(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    rows, files = _split_diff_words(_instances(base), args.words, args.states)
    many = len(rows) > 1
    rc = EXIT_OK
    out_json = []
    for idx, row in enumerate(rows):
        title = str(row.get("title", ""))
        if args.stat:
            got = client.get(base, "/api/instances/%s/diff/facts" % _q(title)) or {}
            listed = [
                f
                for f in got.get("files") or []
                if isinstance(f, dict) and _wanted(str(f.get("path") or ""), files)
            ]
            if args.as_json:
                out_json.append(
                    {
                        "session": title,
                        "files": listed,
                        "imports_partial": bool(got.get("imports_partial")),
                    }
                )
                continue
            if many:
                print("%s==> %s <==" % ("\n" if idx else "", title))
            if not listed:
                print("no changes" + (" in those files" if files else ""))
                continue
            width = max(len(str(f.get("path") or "")) for f in listed)
            for f in listed:
                counts = "+%d -%d" % (
                    int(f.get("added") or 0),
                    int(f.get("removed") or 0),
                )
                facts = _fact_text(f)
                print(
                    (
                        "%s  %s%s"
                        % (
                            str(f.get("path") or "").ljust(width),
                            counts.ljust(10),
                            facts,
                        )
                    ).rstrip()
                )
            add = sum(int(f.get("added") or 0) for f in listed)
            rem = sum(int(f.get("removed") or 0) for f in listed)
            print(
                "%d %s changed, +%d -%d"
                % (len(listed), "file" if len(listed) == 1 else "files", add, rem)
            )
            if got.get("imports_partial"):
                print(
                    "(import counts are partial: the import index could not read every file)"
                )
            continue
        got = client.get(base, "/api/instances/%s/diff?base=fork" % _q(title)) or {}
        if got.get("error"):
            _err("error: %s: %s" % (title, got["error"]))
            rc = EXIT_REFUSED
            continue
        content = _only_files(str(got.get("content") or ""), files)
        if args.as_json:
            out_json.append({"session": title, "diff": content})
            continue
        if many:
            print("%s==> %s <==" % ("\n" if idx else "", title))
        if content:
            sys.stdout.write(content if content.endswith("\n") else content + "\n")
        elif many:
            print("no changes" + (" in those files" if files else ""))
    if args.as_json:
        print(json.dumps(out_json, indent=2, ensure_ascii=False))
    return rc


# --------------------------------------------------------------------------- #
# wait
# --------------------------------------------------------------------------- #
def _cards_by_session(base: str) -> Optional[Dict[str, dict]]:
    """Each session's card in Needs you (at most one); None from a server
    without ``/api/decisions``."""
    try:
        got = client.get(base, "/api/decisions")
    except client.ApiError:
        return None
    out: Dict[str, dict] = {}
    for c in (got or {}).get("cards") or []:
        title = str(((c or {}).get("session") or {}).get("title") or "")
        if title and title not in out:
            out[title] = c
    return out


def _state_with_card(row: dict, card: Optional[dict]) -> str:
    """The row's state id; a session whose card is a review is in review
    (the card can be there before the row says so)."""
    st = _words.state_of(row)
    if (card or {}).get("kind") == "review" and st == "idle":
        return "review"
    return st


def _arrived(row: dict, card: Optional[dict], want: Optional[str]) -> Optional[str]:
    """The state id when ``row`` is where ``wait`` waits for it, else None."""
    rs = _words.row_status(row)
    st = _state_with_card(row, card)
    if want is None:
        return st if (card or rs["needs_you"]) else None
    if want == "review":
        return st if st == "review" or (card or {}).get("kind") == "review" else None
    if want == "any":
        return st if (card or st not in _ON_ITS_WAY) else None
    return st if st == want else None


def _wait_line(title: str, st: str, row: dict, card: Optional[dict]) -> dict:
    rs = _words.row_status(row)
    headline = _one_line((card or {}).get("headline") or rs.get("line") or "")
    return {
        "session": title,
        "state": _words.state_cli(st),
        "state_id": st,
        "needs_you": bool(card) or bool(rs["needs_you"]),
        "headline": headline,
        "card": (card or {}).get("id") or None,
        "kind": (card or {}).get("kind") or None,
    }


def cmd_wait(args: argparse.Namespace) -> int:
    return _run(_wait, args)


def _wait(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    rows = _select(_instances(base), args.names, args.states)
    pending = [str(r.get("title", "")) for r in rows]
    width = max(len(t) for t in pending)
    deadline = None if args.timeout is None else time.monotonic() + args.timeout
    need_cards = args.want in (None, "review", "any")
    gone: List[str] = []
    first = True
    while pending:
        if not first:
            if deadline is not None and time.monotonic() >= deadline:
                _err(
                    "timed out after %s: still waiting on %s"
                    % (_say_duration(args.timeout), ", ".join(pending))
                )
                return EXIT_TIMEOUT
            time.sleep(POLL_S)
        first = False
        try:
            by_title = {str(i.get("title", "")): i for i in _instances(base)}
            cards = (_cards_by_session(base) if need_cards else None) or {}
        except client.ServerNotFound:
            continue  # a restart: keep waiting, the timeout still counts
        for title in list(pending):
            row = by_title.get(title)
            if row is None:
                _err("%s is gone: it was closed or deleted" % title)
                pending.remove(title)
                gone.append(title)
                continue
            card = cards.get(title)
            st = _arrived(row, card, args.want)
            if st is None:
                continue
            pending.remove(title)
            line = _wait_line(title, st, row, card)
            if args.as_json:
                print(json.dumps(line, ensure_ascii=False))
            else:
                text = "%s  %s" % (title.ljust(width), line["state"].ljust(7))
                if line["headline"]:
                    text += '  "%s"' % line["headline"]
                print(text.rstrip())
            sys.stdout.flush()
    return EXIT_REFUSED if gone else EXIT_OK


# --------------------------------------------------------------------------- #
# answer
# --------------------------------------------------------------------------- #
def _confirm(question: str) -> bool:
    try:
        reply = input(question + " [y/N] ")
    except EOFError:
        return False
    return reply.strip().lower() in ("y", "yes")


def _outward_question(card: dict, row: dict) -> str:
    """What will leave this computer, in one sentence ("This pushes
    feat/csv-export and opens a PR into main. Go on?")."""
    yes = card.get("yes") or {}
    if card.get("kind") == "permission":
        # A permission held by its command (answer_block.key_rule): the
        # command and what it can't take back, not a check that failed.
        ans = card.get("answer") or {}
        cmd = _one_line((ans.get("what") or {}).get("command"))
        risk = _one_line(ans.get("risk"))
        said = ("This runs %s." % cmd) if cmd else "This answers Yes."
        return said + (" " + risk if risk else "") + " Go on?"
    effect = _one_line(yes.get("effect"))
    far = str((card.get("review") or {}).get("far") or "")
    branch = str(row.get("branch") or "")
    m = re.search(r"\binto (\S+?)(?: and|$)", effect)
    into = m.group(1) if m else "its base branch"
    said = {
        "push": "This pushes %s to origin." % branch,
        "pr": "This pushes %s and opens a PR into %s." % (branch, into),
        "merge": "This pushes %s, opens a PR into %s and merges it when its "
        "checks pass." % (branch, into),
    }.get(far)
    if not (said and branch):
        said = "This sends work off this computer: %s." % (effect or "its Yes")
    if yes.get("careful"):
        said = "Its own check failed. " + said
    return said + " Go on?"


def _picks(card: dict) -> List[dict]:
    """What ``--pick N`` can press on a card: its choice rows, then a plan's
    other ways to start (core.plan_card extras, numbered as the agent numbers
    them; their effect quotes that number)."""
    opts = [o for o in ((card.get("choice") or {}).get("options")) or [] if o]
    opts += [
        x
        for x in card.get("extras") or []
        if card.get("kind") == "plan" and x.get("key") and x.get("op") != "open"
    ]
    return opts


def _choice_list(card: dict) -> str:
    return "; ".join("%s) %s" % (o.get("key"), o.get("label")) for o in _picks(card))


def _plan_lines(plan: dict) -> List[str]:
    """A plan card's plan, as the terminal shows it: its own lines, or
    what MindFlock could not read."""
    if not plan.get("found"):
        return [str(plan.get("note") or "MindFlock could not read the plan.")]
    lines = clean_text(str(plan.get("text") or "")).splitlines()
    if plan.get("note"):
        lines += ["", "(%s)" % plan["note"]]
    return lines


def _show_card(card: dict, title: str) -> None:
    """``answer NAME`` with no answer: the card and each answer it takes,
    as the command that sends it."""
    print("%s: %s" % (title, _one_line(card.get("headline"))))
    if card.get("kind") == "plan" and isinstance(card.get("plan"), dict):
        print()
        for line in _plan_lines(card["plan"]):
            print("  | " + line if line else "  |")
        print()
    look_at = card.get("look_at") or {}
    look = _one_line(look_at.get("text"))
    if look:
        # A command or a file says what it is (core/decisions.py LOOK_LABELS);
        # any other look-at line is its own words.
        label = {"command": "It wants to run: ", "file": "The file: "}.get(
            look_at.get("kind"), ""
        )
        print("  " + label + look)
    print("Answers:")
    rows = []
    for word, btn in (("yes", card.get("yes")), ("no", card.get("no"))):
        if btn and btn.get("op"):
            note = " --note TEXT" if word == "no" and btn.get("note_required") else ""
            rows.append((word + note, btn))
    rows += [("--pick %s" % o.get("key"), o) for o in _picks(card)]
    if not rows:
        print("  none here: open it with `mindflock attach %s`" % title)
        return
    width = max(len(w) for w, _ in rows)
    for w, btn in rows:
        effect = _one_line(btn.get("effect") or btn.get("desc"))
        print(
            "  %s  %s%s"
            % (w.ljust(width), btn.get("label"), (" — " + effect) if effect else "")
        )


def _pick_op(card: dict, args: argparse.Namespace, word: str) -> Tuple[str, str]:
    """``(op, why_not)`` for the answer asked: the op to send, or why this
    card has no such answer."""
    title = str((card.get("session") or {}).get("title") or "")
    if args.pick is not None:
        for o in _picks(card):
            if str(o.get("key")) == str(args.pick):
                return str(o.get("op") or ""), ""
        listed = _choice_list(card)
        if listed:
            return "", "it has no answer %d: %s" % (args.pick, listed)
        return "", "it does not ask you to choose (answer yes or no)"
    btn = card.get("yes") if word == "yes" else card.get("no")
    if btn and btn.get("op"):
        if word == "yes" and args.far is not None:
            if card.get("kind") != "review":
                return "", "--far is for a review's Yes, and this card is not a review"
            review = card.get("review") or {}
            far = str(review.get("far") or "")
            if far != FAR[args.far] and not review.get("far_options"):
                return "", (
                    "its Yes would %s, not %s, and how far it goes can't be "
                    "changed on this card (%s)"
                    % (
                        _FAR_SAYS.get(far, far),
                        _FAR_SAYS[FAR[args.far]],
                        review.get("far_rule") or "its rule",
                    )
                )
        return str(btn["op"]), ""
    if card.get("choice"):
        return "", "it asks you to choose: answer with --pick N (%s)" % _choice_list(
            card
        )
    return "", "it has no %s to press here; open it with `mindflock attach %s`" % (
        "Yes" if word == "yes" else "No",
        title,
    )


def _label_of(card: dict, op: str) -> str:
    for btn in (card.get("yes"), card.get("no")):
        if btn and btn.get("op") == op:
            return str(btn.get("label") or op)
    for o in _picks(card):
        if o.get("op") == op:
            return str(o.get("label") or op)
    return op


def _answer_one(
    base: str, row: dict, word: str, args: argparse.Namespace
) -> Tuple[int, dict]:
    title = str(row.get("title", ""))
    got = client.get(base, "/api/decisions?session=%s" % urllib.parse.quote(title))
    cards = [c for c in (got or {}).get("cards") or [] if isinstance(c, dict)]
    out = {"session": title, "ok": False}
    if not cards:
        _err("Nothing to answer on %s: no card waits on you there." % title)
        return EXIT_NOTHING, dict(out, code="nothing")
    card = cards[0]
    out["card"] = card.get("id")
    headline = _one_line(card.get("headline"))
    if args.card and card.get("id") != args.card:
        _err(
            "Not answered: the question on %s changed since you saw it. It now "
            "asks: %s" % (title, headline or card.get("short") or card.get("kind"))
        )
        return EXIT_CHANGED, dict(out, code="gone")
    if not args.as_json:
        print("%s: %s" % (title, headline))
        sys.stdout.flush()  # before any refusal on stderr
    op, why_not = _pick_op(card, args, word)
    if not op:
        _err("Not answered: %s" % why_not)
        return EXIT_NOTHING, dict(out, code="no_such_answer", error=why_not)
    yes = card.get("yes") or {}
    chip = None  # (card id, the far to put back) when --far moved the chip
    if op == yes.get("op") and card.get("kind") == "review" and args.far is not None:
        # --far is the card's chip (POST /api/carry/cards/<id>), then its
        # one button: the same path as the app, with the server's words.
        review = card.get("review") or {}
        want = FAR[args.far]
        if str(review.get("far") or "") != want:
            was = review.get("far") if review.get("far_source") == "card" else None
            try:
                got = client.post(
                    base,
                    "/api/carry/cards/%s" % _q(str(card.get("id") or "")),
                    {"far": want},
                )
            except client.ApiError as err:
                _err("Not answered: %s" % (err.message or err))
                return EXIT_REFUSED, dict(out, code="no_chip", error=err.message)
            if not (got or {}).get("card"):
                _err("Not answered: the question on %s changed." % title)
                return EXIT_CHANGED, dict(out, code="gone")
            chip = (str(card.get("id") or ""), was)
            card = got["card"]
            yes = card.get("yes") or {}
            if not args.as_json:
                print(
                    "  After Yes: %s · %s"
                    % (
                        _FAR_SAYS.get(want, want),
                        (card.get("review") or {}).get("far_rule") or "this card only",
                    )
                )
    if op == yes.get("op") and (yes.get("outward") or yes.get("careful")):
        question = _outward_question(card, row)
        if not args.assume_yes:
            if not _stdin_is_tty():
                _put_chip_back(base, chip)
                _err(
                    "Not answered: %s Run it again with --yes to send it."
                    % question[: -len(" Go on?")]
                )
                return EXIT_NOT_CONFIRMED, dict(out, code="not_confirmed")
            if not _confirm(question):
                _put_chip_back(base, chip)
                _err("Not answered: nothing was sent.")
                return EXIT_NOT_CONFIRMED, dict(out, code="not_confirmed")
    body = {"note": args.note} if args.note else {}
    trust = card.get("trust") if isinstance(card.get("trust"), dict) else {}
    if trust.get("hash"):
        # Code MindFlock held back: the answer names the text it was about.
        body["hash"] = str(trust["hash"])
    if op == yes.get("op") and card.get("kind") == "review":
        # What it was told it would do: the server does exactly that, or
        # nothing and says what changed (core.carry check_seen).
        body["far"] = str((card.get("review") or {}).get("far") or "")
        body["words"] = {
            "label": str(yes.get("label") or ""),
            "effect": str(yes.get("effect") or ""),
        }
    path = "/api/decisions/%s/%s" % (_q(str(card.get("id") or "")), _q(op))
    try:
        res = client.post(base, path, body) or {}
    except client.ApiError as err:
        code = str((err.payload or {}).get("code") or "")
        _err("Not answered: %s" % (err.message or err))
        if err.status == 404 and code == "gone":
            return EXIT_CHANGED, dict(out, code="gone", error=err.message)
        if err.status == 409 and code in ("changed", "say_far"):
            # How far it goes changed since it was read: nothing was sent.
            return EXIT_CHANGED, dict(out, code=code, error=err.message)
        return EXIT_REFUSED, dict(out, code=code or "refused", error=err.message)
    said = _label_of(card, op)
    # The server says a Yes's or No's effect; a pick's are the card's words.
    effect = _one_line(res.get("effect")) or next(
        (_one_line(o.get("effect")) for o in _picks(card) if o.get("op") == op), ""
    )
    outcome = _one_line(res.get("outcome"))
    out.update(ok=True, op=op, said=said, effect=effect, outcome=outcome)
    if res.get("open"):
        out["open"] = res["open"]
    if not args.as_json:
        print("  %s%s" % (said, (" — " + effect) if effect else ""))
        if outcome and outcome != effect:
            print("  " + outcome)
    return EXIT_OK, out


def _show_one(base: str, row: dict, args: argparse.Namespace) -> int:
    title = str(row.get("title", ""))
    got = client.get(base, "/api/decisions?session=%s" % urllib.parse.quote(title))
    cards = [c for c in (got or {}).get("cards") or [] if isinstance(c, dict)]
    if not cards:
        _err("Nothing to answer on %s: no card waits on you there." % title)
        return EXIT_NOTHING
    if args.as_json:
        print(json.dumps(cards[0], indent=2, ensure_ascii=False))
    else:
        _show_card(cards[0], title)
    return EXIT_OK


def _put_chip_back(base: str, chip) -> None:
    """Undo what --far did to the card's chip when nothing was sent."""
    if not chip:
        return
    try:
        client.post(base, "/api/carry/cards/%s" % _q(chip[0]), {"far": chip[1]})
    except Exception:  # noqa: BLE001 — the card says where it stands
        pass


def _review_card_id(card: dict) -> str:
    """The Needs you card id of a review card (core.decisions ``_card_id``
    over its key ``check:<id>@<finished_at>``)."""
    import hashlib

    key = "check:%s@%s" % (card.get("id") or "", card.get("finished_at") or "")
    return "review-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _undo(base: str, title: str, args: argparse.Namespace) -> int:
    """Take back the newest answer (to ``title``, when named) — only a
    review's Yes that shipped nothing can be, as in the app (frontend
    lib/deckSend.ts); anything else was already sent."""
    got = client.get(base, "/api/decisions?answers=1") or {}
    answers = [
        a
        for a in got.get("answers") or []
        if isinstance(a, dict) and not a.get("undone")
    ]
    if title:
        answers = [a for a in answers if a.get("session") == title]
    if not answers:
        _err("Nothing to undo%s." % (" on %s" % title if title else ""))
        return EXIT_NOTHING
    last = answers[0]
    who = str(last.get("session") or "")
    said = str(last.get("said") or "")
    if last.get("kind") != "review" or last.get("op") != "yes":
        _err(
            "Can't undo %s%s: it was sent already%s."
            % (
                '"%s"' % said,
                " to %s" % who if who else "",
                " (%s)" % last["outcome"] if last.get("outcome") else "",
            )
        )
        return EXIT_REFUSED
    reviews = client.get(base, "/api/todo/review?all=1") or {}
    match = [
        c
        for c in reviews.get("cards") or []
        if isinstance(c, dict) and _review_card_id(c) == last.get("card")
    ]
    if not match:
        _err("Can't undo it: its review card is gone.")
        return EXIT_REFUSED
    cid = str(match[0].get("id") or "")
    try:
        client.post(
            base, "/api/todo/review/%s/verdict" % _q(cid), {"verdict": "reopen"}
        )
    except client.ApiError as err:
        _err("Can't undo it: %s" % (err.message or err))
        return EXIT_REFUSED
    client.post(
        base, "/api/decisions/answers", {"card": last.get("card"), "undone": True}
    )
    if args.as_json:
        print(json.dumps({"session": who, "card": last.get("card"), "undone": True}))
    else:
        print("Undone. It is back on your list.")
    return EXIT_OK


def cmd_answer(args: argparse.Namespace) -> int:
    return _run(_answer, args)


def _answer(args: argparse.Namespace) -> int:
    words = list(args.words)
    word = ""
    if words and words[-1].lower() in ("yes", "no", "y", "n"):
        word = {"y": "yes", "n": "no"}.get(words[-1].lower(), words[-1].lower())
        words.pop()
    if args.undo:
        if word or args.pick is not None or args.note or args.far or args.card:
            raise UsageError("--undo takes at most a session name and nothing else")
        if len(words) > 1:
            raise UsageError("--undo takes back one answer: name one session or none")
        base = client.discover(args.host, args.port)
        title = ""
        if words:
            title = str(_resolve(_instances(base), words[0], exact=True).get("title"))
        return _undo(base, title, args)
    if args.pick is not None and word:
        raise UsageError("say yes, no or --pick N, not two of them")
    if args.pick is None and not word and len(words) != 1:
        raise UsageError("say yes or no (or --pick N) after the name")
    if args.far is not None and word != "yes":
        raise UsageError("--far goes with yes")
    if not words:
        raise UsageError("name the session whose card you answer")
    if args.card and len(words) > 1:
        raise UsageError("--card pins one card: name one session")
    base = client.discover(args.host, args.port)
    rows = _select(_instances(base), words, None, exact=True)
    if args.pick is None and not word:
        # One name and no answer: show its card and what each answer sends.
        return _show_one(base, rows[0], args)
    rc = EXIT_OK
    results = []
    for row in rows:
        code, res = _answer_one(base, row, word, args)
        results.append(res)
        if code and not rc:
            rc = code
    if args.as_json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    return rc


# --------------------------------------------------------------------------- #
# new --from FILE, msg NAME... -- TEXT
# --------------------------------------------------------------------------- #
def _slug(line: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", line.lower())[:4]
    return "-".join(words)[:40].strip("-") or "session"


def _free_title(base_title: str, taken: set) -> str:
    if base_title not in taken:
        return base_title
    n = 2
    while "%s-%d" % (base_title, n) in taken:
        n += 1
    return "%s-%d" % (base_title, n)


def cmd_new(args: argparse.Namespace) -> int:
    """``new --from FILE``: one session per line; otherwise ``cli._cmd_new``."""
    from backend import cli

    if not getattr(args, "from_file", None):
        return cli._cmd_new(args)
    if args.prompt:
        _err("error: --from gives each session its prompt; leave out -p")
        return EXIT_USAGE
    try:
        if args.from_file == "-":
            text = sys.stdin.read()
        else:
            with open(args.from_file, encoding="utf-8") as fh:
                text = fh.read()
    except OSError as err:
        _err("error: can't read %s: %s" % (args.from_file, err.strerror or err))
        return EXIT_USAGE
    lines = [
        x.strip()
        for x in text.splitlines()
        if x.strip() and not x.strip().startswith("#")
    ]
    if not lines:
        _err("error: %s has no lines to start sessions from" % args.from_file)
        return EXIT_USAGE
    import os

    base = client.discover(args.host, args.port)
    repo = os.path.abspath(os.path.expanduser(args.repo_path or os.getcwd()))
    why = cli._new_folder_refusal(base, repo, args)
    if why:
        _err("error: %s" % why)
        return EXIT_REFUSED
    taken = {str(i.get("title", "")) for i in _instances(base)}
    started: List[str] = []
    rc = EXIT_OK
    for line in lines:
        title = _free_title(args.title or _slug(line), taken)
        payload = {
            "title": title,
            "repo_path": repo,
            "program": args.program or "",
            "prompt": line,
        }
        if getattr(args, "account", ""):
            payload["profile_id"] = args.account
        if args.provision:
            payload["provisioned"] = True
            payload["workspace_strategy"] = args.strategy
        if getattr(args, "start_anyway", False):
            payload["start_anyway"] = True
        # --in-place / --init count for every line (before, --in-place was
        # silently dropped here and each session took the folder as found).
        payload.update(cli._new_folder_body(args))
        try:
            created = client.post(base, "/api/instances", payload) or {}
        except client.ApiError as err:
            _err("error: %s not started: %s" % (title, cli._api_error_text(err)))
            rc = EXIT_REFUSED
            if (err.payload or {}).get("memory_confirm") is True:
                break  # the rest would get the same answer
            continue
        title = str(created.get("title") or title)
        taken.add(title)
        started.append(title)
        print("started %s" % title)
    print("%d of %d sessions started" % (len(started), len(lines)))
    return rc


def _msg_names(argv: List[str]) -> Optional[Tuple[List[str], List[str]]]:
    """``(names, text_words)`` of ``msg NAME... -- TEXT`` from the raw
    arguments (argparse drops the ``--``), None when there is no ``--``."""
    try:
        start = argv.index("msg") + 1
        cut = argv.index("--", start)
    except ValueError:
        return None
    names: List[str] = []
    skip = False
    for w in argv[start:cut]:
        if skip:
            skip = False
            continue
        if w in ("--host", "--port", "--delivery", "--state"):
            skip = True
            continue
        if w.startswith("-"):
            continue
        names.append(w)
    return names, list(argv[cut + 1 :])


def cmd_msg(args: argparse.Namespace) -> int:
    """``msg`` with the ``--`` form and ``--state``; the rest is
    ``cli._cmd_msg`` (which prints "2 of 2 sessions got it")."""
    from backend import cli

    split = _msg_names(list(getattr(args, "raw_argv", None) or []))
    states = getattr(args, "states", None)
    if split is None and not states:
        if not args.title or not args.text:
            _err("error: say who and what: mindflock msg NAME... -- TEXT")
            return EXIT_USAGE
        return cli._cmd_msg(args)
    if split is None:  # --state without --: every word is the text
        names, text = [], [w for w in [args.title or ""] + list(args.text or []) if w]
    else:
        names, text = split
    text_s = " ".join(text).strip()
    if not text_s:
        _err("error: empty message")
        return EXIT_REFUSED
    try:
        base = client.discover(args.host, args.port)
        rows = _select(_instances(base), names, states)
    except UsageError as err:
        _err("error: %s" % err)
        return EXIT_USAGE
    titles = [str(r.get("title", "")) for r in rows]
    fwd = argparse.Namespace(**vars(args))
    fwd.title, fwd.text = titles[0], titles[1:] + [text_s]
    return cli._cmd_msg(fwd)
