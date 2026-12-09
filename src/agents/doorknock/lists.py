"""The list message's own state: which houses are on it, which are done, and whether Slack has to be told.

One row in door_lists per message. `data` holds the houses and the route; a house points at its knock by
id, so what happened is always read from the knock itself, never from a copy. A change marks the list
dirty and the door thread draws it again, so ten results in a minute are a few edits and not ten.

A list is a draft until its message is up in Slack, and the old list is closed only after that: a post that
fails never leaves the team with no list. Numbers are never used twice in a day, so "4" is one house however
many lists were posted, and a message is read against the lists that were up when it was typed.
"""
from __future__ import annotations

import json
import logging

from .. import store
from . import logbook

log = logging.getLogger(__name__)


def _load(row: dict) -> dict:
    try:
        d = json.loads(row.get("data") or "{}")
        row["data"] = d if isinstance(d, dict) else {}
    except (ValueError, TypeError):
        row["data"] = {}
    row["data"].setdefault("stops", [])
    return row


def _rows(q: str, args=()) -> list[dict]:
    with store._LOCK, store._db() as c:
        return [_load(dict(r)) for r in c.execute(q, args).fetchall()]


def create(day: str, channel: str, mode: str, source: str, data: dict) -> dict:
    with store._LOCK, store._db() as c:
        cur = c.execute("INSERT INTO door_lists (created, day, channel, status, mode, source, data) VALUES (?,?,?,'draft',?,?,?)",
                        (logbook.stamp(), day, channel, mode, source, json.dumps(data, default=str)))
        n = cur.lastrowid
    return get(n)


def get(list_id: int) -> dict | None:
    r = _rows("SELECT * FROM door_lists WHERE id=?", (int(list_id or 0),))
    return r[0] if r else None


def by_ts(channel: str, ts: str) -> dict | None:
    """The list that message is, or was before somebody deleted it and it was posted again."""
    if not (channel and ts):
        return None
    r = _rows("SELECT * FROM door_lists WHERE channel=? AND ts=? ORDER BY id DESC LIMIT 1", (channel, ts))
    if r:
        return r[0]
    return next((x for x in _rows("SELECT * FROM door_lists WHERE channel=? ORDER BY id DESC LIMIT 20", (channel,))
                 if ts in (x["data"].get("old_ts") or [])), None)


def newest_open(channel: str) -> dict | None:
    r = _rows("SELECT * FROM door_lists WHERE channel=? AND status='open' ORDER BY id DESC LIMIT 1", (channel,))
    return r[0] if r else None


def open_lists(channel: str) -> list[dict]:
    return _rows("SELECT * FROM door_lists WHERE channel=? AND status='open' ORDER BY id", (channel,))


def on_day(channel: str, day: str, source: str) -> dict | None:
    """The list that was put up that day, or None. One that never made it into Slack does not count."""
    r = _rows("SELECT * FROM door_lists WHERE channel=? AND day=? AND source=? AND status IN ('open','closed') ORDER BY id DESC LIMIT 1",
              (channel, day, source))
    return r[0] if r else None


def dirty() -> list[dict]:
    return _rows("SELECT * FROM door_lists WHERE dirty=1 AND ts<>'' ORDER BY id")


def put(row: dict, **kw) -> dict:
    vals = dict(kw)
    if "data" in vals and not isinstance(vals["data"], str):
        vals["data"] = json.dumps(vals["data"], default=str)
    cols = ", ".join("%s=?" % k for k in vals)
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_lists SET %s WHERE id=?" % cols, tuple(vals.values()) + (row["id"],))
    row.update(kw)
    return row


def drop_drafts(channel: str) -> None:
    """Drafts a restart left behind. Lists are made one at a time, so any draft here is a leftover."""
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_lists SET status='failed' WHERE channel=? AND status='draft'", (channel,))


def close_older(row: dict) -> None:
    """The new list is up: every older open one closes, and remembers the message that took its place."""
    for old in open_lists(row["channel"]):
        if old["id"] < row["id"]:
            old["data"]["closed_ts"] = row["ts"]
            put(old, status="closed", data=old["data"], dirty=1)


# ---------------------------------------------------------------------- houses
def stops(row: dict | None) -> list[dict]:
    return (row or {}).get("data", {}).get("stops") or []


def stop_of(row: dict | None, record_uuid: str) -> dict | None:
    return next((s for s in stops(row) if s.get("record") == record_uuid), None)


def first_number(channel: str, day: str, more: bool) -> int:
    """The number a new list starts at: after every number used today. One that joins the lists already up
    (`more`, `add`) also starts after theirs, whatever day they are from."""
    rows = _rows("SELECT * FROM door_lists WHERE channel=? AND status IN ('open','closed') AND (day=? OR status='open')", (channel, day))
    used = [int(s.get("n") or 0) for r in rows if more or r["day"] == day for s in stops(r)]
    return max(used or [0]) + 1


def change(list_id: int, record_uuid: str, **fields) -> dict | None:
    """Change one house on the list as it stands now, and mark the list to be drawn again."""
    row = get(list_id)
    stop = stop_of(row, record_uuid)
    if not stop:
        return None
    stop.update(fields)
    put(row, data=row["data"], dirty=1)
    return row


def append(list_id: int, stop: dict) -> dict | None:
    row = get(list_id)
    if not row or stop_of(row, stop["record"]):
        return None
    stop = dict(stop, n=first_number(row["channel"], row["day"], True))
    row["data"]["stops"].append(stop)
    put(row, data=row["data"], dirty=1)
    return row


def touch(record_uuid: str, channel: str) -> None:
    """Mark every open list that shows this house to be drawn again."""
    for row in open_lists(channel):
        if stop_of(row, record_uuid):
            put(row, dirty=1)


def holding(channel: str, record_uuid: str, mode: str) -> tuple[dict, dict] | None:
    """The open list that already has this house, so it is never on two."""
    for row in reversed(open_lists(channel)):
        stop = stop_of(row, record_uuid)
        if stop and row["mode"] == mode:
            return row, stop
    return None


def current(row: dict, stop: dict, channel: str) -> tuple[dict, dict]:
    """The same house on the open list, when this list was closed under the person's thumb. Never the house's other
    door: what was done at the empty house is not done at the decision maker's."""
    if row.get("status") == "open":
        return row, stop
    got = holding(channel, stop["record"], row["mode"])
    return got if got and bool(got[1].get("about")) == bool(stop.get("about")) else (row, stop)


def at_place(channel: str, stop: dict, days: int = 60) -> list[tuple[dict, dict]]:
    """Every card for this door on the lists of the last `days`, newest list first: (the list, the card)."""
    from datetime import timedelta

    from . import doors
    here = doors.door_of(stop)
    since = logbook.stamp(logbook.now() - timedelta(days=days))
    rows = _rows("SELECT * FROM door_lists WHERE channel=? AND status IN ('open','closed') AND created>=? ORDER BY id DESC", (channel, since))
    return [(r, s) for r in rows for s in stops(r) if doors.same_place(here, doors.door_of(s))]


def _ts(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def typed(channel: str, ts: str, thread: str, day: str, mode: str) -> list[dict]:
    """Every house a message typed at `ts` can mean, each a copy that says which list it is on (`_list`): the
    list whose thread it was typed in, else the lists that were up at that moment and today's earlier ones,
    newest first. A list posted after the message was typed is not one of them."""
    mine = by_ts(channel, thread) if thread else None
    if mine:
        rows = [mine]
    else:
        rows, at = [], _ts(ts)
        for r in _rows("SELECT * FROM door_lists WHERE channel=? AND status IN ('open','closed') AND ts<>'' ORDER BY id DESC LIMIT 20", (channel,)):
            if at and _ts((r["data"].get("old_ts") or [r["ts"]])[0]) > at:
                continue                                 # it first went up after this was typed
            gone = _ts(r["data"].get("closed_ts"))
            if r["status"] == "open" or r["day"] == day or (gone and at and at < gone):
                rows.append(r)
        same = [r for r in rows if r["mode"] == mode]
        rows = same or rows
    return [dict(s, _list=r["id"]) for r in rows for s in stops(r) if s.get("state") != "gone"]


def summary(row: dict) -> dict:
    s = stops(row)
    done = [x for x in s if x.get("state") == "done"]
    left = [x for x in s if x.get("state") == "open"]
    return {"houses": len([x for x in s if x.get("state") != "gone"]), "done": len(done), "left": len(left),
            "skipped": len([x for x in s if x.get("state") == "skipped"])}
