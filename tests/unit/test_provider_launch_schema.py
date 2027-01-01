"""The optional ``[launch]`` keys a provider TOML can declare beyond the
original flag set: ``env``, ``skip_perms_env``, ``model_args``,
``prompt_separator``, ``no_update_args`` and ``no_update_env``.

Each is tested SET (it reaches the plain launch command, the provisioned
launcher's vocabulary and the standalone launcher) and ABSENT (the command is
exactly what it was before the key existed — the byte-exact goldens in
``test_launch_parity.py`` pin that for the bundled providers).
"""

from __future__ import annotations

import pytest

from backend import providers
from backend.providers import LaunchContext, launch_script
from backend.providers.config import (
    ProviderConfig,
    _config_from_toml,
    validate_env_table,
)
from backend.providers.generic import GenericProvider


def _provider(**launch) -> GenericProvider:
    raw = {"provider": {"name": "mycli"}, "launch": launch}
    return GenericProvider(_config_from_toml(raw))


@pytest.fixture(autouse=True)
def _seed_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    monkeypatch.delenv("MINDFLOCK_PROVIDER_BIN_MYCLI", raising=False)


# --------------------------------------------------------------------------- #
# absent: every new key defaults to "nothing changes"
# --------------------------------------------------------------------------- #
def test_absent_keys_default_to_nothing():
    cfg = _config_from_toml({"provider": {"name": "mycli"}})
    assert cfg.launch_env == ()
    assert cfg.skip_perms_env == ()
    assert cfg.model_args == ()
    assert cfg.prompt_separator is False
    assert cfg.no_update_args == ()
    assert cfg.no_update_env == ()
    assert cfg.env_for(True) == {}
    assert cfg.model_launch_args("big") == ()


def test_absent_keys_leave_the_command_unchanged():
    p = _provider(prompt_arg="{prompt}", skip_perms_flag="--yolo")
    assert p.build_launch_command(LaunchContext(program="mycli")) == "mycli"
    assert (
        p.build_launch_command(LaunchContext(program="mycli", skip_permissions=True))
        == "mycli --yolo"
    )
    spec = p.launcher_spec()
    assert (spec.env, spec.skip_perms_env, spec.fixed_args) == ((), (), ())
    assert spec.prompt_arg == "{prompt}"
    assert launch_script.launch_program("mycli", spec) == "mycli"
    assert p.session_model_args("big") == ()


# --------------------------------------------------------------------------- #
# [launch] env
# --------------------------------------------------------------------------- #
def test_env_prefixes_every_command_of_the_resume_chain():
    p = _provider(env={"B_VAR": "two words", "A_VAR": "1"}, resume_flag="--continue")
    assert (
        p.build_launch_command(LaunchContext(program="mycli"))
        == "A_VAR=1 B_VAR='two words' mycli"
    )
    cmd = p.build_launch_command(LaunchContext(program="mycli", resume=True))
    assert cmd == (
        "A_VAR=1 B_VAR='two words' mycli --continue || if [ $? -eq 137 ]; "
        "then (exit 137); else A_VAR=1 B_VAR='two words' mycli; fi"
    )


def test_env_reaches_the_provisioned_and_standalone_launchers():
    p = _provider(env={"A_VAR": "1"})
    spec = p.launcher_spec()
    assert spec.env == (("A_VAR", "1"),)
    assert launch_script.launch_program("mycli", spec) == "A_VAR=1 mycli"
    _, cmd = launch_script.launch_command("mycli", spec=spec)
    assert cmd == "A_VAR=1 mycli"


def test_env_toml_values_are_validated():
    assert validate_env_table({"X": True, "Y": 3}) == (("X", "true"), ("Y", "3"))
    for bad in ({"1BAD": "v"}, {"OK": "a\nb"}, {"OK": ["list"]}, "X=1"):
        with pytest.raises(ValueError):
            validate_env_table(bad)
    with pytest.raises(ValueError):
        _config_from_toml(
            {"provider": {"name": "x"}, "launch": {"env": {"no spaces": "1"}}}
        )


# --------------------------------------------------------------------------- #
# [launch] skip_perms_env
# --------------------------------------------------------------------------- #
def test_skip_perms_env_only_when_skipping_permissions():
    p = _provider(skip_perms_env={"MYCLI_MODE": "auto"}, env={"MYCLI_MODE": "ask"})
    assert (
        p.build_launch_command(LaunchContext(program="mycli")) == "MYCLI_MODE=ask mycli"
    )
    # It wins over [launch] env on a clash.
    assert (
        p.build_launch_command(LaunchContext(program="mycli", skip_permissions=True))
        == "MYCLI_MODE=auto mycli"
    )


def test_skip_perms_env_and_flag_both_apply():
    p = _provider(skip_perms_env={"M": "auto"}, skip_perms_flag="--yolo")
    assert (
        p.build_launch_command(LaunchContext(program="mycli", skip_permissions=True))
        == "M=auto mycli --yolo"
    )


def test_skip_perms_env_in_the_standalone_launcher():
    spec = _provider(skip_perms_env={"M": "auto"}).launcher_spec()
    assert spec.skip_perms_env == (("M", "auto"),)
    assert launch_script.launch_command("mycli", spec=spec)[1] == "mycli"
    assert (
        launch_script.launch_command("mycli", skip_permissions=True, spec=spec)[1]
        == "M=auto mycli"
    )


# --------------------------------------------------------------------------- #
# [launch] model_args
# --------------------------------------------------------------------------- #
def test_model_args_fill_the_template():
    p = _provider(model_args=["--model", "{model}"])
    assert p.session_model_args("gemini-2.5-pro") == ("--model", "gemini-2.5-pro")
    assert p.session_model_args("  ") == ()
    # The model-downshift path uses the same declared flag.
    assert p.model_launch_args("small") == ("--model", "small")
    assert _provider(model_args=["--model={model}"]).session_model_args("m") == (
        "--model=m",
    )


def test_model_args_must_name_the_model():
    with pytest.raises(ValueError):
        _config_from_toml(
            {"provider": {"name": "x"}, "launch": {"model_args": ["--model"]}}
        )


def test_session_model_reaches_the_launch_through_profile_overlay(monkeypatch):
    p = _provider(model_args=["-m", "{model}"])
    from backend.providers import auth_profiles

    monkeypatch.setattr(providers, "resolve", lambda prog: p)
    # No account route carries the model (a CLI the routing tables don't know).
    monkeypatch.setattr(auth_profiles, "launch_overlay", lambda *a, **k: ({}, ()))
    monkeypatch.setattr(launch_script, "local_overlay", lambda prog: ({}, ()))
    env, args = launch_script.profile_overlay("mycli", "", "big-model")
    assert (env, args) == ({}, ("-m", "big-model"))
    # No model on the session -> nothing added.
    assert launch_script.profile_overlay("mycli", "", "") == ({}, ())


def test_an_account_route_keeps_the_model(monkeypatch):
    # When the routing tables already carry the model, the declared flag is
    # not added a second time.
    p = _provider(model_args=["-m", "{model}"])
    from backend.providers import auth_profiles

    monkeypatch.setattr(providers, "resolve", lambda prog: p)
    monkeypatch.setattr(
        auth_profiles, "launch_overlay", lambda *a, **k: ({"X_MODEL": "big"}, ())
    )
    monkeypatch.setattr(launch_script, "local_overlay", lambda prog: ({}, ()))
    assert launch_script.profile_overlay("mycli", "", "big") == ({"X_MODEL": "big"}, ())


def test_builtin_providers_declare_no_session_model_args():
    # The routing tables in auth_profiles stay the only model path for the
    # providers that shipped before model_args existed. (cline and copilot,
    # which no table routes, declare their own --model: test_all_agents_even.)
    for name in (
        "claude",
        "codex",
        "antigravity",
        "aider",
        "opencode",
        "goose",
    ):
        assert providers.get(name).session_model_args("x") == (), name


def test_model_choices_offered_with_a_declared_flag(monkeypatch):
    from backend.providers import auth_profiles

    monkeypatch.setattr(auth_profiles, "model_route", lambda name: False)
    cfg = _config_from_toml(
        {
            "provider": {"name": "mycli"},
            "launch": {"model_args": ["--model", "{model}"]},
            "usage": {"model_ladder": ["big", "small"]},
        }
    )
    assert tuple(GenericProvider(cfg).model_choices()) == ("big", "small")
    no_flag = _config_from_toml(
        {"provider": {"name": "mycli"}, "usage": {"model_ladder": ["big"]}}
    )
    assert tuple(GenericProvider(no_flag).model_choices()) == ()


# --------------------------------------------------------------------------- #
# [launch] prompt_separator
# --------------------------------------------------------------------------- #
def test_prompt_separator_puts_dashdash_before_the_prompt():
    p = _provider(prompt_arg="{prompt}", prompt_separator=True, skip_perms_flag="-y")
    cmd = p.build_launch_command(
        LaunchContext(
            program="mycli", prompt="- [ ] x", session_name="s", skip_permissions=True
        )
    )
    assert cmd.startswith('mycli -y -- "$(cat ')
    assert p.launcher_spec().prompt_arg == "-- {prompt}"
    # The provisioned launcher seeds through the same template.
    _, cmd = launch_script.launch_command("mycli", "/tmp/p.md", spec=p.launcher_spec())
    assert cmd == 'mycli -- "$(cat /tmp/p.md)"'


def test_prompt_separator_skipped_after_a_bare_dashdash():
    p = _provider(prompt_arg="{prompt}", prompt_separator=True)
    cmd = p.build_launch_command(
        LaunchContext(
            program="mycli", prompt="x", session_name="s", launch_args=("--",)
        )
    )
    assert " -- -- " not in cmd
    assert cmd.startswith('mycli -- "$(cat ')


def test_prompt_separator_without_prompt_arg_is_inert():
    p = _provider(prompt_separator=True)
    assert (
        p.build_launch_command(
            LaunchContext(program="mycli", prompt="x", session_name="s")
        )
        == "mycli"
    )
    assert p.launcher_spec().prompt_arg == ""


def test_no_separator_keeps_the_prompt_template():
    p = _provider(prompt_arg="--prompt {prompt}")
    assert p.launcher_spec().prompt_arg == "--prompt {prompt}"


# --------------------------------------------------------------------------- #
# [launch] no_update_args / no_update_env
# --------------------------------------------------------------------------- #
def test_no_update_args_follow_the_command_on_every_launch():
    p = _provider(
        no_update_args=["--disable-auto-update"],
        args=["--flag"],
        resume_flag="--continue",
        resume_fallback=False,
    )
    assert (
        p.build_launch_command(LaunchContext(program="mycli"))
        == "mycli --disable-auto-update --flag"
    )
    assert (
        p.build_launch_command(LaunchContext(program="mycli", resume=True))
        == "mycli --disable-auto-update --flag --continue"
    )
    # The provisioned launcher gets the provider's own [launch] args too, in
    # the plain line's order (they used to stop at the plain launch).
    spec = p.launcher_spec()
    assert tuple(spec.fixed_args) == ("--disable-auto-update", "--flag")
    assert (
        launch_script.launch_program("mycli", spec)
        == "mycli --disable-auto-update --flag"
    )


def test_no_update_env_merges_into_the_launch_env():
    p = _provider(env={"A": "1", "U": "env"}, no_update_env={"U": "0"})
    assert p.cfg.base_env() == (("A", "1"), ("U", "0"))
    assert p.build_launch_command(LaunchContext(program="mycli")) == "A=1 U=0 mycli"
    assert launch_script.launch_program("mycli", p.launcher_spec()) == "A=1 U=0 mycli"


def test_new_fields_default_on_a_bare_config():
    cfg = ProviderConfig(name="x", program_aliases=("x",))
    assert cfg.prompt_template(()) == ""
    assert cfg.base_env() == ()


def test_skip_perms_env_in_the_provisioned_launcher(tmp_path):
    from backend.session import provisioned

    spec = _provider(skip_perms_env={"M": "auto"}, env={"A": "1"}).launcher_spec()

    def script(sub: str, skip: bool) -> str:
        d = tmp_path / sub
        d.mkdir()
        path = provisioned.write_launcher(
            d, "", program="mycli", skip_permissions=skip, spec=spec, cache_env={}
        )
        return open(path, encoding="utf-8").read()

    assert "A=1 M=auto mycli" in script("on", True)
    off = script("off", False)
    assert "A=1 mycli" in off and "M=auto" not in off
