"""Child processes for tests/test_store_postgres.py. Each one is a separate brain process on the same Postgres
schema, the case stage 1 makes possible (docs/supabase-cutover.md). Kept apart from the test module so a
spawned child imports only this, then the agents package once its environment is set."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def boot(url: str, db_path: str):
    """The agents store in this child, on the parent's test schema."""
    os.environ.pop("AGENTS_SQLITE", None)
    os.environ.update(DATABASE_URL=url, AGENTS_TEST_DATABASE_URL=url, AGENTS_DB=db_path,
                      AGENTS_WEBHOOK_SIGNATURES="off", AGENTS_MODE="dry")
    src = str(Path(__file__).resolve().parents[1] / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from agents import pgstore, store
    pgstore.SCHEMA_PER_DB_PATH = pgstore.GUARD = True
    # The parent applied the migration to this schema. A child applying it again while another claims would
    # take table locks in the middle of the race, so it only points its search_path there.
    pgstore._MADE.add(pgstore.test_schema())
    store.init()
    return store


def claimer(url: str, db_path: str, barrier, out) -> None:
    """Claim until the queue is empty; report every task this process got and the claimer it wrote."""
    store = boot(url, db_path)
    barrier.wait(60)
    got = []
    while True:
        t = store.claim_next("")
        if not t:
            break
        got.append((t["id"], t["claimed_by"]))
    out.put({"pid": os.getpid(), "me": store.worker_id(), "got": got})


def deliverer(url: str, db_path: str, barrier, out, event_id: str, record: str) -> None:
    """One DataSift delivery through the brain's own webhook handler, at the same moment as the others."""
    store = boot(url, db_path)
    from agents import brain
    body = {"event_type": "sequence.action.triggered", "event_id": event_id,
            "event_datetime": "2026-11-11T15:00:00Z",
            "sequence": {"uuid": "11111111-1111-4111-8111-111111111111", "name": "Send to Deep Prospecting"},
            "property": {"uuid": record, "address": {"street": "1 Example Rd", "city": "Knoxville", "state": "TN"},
                         "owner": {"first_name": "Pat", "last_name": "Example"}, "tags": [], "lists": []}}
    raw = json.dumps(body).encode("utf-8")
    barrier.wait(60)
    try:
        out.put({"event": event_id, "result": brain._datasift_hook("deep-prospect", raw, {})})
    except Exception as exc:  # noqa: BLE001  (reported to the parent, which fails the test with it)
        out.put({"event": event_id, "error": "%s: %s" % (type(exc).__name__, exc)})


def clock(url: str, db_path: str, barrier, out, now_iso: str) -> None:
    """One scheduler tick at the same instant as the other clocks, on a one-workflow roster."""
    store = boot(url, db_path)
    from datetime import datetime
    from agents import scheduler

    class Wf:
        name, owner, live = "nightly_check", "ops", True

        def trigger_values(self, kind):
            return ["every 15 min"] if kind == "schedule" else []

    class Roster:
        workflows = {"nightly_check": Wf()}

    barrier.wait(60)
    out.put({"pid": os.getpid(), "fired": scheduler.tick(Roster(), now=datetime.fromisoformat(now_iso))})


def resumer(url: str, db_path: str, barrier, out, waiting_id: int) -> None:
    """A Slack reply that resumes the waiting task, at the same moment as a second reply elsewhere."""
    store = boot(url, db_path)
    from agents import bus
    waiting = store.task(waiting_id)
    barrier.wait(60)
    out.put({"pid": os.getpid(), "task": bus.resume(waiting, "the second one", "U1")})
