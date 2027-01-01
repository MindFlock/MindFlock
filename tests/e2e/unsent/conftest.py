"""The whole-day judge's fleet and pages (``tests/e2e/dayjudge``), booted
once for this package: its journeys pause a session and leave a sentence
unsent on it, so they get a fleet of their own."""

from tests.e2e.dayjudge.conftest import fleet, surface  # noqa: F401
