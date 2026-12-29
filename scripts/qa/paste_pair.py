#!/usr/bin/env python3
"""A path or a picture pasted for a session on the other computer, for real,
on this one machine (backend core/paste_paths.py; docs/web-ui.md "Shared
files").

    uv run --group dev --group web python scripts/qa/paste_pair.py \\
        --run-dir /tmp/paste-pair [--json out.json] [--b-repo <0.24.2 checkout>]

Two sealed MindFlocks (scripts/qa/move_pair.py's pair: each its own home,
tmux socket, port and stub ``claude``, on 127.0.0.1, linked as two computers
of one person) play **laptop** and **mac-mini**. Every request below is the
one the laptop's page makes (``X-MindFlock-Person: 1``), sent to the laptop.

* ``owner``    the owner's case: the laptop's own shared file, its path
               pasted into the terminal of an agent on the mac-mini
               (``POST …/mac-mini::fix/send``, submit false, dialog-safe):
               the file arrives on the mac-mini byte for byte, the agent
               there gets ITS path, and the laptop keeps one item (its code
               was used, nothing copied again);
* ``file``     a file on the laptop named in a sentence: put in Shared files,
               carried, its path there typed;
* ``picture``  a picture pasted for that session (``/api/paste-image``):
               its path there;
* ``care``     a secret-looking file, a folder and a missing path: typed as
               they were, nothing carried, the answer says why;
* ``back``     the other way: the mac-mini's shared file, its path pasted for
               a session on the laptop: brought to the laptop, its path here
               typed;
* ``offline``  the mac-mini stops: a send with a path is refused, nothing
               typed, nothing left half-done.

``--b-repo`` runs the mac-mini on another checkout (0.24.2: ``git -C
~/MindFlock archive v0.24.2 | tar -x -C <dir>``). Exit 0 when every check
passed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from move_pair import PortDevice, free_port, make, pair  # noqa: E402
from placement_pair import (
    LAPTOP,
    MINI,
    Run,
    screen,
    seed_repo,
    settled,
    wait,
)  # noqa: E402

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01"
    b"\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)
SHOT = "Screenshot 2026-12-29 093918.png"
#: One person's two computers share one person id (settings ``person.id``,
#: agreed when they join; made up here).
PERSON_ID = "0b6a2a52-6f1e-4c61-9d6f-1f5d5c2b7a10"


class Computer(PortDevice):
    """A :class:`move_pair.PortDevice` that is the same person's as the other."""

    def lay_out(self) -> None:
        super().lay_out()
        s = json.loads(self.settings_path.read_text())
        s.setdefault("person", {})["id"] = PERSON_ID
        self.settings_path.write_text(json.dumps(s, indent=2))


CASES = ("owner", "file", "picture", "care", "back", "offline")


def req(
    dev: PortDevice,
    method: str,
    path: str,
    body: Any = None,
    *,
    raw: Optional[bytes] = None,
    ctype: str = "application/json",
    person: bool = True,
    timeout: float = 120.0,
):
    """One request as the laptop's own page makes it → ``(status, body)``."""
    data = (
        raw
        if raw is not None
        else (None if body is None else json.dumps(body).encode())
    )
    headers = {"Content-Type": ctype, "Authorization": "Bearer " + dev.token}
    if person:
        headers["X-MindFlock-Person"] = "1"
    r = urllib.request.Request(
        dev.base_url + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            out, status = resp.read(), resp.status
    except urllib.error.HTTPError as err:
        out, status = err.read(), err.code
    try:
        return status, json.loads(out or b"{}")
    except ValueError:
        return status, {"raw": out.decode("utf-8", "replace")}


def q(title: str) -> str:
    return urllib.parse.quote(title, safe="")


def flat(s: str) -> str:
    """Text with every space and line break gone (a long path wraps on a
    terminal screen)."""
    return "".join(s.split())


def screen_text(dev: PortDevice, title: str) -> str:
    """Every line the agent's screen shows, as plain text."""
    try:
        body = json.loads(screen(dev, title))
    except ValueError:
        return ""
    return "\n".join(v for v in body.values() if isinstance(v, str))


def shows(dev: PortDevice, title: str, text: str) -> bool:
    return flat(text) in flat(screen_text(dev, title))


def comes_up(dev: PortDevice, title: str, text: str, timeout: float = 30.0) -> bool:
    """Whether ``text`` shows on the agent's screen within ``timeout``."""
    try:
        return bool(wait(repr(text[:40]), lambda: shows(dev, title, text), timeout))
    except TimeoutError:
        return False


def clear_input(dev: PortDevice, title: str) -> None:
    """Press Enter on what the paste typed (the stub takes it as a prompt
    and empties its input line), so the next check reads only the next
    paste."""
    dev.api("POST", "/api/instances/%s/send" % q(title), {"text": "", "enter": True})
    time.sleep(1.0)
    wait("%s to settle" % title, lambda: settled(dev, title), 60)
    time.sleep(1.0)


def hub_items(dev: PortDevice) -> List[dict]:
    _st, body = req(dev, "GET", "/api/hub")
    return (body or {}).get("items") or []


def remote_send(laptop: PortDevice, title: str, text: str, **kw):
    return req(
        laptop,
        "POST",
        "/api/instances/%s/send" % q(MINI + "::" + title),
        {"text": text, "submit": False, "dialog_safe": True, **kw},
    )


def case_owner(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    st, item = req(
        laptop,
        "POST",
        "/api/hub/items?name=" + urllib.parse.quote(SHOT),
        raw=PNG,
        ctype="image/png",
    )
    r.step("the laptop holds the screenshot in Shared files", st == 201, item=item)
    before = [i["id"] for i in hub_items(laptop)]
    st, body = remote_send(laptop, "fix", item["path"])
    sent = (body or {}).get("paste_sent") or [{}]
    there = str(sent[0].get("path") or "")
    r.step(
        "pasted for the agent on the mac-mini: sent, with a note",
        st == 200
        and body.get("sent") is True
        and "the agent on" in str(body.get("paste_note")),
        status=st,
        body=body,
    )
    ok_file = bool(there) and Path(there).is_file() and Path(there).read_bytes() == PNG
    r.step(
        "the file is on the mac-mini, byte for byte, in its own home",
        ok_file and str(mini.home) in there,
        there=there,
    )
    r.step(
        "the agent there shows the mac-mini's path, not the laptop's",
        bool(there)
        and comes_up(mini, "fix", there)
        and not shows(mini, "fix", item["path"]),
        screen=screen_text(mini, "fix")[-900:],
    )
    r.step(
        "the laptop copied nothing again: one item, its code used",
        [i["id"] for i in hub_items(laptop)] == before
        and sent[0].get("id") == item["id"],
        items=[i["id"] for i in hub_items(laptop)],
    )
    clear_input(mini, "fix")


def case_file(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    pic = laptop.scratch / "My Pictures" / "cat pic.png"
    pic.parent.mkdir(parents=True, exist_ok=True)
    pic.write_bytes(PNG + b"cat")
    # The top box's send (Enter pressed): the stub shows it as a prompt line.
    wait("fix to settle", lambda: settled(mini, "fix"), 60)
    time.sleep(8)  # the stub reads idle a few seconds before it takes input again
    st, body = remote_send(laptop, "fix", 'look at "%s" please' % pic, submit=True)
    sent = (body or {}).get("paste_sent") or [{}]
    there = str(sent[0].get("path") or "")
    r.step(
        "a file on the laptop, named in a sentence: in Shared files, carried",
        st == 200
        and bool(there)
        and Path(there).read_bytes() == PNG + b"cat"
        and any(i["name"] == "cat pic.png" for i in hub_items(laptop)),
        status=st,
        body=body,
    )
    r.step(
        "the agent there gets the sentence with the path there",
        comes_up(mini, "fix", 'look at "%s" please' % there),
        screen=screen_text(mini, "fix")[-900:],
    )


def case_picture(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    st, body = req(
        laptop,
        "POST",
        "/api/paste-image?session=%s&name=shot.png" % q(MINI + "::fix"),
        raw=PNG + b"pic",
        ctype="image/png",
    )
    path = str((body or {}).get("path") or "")
    r.step(
        "a pasted picture for the session there: its path is the mac-mini's",
        st == 200
        and str(mini.home) in path
        and Path(path).read_bytes() == PNG + b"pic",
        status=st,
        body=body,
    )


def case_care(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    # A short folder: the stub agent takes one line of a couple of hundred
    # characters at most.
    base = laptop.scratch.parent.parent / "c"
    env = base / ".env"
    env.parent.mkdir(parents=True, exist_ok=True)
    env.write_text("TOKEN=abc\n")
    folder = base / "shots"
    folder.mkdir(exist_ok=True)
    missing = base / "gone" / "x.png"
    n = len(hub_items(laptop))
    text = "see %s and %s and %s" % (env, folder, missing)
    wait("fix to settle", lambda: settled(mini, "fix"), 60)
    time.sleep(8)  # the stub reads idle a few seconds before it takes input again
    st, body = remote_send(laptop, "fix", text, submit=True)
    note = str((body or {}).get("paste_note") or "")
    r.step(
        "a secret, a folder, a missing path: typed as they were, said why",
        st == 200
        and "not sent: it looks like a secret" in note
        and "is a folder: not sent" in note
        and len(hub_items(laptop)) == n,
        status=st,
        body=body,
    )
    r.step(
        "the agent there got the words unchanged",
        comes_up(mini, "fix", text),
        screen=screen_text(mini, "fix")[-900:],
    )


def case_back(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    st, item = req(
        mini,
        "POST",
        "/api/hub/items?name=notes.png",
        raw=PNG + b"mini",
        ctype="image/png",
    )
    r.step("the mac-mini holds a shared file", st == 201, item=item)
    # The path as the mac-mini shows it (its own home; both sandboxes share
    # this machine's disk, so its real scratch path would exist here too).
    pasted = "/Users/mini/.mindflock/hub/%s/%s" % (item["id"], item["name"])
    st, body = req(
        laptop,
        "POST",
        "/api/instances/%s/send" % q("here"),
        {"text": pasted, "submit": False, "dialog_safe": True},
    )
    copy = next(
        (
            i
            for i in hub_items(laptop)
            if (i.get("origin") or {}).get("id") == item["id"]
        ),
        None,
    )
    r.step(
        "its path, pasted for a session on the laptop: brought here",
        st == 200
        and copy is not None
        and Path(copy["path"]).read_bytes() == PNG + b"mini",
        status=st,
        body=body,
        copy=copy,
    )
    r.step(
        "the agent here gets the laptop's path",
        copy is not None and comes_up(laptop, "here", copy["path"]),
        screen=screen_text(laptop, "here")[-900:],
    )
    clear_input(laptop, "here")
    text = "/Users/nobody/Desktop/nothing.png"
    st, body = req(
        laptop,
        "POST",
        "/api/instances/%s/send" % q("here"),
        {"text": text, "submit": False, "dialog_safe": True},
    )
    r.step(
        "a path that is nowhere: typed as it is, with the quiet hint",
        st == 200 and str(body.get("paste_note", "")).startswith("That file isn't on"),
        body=body,
    )
    clear_input(laptop, "here")


def case_offline(r: Run, laptop: PortDevice, mini: PortDevice) -> None:
    f = laptop.scratch / "late.png"
    f.write_bytes(PNG + b"late")
    n = len(hub_items(laptop))
    mini.kill()
    try:
        st, body = remote_send(laptop, "fix", "see %s" % f)
        r.step(
            "the mac-mini is off: refused, nothing typed or kept",
            st in (409, 502)
            and "sent" not in (body or {})
            and len(hub_items(laptop)) == n,
            status=st,
            body=body,
        )
    finally:
        mini.restart()


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-dir", required=True, help="scratch folder for the run")
    ap.add_argument("--keep", action="store_true", help="leave both running")
    ap.add_argument("--json", help="write the transcript here")
    ap.add_argument("--only", default="", help="a comma list of: " + ", ".join(CASES))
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
    runners = {
        "owner": case_owner,
        "file": case_file,
        "picture": case_picture,
        "care": case_care,
        "back": case_back,
        "offline": case_offline,
    }
    try:
        laptop.start()
        mini.start()
        print(
            "laptop %s (%s) · mac-mini %s (%s)"
            % (laptop.base_url, laptop.version, mini.base_url, mini.version)
        )
        pair(laptop, mini)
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
            # Proof each runs the checkout it was given: /move-to's waiting
            # list came after 0.24.2 (404 there).
            v1_route={
                d.name: d.api("GET", "/api/placement/waiting")[0]
                for d in (laptop, mini)
            },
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
