"""The app channel's rules under random sequences (seeded, a few seconds).

The world is built so that it does not share the code's assumptions:

* cards of every pushed kind, whose ``since`` is the time it opened, long
  before (an agent idle since the night), missing, or in the future; a card
  asked again (its id kept, a new ``since``: a new answer id); the holder's
  restart stamping waiting cards anew the same way;
* two servers on one home, each with its own lease, memory and channel;
  either may look first, one may have no relay address (one always has);
  the switch is a scratch settings.json read by the real switch, turned off
  and on between looks and in the middle of a send; a read of settings.json
  or of the push store fails now and then;
* the relay is one script both servers call: it opens every sealed note with
  the phone's key and keeps what it received; it answers 202, 5xx,
  time-outs and 429s with a pause, on its own random draws;
* the wall clock jumps forward and back, apart from the monotonic one;
  servers restart (memory gone, the store kept).

Where each card's stay began comes from the world, not the store: "new"
(first listed while the switch was on), "backlog" (while off), or "either"
where the world can't tell (a look whose reads failed; an absence the code
may or may not have taken for the card leaving; a card asked again that the
sending process never listed, which to it looks like a restart's stamp).
A card absent in two clean looks (no gap, nothing failed, no restart) at
least CLEAR_AFTER_S apart left: its next listing starts a new stay.

Checked against what the relay received, never against the store:

* rule 1: at the end, every card still listed whose stay began "new" was
  received by the relay for every phone, unless the relay asked for a pause
  (429) while it waited;
* rule 2: a card whose stay began "backlog" is never received;
* rule 3: no card is received twice for a phone in one stay, none is loud
  twice;
* rule 4: no clear for a card still listed, nor for one gone for less than
  ``CLEAR_AFTER_S`` unless it was answered on the phone;
* rule 6: only a server holding its lease, and with an address, calls;
* at the end every card that left was cleared (unless its three tries were
  answered with errors).

``PUSH_RANDOM_SEEDS=300`` runs more seeds (the suite runs 10: each of the
four faults of review 6, put back alone, fails one of them).
"""

from __future__ import annotations

import json
import os
import random

import pytest

from backend.config import settings as ST
from backend.web.addons import notify_app as NA
from backend.web.core import card_answer as CA
from backend.web.core import decisions as D
from backend.web.core import push_pairs as pp
from backend.web.core import push_sender as ps

from . import push_sender_kit as kit
from .test_push_channel import Mono, Quiet, card
from .test_push_channel_rules import scratch  # noqa: F401 - own files and settings

KINDS = sorted(CA.RELAY_KIND)
GAPS = ("reviews", "waiting", "sessions", "autopilot", "overlap", "flights")
HEADLINES = ("Run the tests?", "Allow rm -rf build?", "Ship it?")
ERRORS = (
    503,
    502,
    TimeoutError("read"),
    (429, b'{"error":"rate_limited"}', {"Retry-After": "40"}),
)
PAUSE_S = 40
STEPS = (1, 2, 5, 5, 10, 30, 60, 300)
SEEDS = int(os.environ.get("PUSH_RANDOM_SEEDS", "10"))
PHONES = ("p1", "p2")


def _hidden_by(gap, kind):
    kinds = D.gap_kinds(gap)
    return kinds is None or kind in kinds


class Server:
    def __init__(self, world, name, blind):
        self.world, self.name, self.blind = world, name, blind
        self.lease = ps.Lease()
        self.start()

    def start(self):
        w = self.world
        # answer ids this process listed holding the lease (sure, maybe)
        self.saw, self.maybe = set(), set()

        def switch():  # the real switch over the scratch settings.json
            on, address, _problem = ps.SWITCH.read(fresh=True)
            return on, "" if self.blind else address, not ps.SWITCH.unreadable

        self.sender = kit.sender(
            lambda url, headers, body: w.relay(self, url, headers, body),
            clock=w.wall,
            switch=switch,
            lease=self.lease.held,
            paired=w.paired,
        )
        # Each lane's job runs at once, in the order handed over: a seed is
        # one sequence whatever the threads would have done.
        self.sender._submit = lambda lane, job: (job(), True)[1]
        self.channel = NA.AppChannel(
            self.sender,
            cards=lambda: (w.visible(), list(w.gaps)),
            quiet=w.quiet,
            computer=lambda: "x",
            answer_only=lambda pid: False,
            monotonic=w.mono,
        )

    def restart(self):
        self.lease.release()  # the process ended: its lock goes with it
        pp._CACHE.update({"path": None, "sig": None, "phones": {}})
        self.start()


class World:
    def __init__(self, seed, monkeypatch):
        self.rnd = random.Random(seed)
        # The relay answers on the sender's threads: its own draws, so the
        # world's steps stay the same whatever order the threads ran in.
        self.rnd_relay = random.Random(seed + 10_000)
        self.wall, self.mono, self.quiet = kit.Clock(), Mono(), Quiet()
        self.keys = {pid: kit.pair(pid, now=self.wall())[1] for pid in PHONES}
        self.tokens = {k.sender_token: pid for pid, k in self.keys.items()}
        self.on = self.rnd.random() < 0.7
        self.save()
        self.fail_settings = self.fail_store = 0
        self.dirty = False  # an injected read failure happened in this step
        self.answers = []
        self.flip_in_send = 0.0
        self.reflip = 0  # steps until a switch turned off in a send is on again
        self.fail_paired = 0.0  # the chance a phone-list read fails, while
        self.outage = 0  # steps the phone list stays hard to read
        self.open, self.next, self.hide, self.gaps = {}, 0, {}, []
        # answer id -> where its stay began: "new" (first listed while on),
        # "backlog" (while off), "either" (the world can't tell: a look that
        # failed, an absence the code may or may not have taken for gone).
        self.cls = {}
        # answer id -> [first, last, looks, clean] of its absence from the list
        self.absent = {}
        self.restarted = False
        # an answer id asked again or stamped anew -> the last one listed
        self.asked = {}
        self.looks = 0
        self.checked = 0
        self.got = []  # (phone, kind, answer id, quiet, ok) the relay received
        self.pushed = {}  # (phone, answer id) -> pushes in this stay
        self.loud = set()
        self.listed_at = {}
        self.on_phone_answer = set()
        self.pause_until = {pid: 0.0 for pid in PHONES}
        self.excused = {pid: set() for pid in PHONES}
        self.clear_fails = {}
        self.step_on = self.on
        blind = self.rnd.choice(((False, False), (True, False), (False, True)))
        self.servers = [Server(self, n, b) for n, b in zip("AB", blind)]
        self.rnd.shuffle(self.servers)  # either may look first

        real_strict, real_read = ST.load_settings_strict, pp._read

        def strict():
            if self.fail_settings:
                self.fail_settings -= 1
                self.dirty = True
                raise ST.SettingsUnreadable("EMFILE")
            return real_strict()

        def read(p):
            if self.fail_store:
                self.fail_store -= 1
                self.dirty = True
                raise PermissionError("busy")
            return real_read(p)

        monkeypatch.setattr(ST, "load_settings_strict", strict)
        monkeypatch.setattr(pp, "_read", read)
        monkeypatch.setattr(ps, "LEASE_RETRY", 0.0)

    # -- the world -----------------------------------------------------------------

    def save(self):
        doc = {"notifications": {"app_push": self.on, "app_push_relay": kit.RELAY}}
        ST.settings_path().write_text(json.dumps(doc))

    def flip(self):
        self.on = not self.on
        self.save()
        if self.rnd.random() < 0.3:
            self.fail_settings = 1  # the read right after the save fails

    def visible(self):
        out = []
        for i, c in self.open.items():
            if i in self.hide:
                continue
            if any(_hidden_by(g, c["kind"]) for g in self.gaps):
                continue
            out.append(c)
        return out

    def since(self):
        r, now = self.rnd.random(), self.wall()
        if r < 0.3:
            return now - 1
        if r < 0.6:
            return now - self.rnd.randint(60, 40000)  # idle since long ago
        if r < 0.8:
            return None
        return now + self.rnd.randint(1, 9000)  # a clock that was ahead

    def new_card(self, kind=None, title=None, headline=None, i=None):
        if i is None:
            i, self.next = self.next, self.next + 1
        c = self.open[i] = card(
            i,
            kind=kind or self.rnd.choice(KINDS),
            title=title or "s%d" % i,
            headline=headline or self.rnd.choice(HEADLINES),
            since=self.since(),
        )
        return c

    def again(self, i, stamp=False):
        """Card ``i`` with a new ``since``: the same card id and question,
        a new answer id. ``stamp``: the holder's restart stamped it anew
        (the same card); else it was asked again (a new card)."""
        old = self.open[i]
        args = (old["kind"], old["session"]["title"], old["headline"], i)
        new = CA.answer_id(self.new_card(*args))
        root = CA.answer_id(old)
        if root not in self.cls:  # never listed: back to the last one listed
            root = self.asked.pop(root, root)
        self.asked[new] = root

    # -- the relay -----------------------------------------------------------------

    def paired(self):
        """The phone list (core.mobile_access), which can't be read now and
        then: the sender answers UNKNOWN, before any request."""
        if self.rnd_relay.random() < self.fail_paired:
            return None
        return kit.anyone()

    def relay(self, server, url, headers, body):
        assert server.lease._fh is not None, "a server without the lease called"
        assert not server.blind, "a server with no address called"
        pid = self.tokens[headers["Authorization"].split()[-1]]
        answer = self.answers.pop(0) if self.answers else 202
        if url.endswith("/v1/send"):
            note = kit.opened(self.keys[pid], body)
            ok = answer == 202
            self.got.append(
                (pid, note["kind"], note["card"].get("id"), bool(note.get("quiet")), ok)
            )
        if isinstance(answer, tuple) and answer[0] == 429:
            self.pause_until[pid] = max(self.pause_until[pid], self.wall() + PAUSE_S)
        if self.rnd_relay.random() < self.flip_in_send:
            self.flip()  # the switch changes while a batch is on its way
            if not self.on:
                self.reflip = self.rnd_relay.randint(1, 2)  # and on again soon
        if isinstance(answer, BaseException):
            raise answer
        if isinstance(answer, int):
            return answer, {}, b'{"ok":true}' if answer < 400 else b"{}"
        return answer[0], answer[2] if len(answer) > 2 else {}, answer[1]

    # -- a step ----------------------------------------------------------------------

    def step(self):
        rnd = self.rnd
        self.dirty, self.step_on, self.restarted = False, self.on, False
        self.flip_in_send = 0.0
        self.outage = max(0, self.outage - 1)
        self.fail_paired = 0.6 if self.outage else 0.0
        if self.reflip:
            self.reflip -= 1
            if not self.reflip and not self.on:
                self.flip()
        op = rnd.random()
        if op < 0.20 and len(self.open) < 20:
            burst = rnd.randint(2, 8) if rnd.random() < 0.25 else 1  # a batch
            for _ in range(min(burst, 20 - len(self.open))):
                self.new_card()
        elif op < 0.27 and self.open:
            del self.open[rnd.choice(list(self.open))]  # answered at the desk
        elif op < 0.30 and self.open:
            c = self.open.pop(rnd.choice(list(self.open)))  # answered on a phone
            self.on_phone_answer.add(CA.answer_id(c))
            for s in self.servers:
                s.channel.answered(CA.answer_id(c))
                assert s.sender.wait_idle()
        elif op < 0.38 and self.open:
            self.hide[rnd.choice(list(self.open))] = rnd.randint(1, 4)
        elif op < 0.43 and self.open:
            self.again(rnd.choice(list(self.open)))
        elif op < 0.48:
            self.gaps = rnd.sample(GAPS, rnd.choice((0, 0, 1, 2)))
        elif op < 0.53:
            self.flip()
        elif op < 0.60:
            self.flip_in_send = 0.5
        elif op < 0.63 and self.open:
            c = self.open[rnd.choice(list(self.open))]
            self.quiet.looking = (
                {c["session"]["title"]} if rnd.random() < 0.7 else set()
            )
            self.quiet.desktop = rnd.random() < 0.3
        elif op < 0.68:
            s = rnd.choice(self.servers)
            held = s.lease._fh is not None
            s.restart()
            self.restarted = True
            if held and rnd.random() < 0.6:  # the holder's cards, stamped anew
                for i in [i for i in self.open if rnd.random() < 0.5]:
                    self.again(i, stamp=True)
        elif op < 0.75:
            self.answers = [rnd.choice(ERRORS) for _ in range(rnd.randint(1, 3))]
        elif op < 0.78:
            self.wall.advance(rnd.choice((-1, 1)) * rnd.randint(600, 7200))
        elif op < 0.82:
            self.fail_settings = rnd.randint(1, 2)
        elif op < 0.85:
            self.fail_store = 1
            pp._CACHE["sig"] = None
        elif op < 0.90:
            self.outage = rnd.randint(1, 8)  # the phone list, unreadable a while
            self.fail_paired = 0.6
        self.step_on = self.on  # as the look finds it (a send may flip it)
        self.look()
        for i in list(self.hide):
            self.hide[i] -= 1
            if self.hide[i] <= 0 or i not in self.open:
                del self.hide[i]
        dt = rnd.choice(STEPS)
        self.mono.t += dt
        self.wall.advance(dt)

    def look(self):
        listed = self.visible()
        servers = list(self.servers)
        self.rnd.shuffle(servers)
        aids = {CA.answer_id(c) for c in listed}
        self.looks += 1
        for s in servers:
            if self.rnd.random() < 0.3:
                s.sender.tick()
            s.channel.look()
            assert s.sender.wait_idle()
            # Rule 6: a server with no address never takes or keeps the lease.
            assert not (s.blind and s.lease._fh is not None), "no address, lease held"
        self.classify(aids)  # this listing's stays first, then what was sent
        self.check(listed, self.got[self.checked :])  # a poke's look's too
        self.checked = len(self.got)
        for s in servers:
            if s.lease._fh is not None:
                (s.maybe if self.dirty else s.saw).update(aids)
                s.maybe.update(aids)
        now = self.wall()
        for pid in PHONES:
            if now < self.pause_until[pid]:
                self.excused[pid].update(CA.answer_id(c) for c in listed)

    def classify(self, listed):
        """Where each listed card's stay began, as the world saw it. A card
        absent in two clean looks (no gap, nothing failed, no restart) at
        least CLEAR_AFTER_S apart surely left: its next listing starts a new
        stay. Absent in fewer looks, or for less: surely not. Else: either."""
        mono = self.mono()
        clean = not (self.dirty or self.restarted or self.gaps)
        for aid in list(self.cls):
            a = self.absent.get(aid)
            if aid not in listed:
                if a is None:
                    a = self.absent[aid] = [mono, mono, 0, True]
                a[1], a[2], a[3] = mono, a[2] + 1, a[3] and clean
                continue
            if a is None:
                continue
            left = self.left(aid)
            del self.absent[aid]
            if left == "yes":
                del self.cls[aid]  # surely gone: a new stay
            elif left == "maybe":
                self.cls[aid] = "either"
        holder = [s for s in self.servers if s.lease._fh is not None]
        for aid in listed:
            root = self.asked.pop(aid, None)
            if aid in self.cls:
                continue
            fresh = "either" if self.dirty else "new" if self.step_on else "backlog"
            if root is None or root not in self.cls:
                self.cls[aid] = fresh
            elif self.dirty or len(holder) != 1:
                self.cls[aid] = "either"
            elif root in holder[0].saw:
                self.cls[aid] = fresh  # this process listed it: a new card
            elif root in holder[0].maybe:
                self.cls[aid] = "either"
            else:  # to this process, a restart's stamp: it keeps the place
                left = self.left(root)  # unless its note has gone
                self.cls[aid] = (
                    fresh
                    if left == "yes"
                    else (self.cls[root] if left == "no" else "either")
                )

    def left(self, aid):
        """Whether ``aid`` surely left the list (``yes``), surely not
        (``no``), or the world can't tell (``maybe``): see :meth:`classify`."""
        a = self.absent.get(aid)
        if a is None or a[2] < 2 or a[1] - a[0] < NA.CLEAR_AFTER_S:
            return "no"
        if a[3] and a[1] - a[0] >= NA.CLEAR_AFTER_S + 1:
            return "yes"
        return "maybe"

    def check(self, listed, got):
        listed = {CA.answer_id(c) for c in listed}
        mono = self.mono()
        for pid, kind, aid, quiet, ok in got:
            if not aid:
                continue  # a proving note
            key = (pid, aid)
            if kind == "clear":
                assert aid not in listed, "a clear for a card still listed"
                if aid not in self.on_phone_answer:
                    gone_for = mono - self.listed_at.get(aid, mono)
                    assert gone_for > NA.CLEAR_AFTER_S, "a clear after one look"
                self.pushed[key] = 0
                fails = self.clear_fails.setdefault(key, [])
                fails.append(not ok)
                continue
            assert self.cls.get(aid) != "backlog", "a card listed while off was pushed"
            assert self.pushed.get(key, 0) == 0, "pushed twice in one stay"
            self.pushed[key] = 1
            cid = CA.card_id_of(aid)
            for other in [k for k in self.pushed if k[0] == pid and k[1] != aid]:
                if CA.card_id_of(other[1]) == cid:
                    self.pushed[other] = 0  # replaced on the phone: its stay ends
            if not quiet:
                assert key not in self.loud, "loud twice"
                self.loud.add(key)
        for aid in listed:
            self.listed_at[aid] = mono

    def settle(self):
        self.answers, self.fail_settings, self.fail_store = [], 0, 0
        self.flip_in_send, self.fail_paired, self.reflip = 0.0, 0.0, 0
        self.outage = 0
        if not self.on:
            self.flip()
            self.fail_settings = 0
        self.gaps, self.hide = [], {}
        self.quiet.looking, self.quiet.desktop = set(), False
        for _ in range(140):  # more than an hour: every wait ends
            self.step_on, self.dirty = self.on, False
            self.look()
            self.mono.t += 30
            self.wall.advance(30)
        listed = {CA.answer_id(c) for c in self.visible()}
        last = {}
        for pid, kind, aid, _quiet, _ok in self.got:
            if aid:
                last[(pid, aid)] = kind
        for pid in PHONES:
            for aid in listed:
                if self.cls.get(aid) != "new" or aid in self.excused[pid]:
                    continue
                assert last.get((pid, aid), "clear") != "clear", (
                    "rule 1: a card listed while on never reached the phone",
                    pid,
                    aid,
                )
        for (pid, aid), kind in last.items():
            if kind == "clear" or aid in listed:
                continue
            fails = self.clear_fails.get((pid, aid), [])
            if len(fails) >= NA.CLEAR_TRIES and all(fails[-NA.CLEAR_TRIES :]):
                continue  # its three tries were answered with errors
            assert False, ("a card that left was never cleared", pid, aid)

    def close(self):
        for s in self.servers:
            s.lease.release()


@pytest.mark.parametrize("seed", range(SEEDS))
def test_random_sequences_keep_the_rules(seed, monkeypatch):
    w = World(seed, monkeypatch)
    try:
        for _ in range(160):
            w.step()
        w.settle()
    finally:
        w.close()
