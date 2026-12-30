"""A picture sent from Home's field: its Shared files code in the words
(``file:2wt2``), and the entry names it in ``files`` with its code, so the
thread draws its chip where the code stands (routes/home.py _code_files)."""

from __future__ import annotations

from backend.web.core import home as core
from backend.web.core import hub
from tests.unit.test_dispatch import client  # noqa: F401 — the app
from tests.unit.test_home import home  # noqa: F401 — Home's routes, isolated


def _items(monkeypatch, items):
    def get(raw):
        iid = str(raw).lower()
        if iid not in items:
            raise hub.Refusal(404, "not_found", "not in Shared files")
        return dict(
            items[iid], id=iid, path="/shared/%s/%s" % (iid, items[iid]["name"])
        )

    monkeypatch.setattr(hub, "get", get)


def test_a_picture_sent_by_its_code_is_named_in_the_entrys_files(
    home, monkeypatch
):  # noqa: F811
    _items(monkeypatch, {"2wt2": {"name": "login-error.png", "kind": "image"}})
    r = home.post(
        "/api/home/say",
        json={
            "text": "why does login fail? file:2wt2 FILE:2WT2 file:9zzz",
            "mode": "ask",
        },
    )
    assert r.status_code == 200, r.text
    e = core.get(r.json()["entry"]["id"])
    assert (
        e["text"] == "why does login fail? file:2wt2 FILE:2WT2 file:9zzz"
    )  # words as typed
    assert e["files"] == [
        {
            "name": "login-error.png",
            "path": "/shared/2wt2/login-error.png",
            "code": "file:2wt2",
            "kind": "image",
        },
        {
            "name": "",
            "path": "",
            "code": "file:9zzz",
            "kind": "",
        },  # gone: its chip says so
    ]


def test_words_that_only_look_like_a_code_name_no_file(home, monkeypatch):  # noqa: F811
    _items(monkeypatch, {})
    r = home.post(
        "/api/home/say",
        json={"text": "open file:line and src/file:2wt2", "mode": "ask"},
    )
    assert core.get(r.json()["entry"]["id"])["files"] == []


def test_another_computers_code_is_kept_by_its_code(home, monkeypatch):  # noqa: F811
    _items(monkeypatch, {})
    r = home.post(
        "/api/home/say", json={"text": "see file@mac-mini:k7m2", "mode": "ask"}
    )
    assert core.get(r.json()["entry"]["id"])["files"] == [
        {"name": "", "path": "", "code": "file@mac-mini:k7m2", "kind": ""}
    ]
