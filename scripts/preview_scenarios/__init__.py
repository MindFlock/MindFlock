"""Extra preview scenarios, kept out of ``scripts/mfpreview/scenarios.py``.

``scripts/preview.py`` calls :func:`register` before it parses the command
line, so each scenario here (``fleet``, ``waits``, ``really-done``) is a ``--scenario`` choice like
the built-in ones.
"""

from __future__ import annotations


def register(scenarios) -> None:
    """Add every scenario in this package to ``mfpreview.scenarios``."""
    from preview_scenarios import fleet, really_done, waits

    fleet.register(scenarios)
    waits.register(scenarios)
    really_done.register(scenarios)
