"""Add a computer · Join your flock (T-145; SPEC §13.1.2, §10.1).

The code is the existing own-computer code (:mod:`backend.web.core.fleet`);
these pin what T-145 adds around it and the security lines the ticket
names: a code works once, for 10 minutes, with guessing limited; it is
never written to a log; a peer invite and an own-computer code never stand
in for each other; joining never carries an agent account's login, key or
token; and the code is never tried on a computer that didn't make it.

The join runs on :class:`tests.unit.test_fleet._World` (several computers
in one process, each request delivered to the other side's real routes).
"""

from __future__ import annotations

import pytest

from backend import log
from backend.peer import invite as peer_invite
from backend.web.core import fleet, join_flock, remote, settings_sync
from tests.unit.test_fleet import (  # noqa: F401 — fixtures
    _clean,
    _clock,
    _World,
    events,
    world,
)

ALONG = {"projects": 3, "routes": 4, "agent": "claude"}


@pytest.fixture(autouse=True)
def _along(monkeypatch):
    """The inviter's counts without a real engine or flights file."""
    monkeypatch.setattr(join_flock, "along_here", lambda: dict(ALONG))


# --------------------------------------------------------------------------- #
# what came along
# --------------------------------------------------------------------------- #
def test_came_along_says_what_came_and_leaves_out_what_did_not():
    assert join_flock.came_along(ALONG) == (
        "3 projects, 4 routes and your settings came along."
    )
    assert join_flock.came_along({"projects": 1, "routes": 0}) == (
        "1 project and your settings came along."
    )
    assert join_flock.came_along({}) == "Your settings came along."
    assert join_flock.came_along(None) == "Your settings came along."


def test_youre_in_names_the_agent_and_the_one_thing_left():
    assert join_flock.youre_in(ALONG, signed_in=False) == (
        "You're in. 3 projects, 4 routes and your settings came along. "
        "Sign in to Claude Code on this computer to start."
    )
    assert join_flock.youre_in(ALONG, signed_in=True).endswith(
        "Claude Code is signed in on this computer too."
    )


def test_clean_along_bounds_what_another_computer_says():
    assert join_flock.clean_along("3 projects") is None
    assert join_flock.clean_along(
        {"projects": 10**12, "routes": -4, "agent": "Claude"}
    ) == {"projects": join_flock.MAX_COUNT, "routes": 0, "agent": "claude"}
    # Only a provider NAME: never a path, a command or anything else.
    for bad in ("/usr/bin/claude", "claude --login", "x" * 80, True, 7):
        assert join_flock.clean_along({"agent": bad})["agent"] == ""
    assert join_flock.clean_along({"projects": True})["projects"] == 0


def test_along_here_counts_and_never_raises(monkeypatch):
    monkeypatch.undo()  # the real along_here, its readers faked
    monkeypatch.setattr(join_flock, "_projects", lambda: 2)
    monkeypatch.setattr(join_flock, "_routes", lambda: 5)
    monkeypatch.setattr(join_flock, "_agent", lambda: "codex")
    assert join_flock.along_here() == {"projects": 2, "routes": 5, "agent": "codex"}

    def boom():
        raise OSError("unreadable")

    monkeypatch.setattr(join_flock, "_projects", boom)
    monkeypatch.setattr(join_flock, "_routes", boom)
    monkeypatch.setattr(join_flock, "_agent", boom)
    assert join_flock.along_here() == {"projects": 0, "routes": 0, "agent": ""}


def test_routes_counts_only_the_persons_own(monkeypatch):
    from backend.web.core import flights

    plans = {k: {} for k in flights.BUILTIN_IDS}
    plans.update({"mine-1": {}, "mine-2": {}})
    monkeypatch.setattr(flights, "read_plans_strict", lambda: plans)
    assert join_flock._routes() == 2


def test_no_agent_login_ever_syncs():
    """Logins never travel: no synced settings field names an account, a
    login or an auth profile (settings sync's LOCAL keeps them here)."""
    synced = {"%s.%s" % (g, f) for g, fs in settings_sync.SYNCED.items() for f in fs}
    # Tailscale login NAMES allowed in (who may reach these computers) are a
    # policy, not anyone's credential.
    synced.discard("general.tailnet_trusted_logins")
    assert not [
        p for p in synced if any(w in p for w in ("account", "auth_profile", "login"))
    ]
    assert "auth_profiles" not in settings_sync.SYNCED
    assert set(settings_sync.LOCAL["auth_profiles"]) >= {"profiles", "default_profile"}
    assert set(join_flock.along_here()) == {"projects", "routes", "agent"}


# --------------------------------------------------------------------------- #
# which computer the code goes to
# --------------------------------------------------------------------------- #
def _cand(device, **kw):
    return dict(
        {"device": device, "host": device, "reachable": True, "member": False}, **kw
    )


def test_pick_inviter_takes_the_one_and_asks_among_several():
    one = [
        _cand("laptop", fleet_proto=1),
        _cand("old", fleet_proto=0),
        _cand("asleep", fleet_proto=1, reachable=False),
        _cand("mine", fleet_proto=1, member=True),
    ]
    assert join_flock.pick_inviter(one)[0] == "laptop"
    dev, choices = join_flock.pick_inviter(
        [_cand("a", fleet_proto=1), _cand("b", fleet_proto=1)]
    )
    assert dev == "" and [c["device"] for c in choices] == ["a", "b"]
    assert join_flock.pick_inviter([]) == ("", [])


# --------------------------------------------------------------------------- #
# the join, end to end (two computers in one process)
# --------------------------------------------------------------------------- #
def _only(world, *keys):
    """Only ``keys`` answer (the rest are switched off)."""
    for k in remote._DEVICES:
        if k not in keys:
            world.down.add(k)
            remote._DEVICES[k]["reachable"] = False


async def test_code_alone_joins_the_one_computer_and_brings_the_counts(world, events):
    _only(world, "laptop", "rig")
    with world.on("laptop"):
        _, inv = await world.ui("POST", "/api/fleet/invite")
    with world.on("rig"):
        status, out = await world.ui("POST", "/api/fleet/join", {"code": inv["code"]})
    assert status == 200, out
    assert out["state"] == "joined" and out["host"] == "Laptop"
    assert out["along"] == ALONG
    with world.on("laptop"):
        assert fleet.is_member("rig")
        # The inviter's dialog sees who joined (its one question follows).
        assert [a["device"] for a in fleet.admitted()] == ["rig"]
    # The redeem answer carried counts and a name, never an account.
    assert "token" not in str(out["along"]) and "key" not in out["along"]


async def test_code_alone_with_several_computers_asks_which_and_sends_nothing(world):
    with world.on("laptop"):
        _, inv = await world.ui("POST", "/api/fleet/invite")
    with world.on("rig"):
        status, out = await world.ui("POST", "/api/fleet/join", {"code": inv["code"]})
    assert status == 400 and out["code"] == "choose"
    assert {c["device"] for c in out["choices"]} == {"laptop", "mini"}
    # Nothing went out: the code was not tried on mini, nor on laptop.
    assert not [c for c in world.calls if c[3] == "/api/fleet/redeem"]
    with world.on("rig"):
        status, out = await world.ui(
            "POST", "/api/fleet/join", {"device": "laptop", "code": inv["code"]}
        )
    assert status == 200 and out["state"] == "joined"


async def test_no_computer_to_join_says_so(world):
    _only(world, "rig")
    with world.on("rig"):
        status, out = await world.ui("POST", "/api/fleet/join", {"code": "4F7K-92QD"})
    assert status == 400 and out["code"] == "none"


async def test_a_wrong_code_says_so_and_a_used_code_does_not_work_twice(world):
    _only(world, "laptop", "rig", "mini")
    with world.on("laptop"):
        _, inv = await world.ui("POST", "/api/fleet/invite")
    with world.on("rig"):
        status, out = await world.ui(
            "POST", "/api/fleet/join", {"device": "laptop", "code": "ZZZZ-ZZZZ"}
        )
    assert status == 400 and out["error"] == "that code is wrong or expired"
    with world.on("rig"):
        status, out = await world.ui(
            "POST", "/api/fleet/join", {"device": "laptop", "code": inv["code"]}
        )
    assert status == 200 and out["state"] == "joined"
    # Once: the same code on a third computer is refused.
    with world.on("mini"):
        status, out = await world.ui(
            "POST", "/api/fleet/join", {"device": "laptop", "code": inv["code"]}
        )
    assert status == 400 and out["error"] == "that code is wrong or expired"


async def test_a_code_dies_after_ten_minutes(world, monkeypatch):
    tick = _clock(monkeypatch)
    _only(world, "laptop", "rig")
    with world.on("laptop"):
        _, inv = await world.ui("POST", "/api/fleet/invite")
    assert inv["expires_at"] - fleet._now() == pytest.approx(600.0)
    tick(fleet.INVITE_TTL + 1)
    with world.on("rig"):
        status, out = await world.ui("POST", "/api/fleet/join", {"code": inv["code"]})
    assert status == 400 and out["error"] == "that code is wrong or expired"


async def test_guessing_is_limited(world):
    with world.on("laptop"):
        fleet.create_invite()
        for _ in range(fleet._FAIL_LIMIT):
            await world.http.post(
                "/api/fleet/redeem", json={"code": "ZZZZ-ZZZZ", "device": "rig"}
            )
        r = await world.http.post(
            "/api/fleet/redeem", json={"code": "ZZZZ-ZZZZ", "device": "rig"}
        )
    assert r.status_code == 429


async def test_the_code_is_never_written_to_a_log(world, monkeypatch):
    lines = []

    class Grab:
        def Printf(self, fmt, *args):
            lines.append(fmt % args if args else fmt)

    for name in ("InfoLog", "ErrorLog", "WarningLog"):
        monkeypatch.setattr(log, name, Grab())
    _only(world, "laptop", "rig")
    with world.on("laptop"):
        _, inv = await world.ui("POST", "/api/fleet/invite")
        # Enough wrong guesses to lock a caller out (that path logs).
        for _ in range(fleet._FAIL_LIMIT):
            await world.http.post(
                "/api/fleet/redeem", json={"code": "ZZZZ-ZZZZ", "device": "mini"}
            )
    fleet._LOCKED_UNTIL.clear()
    with world.on("rig"):
        await world.ui("POST", "/api/fleet/join", {"code": inv["code"]})
    raw = fleet.normalize_code(inv["code"])
    assert lines, "the lockout should have logged something"
    for line in lines:
        assert inv["code"] not in line and raw not in line and "ZZZZ" not in line


# --------------------------------------------------------------------------- #
# a peer invite and an own-computer code never stand in for each other
# --------------------------------------------------------------------------- #
PEER_CODE = "mfp1:" + "a" * 40 + "-abcd"


async def test_a_peer_invite_is_refused_before_anything_is_sent(world):
    with world.on("rig"):
        status, out = await world.ui(
            "POST", "/api/fleet/join", {"device": "laptop", "code": PEER_CODE}
        )
        assert status == 400 and out["code"] == "peer"
        status, out = await world.ui("POST", "/api/fleet/join", {"code": "nope"})
        assert status == 400 and out["code"] == "shape"
    assert not world.calls


async def test_a_peer_invite_never_redeems_as_an_own_computer_code(world):
    with world.on("laptop"):
        fleet.create_invite()
        r = await world.http.post(
            "/api/fleet/redeem", json={"code": PEER_CODE, "device": "rig"}
        )
    assert r.status_code == 403
    with world.on("laptop"):
        assert len(fleet.invites()) == 1  # the live code is untouched


def test_an_own_computer_code_is_never_a_peer_invite():
    code = fleet._invite_row({"code": "4F7K92QD", "expires_at": 0})["code"]
    assert peer_invite.code_from_text(code) == ""
    assert peer_invite.code_from_text("mindflock join " + code) == ""
    with pytest.raises(ValueError):
        peer_invite.parse_code(code)
    assert fleet.classify_code(code)["kind"] == "device"
    assert fleet.classify_code(PEER_CODE)["kind"] == "peer"


# --------------------------------------------------------------------------- #
# the CLI twin
# --------------------------------------------------------------------------- #
def test_cli_prints_youre_in_after_a_join_with_a_code(monkeypatch):
    from backend import cli_join

    monkeypatch.setattr(cli_join, "_signed_in", lambda agent: False)
    st = {"state": "joined", "along": ALONG}
    assert cli_join.youre_in_lines(st) == (
        "You're in. 3 projects, 4 routes and your settings came along. "
        "Sign in to Claude Code on this computer to start.\n"
        "Open MindFlock on this computer and choose Sign in."
    )
    monkeypatch.setattr(cli_join, "_signed_in", lambda agent: agent == "claude")
    assert cli_join.youre_in_lines(st).endswith("signed in on this computer too.")
    # An approved request (no along) and a failed join print nothing more.
    assert cli_join.youre_in_lines({"state": "joined", "along": None}) is None
    assert cli_join.youre_in_lines({"state": "error", "along": ALONG}) is None


def test_nothing_claims_to_have_come_along_when_sync_did_not_start(monkeypatch):
    """The join stands when settings sync didn't start (the other computer
    didn't answer in time), but then no count is claimed."""
    from backend import cli_join

    assert join_flock.came_along(ALONG, synced=False) == join_flock.NOT_YET
    assert "came along" not in join_flock.youre_in(ALONG, True, synced=False)
    monkeypatch.setattr(cli_join, "_signed_in", lambda agent: True)
    st = {
        "state": "joined",
        "along": ALONG,
        "error": "joined, but settings sync didn't start: mac-a is offline",
    }
    out = cli_join.youre_in_lines(st)
    assert join_flock.NOT_YET in out and "3 projects" not in out
    assert out.endswith("signed in on this computer too.")


def test_join_is_a_top_level_command_and_devices_join_still_works():
    from backend import cli

    parser = cli._build_parser()
    args = parser.parse_args(["join", "4F7K-92QD"])
    assert args.text == ["4F7K-92QD"]
    args = parser.parse_args(["devices", "join", "laptop", "4F7K-92QD"])
    assert args.device == "laptop" and args.code == ["4F7K-92QD"]
