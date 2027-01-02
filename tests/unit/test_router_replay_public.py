"""scripts/qa/router_replay.py --public runs: the invented set's fleet is
plain dicts, which the "started" scorers read as objects and crashed on
(AttributeError: 'dict' object has no attribute 'title')."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "qa" / "router_replay.py"
_spec = importlib.util.spec_from_file_location("router_replay", _SCRIPT)
rr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rr)


def test_a_dict_fleet_is_never_just_started():
    assert rr._just_started("docs-refresh", 0.0, [{"name": "docs-refresh"}]) is None


def test_the_public_set_runs_every_scorer(capsys):
    assert rr.main(["--public", "--set", "dev"]) == 0
    out = capsys.readouterr().out
    assert "[started / dev:" in out and "[started_before / dev:" in out
