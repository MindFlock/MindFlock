"""Database (dbclient), 1.0 (SPEC §9.6, OD-78): a NEW connection is
read-only by default, a saved one keeps its own choice, and read-only is held
by the database session on every pooled checkout — not by a hidden button.

Every store points at tmp files, as in test_dbclient.py."""

from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.web.addons import AppContext
from backend.web.addons.dbclient import (
    DbClientAddon,
    adapters as adapters_mod,
    service as svc,
    store,
)

BASE = "/api/dbclient"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_DBCLIENT_FILE", str(tmp_path / "dbclient.json"))
    S.invalidate()
    yield tmp_path
    S.invalidate()


@pytest.fixture
def db_path(env):
    p = env / "demo.sqlite"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    con.execute("INSERT INTO t VALUES (1, 'a')")
    con.commit()
    con.close()
    return p


@pytest.fixture
def client(env):
    addon = DbClientAddon(AppContext(engine=None, register_task=lambda coro: None))
    app = FastAPI()
    app.include_router(addon.router)
    with TestClient(app) as c:
        yield c
    addon.service.close_all()


def _save(client, body):
    r = client.post(BASE + "/connections", json=body)
    assert r.status_code == 200, r.text
    return r.json()["connection"]


class TestNewConnectionsStartReadOnly:
    def test_a_new_connection_without_the_flag_saves_read_only(self, client, db_path):
        conn = _save(
            client, {"id": "n", "name": "N", "engine": "sqlite", "file": str(db_path)}
        )
        assert conn["read_only"] is True
        assert store.get_profile("n")["read_only"] is True

    def test_a_new_connection_can_still_be_made_writable(self, client, db_path):
        conn = _save(
            client,
            {
                "id": "w",
                "name": "W",
                "engine": "sqlite",
                "file": str(db_path),
                "read_only": False,
            },
        )
        assert conn["read_only"] is False

    def test_a_saved_writable_connection_keeps_its_choice_on_edit(
        self, client, db_path
    ):
        _save(
            client,
            {
                "id": "old",
                "name": "Old",
                "engine": "sqlite",
                "file": str(db_path),
                "read_only": False,
            },
        )
        # An edit that does not send the flag (an older client, an agent's
        # curl) keeps what was saved; it does not become read-only.
        conn = _save(
            client,
            {"id": "old", "name": "Renamed", "engine": "sqlite", "file": str(db_path)},
        )
        assert conn["read_only"] is False

    def test_a_connection_saved_by_0_24_without_the_key_stays_writable(
        self, client, env, db_path
    ):
        # 0.24 wrote no key when the box was left off: still off after 1.0.
        (env / "dbclient.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "connections": [
                        {
                            "id": "legacy",
                            "name": "Legacy",
                            "engine": "sqlite",
                            "file": str(db_path),
                        }
                    ],
                }
            )
        )
        listed = client.get(BASE + "/connections").json()["connections"]
        assert [(c["id"], c["read_only"]) for c in listed] == [("legacy", False)]
        r = client.post(
            BASE + "/connections/legacy/query",
            json={"sql": "UPDATE t SET v = 'b' WHERE id = 1"},
        ).json()
        assert r["ok"] is True

    def test_the_form_starts_a_new_connection_with_the_box_ticked(self):
        src = open("backend/web/static/extensions/dbclient/explorer.js").read()
        assert (
            'draft: { id: "", name: "", engine: "sqlite", host: "", port: "", user: "",'
            ' password: "", database: "", file: "", read_only: true },'
        ) in src
        # An existing connection shows its own saved choice.
        assert "read_only: !!existing.read_only," in src


class TestSqliteReadOnlyIsTheEngines:
    def test_a_pragma_cannot_lift_it(self, client, db_path):
        _save(
            client, {"id": "ro", "name": "RO", "engine": "sqlite", "file": str(db_path)}
        )
        q = lambda sql: client.post(  # noqa: E731
            BASE + "/connections/ro/query", json={"sql": sql}
        ).json()
        q("PRAGMA query_only = OFF")
        r = q("UPDATE t SET v = 'z' WHERE id = 1")
        assert r["ok"] is False
        assert "readonly" in r["error"].replace("-", "").lower()
        con = sqlite3.connect(db_path)
        assert con.execute("SELECT v FROM t").fetchall() == [("a",)]
        con.close()


class _Cur:
    def __init__(self, log):
        self.log = log

    def execute(self, sql, *a):
        self.log.append(sql)


class _Conn:
    def __init__(self):
        self.sql: list = []

    def cursor(self):
        return _Cur(self.sql)

    def rollback(self):
        self.sql.append("<rollback>")


class TestHeldOnEveryCheckout:
    def test_postgres_ends_any_open_transaction_and_resets_the_default(self):
        c = _Conn()
        adapters_mod.PostgresAdapter().hold_read_only(c)
        assert c.sql == [
            "ROLLBACK",
            "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
        ]

    def test_mysql_ends_any_open_transaction_and_resets_the_session(self):
        c = _Conn()
        adapters_mod.MysqlAdapter().hold_read_only(c)
        assert c.sql == ["ROLLBACK", "SET SESSION TRANSACTION READ ONLY"]

    def test_sqlite_needs_nothing(self):
        c = _Conn()
        adapters_mod.SqliteAdapter().hold_read_only(c)
        assert c.sql == []

    def _service_with(self, monkeypatch, adapter):
        monkeypatch.setattr(svc, "get_adapter", lambda engine: adapter)
        return svc.DbClientService()

    def test_the_pool_reasserts_it_before_each_use_of_a_read_only_profile(
        self, monkeypatch
    ):
        held: list = []

        class Stub(adapters_mod.Adapter):
            engine = "postgres"

            def connect(self, profile, database=None):
                return _Conn()

            def hold_read_only(self, conn):
                held.append(conn)

        service = self._service_with(monkeypatch, Stub())
        ro = {"id": "p", "engine": "postgres", "read_only": True, "host": "h"}
        for _ in range(3):
            with service.connection(ro) as (_a, conn):
                pass
        # Three checkouts of one pooled connection, held three times — so a
        # "BEGIN READ WRITE" or a SET in one call cannot reach the next.
        assert len(held) == 3 and len({id(c) for c in held}) == 1

        held.clear()
        rw = {"id": "q", "engine": "postgres", "read_only": False, "host": "h"}
        with service.connection(rw):
            pass
        assert held == []
