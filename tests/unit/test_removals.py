"""The cleanup's one door: every removal or kill of the leftover cleanup goes
through ``backend/web/core/removals.py`` (which logs each with its reason).

The lock (:func:`test_the_cleanup_removes_only_through_its_door`) reads the
cleanup's modules, server.py's cleanup routes and the helpers they reach
(``worktree_gc_driver.sweep_general`` → ``general.SweepGeneralFolders``,
``_tidy`` → ``workspaces._prune_empty_worktree_dirs``) and fails on any
removal or kill in the ordinary spellings (:func:`_direct`) anywhere else.
Exotic spellings are not chased."""

from __future__ import annotations

import ast
import os
import re
import shutil
import signal
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

#: The leftover cleanup: whole modules.
CLEANUP = (
    "backend/web/core/finished_tidy.py",
    "backend/web/core/finished_tidy_driver.py",
    "backend/web/core/kept_work.py",
    "backend/web/core/worktree_gc.py",
    "backend/web/core/worktree_gc_driver.py",
    "backend/web/core/worktree_reclaim.py",
    "backend/web/core/disk_ledger.py",
    "backend/web/core/session_reap.py",
    "backend/web/core/session_teardown.py",
    "backend/web/core/branch_tidy.py",
    "backend/web/core/work_pin.py",
    "backend/web/core/marker_sweep.py",
    "backend/web/core/kept_elsewhere.py",
)
#: The cleanup's functions in other modules: (file, function).
FUNCTIONS = (
    ("backend/session/general.py", "SweepGeneralFolders"),
    ("backend/web/core/workspaces.py", "_prune_empty_worktree_dirs"),
    ("backend/web/core/sleep.py", "_reap"),
)
#: server.py routes whose path names the cleanup.
ROUTE_WORDS = (
    "leftover",
    "kept-work",
    "disk-cleanup",
    "worktree-gc",
    "tidy",
    "cleanup",
)

DOOR = "backend/web/core/removals.py"

# ------------------------------------------------------------- the spellings
_CALLS = {
    "rmtree",
    "unlink",
    "rmdir",
    "removedirs",
    "kill",
    "killpg",
    "send_signal",
    "terminate",
    "truncate",
}
_MOD_CALLS = {("os", "remove"), ("os", "replace"), ("shutil", "move"), ("os", "rename")}
_BARE = _CALLS | {"remove"}
_SHELL_KILL = {"rm", "kill", "pkill", "killall", "rmdir", "unlink", "shred", "trash"}
_GIT_FLAGS = {
    "clean": None,  # any form
    "restore": None,
    "prune": None,
    "reflog": {"expire", "delete"},
    "gc": "prune",
    "branch": {"-d", "-D", "--delete", "-f", "--force", "-m", "-M"},
    "tag": {"-d", "--delete"},
    "push": {"-d", "--delete", "-f", "--force"},
    "update-ref": {"-d", "--delete"},
    "worktree": {"remove", "prune"},
    "stash": {"drop", "clear"},
    "checkout": {"-f", "--force", "--", "."},
    "reset": {"--hard", "--merge", "--keep"},
}


def _strings(node: ast.AST) -> list:
    """The string constants of a call's arguments, lists and tuples opened;
    a name or attribute counts as ``?`` (a value not known here)."""
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            out.append(n.value)
        elif isinstance(n, (ast.Name, ast.Attribute)) and not isinstance(
            getattr(n, "ctx", None), ast.Store
        ):
            out.append("?")
    return out


def _git_hit(tokens: list) -> bool:
    words = [t for t in tokens if t != "?"]
    for i, w in enumerate(words):
        rule = _GIT_FLAGS.get(w)
        if w not in _GIT_FLAGS:
            continue
        rest = tokens[tokens.index(w) + 1 :]
        if rule is None:
            return True
        if isinstance(rule, str):
            if any(rule in t for t in rest):
                return True
            continue
        if any(t in rule or t.startswith("--prune") for t in rest):
            return True
        if w in ("reset", "checkout") and "?" in rest:
            return True  # a flag in a constant: can't tell, so it counts
        if w == "push" and any(t.startswith(":") for t in rest):
            return True
    return False


def _shell_hit(text: str) -> bool:
    for part in re.split(r"&&|\|\||;|\|", text):
        toks = part.split()
        if not toks:
            continue
        if os.path.basename(toks[0]) in _SHELL_KILL:
            return True
        if toks[0] == "git" and _git_hit(toks[1:]):
            return True
    return False


def _name(f: ast.AST) -> str:
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return ""


def _direct(node: ast.AST) -> str:
    """What removal or kill ``node`` is ("" = none): a call of a removing
    function (``os.unlink``, ``shutil.rmtree``, ``Path.unlink``, ``os.kill``,
    ``proc.terminate``, ``os.replace``, ``shutil.move``, ``os.truncate``, a
    bare ``remove``/``kill``…), such a function passed as a value, a command
    list or shell string that runs ``rm``/``kill``/``pkill``, or a git
    command that deletes (clean, checkout -f/--, restore, reflog expire, gc
    --prune, branch -d/-D/-f, tag -d, push --delete, reset --hard,
    update-ref -d, worktree remove/prune, stash drop/clear)."""
    if isinstance(node, ast.Call):
        f = node.func
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            if (f.value.id, f.attr) in _MOD_CALLS:
                return "%s.%s" % (f.value.id, f.attr)
        name = _name(f)
        args = node.args
        if (
            name == "kill"
            and len(args) == 2
            and isinstance(args[1], ast.Constant)
            and args[1].value == 0
        ):
            return ""  # signal 0: "is it alive?", nothing is sent
        if isinstance(f, ast.Attribute) and name in _CALLS:
            return name
        if isinstance(f, ast.Name) and name in _BARE:
            return name
        for a in list(node.args) + [k.value for k in node.keywords]:
            if isinstance(a, ast.Attribute) and isinstance(a.value, ast.Name):
                if a.attr in _BARE or (a.value.id, a.attr) in _MOD_CALLS:
                    return "%s passed" % a.attr
        toks = _strings(ast.Tuple(elts=list(node.args), ctx=ast.Load()))
        first = next((t for t in toks if t != "?"), "")
        if first and os.path.basename(first) in _SHELL_KILL and first == toks[0]:
            return "runs %s" % first
        shell = name in (
            "system",
            "popen",
            "Popen",
            "run",
            "call",
            "check_call",
            "check_output",
        ) or any(k.arg == "shell" for k in node.keywords)
        for t in toks if shell else ():
            if " " in t and _shell_hit(t):
                return "shell: %s" % t
        gitish = "git" in name.lower() or "git" in toks[:2]
        if gitish and _git_hit([t for t in toks if t != "git"]):
            return "git %s" % " ".join(t for t in toks if t != "?")[:60]
    if isinstance(node, (ast.List, ast.Tuple)):
        toks = _strings(node)
        if toks and os.path.basename(toks[0]) in _SHELL_KILL:
            return "runs %s" % toks[0]
        if toks[:1] == ["git"] and _git_hit(toks[1:]):
            return "git %s" % " ".join(toks)[:60]
    return ""


def _through_door(n: ast.AST) -> bool:
    f = getattr(n, "func", None)
    return (
        isinstance(f, ast.Attribute)
        and isinstance(f.value, ast.Name)
        and f.value.id == "removals"
    )


def _hits(tree: ast.AST) -> list:
    """Every removal in ``tree`` but a call of the door (``removals.…``)
    and what is inside it."""
    inside = set()
    for n in ast.walk(tree):
        if _through_door(n):
            inside |= {id(m) for m in ast.walk(n)}
    return [
        (getattr(n, "lineno", 0), what)
        for n in ast.walk(tree)
        if id(n) not in inside
        and isinstance(n, (ast.Call, ast.List, ast.Tuple))
        and (what := _direct(n))
    ]


def _routes(tree: ast.Module) -> list:
    out = []
    for n in tree.body:
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for d in n.decorator_list:
            if (
                isinstance(d, ast.Call)
                and d.args
                and isinstance(d.args[0], ast.Constant)
            ):
                path = str(d.args[0].value)
                if any(w in path for w in ROUTE_WORDS):
                    out.append(n)
    return out


def _func(tree: ast.Module, name: str) -> ast.AST:
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name:
            return n
    raise AssertionError("no function %s" % name)


def _parse(rel: str) -> ast.Module:
    return ast.parse((ROOT / rel).read_text(encoding="utf-8"), rel)


def test_the_cleanup_removes_only_through_its_door():
    found = []
    for rel in CLEANUP:
        found += ["%s:%d %s" % (rel, ln, w) for ln, w in _hits(_parse(rel))]
    for rel, fn in FUNCTIONS:
        found += ["%s:%d %s" % (rel, ln, w) for ln, w in _hits(_func(_parse(rel), fn))]
    server = _parse("backend/web/server.py")
    routes = _routes(server)
    assert len(routes) >= 5, [r.name for r in routes]
    for r in routes:
        found += ["server.py:%d %s (%s)" % (ln, w, r.name) for ln, w in _hits(r)]
    assert not found, "removals outside core/removals.py:\n  " + "\n  ".join(found)


def test_the_cleanup_driver_reaches_the_door_for_general_and_tidy():
    """sweep_general and _tidy remove through helpers in other modules: the
    lock reads those helpers too (FUNCTIONS), and they use the door
    (sweep_general: may_go's pass for an empty folder, then away)."""
    gen = ast.unparse(
        _func(_parse("backend/session/general.py"), "SweepGeneralFolders")
    )
    assert "finished_tidy.may_go(" in gen and "removals.away(" in gen
    pr = ast.unparse(
        _func(_parse("backend/web/core/workspaces.py"), "_prune_empty_worktree_dirs")
    )
    assert "removals.remove(" in pr and "empty_only=True" in pr


#: Each removes or ends something; the lock must see every one.
SPELLINGS = {
    "rmtree": "shutil.rmtree(p)",
    "unlink": "os.unlink(p)",
    "Path.unlink": "Path(p).unlink()",
    "rmdir": "os.rmdir(p)",
    "os.remove": "os.remove(p)",
    "kill": "os.kill(pid, 9)",
    "killpg": "os.killpg(g, 9)",
    "send_signal": "proc.send_signal(9)",
    "rm through a subprocess": 'subprocess.run(["rm", "-rf", path])',
    "git through a shell string": 'subprocess.run("git reset --hard && git clean -fdx", shell=True)',
    "clean --force": 'git(repo, "clean", "--force", "-d")',
    "checkout -f": 'git(path, "checkout", "-f", "HEAD")',
    "checkout -- .": 'git(path, "checkout", "--", ".")',
    "restore": 'git(path, "restore", "--worktree", ".")',
    "reflog expire": 'git(repo, "reflog", "expire", "--expire=now", "--all")',
    "gc --prune=now": 'git(repo, "gc", "--prune=now")',
    "branch -D": 'gc._git(repo, "branch", "-D", b)',
    "branch --delete": 'git(repo, "branch", "--delete", "--force", b)',
    "branch -f": 'git(repo, "branch", "-f", b, "main")',
    "tag -d": 'git(repo, "tag", "-d", t)',
    "push --delete": 'git(repo, "push", "origin", "--delete", b)',
    "reset --hard": 'subprocess.run(["git", "-C", p, "reset", "--hard"])',
    "the flag in a constant": 'git(path, "reset", HARD)',
    "update-ref -d": '_git(repo, "update-ref", "-d", ref)',
    "worktree remove": '_git(repo, "worktree", "remove", "--force", p)',
    "worktree prune": 'run_git(["worktree", "prune"], cwd=repo)',
    "stash drop": 'git(p, "stash", "drop")',
    "os.replace over a file": "os.replace(tmp, persons_file)",
    "shutil.move over a file": "shutil.move(src, persons_file)",
    "truncate": "os.truncate(persons_file, 0)",
    "remove imported bare": "remove(persons_file)",
    "unlink passed, not called": "list(map(os.unlink, paths))",
    "kill through a subprocess": 'subprocess.run(["kill", "-9", str(pid)])',
    "pkill": 'subprocess.run(["pkill", "-f", pattern])',
    "psutil": "psutil.Process(pid).terminate()",
    "kill imported bare": "kill(pid, signal.SIGTERM)",
    "os.system": 'os.system("rm -rf " + p)',
}

#: Ordinary code the lock must not take for a removal.
NOT = (
    "items.remove(x)",
    's.replace("a", "b")',
    'git(repo, "status", "--porcelain")',
    'git(repo, "update-ref", ref, head)',
    'git(repo, "worktree", "list", "--porcelain")',
    'git(repo, "branch", "--show-current")',
    'git(repo, "checkout", "-q", "main")',
    'git(repo, "reset", "-q", "--", "a.txt")',
    "os.kill(pid, 0)",
    '_warn("kill error for %s: %v", t, err)',
    'removals.git(repo, ["update-ref", "-d", ref], "why")',
)


@pytest.mark.parametrize("what", sorted(SPELLINGS))
def test_the_lock_sees_each_spelling(what):
    assert _hits(ast.parse(SPELLINGS[what])), SPELLINGS[what]


@pytest.mark.parametrize("src", NOT)
def test_the_lock_leaves_ordinary_code(src):
    assert not _hits(ast.parse(src)), src


# ------------------------------------------------------------- the door itself
@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    return h


def _log(home) -> str:
    p = home / "logs" / "removals.log"
    return p.read_text() if p.exists() else ""


def test_remove_logs_what_and_why(home, tmp_path):
    from backend.web.core import removals

    d = tmp_path / "d"
    (d / "x").mkdir(parents=True)
    (d / "x" / "f").write_text("f")
    assert removals.remove(str(d), "a test folder") == ""
    assert not d.exists()
    log = _log(home)
    assert "remove" in log and str(d) in log and "a test folder" in log


def test_remove_empty_only_keeps_a_folder_with_anything_in_it(home, tmp_path):
    from backend.web.core import removals

    d = tmp_path / "d"
    d.mkdir()
    (d / "f").write_text("mine")
    assert removals.remove(str(d), "only if empty", empty_only=True)
    assert (d / "f").read_text() == "mine"


def test_remove_aside_moves_and_never_deletes(home, tmp_path):
    from backend.web.core import removals

    d = tmp_path / "d"
    d.mkdir()
    (d / "f").write_text("mine")
    dest = tmp_path / "kept"
    assert removals.remove(str(d), "set aside", aside=str(dest)) == ""
    assert (dest / "f").read_text() == "mine"
    other = tmp_path / "e"
    other.mkdir()
    assert removals.remove(str(other), "set aside", aside=str(dest))  # taken
    assert other.is_dir() and (dest / "f").read_text() == "mine"


def test_remove_never_follows_a_symlink(home, tmp_path):
    from backend.web.core import removals

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "f").write_text("keep")
    d = tmp_path / "d"
    d.mkdir()
    (d / "link").symlink_to(outside)
    assert removals.remove(str(d), "a folder with a link in it") == ""
    assert (outside / "f").read_text() == "keep"


def test_forget_only_a_registration_whose_folder_is_gone(home, tmp_path):
    from backend.web.core import removals

    repo = tmp_path / "repo"
    repo.mkdir()
    run = lambda *a, cwd=repo: subprocess.run(
        ["git", "-C", str(cwd), *a], capture_output=True, text=True, check=True
    )
    run("init", "-q", "-b", "main")
    run(
        "-c",
        "user.email=t@x",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "a",
    )
    wt = tmp_path / "wt"
    run("worktree", "add", "-q", "-b", "b", str(wt))
    assert removals.forget(str(repo), str(wt), "test") is False  # it is there
    assert str(wt) in run("worktree", "list").stdout
    # The caller removed the folder itself (removals.remove would move it to
    # the holding folder, and git would be told where it went).
    shutil.rmtree(str(wt))
    assert removals.forget(str(repo), str(wt), "test") is True
    assert str(wt) not in run("worktree", "list").stdout


def test_end_signals_and_logs(home):
    from backend.web.core import removals

    p = subprocess.Popen(["sleep", "30"])
    try:
        assert removals.end(p.pid, signal.SIGTERM, "a test process")
        p.wait(timeout=10)
        assert "a test process" in _log(home)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


# ------------------------------------------------- never the real tmux server
#: The leftover tests that start a scratch tmux server.
SCRATCH_TMUX_TESTS = (
    "tests/unit/test_session_reap.py",
    "tests/unit/test_judge_leftovers.py",
    "tests/unit/test_judge_leftovers2.py",
)


def _clean_env(**extra):
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("TMUX", "TMUX_PANE", "TMUX_TMPDIR")
    }
    env.update(extra)
    return env


def test_a_scratch_server_never_keeps_an_inherited_tmux_socket(tmp_path):
    """A scratch copy (its own TMUX_TMPDIR) started inside a real pane
    inherits $TMUX, which beats TMUX_TMPDIR: kept, every kill-session of its
    cleanup would reach the real server. Dropped, whatever socket it names."""
    from backend.web.core import session_reap as sr

    real = "/private/tmp/tmux-%d/default" % os.getuid()
    for inherited in (real, str(tmp_path / "other" / "sock")):
        env = {
            "TMUX": inherited + ",4242,0",
            "TMUX_PANE": "%3",
            "TMUX_TMPDIR": str(tmp_path),
        }
        assert sr.leave_pane_env(env) == "dropped"
        assert "TMUX" not in env and "TMUX_PANE" not in env


@pytest.mark.skipif(not __import__("shutil").which("tmux"), reason="needs tmux")
def test_after_the_start_a_scratch_cleanup_cannot_reach_the_other_server(tmp_path):
    """Two scratch servers (never the real one): A stands in for the real
    server the copy was typed in ($TMUX names it), B's folder is the copy's
    TMUX_TMPDIR. After leave_pane_env, a bare tmux command (as the engine's
    kill-session is) sees B's server, never A's session."""
    import shutil
    import tempfile
    from pathlib import Path as _P

    from backend.web.core import session_reap as sr

    base = _P(
        tempfile.mkdtemp(prefix="mfsk", dir="/private/tmp")
    )  # a socket path is short
    a_sock = str(base / "a.sock")
    b_dir = base / "b"
    b_dir.mkdir()
    tmux_a = ["tmux", "-S", a_sock]
    subprocess.run(
        tmux_a + ["new-session", "-d", "-s", "real-work"], env=_clean_env(), check=True
    )
    try:
        pid = subprocess.run(
            tmux_a + ["display", "-p", "#{pid}"],
            env=_clean_env(),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        env = _clean_env(
            TMUX="%s,%s,0" % (a_sock, pid), TMUX_PANE="%0", TMUX_TMPDIR=str(b_dir)
        )
        sr.leave_pane_env(env)
        seen = subprocess.run(
            ["tmux", "has-session", "-t", "=real-work"],
            env=env,
            capture_output=True,
            text=True,
        )
        assert (
            seen.returncode != 0
        ), "a bare tmux command still reaches the other server"
        assert (
            subprocess.run(
                tmux_a + ["has-session", "-t", "=real-work"], env=_clean_env()
            ).returncode
            == 0
        )
    finally:
        subprocess.run(tmux_a + ["kill-server"], env=_clean_env(), capture_output=True)
        shutil.rmtree(base, ignore_errors=True)


def test_no_cleanup_path_kills_a_tmux_server():
    """The cleanup ends sessions by name (the engine's kill-session), never a
    whole server."""
    found = []
    for rel in CLEANUP + ("backend/web/core/sleep.py", "backend/web/core/removals.py"):
        for n in ast.walk(_parse(rel)):
            if isinstance(n, ast.Constant) and n.value == "kill-server":
                found.append("%s:%d" % (rel, n.lineno))
    assert not found, found


def test_the_leftover_tests_scratch_tmux_is_its_own():
    """Every tmux command the leftover tests run names its scratch socket
    (-S) with $TMUX and $TMUX_PANE taken out of its environment."""
    bad = []
    for rel in SCRATCH_TMUX_TESTS:
        src = (ROOT / rel).read_text(encoding="utf-8")
        tree = ast.parse(src)
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.List)
                and n.elts
                and isinstance(n.elts[0], ast.Constant)
                and n.elts[0].value == "tmux"
            ):
                second = n.elts[1] if len(n.elts) > 1 else None
                if not (isinstance(second, ast.Constant) and second.value == "-S"):
                    bad.append("%s:%d" % (rel, n.lineno))
        if '"TMUX", "TMUX_PANE"' not in src and "'TMUX', 'TMUX_PANE'" not in src:
            bad.append("%s: $TMUX not taken out" % rel)
    assert not bad, bad


def test_slim_leaves_a_cache_that_is_a_checkout_or_cant_be_read_whole(tmp_path):
    """Judge 4's fault 1, its family: a ``.git`` at the cache folder's own
    top is a checkout too, and a folder inside that can't be read is "can't
    tell" for every door that asks worktree_gc.nested_checkout."""
    from backend.web.core import worktree_gc as gc

    top = tmp_path / "node_modules"
    (top / "pkg").mkdir(parents=True)
    assert gc.nested_checkout(str(top)) == ""
    (top / "pkg" / ".git").mkdir()
    assert gc.nested_checkout(str(top)) == str(top / "pkg")
    os.rmdir(top / "pkg" / ".git")
    shut = top / "shut"
    shut.mkdir()
    shut.chmod(0)
    try:
        assert gc.nested_checkout(str(top)) == "?"
    finally:
        shut.chmod(0o755)
    # 1.0 (after judge 8): no pass deletes anything inside a closed folder
    # that stays; slim is a no-op, so no cache is dropped at all.
    from backend.web.core import finished_tidy as ft

    assert ft.slim({"folder": str(top)}, None) == 0
    assert (top / "pkg").is_dir()


# ------------------------------------------- may_go: the one key to a worktree
#: The person's own presses: the only functions that may say
#: ``pressed_by_person=True``. 1.0 (after judge 12): only Disk cleanup's
#: Remove of one item, whose worktree is MOVED to the holding folder
#: (worktree_gc._remove → _hold). Nothing in the holding folder is deleted
#: (its Move to Trash moves it into the system's Trash). Put it away,
#: Delete, a Reopen's undo and a kept copy's delete all move by holding.put
#: and need no such word.
PRESSES = {
    ("backend/web/core/worktree_gc.py", "remove_one"),
}
#: Every door that removes a worktree (or a General folder) nobody asked to
#: remove, and asks finished_tidy.may_go for it.
ASKS_MAY_GO = {
    ("backend/web/core/finished_tidy.py", "_tidy_locked"),
    ("backend/web/core/worktree_gc.py", "collect"),
    ("backend/web/core/worktree_reclaim.py", "reclaim_for_branch"),
    ("backend/ticket_ingestion/pr_provisioner.py", "_free_leftover_worktree"),
    ("backend/session/general.py", "SweepGeneralFolders"),
    ("backend/ticket_ingestion/make_room.py", "make_room"),
    ("backend/ticket_ingestion/workspace_cleanup.py", "prune_stale_workspaces"),
}


def _backend_functions():
    for f in sorted((ROOT / "backend").rglob("*.py")):
        if "static" in f.parts:
            continue
        rel = str(f.relative_to(ROOT))
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield rel, fn


def test_only_a_persons_press_says_pressed_by_person():
    """A new door can't skip may_go by saying it was pressed: the literal
    is allowed only in the person's own presses."""
    said = set()
    for rel, fn in _backend_functions():
        for n in ast.walk(fn):
            if (
                isinstance(n, ast.keyword)
                and n.arg == "pressed_by_person"
                and isinstance(n.value, ast.Constant)
                and n.value.value is True
            ):
                said.add((rel, fn.name))
    assert said == PRESSES, sorted(said ^ PRESSES)
    # Disk cleanup's worktree removal moves the folder (its _remove refuses
    # a worktree unpressed, and holds a pressed one): no in-place remover.
    callers = {
        (rel, fn.name)
        for rel, fn in _backend_functions()
        if rel == "backend/web/core/worktree_gc.py"
        for n in ast.walk(fn)
        if isinstance(n, ast.Call)
        and (
            n.func.attr
            if isinstance(n.func, ast.Attribute)
            else getattr(n.func, "id", "")
        )
        == "_hold"
    }
    assert callers == {
        ("backend/web/core/worktree_gc.py", "_remove"),
        ("backend/web/core/worktree_gc.py", "_remove_folder"),
        ("backend/web/core/worktree_gc.py", "_remove_unchecked"),
    }, callers


def test_only_may_go_grants_a_pass_and_every_door_asks_it():
    granted, asks = set(), set()
    for rel, fn in _backend_functions():
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                name = (
                    n.func.attr
                    if isinstance(n.func, ast.Attribute)
                    else getattr(n.func, "id", "")
                )
                if name in ("grant", "Pass") and rel != "backend/web/core/removals.py":
                    granted.add((rel, fn.name))
                if name == "may_go":
                    asks.add((rel, fn.name))
    assert granted == {("backend/web/core/finished_tidy.py", "may_go")}, granted
    assert ASKS_MAY_GO <= asks, sorted(ASKS_MAY_GO - asks)


def test_the_door_refuses_a_worktree_without_a_pass_or_a_press(tmp_path):
    """At run time too: git's ``worktree remove`` is refused without the
    person's press, the removal of a linked worktree's folder MOVES it to
    the holding folder (judge 9: never deleted, whoever asks), and away()
    takes nothing but a pass."""
    from backend.web.core import holding
    import subprocess as sp

    from backend.web.core import removals

    repo = tmp_path / "r"
    repo.mkdir()
    for args in (
        ["init", "-q", "-b", "main"],
        ["config", "user.email", "t@t"],
        ["config", "user.name", "t"],
    ):
        sp.run(["git", "-C", str(repo), *args], check=True)
    (repo / "a").write_text("a\n")
    sp.run(["git", "-C", str(repo), "add", "-A"], check=True)
    sp.run(["git", "-C", str(repo), "commit", "-qm", "a"], check=True)
    wt = tmp_path / "wt"
    sp.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", "x", str(wt)],
        check=True,
    )

    cp = removals.git(str(repo), ["worktree", "remove", str(wt)], "a test")
    assert cp.returncode == 1 and cp.stderr == removals.NO_PASS
    assert wt.is_dir()
    assert removals.remove(str(wt), "a test") == ""
    rec = holding.find(str(wt))
    assert not wt.exists() and rec and os.path.isfile(os.path.join(rec["folder"], "a"))
    with pytest.raises(TypeError):
        removals.away("", "a test")  # a plain "" is no pass
    with pytest.raises(TypeError):
        removals.Pass(str(wt), str(repo), object())  # only grant() makes one
    # The press lets git's own worktree remove through the door, but a held
    # folder's note is locked by MindFlock (judge 13: git's gc never prunes
    # it while held), so git itself refuses and the folder stays.
    cp = removals.git(
        str(repo),
        ["worktree", "remove", rec["folder"]],
        "a test",
        pressed_by_person=True,
    )
    assert cp.returncode != 0 and "locked" in cp.stderr
    assert os.path.isfile(os.path.join(rec["folder"], "a"))
