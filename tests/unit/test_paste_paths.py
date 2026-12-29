"""A path the person pastes or sends, made to work on the computer the
session runs on (core.paste_paths; docs/web-ui.md "Shared files").

The other computers are FAKED behind the real device proxy: its one network
hop (``RemoteProxyMiddleware._proxy_http``) answers like an honest MindFlock
(:class:`Box`), and carrying a file there (``send_files.transfer``, the
inbox transfer) is recorded instead of sent. Everything above is the real
code: the proxy's door, the person check, the path parsing, Shared files'
own store. The two-real-servers version is tests/integration/
test_paste_pair.py (scripts/qa/paste_pair.py).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import types
import urllib.parse
from pathlib import Path

import pytest

from backend.web import server
from backend.web.core import guests, hub, hub_remote, paste_paths, remote, send_files
from backend.web.core.send_session import Refusal
from tests.unit.test_hub import PNG, _set, client, world  # noqa: F401
from tests.unit.test_hub_devices import FakeDevice

H = {paste_paths.PERSON_HEADER: "1"}
MINI = "macmini"
RIG = "rig"
SHOT = "Screenshot 2026-12-29 093918.png"

#: The same strings frontend/src/__tests__/pastePaths.test.ts reads.
LOOKS_SAMPLES = [
    "/home/me/.mindflock/hub/gw97/Screenshot 2026-12-29 093918.png",
    "look at /home/me/x.png please",
    '"/home/me/My Pictures/x.png"',
    "/home/me/My\\ Pictures/x.png",
    "~/Pictures/x.png",
    "file:///home/me/x.png",
    "C:\\Users\\me\\Pictures\\x.png",
    "\\\\wsl$\\distro\\home\\me\\x.png",
    "\\\\wsl.localhost\\distro\\home\\me\\x.png",
    "two\n/a/b.png",
]
NOT_PATHS = ["/compact", "and/or", "https://x.com/a/b", "1 / 2", "plain words", ""]


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _title(t: str) -> str:
    return urllib.parse.quote(t, safe="")


class Box:
    """The person's other computers: each a :class:`FakeDevice` answering
    the shared-files GETs, plus every forwarded session request recorded
    (``sent``: path → JSON body) and answered ``{"sent": true}``; files
    carried there land in ``inbox`` (name → bytes)."""

    def __init__(self) -> None:
        self.dev = {MINI: FakeDevice(), RIG: FakeDevice()}
        self.sent: list = []
        self.carried: list = []
        self.fail_carry = ""


def _state(key: str, host: str, reachable: bool = True) -> dict:
    return {
        "key": key,
        "host": host,
        "os": "macos",
        "ip": "100.64.0.%d" % (7 if key == MINI else 8),
        "ips": [],
        "dns": key + ".example.ts.net",
        "version": "1.34.0",
        "reachable": reachable,
        "remote_control": True,
        "auth": True,
        "base_url": "http://fake-" + key,
        "instances": [],
        "last_seen": time.time(),
    }


@pytest.fixture
def box(world, monkeypatch, tmp_path):
    b = Box()
    monkeypatch.setitem(remote._DEVICES, MINI, _state(MINI, "mac-mini"))
    monkeypatch.setitem(remote._DEVICES, RIG, _state(RIG, "rig"))
    monkeypatch.setattr(
        remote, "token_for", lambda k: "paired" if k in (MINI, RIG) else ""
    )
    if remote.aiohttp is None:  # pragma: no cover — the web group has it
        monkeypatch.setattr(remote, "aiohttp", object())

    async def hop(self, scope, receive, send, dev, url, timeout=60.0, lend=False):
        body = b""
        while True:
            msg = await receive()
            body += msg.get("body", b"")
            if not msg.get("more_body"):
                break
        u = urllib.parse.urlsplit(url)
        key = dev["key"]
        if u.path.startswith("/api/hub/"):
            for d in b.dev.values():
                d.items  # noqa: B018
            status, ctype, chunks = b.dev[key].answer(url)
            payload = b"".join(chunks)
        else:
            b.sent.append((key, u.path, json.loads(body.decode()) if body else None))
            status, ctype, payload = 200, "application/json", b'{"sent": true}'
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [(b"content-type", ctype.encode())],
            }
        )
        await send({"type": "http.response.body", "body": payload, "more_body": False})

    monkeypatch.setattr(remote.RemoteProxyMiddleware, "_proxy_http", hop)
    real_lend = remote.may_lend_credential

    async def lend(scope):
        if (scope.get("client") or ("",))[0] == "testclient":
            return True
        return await real_lend(scope)

    monkeypatch.setattr(remote, "may_lend_credential", lend)

    async def transfer(dev, manifest, sources, *, read=None):
        if b.fail_carry:
            raise Refusal(409, "device_offline", b.fail_carry)
        f = manifest["files"][0]
        data = Path(sources[0]).read_bytes()
        assert _sha(data) == f["sha256"] == manifest["files"][0]["sha256"]
        assert manifest["total_sha256"] == send_files.total_sha256(manifest["files"])
        b.carried.append((dev["key"], f["path"], data))
        return {
            "id": "20261229-093918-0000000%d" % len(b.carried),
            "path": "/Users/mini/.mindflock/inbox/laptop/2026-%d" % len(b.carried),
            "files": [{"path": f["path"]}],
        }

    monkeypatch.setattr(send_files, "transfer", transfer)
    monkeypatch.setattr(hub, "self_device", lambda: "laptop")
    monkeypatch.setattr(paste_paths, "_here_name", lambda: "laptop")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    paste_paths._SENT.clear()
    hub_remote.forget()
    hub.REMOTE_IDS.clear()
    # The listing helper loops over a dict view above; keep FakeDevice's
    # listing naming the right device.
    for key, d in b.dev.items():
        orig = d.listing

        def listing(orig=orig, key=key):
            out = orig()
            out["device"] = key
            return out

        d.listing = listing
    yield b
    paste_paths._SENT.clear()
    hub_remote.forget()
    hub.REMOTE_IDS.clear()


def _send(title: str, text: str, headers=None, **kw):
    return client.post(
        "/api/instances/%s/send" % _title(title),
        json={"text": text, "submit": False, "dialog_safe": True, **kw},
        headers=H if headers is None else headers,
    )


def _items() -> list:
    return hub.list_items()["items"]


def _there(n: int, name: str) -> str:
    return "/Users/mini/.mindflock/inbox/laptop/2026-%d/%s" % (n, name)


# --------------------------------------------------------------------------- #
# finding paths
# --------------------------------------------------------------------------- #
def test_looks_like_paths_agrees_with_the_page():
    for t in LOOKS_SAMPLES:
        assert paste_paths.looks_like_paths(t), t
    for t in NOT_PATHS + ["x" * 20000 + " /a/b"]:
        assert not paste_paths.looks_like_paths(t), t[:40]
    # The page's regex is this one, written for JavaScript.
    ts = Path(__file__).parents[2] / "frontend" / "src" / "lib" / "pastePaths.ts"
    src = ts.read_text()
    assert (
        "LOOKS_RE = /(?:^|(?<=[\\s\"'(<[=`]))(?:~[/\\\\]|\\/[^\\s/]+\\/|[A-Za-z]:[\\\\/]|\\\\\\\\[^\\s\\\\]|file:\\/\\/)/m;"
        in src
    )


def test_every_path_form(tmp_path, monkeypatch):
    d = tmp_path / "d"
    (d / "My Pics").mkdir(parents=True)
    (d / "My Pics" / "a b.png").write_bytes(PNG)
    (d / "c.png").write_bytes(PNG)
    home = tmp_path / "h"
    (home / "Pictures").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    spaced = str(d / "My Pics" / "a b.png")
    plain = str(d / "c.png")

    def spans(t):
        return [
            (s.style, paste_paths.to_local(s.inner), t[s.start : s.end])
            for s in paste_paths.find(t)
        ]

    # A whole paste that is one path: spaces and all, unquoted.
    assert spans(spaced) == [("whole", spaced, spaced)]
    assert spans('"%s"' % spaced) == [("quoted", spaced, '"%s"' % spaced)]
    assert spans("'%s'" % spaced) == [("quoted", spaced, "'%s'" % spaced)]
    esc = spaced.replace(" ", "\\ ")
    assert spans(esc) == [("escaped", spaced, esc)]
    # Inside a sentence, with its full stop not part of it.
    assert spans("look at %s, please." % plain) == [("plain", plain, plain)]
    # Several on one line; several lines; one line a whole spaced path.
    assert [s[1] for s in spans("%s %s" % (plain, plain))] == [plain, plain]
    assert [s[1] for s in spans("first %s\n%s\n" % (plain, spaced))] == [plain, spaced]
    # Inside a sentence, unquoted, spaces and all: the longest real file.
    assert spans("look at %s please" % spaced) == [("bare", spaced, spaced)]
    # A file:// link, percent-encoded.
    link = "file://" + urllib.parse.quote(spaced)
    assert spans(link) == [("plain", spaced, link)]
    # ~ is this computer's home.
    assert paste_paths.to_local("~/Pictures/x.png") == str(home) + "/Pictures/x.png"
    # Not paths: slash commands, URLs, prose.
    for t in NOT_PATHS:
        assert paste_paths.find(t) == []


def test_windows_paths_when_running_in_wsl(monkeypatch, tmp_path):
    monkeypatch.setattr(paste_paths, "_in_wsl", lambda: True)
    monkeypatch.setattr(paste_paths, "WSL_ROOT", str(tmp_path / "mnt"))
    to = paste_paths.to_local
    assert to("C:\\Users\\me\\Pictures\\x.png") == str(
        tmp_path / "mnt" / "c" / "Users" / "me" / "Pictures" / "x.png"
    )
    assert to("D:/data/y.png") == str(tmp_path / "mnt" / "d" / "data" / "y.png")
    assert to("\\\\wsl$\\distro\\home\\me\\x.png") == "/home/me/x.png"
    assert to("\\\\wsl.localhost\\distro-2\\home\\me\\x.png") == "/home/me/x.png"
    assert to("file:///C:/Users/me/x.png") == str(
        tmp_path / "mnt" / "c" / "Users" / "me" / "x.png"
    )
    assert to("\\\\server\\share\\x.png") == ""  # a network share: nothing here
    # Not in WSL (a Mac): a Windows path names nothing here.
    monkeypatch.setattr(paste_paths, "_in_wsl", lambda: False)
    assert to("C:\\Users\\me\\x.png") == ""


# --------------------------------------------------------------------------- #
# a session on another computer
# --------------------------------------------------------------------------- #
def test_the_owners_case_a_shared_file_path_for_a_session_on_the_mac(box):
    """The laptop's own shared file, pasted for an agent on the mac-mini:
    no second copy (its code is used), carried there, its path THERE typed."""
    r = client.post("/api/hub/items?name=" + urllib.parse.quote(SHOT), content=PNG)
    assert r.status_code == 201, r.text
    item = r.json()
    path = item["path"]
    assert "/hub/%s/" % item["id"] in path and path.endswith(SHOT)
    r = _send(MINI + "::fix-login", path)
    assert r.status_code == 200, r.text
    assert box.sent == [
        (
            MINI,
            "/api/instances/fix-login/send",
            {"text": _there(1, SHOT), "submit": False, "dialog_safe": True},
        )
    ]
    assert box.carried == [(MINI, SHOT, PNG)]
    assert [i["id"] for i in _items()] == [item["id"]]  # not copied again
    body = r.json()
    assert body["sent"] is True
    assert (
        body["paste_note"]
        == "%s is in Shared files; the agent on mac-mini gets it" % SHOT
    )
    assert body["paste_sent"] == [
        {"name": SHOT, "id": item["id"], "path": _there(1, SHOT)}
    ]
    # The same picture again: not carried twice.
    r = _send(MINI + "::fix-login", "and again: " + path.replace(" ", "\\ "))
    assert r.status_code == 200, r.text
    assert len(box.carried) == 1
    assert box.sent[-1][2]["text"] == "and again: " + _there(1, SHOT).replace(
        " ", "\\ "
    )


def test_a_file_here_goes_in_shared_files_and_is_carried(box, tmp_path):
    pic = tmp_path / "My Pictures" / "cat pic.png"
    pic.parent.mkdir()
    pic.write_bytes(PNG + b"cat")
    log = tmp_path / "build.log"
    log.write_text("boom\n")
    text = 'see "%s" and %s.' % (pic, log)
    r = _send(MINI + "::fix", text)
    assert r.status_code == 200, r.text
    sent = box.sent[-1][2]["text"]
    assert sent == 'see "%s" and %s.' % (
        _there(1, "cat pic.png"),
        _there(2, "build.log"),
    )
    names = sorted(i["name"] for i in _items())
    assert names == ["build.log", "cat pic.png"]
    assert all(i["by"] == "you" for i in _items())
    assert r.json()["paste_note"].startswith(
        "2 files are in Shared files; the agent on mac-mini gets them"
    )
    # The file kept its bytes on the way.
    assert [c[2] for c in box.carried] == [PNG + b"cat", b"boom\n"]


def test_each_written_form_is_kept(box, tmp_path):
    d = tmp_path / "a dir"
    d.mkdir()
    f = d / "x y.png"
    f.write_bytes(PNG)
    there = _there(1, "x y.png")
    cases = [
        (str(f), there),  # the whole paste: unquoted
        ("'%s'" % f, "'%s'" % there),
        (str(f).replace(" ", "\\ "), there.replace(" ", "\\ ")),
        ("file://" + urllib.parse.quote(str(f)), '"%s"' % there),
    ]
    for typed, want in cases:
        r = _send(MINI + "::fix", typed)
        assert r.status_code == 200, (typed, r.text)
        assert box.sent[-1][2]["text"] == want, typed
    assert len(box.carried) == 1 and len(_items()) == 1


def test_a_windows_path_in_wsl_is_carried(box, tmp_path, monkeypatch):
    monkeypatch.setattr(paste_paths, "_in_wsl", lambda: True)
    monkeypatch.setattr(paste_paths, "WSL_ROOT", str(tmp_path / "mnt"))
    pics = tmp_path / "mnt" / "c" / "Users" / "me" / "Pictures"
    pics.mkdir(parents=True)
    (pics / "x.png").write_bytes(PNG)
    r = _send(MINI + "::fix", "C:\\Users\\me\\Pictures\\x.png")
    assert r.status_code == 200, r.text
    assert box.sent[-1][2]["text"] == _there(1, "x.png")


def test_secrets_folders_odd_files_big_files_and_missing_ones_stay_as_typed(
    box, tmp_path
):
    (tmp_path / ".env").write_text("TOKEN=abc\n")
    ssh = tmp_path / ".ssh"
    ssh.mkdir()
    (ssh / "notes.txt").write_text("x\n")
    (tmp_path / "server.key").write_text("k\n")
    os.symlink(tmp_path / ".env", tmp_path / "pic.png")  # a link out to a secret
    folder = tmp_path / "shots"
    folder.mkdir()
    fifo = tmp_path / "pipe.png"
    os.mkfifo(fifo)
    _set(item_mb=1)
    big = tmp_path / "big.bin"
    big.write_bytes(b"\0" * (2 * 1024 * 1024))
    missing = tmp_path / "gone" / "nothing.png"
    for p, word in (
        (tmp_path / ".env", "not sent: it looks like a secret"),
        (ssh / "notes.txt", "not sent: it looks like a secret"),
        (tmp_path / "server.key", "not sent: it looks like a secret"),
        (tmp_path / "pic.png", "not sent: it looks like a secret"),
        (folder, "is a folder: not sent"),
        (fifo, "is not a regular file: not sent"),
        (big, "big.bin is 2.0 MB: not sent (Shared files takes at most 1.0 MB a file)"),
    ):
        text = "look at %s" % p
        r = _send(MINI + "::fix", text)
        assert r.status_code == 200, r.text
        assert box.sent[-1][2]["text"] == text, p
        assert word in r.json()["paste_note"], (p, r.json())
    # A path not here may be the mac-mini's own: as typed, nothing said.
    r = _send(MINI + "::fix", "look at %s" % missing)
    assert box.sent[-1][2]["text"] == "look at %s" % missing
    assert "paste_note" not in r.json()
    assert box.carried == [] and _items() == []


def test_a_failed_copy_sends_nothing_and_says_why(box, tmp_path):
    f = tmp_path / "x.png"
    f.write_bytes(PNG)
    box.fail_carry = "mac-mini is not answering right now"
    r = _send(MINI + "::fix", "see %s" % f)
    assert r.status_code == 409, r.text
    assert r.json() == {
        "error": "Nothing was sent: mac-mini is not answering right now",
        "paste_failed": True,
    }
    assert box.sent == []


def test_an_offline_computer_is_refused_before_anything_is_copied(
    box, tmp_path, monkeypatch
):
    monkeypatch.setitem(
        remote._DEVICES, MINI, _state(MINI, "mac-mini", reachable=False)
    )
    f = tmp_path / "x.png"
    f.write_bytes(PNG)
    r = _send(MINI + "::fix", "see %s" % f)
    assert r.status_code == 502 and "not connected" in r.json()["error"]
    assert box.sent == [] and box.carried == [] and _items() == []


def test_a_third_computers_shared_file_is_fetched_then_carried(box):
    """Copied on the rig, pasted on the laptop for a session on the mac-mini."""
    box.dev[RIG].offer("k7m2", PNG, name="shot.png", kind="image")
    path = "/home/rig/.mindflock/hub/k7m2/shot.png"
    r = _send(MINI + "::fix", "see " + path)
    assert r.status_code == 200, r.text
    assert box.sent[-1][2]["text"] == "see " + _there(1, "shot.png")
    copy = _items()[0]
    assert copy["origin"]["device"] == RIG and copy["origin"]["id"] == "k7m2"
    # The mac-mini's OWN shared file: its path there already — as typed.
    box.dev[MINI].offer("p9q8", b"mini", name="own.txt")
    own = "/Users/mini/.mindflock/hub/p9q8/own.txt"
    r = _send(MINI + "::fix", own)
    assert box.sent[-1][2]["text"] == own and len(box.carried) == 1


def test_every_door_to_another_computer(box, tmp_path):
    f = tmp_path / "x.png"
    f.write_bytes(PNG)
    t = _title(MINI + "::fix")
    # Queue (one and several), editing a queued one, an answer, New window.
    r = client.post("/api/instances/%s/queue" % t, json={"text": "q %s" % f}, headers=H)
    assert r.status_code == 200 and box.sent[-1][1:] == (
        "/api/instances/fix/queue",
        {"text": "q " + _there(1, "x.png")},
    )
    r = client.post(
        "/api/instances/%s/queue" % t, json={"texts": ["a", str(f)]}, headers=H
    )
    assert box.sent[-1][2] == {"texts": ["a", _there(1, "x.png")]}
    r = client.post(
        "/api/instances/%s/queue/edit" % t, json={"id": "i1", "text": str(f)}, headers=H
    )
    assert box.sent[-1][1:] == (
        "/api/instances/fix/queue/edit",
        {"id": "i1", "text": _there(1, "x.png")},
    )
    r = client.post(
        "/api/instances/%s/answer" % t, json={"text": str(f), "by": "user"}, headers=H
    )
    assert box.sent[-1][1:] == (
        "/api/instances/fix/answer",
        {"text": _there(1, "x.png"), "by": "user"},
    )
    r = client.post(
        "/api/devices/%s/fwd/api/instances" % MINI,
        json={"title": "new-one", "prompt": "look at %s" % f, "program": "claude"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert box.sent[-1][1:] == (
        "/api/instances",
        {
            "title": "new-one",
            "prompt": "look at " + _there(1, "x.png"),
            "program": "claude",
        },
    )
    assert "paste_note" in r.json()
    # A top-box send that presses Enter (submit) is the same door.
    r = client.post("/api/instances/%s/send" % t, json={"text": str(f)}, headers=H)
    assert box.sent[-1][2] == {"text": _there(1, "x.png")}
    # Live typing (Enter alone, dictation) is never looked at.
    r = client.post(
        "/api/instances/%s/send" % t, json={"text": "", "enter": True}, headers=H
    )
    assert box.sent[-1][2] == {"text": "", "enter": True}
    assert len(box.carried) == 1


def test_only_the_persons_own_page_can_make_it_read_a_file(box, tmp_path, monkeypatch):
    f = tmp_path / "x.png"
    f.write_bytes(PNG)
    text = "see %s" % f
    # The MCP, the CLI, an agent's raw request: no person header.
    r = _send(MINI + "::fix", text, headers={})
    assert box.sent[-1][2]["text"] == text and "paste_note" not in r.json()
    # A page of another site.
    r = _send(MINI + "::fix", text, headers={**H, "Sec-Fetch-Site": "cross-site"})
    assert box.sent[-1][2]["text"] == text

    # A caller this computer does not lend its credential for.
    async def no(scope):
        return False

    monkeypatch.setattr(remote, "may_lend_credential", no)
    r = _send(MINI + "::fix", text)
    assert box.sent[-1][2]["text"] == text
    assert box.carried == [] and _items() == []


def test_the_person_check():
    def req(headers, guest=None):
        return types.SimpleNamespace(headers=headers, scope={}, _guest=guest)

    assert paste_paths.from_person(req({"X-MindFlock-Person": "1"}))
    assert not paste_paths.from_person(req({}))
    assert not paste_paths.from_person(req({"X-MindFlock-Person": "0"}))
    assert not paste_paths.from_person(
        req({"X-MindFlock-Person": "1", "sec-fetch-site": "same-site"})
    )
    assert not paste_paths.from_person(
        req({"X-MindFlock-Person": "1", remote.REMOTE_HEADER: "laptop"})
    )


def test_a_guest_never_reaches_it(box, monkeypatch, tmp_path):
    monkeypatch.setattr(guests, "scope_guest", lambda request: {"id": "g1"})
    assert not paste_paths.from_person(types.SimpleNamespace(headers=H, scope={}))
    f = tmp_path / "x.png"
    f.write_bytes(PNG)
    r = client.post(
        "/api/paste-image?session=" + _title(MINI + "::fix"),
        content=PNG,
        headers={**H, "Content-Type": "image/png"},
    )
    assert r.status_code == 403
    assert box.carried == [] and _items() == []


def test_agent_tools_never_send_the_person_header():
    root = Path(__file__).parents[2] / "backend"
    for p in list((root / "mcp").rglob("*.py")) + [root / "client.py"]:
        assert paste_paths.PERSON_HEADER not in p.read_text(), p
        assert "X-MindFlock-Person" not in p.read_text(), p


# --------------------------------------------------------------------------- #
# a picture pasted or dropped for a session on another computer
# --------------------------------------------------------------------------- #
def test_a_pasted_picture_for_a_session_there_arrives_there(box):
    q = "?session=%s&name=%s" % (_title(MINI + "::fix"), urllib.parse.quote(SHOT))
    r = client.post(
        "/api/paste-image" + q, content=PNG, headers={**H, "Content-Type": "image/png"}
    )
    assert r.status_code == 200, r.text
    name = server._safe_upload_name(SHOT)  # the upload's name, made safe as ever
    assert r.json()["path"] == _there(1, name)
    assert (
        r.json()["paste_note"]
        == "%s is in Shared files; the agent on mac-mini gets it" % name
    )
    assert box.carried == [(MINI, name, PNG)]
    assert [i["name"] for i in _items()] == [name]
    # A clipboard picture with no name (Windows' clipboard: a bitmap).
    r = client.post(
        "/api/paste-image?session=" + _title(MINI + "::fix"),
        content=PNG + b"2",
        headers={**H, "Content-Type": "image/bmp"},
    )
    assert r.status_code == 200 and r.json()["path"].endswith(".bmp")
    # Not from the person's page: refused, nothing kept.
    r = client.post(
        "/api/paste-image?session=" + _title(MINI + "::fix"),
        content=PNG + b"3",
        headers={"Content-Type": "image/png"},
    )
    assert r.status_code == 403 and len(_items()) == 2
    # A secret-looking name: never carried.
    r = client.post(
        "/api/paste-image?session=%s&name=.env" % _title(MINI + "::fix"),
        content=b"TOKEN=1\n",
        headers={**H, "Content-Type": "text/plain"},
    )
    assert r.status_code == 403 and "looks like a secret" in r.json()["error"]
    assert len(box.carried) == 2


def test_a_dropped_file_over_twenty_mb_meets_shared_files_own_limit(box):
    _set(item_mb=1)
    r = client.post(
        "/api/paste-image?session=%s&name=big.bin" % _title(MINI + "::fix"),
        content=b"\0" * (2 * 1024 * 1024),
        headers={**H, "Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 413 and "2.0 MB" in r.json()["error"]
    assert box.carried == []


# --------------------------------------------------------------------------- #
# a session on THIS computer
# --------------------------------------------------------------------------- #
def test_a_path_here_for_a_session_here_stays_exactly_as_typed(box, world, tmp_path):
    f = tmp_path / "x y.png"
    f.write_bytes(PNG)
    text = "look at %s and %s" % (f, f)
    r = _send("alpha", text)
    assert r.status_code == 200, r.text
    assert world.typed[-1] == ("alpha", text)
    assert "paste_note" not in r.json() and _items() == [] and box.carried == []


def test_another_computers_shared_file_for_a_session_here_is_brought_here(box, world):
    """Copied on the mac-mini, pasted in a window of the laptop's MindFlock."""
    box.dev[MINI].offer("gw97", PNG, name=SHOT, kind="image")
    path = "/Users/mini/.mindflock/hub/gw97/" + SHOT
    r = _send("alpha", path)
    assert r.status_code == 200, r.text
    copy = _items()[0]
    assert copy["origin"]["device"] == MINI and copy["name"] == SHOT
    assert world.typed[-1] == ("alpha", copy["path"])
    assert os.path.exists(copy["path"])
    assert "came from mac-mini" in r.json()["paste_note"]
    # Queued: brought now, while the person's request is here.
    box.dev[MINI].offer("h3j4", b"log\n", name="run.log")
    r = client.post(
        "/api/instances/alpha/queue",
        json={"text": "read /Users/mini/.mindflock/hub/h3j4/run.log"},
        headers=H,
    )
    assert r.status_code == 200, r.text
    q = r.json()["items"]
    assert q[-1]["text"] == "read " + str(world.home / "hub" / "h3j4" / "run.log")


def test_a_path_that_is_nowhere_gets_a_quiet_hint(box, world):
    text = "/Users/mini/Desktop/notes.png"
    r = _send("alpha", text)
    assert world.typed[-1] == ("alpha", text)
    assert r.json()["paste_note"] == "That file isn't on laptop"
    # A shared-file path whose code names another item there: not guessed.
    box.dev[MINI].offer("gw97", PNG, name="other.png", kind="image")
    r = _send("alpha", "/Users/mini/.mindflock/hub/gw97/" + SHOT)
    assert world.typed[-1][1].endswith(SHOT) and "/Users/mini/" in world.typed[-1][1]
    assert r.json()["paste_note"] == "That file isn't on laptop"
    assert _items() == []


def test_without_the_person_a_session_here_gets_the_text_as_typed(box, world):
    box.dev[MINI].offer("gw97", PNG, name=SHOT, kind="image")
    path = "/Users/mini/.mindflock/hub/gw97/" + SHOT
    r = _send("alpha", path, headers={})
    assert world.typed[-1] == ("alpha", path)
    assert "paste_note" not in r.json() and _items() == []
    # A request another MindFlock relayed.
    r = _send("alpha", path, headers={**H, remote.REMOTE_HEADER: "rig"})
    assert world.typed[-1] == ("alpha", path) and _items() == []


def test_a_secret_on_another_computer_is_not_brought(box, world):
    box.dev[MINI].offer("s3c4", b"TOKEN=1\n", name="prod.env", secret=True)
    path = "/Users/mini/.mindflock/hub/s3c4/prod.env"
    r = _send("alpha", path)
    assert world.typed[-1] == ("alpha", path)
    assert "not sent: it looks like a secret" in r.json()["paste_note"]
    assert _items() == []


def test_ordinary_text_costs_nothing(box, world, monkeypatch):
    calls = []
    monkeypatch.setattr(paste_paths, "find", lambda t: calls.append(t) or [])
    for text in ("/compact", "hello world", "fix and/or test https://x.io/a/b"):
        _send("alpha", text)
        assert world.typed[-1] == ("alpha", text)
    assert calls == []


# --------------------------------------------------------------------------- #
# a path only mentioned carries nothing
# --------------------------------------------------------------------------- #
def _shop(tmp_path) -> Path:
    """A git checkout of acme's shop, its origin on a forge."""
    shop = tmp_path / "code" / "shop"
    (shop / ".git").mkdir(parents=True)
    (shop / ".git" / "config").write_text(
        '[core]\n\tbare = false\n[remote "origin"]\n\turl = git@forge.example:acme/shop.git\n'
    )
    for name in ("app.py", "models.py", "views.py"):
        (shop / name).write_text("print('%s')\n" % name)
    (shop / "design").mkdir()
    (shop / "design" / "mockup.png").write_bytes(PNG)
    return shop


def test_a_traceback_with_project_files_carries_nothing(box, tmp_path):
    shop = _shop(tmp_path)
    text = (
        "Traceback (most recent call last):\n"
        '  File "%s", line 3, in <module>\n'
        '  File "%s", line 9, in load\n'
        '  File "%s", line 1, in show\n'
        "KeyError: 'id'" % (shop / "app.py", shop / "models.py", shop / "views.py")
    )
    r = _send(MINI + "::fix-login", text)
    assert r.status_code == 200, r.text
    assert box.carried == [] and box.sent[-1][2]["text"] == text
    assert "paste_note" not in r.json()  # quietly
    assert _items() == []


def test_a_project_file_in_a_sentence_stays_alone_it_goes(box, tmp_path):
    shop = _shop(tmp_path)
    app = str(shop / "app.py")
    r = _send(MINI + "::fix-login", "why does %s fail?" % app)
    assert box.carried == [] and box.sent[-1][2]["text"] == "why does %s fail?" % app
    assert "paste_note" not in r.json()
    # The same path alone: the person meant the file.
    r = _send(MINI + "::fix-login", "  '%s'\n" % app)
    assert r.status_code == 200, r.text
    assert box.carried == [(MINI, "app.py", b"print('app.py')\n")]
    assert box.sent[-1][2]["text"] == "  '%s'\n" % _there(1, "app.py")
    assert "is a copy" not in r.json()["paste_note"]  # that session works elsewhere


def test_a_path_alone_from_the_sessions_own_repository_says_it_is_a_copy(
    box, tmp_path, monkeypatch
):
    shop = _shop(tmp_path)
    rows = [{"title": "fix-login", "repo": "/Users/mini/code/shop", "branch": "main"}]
    monkeypatch.setitem(remote._DEVICES[MINI], "instances", rows)
    r = _send(MINI + "::fix-login", str(shop / "app.py"))
    assert r.status_code == 200, r.text
    assert box.carried and r.json()["paste_note"] == (
        "app.py is in Shared files; the agent on mac-mini gets it · "
        "app.py is a copy; the agent has its own in shop"
    )
    # By origin too: a worktree folder named otherwise.
    rows[0]["repo"] = "/Users/mini/.mindflock/worktrees/x/store_1a2b3c4d"
    rows[0]["repo_url"] = "git@forge.example:acme/shop.git"
    r = _send(MINI + "::fix-login", str(shop / "models.py"))
    assert (
        "models.py is a copy; the agent has its own in shop" in r.json()["paste_note"]
    )


def test_a_screenshot_in_a_sentence_goes_and_so_does_a_mockup_in_a_checkout(
    box, tmp_path
):
    shot = tmp_path / "Desktop" / SHOT
    shot.parent.mkdir()
    shot.write_bytes(PNG)
    r = _send(MINI + "::fix-login", 'look at "%s" please' % shot)
    assert box.carried == [(MINI, SHOT, PNG)]
    assert box.sent[-1][2]["text"] == 'look at "%s" please' % _there(1, SHOT)
    shop = _shop(tmp_path)
    r = _send(
        MINI + "::fix-login", "match %s exactly" % (shop / "design" / "mockup.png")
    )
    assert r.status_code == 200, r.text
    assert [c[1] for c in box.carried] == [SHOT, "mockup.png"]
    assert box.sent[-1][2]["text"] == "match %s exactly" % _there(2, "mockup.png")


def test_a_system_file_in_a_sentence_stays_and_a_loose_file_goes(box, tmp_path):
    hosts = "/etc/hosts" if os.path.isfile("/etc/hosts") else ""
    if hosts:
        r = _send(MINI + "::fix-login", "why is %s wrong" % hosts)
        assert (
            box.carried == [] and box.sent[-1][2]["text"] == "why is %s wrong" % hosts
        )
    assert paste_paths._system("/usr/bin/python3") and paste_paths._system(
        "/private/etc/hosts"
    )
    assert paste_paths._system("/var/log/x") and not paste_paths._system(
        "/private/var/folders/a/b"
    )
    assert paste_paths._system("/mnt/c/Windows/notepad.exe")
    assert paste_paths._system("/mnt/c/Program Files (x86)/a.exe")
    assert not paste_paths._system("/Users/me/notes.txt")
    # A loose notes file, no checkout around it: it goes.
    notes = tmp_path / "notes.txt"
    notes.write_text("todo\n")
    r = _send(MINI + "::fix-login", "see %s for the list" % notes)
    assert [c[1] for c in box.carried] == ["notes.txt"]
