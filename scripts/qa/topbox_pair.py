#!/usr/bin/env python3
"""The top box reaches the other computer, for real, on this one machine
(backend core/computer_words.py, routes/dispatch.py; docs/web-ui.md
"Sending to a session" → "On another computer").

    uv run --group dev --group web python scripts/qa/topbox_pair.py \\
        --run-dir /tmp/topbox-pair [--json out.json] [--b-repo <0.24.2 checkout>]

Two sealed MindFlocks (scripts/qa/move_pair.py's pair: each its own home,
tmux socket, port and stub ``claude``, on 127.0.0.1, linked as two computers
of one person) play **laptop** and **mac-mini**. Every request is the one
the laptop's page makes, sent to the laptop.

* ``new``    "a new session on the mac mini that …" typed into the laptop's
             top box (``POST /api/dispatch``, no grace): one session starts
             on the mac-mini, in its checkout of the same project (matched
             by its git remote), with the words that only said where taken
             out; nothing starts on the laptop;
* ``queue``  "tell fix on the mac mini to …": the words go on the queue of
             the mac-mini's session ``fix``, nothing typed here.

``--b-repo`` runs the mac-mini on another checkout (0.24.2: ``git -C
<clone> archive v0.24.2 | tar -x -C <dir>``). Exit 0 when every check
passed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path
from typing import List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from move_pair import free_port, make, pair  # noqa: E402
from paste_pair import Computer, req  # noqa: E402
from placement_pair import LAPTOP, MINI, Run, seed_repo, wait  # noqa: E402

CASES = ("new", "queue")


def q(title: str) -> str:
    return urllib.parse.quote(title, safe="")


def names(dev) -> List[str]:
    return [str(r.get("title")) for r in dev.rows() if not r.get("device")]


def dispatch(laptop, text: str) -> dict:
    """Send ``text`` from the laptop's top box; the batch once no piece is
    still waiting or going."""
    st, body = req(laptop, "POST", "/api/dispatch", {"text": text})
    if st != 200:
        raise RuntimeError("dispatch: %s %s" % (st, body))
    bid = body["batch"]["id"]

    def done():
        _st, b = req(laptop, "GET", "/api/dispatch/" + bid)
        b = (b or {}).get("batch") or {}
        going = [
            p for p in b.get("pieces") or [] if p.get("state") in ("waiting", "sending")
        ]
        return b if b and not going else None

    return wait("the message to go", done, 90, 1)


def case_new(r: Run, laptop, mini) -> None:
    before_here, before_there = set(names(laptop)), set(names(mini))
    text = "a new session on the mac mini that adds a health check to demo"
    st, prev = req(laptop, "POST", "/api/dispatch/preview", {"text": text})
    [shown] = prev.get("pieces") or [{}]
    r.step(
        "before Enter, the line says where: a new session on mac-mini",
        st == 200
        and (shown.get("where") or {}).get("key") == MINI
        and (shown.get("to") or {}).get("device") == MINI,
        piece=shown,
    )
    batch = dispatch(laptop, text)
    [p] = batch["pieces"]
    res = p.get("result") or {}
    r.step(
        "sent: the piece names the session on mac-mini",
        p.get("state") == "sent"
        and str(res.get("session", "")).startswith(MINI + "::"),
        piece=p,
    )
    made = wait(
        "the new session on the mac-mini",
        lambda: [n for n in names(mini) if n not in before_there],
        90,
        1,
    )
    title = made[0] if made else ""
    row = next((x for x in mini.rows() if x.get("title") == title), {})
    r.step(
        "one session started there, in its checkout of the same project",
        len(made) == 1
        and str(mini.checkout) in str(row.get("repo_path") or row.get("path") or ""),
        made=made,
        path=row.get("path"),
        repo_path=row.get("repo_path"),
    )
    prompt = str(
        row.get("last_prompt_full") or row.get("last_prompt") or row.get("task") or ""
    )
    r.step(
        "its first prompt is the work, without 'on the mac mini'",
        "health check" in prompt.lower() and "mac mini" not in prompt.lower(),
        prompt=prompt[:300],
    )
    time.sleep(2)
    r.step(
        "nothing started on the laptop",
        set(names(laptop)) == before_here,
        laptop=sorted(set(names(laptop)) - before_here),
    )


def case_queue(r: Run, laptop, mini) -> None:
    batch = dispatch(laptop, "tell fix on the mac mini to add a comment to app.py")
    [p] = batch["pieces"]
    r.step(
        "queued for fix on mac-mini",
        p.get("state") == "queued"
        and (p.get("to") or {}).get("title") == MINI + "::fix"
        and p.get("undo", {}).get("can") is False,
        piece=p,
    )
    st, body = mini.api("GET", "/api/instances/%s/queue" % q("fix"))
    items = body.get("items") if isinstance(body, dict) else body
    texts = [str(i.get("text") or "") for i in items or [] if isinstance(i, dict)]
    row = mini.row("fix") or {}
    typed = str(row.get("last_prompt_full") or row.get("last_prompt") or "")
    r.step(
        "the words wait on fix's queue there (or it typed them already)",
        any("comment to app.py" in t for t in texts) or "comment to app.py" in typed,
        status=st,
        queue=texts,
        typed=typed[:200],
    )


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-dir", required=True, help="scratch folder for the run")
    ap.add_argument("--json", help="write the checks here")
    ap.add_argument("--only", default="", help="comma-separated cases")
    ap.add_argument("--keep", action="store_true", help="leave both running")
    ap.add_argument(
        "--b-repo", type=Path, help="the MindFlock checkout the mac-mini runs"
    )
    a = ap.parse_args(argv)
    cases = [c for c in (a.only.split(",") if a.only else CASES) if c]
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
    laptop = Computer(
        LAPTOP,
        MINI,
        port=p1,
        peer_port=p2,
        bare=bare,
        run_dir=run_dir / "laptop",
        scratch_parent=str(shared),
    )
    mini = Computer(
        MINI,
        LAPTOP,
        port=p2,
        peer_port=p1,
        bare=bare,
        run_dir=run_dir / "mini",
        scratch_parent=str(shared),
        repo=a.b_repo,
    )
    r = Run()
    runners = {"new": case_new, "queue": case_queue}
    try:
        laptop.start()
        mini.start()
        print(
            "laptop %s (%s) · mac-mini %s (%s)"
            % (laptop.base_url, laptop.version, mini.base_url, mini.version)
        )
        pair(laptop, mini)
        req(laptop, "POST", "/api/dispatch/settings", {"grace_s": 0})
        make(mini, "fix")
        make(laptop, "here")
        wait(
            "the laptop to list mac-mini::fix",
            lambda: laptop.api("POST", "/api/devices/refresh", {})
            and laptop.row(MINI + "::fix"),
            120,
            2,
        )
        r.step(
            "linked, a session on each",
            True,
            versions={LAPTOP: laptop.version, MINI: mini.version},
        )
        for c in cases:
            try:
                runners[c](r, laptop, mini)
            except Exception as e:  # noqa: BLE001 — one case never stops the rest
                r.step("%s: ran to the end" % c, False, error=repr(e)[:600])
    finally:
        if a.json:
            Path(a.json).write_text(json.dumps(r.steps, indent=2, default=str))
        if not a.keep:
            for d in (laptop, mini):
                d.stop()
            subprocess.run(["rm", "-rf", str(shared)], check=False)
    failed = [s for s in r.steps if not s["ok"]]
    print("\n%d of %d checks passed" % (len(r.steps) - len(failed), len(r.steps)))
    return 1 if failed or not r.steps else 0


if __name__ == "__main__":
    t0 = time.time()
    rc = main()
    print("%.0f s" % (time.time() - t0))
    sys.exit(rc)
