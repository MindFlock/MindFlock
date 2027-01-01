"""Prepare a new session worktree: carry pin files, reuse or install deps.

A fresh ``git worktree`` has only what git tracks. Two things are missing
before an agent can run anything:

* **untracked pin files** — ``.python-version`` (without it ``uv`` builds the
  wrong interpreter), ``.nvmrc``, ``.tool-versions`` … :func:`carry_files`
  copies the well-known ones (:data:`DEFAULT_CARRY`) from the source checkout.
  Never a secret by default: :func:`looks_secret` refuses ``.env*``, keys and
  credential files unless the user lists them explicitly.
* **installed dependencies** — :func:`plan_dependencies` finds the tracked
  lockfiles and :func:`run_dependency_step` makes each ecosystem ready the
  cheapest *correct* way:

  ======  ============================================================
  uv      ``uv sync --frozen``. uv links every file from its own cache
          (hard links on Linux, clones on APFS), so a venv costs almost
          nothing on disk and seconds to build. A venv is never copied:
          it embeds absolute paths (shebangs, the editable install of the
          project points at the SOURCE checkout).
  npm     the source checkout's ``node_modules`` cloned when its lockfile
  yarn 1  is byte-identical (and npm/yarn recorded a finished install):
          copy-on-write where the filesystem can (``cp --reflink`` on
          btrfs/XFS, ``clonefile`` on APFS), else a HARD-LINK tree. Both
          package managers replace a package's files rather than edit them
          in place, so a later ``npm install`` in the worktree never writes
          through a shared inode; the few files they DO rewrite in place
          (``node_modules/.package-lock.json``, ``.yarn-integrity``) are
          copied, not linked, and tool caches (``.cache``, ``.vite``) are
          left behind. Otherwise ``npm ci`` / ``yarn install`` from the
          local cache. Never a symlink: the bundler writes a symlinked
          ``node_modules``' real path into its output (stale bundle in CI).
  pnpm    ``pnpm install --frozen-lockfile --prefer-offline`` — pnpm's own
          store already hard-links every package.
  ======  ============================================================

``auto`` mirrors the source checkout: only an ecosystem the source has
installed is made ready (:func:`installed_in`). ``install`` installs every
lockfile's dependencies with the package manager, ``off`` none.

**An install runs the repository's code.** ``uv sync`` builds the project
with whatever build backend ``pyproject.toml`` names (an in-tree one is
plain Python from the branch); ``npm ci`` runs ``preinstall`` /
``postinstall``; a ``.pnpmfile.cjs``, a ``.yarnrc`` ``yarn-path``, a
``.python-version`` naming an interpreter by path, a committed ``.venv``
all execute files from the tree. So the commands are MindFlock's, but what
they run is the branch's. :func:`install_trust` decides whether a tree's
install may run as is: every file that decides what an install runs
(:func:`_decides`) has the same content as in a checkout the person already
installed from (``sources``), or as in a trusted commit (``refs``: the
source's own branch, the base branch), or the worktree's commit is reachable
from one of those with nothing changed since. Otherwise the caller runs
:func:`safe_install_command` — the same install with scripts and builds
switched off, when the tool has such a switch and nothing in the tree can
turn it back on — and holds the full install behind the person's approval
(:mod:`backend.web.core.setup_trust`, kind ``install``): :func:`install_text`
is the exact text approved, so a changed manifest asks again. A safe
install is an allow-list, not a deny-list: it runs only when every package
its lockfiles name (each lockfile the tool could read) comes from a registry
over https (``uv.lock`` parsed as TOML, ``package-lock.json`` /
``npm-shrinkwrap.json`` as JSON, ``pnpm-lock.yaml`` and ``yarn.lock`` line
by line with anything unusual refused) and nothing in the tree chooses the
interpreter or the environment; whatever can't be shown safe waits for the
approval. A deciding file that is a symlink counts by what it points at. A
tree MindFlock's marks name as someone else's (or built on one) is never
trusted, and never vouches for another; npm, pnpm and yarn get no automatic
install in it at all (a package can run code with scripts switched off, a
git dependency's ``prepare`` above all, and each lockfile format has more
ways to name one than a reader can be sure to see): it waits for the
approval, and only uv's safe install runs.

Every value of the tree that reaches a log, a sentence or an approval text
goes through :func:`one_line` or :func:`shown` first, so a newline or a
terminal escape in a lockfile, a file name or a command can't hide or fake
a line.

Removing a worktree only unlinks its names: a hard-linked file lives on while
any other worktree (or the source) links it, so nothing here can delete data
another checkout needs. The runner (threads, status, log, events) is
:mod:`backend.web.core.worktree_setup`.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from backend import gitutil as _gitutil

__all__ = [
    "DEFAULT_CARRY",
    "DEPENDENCY_MODES",
    "DEPS_ENV",
    "DepStep",
    "InstallTrust",
    "looks_secret",
    "carry_files",
    "plan_dependencies",
    "run_dependency_step",
    "install_trust",
    "safe_install_command",
    "install_text",
    "one_line",
    "shown",
    "clone_tree",
    "deps_disabled",
]

#: Untracked files carried into every new worktree when the source has them:
#: tool-version pins only. Small, never secret, and without them the worktree
#: resolves a different toolchain than the checkout it came from.
DEFAULT_CARRY = (
    ".python-version",
    ".nvmrc",
    ".node-version",
    ".tool-versions",
    ".ruby-version",
    ".java-version",
    ".go-version",
    ".terraform-version",
    ".sdkmanrc",
)

#: Biggest default-carried file: a pin is a line or two; anything larger is
#: not what the list means.
CARRY_MAX_BYTES = 64 * 1024

#: Names never carried by DEFAULT (a user may still list one explicitly).
#: ``.envrc`` is here too: direnv files routinely export tokens.
SECRET_PATTERNS = (
    ".env",
    ".env.*",
    "*.env",
    ".envrc",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "id_rsa*",
    "id_ed25519*",
    ".netrc",
    ".npmrc",
    ".pypirc",
    "*credential*",
    "*secret*",
    "*token*",
)

#: ``[workspace].dependencies``: ``auto`` (what the source checkout has
#: installed: reused when the lockfile matches, else installed), ``install``
#: (every lockfile, always through the package manager), ``off``.
DEPENDENCY_MODES = ("auto", "install", "off")

#: Machine-wide off switch for the dependency step (``0``); the test suite
#: sets it so a session created in a fixture repo never installs anything.
DEPS_ENV = "MINDFLOCK_WORKTREE_DEPS"

#: Lockfile -> package manager, in planning order.
_LOCKFILES = (
    ("uv.lock", "uv"),
    ("pnpm-lock.yaml", "pnpm"),
    ("package-lock.json", "npm"),
    ("yarn.lock", "yarn"),
)
#: At most this many dependency steps (a monorepo of 40 packages with their
#: own lockfiles is configured by hand, not guessed at).
MAX_STEPS = 6
#: Deepest lockfile considered (``frontend/package-lock.json`` is depth 1).
MAX_DEPTH = 2

#: node_modules entries never shared: tool caches written in place.
_NM_SKIP = (".cache", ".vite", ".vite-temp", ".parcel-cache", ".eslintcache")
#: node_modules files the package manager itself rewrites in place: copied.
_NM_COPY = (".package-lock.json", ".yarn-integrity", ".modules.yaml")
#: Proof a node_modules is a finished install, per manager.
_NM_MARKER = {"npm": ".package-lock.json", "yarn": ".yarn-integrity"}


def looks_secret(rel: str) -> bool:
    """Whether a path's name looks like it holds a secret."""
    name = os.path.basename(rel.rstrip("/")).lower()
    return any(fnmatch.fnmatch(name, p) for p in SECRET_PATTERNS)


def deps_disabled() -> bool:
    return os.environ.get(DEPS_ENV, "").strip().lower() in ("0", "false", "off", "no")


# --- carry -----------------------------------------------------------------
def _inside(root: Path, p: Path) -> bool:
    return str(p) == str(root) or str(p).startswith(str(root) + os.sep)


def _link_on_the_way(root, path) -> bool:
    """Whether ``path`` (under ``root``) or a folder between them is a link
    (or isn't a folder): what MindFlock writes there would land wherever a
    tree's committed link points."""
    root, path = str(root), str(path)
    rel = os.path.relpath(path, root)
    if rel == "." or rel.startswith(".."):
        return rel != "."
    cur = root
    parts = rel.split(os.sep)
    for i, part in enumerate(parts):
        cur = os.path.join(cur, part)
        if os.path.islink(cur):
            return True
        if i < len(parts) - 1 and os.path.lexists(cur) and not os.path.isdir(cur):
            return True
    return False


def carry_files(
    source: str, wt: str, explicit: Sequence[str] = (), defaults: bool = True
) -> List[str]:
    """Copy untracked files from ``source`` into ``wt``; returns what was copied.

    ``defaults`` carries :data:`DEFAULT_CARRY` — regular files only (no
    symlink, nothing over :data:`CARRY_MAX_BYTES`, nothing that
    :func:`looks_secret`). ``explicit`` entries are the user's or the repo's
    own list and are copied as named (files or folders, ``.env`` included).
    Paths are repo-relative; an escape (``..``, absolute) is refused. Never
    overwrites anything already in the worktree, never raises."""
    copied: List[str] = []
    try:
        src_root = Path(source).resolve()
        wt_root = Path(wt).resolve()
    except (OSError, RuntimeError):
        return copied
    if not src_root.is_dir() or not wt_root.is_dir() or src_root == wt_root:
        return copied
    wanted: List[tuple] = []
    if defaults:
        wanted += [(rel, False) for rel in DEFAULT_CARRY]
    wanted += [(rel, True) for rel in explicit if rel and rel.strip()]
    seen = set()
    for rel, is_explicit in wanted:
        rel = rel.strip()
        if rel in seen:
            continue
        seen.add(rel)
        try:
            if os.path.isabs(rel) or ".." in Path(rel).parts:
                continue
            src = src_root / rel
            dst = wt_root / rel
            if not _inside(src_root, src.resolve()) or os.path.lexists(dst):
                continue
            if _link_on_the_way(wt_root, dst):
                continue  # a link the tree commits: the copy would land outside
            if not is_explicit:
                if looks_secret(rel) or src.is_symlink() or not src.is_file():
                    continue
                if src.stat().st_size > CARRY_MAX_BYTES:
                    continue
            if not src.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dst, symlinks=True)
            else:
                shutil.copy2(src, dst)
            copied.append(rel)
        except Exception:  # noqa: BLE001 — best-effort per entry
            continue
    return copied


# --- plan ------------------------------------------------------------------
@dataclass
class DepStep:
    """One ecosystem to make ready: ``manager`` in ``dir`` (repo-relative,
    ``""`` = the root), keyed by its ``lockfile``."""

    manager: str
    dir: str
    lockfile: str

    @property
    def name(self) -> str:
        return "%s (%s)" % (self.manager, self.dir or ".")

    def to_dict(self) -> dict:
        return {"manager": self.manager, "dir": self.dir, "lockfile": self.lockfile}


def installed_in(checkout: str, step: DepStep) -> bool:
    """Whether ``checkout`` has ``step``'s dependencies installed: a venv
    (``.venv/pyvenv.cfg``) for uv, a ``node_modules`` folder for the node
    managers. ``auto`` mirrors the source checkout: an ecosystem the user
    never installed there (this repo's ``electron/``, say) is not installed
    in every worktree either."""
    here = os.path.join(checkout, step.dir)
    if step.manager == "uv":
        return os.path.isfile(os.path.join(here, ".venv", "pyvenv.cfg"))
    return os.path.isdir(os.path.join(here, "node_modules"))


def plan_dependencies(checkout: str, source: str = "") -> List[DepStep]:
    """The dependency steps ``checkout``'s TRACKED lockfiles call for.

    One step per directory (a dir with ``pnpm-lock.yaml`` and a stray
    ``package-lock.json`` is pnpm's), uv needs a ``pyproject.toml`` beside its
    lock and the node managers a ``package.json``. At most :data:`MAX_STEPS`,
    no deeper than :data:`MAX_DEPTH`. With ``source``, only the steps the
    source checkout has installed (:func:`installed_in`). ``[]`` when git
    can't list the files."""
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(
                ["git", "-C", checkout, "ls-files", "-z", "--"]
                + [":(glob)**/" + name for name, _m in _LOCKFILES]
            ),
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if cp.returncode != 0:
        return []
    files = [f for f in cp.stdout.decode("utf-8", "replace").split("\0") if f]
    by_dir: Dict[str, set] = {}
    for f in files:
        d, _sep, base = f.rpartition("/")
        if d.count("/") + (1 if d else 0) > MAX_DEPTH:
            continue
        if "node_modules" in d.split("/"):
            continue
        by_dir.setdefault(d, set()).add(base)
    steps: List[DepStep] = []
    node_done = set()
    for name, manager in _LOCKFILES:
        for d in sorted(by_dir):
            if name not in by_dir[d]:
                continue
            here = os.path.join(checkout, d)
            if manager == "uv":
                if not os.path.isfile(os.path.join(here, "pyproject.toml")):
                    continue
            else:
                if d in node_done or not os.path.isfile(
                    os.path.join(here, "package.json")
                ):
                    continue
                node_done.add(d)
            step = DepStep(manager, d, name)
            if source and not installed_in(source, step):
                continue
            steps.append(step)
    return steps[:MAX_STEPS]


# --- tree cloning --------------------------------------------------------------
def _gnu_cp() -> bool:
    if os.name == "nt" or not shutil.which("cp"):
        return False
    try:
        cp = subprocess.run(
            ["cp", "--version"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return cp.returncode == 0 and b"GNU" in cp.stdout


def _cp(argv: List[str], timeout: float) -> bool:
    try:
        cp = subprocess.run(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return cp.returncode == 0


def _can_reflink(src_dir: str, dst_dir: str) -> bool:
    """Whether a copy-on-write clone works from ``src_dir``'s filesystem into
    ``dst_dir`` (GNU ``cp --reflink=always`` on one small probe file). ext4
    answers no ("Operation not supported"); btrfs/XFS(reflink=1) yes."""
    probe_dst = os.path.join(dst_dir, ".mindflock-reflink-probe")
    # The probe must start on the source's filesystem, and the source is never
    # written: clone a file already in it.
    candidate = ""
    try:
        with os.scandir(src_dir) as it:
            for e in it:
                if e.is_file(follow_symlinks=False):
                    candidate = e.path
                    break
    except OSError:
        return False
    if not candidate:
        return False
    try:
        return _cp(["cp", "--reflink=always", candidate, probe_dst], 10)
    finally:
        try:
            os.unlink(probe_dst)
        except OSError:
            pass


def _link_tree_py(src: str, dst: str) -> None:
    """A hard-link tree of ``src`` at ``dst`` (dirs made, files linked,
    symlinks recreated as they are). Raises ``OSError``."""
    os.makedirs(dst)
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        out = dst if rel == "." else os.path.join(dst, rel)
        for d in list(dirs):
            s = os.path.join(root, d)
            if os.path.islink(s):
                os.symlink(os.readlink(s), os.path.join(out, d))
                dirs.remove(d)
            else:
                os.mkdir(os.path.join(out, d))
        for f in files:
            s = os.path.join(root, f)
            if os.path.islink(s):
                os.symlink(os.readlink(s), os.path.join(out, f))
            else:
                os.link(s, os.path.join(out, f))


def clone_tree(src: str, dst: str, timeout: float = 600) -> str:
    """Clone directory ``src`` to ``dst`` (which must not exist) as cheaply
    as the filesystem allows; returns the method: ``reflink`` (copy-on-write,
    GNU cp), ``clonefile`` (APFS, macOS cp -c) or ``hardlink``. Builds into a
    temp name and renames, so ``dst`` is whole or absent. Raises
    ``OSError`` when nothing worked."""
    parent = os.path.dirname(os.path.abspath(dst))
    tmp = dst + ".mindflock-tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    method = ""
    if os.name != "nt":
        if sys.platform == "darwin":
            if _cp(["cp", "-c", "-R", "-p", src, tmp], timeout):
                method = "clonefile"
            else:
                shutil.rmtree(tmp, ignore_errors=True)
        elif _gnu_cp():
            if _can_reflink(src, parent) and _cp(
                ["cp", "-a", "--reflink=always", src, tmp], timeout
            ):
                method = "reflink"
            else:
                shutil.rmtree(tmp, ignore_errors=True)
                if _cp(["cp", "-al", src, tmp], timeout):
                    method = "hardlink"
                else:
                    shutil.rmtree(tmp, ignore_errors=True)
    if not method:
        try:
            _link_tree_py(src, tmp)
        except OSError:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
        method = "hardlink"
    os.rename(tmp, dst)
    return method


def _drop_tool_caches(nm: str) -> None:
    """After ANY clone of a node_modules: drop the tool caches (see the
    module doc). A copy-on-write clone (APFS ``clonefile``, ``cp --reflink``)
    shares no inode, but it still carries the source checkout's cache state
    — built for the source's paths — into the worktree."""
    for name in _NM_SKIP:
        p = os.path.join(nm, name)
        if os.path.islink(p) or os.path.isfile(p):
            os.unlink(p)
        elif os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)


def _unshare_node_modules(nm: str) -> None:
    """After a hard-link clone: turn the files the package manager rewrites
    in place into private copies (see the module doc)."""
    for name in _NM_COPY:
        p = os.path.join(nm, name)
        if os.path.isfile(p) and not os.path.islink(p):
            tmp = p + ".mindflock-copy"
            shutil.copy2(p, tmp)
            os.replace(tmp, p)


# --- running a step ------------------------------------------------------------
def _sha256(path: str) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return ""
    return h.hexdigest()


def _git_ignored(checkout: str, rel: str) -> bool:
    try:
        cp = subprocess.run(
            ["git", "-C", checkout, "check-ignore", "-q", "--", rel],
            env=_gitutil.safe_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return cp.returncode == 0


def reusable_node_modules(step: DepStep, source: str, wt: str) -> str:
    """Why the source's ``node_modules`` can't be cloned for ``step``, or
    ``""`` when it can."""
    if step.manager not in _NM_MARKER:
        return "%s installs from its own store" % step.manager
    if os.path.realpath(source) == os.path.realpath(wt):
        return "no separate source checkout"
    src_nm = os.path.join(source, step.dir, "node_modules")
    if os.path.islink(src_nm) or not os.path.isdir(src_nm):
        return "the source checkout has no installed node_modules"
    marker = os.path.join(src_nm, _NM_MARKER[step.manager])
    src_lock = os.path.join(source, step.dir, step.lockfile)
    try:
        if os.path.getmtime(marker) < os.path.getmtime(src_lock):
            return "the source's install is older than its lockfile"
    except OSError:
        return "the source's install did not finish"
    a = _sha256(src_lock)
    if not a or a != _sha256(os.path.join(wt, step.dir, step.lockfile)):
        return "the lockfile differs from the source checkout's"
    if step.manager == "yarn" and os.path.exists(
        os.path.join(wt, step.dir, ".yarnrc.yml")
    ):
        return "yarn 2+ project"
    # Trailing slash: the folder doesn't exist yet, and a "node_modules/"
    # pattern only matches what git knows is a directory.
    rel_nm = (step.dir + "/" if step.dir else "") + "node_modules/"
    if not _git_ignored(wt, rel_nm):
        return "node_modules is not git-ignored here"
    return ""


def install_command(step: DepStep, wt: str) -> List[str]:
    """The package manager's own install for ``step`` (argv)."""
    if step.manager == "uv":
        return ["uv", "sync", "--frozen"]
    if step.manager == "pnpm":
        return ["pnpm", "install", "--frozen-lockfile", "--prefer-offline"]
    if step.manager == "yarn":
        if os.path.exists(os.path.join(wt, step.dir, ".yarnrc.yml")):
            return ["yarn", "install", "--immutable"]
        return ["yarn", "install", "--frozen-lockfile", "--prefer-offline"]
    return ["npm", "ci", "--prefer-offline", "--no-audit", "--no-fund"]


def step_env(base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """The environment an install runs in: the server's, minus what would
    point it at ANOTHER environment (the server's own venv)."""
    env = dict(os.environ if base is None else base)
    for k in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT", "CONDA_PREFIX"):
        env.pop(k, None)
    return env


def run_dependency_step(
    step: DepStep,
    source: str,
    wt: str,
    mode: str,
    log: IO[str],
    env: Optional[Dict[str, str]] = None,
    timeout: float = 900,
    command: Optional[List[str]] = None,
    trusted: bool = False,
) -> dict:
    """Make ``step`` ready in worktree ``wt``; writes what it does to ``log``.

    ``command``: the install to run instead of :func:`install_command` (the
    safe install of :func:`safe_install_command`, for a tree that isn't
    trusted as it is); the result then says ``safe: true``. ``trusted``:
    the caller already decided this tree's full install may run
    (:func:`install_trust`, or a person's approval); without it the tree is
    checked here against ``source`` and, when it isn't trusted, only the safe
    install runs (or nothing: ``how: "held"``), so no caller runs a branch's
    code by default.

    Returns ``{"name", "how", "state", "seconds", "note"}``: ``how`` is
    ``reflink`` / ``clonefile`` / ``hardlink`` (cloned from ``source``),
    ``install`` (the package manager ran) or ``skipped``; ``state`` is
    ``ok`` / ``failed`` / ``skipped``. Never raises."""
    t0 = time.monotonic()
    out = {"name": step.name, "how": "skipped", "state": "skipped", "note": ""}

    def done(**kw) -> dict:
        out.update(kw)
        out["seconds"] = round(time.monotonic() - t0, 2)
        out["note"] = one_line(out["note"])
        if out["note"]:
            log.write("  %s\n" % out["note"])
        log.flush()
        return out

    here = os.path.join(wt, step.dir)
    log.write("# %s\n" % one_line(step.name))
    log.flush()
    nm = os.path.join(here, "node_modules")
    if _link_on_the_way(wt, nm):
        return done(
            how="held",
            note="nothing installed: %s or a folder above it is a link the "
            "branch carries, and the install would write where it points"
            % one_line(_join(step.dir, "node_modules")),
        )
    if step.manager in _NM_MARKER and mode == "auto" and not os.path.lexists(nm):
        why = reusable_node_modules(step, source, wt)
        if not why:
            try:
                how = clone_tree(os.path.join(source, step.dir, "node_modules"), nm)
                _drop_tool_caches(nm)
                if how == "hardlink":
                    _unshare_node_modules(nm)
                return done(
                    how=how,
                    state="ok",
                    note="node_modules cloned from the source checkout (%s; "
                    "lockfile identical)" % how,
                )
            except OSError as err:
                log.write("  clone failed (%s); installing instead\n" % err)
        else:
            log.write("  not reusing the source's node_modules: %s\n" % why)
    if not command and not trusted:
        doubt, vouch = _tree_doubt(wt, source)
        srcs = [source] if source and vouch else []
        refs = [_rev(source, "HEAD")] if srcs else []
        trust = install_trust(
            wt,
            [step],
            sources=srcs,
            refs=[r for r in refs if r] + ["refs/remotes/origin/HEAD"],
            untrusted=doubt,
        )
        if not trust.trusted:
            command, no = safe_install_command(step, wt, trust)
            log.write("  not trusted as it is: %s\n" % one_line(trust.why))
            if not command:
                return done(how="held", note="nothing installed: %s" % no)
    argv = list(command) if command else install_command(step, wt)
    if command:
        out["safe"] = True
    if not shutil.which(argv[0]):
        return done(note="%s is not installed on this machine — skipped" % argv[0])
    log.write("$ %s\n" % " ".join(shown(a) for a in argv))
    log.flush()
    try:
        cp = subprocess.run(
            argv,
            cwd=here,
            env=step_env(env),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return done(
            how="install",
            state="failed",
            note="%s timed out after %ds" % (" ".join(argv[:2]), timeout),
        )
    except OSError as err:
        return done(how="install", state="failed", note="%s: %s" % (argv[0], err))
    if cp.returncode != 0:
        return done(
            how="install",
            state="failed",
            note="%s in %s exited %d"
            % (" ".join(argv[:2]), step.dir or ".", cp.returncode),
        )
    return done(how="install", state="ok")


def _tree_doubt(wt: str, source: str = "") -> Tuple[str, bool]:
    """``(why, vouch)``: why MindFlock's marks say ``wt`` is not the person's
    own (someone else's pull request, built on one, or the record can't
    settle it) or "", and whether ``source`` may vouch for it (it is no such
    tree itself). Engine-only installs have no marks: ``("", True)``."""
    try:
        from backend.web.core import setup_trust as _trust
    except Exception as err:  # noqa: BLE001 — unsure = not trusted
        from backend.git_quiet import engine_only

        if engine_only(err):
            return "", True
        return "MindFlock couldn't check whose tree this is (%s)" % err, False
    try:
        why = _trust.tree_untrusted(workdir=wt) or _trust.marks_doubt("", wt)
        vouch = not source or not _trust.tree_untrusted(workdir=source)
    except Exception as err:  # noqa: BLE001 — unsure = not trusted
        return "MindFlock couldn't check whose tree this is (%s)" % err, False
    return why, vouch


# --- values of the tree, shown ---------------------------------------------------
#: What a line of text must not carry from a tree: control characters (a
#: newline starts a fake line, ``\r`` and escapes hide one), the Unicode line
#: and paragraph separators, and the bidirectional controls that reorder what
#: a reader sees.
_UNSHOWN = re.compile(
    "[\x00-\x1f\x7f-\x9f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]"
)


def one_line(text) -> str:
    """``text`` on one line, each character a line must not carry
    (:data:`_UNSHOWN`) written as its escape (``\\n``, ``\\x1b``,
    ``\\u202e``): for sentences and logs."""
    text = "" if text is None else str(text)

    def esc(m) -> str:
        c = m.group(0)
        return {"\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c) or (
            "\\x%02x" % ord(c) if ord(c) < 0x100 else "\\u%04x" % ord(c)
        )

    return _UNSHOWN.sub(esc, text)


def shown(text) -> str:
    """``text`` as an approval text shows it: as it is when it is one plain
    line, else as a JSON string (quotes and escapes), so two different
    values never show the same — what a person approves is exactly one
    thing."""
    text = "" if text is None else str(text)
    if text.startswith('"') or _UNSHOWN.search(text):
        return json.dumps(text)
    return text


# --- trust: may this tree's install run as is? ---------------------------------
#: Files that decide what a uv install runs, matched by name anywhere under the
#: step's folder (workspace members and in-repo path sources build too).
_PY_DECIDES = (
    "pyproject.toml",
    "uv.lock",
    "uv.toml",
    "setup.py",
    "setup.cfg",
    "hatch_build.py",
)
#: ...and what a node install runs (every ``package.json``: workspaces run
#: their own lifecycle scripts).
_NODE_DECIDES = (
    "package.json",
    "package-lock.json",
    "npm-shrinkwrap.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    ".pnpmfile.cjs",
    ".pnpmfile.mjs",
    "pnpm-workspace.yaml",
)
#: The package manager's own settings, read from the step's folder AND every
#: folder above it: tracked or not, each one counts.
_SETTINGS = {
    "uv": ("uv.toml", "pyproject.toml", ".python-version", ".python-versions"),
    "npm": (".npmrc",),
    "pnpm": (".npmrc", "pnpm-workspace.yaml", ".pnpmfile.cjs", ".pnpmfile.mjs"),
    "yarn": (".npmrc", ".yarnrc", ".yarnrc.yml"),
}
#: Folders of code yarn 2+ loads by itself (``yarnPath``, ``plugins``).
_YARN_CODE_DIRS = (".yarn/releases/", ".yarn/plugins/")
#: The settings a safe install still obeys and that could make it run code:
#: each must be absent or the same as the trusted copy (uv's are read key by
#: key instead, :data:`_UV_KEYS`).
_SAFE_NEEDS_SAME = {
    "npm": (".npmrc",),
    "pnpm": (".npmrc", "pnpm-workspace.yaml"),
    "yarn": (".npmrc", ".yarnrc", ".yarnrc.yml"),
}
#: A ``.python-version`` line that names a version, never a path (uv runs a
#: path it is given to ask it what it is).
_PLAIN_PIN = re.compile(r"^(?:cpython|pypy|graalpy|python)?[-@]?[0-9][0-9A-Za-z.+-]*$")
#: A ``packageManager`` a corepack shim fetches from the registry (a URL in
#: it would download and run anything).
_PLAIN_PM = re.compile(r"^(?:npm|pnpm|yarn)@[0-9][0-9A-Za-z.+-]*$")
#: The ``[tool.uv]`` / ``uv.toml`` keys a changed file may set for a safe
#: install to run: what resolves, which indexes, which groups. Anything else
#: (``cache-dir``, ``python-install-mirror``, ``keyring-provider``,
#: ``compile-bytecode``, a key this list doesn't know) waits.
_UV_KEYS = frozenset(
    (
        "build-constraint-dependencies",
        "config-settings",
        "config-settings-package",
        "conflicts",
        "constraint-dependencies",
        "default-groups",
        "dependency-groups",
        "dependency-metadata",
        "dev-dependencies",
        "environments",
        "exclude-dependencies",
        "exclude-newer",
        "exclude-newer-package",
        "extra-build-dependencies",
        "extra-index-url",
        "find-links",
        "fork-strategy",
        "index",
        "index-strategy",
        "index-url",
        "managed",
        "no-binary",
        "no-binary-package",
        "no-build",
        "no-build-isolation",
        "no-build-isolation-package",
        "no-build-package",
        "no-index",
        "no-sources",
        "override-dependencies",
        "package",
        "prerelease",
        "python-downloads",
        "python-preference",
        "required-environments",
        "required-version",
        "resolution",
        "sources",
        "workspace",
    )
)
#: A package tarball on a registry over https (``…/-/name-1.0.0.tgz``, the
#: layout every npm registry serves), optionally with yarn's ``#hash``.
_REGISTRY_TGZ = re.compile(
    r"^https://[^/\s?#@]+(?:/[^\s?#@]*)?/-/[^/\s?#@]+\.tgz(?:#[0-9A-Za-z+/=._-]*)?$"
)
#: A dependency spec in package.json that can only come from a registry or
#: the tree itself: a version, range or dist-tag.
_SPEC_PLAIN = re.compile(r"^[0-9A-Za-z.^~<>=|*+\- ]*$")
#: pnpm-lock.yaml: a package resolved by integrity (registry), optionally
#: with a registry tarball.
_PNPM_RES = re.compile(
    r"^\s+resolution: \{integrity: [A-Za-z0-9+/=_-]+(?:, tarball: (\S+))?\}\s*$"
)
#: yarn 2+ yarn.lock: an npm package, a workspace of the tree, or one of
#: yarn's own built-in compatibility patches of an npm package.
_BERRY_RES = re.compile(
    r"^@?[^@\s\"]+@(?:npm:[0-9A-Za-z.+-]+|workspace:[^\s\"]+|patch:@?[^@\s\"]+@npm%3A"
    r"[0-9A-Za-z.+-]+#(?:optional!|~)builtin<compat/[\w-]+>"
    r"(?:::version=[0-9A-Za-z.+-]+&hash=[0-9a-f]+)?)$"
)


@dataclass
class InstallTrust:
    """:func:`install_trust`'s answer. ``files``: every file that decides what
    the install runs, present in the checkout → its git blob id. ``differs``:
    those not the same as in the closest trusted copy (all of them when
    nothing was trusted to compare with). ``why``: one plain clause when not
    trusted. ``against``: what the files were compared with."""

    trusted: bool
    why: str = ""
    files: Dict[str, str] = None  # type: ignore[assignment]
    differs: List[str] = None  # type: ignore[assignment]
    against: str = ""
    #: MindFlock's marks name the tree as someone else's (or built on one):
    #: no node install runs in it until the person approves.
    marked: bool = False

    def __post_init__(self) -> None:
        self.files = dict(self.files or {})
        self.differs = list(self.differs or [])
        self.why = one_line(self.why)


def _ancestors(d: str) -> List[str]:
    """``"a/b"`` → ``["a/b", "a", ""]``."""
    out = [d]
    while d:
        d = d.rpartition("/")[0]
        out.append(d)
    return out


def _join(d: str, name: str) -> str:
    return "%s/%s" % (d, name) if d else name


def _git_out(checkout: str, *args: str, timeout: float = 20) -> Optional[bytes]:
    try:
        cp = subprocess.run(
            _gitutil.pin_argv(["git", "-C", checkout, *args]),
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return cp.stdout if cp.returncode == 0 else None


def _ls_files(checkout: str) -> Set[str]:
    out = _git_out(checkout, "ls-files", "-z")
    return {f for f in (out or b"").decode("utf-8", "replace").split("\0") if f}


def _rev(checkout: str, ref: str) -> str:
    out = _git_out(checkout, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return (out or b"").decode().strip()


def _is_ancestor(checkout: str, a: str, b: str) -> bool:
    try:
        return (
            subprocess.run(
                ["git", "-C", checkout, "merge-base", "--is-ancestor", a, b],
                env=_gitutil.safe_env(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=20,
            ).returncode
            == 0
        )
    except (OSError, subprocess.SubprocessError):
        return False


def _blob_id(path: str) -> str:
    """The git blob id of the file at ``path`` ("" when there is none): the
    same id ``git ls-tree`` names, so a working file and a commit compare."""
    try:
        if os.path.islink(path):
            data = os.readlink(path).encode("utf-8", "surrogateescape")
        elif os.path.isfile(path):
            with open(path, "rb") as f:
                data = f.read()
        else:
            return ""
    except OSError:
        return ""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _backend_paths(checkout: str, steps: Sequence[DepStep]) -> List[str]:
    """An in-tree build backend's own files (``backend-path`` + the module
    ``build-backend`` names), per uv step: ``x.py`` and ``x/`` (a prefix)."""
    try:
        import tomllib
    except ImportError:  # pragma: no cover - py3.10
        return []
    out: List[str] = []
    for s in steps:
        if s.manager != "uv":
            continue
        try:
            with open(os.path.join(checkout, s.dir, "pyproject.toml"), "rb") as f:
                bs = (tomllib.load(f) or {}).get("build-system") or {}
        except (OSError, ValueError):
            continue
        top = str(bs.get("build-backend") or "").split(":")[0].split(".")[0]
        for p in bs.get("backend-path") or []:
            p = os.path.normpath(str(p)).replace(os.sep, "/").strip("/")
            if p.startswith("..") or os.path.isabs(p):
                continue
            base = _join(s.dir, "" if p == "." else p).strip("/")
            if top:
                out += [_join(base, top + ".py"), _join(base, top) + "/"]
            else:
                out.append((base + "/") if base else "")
    return [p for p in out if p]


def _rc_values(path: str, keys: Sequence[str]) -> List[str]:
    """The values of ``key=v`` / ``key: v`` / ``key v`` lines (any of
    ``keys``, indentation allowed) in the small settings file at ``path``."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read(256 * 1024).splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        m = re.match(
            r"^\s*-?\s*(%s)\s*[:=\s]\s*(.+?)\s*$" % "|".join(map(re.escape, keys)),
            ln,
        )
        if m:
            out.append(m.group(2).strip("'\""))
    return out


def _named_code_paths(checkout: str, steps: Sequence[DepStep]) -> List[str]:
    """Files of the tree a step's settings name as code to run, whatever they
    are called: hatch build / metadata hooks (``[tool.hatch…hooks.custom]
    path``), yarn's ``yarnPath`` / ``yarn-path`` and plugin ``path``,
    pnpm's ``pnpmfile``. Repo-relative; ones outside the tree are left out."""
    out: List[str] = []

    def add(base: str, p: str) -> None:
        if p and _stays_inside(base or ".", p):
            out.append(posixpath.normpath(posixpath.join(base or ".", p)))

    for s in steps:
        if s.manager == "uv":
            data = _toml(os.path.join(checkout, s.dir, "pyproject.toml"))
            hatch = ((data or {}).get("tool") or {}).get("hatch") or {}
            if not isinstance(hatch, dict):
                continue
            build = hatch.get("build") or {}
            hooks = [(build.get("hooks") or {}).get("custom")]
            for t in (build.get("targets") or {}).values():
                if isinstance(t, dict):
                    hooks.append((t.get("hooks") or {}).get("custom"))
            hooks.append(
                ((hatch.get("metadata") or {}).get("hooks") or {}).get("custom")
            )
            for h in hooks:
                if isinstance(h, dict):
                    add(s.dir, str(h.get("path") or "hatch_build.py"))
            continue
        for a in _ancestors(s.dir):
            here = os.path.join(checkout, a)
            if s.manager == "yarn":
                for v in _rc_values(
                    os.path.join(here, ".yarnrc.yml"), ("yarnPath", "path")
                ):
                    add(a, v)
                for v in _rc_values(os.path.join(here, ".yarnrc"), ("yarn-path",)):
                    add(a, v)
            if s.manager == "pnpm":
                for name in (".npmrc", "pnpm-workspace.yaml"):
                    for v in _rc_values(
                        os.path.join(here, name), ("pnpmfile", "global-pnpmfile")
                    ):
                        add(a, v)
    return sorted(set(out))


def _decides(rel: str, steps: Sequence[DepStep], extra: Sequence[str]) -> bool:
    """Whether repo-relative ``rel`` decides what one of ``steps`` runs."""
    parts = rel.split("/")
    if any(p.lower() == ".venv" for p in parts):
        # uv runs the interpreter in a project's .venv: a committed one (a
        # folder, or a link to a folder of the tree) is the tree's code.
        return any(s.manager == "uv" for s in steps)
    if "node_modules" in parts[:-1]:
        return False
    d, _sep, base = rel.rpartition("/")
    # By name in any case: a case-insensitive disk (macOS) reads
    # PYPROJECT.toml as pyproject.toml.
    base = base.lower()
    for s in steps:
        under = not s.dir or rel.startswith(s.dir + "/")
        names = _PY_DECIDES if s.manager == "uv" else _NODE_DECIDES
        if under and base in names:
            return True
        ancestors = _ancestors(s.dir)
        if d in ancestors and base in _SETTINGS.get(s.manager, ()):
            return True
        if s.manager == "yarn" and any(
            rel.startswith(_join(a, c)) for a in ancestors for c in _YARN_CODE_DIRS
        ):
            return True
    return any(rel == e or (e.endswith("/") and rel.startswith(e)) for e in extra)


def _probe_paths(steps: Sequence[DepStep], extra: Sequence[str]) -> Set[str]:
    """Settings files that count even untracked (``.python-version`` usually
    is): looked for by name in each step's folder and every one above."""
    out = {e for e in extra if not e.endswith("/")}
    for s in steps:
        for a in _ancestors(s.dir):
            out.update(_join(a, n) for n in _SETTINGS.get(s.manager, ()))
    return out


#: Links followed to what they point at, at most.
_LINK_HOPS = 8


def _link_target(rel: str, text: str) -> Optional[str]:
    """The repo-relative path the link at ``rel`` (whose text is ``text``)
    names, or None when it leaves the repository."""
    if not text or text.startswith("/"):
        return None
    tgt = posixpath.normpath(posixpath.join(posixpath.dirname(rel), text))
    if tgt in (".", "..") or tgt.startswith("../"):
        return None
    return tgt


def _work_value(root: str, rel: str, hops: int = 0) -> str:
    """What decides about the working file ``rel``: its blob id, or for a
    link ``link:<blob id of what it points at>`` (``link?:<text>`` when that
    is outside the repository or can't be read), "" when it is absent."""
    full = os.path.join(root, rel)
    if os.path.islink(full):
        try:
            text = os.readlink(full)
        except OSError:
            return ""
        tgt = _link_target(rel, text) if hops < _LINK_HOPS else None
        v = _work_value(root, tgt, hops + 1) if tgt else ""
        if not v or v.startswith("link?:"):
            return "link?:" + text
        return "link:" + v.rpartition(":")[2]
    if hops and os.path.realpath(full) != os.path.join(os.path.realpath(root), rel):
        return ""  # reached through a linked folder: git has no such file
    return _blob_id(full)


def _work_files(
    root: str, names: Iterable[str], steps, extra
) -> Tuple[Dict[str, str], Set[str]]:
    """``(path → blob id, tracked paths)`` of the deciding files in the
    working copy at ``root`` (a link: what it points at, :func:`_work_value`)."""
    tracked = {n for n in names if _decides(n, steps, extra)}
    paths = tracked | {
        p for p in _probe_paths(steps, extra) if os.path.lexists(os.path.join(root, p))
    }
    files = {}
    for p in paths:
        blob = _work_value(root, p)
        if blob:
            files[p] = blob
    return files, tracked


def _ref_value(
    checkout: str, entries: Dict[str, Tuple[str, str]], rel: str, hops: int = 0
) -> str:
    """:func:`_work_value` for ``rel`` in a commit's listing ``entries``."""
    mode, sha = entries.get(rel, ("", ""))
    if not sha:
        return ""
    if mode != "120000":
        return sha
    text = (_git_out(checkout, "cat-file", "blob", sha) or b"").decode(
        "utf-8", "surrogateescape"
    )
    tgt = _link_target(rel, text) if hops < _LINK_HOPS else None
    v = _ref_value(checkout, entries, tgt, hops + 1) if tgt else ""
    if not v or v.startswith("link?:"):
        return "link?:" + text
    return "link:" + v.rpartition(":")[2]


def _ref_files(checkout: str, sha: str, steps, extra) -> Optional[Dict[str, str]]:
    out = _git_out(checkout, "ls-tree", "-r", "-z", "--full-tree", sha)
    if out is None:
        return None
    entries: Dict[str, Tuple[str, str]] = {}
    for rec in out.decode("utf-8", "surrogateescape").split("\0"):
        meta, _tab, path = rec.partition("\t")
        bits = meta.split()
        if len(bits) == 3 and bits[1] == "blob":
            entries[path] = (bits[0], bits[2])
    files = {}
    for path in entries:
        if _decides(path, steps, extra):
            v = _ref_value(checkout, entries, path)
            if v:
                files[path] = v
    return files


def _diff(a: Dict[str, str], b: Dict[str, str]) -> List[str]:
    return sorted(p for p in set(a) | set(b) if a.get(p) != b.get(p))


def install_trust(
    checkout: str,
    steps: Sequence[DepStep],
    *,
    sources: Sequence[str] = (),
    refs: Sequence[str] = (),
    extra: Sequence[str] = (),
    untrusted: str = "",
) -> InstallTrust:
    """Whether ``checkout``'s install of ``steps`` may run as it is.

    Trusted when every file that decides what the install runs (see the
    module doc; ``extra`` adds repo-relative paths, a trailing ``/`` a
    folder) is the same as in one of ``sources`` (checkouts the person
    installed from: their working files), or as in one of ``refs`` (trusted
    commits, resolved in ``checkout``'s repository), or the checkout's HEAD is
    reachable from one of ``refs`` and its deciding files are those of HEAD
    (untracked ones the same as the first source's). ``untrusted`` (a plain
    clause, e.g. a pull request by someone else) answers no whatever the files
    say. Never raises; anything it can't read counts as different."""
    steps = list(steps)
    extra = (
        list(extra)
        + _backend_paths(checkout, steps)
        + _named_code_paths(checkout, steps)
    )
    mine, tracked = _work_files(checkout, _ls_files(checkout), steps, extra)
    if untrusted:
        return InstallTrust(False, untrusted, mine, sorted(mine), marked=True)
    loose = sorted(p for p, v in mine.items() if v.startswith("link?:"))
    if loose:
        return InstallTrust(
            False,
            "%s %s a link to somewhere MindFlock can't compare"
            % (", ".join(loose[:4]), "is" if len(loose) == 1 else "are"),
            mine,
            loose,
        )
    best: Optional[Tuple[List[str], str]] = None
    first_src: Optional[Dict[str, str]] = None
    for src in sources:
        if not src or not os.path.isdir(src):
            continue
        if os.path.realpath(src) == os.path.realpath(checkout):
            continue
        theirs, _t = _work_files(src, _ls_files(src), steps, extra)
        if first_src is None:
            first_src = theirs
        diff = _diff(mine, theirs)
        if not diff:
            return InstallTrust(True, "", mine, [], src)
        if best is None or len(diff) < len(best[0]):
            best = (diff, src)
    head = _rev(checkout, "HEAD")
    head_files = _ref_files(checkout, head, steps, extra) if head else None
    untracked = {p: b for p, b in mine.items() if p not in tracked}
    untracked_ok = all((first_src or {}).get(p) == b for p, b in untracked.items())
    for ref in refs:
        sha = _rev(checkout, ref) if ref else ""
        if not sha:
            continue
        theirs = _ref_files(checkout, sha, steps, extra)
        if theirs is None:
            continue
        diff = _diff(mine, theirs)
        if not diff:
            return InstallTrust(True, "", mine, [], ref)
        if (
            head_files is not None
            and untracked_ok
            and not _diff({p: b for p, b in mine.items() if p in tracked}, head_files)
            and _is_ancestor(checkout, head, sha)
        ):
            return InstallTrust(True, "", mine, [], ref)
        if best is None or len(diff) < len(best[0]):
            best = (diff, ref)
    if best is None:
        return InstallTrust(
            False,
            "there is no checkout or commit you already installed from to compare it with",
            mine,
            sorted(mine),
        )
    diff, against = best
    shown = ", ".join(diff[:4]) + (
        " and %d more" % (len(diff) - 4) if len(diff) > 4 else ""
    )
    return InstallTrust(
        False,
        "%s %s not the same as in %s"
        % (shown, "is" if len(diff) == 1 else "are", against),
        mine,
        diff,
        against,
    )


def _https(v) -> bool:
    return isinstance(v, str) and v.startswith("https://") and not re.search(r"\s", v)


def _stays_inside(base: str, rel: str) -> bool:
    """Whether the relative path ``rel`` (from folder ``base`` of a tree)
    stays inside the tree."""
    if not isinstance(rel, str) or rel.startswith("/") or "\\" in rel:
        return False
    tgt = posixpath.normpath(posixpath.join(base, rel))
    return not (tgt == ".." or tgt.startswith("../"))


def _toml(path: str):
    try:
        import tomllib
    except ImportError:  # pragma: no cover - py3.10
        return None
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except (OSError, ValueError):
        return None


def _uv_lock_why(path: str, rel: str) -> str:
    """Why ``uv.lock`` at ``path`` can't be installed safely, or "": every
    package must come from a registry (or a direct wheel) over https, or be
    the tree's own (never installed by a safe install)."""
    data = _toml(path)
    if not isinstance(data, dict):
        return "%s can't be read" % rel
    pkgs = data.get("package") or []
    if not isinstance(pkgs, list):
        return "%s can't be read" % rel
    for p in pkgs:
        if not isinstance(p, dict):
            return "%s can't be read" % rel
        name = str(p.get("name") or "?")
        src = p.get("source")
        if not isinstance(src, dict) or len(src) != 1:
            return "%s doesn't say where %s comes from" % (rel, name)
        ((kind, where),) = src.items()
        local = kind in ("virtual", "editable", "directory", "path")
        if kind in ("registry", "url"):
            if not _https(where):
                return "%s takes %s from %s, not over https" % (rel, name, where)
        elif not local:
            return "%s takes %s from %s" % (rel, name, kind)
        arts = [p.get("sdist")] + list(p.get("wheels") or [])
        for a in arts:
            if a is None:
                continue
            if not isinstance(a, dict):
                return "%s can't be read" % rel
            if "url" in a and not _https(a["url"]):
                return "%s takes %s from %s" % (rel, name, a["url"])
            if "path" in a and not local:
                return "%s takes %s from a file" % (rel, name)
    return ""


def _uv_settings_why(full: str, rel: str) -> str:
    """Why a changed ``pyproject.toml`` (its ``[tool.uv]``) or ``uv.toml``
    can't be shown harmless for a safe install, or ""."""
    data = _toml(full)
    if not isinstance(data, dict):
        return "%s can't be read" % rel
    if rel.rpartition("/")[2] == "pyproject.toml":
        data = (
            (data.get("tool") or {}).get("uv")
            if isinstance(data.get("tool"), dict)
            else {}
        )
        data = data if data is not None else {}
    if not isinstance(data, dict):
        return "%s can't be read" % rel
    odd = sorted(k for k in data if k not in _UV_KEYS)
    if odd:
        return "%s sets %s, which MindFlock can't show is harmless" % (
            rel,
            ", ".join(odd[:3]),
        )
    return ""


def _pins(path: str) -> Optional[List[str]]:
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = [ln.strip() for ln in f.read(4096).splitlines()]
    except OSError:
        return None
    return [ln for ln in lines if ln and not ln.startswith("#")]


def _spec_ok(v, base: str) -> bool:
    """A package.json dependency spec that can only come from a registry or
    the tree (``base``: the step's folder): never git, a URL or a shorthand."""
    if not isinstance(v, str):
        return False
    if _SPEC_PLAIN.match(v):
        return True
    if v.startswith("npm:"):
        name, at, rng = v[4:].rpartition("@")
        return bool(name and at) and bool(_SPEC_PLAIN.match(rng)) and ":" not in name
    if v.startswith(("workspace:", "catalog:")):
        rest = v.partition(":")[2]
        return bool(_SPEC_PLAIN.match(rest)) or _stays_inside(base, rest)
    if v.startswith(("file:", "link:")):
        return _stays_inside(base, v.partition(":")[2])
    return False


def _package_json_why(here: str, rel: str, base: str) -> str:
    try:
        with open(os.path.join(here, "package.json"), encoding="utf-8") as f:
            pkg = json.load(f)
    except (OSError, ValueError):
        return "%s can't be read" % rel
    if not isinstance(pkg, dict):
        return "%s can't be read" % rel
    pm = pkg.get("packageManager")
    if pm is not None and not _PLAIN_PM.match(str(pm)):
        return "%s's packageManager is not a plain version" % rel
    dev = (
        (pkg.get("devEngines") or {}) if isinstance(pkg.get("devEngines"), dict) else {}
    )
    dpm = dev.get("packageManager")
    for e in dpm if isinstance(dpm, list) else [dpm]:
        if e is None:
            continue
        ver = e.get("version", "") if isinstance(e, dict) else e
        if not isinstance(ver, str) or not _SPEC_PLAIN.match(ver):
            return "%s's devEngines.packageManager is not a plain version" % rel
    return _deps_why(pkg, rel, base)


#: A version npm can only fetch from the registry it is set to (a lockfile
#: v1 entry with no ``resolved``): ``1.2.3``, ``1.2.3-rc.1+build``.
_PLAIN_VERSION = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.+-]*)?$")

_DEP_FIELDS = (
    "dependencies",
    "devDependencies",
    "optionalDependencies",
    "peerDependencies",
)


def _deps_why(e: dict, rel: str, base: str) -> str:
    """Why a package.json-shaped dict (a ``package.json``, or a lockfile's
    entry for the root or a workspace folder) asks for something other than
    a registry version or a folder of the tree, or ""."""
    for field in _DEP_FIELDS:
        deps = e.get(field) or {}
        if not isinstance(deps, dict):
            return "%s can't be read" % rel
        for name, spec in deps.items():
            if not _spec_ok(spec, base):
                return "%s takes %s from %s, not a registry" % (rel, name, spec)
    return ""


def _npm_lock_why(path: str, rel: str, base: str) -> str:
    """Why an npm lockfile can't be installed safely, or "": parsed as JSON
    (an escaped ``g\\u0069t+`` is still git), and every package in it a
    registry tarball over https whatever its flags say (``inBundle`` /
    ``bundled`` / ``dev`` / ``optional``: npm fetches what ``resolved``
    names either way), a v1 entry with no ``resolved`` a plain version, and
    a folder of the tree only as a workspace whose own ``package.json`` and
    lockfile entry ask for registry versions too (checked like the root)."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "%s can't be read" % rel
    if not isinstance(data, dict) or data.get("lockfileVersion") not in (1, 2, 3):
        return "%s can't be read" % rel
    pk = data.get("packages")
    if pk is not None and not isinstance(pk, dict):
        return "%s can't be read" % rel
    here = os.path.dirname(path)
    folders: List[str] = []
    for key, e in (pk or {}).items():
        if not isinstance(e, dict) or not isinstance(key, str):
            return "%s can't be read" % rel
        if key == "":
            why = _deps_why(e, rel, base)
            if why:
                return why
            continue
        if "node_modules/" not in "/" + key:
            # A workspace folder of the tree: asks like the root does.
            if not _stays_inside(base, key):
                return "%s names a folder outside the repository" % rel
            why = _deps_why(e, rel, base)
            if why:
                return why
            folders.append(key)
            continue
        if e.get("link"):
            r = e.get("resolved")
            if not _stays_inside(base, r):
                return "%s links %s to outside the repository" % (rel, key)
            folders.append(str(r))
            continue
        r = e.get("resolved")
        if not (isinstance(r, str) and _REGISTRY_TGZ.match(r)):
            return "%s takes %s from %s, not a registry" % (
                rel,
                key.rpartition("node_modules/")[2],
                r or "an unnamed place",
            )
    for folder in dict.fromkeys(folders):
        sub = os.path.normpath(os.path.join(here, folder))
        if os.path.lexists(os.path.join(sub, "package.json")):
            why = _package_json_why(sub, posixpath.join(folder, "package.json"), base)
            if why:
                return why

    def walk(deps) -> str:
        if deps is None:
            return ""
        if not isinstance(deps, dict):
            return "%s can't be read" % rel
        for name, e in deps.items():
            if not isinstance(e, dict):
                return "%s can't be read" % rel
            r = e.get("resolved")
            ver = e.get("version")
            if r is not None and not (isinstance(r, str) and _REGISTRY_TGZ.match(r)):
                return "%s takes %s from %s, not a registry" % (rel, name, r)
            if not (isinstance(ver, str) and _PLAIN_VERSION.match(ver)):
                return "%s takes %s from %s, not a registry" % (rel, name, ver)
            why = walk(e.get("dependencies"))
            if why:
                return why
        return ""

    return walk(data.get("dependencies"))


def _pnpm_lock_why(text: str, rel: str) -> str:
    if "\\" in text or re.search(r"(?:^|[\s:\[{,])[&*!][^\s'\",\]}]", text, re.M):
        return "%s uses YAML MindFlock doesn't read" % rel
    for line in text.splitlines():
        if "resolution" not in line:
            continue
        m = _PNPM_RES.match(line)
        if not m or (m.group(1) and not _REGISTRY_TGZ.match(m.group(1))):
            return "%s resolves a package other than from a registry (%s)" % (
                rel,
                line.strip()[:80],
            )
    return ""


def _yarn_blocks(text: str) -> List[Tuple[str, List[str]]]:
    blocks: List[Tuple[str, List[str]]] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line[:1].isspace():
            blocks.append((line.rstrip(), []))
        elif blocks:
            blocks[-1][1].append(line)
    return blocks


def _yarn_lock_why(text: str, rel: str) -> str:
    if "\\" in text:
        return "%s uses quoting MindFlock doesn't read" % rel
    berry = any(h == "__metadata:" for h, _b in _yarn_blocks(text))
    for head, body in _yarn_blocks(text):
        if head == "__metadata:":
            continue
        key = "resolution:" if berry else "resolved "
        vals = [
            ln.strip()[len(key) :].strip().strip('"')
            for ln in body
            if ln.startswith("  ")
            and not ln.startswith("   ")
            and ln.strip().startswith(key)
        ]
        ok = _BERRY_RES if berry else _REGISTRY_TGZ
        if len(vals) != 1 or not ok.match(vals[0]):
            return "%s resolves %s other than from a registry" % (
                rel,
                head.rstrip(":")[:80],
            )
    return ""


def safe_install_command(
    step: DepStep, checkout: str, trust: InstallTrust, *, all_groups: bool = False
) -> Tuple[Optional[List[str]], str]:
    """``(argv, "")``: ``step``'s install with every way of running the
    tree's code switched off — or ``(None, why)`` when MindFlock can't show
    that for this tree (an allow-list: what isn't shown safe waits).

    In a tree the marks name as someone else's (``trust.marked``) npm,
    pnpm and yarn get none: only uv's runs there.
    """
    if trust.marked and step.manager != "uv":
        return None, (
            "this tree is not yours, and %s can run a package's code even with "
            "scripts switched off, so nothing installs before you approve"
            % step.manager
        )
    argv, why = _safe_install(step, checkout, trust, all_groups)
    return argv, one_line(why)


def _safe_install(
    step: DepStep, checkout: str, trust: InstallTrust, all_groups: bool
) -> Tuple[Optional[List[str]], str]:
    """:func:`safe_install_command`'s checks (the person's own tree, or uv).

    uv: ``--frozen`` (no resolution), ``--no-build`` (nothing is built: no
    build backend, no ``setup.py``), ``--no-install-project`` /
    ``--no-install-workspace`` / ``--no-install-local`` (nothing of the tree
    is installed), ``--no-python-downloads``; only when ``uv.lock`` takes
    every package from a registry over https (or is the tree's own), the tree
    carries nothing named ``.venv`` (any case: a folder, or a link to one),
    no ``.python-version`` names an interpreter inside the tree (or, changed,
    any path), and a changed ``uv.toml`` / ``[tool.uv]`` sets only keys of
    :data:`_UV_KEYS`. npm / pnpm / yarn: ``--ignore-scripts`` (pnpm also
    ``--ignore-pnpmfile``; yarn 2+ ``--mode=skip-build``); only when every
    lockfile the tool reads (npm: ``npm-shrinkwrap.json`` and
    ``package-lock.json``) takes every package from a registry tarball over
    https, whatever the entry's flags say (a git dependency's ``prepare``
    runs even with scripts off, bundled or not), the step's ``package.json``
    and every workspace's ask for registry versions only, the tool's
    settings (``.npmrc``, ``.yarnrc*``, ``pnpm-workspace.yaml``, yarn 2+'s
    own release and plugins) are unchanged, and ``packageManager`` names a
    registry version."""
    differs = set(trust.differs)
    here = os.path.join(checkout, step.dir)
    ancestors = _ancestors(step.dir)

    def changed(rel: str) -> bool:
        return rel in trust.files and rel in differs

    for a in ancestors:
        for n in _SAFE_NEEDS_SAME.get(step.manager, ()):
            if changed(_join(a, n)):
                return None, "%s changed, and it can make the install run code" % (
                    _join(a, n)
                )
    if step.manager == "uv":
        venv = sorted(
            p
            for p in _ls_files(checkout)
            if any(part.lower() == ".venv" for part in p.split("/"))
        )
        if venv:
            return None, "the branch carries %s, and uv runs the interpreter in it" % (
                venv[0]
            )
        lock = _join(step.dir, "uv.lock")
        if not os.path.isfile(os.path.join(checkout, lock)):
            return None, "there is no uv.lock to install from without resolving"
        why = _uv_lock_why(os.path.join(checkout, lock), lock)
        if why:
            return None, why
        for a in ancestors:
            for n in (".python-version", ".python-versions"):
                rel = _join(a, n)
                full = os.path.join(checkout, rel)
                if not os.path.lexists(full):
                    continue
                pins = _pins(full)
                if pins is None:
                    return None, "%s can't be read" % rel
                for pin in pins:
                    if _PLAIN_PIN.match(pin):
                        continue
                    into = not os.path.isabs(pin) or (
                        os.path.realpath(pin) + os.sep
                    ).startswith(os.path.realpath(checkout) + os.sep)
                    if into or changed(rel):
                        return None, "%s names an interpreter uv would run" % rel
            for n in ("pyproject.toml", "uv.toml"):
                rel = _join(a, n)
                full = os.path.join(checkout, rel)
                if os.path.lexists(full) and changed(rel):
                    why = _uv_settings_why(full, rel)
                    if why:
                        return None, why
        argv = ["uv", "sync", "--frozen"]
        if all_groups:
            argv.append("--all-groups")
        return (
            argv
            + [
                "--no-build",
                "--no-install-project",
                "--no-install-workspace",
                "--no-install-local",
                "--no-python-downloads",
            ],
            "",
        )
    if step.manager == "yarn":
        for p in differs:
            if any(
                p.startswith(_join(a, c)) for a in ancestors for c in _YARN_CODE_DIRS
            ):
                return None, "%s changed, and yarn runs it" % p
    for p in _named_code_paths(checkout, [step]):
        if p in differs:
            return None, "%s changed, and %s runs it" % (p, step.manager)
    base = step.dir or "."
    why = _package_json_why(here, _join(step.dir, "package.json"), base)
    if why:
        return None, why
    if step.manager == "npm":
        names = ("npm-shrinkwrap.json", "package-lock.json")
    else:
        names = (step.lockfile,)
    seen = False
    for n in names:
        full = os.path.join(here, n)
        rel = _join(step.dir, n)
        if not os.path.lexists(full):
            continue
        seen = True
        if step.manager == "npm":
            why = _npm_lock_why(full, rel, base)
        else:
            try:
                with open(full, encoding="utf-8") as f:
                    text = f.read()
            except (OSError, ValueError):
                return None, "%s can't be read" % rel
            check = _pnpm_lock_why if step.manager == "pnpm" else _yarn_lock_why
            why = check(text, rel)
        if why:
            return None, why
    if not seen:
        return None, "there is no lockfile to install from without resolving"
    if step.manager == "pnpm":
        return [
            "pnpm",
            "install",
            "--frozen-lockfile",
            "--prefer-offline",
            "--ignore-scripts",
            "--ignore-pnpmfile",
        ], ""
    if step.manager == "yarn":
        if os.path.exists(os.path.join(here, ".yarnrc.yml")):
            return ["yarn", "install", "--immutable", "--mode=skip-build"], ""
        return [
            "yarn",
            "install",
            "--frozen-lockfile",
            "--prefer-offline",
            "--ignore-scripts",
        ], ""
    return [
        "npm",
        "ci",
        "--ignore-scripts",
        "--prefer-offline",
        "--no-audit",
        "--no-fund",
    ], ""


def tree_id(folder: str, skip: Sequence[str] = ()) -> str:
    """An id of everything in ``folder``'s worktree as it is now: its commit's
    git tree, and the raw bytes, mode or link target of every tracked file and
    of every new one git doesn't ignore, submodules and nested repositories
    walked into. "" when it can't be worked out.

    The files are read here, never through git's index: a pull request's
    ``.gitattributes`` (``ident``, ``text``) makes git see two different files
    as one, a filter would run, and an index can say "assume unchanged". Left
    out: MindFlock's own scratch files and ``skip`` (the commit's version of
    those still counts), and new files git ignores."""
    from backend.workspace_setup import WORKSPACE_ARTIFACTS

    def git(*args: str) -> Optional[bytes]:
        try:
            cp = subprocess.run(
                _gitutil.pin_argv(
                    ["git", "-c", "core.fsmonitor=false", "-C", folder, *args]
                ),
                env=_gitutil.safe_env(),
                capture_output=True,
                timeout=120,
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        return cp.stdout if cp.returncode == 0 else None

    if not folder or not os.path.isdir(folder):
        return ""
    top = git("rev-parse", "--show-toplevel")
    tree = git("rev-parse", "--verify", "HEAD^{tree}")
    if not top or not tree:
        return ""
    root = top.rstrip(b"\r\n")
    listing = git(
        "-C", os.fsdecode(root), "ls-files", "-z", "-c", "-o", "--exclude-standard"
    )
    if listing is None:
        return ""
    own = tuple(
        os.fsencode(a.strip("/").lower()) for a in (*WORKSPACE_ARTIFACTS, *skip)
    )
    total = hashlib.sha256()

    def add(rel: bytes) -> None:
        low = rel.lower()
        if any(low == o or low.startswith(o + b"/") for o in own):
            return
        path = os.path.join(root, rel)
        try:
            st = os.lstat(path)
        except (FileNotFoundError, NotADirectoryError):
            total.update(b"gone %s\0" % rel)
            return
        if stat.S_ISDIR(st.st_mode):
            # A submodule or a repository in the tree: git names it only.
            for name in sorted(os.listdir(path)):
                if name != b".git":
                    add(os.path.join(rel, name))
            return
        if stat.S_ISLNK(st.st_mode):
            what = b"link " + hashlib.sha256(os.readlink(path)).hexdigest().encode()
        elif stat.S_ISREG(st.st_mode):
            with open(path, "rb") as f:
                body = hashlib.file_digest(f, "sha256").hexdigest().encode()
            what = (b"exec " if st.st_mode & 0o100 else b"file ") + body
        else:
            what = b"special"
        total.update(b"%s %s\0" % (what, rel))

    try:
        for rel in sorted(set(listing.split(b"\0")) - {b""}):
            add(rel.rstrip(b"/"))
    except OSError:
        return ""
    return "%s, files %s" % (tree.decode().strip(), total.hexdigest())


def install_text(
    held: Sequence[Tuple[str, List[str]]],
    files: Dict[str, str],
    commands: Sequence[str] = (),
) -> str:
    """The exact text a person approves for a held install: what runs
    (``held``: ``(folder, argv)``; then ``commands``), and every file that
    decides what it runs with its git blob id — a changed file is a new
    text, so it asks again."""
    lines = [
        "install in %s: %s" % (shown(d or "."), " ".join(shown(a) for a in argv))
        for d, argv in held
    ]
    lines += [("then run: %s" if held else "run: %s") % shown(c) for c in commands]
    if files:
        lines.append("with these files:")
        lines += ["  %s %s" % (shown(p), shown(files[p])) for p in sorted(files)]
    return "\n".join(lines)


def install_sentence(
    trust: InstallTrust,
    safe: Sequence[Tuple[DepStep, Optional[List[str]], str]],
    commands: Sequence[str] = (),
) -> str:
    """The one plain sentence that says what waits and why, for a tree whose
    install isn't trusted: ``safe`` is each step with its safe install (or
    None and why not)."""
    why = trust.why or "this branch's install is not one you trusted"
    if safe and commands:
        wait = "The full install and the setup commands after it wait"
    elif safe:
        wait = "The full install waits"
    else:
        wait = "The setup commands wait"
    ok = [s.name for s, argv, _w in safe if argv]
    no = ["%s (%s)" % (s.name, w) for s, argv, w in safe if not argv]
    if not safe:
        did = "MindFlock ran nothing"
    elif not no:
        did = (
            "MindFlock installed the dependencies with scripts and builds "
            "switched off, so none of the repository's code ran"
        )
    elif not ok:
        did = "MindFlock installed nothing: %s" % "; ".join(no)
    else:
        did = (
            "MindFlock installed %s with scripts and builds switched off, and "
            "nothing for %s" % (", ".join(ok), "; ".join(no))
        )
    return one_line("%s for your approval because %s; %s." % (wait, why, did))
