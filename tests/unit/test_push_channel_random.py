"""The app channel's rules under random sequences (seeded, a few seconds).

Each run opens, answers (at the desk and on a phone), hides for some looks
and re-identifies cards, fails sources, looks at sessions and uses the
desktop, switches the relay off and on, restarts the server (memory gone,
the store kept), answers the relay's calls with errors and runs a second
server on the same home (half the runs with no relay address). After every
look:

* no clear goes for a card still in the list, nor for one missing for less
  than ``CLEAR_AFTER_S`` unless it was answered on a phone (rule 4);
* a card is never pushed to a phone twice in one stay: between two pushes
  of one answer id to one phone, a clear of it went (rule 3);
* no answer id is ever loud twice on one phone, and it comes back at most
  three times in an hour (rules 3 and 8);
* a card that opened while the switch was off is never pushed (rule 2);
* the server without the lease sends nothing (rule 6).

At the end (sources whole, nobody looking, switch on, the relay answering)
everything settles: every card still listed that opened while the switch
was on is on every phone (rule 1), nothing else is, and no clear is owed.

``PUSH_RANDOM_SEEDS=300`` runs more seeds (the suite runs 6).
"""

from __future__ import annotations

import os
import random

import pytest

from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps

from . import push_sender_kit as kit
from .test_push_channel import Rig, card
from .test_push_channel_rules import scratch  # noqa: F401 - own files and settings

KINDS = ("permission", "review", "question")
GAPS = ("reviews", "waiting", "sessions", "autopilot", "overlap")
ERRORS = (
    202,
    202,
    503,
    502,
    TimeoutError("read"),
    (429, b'{"error":"rate_limited"}', {"Retry-After": "40"}),
)
STEPS = (1, 2, 5, 5, 10, 30, 60, 300)
SEEDS = int(os.environ.get("PUSH_RANDOM_SEEDS", "6"))


def _hidden_by(gap, kind):
    kinds = D.gap_kinds(gap)
    return kinds is None or kind in kinds


class World:
    def __init__(self, seed):
        self.rnd = random.Random(seed)
        self.rig = Rig(phones=("p1", "p2"))
        self.open = {}  # i -> card
        self.while_off = set()  # answer ids that opened while the switch was off
        self.offs = 0  # off periods so far
        self.off_at_open = {}  # answer id -> offs when it opened (while off)
        self.next = 0
        self.hide = {}  # i -> looks left without it
        self.listed_at = {}  # answer id -> mono of the last look it was listed in
        self.on_phone_answer = set()
        self.pushes = {}  # (pid, aid) -> [sender clock of each push]
        self.since_clear = {}  # (pid, aid) -> pushes since its last clear
        self.loud = set()
        assert ps.LEASE.held()  # this server started first: it holds the lease
        self.lease = ps.Lease()
        self.other_script = kit.Script()
        blind = self.rnd.random() < 0.5  # half the runs: it has no relay address
        self.other = kit.sender(
            self.other_script,
            switch=kit.Switch(True, "") if blind else self.rig.switch,
            lease=self.lease.held,
        )
        self.other_ch = NA.AppChannel(
            self.other,
            cards=lambda: (self.visible(), list(self.rig.gaps)),
            quiet=self.rig.quiet,
            computer=lambda: "x",
            answer_only=lambda pid: False,
            monotonic=self.rig.mono,
        )

    def visible(self):
        out = []
        for i, c in self.open.items():
            if i in self.hide:
                continue
            if any(_hidden_by(g, c["kind"]) for g in self.rig.gaps):
                continue
            out.append(c)
        return out

    def new_card(self, kind=None, title=None, headline="Run the tests?"):
        i = self.next
        self.next += 1
        c = self.open[i] = card(
            i,
            kind=kind or self.rnd.choice(KINDS),
            title=title or "s%d" % i,
            headline=headline,
            since=self.rig.sender.clock() - 1,  # opened just before this look
        )
        if not self.rig.switch.on:
            self.while_off.add(CA.answer_id(c))
            self.off_at_open[CA.answer_id(c)] = self.offs

    def step(self):
        rnd, rig = self.rnd, self.rig
        op = rnd.random()
        if op < 0.25 and len(self.open) < 24:
            self.new_card()
        elif op < 0.34 and self.open:
            del self.open[rnd.choice(list(self.open))]  # answered at the desk
        elif op < 0.38 and self.open:
            c = self.open.pop(rnd.choice(list(self.open)))  # answered on a phone
            self.on_phone_answer.add(CA.answer_id(c))
            rig.channel.answered(CA.answer_id(c))
            assert rig.sender.wait_idle()
            self.check(rig.cards)  # the look it asked for, on the old list
        elif op < 0.48 and self.open:
            self.hide[rnd.choice(list(self.open))] = rnd.randint(1, 4)
        elif op < 0.54 and self.open:
            i = rnd.choice(list(self.open))
            old = self.open.pop(i)  # the same question under a new id
            self.new_card(old["kind"], old["session"]["title"], old["headline"])
        elif op < 0.61:
            rig.gaps = rnd.sample(GAPS, rnd.choice((0, 0, 1, 2)))
        elif op < 0.65:
            rig.switch.on = not rig.switch.on
            self.offs += not rig.switch.on
        elif op < 0.69 and self.open:
            c = self.open[rnd.choice(list(self.open))]
            rig.quiet.looking = {c["session"]["title"]} if rnd.random() < 0.7 else set()
            rig.quiet.desktop = rnd.random() < 0.3
        elif op < 0.74:
            pp._CACHE.update({"path": None, "sig": None, "phones": {}})
            if rnd.random() < 0.5:
                rig.sender = kit.sender(
                    rig.script, switch=rig.switch, clock=rig.sender.clock
                )
            rig.channel = rig.new_channel()
        elif op < 0.82:
            rig.script.answers = [rnd.choice(ERRORS) for _ in range(rnd.randint(1, 4))]
        else:
            self.other.tick()
            self.other.reconcile()
            self.other_ch.look()
            assert self.other.wait_idle()
        self.look()
        for i in list(self.hide):
            self.hide[i] -= 1
            if self.hide[i] <= 0 or i not in self.open:
                del self.hide[i]
        dt = rnd.choice(STEPS)
        rig.mono.t += dt
        rig.sender.clock.advance(dt)

    def look(self):
        rig = self.rig
        rig.cards = self.visible()
        rig.channel.look()
        assert rig.sender.wait_idle()
        self.check(rig.cards)

    def check(self, listed):
        assert self.other_script.requests == [], "the server without the lease sent"
        listed = {CA.answer_id(c) for c in listed}
        now, mono = self.rig.sender.clock(), self.rig.mono()
        for pid, m in self.rig.sent():
            aid = m["card"]["id"]
            if not aid:
                continue  # a proving note
            key = (pid, aid)
            if m["kind"] == "clear":
                assert aid not in listed, "a clear for a card still listed"
                if aid not in self.on_phone_answer:
                    gone_for = mono - self.listed_at.get(aid, mono)
                    assert gone_for > NA.CLEAR_AFTER_S, "a clear after one look"
                self.since_clear[key] = 0
                continue
            assert self.since_clear.get(key, 0) == 0, "pushed twice in one stay"
            assert aid not in self.while_off or (
                self.offs - self.off_at_open[aid] >= pp.MAX_WINDOWS
            ), "a card that opened while off was pushed"
            self.since_clear[key] = 1
            times = self.pushes.setdefault(key, [])
            times.append(now)
            assert len([t for t in times if now - t < 3600]) <= 4, "too many returns"
            if not m.get("quiet"):
                assert key not in self.loud, "loud twice"
                self.loud.add(key)
        for aid in listed:
            self.listed_at[aid] = mono

    def settle(self):
        rig = self.rig
        rig.gaps, rig.switch.on, rig.script.answers = [], True, []
        rig.quiet.looking, rig.quiet.desktop = set(), False
        self.hide.clear()
        for _ in range(140):  # more than an hour: returns held back may go
            self.look()
            rig.mono.t += 30
            rig.sender.clock.advance(30)
        listed = {CA.answer_id(c) for c in rig.cards}
        for pid in ("p1", "p2"):
            rec = pp.get(pid)
            assert rec.clears == {}, "a clear still owed"
            assert set(rec.cards.values()) <= listed, "a card left on a phone"
            for c in rig.cards:
                aid = CA.answer_id(c)
                if aid in self.while_off:
                    continue  # backlog: opened while the switch was off
                assert (
                    rec.cards.get(c["id"]) == aid
                ), "a waiting card never put on the phone (rule 1)"

    def close(self):
        self.lease.release()


@pytest.mark.parametrize("seed", range(SEEDS))
def test_random_sequences_keep_the_rules(seed):
    w = World(seed)
    try:
        for _ in range(160):
            w.step()
        w.settle()
    finally:
        w.close()
