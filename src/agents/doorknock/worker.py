"""The door thread: it works through what was written down, one thing at a time.

Its own thread, so a person at a door never waits behind a comps job, and its own tables, so a restart
never loses anything: a row stays until it is done. In each pass it takes the waiting taps, forms and
messages in the order they arrived, saves what is due in DataSift, makes the changes whose two minutes are
up, and then brings the list in Slack up to date. It reports its own failures: a thing that cannot be
handled after five tries is said in the channel and once in the issues channel.
"""
from __future__ import annotations

import json
import logging
import threading
from datetime import timedelta

from .. import config, slack_app, store
from . import build, chat, lists, logbook

log = logging.getLogger(__name__)

RETRY_S = (5, 20, 60, 180)
MAX_TRIES = 5
IDLE_S = 1.0
START_AGAIN_S = 3.0
STATE = {"passes": 0, "error": ""}


def start_over() -> int:
    """A restart cut something off in the middle: it goes back in the queue. Every step it takes is safe to
    take again (a knock's key is unique, a save remembers its steps)."""
    with store._LOCK, store._db() as c:
        return c.execute("UPDATE door_inbox SET status='new' WHERE status='working'").rowcount


def take(no_build: bool = False) -> dict | None:
    t = logbook.stamp()
    with store._LOCK, store._db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM door_inbox WHERE status='new' AND (not_before='' OR not_before<=?)%s ORDER BY id LIMIT 1" % (
            " AND kind<>'build'" if no_build else ""), (t,)).fetchone()
        if row:
            c.execute("UPDATE door_inbox SET status='working', tries=tries+1 WHERE id=?", (row["id"],))
        c.execute("COMMIT")
    return (dict(row) | {"tries": int(row["tries"] or 0) + 1}) if row else None


def _finish(row: dict, status: str, error: str = "", not_before: str = "") -> None:
    with store._LOCK, store._db() as c:
        c.execute("UPDATE door_inbox SET status=?, error=?, not_before=? WHERE id=?", (status, error[:300], not_before, row["id"]))


def one(row: dict) -> str:
    """Handle one thing from the inbox. Returns done, retry or failed."""
    try:
        chat.handle(row)
        _finish(row, "done")
        return "done"
    except Exception as exc:  # noqa: BLE001  (Slack or DataSift down, or a bug: tried again, then said)
        log.exception("door knock: inbox %s (%s) failed: %s", row["id"], row["kind"], exc)
        if row["tries"] < MAX_TRIES:
            _finish(row, "new", str(exc), logbook.stamp(logbook.now() + timedelta(seconds=RETRY_S[min(row["tries"], len(RETRY_S)) - 1])))
            return "retry"
        _finish(row, "failed", str(exc))
        _complain(row, exc)
        return "failed"


def _complain(row: dict, exc) -> None:
    try:
        p = json.loads(row["payload"] or "{}")
    except ValueError:
        p = {}
    what = {"message": "that message", "tap": "that tap", "form": "that form", "build": "the list"}.get(row["kind"], "that")
    ch = chat.channel()
    if row["kind"] in ("message", "build"):
        chat.say(ch, p.get("thread_ts") or p.get("thread") or p.get("ts") or "", "I could not handle %s after five tries, so nothing was "
                 "saved from it. Please send it again." % what)
    else:
        uid = (p.get("user") or {}).get("id") if isinstance(p.get("user"), dict) else ""
        slack_app.ephemeral(ch, uid or "", "I could not handle %s after five tries, so nothing was saved from it. Please do it again." % what)
    from .. import voice
    said = "door knocking could not handle %s: %s" % (what, str(exc)[:160])
    if voice.first_today("door_knocks", said):
        slack_app.post(slack_app.channel_for("issues"), voice.clean(said[:1].upper() + said[1:]), employee=chat._roma())


def _after_saves(rows: list[dict]) -> None:
    """A knock that saved late, or a change that was made: the list is drawn again, and whoever typed it is told.
    A change that could NOT be made is told to whoever logged it, however they did, and to the channel."""
    for r in rows:
        ch = chat.channel()
        lists.touch(r["record_uuid"], ch)
        said = "%s: %s" % (r["street"] or "That house", r["effect_said"])
        if r.get("effect_state") == "done" and r.get("effect_said") and r.get("thread") and store.seen_once("door:said:%s" % r["run_id"]):
            chat.say(ch, r["thread"], said)
        if r.get("effect_state") == "failed" and store.seen_once("door:said:%s" % r["run_id"]):
            chat.say(ch, r.get("thread") or "", "%s, %s. %s" % (r["street"] or "A house", r["label"], r["effect_said"]))
        if r["status"] == "failed" and store.seen_once("door:failed:%s" % r["run_id"]):
            _tell(r, ch, "%s, %s was not saved: %s" % (r["street"] or "A house", r["label"], str(r["error"]).rstrip(".") + "."))
        if r["status"] == "undone":                          # one that had to wait for DataSift
            chat.taken_back(r, ch)
            if store.seen_once("door:undone:%s" % r["run_id"]):
                _tell(r, ch, "%s, %s: it is taken back now." % (r["street"] or "A house", r["label"]))
        if r["status"] in ("saved", "practice"):
            _fresh_attempts(r)


def _tell(r: dict, ch: str, text: str) -> None:
    """The person who logged it: in the thread they typed in, else a note only they see."""
    if r.get("thread"):
        chat.say(ch, r["thread"], text)
    else:
        slack_app.ephemeral(ch, r.get("who_id") or "", text)


def _fresh_attempts(r: dict) -> None:
    """A knock that saved after it was drawn carries its real attempt number onto the list."""
    lst = lists.get(r["list_id"])
    stop = lists.stop_of(lst, r["record_uuid"])
    if stop and r["kind"] == "knock" and stop.get("knock") == r["id"] and r["attempt"] and stop.get("attempts") != r["attempt"]:
        lists.change(lst["id"], r["record_uuid"], attempts=r["attempt"])


def saves() -> int:
    rows = logbook.work()
    if rows:
        _after_saves(rows)
    return len(rows) + chat.expire_asks()


def breathe() -> None:
    """Between the houses of a list that is being read (it takes a minute): taps and messages are taken and
    saved as they come, so nobody at a door waits for a list."""
    for _ in range(5):
        row = take(no_build=True)
        if not row:
            break
        one(row)
    saves()
    build.redraw()


def step(max_items: int = 25) -> int:
    """One pass. Returns how much it did, so the loop can rest when there is nothing to do."""
    n = 0
    for _ in range(max_items):
        row = take()
        if not row:
            break
        one(row)
        n += 1
        n += saves()
    n += saves()
    n += build.redraw()
    return n


def begin() -> None:
    """What a fresh start does first. The database may be busy at boot, so the loop tries this until it works."""
    store.init()
    back = start_over()
    if back:
        log.info("door knock: %d thing(s) a restart cut off are back in the queue", back)
    build.BREATHE = breathe
    if chat.channel() and config.SLACK_BOT_TOKEN and not store.kv_get("door:hello"):
        chat.put_in("hello:%s" % chat.channel(), "hello", {})


def loop(stop: threading.Event, idle_s: float = IDLE_S) -> None:
    while not stop.is_set():
        try:
            begin()
            break
        except Exception as exc:  # noqa: BLE001  (a busy database at boot: the thread must outlive it)
            log.exception("door knock: could not start yet: %s", exc)
            STATE["error"] = type(exc).__name__
            stop.wait(START_AGAIN_S)
    while not stop.is_set():
        try:
            did = step()
            STATE.update(passes=STATE["passes"] + 1, error="")
        except Exception as exc:  # noqa: BLE001  (the thread must outlive anything)
            log.exception("door knock: a pass failed: %s", exc)
            STATE["error"] = type(exc).__name__
            did = 0
            stop.wait(5.0)
        if not did:
            stop.wait(idle_s)


def start_thread() -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()
    t = threading.Thread(target=loop, args=(stop,), name="agents-door", daemon=True)
    t.start()
    return t, stop
