"""The one place a knock is saved on the record, tried again, and taken back.

A knock is a row in door_knocks. Its save is a run of small steps, each marked done in the row before the
next begins, so a restart in the middle picks up where it stopped:

    plan    read the record; work out the attempt number, the values it replaces and the note's exact
            words, and write them in the row BEFORE anything goes to DataSift. A second try uses the same
            number and the same words, unless a person changed the record in between: then it plans again.
    fields  the four Door Knock fields, in one request. Each replaced value is in the change history first.
    note    one note on the message board. The POST is never repeated blindly: when an earlier try may have
            landed, the board is read for these exact words first.
    check   the fields are read back. A value a person has changed since is theirs and is left alone.

A result that changes more than the fields (a lead, a no, a stop, a death) waits two minutes, so Undo is
clean: New Lead starts the account's own sequence, and Do Not Market becomes a permanent block in Smarter
Contact. When it is applied, the record is read again first. A lead or a deal is never moved backward.
Sales hears about an interested owner when the two minutes are up, whether or not DataSift is answering.

TWO KINDS OF TROUBLE. An outage (no answer, a 5xx, a 429, a 401, an empty or odd answer) waits: 1, 5, 15
minutes, then every hour for two days. A refused WRITE (a 400, 403, 404 and their like) will be refused again,
so that step is said and passed over, and nothing else for the house waits behind it. A refused READ decides
nothing: it is asked again. Rows for one house are always saved in the order they were logged, so the attempt
numbers stay in order.

Practice mode (the stage is not live on this box) writes nothing to DataSift. A row remembers the mode it
was logged in, and a practice row is never saved later. A live row logged before practice was switched on
waits for live, however long that is.
"""
from __future__ import annotations

import http.client
import json
import logging
import threading
import time
import uuid as uuid_mod
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import config, store
from ..autopilot import gate, lanes, ledger, stages
from ..autopilot.budget import BudgetExhausted
from . import doors
from . import settings as st_mod

log = logging.getLogger(__name__)

WAITS_S = (60, 300, 900)            # then every hour
HOUR_S = 3600
HOLD_S = 900                        # a row waiting for live mode is looked at this often, and loses no tries
MAX_TRIES = 48                      # two days of hourly tries, then a person is told
BUG_TRIES = 5                       # an error that is neither an outage nor a refusal
REFUSED = {400, 403, 404, 405, 406, 409, 410, 413, 415, 422}
OUR_OWN = (TypeError, AttributeError, KeyError, IndexError, NameError, AssertionError, ImportError)
CHECKS = 3                          # reads of the fields afterwards that are refused before the check is let go
ASKS = 3                            # times a refused change to the record is asked for before it is left to a person
DEALS = {"under_contract", "transactions", "push_deal", "closed", "close_out", "sold", "buyer", "buyer_found", "underwrite"}
TITLE = {"new_lead": "New Lead", "not_interested": "Not Interested", "follow_up": "Follow Up"}

# The selftest swaps these.
NOW = None
POLICY = None
CRM_FACTORY = None
ALERT = None
FORCE_LIVE = False          # setup.proof only, in its own process, on the one test record named on its command line


def now() -> datetime:
    return NOW() if NOW else datetime.now(timezone.utc)


def stamp(dt: datetime | None = None) -> str:
    return (dt or now()).astimezone(timezone.utc).isoformat(timespec="seconds")


def policy():
    if POLICY is not None:
        return POLICY
    from ..autopilot import policy as policy_mod
    return policy_mod.load()


def stage(pol=None):
    pol = pol if pol is not None else policy()
    return (getattr(pol, "stages", None) or {}).get(st_mod.STAGE)


def tz_of(pol=None) -> str:
    return getattr(pol if pol is not None else policy(), "tz", "") or "America/New_York"


def live(pol=None) -> bool:
    """May a knock be written to DataSift on this box? The playbook's door_knocks stage is live AND the box
    lets a free stage act (config.stage_live)."""
    if FORCE_LIVE:
        return True
    try:
        st = stage(pol)
    except Exception as exc:  # noqa: BLE001  (a playbook that will not load writes nothing)
        log.warning("door knock: the playbook did not load (%s); practice mode", str(exc)[:120])
        return False
    return bool(st is not None and st.mode == "live" and config.stage_live(st.spend, st.id))


def off(pol=None) -> bool:
    try:
        st = stage(pol)
    except Exception:  # noqa: BLE001
        return False
    return st is None or st.mode == "off"


def mode(pol=None) -> str:
    return "live" if live(pol) else "practice"


_CLIENT = threading.local()          # one client a thread: the door thread's and the one a question to Roma uses never share
CLIENT_TTL_S = 600                   # a client remembers the account's field and tag ids; made again after this


def crm():
    if CRM_FACTORY is not None:
        return CRM_FACTORY()
    c = getattr(_CLIENT, "c", None)
    if c is None or time.time() - _CLIENT.at > CLIENT_TTL_S:
        from ..autopilot.crm import CRM
        c = _CLIENT.c = CRM(priority=True)                     # a person is at a door: it may use the whole minute's share
        _CLIENT.at = time.time()
    return c


# ---------------------------------------------------------------------- what went wrong
class Later(Exception):
    """This save cannot finish now. It is tried again."""


class Never(Exception):
    """This can never finish (the record is gone, DataSift refused it, a person changed it first)."""


def _code(exc) -> int:
    return int(getattr(exc, "code", 0) or 0)


def refused(exc) -> bool:
    """DataSift said no, and will say no again."""
    return _code(exc) in REFUSED


def outage(exc) -> bool:
    """Will it very likely work later? Everything but a refusal and a mistake of our own."""
    return not refused(exc) and not isinstance(exc, (Never,) + OUR_OWN)


def said_of(exc) -> str:
    """An error in words a person can read: never a route, an id or DataSift's own page."""
    if isinstance(exc, (Later, Never)):
        return str(exc)[:200]
    if _code(exc):
        return "DataSift answered %d" % _code(exc)
    if isinstance(exc, BudgetExhausted):
        return "this hour's share of DataSift is used up"
    if isinstance(exc, (OSError, http.client.HTTPException, ValueError)):
        return "DataSift is not answering"
    return "something went wrong here (%s)" % type(exc).__name__


# ---------------------------------------------------------------------- rows
def _rows(q: str, args=()) -> list[dict]:
    with store._LOCK, store._db() as c:
        return [dict(r) for r in c.execute(q, args).fetchall()]


def get(knock_id: int) -> dict | None:
    r = _rows("SELECT * FROM door_knocks WHERE id=?", (int(knock_id or 0),))
    return r[0] if r else None


def by_key(key: str) -> dict | None:
    r = _rows("SELECT * FROM door_knocks WHERE key=?", (str(key or ""),))
    return r[0] if r else None


def update(row: dict, **kw) -> dict:
    if "steps" in kw and not isinstance(kw["steps"], str):
        kw["steps"] = json.dumps(kw["steps"], default=str)
    cols = ", ".join("%s=?" % k for k in kw)
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_knocks SET %s WHERE id=?" % cols, tuple(kw.values()) + (row["id"],))
    row.update(kw)
    return row


def steps(row: dict) -> dict:
    try:
        v = json.loads(row.get("steps") or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def add(*, key: str, record_uuid: str, owner_uuid: str = "", street: str = "", sale: str = "", kind: str = "knock",
        result: str = "", label: str = "", note: str = "", come_back: str = "", who_id: str = "", who: str = "",
        how: str = "typed", list_id: int = 0, channel: str = "", thread: str = "", pol=None, at: datetime | None = None,
        visit: int = 0, home: str = "", door: dict | None = None, also=()) -> tuple[dict, bool]:
    """(row, created). `key` is unique: the same tap, form or message is one row however often it arrives.
    `at` is when the person tapped or typed it, which is not always when it is handled. `visit` is an earlier
    knock this is the rest of (the packet was left, then the owner came out): it keeps that attempt number. `home` is
    the decision maker's address when the knock was there and not at the foreclosure house. `door` is the door itself
    (doors.door_of), and `also` the records a stop said there reaches besides the owner's own."""
    at = at or now()
    pol = pol if pol is not None else policy()
    res = st_mod.RESULTS.get(result)
    effect = res.effect if res and kind == "knock" else ""
    how_live = mode(pol)
    first: dict = {}
    if effect == "lead" and how_live == "live":
        s = st_mod.settings(stage(pol))
        first = {"alert": "due", "alert_at": stamp(now() + timedelta(seconds=int(s["hold_seconds"]) + WAITS_S[0]))}
    if visit:
        first["visit"] = int(visit)
    if home:
        first["home"] = home
    if door:
        first["door"] = door
    if also:
        first["also"] = sorted({u for u in also if u and u != record_uuid})
    run_id = "door-%s" % uuid_mod.uuid4().hex[:10]
    with store._LOCK, store._db() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO door_knocks (key, at, day, list_id, record_uuid, owner_uuid, street, sale, kind, result, label, "
            "note, come_back, who_id, who, how, channel, thread, mode, status, steps, run_id, effect) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'new',?,?,?)",
            (key, stamp(at), at.astimezone(ZoneInfo(tz_of(pol))).date().isoformat(), int(list_id or 0), record_uuid, owner_uuid, street, sale, kind,
             result, label or (res.label if res else ""), note, come_back, who_id, who, how, channel, thread, how_live, json.dumps(first), run_id,
             effect))
        created = cur.rowcount == 1
        row = dict(c.execute("SELECT * FROM door_knocks WHERE key=?", (key,)).fetchone())
    return row, created


def recent(record_uuid: str, minutes: int, at: datetime | None = None, at_home: bool = False) -> dict | None:
    """The newest knock at this house (at that one of its two doors) in the `minutes` before `at` that still counts, or
    None. `at` is when the new one was done, not when it is read: two taps a minute apart are that even after an outage."""
    cut = stamp((at or now()) - timedelta(minutes=minutes))
    rows = _rows("SELECT * FROM door_knocks WHERE record_uuid=? AND kind='knock' AND at>=? AND status NOT IN ('undone','undoing') "
                 "ORDER BY id DESC LIMIT 50", (record_uuid, cut))
    return next((r for r in rows if bool(steps(r).get("home")) == at_home), None)


def effect_of(row: dict) -> str:
    """The bigger change this row's result calls for, or ''."""
    res = st_mod.RESULTS.get(row.get("result") or "")
    return res.effect if res and row.get("kind") == "knock" else ""


def newer(row: dict) -> bool:
    """Has this house been logged again since this row?"""
    return bool(_rows("SELECT id FROM door_knocks WHERE record_uuid=? AND id>? AND kind=? AND mode=? AND status NOT IN ('undone','undoing') LIMIT 1",
                      (row["record_uuid"], row["id"], row["kind"], row["mode"])))


def stopped_doors(pol=None) -> list[dict]:
    """The doors where somebody told us to stop, and it was not taken back. Nobody goes to one again, for any house."""
    rows = _rows("SELECT steps FROM door_knocks WHERE result='stop' AND kind='knock' AND mode=? AND status NOT IN ('undone','undoing')", (mode(pol),))
    return [d for d in (steps(r).get("door") for r in rows) if isinstance(d, dict)]


def newest(record_uuid: str = "", who_id: str = "", since: datetime | None = None, at_home: bool | None = None) -> dict | None:
    """The newest row that can be taken back: on this house (at that one of its two doors), or by this person."""
    q, args = "SELECT * FROM door_knocks WHERE status NOT IN ('undone','undoing')", []
    if record_uuid:
        q, args = q + " AND record_uuid=?", args + [record_uuid]
    if who_id:
        q, args = q + " AND who_id=?", args + [who_id]
    if since:
        q, args = q + " AND at>=?", args + [stamp(since)]
    rows = _rows(q + " ORDER BY id DESC LIMIT %d" % (1 if at_home is None else 200), tuple(args))
    return next((r for r in rows if at_home is None or bool(steps(r).get("home")) == at_home), None)


def history(record_uuid: str, limit: int = 10) -> list[dict]:
    return _rows("SELECT * FROM door_knocks WHERE record_uuid=? AND status<>'undone' ORDER BY id DESC LIMIT ?",
                 (record_uuid, int(limit)))


def counts() -> dict:
    """Counts only, for the public health page."""
    r = _rows("SELECT status, COUNT(*) n FROM door_knocks GROUP BY status")
    by = {x["status"]: x["n"] for x in r}
    inbox = _rows("SELECT status, COUNT(*) n FROM door_inbox GROUP BY status")
    by_in = {x["status"]: x["n"] for x in inbox}
    return {"saved": by.get("saved", 0), "waiting": by.get("waiting", 0) + by.get("new", 0) + by.get("undoing", 0), "failed": by.get("failed", 0),
            "practice": by.get("practice", 0), "inbox_failed": by_in.get("failed", 0)}


# ---------------------------------------------------------------------- the note's words
def when_words(row: dict, tz: str) -> str:
    t = datetime.fromisoformat(row["at"]).astimezone(ZoneInfo(tz))
    return "%s %s %d %d:%02d %s" % (t.strftime("%a"), t.strftime("%b"), t.day, t.hour % 12 or 12, t.minute, "AM" if t.hour < 12 else "PM")


def note_text(row: dict, attempt: int, tz: str, before_status: str = "") -> str:
    who = (", " + " ".join(str(row["who"]).replace(",", " ").replace(":", " ").split())) if row.get("who") else ""
    said = " ".join(str(row.get("note") or "").split()) if row["kind"] != "note" else str(row.get("note") or "").strip()
    home = steps(row).get("home")
    if row["kind"] == "note":
        there = " %s, %s" % (st_mod.AT_HOME[:1].lower() + st_mod.AT_HOME[1:], home) if home else ""
        return ("Door note%s, %s%s: %s" % (there, when_words(row, tz), who, said))[:3900]
    if row["kind"] == "status":
        t = "Door knock: status set to %s (was %s), %s%s." % (nice_status(row["label"]), nice_status(before_status) or "none", when_words(row, tz), who)
    else:
        t = "Door knock attempt %d, %s%s: %s." % (attempt, when_words(row, tz), who, row["label"])
        if home:
            t += " %s, %s." % (st_mod.AT_HOME, home)
    if said:
        t += " Note: %s%s" % (said, "" if said[-1] in ".!?" else ".")
    if row.get("come_back"):
        d = doors.as_day(row["come_back"])
        if d:
            t += " Go back %s." % doors.nice(d, weekday=True)
    return t[:3900]


def _same(a: str, b: str) -> bool:
    return " ".join(str(a or "").split()) == " ".join(str(b or "").split())


def find_note(c, record_uuid: str, text: str) -> str:
    """The id of a note on the board with exactly these words, or ''."""
    for m in c.board(record_uuid, limit=50):
        if _same(m.get("message"), text):
            return str(m.get("uuid") or "") or "posted"
    return ""


# ---------------------------------------------------------------------- saving
def raw_status(rec: dict) -> str:
    """The status exactly as DataSift stores it ("Exhausted", "new_lead"), which is what an undo must send back."""
    s = (rec or {}).get("status")
    if isinstance(s, dict):
        s = s.get("value") or s.get("title") or ""
    return str(s or "").strip()


def nice_status(s: str) -> str:
    return TITLE.get(s, s.replace("_", " ").title() if s.islower() else s)


def _low(s) -> str:
    return str(s or "").strip().lower()


def _read(c, u: str) -> dict:
    """The record, or Never when DataSift says it is not there any more (a 404, nothing less)."""
    try:
        rec = c.record(u)
    except Exception as exc:
        if _code(exc) == 404:
            raise Never("the record is not in DataSift any more") from exc
        if refused(exc):
            raise Later("DataSift would not open the record") from exc
        raise
    if not isinstance(rec, dict) or not rec.get("uuid"):
        raise Later("DataSift gave an empty answer")
    return rec


def _asked(fn):
    """Any other read. A refused one is asked again: nothing is decided, or lost, on an answer we did not get."""
    try:
        return fn()
    except Exception as exc:
        if refused(exc):
            raise Later("DataSift would not answer (%d)" % _code(exc)) from exc
        raise


def _plan(row: dict, c, pol, s: dict) -> tuple[dict, bool]:
    """(steps, made now). Work out everything the save will write, and keep it in the row before any of it is
    written."""
    sd = steps(row)
    if "plan" in sd:
        return sd, False
    u = row["record_uuid"]
    rec = _read(c, u)
    plan: dict = {"owner": str(((rec.get("owner") or {}).get("uuid")) or row.get("owner_uuid") or ""),
                  "status": raw_status(rec), "before": {}, "set": {}, "labels": {}}
    attempt = 0
    if row["kind"] == "knock":
        ids = _asked(lambda: doors.field_ids(c))
        values = _asked(lambda: c.field_values(u)) if any(ids.values()) else {}
        was = get(sd.get("visit") or 0)
        step = 0 if was and was["status"] == "saved" else 1          # the rest of a visit that already has its number
        if ids[st_mod.ATTEMPTS]:
            # The record's own number is the truth: a person who fixed it, or cleared it, is right.
            attempt = max(1, (doors.as_int(values.get(ids[st_mod.ATTEMPTS])) or 0) + step)
        else:
            attempt = max(1, len(_rows("SELECT id FROM door_knocks WHERE record_uuid=? AND kind='knock' AND status='saved'", (u,))) + step)
        day = date.fromisoformat(row["day"])
        nxt = st_mod.next_day(row["result"], day, doors.as_day(row.get("sale")), doors.as_day(row.get("come_back")), s)
        want = {st_mod.ATTEMPTS: str(attempt), st_mod.STATUS: (st_mod.HOME if sd.get("home") else "") + row["label"], st_mod.LAST: day.isoformat(),
                st_mod.NEXT: nxt.isoformat() if nxt else ""}
        for label, value in want.items():
            fu = ids.get(label)
            if fu:
                old = values.get(fu)
                plan["before"][fu] = "" if old is None else str(old)
                plan["set"][fu] = value
                plan["labels"][fu] = label
        plan["attempts_field"] = ids[st_mod.ATTEMPTS]
    plan["note"] = note_text(row, attempt, tz_of(pol), plan["status"])
    sd["plan"] = plan
    update(row, attempt=attempt, steps=sd, owner_uuid=plan["owner"] or row.get("owner_uuid") or "")
    return sd, True


def _same_value(a, b) -> bool:
    a, b = "" if a is None else str(a).strip(), "" if b is None else str(b).strip()
    if a == b or a[:10] == b[:10] and len(b) == 10 and b.count("-") == 2:
        return True
    ia, ib = doors.as_int(a), doors.as_int(b)
    return ia is not None and ib is not None and ia == ib and not ("-" in a[1:] or "-" in b[1:])


def _still_true(row: dict, c, pol, sd: dict) -> dict:
    """A later try: is the plan still right? A write that timed out may have landed, and a person may have
    changed the record while this waited. What they changed is left as theirs, and this knock is counted after
    their number."""
    plan = sd["plan"]
    if not plan["set"] or sd.get("fields") == "done":
        return sd
    got = _asked(lambda: c.field_values(row["record_uuid"]))
    af = plan.get("attempts_field") or ""
    tells = [af] if af and not _same_value(plan["set"].get(af), plan["before"].get(af)) else \
        [fu for fu, v in plan["set"].items() if not _same_value(v, plan["before"].get(fu))]
    if tells and all(_same_value(got.get(fu), plan["set"].get(fu)) for fu in tells) and not sd.get("only"):
        sd["fields"] = "done"                            # the write that timed out had landed, whatever was changed after it
        update(row, steps=sd)
        return sd
    moved, attempt = False, int(row["attempt"] or 0)
    for fu in list(plan["set"]):
        cur = got.get(fu)
        if _same_value(cur, plan["before"].get(fu)) or _same_value(cur, plan["set"].get(fu)):
            continue
        moved = True
        if fu == af and not sd.get("only"):
            attempt = (doors.as_int(cur) or 0) + 1
            plan["before"][fu], plan["set"][fu] = "" if cur is None else str(cur), str(attempt)
        else:
            plan["before"].pop(fu, None)
            plan["set"].pop(fu, None)                    # theirs
    if moved:
        for ch in ledger.changes(run_id=row["run_id"]):
            if ch["what"] == "custom_field":
                ledger.change_undone(ch["id"], "never written: the record was changed first")
        sd.pop("changes", None)
        if not sd.get("note_tried"):
            plan["note"] = note_text(row, attempt, tz_of(pol), plan.get("status") or "")
        update(row, attempt=attempt, steps=sd)
    return sd


def _field_changes(row: dict, sd: dict) -> dict:
    if not sd.get("changes"):
        for fu, old in sd["plan"]["before"].items():
            ledger.change(row["run_id"], st_mod.STAGE, row["record_uuid"], "custom_field",
                          {"field_uuid": fu, "value": old}, {"field_uuid": fu, "value": sd["plan"]["set"][fu]})
        sd["changes"] = True
        update(row, steps=sd)
    return sd


def _write_fields(row: dict, sd: dict, c) -> dict:
    want = {fu: v for fu, v in sd["plan"]["set"].items() if not sd.get("only") or fu in sd["only"]}
    if sd.get("fields") == "done":
        return sd
    if not want:
        sd["fields"] = "done"
        update(row, steps=sd)
        return sd
    u = row["record_uuid"]
    try:
        c.set_field_values(u, want)
    except Exception as exc:  # noqa: BLE001
        if not refused(exc):
            raise
        if _code(exc) == 404:
            _read(c, u)                                  # gone, or only this route: the record says which
        sd["refused_code"] = _code(exc)
        bad = list(want)
        if _code(exc) in (400, 422):
            # One refused value refuses them all: each on its own, so a date DataSift will not take never
            # costs the attempt number.
            bad = []
            for fu, value in want.items():
                try:
                    c.set_custom_field(u, fu, value)
                except Exception as one:  # noqa: BLE001
                    if not refused(one):
                        raise
                    bad.append(fu)
        sd["refused"] = bad
    sd["fields"] = "done"
    update(row, steps=sd)
    return sd


def _write_note(row: dict, sd: dict, c) -> dict:
    if sd.get("note"):
        return sd
    u, text = row["record_uuid"], sd["plan"]["note"]
    if sd.get("note_tried"):
        found = find_note(c, u, text)
        if found:
            sd["note"] = found
            update(row, steps=sd)
            return sd
    sd["note_tried"] = True
    update(row, steps=sd)
    try:
        nid = c.note_once(u, text)
    except Exception as exc:  # noqa: BLE001
        if not refused(exc):
            raise
        sd["note"], sd["note_code"] = "refused", _code(exc)     # nothing else waits for a note DataSift will not take
        update(row, steps=sd)
        return sd
    sd["note"] = nid or "posted"
    update(row, steps=sd)
    ledger.change(row["run_id"], st_mod.STAGE, u, "door_note", None, {"note": nid, "text": text})
    return sd


def _read_back(row: dict, sd: dict, c) -> list[str]:
    """The fields that still read what they did before. A third value is a person's, made since: left alone. A
    check DataSift keeps refusing is let go: what was written is written, and a stop must not wait on it."""
    plan = sd["plan"]
    if not plan["set"]:
        return []
    try:
        got = c.field_values(row["record_uuid"])
    except Exception as exc:
        if not refused(exc):
            raise
        sd["checks"] = int(sd.get("checks") or 0) + 1
        update(row, steps=sd)
        if sd["checks"] < CHECKS:
            raise Later("DataSift would not show the fields") from exc
        return []
    return [fu for fu, v in plan["set"].items() if fu not in (sd.get("refused") or []) and not _same_value(got.get(fu), v)
            and _same_value(got.get(fu), plan["before"].get(fu))]


def _set_status(row: dict, sd: dict, c) -> dict:
    """A status a person named ("status 3 warm lead"). Never on a record in a deal, and never over a status
    somebody set since it was asked for."""
    if sd.get("status_set"):
        return sd
    want, before = row["label"], sd["plan"]["status"]
    cur = raw_status(_read(c, row["record_uuid"]))
    if _low(cur) in DEALS:
        raise Never("this record is %s, so its status is changed in DataSift, not from here" % _low(cur).replace("_", " "))
    if not (sd.get("status_tried") and _low(cur) == _low(want)):         # else an earlier try landed it
        if _low(cur) != _low(before):
            raise Never("its status was changed to %s since, so I left it" % (nice_status(cur) or "none"))
        if not sd.get("status_tried"):
            sd["status_tried"] = True
            update(row, steps=sd)
            ledger.change(row["run_id"], st_mod.STAGE, row["record_uuid"], "status", cur or None, want)
        try:
            c.set_status(row["record_uuid"], want)
        except Exception as exc:  # noqa: BLE001
            if not refused(exc):
                raise
            sd.pop("status_tried", None)
            update(row, steps=sd)
            raise Never("DataSift would not set %s" % nice_status(want)) from exc
        got = raw_status(_read(c, row["record_uuid"]))
        if _low(got) != _low(want):
            raise Later("DataSift still reads %s" % (nice_status(got) or "no status"))
    sd["status_set"] = True
    update(row, steps=sd)
    return sd


def _trouble(sd: dict, wrong: list) -> str:
    """What did not make it onto the record, in words, or ''."""
    plan, out = sd["plan"], []
    lost = [plan["labels"].get(fu, "a Door Knock field") for fu in sd.get("refused") or []]
    if lost:
        out.append("DataSift would not take %s" % ("the Door Knock fields" if len(lost) == len(plan["set"]) and len(lost) > 1 else ", ".join(lost)))
    if sd.get("note") == "refused":
        out.append("DataSift would not take the note")
    if wrong:
        out.append("%s did not read back" % ", ".join(plan["labels"].get(fu, "a Door Knock field") for fu in wrong))
    return "; ".join(out)


def save(row: dict, c=None, pol=None) -> dict:
    """One pass at saving this row. The row says how it went: saved, waiting (tried again later), failed,
    or practice. Never raises."""
    pol = pol if pol is not None else policy()
    s = st_mod.settings(stage(pol))
    if row["mode"] == "practice":
        return update(row, status="practice", effect_state="practice" if row.get("effect") else "")
    if not live(pol):
        return _hold(row, "practice mode was switched on; this is kept and saved when the stage is live again")
    try:
        c = c if c is not None else crm()
        sd, made = _plan(row, c, pol, s)
        if not made:
            sd = _still_true(row, c, pol, sd)
        if row["kind"] == "status":
            sd = _set_status(row, sd, c)
        sd = _field_changes(row, sd)
        sd = _write_fields(row, sd, c)
        sd = _write_note(row, sd, c)
        wrong = _read_back(row, sd, c)
        if wrong and not sd.get("rewrote"):
            # It did not take, or does not read back yet: those fields are written once more, then read again.
            sd["rewrote"], sd["fields"], sd["only"] = True, "", wrong
            update(row, steps=sd)
            raise Later("a Door Knock field did not read back")
        trouble = _trouble(sd, wrong)
        nothing = sd.get("note") == "refused" and len(sd.get("refused") or []) >= len(sd["plan"]["set"]) and not sd.get("status_set")
        if nothing and 403 in (sd.get("refused_code"), sd.get("note_code")):
            # Not allowed to write anything at all: that is the account's key, not this house. It waits.
            sd = {k: v for k, v in sd.items() if k not in ("fields", "refused", "refused_code", "note", "note_code", "note_tried")}
            update(row, steps=sd)
            raise Later("DataSift is not letting this account write")
        if nothing:
            raise Never("DataSift would not take it")
        sd["read_back"] = not wrong
        fields = {"status": "saved", "error": trouble, "steps": sd, "next_try": ""}
        if row.get("effect") and not row.get("effect_state"):
            fields["effect_state"] = "pending"
            fields["effect_at"] = stamp(now() + timedelta(seconds=int(s["hold_seconds"])))
        update(row, **fields)
        ledger.event(row["run_id"], st_mod.STAGE, row["record_uuid"], "door_%s" % row["kind"],
                     {"attempt": row["attempt"], "result": row["result"], "label": row["label"], "who": row["who"], "how": row["how"]},
                     now=now(), tz=tz_of(pol))
        return row
    except Never as exc:
        return update(row, status="failed", error=said_of(exc), next_try="")
    except Exception as exc:  # noqa: BLE001  (DataSift down, the hour's share used, a bug: kept, and tried again)
        log.warning("door knock %s: not saved yet (%s)", row["id"], str(exc)[:200])
        return _later(row, Later(said_of(exc)) if refused(exc) else exc)     # a refused write is handled where it is made: this was a read


def _later(row: dict, exc, status: str = "waiting") -> dict:
    tries = int(row.get("tries") or 0) + 1
    if tries >= (MAX_TRIES if outage(exc) else BUG_TRIES):
        return update(row, status="failed", tries=tries, error=said_of(exc), next_try="")
    wait = WAITS_S[tries - 1] if tries <= len(WAITS_S) else HOUR_S
    return update(row, status=status, tries=tries, error=said_of(exc), next_try=stamp(now() + timedelta(seconds=wait)))


def _hold(row: dict, why: str, status: str = "waiting") -> dict:
    """Kept for when the stage is live again. Waiting for that uses up no tries."""
    return update(row, status=status, error=why, next_try=stamp(now() + timedelta(seconds=HOLD_S)))


# ---------------------------------------------------------------------- the results that change the record
def _titles(items) -> set:
    return {_low(t) for t in gate._titles(items)}


def _apply_status(row: dict, sd: dict, c, want: str, over: list, what: str) -> str:
    u = row["record_uuid"]
    cur = raw_status(_read(c, u))
    e = sd.setdefault("effect", {})
    if "status_before" in e:                             # an earlier try may have landed
        if _low(cur) == _low(want):
            e["status_set"] = want
            return "Status is now %s." % nice_status(want)
        if _low(cur) != _low(e["status_before"]):
            e["kept"] = cur
            return "Its status was changed to %s since, so I left it." % (nice_status(cur) or "none")
    elif _low(cur) == _low(want):
        e["kept"] = cur
        return "It was already %s." % nice_status(want)
    if _low(cur) in lanes.LEAD_STATUSES or _low(cur) in DEALS:
        e["kept"] = cur
        return "It is already %s, so the status stayed." % nice_status(cur)
    if _low(cur) not in {_low(x) for x in over}:
        e["kept"] = cur
        return "Its status is %s, so %s was not set. Check it in DataSift." % (nice_status(cur), what)
    if "status_before" not in e:
        e["status_before"], e["status_want"] = cur, want
        update(row, steps=sd)
        ledger.change(row["run_id"], st_mod.STAGE, u, "status", cur or None, want)
    try:
        c.set_status(u, want)
    except Exception as exc:
        if refused(exc):
            e.pop("status_before", None)
            raise Never("DataSift would not set %s, so set it there" % what) from exc
        raise
    got = raw_status(_read(c, u))
    if _low(got) != _low(want):
        raise Later("DataSift still reads %s" % (nice_status(got) or "no status"))
    e["status_set"] = want
    return "Status is now %s." % nice_status(want)


def _add(row: dict, sd: dict, c, u: str, what: str, title: str, e: dict, rec: dict) -> None:
    """Add one tag or list. It is remembered as ours only when we know we added it, so an undo never takes off
    one a person added by hand."""
    key = "tags" if what == "add_tags" else "lists"
    try:
        c.add_tags(u, [title], rec) if key == "tags" else c.add_lists(u, [title])
    except Exception as exc:
        if refused(exc) or _low(title) not in _titles(_read(c, u).get(key)):
            raise
        log.info("door knock %s: the add timed out and had landed (%s)", row["id"], type(exc).__name__)
    e.setdefault("records", {}).setdefault(u, {"tags": [], "lists": []})[key].append(title)
    update(row, steps=sd)
    ledger.change(row["run_id"], st_mod.STAGE, u, what, None, [title])


def _apply_tag(row: dict, sd: dict, c, u: str, tags: list, lists: list, e: dict) -> None:
    """Add what is missing on one record."""
    rec = _read(c, u)
    have_t, have_l = _titles(rec.get("tags")), _titles(rec.get("lists"))
    for t in [x for x in tags if x and _low(x) not in have_t]:
        _add(row, sd, c, u, "add_tags", t, e, rec)
    for t in [x for x in lists if x and _low(x) not in have_l]:
        _add(row, sd, c, u, "add_lists", t, e, rec)
    if not {_low(t) for t in tags if t} <= _titles(_read(c, u).get("tags")):
        raise Later("the tag did not read back")


def _apply_stop(row: dict, sd: dict, c, pol, s: dict) -> str:
    """Do Not Market and the DNC list on every house this owner has. One house that will not open or will not
    take it never keeps the others from being stopped."""
    cfg = getattr(pol, "gate", None) or gate.GateConfig()
    tag, e, u0 = cfg.do_not_market_tags[0], sd.setdefault("effect", {}), row["record_uuid"]
    done, gone = e.setdefault("finished", []), e.setdefault("gone", [])
    waits, no = [], []

    def one(u: str) -> None:
        if u in done:
            return
        try:
            _apply_tag(row, sd, c, u, [tag], list(s["stop_lists"]), e)
            done.append(u)
        except Never:                                    # listed under this owner, and not there to open
            if u == u0:
                no.append(u)                             # the house itself: said every time, never counted as done
            else:
                done.append(u)
                gone.append(u)
        except Exception as exc:  # noqa: BLE001  (the next house is still done)
            no.append(u) if refused(exc) else waits.append(exc)
        update(row, steps=sd)
    one(u0)                                              # the house they said it at, before anything else is looked up
    others = []
    if row.get("owner_uuid"):
        others = [r["uuid"] for r in _asked(lambda: c.owner_records(row["owner_uuid"], cap=500)) if r.get("uuid") and r["uuid"] != u0]
    others += [u for u in sd.get("also") or [] if u not in others and u != u0]      # the other houses this door answers for
    for u in others:
        one(u)
    if waits:
        raise waits[0]
    if no:
        raise Never("DataSift would not take %s on %d of this owner's %d houses, so add it there" % (tag, len(no), 1 + len(others)))
    said = "Tagged %s. No more knocks, calls, texts or mail%s." % (tag, " on all %d of %s houses" % (
        1 + len(others), "this family's" if sd.get("home") else "this owner's") if others else "")
    return said + (" %d could not be opened in DataSift." % len(gone) if gone else "")


def apply_effect(row: dict, c=None, pol=None) -> dict:
    """Make the bigger change this result calls for, the record read again first. Never raises."""
    pol = pol if pol is not None else policy()
    s = st_mod.settings(stage(pol))
    if not live(pol):
        return update(row, effect_at=stamp(now() + timedelta(seconds=HOLD_S)))
    sd = steps(row)
    try:
        c = c if c is not None else crm()
        if row["effect"] == "lead":
            said = _apply_status(row, sd, c, str(s["lead_status"]), list(s["lead_over"]), "New Lead")
            if sd["effect"].get("status_set") and s["lead_to"]:
                sd["assign_at"] = stamp(now() + timedelta(seconds=90))
        elif row["effect"] == "not_interested":
            said = _apply_status(row, sd, c, str(s["not_interested_status"]), list(s["not_interested_over"]), "Not Interested")
        elif row["effect"] == "died":
            _apply_tag(row, sd, c, row["record_uuid"], [str(s["died_tag"])], [], sd.setdefault("effect", {}))
            said = "Tagged %s. All contact waits while Diggs finds the family." % s["died_tag"]
        else:
            said = _apply_stop(row, sd, c, pol, s)
        return update(row, effect_state="done", effect_said=said, steps=sd)
    except Exception as exc:  # noqa: BLE001  (an outage is tried again, the record read again each time)
        log.warning("door knock %s: its change was not made yet (%s)", row["id"], str(exc)[:200])
        n = int(sd.get("effect_tries") or 0) + 1
        sd["effect_tries"] = n
        no = isinstance(exc, Never) or refused(exc)      # asked for a few times over: a stop is worth more than one no
        if n >= (ASKS if no else MAX_TRIES if outage(exc) else BUG_TRIES):
            return update(row, effect_state="failed", steps=sd,
                          effect_said="I could not change the record: %s." % said_of(exc).rstrip("."))
        wait = WAITS_S[n - 1] if n <= len(WAITS_S) else HOUR_S
        return update(row, effect_at=stamp(now() + timedelta(seconds=wait)), steps=sd)


def _post_sales(text: str) -> bool:
    """One post in the sales channel. True when it landed, or when there is no Slack app to post with."""
    if ALERT is not None:
        return ALERT(text) is not False
    from .. import slack_app, team
    try:
        roster = team.load()
        emp = roster.employees.get(st_mod.OWNER) if roster else None
    except Exception:  # noqa: BLE001
        roster, emp = None, None
    ts = slack_app.post(slack_app.channel_for("sales", emp, roster), " ".join(text.split()), employee=emp)
    return bool(ts) or not config.SLACK_BOT_TOKEN


def hidden(row: dict) -> list:
    """The owners' names for this knock's house, so a last name in somebody's note never reaches Slack."""
    from . import lists
    return (lists.stop_of(lists.get(row.get("list_id") or 0), row["record_uuid"]) or {}).get("hide") or []


def alert(row: dict, pol=None) -> dict:
    """The sales channel, once: an owner at the door is interested. Kept due until it lands, and never held up
    by a record that will not save."""
    from datasift_links import slack_link
    from .words import scrub
    pol = pol if pol is not None else policy()
    s = st_mod.settings(stage(pol))
    sd = steps(row)
    sale = doors.as_day(row.get("sale"))
    how = row.get("effect_said") or ("It is saved. The status is not set yet." if row["status"] == "saved" else
                                     "It is not in DataSift yet. I'll keep trying." if row["status"] in ("new", "waiting") else
                                     "It is not in DataSift: %s." % str(row.get("error") or "it could not be saved").rstrip("."))
    said = [x for x in (
        "Door knock lead: %s. The %s is interested." % (slack_link(row["record_uuid"], row["street"] or "the house"),
                                                        "decision maker" if sd.get("home") else "owner"),
        "%s knocked at %s%s." % (row.get("who") or "The team", doors.clock(datetime.fromisoformat(row["at"]), tz_of(pol)),
                                 (", attempt %d" % int(row["attempt"])) if row["attempt"] else ""),
        '"%s"' % scrub(row["note"], hidden(row)) if row.get("note") else "",
        "Sale %s." % doors.nice(sale, weekday=True) if sale else "", how,
        "%s: yours." % s["lead_to"] if s["lead_to"] else "") if x]
    if _post_sales(" ".join(said)):
        sd["alert"] = "sent"
    else:
        sd["alert_at"], sd["alert_tried"] = stamp(now() + timedelta(seconds=WAITS_S[0])), True
    return update(row, steps=sd)


def check_assignee(row: dict, c=None, pol=None) -> dict:
    """The account's own New Lead sequence assigns the lead manager. If nobody holds the record a minute
    and a half later, the playbook's lead_to gets it."""
    pol = pol if pol is not None else policy()
    sd = steps(row)
    if not live(pol):
        sd["assign_at"] = stamp(now() + timedelta(seconds=HOLD_S))
        return update(row, steps=sd)
    s = st_mod.settings(stage(pol))
    sd.pop("assign_at", None)
    try:
        c = c if c is not None else crm()
        rec = c.record(row["record_uuid"])
        if not stages.assignee_of(rec) and lanes.status_of(rec) == _low(s["lead_status"]):
            ctx = doors.make_ctx(c, pol, stage(pol), now())
            people = stages.resolve_callers(ctx, [s["lead_to"]])
            if people:
                ledger.change(row["run_id"], st_mod.STAGE, row["record_uuid"], "assign", None, people[0]["uuid"])
                c.assign(row["record_uuid"], people[0]["uuid"])
                sd["assigned"] = people[0]["name"]
    except Exception as exc:  # noqa: BLE001  (the alert already names who it is for)
        log.warning("door knock %s: the assignee check failed (%s)", row["id"], str(exc)[:160])
    return update(row, steps=sd)


# ---------------------------------------------------------------------- taking one back
def _touched(sd: dict) -> bool:
    """Has anything of this row reached for DataSift?"""
    e = sd.get("effect") or {}
    return bool(sd.get("changes") or sd.get("note_tried") or sd.get("status_tried") or "status_before" in e or e.get("records"))


def _sales_taken_back(row: dict, sd: dict) -> None:
    """Sales was told about this one: they are told it was a mistake, whether or not it ever reached DataSift."""
    if sd.get("alert") == "sent":
        _post_sales("Taken back: the door knock lead at %s was logged by mistake." % (row["street"] or "that house"))
        sd["alert"] = "taken back"


def undo(row: dict, who: str = "", c=None, pol=None) -> tuple[dict, str]:
    """(row, what to say). Only the newest knock on a house can be taken back. Never raises."""
    pol = pol if pol is not None else policy()
    if row["status"] == "undone":
        return row, "That one was already taken back."
    if row["mode"] == "practice":
        return update(row, status="undone", effect_state="cancelled" if row.get("effect") else ""), "Practice knock taken back."
    if row["status"] != "undoing":                       # one already accepted is finished: a newer one waits behind it
        if newer(row):
            return row, "There is a newer one on that house. Take that back first."
        update(row, tries=0)                             # the tries that saved it are not the tries that take it back
    sd = steps(row)
    if row.get("effect_state") == "pending":
        update(row, effect_state="cancelled")
    if not _touched(sd):
        _sales_taken_back(row, sd)
        return update(row, status="undone", next_try="", steps=sd), "Taken back before it was saved. Nothing changed in DataSift."
    if not live(pol):
        if row["status"] == "undoing":
            _hold(row, "practice mode was switched on; this is taken back when the stage is live again", status="undoing")
            return row, "Practice mode is on, so I'll take it back when the stage is live again."
        return row, "Practice mode is on, so I can't change DataSift. Undo it there, or try again when live."
    try:
        said = _undo_steps(row, sd, c if c is not None else crm())
        for ch in ledger.changes(run_id=row["run_id"]):
            ledger.change_undone(ch["id"], "undone from Slack" + (" by %s" % who if who else ""))
        _sales_taken_back(row, sd)
        update(row, status="undone", error="", next_try="", steps=sd,
               effect_state="cancelled" if row.get("effect") else row.get("effect_state") or "")
        return row, said
    except Exception as exc:  # noqa: BLE001  (DataSift down: kept, and tried again)
        log.warning("door knock %s: not taken back yet (%s)", row["id"], str(exc)[:200])
        if _code(exc) == 404 and _gone(row, c):
            _sales_taken_back(row, sd)
            update(row, status="undone", error="", next_try="", steps=sd, effect_state="cancelled" if row.get("effect") else "")
            return row, "That record is not in DataSift any more, so there was nothing left to take back."
        exc = Later(said_of(exc)) if refused(exc) else exc
        if int(row.get("tries") or 0) + 1 >= (MAX_TRIES if outage(exc) else BUG_TRIES):
            update(row, status="saved", next_try="", error="it could not be taken back, so take it back in DataSift (%s)" % said_of(exc))
            return row, "I could not take it back after two days of trying. Take it back in DataSift."
        _later(row, exc, status="undoing")
        return row, "DataSift is not answering. I'll keep trying to take it back."


def _gone(row: dict, c=None) -> bool:
    """Does DataSift say the record itself is not there? A 404 on one route of a record that is there is not that."""
    try:
        _read(c if c is not None else crm(), row["record_uuid"])
    except Never:
        return True
    except Exception:  # noqa: BLE001  (not known: the undo is tried again)
        return False
    return False


def _step(said: list, what: str, fn) -> bool:
    """One step of an undo. A refusal is said and passed over; an outage is raised, and the undo tried again."""
    try:
        fn()
        return True
    except Exception as exc:  # noqa: BLE001
        if not refused(exc):
            raise
        said.append(what)
        return False


def _status_back(c, u: str, want: str, before: str, said: list, tail: str = "") -> None:
    """Put a status back, but only while it still reads what this row set."""
    cur = raw_status(_read(c, u))
    if _low(cur) == _low(before):
        return
    if _low(cur) != _low(want):
        said.append("The status changed since, so I left it.")
        return
    nice = nice_status(before) or "none"
    if _step(said, "DataSift would not put the status back to %s. Set it there." % nice, lambda: c.set_status(u, before or None)):
        said.append("The status is back to %s.%s" % (nice, tail))


def _undo_steps(row: dict, sd: dict, c) -> str:
    u, plan, said = row["record_uuid"], sd.get("plan") or {}, []
    if plan.get("set") and sd.get("changes") and not sd.get("undid_fields"):
        got = c.field_values(u)
        af = plan.get("attempts_field")
        moved = bool(af) and not _same_value(got.get(af), plan["set"].get(af)) and not _same_value(got.get(af), plan["before"].get(af))
        if moved:
            said.append("The attempt number was changed in DataSift since, so I left the fields alone.")
        else:
            back = {fu: old for fu, old in plan["before"].items()
                    if _same_value(got.get(fu), plan["set"].get(fu)) and fu not in (sd.get("refused") or [])}
            if not back or _step(said, "DataSift would not take the old numbers back. Fix the Door Knock fields there.",
                                 lambda: c.set_field_values(u, back)):
                said.append("The Door Knock fields are back to what they were.")
        sd["undid_fields"] = True
        update(row, steps=sd)
    if sd.get("note_tried") and sd.get("note") != "refused" and not sd.get("undid_note"):
        nid = sd.get("note") or ""
        if not nid or nid == "posted":
            nid = find_note(c, u, plan.get("note") or "")
        if nid and nid != "posted" and _step(said, "The note is still on the board. Delete it in DataSift.", lambda: c.delete_note(u, nid)):
            said.append("The note is gone.")
        sd["undid_note"] = True
        update(row, steps=sd)
    if row["kind"] == "status" and sd.get("status_tried") and not sd.get("undid_status"):
        _status_back(c, u, row["label"], plan.get("status") or "", said)
        sd["undid_status"] = True
        update(row, steps=sd)
    e = sd.get("effect") or {}
    if e and not sd.get("undid_effect"):
        if "status_before" in e:
            _status_back(c, u, str(e.get("status_want") or ""), e.get("status_before") or "", said, " Tasks its sequence made are still there.")
        tags = lists = False
        for ru, mine in (e.get("records") or {}).items():
            no = "DataSift would not take the tag off one house. Take it off there."
            if mine.get("tags"):
                tags = _step(said, no, lambda ru=ru, t=mine["tags"]: c.remove_tags(ru, t)) or tags
            if mine.get("lists"):
                lists = _step(said, no, lambda ru=ru, t=mine["lists"]: c.remove_lists(ru, t)) or lists
        if tags:
            said.append("The tag came off.")
        elif lists:
            said.append("It is off the DNC list. The Do Not Market tag is not one I added, so it stays.")
        if row["effect"] == "stop" and (tags or lists):
            said.append("Smarter Contact may already block that person.")
        sd["undid_effect"] = True
        update(row, steps=sd)
    return " ".join(said) or "Taken back."


# ---------------------------------------------------------------------- what is due
def due(at: datetime | None = None) -> dict:
    """The rows to work on now: {"saves", "effects", "assigns", "alerts"}. A house with an earlier row still unsaved
    waits for it, so attempts are always numbered in the order they were logged."""
    t = stamp(at)
    rows = _rows("SELECT * FROM door_knocks WHERE status IN ('new','waiting','undoing') ORDER BY id")
    saves, blocked = [], set()
    for r in rows:
        if r["record_uuid"] in blocked:
            continue
        blocked.add(r["record_uuid"])
        if not r["next_try"] or r["next_try"] <= t:
            saves.append(r)
    effects = _rows("SELECT * FROM door_knocks WHERE status='saved' AND effect_state='pending' AND effect_at<=? ORDER BY id", (t,))
    leads = _rows("SELECT * FROM door_knocks WHERE effect='lead' AND kind='knock' AND mode='live' AND status NOT IN ('undone','undoing') "
                  "AND at>=? ORDER BY id", (stamp((at or now()) - timedelta(days=2)),))
    held = [(r, steps(r)) for r in leads]
    assigns = [r for r, sd in held if sd.get("assign_at") and sd["assign_at"] <= t]
    # As soon as the change is made or has failed, and in any case a minute after it was due.
    alerts = [r for r, sd in held if sd.get("alert") == "due" and (str(sd.get("alert_at") or "") <= t or (
        r["effect_state"] in ("done", "failed") and not sd.get("alert_tried")))]
    return {"saves": saves, "effects": effects, "assigns": assigns, "alerts": alerts}


def work(c=None, pol=None, at: datetime | None = None) -> list[dict]:
    """Do everything that is due. Returns the rows that changed, for the list and the replies."""
    d = due(at)
    if not any(d.values()):
        return []
    changed = []
    pol = pol if pol is not None else policy()
    for r in d["saves"]:
        if r["status"] == "undoing":
            undo(r, c=c, pol=pol)
        else:
            save(r, c=c, pol=pol)
        changed.append(r)
    for r in d["effects"]:
        changed.append(apply_effect(r, c=c, pol=pol))
    for r in due(at)["alerts"]:                          # read again, so the post says how the change came out
        alert(r, pol=pol)
    for r in d["assigns"]:
        check_assignee(r, c=c, pol=pol)
    return changed
