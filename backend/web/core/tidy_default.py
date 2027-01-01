"""Nothing is removed by itself in 1.0: the one-time switch.

The owner decided on 2026-12-30, word for word: "List, one click". The Left
over list (sizes, one line on why each is safe, one button per row, Remove
all that are safe) is the product; automatic tidy is ``cleanup.mode = auto``
only, under Settings › Experimental, marked not yet proven. Blank — never
chosen — now means ``off`` (``worktree_gc_driver.settings``,
``finished_tidy_driver.automatic``).

**Once** (:func:`switch_once`, at server start): an install whose tidy
removed by itself before is told, and an ``auto`` it chose is set to ``off``:

* ``cleanup.mode = auto`` (0.24's Disk cleanup, or an earlier v1) → written
  as ``off``;
* blank or ``ask`` on an install where the finished-folder tidy already ran
  (``tidy_since`` in the cleanup state: an earlier v1, whose blank and ``ask``
  removed newly closed folders by itself) → left as it is: both remove
  nothing now.

Either way the install is marked switched (``tidy_switched`` in the cleanup
state: ``{"at", "was"}``) and the UI says so in one line, once, in the 1.0
news (``GET /api/config`` ``tidy_switched_off``; the What's new / What moved
line in the frontend). A new install, or one that had chosen ``off``, is
marked with ``was`` and no switch. Never raises; never runs twice.
"""

from __future__ import annotations

import time
from typing import Optional

#: The key in the cleanup state (``worktree_gc_driver._state``).
KEY = "tidy_switched"


def _mode() -> Optional[str]:
    """``cleanup.mode`` as stored, None when settings.json can't be read."""
    from backend.config import settings as settings_store

    try:
        return str(settings_store.load_settings_strict().cleanup.mode or "")
    except settings_store.SettingsUnreadable:
        return None


def switch_once(now: Optional[float] = None) -> Optional[dict]:
    """Do the switch (module docstring) if it was never done → what was
    recorded, or None when there was nothing to do (already done, or
    settings.json can't be read: tried again at the next start)."""
    try:
        from backend.web.core import worktree_gc_driver as drv

        st = drv._state()
        if isinstance(st.get(KEY), dict):
            return None
        was = _mode()
        if was is None:
            return None
        ran_before = bool(st.get("tidy_since"))
        switched = was == "auto" or (was in ("", "ask") and ran_before)
        if was == "auto":
            from backend.config.settings import update_settings

            update_settings(cleanup={"mode": "off"})
        rec = {
            "at": time.time() if now is None else now,
            "was": was,
            "switched": switched,
        }
        st = drv._state()
        st[KEY] = rec
        drv._save_state(st)
        return rec
    except Exception:  # noqa: BLE001 — never block startup on a migration
        return None


def switched_off() -> bool:
    """Whether this install's tidy removed by itself before 1.0 and was
    switched off (the one line in the 1.0 news). Never raises."""
    try:
        from backend.web.core import worktree_gc_driver as drv

        rec = drv._state().get(KEY)
        return bool(isinstance(rec, dict) and rec.get("switched"))
    except Exception:  # noqa: BLE001
        return False
