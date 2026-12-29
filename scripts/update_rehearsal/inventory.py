"""What a person has, read back through the API (as the page, the phone and
the CLI read it) and from the files. Each reader keeps only the fields that
carry the person's meaning, so 1.0's extra keys are not counted as a change
and a renamed or lost value is."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List

from update_rehearsal import compare


def _rows(c) -> List[dict]:
    st, body = c.api("GET", "/api/instances")
    rows = body if isinstance(body, list) else (body or {}).get("instances") or []
    return [r for r in rows if isinstance(r, dict) and "::" not in str(r.get("title"))]


def sessions(c) -> Dict[str, Any]:
    out = {}
    for r in _rows(c):
        out[r["title"]] = {
            "branch": r.get("branch"),
            "program": r.get("program"),
            "profile_id": r.get("profile_id") or "",
            "status": r.get("status"),
            "worktree": r.get("folder"),
        }
    return out


def queues(c) -> Dict[str, Any]:
    out = {}
    for r in _rows(c):
        st, q = c.api("GET", "/api/instances/%s/queue" % r["title"])
        if st == 200 and q.get("items"):
            out[r["title"]] = {
                "items": [i.get("text") for i in q["items"]],
                "enabled": q.get("enabled"),
            }
    return out


def recently_closed(c) -> List[Any]:
    st, body = c.api("GET", "/api/recently-closed")
    rows = body if isinstance(body, list) else (body or {}).get("entries") or []
    return sorted([[r.get("title"), r.get("branch")] for r in rows])


def flights(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/flights")
    out = {}
    for f in (body or {}).get("flights") or []:
        if f.get("state") in ("done", "cancelled"):
            continue
        out[f.get("session") or f["id"]] = {
            "id": f["id"],
            "state": f.get("state"),
            "cursor": f.get("cursor"),
            "steps": [s.get("kind") for s in f.get("steps") or []],
            "step_states": {
                k: (v or {}).get("state")
                for k, v in (f.get("step_states") or {}).items()
            },
        }
    return out


def plans(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/flights/plans")
    out = {}
    for p in (body or {}).get("plans") or []:
        if p.get("builtin"):
            continue
        t = p.get("trigger") or {}
        out[p.get("name")] = {
            "id": p.get("id"),
            "trigger": {
                "kind": t.get("kind"),
                "schedule": t.get("schedule"),
                "paused": t.get("paused"),
            },
            "steps": [s.get("kind") for s in p.get("steps") or []],
        }
    return out


def templates(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/templates")
    out = {}
    runs = (body or {}).get("runs") or {}
    for t in (body or {}).get("templates") or []:
        run = runs.get(str(t.get("name")).lower()) or {}
        out[t.get("name")] = {
            "prompt": t.get("prompt"),
            "schedule": t.get("schedule"),
            "next_at": run.get("next_at"),
            "runs": len(run.get("history") or []),
        }
    return out


def todos(c) -> List[Any]:
    st, body = c.api("GET", "/api/todo")
    return sorted(
        [[t.get("text"), bool(t.get("done"))] for t in (body or {}).get("todos") or []]
    )


def followups(c) -> List[Any]:
    st, body = c.api("GET", "/api/followups")
    return sorted(
        [[f.get("title"), f.get("status")] for f in (body or {}).get("followups") or []]
    )


def ideas(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/ideas")
    s = (body or {}).get("settings") or {}
    return {
        "ideas": sorted(
            [[i.get("text"), i.get("status")] for i in (body or {}).get("ideas") or []]
        ),
        "auto": s.get("auto"),
    }


def accounts(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/settings/auth-profiles")
    return {
        "profiles": sorted(
            [
                [p.get("id"), p.get("kind"), p.get("label")]
                for p in (body or {}).get("profiles") or []
            ]
        ),
        "default": (body or {}).get("default_profile"),
    }


def ticket_sources(c) -> List[Any]:
    st, body = c.api("GET", "/api/settings/ticketing/sources")
    return sorted(
        [
            [s.get("id"), s.get("provider"), bool(s.get("api_token"))]
            for s in (body or {}).get("sources") or []
        ]
    )


def notify(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/notify/config")
    return {
        r.get("id"): bool(r.get("enabled")) for r in (body or {}).get("rules") or []
    }


def settings_picked(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/settings")
    s = (body or {}).get("settings") or {}
    st, prefs = c.api("GET", "/api/prefs")
    return {
        "voice.approve_dialogs": (s.get("voice") or {}).get("approve_dialogs"),
        "voice.tts": (s.get("voice") or {}).get("tts"),
        "ui.accent": (s.get("ui") or {}).get("accent"),
        "updates.mode": (s.get("updates") or {}).get("mode"),
        "prefs.theme": (prefs or {}).get("theme"),
        "prefs.hidden_bars": (prefs or {}).get("hidden_bars"),
    }


def dbclient(c) -> List[Any]:
    st, body = c.api("GET", "/api/dbclient/connections")
    return sorted(
        [
            [x.get("id"), x.get("engine"), x.get("host"), bool(x.get("password"))]
            for x in (body or {}).get("connections") or []
        ]
    )


def phones(c) -> List[Any]:
    st, body = c.api("GET", "/api/mobile/phones")
    return {
        "pairing": (body or {}).get("pairing"),
        "phones": sorted(
            [p.get("name") or p.get("id") for p in (body or {}).get("phones") or []]
        ),
    }


def devices(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/devices")
    rows = body if isinstance(body, list) else (body or {}).get("devices") or []
    return {
        str(d.get("name") or d.get("device")): {"connected": bool(d.get("connected"))}
        for d in rows
        if isinstance(d, dict) and d.get("connected")
    }


def placement(c) -> Dict[str, Any]:
    st, body = c.api("GET", "/api/placement/settings")
    b = body or {}
    return {k: b.get(k) for k in ("auto", "auto_move", "label", "seat")}


READERS: Dict[str, Callable] = {
    "sessions": sessions,
    "queued prompts": queues,
    "Recently closed": recently_closed,
    "routes in flight": flights,
    "saved routes": plans,
    "templates and schedules": templates,
    "to-dos": todos,
    "follow-ups": followups,
    "ideas": ideas,
    "accounts": accounts,
    "ticket sources": ticket_sources,
    "notification rules": notify,
    "settings (voice, theme, accent)": settings_picked,
    "database connections": dbclient,
    "phones": phones,
    "paired computers": devices,
    "placement settings": placement,
}


def read(c, only: List[str] = ()) -> Dict[str, Any]:
    out = {}
    for name, fn in READERS.items():
        if only and name not in only:
            continue
        try:
            out[name] = fn(c)
        except Exception as err:  # noqa: BLE001 — a reader that breaks is a finding
            out[name] = {"_error": repr(err)}
    return out


# --------------------------------------------------------------------------- #
# Files
# --------------------------------------------------------------------------- #
def secret_values(c) -> Dict[str, str]:
    """A hash of each secret as it sits in its file (the API masks them):
    the ticket token, the API key account, the database password, the
    access token and the pasted device tokens."""
    out: Dict[str, str] = {}

    def h(v: Any) -> str:
        return (
            hashlib.sha256(json.dumps(v, sort_keys=True).encode()).hexdigest()[:16]
            if v
            else ""
        )

    try:
        s = json.loads(c.settings_path.read_text())
        out["ticketing token"] = h(
            [
                x.get("api_token")
                for x in (s.get("ticketing") or {}).get("sources") or []
            ]
        )
        out["api key account"] = h(
            [
                p.get("api_key")
                for p in (s.get("auth_profiles") or {}).get("profiles") or []
            ]
        )
        out["access token"] = h((s.get("general") or {}).get("auth_token"))
    except (OSError, ValueError):
        pass
    for name, rel in (
        ("database password", "dbclient.json"),
        ("device tokens", "remote_devices.json"),
    ):
        try:
            out[name] = h(json.loads((c.mf_home / rel).read_text()))
        except (OSError, ValueError):
            out[name] = ""
    try:
        # A phone's sign-in is the hash of its credential; its last_seen
        # moves every time the phone is used, which is not a change.
        doc = json.loads((c.mf_home / "phones.json").read_text())
        recs = doc.get("phones", doc) if isinstance(doc, dict) else doc
        recs = recs.values() if isinstance(recs, dict) else recs
        out["phone sign-ins"] = h(
            sorted(str(x.get("hash")) for x in recs if isinstance(x, dict))
        )
    except (OSError, ValueError, AttributeError):
        out["phone sign-ins"] = ""
    return out


def private_files(c) -> Dict[str, str]:
    """Every file under the home that only its owner may read (0600)."""
    out = {}
    for rel, meta in compare.files(c.mf_home).items():
        if meta["mode"] == "0o600":
            out[rel] = meta["mode"]
    todo = c.home / ".mindflock-assistant" / "todos.json"
    if todo.exists():
        out["../.mindflock-assistant/todos.json"] = oct(todo.stat().st_mode & 0o777)
    return out


def modes_now(c, names: Dict[str, str]) -> Dict[str, str]:
    out = {}
    for rel in names:
        p = (c.mf_home / rel).resolve()
        try:
            out[rel] = oct(p.stat().st_mode & 0o777)
        except OSError:
            out[rel] = "missing"
    return out


def panes(c) -> Dict[str, str]:
    """Each tmux session's pane process: the same pid after = the agent
    kept running (not restarted)."""
    r = subprocess.run(
        [
            c.real_tmux,
            "-S",
            str(c.tmux_socket),
            "list-panes",
            "-a",
            "-F",
            "#{session_name} #{pane_pid}",
        ],
        capture_output=True,
        text=True,
        env={"PATH": "/usr/bin:/bin", "HOME": str(c.home)},
    )
    out = {}
    for line in r.stdout.splitlines():
        name, _, pid = line.partition(" ")
        out[name] = pid
    return out


def repos(c, paths: List[Path]) -> Dict[str, Any]:
    env = dict(c.env)
    out = {}
    for p in paths:
        if Path(p).exists():
            out[str(p)] = compare.git_state(Path(p), env)
    return out
