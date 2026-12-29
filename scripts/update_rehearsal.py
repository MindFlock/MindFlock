#!/usr/bin/env python3
"""Update rehearsal: a real MindFlock 0.24.0 install updated to 1.0 (this
checkout), on Linux/WSL, in sealed scratch homes.

    uv run --group dev --group web python scripts/update_rehearsal.py \\
        [--part home|back|mixed|all] [--json transcript.json] [--keep]

Each part builds its own "computers" in a fresh ``/tmp/mfup-XXXX`` folder
(scripts/update_rehearsal/computer.py): its own HOME, MindFlock home,
settings file, tmux socket, spare port and stub agent. The engine is INSTALLED
into that HOME the way a person installs it: v0.24.0's own ``install.sh``,
from a local stand-in for the GitHub repository whose two commits are the
v0.24.0 tag and this checkout's files (``v1.0.0``)
(scripts/update_rehearsal/release.py). The update is ``mindflock update``
run by the installed 0.24.0 engine itself: it resolves the commit, runs
``uv tool install --force``, writes ``install.json``, asks the running server
to restart and waits for the new build. Only the newest-release lookup
(GitHub's API) is answered locally.

* **home** — a person's 0.24 home, made through 0.24's own API: sessions
  (running, paused, closed, one with uncommitted and untracked files, queued
  prompts, one at a usage limit, one pinned to the second account), a route
  waiting for the person and one in a timed wait, saved routes, templates on
  every kind of schedule, to-dos, follow-ups, ideas, two accounts, a ticket
  source with a token, notification, voice and theme choices, a database
  connection, a paired second computer (still on 0.24) and a signed-in phone.
  Then ``mindflock update`` to 1.0, and every item compared; the agent log
  counts every agent start and every byte typed into an agent; git refs,
  tmux panes, secrets files' modes; a schedule that falls due during the
  update fires once (docs/flights.md "Scheduled saved routes": after downtime
  only the most recent missed run fires). Controls prove the checks can fail.
* **back** — 0.24 → 1.0, a few changes on 1.0, ``mindflock update --ref
  v0.24.0`` back (docs/moving-to-1.0.md "Going back to 0.24"), 0.24 boots and
  reads its data, then forward to 1.0 again; what 0.24 drops is listed.
* **mixed** — one computer on 0.24 and one on 1.0: a pairing made on 0.24
  and kept through the update, and a pairing made new; sessions listed, read
  and sent to across, settings sync, placement and moving a session.

Each step prints PASS/FAIL with its evidence; ``--json`` writes them all.
Exit 0 when every step passed. Nothing touches ~/.mindflock, ~/.claude,
ports 9000/8765, the default tmux server or a release channel.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from mfpreview.sandbox import pick_port  # noqa: E402

from update_rehearsal import compare, inventory, release, repo  # noqa: E402
from update_rehearsal.client import call, raw  # noqa: E402
from update_rehearsal.computer import Computer  # noqa: E402
from update_rehearsal.run import Run, wait  # noqa: E402

OLD, NEW = release.OLD_TAG, release.NEW_TAG
LAPTOP, MINI, STUDIO = "laptop", "mac-mini", "studio"
IPS = {LAPTOP: "127.0.0.1", MINI: "127.0.0.2", STUDIO: "127.0.0.3"}


# --------------------------------------------------------------------------- #
# The world of one part
# --------------------------------------------------------------------------- #
class World:
    def __init__(self, run_dir: Path, keep: bool) -> None:
        self.run_dir, self.keep = run_dir, keep
        self.rel = release.build(run_dir)
        self.bare = repo.seed_bare(run_dir)
        self.computers: List[Computer] = []
        self.port = pick_port()

    def computer(self, name: str, gate: bool = True) -> Computer:
        c = Computer(name, self.rel, self.run_dir, ip=IPS[name], keep=self.keep)
        c.peers = {n: ip for n, ip in IPS.items() if n != name}
        c.prepare(self.port, gate=gate)
        c.checkout = repo.clone_into(c, self.bare)
        self.computers.append(c)
        return c

    def down(self) -> None:
        for c in self.computers:
            try:
                c.stop_server()
                c.stop()
            except Exception as err:  # noqa: BLE001
                print("teardown %s: %r" % (c.name, err))


def installed(r: Run, c: Computer, tag: str) -> bool:
    t = time.time()
    p = c.install_script(tag)
    rec = c.install_record()
    return r.step(
        "%s: %s installed with its own install.sh (uv tool)" % (c.name, tag),
        p.returncode == 0 and rec.get("method") == "uv-tool" and rec.get("ref") == tag,
        seconds=round(time.time() - t, 1),
        install_json=rec,
        tail=(p.stdout + p.stderr)[-600:] if p.returncode else "",
    )


def booted(r: Run, c: Computer, tag: str, **env: str) -> Dict[str, Any]:
    c.serve(extra_env=env)
    hello = c.hello()
    r.step(
        "%s: `mindflock serve` answers as %s" % (c.name, tag),
        hello.get("commit") == c.rel[tag],
        version=hello.get("version"),
        commit=hello.get("commit"),
        want=c.rel[tag],
    )
    return hello


def updated(r: Run, c: Computer, tag: str, *args: str) -> bool:
    """``mindflock update <args>`` by the engine installed in ``c``."""
    t = time.time()
    p = c.update(*args)
    hello = c.hello()
    rec = c.install_record()
    out = (p.stdout + p.stderr).strip()
    return r.step(
        "%s: `mindflock update %s` → %s, server restarted onto it"
        % (c.name, " ".join(args), tag),
        p.returncode == 0
        and hello.get("commit") == c.rel[tag]
        and rec.get("ref") == tag
        and rec.get("sha") == c.rel[tag],
        seconds=round(time.time() - t, 1),
        exit=p.returncode,
        said=out.splitlines()[-3:],
        hello_commit=hello.get("commit"),
        install_json=rec,
    )


def settled(c: Computer, title: str) -> Optional[dict]:
    st, rows = c.api("GET", "/api/instances")
    for row in rows if isinstance(rows, list) else []:
        if (
            row.get("title") == title
            and row.get("path")
            and row.get("status")
            not in (
                "loading",
                "starting",
            )
        ):
            return row
    return None


def make_session(c: Computer, title: str, prompt: str, **extra: Any) -> dict:
    body = {
        "title": title,
        "repo_path": str(c.checkout),
        "prompt": prompt,
        "program": "claude",
    }
    body.update(extra)
    st, made = c.api("POST", "/api/instances", body)
    if st not in (200, 201, 202):
        raise RuntimeError("create %s: %s %s" % (title, st, made))
    return wait("%s settled" % title, lambda: settled(c, title), 120)


def worktree_of(c: Computer, title: str) -> Optional[Path]:
    row = settled(c, title) or {}
    p = row.get("folder") or ""
    return Path(p) if p and Path(p).exists() and p != str(c.checkout) else None


#: A rule the person added to the agent's per-worktree settings by hand.
OWN_ALLOW = "Bash(make rehearsal)"


def agent_local_settings(wt: Path) -> Path:
    return wt / ".claude" / ("settings" + ".local.json")


def own_rule_kept(c: Computer) -> tuple:
    wt = worktree_of(c, "alpha")
    if not wt:
        return False, "alpha has no worktree"
    try:
        doc = json.loads(agent_local_settings(wt).read_text())
    except (OSError, ValueError) as err:
        return False, repr(err)
    allow = (doc.get("permissions") or {}).get("allow") or []
    return OWN_ALLOW in allow, allow


def once_at(seconds_ahead: int) -> tuple:
    """A one-off schedule's minute at least ``seconds_ahead`` from now:
    ``("YYYY-MM-DDTHH:MM", epoch)``."""
    t = time.time() + seconds_ahead
    m = _dt.datetime.fromtimestamp(t).replace(second=0, microsecond=0) + _dt.timedelta(
        minutes=1
    )
    return m.strftime("%Y-%m-%dT%H:%M"), m.timestamp()


# --------------------------------------------------------------------------- #
# Phone
# --------------------------------------------------------------------------- #
def phone_sign_in(c: Computer) -> str:
    """The phone's way in: Settings → Your phone turns pairing on and shows a
    one-time link; the phone opens it and keeps the cookie it is given.
    Returns ``"name=value"`` ("" when it failed)."""
    # Only a person's browser may (no bearer token; its own sign-in cookie
    # and a same-origin fetch): what Settings → Your phone sends.
    browser = {
        "Cookie": "mf_auth_%s=%s"
        % (hashlib.sha256(c.token.encode()).hexdigest()[:12], c.token),
        "Sec-Fetch-Site": "same-origin",
    }
    call(c.base_url, "PUT", "/api/mobile/pairing", {"enabled": True}, headers=browser)
    st, t = call(c.base_url, "POST", "/api/mobile/ticket", {}, headers=browser)
    url = str((t or {}).get("url") or "")
    if st != 200 or "ticket=" not in url:
        return ""
    path = "/m?" + urllib.parse.urlsplit(url).query
    status, headers, _ = raw(
        c.base_url,
        path,
        headers={
            "Sec-Fetch-Site": "same-origin",
            "User-Agent": "Mozilla/5.0 (iPhone) Rehearsal",
        },
    )
    cookie = ""
    for k, v in headers:
        if (
            k.lower() == "set-cookie"
            and v.startswith("mf_auth_")
            and "=" in v.split(";", 1)[0]
        ):
            name, _, val = v.split(";", 1)[0].partition("=")
            if val.strip('"'):
                cookie = name + "=" + val
    return cookie


def phone_gets_in(c: Computer, cookie: str) -> tuple:
    st, body = call(
        c.base_url,
        "GET",
        "/api/instances",
        headers={"Cookie": cookie} if cookie else {},
    )
    titles = [r.get("title") for r in body] if isinstance(body, list) else []
    return st, titles


# --------------------------------------------------------------------------- #
# Pairing
# --------------------------------------------------------------------------- #
def pair(a: Computer, b: Computer) -> bool:
    """``a`` pastes ``b``'s access token (Settings → Your devices → Pair by
    pasted token)."""
    a.api("POST", "/api/devices/refresh", {})
    st, body = a.api("POST", "/api/devices/%s/connect" % b.name, {"token": b.token})
    return st == 200


def remote_titles(c: Computer, other: str) -> List[str]:
    st, rows = c.api("GET", "/api/instances")
    pre = other + "::"
    return sorted(
        r["title"][len(pre) :]
        for r in (rows if isinstance(rows, list) else [])
        if str(r.get("title", "")).startswith(pre)
    )


# --------------------------------------------------------------------------- #
# Part: home
# --------------------------------------------------------------------------- #
def seed_home(r: Run, a: Computer, b: Computer) -> Dict[str, Any]:
    """A person's 0.24 home, through 0.24's own API. Returns what the later
    checks need (titles, the due schedule)."""
    co = str(a.checkout)
    ok = lambda st: st in (200, 201, 202)  # noqa: E731
    did: Dict[str, Any] = {}

    def s(name: str, st: int, body: Any = None) -> None:
        r.step("seed: " + name, ok(st), answer=str(body)[:300] if not ok(st) else "")

    # Accounts first, so a session can be pinned to the second one.
    s(
        "two accounts (one by API key), Work the default",
        *a.api(
            "PUT",
            "/api/settings/auth-profiles",
            {
                "profiles": [
                    {
                        "id": "work",
                        "label": "Work",
                        "kind": "account",
                        "provider": "claude",
                    },
                    {
                        "id": "spare",
                        "label": "Spare",
                        "kind": "api_key",
                        "provider": "claude",
                        "api_key": "sk-ant-rehearsal-0000",
                    },
                ],
                "default_profile": "work",
            },
        ),
    )
    st, body = a.api("PUT", "/api/ideas/settings", {"auto": False})
    s("ideas do not start by themselves", st, body)
    s(
        "two ideas waiting",
        *a.api(
            "POST",
            "/api/ideas",
            {"texts": ["Cache the avatars", "Speed up the tests"], "repo": co},
        ),
    )

    # Sessions. The stub's roles: delta keeps working (its queued prompt
    # waits), limit shows Claude's usage-limit banner.
    a.set_roles(
        {
            "delta": {"screen": "working"},
            "limit": {
                "screen": "idle",
                "lines": ["5-hour limit reached ∙ resets in 4h"],
            },
        }
    )
    for title, prompt, extra in (
        ("alpha", "Write the docs", {}),
        ("beta", "Fix the login bug", {}),
        ("gamma", "Add the export", {}),
        ("delta", "Refactor the parser", {}),
        ("epsilon", "Update the changelog", {}),
        ("zeta", "Try the theme toggle", {}),
        ("limit", "Speed up the build", {}),
        ("pinned", "Answer the support ticket", {"profile_id": "spare"}),
    ):
        try:
            make_session(a, title, prompt, **extra)
            s("session %s" % title, 202)
        except Exception as err:  # noqa: BLE001
            s("session %s" % title, 0, repr(err))
    wt = worktree_of(a, "alpha")
    if wt:
        (wt / "README.md").write_text("# demo\n\nUnsaved work in progress.\n")
        (wt / "notes.txt").write_text("an untracked file\n")
    s("alpha has an uncommitted edit and an untracked file", 200 if wt else 0, wt)
    # The person's own line in the agent's per-worktree settings, which
    # MindFlock also writes (its hooks): the update rewrites that file.
    own = agent_local_settings(wt) if wt else None
    if own is not None:
        doc = json.loads(own.read_text()) if own.exists() else {}
        doc.setdefault("permissions", {}).setdefault("allow", []).append(OWN_ALLOW)
        own.write_text(json.dumps(doc, indent=2))
    s(
        "alpha: the person's own allow rule in the agent's local settings",
        200 if own else 0,
        own,
    )
    st, body = a.api("POST", "/api/instances/epsilon/pause")
    s("epsilon paused (asleep)", st, body)
    s(
        "epsilon: a queued prompt",
        *a.api(
            "POST", "/api/instances/epsilon/queue", {"text": "Then tag the release"}
        ),
    )
    s(
        "delta (working): a queued prompt",
        *a.api("POST", "/api/instances/delta/queue", {"text": "Then run the linter"}),
    )
    s(
        "limit: a queued prompt held by the usage limit",
        *a.api(
            "POST", "/api/instances/limit/queue", {"text": "Then rerun the benchmark"}
        ),
    )
    st, body = a.api("POST", "/api/instances/zeta/close")
    s("zeta closed (Recently closed)", st, body)

    # Routes.
    s(
        "beta: a route waiting for the person",
        *a.api(
            "POST",
            "/api/flights/start",
            {
                "title": "beta",
                "steps": [
                    {"kind": "you", "config": {"text": "Check the fix"}},
                    {"kind": "ship", "config": {"lane": "push"}},
                ],
            },
        ),
    )
    s(
        "gamma: a route in a one-hour wait before Push",
        *a.api(
            "POST",
            "/api/flights/start",
            {
                "title": "gamma",
                "steps": [
                    {"kind": "wait", "config": {"seconds": 3600}},
                    {"kind": "ship", "config": {"lane": "push"}},
                ],
            },
        ),
    )
    s(
        "a saved route on a weekly schedule",
        *a.api(
            "POST",
            "/api/flights/plans",
            {
                "name": "Docs pass",
                "trigger": {
                    "kind": "schedule",
                    "schedule": {"cron": "30 6 * * 2"},
                    "paused": False,
                },
                "session": {"repo_path": co, "program": "claude"},
                "steps": [
                    {
                        "kind": "agent",
                        "title": "Work",
                        "config": {"prompt": "Tidy the docs"},
                    },
                    {
                        "kind": "you",
                        "title": "Your turn",
                        "config": {"text": "Look it over"},
                    },
                    {"kind": "ship", "config": {"lane": "push"}},
                ],
            },
        ),
    )
    s(
        "a saved route started by hand",
        *a.api(
            "POST",
            "/api/flights/plans",
            {
                "name": "Quick fix",
                "trigger": {"kind": "manual"},
                "steps": [
                    {"kind": "agent", "config": {"prompt": "Fix it"}},
                    {"kind": "ship", "config": {"lane": "commit"}},
                ],
            },
        ),
    )

    # Templates on every kind of schedule.
    far = (_dt.datetime.now() + _dt.timedelta(days=200)).strftime("%Y-%m-%dT09:30")
    for name, sched in (
        ("Nightly sweep", {"at": "21:00", "days": "daily"}),
        ("Weekly deps", {"cron": "0 7 * * 1"}),
        ("Launch day", {"once": far}),
        ("Paused report", {"at": "08:00", "days": "weekdays", "paused": True}),
        (
            "Skip once",
            {
                "at": "06:00",
                "days": "daily",
                "skip_until": int(time.time() + 3 * 86400),
            },
        ),
    ):
        s(
            "template %r on %s" % (name, sched),
            *a.api(
                "POST",
                "/api/templates",
                {
                    "name": name,
                    "program": "claude",
                    "repo_path": co,
                    "prompt": name + ": do it",
                    "schedule": sched,
                },
            ),
        )
    s(
        "template without a schedule",
        *a.api(
            "POST",
            "/api/templates",
            {
                "name": "Review",
                "program": "claude",
                "repo_path": co,
                "prompt": "Review the diff",
            },
        ),
    )

    # Lists.
    s(
        "a to-do",
        *a.api(
            "POST",
            "/api/todo/items",
            {"text": "Renew the TLS cert", "priority": "high"},
        ),
    )
    s(
        "a follow-up",
        *a.api(
            "POST",
            "/api/followups",
            {
                "title": "Check the deploy",
                "question": "Did the deploy land?",
                "mode": "you",
                "when": "tomorrow 9am",
            },
        ),
    )

    # Settings.
    s(
        "a Linear ticket source with a token",
        *a.api(
            "PUT",
            "/api/settings/ticketing/sources",
            {
                "sources": [
                    {
                        "id": "lin1",
                        "provider": "linear",
                        "api_token": "lin_api_rehearsal_0000",
                    }
                ]
            },
        ),
    )
    s(
        "notification: 'session idle' muted",
        *a.api("POST", "/api/notify/rules/session_idle", {"enabled": False}),
    )
    s(
        "voice: no spoken approvals, phone speaks",
        *a.api(
            "POST",
            "/api/settings",
            {
                "voice": {"approve_dialogs": False, "tts": "phone"},
                "ui": {"accent": "flamingo"},
            },
        ),
    )
    s(
        "theme: light, two bars hidden",
        *a.api(
            "POST",
            "/api/prefs",
            {"theme": "light", "hidden_bars": ["memory", "assistant"]},
        ),
    )
    s(
        "Database explorer: a Postgres connection with a password",
        *a.api(
            "POST",
            "/api/dbclient/connections",
            {
                "id": "pg1",
                "name": "Prod replica",
                "engine": "postgres",
                "host": "db.example.invalid",
                "user": "u",
                "password": "rehearsal-pass",
                "database": "app",
            },
        ),
    )
    s(
        "placement: name and seat",
        *a.api(
            "PUT", "/api/placement/settings", {"label": "studio-laptop", "seat": "yes"}
        ),
    )

    # The second computer, paired both ways by pasted token.
    make_session(b, "mini-job", "Run the nightly import")
    s(
        "paired with mac-mini (laptop pasted its token)",
        200 if wait("laptop → mac-mini", lambda: pair(a, b), 90, 2) else 0,
    )
    s(
        "mac-mini paired back",
        200 if wait("mac-mini → laptop", lambda: pair(b, a), 90, 2) else 0,
    )

    # The phone.
    cookie = phone_sign_in(a)
    s("a phone signed in (one-time link → cookie)", 200 if cookie else 0, cookie)
    did["cookie"] = cookie
    return did


def part_home(w: World, r: Run) -> None:
    a = w.computer(LAPTOP, gate=True)
    b = w.computer(MINI, gate=True)
    if not (installed(r, a, OLD) and installed(r, b, OLD)):
        return
    # A phone reaches the laptop through `tailscale serve` (its stub says
    # it fronts the laptop's port: Computer.serve_for_phone).
    a.serve_for_phone()
    booted(r, a, OLD)
    booted(r, b, OLD)
    did = seed_home(r, a, b)

    # The schedule that falls due during the update, made last.
    due_text, due_at = once_at(40)
    st, _ = a.api(
        "POST",
        "/api/templates",
        {
            "name": "Due mid-update",
            "program": "claude",
            "repo_path": str(a.checkout),
            "prompt": "Due mid-update: do it",
            "schedule": {"once": due_text},
        },
    )
    r.step(
        "seed: a one-off schedule due at %s, during the update" % due_text, st == 200
    )

    # Settle, then the inventory.
    time.sleep(6)
    before = inventory.read(a)
    secrets_before = inventory.secret_values(a)
    private = inventory.private_files(a)
    panes_before = inventory.panes(a)
    wts = [a.checkout] + [
        p
        for p in (
            worktree_of(a, t)
            for t in ("alpha", "beta", "gamma", "delta", "epsilon", "limit", "pinned")
        )
        if p
    ]
    git_before = inventory.repos(a, wts + [w.bare])
    files_before = compare.files(a.mf_home)
    raw_before = json.loads(a.settings_path.read_text())
    cj_before = json.loads((a.home / ".claude.json").read_text())
    st, phone_titles = phone_gets_in(a, did["cookie"])
    r.step(
        "before: the phone's cookie gets in",
        st == 200 and "alpha" in phone_titles,
        status=st,
    )
    ok, allow = own_rule_kept(a)
    r.step("before: alpha's agent settings hold the person's own rule", ok, allow=allow)
    r.step(
        "before: laptop lists mac-mini's session",
        "mini-job" in remote_titles(a, MINI),
        seen=remote_titles(a, MINI),
    )
    r.step(
        "before: mac-mini lists laptop's sessions",
        "alpha" in remote_titles(b, LAPTOP),
        seen=remote_titles(b, LAPTOP),
    )
    st, q = a.api("GET", "/api/instances/limit/queue")
    r.step(
        "before: the usage limit holds limit's queued prompt",
        bool((q or {}).get("limited_until")),
        queue=q,
        _show=True,
    )
    r.note(
        "inventory: %d sessions, %d templates, %d saved routes, %d private files"
        % (
            len(before["sessions"]),
            len(before["templates and schedules"]),
            len(before["saved routes"]),
            len(private),
        )
    )

    # The update, timed so the one-off falls due while it runs.
    lead = due_at - time.time() - 4
    if lead > 0:
        time.sleep(lead)
    t_update = time.time()
    if not updated(r, a, NEW, "--yes"):
        r.note(a.log_tail(3000))
        return

    # Let 1.0 run: two schedule ticks (30 s each) and its boot loops.
    time.sleep(70)
    after = inventory.read(a)
    for name in inventory.READERS:
        if name == "templates and schedules":
            continue
        lost = compare.subset(before.get(name), after.get(name))
        r.step(
            "after: %s kept" % name,
            not lost,
            lost=lost,
            before=before.get(name) if lost else "",
            after=after.get(name) if lost else "",
        )
    # Templates: the same, except the one that was due (it ran) and the run
    # counts of the others (none may have run).
    tb, ta = dict(before["templates and schedules"]), dict(
        after["templates and schedules"]
    )
    due_b, due_a = tb.pop("Due mid-update", {}), ta.pop("Due mid-update", {})
    lost = compare.subset(tb, ta)
    r.step("after: templates and schedules kept, none ran", not lost, lost=lost)
    r.step(
        "after: the schedule due during the update ran exactly once (docs/flights.md: after downtime only the most recent missed run fires)",
        due_a.get("runs") == 1 and due_a.get("schedule") == due_b.get("schedule"),
        before=due_b,
        after=due_a,
    )

    # Nothing started or typed by itself.
    agents = a.agents(t_update)
    known = {"mindflock_" + t for t in before["sessions"]}
    stray_starts = [x for x in agents["start"] if x.get("session") in known]
    new_starts = [x for x in agents["start"] if x.get("session") not in known]
    r.step(
        "after: no existing session's agent was started again",
        not stray_starts,
        starts=stray_starts,
    )
    r.step(
        "after: the only new agent is the due schedule's session",
        len(new_starts) == 1,
        new_starts=[(x.get("session"), x.get("argv")) for x in new_starts],
    )
    typed = [x for x in agents["input"] if x.get("session") in known]
    r.step(
        "after: nothing was typed into any agent (queued prompts not sent)",
        not typed,
        typed=typed,
    )
    ok, allow = own_rule_kept(a)
    r.step(
        "after: the person's own rule in alpha's agent settings is kept",
        ok,
        allow=allow,
    )
    st, q = a.api("GET", "/api/instances/limit/queue")
    r.step(
        "after: limit's queued prompt is still held by the usage limit",
        bool((q or {}).get("limited_until"))
        and bool((q or {}).get("items") or (q or {}).get("queue")),
        queue=q,
        _show=True,
    )
    panes_after = inventory.panes(a)
    changed = {
        k: (v, panes_after.get(k))
        for k, v in panes_before.items()
        if panes_after.get(k) != v
    }
    r.step(
        "after: every agent kept running through the update (same tmux pane process)",
        not changed,
        changed=changed,
        panes=len(panes_before),
    )
    git_after = inventory.repos(a, wts + [w.bare])
    moved = compare.git_moved(git_before, git_after, allow_new="/due-mid-update")
    r.step(
        "after: no commit, push, branch move or file change in any repo, worktree or the remote (the due run's new branch aside)",
        not moved,
        moved=moved,
        repos=len(git_before),
    )
    secrets_after = inventory.secret_values(a)
    changed_secrets = {
        k: [v, secrets_after.get(k)]
        for k, v in secrets_before.items()
        if v and secrets_after.get(k) != v
    }
    r.step(
        "after: every secret reads the same in its file",
        not changed_secrets,
        changed=changed_secrets,
        kept=sorted(k for k, v in secrets_before.items() if v),
    )
    raw_after = json.loads(a.settings_path.read_text())
    lost_raw = compare.subset(raw_before, raw_after)
    r.step(
        "after: settings.json keeps every value 0.24 wrote", not lost_raw, lost=lost_raw
    )
    modes = inventory.modes_now(a, private)
    looser = {k: v for k, v in modes.items() if v not in ("0o600", "missing")}
    gone = [k for k, v in modes.items() if v == "missing"]
    r.step(
        "after: every private (0600) file is still 0600",
        not looser,
        looser=looser,
        missing_now=gone,
    )
    cj_after = json.loads((a.home / ".claude.json").read_text())
    r.step(
        "after: the agent's sign-in is untouched (~/.claude.json oauthAccount)",
        cj_after.get("oauthAccount") == cj_before.get("oauthAccount"),
        before=cj_before.get("oauthAccount"),
        after=cj_after.get("oauthAccount"),
        other_keys_before=sorted(cj_before),
        other_keys_after=sorted(cj_after),
        _show=True,
    )
    st, phone_titles = phone_gets_in(a, did["cookie"])
    r.step(
        "after: the phone's cookie still gets in",
        st == 200 and "alpha" in phone_titles,
        status=st,
    )
    r.step(
        "after: laptop (1.0) still lists mac-mini's session",
        "mini-job" in remote_titles(a, MINI),
        seen=remote_titles(a, MINI),
    )
    r.step(
        "after: mac-mini (0.24) still lists laptop's sessions",
        "alpha" in remote_titles(b, LAPTOP),
        seen=remote_titles(b, LAPTOP),
    )
    files_after = compare.files(a.mf_home)
    r.step(
        "after: files 0.24 wrote are all still there",
        not [k for k in files_before if k not in files_after],
        gone=[k for k in files_before if k not in files_after],
        changed=sorted(
            k
            for k in files_before
            if k in files_after and files_before[k]["sha"] != files_after[k]["sha"]
        ),
        new=sorted(k for k in files_after if k not in files_before),
        _show=True,
    )

    # Controls: each check above must be able to fail.
    controls_home(r, a, before, after, private, did["cookie"])


def controls_home(r: Run, a: Computer, before, after, private, cookie) -> None:
    """Prove the checks can fail: break one thing on purpose, run the same
    check, and expect it to notice."""
    gone = json.loads(json.dumps(after))
    gone["to-dos"] = gone["to-dos"][1:]
    gone["sessions"].pop("alpha", None)
    gone["templates and schedules"].get("Weekly deps", {})["schedule"] = {
        "cron": "0 8 * * 1"
    }
    lost = (
        compare.subset(before["to-dos"], gone["to-dos"])
        + compare.subset(before["sessions"], gone["sessions"])
        + compare.subset(
            before["templates and schedules"], gone["templates and schedules"]
        )
    )
    r.step(
        "control: the comparison notices a lost to-do, a lost session and a changed schedule",
        len(lost) >= 3,
        noticed=lost,
    )

    t0 = time.time()
    st, _ = a.api("POST", "/api/instances/alpha/queue", {"text": "control: say hi"})
    typed = (
        wait(
            "the control prompt to reach alpha",
            lambda: [
                x
                for x in a.agents(t0)["input"]
                if x.get("session") == "mindflock_alpha"
            ],
            60,
            1,
        )
        if st == 200
        else []
    )
    r.step(
        "control: a prompt sent on purpose shows in the agent log",
        bool(typed),
        typed=typed[:2],
    )

    target = a.settings_path
    target.chmod(0o644)
    try:
        modes = inventory.modes_now(a, {"settings.json": "0o600"})
        r.step(
            "control: a secrets file loosened to 0644 is noticed",
            modes["settings.json"] == "0o644",
            modes=modes,
        )
    finally:
        target.chmod(0o600)

    st, _ = phone_gets_in(a, "mf_auth_000000000000=not-a-real-credential")
    st0, _ = phone_gets_in(a, "")
    r.step(
        "control: a phone without a real sign-in is refused (the gate is on)",
        st in (401, 403) and st0 in (401, 403),
        bogus=st,
        none=st0,
    )


# --------------------------------------------------------------------------- #
# Part: back (0.24 → 1.0 → 0.24 → 1.0)
# --------------------------------------------------------------------------- #
BACK_ITEMS = [
    "sessions",
    "queued prompts",
    "Recently closed",
    "saved routes",
    "templates and schedules",
    "to-dos",
    "follow-ups",
    "ideas",
    "accounts",
    "notification rules",
    "settings (voice, theme, accent)",
]


def flat(d: Any, pre: str = "") -> Dict[str, Any]:
    """``{"ui.density": "compact", …}``: settings.json's leaves by path."""
    out: Dict[str, Any] = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(
                flat(v, "%s%s." % (pre, k))
                if isinstance(v, dict) and v
                else {pre + k: v}
            )
    return out


def kept(r: Run, c: Computer, label: str, want: Dict[str, Any]) -> Dict[str, Any]:
    got = inventory.read(c, BACK_ITEMS)
    for name in BACK_ITEMS:
        lost = compare.subset(want.get(name), got.get(name))
        r.step("%s: %s kept" % (label, name), not lost, lost=lost)
    return got


def part_back(w: World, r: Run) -> None:
    c = w.computer(LAPTOP, gate=False)
    if not installed(r, c, OLD):
        return
    booted(r, c, OLD)
    co = str(c.checkout)
    ok = lambda st: st in (200, 201, 202)  # noqa: E731

    def s(name: str, st: int, body: Any = None) -> None:
        r.step(
            "seed on 0.24: " + name,
            ok(st),
            answer=str(body)[:300] if not ok(st) else "",
        )

    s("ideas off", *c.api("PUT", "/api/ideas/settings", {"auto": False}))
    s(
        "an account",
        *c.api(
            "PUT",
            "/api/settings/auth-profiles",
            {
                "profiles": [
                    {
                        "id": "work",
                        "label": "Work",
                        "kind": "account",
                        "provider": "claude",
                    }
                ],
                "default_profile": "work",
            },
        ),
    )
    make_session(c, "keeper", "Keep the lights on")
    c.api("POST", "/api/instances/keeper/pause")
    s(
        "a paused session with a queued prompt",
        *c.api("POST", "/api/instances/keeper/queue", {"text": "Then check the logs"}),
    )
    make_session(c, "runner", "Run the tests")
    s(
        "a template on a daily schedule",
        *c.api(
            "POST",
            "/api/templates",
            {
                "name": "Morning tidy",
                "program": "claude",
                "repo_path": co,
                "prompt": "Tidy",
                "schedule": {"at": "07:15", "days": "daily"},
            },
        ),
    )
    s(
        "a saved route",
        *c.api(
            "POST",
            "/api/flights/plans",
            {
                "name": "Ship it",
                "trigger": {"kind": "manual"},
                "steps": [
                    {"kind": "agent", "config": {"prompt": "Finish"}},
                    {"kind": "ship", "config": {"lane": "push"}},
                ],
            },
        ),
    )
    s("a to-do", *c.api("POST", "/api/todo/items", {"text": "Rotate the keys"}))
    s(
        "a follow-up",
        *c.api(
            "POST",
            "/api/followups",
            {"title": "Check the backup", "question": "Did it run?", "mode": "you"},
        ),
    )
    s(
        "settings: accent, voice",
        *c.api(
            "POST",
            "/api/settings",
            {"ui": {"accent": "heron"}, "voice": {"tts": "phone"}},
        ),
    )
    s("theme light", *c.api("POST", "/api/prefs", {"theme": "light"}))
    s(
        "a notification muted",
        *c.api("POST", "/api/notify/rules/session_idle", {"enabled": False}),
    )
    time.sleep(3)
    v024 = inventory.read(c, BACK_ITEMS)
    v024_raw = json.loads(c.settings_path.read_text())
    panes0 = inventory.panes(c)
    t0 = time.time()

    # Forward.
    if not updated(r, c, NEW, "--yes"):
        return
    time.sleep(8)
    kept(r, c, "on 1.0", v024)

    # Changes on 1.0.
    s1 = lambda name, st, body=None: r.step(
        "change on 1.0: " + name, ok(st), answer=str(body)[:300] if not ok(st) else ""
    )  # noqa: E731
    s1(
        "a new saved route",
        *c.api(
            "POST",
            "/api/flights/plans",
            {
                "name": "Made on 1.0",
                "trigger": {"kind": "manual"},
                "steps": [
                    {"kind": "agent", "config": {"prompt": "New"}},
                    {"kind": "ship", "config": {"lane": "commit"}},
                ],
            },
        ),
    )
    s1(
        "a new schedule",
        *c.api(
            "POST",
            "/api/templates",
            {
                "name": "Made on 1.0",
                "program": "claude",
                "repo_path": co,
                "prompt": "New",
                "schedule": {"cron": "0 9 * * 3"},
            },
        ),
    )
    s1(
        "a 1.0-only setting (ui.density = compact)",
        *c.api("POST", "/api/settings", {"ui": {"density": "compact"}}),
    )
    on10 = inventory.read(c, BACK_ITEMS)
    st, sd = c.api("GET", "/api/settings")
    r.step(
        "1.0 reads its own setting back",
        ((sd or {}).get("settings") or {}).get("ui", {}).get("density") == "compact",
    )
    file10 = flat(json.loads(c.settings_path.read_text()))

    # Back: docs/moving-to-1.0.md "Going back to 0.24": updates off, then
    # `mindflock update --ref v0.24.0`.
    p = c.cli("update", "--auto", "off")
    st, sd = c.api("GET", "/api/settings")
    r.step(
        "on 1.0: `mindflock update --auto off` (the doc's first step)",
        p.returncode == 0
        and ((sd or {}).get("settings") or {}).get("updates", {}).get("mode") == "off",
        said=(p.stdout + p.stderr).strip()[-300:],
    )
    if not updated(r, c, OLD, "--ref", OLD, "--yes"):
        r.note(c.log_tail(3000))
        return
    time.sleep(8)
    back = kept(r, c, "back on 0.24", v024)
    made = {k: on10[k] for k in ("saved routes", "templates and schedules")}
    lost = compare.subset(
        {
            "saved routes": {"Made on 1.0": on10["saved routes"].get("Made on 1.0")},
            "templates and schedules": {
                "Made on 1.0": on10["templates and schedules"].get("Made on 1.0")
            },
        },
        {k: back.get(k) for k in made},
    )
    r.step(
        "back on 0.24: the route and schedule made on 1.0 read the same",
        not lost,
        lost=lost,
    )
    file_back = flat(json.loads(c.settings_path.read_text()))
    # 0.24 may save its settings by itself soon after it starts (its setup
    # steps re-check, general.setup.*): that save drops the 1.0-only key
    # too. So: the key is still there, or 0.24 has already saved on its own.
    saved_by_itself = sorted(
        k for k in file_back if k not in file10 or file_back[k] != file10[k]
    )
    r.step(
        "back on 0.24: the 1.0-only setting stays in settings.json until 0.24 first saves (by itself or by you)",
        file_back.get("ui.density") == "compact"
        or (file_back.get("ui.density") is None and bool(saved_by_itself)),
        density=file_back.get("ui.density"),
        saved_by_024_itself=saved_by_itself,
        _show=True,
    )
    s2 = lambda name, st, body=None: r.step(
        "change on 0.24: " + name, ok(st), answer=str(body)[:300] if not ok(st) else ""
    )  # noqa: E731
    s2(
        "a setting saved (accent)",
        *c.api("POST", "/api/settings", {"ui": {"accent": "flamingo"}}),
    )
    file_saved = flat(json.loads(c.settings_path.read_text()))
    v024["settings (voice, theme, accent)"]["ui.accent"] = "flamingo"
    dropped = sorted(k for k in file10 if k not in file_saved)
    changed = sorted(
        k
        for k in file10
        if k in file_saved and file10[k] != file_saved[k] and k != "ui.accent"
    )
    r.step(
        "0.24's first save drops only keys 0.24 does not know (docs/moving-to-1.0.md: settings only 1.0 has are dropped the first time 0.24 saves a setting)",
        "ui.density" in dropped and not [k for k in dropped if k in flat(v024_raw)]
        # A value may change only where 0.24 keeps its own bookkeeping.
        and not [k for k in changed if not k.startswith("general.setup.")],
        dropped=dropped,
        changed_values=changed,
        _show=True,
    )

    # Forward again: 0.24's own `mindflock update`.
    if not updated(r, c, NEW, "--yes"):
        return
    time.sleep(8)
    again = kept(r, c, "on 1.0 again", v024)
    lost = compare.subset(
        {
            "saved routes": {"Made on 1.0": on10["saved routes"].get("Made on 1.0")},
            "templates and schedules": {
                "Made on 1.0": on10["templates and schedules"].get("Made on 1.0")
            },
        },
        {k: again.get(k) for k in made},
    )
    r.step(
        "on 1.0 again: the route and schedule made on 1.0 are there",
        not lost,
        lost=lost,
    )
    st, sd = c.api("GET", "/api/settings")
    r.step(
        "on 1.0 again: the 1.0-only setting is gone, as documented (0.24 dropped it)",
        ((sd or {}).get("settings") or {}).get("ui", {}).get("density") in ("", None),
        density=((sd or {}).get("settings") or {}).get("ui", {}).get("density"),
    )
    exp10 = {k: v for k, v in file10.items() if k.startswith("ui.experimental.items.")}
    exp_again = {
        k: v
        for k, v in flat(json.loads(c.settings_path.read_text())).items()
        if k.startswith("ui.experimental.items.")
    }
    r.step(
        "on 1.0 again: the Experimental switches 1.0 had set from this computer's use are set again",
        exp_again == exp10,
        first_time=exp10,
        again=exp_again,
        _show=True,
    )
    agents = c.agents(t0)
    r.step(
        "three updates: no agent started, nothing typed into one",
        not agents["start"] and not agents["input"],
        starts=agents["start"],
        typed=agents["input"],
    )
    panes = inventory.panes(c)
    r.step(
        "three updates: every agent kept running (same tmux pane process)",
        panes == panes0,
        before=panes0,
        after=panes,
    )


# --------------------------------------------------------------------------- #
# Part: mixed (one computer on 0.24, one on 1.0)
# --------------------------------------------------------------------------- #
def q(title: str) -> str:
    return urllib.parse.quote(title, safe="")


def across(r: Run, label: str, here: Computer, there: Computer, theirs: str) -> None:
    """From ``here``: list, read and send to ``there``'s session ``theirs``."""
    seen = (
        wait(
            "%s lists %s" % (here.name, there.name),
            lambda: theirs in remote_titles(here, there.name)
            and remote_titles(here, there.name),
            60,
            2,
        )
        if True
        else []
    )
    r.step(
        "%s: %s lists %s's sessions" % (label, here.name, there.name),
        theirs in (seen or []),
        seen=seen,
    )
    st, body = here.api(
        "GET", "/api/instances/%s/output?view=screen" % q(there.name + "::" + theirs)
    )
    text = json.dumps(body or {})
    r.step(
        "%s: %s opens %s's session (its screen)" % (label, here.name, there.name),
        st == 200 and "scripted screen" in text,
        status=st,
        screen=text[:200],
    )
    t0 = time.time()
    st, body = here.api(
        "POST",
        "/api/instances/%s/send" % q(there.name + "::" + theirs),
        {"text": "hello from %s" % here.name, "submit": True},
    )
    typed = []
    if st in (200, 201, 202):
        try:
            typed = wait(
                "the message on %s's agent" % there.name,
                lambda: [
                    x
                    for x in there.agents(t0)["input"]
                    if x.get("session") == "mindflock_" + theirs
                    and "hello from" in x.get("head", "")
                ],
                30,
                1,
            )
        except TimeoutError:
            typed = []
    r.step(
        "%s: %s sends to %s's session and its agent gets it"
        % (label, here.name, there.name),
        bool(typed),
        status=st,
        answer=str(body)[:300],
        typed=typed[:1],
    )


def synced(r: Run, label: str, src: Computer, dst: Computer, accent: str) -> None:
    st, _ = src.api("POST", "/api/settings", {"ui": {"accent": accent}})

    def there() -> bool:
        _st, sd = dst.api("GET", "/api/settings")
        return ((sd or {}).get("settings") or {}).get("ui", {}).get("accent") == accent

    try:
        got = wait("%s's accent on %s" % (accent, dst.name), there, 75, 3)
    except TimeoutError:
        got = False
    _st, sd = dst.api("GET", "/api/settings")
    r.step(
        "%s: a setting changed on %s reaches %s (settings sync)"
        % (label, src.name, dst.name),
        bool(got),
        saved=st,
        there=((sd or {}).get("settings") or {}).get("ui", {}).get("accent"),
    )


def part_mixed(w: World, r: Run) -> None:
    # Memory and room reported (placement's target rules read them), as
    # scripts/placement_carried.py does: the preview turns the guard off.
    os.environ["MFPREVIEW_MEMORY_GUARD"] = "1"
    lap = w.computer(LAPTOP, gate=True)
    mini = w.computer(MINI, gate=True)
    studio = w.computer(STUDIO, gate=True)
    for c in (lap, mini, studio):
        if not installed(r, c, OLD):
            return
    for c in (lap, mini, studio):
        booted(r, c, OLD)
        c.api("PUT", "/api/placement/settings", {"label": c.name})
    make_session(lap, "l-job", "Write the release notes")
    make_session(mini, "m-job", "Run the nightly import")
    make_session(studio, "s-job", "Render the previews")

    # The pairing made on 0.24: laptop and mac-mini, both ways, and the
    # mac-mini added to the laptop's devices (settings sync).
    r.step(
        "0.24: laptop pastes mac-mini's token",
        wait("pair", lambda: pair(lap, mini), 90, 2),
    )
    r.step(
        "0.24: mac-mini pastes laptop's token",
        wait("pair", lambda: pair(mini, lap), 90, 2),
    )
    st, body = lap.api("POST", "/api/fleet/add-paired", {"device": MINI})
    r.step(
        "0.24: mac-mini added to the laptop's devices",
        st == 200,
        answer=str(body)[:300],
    )
    across(r, "0.24 ↔ 0.24", lap, mini, "m-job")
    synced(r, "0.24 ↔ 0.24", lap, mini, "heron")

    if not updated(r, lap, NEW, "--yes"):
        return
    time.sleep(5)

    # Pairing made on 0.24, laptop now on 1.0: both directions.
    across(r, "kept pairing", lap, mini, "m-job")
    across(r, "kept pairing", mini, lap, "l-job")
    synced(r, "kept pairing", lap, mini, "flamingo")
    synced(r, "kept pairing", mini, lap, "heron")

    # A pairing made new, with 1.0 on one side.
    r.step(
        "new pairing: laptop (1.0) pastes studio's (0.24) token",
        wait("pair", lambda: pair(lap, studio), 90, 2),
    )
    r.step(
        "new pairing: studio (0.24) pastes laptop's (1.0) token",
        wait("pair", lambda: pair(studio, lap), 90, 2),
    )
    across(r, "new pairing", lap, studio, "s-job")
    across(r, "new pairing", studio, lap, "l-job")

    # Placement (docs/placement.md): the laptop has no room (one live agent
    # at most), the person said the mac-mini (0.24) can take sessions.
    lap.api(
        "PUT",
        "/api/placement/settings",
        {"seat": "no", "targets": {MINI: {"takes": True}}},
    )
    mini.api("PUT", "/api/placement/settings", {"seat": "no"})
    st, body = lap.api("POST", "/api/settings", {"general": {"max_live_agents": 1}})
    wait(
        "the laptop to go by its cap",
        lambda: (lap.api("GET", "/api/launch-gate")[1] or {}).get("cap") == 1,
        60,
        1,
    )

    def seen_mini() -> bool:
        lap.api("POST", "/api/devices/refresh", {})
        _st, devs = lap.api("POST", "/api/placement/refresh", {})
        return any(
            p.get("device") == MINI and p.get("ok") and p.get("report")
            for p in (devs or {}).get("peers", [])
        )

    wait("the laptop to have mac-mini's report", seen_mini, 90, 2)
    st, plan = lap.api(
        "POST",
        "/api/flights/plans",
        {
            "name": "Hook fix",
            "steps": [
                {"kind": "agent", "title": "Fix it", "config": {"prompt": "Hook fix"}},
                {"kind": "verify", "title": "Look at it", "config": {"who": "you"}},
            ],
            "session": {"repo_path": str(lap.checkout), "program": "claude"},
            "trigger": {"kind": "hook", "quiet_minutes": 0},
        },
    )
    token = (((plan or {}).get("plan") or {}).get("trigger") or {}).get("token")
    t_fire = time.time()
    st, fired = (
        lap.api("POST", "/api/hooks/flyway/%s" % token, {"title": "Hook fix"})
        if token
        else (0, {})
    )
    time.sleep(10)
    _st, log = lap.api("GET", "/api/placement/log?limit=30")
    rows = (log or {}).get("rows", [])
    # The placement rows written since the hook fired (the held start's row
    # carries no session name: see the report).
    fresh = [x for x in rows if float(x.get("at") or 0) >= t_fire - 1]
    reasons = [str(x.get("reason") or "") for x in fresh]
    _st, dec = lap.api(
        "POST",
        "/api/placement/decide",
        {
            "prompt": "Hook fix",
            "repo_path": str(lap.checkout),
            "program": "claude",
            "spawned": True,
            "automatic_move": True,
        },
    )
    cands = [
        {k: c_.get(k) for k in ("device", "eligible", "excluded", "score")}
        for c_ in (dec or {}).get("candidates") or []
    ]
    there = [t for t in remote_titles(lap, MINI) if "hook-fix" in t]
    _st, fl = mini.api("GET", "/api/flights")
    mini_routes = [
        f
        for f in (fl or {}).get("flights", [])
        if "Hook fix" in json.dumps(f.get("plan_name"))
    ]
    _st, gate = lap.api("GET", "/api/launch-gate")
    here = [
        r_["title"]
        for r_ in (lap.api("GET", "/api/instances")[1] or [])
        if "hook-fix" in str(r_.get("title")) and "::" not in r_["title"]
    ]
    queued = [
        x.get("title")
        for x in (gate or {}).get("queued", [])
        if "hook-fix" in str(x.get("title"))
    ]
    r.step(
        "placement: a route's start never goes to a 0.24 computer; it stays here (docs/placement.md, placement_apply: an older MindFlock lists no `starts`)",
        st == 202 and not there and not mini_routes and bool(here or queued),
        fired=[st, str(fired)[:200]],
        sessions_there=there,
        routes_there=len(mini_routes),
        here=here,
        queued_here=queued,
        _show=True,
    )
    r.step(
        "placement: ... and the placement log says why in a plain sentence naming mac-mini",
        any(MINI in x and "older MindFlock" in x and "route" in x for x in reasons),
        hook_log=reasons[:5],
        rows=[[x.get("kind"), x.get("session"), x.get("reason")] for x in fresh][:8],
        candidates=cands,
        _show=True,
    )
    t_plain = time.time()
    st, made = lap.api(
        "POST",
        "/api/instances",
        {
            "title": "suite",
            "place": "auto",
            "prompt": "Run the full test suite and fix what fails",
            "repo_path": str(lap.checkout),
            "program": "claude",
        },
    )
    time.sleep(8)
    went = "suite" in remote_titles(lap, MINI)
    stayed = settled(lap, "suite") is not None or any(
        x.get("title") == "suite"
        for x in (lap.api("GET", "/api/launch-gate")[1] or {}).get("queued", [])
    )
    said = json.dumps((made or {}).get("placement") or {})
    r.step(
        "placement: a plain Auto start (no route) is in exactly one place, and its answer says where and why",
        st in (200, 202)
        and went != stayed
        and len(said) > 20
        and (not went or bool(mini.agents(t_plain)["start"])),
        status=st,
        went_to_mini=went,
        stayed_here=stayed,
        placement=said[:400],
        mini_agent_starts=[x.get("session") for x in mini.agents(t_plain)["start"]],
        _show=True,
    )
    lap.api("POST", "/api/settings", {"general": {"max_live_agents": 0}})

    # Moving a session: 1.0 → 0.24 and 0.24 → 1.0.
    for src, dst in ((lap, mini), (mini, lap)):
        title = "move-from-" + src.name
        make_session(src, title, "Tidy the imports")
        st, mv = src.api(
            "POST",
            "/api/instances/%s/handoff" % q(title),
            {"device": dst.name, "wait": True},
            timeout=300,
        )
        time.sleep(3)
        at_src = settled(src, title) is not None
        at_dst = settled(dst, title) is not None
        r.step(
            "move %s → %s: the session is in exactly one place, and the answer says what happened"
            % (src.name, dst.name),
            at_src != at_dst and bool(json.dumps(mv).strip("{}")),
            status=st,
            answer=json.dumps(mv)[:400],
            at_source=at_src,
            at_target=at_dst,
            _show=True,
        )


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
PARTS = {"home": part_home, "back": part_back, "mixed": part_mixed}


def run_part(name: str, run_dir: Path, keep: bool) -> Run:
    r = Run(name)
    print("== part %s (%s)" % (name, run_dir), flush=True)
    w = None
    try:
        w = World(run_dir, keep)
        PARTS[name](w, r)
    except Exception as err:  # noqa: BLE001 — a crash is a FAIL with its reason
        import traceback

        r.step(
            "part %s ran to the end" % name,
            False,
            error=repr(err),
            trace=traceback.format_exc()[-2500:],
        )
        if w:
            for c in w.computers:
                r.note("%s log tail:\n%s" % (c.name, c.log_tail(2500)))
    finally:
        if w:
            w.down()
    return r


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--part", choices=sorted(PARTS) + ["all"], default="all")
    ap.add_argument(
        "--run-dir", help="a short folder under /tmp (default: a new /tmp/mfup-XXXX)"
    )
    ap.add_argument("--json", help="write the transcript here")
    ap.add_argument("--keep", action="store_true", help="keep the scratch folders")
    a = ap.parse_args(argv)
    if sys.platform != "linux":
        print("Linux/WSL only")
        return 2
    if not release.has_old_tag():
        print(
            "the %s tag is not in this clone (a shallow clone?): fetch it first" % OLD
        )
        return 2
    for k in ("TMUX", "TMUX_PANE"):
        os.environ.pop(k, None)
    parts = sorted(PARTS) if a.part == "all" else [a.part]
    steps: List[Dict[str, Any]] = []
    failed = 0
    for name in parts:
        run_dir = (
            Path(a.run_dir) / name
            if a.run_dir
            else Path(tempfile.mkdtemp(prefix="mfup-", dir="/tmp"))
        )
        run_dir.mkdir(parents=True, exist_ok=True)
        if len(str(run_dir)) > 40:
            print("the run folder %s is too long for tmux sockets" % run_dir)
            return 2
        r = run_part(name, run_dir, a.keep)
        steps += r.steps
        failed += len(r.failed)
        if not a.keep and not a.run_dir:
            shutil.rmtree(run_dir, ignore_errors=True)
    if a.json:
        Path(a.json).write_text(json.dumps(steps, indent=2, default=str))
    print("%d steps, %d failed" % (len(steps), failed))
    return 0 if steps and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
