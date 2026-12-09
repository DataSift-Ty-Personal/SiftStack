"""Stage 1 of the Supabase move: the five core tables from the SQLite file on the volume into Postgres,
and back again if it has to be undone. The runbook is docs/supabase-cutover.md; run this ON THE BOX, so the
file and the personal data in it never leave Fly.

    python -m agents.cutover backup   [--commit]   online copy of /data/agents.db to /data/agents.cutover.db
    python -m agents.cutover load     [--commit]   the copy into Postgres (COPY), sequences, high-water marks
    python -m agents.cutover catchup  [--commit]   what reached the file after the copy (the brain runs this
                                                   itself at the boot after the flip, once)
    python -m agents.cutover verify                rows, spend per day and open tasks on both sides
    python -m agents.cutover rollback [--commit]   Postgres rows newer than the marks back into the file
    python -m agents.cutover rollback --offline [--commit]   Postgres unreachable: only the names come back

Every command is a dry run unless --commit is given: it says what it would do and writes nothing.
Postgres is DATABASE_URL: the brain's own after the flip; before it, the command asks for the URL without
showing it (or reads it from the environment). The URL is never printed.

The marks (max id of tasks, events and spend; latest `at` of kv and seen in the copy) and the catch-up flag
are kept in Postgres kv (cutover:marks, cutover:catchup). After the catch-up the moved tables are renamed
in the file (moved_tasks, ...), so a block that still reads the file fails loudly instead of reading old rows.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import socket
import sqlite3
import sys
from pathlib import Path

from . import config, store

log = logging.getLogger("agents.cutover")

# Column, kind (int, float, text), as supabase/migrations/0001_siftstack_core.sql declares them.
COLUMNS = {
    "events": [("id", "int"), ("received", "text"), ("source", "text"), ("route", "text"), ("payload", "text")],
    "tasks": [("id", "int"), ("created", "text"), ("agent", "text"), ("workflow", "text"), ("record_uuid", "text"),
              ("subject", "text"), ("status", "text"), ("attempts", "int"), ("started", "text"), ("finished", "text"),
              ("result", "text"), ("error", "text"), ("event_id", "int"), ("thread_id", "text"), ("parent_id", "int"),
              ("hop", "int"), ("source", "text"), ("mode", "text"), ("payload", "text"), ("slack_channel", "text"),
              ("slack_thread", "text"), ("session_id", "text"), ("question", "text"), ("not_before", "text"),
              ("claimed_by", "text")],
    "spend": [("id", "int"), ("at", "text"), ("day", "text"), ("task_id", "int"), ("usd", "float"), ("what", "text")],
    "seen": [("key", "text"), ("at", "text")],
    "kv": [("key", "text"), ("value", "text"), ("at", "text")],
}
KEY = {"events": "id", "tasks": "id", "spend": "id", "seen": "key", "kv": "key"}
ORDER = ("events", "tasks", "spend", "seen", "kv")
SEQUENCED = ("events", "tasks", "spend")
# Task states a row can still leave: a task in one of these at the copy may have changed since.
MUTABLE = ("queued", "running", "waiting", "answered")
MOVED = "moved_%s"
MARKS_KEY, DONE_KEY = "cutover:marks", "cutover:catchup"
# Rows the load leaves behind: an earlier attempt's own keys (a file rolled back once carries them), and keys
# SQLite let be NULL that Postgres cannot hold (kv_get never finds one: key=? does not match NULL).
_NOT_OURS = {"kv": " WHERE key IS NOT NULL AND substr(key, 1, 8) != 'cutover:'", "seen": " WHERE key IS NOT NULL"}


class CutoverError(RuntimeError):
    pass


# ---------------------------------------------------------------------- values
def _coerce(kind: str, v, where: str):
    """A SQLite value as the Postgres column wants it. SQLite keeps any type in any column; Postgres does not."""
    if v is None:
        return None
    if kind == "int":
        if isinstance(v, bool):
            return int(v)
        if isinstance(v, int):
            return v
        if isinstance(v, float) and v.is_integer():
            return int(v)
        s = (v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)).strip()
        if not s:
            return None
        try:
            return int(float(s)) if "." in s else int(s)
        except ValueError:
            raise CutoverError("%s holds %r where a whole number belongs" % (where, s[:40])) from None
    if kind == "float":
        if isinstance(v, (int, float)):
            return float(v)
        s = (v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)).strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            raise CutoverError("%s holds %r where an amount belongs" % (where, s[:40])) from None
    s = v.decode("utf-8", "replace") if isinstance(v, bytes) else (v if isinstance(v, str) else str(v))
    return s.replace("\x00", "") if "\x00" in s else s


def _ours(table: str, row: dict) -> bool:
    """This tool's own kv rows (the marks, the catch-up flag): they belong to Postgres and never travel."""
    return table == "kv" and str(row.get("key") or "").startswith("cutover:")


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) or isinstance(b, float):
        try:
            return abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            return False
    return str(a) == str(b)


# ---------------------------------------------------------------------- the two sides
def open_file(path: Path, readonly: bool = False) -> sqlite3.Connection:
    if not path.is_file():
        raise CutoverError("no SQLite file at %s" % path)
    c = sqlite3.connect((path.resolve().as_uri() + "?mode=ro") if readonly else str(path), timeout=30,
                        isolation_level=None, uri=readonly)
    c.row_factory = sqlite3.Row
    return c


def file_tables(c: sqlite3.Connection) -> dict:
    """table -> its name in the file now: the original, or moved_<table> after a catch-up. Absent: neither."""
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {t: (t if t in have else MOVED % t if MOVED % t in have else "") for t in ORDER}


def _file_cols(c, name: str) -> set:
    return {r[1] for r in c.execute('PRAGMA table_info("%s")' % name)}


def _rows(c, table: str, name: str, where: str = "", args: tuple = (), cols: list | None = None) -> list[dict]:
    cols = cols or [n for n, _ in COLUMNS[table]]
    q = "SELECT %s FROM %s%s ORDER BY %s" % (", ".join(cols), name, (" WHERE " + where) if where else "", KEY[table])
    return [dict(zip(cols, tuple(r))) for r in c.execute(q, args).fetchall()]


def _rows_by_key(c, table: str, name: str, keys: list, cols: list) -> dict:
    out = {}
    k = KEY[table]
    for i in range(0, len(keys), 500):
        chunk = keys[i:i + 500]
        for r in _rows(c, table, name, "%s IN (%s)" % (k, ",".join("?" * len(chunk))), tuple(chunk), cols):
            out[r[k]] = r
    return out


def _common_cols(table: str, file_cols: set) -> list:
    """The Postgres columns the file also has (an old file may lack claimed_by: it then goes in as its default)."""
    return [n for n, _ in COLUMNS[table] if n in file_cols]


def _pg_counts(c) -> dict:
    return {t: int(c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]) for t in ORDER}


def read_marks() -> dict:
    raw = store.kv_get(MARKS_KEY)
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _machine() -> list[str]:
    """This box, every way it can be named: the Fly machine id (when the environment carries it) and the
    hostname (a Fly machine's is its id), so an ssh session and the brain on one machine always agree."""
    return sorted({n for n in ((os.environ.get("FLY_MACHINE_ID") or "").strip(), socket.gethostname()) if n})


def _need_postgres() -> None:
    if store._use_sqlite():
        raise CutoverError("Postgres is not configured here: export DATABASE_URL first (and unset AGENTS_SQLITE)")


# ---------------------------------------------------------------------- backup (step 6)
def backup(src: Path, dst: Path, commit: bool) -> str:
    """An online copy of the live file (sqlite3's backup API: a consistent snapshot while the brain writes)."""
    if not src.is_file():
        raise CutoverError("no SQLite file at %s" % src)
    if not commit:
        return "would copy %s (%.1f MB) to %s%s" % (src, src.stat().st_size / 1e6, dst,
                                                     " (replacing the copy there)" if dst.exists() else "")
    s = sqlite3.connect(str(src), timeout=30)
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    return "copied %s to %s (%.1f MB)" % (src, dst, dst.stat().st_size / 1e6)


# ---------------------------------------------------------------------- load (step 6)
def load(copy: Path, commit: bool) -> str:
    """The five tables from the copy into empty Postgres tables with COPY, then each identity sequence past
    the largest id, then the high-water marks. One transaction: a failure leaves Postgres empty."""
    f = open_file(copy, readonly=True)
    try:
        names = file_tables(f)
        missing = [t for t in ORDER if names[t] != t]
        if missing:
            raise CutoverError("the copy has no %s table (moved already?)" % ", ".join(missing))
        cols = {t: _common_cols(t, _file_cols(f, t)) for t in ORDER}
        n, marks = {}, {}
        for t in ORDER:
            last = "MAX(id)" if t in SEQUENCED else "MAX(COALESCE(at, ''))"
            row = f.execute("SELECT COUNT(*), %s FROM %s%s" % (last, t, _NOT_OURS.get(t, ""))).fetchone()
            n[t], marks[t] = int(row[0]), (int(row[1] or 0) if t in SEQUENCED else (row[1] or ""))
        marks["at"], marks["copy"], marks["machine"] = store.now(), copy.name, _machine()
        counts = ", ".join("%s %d" % (t, n[t]) for t in ORDER)
        shown = json.dumps({k: marks[k] for k in ORDER})
        if store._use_sqlite():
            return "dry run: the copy holds %s; marks %s. Postgres is not configured here (export DATABASE_URL)." % (
                counts, shown)
        with store._LOCK, store._db(store.CORE) as c:
            full = {t: k for t, k in _pg_counts(c).items() if k}
            if full:
                raise CutoverError("Postgres already holds rows (%s): load runs once, into empty tables. Check with "
                                   "verify; to load again, empty the five tables as the admin first" % (
                                       ", ".join("%s %d" % kv for kv in full.items())))
            if not commit:
                return "dry run: would copy %s into Postgres; marks %s" % (counts, shown)
            nul = 0
            c.execute("BEGIN")
            try:
                raw = c.conn.cursor()
                for t in ORDER:
                    kinds = dict(COLUMNS[t])
                    # Streamed: the webhook log alone can be hundreds of megabytes, more than the box should hold.
                    rows = f.execute("SELECT %s FROM %s%s ORDER BY %s" % (", ".join(cols[t]), t, _NOT_OURS.get(t, ""),
                                                                          KEY[t]))
                    with raw.copy("COPY %s (%s) FROM STDIN" % (t, ", ".join(cols[t]))) as cp:
                        for r in rows:
                            r = dict(zip(cols[t], tuple(r)))
                            nul += sum(isinstance(v, str) and "\x00" in v for v in r.values())
                            cp.write_row([_coerce(kinds[col], r[col], "%s.%s %s" % (t, col, r[KEY[t]]))
                                          for col in cols[t]])
                for t in SEQUENCED:
                    c.execute("SELECT setval(pg_get_serial_sequence('%s', 'id'), COALESCE((SELECT MAX(id) FROM %s), 0) "
                              "+ 1, false)" % (t, t))
                c.execute("INSERT INTO kv (key, value, at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                          "value=excluded.value, at=excluded.at", (MARKS_KEY, json.dumps(marks), store.now()))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
            after = _pg_counts(c)
    finally:
        f.close()
    if nul:
        log.warning("%d value(s) carried NUL bytes; they were dropped (Postgres text cannot hold one)", nul)
    return "loaded %s; Postgres now holds %s; marks %s" % (
        counts, ", ".join("%s %d" % (t, after[t]) for t in ORDER), shown)


# ---------------------------------------------------------------------- the delta, either way
def _delta(src, src_names: dict, dst, dst_names: dict, marks: dict, cols: dict) -> dict:
    """table -> rows the source has that the destination lacks or holds differently, since the marks.
    events and spend are never changed after they are written: what is above the mark. tasks: above the
    mark, plus every task still open on either side at the mark whose row differs. kv and seen: rows
    stamped at or after the mark (kv_set stamps every write)."""
    out = {}
    for t in ("events", "spend"):
        out[t] = _rows(src, t, src_names[t], "id>?", (int(marks.get(t) or 0),), cols[t])
    m = int(marks.get("tasks") or 0)
    tc = cols["tasks"]
    new = _rows(src, "tasks", src_names["tasks"], "id>?", (m,), tc)
    marks_q = "id<=? AND status IN (%s)" % ",".join("?" * len(MUTABLE))
    ids = {r["id"] for r in _rows(src, "tasks", src_names["tasks"], marks_q, (m,) + MUTABLE, ["id"])}
    ids |= {r["id"] for r in _rows(dst, "tasks", dst_names["tasks"], marks_q, (m,) + MUTABLE, ["id"])}
    ids = sorted(ids)
    there = _rows_by_key(dst, "tasks", dst_names["tasks"], ids, tc)
    changed = [r for r in _rows_by_key(src, "tasks", src_names["tasks"], ids, tc).values()
               if r["id"] not in there or not all(_same(r[c], there[r["id"]][c]) for c in tc)]
    out["tasks"] = new + changed
    for t in ("kv", "seen"):
        rows = [r for r in _rows(src, t, src_names[t], "at>=?", (marks.get(t) or "",), cols[t])
                if r["key"] is not None and not _ours(t, r)]
        there = _rows_by_key(dst, t, dst_names[t], [r["key"] for r in rows], cols[t])
        out[t] = [r for r in rows if r["key"] not in there or not all(_same(r[c], there[r["key"]][c]) for c in cols[t])]
    return out


def _apply(c, names: dict, delta: dict, cols: dict, coerce: bool) -> None:
    """Write the delta inside the caller's transaction: insert what is new, overwrite what changed."""
    for t in ORDER:
        rows = delta.get(t) or []
        if not rows:
            continue
        tc, k = cols[t], KEY[t]
        kinds = dict(COLUMNS[t])
        if t in ("events", "spend", "seen"):
            tail = "ON CONFLICT (%s) DO NOTHING" % k
        else:
            tail = "ON CONFLICT (%s) DO UPDATE SET %s" % (k, ", ".join("%s=excluded.%s" % (x, x) for x in tc if x != k))
        sql = "INSERT INTO %s (%s) VALUES (%s) %s" % (names[t], ", ".join(tc), ",".join("?" * len(tc)), tail)
        c.executemany(sql, [tuple(_coerce(kinds[x], r[x], "%s.%s %s" % (t, x, r[k])) if coerce else r[x] for x in tc)
                            for r in rows])


def _cols_both(f, names: dict) -> dict:
    return {t: _common_cols(t, _file_cols(f, names[t])) for t in ORDER}


def _rename(f: sqlite3.Connection, back: bool = False) -> list[str]:
    """Every core table not yet renamed, renamed: all of them in one transaction (or the caller's)."""
    names = file_tables(f)
    own = not f.in_transaction
    if own:
        f.execute("BEGIN IMMEDIATE")
    done = []
    try:
        for t in ORDER:
            old, new = (MOVED % t, t) if back else (t, MOVED % t)
            if names[t] == old:
                f.execute('ALTER TABLE "%s" RENAME TO "%s"' % (old, new))
                done.append(new)
    except BaseException:
        if own:
            f.execute("ROLLBACK")
        raise
    if own:
        f.execute("COMMIT")
    return done


# ---------------------------------------------------------------------- catch-up (step 8)
def catchup(path: Path, commit: bool) -> str:
    """Rows that reached the file after the copy, into Postgres; then the moved tables renamed in the file.
    Runs once: the flag cutover:catchup in Postgres says it has."""
    _need_postgres()
    marks = read_marks()
    if not marks:
        return "nothing to catch up: no load is recorded in Postgres (cutover:marks)"
    f = open_file(path)
    try:
        names = file_tables(f)
        if store.kv_get(DONE_KEY):
            moved = _rename(f) if commit else []
            return "the catch-up already ran (%s)%s" % (store.kv_get(DONE_KEY), "; renamed " + ", ".join(moved) if moved else "")
        if any(names[t] != t for t in ORDER):
            raise CutoverError("the file's tables are not all in place (%s): the catch-up cannot read them" % (
                ", ".join("%s=%s" % (t, names[t] or "absent") for t in ORDER)))
        cols = _cols_both(f, names)
        with store._LOCK, store._db(store.CORE) as c:
            delta = _delta(f, names, c, {t: t for t in ORDER}, marks, cols)
            said = ", ".join("%s %d" % (t, len(delta[t])) for t in ORDER)
            if not commit:
                return "dry run: would copy %s into Postgres, then rename the file's tables" % said
            c.execute("BEGIN")
            try:
                _apply(c, {t: t for t in ORDER}, delta, cols, coerce=True)
                for t in SEQUENCED:
                    c.execute("SELECT setval(pg_get_serial_sequence('%s', 'id'), GREATEST(COALESCE((SELECT MAX(id) FROM %s), "
                              "0) + 1, nextval(pg_get_serial_sequence('%s', 'id'))), false)" % (t, t, t))
                c.execute("INSERT INTO kv (key, value, at) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET "
                          "value=excluded.value, at=excluded.at", (DONE_KEY, store.now() + " " + said, store.now()))
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
        moved = _rename(f)
    finally:
        f.close()
    return "caught up %s; renamed %s in %s" % (said, ", ".join(moved), path)


def catch_up_at_boot() -> str:
    """The brain's boot (brain._startup), before the workers and the clock. Nothing on SQLite, nothing once
    the flag is set; otherwise the catch-up, which raises rather than start a brain on half a queue."""
    if store._use_sqlite():
        return ""
    marks = read_marks()
    if not marks:
        return ""
    loaded_on = marks.get("machine") or []
    if loaded_on and not set(loaded_on) & set(_machine()):
        # Only the box whose file was copied holds what reached it during the pause. Another process on the
        # same database (a second machine, a workstation) never reads its own file into the queue, and does
        # not start on a queue still missing those rows either.
        if store.kv_get(DONE_KEY):
            return ""
        raise RuntimeError("the cutover catch-up has not run: it belongs to %s, whose file was copied. Boot that "
                           "machine, or run python -m agents.cutover catchup --commit there" % ", ".join(loaded_on))
    if store.kv_get(DONE_KEY):
        if config.DB_PATH.is_file():
            f = open_file(config.DB_PATH)
            try:
                names = file_tables(f)
                moved = _rename(f) if any(names[t] == t for t in ORDER) else []
            finally:
                f.close()
            if moved:
                return "cutover: renamed %s in the SQLite file (the catch-up had run)" % ", ".join(moved)
        return ""
    return "cutover: " + catchup(config.DB_PATH, commit=True)


# ---------------------------------------------------------------------- verify (step 9)
def verify(path: Path) -> tuple[bool, list[str]]:
    """Both sides, up to the marks where Postgres has moved on: rows per table, spend per day, tasks by status."""
    _need_postgres()
    marks = read_marks()
    lines, ok = [], True
    f = open_file(path, readonly=True)
    try:
        names = file_tables(f)
        with store._LOCK, store._db(store.CORE) as c:
            for t in ORDER:
                if not names[t]:
                    lines.append("%s: not in the file" % t)
                    ok = False
                    continue
                fn = int(f.execute("SELECT COUNT(*) FROM %s" % names[t]).fetchone()[0])
                pn = int(c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0])
                if t in SEQUENCED and marks:
                    m = int(marks.get(t) or 0)
                    fm = int(f.execute("SELECT COUNT(*) FROM %s WHERE id<=?" % names[t], (m,)).fetchone()[0])
                    pm = int(c.execute("SELECT COUNT(*) FROM %s WHERE id<=?" % t, (m,)).fetchone()[0])
                    good = fm == pm
                    lines.append("%s: file %d, postgres %d; up to the mark (id %d) %d and %d %s" % (
                        t, fn, pn, m, fm, pm, "match" if good else "DIFFER"))
                else:
                    good = pn >= fn
                    lines.append("%s: file %d, postgres %d %s" % (t, fn, pn, "ok" if good else "FEWER IN POSTGRES"))
                ok = ok and good
            if names["spend"]:
                m = int(marks.get("spend") or 0) if marks else 10 ** 18
                q = "SELECT day, ROUND(SUM(usd), 4), COUNT(*) FROM %s WHERE id<=? GROUP BY day ORDER BY day DESC LIMIT 14"
                fs = {r[0]: (float(r[1] or 0), r[2]) for r in f.execute(q % names["spend"], (m,)).fetchall()}
                ps = {r[0]: (float(r[1] or 0), r[2]) for r in c.execute(
                    "SELECT day, ROUND(CAST(SUM(usd) AS numeric), 4), COUNT(*) FROM spend WHERE id<=? GROUP BY day "
                    "ORDER BY day DESC LIMIT 14", (m,)).fetchall()}
                bad = [d for d in fs if d not in ps or abs(fs[d][0] - ps[d][0]) > 1e-6 or fs[d][1] != ps[d][1]]
                lines.append("spend per day (last 14 days, up to the mark): %s" % (
                    "match" if not bad else "DIFFER on " + ", ".join(sorted(bad))))
                ok = ok and not bad
            if names["tasks"]:
                q = "SELECT status, COUNT(*) FROM %s GROUP BY status"
                fst = dict(f.execute(q % names["tasks"]).fetchall())
                pst = {r[0]: r[1] for r in c.execute(q % "tasks").fetchall()}
                lines.append("tasks by status: file %s; postgres %s" % (json.dumps(fst, sort_keys=True),
                                                                       json.dumps(pst, sort_keys=True)))
                lines.append("open in postgres now: %s" % json.dumps({k: pst.get(k, 0) for k in ("queued", "running", "waiting")}))
    finally:
        f.close()
    lines.append("marks %s; catch-up %s" % (json.dumps({k: marks.get(k) for k in ORDER}) if marks else "none",
                                            store.kv_get(DONE_KEY) or "not run"))
    return ok, lines


# ---------------------------------------------------------------------- rollback
def rollback(path: Path, commit: bool, offline: bool = False) -> str:
    """Back to the file: what Postgres gained after the marks is written into the file's (moved) tables,
    then they take their names back. Then unset DATABASE_URL and restart (docs/supabase-cutover.md).
    offline: Postgres cannot be reached, so only the names come back, and what it gained is not copied."""
    if offline:
        f = open_file(path)
        try:
            back = [t for t, n in file_tables(f).items() if n == MOVED % t]
            if not back:
                return "nothing to rename: the file's tables already have their names"
            if not commit:
                return ("dry run: would give %s their names back, WITHOUT the rows Postgres gained since the flip"
                        % ", ".join(back))
            f.execute("BEGIN IMMEDIATE")
            try:
                moved = _rename(f, back=True)
                f.execute("COMMIT")
            except BaseException:
                f.execute("ROLLBACK")
                raise
        finally:
            f.close()
        return ("renamed back %s in %s. Rows Postgres gained since the flip were NOT copied; copy them later with "
                "rollback (online) once it answers, before anything else writes. Now unset DATABASE_URL and restart."
                % (", ".join(moved), path))
    _need_postgres()
    marks = read_marks()
    if not marks:
        raise CutoverError("no marks in Postgres: nothing was loaded by this tool, so there is nothing to roll back")
    f = open_file(path)
    try:
        names = file_tables(f)
        if any(not names[t] for t in ORDER):
            raise CutoverError("the file lacks %s" % ", ".join(t for t in ORDER if not names[t]))
        if not any(names[t] == MOVED % t for t in ORDER):
            # Either the flip never happened here, or a rollback already gave the names back and a brain on
            # SQLite may be writing again: copying Postgres in now could overwrite its newer rows.
            raise CutoverError("the file's tables already have their own names (no catch-up here, or a rollback "
                               "already ran); nothing done")
        cols = _cols_both(f, names)
        with store._LOCK, store._db(store.CORE) as c:
            delta = _delta(c, {t: t for t in ORDER}, f, names, marks, cols)
        said = ", ".join("%s %d" % (t, len(delta[t])) for t in ORDER)
        if not commit:
            return "dry run: would copy %s from Postgres into the file, then give the file's tables their names back" % said
        f.execute("BEGIN IMMEDIATE")
        try:
            _apply(f, names, delta, cols, coerce=False)
            moved = _rename(f, back=True)
            f.execute("COMMIT")
        except BaseException:
            f.execute("ROLLBACK")
            raise
    finally:
        f.close()
    return "copied %s back into %s; renamed back %s. Now unset DATABASE_URL and restart the brain." % (
        said, path, ", ".join(moved))


# ---------------------------------------------------------------------- command line
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m agents.cutover", description=__doc__.split("\n\n")[0])
    ap.add_argument("cmd", choices=["backup", "load", "catchup", "verify", "rollback"])
    ap.add_argument("--commit", action="store_true", help="do it (every command is a dry run without this)")
    ap.add_argument("--file", default="", help="the live SQLite file (default: config.DB_PATH)")
    ap.add_argument("--copy", default="", help="the online copy (default: agents.cutover.db beside the file)")
    ap.add_argument("--offline", action="store_true",
                    help="rollback only: Postgres is unreachable, so rename the tables back without copying its rows")
    a = ap.parse_args(argv)
    live = Path(a.file) if a.file else config.DB_PATH
    copy = Path(a.copy) if a.copy else live.with_name("agents.cutover.db")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if a.cmd != "backup" and not a.offline and not config.DATABASE_URL and sys.stdin.isatty():
        # Before the flip the box has no DATABASE_URL: it is asked for here, not echoed and not left in a
        # shell's history, and it lives only as long as this command.
        import getpass
        config.DATABASE_URL = getpass.getpass("DATABASE_URL (not shown; Enter for none): ").strip()
    try:
        if a.cmd == "backup":
            print(backup(live, copy, a.commit))
        elif a.cmd == "load":
            print(load(copy, a.commit))
        elif a.cmd == "catchup":
            print(catchup(live, a.commit))
        elif a.cmd == "rollback":
            print(rollback(live, a.commit, a.offline))
        else:
            ok, lines = verify(live)
            print("\n".join(lines))
            print("verify: %s" % ("ok" if ok else "PROBLEMS above"))
            return 0 if ok else 1
    except CutoverError as exc:
        print("refused: %s" % exc)
        return 2
    except Exception as exc:  # noqa: BLE001  (said without the URL: a driver error can quote what it was given)
        print("failed: %s: %s" % (type(exc).__name__, _scrub(str(exc))))
        return 1
    return 0


def _scrub(text: str) -> str:
    url = config.DATABASE_URL
    if not url:
        return text
    from urllib.parse import urlsplit
    try:
        secret = urlsplit(url).password or ""
    except ValueError:
        secret = ""
    text = text.replace(url, "<DATABASE_URL>")
    return text.replace(secret, "***") if secret else text


if __name__ == "__main__":
    sys.exit(main())
