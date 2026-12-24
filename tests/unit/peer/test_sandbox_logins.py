"""A peer sandbox never holds a login that renews itself (T-121).

A sign-in that renews rotates its refresh token: a copy inside the sandbox
that renewed would leave the host's stored copy dead and sign the CLI out on
this computer. For codex, antigravity, opencode, cline and goose the sandbox
seeds only what can't rotate (an API key, a bare access token) or refuses to
start the agent with a plain sentence saying why and what to do. Claude's own
access-only seeding (``ClaudeProvider.sandbox_extra_seed``) is unchanged.

Every home here is a fake under tmp_path; no real login is read and no agent
CLI runs.
"""

from __future__ import annotations

import json
import os
import time

import pytest

from backend import providers
from backend.peer import paths, sandbox
from backend.peer.sandbox import SandboxError, keep_parts
from backend.providers.base import BaseProvider, SandboxProfile
from backend.providers.config import _config_from_toml
from backend.providers.generic import GenericProvider

SHARE = "cd" * 16
CANARY = "CANARY-rotating"

_ENV_CLEAR = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "OPENROUTER_API_KEY",
    "GOOSE_PROVIDER",
    "CODEX_HOME",
    "CLINE_DIR",
    "CLAUDE_CONFIG_DIR",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "MINDFLOCK_CLAUDE_JSON",
)


@pytest.fixture()
def home(tmp_path, monkeypatch):
    h = tmp_path / "userhome"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(tmp_path / "peer"))
    for key in _ENV_CLEAR:
        monkeypatch.delenv(key, raising=False)
    return h


@pytest.fixture()
def share(home):
    sp = paths.share_paths(SHARE)
    for key in ("root", "work", "gitdir", "home", "run"):
        paths.ensure_dir(sp[key])
    with open(os.path.join(sp["work"], ".git"), "w") as fh:
        fh.write("gitdir: %s\n" % sp["gitdir"])
    return sp


def _put(home, rel, body):
    p = home / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body if isinstance(body, str) else json.dumps(body))
    return p


def _sandbox_text(share) -> str:
    out = ""
    for dp, _dn, fns in os.walk(share["home"]):
        for fn in fns:
            out += open(os.path.join(dp, fn), errors="replace").read()
    return out


def _in(share, rel):
    return os.path.join(share["home"], rel)


# --------------------------------------------------------------------------
# Per agent: one host login that renews, one that doesn't.

_FUTURE = "2999-01-01T00:00:00.123456789Z"

CASES = {
    "codex": {
        "file": ".codex/auth.json",
        "rotating": {
            "auth_mode": "chatgpt",
            "OPENAI_API_KEY": None,
            "tokens": {
                "id_token": "FAKE-id",
                "access_token": "FAKE-access",
                "refresh_token": CANARY,
                "account_id": "acct",
            },
            "last_refresh": "2026-12-01T00:00:00Z",
        },
        "static": {
            "OPENAI_API_KEY": "FAKE-openai-key",  # pragma: allowlist secret
            "tokens": {"refresh_token": CANARY, "access_token": "FAKE-access"},
        },
        "expect": {"OPENAI_API_KEY": "FAKE-openai-key"},  # pragma: allowlist secret
    },
    "opencode": {
        "file": ".local/share/opencode/auth.json",
        "rotating": {
            "anthropic": {
                "type": "oauth",
                "refresh": CANARY,
                "access": "FAKE-access",
                "expires": 1,
            }
        },
        "static": {
            "anthropic": {"type": "oauth", "refresh": CANARY, "access": "x"},
            "openai": {"type": "api", "key": "FAKE-openai-key"},
        },
        "expect": {"openai": {"type": "api", "key": "FAKE-openai-key"}},
    },
    "cline": {
        "file": ".cline/data/settings/providers.json",
        "rotating": {
            "version": 1,
            "lastUsedProvider": "cline",
            "providers": {
                "cline": {
                    "settings": {
                        "provider": "cline",
                        "auth": {"accessToken": "FAKE-a", "refreshToken": CANARY},
                    },
                    "updatedAt": "2026-12-01T00:00:00Z",
                    "tokenSource": "oauth",
                }
            },
        },
        "static": {
            "version": 1,
            "lastUsedProvider": "cline",
            "providers": {
                "cline": {
                    "settings": {"auth": {"refreshToken": CANARY}},
                    "tokenSource": "oauth",
                },
                # migrated from an old install, still carrying an OAuth block
                "openai-codex": {
                    "settings": {"auth": {"refreshToken": CANARY}},
                    "tokenSource": "migration",
                },
                "anthropic": {
                    "settings": {
                        "provider": "anthropic",
                        "apiKey": "FAKE-anthropic-key",  # pragma: allowlist secret
                        "model": "m",
                    },
                    "updatedAt": "2026-12-01T00:00:00Z",
                    "tokenSource": "manual",
                },
            },
        },
        "expect": {
            "version": 1,
            "providers": {
                "anthropic": {
                    "settings": {
                        "provider": "anthropic",
                        "apiKey": "FAKE-anthropic-key",  # pragma: allowlist secret
                        "model": "m",
                    },
                    "updatedAt": "2026-12-01T00:00:00Z",
                    "tokenSource": "manual",
                }
            },
        },
    },
    "goose": {
        "file": ".config/goose/secrets.yaml",
        "rotating": f"GITHUB_COPILOT_TOKEN: {CANARY}\n"
        f"databricks_oauth:\n  refresh_token: {CANARY}\n",
        "static": "ANTHROPIC_API_KEY: 'FAKE-anthropic-key'\n"  # pragma: allowlist secret
        f"GITHUB_COPILOT_TOKEN: {CANARY}\n"
        f"databricks_oauth:\n  refresh_token: {CANARY}\n"
        'OPENAI_API_KEY: "FAKE-openai-key"\n',  # pragma: allowlist secret
        "expect": None,  # YAML; checked below
    },
    "antigravity": {
        "file": ".gemini/antigravity-cli/antigravity-oauth-token",
        "rotating": {"refresh_token": CANARY, "token_type": "Bearer"},
        "static": {
            "access_token": "FAKE-access",
            "token_type": "Bearer",
            "refresh_token": CANARY,
            "expiry": _FUTURE,
        },
        "expect": {
            "access_token": "FAKE-access",
            "token_type": "Bearer",
            "expiry": _FUTURE,
        },
    },
}


@pytest.mark.parametrize("agent", sorted(CASES))
def test_a_renewing_login_is_never_copied_and_the_launch_is_refused(agent, home, share):
    case = CASES[agent]
    _put(home, case["file"], case["rotating"])
    with pytest.raises(SandboxError) as err:
        sandbox.prepare_home(share, agent)
    msg = str(err.value)
    assert "can't start in the shared folder" in msg
    assert "never copied" in msg
    assert sandbox.profile_for(agent).login_fix in msg
    assert not os.path.exists(_in(share, case["file"]))
    assert CANARY not in _sandbox_text(share)


@pytest.mark.parametrize("agent", sorted(CASES))
def test_only_the_part_that_cannot_rotate_is_seeded(agent, home, share):
    case = CASES[agent]
    host = _put(home, case["file"], case["static"])
    written = sandbox.prepare_home(share, agent)
    dest = _in(share, case["file"])
    assert dest in written
    assert os.stat(dest).st_mode & 0o777 == 0o600
    raw = open(dest, "rb").read()
    assert raw != host.read_bytes()  # a fresh file, not a copy
    assert CANARY.encode() not in raw
    assert CANARY not in _sandbox_text(share)
    if case["expect"] is not None:
        assert json.loads(raw) == case["expect"]
    else:
        assert raw.decode() == (
            'ANTHROPIC_API_KEY: "FAKE-anthropic-key"\n'  # pragma: allowlist secret
            'OPENAI_API_KEY: "FAKE-openai-key"\n'  # pragma: allowlist secret
        )


@pytest.mark.parametrize("agent", sorted(CASES))
def test_an_earlier_whole_copy_is_removed(agent, home, share):
    """A share seeded by an older MindFlock holds the whole login file; the
    next launch takes it away even when it then refuses."""
    case = CASES[agent]
    _put(home, case["file"], case["rotating"])
    stale = _in(share, case["file"])
    os.makedirs(os.path.dirname(stale), exist_ok=True)
    with open(stale, "w") as fh:
        fh.write(json.dumps({"refresh_token": CANARY}))
    with pytest.raises(SandboxError):
        sandbox.prepare_home(share, agent)
    assert not os.path.exists(stale)


@pytest.mark.parametrize("agent", sorted(CASES))
def test_no_login_file_at_all_is_refused_with_the_fix(agent, home, share):
    with pytest.raises(SandboxError, match="can't start in the shared folder"):
        sandbox.prepare_home(share, agent)


# --------------------------------------------------------------------------
# codex: the acceptance line — no copy of auth.json in the sandbox


def test_codex_sandbox_holds_no_copy_of_auth_json(home, share, monkeypatch):
    """ChatGPT sign-in on the host + OPENAI_API_KEY where MindFlock runs: the
    sandbox starts on the env key and has no auth.json at all."""
    _put(home, ".codex/auth.json", CASES["codex"]["rotating"])
    monkeypatch.setenv("OPENAI_API_KEY", "FAKE-env-key")  # pragma: allowlist secret
    assert sandbox.prepare_home(share, "codex") == []
    assert not os.path.exists(_in(share, ".codex/auth.json"))
    assert CANARY not in _sandbox_text(share)


def test_codex_refusal_names_the_way_out(home, share):
    _put(home, ".codex/auth.json", CASES["codex"]["rotating"])
    with pytest.raises(SandboxError) as err:
        sandbox.prepare_home(share, "codex")
    assert str(err.value) == (
        "Codex can't start in the shared folder: it needs a login that doesn't"
        " renew itself, such as an API key, and this computer has none saved"
        " for it. A sign-in that renews itself is never copied into a shared"
        " folder, because a copy that renewed would sign Codex out on this"
        " computer. Set OPENAI_API_KEY where MindFlock runs, then start the"
        " shared session again."
    )


def test_codex_follows_codex_home(home, share, monkeypatch, tmp_path):
    other = tmp_path / "codexhome"
    other.mkdir()
    (other / "auth.json").write_text(json.dumps(CASES["codex"]["static"]))
    monkeypatch.setenv("CODEX_HOME", str(other))
    sandbox.prepare_home(share, "codex")
    assert json.load(open(_in(share, ".codex/auth.json"))) == (CASES["codex"]["expect"])


# --------------------------------------------------------------------------
# goose, antigravity specifics


def test_goose_config_yaml_still_comes_along(home, share):
    _put(home, ".config/goose/config.yaml", "GOOSE_PROVIDER: anthropic\n")
    _put(home, ".config/goose/secrets.yaml", CASES["goose"]["static"])
    sandbox.prepare_home(share, "goose")
    assert (
        open(_in(share, ".config/goose/config.yaml")).read()
        == "GOOSE_PROVIDER: anthropic\n"
    )


def test_cline_keeps_only_the_token_sources_it_names(home, share):
    """An allow-list on cline's providers.json schema: entries saved by hand,
    migrated, or with no tokenSource (cline reads that as "manual") and no
    settings.auth are kept; an OAuth entry or a token source cline adds later
    is not."""
    key = {"provider": "openai", "apiKey": "FAKE-key"}  # pragma: allowlist secret
    _put(
        home,
        ".cline/data/settings/providers.json",
        {
            "version": 1,
            "providers": {
                "manual": {"settings": key, "tokenSource": "manual"},
                "migrated": {"settings": key, "tokenSource": "migration"},
                "unset": {"settings": key},
                "future": {"settings": key, "tokenSource": "device"},
                "oauth": {"settings": key, "tokenSource": "oauth"},
            },
        },
    )
    sandbox.prepare_home(share, "cline")
    kept = json.load(open(_in(share, ".cline/data/settings/providers.json")))
    assert sorted(kept["providers"]) == ["manual", "migrated", "unset"]


def test_goose_with_only_a_config_is_refused(home, share):
    """goose keeps its keys in the keyring unless told otherwise: no
    secrets.yaml means nothing the sandbox may hold."""
    _put(home, ".config/goose/config.yaml", "GOOSE_PROVIDER: anthropic\n")
    with pytest.raises(SandboxError, match="GOOSE_DISABLE_KEYRING=1 goose configure"):
        sandbox.prepare_home(share, "goose")


@pytest.mark.parametrize("kind", ["rfc3339-past", "epoch-s", "epoch-ms"])
def test_antigravity_expiring_access_token_is_refused(home, share, kind):
    expiry = {
        "rfc3339-past": "2000-01-01T00:00:00Z",
        "epoch-s": time.time() + 60,
        "epoch-ms": (time.time() + 60) * 1000,
    }[kind]
    _put(
        home,
        CASES["antigravity"]["file"],
        {"access_token": "FAKE-access", "refresh_token": CANARY, "expiry": expiry},
    )
    with pytest.raises(SandboxError) as err:
        sandbox.prepare_home(share, "antigravity")
    assert "about to expire" in str(err.value)
    assert "Run `agy` here once" in str(err.value)
    assert not os.path.exists(_in(share, CASES["antigravity"]["file"]))


def test_antigravity_unreadable_token_is_refused(home, share):
    _put(home, CASES["antigravity"]["file"], f"not json {CANARY}")
    with pytest.raises(SandboxError, match="can't start in the shared folder"):
        sandbox.prepare_home(share, "antigravity")
    assert CANARY not in _sandbox_text(share)


# --------------------------------------------------------------------------
# Claude: unchanged


def test_claude_keeps_its_own_access_only_seeding(home, share):
    prof = sandbox.profile_for("claude")
    assert prof.seed_keep == () and prof.seed_expiry == () and prof.seed_files == ()
    _put(
        home,
        ".claude/.credentials.json",
        {
            "claudeAiOauth": {
                "accessToken": "FAKE-at",
                "refreshToken": CANARY,
                "expiresAt": int((time.time() + 3600) * 1000),
            }
        },
    )
    _put(home, ".claude.json", {"userID": "u"})
    sandbox.prepare_home(share, "claude")
    seeded = json.load(open(_in(share, ".claude/.credentials.json")))
    assert set(seeded["claudeAiOauth"]) == {"accessToken", "expiresAt"}
    assert CANARY not in _sandbox_text(share)


def test_a_claude_seed_is_seen_as_a_second_copy_until_it_expires(home, share):
    """``claude_login_seeded`` (the helper guard's sandbox half, T-117): the
    access-only login :func:`prepare_home` leaves in a share's home counts
    while its token lives, and not once it has expired."""
    assert sandbox.claude_login_seeded() is False
    creds = {
        "claudeAiOauth": {
            "accessToken": "FAKE-at",
            "refreshToken": CANARY,
            "expiresAt": int((time.time() + 3600) * 1000),
        }
    }
    _put(home, ".claude/.credentials.json", creds)
    sandbox.prepare_home(share, "claude")
    assert sandbox.claude_login_seeded() is True
    seeded = _in(share, ".claude/.credentials.json")
    creds["claudeAiOauth"]["expiresAt"] = int((time.time() - 60) * 1000)
    with open(seeded, "w") as fh:
        json.dump(creds, fh)
    assert sandbox.claude_login_seeded() is False
    with open(seeded, "w") as fh:
        fh.write("{not json")  # can't tell: counts as a copy
    assert sandbox.claude_login_seeded() is True


def test_unlinking_a_directory_on_macos_is_refused_as_a_directory(
    home, share, monkeypatch
):
    """macOS ``unlink(2)`` on a directory fails with EPERM, not EISDIR: it is
    still refused as "is a directory", while a real permission error on a file
    is passed on, not mistaken for one."""
    import errno

    os.makedirs(_in(share, ".codex/auth.json"))
    (open(_in(share, "plain"), "w")).close()

    def mac_unlink(path, *a, **k):
        raise PermissionError(errno.EPERM, "Operation not permitted", path)

    monkeypatch.setattr(os, "unlink", mac_unlink)
    with pytest.raises(SandboxError, match="is a directory"):
        sandbox._safe_unlink(share["home"], ".codex/auth.json")
    with pytest.raises(PermissionError):
        sandbox._safe_unlink(share["home"], "plain")


def test_claude_without_a_login_still_refuses_its_own_way(home, share):
    with pytest.raises(ValueError, match="isn't logged in"):
        sandbox.prepare_home(share, "claude")


# --------------------------------------------------------------------------
# The rule language


def test_keep_parts_rules():
    doc = {
        "a": {"type": "api", "key": "k"},
        "b": {"type": "oauth", "refresh": "r"},
        "c": {"type": "api", "key": ""},
        "X_API_KEY": "x",
        "Y_TOKEN": "y",
        "n": None,
        "deep": {"p": {"src": "manual", "s": {"k": 1}}, "q": {"s": {"auth": {}}}},
    }
    assert keep_parts(doc, ["*[type=api]"]) == (
        {"a": {"type": "api", "key": "k"}, "c": {"type": "api", "key": ""}},
        True,
    )
    assert keep_parts(doc, ["*_API_KEY"]) == ({"X_API_KEY": "x"}, True)
    assert keep_parts(doc, ["n"]) == ({}, False)
    assert keep_parts(doc, ["?X_API_KEY"]) == ({"X_API_KEY": "x"}, False)
    assert keep_parts(doc, ["deep.*[!s.auth]"]) == (
        {"deep": {"p": {"src": "manual", "s": {"k": 1}}}},
        True,
    )
    assert keep_parts(doc, ["deep.*[src]"])[0] == {
        "deep": {"p": {"src": "manual", "s": {"k": 1}}}
    }
    assert keep_parts(doc, ["*[type!=oauth].key"]) == ({"a": {"key": "k"}}, True)
    assert keep_parts("not a dict", ["a"]) == ({}, False)


@pytest.mark.parametrize(
    "rule", ["", "a..b", "a.", ".a", "a[!k=v]", "a[", "a]b", "?", 5, "x" * 300]
)
def test_bad_rules_are_refused(rule):
    with pytest.raises(SandboxError):
        keep_parts({}, [rule])


class _Fake(BaseProvider):
    name = "fakecli"
    program_aliases = ("fakecli",)

    def __init__(self, profile):
        self._profile = profile

    def sandbox_profile(self):
        return self._profile


@pytest.mark.parametrize(
    "fields",
    [
        {"seed_keep": (("other.json", "k"),)},  # not a seed file
        {"seed_keep": (("auth.json", "a..b"),)},
        {"seed_keep": (("auth.json",),)},
        {"seed_keep": (("auth.json", "k"),), "seed_expiry": ("auth.json",)},
        {"seed_keep": (("auth.json", "k"),), "seed_expiry": ("x.json", "exp")},
    ],
)
def test_profile_with_a_bad_seed_rule_is_refused(fields, monkeypatch):
    prof = SandboxProfile(
        bin="fakecli",
        egress=("api.example.com",),
        config_dir=".fake",
        seed_files=("auth.json",),
        **fields,
    )
    fake = _Fake(prof)
    real = providers.get
    monkeypatch.setattr(providers, "get", lambda n: fake if n == "fakecli" else real(n))
    with pytest.raises(SandboxError, match="bad seed"):
        sandbox.profile_for("fakecli")


def test_toml_peer_seed_keep():
    cfg = _config_from_toml(
        {
            "provider": {"name": "tomlcli", "program": "tomlcli"},
            "peer": {
                "egress": ["api.tomlcli.dev"],
                "config_dir": ".tomlcli",
                "seed_files": ["auth.json"],
                "seed_keep": {"auth.json": ["api_key", "?version"]},
                "seed_expiry": ["auth.json", "expires"],
                "login_fix": "Set TOMLCLI_API_KEY.",
                "mcp_args": ["--mcp", "{config_file}"],
            },
        }
    )
    prof = GenericProvider(cfg).sandbox_profile()
    assert prof.seed_keep == (("auth.json", "api_key"), ("auth.json", "?version"))
    assert prof.seed_expiry == ("auth.json", "expires")
    assert prof.login_fix == "Set TOMLCLI_API_KEY."


def test_every_builtin_rule_is_valid():
    for name in ("codex", "antigravity", "opencode", "cline", "goose"):
        prof = sandbox.profile_for(name)
        assert prof.seed_keep, name
        assert prof.login_fix.endswith("start the shared session again."), name
