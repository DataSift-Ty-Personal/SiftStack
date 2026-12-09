"""Making a list, posting it, and keeping the message in Slack current. Only the door thread calls this."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from datetime import datetime, timedelta

from .. import config, slack_app, store
from . import chat, doors, lists, logbook, screen
from . import settings as st_mod

log = logging.getLogger(__name__)

TEST_KEY = "door:test_button"          # the ts of the "turn on the buttons" message
BREATHE = None                         # the worker's: take and save what came in, between houses
REST_S = 10                            # how long an edit Slack refused waits before the next try
_REST = {"until": None}


def run(p: dict) -> dict:
    """Build one list and post it. p: {"source": stage|asked, "limit", "start", "more", "thread", "ts", "by"}.
    Returns what happened, for the stage's report and the tests."""
    ch = chat.channel()
    pol = logbook.policy()
    st = logbook.stage(pol)
    now = logbook.now()
    asked = p.get("source") != "stage"
    thread = p.get("thread") or ""

    def tell(text: str) -> None:
        if asked:
            chat.say(ch, thread, text)

    if not ch or st is None or st.mode == "off":
        tell("Door knocking is switched off in the playbook.")
        return {"posted": False, "why": "off"}
    day = doors.today_of(pol, now).isoformat()
    lists.drop_drafts(ch)
    up = None if asked else lists.on_day(ch, day, "stage")
    if up:
        if up["status"] == "open":
            lists.close_older(up)                        # a restart may have come between the post and this
        return {"posted": False, "why": "already posted today"}
    start = doors.start_point(p.get("start") or "")
    if p.get("start") and (not start or start.get("lat") is None):
        tell("I could not place %s on the map, so the list starts at the soonest sale." % p["start"])
        start = None
    skip = {s["record"] for row in lists.open_lists(ch) for s in lists.stops(row)} if p.get("more") else set()
    got = doors.pick(logbook.crm(), pol, st, now, limit=int(p.get("limit") or 0), breathe=BREATHE, skip=skip)
    if got["problems"]:
        tell("No list: %s." % "; ".join(got["problems"]))
        return {"posted": False, "why": "; ".join(got["problems"])}
    if not got["stops"]:
        words = nothing_due(got, bool(p.get("more")))
        # The morning says so too: a channel that stays quiet looks the same as a list that broke.
        tell(words) if asked else chat.say(ch, "", words)
        return {"posted": False, "why": "nothing due", **_counts(got)}
    more = bool(p.get("more"))
    order, miles, maps = doors.put_in_order(got["stops"], start, first=lists.first_number(ch, day, more))
    data = {"stops": order, "miles": miles, "maps": maps, "start": (start or {}).get("label") or "", "more": got["more"],
            "waiting": got["waiting"], "left_off": got["left_off"], "by": p.get("by") or ""}
    row = lists.create(day, ch, logbook.mode(pol), "stage" if not asked else "asked", data)
    if not put_up(row):
        raise RuntimeError("the list could not be posted in Slack")
    if not more:
        lists.close_older(row)                           # only now: the new one is up
    redraw()
    offer_buttons()
    return {"posted": True, "list": row["id"], "houses": len(order), "miles": miles, **_counts(got)}


def _counts(got: dict) -> dict:
    return {"more": got["more"], "waiting": len(got["waiting"]), "left_off": len(got["left_off"])}


def nothing_due(got: dict, more: bool = False) -> str:
    out = ["No more houses are due." if more else "No house is due to knock today."]
    if got["waiting"]:
        out.append("%d %s waiting: %s." % (len(got["waiting"]), "is" if len(got["waiting"]) == 1 else "are",
                                           "; ".join("%s %s" % (w["street"], w["why"]) for w in got["waiting"][:3])))
    why = Counter(x["why"] for x in got["left_off"])
    if why:
        out.append("Left off: %s." % "; ".join("%s (%d)" % (w, n) for w, n in why.most_common(3)))
    return " ".join(out)


def put_up(row: dict) -> bool:
    """Post a draft. It is a list only once its message is in Slack."""
    if post(row):
        return True
    lists.put(row, status="failed")
    return False


def start_empty() -> dict | None:
    """A list with no houses yet, for the first house a person adds by hand. None when Slack would not take it."""
    pol = logbook.policy()
    ch = chat.channel()
    row = lists.create(doors.today_of(pol, logbook.now()).isoformat(), ch, logbook.mode(pol), "asked",
                       {"stops": [], "miles": 0, "maps": [], "start": "", "more": 0})
    return lists.get(row["id"]) if put_up(row) else None


# ---------------------------------------------------------------------- Slack
def _drawn(row: dict) -> tuple[str, list[dict], str]:
    pol = logbook.policy()
    tz = getattr(pol, "tz", "") or "America/New_York"
    text, blocks = screen.blocks(row, buttons=chat.buttons_on(), now=logbook.now(), tz=tz)
    sig = hashlib.sha256(json.dumps([text, blocks], sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]
    return text, blocks, sig


def post(row: dict) -> bool:
    row["status"] = "open"                               # drawn as the open list it is about to be
    text, blocks, sig = _drawn(row)
    ts, err = slack_app.post_blocks(row["channel"], text, blocks, employee=chat._roma())
    if not ts:
        log.warning("door knock: the list was not posted (%s)", err)
        return False
    if row.get("ts"):                                    # somebody deleted the message: this is the same list, up again
        row["data"]["old_ts"] = (row["data"].get("old_ts") or []) + [row["ts"]]
    lists.put(row, ts=ts, sig=sig, dirty=0, status="open", data=row["data"])
    return True


def redraw() -> int:
    """Edit every list whose words changed. A list whose message a person deleted is posted again."""
    n = 0
    if _REST["until"] and logbook.now() < _REST["until"]:
        return 0
    _REST["until"] = None
    for row in lists.dirty():
        text, blocks, sig = _drawn(row)
        if sig == row["sig"]:
            lists.put(row, dirty=0)
            continue
        ok, err = slack_app.update_blocks(row["channel"], row["ts"], text, blocks)
        if ok:
            lists.put(row, sig=sig, dirty=0)
            n += 1
        elif err in slack_app.GONE:
            if row["status"] == "open" and post(row):
                n += 1
            else:
                lists.put(row, dirty=0)
        else:
            log.warning("door knock: list %s was not redrawn (%s)", row["id"], err)
            _REST["until"] = logbook.now() + timedelta(seconds=REST_S)
            break                                         # Slack is not answering: tried again in a few seconds
    return n


def offer_buttons() -> None:
    """Until a tap has reached the brain, one message holds one test button. The first tap proves Slack is
    sending taps, and the buttons turn on by themselves."""
    if chat.buttons_on() or store.kv_get(TEST_KEY) or not config.SLACK_BOT_TOKEN:
        return
    ts = chat.say_blocks(chat.channel(), "", "One quick step: tap this button to turn on the buttons.", screen.test_blocks())
    if ts:
        store.kv_set(TEST_KEY, ts)


def hello() -> None:
    """The first words in the channel, once: what this is and how to use it."""
    if store.kv_get("door:hello"):
        return
    mode = ("This is *practice mode*: try anything, nothing is saved to DataSift." if logbook.mode() == "practice"
            else "Results save to DataSift.")
    ts = chat.say(chat.channel(), "", "I keep the door-knock list here and log what happens at each house. %s Type `list` for today's "
                  "houses, or `help`." % mode)
    if ts:
        store.kv_set("door:hello", datetime.now().isoformat(timespec="seconds"))
        offer_buttons()
