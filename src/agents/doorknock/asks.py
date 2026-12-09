"""A question asked in the channel, waiting for the one person it was asked.

    repeat   two results on one house within minutes: replace the first, or count both?
    sure     a stop, a death, or a bigger change a model read: yes or no
    which    the result is plain and the house is not
    name     what name goes on this person's knocks

The question is a row, and it is closed only AFTER what it was about has been written down. A restart in
between finds it still open and finishes: the knock's own key keeps it from being counted twice. Its id comes
from the message it was asked about, so one message never asks the same thing twice.

A typed answer counts only where nobody can mean something else by it: inside the question's own thread. At the
top of the channel a plain "replace" or "count" also counts, and for a few minutes a bare house (read by the
number THAT question gave it). A yes never does: "ok" said to a teammate must not stop all contact with an
owner for good.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from .. import store
from . import logbook

ASK_MIN = 30                           # how long a question waits for its answer
TOP_MIN = 5                            # how long an answer may be typed outside its thread


def _load(r) -> dict:
    d = dict(r)
    try:
        v = json.loads(d.get("data") or "{}")
        d["data"] = v if isinstance(v, dict) else {}
    except (ValueError, TypeError):
        d["data"] = {}
    return d


def _rows(q: str, args=()) -> list[dict]:
    with store._LOCK, store._db() as c:
        return [_load(r) for r in c.execute(q, args).fetchall()]


def put(key: str, kind: str, user_id: str, ch: str, thread: str, data: dict) -> dict:
    """The question about this message, made once. `ts` is empty until it has been posted in Slack."""
    aid = hashlib.sha1(("%s|%s" % (kind, key)).encode("utf-8")).hexdigest()[:12]
    with store._LOCK, store._db() as c:
        c.execute("INSERT OR IGNORE INTO door_asks (id, at, kind, user_id, channel, thread, data) VALUES (?,?,?,?,?,?,?)",
                  (aid, logbook.stamp(), kind, user_id, ch, thread, json.dumps(data, default=str)))
        return _load(c.execute("SELECT * FROM door_asks WHERE id=?", (aid,)).fetchone())


def posted(aid: str, ts: str) -> None:
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_asks SET ts=? WHERE id=?", (ts, aid))


def close(aid: str, status: str = "done") -> None:
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_asks SET status=? WHERE id=? AND status='open'", (status, aid))


def age(a: dict) -> timedelta:
    return logbook.now() - datetime.fromisoformat(a["at"])


def get(aid: str) -> dict | None:
    """A question that still waits for its answer, or None."""
    r = _rows("SELECT * FROM door_asks WHERE id=? AND status='open'", (str(aid or ""),))
    return r[0] if r and age(r[0]) <= timedelta(minutes=ASK_MIN) else None


def waiting(ch: str, user_id: str) -> list[dict]:
    """This person's open questions, newest first."""
    return [a for a in _rows("SELECT * FROM door_asks WHERE channel=? AND user_id=? AND status='open' ORDER BY at DESC, rowid DESC", (ch, user_id))
            if age(a) <= timedelta(minutes=ASK_MIN)]


def expired() -> list[dict]:
    cut = logbook.stamp(logbook.now() - timedelta(minutes=ASK_MIN))
    return _rows("SELECT * FROM door_asks WHERE status='open' AND at<? ORDER BY at", (cut,))
