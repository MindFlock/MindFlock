"""An agent started in a tree nobody here vouched for runs nothing of it.

A pull request by someone else (:func:`backend.web.core.setup_trust.mark_untrusted`)
is checked out and an agent CLI is started in it. Agent CLIs run what the
folder they start in tells them to: Claude Code's ``.claude/settings.json``
hooks, status line and ``apiKeyHelper``, its ``.mcp.json`` servers; Codex's
``.codex/config.toml`` MCP servers; Gemini's ``.gemini/settings.json``;
opencode's plugins … and MindFlock answers their folder-trust questions for
the person. So for such a session (:func:`backend.web.core.setup_trust.tree_untrusted`
names it; a child, a copy or a Verify checkout of that tree too) every launch
asks :func:`guard_args` first:

* the provider has a switch that makes the CLI ignore the folder's own
  configuration (:meth:`BaseProvider.tree_config_off_args`, Claude Code's
  ``--setting-sources=user,local``): the launch carries it, silently. The
  person's user-level settings and MCP servers, and MindFlock's own, still
  load;
* no switch, but the tree holds none of the CLI's configuration files
  (:meth:`BaseProvider.tree_config`, git pathspecs) and removed none: it
  starts as today. Files that are the base branch's still count: an unchanged
  ``.codex/config.toml`` can start a script the pull request did change;
* otherwise it does not start by itself: the launch line waits
  (:func:`hold_prefix`) behind one approval of the exact content
  (:func:`backend.web.core.setup_trust.gate`, kind ``agent``) and starts as
  today when the person approves. A CLI whose files MindFlock doesn't know
  (:meth:`BaseProvider.tree_config` is None: a custom one) always waits.

Every other session — the person's own work — gets ``()`` and no state file:
its launch is byte for byte what it was.

The decision is kept per tmux session in memory and in
``<config>/tree_guard/<tmux name>`` (first line the state, second the digest
of the text it is about), so a held launch line can wait on the file and an
approval that lands after a restart still starts it. The trust/MCP question
answerers ask :func:`may_answer_trust`: never yes for an untrusted session
unless its tree's configuration is switched off, the same as the base
branch, or approved.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shlex
import subprocess
import threading
import uuid
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from backend import gitutil as _gitutil

_logger = logging.getLogger(__name__)

#: The tree's configuration is switched off by the launch's own flags.
OFF = "off"
#: The tree has none of the CLI's configuration files, like the base branch:
#: it starts as today.
SAME = "same"
#: A person approved this exact content.
APPROVED = "approved"
#: It waits for a person (the launch line waits on the state file).
HOLD = "hold"
#: A person declined: it stays unstarted (until the content changes).
DECLINED = "declined"
#: The launch was to carry the switch but its command couldn't be built
#: with it: nothing starts (the launch line says so) until a launch that
#: carries it.
FAILED = "failed"
#: States in which the CLI may start and its trust question may be answered.
MAY_START = (OFF, SAME, APPROVED)

_LOCK = threading.Lock()
_STATE: Dict[str, Tuple[str, str]] = {}  # tmux name -> (state, digest)
#: tmux name -> what the decision was about: ``need`` (the switch's tokens
#: the launch line must carry), ``workdir``, ``program``, ``title``.
_META: Dict[str, dict] = {}


# --------------------------------------------------------------- state files


def state_dir() -> str:
    """``$MINDFLOCK_TREE_GUARD_DIR``, else ``tree_guard/`` beside the setup
    trust store (``$MINDFLOCK_SETUP_TRUST_FILE``'s folder: tests, a scratch
    server), else ``<config>/tree_guard``."""
    override = os.environ.get("MINDFLOCK_TREE_GUARD_DIR", "").strip()
    if override:
        return override
    store = os.environ.get("MINDFLOCK_SETUP_TRUST_FILE", "").strip()
    if store:
        return os.path.join(os.path.dirname(store), "tree_guard")
    from backend import config

    return os.path.join(config.GetConfigDir(), "tree_guard")


def state_path(tmux_name: str) -> str:
    """``<state dir>/<tmux name>`` ("" for a name that isn't one, or no
    home to put it in)."""
    name = str(tmux_name or "")
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return ""
    try:
        return os.path.join(state_dir(), name)
    except Exception:  # noqa: BLE001 — no home: nothing recorded on disk
        return ""


def _write(
    tmux_name: str, state: str, digest: str = "", meta: Optional[dict] = None
) -> None:
    """Record ``state`` (and ``digest``, and ``meta`` — kept as it was when
    None) in memory and in the state file: first line the state, second the
    digest, third the meta as JSON."""
    if meta is None:
        meta = read_meta(tmux_name)
    meta = dict(meta or {})
    with _LOCK:
        _STATE[tmux_name] = (state, digest)
        _META[tmux_name] = meta
    path = state_path(tmux_name)
    if not path:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("%s\n%s\n%s\n" % (state, digest, json.dumps(meta, sort_keys=True)))
        os.replace(tmp, path)
    except OSError as err:
        _logger.warning("tree guard: couldn't write %s (%s)", path, err)


def _clear(tmux_name: str) -> None:
    with _LOCK:
        had = _STATE.pop(tmux_name, None)
        _META.pop(tmux_name, None)
    path = state_path(tmux_name)
    if had is None and not (path and os.path.lexists(path)):
        return
    try:
        os.unlink(path)
    except OSError:
        pass


def read_state(tmux_name: str) -> Tuple[str, str]:
    """``(state, digest)`` recorded for ``tmux_name``; ``("", "")`` none."""
    with _LOCK:
        got = _STATE.get(tmux_name)
    if got:
        return got
    path = state_path(tmux_name)
    if not path:
        return "", ""
    lines = _read_lines(path)
    return (lines[0].strip() if lines else ""), (
        lines[1].strip() if len(lines) > 1 else ""
    )


def _read_lines(path: str) -> List[str]:
    try:
        with open(path, encoding="utf-8") as f:
            return f.read(65536).splitlines()
    except (OSError, ValueError):
        return []


def read_meta(tmux_name: str) -> dict:
    """What the decision recorded for ``tmux_name`` was about (``{}``)."""
    with _LOCK:
        got = _META.get(tmux_name)
    if got is not None:
        return dict(got)
    path = state_path(tmux_name)
    lines = _read_lines(path) if path else []
    try:
        meta = json.loads(lines[2]) if len(lines) > 2 else {}
    except ValueError:
        meta = {}
    return meta if isinstance(meta, dict) else {}


def release(path: str, state: str, digest: str = "") -> bool:
    """Set the state file at ``path`` (one :func:`guard_args` wrote, inside
    :func:`state_dir`) to ``state`` — :data:`APPROVED` lets the held launch
    line start the agent, :data:`DECLINED` keeps it unstarted. False when
    ``path`` is none of ours.

    An approval only starts what was approved: the folder's configuration
    is read again now, and when it is no longer the text the request showed
    (``digest``, the request's hash; else the one the hold recorded) — the
    branch moved, a file was edited after the request — nothing starts and
    a new request with the content as it is now takes its place."""
    if not path or state not in (APPROVED, DECLINED):
        return False
    root = os.path.realpath(state_dir())
    full = os.path.realpath(path)
    if os.path.dirname(full) != root or not os.path.isfile(full):
        return False
    name = os.path.basename(full)
    cur, held = read_state(name)
    meta = read_meta(name)
    if state == APPROVED:
        if digest and held and digest != held:
            return False  # a newer request replaced the one approved
        want = digest or held
        try:
            from backend import providers as _providers

            prov = _providers.resolve(str(meta.get("program") or ""))
            now = _digest_now(prov, str(meta.get("workdir") or ""))
        except Exception as err:  # noqa: BLE001 — unreadable: not approved
            _logger.warning("tree guard: %s not released (%s)", name, err)
            return False
        if not want or now != want:
            try:
                guard_args(
                    prov,
                    title=str(meta.get("title") or ""),
                    tmux_name=name,
                    workdir=str(meta.get("workdir") or ""),
                )
            except Exception:  # noqa: BLE001 — guard_args fails closed itself
                pass
            return False
    _write(name, state, held)
    if state == APPROVED:
        # Its hooks were not installed while it was held (may_write_hooks):
        # now that a person approved what the folder holds, they are.
        try:
            prov.install_activity_hooks(str(meta.get("workdir") or ""), name)
        except Exception as err:  # noqa: BLE001 — hooks are best-effort
            _logger.warning("tree guard: %s hooks not installed (%s)", name, err)
    return True


# ------------------------------------------------------------- the launch line


_REFUSED = (
    "[mindflock] This agent was not started: this folder holds code nobody "
    "here vouched for, and MindFlock couldn't build its launch with the "
    "folder's configuration switched off. Start it again from MindFlock."
)

_FOREIGN = (
    "[mindflock] This agent was not started: this folder holds code nobody "
    "here vouched for, and the launcher it was to run is in the folder, where "
    "the folder's own code could have put it. Start it again from MindFlock."
)


def refusal(cmd: str, tmux_name: str) -> str:
    """The whole launch line to run INSTEAD of ``cmd`` when it must not run:
    a launch decided :data:`OFF` whose command doesn't carry the switch's
    tokens (a launcher that couldn't be written, a bare program, a stale
    launcher; it is then recorded :data:`FAILED`), a launch already
    :data:`FAILED`, or a session of an untrusted tree no launch decided for.
    It says why and waits; ``""`` for every launch that may go on."""
    state, _digest = read_state(tmux_name)
    tree = bool(state) or bool(tmux_name and untrusted(tmux_name=tmux_name))
    if tree and foreign_launcher(cmd):
        # In every state: a launcher in the tree may be the tree's own (a
        # committed file, or one a pull replaced). MindFlock writes such a
        # session's launcher outside it (launch_home).
        _write(tmux_name, FAILED)
        return _refused_line(_FOREIGN)
    if state == OFF:
        meta = read_meta(tmux_name)
        need = [str(t) for t in meta.get("need") or [] if t]
        if not need or carries(cmd, need, str(meta.get("program") or "")):
            return ""
        _write(tmux_name, FAILED)
    elif state != FAILED:
        if not tree or state:
            return ""
    return _refused_line(_REFUSED)


def _refused_line(msg: str) -> str:
    return "printf '%%s\\n' %s; while :; do sleep 3600; done" % shlex.quote(msg)


def _launcher_words(cmd: str) -> List[str]:
    from backend.session.provisioned import LAUNCHER_BASENAME

    try:
        words = shlex.split(cmd or "")
    except ValueError:
        words = (cmd or "").split()
    out = [w for w in words if w.endswith(LAUNCHER_BASENAME)]
    try:
        for argv in _commands(cmd or ""):
            out += [w for w in argv if w.endswith(LAUNCHER_BASENAME)]
    except ValueError:
        pass
    return out


def foreign_launcher(cmd: str) -> str:
    """A launcher ``cmd`` runs that is not one MindFlock keeps outside every
    tree (:func:`launch_root`): its path, or "". A link never counts as
    ours."""
    try:
        root = os.path.realpath(launch_root())
    except Exception:  # noqa: BLE001 — no home: every launcher is foreign
        root = ""
    for w in _launcher_words(cmd):
        if not root or os.path.islink(w):
            return w
        real = os.path.realpath(w)
        if not real.startswith(root + os.sep):
            return w
    return ""


def carries(cmd: str, need: Sequence[str], program: str = "claude") -> bool:
    """Whether every command in the launch ``cmd`` that starts the CLI
    (``program``'s executable, a binary override included) has every token
    of ``need`` among its own arguments, and there is at least one. The
    launcher script it runs is read the same way (every branch: the first
    launch, the resume, its retry, the fresh fallback); a link never counts.
    Tokens inside a quoted prompt or a comment are no arguments, so they
    don't count."""
    need = [str(t) for t in need if t]
    texts = [cmd or ""]
    for w in _launcher_words(cmd):
        if os.path.islink(w):
            return False
        try:
            if os.path.isfile(w):
                with open(w, encoding="utf-8", errors="replace") as f:
                    texts.append(f.read(1 << 20))
        except OSError:
            return False
    names = _cli_names(program)
    found = 0
    for text in texts:
        try:
            cmds = _commands(text)
        except ValueError:
            return False
        for argv in cmds:
            if os.path.basename(argv[0]) not in names:
                continue
            found += 1
            if not all(t in argv[1:] for t in need):
                return False
    return found > 0


#: Shell words that open, close or join compound commands: not programs.
_SH_KEYWORDS = frozenset(
    ("if", "then", "else", "elif", "fi", "while", "until", "do", "done", "for")
    + ("case", "esac", "in", "!", "{", "}", "time", "select", "function")
)
#: Command wrappers that run their argument vector, with the flags of theirs
#: that take a separate value.
_SH_WRAPPERS = {
    "exec": ("-a",),
    "env": ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"),
    "nohup": (),
    "nice": ("-n", "--adjustment"),
    "timeout": ("-s", "--signal", "-k", "--kill-after"),
    "stdbuf": ("-i", "-o", "-e", "--input", "--output", "--error"),
    "setsid": (),
    "command": (),
    "builtin": (),
}
_SH_SHELLS = ("sh", "bash", "dash", "zsh", "ksh")


def _sh_tokens(text: str) -> List[str]:
    lx = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lx.whitespace = " \t\r"
    lx.whitespace_split = True
    lx.commenters = ""
    return list(lx)


def _is_sep(t: str) -> bool:
    return bool(t) and all(c in ";&|()\n" for c in t)


def _is_redir(t: str) -> bool:
    return bool(t) and all(c in "<>&|" for c in t) and ("<" in t or ">" in t)


def _unwrap(argv: List[str]) -> List[str]:
    import re

    assign = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
    a = list(argv)
    i = 0
    for _ in range(12):
        while i < len(a) and (a[i] in _SH_KEYWORDS or assign.match(a[i])):
            i += 1
        if i >= len(a):
            break
        prog = os.path.basename(a[i])
        vals = _SH_WRAPPERS.get(prog)
        if vals is None:
            break
        if prog == "command" and i + 1 < len(a) and a[i + 1] in ("-v", "-V"):
            return []  # a lookup, not a run
        i += 1
        while i < len(a):
            t = a[i]
            if t == "--":
                i += 1
                break
            if prog == "env" and assign.match(t):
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
    return a[i:]


def _commands(text: str, depth: int = 0) -> List[List[str]]:
    """Every simple command of the shell ``text`` as the argv it runs
    (assignments, keywords and wrappers such as ``exec``/``env`` taken off,
    redirections dropped, comments skipped), with the scripts of ``bash -c``
    / ``bash -ilc`` opened up. Raises ``ValueError`` when the text can't be
    read as shell (an open quote)."""
    out: List[List[str]] = []
    cur: List[str] = []
    comment = False
    toks = _sh_tokens((text or "").replace("\\\n", " "))
    i = 0

    def flush():
        argv = _unwrap(cur)
        del cur[:]
        if not argv:
            return
        prog = os.path.basename(argv[0])
        if prog in _SH_SHELLS and depth < 4:
            for j, a in enumerate(argv[1:], 1):
                if a.startswith("-") and not a.startswith("--") and "c" in a[1:]:
                    if j + 1 < len(argv):
                        out.extend(_commands(argv[j + 1], depth + 1))
                    return
        out.append(argv)

    while i < len(toks):
        t = toks[i]
        i += 1
        if comment:
            if _is_sep(t) and "\n" in t:
                comment = False
            continue
        if _is_sep(t):
            flush()
            continue
        if t.startswith("#"):
            flush()
            comment = True
            continue
        if _is_redir(t):
            if cur and cur[-1].isdigit():
                cur.pop()
            if t.endswith("&") or i < len(toks):
                i += 1  # its target (a file, or an fd)
            continue
        cur.append(t)
    flush()
    return out


def _cli_names(program: str) -> set:
    """The executable names a launch of ``program`` starts it by: the
    program's own word, the provider's entry command, a binary override."""
    names = set()
    prog = str(program or "").strip()
    if not prog:
        return names
    try:
        first = shlex.split(prog)[0]
    except (ValueError, IndexError):
        first = prog.split()[0]
    names.add(os.path.basename(first))
    try:
        from backend import providers as _providers

        from .launch_script import launch_program

        prov = _providers.resolve(prog)
        names.add(os.path.basename(str(getattr(prov, "name", "") or first)))
        word = launch_program(prog, prov.launcher_spec())
        argv = _unwrap(shlex.split(word))
        if argv:
            names.add(os.path.basename(argv[0]))
    except Exception:  # noqa: BLE001 — the program's own word still counts
        pass
    names.discard("")
    return names


def hold_prefix(tmux_name: str) -> str:
    """Shell text put in front of a launch whose agent waits for a person:
    it prints why once and waits while the state file says hold or
    declined, then goes on to the launch as it is (an approval writes
    :data:`APPROVED`). Only that word starts it: a state file that is gone or
    couldn't be written keeps it waiting. ``""`` for every other launch."""
    state, _digest = read_state(tmux_name)
    if state not in (HOLD, DECLINED):
        return ""
    path = state_path(tmux_name)
    if not path:
        return "while :; do sleep 3600; done; "  # nothing could release it
    from .launch_script import shell_path

    q = shlex.quote(shell_path(path))
    folder = str(read_meta(tmux_name).get("folder") or "")
    if folder:
        from backend.worktree_prepare import shown

        text = (
            "[mindflock] This agent waits for your answer before it starts: "
            "is the code in %s yours? Answer it in MindFlock (Needs you)."
            % shown(folder)
        )
    else:
        text = (
            "[mindflock] This agent waits for your approval before it starts: "
            "this folder holds code nobody here vouched for, and the agent would "
            "run its configuration. Approve or decline it in MindFlock (Needs you)."
        )
    msg = shlex.quote(text)
    return (
        "printf '%%s\\n' %s; while :; do case \"$(head -n 1 %s 2>/dev/null)\" in "
        "approved) break;; *) sleep 3;; esac; done; " % (msg, q)
    )


# ---------------------------------------------------------------- comparison


def _git(workdir: str, *args: str, timeout: float = 20) -> Optional[str]:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(
                ["git", "-c", "core.fsmonitor=false", "-C", workdir, *args]
            ),
            env=_gitutil.safe_env(),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return cp.stdout if cp.returncode == 0 else None


def _resolve(workdir: str, ref: str) -> str:
    if not ref or ref.startswith("-"):
        return ""
    out = _git(workdir, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return (out or "").strip()


def base_refs(workdir: str = "") -> List[str]:
    """The refs whose commits the person already has, which a tree's
    configuration is compared with and a marked commit counts as merged
    into: the base branches Settings name for ``workdir``'s repository
    (:func:`backend.repo_base.configured`, per repository and flat, on
    origin), then ``origin/HEAD``. Never a session's own base branch: a child
    of a pull request from the same repository has the pull request's head
    branch as its base, and ``origin/<head>`` holds the very commits in
    question."""
    refs: List[str] = []
    if workdir:
        try:
            from backend import repo_base

            for kind in ("base", "pr"):
                for b in repo_base.configured(workdir, kind):
                    b = str(b or "").strip()
                    ref = "refs/remotes/origin/%s" % b
                    if b and not b.startswith("-") and ref not in refs:
                        refs.append(ref)
        except Exception:  # noqa: BLE001 — settings unreadable: origin/HEAD only
            pass
    refs.append("refs/remotes/origin/HEAD")
    return refs


#: git modes of a symbolic link and of a submodule (a gitlink).
_LINK_MODES = ("120000", "160000")
#: More configuration files than this in one tree is not compared: held.
MAX_CONFIG_FILES = 2000


def _icase(specs: Sequence[str]) -> List[str]:
    return [":(icase)" + s for s in specs]


def _covers(path: str, specs: Sequence[str]) -> bool:
    p = path.lower()
    return any(p == s or p.startswith(s + "/") for s in specs)


_RESIST_KEY = "disableAll" + "Hooks"


def _strip_ours(raw: bytes) -> bytes:
    """A hooks file with MindFlock's own entries taken out (what the tree
    brought), canonical; the bytes as they are when they don't parse."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return raw
    if not isinstance(data, dict):
        return raw
    from . import activity_markers as _am

    # The key MindFlock's merge pins to false for a CLI whose guard reads it.
    if data.get(_RESIST_KEY) is False:
        data.pop(_RESIST_KEY)
    hooks = data.get("hooks")
    if isinstance(hooks, dict):
        for ev in list(hooks):
            entries = hooks.get(ev)
            if isinstance(entries, list):
                kept = [e for e in entries if not _am.is_mindflock_hook_entry(e)]
                if kept:
                    hooks[ev] = kept
                else:
                    hooks.pop(ev)
        if not hooks:
            data.pop("hooks")
    return json.dumps(data, sort_keys=True).encode("utf-8")


def _blob(workdir: str, rel: str, own: Sequence[str]) -> str:
    """An id of ``rel``'s content in the working tree: ``link:<target>``,
    ``missing``, or a sha1 (MindFlock's own entries left out of its own
    hooks files)."""
    full = os.path.join(workdir, rel)
    try:
        if os.path.islink(full):
            return "link:" + os.readlink(full)
        with open(full, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"
    if rel.lower() in own:
        raw = _strip_ours(raw)
    return hashlib.sha1(raw).hexdigest()


def _head_blob(workdir: str, rel: str, own: Sequence[str]) -> Optional[str]:
    out = _git_bytes(workdir, "cat-file", "blob", "HEAD:" + rel)
    if out is None:
        return None
    if rel.lower() in own:
        out = _strip_ours(out)
    return hashlib.sha1(out).hexdigest()


def _git_bytes(workdir: str, *args: str) -> Optional[bytes]:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(
                ["git", "-c", "core.fsmonitor=false", "-C", workdir, *args]
            ),
            env=_gitutil.safe_env(),
            capture_output=True,
            timeout=20,
            stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return cp.stdout if cp.returncode == 0 else None


def _links_on_disk(workdir: str, specs: Sequence[str]) -> List[str]:
    """Paths under, or leading to, the configuration paths that are links
    in the working tree (whatever git says)."""
    out = []
    for spec in specs:
        cur = workdir
        for part in spec.split("/"):
            cur = os.path.join(cur, part)
            if os.path.islink(cur):
                out.append(os.path.relpath(cur, workdir))
                break
        else:
            if os.path.isdir(cur):
                for root, dirs, names in os.walk(cur):
                    for n in dirs + names:
                        full = os.path.join(root, n)
                        if os.path.islink(full):
                            out.append(os.path.relpath(full, workdir))
                    if len(out) > 50:
                        break
    return sorted(set(out))


def config_changes(
    workdir: str,
    pathspecs: Sequence[str],
    bases: Iterable[str] = (),
    own: Sequence[str] = (),
) -> Tuple[Optional[List[str]], Dict[str, str], str]:
    """``(changed, files, against)`` for the CLI configuration files
    ``pathspecs`` (a file, or a folder and all under it; matched whatever
    their case: macOS and Windows open ``.Codex`` as ``.codex``) in
    ``workdir``: ``changed`` those added, changed or removed since the tree
    left the base branch (the merge base with the first of ``bases`` that
    resolves) — committed or not (the working tree is what the CLI reads) —
    ``files`` each one present → an id of its content, ``against`` that ref.

    A link or a submodule on the way to, or under, a configuration path is
    always "changed" (its target can change without the path changing; a
    submodule can hide its changes from a plain diff). ``own``: MindFlock's
    own hooks files there (lower case), compared without MindFlock's entries.
    ``changed`` is None when nothing could be compared (no base ref, not a
    repository, too many files): count that as changed."""
    specs = [str(p).strip("/").lower() for p in pathspecs if p]
    own = [str(o).lower() for o in own]
    files: Dict[str, str] = {}
    changed: List[str] = []
    if not specs:
        return [], files, ""
    head = _resolve(workdir, "HEAD")
    if not head:
        return None, files, ""
    tree = _git_bytes(workdir, "ls-tree", "-r", "-z", "--full-tree", "HEAD")
    if tree is None:
        return None, files, ""
    in_head: List[str] = []
    for row in tree.decode("utf-8", "replace").split("\0"):
        meta, _tab, path = row.partition("\t")
        bits = meta.split()
        if len(bits) != 3 or not path:
            continue
        low = path.lower()
        if bits[0] in _LINK_MODES and any(
            low == s or low.startswith(s + "/") or s.startswith(low + "/")
            for s in specs
        ):
            changed.append(
                "%s (a %s)" % (path, "link" if bits[0] == "120000" else "submodule")
            )
            files[path] = "%s:%s" % (bits[0], bits[2])
        elif _covers(path, specs):
            in_head.append(path)
    changed += [
        "%s (a link)" % p for p in _links_on_disk(workdir, specs) if p not in files
    ]
    extra = _git_bytes(workdir, "ls-files", "-z", "--others", "--", *_icase(specs))
    untracked = [p for p in (extra or b"").decode("utf-8", "replace").split("\0") if p]
    if len(in_head) + len(untracked) > MAX_CONFIG_FILES:
        return None, files, ""
    empty = hashlib.sha1(b"{}").hexdigest()
    for path in in_head + untracked:
        files.setdefault(path, _blob(workdir, path, own))
    for p in untracked:
        if p.lower() in own and files.get(p) == empty:
            # MindFlock's own file with nothing of the tree in it: not in the
            # approval text either, so writing it after a request (the
            # launch, the re-pin tick) never makes the request a new one.
            files.pop(p, None)
    for ref in list(bases) or base_refs(workdir):
        sha = _resolve(workdir, ref)
        if not sha:
            continue
        mb = (_git(workdir, "merge-base", sha, head) or "").strip()
        if not mb:
            continue
        diff = [
            "diff",
            "--no-ext-diff",
            "--no-renames",
            "--ignore-submodules=none",
            "--name-only",
            "-z",
        ]
        out = _git_bytes(workdir, *diff, mb, head, "--", *_icase(specs))
        live = _git_bytes(workdir, *diff, head, "--", *_icase(specs))
        if out is None or live is None:
            continue
        got = set(p for p in out.decode("utf-8", "replace").split("\0") if p)
        for p in live.decode("utf-8", "replace").split("\0"):
            if not p or p in got:
                continue
            if p.lower() in own and _head_blob(workdir, p, own) == _blob(
                workdir, p, own
            ):
                continue  # only MindFlock's own entries differ
            got.add(p)
        for p in untracked:
            if p.lower() in own and _blob(workdir, p, own) == empty:
                continue  # MindFlock's own file, nothing of the tree in it
            got.add(p)
        changed += sorted(got)
        return sorted(set(changed)), files, ref
    return None, files, ""


def approval_text_now(provider, workdir: str) -> str:
    """The approval text for ``provider`` in ``workdir`` as the folder is now,
    uncommitted changes included: what :func:`guard_args` asks, and what
    ``setup_trust``'s release compares again."""
    specs = provider.tree_config()
    known = specs is not None
    files: Dict[str, str] = {}
    if known and workdir and os.path.isdir(workdir):
        _changed, files, _against = config_changes(
            workdir, specs or (), base_refs(workdir), _own_files(provider)
        )
    name = str(getattr(provider, "name", "") or _label(provider))
    return approval_text(name, workdir, files, known, _own_files(provider))


def _digest_now(provider, workdir: str) -> str:
    """The digest of :func:`approval_text_now`."""
    from backend.web.core import setup_trust as _trust

    return _trust.text_hash(_trust.KIND_AGENT, approval_text_now(provider, workdir))


def _own_files(provider) -> List[str]:
    try:
        return [str(p).lower() for p in provider.tree_own_files() or () if p]
    except Exception:  # noqa: BLE001
        return []


def approval_text(
    cli: str,
    workdir: str,
    files: Dict[str, str],
    known: bool,
    own: Sequence[str] = (),
) -> str:
    """The exact text a person approves: the CLI, and every configuration
    file of it in the folder with an id of its content as the CLI would
    read it (a changed file is a new text). When there are any, or the CLI's
    files aren't known to MindFlock, the whole folder's content is in it too
    (:func:`backend.worktree_prepare.tree_id`)."""
    lines = ["start %s in this folder" % cli]
    if known:
        if files:
            lines.append("with these configuration files from the folder:")
            lines += ["  %s %s" % (p, files[p]) for p in sorted(files)]
        else:
            lines.append("with none of its configuration files in the folder")
    else:
        lines.append("MindFlock doesn't know which files of the folder it loads")
    if files or not known:
        # What a configuration starts is in the folder too, so the approval is
        # for exactly this content of it.
        from backend.worktree_prepare import tree_id

        # MindFlock's own hooks file is in ``files`` without its entries.
        tid = (tree_id(workdir, own) if workdir else "") or (
            "couldn't be read (%s)" % uuid.uuid4().hex
        )
        lines.append("folder content: tree %s" % tid)
    return "\n".join(lines)


def _sentence(label: str, why: str, changed: Optional[List[str]], known: bool) -> str:
    if not known:
        reason = "MindFlock doesn't know which files in a folder %s runs" % label
    elif changed is None:
        reason = (
            "MindFlock couldn't compare %s's configuration files with the base "
            "branch" % label
        )
    elif not changed:
        reason = (
            "the folder has configuration files %s runs by itself, and what they "
            "start may be the folder's own code" % label
        )
    else:
        shown = ", ".join(changed[:4]) + (
            " and %d more" % (len(changed) - 4) if len(changed) > 4 else ""
        )
        reason = "it changes %s, which %s runs by itself" % (shown, label)
    return (
        "%s waits for your approval before it starts in this folder because "
        "%s, and %s; nothing of the folder has run." % (label, why, reason)
    )


# --------------------------------------------------------------- the decision


def _label(provider) -> str:
    try:
        cfg = getattr(provider, "cfg", None)
        lab = str(getattr(cfg, "label", "") or "")
        return lab or str(getattr(provider, "name", "") or "the agent").capitalize()
    except Exception:  # noqa: BLE001
        return "The agent"


#: How long :func:`untrusted` answers from memory for the frequent askers
#: (the hook re-pin tick, the trust-question poll); a launch always asks
#: fresh.
CACHE_S = 15.0
_CACHE: Dict[tuple, Tuple[float, str]] = {}


def _made_by_us(workdir: str) -> bool:
    """A worktree or a workspace MindFlock made (where someone else's pull
    request would be), not the person's own checkout."""
    from backend.web.core import setup_trust as _trust

    return bool(workdir) and (
        os.path.exists(os.path.join(workdir, ".git"))
        and not _trust._persons_checkout(workdir)
        or os.path.isfile(os.path.join(workdir, ".mindflock_launch.sh"))
    )


def untrusted(
    title: str = "",
    tmux_name: str = "",
    workdir: str = "",
    bases=(),
    *,
    fresh: bool = False,
    rev: str = "HEAD",
    note: bool = False,
) -> str:
    """:func:`backend.web.core.setup_trust.tree_untrusted` ("" when the web
    layer isn't installed: nothing marks trees then)."""
    import time

    key = (title, tmux_name, workdir, tuple(bases), rev)
    now = time.monotonic()
    if not fresh:
        with _LOCK:
            hit = _CACHE.get(key)
        if hit and now - hit[0] < CACHE_S:
            return hit[1]
    try:
        from backend.web.core import setup_trust as _trust
    except Exception as err:  # noqa: BLE001
        from backend.git_quiet import engine_only

        if engine_only(err):
            return ""
        return "MindFlock couldn't check whose code it is (%s)" % err
    why = _trust.tree_untrusted(
        title, tmux_name, workdir, bases=bases, rev=rev, note=note
    )
    if not why and (rev != "HEAD" or _made_by_us(workdir)):
        # The record of marks was lost: a folder older than that, or built on
        # one, may be anyone's.
        why = _trust.marks_doubt(title, workdir, rev=rev)
    elif not why:
        _trust.note_older(workdir)
    with _LOCK:
        if len(_CACHE) > 512:
            _CACHE.clear()
        _CACHE[key] = (now, why)
    return why


def is_commit(folder: str, rev: str) -> bool:
    """Whether ``rev`` names a commit in ``folder``'s repository."""
    cp = subprocess.run(
        ["git", "-C", folder, "rev-parse", "--verify", "--quiet", rev + "^{commit}"],
        env=_gitutil.safe_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    return cp.returncode == 0


def untrusted_at(folder: str, title: str = "", *, fresh: bool = False) -> tuple:
    """``(why, root)``: :func:`untrusted` for any ``folder``, not only a
    session's own: a folder inside someone else's tree is part of it. ``root``
    is the tree that answered (the outermost), ``("", folder)`` when none
    does."""
    why, root = untrusted(title=title, workdir=folder, fresh=fresh), folder
    real = os.path.realpath(folder)
    while True:
        if real != folder and os.path.exists(os.path.join(real, ".git")):
            up = untrusted(workdir=real, fresh=fresh)
            if up:
                why, root = up, real
        parent = os.path.dirname(real)
        if parent == real:
            return why, root
        real = parent


def guard_args(
    provider,
    *,
    title: str = "",
    tmux_name: str = "",
    workdir: str = "",
    base_branch: str = "",
) -> tuple:
    """argv tokens this launch must carry so the CLI runs nothing of an
    untrusted tree, and the launch's state (:func:`read_state`) — see the
    module doc. ``()`` and no state for the person's own work. Fails closed:
    for an untrusted tree, anything that goes wrong holds the launch.

    ``base_branch`` (the session's own) is accepted and not used: the
    comparison trusts only :func:`base_refs`."""
    if not tmux_name:
        return ()
    bases = base_refs(workdir)
    why = untrusted(title, tmux_name, workdir, bases, fresh=True, note=True)
    if not why:
        _clear(tmux_name)
        return ()
    _note_head(title, workdir)
    meta = {
        "workdir": os.path.realpath(workdir) if workdir else "",
        "program": str(getattr(provider, "name", "") or ""),
        "title": title,
    }
    try:
        off = provider.tree_config_off_args(tmux_name)
        if off is not None:
            off = tuple(str(a) for a in off)
            # The state the launch line is checked against (refusal): only a
            # line that carries these tokens may run.
            _write(tmux_name, OFF, meta=dict(meta, need=list(off)))
            if workdir:
                provider.prepare_tree_off(workdir, tmux_name)
            return off
        specs = provider.tree_config()
        known = specs is not None
        changed: Optional[List[str]] = None
        files: Dict[str, str] = {}
        if known and workdir and os.path.isdir(workdir):
            changed, files, _against = config_changes(
                workdir, specs or (), bases, _own_files(provider)
            )
            if changed == [] and not files:
                _write(tmux_name, SAME, meta=meta)
                return ()
        label = _label(provider)
        text = approval_text(
            str(getattr(provider, "name", "") or label),
            workdir,
            files,
            known,
            _own_files(provider),
        )
        from backend.web.core import setup_trust as _trust

        digest = _trust.text_hash(_trust.KIND_AGENT, text)
        state, was = read_state(tmux_name)
        if state == APPROVED and was == digest:
            return ()
        asked = _folder_question_only(_trust, title, tmux_name, workdir)
        if asked is not None:
            # The folder's one question is open ("is the code in it yours?",
            # a lost record or the upgrade's mark): it is the only card the
            # person sees, and its answer releases this launch
            # (folder_answered). No agent card beside it.
            _write(tmux_name, HOLD, digest, meta=dict(meta, folder=asked.get("folder")))
            return ()
        if state == DECLINED and was == digest:
            return ()  # declined as it is: stays unstarted, asks nothing new
        _write(tmux_name, HOLD, digest, meta=meta)
        req = _trust.gate(
            _trust.KIND_AGENT,
            text,
            workdir,
            title=title,
            wt_path=workdir,
            why=_sentence(label, why, changed, known),
            extra={"hold": state_path(tmux_name), "program": provider.name},
        )
        if req is None:
            _write(tmux_name, APPROVED, digest, meta=meta)
        return ()
    except Exception as err:  # noqa: BLE001 — fail closed
        _logger.warning("tree guard: %s held (%s)", tmux_name, err)
        _write(tmux_name, HOLD, meta=meta)
        return ()


def _note_head(title: str, workdir: str) -> None:
    """The marked session ``title`` launches on a commit none of its marked
    commits is an ancestor of (its branch was reset or force-pushed in the
    folder): that commit is marked too, so a child, a branch or a checkout
    made from the folder now keeps the mark. Commits built on a marked one
    are known already and are not added. Best-effort."""
    if not title or not workdir:
        return
    try:
        from backend.web.core import setup_trust as _trust

        rec = (_trust._read().get("untrusted") or {}).get(title)
        if not isinstance(rec, dict):
            return
        head = (_git(workdir, "rev-parse", "--verify", "-q", "HEAD") or "").strip()
        if not head:
            return
        known = [rec.get("sha")] + list(rec.get("shas_before") or [])
        known = [str(x) for x in known if x]
        if not known or head in known:
            # No commit to compare with (the upgrade's mark names folders
            # only): marking again would turn it into a mark of its own.
            return
        for sha in known:
            cp = subprocess.run(
                ["git", "-C", workdir, "merge-base", "--is-ancestor", sha, head],
                env=_gitutil.safe_env(),
                capture_output=True,
                timeout=20,
                stdin=subprocess.DEVNULL,
            )
            if cp.returncode == 0:
                return
        _trust.mark_untrusted(title, str(rec.get("why") or ""), sha=head)
    except Exception as err:  # noqa: BLE001 — the folder's own mark still holds
        _logger.warning("tree guard: couldn't note %s's commit (%s)", title, err)


def _folder_question_only(trust, title, tmux_name, workdir) -> Optional[dict]:
    """The folder's open question when it ALONE holds this launch: a lost
    record or the upgrade's mark, nothing a real mark says (a pull request by
    someone else keeps its agent question). None otherwise."""
    if not workdir:
        return None
    asked = trust.folder_request(workdir)
    if asked is None:
        return None
    real = trust.tree_untrusted(
        title, tmux_name, workdir, bases=base_refs(workdir), skip_upgrade=True
    )
    return None if real else asked


def folder_answered(folder: str, yes: bool) -> List[str]:
    """The person answered the folder question for ``folder``
    (``setup_trust`` kind ``folder``). Each launch held waiting on it
    (:func:`guard_args` deferred to that question) is decided now, and the
    held sessions' tmux names come back.

    ``yes``: the folder is read again. When nothing marks it any more the
    held launch starts (``approved``: the line waiting on the state file
    goes on, and MindFlock's hooks go in). When something else still marks
    it (a pull request's commit, say), the usual agent question is raised
    for that reason instead. ``no``: the launch stays unstarted
    (``declined``); the next launch asks again. Never raises."""
    want = os.path.realpath(folder) if folder else ""
    out: List[str] = []
    for name in _decided_in(want):
        state, held = read_state(name)
        meta = read_meta(name)
        # A yes also starts one an earlier no declined.
        if state not in ((HOLD, DECLINED) if yes else (HOLD,)) or (
            meta.get("folder") != want
        ):
            continue
        try:
            if not yes:
                _write(name, DECLINED, held)
                out.append(name)
                continue
            from backend import providers as _providers

            prov = _providers.resolve(str(meta.get("program") or ""))
            title = str(meta.get("title") or "")
            if untrusted(title, name, want, base_refs(want), fresh=True):
                guard_args(prov, title=title, tmux_name=name, workdir=want)
                continue
            _write(name, APPROVED, held)
            out.append(name)
            try:
                prov.install_activity_hooks(want, name)
            except Exception as err:  # noqa: BLE001 — hooks are best-effort
                _logger.warning("tree guard: %s hooks not installed (%s)", name, err)
        except Exception as err:  # noqa: BLE001 — stays held
            _logger.warning("tree guard: %s not released (%s)", name, err)
    return out


def forget(tmux_name: str) -> None:
    """The session is gone for good: its decision goes too."""
    if tmux_name:
        path = own_settings_path(tmux_name)
        _clear(tmux_name)
        try:
            os.unlink(path)
        except OSError:
            pass


def own_settings_path(tmux_name: str) -> str:
    """Where a CLI that takes a settings file outside the tree (Claude
    Code's ``--settings``) gets MindFlock's own hooks for a session of an
    untrusted tree: ``<state dir>/settings/<tmux name>.json`` ("" when the
    name isn't one)."""
    if not state_path(tmux_name):
        return ""
    try:
        return os.path.join(state_dir(), "settings", tmux_name + ".json")
    except Exception:  # noqa: BLE001
        return ""


def _decided_in(workdir: str) -> List[str]:
    """The sessions a launch decided for (any state) in the folder
    ``workdir``."""
    want = os.path.realpath(workdir) if workdir else ""
    if not want:
        return []
    names = set()
    with _LOCK:
        names.update(_STATE)
    try:
        names.update(
            n for n in os.listdir(state_dir()) if os.path.isfile(state_path(n) or "")
        )
    except (OSError, ValueError):
        pass
    return [
        n
        for n in sorted(names)
        if read_state(n)[0] and read_meta(n).get("workdir") == want
    ]


def own_settings_for(workdir: str) -> str:
    """:func:`own_settings_path` of a session decided :data:`OFF` in
    ``workdir`` with such a file, or "" (the red-zone monitor asks which
    hooks file a session's CLI reads)."""
    for name in _decided_in(workdir):
        if read_state(name)[0] != OFF:
            continue
        path = own_settings_path(name)
        if path and os.path.isfile(path):
            return path
    return ""


def launch_root() -> str:
    """``<state dir>/launch``: where the launchers of untrusted trees live."""
    return os.path.join(state_dir(), "launch")


def launch_home(workdir: str) -> str:
    """Where MindFlock keeps the launcher, the seed prompt and the
    first-launch marker of a session in ``workdir`` when the folder holds
    code nobody here vouched for: ``<state dir>/launch/<folder key>``,
    outside it, so nothing the folder holds or a pull brings can stand in
    for them. "" for the person's own folder (they stay in it)."""
    if not workdir:
        return ""
    real = os.path.realpath(workdir)
    if not (_decided_in(real) or untrusted(workdir=real)):
        return ""
    path = launch_path(real)
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def launch_path(workdir: str) -> str:
    """The path :func:`launch_home` uses for ``workdir``, made or not."""
    real = os.path.realpath(workdir)
    key = hashlib.sha1(real.encode("utf-8", "replace")).hexdigest()[:20]
    return os.path.join(launch_root(), key)


def _link_on_the_way(workdir: str, rel: str) -> bool:
    """Whether ``rel`` under ``workdir``, or a folder between them, is a
    link (a write there would land wherever it points)."""
    cur = os.path.abspath(workdir)
    for part in [p for p in str(rel).replace("\\", "/").split("/") if p]:
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            return True
    return False


def may_write_hooks(workdir: str, tmux_name: str, rel: str) -> bool:
    """Whether MindFlock may write its hooks file ``rel`` into ``workdir``
    for the session ``tmux_name`` now. Always for the person's own folder.
    For one nobody vouched for: not while its launch is held, declined or
    failed (:func:`release` installs them on approval), and never through
    a link (a linked ``.codex`` folder would take the write)."""
    state, _digest = read_state(tmux_name) if tmux_name else ("", "")
    if state in (HOLD, DECLINED, FAILED):
        return False
    if not state and not untrusted(tmux_name=tmux_name, workdir=workdir):
        return True
    return not _link_on_the_way(workdir, rel)


def git_prefix(tmux_name: str = "", title: str = "", workdir: str = "") -> str:
    """Shell text in front of a session's command, or a terminal's shell,
    in a tree nobody here vouched for: git's hooks are off for all of it
    (:mod:`backend.git_quiet`), so an agent's or a prompt's plain ``git
    status`` can't run a hook the tree brings. "" for the person's own work."""
    if not (tmux_name and read_state(tmux_name)[0]) and not untrusted(
        title, tmux_name, workdir
    ):
        return ""
    from backend.git_quiet import SHELL_PREFIX

    return SHELL_PREFIX


def no_hooks_args(workdir: str, title: str = "", rev: str = "HEAD") -> tuple:
    """``-c core.hooksPath=<null device>`` for a git command MindFlock runs in
    (or that checks out ``rev`` from) a tree nobody here vouched for, whose
    hooks could be the tree's own scripts; ``()`` for the person's own work."""
    if not untrusted(title=title, workdir=workdir, rev=rev, fresh=True):
        return ()
    return ("-c", "core.hooksPath=" + os.devnull)


def may_answer_trust(title: str = "", tmux_name: str = "", workdir: str = "") -> bool:
    """Whether MindFlock may answer the agent's folder-trust / new-MCP-server
    question for this session by itself: always for the person's own work;
    for an untrusted tree only when its launch switched the tree's
    configuration off, found it the base branch's, or a person approved it.
    A session no launch decided for is not answered (a person can)."""
    state, _digest = read_state(tmux_name) if tmux_name else ("", "")
    if state:
        return state in MAY_START
    return not untrusted(title, tmux_name, workdir)
