#!/usr/bin/env python3
"""Set up the Supabase side of stage 1 (docs/supabase-cutover.md): the schema, the five core tables and the
role the brain logs in as.

    SUPABASE_ADMIN_URL=... python tools/supabase_setup.py              # dry run: what it would do
    SUPABASE_ADMIN_URL=... python tools/supabase_setup.py --commit     # do it (asks for the app's password)
    SUPABASE_ADMIN_URL=... python tools/supabase_setup.py --check      # only report what the role can do

SUPABASE_ADMIN_URL is the admin connection (the postgres user, session pooler, port 5432). It is read from
the environment and never printed, and neither is the password. The app role's password comes from
SIFTSTACK_APP_PASSWORD, or a prompt that does not echo; it is sent as a SCRAM verifier made on this machine,
so the server and its logs never see it in clear.

What --commit does, every step re-runnable:
  1. applies supabase/migrations/*.sql in order (schema siftstack, the five tables, RLS on, no policies);
  2. creates siftstack_app (LOGIN, no other powers) or sets its password, search_path siftstack;
  3. grants it USAGE on the schema, SELECT, INSERT and UPDATE on the five tables, and USAGE, SELECT and
     UPDATE on their three id sequences (the cutover moves them past the copied ids). No DELETE, no
     TRUNCATE, no DDL;
  4. RLS: the tables have RLS on and no policies, so siftstack_app gets BYPASSRLS. If Supabase refuses
     that attribute, run again with --rls-policy: one policy per table for siftstack_app alone instead;
  5. revokes everything on the schema from PUBLIC, anon and authenticated (the Data API's roles);
  6. prints the check (--check).
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA, ROLE = "siftstack", "siftstack_app"
TABLES = ("events", "tasks", "spend", "seen", "kv")
SEQUENCED = ("events", "tasks", "spend")
API_ROLES = ("anon", "authenticated")
POLICY = "siftstack_app_only"


def migrations() -> list[Path]:
    return sorted((ROOT / "supabase" / "migrations").glob("*.sql"))


def admin_url() -> str:
    url = (os.environ.get("SUPABASE_ADMIN_URL") or "").strip()
    if not url:
        raise SystemExit("SUPABASE_ADMIN_URL is not set (the admin connection string; it is never printed)")
    return url


def app_password() -> str:
    pw = os.environ.get("SIFTSTACK_APP_PASSWORD") or ""
    if not pw and sys.stdin.isatty():
        pw = getpass.getpass("password for %s (not echoed): " % ROLE)
        if pw != getpass.getpass("again: "):
            raise SystemExit("the two passwords differ")
    return pw


def _exists(conn, query: str, args: tuple) -> bool:
    return conn.execute(query, args).fetchone() is not None


def plan(conn, new_password: bool, rls_policy: bool) -> list[tuple[str, object]]:
    """[(what it says, the statement)], in order. The password is never part of what it says."""
    from psycopg import sql

    steps: list[tuple[str, object]] = []
    for f in migrations():
        steps.append(("apply %s" % f.relative_to(ROOT).as_posix(), ("migration", f)))
    role = sql.Identifier(ROLE)
    have_role = _exists(conn, "select 1 from pg_roles where rolname = %s", (ROLE,))
    if not have_role:
        steps.append(("create role %s (login, no other powers)" % ROLE, ("create_role", None)))
    elif new_password:
        steps.append(("set a new password for %s" % ROLE, ("password", None)))
    steps.append(("search_path of %s is %s" % (ROLE, SCHEMA),
                  sql.SQL("alter role {} set search_path = {}").format(role, sql.Identifier(SCHEMA))))
    steps.append(("%s may use schema %s" % (ROLE, SCHEMA),
                  sql.SQL("grant usage on schema {} to {}").format(sql.Identifier(SCHEMA), role)))
    tables = sql.SQL(", ").join(sql.Identifier(SCHEMA, t) for t in TABLES)
    steps.append(("%s may select, insert and update %s" % (ROLE, ", ".join(TABLES)),
                  sql.SQL("grant select, insert, update on {} to {}").format(tables, role)))
    steps.append(("%s may not delete, truncate or anything else on them" % ROLE,
                  sql.SQL("revoke delete, truncate, references, trigger on {} from {}").format(tables, role)))
    for t in SEQUENCED:
        steps.append(("%s may move the %s id sequence (the cutover sets it past the copied ids)" % (ROLE, t),
                      ("sequence", t)))
    if rls_policy:
        steps.append(("%s does not bypass RLS" % ROLE, sql.SQL("alter role {} nobypassrls").format(role)))
        for t in TABLES:
            steps.append(("policy on %s: %s alone, every row" % (t, ROLE), ("policy", t)))
    else:
        steps.append(("%s bypasses RLS (the tables have RLS on and no policies)" % ROLE,
                      sql.SQL("alter role {} bypassrls").format(role)))
    grantees = [sql.SQL("public")] + [sql.Identifier(r) for r in API_ROLES
                                      if _exists(conn, "select 1 from pg_roles where rolname = %s", (r,))]
    who = sql.SQL(", ").join(grantees)
    names = ", ".join(["PUBLIC"] + [r for r in API_ROLES if _exists(conn, "select 1 from pg_roles where rolname = %s", (r,))])
    steps.append(("%s get nothing on schema %s" % (names, SCHEMA),
                  sql.SQL("revoke all on schema {} from {}").format(sql.Identifier(SCHEMA), who)))
    steps.append(("%s get nothing on its tables" % names,
                  sql.SQL("revoke all on all tables in schema {} from {}").format(sql.Identifier(SCHEMA), who)))
    steps.append(("%s get nothing on its sequences" % names,
                  sql.SQL("revoke all on all sequences in schema {} from {}").format(sql.Identifier(SCHEMA), who)))
    return steps


def run(conn, steps, password: str) -> None:
    from psycopg import sql

    role = sql.Identifier(ROLE)
    for said, step in steps:
        print("  %s" % said)
        if isinstance(step, tuple):
            kind, arg = step
            if kind == "migration":
                conn.execute(arg.read_text(encoding="utf-8"))
            elif kind in ("create_role", "password"):
                verifier = conn.pgconn.encrypt_password(password.encode("utf-8"), ROLE.encode("utf-8")).decode("ascii")
                stmt = ("create role {} with login nosuperuser nocreatedb nocreaterole noinherit noreplication "
                        "password {}" if kind == "create_role" else "alter role {} with login password {}")
                conn.execute(sql.SQL(stmt).format(role, sql.Literal(verifier)))
            elif kind == "sequence":
                seq = conn.execute("select pg_get_serial_sequence(%s, 'id')", ("%s.%s" % (SCHEMA, arg),)).fetchone()[0]
                schema, name = seq.split(".", 1)
                conn.execute(sql.SQL("grant usage, select, update on sequence {} to {}").format(
                    sql.Identifier(schema.strip('"'), name.strip('"')), role))
            elif kind == "policy":
                if not _exists(conn, "select 1 from pg_policies where schemaname = %s and tablename = %s and "
                                     "policyname = %s", (SCHEMA, arg, POLICY)):
                    conn.execute(sql.SQL("create policy {} on {} for all to {} using (true) with check (true)").format(
                        sql.Identifier(POLICY), sql.Identifier(SCHEMA, arg), role))
        else:
            conn.execute(step)


def check(conn) -> tuple[bool, list[str]]:
    """What siftstack_app, PUBLIC and the Data API roles can do here. (ok, lines)"""
    lines, ok = [], True
    role = conn.execute("select rolcanlogin, rolsuper, rolcreaterole, rolcreatedb, rolbypassrls, rolconfig "
                        "from pg_roles where rolname = %s", (ROLE,)).fetchone()
    if not role:
        return False, ["no role %s" % ROLE]
    login, superuser, createrole, createdb, bypass, conf = role
    path_ok = any(c.replace(" ", "") in ("search_path=%s" % SCHEMA, 'search_path="%s"' % SCHEMA) for c in (conf or []))
    lines.append("%s: login %s, superuser %s, createrole %s, createdb %s, bypassrls %s, search_path %s" % (
        ROLE, login, superuser, createrole, createdb, bypass, "siftstack" if path_ok else "NOT SET"))
    ok = ok and login and not superuser and not createrole and not createdb and path_ok
    found = {r[0] for r in conn.execute("select tablename from pg_tables where schemaname = %s", (SCHEMA,))}
    missing = [t for t in TABLES if t not in found]
    if missing:
        return False, lines + ["missing tables: %s (apply the migrations)" % ", ".join(missing)]
    policies = {r[0] for r in conn.execute("select tablename from pg_policies where schemaname = %s and policyname = %s "
                                           "and %s = any(roles)", (SCHEMA, POLICY, ROLE))}
    for t in TABLES:
        q = "%s.%s" % (SCHEMA, t)
        have = [p for p in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
                if conn.execute("select has_table_privilege(%s, %s, %s)", (ROLE, q, p)).fetchone()[0]]
        rls = conn.execute("select relrowsecurity from pg_class where oid = to_regclass(%s)", (q,)).fetchone()[0]
        good = have == ["SELECT", "INSERT", "UPDATE"] and rls and (bypass or t in policies)
        lines.append("%s: %s may %s; rls %s; %s" % (t, ROLE, ", ".join(have) or "nothing", "on" if rls else "OFF",
                                                     "bypassed by the role" if bypass else
                                                     "policy for the role" if t in policies else "NO WAY IN"))
        ok = ok and good
    for t in SEQUENCED:
        seq = conn.execute("select pg_get_serial_sequence(%s, 'id')", ("%s.%s" % (SCHEMA, t),)).fetchone()[0]
        have = [p for p in ("USAGE", "SELECT", "UPDATE")
                if conn.execute("select has_sequence_privilege(%s, %s, %s)", (ROLE, seq, p)).fetchone()[0]]
        lines.append("%s id sequence: %s may %s" % (t, ROLE, ", ".join(have) or "nothing"))
        ok = ok and len(have) == 3
    can_create = conn.execute("select has_schema_privilege(%s, %s, 'CREATE')", (ROLE, SCHEMA)).fetchone()[0]
    lines.append("%s may create objects in %s: %s" % (ROLE, SCHEMA, can_create))
    ok = ok and not can_create
    for r in ("public",) + API_ROLES:
        if r != "public" and not _exists(conn, "select 1 from pg_roles where rolname = %s", (r,)):
            continue
        if r == "public":
            usage = conn.execute("select coalesce(bool_or(a.privilege_type = 'USAGE'), false) from pg_namespace n, "
                                 "aclexplode(n.nspacl) a where n.nspname = %s and a.grantee = 0", (SCHEMA,)).fetchone()[0]
            lines.append("PUBLIC: usage on %s %s" % (SCHEMA, usage))
            ok = ok and not usage
            continue
        usage = conn.execute("select has_schema_privilege(%s, %s, 'USAGE')", (r, SCHEMA)).fetchone()[0]
        any_table = [t for t in TABLES if conn.execute(
            "select has_table_privilege(%s, %s, 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE')",
            (r, "%s.%s" % (SCHEMA, t))).fetchone()[0]]
        lines.append("%s: usage on %s %s; tables it can touch: %s" % (r, SCHEMA, usage, ", ".join(any_table) or "none"))
        ok = ok and not usage and not any_table
    return ok, lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--commit", action="store_true", help="apply (a dry run without this)")
    ap.add_argument("--check", action="store_true", help="only report what the role and the Data API roles can do")
    ap.add_argument("--rls-policy", action="store_true",
                    help="one policy per table for the role instead of BYPASSRLS (if Supabase refuses the attribute)")
    ap.add_argument("--new-password", action="store_true",
                    help="give an existing %s a new password (a new role always gets one)" % ROLE)
    a = ap.parse_args(argv)
    import psycopg

    url = admin_url()
    try:
        conn = psycopg.connect(url, autocommit=True, prepare_threshold=None)
    except psycopg.Error as exc:
        # The message can quote the connection string's host and user, never its password; print the kind only.
        print("could not connect as the admin: %s" % type(exc).__name__)
        return 2
    with conn:
        if a.check:
            ok, lines = check(conn)
            print("\n".join(lines))
            print("check: %s" % ("ok" if ok else "PROBLEMS above"))
            return 0 if ok else 1
        have_role = _exists(conn, "select 1 from pg_roles where rolname = %s", (ROLE,))
        need_password = not have_role or a.new_password
        password = app_password() if a.commit and need_password else ""
        if a.commit and need_password and not password:
            print("refused: %s needs a password (SIFTSTACK_APP_PASSWORD or the prompt)" % ROLE)
            return 2
        steps = plan(conn, a.new_password, a.rls_policy)
        if not a.commit:
            print("dry run; with --commit this would:")
            for said, _ in steps:
                print("  %s" % said)
            return 0
        print("applying:")
        try:
            with conn.transaction():
                run(conn, steps, password)
        except psycopg.errors.InsufficientPrivilege as exc:
            print("refused by the database: %s" % str(exc).splitlines()[0][:200])
            if "bypassrls" in str(exc).lower():
                print("this admin cannot grant BYPASSRLS here: run again with --rls-policy")
            print("nothing was changed (one transaction)")
            return 2
        ok, lines = check(conn)
        print("\n".join(lines))
        print("check: %s" % ("ok" if ok else "PROBLEMS above"))
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
