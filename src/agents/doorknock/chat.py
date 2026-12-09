"""What a message, a tap or a form in the door-knock channel means, and what is said back.

Two halves, so nothing is lost and nobody waits:

    keep(kind, payload)   runs while Slack waits for its answer. It only writes the event down (door_inbox, a
                          unique key) and says whether the event was the door channel's.
    after(payload)        runs right after, on its own thread, for the one thing that cannot wait: opening a
                          form, which Slack allows for three seconds.
    handle(row)           the door thread works through what was written down, one thing at a time. Everything
                          it does may be done again after a restart: a knock's key is unique, and a question
                          is closed only after what it was about is written down.

In this channel a plain message needs no name in front. It is read in this order: an answer to a question
I asked this person, an exact command, the fixed rules, one small model read, and last an ordinary turn
by Roma for anything that is a question. Chatter between teammates gets no reply. The model never picks a
house, and a house that only might be the one is asked about.
"""
from __future__ import annotations

import json
import logging
import uuid as uuid_mod
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .. import config, slack_app, store, team
from . import asks, doors, estate, lists, logbook, reader, screen, words
from . import settings as st_mod

log = logging.getLogger(__name__)

BUTTONS_KEY = "door:buttons"           # "on" once a tap has reached the brain
SAVE_AT_ONCE = {c for c, r in st_mod.RESULTS.items() if not r.form} | {"skip"}


def channel() -> str:
    return doors.channel()


def buttons_on() -> bool:
    return store.kv_get(BUTTONS_KEY) == "on"


# ---------------------------------------------------------------------- written down first
def put_in(key: str, kind: str, payload: dict, status: str = "new") -> bool:
    """Write one thing down. False when it was already there (Slack delivers some things twice)."""
    with store._LOCK, store._db() as c:
        cur = c.execute("INSERT OR IGNORE INTO door_inbox (key, at, kind, payload, status) VALUES (?,?,?,?,?)",
                        (key, logbook.stamp(), kind, json.dumps(payload, default=str)[:100000], status))
        return cur.rowcount == 1


def keep(kind: str, payload: dict) -> bool:
    """True when this event is the door channel's (and is now written down, or needs nothing). Raises only
    when it could not be written, so the caller does not tell Slack it arrived."""
    ch = channel()
    if not ch or not isinstance(payload, dict):
        return False
    if kind == "events_api":
        return _keep_event(payload, ch)
    if payload.get("type") == "view_submission":
        view = payload.get("view") or {}
        if not str(view.get("callback_id") or "").startswith(screen.PREFIX + ":"):
            return False
        vals = screen.form_values(view)
        vals["user"] = _user(payload)
        put_in("view:%s" % (view.get("id") or uuid_mod.uuid4().hex), "form", vals)
        return True
    if payload.get("type") != "block_actions":
        return False
    acts = [a for a in payload.get("actions") or [] if str(a.get("action_id") or "").startswith(screen.PREFIX + ":")]
    where = str((payload.get("channel") or {}).get("id") or (payload.get("container") or {}).get("channel_id") or "")
    if not acts or where != ch:
        return False
    for a in acts:
        t = _tap(a, payload)
        if t["what"] in ("dir", "rec") or (t["what"] in ("other", "fix") and t["needs_form"]):
            continue                                    # a link opens by itself; a form is opened by after()
        put_in("act:%s:%s:%s" % (a.get("action_ts") or payload.get("trigger_id") or uuid_mod.uuid4().hex, t["user"]["id"],
                                 t["what"]), "tap", t)
    return True


def _keep_event(payload: dict, ch: str) -> bool:
    from .. import intake
    event = payload.get("event") or {}
    if event.get("channel") != ch:
        return False
    store.kv_set(intake.HEARD_KEY, store.now())
    sub = event.get("subtype") or ""
    if sub == "message_changed":
        m = event.get("message") or {}
        if not m.get("bot_id") and m.get("user") and m.get("text") != ((event.get("previous_message") or {}).get("text")):
            put_in("edit:%s:%s" % (m.get("ts"), (m.get("edited") or {}).get("ts") or event.get("ts")), "edit",
                   {"channel": ch, "ts": m.get("ts"), "thread_ts": m.get("thread_ts") or "", "user": m.get("user")})
        return True
    if event.get("bot_id") or event.get("type") not in ("message", "app_mention") or (sub and sub not in intake.HUMAN_SUBTYPES):
        return True                                     # our own posts, joins, a deleted message: ours, and nothing to do
    if not event.get("ts") or not event.get("user"):
        return True
    put_in("msg:%s:%s" % (ch, event["ts"]), "message", {
        "channel": ch, "ts": event["ts"], "thread_ts": event.get("thread_ts") or "", "user": event["user"],
        "text": event.get("text") or "", "files": len(event.get("files") or []), "mention": event.get("type") == "app_mention"})
    return True


def _user(payload: dict) -> dict:
    u = payload.get("user") or {}
    return {"id": str(u.get("id") or ""), "name": str(u.get("name") or u.get("username") or "")}


def _tap(a: dict, payload: dict) -> dict:
    """One button or menu choice, in the few facts that matter."""
    what = str(a.get("action_id") or "").split(":", 1)[1]
    value = str(a.get("value") or ((a.get("selected_option") or {}).get("value")) or "")
    list_id, record = screen.parse_block(a.get("block_id") or "")
    needs = (what == "other" and value not in SAVE_AT_ONCE) or (what == "fix" and value.startswith("note|"))
    return {"what": what, "value": value, "list": list_id, "record": record, "user": _user(payload), "needs_form": needs,
            "channel": channel(), "ts": str((payload.get("message") or {}).get("ts") or (payload.get("container") or {}).get("message_ts") or ""),
            "at": str(a.get("action_ts") or "")}


def after(payload: dict) -> None:
    """Right after Slack was answered: the first tap turns the buttons on, and a choice that needs words
    opens its form. Nothing is looked up in DataSift here."""
    if payload.get("type") != "block_actions":
        return
    for a in payload.get("actions") or []:
        if not str(a.get("action_id") or "").startswith(screen.PREFIX + ":"):
            continue
        t = _tap(a, payload)
        if not buttons_on():
            store.kv_set(BUTTONS_KEY, "on")
            put_in("redraw:%s" % uuid_mod.uuid4().hex, "redraw", {})
        if not t["needs_form"]:
            continue
        row = lists.get(t["list"])
        code, stop = t["value"], lists.stop_of(row, t["record"])
        if t["what"] == "fix":
            n = int(t["value"].split("|", 1)[1] or 0)
            code, stop = "note", next((s for s in lists.stops(row) if int(s.get("n") or 0) == n), None)
        why = _refuse(row, stop)
        if why:
            slack_app.ephemeral(t["channel"], t["user"]["id"], why, thread_ts="")
            continue
        ok, err = slack_app.open_view(str(payload.get("trigger_id") or ""), screen.form(
            stop, code, {"l": row["id"], "r": stop["record"], "c": t["channel"], "t": t["ts"]}))
        put_in("redraw:%s" % uuid_mod.uuid4().hex, "redraw", {"list": row["id"]})     # so the menu can be chosen again
        if not ok:
            slack_app.ephemeral(t["channel"], t["user"]["id"], "The form did not open (%s). Tap it again, or type it: %d %s" % (
                (err or "Slack was slow").replace("_", " "), int(stop.get("n") or 0),
                (st_mod.RESULTS[code].label.lower() if code in st_mod.RESULTS else "note ...")))


def _refuse(row: dict | None, stop: dict | None) -> str:
    """Why a tap or a message about this list cannot be taken, or ''."""
    if not row or not stop:
        return "That list is gone. Type `list` for a new one."
    if stop.get("state") == "skipped" and stop.get("stopped_by"):
        return "They told us to stop at %s, so I did nothing. If that was a mistake, undo it first." % doors.label(stop)
    if row["mode"] != logbook.mode():
        return ("That was a practice list. Type `list` for a live one." if row["mode"] == "practice"
                else "Practice mode is on now. Type `list` for a practice list.")
    return ""


# ---------------------------------------------------------------------- saying things
def _roma():
    try:
        roster = team.load()
        return roster.employees.get(st_mod.OWNER) if roster else None
    except Exception:  # noqa: BLE001
        return None


def say(ch: str, thread: str, text: str) -> str:
    return slack_app.post(ch, text, thread_ts=thread, employee=_roma())


def say_blocks(ch: str, thread: str, text: str, blocks: list) -> str:
    return slack_app.post_blocks(ch, text, blocks, thread_ts=thread, employee=_roma())[0]


def tick(ch: str, ts: str, emoji: str = "white_check_mark") -> None:
    slack_app.react(ch, ts, emoji)


# ---------------------------------------------------------------------- who is knocking
def who_is(user: dict) -> str:
    """A first name for this person: what they told us, then Slack's own, then their Slack handle."""
    uid = user.get("id") or ""
    if not uid:
        return ""
    known = store.kv_get("door:name:%s" % uid)
    if known:
        return known
    scopes = slack_app.scopes()
    name = slack_app.user_first_name(uid) if scopes is None or "users:read" in scopes else ""
    if not name and user.get("name"):
        name = str(user["name"]).split(".")[0].split("_")[0].split("-")[0].strip()
        name = (name[:1].upper() + name[1:]) if name.isalpha() and len(name) <= 20 else ""
    if name:
        store.kv_set("door:name:%s" % uid, name)
    return name


# ---------------------------------------------------------------------- the door thread's side
@dataclass
class Job:
    """One thing being handled: what it is kept under, who did it, where to answer, and when they did it."""
    key: str
    user: dict
    ch: str
    thread: str
    ts: str = ""
    at: datetime | None = None
    how: str = "typed"


def _at(row: dict) -> datetime | None:
    """When the thing was written down, which is when the person did it. Not when it is handled: a tap at
    11:58pm is that day's knock even if the box restarts and reads it after midnight."""
    try:
        return datetime.fromisoformat(row["at"])
    except (KeyError, TypeError, ValueError):
        return None


def handle(row: dict) -> None:
    """One thing from the inbox. An exception here is the caller's to retry."""
    p = json.loads(row["payload"] or "{}")
    kind = row["kind"]
    if kind == "message":
        _message(row, p)
    elif kind == "tap":
        _tapped(row, p)
    elif kind == "form":
        _form(row, p)
    elif kind == "edit":
        _edited(p)
    elif kind == "redraw":
        for lst in lists.open_lists(channel()):
            if p.get("list") in (None, lst["id"]):
                lst["data"]["v"] = int(lst["data"].get("v") or 0) + 1
                lists.put(lst, data=lst["data"], dirty=1)
    elif kind == "build":
        from . import build
        build.run(p)
    elif kind == "hello":
        from . import build
        build.hello()


def _today() -> date:
    return doors.today_of(logbook.policy(), logbook.now())


def _tz() -> str:
    return logbook.tz_of()


def _houses(ch: str, ts: str, thread: str = "") -> list[dict]:
    """Every house a message typed at that moment can mean (lists.typed)."""
    return lists.typed(ch, ts, thread, _today().isoformat(), logbook.mode())


# ------------------------------------------------------------ logging one
def log_knock(job: Job, lst: dict | None, stop: dict | None, code: str, note: str = "", back: date | None = None, force: str = "",
              old_id: int = 0) -> dict | None:
    """Save one knock and draw it. Returns the knock row, or None when it asked a question instead.
    `force` is "count" or "replace" when the person has already answered the repeat question about `old_id`.
    Handled twice (a restart in the middle), it finishes what the first time left."""
    pol = logbook.policy()
    s = st_mod.settings(logbook.stage(pol))
    lst = lists.get((lst or {}).get("id") or 0)
    stop = lists.stop_of(lst, (stop or {}).get("record") or "")
    why = _refuse(lst, stop)
    if why:
        _answer(job, why)
        return None
    lst, stop = lists.current(lst, stop, job.ch)         # a tap on a closed list lands on the open one
    visit = 0
    if not logbook.by_key(job.key):
        if stop.get("again") and not force:
            force = "count"                              # a person said it was knocked again
        if force == "replace":
            if not _replace(job, old_id):
                return None
        elif force != "count":
            # At the same door: the empty house, then the decision maker's, are two knocks.
            old = logbook.recent(stop["record"], int(s["repeat_minutes"]), job.at, bool(stop.get("about")))
            if old and st_mod.RESULTS[code].effect:
                # They left the packet and then the owner came out: never held up by a question. The same person's is
                # the rest of that visit and keeps its number; somebody else's is a knock of its own.
                visit = old["id"] if old["who_id"] == (job.user.get("id") or "") and not logbook.effect_of(old) else 0
            elif old:
                _ask_repeat(job, lst, stop, code, note, back, old)
                return None
    row, _ = logbook.add(key=job.key, record_uuid=stop["record"], owner_uuid=stop.get("owner") or "", street=doors.label(stop),
                         home=doors.home(stop), door=doors.door_of(stop), also=_also(job.ch, stop, code), sale=stop.get("sale") or "",
                         result=code, note=note, come_back=back.isoformat() if back else "",
                         who_id=job.user.get("id") or "", who=who_is(job.user), how=job.how, list_id=lst["id"], channel=job.ch,
                         thread=job.thread if job.how == "typed" else "", pol=pol, at=job.at, visit=visit)
    if row["status"] not in ("undone", "undoing") and not logbook.newer(row):
        lists.change(lst["id"], stop["record"], state="done", knock=row["id"], again=False)
    if row["result"] == "stop" and row["status"] not in ("undone", "undoing"):
        _nobody_returns(job.ch, stop, row)
    if row["status"] == "new" and not _earlier(row):
        logbook.save(row, pol=pol)
    if row["status"] == "practice" and not row["attempt"]:
        logbook.update(row, attempt=max(1, int(stop.get("attempts") or 0) + (0 if visit else 1)))
    _learn(lst["id"], row)
    if row["status"] == "failed" and job.how != "typed":
        _answer(job, said_of(row))                       # a tap or a form gets no reply of its own, so this one is said
    return row


def _also(ch: str, stop: dict, code: str) -> list[str]:
    """Told to stop at a door: every other record the SAME PERSON answers for there (a decision maker's other estates,
    and their own house) is stopped with it. Another family's house, or a landlord's, never is."""
    if code != "stop":
        return []
    mine = doors.people(stop)
    return [s["record"] for _, s in lists.at_place(ch, stop)
            if any(estate.certain(a, b) for a in mine for b in doors.people(s))] + list(stop.get("own") or [])


def _nobody_returns(ch: str, stop: dict, row: dict) -> None:
    """Told to stop: every other card for that door, and this house's other door, come off the open lists now. An undo
    puts them back."""
    here = doors.door_of(stop)
    for lst in lists.open_lists(ch):
        for s in lists.stops(lst):
            other = s["record"] != stop["record"] or not doors.same_door(s, stop)
            if other and s.get("state") == "open" and (s["record"] == stop["record"] or doors.same_place(here, doors.door_of(s))):
                lists.change(lst["id"], s["record"], state="skipped", why="told us to stop", stopped_by=row["id"])


def _open_again(k: dict, ch: str) -> None:
    """A stop was taken back: the cards it took off are open again."""
    for lst in lists.open_lists(ch):
        for s in lists.stops(lst):
            if s.get("stopped_by") == k["id"] and s.get("state") == "skipped":
                lists.change(lst["id"], s["record"], state="open", why="", stopped_by=0)


def _replace(job: Job, old_id: int) -> bool:
    """Take back the knock the question was about, and no other. True when the new one may be logged."""
    old = logbook.get(old_id)
    if not old or old["status"] in ("undone", "undoing"):
        return True                                      # taken back already, or DataSift is down and it will be: the new one waits behind it
    old, said = logbook.undo(old, who_is(job.user))
    if old["status"] in ("undone", "undoing"):
        _open_again(old, job.ch)
        return True
    _answer(job, "Somebody logged %s again since, so I replaced nothing. Log yours again if it should count." % (old["street"] or "that house")
            if logbook.newer(old) else said)
    return False


def _earlier(row: dict) -> bool:
    """An earlier knock on this house is still waiting to save: this one waits its turn."""
    return bool(logbook._rows("SELECT id FROM door_knocks WHERE record_uuid=? AND id<? AND status IN ('new','waiting','undoing') LIMIT 1",
                              (row["record_uuid"], row["id"])))


def _learn(list_id: int, row: dict) -> None:
    """What this knock changed about the house, kept on the list so a reopened house shows it. Once a knock."""
    stop = lists.stop_of(lists.get(list_id), row["record_uuid"])
    if row["kind"] != "knock" or not stop or stop.get("knock") != row["id"] or stop.get("learned") == row["id"]:
        return
    attempt = int(row["attempt"] or 0) or (int(stop.get("attempts") or 0) + 1)
    lists.change(list_id, row["record_uuid"], learned=row["id"], attempts=attempt, last=row["label"], last_day=row["day"], last_by=row["who"],
                 last_said=doors.short(row["note"], stop.get("hide") or ()), at_home=bool(logbook.steps(row).get("home")))


def _answer(job: Job, text: str) -> None:
    if job.how == "typed":
        say(job.ch, job.thread, text)
    else:
        slack_app.ephemeral(job.ch, job.user.get("id") or "", text)


def said_of(row: dict) -> str:
    """One line on what happened to a knock, for a reply."""
    what = "%s, %s%s" % (row["street"] or "The house", ("attempt %d: " % row["attempt"]) if row["attempt"] else "", row["label"])
    if row["status"] == "practice":
        return "Practice: %s. Nothing was saved to DataSift." % what
    if row["status"] == "saved":
        t = "Saved: %s." % what
        if row.get("effect_state") == "pending":
            at = datetime.fromisoformat(row["effect_at"]).astimezone(ZoneInfo(_tz()))
            t += " %s at %s. Type `undo` to stop it." % (screen.EFFECT_NEXT.get(row["effect"], "The record changes"), doors.clock(at, _tz()))
        if row.get("error"):
            t += " Check it: %s." % row["error"].rstrip(".")
        return t
    if row["status"] == "failed":
        return "Not saved: %s. %s." % (what, str(row["error"]).rstrip("."))
    return "Kept: %s. DataSift is not answering, so I'll keep trying until it saves." % what


# ------------------------------------------------------------ questions
def _ask(kind: str, job: Job, data: dict, text: str, choices=(), typed: str = "", menu=()) -> None:
    """Ask one person one thing, once. Handled again after a restart, it is not asked again."""
    d = dict(data, key=job.key, how=job.how, ts=job.ts, at=job.at.isoformat() if job.at else "", name=job.user.get("name") or "")
    a = asks.put(job.key, kind, job.user.get("id") or "", job.ch, job.thread, d)
    if a["status"] != "open" or a["ts"]:
        return
    if menu and buttons_on():
        ts = say_blocks(job.ch, job.thread, text, screen.ask_menu(text, a["id"], list(menu)))
    elif choices and buttons_on():
        ts = say_blocks(job.ch, job.thread, text, screen.ask_blocks(text, a["id"], list(choices)))
    else:
        ts = say(job.ch, job.thread, text + typed)
    if not ts and config.SLACK_BOT_TOKEN:
        raise RuntimeError("the question could not be posted in Slack")
    asks.posted(a["id"], ts or "-")


def _job_of(a: dict, user: dict) -> Job:
    """The job a question was about: the same key, the person it was asked, the time they did it."""
    d = a["data"]
    return Job(key=d.get("key") or "", user={"id": a["user_id"], "name": d.get("name") or user.get("name") or ""}, ch=a["channel"],
               thread=a["thread"], ts=d.get("ts") or "", at=_at({"at": d.get("at")}), how=d.get("how") or "typed")


def _ask_repeat(job: Job, lst: dict, stop: dict, code: str, note: str, back: date | None, old: dict) -> None:
    text = "%s already has %s at %s (%s%s). Replace it, or count this as another knock?" % (
        doors.label(stop), ("attempt %d" % old["attempt"]) if old["attempt"] else "a knock", doors.clock(datetime.fromisoformat(old["at"]), _tz()),
        old["label"], (", " + old["who"]) if old["who"] else "")
    job.thread = job.thread or lst["ts"]
    _ask("repeat", job, {"list": lst["id"], "record": stop["record"], "code": code, "note": note, "back": back.isoformat() if back else "",
                         "old": old["id"]}, text, [("Replace it", "replace"), ("Count both", "count")], " Type `replace` or `count`.")


def _resolve(a: dict, word: str, user: dict, stop: dict | None = None) -> None:
    """Act on an answer, then close the question. In that order: a restart in between acts again, and a knock's
    own key keeps it from counting twice."""
    d, job = a["data"], _job_of(a, user)
    back = doors.as_day(d.get("back"))
    if a["kind"] == "repeat":
        if word in ("replace", "count"):
            lst = lists.get(d["list"])
            row = log_knock(job, lst, lists.stop_of(lst, d["record"]), d["code"], d["note"], back, force=word, old_id=int(d.get("old") or 0))
            if row and job.how == "typed":
                say(job.ch, job.thread, said_of(row))
        else:
            say(job.ch, job.thread, "Okay, I left it as it was.")
    elif a["kind"] == "sure":
        if word == "yes":
            lst = lists.get(d["list"])
            _log_typed(job, lst, lists.stop_of(lst, d["record"]), d["code"], d["note"], back)
        else:
            say(job.ch, job.thread, "Okay, I did not log that. Tell me again what happened, in other words.")
    elif a["kind"] == "which":
        if stop is None and word != "no":
            choices = d.get("choices") or []             # a house picked from the menu, or a yes to "did you mean"
            want = choices[0]["record"] if word == "yes" and len(choices) == 1 else word
            stop = next((s for s in choices if s["record"] == want), None)
        if stop is None:
            say(job.ch, job.thread, "Okay, I left it. Nothing was saved.")
        elif d["code"] == "note":
            _typed_note(job, stop, d["text"])
        else:
            _typed_result(job, stop, d["text"], d["code"], bool(d.get("sure")), back)
    asks.close(a["id"])


def _answered(p: dict, text: str, user: dict) -> bool:
    """Is this message the answer to something I asked this person? A yes only counts inside the question's own
    thread; a plain replace or count also at the top of the channel, and a bare house there for a few minutes."""
    word, inside_of = words.answer(text), p["thread_ts"]
    open_ = asks.waiting(p["channel"], user["id"])
    if _answered_house(p, text, user, [a for a in open_ if a["kind"] == "which"]):
        return True
    for a in open_:
        inside = bool(inside_of) and inside_of == a["thread"]
        fresh = not inside_of and asks.age(a) <= timedelta(minutes=asks.TOP_MIN)
        if a["kind"] == "name":
            name = words.a_name(text) if inside else ""
            if name:
                store.kv_set("door:name:%s" % user["id"], name)
                say(a["channel"], a["thread"], "Got it, %s. I'll put your name on your knocks." % name)
                asks.close(a["id"])
                return True
        elif a["kind"] == "sure" and word in ("yes", "no"):
            if inside:
                _resolve(a, word, user)
                return True
            if fresh:
                say(a["channel"], a["thread"], "Reply `yes` or `no` in this thread, so I know it's about this house.")
                return True
        elif a["kind"] == "repeat" and ((word in ("replace", "count") and (inside or not inside_of and words.plainly(text))) or
                                        (word == "no" and inside)):
            _resolve(a, word, user)
            return True
        elif a["kind"] == "which" and inside and (word == "no" or word == "yes" and len(a["data"].get("choices") or []) == 1):
            _resolve(a, word, user)
            return True
    return False


def _answered_house(p: dict, text: str, user: dict, open_: list[dict]) -> bool:
    """A bare house answers the question that offered it, by the number that question gave it, whatever list has
    gone up since. A house no question offered answers only when one question is open: it is not on any other."""
    inside_of = p["thread_ts"]
    mine = [a for a in open_ if (inside_of and inside_of == a["thread"]) or (not inside_of and asks.age(a) <= timedelta(minutes=asks.TOP_MIN))]
    offered = [(a, s) for a in mine for s in [words.only_house(text, a["data"].get("choices") or [])] if s]       # the label it was shown works too
    if len({a["id"] for a, _ in offered}) > 1:
        say(p["channel"], p["thread_ts"] or p["ts"], "I asked you about more than one thing. Answer in that question's own thread, so I save the right one.")
        return True
    if offered:
        _resolve(offered[0][0], "house", user, offered[0][1])
        return True
    if len(mine) == 1:
        stop = words.only_house(text, _houses(p["channel"], p["ts"]))
        if stop:
            _resolve(mine[0], "house", user, stop)
            return True
    return False


def expire_asks() -> int:
    """A question nobody answered: say what was not saved, so it is never a quiet loss."""
    gone = asks.expired()
    for a in gone:
        asks.close(a["id"], "expired")
        d, thread = a["data"], a["thread"]
        if a["kind"] == "name" or logbook.by_key(d.get("key") or "") or _logged_since(a):
            continue
        if a["kind"] == "repeat":
            what = "Nobody answered, so I kept the first one and did not count the second."
        elif a["kind"] == "sure":
            was = lists.stop_of(lists.get(d.get("list") or 0), d.get("record") or "")
            street = doors.label(was) if was else "that house"
            thread = ""                                  # out in the open: an owner who said stop is still on the list
            what = "*%s: `%s` was typed and nobody said yes, so it is NOT saved.* If it's right, log it again." % (
                street, st_mod.RESULTS[d["code"]].label)
        else:
            hide = [pair for c in d.get("choices") or [] for pair in (lists.stop_of(lists.get(c.get("_list") or 0), c.get("record") or "") or {}).get("hide") or []]
            what = "I never heard which house, so I did not save `%s`. If it still matters, log it again with the house." % doors._cut(
                words.scrub(d.get("text") or "", hide), 80)
        say(a["channel"], thread, what)
    return len(gone)


def _logged_since(a: dict) -> bool:
    """Did this person log the same thing at the same house another way after they were asked? Then there is
    nothing left to say. A question about many houses is never settled by a knock on one of them."""
    d = a["data"]
    choices = d.get("choices") or []
    record = d.get("record") or (choices[0]["record"] if len(choices) == 1 else "")
    return bool(record and logbook._rows("SELECT id FROM door_knocks WHERE who_id=? AND result=? AND at>=? AND status<>'undone' AND record_uuid=? LIMIT 1",
                                         (a["user_id"], str(d.get("code") or ""), a["at"], record)))


# ------------------------------------------------------------ taps and forms
def _tapped(row: dict, t: dict) -> None:
    user = t["user"]
    if t["what"] == "test":
        return
    if t["what"].startswith("ask-"):
        a = asks.get(t["record"])
        if not a:
            slack_app.ephemeral(t["channel"], user["id"], "That question was answered, or it has expired. Tap the house again.")
            return
        _resolve(a, t["value"], user)
        return
    if t["what"] == "undo":
        k = logbook.get(int(t["value"] or 0))
        _undo_one(k, user, t["channel"], "", quiet=True)
        return
    lst = lists.get(t["list"])
    if t["what"] == "fix":
        verb, _, ref = t["value"].partition("|")
        if verb == "undo":
            _undo_one(logbook.get(int(ref or 0)), user, t["channel"], "", quiet=True)
        elif verb == "open":
            stop = next((s for s in lists.stops(lst) if int(s.get("n") or 0) == int(ref or 0)), None)
            why = _refuse(lst, stop)
            if why:
                slack_app.ephemeral(t["channel"], user["id"], why)
            else:
                lists.change(lst["id"], stop["record"], state="open", again=True)
        return
    stop = lists.stop_of(lst, t["record"])
    code = t["value"]
    if code == "skip":
        why = _refuse(lst, stop)
        if why:
            slack_app.ephemeral(t["channel"], user["id"], why)
        else:
            lists.change(lst["id"], stop["record"], state="skipped", why="")
        return
    if code not in st_mod.RESULTS:
        return
    log_knock(Job(row["key"], user, t["channel"], "", t["ts"], _at(row), "button"), lst, stop, code)


def _form(row: dict, v: dict) -> None:
    user = v.get("user") or {}
    lst = lists.get(int(v.get("l") or 0))
    stop = lists.stop_of(lst, v.get("r") or "")
    ch, code = v.get("c") or channel(), v.get("code") or ""
    note = words.plain(v.get("note") or "")
    job = Job(row["key"], user, ch, "", v.get("t") or "", _at(row), "form")
    why = _refuse(lst, stop)
    if why:
        _answer(job, why)
        return
    if code == "note":
        if note:
            _answer(job, _note_said(_note(job, lst, stop, note)))
        return
    if code not in st_mod.RESULTS:
        return
    back = doors.as_day(v.get("back"))
    if back and back <= _today():
        back = None
    log_knock(job, lst, stop, code, note, back)


def _note(job: Job, lst: dict, stop: dict, note: str) -> dict:
    """A note on the record that does not count as a knock. The caller has checked the list."""
    k, created = logbook.add(key=job.key, record_uuid=stop["record"], owner_uuid=stop.get("owner") or "", street=doors.label(stop), home=doors.home(stop),
                             kind="note", label="note", note=note, who_id=job.user.get("id") or "", who=who_is(job.user), how=job.how,
                             list_id=lst["id"], channel=job.ch, thread=job.thread if job.how == "typed" else "", at=job.at)
    if k["status"] == "new" and not _earlier(k):
        logbook.save(k)
    if created and k["status"] != "failed":              # the newest word on the house, on the list at once
        here, _ = lists.current(lst, stop, job.ch)
        lists.change(here["id"], stop["record"], board={"day": k["day"], "by": k["who"], "text": doors.short(note, stop.get("hide") or ())})
    return k


def _note_said(k: dict) -> str:
    if k["status"] == "saved":
        return "Note saved on %s." % (k["street"] or "that house")
    if k["status"] == "practice":
        return "Practice: the note on %s was not saved." % (k["street"] or "that house")
    if k["status"] == "failed":
        return "The note was not saved: %s." % str(k["error"]).rstrip(".")
    return "Kept the note on %s. DataSift is not answering, so I'll keep trying." % (k["street"] or "that house")


def _typed_note(job: Job, stop: dict, note: str) -> None:
    lst = lists.get(stop.get("_list") or 0)
    stop = lists.stop_of(lst, stop["record"])
    why = _refuse(lst, stop)
    say(job.ch, job.thread, why or _note_said(_note(job, lst, stop, note)))


# ------------------------------------------------------------ undo
def _undo_one(k: dict | None, user: dict, ch: str, thread: str, quiet: bool = False) -> None:
    if not k:
        text = "There is nothing to take back."
        say(ch, thread, text) if not quiet else slack_app.ephemeral(ch, user.get("id") or "", text)
        return
    k, said = logbook.undo(k, who_is(user))
    if k["status"] == "undone":
        taken_back(k, ch)
    else:
        lists.touch(k["record_uuid"], ch)
    text = "%s, %s: %s" % (k["street"] or "That house", logbook.nice_status(k["label"]) if k["kind"] == "status" else k["label"], said)
    if quiet:
        slack_app.ephemeral(ch, user.get("id") or "", text)
    else:
        say(ch, thread, text)


def taken_back(k: dict, ch: str) -> None:
    """A knock or a note is off the record: the list shows the house as its record reads now, and a house whose
    finished line was this knock is open again. The house is read again, so nothing here is a guess."""
    _open_again(k, ch)
    lst = lists.get(k["list_id"])
    stop = lists.stop_of(lst, k["record_uuid"])
    if not stop:
        lists.touch(k["record_uuid"], ch)
        return
    lst, stop = lists.current(lst, stop, ch)
    fresh = _read_now(stop) or {}
    back = {x: fresh[x] for x in ("attempts", "last", "last_day", "last_by", "last_said", "board", "at_home") if x in fresh}
    if k["kind"] == "knock" and not fresh:               # DataSift could not be asked: what our own log says
        prior = next((h for h in logbook.history(k["record_uuid"], 3) if h["kind"] == "knock" and h["id"] < k["id"]), None) or {}
        back = {"attempts": max(0, int(k["attempt"] or 1) - 1), "last": prior.get("label") or "", "last_day": prior.get("day") or "",
                "last_by": prior.get("who") or "", "last_said": doors.short(prior.get("note"), stop.get("hide") or ()),
                "at_home": bool(prior and logbook.steps(prior).get("home"))}
    if k["kind"] == "knock" and stop.get("knock") == k["id"]:
        back.update(state="open", knock=0, learned=0)
    lists.change(lst["id"], k["record_uuid"], **back)


# ------------------------------------------------------------ typed messages
def _message(row: dict, p: dict) -> None:
    ch, ts, user = p["channel"], p["ts"], {"id": p["user"], "name": ""}
    thread = p["thread_ts"] or ts
    text = words.plain(p.get("text") or "")
    if not text:
        if p.get("files"):
            say(ch, thread, "I can't save photos or files yet. Type what you saw, like `3 no answer, boarded windows`.")
        return
    if _answered(p, text, user):
        return
    # "Roma, 3 no answer" is a result said politely; another teammate's name in front is a turn by them.
    named = _named_employee(text)
    if named and named[0] != st_mod.OWNER:
        _turn(named[0], named[1], p, ch, thread, ts)
        return
    if named:
        text = named[1].strip() or text
    houses = _houses(ch, ts, p["thread_ts"])
    cmd = words.command(text, houses)
    if cmd:
        _command(cmd, Job(row["key"], user, ch, thread, ts, _at(row)), p, houses)
        return
    for i, part in enumerate(words.entries(text, houses)):
        _entry(Job(row["key"] + ("#%d" % i if i else ""), user, ch, thread, ts, _at(row)), p, part, houses, bool(named))


def _entry(job: Job, p: dict, text: str, houses: list[dict], named: bool) -> None:
    """One house's news. What is plain is saved; what could be two houses, or only might be one, is asked."""
    ch, thread = job.ch, job.thread
    h = words.take_house(text, houses)
    if not h.stops and not h.several and p["thread_ts"] and lists.by_ts(ch, p["thread_ts"]):
        every = _houses(ch, job.ts)                      # typed in one list's thread about a house on another
        wide = words.take_house(text, every)
        if wide.stops:
            h, houses = wide, every
    if h.several:
        if words.mentions_result(text) and not text.rstrip().endswith("?"):
            say(ch, thread, "I log one house at a time, so I saved nothing from that. Send a line for each, like `1 no answer` and "
                "then `4 left packet`.")
            return
        h = words.House([], text, False)                 # two houses and no result: a question or talk, never a quiet loss
    # The empty house's own address, when the stop is the decision maker's door: asked about, never assumed.
    there, rest = _homes_for(text, houses) if h.named and not h.stops else ([], text)
    body = h.rest if h.stops else rest
    asking = text.rstrip().endswith("?")                 # "3 vacant?" asks, it does not tell
    code, sure = ("", False) if asking else words.result(body)
    today = _today()
    back = words.come_back(body, today)
    one = h.stops[0] if len(h.stops) == 1 and h.sure else None
    if one and code and sure:
        _typed_result(job, one, body, code, True, back)
        return
    if one and not h.rest.strip():
        say(ch, thread, house_words(one))
        return
    if h.stops and code:
        _which(job, h.stops, body, code, sure, back)
        return
    if len(h.stops) > 1 and not h.rest.strip():
        say(ch, thread, "Which house? %s. Type `show house` and its number." % _named(h.stops))
        return
    if h.named and not h.stops and code:
        if there:
            _which(job, there, body, code, sure, back)
        else:
            _not_on_list(h, ch, thread)
        return
    if code and sure and houses and not h.named and not text[:1].isdigit():
        _which(job, _open(houses), text, code, sure, back)        # plainly a result, and no house in it
        return

    # Roma asked something in this thread and is waiting: what is not a result or a command is her answer.
    waiting = store.waiting_on(ch, thread)
    if waiting:
        _turn(waiting["agent"], text, p, ch, thread, job.ts)
        return

    # The rules are not sure: the message is read once by the small model. It says what happened, never where.
    got = reader.read(text, _uniq(houses), today)
    if got is None:
        if named or asking:
            _turn(st_mod.OWNER, text, p, ch, thread, job.ts)
        elif one:
            _unsure(one, ch, thread)
        elif h.named and not h.stops and (there or _address_alone(text)):
            _not_on_list(h, ch, thread, there)
        elif houses and words.mentions_result(text):
            say(ch, thread, "I can't read that one right now, so I saved nothing. Type the house number and what happened, like `3 no answer`.")
        return
    if got["kind"] == "question" or (got["kind"] == "chatter" and named):
        _turn(st_mod.OWNER, text, p, ch, thread, job.ts)
        return
    if got["kind"] == "chatter":
        if one:
            _unsure(one, ch, thread)                     # they plainly named a house, so they are owed an answer
        elif h.named and not h.stops and (there or _address_alone(text)):
            _not_on_list(h, ch, thread, there)
        return
    if h.named and not h.stops:
        if there and got["kind"] != "note" and got["result"]:
            _which(job, there, body, got["result"], False, got["back"] or back)
        else:
            _not_on_list(h, ch, thread, there)
        return
    if got["kind"] == "note":
        if one:
            _typed_note(job, one, h.rest or text)
        elif h.stops:
            _which(job, h.stops, body, "note", False, None)
        else:
            say(ch, thread, "Which house is that note for? Type `note`, its number, then your words.")
        return
    if not got["result"]:
        if h.stops:
            _unsure(h.stops[0], ch, thread)
        return
    if one:
        _typed_result(job, one, body, got["result"], False, got["back"] or back)
    elif houses:
        _which(job, h.stops or _open(houses), text, got["result"], False, got["back"] or back)
    else:
        _not_on_list(h, ch, thread)


def _uniq(houses: list[dict]) -> list[dict]:
    return words.uniq(houses)


def _open(houses: list[dict]) -> list[dict]:
    """The houses still to knock, or all of them when none is."""
    return [s for s in _uniq(houses) if s.get("state") == "open"] or _uniq(houses)


def _homes_for(text: str, houses: list[dict]) -> tuple[list[dict], str]:
    """(the decision-maker stops that are about the house these words name, the words left over)."""
    about = words._about(_uniq(houses))
    h = words.take_house(text, about) if about else None
    mine = {s["record"] for s in h.stops} if h and not h.several else set()
    return [s for s in _uniq(houses) if s.get("about") and s["record"] in mine], h.rest if mine else text


def _named(stops: list[dict], most: int = 8) -> str:
    out = "; ".join("%d is %s" % (int(s.get("n") or 0), doors.label(s)) for s in stops[:most])
    return out + ("; and %d more on the list" % (len(stops) - most) if len(stops) > most else "")


def _address_alone(text: str) -> bool:
    """Is the whole message just a street address ("4521 Maple")? Then it is worth a reply; a sentence is not."""
    w = text.split()
    return 2 <= len(w) <= 5 and w[0].isdigit() and len(w[0]) >= 3 and not text.endswith("?")


def _typed_result(job: Job, stop: dict, note: str, code: str, sure: bool, back: date | None) -> None:
    """A typed result whose house is known. A stop or a death, and any bigger change a model read (not the
    person's own plain words), is asked about first."""
    lst = lists.get(stop.get("_list") or 0)
    res = st_mod.RESULTS[code]
    if code not in estate.menu(stop) and res.effect == "died":
        say(job.ch, job.thread, "The record already says the owner died, so I saved nothing. To keep what you heard, type `note %d` and your words."
            % int(stop.get("n") or 0))
        return
    if res.sure or (res.effect and not sure):
        what = {"stop": "This stops every knock, call, text and letter to the %s, for good." % ("family" if stop.get("about") else "owner"),
                "died": "All contact waits while Diggs finds who inherits.",
                "lead": "The record becomes a new lead.", "not_interested": "The record becomes Not Interested."}[res.effect]
        text = "%s: %s? %s" % (doors.label(stop), res.label, what)
        _ask("sure", job, {"list": (lst or {}).get("id") or 0, "record": stop["record"], "code": code, "note": note,
                           "back": back.isoformat() if back else ""}, text, [("Yes", "yes"), ("No", "no")],
             " Reply `yes` or `no` in this thread.")
        return
    _log_typed(job, lst, stop, code, note, back)


def _log_typed(job: Job, lst: dict | None, stop: dict | None, code: str, note: str, back: date | None) -> None:
    row = log_knock(job, lst, stop, code, "" if words.is_short(note) else note, back)
    if not row:
        return
    if row["status"] in ("saved", "practice"):
        tick(job.ch, job.ts)
    text, uid = said_of(row), job.user.get("id") or ""
    if not row["who"] and not store.kv_get("door:asked_name:%s" % uid):
        store.kv_set("door:asked_name:%s" % uid, "1")
        asks.posted(asks.put("name:%s" % uid, "name", uid, job.ch, job.thread, {})["id"], "-")
        text += " What name should I put on your knocks? Reply here with your first name."
    say(job.ch, job.thread, text)


def _which(job: Job, choices: list[dict], text: str, code: str, sure: bool, back: date | None) -> None:
    # The houses as they were offered, numbers and all: an answer means these, whatever list goes up in the meantime.
    kept = [{k: s.get(k) for k in ("record", "n", "street", "city", "st", "zip", "about", "_list")} for s in choices]
    data = {"choices": kept, "text": text, "code": code, "sure": sure, "back": back.isoformat() if back else ""}
    if len(choices) == 1:
        _ask("which", job, data, "Did you mean %s?" % doors.label(choices[0]), [("Yes", "yes"), ("No", "no")],
             " Reply `house %d`, or `house` and the right number." % int(choices[0].get("n") or 0))
    else:
        _ask("which", job, data, "Which house? %s." % _named(choices), typed=" Reply `house` and its number.",
             menu=[("%d. %s" % (int(s.get("n") or 0), doors.label(s)), s["record"]) for s in choices])


def _unsure(stop: dict, ch: str, thread: str) -> None:
    say(ch, thread, "I'm not sure what happened at %s, so I saved nothing. Try `%d no answer`, `%d talked`, `%d interested`, "
        "`%d not interested`, or `note %d` and your words." % ((stop.get("street") or "that house",) + (int(stop.get("n") or 0),) * 5))


def _not_on_list(h, ch: str, thread: str, there: list[dict] = ()) -> None:
    if there:
        say(ch, thread, "That owner died and the house is empty, so the stop is the decision maker's house: %s. I saved nothing. Use its number." % _named(there))
    elif lists.newest_open(ch):
        say(ch, thread, "%s is not on the list, so I saved nothing. Type `add` and its address first." % (h.said or "That house"))
    else:
        say(ch, thread, "There is no list open, so I saved nothing. Type `list` first, or `add` and the address.")


# ------------------------------------------------------------ commands
def _command(cmd: words.Command, job: Job, p: dict, houses: list[dict]) -> None:
    ch, thread, user = job.ch, job.thread, job.user
    if cmd.name == "help":
        say(ch, thread, screen.HELP)
    elif cmd.name in ("list", "more"):
        put_in("build:%s" % job.key, "build", {"source": "asked", "limit": cmd.number, "start": cmd.text, "more": cmd.name == "more",
                                               "by": who_is(user), "thread": thread, "ts": p["ts"]})
        say(ch, thread, "%s It takes a minute or two." % ("Looking for more houses." if cmd.name == "more" else "Making the list."))
    elif cmd.name == "name":
        store.kv_set("door:name:%s" % user["id"], cmd.text)
        say(ch, thread, "Got it, %s. I'll put your name on your knocks." % cmd.text)
    elif cmd.name == "start":
        _start(cmd.text, ch, thread)
    elif cmd.name == "undo":
        _undo_typed(cmd.text, job, houses)
    elif cmd.name == "add":
        _add(cmd.text, ch, thread)
    else:
        _house_command(cmd, job, houses)


def _house_command(cmd: words.Command, job: Job, houses: list[dict]) -> None:
    """skip, note, status and show: a house, then maybe words."""
    ch, thread = job.ch, job.thread
    h = words.take_house(cmd.text, houses, opening=True)
    if h.several:
        say(ch, thread, "One house at a time, so I did nothing. Type `%s` and one house, then the next." % cmd.name)
        return
    if len(h.stops) != 1 or not (h.sure or cmd.name == "show" or cmd.name == "note"):
        if h.stops:
            say(ch, thread, "Which house? %s. Type it as `%s house %d ...`." % (_named(h.stops), cmd.name, int(h.stops[0].get("n") or 0)))
        else:
            say(ch, thread, "I don't see that house on the list, so I did nothing. Use its number, or type `add` and its address first.")
        return
    found = h.stops[0]
    if cmd.name == "show" or (cmd.name == "status" and not h.rest.strip()):
        say(ch, thread, house_words(found))
        return
    lst = lists.get(found.get("_list") or 0)
    stop = lists.stop_of(lst, found["record"])
    why = _refuse(lst, stop)
    if why:
        say(ch, thread, why)
        return
    if cmd.name == "skip":
        here, _ = lists.current(lst, stop, ch)
        lists.change(here["id"], stop["record"], state="skipped", why=words.scrub(h.rest, stop.get("hide") or ()))
        say(ch, thread, "Skipped %s for this list. No knock was counted." % stop["street"])
    elif cmd.name == "note":
        if not h.rest.strip():
            say(ch, thread, "What should the note on %s say? Type `note %d` and the words." % (stop["street"], int(stop.get("n") or 0)))
            return
        _typed_note(job, found, h.rest)
    elif cmd.name == "status":
        want = words.lead_status(h.rest)
        if not want:
            say(ch, thread, "I can set these: New Lead, Warm Lead, Hot Lead, Cold Lead, Follow Up, Not Interested, Dead Lead. "
                "Type it like `status %d warm lead`. To log a knock, leave out the word status." % int(stop.get("n") or 0))
            return
        k, _ = logbook.add(key=job.key, record_uuid=stop["record"], owner_uuid=stop.get("owner") or "", street=doors.label(stop), home=doors.home(stop),
                           kind="status", label=want, who_id=job.user["id"], who=who_is(job.user), how="typed", list_id=lst["id"], channel=ch,
                           thread=thread, at=job.at)
        if k["status"] == "new" and not _earlier(k):
            logbook.save(k)
        nice = logbook.nice_status(want)
        house = k["street"]
        say(ch, thread, {"saved": "%s is now %s in DataSift." % (house, nice),
                         "practice": "Practice: %s would become %s. Nothing was saved." % (house, nice),
                         "failed": "I did not change %s: %s." % (house, str(k["error"]).rstrip("."))}.get(
                             k["status"], "Kept. DataSift is not answering, so I'll keep trying to set %s to %s." % (house, nice)))


def _start(text: str, ch: str, thread: str) -> None:
    got = doors.start_point(text)
    if not got or got.get("lat") is None:
        say(ch, thread, "I could not place %s on the map. Give the street, city and state, like `start 9 Example Rd, Knoxville TN`." % text)
        return
    store.kv_set(doors.START_KEY, text)
    say(ch, thread, "Routes start from %s now. Type `list` for one." % text)


def _undo_typed(text: str, job: Job, houses: list[dict]) -> None:
    since, chosen = logbook.now() - timedelta(hours=24), "door:undo:%s" % job.key
    k = logbook.get(int(store.kv_get(chosen) or 0))      # chosen before a restart: the same one, never the one before it
    if not k and text:
        h = words.take_house(text, houses)
        if len(h.stops) != 1 or not h.sure:
            say(job.ch, job.thread, "Which one should I undo? Type `undo` for your last one, or a house's number, like `undo 3`. Nothing is undone yet.")
            return
        k = logbook.newest(record_uuid=h.stops[0]["record"], since=since, at_home=bool(h.stops[0].get("about")))
    elif not k:
        k = logbook.newest(who_id=job.user["id"], since=since)
    if k:
        store.kv_set(chosen, str(k["id"]))
    _undo_one(k, job.user, job.ch, job.thread)


def _add(text: str, ch: str, thread: str) -> None:
    pol = logbook.policy()
    st = logbook.stage(pol)
    stop, why = doors.named_house(logbook.crm(), pol, st, logbook.now(), text)
    if not stop:
        say(ch, thread, "I did not add %s: %s." % (words.scrub(text), why.rstrip(".")))
        return
    mode = logbook.mode(pol)
    have = lists.holding(ch, stop["record"], mode)
    if have:
        # What the record says now decides the door: a house whose owner was found dead since is not opened as itself.
        door = {} if doors.same_door(have[1], stop) else dict(
            {"about": "", "who": "", "dm": "", "own": []}, **{x: stop.get(x) for x in stop if x not in ("record", "n", "state")})
        lists.change(have[0]["id"], stop["record"], state="open", **door)
        say(ch, thread, "%s was already on the list. It is open again." % doors.label(stop if door else have[1]))
        return
    lst = lists.newest_open(ch)
    if not lst or lst["mode"] != mode:
        from . import build
        lst = build.start_empty()
        if not lst:
            say(ch, thread, "I could not post a list just now, so I added nothing. Try again in a minute.")
            return
    lists.append(lst["id"], stop)
    fresh = lists.stop_of(lists.get(lst["id"]), stop["record"])
    say(ch, thread, "Added %s as house %d." % (doors.label(stop), int(fresh.get("n") or 0)))


def _read_now(stop: dict) -> dict | None:
    """The house as its record reads right now, or None when DataSift could not be asked."""
    try:
        c, pol = logbook.crm(), logbook.policy()
        st = logbook.stage(pol)
        got = doors.read_house(doors.make_ctx(c, pol, st, logbook.now()), c, c.record(stop["record"]), doors.field_ids(c),
                               doors.as_day(stop.get("sale")), _today(), st_mod.settings(st))
        # A decision maker's house stays where the list has it: only what the record says is read again.
        kept = {x: stop[x] for x in ("street", "city", "st", "zip", "lat", "lon", "ask", "who", "about", "hide", "own", "dm") if x in stop} if stop.get("about") else {}
        got = dict(got, n=stop.get("n"), **kept)
        return estate.clean(got) if kept else got
    except Exception as exc:  # noqa: BLE001  (DataSift down: the caller falls back on what the list already knows)
        log.info("door knock: the house could not be read now (%s)", str(exc)[:120])
        return None


def house_words(stop: dict) -> str:
    """One house's story for a reply: the record's own numbers read now, then the knocks we logged."""
    out = [screen.house_lines(_read_now(stop) or dict(stop), _today(), False)]
    for k in logbook.history(stop["record"], 6):
        if k["kind"] == "knock" and k["mode"] == "live":
            out.append("Attempt %d, %s: %s%s%s" % (k["attempt"], doors.nice(doors.as_day(k["day"])), k["label"],
                                                (" (%s)" % k["who"]) if k["who"] else "",
                                                (". %s" % words.scrub(k["note"], logbook.hidden(k) + (stop.get("hide") or []))[:160]) if k["note"] else ""))
    return "\n".join(out)


# ------------------------------------------------------------ a turn by Roma, and edits
def _named_employee(text: str) -> tuple[str, str] | None:
    try:
        roster = team.load()
    except Exception:  # noqa: BLE001
        return None
    if not roster:
        return None
    emp, rest = team._split_address(roster, text)
    return (emp.id, rest or text) if emp else None


def _turn(agent: str, text: str, p: dict, ch: str, thread: str, ts: str) -> None:
    on_thread = store.on_slack_thread(ch, thread)
    waiting = store.waiting_on(ch, thread)
    from .. import bus
    # bus.resume answers 0 when another reply resumed that task first: this message is then an ask of its own.
    if not (waiting and waiting["agent"] == agent and bus.resume(waiting, text, p["user"])):
        store.enqueue(agent, "ask", "", subject=text[:120], payload={"text": text, "user": p["user"], "channel_name": "door knocking",
                                                                     "top_level": not p["thread_ts"], "door": True},
                      thread_id=on_thread[-1]["thread_id"] if on_thread else "", mode="agent", source="slack", slack_channel=ch,
                      slack_thread=thread)
    tick(ch, ts, "eyes")


def _edited(p: dict) -> None:
    """A message that was already logged, changed afterwards: the knock is not changed by that."""
    key = "msg:%s:%s" % (p["channel"], p["ts"])
    k = logbook._rows("SELECT * FROM door_knocks WHERE (key=? OR key LIKE ?) AND status NOT IN ('undone') LIMIT 1", (key, key + "#%"))
    if k:
        say(p["channel"], p["thread_ts"] or p["ts"], "I don't re-read a message that was changed. Type `undo`, then the new result.")
