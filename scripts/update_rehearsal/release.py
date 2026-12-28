"""A local stand-in for github.com/MindFlock/MindFlock.

Two commits in a scratch bare repository: the v0.24.0 tag's tree, tagged
``v0.24.0``, and on top of it the tree of THIS checkout as it is on disk now
(committed or not: a scratch index adds every file git does not ignore),
tagged ``v1.0.0``. ``MINDFLOCK_INSTALL_REPO=file://<it>`` makes every
installer (install.sh, ``mindflock update``) install from it; nothing is
pushed to or fetched from the real repository. The commit ids differ from the
real ones; the files are the same.
"""

from __future__ import annotations

import os
import subprocess
import tarfile
import tempfile
from pathlib import Path
from typing import Dict

ROOT = Path(__file__).resolve().parents[2]

GIT_ENV = {
    "GIT_AUTHOR_NAME": "rehearsal",
    "GIT_AUTHOR_EMAIL": "rehearsal@example.invalid",
    "GIT_COMMITTER_NAME": "rehearsal",
    "GIT_COMMITTER_EMAIL": "rehearsal@example.invalid",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}

OLD_TAG = "v0.24.0"
NEW_TAG = "v1.0.0"


def git(cwd: Path, *args: str, env: Dict[str, str] = None, **kw) -> str:
    e = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    e.update(GIT_ENV)
    e.update(env or {})
    return subprocess.run(
        ["git", *args], cwd=str(cwd), env=e, check=True, capture_output=True, **kw
    ).stdout


def has_old_tag() -> bool:
    try:
        git(ROOT, "rev-parse", "--verify", "-q", OLD_TAG + "^{commit}")
        return True
    except subprocess.CalledProcessError:
        return False


def working_tree() -> str:
    """The tree of this checkout as it is on disk (a scratch index, so the
    real index and the stash are untouched)."""
    with tempfile.TemporaryDirectory(prefix="mfup-idx-") as d:
        env = {"GIT_INDEX_FILE": str(Path(d) / "index")}
        git(ROOT, "read-tree", "HEAD", env=env)
        git(ROOT, "add", "-A", ".", env=env)
        return git(ROOT, "write-tree", env=env, text=True).strip()


def _unpack(treeish: str, dest: Path) -> None:
    raw = git(ROOT, "archive", "--format=tar", treeish)
    with tempfile.TemporaryFile() as f:
        f.write(raw)
        f.seek(0)
        with tarfile.open(fileobj=f) as tar:
            tar.extractall(dest, filter="tar")


def build(root: Path) -> Dict[str, str]:
    """``{"repo": file URL, OLD_TAG: commit, NEW_TAG: commit, "tree": tree}``."""
    src = root / "release-src"
    src.mkdir(parents=True)
    git(src, "init", "-q", "-b", "main")
    _unpack(OLD_TAG, src)
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "MindFlock 0.24.0")
    git(src, "tag", "-a", OLD_TAG, "-m", OLD_TAG)
    old = git(src, "rev-parse", "HEAD", text=True).strip()
    tree = working_tree()
    git(src, "rm", "-rq", ".")
    _unpack(tree, src)
    git(src, "add", "-A")
    git(src, "commit", "-q", "-m", "MindFlock 1.0 (this checkout)")
    git(src, "tag", "-a", NEW_TAG, "-m", NEW_TAG)
    new = git(src, "rev-parse", "HEAD", text=True).strip()
    bare = root / "MindFlock.git"
    git(root, "clone", "-q", "--bare", str(src), str(bare))
    return {
        "repo": "file://%s" % bare,
        OLD_TAG: old,
        NEW_TAG: new,
        "tree": tree,
        "src": str(src),
    }
