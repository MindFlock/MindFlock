"""Who posts to ``/answer``, and what the 400 ``pin_required`` means for each.

The route refuses a PERSON's settling answer that names no prompt
(``by: "user"`` with no ``dialog_id``): a click must say which prompt it read.
That must not break the callers that are not a person's click, and every
caller that is one must send the id:

* the MCP tool ``answer_prompt``: an agent, so it sends no ``by`` and is
  exempt on purpose (it still pins when it knows the id);
* the phone page: every post carries ``dialog_id`` and ``by: "user"``;
* the web UI: the same;
* a push notification's Yes / No: pinned by its token's grant;
* the CLI: has no answer command.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "backend" / "web" / "static"
SRC = ROOT / "frontend" / "src"


def _fn(src: str, head: str) -> str:
    body = src[src.index(head) :]
    nxt = re.search(r"\n    def |\n  function ", body[len(head) :])
    return body[: len(head) + nxt.start()] if nxt else body


def test_the_mcp_tool_answers_as_an_agent_and_is_exempt():
    src = (ROOT / "backend" / "mcp" / "tools.py").read_text()
    body = _fn(src, "    def answer_prompt(")
    assert 'body["by"]' not in body and '"by":' not in body
    # It pins when it can.
    assert 'body["dialog_id"] = dialog_id' in body


def test_the_mcp_tool_posts_without_an_id_when_no_dialog_is_parsed():
    from tests.unit.test_mcp_tools import _ctx, _tree, make_box

    box, api, clock = make_box(_tree())
    out = box.answer_prompt({"title": "w1", "text": "continue"}, _ctx(clock))
    assert out["ok"] is True
    method, path, body = api.calls[-1]
    assert (method, path) == ("POST", "/api/instances/w1/answer")
    assert "by" not in body and "dialog_id" not in body


def test_the_route_exempts_only_an_agent():
    src = (ROOT / "backend" / "web" / "server.py").read_text()
    assert 'if by == "user" and dialog_id is None and _agent_io.settles(keys):' in src
    from backend.web.core import agent_io

    assert agent_io.parse_answer_meta({})[1] == "agent"
    assert agent_io.parse_answer_meta({"by": "user"})[1] == "user"


def test_every_phone_post_names_its_prompt_as_the_person():
    src = (STATIC / "mobile.js").read_text()
    # Each request to a session's /answer, and the body it sends: written in
    # place, or a `body` built just above it, or one handed to askPostAnswer.
    posts = [m.start() for m in re.finditer(r'\+ "/answer", \{', src)]
    assert len(posts) == 4, posts
    for at in posts:
        sent = re.search(
            r"body: JSON\.stringify\(([^\n]*)\),?\n", src[at : at + 400]
        ).group(1)
        if sent.startswith("{"):
            assert "dialog_id" in sent and 'by: "user"' in sent, sent
            continue
        assert sent == "body", sent
        fn = src[src.rfind("\n  function ", 0, at) : at]
        made = re.search(r"var body = (\{[^}]*\});", fn)
        if made:
            assert "dialog_id" in made.group(1) and 'by: "user"' in made.group(
                1
            ), made.group(1)
        else:
            assert "function askPostAnswer(title, body)" in fn
    handed = re.findall(r"askPostAnswer\([^,()]+,\s*(\{[^}]*\}|body)\)", src)
    assert len(handed) >= 4
    for b in handed:
        if b != "body":
            assert "dialog_id" in b and 'by: "user"' in b, b
    sel = src[src.index("function askSelPost(") :][:700]
    assert 'var body = { keys: keys, dialog_id: String(d.id), by: "user" };' in sel


def test_the_phone_key_bar_answers_through_the_pinned_door():
    keys = (STATIC / "mobile-keys.js").read_text()
    # Pinned to the dialog's id and, when the server numbered it, its ask.
    assert "h.answer(title, map.dialog.id, k.keys, map.dialog.seq)" in keys
    assert "if (!map || !map.dialog || !h.answer) return;" in keys


def test_every_web_post_names_its_prompt_as_the_person():
    flock = (SRC / "lib" / "flockActions.ts").read_text()
    assert 'dialog_id: dialogId, by: "user"' in flock
    voice = (SRC / "lib" / "voiceDesktop.ts").read_text()
    assert 'dialog_id: r.dialog_id, by: "user"' in voice
    sel = (SRC / "lib" / "askSelect.ts").read_text()
    # A select's posts take their id from the read they are meant for.
    assert (
        "answer(keys: string[], dialogId: string, text?: string, seq?: number)" in sel
    )
    # Nothing else in the web UI posts to /answer.
    posters = sorted(
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.ts*")
        if "__tests__" not in p.parts
        and re.search(r'instApi\([^)]*"/answer"', p.read_text())
    )
    assert posters == ["lib/askSelect.ts", "lib/flockActions.ts", "lib/voiceDesktop.ts"]


def test_a_push_buttons_answer_is_pinned_by_its_grant():
    src = (ROOT / "backend" / "web" / "addons" / "notify.py").read_text()
    assert '{"dialog_id": grant["dialog_id"], "by": "user"}' in src


def test_the_cli_has_no_answer_command():
    cli = (ROOT / "backend" / "cli.py").read_text()
    assert not re.search(r'add_parser\(\s*"answer"', cli)
    assert "/answer" not in cli
