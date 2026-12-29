"""Two settings saves at once both stay: each is a read, a change and a save,
and side by side the later one put back what the earlier one had changed."""

from __future__ import annotations

import subprocess
import sys
import threading

from backend.config import settings as S


def test_saves_side_by_side_all_stay(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    S.invalidate()
    saves = [
        {"general": {"max_live_agents": 3}},
        {"general": {"agent_warmup_mb": 650}},
        {"general": {"auth_token": "t"}},
        {"repository": {"url": "https://example.com/a.git"}},
    ]
    real, start = S.load_settings_strict, threading.Barrier(len(saves))

    def slow():
        got = real()
        threading.Event().wait(0.02)  # between the read and the save
        return got

    monkeypatch.setattr(S, "load_settings_strict", slow)

    def save(patch):
        start.wait()
        S.update_settings(**patch)

    ts = [threading.Thread(target=save, args=(p,)) for p in saves]
    [t.start() for t in ts]
    [t.join() for t in ts]
    got = real().to_dict()
    for patch in saves:
        for group, fields in patch.items():
            for name, value in fields.items():
                assert got[group][name] == value


def test_another_process_waits_for_the_save(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(path))
    S.invalidate()
    code = (
        "from backend.config import settings as s; print('up', flush=True);"
        "s.update_settings(general={'max_live_agents': 3})"
    )
    with S.writing():
        child = subprocess.Popen(
            [sys.executable, "-c", code], stdout=subprocess.PIPE, text=True
        )
        assert child.stdout.readline().strip() == "up"
        try:
            child.wait(0.5)
            raise AssertionError("it saved in the middle of this one")
        except subprocess.TimeoutExpired:
            pass
        S.update_settings(general={"agent_warmup_mb": 650})  # reentrant
    assert child.wait(20) == 0
    got = S.load_settings_strict().general
    assert (got.max_live_agents, got.agent_warmup_mb) == (3, 650)
