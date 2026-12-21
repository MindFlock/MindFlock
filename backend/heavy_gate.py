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


def hook_output(ti: dict, cfg: dict) -> Optional[dict]:
    """The PreToolUse answer for Bash input ``ti``, or None (no heavy run)."""
    res = rewrite(ti.get("command"), cfg)
    if res is None:
        return None
    new, notes = res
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
    """``… hook_main()`` with the gate file's path as the one argument and
    the Bash tool input as JSON on stdin; prints the answer (or nothing)."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        ti = json.load(sys.stdin)
        cfg = read_config(args[0]) if args else None
        out = hook_output(ti, cfg) if isinstance(ti, dict) and cfg else None
    except Exception:  # noqa: BLE001 — a gate never breaks a tool call
        return 0
    if out is not None:
        sys.stdout.write(json.dumps(out) + "\n")
    return 0
