"""Help › Report a problem (backend/web/core/diagnostics.py,
routes/help_report.py; SPEC §5.7, T-143).

The report must never carry a token, a key, a password, an e-mail address,
a home path or a session's own words. These tests plant one of every common
credential shape in a server log and look for each of them in the log tail,
in the composed report, in its GitHub link and in the saved file. Nothing
here reaches the network: nothing in the module can send.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.parse

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import diagnostics as D
from backend.web.core import guests
from backend.web.core import remote

HOME = os.path.expanduser("~")

#: One of every common shape, each a string that must not survive.
PLANTED = {
    "anthropic": "sk-ant-api03-" + "Ab1Cd2Ef3Gh4" * 6,
    "openai": "sk-proj-" + "Qw3Er4Ty5Ui6" * 4,
    "openai-old": "sk-" + "Zx1Cv2Bn3Mm4" * 4,
    "github-classic": "ghp_" + "a1B2c3D4e5F6g7H8i9J0" * 2,
    "github-oauth": "gho_" + "Z9y8X7w6V5u4T3s2R1q0" * 2,
    "github-fine": "github_pat_11ABCDEFG0" + "x1Y2z3" * 10,
    "gitlab": "glpat-" + "Kk2Ll3Mm4Nn5Oo6Pp7Qq",
    "slack-bot": "xoxb-123456789012-123456789012-" + "aB3cD4eF5gH6",
    "slack-app": "xapp-1-A0123456789-1234567890123-" + "ab12cd34",
    "aws-id": "AKIAIOSFODNN7EXAMPLE",
    "aws-temp": "ASIAJEXAMPLEXEG2JICE",
    "aws-secret": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "google-api": "AIzaSyA" + "1b2C3d4E5f6G7h8I9j0K1l2M3n4",
    "google-oauth": "ya29.a0AfH6SM" + "Bx7Cy8Dz9Ea0Fb1Gc2Hd3",
    "stripe": "sk_live_" + "51HfQ2pL3mN4oP5qR6sT7u",
    "stripe-restricted": "rk_test_" + "9z8Y7x6W5v4U3t2S1r0Q",
    "npm": "npm_" + "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv1Wx",
    "huggingface": "hf_" + "AbCdEfGhIjKlMnOpQrStUvWxYz012345",
    "linear": "lin_api_" + "Ab1Cd2Ef3Gh4Ij5Kl6Mn7Op8Qr9St0Uv",
    "sendgrid": "SG."
    + "ngeVfQFYQlKU0ufo8x5d1A"
    + "."
    + "TwL2iGABf9DHoTf-09kqeF8tAmbihYzrnopKc-1s5cr",
    "jwt": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4ifQ."
    "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
    "opaque": "Kq7Lm2Np9Rs4Tv6Wx8Yz1Ab3Cd5Ef7Gh9",
    "bearer": "Zm9vYmFyYmF6cXV4cXV1eDEyMzQ1Njc4OTA",
    "password": "hunter2-correct-horse",
    "url-password": "s3cr3tpw",
    "query-token": "QjQ5MDY4NzQ0NzY",
    "cookie": "mf_session=abc123def456",
    "email": "ethan.example@example.org",
    "user-folder": "alice",
}

LOG = "\n".join(
    [
        "2026-12-25 10:00:01 INFO server started on :9000",
        "ANTHROPIC_API_KEY=" + PLANTED["anthropic"],
        "OPENAI_API_KEY=" + PLANTED["openai"] + " old " + PLANTED["openai-old"],
        "git push https://" + PLANTED["github-classic"] + "@github.com/x/y.git",
        "token " + PLANTED["github-oauth"] + " and " + PLANTED["github-fine"],
        "clone https://oauth2:" + PLANTED["gitlab"] + "@gitlab.com/a/b",
        "slack " + PLANTED["slack-bot"] + " app " + PLANTED["slack-app"],
        "aws_access_key_id = " + PLANTED["aws-id"] + " temp " + PLANTED["aws-temp"],
        "aws_secret_access_key = " + PLANTED["aws-secret"],
        "maps " + PLANTED["google-api"] + " oauth " + PLANTED["google-oauth"],
        "stripe " + PLANTED["stripe"] + " " + PLANTED["stripe-restricted"],
        "//registry.npmjs.org/:_authToken=" + PLANTED["npm"],
        "hf " + PLANTED["huggingface"] + " linear " + PLANTED["linear"],
        "mail " + PLANTED["sendgrid"],
        "Authorization: Bearer " + PLANTED["jwt"],
        "header Bearer " + PLANTED["bearer"],
        "x " + PLANTED["opaque"] + " y",
        "db password=" + PLANTED["password"],
        "postgres://admin:" + PLANTED["url-password"] + "@db.local/app",
        "GET /m?token=" + PLANTED["query-token"] + "&x=1",
        "Cookie: " + PLANTED["cookie"],
        "commit by " + PLANTED["email"],
        "open "
        + HOME
        + "/projects/acme/app.py and /Users/"
        + PLANTED["user-folder"]
        + "/x",
        "-----BEGIN RSA PRIVATE KEY-----",
        "MIIEowIBAAKCAQEAplantedprivatekeybody",
        "-----END RSA PRIVATE KEY-----",
        "session secret-launch-plan on feat/secret-launch-plan: Ship the secret thing",
        "2026-12-25 10:00:02 INFO commit 3f2a9c1e0b7d4a6f8e2c1b0a9d8e7f6a5b4c3d2e",
    ]
)

SESSIONS = [
    {
        "title": "secret-launch-plan",
        "branch": "feat/secret-launch-plan",
        "program": "claude",
        "prompt": "Ship the secret thing",
    }
]


def leaks(text: str) -> list:
    out = [k for k, v in PLANTED.items() if v in text]
    if HOME and len(HOME) > 3 and HOME in text:
        out.append("home")
    for word in (
        "plantedprivatekeybody",
        "secret-launch-plan",
        "Ship the secret thing",
    ):
        if word in text:
            out.append(word)
    return out


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    cfg = tmp_path / "home"
    cfg.mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(cfg))
    (cfg / "state.json").write_text(json.dumps({"instances": SESSIONS}))
    log = tmp_path / "mindflock.log"
    log.write_text(("filler line %d\n" * 1) % 0 + LOG + "\n", encoding="utf-8")
    monkeypatch.setattr(D, "_log_path", lambda: log)
    monkeypatch.setattr(
        D, "session_words", lambda: ["secret-launch-plan", "Ship the secret thing"]
    )
    monkeypatch.setattr(
        D,
        "versions",
        lambda **_: ["MindFlock 1.0.0", "macOS 15.1", "Claude Code 2.1.3"],
    )
    monkeypatch.setattr(D, "_reports_dir", lambda: tmp_path / "out")
    (tmp_path / "out").mkdir()
    return tmp_path


@pytest.fixture()
def client(home):
    return TestClient(server.app)


class TestClean:
    def test_every_planted_shape_is_gone_from_the_log_tail(self, home):
        tail = D.log_tail()
        assert leaks(tail["text"]) == []
        assert tail["removed"] >= len(PLANTED)

    def test_what_stays_says_what_happened(self, home):
        text = D.log_tail()["text"]
        assert "server started on :9000" in text
        assert "ANTHROPIC_API_KEY=[removed]" in text
        assert "<email>" in text and "~/projects/acme/app.py" in text
        assert "<session>" in text
        # A commit hash (lower-case hex) is not a secret.
        assert "3f2a9c1e0b7d4a6f8e2c1b0a9d8e7f6a5b4c3d2e" in text

    def test_session_words_are_read_from_state_json(self, tmp_path, monkeypatch):
        monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path))
        (tmp_path / "state.json").write_text(
            json.dumps({"instances": json.dumps(SESSIONS)})
        )
        words = D.session_words()
        assert "secret-launch-plan" in words
        assert "feat/secret-launch-plan" in words
        assert "main" not in words

    def test_the_tail_is_200_lines_and_long_lines_are_cut(
        self, home, tmp_path, monkeypatch
    ):
        log = tmp_path / "big.log"
        log.write_text(
            "".join(
                "line %d %s\n" % (i, "x" * (400 if i == 499 else 1)) for i in range(500)
            )
        )
        tail = D.log_tail(path=log)
        rows = tail["text"].splitlines()
        assert tail["lines"] == len(rows) == D.LOG_LINES
        assert rows[0].startswith("line 300 ")
        assert rows[-1].endswith(" …") and len(rows[-1]) <= D.MAX_LINE + 2

    def test_a_missing_log_is_an_empty_tail(self, tmp_path):
        assert D.log_tail(path=tmp_path / "none.log") == {
            "text": "",
            "lines": 0,
            "removed": 0,
        }


class TestCompose:
    def test_nothing_planted_reaches_the_report_or_its_link(self, home):
        rep = D.compose(
            "It froze when I pressed Ship "
            + PLANTED["github-classic"]
            + " "
            + PLANTED["email"]
        )
        link = urllib.parse.unquote(rep["url"])
        for text in (rep["title"], rep["body"], rep["full"], link):
            assert leaks(text) == []
        assert "sk-" not in link and "ghp_" not in link
        assert rep["url"].startswith(
            "https://github.com/MindFlock/MindFlock/issues/new?"
        )
        assert "MindFlock 1.0.0 · macOS 15.1 · Claude Code 2.1.3" in rep["body"]

    def test_the_boxes_decide_what_goes_in(self, home):
        rep = D.compose("broke", attach_log=False, attach_versions=False)
        assert "### Versions" not in rep["body"] and "```text" not in rep["body"]
        assert rep["body"].startswith("### What happened\n\nbroke")

    def test_a_long_log_loses_its_oldest_lines_to_fit_a_link(self, home, tmp_path):
        log = {
            "text": "\n".join("event %03d %s" % (i, "y" * 80) for i in range(200)),
            "removed": 0,
        }
        rep = D.compose("broke", log=log, vers=[])
        assert len(rep["url"]) <= D._feedback.MAX_URL
        assert "event 199" in urllib.parse.unquote(rep["url"])
        assert "event 000" not in urllib.parse.unquote(rep["url"])
        assert "the oldest" in rep["body"] and "left out to fit a link" in rep["body"]
        assert "event 000" in rep["full"]

    def test_an_empty_report_is_refused(self, home):
        with pytest.raises(D.ReportError):
            D.compose("   ")


class TestSave:
    def test_the_file_is_cleaned_again_and_said_with_a_tilde(self, home, tmp_path):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 10
        out = D.save("t", "body " + PLANTED["stripe"], screenshot=png, where=tmp_path)
        files = sorted(
            p.name for p in tmp_path.iterdir() if p.name.startswith("mindflock-")
        )
        assert len(files) == 2
        report = next(p for p in tmp_path.iterdir() if p.suffix == ".md")
        assert leaks(report.read_text()) == []
        assert out["screenshot"].endswith(".png")

    def test_only_a_png_under_a_given_name_is_saved(self, tmp_path):
        with pytest.raises(D.ReportError):
            D.save_screenshot(b"\x89PNG\r\n\x1a\nxx", "../../evil.png", where=tmp_path)
        with pytest.raises(D.ReportError):
            D.save_screenshot(b"GIF89a", D.screenshot_name(), where=tmp_path)


class TestRoutes:
    def test_get_shows_the_cleaned_attachments(self, client):
        r = client.get("/api/help/report")
        assert r.status_code == 200
        data = r.json()
        assert leaks(json.dumps(data)) == []
        assert data["versions"][0] == "MindFlock 1.0.0"

    def test_compose_returns_the_exact_text_and_link(self, client):
        r = client.post(
            "/api/help/report/compose", json={"what": "It froze", "screenshot": True}
        )
        assert r.status_code == 200
        data = r.json()
        assert leaks(json.dumps(data)) == []
        assert data["screenshot_name"].startswith("mindflock-screenshot-")
        assert data["screenshot_name"] in data["body"]

    def test_compose_wants_words(self, client):
        assert (
            client.post("/api/help/report/compose", json={"what": ""}).status_code
            == 400
        )

    def test_save_writes_a_file_and_says_where(self, client, home):
        shot = (
            "data:image/png;base64,"
            + base64.b64encode(b"\x89PNG\r\n\x1a\nabc").decode()
        )
        r = client.post(
            "/api/help/report/save", json={"what": "It froze", "screenshot": shot}
        )
        assert r.status_code == 200, r.text
        data = r.json()
        assert data["path"].endswith(".md") and data["screenshot"].endswith(".png")
        md = next((home / "out").glob("*.md"))
        assert leaks(md.read_text()) == []

    def test_a_guest_and_a_relayed_request_get_nothing(self, client, monkeypatch):
        monkeypatch.setattr(guests, "scope_guest", lambda request: {"id": "g"})
        assert client.get("/api/help/report").status_code == 403
        monkeypatch.setattr(guests, "scope_guest", lambda request: None)
        monkeypatch.setattr(remote, "from_remote", lambda request: True)
        assert (
            client.post("/api/help/report/compose", json={"what": "x"}).status_code
            == 403
        )
