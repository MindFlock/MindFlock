"""The person's project: a bare "remote" and a checkout of it in the home."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Dict

REPO_URL = "https://github.com/acme/demo.git"


def seed_bare(root: Path) -> Path:
    bare = root / "demo.git"
    seed = root / "demo-seed"
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(
        ["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True, env=env
    )
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True, env=env)
    (seed / "README.md").write_text("# demo\n")
    (seed / "app.py").write_text("print('hello')\n")
    g = [
        "git",
        "-C",
        str(seed),
        "-c",
        "user.name=seed",
        "-c",
        "user.email=seed@example.invalid",
    ]
    subprocess.run(g + ["add", "-A"], check=True, env=env)
    subprocess.run(g + ["commit", "-q", "-m", "seed"], check=True, env=env)
    subprocess.run(g + ["push", "-q", str(bare), "main"], check=True, env=env)
    return bare


def clone_into(computer, bare: Path) -> Path:
    """A checkout of the project in ``computer``'s home, its origin the
    GitHub URL (rewritten to ``bare`` by the sandbox's git config, so a push
    lands in the scratch remote, never on GitHub)."""
    gc = computer.scratch / "gitconfig"
    gc.write_text(gc.read_text() + '[url "%s"]\n\tinsteadOf = %s\n' % (bare, REPO_URL))
    dest = computer.home / "demo"
    env: Dict[str, str] = dict(
        os.environ, GIT_CONFIG_GLOBAL=str(gc), GIT_CONFIG_NOSYSTEM="1"
    )
    subprocess.run(["git", "clone", "-q", REPO_URL, str(dest)], check=True, env=env)
    return dest
