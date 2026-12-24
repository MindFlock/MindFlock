"""The computer's off switch, as the reference client implements it (CONTRACT.md §6).

The switch itself lives in the computer's settings and is built by T-153; these
tests hold the reference client T-153 follows to "off means no request at all".
"""

from __future__ import annotations

from mindflock_relay.client import Result, new_activity_id

from .conftest import DEVICE, START


async def test_off_makes_no_request_of_any_kind(
    phone, computer, recorder, switch, apple
):
    await phone.register(DEVICE, la_start_token=START)
    before = len(recorder.requests)
    switch["on"] = False
    aid = new_activity_id()
    assert await computer.send_card("k-permission", {"headline": "h"}) is Result.OFF
    assert await computer.activity("start", aid, {}, {}) is Result.OFF
    assert await computer.activity("update", aid, {}) is Result.OFF
    assert await computer.unregister() is Result.OFF
    assert len(recorder.requests) == before and apple.sent == []


async def test_the_switch_is_read_at_every_call(
    phone, computer, recorder, switch, apple
):
    await phone.register(DEVICE)
    assert await computer.send_card("k-review", {}) is Result.SENT
    switch["on"] = False
    assert await computer.send_card("k-review", {}) is Result.OFF
    switch["on"] = True
    assert await computer.send_card("k-review", {}) is Result.SENT
    assert len(apple.sent) == 2


async def test_nothing_is_kept_to_send_later(phone, computer, switch, apple):
    await phone.register(DEVICE)
    switch["on"] = False
    for _ in range(3):
        await computer.send_card("k-question", {"headline": "while off"})
    switch["on"] = True
    assert apple.sent == []  # turning back on sends nothing from the off time
    await computer.send_card("k-question", {"headline": "new"})
    assert len(apple.sent) == 1


async def test_off_is_checked_before_any_sealing_or_network(keys):
    """With the switch off, the client never even calls its transport."""
    from mindflock_relay.client import ComputerClient

    calls = []

    async def post(url, headers, body):  # pragma: no cover - must not run
        calls.append(url)
        return 202, b""

    client = ComputerClient("https://relay.invalid", keys[0], post, lambda: False)
    assert await client.send_card("k-review", {}) is Result.OFF
    assert calls == []
