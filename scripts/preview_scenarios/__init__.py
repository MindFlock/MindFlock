"""Extra preview scenarios, kept out of ``scripts/mfpreview/scenarios.py``.

``scripts/preview.py`` calls :func:`register` before it parses the command
line, so each scenario here (``fleet``, ``waits``, ``really-done``, ``closed-workers``, ``home``, ``projects``, ``leftovers-*``) is a ``--scenario`` choice like
the built-in ones.
"""

from __future__ import annotations


def register(scenarios) -> None:
    """Add every scenario in this package to ``mfpreview.scenarios``."""
    from preview_scenarios import closed_workers, fleet, home, projects, really_done, waits
    from preview_scenarios import leftovers

    closed_workers.register(scenarios)
    fleet.register(scenarios)
    waits.register(scenarios)
    really_done.register(scenarios)
    home.register(scenarios)
    projects.register(scenarios)
    leftovers.register(scenarios)
