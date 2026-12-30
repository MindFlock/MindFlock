"""The heavy-job gate: an agent's test runs and builds take turns.

2026-12-21, 8 cores / 25 GB + 8 GB swap: six agents' pytest suites at
``-n 8`` / ``-n 6`` / ``-n 4`` across worktrees (9.1 GB), five code-graph
re-indexes (6 GB) and a ``tsc`` + ``npm ci`` (1.8 GB) on top of the agents
themselves took the box to load 155, 88-92 % of CPU in memory reclaim. The
commit hooks' jobs already queued in :mod:`backend.slot`; what the agents
typed did not.

This module rewrites one Bash command, for the agent's PreToolUse hook
(``_tool_hook_src._mf_heavy_gate``, which calls :func:`hook_main` with
MindFlock's own interpreter: the rewrite is too big to embed in the hook's
``python3 -c``). Every simple command in it that runs a test suite or a build
— ``pytest`` (also through ``uv run`` / ``poetry run`` / ``python -m``),
``tsc``, ``vitest``, ``npm ci``, ``npm test``, ``npm run build`` / ``test`` /
``typecheck`` — gets ``<slot shim> --pool heavy --timeout T --on-timeout fail
--`` in front of it (after its ``NAME=value`` assignments, which then reach
the run; before any ``timeout``, so the wait does not eat the run's limit —
and that ``timeout`` gets ``-k 30`` when it has no kill-after), and pytest's
``-n`` above the machine's cap (``auto`` / ``logical`` included) is lowered
to it. The heavy pool is the commit hooks' pool too, so a commit's suite and
an agent's ad-hoc run take turns.

Left alone: anything already gated (``mindflock slot``, the shim), a simple
command carrying ``MINDFLOCK_SLOT=0`` / ``MINDFLOCK_HEAVY_GATE=0``, and
whatever this lexer cannot rewrite by offsets with confidence — command
substitution, backticks, heredocs, an unbalanced quote, a ``sudo`` / ``xargs``
in front.

Only where nobody is asked (``permission_mode`` bypassPermissions, or a CLI
that sends no mode): Claude Code judges the rewritten input, so in a mode
that can ask the question would show the wrapper and offer to allow
``…/mindflock-slot *`` for good. There the command runs as written and is
counted per day and mode, with how many met a held heavy slot
(:func:`note_ungated`, shown by ``mindflock slot --status``).

What the hook answers is ``hookSpecificOutput.updatedInput`` (the whole tool
input, only ``command`` changed) with NO ``permissionDecision``, so the
person's own permission rules still judge the call, plus an
``additionalContext`` line telling the agent what happened.

Where it is on: a provider maps PreToolUse to the ``pre-gate`` phase (Claude
Code: its PreToolUse takes ``updatedInput``); the launch wrote the gate file
(:func:`backend.providers.agent_limits.write_heavy_gate`; off with
``general.agent_memory.heavy_gate = false``); the agent's environment has no
``MINDFLOCK_HEAVY_GATE=0`` / ``MINDFLOCK_SLOT=0`` and is not a pytest run.

Stdlib only, imported by a fresh interpreter on each gated Bash call.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from typing import List, Optional

# `timeout`'s kill-after: a child stalled in memory reclaim ignores SIGTERM.
KILL_AFTER = "30"

# Wrappers that may stand in front of a heavy program (each with the flags
# that take a separate value). Anything else in front (sudo, xargs, exec…)
# leaves the command alone.
_WRAPPERS = {
    "timeout": ("-s", "--signal", "-k", "--kill-after"),
    "nice": ("-n", "--adjustment"),
    "env": ("-u", "--unset", "-C", "--chdir"),
    "time": ("-f", "--format", "-o", "--output"),
    "nohup": (),
    "command": (),
    "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"),
    "ionice": ("-c", "-n", "-p"),
}

# Runner options that take a separate value: `uv run --group test pytest`.
_RUNNER_VALUE_OPTS = (
    "--group",
    "--extra",
    "--with",
    "--with-editable",
    "--with-requirements",
    "--python",
    "-p",
    "--package",
    "--project",
    "--directory",
    "--env-file",
    "--index",
    "--default-index",
    "--index-url",
    "--extra-index-url",
    "--only-group",
    "--no-group",
    "-C",
    "--prefix",
    "-w",
    "--workspace",
    "--filter",
    "-F",
    "--cwd",
)

# `npm run X` / `pnpm X` scripts that are a build or a test run.
_SCRIPTS = ("build", "test", "typecheck", "type-check", "tsc", "vitest")


def lex(text):
    """Simple commands of ``text`` as lists of ``(word, start, end)`` (the
    word unquoted, the offsets of its raw span), split at ``;`` ``&&`` ``||``
    ``|`` ``&`` ``(`` ``)`` and newlines. None for anything this lexer will
    not rewrite safely: command substitution, backticks, heredocs, an
    unbalanced quote."""
    if "`" in text or "$(" in text or "<<" in text:
        return None
    segs = []
    cur = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \t\r":
            i += 1
            continue
        if c == "\\" and i + 1 < n and text[i + 1] == "\n":
            i += 2
            continue
        if c == "#":
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        if c in ";|()\n" or (c == "&" and not (i + 1 < n and text[i + 1] == ">")):
            if cur:
                segs.append(cur)
                cur = []
            i += 1
            continue
        start = i
        buf = []
        while i < n:
            c = text[i]
            if c in " \t\r\n;|()":
                break
            if (
                c == "&"
                and not (i > start and text[i - 1] in "<>")
                and not (i + 1 < n and text[i + 1] == ">")
            ):
                break
            if c == "'":
                j = text.find("'", i + 1)
                if j < 0:
                    return None
                buf.append(text[i + 1 : j])
                i = j + 1
                continue
            if c == '"':
                j = i + 1
                part = []
                while j < n and text[j] != '"':
                    if text[j] == "\\" and j + 1 < n:
                        part.append(text[j + 1])
                        j += 2
                        continue
                    part.append(text[j])
                    j += 1
                if j >= n:
                    return None
                buf.append("".join(part))
                i = j + 1
                continue
            if c == "\\" and i + 1 < n:
                buf.append(text[i + 1])
                i += 2
                continue
            buf.append(c)
            i += 1
        cur.append(("".join(buf), start, i))
    if cur:
        segs.append(cur)
    return segs


def _skip_opts(words, i, value_opts):
    """Index of the first word at or after ``i`` that is not an option (or
    an option's separate value)."""
    while i < len(words):
        w = words[i][0]
        if w == "--":
            return i + 1
        if not w.startswith("-") or w == "-":
            return i
        i += 1
        if w in value_opts and "=" not in w:
            i += 1
    return i


def run_kind(words, p):
    """What the program at ``words[p]`` runs: ``"pytest"``, ``"heavy"`` or
    None. Sees through ``uv run`` / ``poetry run`` / ``python -m`` / ``npx``."""

    for _ in range(4):
        if p >= len(words):
            return None
        prog = os.path.basename(words[p][0])
        nxt = words[p + 1][0] if p + 1 < len(words) else ""
        if prog in ("uv", "poetry", "pdm", "hatch", "pipenv", "rye") and nxt == "run":
            p = _skip_opts(words, p + 2, _RUNNER_VALUE_OPTS)
            continue
        if prog in ("npx", "bunx") or (
            prog in ("pnpm", "yarn") and nxt in ("exec", "dlx")
        ):
            p = _skip_opts(
                words, p + (1 if prog in ("npx", "bunx") else 2), _RUNNER_VALUE_OPTS
            )
            continue
        if re.match(r"^python[0-9.]*$", prog):
            j = p + 1
            while (
                j < len(words) and words[j][0].startswith("-") and words[j][0] != "-m"
            ):
                j += 2 if words[j][0] in ("-X", "-W") else 1
            if j + 1 < len(words) and words[j][0] == "-m":
                mod = words[j + 1][0]
                if mod == "pytest":
                    return "pytest"
                if mod in ("vitest",):
                    return "heavy"
            return None
        if prog in ("pytest", "py.test"):
            return "pytest"
        if prog in ("tsc", "vitest", "vue-tsc"):
            return "heavy"
        if prog in ("npm", "pnpm", "yarn", "bun"):
            j = _skip_opts(words, p + 1, _RUNNER_VALUE_OPTS)
            sub = words[j][0] if j < len(words) else ""
            if sub in ("ci", "test", "t"):
                return "heavy"
            if sub in ("run", "run-script"):
                k = _skip_opts(words, j + 1, _RUNNER_VALUE_OPTS)
                script = words[k][0] if k < len(words) else ""
                if script in _SCRIPTS or script.split(":", 1)[0] in _SCRIPTS:
                    return "heavy"
            elif prog in ("pnpm", "yarn", "bun") and sub in _SCRIPTS:
                return "heavy"
            return None
        return None
    return None


def _workers_edits(words, p, cap):
    """``[(start, end, text)]`` lowering pytest's ``-n`` / ``--numprocesses``
    above ``cap`` (``auto`` and ``logical`` included) in ``words[p:]``."""

    def too_many(v):
        if v in ("auto", "logical"):
            return True
        return v.isdigit() and int(v) > cap

    edits = []
    i = p
    while i < len(words):
        w, s, e = words[i]
        if w in ("-n", "--numprocesses") and i + 1 < len(words):
            v, vs, ve = words[i + 1]
            if too_many(v):
                edits.append((vs, ve, str(cap)))
            i += 2
            continue
        if w.startswith("--numprocesses="):
            if too_many(w.split("=", 1)[1]):
                edits.append((s, e, "--numprocesses=%d" % cap))
        else:
            m = re.match(r"^-n=?(\d+|auto|logical)$", w)
            if m and too_many(m.group(1)):
                edits.append((s, e, "-n%d" % cap))
        i += 1
    return edits


def rewrite(cmd, cfg):
    """``(new command, [what changed])`` for a command with a recognised heavy
    run in it, or None. Each such simple command gets the slot in front of
    it — after its ``NAME=value`` assignments (they reach the slot's child)
    and before any ``timeout`` (the wait must not eat the run's time limit),
    which gets a ``-k`` when it has none — and pytest's ``-n`` capped."""
    if not isinstance(cmd, str) or not cmd.strip():
        return None
    if "mindflock-slot" in cmd or "mindflock slot" in cmd or "backend.slot" in cmd:
        return None
    segs = lex(cmd)
    if not segs:
        return None
    assign = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
    prefix = "%s --pool heavy --timeout %d --on-timeout fail -- " % (
        shlex.quote(cfg["slot"]),
        int(cfg["timeout"]),
    )
    edits = []
    notes = []
    for words in segs:
        i = 0
        off = False
        while i < len(words) and assign.match(words[i][0]):
            if words[i][0] in ("MINDFLOCK_SLOT=0", "MINDFLOCK_HEAVY_GATE=0"):
                off = True
            i += 1
        if off or i >= len(words):
            continue
        at = i
        p = i
        timeout_at = None
        kill_after = False
        for _ in range(6):
            if p >= len(words):
                break
            name = words[p][0].rsplit("/", 1)[-1]
            vals = _WRAPPERS.get(name)
            if vals is None:
                break
            if name == "timeout":
                timeout_at = p
            p += 1
            while p < len(words):
                w = words[p][0]
                if w == "--":
                    p += 1
                    break
                if name == "env" and assign.match(w):
                    p += 1
                    continue
                if w.startswith("-") and len(w) > 1:
                    if name == "timeout" and (
                        w in ("-k", "--kill-after")
                        or w.startswith("--kill-after=")
                        or w.startswith("-k")
                        or w in ("-sKILL", "-s9", "--signal=KILL", "--signal=9")
                    ):
                        kill_after = True
                    if (
                        name == "timeout"
                        and w in ("-s", "--signal")
                        and p + 1 < len(words)
                    ):
                        if words[p + 1][0] in ("KILL", "SIGKILL", "9"):
                            kill_after = True
                    p += 1
                    if w in vals and p < len(words):
                        p += 1
                    continue
                break
            if (
                name == "timeout"
                and p < len(words)
                and re.match(r"^\d+(\.\d+)?[smhd]?$", words[p][0])
            ):
                p += 1
        what = run_kind(words, p)
        if what is None:
            continue
        edits.append((words[at][1], words[at][1], prefix))
        if timeout_at is not None and not kill_after:
            e = words[timeout_at][2]
            edits.append((e, e, " -k " + KILL_AFTER))
        if what == "pytest":
            lowered = _workers_edits(words, p + 1, cfg["workers"])
            if lowered:
                edits.extend(lowered)
                notes.append("capped pytest -n at %d" % cfg["workers"])
        run = " ".join(w[0] for w in words[p:])
        notes.insert(0, "`%s`" % (run if len(run) <= 60 else run[:59] + "…"))
    if not edits:
        return None
    out = cmd
    for s, e, text in sorted(edits, key=lambda x: (x[0], x[1]), reverse=True):
        out = out[:s] + text + out[e:]
    return out, notes


def read_config(path: str) -> Optional[dict]:
    """The gate file's ``{"slot", "workers", "timeout"}``, or None (absent,
    unreadable, or naming a shim that is not there)."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    slot = doc.get("slot")
    if not isinstance(slot, str) or not os.access(slot, os.X_OK):
        return None
    try:
        workers = max(1, int(doc.get("workers") or 2))
        wait = max(0, int(doc.get("timeout") or 0))
    except (TypeError, ValueError):
        return None
    return {"slot": slot, "workers": workers, "timeout": wait}


#: The one permission mode that asks nobody. Claude Code judges a REWRITTEN
#: input, so in a mode that can ask, the question showed the wrapper and its
#: "don't ask again" offered ``…/mindflock-slot *``, one rule allowing every
#: wrapped command (walk F32). There the command runs as written and is
#: counted. The payload's ``permission_mode`` (checked on 2.1.358): manual
#: reads "default", the others their own names; an older CLI sends none and
#: keeps the rewrite.
ASK_FREE_MODES = ("bypassPermissions",)

#: ``<run dir>/heavy_ungated.json``: per day and per mode, how many heavy
#: commands ran ungated because their mode can ask (``n``) and for how many a
#: heavy slot was held at that moment (``busy``). Numbers only, never a
#: command's text; the newest :data:`UNGATED_DAYS` days are kept.
UNGATED_FILE = "heavy_ungated.json"
UNGATED_DAYS = 60


def heavy_busy(run_dir: str) -> bool:
    """Whether a live process holds a heavy-pool slot (``<run dir>/slots/
    heavy/slot-N.json``, :mod:`backend.slot`'s files): a gated run or a
    commit hook's job running right now. Ungated runs hold no slot."""
    directory = os.path.join(run_dir, "slots", "heavy")
    try:
        names = os.listdir(directory)
    except OSError:
        return False
    for name in names:
        if not re.match(r"^slot-\d+\.json$", name):
            continue
        try:
            with open(os.path.join(directory, name), encoding="utf-8") as fh:
                pid = int(json.load(fh).get("pid") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if pid <= 0:
            continue
        try:
            os.kill(pid, 0)
        except PermissionError:
            return True
        except OSError:
            continue
        return True
    return False


def note_ungated(
    run_dir: str, mode: str, busy: bool, now: Optional[float] = None
) -> None:
    """Count one heavy command left ungated (under a lock: several agents'
    hooks may count at once). Never raises."""
    import time

    path = os.path.join(run_dir, UNGATED_FILE)
    now = time.time() if now is None else now
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    mode = re.sub(r"[^A-Za-z0-9_-]", "", str(mode))[:40] or "?"
    try:
        lock = open(path + ".lock", "a")
    except OSError:
        return
    try:
        try:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            doc = {}
        days = doc.get("days") if isinstance(doc, dict) else None
        days = days if isinstance(days, dict) else {}
        row = days.setdefault(day, {}).setdefault(mode, {"n": 0, "busy": 0})
        row["n"] = int(row.get("n") or 0) + 1
        row["busy"] = int(row.get("busy") or 0) + (1 if busy else 0)
        keep = sorted(days)[-UNGATED_DAYS:]
        doc = {"v": 1, "last": now, "days": {d: days[d] for d in keep}}
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        os.replace(tmp, path)
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    finally:
        lock.close()


def ungated_summary(run_dir: str) -> dict:
    """``{"count", "busy", "last", "days": [{"day", "mode", "n", "busy"}]}``
    (days newest first, modes by count) of what :func:`note_ungated`
    counted."""
    out: dict = {"count": 0, "busy": 0, "last": None, "days": []}
    try:
        with open(os.path.join(run_dir, UNGATED_FILE), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return out
    days = doc.get("days") if isinstance(doc, dict) else None
    if not isinstance(days, dict):
        return out
    if isinstance(doc.get("last"), (int, float)):
        out["last"] = float(doc["last"])
    for day in sorted(days, reverse=True):
        modes = days[day] if isinstance(days[day], dict) else {}
        rows = []
        for mode, row in modes.items():
            try:
                n, busy = int(row.get("n") or 0), int(row.get("busy") or 0)
            except (TypeError, ValueError, AttributeError):
                continue
            rows.append({"day": day, "mode": mode, "n": n, "busy": busy})
            out["count"] += n
            out["busy"] += busy
        out["days"] += sorted(rows, key=lambda r: (-r["n"], r["mode"]))
    return out


#: A saved Claude Code allow rule for the wrapper itself:
#: ``Bash(<…>/mindflock-slot *)`` or ``Bash(<…>/mindflock-slot:*)``.
_SLOT_RULE = re.compile(r"^Bash\(\s*\S*mindflock-slot(?:[\s:].*)?\)$")

#: What such a rule allows, in the words Needs you shows.
SLOT_RULE_ALLOWS = (
    "Lets an agent run any command without asking, as long as it starts with "
    "MindFlock's mindflock-slot wrapper. It was saved by \"Yes, and don't ask "
    'again" when the permission question showed the wrapper; MindFlock no '
    "longer puts the wrapper in that question, and never edits this file. "
    "Remove the rule there if you didn't mean to allow that."
)

#: ``<run dir>/heavy_rules_shown.json``: the rules Needs you has shown.
SLOT_RULES_SHOWN_FILE = "heavy_rules_shown.json"


def saved_slot_rules(folders: List[str], home: Optional[str] = None) -> List[dict]:
    """Allow rules for the wrapper saved in the person's Claude settings
    (``~/.claude/settings.json``, ``settings.local.json``) or a project's
    (``<folder>/.claude/…``): ``[{file, rule, scope, allows}]`` — ``scope``
    "everywhere" or the project folder's name. Read only."""
    home = home or os.path.expanduser("~")
    names = ("settings.json", "settings" + ".local.json")
    places = [(os.path.join(home, ".claude", n), "everywhere") for n in names]
    seen = set()
    for folder in folders:
        real = os.path.realpath(folder)
        if real in seen or real == os.path.realpath(home):
            continue
        seen.add(real)
        base = os.path.basename(real.rstrip(os.sep)) or real
        places += [(os.path.join(folder, ".claude", n), base) for n in names]
    out: List[dict] = []
    for path, scope in places:
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        perms = doc.get("permissions") if isinstance(doc, dict) else None
        allow = perms.get("allow") if isinstance(perms, dict) else None
        for rule in allow if isinstance(allow, list) else ():
            if isinstance(rule, str) and _SLOT_RULE.match(rule.strip()):
                out.append(
                    {
                        "file": path,
                        "rule": rule,
                        "scope": scope,
                        "allows": SLOT_RULE_ALLOWS,
                    }
                )
    return out


def new_slot_rules(run_dir: str, rules: List[dict]) -> List[dict]:
    """The ``rules`` not shown before, marked shown (each is shown once)."""
    path = os.path.join(run_dir, SLOT_RULES_SHOWN_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            shown = set(json.load(fh))
    except (OSError, ValueError, TypeError):
        shown = set()
    fresh = [r for r in rules if "%s\n%s" % (r["file"], r["rule"]) not in shown]
    if fresh:
        shown |= {"%s\n%s" % (r["file"], r["rule"]) for r in fresh}
        try:
            tmp = "%s.%d.tmp" % (path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(sorted(shown), fh)
            os.replace(tmp, path)
        except OSError:
            pass
    return fresh


def hook_output(
    ti: dict, cfg: dict, mode: str = "", run_dir: str = ""
) -> Optional[dict]:
    """The PreToolUse answer for Bash input ``ti``, or None (no heavy run, or
    a ``mode`` that can ask: then counted in ``run_dir``)."""
    res = rewrite(ti.get("command"), cfg)
    if res is None:
        return None
    new, notes = res
    if mode and mode not in ASK_FREE_MODES:
        if run_dir:
            note_ungated(run_dir, mode, heavy_busy(run_dir))
        return None
    out = dict(ti)
    out["command"] = new
    runs = [n for n in notes if n.startswith("`")]
    caps = [n for n in notes if not n.startswith("`")]
    why = (
        "MindFlock ran %s through `mindflock slot --pool heavy`: heavy jobs take "
        "turns machine-wide, so it may wait for a free slot and for memory, and "
        "it exits 75 without running if none frees in %d min"
        % (", ".join(runs), cfg["timeout"] // 60)
    )
    if caps:
        why += "; it also %s, this machine's cap for agents" % caps[0]
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "updatedInput": out,
            "additionalContext": why + ".",
        }
    }


def hook_main(argv: Optional[List[str]] = None) -> int:
    """``… hook_main()`` with the gate file's path and the call's permission
    mode ("" when the CLI sent none) as arguments and the Bash tool input as
    JSON on stdin; prints the answer (or nothing)."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        ti = json.load(sys.stdin)
        cfg = read_config(args[0]) if args else None
        mode = args[1] if len(args) > 1 else ""
        run_dir = os.path.dirname(os.path.abspath(args[0])) if args else ""
        out = (
            hook_output(ti, cfg, mode, run_dir)
            if isinstance(ti, dict) and cfg
            else None
        )
    except Exception:  # noqa: BLE001 — a gate never breaks a tool call
        return 0
    if out is not None:
        sys.stdout.write(json.dumps(out) + "\n")
    return 0
