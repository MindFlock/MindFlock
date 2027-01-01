"""Room for a clone at a path that is taken: the ticket pipeline's one way
to clear a folder (its re-provision, a PR review's re-clone, the refresher's
workspace), through the door every removal takes (``core/removals.py``,
logged).

A folder that may go by itself (``finished_tidy.may_go``) goes; any other —
the last run's clone with its work, a folder made there meanwhile — is moved
whole into the holding folder like every other door's (judge 10): listed
under Left over's Put away, with Put back and Empty; never deleted."""

from __future__ import annotations

import logging
import os
from pathlib import Path

_logger = logging.getLogger(__name__)


class NoRoom(OSError):
    """The folder is there and couldn't be moved aside (nothing changed)."""


def make_room(directory: Path, whose: str) -> str:
    """Clear ``directory`` for a clone → where its old contents went ("" when
    nothing was there or it could go). Raises :class:`NoRoom`."""
    from backend.web.core import finished_tidy, removals

    path = str(directory)
    if not os.path.lexists(path):
        return ""
    ok = finished_tidy.may_go(path, root=os.path.dirname(path))  # empty: goes
    if isinstance(ok, removals.Pass) and not removals.away(
        ok, "a re-clone for %s: the folder there can lose nothing" % whose
    ):
        return ""
    err = removals.remove(
        path, "a re-clone for %s needed its path" % whose, kind="reclone"
    )
    if err:
        raise NoRoom(
            "%s is still there and couldn't be moved to the holding folder (%s); "
            "nothing was removed." % (path, err)
        )
    from backend.web.core import holding

    rec = holding.find(path)
    dest = str(rec["folder"]) if rec else ""
    _logger.info("Put away the folder at %s for %s: it is at %s now", path, whose, dest)
    return dest
