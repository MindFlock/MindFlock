"""Fixtures for Home's "talking to" journeys (``tests/e2e/hometalk``).

The round-8 fleet and pages (:mod:`tests.e2e.round8.conftest`), on a fleet
of their own: these journeys send lines to sessions, which round 8's
modules, reading the fleet in their order, must not see. The parent
conftest decides whether the package runs (targeted, Chrome and Playwright
present).
"""

from tests.e2e.round8.conftest import fleet, surface  # noqa: F401
