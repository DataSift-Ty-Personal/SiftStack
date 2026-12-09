"""What a knock can end in, and the settings the playbook's door_knocks stage carries."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

STAGE = "door_knocks"
KIND = "doorknocks"
OWNER = "sales"

GROUP = "Door Knock"
ATTEMPTS, STATUS, LAST, NEXT = "Door Knock Attempts", "Door Knock Status", "Last Door Knock", "Next Door Knock"
FIELDS = ((ATTEMPTS, "number"), (STATUS, "text"), (LAST, "date"), (NEXT, "date"))

# A knock at the decision maker's own house, about a house whose owner died (estate.py).
AT_HOME = "At the decision maker's house"          # in the note
HOME = "Decision maker's house: "                  # in front of the Door Knock Status


@dataclass(frozen=True)
class Result:
    code: str
    label: str            # what the record's Door Knock Status reads, and what the note says
    menu: str             # the words on the menu
    effect: str = ""      # lead, not_interested, stop or died: the record changes too
    again: bool = True    # the house comes back by itself after the wait
    form: bool = True     # tapping it opens the short form; False saves at once
    sure: bool = False    # a typed one is never acted on without a yes


RESULTS: dict[str, Result] = {r.code: r for r in (
    Result("packet", "No answer, left packet", "No answer, left packet", form=False),
    Result("none", "No answer", "No answer", form=False),
    Result("talked", "Talked to owner", "Talked to owner"),
    Result("interested", "Interested", "Interested", effect="lead", again=False),
    Result("not_interested", "Not interested", "Not interested", effect="not_interested", again=False),
    Result("someone", "Someone else answered", "Someone else answered"),
    Result("vacant", "Vacant", "Vacant", again=False),
    Result("wrong", "Wrong house", "Wrong house or can't find it", again=False),
    Result("died", "Owner died", "Owner died", effect="died", again=False, sure=True),
    Result("stop", "Told us to stop", "Told us to stop", effect="stop", again=False, sure=True),
)}
# The menu under each house, in the order a person needs them. "packet" has its own one-tap button.
MENU = ("none", "talked", "interested", "not_interested", "someone", "vacant", "wrong", "died", "stop")
# What a knock at the foreclosure house itself says about whether somebody lives there.
ANSWERED = {RESULTS[c].label for c in ("talked", "interested", "not_interested", "someone", "stop")}
EMPTY = {RESULTS["vacant"].label}
# A house whose last result is one of these stays off the list until a person adds it back or gives a date.
ENDED = {r.label for r in RESULTS.values() if not r.again}

# The lead statuses a person may set by name ("status 3 warm lead"): what they type -> as DataSift stores it.
LEAD_WORDS = {"new lead": "new_lead", "cold lead": "Cold Lead", "warm lead": "Warm Lead", "hot lead": "Hot Lead",
              "follow up": "follow_up", "followup": "follow_up", "no contact new lead": "No Contact New Lead",
              "ghosting lead": "Ghosting Lead", "dead lead": "Dead Lead", "not interested": "not_interested"}

DEFAULTS = {
    "tag": "Auction Soon",                 # kept true by the ftm_auction stage
    "lists": ["Foreclosure"],              # a record on none of these is not a foreclosure to knock
    "sale_fields": ["Foreclosure Date", "auction_date"],   # never a tax sale's date
    "days": 45,                            # a sale this far out at most
    "min_days": 1,                         # a sale today has happened or is happening
    "max_value": 700000,
    "min_equity_pct": 20,
    "unknown_equity": True,                # keep a house whose equity nobody knows
    "home_miles": 40,                      # how far off the decision maker's own house may be
    "max_stops": 12,
    "max_reads": 150,
    "again_days": 2,
    "final_days": 7,                       # inside this many days of the sale
    "final_again_days": 1,
    "repeat_minutes": 10,                  # a second result this soon is asked about
    "hold_seconds": 120,                   # how long a change to the record waits for an Undo
    "lead_status": "new_lead",
    "not_interested_status": "not_interested",
    "died_tag": "Verify Deceased",
    "stop_lists": ["DNC"],                 # with the gate's own Do Not Market tag
    "lead_to": "",                         # who answers for an interested owner, by DataSift first name
    "lead_over": ["", "prospecting", "not_interested", "exhausted", "deep prospecting", "return mail"],
    "not_interested_over": ["", "prospecting", "exhausted", "deep prospecting", "return mail"],
    "board_skip": ["[Deep prospecting", "Possible death:", "Foreclosure |", "Tax Sale |", "Tax Delinquent |", "Probate |",
                   "Correction,", "Attempt log", "Property check", "Encumbrances", "Door knock"],
}
_INTS = ("days", "min_days", "home_miles", "max_stops", "max_reads", "again_days", "final_days", "final_again_days", "repeat_minutes",
         "hold_seconds")
_LISTS = ("lists", "sale_fields", "stop_lists", "lead_over", "not_interested_over", "board_skip")


def settings(st) -> dict:
    """The stage's settings over the defaults. `st` is a policy Stage (or anything with .get), or None."""
    out = dict(DEFAULTS)
    if st is not None:
        for k in DEFAULTS:
            v = st.get(k)
            if v is not None:
                out[k] = v
    return out


def block_problems(st) -> list[str]:
    """What is wrong with the stage's block. The playbook refuses to load on any."""
    out = []
    for k in _INTS:
        v = st.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or v < 0):
            out.append("%s must be a whole number, not %r" % (k, v))
    for k in ("max_value", "min_equity_pct"):
        v = st.get(k)
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            out.append("%s must be a number, not %r" % (k, v))
    for k in _LISTS:
        v = st.get(k)
        if v is not None and not isinstance(v, (list, tuple)):
            out.append("%s must be a list" % k)
    v = st.get("unknown_equity")
    if v is not None and not isinstance(v, bool):
        out.append("unknown_equity must be true or false")
    stops = st.get("max_stops")
    if isinstance(stops, int) and stops > 20:
        out.append("max_stops is at most 20: one Slack message holds 50 blocks and each house takes two")
    s = settings(st)
    if not s["sale_fields"]:
        out.append("sale_fields may not be empty: a house with no sale date is not knocked")
    return out


def next_day(code: str, day: date, sale: date | None, come_back: date | None, s: dict) -> date | None:
    """When the house comes back, or None. A date the person gave wins; a result that ends the house has
    none; otherwise the wait, shorter in the last week, and never on or after the sale."""
    if come_back is not None:
        return come_back
    if not RESULTS[code].again:
        return None
    left = (sale - day).days if sale else None
    wait = int(s["final_again_days"]) if left is not None and left <= int(s["final_days"]) else int(s["again_days"])
    nxt = day + timedelta(days=max(1, wait))
    if sale is not None and nxt >= sale:
        last = sale - timedelta(days=1)
        return last if last > day else None
    return nxt
