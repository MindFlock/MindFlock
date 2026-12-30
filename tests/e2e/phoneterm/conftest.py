"""Fixtures for the phone's live terminal and diff (``tests/e2e/phoneterm``).

The keyboard walks' fleet (``tests/e2e/a11y/conftest.py``: the preview's
v1-fleet on a sealed scratch MindFlock, its own home, tmux socket and port),
booted once for this package, and its ``kb`` pages. The parent conftest
decides whether the package runs (targeted, Chrome and Playwright present).
"""

from tests.e2e.a11y.conftest import fleet, kb  # noqa: F401 — the fixtures, re-used
