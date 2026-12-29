#!/usr/bin/env python3
"""One Home for two computers, for real, on this one machine: never two
threads (the lead's brief, point 9).

    uv run --group dev --group web python scripts/qa/home_pair.py \\
        --run-dir /private/tmp/home-pair [--json out.json] [--keep]

Two sealed MindFlocks (scripts/mfpreview sandboxes: each its own home, tmux
socket and port, the stub agent; never the real server on 8765 or
``~/.mindflock``) play **laptop** and **mac-mini**, linked the way
scripts/qa/move_pair.py links them (two ports, the tailnet stand-in names
each peer's server). Sends are ideas ("idea: …"), so no agent starts.

* ``both on``  they agree on one home computer; sends from both land in
               its thread once each, and both computers show the same list;
* ``off``      the home computer dies; the other still sends (kept, shown,
               "waiting"); home comes back and has each of them once;
* ``moved``    home dies again; the other takes Home ("Move Home to…",
               epoch + 1) and sends; the old home comes back, hands over
               what it had and turns read-only ("Home moved to …");
* ``after``    both on after the move: a send from the old home lands once
               in the new home's thread, and both lists are the same.

Exit 0 when every check passed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from move_pair import PortDevice, free_port, pair  # noqa: E402
from placement_pair import LAPTOP, MINI, Run, seed_repo, wait  # noqa: E402

#: Seconds between each computer's looks at the other (core.home_link).
LOOK_S = "2"


class HomeDevice(PortDevice):
    def build_env(self) -> Dict[str, str]:  # noqa: D102
        env = super().build_env()
        env["MINDFLOCK_HOME_LOOK_S"] = LOOK_S
        return env


def host(d: HomeDevice) -> dict:
    st, body = d.api("GET", "/api/home/host")
    return (body or {}).get("host") or {} if st == 200 else {}


def thread(d: HomeDevice) -> List[dict]:
    st, body = d.api("GET", "/api/home?limit=300")
    return list((body or {}).get("entries") or []) if st == 200 else []


def host_view(d: HomeDevice) -> dict:
    st, body = d.api("GET", "/api/home?limit=1")
    return (body or {}).get("host") or {} if st == 200 else {}


def ids(d: HomeDevice) -> List[str]:
    return [e["id"] for e in thread(d)]


def stored_ids(d: HomeDevice) -> List[str]:
    """The ids in this computer's home.json as written on disk."""
    try:
        data = json.loads((d.mf_home / "home.json").read_text())
    except (OSError, ValueError):
        return []
    return [e.get("id") for e in data.get("entries") or []]


def say(d: HomeDevice, text: str) -> dict:
    st, body = d.api("POST", "/api/home/say", {"text": text})
    assert st == 200, (st, body)
    return body["entry"]


def agreed(a: HomeDevice, b: HomeDevice) -> Optional[str]:
    ha, hb = host(a), host(b)
    if ha.get("computer") and ha.get("computer") == hb.get("computer"):
        if int(ha.get("epoch") or 0) >= 1 and ha.get("epoch") == hb.get("epoch"):
            return ha["computer"]
    return None


def once(lst: List[str]) -> bool:
    return len(lst) == len(set(lst))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    run_dir = Path(a.run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    shared = run_dir / "shared"
    if shared.exists():
        subprocess.run(["rm", "-rf", str(shared)], check=True)
    shared.mkdir()
    bare = seed_repo(shared)
    p1, p2 = free_port(), free_port()
    while p2 == p1:
        p2 = free_port()
    laptop = HomeDevice(
        LAPTOP,
        MINI,
        port=p1,
        peer_port=p2,
        bare=bare,
        run_dir=run_dir / "laptop",
        scratch_parent=str(shared),
    )
    mini = HomeDevice(
        MINI,
        LAPTOP,
        port=p2,
        peer_port=p1,
        bare=bare,
        run_dir=run_dir / "mini",
        scratch_parent=str(shared),
    )
    devs = {LAPTOP: laptop, MINI: mini}
    r = Run()
    try:
        laptop.start()
        mini.start()
        pair(laptop, mini)
        thread(laptop)  # Home opened on the laptop first
        thread(mini)

        # -- both on ---------------------------------------------------------
        h = wait(
            "both to agree on one home computer", lambda: agreed(laptop, mini), 180, 1
        )
        home, other = devs[h], devs[MINI if h == LAPTOP else LAPTOP]
        r.step(
            "both on: one home computer, chosen once",
            True,
            home=h,
            laptop=host(laptop),
            mini=host(mini),
        )
        e1 = say(home, "idea: dark mode for the invoice pdf")
        e2 = say(other, "idea: a health endpoint for acme-api")
        wait("home to have both", lambda: {e1["id"], e2["id"]} <= set(ids(home)), 60, 1)
        wait(
            "the other's copy to match",
            lambda: ids(other)[-2:] == ids(home)[-2:],
            60,
            1,
        )
        r.step(
            "both on: each send in home's thread once, the same list on both",
            once(stored_ids(home)) and ids(home) == ids(other),
            home=ids(home),
            other=ids(other),
            stored=stored_ids(home),
        )

        # -- off -------------------------------------------------------------
        home.kill()
        wait(
            "the other to see home off",
            lambda: host_view(other).get("on") is False,
            240,
            2,
        )
        e3 = say(other, "idea: invoices in euros")
        e4 = say(other, "idea: a weekly digest")
        v = host_view(other)
        shown = ids(other)
        r.step(
            "off: sends still work, kept and shown as waiting",
            e3["kept"] == "waiting"
            and e4["kept"] == "waiting"
            and {e3["id"], e4["id"]} <= set(shown)
            and v.get("pending") == 2,
            kept=[e3["kept"], e4["kept"]],
            pending=v.get("pending"),
            on=v.get("on"),
        )
        home.restart()
        thread(home)
        wait(
            "home to merge what waited",
            lambda: {e3["id"], e4["id"]} <= set(stored_ids(home)),
            180,
            1,
        )
        time.sleep(float(LOOK_S) * 3)  # more looks: nothing is written twice
        st = stored_ids(home)
        r.step(
            "off: back, home has each waiting send once, in time order",
            once(st) and st.index(e3["id"]) < st.index(e4["id"]),
            stored=st,
            pending=host_view(other).get("pending"),
        )

        # -- moved -----------------------------------------------------------
        e5 = say(home, "idea: only home has this one")
        wait("the other to copy it", lambda: e5["id"] in ids(other), 60, 1)
        old_epoch = int(host(other).get("epoch") or 0)
        home.kill()
        wait(
            "the other to see home off",
            lambda: host_view(other).get("on") is False,
            240,
            2,
        )
        st, body = other.api("POST", "/api/home/move", {"to": other.name})
        moved = host(other)
        r.step(
            "moved: the other takes Home with a higher epoch",
            st == 200
            and moved.get("computer") == other.name
            and int(moved.get("epoch") or 0) == old_epoch + 1,
            status=st,
            host=moved,
        )
        e6 = say(other, "idea: sent on the new home")
        home.restart()
        thread(home)
        wait(
            "the old home to step down",
            lambda: (
                host(home).get("read_only") and host(home).get("computer") == other.name
            ),
            180,
            1,
        )
        wait(
            "the new home to have the old home's entries",
            lambda: {e1["id"], e2["id"], e3["id"], e4["id"], e5["id"], e6["id"]}
            <= set(stored_ids(other)),
            120,
            1,
        )
        hv = host_view(home)
        r.step(
            "moved: the old home hands over and turns read-only",
            bool(hv.get("read_only"))
            and hv.get("moved_to") == other.name
            and once(stored_ids(other)),
            old_home=hv,
            new_home_stored=stored_ids(other),
        )

        # -- after -----------------------------------------------------------
        e7 = say(home, "idea: sent from the old home")
        wait("the new home to have it", lambda: e7["id"] in stored_ids(other), 60, 1)
        wait("both lists to match", lambda: ids(home) == ids(other), 60, 1)
        final = stored_ids(other)
        r.step(
            "after: one thread, each send once, the same on both computers",
            once(final) and ids(home) == ids(other) and len(final) == 7,
            new_home=ids(other),
            old_home=ids(home),
            stored=final,
        )
    except Exception as err:  # noqa: BLE001
        r.step("ran to the end", False, error=repr(err)[:800])
    finally:
        if a.json:
            Path(a.json).write_text(json.dumps(r.steps, indent=2))
        if not a.keep:
            for d in (laptop, mini):
                d.stop()
            subprocess.run(["rm", "-rf", str(shared)], check=False)
    failed = [s for s in r.steps if not s["ok"]]
    print("\n%d of %d checks passed" % (len(r.steps) - len(failed), len(r.steps)))
    return 1 if failed or not r.steps else 0


if __name__ == "__main__":
    sys.exit(main())
