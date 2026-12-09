# Supabase cutover, stage 1: the brain's core tables

Stage 1 moves the agents brain's five core tables from the SQLite file on the Fly volume to Supabase
Postgres: `tasks` (the queue), `events` (the webhook log), `spend` (the money ledger), `seen` and `kv`.
Everything else stays in `/data/agents.db` for now: the autopilot's `ap_*` tables, `door_*`, `kpisrc_*`,
the files, the Claude sessions. `ap_phones`, `ap_dnc`, `ap_texts` and `ap_sc_texted` wait on a
governance decision; stage 2 moves the business ledgers.

Without `DATABASE_URL` nothing changes: the brain runs on the SQLite file exactly as before. The same
code runs both ways.

## What is in the repo

| Piece | What it does |
|---|---|
| `src/agents/store.py` | `_use_sqlite()`: SQLite when `AGENTS_SQLITE` is truthy or `DATABASE_URL` is empty. `_db(store.CORE)` opens Postgres for the core tables, `_db()` the volume. The claim is one `UPDATE ... RETURNING *` (with `FOR UPDATE SKIP LOCKED` on Postgres) and records `claimed_by`. |
| `src/agents/pgstore.py` | The Postgres connection (psycopg 3 and its pool) with the sqlite3 surface the call sites use: `?` to `%s`, `%` to `%%`, LIKE to ILIKE with SQLite's escape rule, BEGIN IMMEDIATE to BEGIN plus an advisory lock, PRAGMA ignored, sqlite3.Row-like rows, NUL bytes dropped. No prepared statements and no session state, so it is safe on both pooler ports. |
| `src/agents/cutover.py` | The loader, run on the box: `backup`, `load`, `catchup`, `verify`, `rollback`. Every command is a dry run without `--commit`. |
| `supabase/migrations/0001_siftstack_core.sql` | Schema `siftstack`, the five tables, their indexes, row level security on with no policies. Re-runnable. |
| `tools/supabase_setup.py` | Applies the migrations as the admin, creates `siftstack_app`, grants stage 1 and nothing more, prints a privilege check. |
| `tools/issue_fixer/fixer.py` | The deploy gate asks the brain's `/health` (`people_running`) instead of opening `/data/agents.db`. |
| `tests/test_store_postgres.py`, `.github/workflows/agents-postgres.yml` | The Postgres tests and the CI job that runs them, plus `cli.py selftest --postgres`, on a `postgres:16` service. |

## Environment variables

| Variable | Where | Meaning |
|---|---|---|
| `DATABASE_URL` | Fly secret on `siftstack-agents` only | The brain's Postgres. Unset means SQLite. Never in a workstation `.env` (`deploy/sync_agents_secrets.py` does not carry it, and must not). |
| `AGENTS_SQLITE` | anywhere | `1` forces SQLite whatever `DATABASE_URL` says. `cli.py selftest` and `tests/conftest.py` set it. |
| `AGENTS_DB_POOL_MAX` | Fly env, optional | Pool size, default 8. |
| `AGENTS_CLAIM_LEASE_HOURS` | Fly env, optional | A running task claimed by another machine is requeued at boot only after this long, default 6. |
| `FLY_MACHINE_ID` | set by Fly | Written to `tasks.claimed_by`. Off Fly the claimer is `host:pid`. |
| `AGENTS_INLINE_WORKER`, `AGENTS_PEOPLE_WORKER`, `AGENTS_SCHEDULER` | Fly secrets, during the cutover | `0` stops the two workers and the clock (the quiesce, step 5). |
| `SUPABASE_ADMIN_URL` | workstation shell, never a file | The admin connection for `tools/supabase_setup.py`. |
| `SIFTSTACK_APP_PASSWORD` | workstation shell, optional | The app role's password; without it the script asks, without echo. |
| `AGENTS_TEST_DATABASE_URL` | tests and CI | A throwaway database for `selftest --postgres` and the Postgres tests. Never the live one. |
| `AGENTS_PG_GUARD` | tests | `1`: a statement that reaches Postgres naming a non-core table raises (the selftest's Postgres run turns it on itself). |

## The DATABASE_URL

Use the Supavisor session pooler (port 5432). It answers on IPv4; the direct `db.<ref>.supabase.co`
host is IPv6 only without the paid add-on:

```
postgresql://siftstack_app.<project_ref>:<password>@aws-0-us-east-1.pooler.supabase.com:5432/postgres?sslmode=require
```

- The user on the pooler is `<role>.<project_ref>`. Copy the host from the dashboard (Connect, Session
  pooler); some projects show `aws-1-...`.
- Make the password letters and digits only, or URL-encode it.
- The transaction pooler (port 6543) also works: the store holds no session state, uses no prepared
  statements and only transaction-scoped advisory locks. The session pooler is the default.
- A URL with no `sslmode` to a remote host gets `require` anyway; libpq's `prefer` would carry on in clear
  text if TLS failed.

## The cutover

Run on one machine (`siftstack-agents` has one; a second would not see the volume). The SQLite file and its
personal data never leave Fly: the copy and the load run on the box.

### 1. The project, the schema and the role

Supabase project in us-east-1 (the brain is in `iad`), Postgres 16, a paid plan or a retention plan for
`events` (payloads up to 200,000 characters each, never pruned; size it first with the read-only probe in
`ai-operator-merge/analysis/A-runtime-and-supabase.md` 5.3). The schema is not exposed to the Data API.

From a workstation (Git Bash):

```bash
read -rs SUPABASE_ADMIN_URL && export SUPABASE_ADMIN_URL   # postgresql://postgres.<ref>:<db password>@<pooler host>:5432/postgres
python tools/supabase_setup.py                  # dry run: lists every step
python tools/supabase_setup.py --commit         # asks for siftstack_app's password twice
python tools/supabase_setup.py --check          # privileges, read back
unset SUPABASE_ADMIN_URL
```

`--check` must end `check: ok`: `siftstack_app` may SELECT, INSERT and UPDATE the five tables and move
their three id sequences; no DELETE, TRUNCATE or DDL; PUBLIC, `anon` and `authenticated` get nothing.
The tables have RLS on and no policies, so the role is given BYPASSRLS. If Supabase refuses that
("must have BYPASSRLS", nothing is changed), run `--commit --rls-policy`: one policy per table for
`siftstack_app` alone. A new password later: `--commit --new-password`.

### 2. The fixer first

Deploy the issue fixer (`fly deploy -c fly.fixer.toml --remote-only`). Its deploy gate now reads
`people_running` from `https://siftstack-agents.fly.dev/health`, then asks the box through the store, and
only for an image older than this change opens the file. After the flip the file has no `tasks` table,
so an old gate could not tell and would refuse every deploy.

### 3. The Postgres-capable brain, still on SQLite

Deploy `siftstack-agents` from this code with `DATABASE_URL` unset (`fly deploy -c fly.agents.toml
--remote-only`). Behavior is unchanged. Check `/health`: `"store": "sqlite"` and a `people_running`
count. The boot adds `claimed_by` to the file's `tasks`.

### 4. Snapshot the volume

```bash
fly volumes list -a siftstack-agents
fly volumes snapshots create <volume id> -a siftstack-agents
```

Fly keeps volume snapshots 5 days by default; the rollback window below must not outlive the snapshot.

### 5. Quiesce

```bash
fly secrets set AGENTS_INLINE_WORKER=0 AGENTS_PEOPLE_WORKER=0 AGENTS_SCHEDULER=0 -a siftstack-agents
```

One restart. Webhooks and Slack still land in the file; nothing runs. The boot requeues anything that was
running. Wait until nothing is running: `/health` shows `people_running: 0` and, on the box,
`python src/agents/cli.py status` shows no running task.

### 6. Copy and load, on the box

```bash
fly ssh console -a siftstack-agents
cd /app
python -m agents.cutover backup                 # dry run: size and target
python -m agents.cutover backup --commit        # /data/agents.cutover.db, an online copy (sqlite3 backup API)
python -m agents.cutover load                   # asks for DATABASE_URL (not shown); dry run: counts and marks
python -m agents.cutover load --commit          # COPY into empty tables, sequences past the ids, marks saved
python -m agents.cutover verify                 # rows and spend per day match up to the marks
exit
```

`load` refuses tables that already hold rows: it runs once. To load again, empty the five tables as the
admin first. The high-water marks (largest id of `tasks`, `events`, `spend`; latest `at` of `kv` and
`seen`) and the machine they came from are kept in Postgres `kv` as `cutover:marks`.

### 7. The flip: one restart

From a workstation, with nothing in the shell's history:

```bash
fly secrets import -a siftstack-agents --stage   # paste one line, then Ctrl-D:
# DATABASE_URL=postgresql://siftstack_app.<ref>:<password>@<pooler host>:5432/postgres?sslmode=require
fly secrets unset AGENTS_INLINE_WORKER AGENTS_PEOPLE_WORKER AGENTS_SCHEDULER -a siftstack-agents --stage
fly secrets deploy -a siftstack-agents
```

(The image's own `AGENTS_INLINE_WORKER=1` and the code's defaults turn the workers and the clock back on.)

### 8. The catch-up, at that boot

Before any worker, the clock or the door worker starts, `brain._startup` runs `cutover.catch_up_at_boot()`:
it copies what reached the file after the copy (new events and spend above the marks; new tasks, and every
task open at the copy on either side whose row changed, such as a waiting task a reply resumed; `kv` and
`seen` rows stamped since the marks), moves the sequences past them, sets `cutover:catchup` so it never
runs again, then renames the five tables in the file to `moved_<table>`. A block that still reads the file
fails loudly instead of reading old rows, and a brain started on SQLite by mistake refuses to boot.
Only the machine the copy came from does this (the marks name it); any other process on the database
refuses to start until it has run. Look for it in the log:

```bash
fly logs -a siftstack-agents | grep cutover      # cutover: caught up events N, tasks N, ...; renamed moved_events, ...
```

If the catch-up fails the brain does not start (no half queue); the log says why. It can be run by hand
on the box: `python -m agents.cutover catchup` (dry run), then `--commit`.

### 9. Verify

- `/health`: `"store": "postgres"`, both workers alive, `people_running` a number.
- On the box: `python -m agents.cutover verify` (ends `verify: ok`) and `python src/agents/cli.py status`.
- One Slack ask answered end to end, and one DataSift webhook queued and run.
- Keep `/data/agents.cutover.db` and the snapshot until the rollback window closes.

## Rollback

The window: decide it before step 7, no longer than the snapshot's life (5 days by default). Inside it:

```bash
fly secrets set AGENTS_INLINE_WORKER=0 AGENTS_PEOPLE_WORKER=0 AGENTS_SCHEDULER=0 -a siftstack-agents
fly ssh console -a siftstack-agents
python -m agents.cutover rollback               # dry run: what Postgres gained since the marks
python -m agents.cutover rollback --commit      # those rows into the file, then the tables' names back
exit
fly secrets unset DATABASE_URL AGENTS_INLINE_WORKER AGENTS_PEOPLE_WORKER AGENTS_SCHEDULER -a siftstack-agents
```

Run the unset right after the copy: a webhook or Slack message that reaches Postgres in between is not
copied (DataSift retries a delivery that fails, not one that was accepted). Rollback runs once: once the
file's tables have their names back it refuses, because a brain on SQLite may already be writing ids that
Postgres also gave out.

Postgres unreachable (the reason for the rollback): `python -m agents.cutover rollback --offline --commit`
gives the file's tables their names back without the rows Postgres gained since the flip. Those rows stay
in Postgres; nothing copies them later automatically.

After the window: the moved tables stay in the file until stage 2 drops them; the brain never reads them.

## Tests

```bash
python src/agents/cli.py selftest                                        # SQLite, as always
AGENTS_TEST_DATABASE_URL=postgresql://... python src/agents/cli.py selftest --postgres
python -m pytest tests/test_store_postgres.py -q -p no:cacheprovider       # AGENTS_TEST_DATABASE_URL, else pgserver
```

`selftest --postgres` gives every selftest file its own schema in the test database (dropped at the end)
and turns the stage 1 guard on. Without `AGENTS_TEST_DATABASE_URL` the pytest file starts a local
Postgres 16 with `pgserver` (`pip install pgserver`), or skips the database tests.

## Limits to know

- Every store call holds the process-wide `store._LOCK` for a network round trip. Same region (us-east-1 for
  `iad`) keeps it small; measure before stage 2.
- A Supabase or pooler outage stops intake and the queue. A pooled connection that died while idle is
  retried once; there is no local spool.
- The clock claims each slot in `seen` (`due:<workflow>:<schedule>:<slot>`), one row per fired slot, never
  pruned, like the rest of `seen`.
- `seen`, `kv`, `events`, `tasks` and `spend` are never pruned on either backend.
