"""The brain's store on Postgres: stage 1 of the Supabase move (docs/supabase-cutover.md).

Runs on the throwaway database AGENTS_TEST_DATABASE_URL names (CI: a postgres:16 service), else on a local
Postgres 16 that pgserver starts (pip install pgserver), else the database tests skip. Never the live one:
each test makes its own schema and drops it.

  * the SQL translation, the rows and the stage 1 guard;
  * the migration, re-runnable, and the setup script's role and grants;
  * the backend contract: one scripted sequence gives the same claims, dedupe answers and sums on both;
  * processes side by side: two claimers never get the same task, parallel duplicate webhook deliveries make
    one task, several clocks fire a slot once, several replies resume a waiting task once;
  * the cutover: backup, load, the catch-up at boot, verify, rollback.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import sqlite3
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")
pytest.importorskip("psycopg_pool")
from psycopg.conninfo import conninfo_to_dict, make_conninfo  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agents import config, cutover, pgstore, store  # noqa: E402
import pg_workers  # noqa: E402


# ---------------------------------------------------------------------- the database and the two backends
@pytest.fixture(scope="session")
def pg_url(tmp_path_factory):
    url = (os.environ.get("AGENTS_TEST_DATABASE_URL") or "").strip()
    srv = None
    if not url:
        pgserver = pytest.importorskip("pgserver", reason="no AGENTS_TEST_DATABASE_URL and no pgserver to start one")
        srv = pgserver.get_server(str(tmp_path_factory.mktemp("pgdata")), cleanup_mode="delete")
        with psycopg.connect(srv.get_uri(), autocommit=True) as c:
            c.execute("create database siftstack_test")
        url = srv.get_uri("siftstack_test")
    yield url
    pgstore.close_pools()
    if srv is not None:
        srv.cleanup()


@contextmanager
def on_sqlite(db_path):
    saved = (config.DB_PATH, config.FORCE_SQLITE)
    config.DB_PATH, config.FORCE_SQLITE = Path(db_path), True
    try:
        store.init()
        yield
    finally:
        config.DB_PATH, config.FORCE_SQLITE = saved


@pytest.fixture
def pg(pg_url):
    """on(db_path): the core tables in Postgres, in the schema that file's path names, until the block ends.
    Every schema the test made is dropped after it."""
    @contextmanager
    def on(db_path):
        saved = (config.DB_PATH, config.DATABASE_URL, config.FORCE_SQLITE, pgstore.SCHEMA_PER_DB_PATH, pgstore.GUARD,
                 os.environ.get("AGENTS_TEST_DATABASE_URL"))
        os.environ["AGENTS_TEST_DATABASE_URL"] = pg_url
        config.DB_PATH, config.DATABASE_URL, config.FORCE_SQLITE = Path(db_path), pg_url, False
        pgstore.SCHEMA_PER_DB_PATH = pgstore.GUARD = True
        try:
            store.init()
            yield
        finally:
            (config.DB_PATH, config.DATABASE_URL, config.FORCE_SQLITE, pgstore.SCHEMA_PER_DB_PATH, pgstore.GUARD,
             env) = saved
            if env is None:
                os.environ.pop("AGENTS_TEST_DATABASE_URL", None)
            else:
                os.environ["AGENTS_TEST_DATABASE_URL"] = env

    yield on
    pgstore.drop_test_schemas(pg_url)


@pytest.fixture(autouse=True)
def _fast_lane_reset():
    yield
    store.set_fast_lane(())


def _core(sql, args=()):
    with store._LOCK, store._db(store.CORE) as c:
        return c.execute(sql, args).fetchall()


# ---------------------------------------------------------------------- translation, rows, the guard
def test_translation_keeps_sqlite_meaning():
    kind, sql, tables = pgstore.translate("SELECT value FROM kv WHERE key=? AND value LIKE ? AND at > '50%'")
    assert kind == "sql" and tables == {"kv"}
    assert sql == "SELECT value FROM kv WHERE key=%s AND value ILIKE %s ESCAPE '' AND at > '50%%'"
    assert pgstore.translate("SELECT '?', \"a?\" FROM kv WHERE key=?")[1] == "SELECT '?', \"a?\" FROM kv WHERE key=%s"
    assert pgstore.translate("SELECT 1 FROM kv -- what? 10%\nWHERE key=?")[1] == "SELECT 1 FROM kv -- what? 10%%\nWHERE key=%s"
    # A pattern still being built (||, ::) cannot take ESCAPE in the middle; it keeps the default.
    assert pgstore.translate("SELECT 1 FROM kv WHERE key LIKE ? || '%'")[1] == "SELECT 1 FROM kv WHERE key ILIKE %s || '%%'"
    assert pgstore.translate("DELETE FROM kv WHERE key LIKE 'autopilot:%' OR key LIKE 'wf:%'")[1] == (
        "DELETE FROM kv WHERE key ILIKE 'autopilot:%%' ESCAPE '' OR key ILIKE 'wf:%%' ESCAPE ''")
    assert pgstore.translate("BEGIN IMMEDIATE")[0] == "begin_immediate"
    assert pgstore.translate("  pragma journal_mode=WAL")[0] == "noop"

    def tables(s):
        return pgstore.translate(s)[2]
    assert tables("UPDATE tasks SET status='running' WHERE id = (SELECT id FROM tasks WHERE status='queued' "
                  "LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *") == {"tasks"}
    assert tables("INSERT INTO kv (key, value, at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value") == {"kv"}
    assert tables("SELECT s.day, t.workflow FROM spend s LEFT JOIN tasks t ON t.id = s.task_id") == {"spend", "tasks"}
    assert tables("SELECT * FROM generate_series(1, 3)") == frozenset()
    assert tables('SELECT 1 FROM siftstack."kv"') == {"kv"}
    assert tables("DELETE FROM ap_log WHERE id=?") == {"ap_log"}


def test_rows_act_like_sqlite_rows():
    row = pgstore._row_class(("id", "Status", "coalesce"))((7, "queued", 0))
    assert row[0] == 7 and row["status"] == row["STATUS"] == "queued" and row["coalesce"] == 0
    assert row.keys() == ["id", "Status", "coalesce"] and tuple(row) == (7, "queued", 0)
    assert dict(row) == {"id": 7, "Status": "queued", "coalesce": 0}
    with pytest.raises(IndexError):
        row["nope"]
    assert pgstore.clean_params(("a\x00b", True, None, 2.5)) == ("ab", 1, None, 2.5)


def test_a_test_run_never_reaches_a_database_it_was_not_given(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "agents.db")
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://app@db.example.invalid/live")
    monkeypatch.setattr(config, "FORCE_SQLITE", False)
    monkeypatch.setenv("AGENTS_TEST_DATABASE_URL", "postgresql://test@localhost/test")
    with pytest.raises(RuntimeError, match="refusing Postgres"):
        store.kv_get("x")
    with pytest.raises(RuntimeError, match="refusing Postgres"):
        store.init()
    monkeypatch.setattr(config, "FORCE_SQLITE", True)            # AGENTS_SQLITE=1 wins over any URL
    assert store.backend() == "sqlite"


def test_stage_one_guard(pg, tmp_path):
    with pg(tmp_path / "agents.db"):
        with pytest.raises(pgstore.StageOneGuard, match="ap_log"):
            _core("SELECT COUNT(*) FROM ap_log")
        with pytest.raises(pgstore.StageOneGuard, match="door_inbox"):
            _core("SELECT k.key FROM kv k JOIN door_inbox d ON d.key = k.key")
        assert _core("SELECT COUNT(*) FROM kv")[0][0] == 0
        # The volume keeps everything else, and holds no core table a missed block could read stale.
        with store._LOCK, store._db() as c:
            assert c.execute("SELECT COUNT(*) FROM ap_log").fetchone()[0] == 0
            with pytest.raises(sqlite3.OperationalError, match="no such table"):
                c.execute("SELECT COUNT(*) FROM tasks")


# ---------------------------------------------------------------------- the migration and the setup script
def test_migration_runs_twice_and_init_checks_it(pg_url, tmp_path, monkeypatch):
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("drop schema if exists t_rerun cascade")
        pgstore.apply_migrations(c, "t_rerun")
        pgstore.apply_migrations(c, "t_rerun")
        cols = {r[0] for r in c.execute("select column_name from information_schema.columns where "
                                        "table_schema = 't_rerun' and table_name = 'tasks'")}
        rls = c.execute("select count(*) from pg_class where relnamespace = 't_rerun'::regnamespace and "
                        "relkind = 'r' and relrowsecurity").fetchone()[0]
        c.execute("drop schema t_rerun cascade")
        c.execute("drop schema if exists t_empty cascade")
        c.execute("create schema t_empty")
    assert {n for n, _ in store.TEAM_COLUMNS} <= cols and rls == 5
    # A role whose search_path finds no tables: the brain refuses to start instead of failing mid-task.
    url = make_conninfo(pg_url, options="-csearch_path=t_empty")
    monkeypatch.setenv("AGENTS_TEST_DATABASE_URL", url)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "agents.db")
    monkeypatch.setattr(config, "DATABASE_URL", url)
    monkeypatch.setattr(config, "FORCE_SQLITE", False)
    try:
        with pytest.raises(RuntimeError, match="not ready"):
            store.init()
    finally:
        with psycopg.connect(pg_url, autocommit=True) as c:
            c.execute("drop schema t_empty cascade")


def _fresh_database(pg_url: str, name: str) -> str:
    with psycopg.connect(pg_url, autocommit=True) as c:
        c.execute("drop database if exists %s with (force)" % name)
        c.execute("create database %s" % name)
    return make_conninfo(pg_url, dbname=name)


def test_setup_script_role_can_do_stage_one_and_nothing_else(pg_url):
    with psycopg.connect(pg_url, autocommit=True) as c:
        if not c.execute("select rolsuper or rolcreaterole from pg_roles where rolname = current_user").fetchone()[0]:
            pytest.skip("the test database's user cannot create roles")
        if c.execute("select 1 from pg_roles where rolname = 'siftstack_app'").fetchone():
            pytest.skip("a siftstack_app role already exists on this server; not touching it")
        for r in ("anon", "authenticated"):           # Supabase's Data API roles
            if not c.execute("select 1 from pg_roles where rolname = %s", (r,)).fetchone():
                c.execute("create role %s nologin" % r)
    admin = _fresh_database(pg_url, "siftstack_setup_test")
    password = "test-only-not-a-secret-7"
    env = dict(os.environ, SUPABASE_ADMIN_URL=admin, SIFTSTACK_APP_PASSWORD=password)

    def setup(*args):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "supabase_setup.py"), *args], env=env,
                           capture_output=True, text=True, timeout=180)
        assert password not in r.stdout + r.stderr and admin not in r.stdout + r.stderr
        return r

    app = make_conninfo(admin, user="siftstack_app", password=password)
    try:
        dry = setup()
        assert dry.returncode == 0 and "dry run" in dry.stdout
        with psycopg.connect(admin, autocommit=True) as c:
            assert not c.execute("select to_regclass('siftstack.tasks')").fetchone()[0]     # a dry run writes nothing
        for _ in range(2):                                                                  # re-runnable
            r = setup("--commit")
            assert r.returncode == 0 and "check: ok" in r.stdout, r.stdout + r.stderr
        with psycopg.connect(app, autocommit=True) as c:
            assert c.execute("show search_path").fetchone()[0] == "siftstack"
            assert c.execute("insert into tasks (status) values ('queued') returning id").fetchone()[0] == 1
            c.execute("select setval(pg_get_serial_sequence('tasks', 'id'), 50, false)")
            assert c.execute("insert into tasks (status) values ('queued') returning id").fetchone()[0] == 50
            for bad in ("delete from tasks", "truncate kv", "create table x (a int)", "drop table seen",
                        "alter table kv add column b text"):
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    c.execute(bad)
        with psycopg.connect(admin, autocommit=True) as c:
            for r in ("anon", "authenticated"):
                c.execute("set role %s" % r)
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    c.execute("select * from siftstack.tasks")
                c.execute("reset role")
        # Where Supabase will not grant BYPASSRLS: a policy for the role alone instead, and it still works.
        r = setup("--commit", "--rls-policy")
        assert r.returncode == 0 and "check: ok" in r.stdout and "policy for the role" in r.stdout, r.stdout
        with psycopg.connect(app, autocommit=True) as c:
            assert c.execute("select count(*) from tasks").fetchone()[0] == 2
    finally:
        with psycopg.connect(pg_url, autocommit=True) as c:
            c.execute("drop database if exists siftstack_setup_test with (force)")
            c.execute("drop role if exists siftstack_app")


# ---------------------------------------------------------------------- the backend contract
def _script() -> list:
    """One sequence of store calls. Everything it says must be the same on both backends."""
    out = []
    say = out.append
    store.set_fast_lane(["cold_email_replies"])
    e1 = store.log_event("datasift", "deep-prospect", {"event_id": "e1"})
    say(("events", e1, store.log_event("slack", "ask", {"text": "hi"})))
    say(("enqueue", store.enqueue("research", "deep_prospect", "rec-1", "s1", e1)))
    say(("dedupe", store.enqueue("research", "deep_prospect", "rec-1", "s1", e1)))
    say(("force", store.enqueue("research", "deep_prospect", "rec-1", "s1", e1, force=True)))
    say(("schedule", store.enqueue("ops", "nightly", subject="n", source="schedule")))
    say(("fast lane", store.enqueue("ops", "cold_email_replies", subject="r", source="schedule")))
    say(("ask", store.enqueue("sales", "ask", subject="q", source="slack", mode="agent", slack_channel="C1",
                              slack_thread="1.0", payload={"text": "a"})))
    say(("later", store.enqueue("sales", "files", subject="f", source="slack", not_before=store.later(3600))))
    say(("seen", store.seen_once("k"), store.seen_once("k"), store.seen_once("k2")))
    for k, v in (("a", "1"), ("a", "2"), ("Autopilot:x", "3"), ("a\\b", "4"), ("a_c", "5")):
        store.kv_set(k, v)
    say(("kv", store.kv_get("a"), store.kv_get("none", "d")))
    # SQLite's LIKE: any case, and a backslash is an ordinary character.
    say(("like", sorted(r[0] for r in _core("SELECT key FROM kv WHERE key LIKE ?", ("autopilot:%",))),
         sorted(r[0] for r in _core("SELECT key FROM kv WHERE key LIKE ?", ("a\\%",))),
         sorted(r[0] for r in _core("SELECT key FROM kv WHERE key LIKE 'a_c'"))))
    q = store.queued_ask("C1", "1.0", "sales")
    say(("join", q["id"], store.join_ask(q["id"], "and b", ""), store.payload_of(store.task(q["id"]))["text"]))
    claims = []
    for lane in ("people", "people", "people", "schedule", "people", "schedule", ""):
        t = store.claim_next(lane)
        claims.append((lane, t and t["id"], t and t["status"], t and t["attempts"], bool(t and t["claimed_by"])))
    say(("claims", claims))
    say(("join after the claim", store.join_ask(q["id"], "late", "")))
    say(("open", store.open_task("nightly"), store.open_task("nope"), store.running_people()))
    store.add_spend(1, 0.5, "claude a")
    store.add_spend(2, 0.25, "vendor")
    store.add_spend(1, 0, "nothing")
    store.add_spend(4, 1.23456789, "claude b")
    say(("spent", [round(x, 6) for x in (store.spent(), store.spent(task_id=1), store.spent(day=store.today()),
                                         store.spent(research=True), store.spent(research=False))]))
    say(("detail", [(round(d["usd"], 6), d["what"], d["workflow"]) for d in store.spend_detail(since_day="2000-01-01")]))
    store.wait_for_operator(q["id"], "which one?", "sess-1", {"draft": 1})
    w = store.waiting_on("C1", "1.0")
    kw = dict(subject="r", payload={"text": "this"}, thread_id=w["thread_id"], parent_id=w["id"], source="slack",
              mode="agent", slack_channel="C1", slack_thread="1.0")
    a1 = store.answer_waiting(w["id"], "sales", "resume", **kw)
    a2 = store.answer_waiting(w["id"], "sales", "resume", **kw)
    say(("resume", w["id"], a1, a2, store.task(w["id"])["status"], [t["id"] for t in store.thread(w["thread_id"])],
         [t["id"] for t in store.on_slack_thread("C1", "1.0")]))
    # The requeue at boot: mine and an orphan past the lease go back, a second interruption fails, and a task
    # another live machine is running is left alone.
    _core("UPDATE tasks SET claimed_by=?, started=? WHERE id=? RETURNING id", ("other-machine", store.now(), 2))
    _core("UPDATE tasks SET claimed_by=?, started=? WHERE id=? RETURNING id", ("gone-machine", "2000-01-01T00:00:00+00:00", 4))
    _core("UPDATE tasks SET attempts=2 WHERE id=? RETURNING id", (3,))
    say(("requeue", store.requeue_stale(), [(t, store.task(t)["status"]) for t in (1, 2, 3, 4)]))
    say(("counts", store.counts(), [(r["id"], r["status"]) for r in store.recent(20)]))
    return out


def test_one_script_same_answers_on_both_backends(pg, tmp_path):
    with on_sqlite(tmp_path / "sqlite.db"):
        on_file = _script()
    store.set_fast_lane(())
    with pg(tmp_path / "pg.db"):
        on_pg = _script()
    assert on_pg == on_file
    said = dict((x[0], x[1:]) for x in on_file)
    assert said["enqueue"] == ((1, True),) and said["dedupe"] == ((1, False),) and said["force"] == ((2, True),)
    assert said["seen"] == (True, False, True)
    assert said["like"] == (["Autopilot:x"], ["a\\b"], ["a_c"])
    assert [c[1] for c in said["claims"][0]] == [1, 2, 5, 3, 4, None, None]
    assert said["join after the claim"] == (False,)
    assert said["spent"] == ([1.9846, 0.5, 1.9846, 0.75, 1.2346],)
    assert said["resume"][1:4] == (7, 0, "answered")
    assert said["requeue"] == (2, [(1, "queued"), (2, "running"), (3, "failed"), (4, "queued")])


# ---------------------------------------------------------------------- several processes on one queue
def _spawn(target, args_list, timeout=180):
    ctx = mp.get_context("spawn")
    barrier, out = ctx.Barrier(len(args_list)), ctx.Queue()
    procs = [ctx.Process(target=target, args=(a[0], a[1], barrier, out) + tuple(a[2:])) for a in args_list]
    for p in procs:
        p.start()
    try:
        results = [out.get(timeout=timeout) for _ in procs]
    finally:
        for p in procs:
            p.join(timeout=60)
            if p.is_alive():
                p.terminate()
    assert all(p.exitcode == 0 for p in procs), [p.exitcode for p in procs]
    return results


def test_two_processes_never_claim_the_same_task(pg, pg_url, tmp_path):
    db = tmp_path / "agents.db"
    with pg(db):
        ids = [store.enqueue("ops", "job_%d" % i, subject="t%d" % i)[0] for i in range(120)]
        res = _spawn(pg_workers.claimer, [(pg_url, str(db))] * 4)
        got = [tid for r in res for tid, _ in r["got"]]
        assert sorted(got) == sorted(ids) and len(set(got)) == len(got)       # every task once, none twice
        held = {r["id"]: r["claimed_by"] for r in _core("SELECT id, claimed_by FROM tasks")}
        for r in res:
            assert all(held[tid] == who == r["me"] for tid, who in r["got"])
        assert len({r["me"] for r in res}) == 4
        assert store.counts() == {"running": 120}


def test_parallel_duplicate_webhook_deliveries_make_one_task(pg, pg_url, tmp_path):
    db = tmp_path / "agents.db"
    rec = "22222222-2222-4222-8222-222222222222"
    with pg(db):
        # One event delivered three times (DataSift retries), and three more events for the same record.
        deliveries = [(pg_url, str(db), "ev-1", rec)] * 3 + [(pg_url, str(db), "ev-%d" % i, rec) for i in (2, 3, 4)]
        res = _spawn(pg_workers.deliverer, deliveries)
        assert not [r for r in res if "error" in r], res
        answers = [r["result"] for r in res]
        assert sum(1 for a in answers if a.get("duplicate")) == 2
        assert sum(1 for a in answers if a.get("queued")) == 1
        assert len({a["task"] for a in answers if not a.get("duplicate")}) == 1
        assert _core("SELECT COUNT(*) FROM tasks WHERE record_uuid=?", (rec,))[0][0] == 1
        assert _core("SELECT COUNT(*) FROM events WHERE source='datasift'")[0][0] == 4


def test_several_clocks_fire_a_slot_once(pg, pg_url, tmp_path):
    db = tmp_path / "agents.db"
    with pg(db):
        res = _spawn(pg_workers.clock, [(pg_url, str(db), "2026-12-08T15:00:30+00:00")] * 3)
        fired = [f for r in res for f in r["fired"]]
        assert [f["action"] for f in fired] == ["queued"], fired
        assert _core("SELECT COUNT(*) FROM tasks WHERE workflow='nightly_check'")[0][0] == 1


def test_several_replies_resume_a_waiting_task_once(pg, pg_url, tmp_path):
    db = tmp_path / "agents.db"
    with pg(db):
        tid, _ = store.enqueue("sales", "ask", subject="q", source="slack", mode="agent", slack_channel="C1",
                               slack_thread="9.9")
        assert store.claim_next("")["id"] == tid
        store.wait_for_operator(tid, "which one?", "sess-1")
        res = _spawn(pg_workers.resumer, [(pg_url, str(db), tid)] * 3)
        assert len([r for r in res if r["task"]]) == 1
        assert store.task(tid)["status"] == "answered"
        assert [t["workflow"] for t in store.on_slack_thread("C1", "9.9")] == ["ask", "resume"]


# ---------------------------------------------------------------------- the cutover
def _file_tables(path) -> set:
    with sqlite3.connect(path) as f:
        return {r[0] for r in f.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_cutover_load_catch_up_verify_and_roll_back(pg, tmp_path, monkeypatch):
    live, copy = tmp_path / "agents.db", tmp_path / "agents.cutover.db"
    with on_sqlite(live):                                   # the brain before the move
        e = store.log_event("datasift", "deep-prospect", {"event_id": "a"})
        done, _ = store.enqueue("research", "deep_prospect", "rec-1", event_id=e)
        store.claim_next("")
        store.finish(done, "done", {"ok": 1})
        store.add_spend(done, 1.5, "claude")
        waiting, _ = store.enqueue("sales", "ask", source="slack", mode="agent", slack_channel="C1", slack_thread="1.1")
        store.claim_next("")
        store.wait_for_operator(waiting, "which?", "s1")
        queued, _ = store.enqueue("ops", "later_job", subject="q", not_before=store.later(3600))
        store.kv_set("schedule:x", "2026-12-08T10:00:00+00:00")
        store.seen_once("slack:1")
        with store._LOCK, store._db() as c:                  # a NUL byte SQLite kept and Postgres cannot
            c.execute("UPDATE tasks SET subject=? WHERE id=?", ("a\x00b", queued))
    # Step 6: the online copy, then the load.
    assert "would copy" in cutover.backup(live, copy, commit=False) and not copy.exists()
    assert "copied" in cutover.backup(live, copy, commit=True) and copy.is_file()
    with pg(live):
        assert "dry run" in cutover.load(copy, commit=False) and store.counts() == {}
        said = cutover.load(copy, commit=True)
        assert "loaded events 1, tasks 3, spend 1, seen 1, kv 1" in said, said
        with pytest.raises(cutover.CutoverError, match="already holds rows"):
            cutover.load(copy, commit=True)
        marks = cutover.read_marks()
        assert (marks["tasks"], marks["events"], marks["spend"]) == (3, 1, 1)
        assert store.task(queued)["subject"] == "ab" and round(store.spent(), 4) == 1.5
    # The workers are off, but webhooks and Slack still land in the file until the flip.
    with on_sqlite(live):
        new, _ = store.enqueue("research", "deep_prospect", "rec-2")
        store.log_event("datasift", "deep-prospect", {"event_id": "b"})
        resumed = store.answer_waiting(waiting, "sales", "resume", payload={"text": "this one"}, parent_id=waiting,
                                       source="slack", mode="agent", slack_channel="C1", slack_thread="1.1")
        store.kv_set("schedule:x", "2026-12-08T10:15:00+00:00")
        store.seen_once("slack:2")
    # Steps 7 and 8: the brain boots on Postgres and catches up once, before its workers start. Only the box
    # whose file was copied does it: another process on the same database leaves it alone.
    with pg(live):
        mine = cutover._machine
        monkeypatch.setattr(cutover, "_machine", lambda: ["another-machine"])
        with pytest.raises(RuntimeError, match="catch-up has not run"):
            cutover.catch_up_at_boot()
        assert not store.kv_get(cutover.DONE_KEY)
        monkeypatch.setattr(cutover, "_machine", mine)
        said = cutover.catch_up_at_boot()
        assert "caught up" in said and "renamed" in said, said
        assert store.task(waiting)["status"] == "answered" and store.task(resumed)["workflow"] == "resume"
        assert store.task(new)["record_uuid"] == "rec-2"
        assert store.kv_get("schedule:x") == "2026-12-08T10:15:00+00:00"
        assert not store.seen_once("slack:2")
        assert cutover.catch_up_at_boot() == ""                       # once
        after, _ = store.enqueue("ops", "x", subject="after")
        assert after == resumed + 1                                   # ids go on past the file's
        ok, lines = cutover.verify(live)
        assert ok, lines
    # The file's core tables are renamed: a missed block fails instead of reading old rows, and a brain
    # started on SQLite by mistake refuses rather than run on an empty queue.
    assert {"moved_tasks", "moved_kv", "moved_seen", "moved_spend", "moved_events"} <= _file_tables(live)
    assert "tasks" not in _file_tables(live)
    with pytest.raises(RuntimeError, match="moved to Postgres"):
        with on_sqlite(live):
            pass
    # Rollback: what Postgres gained goes back into the file, and the tables take their names back.
    with pg(live):
        store.kv_set("after:flip", "1")
        store.add_spend(after, 0.25, "claude")
        store.finish(new, "done", {"ok": 2})
        assert "dry run" in cutover.rollback(live, commit=False)
        assert "copied" in cutover.rollback(live, commit=True)
        # Once the names are back a brain on SQLite may be writing again: a second copy would overwrite it.
        with pytest.raises(cutover.CutoverError, match="already have their own names"):
            cutover.rollback(live, commit=True)
    with on_sqlite(live):
        assert store.task(after)["subject"] == "after" and store.task(new)["status"] == "done"
        assert store.kv_get("after:flip") == "1" and store.kv_get("cutover:marks") == ""
        assert round(store.spent(), 4) == 1.75
        assert store.enqueue("ops", "y", subject="next")[0] == after + 1


def test_the_cutover_never_says_the_url(monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://siftstack_app.ref:not-a-real-pw-1@localhost:5432/postgres")
    said = cutover._scrub('missing "=" after "%s" in connection info string; password not-a-real-pw-1' % config.DATABASE_URL)
    assert "not-a-real-pw-1" not in said and "<DATABASE_URL>" in said


def test_offline_rollback_gives_the_names_back(tmp_path):
    live = tmp_path / "agents.db"
    with on_sqlite(live):
        store.kv_set("a", "1")
    with sqlite3.connect(live) as f:
        for t in cutover.ORDER:
            f.execute("ALTER TABLE %s RENAME TO moved_%s" % (t, t))
    assert "WITHOUT" in cutover.rollback(live, commit=False, offline=True)
    assert "renamed back" in cutover.rollback(live, commit=True, offline=True)
    with on_sqlite(live):
        assert store.kv_get("a") == "1"
    assert "nothing to rename" in cutover.rollback(live, commit=True, offline=True)
