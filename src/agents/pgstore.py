"""The Postgres side of the brain's store (store.py): a pooled connection that behaves like the sqlite3
one every call site was written against.

Stage 1 of the Supabase move (docs/supabase-cutover.md): only the five core tables live in Postgres
(store.CORE_TABLES). store._db(store.CORE) hands out a PgConn when DATABASE_URL is set; every other block
keeps the SQLite file on the volume. So the call sites keep their SQL as written, and this module makes
the difference:

  * `?` becomes %s outside quoted text, and a literal % becomes %% (psycopg reads % everywhere);
  * LIKE becomes ILIKE, SQLite's case rule. A lone ? or quoted pattern also gets ESCAPE '': SQLite has no
    escape character in LIKE, Postgres has the backslash, so a backslash in a pattern means the same on both;
  * BEGIN IMMEDIATE becomes BEGIN plus one transaction-scoped advisory lock, the one-writer meaning the
    blocks that say it rely on (released at COMMIT or ROLLBACK);
  * PRAGMA and executescript do nothing: the DDL lives in supabase/migrations, never in the app's role;
  * a row answers row[0], row["name"] in any case, keys() and dict(row), like sqlite3.Row;
  * a NUL byte in a text value is dropped (Postgres text cannot hold one, SQLite can) and said in the log;
  * True and False go in as 1 and 0, as sqlite3 stores them.

Safe behind both Supavisor ports: no prepared statements (prepare_threshold None), no session state (the
role carries search_path, every lock is transaction-scoped), autocommit between explicit transactions.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from contextlib import contextmanager
from functools import lru_cache

import psycopg
from psycopg import pq
from psycopg.conninfo import conninfo_to_dict
from psycopg_pool import ConnectionPool

from . import config, store

log = logging.getLogger("agents.pgstore")

# The one advisory lock BEGIN IMMEDIATE takes, in the two-integer key space so it never meets a lock that
# store._tx takes on a bigint key (Postgres keeps the two spaces apart).
WRITER_LOCK = (0x53494654, 0)
# On in tests and CI (AGENTS_PG_GUARD=1, the selftest's Postgres run, tests/test_store_postgres.py): a statement
# that names a table outside store.CORE_TABLES raises, so a block left on the default home fails there instead
# of reading an empty table. Live, such a statement fails anyway: the stage 1 migration creates only those five.
GUARD = (os.environ.get("AGENTS_PG_GUARD") or "").strip().lower() in ("1", "true", "yes", "on")
# The selftest harness's Postgres run: one schema per SQLite file (config.DB_PATH), so a selftest that points
# DB_PATH at a fresh file gets fresh core tables, exactly as it does on SQLite. Never on a live box.
SCHEMA_PER_DB_PATH = False


class StageOneGuard(RuntimeError):
    """A statement reached Postgres that names a table stage 1 keeps on the volume."""


# ---------------------------------------------------------------------- SQL translation
_TOKEN = re.compile(r"""
    (?P<str>'(?:[^']|'')*'?)              # a quoted string ('' inside it is one quote)
  | (?P<qid>"(?:[^"]|"")*"?)              # a quoted identifier
  | (?P<lc>--[^\n]*)                      # a line comment
  | (?P<bc>/\*.*?(?:\*/|\Z))              # a block comment
  | (?P<word>[A-Za-z_][A-Za-z0-9_$]*)
  | (?P<ws>\s+)
  | (?P<op>\|\||::)
  | (?P<ch>.)
""", re.S | re.X)
_QUOTED = ("str", "qid", "lc", "bc")
# Words after FROM, JOIN, INTO, UPDATE or TABLE that are not a table: DO UPDATE SET, FOR UPDATE SKIP LOCKED, ...
_NOT_TABLE = frozenset({"set", "skip", "nowait", "of", "select", "only", "lateral", "values", "if", "not", "exists",
                        "stdin", "stdout"})
_TABLE_WORDS = frozenset({"from", "join", "into", "update", "table"})
# What may follow a LIKE pattern and still be part of it: then ESCAPE '' cannot be put after it.
_PATTERN_GOES_ON = frozenset({"||", "::", "escape", "collate"})


def _next(toks: list, i: int) -> int:
    """Index of the first token after i that is not whitespace or a comment, or -1."""
    i += 1
    while i < len(toks) and toks[i][0] in ("ws", "lc", "bc"):
        i += 1
    return i if i < len(toks) else -1


def _tables(toks: list) -> frozenset:
    names = set()
    for i, (kind, text) in enumerate(toks):
        if kind != "word" or text.lower() not in _TABLE_WORDS:
            continue
        j = _next(toks, i)
        while j >= 0 and toks[j][0] == "word" and toks[j][1].lower() in ("if", "not", "exists", "only"):
            j = _next(toks, j)
        if j < 0 or toks[j][0] not in ("word", "qid"):
            continue
        name = toks[j][1].strip('"').lower()
        k = _next(toks, j)
        if k >= 0 and toks[k] == ("ch", "."):            # schema.table: the table is the second word
            k2 = _next(toks, k)
            if k2 >= 0 and toks[k2][0] in ("word", "qid"):
                name, k = toks[k2][1].strip('"').lower(), _next(toks, k2)
        if name in _NOT_TABLE or name.startswith("pg_") or name == "information_schema":
            continue
        if text.lower() in ("from", "join") and k >= 0 and toks[k] == ("ch", "("):
            continue                                    # FROM generate_series(...): a function, not a table
        names.add(name)
    return frozenset(names)


@lru_cache(maxsize=4096)
def translate(sql: str) -> tuple[str, str, frozenset]:
    """(kind, the statement for psycopg, the tables it names). kind: "sql", "begin_immediate" or "noop".
    Cached: each distinct SQL string is read once per process."""
    if re.match(r"\s*PRAGMA\b", sql, re.I):
        return "noop", "", frozenset()
    if re.fullmatch(r"\s*BEGIN\s+IMMEDIATE\s*;?\s*", sql, re.I):
        return "begin_immediate", "BEGIN", frozenset()
    toks = [(m.lastgroup, m.group()) for m in _TOKEN.finditer(sql)]
    out: list[str] = []
    i = 0
    while i < len(toks):
        kind, text = toks[i]
        if kind in _QUOTED:
            out.append(text.replace("%", "%%"))
        elif kind == "ch" and text == "?":
            out.append("%s")
        elif kind == "ch" and text == "%":
            out.append("%%")
        elif kind == "word" and text.lower() == "like":
            out.append("ILIKE")
            j = _next(toks, i)
            if j >= 0 and (toks[j] == ("ch", "?") or toks[j][0] == "str"):
                k = _next(toks, j)
                after = toks[k][1].lower() if k >= 0 else ""
                if after not in _PATTERN_GOES_ON:
                    for kind2, text2 in toks[i + 1:j + 1]:
                        out.append("%s" if (kind2, text2) == ("ch", "?") else
                                   text2.replace("%", "%%") if kind2 in _QUOTED else text2)
                    out.append(" ESCAPE ''")
                    i = j + 1
                    continue
        else:
            out.append(text)
        i += 1
    return "sql", "".join(out), _tables(toks)


def check_guard(sql: str, tables: frozenset) -> None:
    other = sorted(tables - store.CORE_TABLES)
    if other:
        raise StageOneGuard("stage 1 keeps only %s in Postgres, and this statement names %s: open its block with "
                            "store._db() (the volume), or move that table first. Statement: %s" % (
                                ", ".join(sorted(store.CORE_TABLES)), ", ".join(other), " ".join(sql.split())[:200]))


def _value(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, str) and "\x00" in v:
        log.warning("dropped %d NUL byte(s) from a text value: Postgres text cannot hold one", v.count("\x00"))
        return v.replace("\x00", "")
    return v


def clean_params(params):
    if params is None:
        return ()
    if isinstance(params, dict):
        return {k: _value(v) for k, v in params.items()}
    return tuple(_value(v) for v in params)


# ---------------------------------------------------------------------- rows
class Row(tuple):
    """sqlite3.Row over a Postgres row: row[0], row["name"] (any case), keys(), dict(row)."""
    __slots__ = ()
    _names: tuple = ()
    _index: dict = {}

    def __getitem__(self, key):
        if isinstance(key, str):
            try:
                return tuple.__getitem__(self, self._index[key.lower()])
            except KeyError:
                raise IndexError("No item with that key") from None
        return tuple.__getitem__(self, key)

    def keys(self) -> list:
        return list(self._names)

    def __repr__(self) -> str:
        return "Row(%s)" % ", ".join("%s=%r" % (n, v) for n, v in zip(self._names, self))


_ROW_CLASSES: dict = {}


def _row_class(names: tuple):
    cls = _ROW_CLASSES.get(names)
    if cls is None:
        index: dict = {}
        for i, n in enumerate(names):
            index.setdefault(n.lower(), i)
        cls = type("Row", (Row,), {"__slots__": (), "_names": names, "_index": index})
        if len(_ROW_CLASSES) < 2048:
            _ROW_CLASSES[names] = cls
    return cls


def sqlite_row(cursor):
    """psycopg row factory: every row a Row."""
    names = tuple(d.name for d in (cursor.description or ()))
    cls = _row_class(names)
    return cls


class _NoRows:
    """What a statement that does nothing here returns (PRAGMA, executescript, BEGIN IMMEDIATE)."""
    rowcount = -1
    description = None

    def fetchone(self):
        return None

    def fetchall(self):
        return []

    def fetchmany(self, size=None):
        return []

    def __iter__(self):
        return iter(())


NO_ROWS = _NoRows()


# ---------------------------------------------------------------------- the connection
class PgConn:
    """A pooled psycopg connection with the sqlite3.Connection surface the store's call sites use."""
    is_postgres = True

    def __init__(self, conn, pool):
        self.conn, self.pool, self._used = conn, pool, False

    def _run(self, query: str, params):
        try:
            return self.conn.execute(query, params)
        except psycopg.OperationalError:
            if self._used or not self.conn.broken:
                raise
            # The pooled connection died while it sat idle (a pooler restart, an idle timeout). Nothing has run
            # on it in this block yet, so one fresh connection is tried, once.
            log.warning("the database connection had closed while idle; trying once on a fresh one")
            self.pool.putconn(self.conn)
            self.conn = self.pool.getconn()
            _prepare(self.conn)
            return self.conn.execute(query, params)
        finally:
            self._used = True

    def execute(self, sql: str, params=()):
        kind, query, tables = translate(sql)
        if GUARD:
            check_guard(sql, tables)
        if kind == "noop":
            return NO_ROWS
        if kind == "begin_immediate":
            self._run("BEGIN", ())
            self._run("SELECT pg_advisory_xact_lock(%s, %s)", WRITER_LOCK)
            return NO_ROWS
        return self._run(query, clean_params(params))

    def executemany(self, sql: str, seq):
        kind, query, tables = translate(sql)
        if GUARD:
            check_guard(sql, tables)
        if kind != "sql":
            raise ValueError("executemany takes one plain statement")
        cur = self.conn.cursor()
        cur.executemany(query, [clean_params(p) for p in seq])
        self._used = True
        return cur

    def executescript(self, script: str):
        """A no-op: the schema is applied by supabase/migrations, never by the app at run time."""
        return NO_ROWS

    def commit(self) -> None:
        self.conn.commit()

    def rollback(self) -> None:
        self.conn.rollback()

    def close(self) -> None:
        """The pool owns the connection; store._db gives it back."""

    @property
    def in_transaction(self) -> bool:
        return self.conn.info.transaction_status in (pq.TransactionStatus.INTRANS, pq.TransactionStatus.INERROR)

    def _settle(self, ok: bool) -> None:
        """End of a block. A transaction left open is rolled back, as closing a sqlite3 connection does."""
        if self.conn.closed or not self.in_transaction:
            return
        if ok:
            log.warning("a store block ended inside an open transaction; it was rolled back")
        try:
            self.conn.rollback()
        except psycopg.Error as exc:  # a broken connection: the pool discards it
            log.warning("rollback at the end of a block failed: %s", type(exc).__name__)


# ---------------------------------------------------------------------- the pool
_POOLS: dict = {}
_POOLS_LOCK = threading.Lock()


def _kwargs(url: str) -> dict:
    kw = {"autocommit": True, "prepare_threshold": None, "row_factory": sqlite_row}
    try:
        info = conninfo_to_dict(url)
    except psycopg.ProgrammingError:
        return kw
    host = str(info.get("host") or "")
    local = not host or host.startswith("/") or host in ("localhost", "127.0.0.1", "::1")
    # sslmode comes from the URL (Supabase's says require). A remote host with none named gets require, never
    # libpq's "prefer", which would carry on in plain text if TLS failed.
    if not info.get("sslmode") and not local:
        kw["sslmode"] = "require"
    return kw


def pool() -> ConnectionPool:
    url = config.DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    with _POOLS_LOCK:
        p = _POOLS.get(url)
        if p is None:
            p = ConnectionPool(url, min_size=1, max_size=max(1, int(config.DB_POOL_MAX)), kwargs=_kwargs(url),
                               name="siftstack", timeout=30.0, open=True)
            _POOLS[url] = p
    return p


def close_pools() -> None:
    with _POOLS_LOCK:
        pools = list(_POOLS.values())
        _POOLS.clear()
    for p in pools:
        try:
            p.close()
        except Exception:  # noqa: BLE001  (closing at exit never raises)
            pass


@contextmanager
def connection():
    """One connection from the pool for one store block, given back at the end."""
    p = pool()
    conn = p.getconn()
    pc = PgConn(conn, p)
    try:
        _prepare(conn)
        yield pc
    except BaseException:
        pc._settle(ok=False)
        raise
    else:
        pc._settle(ok=True)
    finally:
        p.putconn(pc.conn)


# ---------------------------------------------------------------------- the selftest's Postgres run
_MADE: set = set()
_MADE_LOCK = threading.Lock()


def migration_sql(schema: str = "siftstack") -> str:
    """Every migration under supabase/migrations, in order, aimed at `schema`."""
    folder = config.ROOT / "supabase" / "migrations"
    text = "\n".join(f.read_text(encoding="utf-8") for f in sorted(folder.glob("*.sql")))
    return text if schema == "siftstack" else re.sub(r"\bsiftstack\b", schema, text)


def test_schema() -> str:
    return "t_" + hashlib.sha1(str(config.DB_PATH).encode("utf-8")).hexdigest()[:16]


def apply_migrations(conn, schema: str = "siftstack") -> None:
    """Run the migrations on a raw psycopg connection. No parameters: the script goes over as written, so a %
    in it means itself, and several statements run in one call."""
    conn.execute(migration_sql(schema))


def _prepare(conn) -> None:
    if not SCHEMA_PER_DB_PATH:
        return
    schema = test_schema()
    with _MADE_LOCK:
        if schema not in _MADE:
            apply_migrations(conn, schema)
            _MADE.add(schema)
    conn.execute("SET search_path TO %s" % schema)


def drop_test_schemas(url: str = "") -> int:
    """Drop every schema this process made for a test run (SCHEMA_PER_DB_PATH), on `url` or DATABASE_URL.
    The number dropped."""
    url = url or config.DATABASE_URL
    with _MADE_LOCK:
        names = sorted(_MADE)
        if not names or not url:
            return 0
        _MADE.clear()
    with psycopg.connect(url, **_kwargs(url)) as conn:
        for name in names:
            conn.execute("DROP SCHEMA IF EXISTS %s CASCADE" % name)
    return len(names)
