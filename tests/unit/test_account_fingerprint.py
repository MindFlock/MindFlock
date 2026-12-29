"""One account has one mark on every computer signed in to it, and the mark
gives nothing of the account away."""

from __future__ import annotations

from backend.web.core import usage_api


def test_the_mark_is_the_accounts_alone():
    a = usage_api.account_fingerprint("claude:user-1:org-1")
    assert a == usage_api.account_fingerprint("claude:user-1:org-1")
    assert a != usage_api.account_fingerprint("claude:user-1:org-2")
    assert "user-1" not in a and len(a) == 16
    assert usage_api.account_fingerprint("") == ""


def test_a_pool_account_carries_it_and_never_the_key(monkeypatch, tmp_path):
    from backend.providers import profile_home as ph

    monkeypatch.setattr(
        ph,
        "account_key",
        lambda spec, prof=None: {"email": "a@b.c", "key": "claude:u:o"},
    )
    monkeypatch.setattr(ph, "real_home", lambda spec: str(tmp_path))
    entry = usage_api._pool_account("codex", {"labels": {}}, "default", 1, False)
    assert entry["who"] == usage_api.account_fingerprint("claude:u:o")
    assert entry["email"] == "a@b.c"
    assert "claude:u:o" not in str(entry)
