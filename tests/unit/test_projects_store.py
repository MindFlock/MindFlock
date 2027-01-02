"""Projects: the store, sync between computers, joining sessions, and the
finish line (``core.projects``). All sessions, names and repositories are
invented."""

from __future__ import annotations

import json
import os
import stat

import pytest

from backend.web.core import projects as P
from backend.web.core import settings_sync


def row(lid, title=None, **kw):
    base = {
        "title": title or "s-%s" % lid,
        "lineage_id": lid,
        "parent": "",
        "branch": "",
        "repo": "acme-app",
        "activity": "idle",
        "created_at": 1000.0,
        "task": "",
    }
    base.update(kw)
    return base


@pytest.fixture
def rows(monkeypatch):
    """The session rows the store sees (``P._rows``), no cards, no open work."""
    box: list = []
    monkeypatch.setattr(P, "_rows", lambda: list(box))
    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    return box


def _raw():
    with open(P.store_path(), encoding="utf-8") as f:
        return json.load(f)


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #
def test_the_store_is_private_and_starts_empty(rows):
    assert P.has_projects() is False
    pid = P.make(name="Invoice export", sessions=["l1"])
    assert P._PID_RX.match(pid)
    mode = stat.S_IMODE(os.stat(P.store_path()).st_mode)
    assert mode == 0o600
    assert _raw()["projects"][pid]["name"] == "Invoice export"
    assert P.has_projects() is True


def test_a_damaged_file_is_set_aside_never_fatal(rows):
    path = P.store_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("{not json")
    assert P.projects() == {}
    aside = [n for n in os.listdir(os.path.dirname(path)) if ".damaged-" in n]
    assert aside, "the damaged file is kept beside the store"
    # sync is told nothing until a sync refills it: an empty list would read
    # as "every project was deleted" on every computer.
    with pytest.raises(ValueError):
        P.sync_list()
    P.sync_write("p-0123456789~name", "From the laptop")
    assert "p-0123456789~name" in P.sync_list()


def test_caps_hold(rows, monkeypatch):
    monkeypatch.setattr(P, "MAX_PROJECTS", 2)
    P.make(name="One", sessions=[])
    P.make(name="Two", sessions=[])
    with pytest.raises(P.ProjectError) as err:
        P.make(name="Three", sessions=[])
    assert err.value.status == 409 and err.value.code == "too_many"
    pid = next(iter(P.projects()))
    monkeypatch.setattr(P, "MAX_STATEMENTS", 2)
    edits = [{"text": "Point %d" % i, "proof_kinds": ["merged"]} for i in range(3)]
    with pytest.raises(P.ProjectError):
        P.edit_statements(pid, {"edit": edits}, person=True)


# --------------------------------------------------------------------------- #
# Between computers (settings sync: one entry per field)
# --------------------------------------------------------------------------- #
@pytest.fixture
def two(tmp_path, monkeypatch, rows):
    from tests.unit.test_settings_sync import Devices, _clock

    devs = Devices(tmp_path, monkeypatch)
    real_use = devs.use

    def use(key):
        real_use(key)
        monkeypatch.setenv(
            "MINDFLOCK_PROJECTS_FILE", str(tmp_path / key / "projects.json")
        )

    devs.use = use
    devs.use(devs.me)
    clock = _clock(monkeypatch, devs)
    devs.all_on()
    return devs, clock


def test_two_computers_editing_at_once_merge_per_field(two):
    devs, clock = two
    pid = P.make(name="Invoice export", sessions=["l1"])
    devs.sync("rig")
    with devs.on("rig"):
        assert P.projects()[pid]["name"] == "Invoice export"
    clock.tick()
    P.rename(pid, "Invoice CSV")  # the laptop renames …
    with devs.on("rig"):  # … while the rig writes the finish line
        clock.tick()
        P.edit_statements(
            pid,
            {"edit": [{"text": "Finance gets one CSV", "proof_kinds": ["merged"]}]},
            person=True,
        )
    devs.sync("laptop", "rig")
    for key in ("laptop", "rig"):
        with devs.on(key):
            p = P.projects()[pid]
            assert p["name"] == "Invoice CSV"
            assert [s["text"] for s in p["finish"]["statements"]] == [
                "Finance gets one CSV"
            ]


def test_the_newer_edit_of_one_field_wins(two):
    devs, clock = two
    pid = P.make(name="Old", sessions=[])
    devs.sync("rig")
    clock.tick()
    P.rename(pid, "Laptop's name")
    clock.tick()
    with devs.on("rig"):
        P.rename(pid, "Rig's newer name")
    devs.sync("laptop", "rig", "laptop")
    for key in ("laptop", "rig"):
        with devs.on(key):
            assert P.projects()[pid]["name"] == "Rig's newer name"


def test_deleted_stays_deleted_everywhere(two):
    devs, clock = two
    pid = P.make(name="Gone soon", sessions=["l1"])
    devs.sync("rig")
    clock.tick()
    P.delete(pid)
    with devs.on("rig"):  # the rig edits it, not knowing yet
        clock.tick()
        P.rename(pid, "Still here?")
    devs.sync("rig", "laptop", "rig")
    for key in ("laptop", "rig"):
        with devs.on(key):
            assert pid not in P.projects()
            assert pid in P._load()["gone"]
    with pytest.raises(P.ProjectError) as err:
        P.project_view(pid)
    assert err.value.status == 404 and err.value.code == "no_project"


def test_a_computer_on_an_older_version_neither_carries_nor_deletes_them(two):
    devs, clock = two
    pid = P.make(name="Kept", sessions=["l1"])
    devs.sync("rig")
    # The rig runs a version that knows nothing of projects: its export has
    # no such entries, and a pass with it must not touch ours.
    settings_sync.unregister_store("projects")
    try:
        with devs.on("rig"):
            exported = settings_sync.export()
        assert not any(k.startswith("store:projects") for k in exported["values"])
    finally:
        from backend.web.core import sync_stores

        settings_sync.register_store(
            "projects",
            sync_stores.projects_list,
            sync_stores.projects_write,
            sync_stores.projects_delete,
            label="Projects",
        )
    devs.sync("laptop")
    assert P.projects()[pid]["name"] == "Kept"


# --------------------------------------------------------------------------- #
# Joining
# --------------------------------------------------------------------------- #
def test_certain_links_join_silently(rows):
    rows += [
        row(
            "l1",
            "lead",
            branch="alex/invoice-export",
            pr_url="https://example.test/pull/7",
        ),
        row("l2", "worker", parent="lead"),
        row("l3", "same-pr", pr_url="https://example.test/pull/7"),
        row("l4", "same-run", run={"id": "r1"}),
        row("l5", "lead-2", run={"id": "r1"}),
        row("l9", "stranger"),
    ]
    pid = P.make(name="Invoice export", sessions=["l1", "l5"])
    got = P.memberships(rows)[pid]
    assert set(got) == {"l1", "l2", "l3", "l4", "l5"}
    assert got["l2"]["why"] == "a worker of one of its sessions"
    assert got["l3"]["why"] == "the same pull request"


def test_a_new_session_joins_its_parents_project_or_the_one_it_was_started_from(rows):
    rows += [row("l1", "lead")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    rows += [row("l2", "worker", parent="lead")]
    assert P.on_session_created("l2", parent="lead") == pid
    other = P.make(name="Sign-in links", sessions=[])
    assert P.on_session_created("l7", project=other) == other
    assert P._load()["members"][other]["l7"]["how"] == "certain"


def test_a_typed_prompt_joins_the_project_it_fits_with_the_reason(rows):
    pid = P.make(
        name="Invoice export",
        sessions=[],
        from_prompt="Finance can download a month of invoices as one CSV file",
    )
    P.make(
        name="Sign-in links", sessions=[], from_prompt="Magic sign-in links by email"
    )
    got = P.on_session_created(
        "l5", prompt="the invoices CSV download misses the month header"
    )
    assert got == pid
    m = P._load()["members"][pid]["l5"]
    assert m["how"] == "prompt" and m["why"].startswith(
        "Joined because your prompt matches"
    )
    assert P.on_session_created("l6", prompt="update the readme wording") is None


def test_what_a_person_moved_is_never_moved_back(rows):
    rows += [row("l1", "lead"), row("l2", "worker", parent="lead")]
    a = P.make(name="Invoice export", sessions=["l1"])
    b = P.make(name="Sign-in links", sessions=[])
    assert "l2" in P.memberships(rows)[a]
    P.move(a, "l2", b)
    got = P.memberships(rows)
    assert "l2" not in got[a] and "l2" in got[b]
    # a restart, a sync, a new event: still where the person put it
    P._reset_for_tests()
    assert "l2" not in P.memberships(rows)[a]
    assert P.on_session_created("l2", parent="lead") is None


def test_not_a_project_is_never_shown_again(rows):
    """w200: what was an offer's "Not one" is a derived project's "Not a
    project"; the same ids, so an older "Not one" still holds."""
    rows += [
        row("l1", "a", branch="alex/invoice-export", created_at=1.0),
        row("l2", "b", branch="sam/invoice-export-2", created_at=2.0),
    ]
    got = P.derive(rows)
    assert len(got) == 1 and got[0]["why"] == "Same branch name"
    assert got[0]["name"] == "acme-app"  # its repository's one effort
    P.not_a_project(got[0]["offer_id"])
    assert P.derive(rows) == []
    rows += [row("l3", "c", branch="kim/invoice-export-3", created_at=3.0)]
    assert P.derive(rows) == []  # the same group, grown: still out


def test_a_renamed_or_moved_session_keeps_its_project(rows):
    rows += [row("l1", "invoice-csv")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    rows[0] = row("l1", "renamed-title", device="mini", device_label="mac-mini")
    assert "l1" in P.memberships(rows)[pid]
    P._bump()
    view = P.project_view(pid)
    assert [w["title"] for w in view["work"]] == ["renamed-title"]
    assert view["work"][0]["device"] == "mac-mini"


def test_a_rename_moves_every_title_the_store_holds(rows):
    """The rename registry's hook (core.rename_stores "projects"): the name a
    moved member is kept under, who proposed the finish line and where a
    kept decision came from all follow the session's new title."""
    from backend.web.core import rename, rename_stores

    rows += [row("l1", "invoice-csv"), row("l2", "other-work")]
    pid = P.make(name="Invoice export", sessions=["l1", "l2"])
    P.move(pid, "l1", pid)
    P.edit_statements(
        pid,
        {"edit": [{"text": "The export downloads a file", "proof_kinds": ["merged"]}]},
        person=False,
        agent_session="invoice-csv",
    )

    def put_decision(d):
        d["decisions"].setdefault(pid, {})["d-0123456789"] = P._norm_decision(
            {"at": 1.0, "kind": "permission", "said": "Yes", "session": "invoice-csv"}
        )

    P._mutate(put_decision)
    rename_stores.install()
    assert "projects.json" in rename.registered_files()
    hook = next(x for x in rename.REGISTRY if x.name == "projects")
    hook.rename("invoice-csv", "invoice-export")
    raw = _raw()
    assert raw["members"][pid]["l1"]["title"] == "invoice-export"
    fin = raw["projects"][pid]["finish"]
    assert fin["proposed_by"]["session"] == "invoice-export"
    assert raw["decisions"][pid]["d-0123456789"]["session"] == "invoice-export"
    assert "invoice-csv" not in json.dumps(raw)
    # a title it doesn't hold writes nothing
    before = os.stat(P.store_path()).st_mtime_ns
    assert P.rename_session("no-such-session", "x") is False
    assert os.stat(P.store_path()).st_mtime_ns == before


def test_projects_sort_themselves_by_repository_and_effort(rows):
    """w200: one repository + one effort = one project; the repository's
    lone sessions are one more, named after it; no name twice."""
    import time

    now = time.time()
    rows += [
        row("l1", "lead", created_at=now - 50, task="Add the invoice CSV export"),
        row("l2", "w1", parent="lead", created_at=now - 40),
        row(
            "l3",
            "w2",
            parent="lead",
            created_at=now - 30,
            device="mini",
            device_label="mini",
        ),
        row("l8", "alone", created_at=now - 20, task="Write the release notes"),
        row("l9", "other", created_at=now - 10, repo="acme-web"),
    ]
    got = P.derive(rows, now=now)
    assert [(d["name"], [s["lineage_id"] for s in d["sessions"]]) for d in got] == [
        ("acme-app: Invoice CSV export", ["l1", "l2", "l3"]),
        ("acme-app", ["l8"]),
        ("acme-web", ["l9"]),
    ]
    assert got[0]["why"] == "One worker tree, 2 computers"
    # Nothing is proposed: no finish line, no offer to keep.
    assert "proposed_statement" not in got[0]
    # A kept project with the repository's name: the derived one steps aside.
    P.make(name="acme-web", sessions=[], propose=False)
    names = [d["name"] for d in P.derive(rows, now=now)]
    assert names == [
        "acme-app: Invoice CSV export",
        "acme-app",
        "acme-web: other sessions",
    ]


def test_the_list_carries_derived_projects_with_one_status_sentence(rows):
    """w200: GET /api/projects has every project, kept or derived, each with
    its status sentence and steps, and no offers."""
    import time

    now = time.time()
    rows += [
        row(
            "l1",
            "lead",
            created_at=now - 50,
            task="Add the invoice CSV export",
            activity="working",
        ),
        row("l2", "w1", parent="lead", created_at=now - 40),
    ]
    got = P.board_list()
    assert got["offers"] == []  # an older page still reads it; never filled
    (r,) = got["projects"]
    assert r["id"].startswith("o-") and r["kept"] is False
    assert r["name"] == "acme-app" and r["sessions"] == 2
    assert r["status"] == "1 working · nothing built yet"
    assert [s["state"] for s in r["steps"]] == ["now", "todo", "todo", "todo"]
    assert r["group"] == "working" and r["needs_you"] == 0
    assert P.now_lines()["projects"][0]["status"] == r["status"]
    # Its page reads as a kept one's does.
    page = P.project_view(r["id"])
    assert page["row"]["status"] == r["status"] and page["kept"] is False
    assert [w["lineage_id"] for w in page["work"]] == ["l1", "l2"]


def test_a_persons_change_keeps_a_derived_project_as_it_was(rows):
    """w200: the first rename (or reports to, merge, split) stores the
    derived project with its name and sessions and proposes nothing."""
    import time

    now = time.time()
    rows += [
        row("l1", "lead", created_at=now - 50, task="Add the invoice CSV export"),
        row("l2", "w1", parent="lead", created_at=now - 40),
        row("l8", "alone", created_at=now - 20, repo="acme-web"),
    ]
    oid = next(d["offer_id"] for d in P.derive(rows) if d["repo"] == "acme-app")
    pid = P.kept_id(oid)
    assert pid.startswith("p-")
    P.rename(pid, "Invoices")
    raw = _raw()["projects"][pid]
    assert raw["name"] == "Invoices"
    assert raw["finish"]["statements"] == [] and raw["people"] == []
    assert sorted(_raw()["members"][pid]) == ["l1", "l2"]
    assert [d["name"] for d in P.derive(rows)] == ["acme-web"]
    # Split one session off, then merge it back.
    new = P.split(pid, "l2")
    assert P.memberships(rows)[new].keys() == {"l2"}
    assert "l2" not in P.memberships(rows)[pid]
    P._bump()
    assert P.merge(new, pid) == pid
    assert new not in P.projects()
    assert set(P.memberships(rows)[pid]) == {"l1", "l2"}
    # A repository's own project, kept: its later lone sessions sit in it.
    web = P.kept_id(
        next(d["offer_id"] for d in P.derive(rows) if d["repo"] == "acme-web")
    )
    rows += [row("l9", "later", created_at=now, repo="acme-web")]
    P._bump()
    page = P.project_view(web)
    assert {w["lineage_id"] for w in page["work"]} == {"l8", "l9"}
    assert P.derive(rows) == []


# --------------------------------------------------------------------------- #
# The finish line
# --------------------------------------------------------------------------- #
def test_proposed_from_the_first_prompt_and_proposed_until_a_person_agrees(rows):
    pid = P.make(name="", sessions=[], from_prompt="Fix the CSV download. Thanks!")
    fin = P.projects()[pid]["finish"]
    assert P.projects()[pid]["name"] == "CSV download"
    assert [s["text"] for s in fin["statements"]] == ["The CSV download is fixed"]
    assert fin["agreed"] is False and fin["proposed_by"]["from"] == ["prompt"]
    P.edit_statements(pid, {"agree": True}, person=True)
    assert P.projects()[pid]["finish"]["agreed"] is True


def test_proposed_from_the_first_report_only(rows):
    rows += [row("l1", "csv-worker")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    P.note_report(
        "csv-worker",
        {
            "status": "done",
            "claims": [
                {"text": "The CSV has a header row", "evidence": "12 tests pass"}
            ],
            "how_to_check": [{"text": "Open the file", "expect": "Excel opens it"}],
        },
    )
    texts = [s["text"] for s in P.projects()[pid]["finish"]["statements"]]
    assert texts == ["The CSV has a header row", "Excel opens it"]
    P.note_report(
        "csv-worker",
        {"status": "done", "claims": [{"text": "Second thing", "evidence": "x"}]},
    )
    assert len(P.projects()[pid]["finish"]["statements"]) == 2  # first report only


def test_a_statement_without_a_way_to_prove_it_is_refused(rows):
    pid = P.make(name="Invoice export", sessions=[])
    with pytest.raises(P.ProjectError) as err:
        P.edit_statements(
            pid, {"edit": [{"text": "It works well", "proof_kinds": []}]}, person=True
        )
    assert err.value.status == 400 and err.value.code == "no_proof_kind"


def test_only_a_person_agrees_or_edits_an_agreed_finish_line(rows):
    rows += [row("l1", "csv-worker"), row("l9", "elsewhere")]
    pid = P.make(name="Invoice export", sessions=["l1"])
    edit = {"edit": [{"text": "One CSV per month", "proof_kinds": ["merged"]}]}
    with pytest.raises(P.ProjectError) as err:
        P.edit_statements(
            pid, {"agree": True}, person=False, agent_session="csv-worker"
        )
    assert err.value.code == "person_only"
    with pytest.raises(P.ProjectError) as err:  # not its own project
        P.edit_statements(pid, edit, person=False, agent_session="elsewhere")
    assert err.value.code == "person_only"
    P.edit_statements(
        pid, edit, person=False, agent_session="csv-worker"
    )  # proposing is fine
    fin = P.projects()[pid]["finish"]
    assert fin["statements"][0]["from"] == "agent" and fin["agreed"] is False
    P.edit_statements(pid, {"agree": True}, person=True)
    with pytest.raises(P.ProjectError) as err:
        P.edit_statements(pid, edit, person=False, agent_session="csv-worker")
    assert err.value.code == "person_only"


def test_everything_works_with_the_model_off(rows, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SESSION_PURPOSES", "0")
    pid = P.make(name="", sessions=[], from_prompt="Ship the PDF invoice")
    view = P.project_view(pid)
    assert view["lede"]["by"] == "template"
    assert view["statements"][0]["text"] == "The PDF invoice is shipped"


def test_a_closed_session_keeps_its_name_on_the_page_and_stuck_has_a_date(rows):
    rows += [row("l1", "invoice-csv")]
    pid = P.make(name="Invoice export", sessions=["l1"], from_prompt="Fix the CSV")
    P.edit_statements(pid, {"agree": True}, person=True)
    rows.clear()  # the session was closed
    P._bump()
    view = P.project_view(pid)
    assert view["work"][0]["title"] == "invoice-csv"
    assert view["work"][0]["line"] == "Not open on any computer that answers"
    assert view["state"]["word"] == "stuck" and view["state"]["since"] > 0
    # Nobody's move, so the person's: with its session closed, start one.
    assert view["in_the_way"]["act"] == {"label": "Start a new session", "hash": "#new"}


def test_a_stuck_project_opens_the_session_the_work_stopped_in(rows):
    rows += [row("l1", "invoice-csv"), row("l2", "invoice-pdf", activity_since=5000.0)]
    pid = P.make(
        name="Invoice export", sessions=["l1", "l2"], from_prompt="Fix the CSV"
    )
    P.edit_statements(pid, {"agree": True}, person=True)

    def agreed_before_the_work(d):  # invoice-pdf worked after it, then stopped
        d["projects"][pid]["finish"]["agreed_at"] = 4000.0

    P._mutate(agreed_before_the_work)
    P._bump()
    view = P.project_view(pid)
    assert view["state"]["word"] == "stuck"
    assert view["in_the_way"]["act"] == {
        "label": "Open the last session",
        "hash": "#needs-you/invoice-pdf",
    }
    # a project that is not stuck has no button there
    rows[1] = row("l2", "invoice-pdf", activity="working")
    P._bump()
    assert "act" not in P.project_view(pid)["in_the_way"]


def test_a_finish_line_just_agreed_waits_on_you_to_send_a_session_on_it(rows):
    """Agreeing tells no session to start: with its open session idle since
    before the agreement, the project waits on you (never red Stuck), says
    what is in the way, and offers the session to send on it."""
    rows += [row("l1", "invoice-csv", activity_since=5000.0)]
    pid = P.make(name="Invoice export", sessions=["l1"], from_prompt="Fix the CSV")
    P.edit_statements(pid, {"agree": True}, person=True)
    P._bump()
    view = P.project_view(pid)
    assert view["state"]["word"] == "you"
    assert view["state"]["whose_move"]["move"] == "send"
    assert view["state"]["label"].startswith("Waiting on you")
    assert view["in_the_way"]["text"].startswith(
        "No session has worked on it since it was agreed, "
    )
    assert view["in_the_way"]["act"] == {
        "label": "Open the last session",
        "hash": "#needs-you/invoice-csv",
    }
    # the session goes to work on it: On track, no button
    rows[0] = row("l1", "invoice-csv", activity="working")
    P._bump()
    again = P.project_view(pid)
    assert again["state"]["word"] == "track" and "act" not in again["in_the_way"]


def test_agreed_after_its_session_did_the_work_it_offers_to_ship_it(rows):
    """The desktop walk: the session had done the work before "Sounds good";
    the page said to send a session on it. Its work is there, unmerged: the
    move is to ship it, and the button opens it to ship (its diff)."""
    changed = {"files": 2, "additions": 14, "deletions": 3}
    rows += [row("l1", "invoice-csv", activity_since=5000.0, diff_stat=changed)]
    pid = P.make(name="Invoice export", sessions=["l1"], from_prompt="Fix the CSV")
    P.edit_statements(pid, {"agree": True}, person=True)
    P._bump()
    view = P.project_view(pid)
    assert view["state"]["word"] == "you"
    assert view["state"]["whose_move"]["move"] == "ship"
    assert view["in_the_way"]["text"] == "invoice-csv has work that is not merged yet."
    assert view["in_the_way"]["act"] == {
        "label": "Open invoice-csv to ship it",
        "hash": "#needs-you/invoice-csv",
        "ship": "invoice-csv",
    }
    # only uncommitted changes count too; none at all: send one on it
    rows[0] = row(
        "l1",
        "invoice-csv",
        activity_since=5000.0,
        diff_stat={"files": 0, "uncommitted": {"files": 1}},
    )
    P._bump()
    assert P.project_view(pid)["state"]["whose_move"]["move"] == "ship"
    rows[0] = row("l1", "invoice-csv", activity_since=5000.0, diff_stat={"files": 0})
    P._bump()
    assert P.project_view(pid)["state"]["whose_move"]["move"] == "send"


INBOX = "/home/ada/.mindflock/inbox/work-pc/20270102-101500-9f3a2b1c"
ARRIVAL = (
    '[Files from MindFlock: session "release-notes" on device "work-pc" sent 2'
    " files (3 KB) to %s on this device. MindFlock wrote this, not your user.]" % INBOX
)


def test_received_files_and_general_sessions_are_in_no_derived_project(rows):
    # The owner saw offers named after a transfer id plus "[Files from
    # MindFlock": those sessions have no repository and sit in no project.
    import time

    now = time.time()
    rows += [
        row(
            "r1",
            "release-notes",
            repo=INBOX,
            path=INBOX,
            task=ARRIVAL,
            created_at=now - 50,
        ),
        # The same, on the other computer: its paths are that computer's.
        row(
            "r2",
            "work-pc::notes",
            repo=INBOX.replace("ada", "bo"),
            path=INBOX.replace("ada", "bo"),
            device="work-pc",
            created_at=now - 45,
        ),
        # Sent to a session in a real repository: the prompt still says so.
        row(
            "r3", "fixes", repo="/home/ada/code/shop", task=ARRIVAL, created_at=now - 40
        ),
        row(
            "g1",
            "plan-offsite",
            repo="/home/ada/.mindflock/general/plan-offsite",
            path="/home/ada/.mindflock/general/plan-offsite",
            task="Plan the offsite agenda",
            created_at=now - 30,
        ),
        row(
            "l1",
            "export",
            repo="/home/ada/code/shop",
            task="Add the invoice CSV export",
            created_at=now - 20,
        ),
        row("w1", "w1", parent="plan-offsite", created_at=now - 10),
    ]
    offers = P.derive(rows, now=now)
    offered = {s["lineage_id"] for o in offers for s in o["sessions"]}
    assert "l1" in offered
    assert not offered & {"r1", "r2", "r3", "g1"}
    for o in offers:
        assert "20270102" not in o["name"] and "MindFlock" not in o["name"], o
    assert [P._place(r) for r in rows] == [
        "received",
        "received",
        "received",
        "general",
        "",
        "",
    ]


def test_real_repository_sessions_sort_under_the_repository_name(rows, monkeypatch):
    """The laptop saw one offer on a fleet of nine: the place rule must never
    leave out a session in a real checkout or in a MindFlock worktree of one.
    A row's ``repo`` is the repository's bare name (core.snapshot), and it
    is never read against the server's own folder: here that folder IS the
    General root, the worst case."""
    import time

    from backend.session import general as G

    now = time.time()
    root = os.path.join(os.path.dirname(P.store_path()), "general")
    os.makedirs(os.path.join(root, "shop"), exist_ok=True)
    monkeypatch.setattr(G, "GeneralRoot", lambda: root)
    monkeypatch.chdir(root)
    wt = "/home/ada/.mindflock/worktrees/ada/export_18f5ccbea7e2d330"
    rows += [
        # A worktree MindFlock cut from the checkout: only its words name it.
        row("a1", "export", repo="shop", path=wt, task="", created_at=now - 50),
        row("a2", "export-2", repo="shop", path=wt + "2", created_at=now - 40),
        # The checkout itself, a prompt of its own.
        row(
            "c1",
            "fix",
            repo="shop",
            path="/home/ada/code/shop",
            task="fix",
            created_at=now - 30,
        ),
        # A lead and its two workers: one worker tree, one offer of three.
        row(
            "l1",
            "lead",
            repo="shop",
            path="/home/ada/code/shop",
            task="Ship the invoices page",
            created_at=now - 20,
        ),
        row("w1", "w1", repo="shop", parent="lead", created_at=now - 10),
        row("w2", "w2", repo="shop", parent="lead", created_at=now - 5),
    ]
    assert [P._place(r) for r in rows] == [""] * 6
    offers = P.derive(rows, now=now)
    offered = {s["lineage_id"] for o in offers for s in o["sessions"]}
    assert offered == {"a1", "a2", "c1", "l1", "w1", "w2"}
    tree = next(o for o in offers if len(o["sessions"]) == 3)
    assert tree["name"] == "shop: Invoices page" and "worker tree" in tree["why"]
    # w200: a lone session (a prompt of its own or none) is a line in its
    # repository's project.
    lone = next(o for o in offers if o["sessions"][0]["lineage_id"] == "a1")
    assert lone["name"] == "shop"
    assert [x["lineage_id"] for x in lone["sessions"]] == ["a1", "a2", "c1"]


def test_a_project_made_from_received_files_is_named_for_the_place(rows):
    rows += [
        row("r1", "release-notes", repo=INBOX, path=INBOX, task=ARRIVAL),
        row("g1", "plan-offsite", repo="/home/ada/.mindflock/general/plan-offsite"),
    ]
    pid = P.make(sessions=["r1"])
    assert _raw()["projects"][pid]["name"] == "Received files"
    assert _raw()["projects"][pid]["finish"]["statements"] == []
    pid = P.make(sessions=["g1"])
    assert _raw()["projects"][pid]["name"] == "General"
    with pytest.raises(P.ProjectError):
        P.make(sessions=["r1", "g1"])  # two places: the person names it
    assert P.make(name="Notes from work-pc", sessions=["r1"])


def test_lone_sessions_of_one_repository_are_one_project(rows):
    import time

    now = time.time()
    rows += [
        row(
            "l%d" % i, "solo-%d" % i, created_at=now - i, task="Task number %d here" % i
        )
        for i in range(6)
    ]
    (one,) = P.derive(rows, now=now)
    assert one["name"] == "acme-app" and len(one["sessions"]) == 6


def test_a_moved_session_keeps_its_name_after_it_closes(rows):
    rows += [row("l1", "lead"), row("l2", "theme-toggle")]
    a = P.make(name="A", sessions=["l1"])
    b = P.make(name="B", sessions=[])
    P.move(a, "l2", b)
    rows.clear()
    P._bump()
    assert [w["title"] for w in P.project_view(b)["work"]] == ["theme-toggle"]


def test_a_prompt_no_plain_rule_turns_asks_what_done_looks_like(rows):
    rows += [row("l1", "csv-worker", repo="/home/x/acme-app")]
    pid = P.make(
        name="", sessions=["l1"], from_prompt="Finance can download a CSV. Thanks!"
    )
    view = P.project_view(pid)
    assert view["name"] == "acme-app"
    assert view["statements"] == [] and view["count"]["of"] == 0
    assert view["finish_line"]["ask"] == {
        "question": "What will be true when this is done?",
        "start": "Finance can download a CSV",
    }
    assert view["state"]["word"] == "no_finish"
    assert view["state"]["label"] == "No finish line yet"
    assert view["state"]["whose_move"]["who"] == "you"
    assert view["state"]["fact"]["open"] == {"hash": "#projects/%s/finish-line" % pid}
    # once there is a finish line the page no longer asks
    P.edit_statements(
        pid,
        {"edit": [{"text": "Finance can download a CSV", "proof_kinds": ["merged"]}]},
        person=True,
    )
    assert "ask" not in P.project_view(pid)["finish_line"]


def _sync_threads(monkeypatch):
    """``_on_event`` notes an ended session on a thread: run it at once."""

    class Now:
        def __init__(self, target, args=(), daemon=None):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(P.threading, "Thread", Now)


def test_a_deleted_member_says_so_not_that_a_computer_is_off(rows, monkeypatch):
    # u10's phone walk: after a Delete the page said "Not open on any
    # computer that answers", which reads as a computer that is off.
    _sync_threads(monkeypatch)
    rows += [
        row("l1", "invoice-csv"),
        row("l2", "invoice-pdf"),
        row("l3", "invoice-ui"),
    ]
    pid = P.make(
        name="Invoice export", sessions=["l1", "l2", "l3"], from_prompt="Fix it"
    )
    P.project_view(pid)  # the board has seen them
    rows.clear()
    P._on_event({"event": "session.deleted", "session": "invoice-csv"})
    P._on_event(
        {"event": "session.deleted", "session": "invoice-pdf", "data": {"closed": True}}
    )
    P._on_event(
        {"event": "session.deleted", "session": "invoice-ui", "data": {"cleaned": True}}
    )
    P._bump()
    lines = {w["title"]: w["line"] for w in P.project_view(pid)["work"]}
    assert lines == {
        "invoice-csv": "Deleted: its folder is in Left over",
        "invoice-pdf": "Closed: Recently closed can reopen it",
        # A scrub (the /cleanup route) moves the folder to Left over too.
        "invoice-ui": "Deleted: its folder is in Left over",
    }


def test_a_member_that_joined_by_itself_is_found_by_its_last_seen_name(rows):
    # A member joined from a prompt holds no name: the delete event names
    # only the title, after its row is gone.
    rows += [row("l1", "invoice-csv")]
    pid = P.make(name="Invoice export", sessions=["l1"], from_prompt="Fix it")

    def forget(d):
        d["members"][pid]["l1"].pop("title", None)

    P._mutate(forget)
    P._bump()
    P.project_view(pid)
    P._STATE["board"] = None  # a read rebuilt the board after the row went
    rows.clear()
    assert P.note_ended("invoice-csv", "deleted") == [pid]
    P._bump()
    work = P.project_view(pid)["work"]
    assert work[0]["title"] == "invoice-csv"
    assert work[0]["line"] == "Deleted: its folder is in Left over"


def test_reopened_the_member_reads_its_live_line_again(rows, monkeypatch):
    _sync_threads(monkeypatch)
    rows += [row("l1", "invoice-csv")]
    pid = P.make(name="Invoice export", sessions=["l1"], from_prompt="Fix it")
    P.project_view(pid)
    rows.clear()
    P._on_event(
        {"event": "session.deleted", "session": "invoice-csv", "data": {"closed": True}}
    )
    assert _raw()["members"][pid]["l1"]["ended"] == "closed"
    rows += [row("l1", "invoice-csv")]
    P._on_event({"event": "session.created", "session": "invoice-csv"})
    assert "ended" not in _raw()["members"][pid]["l1"]
    P._bump()
    assert (
        P.project_view(pid)["work"][0]["line"]
        != "Closed: Recently closed can reopen it"
    )


def test_a_member_going_away_changes_the_fingerprint_so_pages_hear_of_it(rows):
    # The walk: the Delete landed back on the page, which showed "Idle" until
    # you left: the state word did not move, so no projects.changed went out.
    rows += [row("l1", "invoice-csv"), row("l2", "invoice-pdf", activity="running")]
    pid = P.make(name="Invoice export", sessions=["l1", "l2"], from_prompt="Fix it")
    P._bump()
    before = P._fingerprint(P._board()["projects"][pid])
    rows[:] = [r for r in rows if r["lineage_id"] != "l1"]
    P._bump()
    after = P._board()["projects"][pid]
    assert after["state"]["word"] == P._board()["projects"][pid]["state"]["word"]
    assert P._fingerprint(after) != before


def test_a_verify_on_the_branch_is_no_live_check(rows, monkeypatch):
    """Day-two audit: a point asking "checked live" read true, and the
    project Done, from a Verify run on the branch before anything merged.
    Only the work's own live check (work_open.is_held_verify; a linked
    computer's row comes marked ``live``) proves it."""
    import time

    now = time.time()
    branch = {"state": "passed", "at": now - 60, "plan": "vp-branch"}
    rows += [row("l1", "invoice-csv", verify=dict(branch), created_at=now - 600)]
    pid = P.make(name="Invoice export", sessions=["l1"])
    P.edit_statements(
        pid,
        {
            "agree": True,
            "edit": [
                {"text": "The export works live", "proof_kinds": ["checked_live"]}
            ],
        },
        person=True,
    )
    view = P.project_view(pid)
    (st,) = view["statements"]
    assert st["state"] == "open" and st["missing"] == ["checked_live"]
    assert view["state"]["word"] != "done"
    # The same result marked as the work's live check proves it.
    rows[0]["verify"] = dict(branch, live=True)
    P._bump()  # a row changed: what an event does
    (st,) = P.project_view(pid)["statements"]
    assert st["state"] == "true"
    # ...and so does one the work holds as its check (the current round's).
    rows[0]["verify"] = dict(branch)
    monkeypatch.setattr(
        P, "_work_items", lambda: {"l1": {"id": "l1", "check": {"plan": "vp-branch"}}}
    )
    P._bump()
    (st,) = P.project_view(pid)["statements"]
    assert st["state"] == "true"


def test_a_closed_session_with_unmerged_work_still_holds_the_point(rows, monkeypatch):
    """Day-two audit: a project of a merged session and one with the other
    half unmerged read Done once that second session was closed (or its
    computer went off): a member with no row dropped out of the facts. Its
    work item still says unmerged, so it still holds merged back; a member
    the person deleted does not (the work was thrown away)."""
    import time

    now = time.time()
    rows += [
        row("l1", "half-a", pr_merged=True, created_at=now - 900),
        row("l2", "half-b", created_at=now - 800),
    ]
    items = {"l2": {"id": "l2", "title": "half-b", "stage": "building"}}
    monkeypatch.setattr(P, "_work_items", lambda: dict(items))
    pid = P.make(name="Invoice export", sessions=["l1", "l2"])
    P.edit_statements(
        pid,
        {
            "agree": True,
            "edit": [{"text": "Both halves are in", "proof_kinds": ["merged"]}],
        },
        person=True,
    )

    def point():
        P._bump()
        view = P.project_view(pid)
        return view["statements"][0], view["state"]["word"]

    # Closed: its row is gone, its work is not merged.
    del rows[1]

    def ended(how):
        def fn(d):
            d["members"][pid]["l2"]["ended"] = how
            d["members"][pid]["l2"]["title"] = "half-b"

        return fn

    P._mutate(ended("closed"))
    st, word = point()
    assert st["state"] == "open" and st["missing"] == ["merged"]
    assert st["waits_on"] == ["half-b"] and word != "done"
    # Deleted by the person: its work is thrown away, the point is true.
    P._mutate(ended("deleted"))
    st, word = point()
    assert st["state"] == "true"
    # Closed again, but its work merged meanwhile: true.
    P._mutate(ended("closed"))
    items["l2"]["merged_at"] = now - 60
    st, word = point()
    assert st["state"] == "true"
    # Set aside: true.
    items["l2"] = {
        "id": "l2",
        "title": "half-b",
        "stage": "done",
        "set_aside_at": now - 30,
    }
    st, word = point()
    assert st["state"] == "true"


def test_looking_at_a_project_moves_its_since_mark(rows):
    """THE MEASURE: arriving says what changed since you last looked; the
    mark is this computer's own and is never synced."""
    import time

    now = time.time()
    rows += [row("l1", "csv", created_at=now - 50, pr_merged=True)]
    (r,) = P.board_list()["projects"]
    assert r["since"]["since_at"] == 0 and r["since"]["text"].startswith(
        "1 thing finished so far: csv"
    )
    P.looked(r["id"])
    (again,) = P.board_list()["projects"]
    assert again["since"]["text"] == "Nothing new since you last looked"
    assert not any("looked" in k for k in P.sync_list())
    with pytest.raises(P.ProjectError):
        P.looked("nonsense")


def test_the_page_says_what_it_is_tied_to_and_where_to_go(rows):
    rows += [
        row(
            "l1",
            "csv",
            pr_url="https://github.com/acme/app/pull/41",
            activity="working",
        ),
        row("l2", "w1", parent="csv"),
    ]
    (r,) = P.board_list()["projects"]
    page = P.project_view(r["id"])
    assert page["tied_to"]["prs"] == [
        {"url": "https://github.com/acme/app/pull/41", "number": 41, "merged": False}
    ]
    assert page["go"] == {"lineage_id": "l1", "title": "csv"}


def test_the_list_counts_what_needs_you_outside_every_project():
    """The judge: the nav said Needs you 9 while the rows summed to 8. The
    rows plus ``not_in_project`` add up to the Needs you count (every card
    in a band, core.needs_you); a card a project holds is not counted
    twice."""
    from backend.web.core import projects as _p

    rows = [{"cards": [{"id": "a"}]}, {"cards": []}]
    cards = [
        {"id": "a", "band": "blocked"},
        {"id": "b", "band": "trouble"},
        {"id": "c", "band": "not-a-band"},
    ]
    assert _p._not_in_project(cards, rows) == 1
    assert _p._not_in_project([], rows) == 0


def test_a_project_made_before_the_list_caught_up_names_its_session(monkeypatch):
    # The e2e: a session made, then a project with it, before the published
    # session list had it. The page said "a session no computer lists now"
    # until some other event came; the list catching up is enough.
    from backend.web.core import events as E

    monkeypatch.setattr(P, "_cards", lambda: [])
    monkeypatch.setattr(P, "_work_items", lambda: {})
    monkeypatch.setattr(P, "_schedule", lambda: None)
    E.set_sessions_snapshot([])
    P.watch()
    try:
        pid = P.make(name="Footer link names", sessions=["l1"], from_prompt="Name them")
        assert [w["title"] for w in P.project_view(pid)["work"]] == [None]
        E.set_sessions_snapshot([row("l1", "footer-names")])
        assert [w["title"] for w in P.project_view(pid)["work"]] == ["footer-names"]
    finally:
        P.unwatch()
        E.set_sessions_snapshot([])
