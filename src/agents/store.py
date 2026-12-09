"""The brain's memory: webhook events, the task queue and the spend ledger, in one SQLite file.

One file on the app's own volume, one writer (the worker thread), so no database service and
nothing shared with another customer. Every webhook is logged before it is routed, because
DataSift's payload shape is undocumented and the log is how a surprise gets diagnosed.

Team columns (build 1.0.63): a task now carries the thread it belongs to (the memory spine every
handoff on one job shares), its hop count, the Slack thread it answers in, the Claude session it
can resume, and the question it is waiting on. They are added with ALTER TABLE, so a brain that
was deployed before the team keeps its queue and its ledger.

Two homes (2026-12-08, stage 1 of the Supabase move, docs/supabase-cutover.md). With DATABASE_URL set,
the five core tables (CORE_TABLES: the queue, the webhook log, the spend ledger, seen and kv) live in
Postgres and everything else stays in the file on the volume. A block names its home: _db(CORE) for the
core tables, _db() for the volume. Every function below is CORE. One SQL string serves both backends
(RETURNING, ON CONFLICT, one-statement claims); agents/pgstore.py translates what is left. A second
process may now write: the dedupe, the resume, the claim and the requeue at boot are each one atomic
step on either backend, and a claimed task carries its claimer (claimed_by).
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import sys
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import config

_LOCK = threading.Lock()

CORE, LOCAL = "core", "local"
# What stage 1 keeps in Postgres. Stage 2 (the business ledgers) adds to it; ap_rate, ap_log, door_*,
# kpisrc_raw and the files stay on the volume.
CORE_TABLES = frozenset({"tasks", "events", "spend", "seen", "kv"})


def _use_sqlite() -> bool:
    """SQLite for local runs and every selftest; Postgres when DATABASE_URL is set. The twin of
    AI-Operator's bus._use_memory()."""
    return config.FORCE_SQLITE or not config.DATABASE_URL


def backend() -> str:
    return "sqlite" if _use_sqlite() else "postgres"


def __getattr__(name: str):
    """IntegrityError and OperationalError: sqlite3's, plus psycopg's once it is loaded (only Postgres
    loads it, so a box on SQLite never pays its import). Catch these, never sqlite3's alone. SQLite says
    "no such table" as an OperationalError; Postgres says UndefinedTable, so it is counted in."""
    if name in ("IntegrityError", "OperationalError"):
        pg = sys.modules.get("psycopg")
        if name == "IntegrityError":
            return (sqlite3.IntegrityError,) + ((pg.IntegrityError,) if pg else ())
        return (sqlite3.OperationalError,) + ((pg.OperationalError, pg.errors.UndefinedTable) if pg else ())
    raise AttributeError("module %r has no attribute %r" % (__name__, name))


SCHEMA_CORE = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, received TEXT, source TEXT, route TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, agent TEXT, workflow TEXT,
    record_uuid TEXT, subject TEXT, status TEXT, attempts INTEGER DEFAULT 0,
    started TEXT, finished TEXT, result TEXT, error TEXT, event_id INTEGER);
CREATE INDEX IF NOT EXISTS tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS tasks_record ON tasks(workflow, record_uuid);
CREATE TABLE IF NOT EXISTS spend (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, day TEXT, task_id INTEGER, usd REAL, what TEXT);
CREATE TABLE IF NOT EXISTS seen (key TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT, at TEXT);
"""

SCHEMA_LOCAL = """
-- The autopilot's memory (src/agents/autopilot): what it did to which record, what it paid,
-- every phone it scored (so a number is never bought twice), facts it learned about a record,
-- and the outreach batches it staged for a human to release.
CREATE TABLE IF NOT EXISTS ap_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, day TEXT, run_id TEXT, stage TEXT,
    record_uuid TEXT, action TEXT, detail TEXT, usd REAL DEFAULT 0);
CREATE INDEX IF NOT EXISTS ap_events_record ON ap_events(record_uuid, action);
CREATE INDEX IF NOT EXISTS ap_events_day ON ap_events(day, stage);
CREATE TABLE IF NOT EXISTS ap_phones (
    number TEXT PRIMARY KEY, at TEXT, score INTEGER, tier TEXT, line_type TEXT, litigator INTEGER);
CREATE TABLE IF NOT EXISTS ap_facts (
    record_uuid TEXT, key TEXT, value TEXT, at TEXT, PRIMARY KEY (record_uuid, key));
CREATE TABLE IF NOT EXISTS ap_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, stage TEXT, kind TEXT, status TEXT,
    items TEXT, usd REAL DEFAULT 0, released TEXT, result TEXT);
-- Phase 0 of the build plan (2026-11-13). ap_log: one shared copy of the account's activity log
-- (calls, texts, status and tag changes), read once and used by every stage. ap_changes: what a
-- live stage changed and the value before, so a run can be put back. ap_owner_lane: the one lane
-- each owner sits in, worked out across all of that owner's records. ap_rate: the request budget
-- every process of this app shares.
CREATE TABLE IF NOT EXISTS ap_log (
    id TEXT PRIMARY KEY, at TEXT, event_type TEXT, resource TEXT, resource_type TEXT, source TEXT,
    author TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ap_log_res ON ap_log(resource, event_type, at);
CREATE INDEX IF NOT EXISTS ap_log_type ON ap_log(event_type, at);
CREATE TABLE IF NOT EXISTS ap_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, run_id TEXT, stage TEXT, record_uuid TEXT,
    what TEXT, before TEXT, after TEXT, undone TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ap_changes_run ON ap_changes(run_id);
CREATE INDEX IF NOT EXISTS ap_changes_record ON ap_changes(record_uuid);
CREATE TABLE IF NOT EXISTS ap_owner_lane (
    owner_uuid TEXT PRIMARY KEY, lane TEXT, records TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS ap_rate (
    app TEXT, win TEXT, n INTEGER DEFAULT 0, PRIMARY KEY (app, win));
-- One row per caller per day, written from the call log each evening (build plan 6.2).
CREATE TABLE IF NOT EXISTS ap_capture (
    day TEXT, caller TEXT, dials INTEGER, answered INTEGER, conversations INTEGER, talk_s INTEGER,
    owners INTEGER, numbers INTEGER, PRIMARY KEY (day, caller));
-- Door knocking in Slack (src/agents/doorknock, 2026-12-03). door_inbox: every tap, form and message,
-- written down before Slack is told it arrived (key is unique, so a second delivery is the same row).
-- door_lists: the list message in the channel. door_knocks: each knock, and how far its save has got.
-- door_asks: a question waiting for one person's answer.
CREATE TABLE IF NOT EXISTS door_inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, at TEXT, kind TEXT, payload TEXT, status TEXT DEFAULT 'new',
    tries INTEGER DEFAULT 0, not_before TEXT DEFAULT '', error TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS door_inbox_status ON door_inbox(status, id);
CREATE TABLE IF NOT EXISTS door_lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, day TEXT, channel TEXT, ts TEXT DEFAULT '', status TEXT, mode TEXT,
    source TEXT, data TEXT, sig TEXT DEFAULT '', dirty INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS door_knocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, at TEXT, day TEXT, list_id INTEGER, record_uuid TEXT,
    owner_uuid TEXT, street TEXT, sale TEXT, kind TEXT, result TEXT, label TEXT, note TEXT, come_back TEXT, who_id TEXT,
    who TEXT, how TEXT, channel TEXT, thread TEXT, mode TEXT, status TEXT, attempt INTEGER DEFAULT 0, steps TEXT,
    run_id TEXT, tries INTEGER DEFAULT 0, next_try TEXT DEFAULT '', error TEXT DEFAULT '', effect TEXT DEFAULT '',
    effect_at TEXT DEFAULT '', effect_state TEXT DEFAULT '', effect_said TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS door_knocks_record ON door_knocks(record_uuid, id);
CREATE INDEX IF NOT EXISTS door_knocks_status ON door_knocks(status, id);
CREATE TABLE IF NOT EXISTS door_asks (
    id TEXT PRIMARY KEY, at TEXT, kind TEXT, user_id TEXT, channel TEXT, thread TEXT, ts TEXT DEFAULT '', data TEXT,
    status TEXT DEFAULT 'open');
CREATE INDEX IF NOT EXISTS door_asks_status ON door_asks(status, at);
"""

# Both, for a brain whose core tables live in the file too (no DATABASE_URL).
SCHEMA = SCHEMA_CORE + SCHEMA_LOCAL

# (column, declaration). Order matters only for readability; each is added if missing.
TEAM_COLUMNS = (
    ("thread_id", "TEXT DEFAULT ''"),
    ("parent_id", "INTEGER DEFAULT 0"),
    ("hop", "INTEGER DEFAULT 0"),
    ("source", "TEXT DEFAULT ''"),
    ("mode", "TEXT DEFAULT 'direct'"),       # direct: run the workflow; agent: an employee turn
    ("payload", "TEXT DEFAULT '{}'"),
    ("slack_channel", "TEXT DEFAULT ''"),
    ("slack_thread", "TEXT DEFAULT ''"),
    ("session_id", "TEXT DEFAULT ''"),
    ("question", "TEXT DEFAULT ''"),
    ("not_before", "TEXT DEFAULT ''"),       # a queued task is not claimed before this (files settling)
    ("claimed_by", "TEXT DEFAULT ''"),       # who is running it (worker_id), so a boot requeues only its own
)

# queued -> running -> done | failed | waiting (asked the operator) -> answered (a reply resumed it)
OPEN = ("queued", "running")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_thread() -> str:
    return uuid.uuid4().hex


def worker_id() -> str:
    """Who claims a task: the Fly machine (FLY_MACHINE_ID, the same across restarts of one machine), or
    this host and process off Fly."""
    return (os.environ.get("FLY_MACHINE_ID") or "").strip() or "%s:%d" % (socket.gethostname(), os.getpid())


def _conn() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def _postgres_allowed() -> None:
    """A selftest points DB_PATH at a throwaway file, and config loads .env, which may carry the live
    DATABASE_URL (spec risk 11). Such a run reaches Postgres only when the URL is the test database the
    harness named in AGENTS_TEST_DATABASE_URL."""
    test_url = (os.environ.get("AGENTS_TEST_DATABASE_URL") or "").strip()
    if config.DB_PATH != config.DB_PATH_AT_LOAD and not (test_url and config.DATABASE_URL == test_url):
        raise RuntimeError("refusing Postgres: DB_PATH points at %s, not the file this process started with, so this "
                           "is a test run and must not reach DATABASE_URL (name a test database in "
                           "AGENTS_TEST_DATABASE_URL)" % config.DB_PATH)


@contextmanager
def _db(home: str = LOCAL):
    """One connection for one block. CORE: Postgres when DATABASE_URL is set, else the file. LOCAL (the
    default in stage 1): always the file on the volume."""
    if home == CORE and not _use_sqlite():
        _postgres_allowed()
        from . import pgstore
        with pgstore.connection() as c:
            yield c
        return
    c = _conn()
    try:
        yield c
    finally:
        c.close()


def _is_pg(c) -> bool:
    return bool(getattr(c, "is_postgres", False))


def _lock_key(text: str) -> int:
    """A stable signed 64-bit key for pg_advisory_xact_lock (Python's hash() differs per process)."""
    return int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "big", signed=True)


@contextmanager
def _tx(c, lock: str = ""):
    """One transaction on either backend. SQLite: BEGIN IMMEDIATE, the file's write lock, as before.
    Postgres: BEGIN, plus a transaction-scoped advisory lock on `lock` when one is named, released at
    COMMIT, so two processes that take the same lock run that block one after the other."""
    if _is_pg(c):
        c.execute("BEGIN")
        if lock:
            c.execute("SELECT pg_advisory_xact_lock(CAST(? AS bigint))", (_lock_key(lock),))
    else:
        c.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        try:
            c.execute("ROLLBACK")
        except Exception:  # noqa: BLE001  (the first error is the one worth raising)
            pass
        raise
    c.execute("COMMIT")


_PG_READY: set = set()


def init() -> None:
    if _use_sqlite():
        with _LOCK, _db() as c:
            # After the cutover the file's core tables are renamed (agents/cutover.py). Starting on SQLite then
            # would make an empty queue and memory and lose everything since the flip: refuse instead.
            names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "moved_tasks" in names and "tasks" not in names:
                raise RuntimeError("the core tables of %s were moved to Postgres (docs/supabase-cutover.md): set "
                                   "DATABASE_URL, or bring them back first with python -m agents.cutover rollback"
                                   % config.DB_PATH)
            c.executescript(SCHEMA)
            have = {r["name"] for r in c.execute("PRAGMA table_info(tasks)")}
            for name, decl in TEAM_COLUMNS:
                if name not in have:
                    c.execute("ALTER TABLE tasks ADD COLUMN %s %s" % (name, decl))
            c.execute("CREATE INDEX IF NOT EXISTS tasks_thread ON tasks(thread_id)")
            c.execute("CREATE INDEX IF NOT EXISTS tasks_slack ON tasks(slack_channel, slack_thread)")
        return
    # Postgres: the core tables come from supabase/migrations (the app's role runs no DDL). The volume keeps
    # the rest, so the file gets only its own part, and Postgres is checked once per process.
    _postgres_allowed()
    with _LOCK, _db() as c:
        c.executescript(SCHEMA_LOCAL)
    key = (config.DATABASE_URL, str(config.DB_PATH))
    if key in _PG_READY:
        return
    with _LOCK, _db(CORE) as c:
        found = c.execute("SELECT " + ", ".join("to_regclass('%s')" % t for t in sorted(CORE_TABLES))).fetchone()
        missing = [t for t, f in zip(sorted(CORE_TABLES), found) if not f]
        cols = set() if "tasks" in missing else {d[0] for d in c.execute("SELECT * FROM tasks LIMIT 0").description}
    lacking = [n for n, _ in TEAM_COLUMNS if cols and n not in cols]
    if missing or lacking:
        raise RuntimeError("the Postgres store is not ready: %s. Apply supabase/migrations (tools/supabase_setup.py) "
                           "and check that the role's search_path is siftstack" % "; ".join(
                               (["no table %s" % ", ".join(missing)] if missing else [])
                               + (["tasks lacks %s" % ", ".join(lacking)] if lacking else [])))
    _PG_READY.add(key)


def log_event(source: str, route: str, payload) -> int:
    with _LOCK, _db(CORE) as c:
        return c.execute("INSERT INTO events (received, source, route, payload) VALUES (?,?,?,?) RETURNING id",
                         (now(), source, route, json.dumps(payload, default=str)[:200000])).fetchone()[0]


def kv_get(key: str, default: str = "") -> str:
    with _LOCK, _db(CORE) as c:
        row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default


def kv_set(key: str, value: str) -> None:
    with _LOCK, _db(CORE) as c:
        c.execute("INSERT INTO kv (key, value, at) VALUES (?,?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value, at=excluded.at", (key, str(value), now()))


def open_task(workflow: str) -> int:
    """The id of a queued or running task for this workflow, else 0. The clock asks before it fires,
    so a slow run is never stacked under a second copy of itself."""
    with _LOCK, _db(CORE) as c:
        row = c.execute("SELECT id FROM tasks WHERE workflow=? AND status IN ('queued','running') "
                        "ORDER BY id DESC LIMIT 1", (workflow,)).fetchone()
        return row["id"] if row else 0


def seen_once(key: str) -> bool:
    """True the first time a key is seen, False ever after. Slack retries and sends a mention twice
    (app_mention plus message), and either would otherwise queue the same ask twice. One statement:
    whichever process inserts the row first is the only one told True, and no error path aborts a
    transaction on Postgres."""
    with _LOCK, _db(CORE) as c:
        return c.execute("INSERT INTO seen (key, at) VALUES (?,?) ON CONFLICT DO NOTHING", (key, now())).rowcount == 1


def _new_task(c, agent: str, workflow: str, record_uuid: str, subject: str, event_id: int, force: bool,
              payload: dict | None, thread_id: str, parent_id: int, hop: int, source: str, mode: str,
              slack_channel: str, slack_thread: str, session_id: str, not_before: str) -> tuple[int, bool]:
    """enqueue's body, inside a transaction the caller opened when the record is deduped."""
    if record_uuid and not force:
        if _is_pg(c):
            # Two processes taking the same DataSift delivery wait here one after the other, so the second
            # finds the first one's task (SQLite's BEGIN IMMEDIATE already gives one writer at a time).
            c.execute("SELECT pg_advisory_xact_lock(CAST(? AS bigint))", (_lock_key("enqueue:%s:%s" % (workflow, record_uuid)),))
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=config.DEDUPE_HOURS)).isoformat(timespec="seconds")
        row = c.execute(
            "SELECT id FROM tasks WHERE workflow=? AND record_uuid=? AND "
            "(status IN ('queued','running') OR (status='done' AND finished>=?)) ORDER BY id DESC LIMIT 1",
            (workflow, record_uuid, cutoff)).fetchone()
        if row:
            return row["id"], False
    row = c.execute(
        "INSERT INTO tasks (created, agent, workflow, record_uuid, subject, status, event_id, thread_id, "
        "parent_id, hop, source, mode, payload, slack_channel, slack_thread, session_id, not_before) "
        "VALUES (?,?,?,?,?,'queued',?,?,?,?,?,?,?,?,?,?,?) RETURNING id",
        (now(), agent, workflow, record_uuid, subject, event_id, thread_id or new_thread(), parent_id,
         hop, source, mode, json.dumps(payload or {}, default=str), slack_channel, slack_thread, session_id,
         not_before)).fetchone()
    return row[0], True


def enqueue(agent: str, workflow: str, record_uuid: str = "", subject: str = "", event_id: int = 0,
            force: bool = False, *, payload: dict | None = None, thread_id: str = "", parent_id: int = 0,
            hop: int = 0, source: str = "", mode: str = "direct", slack_channel: str = "",
            slack_thread: str = "", session_id: str = "", not_before: str = "") -> tuple[int, bool]:
    """(task id, created). A record already queued, running, or finished inside the dedupe window
    is not queued again: one status flip that DataSift delivers twice must not pay twice. Tasks
    with no record (a Slack ask) are never deduped this way. The look and the insert are one
    transaction, so two processes cannot both find nothing and both insert."""
    args = (agent, workflow, record_uuid, subject, event_id, force, payload, thread_id, parent_id, hop, source,
            mode, slack_channel, slack_thread, session_id, not_before)
    with _LOCK, _db(CORE) as c:
        if record_uuid and not force:
            with _tx(c):
                return _new_task(c, *args)
        return _new_task(c, *args)


def answer_waiting(waiting_id: int, agent: str, workflow: str, record_uuid: str = "", subject: str = "", *,
                   payload: dict | None = None, thread_id: str = "", parent_id: int = 0, hop: int = 0,
                   source: str = "", mode: str = "direct", slack_channel: str = "", slack_thread: str = "",
                   session_id: str = "", not_before: str = "") -> int:
    """Close a waiting task as answered and queue its continuation, in one transaction (bus.resume). 0 when
    it was no longer waiting: a second reply, or another process, got there first, and nothing is queued."""
    with _LOCK, _db(CORE) as c:
        with _tx(c):
            if c.execute("UPDATE tasks SET status='answered' WHERE id=? AND status='waiting'",
                         (waiting_id,)).rowcount != 1:
                return 0
            tid, _ = _new_task(c, agent, workflow, record_uuid, subject, 0, False, payload, thread_id, parent_id,
                               hop, source, mode, slack_channel, slack_thread, session_id, not_before)
            return tid


def later(seconds: float) -> str:
    """A not_before stamp `seconds` from now, in the same form as now() so the two compare as text."""
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def queued_ask(channel: str, thread_ts: str, agent: str) -> dict | None:
    """The employee turn on this Slack thread that has not started yet, if there is one. A second
    message that arrives while it waits joins it instead of starting a turn of its own."""
    if not (channel and thread_ts):
        return None
    with _LOCK, _db(CORE) as c:
        row = c.execute("SELECT * FROM tasks WHERE slack_channel=? AND slack_thread=? AND agent=? AND "
                        "status='queued' AND mode='agent' ORDER BY id DESC LIMIT 1",
                        (channel, thread_ts, agent)).fetchone()
        return dict(row) if row else None


def join_ask(task_id: int, text: str, not_before: str) -> bool:
    """Add a follow-up message to a task that has not started, and push its start back. False when
    the worker claimed it in the meantime (the caller then queues a turn of its own)."""
    with _LOCK, _db(CORE) as c:
        with _tx(c):
            # FOR UPDATE on Postgres: a second join waits for this one, and a claim skips the row meanwhile.
            row = c.execute("SELECT payload, not_before FROM tasks WHERE id=? AND status='queued'"
                            + (" FOR UPDATE" if _is_pg(c) else ""), (task_id,)).fetchone()
            if not row:
                return False
            try:
                payload = json.loads(row["payload"] or "{}")
            except ValueError:
                payload = {}
            extra = (text or "").strip()
            if extra:
                payload["text"] = ((payload.get("text") or "").rstrip() + "\n" + extra).strip()
            start = max(row["not_before"] or "", not_before or "")
            return c.execute("UPDATE tasks SET payload=?, not_before=? WHERE id=? AND status='queued'",
                             (json.dumps(payload, default=str), start, task_id)).rowcount == 1


CLAIM_LANES = {"": "", "people": " AND (source IS NULL OR source!='schedule')", "schedule": " AND source='schedule'"}
# Scheduled stages that run on the people lane (2026-11-20). A few stages are quick and decide how fast
# a seller hears back: the cold email reply watcher posts a hand raise that says "call within 5 minutes",
# and behind a twenty-minute stage run on the schedule lane it would post twenty minutes late. A stage
# whose playbook block says `fast_lane: true` is claimed by the people lane instead (after any task a
# person started). Set once at boot from the playbook (set_fast_lane).
FAST_LANE: frozenset = frozenset()


def set_fast_lane(workflows) -> None:
    global FAST_LANE
    FAST_LANE = frozenset(str(w) for w in (workflows or ()) if w)


def _claim_where(lane: str) -> tuple[str, tuple]:
    where = CLAIM_LANES.get(lane)
    if where is None:
        raise ValueError("no claim lane %r" % lane)
    if not FAST_LANE or lane == "":
        return where, ()
    names = tuple(sorted(FAST_LANE))
    marks = ",".join("?" * len(names))
    if lane == "people":
        return " AND (source IS NULL OR source!='schedule' OR workflow IN (%s))" % marks, names
    return " AND source='schedule' AND workflow NOT IN (%s)" % marks, names


def claim_next(lane: str = "") -> dict | None:
    """The next task for a worker. A task a person or an event started (a Slack ask, a reply that
    resumes one, a release, a webhook, a handoff) goes before every scheduled stage run, then oldest
    first (Ty, 2026-11-17: a question to Roma sat 15 minutes behind four stage runs).

    `lane` lets the brain run one worker per kind: "people" takes only what a person or an event
    started, "schedule" only scheduled stage runs, "" anything. Priority alone could not stop one
    twenty-minute stage run, already under way, from holding a comps ask the same evening.

    One statement on both backends: the pick and the flip to running cannot be split by another
    worker. On Postgres the pick skips a row another worker holds (FOR UPDATE SKIP LOCKED), so several
    processes claim side by side and never the same task."""
    where, args = _claim_where(lane)
    stamp = now()
    sql = ("UPDATE tasks SET status='running', started=?, attempts=attempts+1, claimed_by=? "
           "WHERE id = (SELECT id FROM tasks WHERE status='queued'" + where + " AND (not_before IS NULL OR "
           "not_before='' OR not_before<=?) ORDER BY CASE WHEN source='schedule' THEN 1 ELSE 0 END, id LIMIT 1%s) "
           "RETURNING *")
    with _LOCK, _db(CORE) as c:
        if _is_pg(c):
            rows = c.execute(sql % " FOR UPDATE SKIP LOCKED", (stamp, worker_id()) + args + (stamp,)).fetchall()
        else:
            with _tx(c):
                rows = c.execute(sql % "", (stamp, worker_id()) + args + (stamp,)).fetchall()
    return dict(rows[0]) if rows else None


def finish(task_id: int, status: str, result: dict | None = None, error: str = "") -> None:
    with _LOCK, _db(CORE) as c:
        c.execute("UPDATE tasks SET status=?, finished=?, result=?, error=? WHERE id=?",
                  (status, now(), json.dumps(result or {}, default=str), error[:4000], task_id))


def wait_for_operator(task_id: int, question: str, session_id: str, result: dict | None = None) -> None:
    """The employee asked the operator something and ended its turn. A reply in the same Slack
    thread resumes it (bus.resume); nothing else wakes it."""
    with _LOCK, _db(CORE) as c:
        c.execute("UPDATE tasks SET status='waiting', finished=?, question=?, session_id=?, result=? WHERE id=?",
                  (now(), question[:4000], session_id, json.dumps(result or {}, default=str), task_id))


def mark(task_id: int, status: str) -> None:
    with _LOCK, _db(CORE) as c:
        c.execute("UPDATE tasks SET status=? WHERE id=?", (status, task_id))


def set_slack(task_id: int, channel: str, thread_ts: str) -> None:
    """A task that started without a Slack thread (a webhook) adopts the thread of its first post,
    so the handoffs and follow-ups it causes land under that same message."""
    with _LOCK, _db(CORE) as c:
        c.execute("UPDATE tasks SET slack_channel=?, slack_thread=? WHERE id=?", (channel, thread_ts, task_id))


def task(task_id: int) -> dict | None:
    with _LOCK, _db(CORE) as c:
        row = c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    return dict(row) if row else None


def payload_of(t: dict) -> dict:
    try:
        return json.loads(t.get("payload") or "{}")
    except ValueError:
        return {}


def result_of(t: dict) -> dict:
    try:
        return json.loads(t.get("result") or "{}")
    except ValueError:
        return {}


def thread(thread_id: str) -> list[dict]:
    with _LOCK, _db(CORE) as c:
        rows = c.execute("SELECT * FROM tasks WHERE thread_id=? ORDER BY id", (thread_id,)).fetchall()
    return [dict(r) for r in rows]


def on_slack_thread(channel: str, thread_ts: str) -> list[dict]:
    with _LOCK, _db(CORE) as c:
        rows = c.execute("SELECT * FROM tasks WHERE slack_channel=? AND slack_thread=? ORDER BY id",
                         (channel, thread_ts)).fetchall()
    return [dict(r) for r in rows]


def waiting_on(channel: str, thread_ts: str) -> dict | None:
    with _LOCK, _db(CORE) as c:
        row = c.execute("SELECT * FROM tasks WHERE slack_channel=? AND slack_thread=? AND status='waiting' "
                        "ORDER BY id DESC LIMIT 1", (channel, thread_ts)).fetchone()
    return dict(row) if row else None


def requeue_stale() -> int:
    """A deploy or crash mid-task leaves it 'running' forever. Retry once, then give up loudly.

    Only tasks this boot may own: the ones this machine claimed (off Fly, any earlier process on this
    host: the brain is its host's one claimer), the ones claimed before claimed_by existed, and orphans
    whose claim is older than the lease (a machine that is gone). A task another live machine is
    running is never touched, so a second process booting cannot rerun paid work."""
    me = worker_id()
    lease = (datetime.now(timezone.utc) - timedelta(hours=config.CLAIM_LEASE_HOURS)).isoformat(timespec="seconds")
    host = me.split(":", 1)[0] + ":" if ":" in me else ""
    scope = ("(claimed_by=? OR claimed_by='' OR claimed_by IS NULL OR started IS NULL OR started<?"
             + (" OR substr(claimed_by, 1, ?)=?" if host else "") + ")")
    args = (me, lease) + ((len(host), host) if host else ())
    with _LOCK, _db(CORE) as c:
        with _tx(c):
            n = c.execute("UPDATE tasks SET status='queued', claimed_by='' WHERE status='running' AND attempts<2 AND "
                          + scope, args).rowcount
            c.execute("UPDATE tasks SET status='failed', error='interrupted twice (restart mid-run)' "
                      "WHERE status='running' AND " + scope, args)
        return n


def running_people() -> int:
    """Tasks a person or an event started that are running now: the issue fixer waits for none before it
    restarts the box (/health people_running), whichever backend holds the queue."""
    with _LOCK, _db(CORE) as c:
        return int(c.execute("SELECT COUNT(*) FROM tasks WHERE status='running' AND "
                             "(source IS NULL OR source!='schedule')").fetchone()[0])


def add_spend(task_id: int, usd: float, what: str) -> None:
    if usd <= 0:
        return
    with _LOCK, _db(CORE) as c:
        c.execute("INSERT INTO spend (at, day, task_id, usd, what) VALUES (?,?,?,?,?)",
                  (now(), now()[:10], task_id, round(usd, 4), what))


RESEARCH_WORKFLOWS = ("deep_prospect",)


def spent(task_id: int | None = None, day: str | None = None, research: bool | None = None) -> float:
    """Dollars spent. `research` splits the day's total: True is only what deep prospects spent,
    False is everything else. Research has its own daily budget (build plan 0.9), so a morning of
    research cannot starve the skip traces, and a day of traces cannot stop the research."""
    q, args = "SELECT COALESCE(SUM(usd),0) FROM spend WHERE 1=1", []
    if task_id is not None:
        q, args = q + " AND task_id=?", args + [task_id]
    if day is not None:
        q, args = q + " AND day=?", args + [day]
    if research is not None:
        marks = ",".join("?" * len(RESEARCH_WORKFLOWS))
        q += " AND task_id %s (SELECT id FROM tasks WHERE workflow IN (%s))" % ("IN" if research else "NOT IN", marks)
        args = args + list(RESEARCH_WORKFLOWS)
    with _LOCK, _db(CORE) as c:
        return float(c.execute(q, args).fetchone()[0])


def spend_detail(thread_id: str = "", since_day: str = "") -> list[dict]:
    """Every spend row with the task it belongs to (its workflow and employee): what the team paid for,
    on one job thread or since a day. Claude turns are recorded as "claude <model>", vendors by name."""
    q = ("SELECT s.day, s.usd, s.what, s.task_id, t.workflow, t.agent FROM spend s "
         "LEFT JOIN tasks t ON t.id = s.task_id WHERE 1=1")
    args: list = []
    if thread_id:
        q, args = q + " AND t.thread_id=?", args + [thread_id]
    if since_day:
        q, args = q + " AND s.day>=?", args + [since_day]
    with _LOCK, _db(CORE) as c:
        return [dict(r) for r in c.execute(q + " ORDER BY s.id", args).fetchall()]


def today() -> str:
    return datetime.now(timezone.utc).isoformat()[:10]


def counts() -> dict:
    with _LOCK, _db(CORE) as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


def recent(n: int = 10) -> list[dict]:
    with _LOCK, _db(CORE) as c:
        rows = c.execute("SELECT id, created, agent, workflow, subject, status, error FROM tasks "
                         "ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [dict(r) for r in rows]
