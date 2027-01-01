"""The lock on garbage: everything the code makes is in core.made_by_us.

A static scan of the source finds every path built under the config home
(``GetConfigDir()``, ``$MINDFLOCK_HOME``), ``~/.mindflock-assistant`` and the
temp dir (``tempfile.*``, ``/tmp``) and fails on one whose top-level name no
row of :data:`made_by_us.THINGS` names. A new feature that writes a file has
to say in that table who owns it and what ends it.

Then the temp sweep (:func:`made_by_us.sweep_temp`), dangerous cases first:
a symlink, a clock that jumped, a live maker, a live process inside, a
machine where processes can't be listed, ``cleanup.mode = off``.
"""

from __future__ import annotations

import ast
import importlib
import os
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

import pytest

from backend.web.core import made_by_us as mbu

REPO = Path(__file__).resolve().parents[2]

# --------------------------------------------------------------------------- #
# The scan
# --------------------------------------------------------------------------- #
#: Calls that return a root itself.
ROOT_FUNCS = {
    "GetConfigDir": mbu.HOME,
    "config_dir": mbu.HOME,
    "_config_dir": mbu.HOME,
    "_default_config_dir": mbu.HOME,
    "gettempdir": mbu.TMP,
    "gettempdirb": mbu.TMP,
}
ROOT_ENVS = {
    "MINDFLOCK_ASSISTANT_DIR": mbu.ASSISTANT,
    "MINDFLOCK_HOME": mbu.HOME,
    "TMPDIR": mbu.TMP,
}
#: Calls that make a temp file or folder: their ``prefix`` is the name.
TEMP_MAKERS = {"mkdtemp", "mkstemp", "NamedTemporaryFile", "TemporaryDirectory"}
#: Calls that hand their first argument through.
PASS = {
    "str",
    "Path",
    "PurePath",
    "PosixPath",
    "fspath",
    "abspath",
    "realpath",
    "normpath",
    "resolve",
    "expanduser",
}
USER = "user"


class _Mod:
    def __init__(self, path: Path, tree: ast.Module):
        self.path = path
        self.tree = tree
        self.consts: Dict[str, str] = {}
        for n in tree.body:
            tgts = []
            if isinstance(n, ast.Assign):
                tgts, val = n.targets, n.value
            elif isinstance(n, ast.AnnAssign) and n.value is not None:
                tgts, val = [n.target], n.value
            else:
                continue
            if isinstance(val, ast.Constant) and isinstance(val.value, str):
                for t in tgts:
                    if isinstance(t, ast.Name):
                        self.consts[t.id] = val.value


def _fname(call: ast.Call) -> Optional[str]:
    f = call.func
    if isinstance(f, ast.Attribute):
        return f.attr
    if isinstance(f, ast.Name):
        return f.id
    return None


def _lit(node, mod: _Mod) -> Optional[str]:
    """A path segment as written: a constant, a module constant, the head of
    an f-string / ``+`` / ``.format`` (``*`` for the rest)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in mod.consts:
        return mod.consts[node.id]
    if isinstance(node, ast.Attribute) and node.attr in mod.consts:
        return mod.consts[node.attr]
    if isinstance(node, ast.JoinedStr):
        out = ""
        for v in node.values:
            if isinstance(v, ast.Constant):
                out += v.value
            else:
                out += "*"
                break
        return out if out != "*" else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        head = _lit(node.left, mod)
        if head:
            return head.split("%")[0] + "*"
    if isinstance(node, ast.Call):
        n = _fname(node)
        if n == "format" and isinstance(node.func, ast.Attribute):
            head = _lit(node.func.value, mod)
            if head:
                return head.split("{")[0] + ("*" if "{" in head else "")
        if n == "temp_name" and node.args:
            head = _lit(node.args[0], mod)
            if head:
                return head + "p*"
    return None


class Scan:
    """Where the code builds paths under the roots → ``found[(root, name)]``
    = {"file:line"}."""

    def __init__(self) -> None:
        self.aliases: Dict[str, Tuple[str, list]] = {}
        self.local: Dict[Tuple[str, str], Tuple[str, list]] = {}
        self.defs: Dict[str, Set[str]] = {}
        self.found: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
        self.mod_env: Dict[Tuple[str, str], Tuple[str, list]] = {}
        self.only_temp_makers = False

    # -- evaluation --------------------------------------------------------
    def _user(self, segs: list) -> Tuple[str, list]:
        if segs and segs[0] == ".mindflock-assistant":
            return (mbu.ASSISTANT, segs[1:])
        if segs and segs[0] == ".mindflock":
            return (mbu.HOME, segs[1:])
        return (USER, segs)

    def _lit_path(self, s: str) -> Optional[Tuple[str, list]]:
        if self.only_temp_makers:
            return None
        if s.startswith("~/"):
            return self._user([p for p in s[2:].split("/") if p])
        for k in ("/private/tmp/", "/tmp/"):
            if s.startswith(k):
                return (mbu.TMP, [p for p in s[len(k) :].split("/") if p])
        if s in ("/tmp", "/private/tmp"):
            return (mbu.TMP, [])
        return None

    def join(self, r, segs, node, mod) -> Tuple[str, list]:
        root, before = r
        new = before + segs
        if root == USER:
            root, new = self._user(new)
        if (
            root in (mbu.HOME, mbu.TMP, mbu.ASSISTANT)
            and new
            and new[0] != "?"
            and (not before or root != r[0])
        ):
            self.found[(root, new[0])].add(
                "%s:%d" % (mod.path.relative_to(REPO), getattr(node, "lineno", 0))
            )
        return (root, new)

    def root_of(self, node, env, mod):
        if node is None:
            return None
        if isinstance(node, ast.Name):
            return env.get(node.id) or self.mod_env.get((str(mod.path), node.id))
        if isinstance(node, ast.Attribute) and node.attr.isupper():
            return self.mod_env.get((str(mod.path), node.attr))
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return self._lit_path(node.value)
        if isinstance(node, ast.BoolOp):
            for v in node.values:
                r = self.root_of(v, env, mod)
                if r:
                    return r
            return None
        if isinstance(node, ast.IfExp):
            return self.root_of(node.body, env, mod) or self.root_of(
                node.orelse, env, mod
            )
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            r = self.root_of(node.left, env, mod)
            if r:
                seg = _lit(node.right, mod)
                return self.join(r, [seg if seg is not None else "?"], node, mod)
            return None
        if not isinstance(node, ast.Call):
            return None
        n = _fname(node)
        if n in TEMP_MAKERS:
            kw = {k.arg: k.value for k in node.keywords}
            pre = _lit(kw["prefix"], mod) if "prefix" in kw else "tmp"
            if "dir" in kw:
                base = self.root_of(kw["dir"], env, mod)
                if base is None:
                    return None
            else:
                base = (mbu.TMP, [])
            return self.join(base, [(pre or "tmp").rstrip("*") + "*"], node, mod)
        if self.only_temp_makers:
            return None
        if n in ("get", "getenv") and node.args:
            a0 = node.args[0]
            if isinstance(a0, ast.Constant) and a0.value in ROOT_ENVS:
                return (ROOT_ENVS[a0.value], [])
            if len(node.args) > 1:
                return self.root_of(node.args[1], env, mod)
            return None
        if n == "home":
            return (USER, [])
        if n == "expanduser" and node.args:
            s = _lit(node.args[0], mod)
            if s == "~":
                return (USER, [])
            if s and s.startswith("~/"):
                return self._lit_path(s)
        if n in ROOT_FUNCS:
            return (ROOT_FUNCS[n], [])
        if n in ("join", "joinpath", "Path", "PurePath", "PosixPath") and (
            node.args or n == "joinpath"
        ):
            if n == "joinpath":
                if not isinstance(node.func, ast.Attribute):
                    return None
                base_node, rest = node.func.value, node.args
            else:
                base_node, rest = node.args[0], node.args[1:]
            r = self.root_of(base_node, env, mod)
            if not r:
                return None
            if not rest:
                return r
            segs = []
            for a in rest:
                seg = _lit(a, mod)
                segs.append(seg if seg is not None else "?")
            return self.join(r, segs, node, mod)
        if n in PASS and node.args:
            return self.root_of(node.args[0], env, mod)
        if n in PASS and isinstance(node.func, ast.Attribute):
            return self.root_of(node.func.value, env, mod)
        # A helper of this module first; another module's only when that
        # name is defined just once (``state_dir`` exists in several).
        if isinstance(node.func, ast.Name) and (str(mod.path), n) in self.local:
            return self.local[(str(mod.path), n)]
        if n in self.aliases and len(self.defs.get(n, ())) == 1:
            return self.aliases[n]
        return None

    # -- walking -----------------------------------------------------------
    def _function(self, fn, mod) -> None:
        env: dict = {}
        rets = []
        for st in ast.walk(fn):
            if isinstance(st, ast.Assign):
                r = self.root_of(st.value, env, mod)
                for t in st.targets:
                    if isinstance(t, ast.Name) and r:
                        env[t.id] = r
            elif isinstance(st, ast.Return) and st.value is not None:
                rets.append(self.root_of(st.value, env, mod))
            elif isinstance(st, ast.expr):
                self.root_of(st, env, mod)
        if rets and all(rets) and not self.only_temp_makers:
            self.aliases.setdefault(fn.name, rets[0])
            self.local.setdefault((str(mod.path), fn.name), rets[0])

    def run(self, mods: List[_Mod], rounds: int = 4) -> None:
        for m in mods:
            for fn in ast.walk(m.tree):
                if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.defs.setdefault(fn.name, set()).add(str(m.path))
        for _ in range(rounds):
            self.found.clear()
            for m in mods:
                for n in m.tree.body:
                    if isinstance(n, ast.Assign):
                        r = self.root_of(n.value, {}, m)
                        for t in n.targets:
                            if isinstance(t, ast.Name) and r:
                                self.mod_env[(str(m.path), t.id)] = r
                # Module-level code under an ``if``/``with``/``try`` too
                # (conftest makes its temp folder there).
                env: dict = {}
                for n in m.tree.body:
                    if isinstance(
                        n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        continue
                    for st in ast.walk(n):
                        if isinstance(st, ast.Assign):
                            r = self.root_of(st.value, env, m)
                            for t in st.targets:
                                if isinstance(t, ast.Name) and r:
                                    env[t.id] = r
                        elif isinstance(st, ast.expr):
                            self.root_of(st, env, m)
                for fn in ast.walk(m.tree):
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        self._function(fn, m)


def _modules(*dirs: str) -> List[_Mod]:
    out = []
    for d in dirs:
        for p in sorted((REPO / d).rglob("*.py")):
            if any(
                part in ("node_modules", "__pycache__", ".venv") for part in p.parts
            ):
                continue
            try:
                out.append(_Mod(p, ast.parse(p.read_text(encoding="utf-8"))))
            except (SyntaxError, UnicodeDecodeError):
                continue
    return out


@pytest.fixture(scope="module")
def found() -> Dict[Tuple[str, str], Set[str]]:
    code = Scan()
    code.run(_modules("backend", "scripts"))
    tests = Scan()
    tests.only_temp_makers = True
    tests.run(_modules("tests"), rounds=1)
    out: Dict[Tuple[str, str], Set[str]] = defaultdict(set)
    for scan in (code, tests):
        for k, v in scan.found.items():
            out[k] |= v
    return out


def test_the_scan_sees_what_it_must(found):
    """The scan itself works: known stores and temp names are found (if it
    went blind, the lock below would pass on nothing)."""
    keys = set(found)
    for want in [
        (mbu.HOME, "state.json"),
        (mbu.HOME, "worktrees"),
        (mbu.HOME, "inbox"),
        (mbu.HOME, "recently_closed.json"),
        (mbu.ASSISTANT, ".activity-markers"),
        (mbu.TMP, "mf-handoff-*"),
        (mbu.TMP, "mindflock-test-extensions-p*"),
    ]:
        assert want in keys, want
    assert len([k for k in keys if k[0] == mbu.HOME]) > 100


def test_everything_the_code_makes_is_in_the_table(found):
    """THE LOCK. A path built under the config home, ~/.mindflock-assistant
    or the temp dir must be named by a row of made_by_us.THINGS: who owns
    it, what ends it, its bound and the code that removes it."""
    missing = []
    for (root, name), where in sorted(found.items()):
        if root not in (mbu.HOME, mbu.ASSISTANT, mbu.TMP):
            continue
        probe = name.replace("*", "x")
        if mbu.match(root, name) is None and mbu.match(root, probe) is None:
            missing.append("%s/%s  (%s)" % (root, name, ", ".join(sorted(where)[:3])))
    assert not missing, (
        "Made by the code but not in backend/web/core/made_by_us.py THINGS — "
        "add a row saying who owns it and what ends it:\n  " + "\n  ".join(missing)
    )


def _resolves(dotted: str) -> bool:
    """``pkg.module.Class.method`` names something that exists."""
    parts = dotted.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        for attr in parts[cut:]:
            if not hasattr(obj, attr):
                return False
            obj = getattr(obj, attr)
        return True
    return False


def test_every_row_says_owner_end_bound_and_remover():
    seen = set()
    for t in mbu.THINGS:
        assert t.root in mbu.ROOTS, t
        assert t.owner in mbu.OWNERS, t
        assert t.what and t.end and t.bound, t
        assert (t.root, t.name) not in seen, "twice: %s" % (t,)
        seen.add((t.root, t.name))
        # The code named as its remover exists.
        if t.by:
            for one in t.by.split(" + "):
                assert _resolves(one.strip()), "%s: no %s" % (t.name, one)
        elif t.gap:
            pass  # said plainly and counted: test_known_gaps_only_shrink
        elif t.owner not in (mbu.PERSON,) and "uninstall" not in t.end:
            pytest.fail("%s/%s: what removes it? (by is empty)" % (t.root, t.name))
        if t.sweep:
            assert t.root == mbu.TMP, t
            assert ("*" in t.name or "?" in t.name) and len(t.name.rstrip("*?")) >= 3, t


# --------------------------------------------------------------------------- #
# The temp sweep — dangerous cases first
# --------------------------------------------------------------------------- #
def _old(p: Path, age: float = 3 * 86400) -> Path:
    t = time.time() - age
    os.utime(p, (t, t))
    return p


@pytest.fixture
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_TEMP_SWEEP", "1")
    monkeypatch.setattr(mbu, "_mode_off", lambda: False)
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: False)  # cleanup.mode auto
    root = tmp_path / "T"
    root.mkdir()
    return root


def _sweep(root, **kw):
    kw.setdefault("holders", [])
    return mbu.sweep_temp(
        (mbu.TEST, mbu.APP, mbu.SESSION, mbu.MOVE), roots=[str(root)], **kw
    )


def test_sweep_removes_an_old_leftover_of_ours(tmp_root):
    d = tmp_root / "mindflock-test-extensions-abc12345"
    d.mkdir()
    (d / "f").write_text("x")
    _old(d)
    out = _sweep(tmp_root)
    assert out["removed"] == [str(d)]
    assert not d.exists()


def test_sweep_never_touches_what_is_not_ours(tmp_root):
    for n in ("someone-elses", "mindflock", "mf", "notes.txt"):
        p = tmp_root / n
        p.mkdir() if "." not in n else p.write_text("x")
        _old(p)
    assert _sweep(tmp_root)["removed"] == []
    assert sorted(os.listdir(tmp_root)) == [
        "mf",
        "mindflock",
        "notes.txt",
        "someone-elses",
    ]


def test_sweep_never_follows_a_symlink(tmp_root, tmp_path):
    precious = tmp_path / "precious"
    precious.mkdir()
    (precious / "work.txt").write_text("keep me")
    link = tmp_root / "mindflock-test-extensions-symlink1"
    link.symlink_to(precious)
    os.utime(link, (0, 0), follow_symlinks=False)
    out = _sweep(tmp_root)
    assert out["removed"] == []
    assert (precious / "work.txt").read_text() == "keep me"
    assert link.is_symlink()


def test_sweep_keeps_what_is_new_and_a_clock_that_jumped(tmp_root):
    new = tmp_root / "mindflock-test-extensions-new12345"
    new.mkdir()
    future = tmp_root / "mindflock-test-extensions-fut12345"
    future.mkdir()
    t = time.time() + 30 * 86400
    os.utime(future, (t, t))
    assert _sweep(tmp_root)["removed"] == []
    # The clock jumped back a year: everything is "in the future" — kept.
    (tmp_root / "mindflock-test-extensions-old12345").mkdir()
    old = _old(tmp_root / "mindflock-test-extensions-old12345")
    out = _sweep(tmp_root, now=time.time() - 365 * 86400)
    assert out["removed"] == []


def test_sweep_keeps_one_whose_maker_is_alive(tmp_root):
    live = tmp_root / ("mindflock-test-extensions-p%d-abcd1234" % os.getpid())
    live.mkdir()
    _old(live)
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    dead = tmp_root / ("mindflock-test-extensions-p%d-abcd1234" % p.pid)
    dead.mkdir()
    _old(dead)
    out = _sweep(tmp_root)
    assert str(live) not in out["removed"]
    assert out["removed"] == [str(dead)]


def test_sweep_keeps_one_a_live_process_uses(tmp_root):
    d = tmp_root / "mf-create-queue-abcd1234"
    d.mkdir()
    _old(d)
    out = _sweep(tmp_root, holders=[str(d / "open.log")])
    assert out["removed"] == []
    assert d.exists()


def test_sweep_with_a_real_process_inside(tmp_root):
    """No holders handed in: the sweep asks the system, and a process whose
    working directory is inside keeps the folder."""
    d = tmp_root / "mf-create-queue-live1234"
    d.mkdir()
    _old(d)
    p = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"], cwd=str(d)
    )
    try:
        time.sleep(0.3)
        if mbu.held_paths() is None:
            pytest.skip("processes can't be listed here")
        out = mbu.sweep_temp((mbu.TEST,), roots=[str(tmp_root)])
        assert out["removed"] == [], out
        assert d.exists()
    finally:
        p.kill()
        p.wait()


def test_sweep_removes_nothing_when_processes_cant_be_listed(tmp_root, monkeypatch):
    d = _old_dir(tmp_root / "mf-create-queue-blind123")
    monkeypatch.setattr(mbu, "held_paths", lambda skip=(): None)
    out = mbu.sweep_temp((mbu.TEST,), roots=[str(tmp_root)])
    assert out["removed"] == []
    assert d.exists()


def _old_dir(p: Path) -> Path:
    p.mkdir()
    return _old(p)


def test_anything_but_auto_stops_the_sweep(tmp_root, monkeypatch):
    d = _old_dir(tmp_root / "mf-create-queue-off12345")
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: True)  # off, ask, the default
    assert _sweep(tmp_root)["removed"] == []
    assert d.exists()
    # A run a person started sweeps its own kind's leftovers (tests/conftest).
    monkeypatch.setenv("MINDFLOCK_TEMP_SWEEP", "0")
    assert (
        mbu.sweep_temp((mbu.TEST,), roots=[str(tmp_root)], holders=[], pressed=True)[
            "removed"
        ]
        == []
    )
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: False)
    assert _sweep(tmp_root)["removed"] == []  # MINDFLOCK_TEMP_SWEEP=0 wins
    assert d.exists()


def test_sweep_keeps_the_callers_own(tmp_root):
    d = _old_dir(tmp_root / "mf-create-queue-mine1234")
    out = _sweep(tmp_root, keep=[str(d)])
    assert out["removed"] == []


def test_sweep_of_one_kind_leaves_the_others(tmp_root):
    """A test run's sweep doesn't take a server's hand-off folder."""
    handoff = _old_dir(tmp_root / "mf-handoff-abcd1234")
    test = _old_dir(tmp_root / "mf-create-queue-abcd1234")
    out = mbu.sweep_temp((mbu.TEST,), roots=[str(tmp_root)], holders=[])
    assert out["removed"] == [str(test)]
    assert handoff.exists()


def test_temp_name_carries_the_pid():
    n = mbu.temp_name("mf-x-")
    assert n == "mf-x-p%d-" % os.getpid()
    assert mbu._PID_RE.search(n + "abc")


# --------------------------------------------------------------------------- #
# The config home's own bounds (tidy_home)
# --------------------------------------------------------------------------- #
@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(mbu, "_mode_off", lambda: False)
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: False)  # cleanup.mode auto
    h = tmp_path / "home" / ".mindflock"
    h.mkdir(parents=True)
    return h


def test_a_log_past_its_bound_is_cut_and_its_writer_keeps_appending(home, monkeypatch):
    monkeypatch.setattr(mbu, "LOG_MAX", 1000)
    monkeypatch.setattr(mbu, "LOG_KEEP", 200)
    monkeypatch.setattr(mbu, "LOG_IDLE_S", 0.0)  # its own test covers the wait
    (home / "logs").mkdir()
    log = home / "logs" / "serve.log"
    writer = open(log, "ab")
    writer.write(b"".join(b"line %04d\n" % i for i in range(500)))
    writer.flush()
    out = mbu.tidy_home(str(home))
    assert out["trimmed"] == [str(log)]
    writer.write(b"after the cut\n")
    writer.close()
    text = log.read_bytes()
    assert len(text) < 400
    assert text.startswith(b"[older lines removed by MindFlock]\nline ")
    assert text.endswith(b"line 0499\nafter the cut\n")


def test_old_state_copies_beyond_five_go(home):
    for i in range(8):
        p = home / ("state.json.corrupt-%d" % i)
        p.write_text("{}")
        os.utime(p, (1000 + i, 1000 + i))
    (home / "state.json").write_text("{}")
    out = mbu.tidy_home(str(home))
    left = sorted(n for n in os.listdir(home) if n.startswith("state.json.corrupt-"))
    assert left == ["state.json.corrupt-%d" % i for i in range(3, 8)]
    assert (home / "state.json").exists()
    assert len(out["removed"]) == 3


def test_without_auto_the_home_only_trims_its_logs(home, monkeypatch):
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: True)  # the default
    for i in range(8):
        (home / ("state.json.corrupt-%d" % i)).write_text("{}")
    (home / "agent_cli").mkdir()
    old = _old(_touch(home / "agent_cli" / "a.json"), 3 * 86400)
    out = mbu.tidy_home(str(home))
    assert out["removed"] == [] and old.exists()
    assert (
        len([n for n in os.listdir(home) if n.startswith("state.json.corrupt-")]) == 8
    )


def test_the_default_is_not_auto(monkeypatch):
    from backend.config import settings as st

    monkeypatch.delenv("MINDFLOCK_TEMP_SWEEP", raising=False)
    for mode, still in (("", True), ("ask", True), ("off", True), ("auto", False)):
        cfg = st.Settings()
        cfg.cleanup.mode = mode
        monkeypatch.setattr(st, "load_settings", lambda c=cfg: c)
        assert mbu._not_by_itself() is still, mode


def test_expired_agent_memory_goes_new_stays(home):
    (home / "agent_cli").mkdir()
    old = _old(_touch(home / "agent_cli" / "a.json"), 3 * 86400)
    new = _touch(home / "agent_cli" / "b.json")
    mbu.tidy_home(str(home))
    assert not old.exists() and new.exists()


def _touch(p: Path) -> Path:
    p.write_text("{}")
    return p


def test_tidy_home_never_follows_a_symlink(home, tmp_path):
    precious = tmp_path / "precious"
    precious.mkdir()
    keep = _old(_touch(precious / "x.json"), 400 * 86400)
    (home / "agent_cli").symlink_to(precious)
    (home / "reports").symlink_to(precious)
    mbu.tidy_home(str(home))
    assert keep.exists()


def test_tidy_home_with_no_home_or_cleanup_off_does_nothing(
    home, tmp_path, monkeypatch
):
    """A drive that isn't mounted: the home looks gone; nothing happens."""
    assert mbu.tidy_home(str(tmp_path / "not-mounted")) == {
        "trimmed": [],
        "removed": [],
    }
    (home / "agent_cli").mkdir()
    old = _old(_touch(home / "agent_cli" / "a.json"))
    monkeypatch.setattr(mbu, "_mode_off", lambda: True)
    assert mbu.tidy_home(str(home)) == {"trimmed": [], "removed": []}
    assert old.exists()


def test_tidy_home_keeps_what_a_jumped_clock_calls_old(home):
    (home / "reports").mkdir()
    r = _touch(home / "reports" / "r.txt")
    # The clock jumped a year back: the file is "in the future".
    mbu.tidy_home(str(home), now=time.time() - 365 * 86400)
    assert r.exists()


# --------------------------------------------------------------------------- #
# The table covers every store rename knows about
# --------------------------------------------------------------------------- #
#: Stores rename knows by file name that live inside a folder of the home.
INSIDE = {
    "flights.json": "flights",  # core.flights: <flights dir>/flights.json
    "schedule_runs.json": "flights",  # core.template_schedule
    "hub.json": "hub",  # core.hub.INDEX, in <home>/hub/
}


def test_every_session_keyed_store_is_in_the_table():
    from backend.web.core import rename, rename_stores

    rename_stores.install()
    missing = []
    for name in sorted(rename.registered_files()):
        base = os.path.basename(name)
        # Registered by file name, kept inside a folder the table names.
        base = INSIDE.get(base, base)
        if not (mbu.match(mbu.HOME, base) or mbu.match(mbu.ASSISTANT, base)):
            missing.append(base)
    assert not missing, missing


#: Known gaps (rows with no remover). The number may only go down.
KNOWN_GAPS = 6


def test_known_gaps_only_shrink():
    gaps = [t for t in mbu.THINGS if t.gap]
    assert len(gaps) <= KNOWN_GAPS, [(t.root, t.name) for t in gaps]


# --------------------------------------------------------------------------- #
# Honest numbers (Settings → Disk cleanup's one line)
# --------------------------------------------------------------------------- #
@pytest.fixture
def closed(tmp_path, monkeypatch):
    from backend.web.core import finished_tidy as ft

    home = tmp_path / "home"
    (home / "logs").mkdir(parents=True)
    (home / "logs" / "serve.log").write_bytes(b"x" * 1000)
    folders = {}
    for name in ("done", "dirty", "unsized"):
        f = tmp_path / "wt" / name
        f.mkdir(parents=True)
        folders[name] = str(f)
    now = time.time()
    entries = [
        {
            "id": n,
            "title": n,
            "closed_at": now - 60,
            "data": {"worktree": {"worktree_path": p}},
        }
        for n, p in folders.items()
    ]
    monkeypatch.setattr(ft, "folder_of", lambda e: folders[e["title"]])
    monkeypatch.setattr(ft, "closed_ts", lambda e: now - 60)
    monkeypatch.setattr(ft, "started_by_agent", lambda e: True)
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    monkeypatch.setattr(ft, "backlog", lambda e, since: False)
    items = [
        {"path": folders["done"], "free_bytes": 4000},
        {"path": folders["dirty"], "free_bytes": 9000, "blockers": ["uncommitted"]},
        {"path": folders["unsized"], "free_bytes": None},
    ]
    mbu._home_bytes.clear()
    return {"home": str(home), "entries": entries, "items": items, "now": now}


def test_honest_counts_what_goes_by_itself_and_when(closed):
    from backend.web.core import finished_tidy as ft

    items = [i for i in closed["items"] if i["free_bytes"] is not None]
    out = mbu.honest(
        items,
        {"bytes": 50_000},
        mode="auto",
        entries=closed["entries"][:2],
        now=closed["now"],
        home=closed["home"],
    )
    assert out["used_bytes"] == 51_000  # what it made + the home's own files
    # The folder with uncommitted work is kept: never counted as freed.
    assert out["frees_count"] == 1 and out["frees_bytes"] == 4000
    assert out["frees_by"] == pytest.approx(closed["now"] - 60 + ft.WAIT_S)


def test_honest_never_counts_an_unmeasured_size_as_zero(closed):
    out = mbu.honest(
        closed["items"],
        {"bytes": None},
        mode="auto",
        entries=closed["entries"],
        now=closed["now"],
        home=closed["home"],
    )
    assert out["used_bytes"] is None and out["frees_bytes"] is None


@pytest.mark.parametrize("mode", ["off", "ask", ""])
def test_honest_without_auto_frees_nothing_by_itself(closed, mode):
    out = mbu.honest(
        closed["items"],
        {"bytes": 1},
        mode=mode,
        entries=closed["entries"],
        now=closed["now"],
        home=closed["home"],
    )
    assert out["frees_count"] == 0 and out["frees_by"] is None


def test_the_tests_sweep_reaches_only_the_temp_dir_it_uses(tmp_path, monkeypatch):
    import tempfile as _tf

    from backend.web.core import made_by_us as mbu

    seen = []
    monkeypatch.setattr(mbu, "_mode_off", lambda: False)
    monkeypatch.setattr(
        mbu, "sweep_candidates", lambda owners, roots=None: seen.append(roots) or []
    )
    monkeypatch.setattr(_tf, "tempdir", str(tmp_path))
    mbu.sweep_temp((mbu.TEST,), pressed=True)  # tests/conftest: a run a person started
    assert seen == [[os.path.realpath(str(tmp_path))]]
    seen.clear()
    monkeypatch.setattr(mbu, "_not_by_itself", lambda: False)  # cleanup.mode auto
    mbu.sweep_temp((mbu.APP,))  # the server's own sweep: both roots, as before
    assert seen == [None]


def test_trim_log_keeps_the_tail_and_every_line_appended_meanwhile(
    tmp_path, monkeypatch
):
    from backend.web.core import made_by_us as mbu

    log = tmp_path / "x.log"
    log.write_bytes(b"".join(b"line %06d\n" % i for i in range(20000)))
    old = time.time() - 3600
    os.utime(log, (old, old))
    # A writer appends while the trim reads (between its read and its cut).
    real_fstat = os.fstat
    calls = {"n": 0}

    def fstat(fd):
        calls["n"] += 1
        if calls["n"] in (1, 2):
            with open(log, "ab") as w:
                w.write(b"appended %d\n" % calls["n"])
        return real_fstat(fd)

    monkeypatch.setattr(mbu.os, "fstat", fstat)
    freed = mbu.trim_log(str(log), max_bytes=50000, keep=20000)
    monkeypatch.setattr(mbu.os, "fstat", real_fstat)
    text = log.read_bytes()
    assert freed > 0 and text.startswith(b"[older lines removed by MindFlock]\n")
    assert text.endswith(b"line 019999\nappended 1\nappended 2\n")
    assert b"line 019000\n" in text and b"line 000001\n" not in text


def test_a_log_being_written_is_not_trimmed(tmp_path):
    from backend.web.core import made_by_us as mbu

    log = tmp_path / "busy.log"
    log.write_bytes(b"x\n" * 60000)
    assert mbu.trim_log(str(log), max_bytes=50000, keep=20000) == 0
    assert log.stat().st_size == 120000
