"""The one short temp root for tests that need a real folder with a short
path: a tmux socket (about 100 bytes at most on macOS and Linux), a scratch
home or repository that must not sit under pytest's long tmp_path (macOS
puts it under /var/folders/…, which resolves to /private/var/folders/…).

Every such test asks :func:`root` or :func:`mkdtemp`, never a literal path:
``/tmp`` exists on macOS (a link to /private/tmp, resolved here so paths
compare equal to what git and the server report) and on Linux; Windows has
no ``/tmp``, so there it is the system temp folder.

``MF_TEST_SHORT_TMP`` points every such test at another root, to show that
nothing depends on where this one is (keep it short: sockets go in it)."""

from __future__ import annotations

import os
import tempfile

ENV = "MF_TEST_SHORT_TMP"


def root() -> str:
    """The short temp root, links resolved."""
    d = os.environ.get(ENV) or ("/tmp" if os.name != "nt" else tempfile.gettempdir())
    return os.path.realpath(d)


def mkdtemp(prefix: str) -> str:
    """A new folder under :func:`root`, links resolved."""
    return tempfile.mkdtemp(prefix=prefix, dir=root())


def path(*parts: str) -> str:
    """A path under :func:`root` (made by nobody: for a name in data)."""
    return os.path.join(root(), *parts)
