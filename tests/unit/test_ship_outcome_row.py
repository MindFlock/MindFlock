"""The row's ``autopilot`` block says when its run last changed (``at``), so
the session can say what came of a ship until its next change of state
(judge 8, finding 4; web ``lib/shipOutcome``)."""

from __future__ import annotations

from backend.web.core import autopilot as ap


def test_a_halted_run_carries_its_time_and_reason(monkeypatch, tmp_path):
    monkeypatch.setattr(ap, "autopilot_path", lambda: str(tmp_path / "ap.json"))
    ap.arm("release-notes", "pr")
    rec = ap.halt("release-notes", "gh isn't installed on this computer")
    d = ap.dto("release-notes")
    assert d["state"] == "halted"
    assert d["reason"] == "gh isn't installed on this computer"
    assert d["at"] == rec["updated"] and d["at"] > 0


def test_no_record_no_block(monkeypatch, tmp_path):
    monkeypatch.setattr(ap, "autopilot_path", lambda: str(tmp_path / "ap.json"))
    assert ap.dto("nothing-here") is None
