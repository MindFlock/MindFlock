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
        assert c.sql == [
            "ROLLBACK AND NO CHAIN NO RELEASE",
            "SET SESSION TRANSACTION READ ONLY",
        ]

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


# --------------------------------------------------------------------------- #
# MySQL / MariaDB: a read-only profile refuses CALL (and the statements that
# can escape read-only the same way) before anything reaches the server. No
# MySQL server here: a fake connection records what would have been sent.
# --------------------------------------------------------------------------- #
class _MyCur:
    description = None
    rowcount = 0

    def __init__(self, log):
        self.log = log

    def execute(self, sql, *a):
        self.log.append(sql)

    def close(self):
        pass


class _MyConn:
    open = True

    def __init__(self, log):
        self.log = log

    def cursor(self):
        return _MyCur(self.log)

    def rollback(self):
        pass

    def close(self):
        pass


class _Server:
    """What reaches the (fake) server: every statement, every connect."""

    def __init__(self):
        self.sent: list = []
        self.connects = 0


def _fake_engine(monkeypatch, base):
    server = _Server()

    class Fake(base):
        def connect(self, profile, database=None):
            server.connects += 1
            return _MyConn(server.sent)

    monkeypatch.setattr(svc, "get_adapter", lambda engine: Fake())
    return server


def _profile(engine="mysql", read_only=True):
    return {
        "id": "%s-%s" % (engine, read_only),
        "name": "Prod",
        "engine": engine,
        "host": "db",
        "read_only": read_only,
    }


#: Ways to get a stored procedure (or a statement that lifts read-only) past
#: a check that only looks at the first word of the text.
REFUSED = [
    "CALL p()",
    "call p()",
    "  \n\tCaLl p()",
    "CALL/**/p()",
    "/* note */ CALL p()",
    "-- note\nCALL p()",
    "--\tnote\nCALL p()",
    "--\nCALL p()",
    "# note\nCALL p()",
    "/*!CALL p()*/",
    "/*! CALL */ p()",
    "/*!50000 CALL p() */",
    "/*!50000 SELECT */ CALL p()",  # an old server skips the SELECT
    "/*M! CALL p() */",
    "/*M!100000 CALL p() */",
    "(CALL p())",
    "( ( CALL p() ) )",
    "SELECT 1; CALL p()",
    "SELECT 1 /*!; CALL p() */",
    "SELECT 1;\n/*!CALL p()*/",
    "SELECT 1 --x; CALL p()",  # '--x' is no comment to MySQL
    "PREPARE s FROM 'CALL p()'",
    "PREPARE s FROM @q",
    "EXECUTE s",
    "execute immediate 'CALL p()'",
    "SET SESSION TRANSACTION READ WRITE; INSERT INTO t VALUES (1)",
    "SET SESSION TRANSACTION READ WRITE /*!; INSERT INTO t VALUES (1) */",
    "SET SESSION TRANSACTION READ WRITE",
    "SET TRANSACTION ISOLATION LEVEL READ COMMITTED, READ WRITE",
    "SET @@SESSION.transaction_read_only = 0",
    "SET @@`transaction_read_only` = 0",
    "set tx_read_only=0",
    "SET STATEMENT max_statement_time=1 FOR CALL p()",
    "BEGIN NOT ATOMIC CALL p(); END",
    "lbl: LOOP CALL p(); END LOOP",
    # Text that cannot be read with certainty is refused.
    "SELECT 'unclosed",
    "/* unclosed CALL p()",
    "/*!CALL p()",
    "/*! SELECT 1 # */\nCALL p() */",
    "/*! SELECT 1 -- */\nCALL p() */",
]

#: The other statements that write or escape read-only there.
REFUSED_OTHERS = [
    "LOAD DATA INFILE '/x.csv' INTO TABLE t",
    "load xml local infile '/x.xml' into table t",
    "SELECT * FROM t INTO OUTFILE '/tmp/x'",
    "SELECT * INTO DUMPFILE '/tmp/x' FROM t",
    "TABLE t INTO OUTFILE '/tmp/x'",
    "SELECT 1 INTO /* c */ OUTFILE '/tmp/x'",
    # With NO_BACKSLASH_ESCAPES (a SET the session may already have run)
    # the first quote ends at the backslash: the server writes the file.
    "SELECT 'a\\' INTO OUTFILE '/tmp/x' -- '",
    # With ANSI_QUOTES "…" is a name, with no backslash escape.
    'SELECT "a\\" INTO OUTFILE \'/tmp/x\' -- "',
    "LOCK TABLES t WRITE",
    "LOCK INSTANCE FOR BACKUP",
    "SET GLOBAL read_only = 0",
    "SET PERSIST max_connections = 1",
    "SET PERSIST_ONLY max_connections = 1",
    "SET @@global.read_only = 0",
    "SET @@persist.max_connections = 1",
    # A chained transaction keeps the last one's mode past the next hold.
    "SET completion_type = 1",
    "SET @@session.completion_type = 'CHAIN'",
    "START TRANSACTION READ WRITE",
    "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ WRITE",
    # Outside any transaction, or not reading at all.
    "SHUTDOWN",
    "RESTART",
    "KILL 5",
    "RESET MASTER",
    "PURGE BINARY LOGS BEFORE NOW()",
    "FLUSH TABLES WITH READ LOCK",
    "START REPLICA",
    "STOP REPLICA",
    "SET PASSWORD = 'x'",
    "SET DEFAULT ROLE ALL TO u",
    "GRANT ALL ON *.* TO u",
    "INSTALL PLUGIN x SONAME 'y'",
    "BINLOG 'x'",
    "OPTIMIZE TABLE t",
    "REPAIR TABLE t",
    "ANALYZE TABLE t",
    "ANALYZE LOCAL TABLE t",
    "DROP TABLE t",
    "INSERT INTO t VALUES (1)",
]

ALLOWED = [
    "SELECT 'call p()' AS note",
    "SELECT `call` FROM t",
    "SELECT 1 -- call p()",
    "SELECT 1 /* CALL p() */",
    "SELECT 1 # call p()",
    "/* report */ SELECT * FROM calls WHERE called_at > NOW()",
    "select callback, recall from t where caller = 'CALL'",
    "(SELECT 1)",
    "SELECT 'it\\'s'",
    "SELECT 1;",
    "SELECT 1 INTO @x",
    "SELECT /*+ MAX_EXECUTION_TIME(1000) */ * FROM t",
    "SELECT 'into outfile' FROM t",
    "SHOW TABLES",
    "EXPLAIN SELECT * FROM t",
    "HANDLER t READ FIRST",
    "SET @x = 'read write'",
    "SET SESSION sql_mode = 'ANSI'",
    "DO SLEEP(0)",
    # One statement each: an escaped quote with a ; after it.
    "SELECT 'it\\'s; don\\'t'",
    "SELECT * FROM t WHERE a='it\\'s; ok' AND b='don\\'t'",
    'SELECT "say \\"hi; there\\" now"',
    "WITH x AS (SELECT 1) SELECT * FROM x",
    "START TRANSACTION READ ONLY",
    "BEGIN",
    "COMMIT",
    "ANALYZE SELECT * FROM t",
    "SET NAMES utf8mb4",
]


class TestMysqlReadOnlyRefusesCall:
    @pytest.mark.parametrize("sql", REFUSED + REFUSED_OTHERS)
    def test_refused_before_it_reaches_the_server(self, monkeypatch, sql):
        server = _fake_engine(monkeypatch, adapters_mod.MysqlAdapter)
        r = svc.DbClientService().run_sql(_profile(), sql)
        assert r["ok"] is False, sql
        assert r["error"].startswith("This connection is read-only"), r["error"]
        assert server.connects == 0 and server.sent == []

    def test_call_says_why_in_a_plain_sentence(self, monkeypatch):
        _fake_engine(monkeypatch, adapters_mod.MysqlAdapter)
        r = svc.DbClientService().run_sql(_profile(), "/*!50000 CALL */ p()")
        assert r["ok"] is False
        r = svc.DbClientService().run_sql(_profile(), "CALL refresh_totals()")
        assert r["error"] == (
            "This connection is read-only, and a stored procedure can turn "
            "read-only off for itself, so CALL is not run here. Use a "
            "connection that is not read-only to run it."
        )

    @pytest.mark.parametrize("sql", ALLOWED)
    def test_reading_statements_still_run(self, monkeypatch, sql):
        server = _fake_engine(monkeypatch, adapters_mod.MysqlAdapter)
        r = svc.DbClientService().run_sql(_profile(), sql)
        assert r["ok"] is True, r
        assert sql.rstrip(";") in server.sent

    def test_the_sql_export_is_refused_too(self, monkeypatch):
        server = _fake_engine(monkeypatch, adapters_mod.MysqlAdapter)
        r = svc.DbClientService().export_sql(
            _profile(), "/*!CALL p()*/", None, None, "csv"
        )
        assert r["ok"] is False and "CALL" in r["error"]
        assert server.sent == []

    def test_a_writable_mysql_connection_still_runs_call(self, monkeypatch):
        server = _fake_engine(monkeypatch, adapters_mod.MysqlAdapter)
        r = svc.DbClientService().run_sql(_profile(read_only=False), "CALL p()")
        assert r["ok"] is True
        assert "CALL p()" in server.sent

    def test_postgres_is_unchanged(self, monkeypatch):
        # Postgres holds read-only for a procedure too (its CALL runs inside
        # the read-only transaction): nothing new is refused there.
        server = _fake_engine(monkeypatch, adapters_mod.PostgresAdapter)
        for sql in ("CALL p()", "PREPARE s AS SELECT 1", "LOCK TABLE t"):
            r = svc.DbClientService().run_sql(_profile("postgres"), sql)
            assert r["ok"] is True, (sql, r)
            assert sql in server.sent

    def test_the_driver_sends_one_statement_per_call(self):
        """pymysql enables several statements per call only when asked
        (CLIENT.MULTI_STATEMENTS); the adapter never asks."""
        import inspect

        src = inspect.getsource(adapters_mod.MysqlAdapter.connect)
        assert "MULTI_STATEMENTS" not in src
        assert "client_flag=CLIENT.FOUND_ROWS," in src
        assert "local_infile" not in src
