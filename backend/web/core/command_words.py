"""What a shell command does, in plain words, worst part first.

A permission card used to say "It wants to run a command" and leave the
reading to the person. :func:`describe` reads the command itself — each simple
command of a chain, through ``env``/``timeout``/``sudo`` and ``sh -c`` — and
says what each part does ("delete test/cart.test.js, then run npm test";
"force-push over main"). The worst part comes first; when that reorders the
chain the parts are joined with "and", never "then". A program it does not
know is said to be unknown and shown, never guessed harmless.

:func:`real_command` takes MindFlock's own heavy-job wrapper off a command
(``…/mindflock-slot --pool heavy … -- npm test`` → ``npm test``): the gate adds
it to the agent's command, so a prompt shows it, but it is not what the agent
asked to run. Every place that shows or reads a command uses the real one.

Stdlib only; never raises (an unreadable command is said to be unreadable).
"""

from __future__ import annotations

import os
import re
import shlex
from typing import Dict, List, Optional, Tuple

__all__ = ["describe", "is_tool", "real_command"]

#: An agent tool's ask, not a shell command: "worker · mindflock — Spawn
#: worker session", "mcp__mindflock__whoami", "mindflock - spawn_session(…)".
_TOOL_RE = re.compile(r" · .* — |^mcp__\w+$|^[\w.-]+ - \w+\(")


def is_tool(command) -> bool:
    """Whether a prompt's "command" is an agent tool's ask (no shell)."""
    return bool(_TOOL_RE.search(str(command or "").strip()))


_HEREDOC_RE = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*\\?(['\"]?)([A-Za-z0-9_.\-]+)\2")


def _strip_heredocs(cmd: str) -> str:
    """``cmd`` less every heredoc body (data, not commands); a marker inside
    quotes or left open leaves it whole."""
    if "<<" not in cmd or "\n" not in cmd:
        return cmd
    out: List[str] = []
    pending: List[Tuple[str, bool]] = []
    for line in cmd.split("\n"):
        if pending:
            word, dash = pending[0]
            if (line.lstrip("\t") if dash else line).strip() == word:
                pending.pop(0)
            continue
        out.append(line)
        if line.count("'") % 2 == 0 and line.count('"') % 2 == 0:
            for m in _HEREDOC_RE.finditer(line):
                pending.append((m.group(3), m.group(1) == "-"))
    return cmd if pending else "\n".join(out)


#: MindFlock's slot in front of a command: the shim (any path, quoted or not)
#: or ``mindflock slot``, its own flags, then ``--``.
_SLOT_RE = re.compile(
    r"(?:'[^']*mindflock-slot'|\"[^\"]*mindflock-slot\"|[^\s'\";&|()]*mindflock-slot"
    r"|\bmindflock\s+slot)\s+(?:(?!--\s)\S+\s+)*?--\s+"
)


def real_command(command) -> str:
    """``command`` without MindFlock's slot wrapper (every one in a chain)."""
    cmd = str(command or "")
    if "slot" not in cmd:
        return cmd
    return _SLOT_RE.sub("", cmd).strip()


#: How bad a part is, for the order: the worst is said first.
WORST, OUTWARD, LASTING, UNKNOWN, CHANGES, SMALL, READS = 6, 5, 4, 3, 2, 1, 0

_WRAPPERS = {
    "env": ("-u", "--unset", "-C", "--chdir"),
    "command": (),
    "builtin": (),
    "exec": ("-a",),
    "nohup": (),
    "time": ("-f", "--format", "-o", "--output"),
    "nice": ("-n", "--adjustment"),
    "timeout": ("-s", "--signal", "-k", "--kill-after"),
    "stdbuf": ("-i", "-o", "-e"),
    "sudo": ("-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U", "--user"),
    "doas": ("-u", "-C"),
    "chronic": (),
    "unbuffer": (),
}
_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_READS = {
    "ls": "list",
    "cat": "read",
    "head": "read",
    "tail": "read",
    "less": "read",
    "wc": "count lines in",
    "grep": "search",
    "rg": "search",
    "find": "look for files in",
    "tree": "list",
    "stat": "look at",
    "file": "look at",
    "du": "measure",
    "diff": "compare",
}
_QUIET = {
    "echo",
    "printf",
    "pwd",
    "true",
    "false",
    "which",
    "whoami",
    "date",
    "sleep",
    "cd",
    ":",
}
_TESTS = {"pytest", "py.test", "vitest", "jest", "mocha", "tox", "nox"}
_PKG_ADD = {
    ("uv", "add"),
    ("poetry", "add"),
    ("cargo", "add"),
    ("yarn", "add"),
    ("pnpm", "add"),
    ("bun", "add"),
    ("npm", "install"),
    ("npm", "i"),
    ("npm", "add"),
    ("pip", "install"),
    ("pip3", "install"),
    ("go", "get"),
    ("brew", "install"),
    ("gem", "install"),
}
_DEPLOY_RE = re.compile(r"\bdeploy\b|\brelease\b|\bpublish\b", re.I)

Part = Tuple[int, str]  # (how bad, the words after "It wants to")


def _listing(items: List[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _short(path: str, folder: str) -> str:
    p = path
    if folder and p.startswith(folder.rstrip("/") + "/"):
        p = p[len(folder.rstrip("/")) + 1 :]
    home = os.path.expanduser("~")
    if home and home != "/" and p.startswith(home + "/"):
        p = "~" + p[len(home) :]
    return p


def _host(url: str) -> str:
    m = re.match(r"^[a-z]+://([^/:]+)", url)
    return m.group(1) if m else url


def _lex(cmd: str) -> Optional[List[List[str]]]:
    """Simple commands, each its words, with the separators kept as their own
    entries (``|`` matters: ``curl … | sh``). None when it can't be read."""
    try:
        text = _strip_heredocs(cmd).replace("\\\n", " ")
        lx = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
        lx.whitespace = " \t\r"
        lx.whitespace_split = True
        lx.commenters = ""
        toks = list(lx)
    except ValueError:
        return None
    out: List[List[str]] = []
    cur: List[str] = []
    for t in toks:
        if t and all(c in ";&|()\n" for c in t):
            if cur:
                out.append(cur)
                cur = []
            out.append([t])
        else:
            cur.append(t)
    if cur:
        out.append(cur)
    return out


def _unwrap(words: List[str]) -> Tuple[List[str], bool]:
    """``words`` with assignments and wrappers off, and whether ``sudo`` ran
    it (as root)."""
    a = list(words)
    i = 0
    root = False
    for _ in range(8):
        while i < len(a) and (_ASSIGN_RE.match(a[i]) or a[i] in ("!", "{", "}")):
            i += 1
        if i >= len(a):
            break
        prog = os.path.basename(a[i])
        vals = _WRAPPERS.get(prog)
        if vals is None:
            break
        root = root or prog in ("sudo", "doas")
        i += 1
        while i < len(a):
            t = a[i]
            if t == "--":
                i += 1
                break
            if prog == "env" and _ASSIGN_RE.match(t):
                i += 1
                continue
            if t.startswith("-") and len(t) > 1:
                i += 1
                if t in vals and i < len(a):
                    i += 1
                continue
            break
        if prog == "timeout" and i < len(a) and re.match(r"^\d+(\.\d+)?[smhd]?$", a[i]):
            i += 1
    return a[i:], root


def _redirects(words: List[str], folder: str) -> Tuple[List[str], List[Part]]:
    """The words less their redirects, and what the redirects write."""
    kept: List[str] = []
    parts: List[Part] = []
    i = 0
    while i < len(words):
        w = words[i]
        if w in (">", ">>", ">|", "&>", "&>>", "<", "<<", "<<<", ">&", "<&"):
            if kept and kept[-1].isdigit():
                kept.pop()
            nxt = words[i + 1] if i + 1 < len(words) else ""
            i += 2
            if (
                w.startswith("<")
                or w.endswith("&")
                or not nxt
                or nxt.isdigit()
                or nxt == "-"
            ):
                continue
            if nxt.startswith("/dev/"):
                continue
            verb = "add to" if w.startswith(">>") or w == "&>>" else "overwrite"
            parts.append((CHANGES, "%s %s" % (verb, _short(nxt, folder))))
            continue
        kept.append(w)
        i += 1
    return kept, parts


def _git(args: List[str], folder: str) -> Part:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in ("-C", "-c") else 1
    sub = args[i] if i < len(args) else ""
    rest = args[i + 1 :]
    flags = [a for a in rest if a.startswith("-")]
    plain = [a for a in rest if not a.startswith("-")]
    if sub == "push":
        force = any(
            f in ("-f", "--force")
            or f.startswith("--force-with-lease")
            or f.startswith("--force-if-includes")
            for f in flags
        ) or any(p.startswith("+") for p in plain[1:])
        if any(f in ("-d", "--delete") for f in flags):
            return (
                WORST,
                "delete the branch %s on %s"
                % (_listing(plain[1:]) or "it", plain[0] if plain else "the remote"),
            )
        refs = [p.lstrip("+").split(":")[-1] for p in plain[1:]]
        branch = _listing([r for r in refs if r]) or ""
        if force:
            return (WORST, "force-push over %s" % (branch or "the current branch"))
        if branch:
            return (OUTWARD, "push %s to %s" % (branch, plain[0]))
        return (OUTWARD, "push the current branch")
    if sub == "reset" and "--hard" in flags:
        target = plain[0] if plain else ""
        return (
            LASTING,
            "throw away uncommitted changes"
            + (
                " and move the branch to %s" % target
                if target and target != "HEAD"
                else ""
            ),
        )
    if (
        sub == "clean"
        and any("f" in f for f in flags if not f.startswith("--"))
        and not any("n" in f for f in flags if not f.startswith("--"))
    ):
        return (LASTING, "delete every untracked file")
    if sub in ("checkout", "restore") and ("--" in rest or sub == "restore"):
        files = [_short(p, folder) for p in plain if p != "--"]
        return (
            LASTING,
            "put back %s as last committed, losing their changes"
            % (_listing(files) or "files"),
        )
    if sub == "branch" and any(f in ("-D", "--delete", "-d") for f in flags):
        return (LASTING, "delete the branch %s" % (_listing(plain) or "named"))
    if sub == "stash" and plain[:1] in (["drop"], ["clear"]):
        return (LASTING, "throw away set-aside changes")
    if sub == "rebase":
        return (
            CHANGES,
            "rewrite this branch's commits onto %s"
            % (plain[0] if plain else "its base"),
        )
    if sub == "commit":
        return (SMALL, "commit the staged changes")
    if sub == "merge":
        return (CHANGES, "merge %s into this branch" % (_listing(plain) or "a branch"))
    if sub in ("pull", "fetch"):
        return (SMALL, "%s from %s" % (sub, plain[0] if plain else "the remote"))
    if sub in ("add", "mv", "rm"):
        verb = {"add": "stage", "mv": "move", "rm": "remove from git"}[sub]
        return (
            SMALL if sub == "add" else CHANGES,
            "%s %s" % (verb, _listing([_short(p, folder) for p in plain]) or "files"),
        )
    if sub in (
        "status",
        "log",
        "diff",
        "show",
        "blame",
        "branch",
        "remote",
        "rev-parse",
        "ls-files",
        "describe",
        "tag",
    ):
        return (READS, "look at git %s" % sub)
    if sub == "stash":
        return (SMALL, "set changes aside")
    if sub in ("switch", "checkout"):
        return (SMALL, "switch to %s" % (plain[0] if plain else "another branch"))
    return (UNKNOWN, "run git %s" % (sub or ""))


def _one(words: List[str], folder: str) -> Optional[Part]:
    """What one simple command does, or None for nothing worth saying (cd)."""
    words, root = _unwrap(words)
    if not words:
        return None
    prog = os.path.basename(words[0])
    args = words[1:]
    plain = [a for a in args if not a.startswith("-")]
    flags = [a for a in args if a.startswith("-") and a != "-"]
    part = _known(prog, args, plain, flags, folder)
    if part is None:
        return None
    if root:
        part = (max(part[0], LASTING), part[1] + " as root")
    return part


def _known(
    prog: str, args: List[str], plain: List[str], flags: List[str], folder: str
) -> Optional[Part]:
    shown = lambda ps: _listing(
        [_short(p, folder).rstrip("/") or p for p in ps]
    )  # noqa: E731
    if prog == "cd":
        return None
    if prog in ("bash", "sh", "zsh", "dash"):
        for j, a in enumerate(args):
            if (
                a.startswith("-")
                and not a.startswith("--")
                and "c" in a[1:]
                and j + 1 < len(args)
            ):
                return _chain_part(args[j + 1], folder)
        if plain:
            return (UNKNOWN, "run the script %s" % _short(plain[0], folder))
        return (UNKNOWN, "start a shell")
    if prog in ("rm", "unlink", "rmdir", "shred"):
        rec = (
            any(("r" in f or "R" in f) for f in flags if not f.startswith("--"))
            or "--recursive" in flags
            or prog == "rmdir"
        )
        if any(ch in p for p in plain for ch in "*?["):
            return (LASTING, "delete everything matching %s" % shown(plain))
        if rec:
            return (
                LASTING,
                "delete the folder%s %s"
                % ("s" if len(plain) > 1 else "", shown(plain)),
            )
        return (LASTING, "delete %s" % (shown(plain) or "files"))
    if prog == "git":
        return _git(args, folder)
    if prog == "gh":
        sub = " ".join(plain[:2])
        if sub == "pr merge":
            return (
                WORST,
                "merge pull request %s"
                % (plain[2] if len(plain) > 2 else "this branch's"),
            )
        if sub == "pr create":
            return (OUTWARD, "open a pull request")
        if sub in ("release create", "repo delete"):
            return (
                WORST,
                "%s on GitHub"
                % (
                    "publish a release"
                    if sub == "release create"
                    else "delete a repository"
                ),
            )
        if plain[:1] in (["api"],) and any(f in ("-X", "--method") for f in flags):
            return (OUTWARD, "change something on GitHub")
        return (SMALL, "look at GitHub (gh %s)" % sub)
    head = (prog, plain[0] if plain else "")
    if head in _PKG_ADD and len(plain) > 1:
        return (CHANGES, "install %s" % _listing(plain[1:]))
    if prog in ("npm", "pnpm", "yarn", "bun"):
        sub = plain[0] if plain else ""
        if sub == "publish":
            return (WORST, "publish the package")
        if sub in ("test", "t"):
            return (READS, "run %s test" % prog)
        if sub in ("install", "i", "ci") or (prog == "yarn" and not sub):
            return (SMALL, "install the project's packages")
        if sub == "run" and len(plain) > 1:
            if _DEPLOY_RE.search(plain[1]):
                return (WORST, "run the %s script, which deploys" % plain[1])
            return (SMALL, "run the project's %s script" % plain[1])
        if sub == "exec" or prog == "npx":
            return (UNKNOWN, "run %s" % " ".join(plain[1:2]))
        return (UNKNOWN, "run %s %s" % (prog, sub))
    if prog == "npx":
        if plain and os.path.basename(plain[0]) in _TESTS | {
            "tsc",
            "eslint",
            "prettier",
        }:
            return (READS, "run %s" % plain[0])
        return (UNKNOWN, "run %s" % " ".join(plain[:1]))
    if prog == "uv":
        sub = plain[0] if plain else ""
        if sub == "run" and len(plain) > 1:
            return _known(
                os.path.basename(plain[1]),
                args[args.index(plain[1]) + 1 :],
                plain[2:],
                [],
                folder,
            )
        if sub in ("sync", "lock"):
            return (SMALL, "install the project's packages")
        if sub == "remove":
            return (CHANGES, "remove the package %s" % _listing(plain[1:]))
        return (UNKNOWN, "run uv %s" % sub)
    if prog in _TESTS or (
        prog in ("python", "python3") and args[:2] == ["-m", "pytest"]
    ):
        return (READS, "run the tests")
    if prog in ("python", "python3", "node", "ruby", "perl", "deno", "bun"):
        if prog in ("perl",) and any(
            f.startswith("-i") or f.startswith("-pi") for f in flags
        ):
            return (CHANGES, "edit %s in place" % shown(plain[1:]))
        if "-c" in flags or "-e" in flags:
            return (UNKNOWN, "run a %s one-liner" % prog)
        if plain:
            return (UNKNOWN, "run the script %s" % _short(plain[0], folder))
        return (UNKNOWN, "start %s" % prog)
    if prog in ("curl", "wget"):
        urls = [p for p in plain if re.match(r"^[a-z]+://", p)]
        host = _host(urls[0]) if urls else "the internet"
        send = any(
            f
            in (
                "-d",
                "--data",
                "-F",
                "--form",
                "-T",
                "--upload-file",
                "--data-binary",
                "--data-raw",
            )
            for f in flags
        )
        method = next(
            (
                args[k + 1]
                for k, a in enumerate(args)
                if a in ("-X", "--request") and k + 1 < len(args)
            ),
            "",
        )
        if send or method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
            return (OUTWARD, "send data to %s" % host)
        out = next(
            (
                args[k + 1]
                for k, a in enumerate(args)
                if a in ("-o", "-O", "--output") and k + 1 < len(args)
            ),
            "",
        )
        if out and not out.startswith("-"):
            return (CHANGES, "download from %s into %s" % (host, _short(out, folder)))
        return (SMALL, "download from %s" % host)
    if prog in ("mv",):
        if len(plain) >= 2:
            return (
                CHANGES,
                "move %s to %s" % (shown(plain[:-1]), _short(plain[-1], folder)),
            )
    if prog in ("cp", "rsync", "install", "ln"):
        if len(plain) >= 2:
            del_ = prog == "rsync" and any(f.startswith("--delete") for f in flags)
            words = "copy %s to %s" % (shown(plain[:-1]), _short(plain[-1], folder))
            if del_:
                return (LASTING, words + ", deleting what is not in the source")
            return (CHANGES, words)
    if prog == "sed" and any(
        f.startswith("-i") or ("i" in f[1:] and not f.startswith("--")) for f in flags
    ):
        return (CHANGES, "edit %s in place" % shown(plain[1:]))
    if prog in ("mkdir", "touch"):
        return (
            SMALL,
            "%s %s"
            % ("make the folder" if prog == "mkdir" else "create", shown(plain)),
        )
    if prog in ("chmod", "chown"):
        return (CHANGES, "change who may use %s" % shown(plain[1:]))
    if prog in ("kill", "pkill", "killall"):
        return (
            LASTING,
            (
                ("stop running programs (%s)" % " ".join(plain))
                if plain
                else "stop a running program"
            ),
        )
    if prog in ("docker", "podman") and plain[:1] in (
        ["rm"],
        ["rmi"],
        ["system"],
        ["volume"],
    ):
        return (LASTING, "delete %s containers or images" % prog)
    if prog in ("kubectl", "terraform", "helm", "pulumi"):
        sub = plain[0] if plain else ""
        if sub in (
            "plan",
            "get",
            "describe",
            "show",
            "list",
            "logs",
            "status",
            "template",
        ):
            return (READS, "look at %s %s" % (prog, sub))
        return (WORST, "change infrastructure (%s %s)" % (prog, sub))
    if prog == "make":
        target = plain[0] if plain else ""
        if _DEPLOY_RE.search(target):
            return (WORST, "run make %s, which deploys" % target)
        return (UNKNOWN, "run make %s" % target if target else "run make")
    if _DEPLOY_RE.search(prog):
        return (WORST, "run %s" % prog)
    if prog in ("grep", "rg", "egrep", "fgrep"):
        where = shown(plain[1:])
        return (
            READS,
            "search %sfor “%s”"
            % (where + " " if where else "", plain[0] if plain else ""),
        )
    if prog == "find":
        start = plain[0] if plain and not plain[0].startswith(("-", "*")) else "."
        if "-delete" in flags or (
            "-exec" in flags and any(a in ("rm", "/bin/rm") for a in args)
        ):
            return (
                LASTING,
                "delete the files it finds under %s" % _short(start, folder),
            )
        return (READS, "look for files under %s" % _short(start, folder))
    if prog in _READS:
        if not plain and prog in ("cat", "head", "tail", "less", "wc"):
            return (READS, "")  # reads what it is handed: nothing to say
        return (READS, ("%s %s" % (_READS[prog], shown(plain) or "files")).strip())
    if prog in _QUIET:
        return (READS, "")
    if prog in ("tsc", "eslint", "ruff", "black", "mypy", "prettier", "cargo", "go"):
        sub = plain[0] if plain else ""
        if prog in ("cargo", "go") and sub == "test":
            return (READS, "run the tests")
        if prog in ("cargo", "go") and sub in ("build", "check", "vet"):
            return (SMALL, "build the project")
        if prog == "black" or (
            prog in ("ruff", "eslint", "prettier")
            and any(f in ("--fix", "--write", "format") for f in flags + plain)
        ):
            return (CHANGES, "reformat files with %s" % prog)
        if prog in ("tsc", "eslint", "ruff", "mypy"):
            return (READS, "check the code with %s" % prog)
        return (UNKNOWN, "run %s %s" % (prog, sub))
    return None  # unknown: said by the caller with the command shown


def _chain_part(cmd: str, folder: str) -> Part:
    d = _describe(cmd, folder)
    return (d["bad"], d["do"])


def _describe(cmd: str, folder: str) -> Dict:
    segs = _lex(cmd)
    if segs is None:
        return {
            "do": "run %s, which MindFlock can't read" % cmd.strip(),
            "known": False,
            "bad": UNKNOWN,
        }
    parts: List[Tuple[int, str, bool]] = []  # (bad, words, known)
    i = 0
    while i < len(segs):
        words = segs[i]
        if len(words) == 1 and all(c in ";&|()\n" for c in words[0]):
            i += 1
            continue
        words, writes = _redirects(words, folder)
        piped_to = segs[i + 2] if i + 2 < len(segs) and segs[i + 1] == ["|"] else None
        part = _one(words, folder) if words else None
        prog = (
            os.path.basename(_unwrap(words)[0][0])
            if words and _unwrap(words)[0]
            else ""
        )
        if (
            prog in ("curl", "wget")
            and piped_to
            and os.path.basename(
                _unwrap(piped_to)[0][0] if _unwrap(piped_to)[0] else ""
            )
            in ("sh", "bash", "zsh", "python", "python3")
        ):
            urls = [w for w in words if re.match(r"^[a-z]+://", w)]
            parts.append(
                (
                    WORST,
                    "download from %s and run it"
                    % (_host(urls[0]) if urls else "the internet"),
                    True,
                )
            )
            i += 3
            continue
        if part is None and words and prog != "cd":
            text = " ".join(
                shlex.quote(w) if re.search(r"\s", w) else w for w in _unwrap(words)[0]
            )
            parts.append((UNKNOWN, text, False))
        elif part is not None and part[1]:
            parts.append((part[0], part[1], True))
        for w in writes:
            parts.append((w[0], w[1], True))
        i += 1
    seen = set()
    uniq = []
    for p in parts:
        if p[1] not in seen:
            seen.add(p[1])
            uniq.append(p)
    if not uniq:
        return {"do": "", "known": True, "bad": READS}
    if len(uniq) == 1 and not uniq[0][2]:
        return {
            "do": "run %s, which MindFlock can't read" % uniq[0][1],
            "known": False,
            "bad": UNKNOWN,
        }
    said = [
        p[1] if p[2] else "run %s (MindFlock can't tell what it does)" % p[1]
        for p in uniq
    ]
    order = sorted(range(len(uniq)), key=lambda k: -uniq[k][0])
    reordered = order != list(range(len(uniq)))
    said = [said[k] for k in order]
    more = len(said) - 4
    if more > 0:
        said = said[:4] + ["%d more step%s" % (more, "" if more == 1 else "s")]
    if len(said) == 1:
        text = said[0]
    elif reordered:
        text = (
            ", ".join(said[:-1]) + ", and " + said[-1]
            if len(said) > 2
            else said[0] + ", and " + said[1]
        )
    else:
        text = ", then ".join(said)
    return {"do": text, "known": all(p[2] for p in uniq), "bad": uniq[order[0]][0]}


def describe(command, folder: str = "") -> Dict:
    """``{"do", "known", "bad"}`` for ``command``: ``do`` is what it does,
    read after "It wants to" ("delete test/cart.test.js, then run npm test");
    ``known`` False when some part is a program MindFlock can't read (said so,
    and shown); ``bad`` how bad its worst part is (the order's key). The slot
    wrapper is taken off first; ``folder`` shortens paths inside it."""
    try:
        cmd = real_command(command).strip()
        if not cmd or is_tool(cmd):
            return {"do": "", "known": True, "bad": READS}
        return _describe(cmd, folder)
    except Exception:  # noqa: BLE001 — a card keeps its other words
        return {"do": "", "known": False, "bad": UNKNOWN}
