"""A session name with a colon ("auth: password reset") works.

tmux replaces ``:`` (and ``.``) in a session name with ``_`` when it creates
or renames one: they are its target separators. MindFlock kept the colon in
the name it asked tmux for, so after such a rename every tmux command went
to a session that did not exist under that name: "duplicate session", the
row shown closed, Restart failing. The tmux name now maps ``:`` the way
tmux does, in the engine and in its two mirrors."""

from __future__ import annotations

from backend.mcp import tools as mcp_tools
from backend.session import tmux
from backend.session.tmux.tmux import exact_pane_target
from backend.web.core import launch_gate, rename


def test_a_colon_maps_the_way_tmux_maps_it():
    name = tmux.to_mindflock_tmux_name("auth: password reset")
    assert name == "mindflock_auth_passwordreset"
    # An exact session target, not "session mindflock_auth, window passwordreset".
    assert exact_pane_target(name) == "=mindflock_auth_passwordreset:"


def test_the_name_holds_none_of_tmuxs_target_separators():
    for title in ("a:b", "a.b", "v1.2: fix", "::x", "a : b . c"):
        name = tmux.to_mindflock_tmux_name(title)
        assert ":" not in name and "." not in name and " " not in name


def test_the_mirrors_agree_with_the_engine():
    for title in ("auth: password reset", "v1.2: fix", "plain", "dark mode toggle"):
        want = tmux.to_mindflock_tmux_name(title)
        assert mcp_tools._tmux_name(title) == want
        assert launch_gate._tmux_name(title) == want


def test_such_a_name_is_a_valid_title():
    assert rename.title_error("auth: password reset") == ""
    assert rename.safe_title("auth: password reset") == "auth: password reset"
