"""The danger list: the permissions MindFlock never answers by itself.

An agent's permission prompt is a Needs you card only when what it asks is
on this list, or when MindFlock cannot tell (core.card_rules, w200). Every
other permission is answered Yes at once and written down
(core.auto_answer). The list is data, one place, editable
(``GET``/``PUT /api/danger-list``; Settings › New work shows it):

* ``history`` — force-pushing or rewriting pushed history;
* ``outside`` — deleting a branch, or changing or deleting any file or
  folder outside the session's own folder (the system's temporary folders
  excepted);
* ``publish`` — publishing or deploying (a release, a package publish, a
  production deploy);
* ``secrets`` — reading or changing secrets and credentials;
* ``system`` — anything with sudo, or that installs system software;
* ``spend`` — spending money (a paid API, cloud resources).

Each group is ``{id, label, on, commands, paths}``. ``commands`` are word
patterns: the first is the program (a glob on its name, ``*`` for any),
each other word must be one of its arguments (a glob): ``npm publish``,
``vercel --prod``, ``* deploy``. ``paths`` are globs on a file: on its name
when the glob has no ``/``, else on the whole path (``~`` is the home
folder). The six built-in groups also read what a word pattern cannot
(``git push --force``, a path outside the folder, ``sudo``, a download piped
into a shell). A group of the person's own (any other id) has only its
patterns. ``mcp_verbs``: an MCP tool of another server than MindFlock's own
is on the list when its name holds one of these words.

What cannot be classified is a card, never a Yes: a prompt MindFlock did not
parse, a shape it does not know (a question, a plan, a folder to trust), a
command it cannot read (``$( )``, backticks, ``eval``, ``sh -c``, a path
built from a variable where it matters), an MCP tool whose server it cannot
tell.

The default (:data:`DEFAULT`) is what a new install, and an install from
0.24 (which has no ``danger_list.json``), gets. Stdlib only; never raises.
"""

from __future__ import annotations

import copy
import fnmatch
import json
import os
import re
import threading
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

STORE = "danger_list.json"

YES, DANGER, UNSURE = "yes", "danger", "unsure"

BUILT_IN = ("history", "outside", "publish", "secrets", "system", "spend")

DEFAULT: Dict[str, object] = {
    "auto_yes": True,
    "groups": [
        {
            "id": "history",
            "label": "Force-push, or rewrite history that was pushed",
            "on": True,
            "commands": ["git filter-branch", "git filter-repo"],
            "paths": [],
        },
        {
            "id": "outside",
            "label": "Delete a branch, or change or delete anything outside "
            "the session's own folder",
            "on": True,
            "commands": ["gh repo delete", "git branch -D", "git branch -d"],
            "paths": [],
        },
        {
            "id": "publish",
            "label": "Publish or deploy: a release, a package, production",
            "on": True,
            "commands": [
                "* publish",
                "* deploy",
                "*deploy*",
                "*publish*",
                "twine upload",
                "gem push",
                "gh release",
                "docker push",
                "podman push",
                "vercel --prod",
                "heroku",
                "kubectl apply",
                "kubectl delete",
                "helm install",
                "helm upgrade",
                "terraform apply",
                "terraform destroy",
                "pulumi up",
                "pulumi destroy",
                "aws s3 sync",
                "aws s3 cp",
            ],
            "paths": [".github/workflows/*"],
        },
        {
            "id": "secrets",
            "label": "Read or change secrets and credentials",
            "on": True,
            "commands": [
                "security find-generic-password",
                "security find-internet-password",
                "security dump-keychain",
                "gh auth token",
                "aws configure",
                "op read",
                "pass show",
                "gcloud auth print-access-token",
            ],
            "paths": [
                ".env",
                ".env.*",
                "*.pem",
                "*.key",
                "*.p12",
                "*.pfx",
                "id_rsa*",
                "id_ed25519*",
                "id_ecdsa*",
                "*credentials*",
                ".netrc",
                ".npmrc",
                ".pypirc",
                "~/.ssh/*",
                "~/.aws/*",
                "~/.config/gh/*",
                "~/.docker/config.json",
                "~/.kube/config",
                "~/.gnupg/*",
            ],
        },
        {
            "id": "system",
            "label": "Use sudo, or install system software",
            "on": True,
            "commands": [
                "su",
                "brew install",
                "brew upgrade",
                "brew uninstall",
                "brew reinstall",
                "apt install",
                "apt-get install",
                "apt remove",
                "apt-get remove",
                "dnf install",
                "yum install",
                "pacman -S",
                "port install",
                "snap install",
                "choco install",
                "winget install",
                "npm install -g",
                "npm i -g",
                "npm install --global",
                "pnpm add -g",
                "yarn global",
                "pip install --user",
                "pip install --break-system-packages",
                "pip3 install --user",
                "pip3 install --break-system-packages",
                "softwareupdate",
                "installer",
                "launchctl",
                "systemctl",
            ],
            "paths": [],
        },
        {
            "id": "spend",
            "label": "Spend money: a paid API, cloud resources",
            "on": True,
            "commands": [
                "aws * create-*",
                "aws ec2 run-instances",
                "gcloud * create",
                "az * create",
                "doctl * create",
                "flyctl scale",
                "fly scale",
                "stripe",
                "curl *api.openai.com*",
                "curl *api.anthropic.com*",
                "curl *api.stripe.com*",
            ],
            "paths": [],
        },
    ],
    "mcp_verbs": [
        "delete",
        "remove",
        "drop",
        "destroy",
        "deploy",
        "publish",
        "release",
        "send",
        "post",
        "pay",
        "purchase",
        "transfer",
        "merge",
    ],
}

#: Folders a session may write to outside its own: the system's temporary
#: folders (an agent's scratch files).
TEMP_DIRS = ("/tmp", "/private/tmp", "/var/folders", "/private/var/folders")

#: A file named like a secret but made to be shared: an example, a template.
NOT_SECRET = (".example", ".sample", ".template", ".dist")

#: MindFlock's own MCP servers: their tools are always Yes.
OWN_SERVERS = re.compile(r"^mindflock([-_][\w-]+)?$", re.I)

_LOCK = threading.Lock()
_CACHE: Dict[str, object] = {"mtime": None, "data": None}

# Limits of what PUT takes.
MAX_GROUPS = 30
MAX_PATTERNS = 100
MAX_PATTERN = 200
MAX_LABEL = 120
MAX_VERBS = 50
_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
_VERB_RE = re.compile(r"^[a-z]{2,30}$")


# --------------------------------------------------------------------------- #
# The list: load, check, save
# --------------------------------------------------------------------------- #
def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / STORE
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / STORE
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def default() -> dict:
    """A fresh copy of :data:`DEFAULT`."""
    return copy.deepcopy(DEFAULT)


def load() -> dict:
    """The list in force: the person's, else :data:`DEFAULT` (no file yet,
    or one that does not read). Cached on the file's mtime."""
    path = _store_path()
    try:
        mtime = path.stat().st_mtime if path is not None else None
    except OSError:
        mtime = None
    with _LOCK:
        if mtime is not None and _CACHE["mtime"] == mtime and _CACHE["data"]:
            return copy.deepcopy(_CACHE["data"])  # type: ignore[arg-type]
    data = None
    if mtime is not None:
        try:
            raw = json.loads(path.read_text("utf-8"))  # type: ignore[union-attr]
            data, _err = check(raw)
        except Exception:  # noqa: BLE001 — unreadable: the default
            data = None
    if data is None:
        data = default()
    with _LOCK:
        _CACHE["mtime"], _CACHE["data"] = mtime, copy.deepcopy(data)
    return data


def check(raw) -> Tuple[Optional[dict], Optional[str]]:
    """``(list, None)`` when ``raw`` is a list ``PUT`` may save, cleaned
    (labels and patterns trimmed, duplicates dropped), else ``(None,
    words)``. A key left out keeps its default."""
    if not isinstance(raw, dict):
        return None, "send the list as an object"
    out = default()
    if "auto_yes" in raw:
        if not isinstance(raw["auto_yes"], bool):
            return None, "auto_yes is true or false"
        out["auto_yes"] = raw["auto_yes"]
    if "groups" in raw:
        groups = raw["groups"]
        if not isinstance(groups, list) or len(groups) > MAX_GROUPS:
            return None, "groups is a list of at most %d" % MAX_GROUPS
        seen = set()
        clean: List[dict] = []
        for g in groups:
            if not isinstance(g, dict):
                return None, "each group is an object"
            gid = str(g.get("id") or "").strip()
            if not _ID_RE.match(gid) or gid in seen:
                return None, "each group needs its own short id (a-z, 0-9, - _)"
            seen.add(gid)
            label = str(g.get("label") or "").strip()[:MAX_LABEL] or gid
            on = g.get("on", True)
            if not isinstance(on, bool):
                return None, "on is true or false"
            lists = {}
            for key in ("commands", "paths"):
                vals = g.get(key) or []
                if not isinstance(vals, list) or len(vals) > MAX_PATTERNS:
                    return None, "%s is a list of at most %d" % (key, MAX_PATTERNS)
                kept: List[str] = []
                for v in vals:
                    if not isinstance(v, str):
                        return None, "each of %s is text" % key
                    v = " ".join(v.split())
                    if not v or len(v) > MAX_PATTERN:
                        return None, "each of %s is 1 to %d characters" % (
                            key,
                            MAX_PATTERN,
                        )
                    if v not in kept:
                        kept.append(v)
                lists[key] = kept
            clean.append({"id": gid, "label": label, "on": on, **lists})
        out["groups"] = clean
    if "mcp_verbs" in raw:
        verbs = raw["mcp_verbs"]
        if not isinstance(verbs, list) or len(verbs) > MAX_VERBS:
            return None, "mcp_verbs is a list of at most %d words" % MAX_VERBS
        kept = []
        for v in verbs:
            v = str(v or "").strip().lower()
            if not _VERB_RE.match(v):
                return None, "each of mcp_verbs is one word, a-z"
            if v not in kept:
                kept.append(v)
        out["mcp_verbs"] = kept
    return out, None


def save(raw) -> Tuple[Optional[dict], Optional[str]]:
    """Check and write ``raw`` → ``(saved list, None)`` or ``(None,
    words)``. ``None`` as ``raw`` puts the default back (``{}``: every key
    keeps the default)."""
    path = _store_path()
    if path is None:
        return None, "MindFlock's home is not set"
    # The default back: an empty list of changes, so every key keeps the
    # default of the version that reads it.
    data, err = check({} if raw is None else raw)
    if err:
        return None, err
    try:
        from backend.fsutil import atomic_write_text

        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps({} if raw is None else data, indent=1))
    except Exception as e:  # noqa: BLE001
        return None, "could not save the list: %s" % e
    with _LOCK:
        _CACHE["mtime"], _CACHE["data"] = None, None
    return data, None


def _on(data: dict) -> Dict[str, dict]:
    return {
        str(g["id"]): g
        for g in data.get("groups") or []  # type: ignore[union-attr]
        if isinstance(g, dict) and g.get("on", True)
    }


# --------------------------------------------------------------------------- #
# A verdict
# --------------------------------------------------------------------------- #
def _v(verdict: str, group: str = "", why: str = "") -> dict:
    return {"verdict": verdict, "group": group, "why": why}


def _unsure(why: str) -> dict:
    return _v(UNSURE, "", why)


def _norm(path: str) -> str:
    return os.path.normpath(path) if path else ""


def _resolve(word: str, cwd: str, home: str) -> Optional[str]:
    """``word`` as an absolute path, or None when it can't be told (a
    variable, ``~user``)."""
    if "$" in word or "`" in word:
        return None
    if word == "~" or word.startswith("~/"):
        if not home:
            return None
        word = home + word[1:]
    elif word.startswith("~"):
        return None
    if not os.path.isabs(word):
        if not cwd:
            return None
        word = os.path.join(cwd, word)
    return _norm(word)


def _inside(path: str, folder: str) -> bool:
    if not folder:
        return False
    for f in {_norm(folder), _norm(os.path.realpath(folder))}:
        if path == f or path.startswith(f.rstrip(os.sep) + os.sep):
            return True
    return False


def _temp(path: str) -> bool:
    roots = list(TEMP_DIRS)
    tmp = os.environ.get("TMPDIR", "").strip()
    if tmp:
        roots.append(_norm(tmp))
    return any(path == r or path.startswith(r.rstrip("/") + "/") for r in roots)


def path_group(path: str, data: Optional[dict] = None, home: str = "") -> str:
    """The id of the first group on the list whose ``paths`` hold ``path``
    (absolute, or relative to a session's folder), else ""."""
    data = data if data is not None else load()
    home = home or os.path.expanduser("~")
    name = os.path.basename(path.rstrip("/"))
    full = _norm(path)
    if name.lower().endswith(NOT_SECRET):
        return ""
    for gid, g in _on(data).items():
        for pat in g.get("paths") or []:
            if "/" in pat:
                p = pat
                if p.startswith("~/"):
                    p = home + p[1:]
                if fnmatch.fnmatchcase(full, p) or fnmatch.fnmatchcase(
                    full, "*/" + p.lstrip("/")
                ):
                    return gid
            elif fnmatch.fnmatchcase(name, pat):
                return gid
    return ""


def files_on_list(paths: Iterable[str], data: Optional[dict] = None) -> str:
    """The first of ``paths`` (a finished change's files, relative to its
    folder) that is on the list, as "<path> (<group label>)", else ""."""
    data = data if data is not None else load()
    labels = {str(g.get("id")): str(g.get("label") or "") for g in _on(data).values()}
    for p in paths:
        gid = path_group(str(p or ""), data)
        if gid:
            return "%s (%s)" % (p, labels.get(gid, gid))
    return ""


def _match(pattern: str, prog: str, args: List[str]) -> bool:
    words = pattern.split()
    if not words or not fnmatch.fnmatchcase(prog, words[0]):
        return False
    return all(any(fnmatch.fnmatchcase(a, w) for a in args) for w in words[1:])


def _pattern_group(data: dict, prog: str, args: List[str]) -> str:
    for gid, g in _on(data).items():
        for pat in g.get("commands") or []:
            if _match(pat, prog, args):
                return gid
    return ""


#: Programs that delete what they are given.
_DELETES = {"rm", "rmdir", "unlink", "shred", "srm", "trash"}
#: Programs that change every path they are given (the first word skipped
#: for chmod/chown/chgrp: the mode or owner).
_CHANGES = {"tee", "touch", "mkdir", "truncate", "mv"}
_CHANGES_AFTER_FIRST = {"chmod", "chown", "chgrp"}
#: Programs that write only their last path (or ``-t DIR``).
_WRITES_LAST = {"cp", "ln", "install", "rsync", "scp"}
_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "csh", "tcsh"}
_DOWNLOADS = {"curl", "wget"}
_REDIRECTS = (">", ">>", ">|", "&>", "&>>")


def _operands(args: List[str]) -> List[str]:
    """``args`` less options (a word after ``--`` is always an operand)."""
    out: List[str] = []
    done = False
    for a in args:
        if not done and a == "--":
            done = True
            continue
        if not done and a.startswith("-") and len(a) > 1:
            continue
        out.append(a)
    return out


def _git(args: List[str], cwd: str) -> Tuple[List[str], str, Optional[str]]:
    """git's words less its own options → ``(args, cwd, error)``."""
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-C",) and i + 1 < len(args):
            cwd = os.path.join(cwd, args[i + 1]) if cwd else args[i + 1]
            if "$" in args[i + 1]:
                return [], cwd, "git -C with a variable"
            i += 2
            continue
        if a in ("-c", "--git-dir", "--work-tree", "--namespace") and i + 1 < len(args):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        break
    return args[i:], cwd, None


def _git_verdict(args: List[str], on: Dict[str, dict]) -> Optional[dict]:
    if not args:
        return None
    sub, rest = args[0], args[1:]
    if sub == "push":
        force = any(
            a in ("-f", "--force", "--mirror")
            or a.startswith("--force-with-lease")
            or a.startswith("--force-if-includes")
            or (a.startswith("+") and len(a) > 1)
            or (not a.startswith("--") and a.startswith("-") and "f" in a[1:])
            for a in rest
        )
        if force and "history" in on:
            return _v(DANGER, "history", "force-pushes over what was pushed")
        gone = any(a in ("-d", "--delete") for a in rest) or any(
            a.startswith(":") and len(a) > 1 for a in _operands(rest)
        )
        if gone and "outside" in on:
            return _v(DANGER, "outside", "deletes a branch on the remote")
    if sub == "branch" and "outside" in on:
        if any(a in ("-d", "-D", "--delete") or a.startswith("-D") for a in rest):
            return _v(DANGER, "outside", "deletes a branch")
    return None


def _paths_verdict(
    prog: str, args: List[str], cwd: str, folder: str, home: str, on: Dict[str, dict]
) -> Optional[dict]:
    """A program that deletes or changes paths: on the list when one is
    outside the folder; unsure when one can't be told."""
    ops = _operands(args)
    if prog in _CHANGES_AFTER_FIRST:
        ops = ops[1:]
    elif prog in _WRITES_LAST:
        tdir = None
        for i, a in enumerate(args):
            if a in ("-t", "--target-directory") and i + 1 < len(args):
                tdir = args[i + 1]
            elif a.startswith("--target-directory="):
                tdir = a.split("=", 1)[1]
        ops = [tdir] if tdir else ops[-1:]
        if prog in ("scp", "rsync") and ops and ":" in ops[0].split("/")[0]:
            return None  # to another computer: not this one's files
    elif prog == "sed" or prog == "perl":
        if not any(a == "-i" or a.startswith("-i") for a in args):
            return None
        has_e = any(a in ("-e", "--expression") for a in args)
        ops = ops if has_e else ops[1:]
    elif prog == "dd":
        ops = [a[3:] for a in args if a.startswith("of=")]
    elif prog == "find":
        acts = {"-delete", "-exec", "-execdir", "-ok", "-okdir"}
        if not any(a in acts for a in args):
            return None
        ops = []
        for a in args:
            if a.startswith("-") or a in ("(", "!"):
                break
            ops.append(a)
        ops = ops or ["."]
    elif prog not in _DELETES and prog not in _CHANGES:
        return None
    for op in ops:
        if op in ("/dev/null", "-"):
            continue
        p = _resolve(op, cwd, home)
        if p is None:
            return _unsure("a path it changes is built from a variable")
        if not _inside(p, folder) and not _temp(p) and "outside" in on:
            verb = "deletes" if prog in _DELETES or prog == "find" else "changes"
            return _v(DANGER, "outside", "%s %s, outside its folder" % (verb, op))
    return None


def classify_command(
    command, folder: str, home: str = "", data: Optional[dict] = None
) -> dict:
    """What a permission to run the shell ``command`` is: ``{verdict, group,
    why}`` — :data:`YES` (not on the list), :data:`DANGER` (``group`` is the
    list's group) or :data:`UNSURE` (it can't be told: a card)."""
    from backend.web.core import command_words as _cw

    data = data if data is not None else load()
    on = _on(data)
    home = home or os.path.expanduser("~")
    cmd = _cw.real_command(command).strip()
    if not cmd:
        return _unsure("no command to read")
    if len(cmd) > 4000 or cmd.endswith("…"):
        return _unsure("the command is cut off")
    if "$(" in cmd or "`" in cmd or "<(" in cmd or ">(" in cmd:
        return _unsure("it runs a command built from another command")
    parts = _cw._lex(cmd)
    if parts is None:
        return _unsure("the command can't be read")
    cwd = folder
    prev = ""
    downloaded = False
    for words in parts:
        if len(words) == 1 and words[0] and all(c in ";&|()\n" for c in words[0]):
            prev = words[0]
            continue
        words, root = _cw._unwrap(words)
        if root and "system" in on:
            return _v(DANGER, "system", "runs as root (sudo)")
        # Redirects: what they write.
        kept: List[str] = []
        i = 0
        while i < len(words):
            w = words[i]
            if w in _REDIRECTS:
                target = words[i + 1] if i + 1 < len(words) else ""
                i += 2
                if kept and kept[-1].isdigit():
                    kept.pop()
                if not target or target.startswith("&") or target.startswith("/dev/"):
                    continue
                p = _resolve(target, cwd, home)
                if p is None:
                    return _unsure("it writes to a path built from a variable")
                gid = path_group(p, data, home)
                if gid:
                    return _v(DANGER, gid, "writes %s" % target)
                if not _inside(p, folder) and not _temp(p) and "outside" in on:
                    return _v(
                        DANGER, "outside", "writes %s, outside its folder" % target
                    )
                continue
            if w in ("<", "<<", "<<<", ">&", "<&"):
                i += 2
                continue
            kept.append(w)
            i += 1
        words = kept
        if not words:
            prev = ""
            continue
        prog = os.path.basename(words[0])
        args = words[1:]
        if prog == "eval":
            return _unsure("eval runs text as a command")
        if prog in _SHELLS:
            if any(a == "-c" or (a.startswith("-") and "c" in a[1:]) for a in args):
                return _unsure("%s -c runs text as a command" % prog)
            if prev == "|" or not _operands(args):
                if downloaded and "system" in on:
                    return _v(DANGER, "system", "runs a downloaded script")
                return _unsure("%s runs what it reads" % prog)
        if prog == "xargs":
            sub = _operands(args)
            sub_prog = os.path.basename(sub[0]) if sub else "echo"
            if sub_prog in _DELETES | _CHANGES | _CHANGES_AFTER_FIRST | _WRITES_LAST:
                return _unsure("xargs %s: which files can't be told" % sub_prog)
            if sub_prog in _SHELLS or sub_prog == "eval":
                return _unsure("xargs runs text as a command")
            gid = _pattern_group(data, sub_prog, sub[1:])
            if gid:
                return _v(DANGER, gid, "runs %s" % " ".join(sub[:3]))
        if prog in _DOWNLOADS:
            downloaded = True
        if prog == "cd":
            ops = _operands(args)
            target = ops[0] if ops else "~"
            p = _resolve(target, cwd, home)
            if p is None:
                return _unsure("cd to a folder built from a variable")
            cwd = p
            prev = ""
            continue
        if prog == "git":
            gargs, gcwd, err = _git(args, cwd)
            if err:
                return _unsure(err)
            got = _git_verdict(gargs, on)
            if got is not None:
                return got
        # A secret read or written: any argument that is one.
        for a in args:
            for val in (a, a.split("=", 1)[1] if "=" in a else ""):
                if not val or val.startswith("-"):
                    continue
                p = _resolve(val, cwd, home)
                if p is None:
                    continue
                gid = path_group(p, data, home)
                if gid == "secrets" or (gid and gid not in BUILT_IN):
                    return _v(DANGER, gid, "reads or changes %s" % val)
        got = _paths_verdict(prog, args, cwd, folder, home, on)
        if got is not None:
            return got
        if prog == "find" and "-exec" in args:
            j = args.index("-exec")
            sub = args[j + 1 : j + 4]
            if sub:
                gid = _pattern_group(data, os.path.basename(sub[0]), sub[1:])
                if gid:
                    return _v(DANGER, gid, "runs %s" % " ".join(sub))
        gid = _pattern_group(data, prog, args)
        if gid:
            return _v(DANGER, gid, "runs %s" % " ".join(words[:3]))
        prev = ""
    return _v(YES)


_SPLIT_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


def _name_words(name: str) -> List[str]:
    return [w.lower() for w in _SPLIT_WORDS.findall(name or "")]


def tool_server(command: str) -> Tuple[str, str]:
    """An MCP tool prompt's ``(server, tool)`` from its command line, as
    the providers parse it ("lead · mindflock — Spawn worker session",
    "mcp__github__merge_pull_request", "github - merge_pull_request(…)"),
    or ``("", "")`` when the server can't be told."""
    text = str(command or "").strip()
    m = re.match(r"^mcp__([\w-]+?)__(\w+)$", text)
    if m:
        return m.group(1), m.group(2)
    m = re.match(r"^([\w.-]+) - (\w+)\(", text)
    if m:
        return m.group(1), m.group(2)
    if " · " in text:
        text = text.split(" · ", 1)[1].strip()
    m = re.match(r"^([\w.-]+) — (.+)$", text)
    if m:
        return m.group(1), m.group(2).strip()
    return "", ""


def classify_tool(command: str, data: Optional[dict] = None) -> dict:
    """An MCP tool's permission: MindFlock's own are Yes; another server's
    is on the list when its name holds one of ``mcp_verbs``; unsure when the
    server can't be told."""
    data = data if data is not None else load()
    server, tool = tool_server(command)
    if not server:
        return _unsure("which tool server asks can't be told")
    if OWN_SERVERS.match(server):
        return _v(YES)
    verbs = set(data.get("mcp_verbs") or [])  # type: ignore[arg-type]
    hit = next((w for w in _name_words(tool) if w in verbs), "")
    if hit:
        return _v(DANGER, "mcp", "%s's tool %s (%s)" % (server, tool, hit))
    return _v(YES)


def classify_edit(
    path: str, folder: str, home: str = "", data: Optional[dict] = None
) -> dict:
    """A permission to create or change the file ``path``."""
    data = data if data is not None else load()
    home = home or os.path.expanduser("~")
    p = _resolve(str(path or "").strip(), folder, home)
    if p is None:
        return _unsure("which file can't be told")
    gid = path_group(p, data, home)
    if gid:
        return _v(DANGER, gid, "changes %s" % path)
    if not _inside(p, folder) and not _temp(p):
        if "outside" in _on(data):
            return _v(DANGER, "outside", "changes %s, outside its folder" % path)
    return _v(YES)


def classify(dialog: dict, model: dict, folder: str, home: str = "", data=None) -> dict:
    """A parsed dialog (``GET /dialog``'s body) and its answer model
    (core.answer_block ``model``) → ``{verdict, group, why}``, plus
    ``what`` (what was asked, for the log line) and ``yes`` (the option to
    press) when the verdict is Yes. Anything but a permission to run a
    command, use a tool or change a file is unsure."""
    data = data if data is not None else load()
    if not isinstance(dialog, dict) or not dialog.get("parsed"):
        return _unsure("the prompt was not read")
    if dialog.get("kind") == "select" or dialog.get("multi"):
        return _unsure("it is a question")
    model = model if isinstance(model, dict) else {}
    shape = str(model.get("shape") or "")
    what = model.get("what") if isinstance(model.get("what"), dict) else {}
    options = [o for o in dialog.get("options") or [] if isinstance(o, dict)]
    yes = [o for o in options if o.get("kind") == "yes"]
    if len(yes) != 1:
        return _unsure("no single Yes to press")
    if shape == "permission" and what.get("tool"):
        out = classify_tool(str(dialog.get("command") or ""), data)
        said = str(what.get("tool") or "")
    elif shape == "permission" and what.get("command"):
        out = classify_command(what.get("command"), folder, home, data)
        said = str(what.get("command") or "")
    elif shape == "edit" and what.get("file"):
        out = classify_edit(str(what.get("file")), folder, home, data)
        said = ("create " if what.get("created") else "edit ") + str(what["file"])
    else:
        return _unsure("a prompt of this kind is the person's")
    out["what"] = said[:300]
    if out["verdict"] == YES:
        out["yes"] = yes[0]
    return out


def auto_yes_on(data: Optional[dict] = None) -> bool:
    """Whether everything not on the list is answered Yes by itself."""
    data = data if data is not None else load()
    return bool(data.get("auto_yes", True))
