"""``shutil.which`` that stays quick on WSL.

WSL appends the Windows ``PATH`` (often 30 and more ``/mnt/...`` folders) to
the Linux one, and each look into a Windows folder crosses into Windows. A
program that is NOT installed is looked for in all of them: about 40 ms, so
the 40-odd agents MindFlock knows took seconds, every time, on exactly the
computer where none is installed yet. Here each Windows folder is listed once
and only searched for a name it holds.
"""

from __future__ import annotations

import os
import shutil
import threading
import time
from typing import Dict, FrozenSet, Optional, Tuple

#: How long a Windows folder's listing is reused: a program installed there
#: shows up this much later at most. Linux folders are always looked into.
LISTED_FOR_S = 30.0

_LOCK = threading.Lock()
_LISTED: Dict[str, Tuple[float, Optional[FrozenSet[str]]]] = {}
_REAL = shutil.which


def _windows_folder(folder: str) -> bool:
    return folder.startswith("/mnt/")


def _names(folder: str) -> Optional[FrozenSet[str]]:
    """The names in ``folder``, lower-cased (Windows ignores case); None when
    it can't be listed (it is then searched the ordinary way)."""
    now = time.monotonic()
    got = _LISTED.get(folder)
    if got is not None and now - got[0] < LISTED_FOR_S:
        return got[1]
    names: Optional[FrozenSet[str]]
    try:
        names = frozenset(n.lower() for n in os.listdir(folder))
    except FileNotFoundError:
        names = frozenset()
    except OSError:
        names = None
    _LISTED[folder] = (now, names)
    return names


def which(cmd: str) -> Optional[str]:
    """What ``shutil.which(cmd)`` answers."""
    folders = os.environ.get("PATH", "").split(os.pathsep)
    if (
        os.name == "nt"
        or os.path.dirname(cmd)
        or not any(map(_windows_folder, folders))
        or shutil.which is not _REAL  # replaced (a test's): its answer counts
    ):
        return shutil.which(cmd)
    low = cmd.lower()
    keep = []
    with _LOCK:
        for folder in folders:
            if _windows_folder(folder):
                names = _names(folder)
                if names is not None and low not in names:
                    continue
            keep.append(folder)
    return shutil.which(cmd, path=os.pathsep.join(keep)) if keep else None
