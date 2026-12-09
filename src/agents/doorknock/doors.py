"""Which houses to knock, what the record says about each, the driving order and the links.

WHICH. A record tagged Auction Soon (the ftm_auction stage keeps that tag true), on the Foreclosure list,
whose foreclosure sale is 1 to 45 days out, that the safety gate would let a person visit, owned by a
person, inside the buy box (value, equity; an equity nobody knows stays in). A tax sale's date is never
read as a foreclosure's, and a sale today is too late to knock. A house whose owner died, or may have, is
not knocked: the stop is the decision maker's own house, and only while that house is empty (estate.py).

WHAT. The attempt number, the last result and when to go back come from the record's own Door Knock
fields, so a fix made in DataSift shows up here. The last status comes from the newest real note on the
message board (the machine's own lines are passed over), and the research note's one-line headline says
who to ask for. Phone numbers never leave this module.

ORDER. Straight-line nearest neighbor from the start, then crossings taken out (2-opt). No routing
service, nothing paid.
"""
from __future__ import annotations

import logging
import re
import urllib.parse
import uuid as uuid_mod
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .. import config, store
from ..autopilot import auctiontasks, stages
from ..workflows import doorknock_route as sheet
from . import estate
from . import settings as st_mod
from .words import scrub

log = logging.getLogger(__name__)

BOARD_CHARS, RESEARCH_CHARS = 130, 150
_NOTE = re.compile(r"^Door knock attempt (\d+), (.+?)(?:, ([^:,]{1,40}))?: ([^\n]+?)(?:\. Note: |$)", re.S)
_SAID = re.compile(r"\. Note: (.+?)(?: Go back (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{1,2}\.)?$", re.S)
DEEP = "[Deep prospecting v5]"


# ---------------------------------------------------------------------- the fields
def field_ids(crm) -> dict:
    """label -> field uuid for the four Door Knock fields ('' for one that is not made yet)."""
    return {label: crm.custom_field_uuid(label) for label, _ in st_mod.FIELDS}


def as_int(v) -> int | None:
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None


def as_day(v) -> date | None:
    return stages._as_date(v)


def record_state(values: dict, ids: dict) -> dict:
    """What the record's Door Knock fields say: attempts (None when blank), last result, last day, next day, and
    whether that last knock was at the decision maker's house."""
    get = lambda label: values.get(ids.get(label) or "")  # noqa: E731
    status = str(get(st_mod.STATUS) or "").strip()
    home = status.lower().startswith(st_mod.HOME.strip().lower())
    return {"attempts": as_int(get(st_mod.ATTEMPTS)), "status": status[len(st_mod.HOME.strip()):].strip() if home else status,
            "at_home": home, "last": as_day(get(st_mod.LAST)), "next": as_day(get(st_mod.NEXT))}


# ---------------------------------------------------------------------- the board
def people_of(rec: dict) -> list[tuple]:
    """[(first, last)] of everybody on the title, whose last names are kept out of Slack."""
    ow = (rec or {}).get("owner") or {}
    out = [(ow.get("first_name"), ow.get("last_name"))]
    for s in (rec or {}).get("secondary_owners") or []:
        if isinstance(s, dict):
            out.append((s.get("first_name"), s.get("last_name")))
    return [(f, n) for f, n in out if n]


def board_words(notes: list[dict], skip: list[str], people=()) -> dict:
    """{"last": the newest real note, "research": the research headline, "by" and "said": who logged the newest
    knock and the words they left with it, "seen": what the team last found at the house itself}."""
    rows = sorted(notes or [], key=lambda m: str(m.get("created") or ""), reverse=True)
    out = {"last": None, "research": "", "by": "", "said": "", "seen": ""}
    knock = False
    for m in rows:
        text = str(m.get("message") or "").strip()
        if not text:
            continue
        hit = _NOTE.match(text)
        if hit and not knock:                            # the newest knock only: an older one is not the last status
            knock = True
            out["by"] = (hit.group(3) or "").strip()
            words = _SAID.search(text)
            out["said"] = short(words.group(1), people) if words else ""
        if hit and not out["seen"] and st_mod.AT_HOME not in hit.group(4):
            found = hit.group(4).split(". ")[0].strip(" .")
            out["seen"] = "empty" if found in st_mod.EMPTY else "lived in" if found in st_mod.ANSWERED else ""
        if text.startswith(DEEP):
            if not out["research"]:
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                out["research"] = _cut(scrub(lines[1], people) if len(lines) > 1 else "", RESEARCH_CHARS)
            continue
        if out["last"] is None and not any(text.startswith(p) for p in skip):
            a = m.get("author") if isinstance(m.get("author"), dict) else {}
            out["last"] = {"day": str(m.get("created") or "")[:10], "by": str(a.get("first_name") or ""),
                           "text": short(text.replace("\n", " "), people)}
    return out


def _cut(text: str, n: int) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n - 3].rsplit(" ", 1)[0].rstrip(" ,;:.") + "..."


def short(text, people=()) -> str:
    """A person's words as the list shows them: one line, cut, no phone number, no owner's last name."""
    return _cut(scrub(text, people), BOARD_CHARS)


# ---------------------------------------------------------------------- one house
def make_ctx(crm, pol, st, now: datetime, run_id: str = ""):
    return stages.Ctx(policy=pol, stage=st, crm=crm, run_id=run_id or "door-%s" % uuid_mod.uuid4().hex[:8], now=now, live=False,
                      out=stages.Summary(stage=st.id, kind=st.kind, owner=st.owner, mode="plan", live=False))


def today_of(pol, now: datetime) -> date:
    return now.astimezone(ZoneInfo(getattr(pol, "tz", "") or "America/New_York")).date()


def sale_of(dates: dict, today: date, s: dict) -> date | None:
    """The next foreclosure sale on or after today, from the sale fields only (never a tax sale's)."""
    want = {str(f).strip().lower() for f in s["sale_fields"]}
    days = [d for f, v in (dates or {}).items() if str(f).strip().lower() in want for d in [as_day(v)] if d and d >= today]
    return min(days) if days else None


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def why_not(ctx, rec: dict, row: dict | None, s: dict, named: bool = False) -> tuple[str, str]:
    """(why this record is not knocked, the sign that its owner died), each '' when there is none. A house a person
    names skips the buy box and the list, never the safety gate and never the people rule."""
    if not (rec or {}).get("uuid"):
        return "the record could not be read", ""
    if sheet._is_company(rec.get("owner") or {}):
        return "a company or trust owns it", ""
    held, dead = estate.judge(ctx, rec, row)
    return held or ("" if named else _outside(rec, s)), dead


def _outside(rec: dict, s: dict) -> str:
    """Why this record is outside the buy box or off the list, or ''."""
    if s["lists"]:
        have = {t.strip().lower() for t in stages.gate._titles(rec.get("lists"))}
        if not have & {str(x).strip().lower() for x in s["lists"]}:
            return "not on the %s list" % " or ".join(str(x) for x in s["lists"])
    value = _num(rec.get("estimate_value"))
    if value is not None and value > float(s["max_value"]):
        return "over $%s" % "{:,.0f}".format(float(s["max_value"]))
    eq = _num(rec.get("equity_percent"))
    if eq is None and not s["unknown_equity"]:
        return "equity not known"
    if eq is not None and eq < float(s["min_equity_pct"]):
        return "under %g%% equity" % float(s["min_equity_pct"])
    return ""


def stop_from(rec: dict, sale: date | None, today: date, state: dict, words: dict) -> dict:
    """One house as the list keeps it. Nothing on it that is shown holds a phone number, an email or the owner's
    last name; `hide` is those names, so a note typed later can be cleaned the same way."""
    a = rec.get("address") or {}
    ow = rec.get("owner") or {}
    return {"record": rec["uuid"], "owner": str(ow.get("uuid") or ""), "street": scrub(a.get("street")),
            "city": scrub(a.get("city")), "st": str(a.get("state") or ""), "zip": str(a.get("postal_code") or a.get("zip5") or "")[:5],
            "lat": sheet._coord(a.get("latitude")), "lon": sheet._coord(a.get("longitude")),
            "sale": sale.isoformat() if sale else "", "left": (sale - today).days if sale else None,
            "ask": scrub(sheet.first_name(ow)), "attempts": state.get("attempts"), "last": state.get("status") or "",
            "last_day": state["last"].isoformat() if state.get("last") else "", "last_by": words.get("by") or "",
            "last_said": words.get("said") or "",
            "next": state["next"].isoformat() if state.get("next") else "", "board": words.get("last"),
            "research": words.get("research") or "", "state": "open", "seen": words.get("seen") or "",
            "at_home": bool(state.get("at_home")),
            "hide": [list(p) for p in people_of(rec)]}       # kept on this box only, to keep them out of what Slack shows


def read_house(ctx, crm, rec: dict, ids: dict, sale: date | None, today: date, s: dict, keep: dict | None = None) -> dict:
    """One house as the list keeps it. `keep` is handed the message board as it was read."""
    decedent = crm.custom_field_uuid(estate.DECEDENT)
    values = crm.field_values(rec["uuid"]) if any(ids.values()) or decedent else {}
    notes = crm.board(rec["uuid"])
    sign = "%s is the owner" % estate.DECEDENT if decedent and estate.owner_is(rec, values.get(decedent)) else estate.note_says(notes)
    stop = dict(stop_from(rec, sale, today, record_state(values, ids), board_words(notes, s["board_skip"], people_of(rec))), sign=sign)
    if keep is not None:
        keep["notes"] = notes
    return stop


def one_house(ctx, crm, rec: dict, row: dict | None, ids: dict, sale: date | None, today: date, s: dict,
              named: bool = False) -> tuple[dict | None, str]:
    """(the stop, "") or (None, why nobody goes). A house whose owner died, or may have, is never the stop itself."""
    from . import logbook
    why, dead = why_not(ctx, rec, row, s, named)
    if why:
        return None, why
    keep: dict = {}
    stop = read_house(ctx, crm, rec, ids, sale, today, s, keep)
    dead = dead or stop["sign"]
    if dead:
        return estate.visit(ctx, crm, rec, stop, dead, keep.get("notes") or [], s)
    here = door_of(stop)
    return (None, estate.TOLD) if any(same_place(here, d) for d in logbook.stopped_doors()) else (stop, "")


def waits(stop: dict, today: date) -> str:
    """Why a house that is safe to knock is not due today, or ''. What was found at one of the two doors says
    nothing about the other: an empty foreclosure house is the reason to go to the decision maker's."""
    if bool(stop.get("at_home")) != bool(stop.get("about")):
        return ""
    nxt = as_day(stop.get("next"))
    if nxt and nxt > today:
        return "comes back %s" % nice(nxt)
    if stop.get("last") in st_mod.ENDED and not nxt:
        return "last result was %s" % stop["last"].lower()
    return ""


def pick(crm, pol, st, now: datetime, *, limit: int = 0, breathe=None, skip: set | None = None) -> dict:
    """Today's houses: {"stops", "left_off": [{street, why}], "waiting": [...], "more": n, "problems": [...]}.
    The soonest sales first, up to `limit`. `breathe()` is called between houses, so a knock that lands
    while a list is being read is saved at once. `skip` is records already on an open list."""
    s = st_mod.settings(st)
    limit = int(limit or s["max_stops"])
    today = today_of(pol, now)
    ctx = make_ctx(crm, pol, st, now)
    out = {"stops": [], "left_off": [], "waiting": [], "more": 0, "problems": []}
    tid = crm.tag_uuid(str(s["tag"]))
    if not tid:
        out["problems"].append("there is no %s tag in this account" % s["tag"])
        return out
    rows = crm.rows({"all_tags": [tid], "must_not": {"any_property_status": stages.GONE_STATUSES}}, cap=2000)
    state = {"reads": 0, "max_reads": int(s["max_reads"])}
    near = []
    for row in rows:
        if breathe:
            breathe()
        u = row.get("uuid") or ""
        if skip and u in skip:
            continue
        try:
            dates = auctiontasks.sale_dates(ctx, u, state)
        except Exception as exc:  # noqa: BLE001
            _unreadable(exc)
            out["left_off"].append({"street": stages.addr(row), "why": "DataSift would not open it"})
            continue
        if dates is None:
            out["left_off"].append({"street": stages.addr(row), "why": "its sale date was not read (read cap)"})
            continue
        sale = sale_of(dates, today, s)
        if sale and int(s["min_days"]) <= (sale - today).days <= int(s["days"]):
            near.append((sale, u, row))
    near.sort(key=lambda x: (x[0], stages.addr(x[2])))
    ids = field_ids(crm)
    for sale, u, row in near:
        if breathe:
            breathe()
        if len(out["stops"]) >= limit:
            out["more"] += 1
            continue
        if state["reads"] >= state["max_reads"]:
            out["left_off"].append({"street": stages.addr(row), "why": "not read (read cap)"})
            continue
        state["reads"] += 1
        try:
            rec = crm.record(u)
            stop, why = one_house(ctx, crm, rec, row, ids, sale, today, s)
        except Exception as exc:  # noqa: BLE001
            _unreadable(exc)
            rec, stop, why = None, None, "DataSift would not open it"
        if why:
            out["left_off"].append({"street": stages.addr(rec or row), "why": why})
            continue
        late = waits(stop, today)
        if late:
            out["waiting"].append({"street": stop["street"], "why": late})
            continue
        out["stops"].append(stop)
    return out


def _unreadable(exc) -> None:
    """One record DataSift lists and will not open (a 403 or a 404), or that trips a mistake of ours, is left off the
    list. Anything else is DataSift itself being down, and the whole list is tried again."""
    from .logbook import OUR_OWN
    if isinstance(exc, OUR_OWN):
        log.exception("door knock: one house could not be judged and was left off")
        return
    if int(getattr(exc, "code", 0) or 0) not in (400, 403, 404):
        raise exc
    log.info("door knock: a record could not be opened (%s)", getattr(exc, "code", ""))


def named_house(crm, pol, st, now: datetime, text: str) -> tuple[dict | None, str]:
    """(stop, "") for a house a person names by address, DataSift link or id, or (None, why). Exactly one
    record, never a guess; the safety gate and the people rule still hold."""
    from ..autopilot.taxsale import find_record
    s = st_mod.settings(st)
    item = text.strip()
    m = re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", item, re.I)
    if m:
        u, why = m.group(0), ""
    else:
        street = item.split(",")[0].strip()
        z = re.search(r"\b(\d{5})(?:-\d{4})?\s*$", item)
        u, why = find_record(crm, street, "", z.group(1) if z else "")
        if not u and street[:1].isdigit():
            # "2380 samp" is a street with no ending: one record that starts that way is the house, two are a question.
            near = rows_by_prefix(crm, street)
            if len(near) == 1 and near[0].get("uuid"):
                u, why = near[0]["uuid"], ""
            elif len(near) > 1:
                return None, "more than one house starts that way: %s" % "; ".join(stages.addr(r) for r in near[:4])
    if not u:
        return None, why or "it is not in DataSift"
    try:
        rec = crm.record(u)
    except Exception as exc:  # noqa: BLE001
        _unreadable(exc)
        return None, "DataSift would not open it"
    ctx = make_ctx(crm, pol, st, now)
    bad, _ = why_not(ctx, rec, None, s, named=True)
    if bad:
        return None, bad
    today = today_of(pol, now)
    dates = auctiontasks.sale_dates(ctx, u, {"reads": 0, "max_reads": 5}, fresh_only=False) or {}
    return one_house(ctx, crm, rec, None, field_ids(crm), sale_of(dates, today, s), today, s, named=True)


def street_matches(crm, text: str, limit: int = 4) -> list[str]:
    """Streets in the account that start like this, for a question back ("which one?")."""
    try:
        rows = rows_by_prefix(crm, text, limit)
    except Exception as exc:  # noqa: BLE001  (a hint, never worth failing a message over)
        log.info("door knock: no street hint (%s)", str(exc)[:100])
        return []
    return [stages.addr(r) for r in rows]


def rows_by_prefix(crm, text: str, limit: int = 4) -> list[dict]:
    return crm.search({"property_type": "clean", "search": "address_prefix:%s" % text.strip()}, limit=limit)[1]


# ---------------------------------------------------------------------- where the route starts
START_KEY = "door:start"


def start_point(text: str = "") -> dict | None:
    """Where the route starts: what was typed, else the saved start, else the box's own setting."""
    t = text or store.kv_get(START_KEY) or str(sheet.setting("AGENTS_DOORKNOCK_START", ""))
    return sheet.start_point(t)


def _place(stop: dict) -> dict:
    """A map position for a house whose record has none, from the free Census geocoder."""
    if stop.get("lat") is not None or str(sheet.setting("AGENTS_DOORKNOCK_GEOCODER", "census")).lower() == "off":
        return stop
    try:
        got = (sheet.GEOCODE or sheet.census_geocode)(", ".join(x for x in (stop["street"], stop["city"], stop.get("st"), stop["zip"]) if x))
    except Exception:  # noqa: BLE001  (a geocoder that is down only moves this house to the end)
        got = None
    if got:
        stop["lat"], stop["lon"] = float(got[0]), float(got[1])
    return stop


def _path(start, order: list[dict]) -> float:
    pts = ([start] if start else []) + [(s["lat"], s["lon"]) for s in order]
    return sum(sheet.miles(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def untangle(start, order: list[dict]) -> list[dict]:
    """Take the crossings out of a route (2-opt on an open path): reverse a run whenever that is shorter."""
    best = list(order)
    improved = True
    while improved and len(best) > 2:
        improved = False
        for i in range(0 if start else 1, len(best) - 1):
            for j in range(i + 1, len(best)):
                trial = best[:i] + best[i:j + 1][::-1] + best[j + 1:]
                if _path(start, trial) + 1e-9 < _path(start, best):
                    best, improved = trial, True
    return best


def put_in_order(stops: list[dict], start: dict | None, first: int = 1) -> tuple[list[dict], int, list]:
    """(the houses numbered in driving order from `first`, the drive in miles, the whole-route links)."""
    houses = [_place(dict(s, days_left=s.get("left"))) for s in stops]
    order, _ = sheet.route(start, houses)
    placed = [s for s in order if s.get("lat") is not None]
    rest = [s for s in order if s.get("lat") is None]
    origin = (start["lat"], start["lon"]) if start and start.get("lat") is not None else None
    placed = untangle(origin, placed)
    miles = int(round(_path(origin, placed) * float(sheet.setting("AGENTS_DOORKNOCK_ROAD_FACTOR", 1.3))))
    final = placed + rest
    for i, s in enumerate(final, max(1, int(first))):
        s["n"] = i
        s.pop("leg", None)
        s.pop("days_left", None)
    return final, miles, [[label, url] for label, url in sheet.map_links(start if origin else None, final)]


# ---------------------------------------------------------------------- links and words
def directions(stop: dict) -> str:
    """Google Maps turn-by-turn to this house, by its address, from wherever the phone is."""
    where = ", ".join(x for x in (stop.get("street"), stop.get("city"), " ".join(y for y in (stop.get("st"), stop.get("zip")) if y)) if x)
    return "https://www.google.com/maps/dir/?api=1&travelmode=driving&dir_action=navigate&destination=" + urllib.parse.quote(where)


def nice(d: date, weekday: bool = False) -> str:
    return "%s%s %d" % ((d.strftime("%a") + " ") if weekday else "", d.strftime("%b"), d.day)


def clock(dt: datetime, tz: str = "America/New_York") -> str:
    t = dt.astimezone(ZoneInfo(tz))
    return "%d:%02d%s" % (t.hour % 12 or 12, t.minute, "am" if t.hour < 12 else "pm")


def where(stop: dict) -> str:
    return ", ".join(x for x in (stop.get("street"), stop.get("city")) if x) or "this house"


def label(stop: dict) -> str:
    """The house by its street, and for a decision maker's house the one it is about."""
    street = stop.get("street") or "this house"
    return "%s (for %s)" % (street, stop["about"].split(",")[0]) if stop.get("about") else street


# How one street is spelled two ways, beyond what the parser needs.
_WIDE = {"MOUNT": "MT", "MOUNTAIN": "MTN", "SAINT": "ST", "FORT": "FT", "HEIGHTS": "HTS", "HEIGHT": "HTS", "SPRINGS": "SPGS", "SPRING": "SPG", "VALLEY": "VLY",
         "RIDGE": "RDG", "CREEK": "CRK", "LAKE": "LK", "GROVE": "GRV", "MEADOWS": "MDWS", "MEADOW": "MDW", "HILLS": "HLS", "HILL": "HL", "VIEW": "VW", "CENTER": "CTR",
         "STATION": "STA", "JUNCTION": "JCT", "FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH", "FIFTH": "5TH", "SIXTH": "6TH", "SEVENTH": "7TH",
         "EIGHTH": "8TH", "NINTH": "9TH", "TENTH": "10TH"}
_UNIT = re.compile(r"(?:\b(?:APT|APARTMENT|UNIT|STE|SUITE|LOT|TRLR)\b\.?\s*#?\s*|#\s*)([A-Z0-9-]+)")
SAME_SPOT, FAR_APART = 0.05, 1.0         # miles between two map positions


def door_of(stop: dict) -> dict:
    """One door, in the facts that tell it from another. Kept with a knock."""
    from .words import _addr
    num, dirs, name, kind = _addr(stop)
    unit = _UNIT.search(str(stop.get("street") or "").upper())
    return {"num": num, "name": " ".join(_WIDE.get(w, w) for w in name), "dirs": " ".join(sorted(dirs)), "kind": kind, "unit": unit.group(1) if unit else "",
            "zip": str(stop.get("zip") or "").strip()[:5], "city": str(stop.get("city") or "").strip().lower(), "lat": stop.get("lat"), "lon": stop.get("lon")}


def same_place(a: dict, b: dict) -> bool:
    """Are these one door (door_of)? The same number, unit and street, in one zip (or town, when a zip is missing), or the
    same number on one spot of the map however the street is spelled. Two families' 100 Example St are never one."""
    if not a.get("num") or a["num"] != b.get("num") or a["unit"] != b["unit"]:
        return False
    if None not in (a["lat"], a["lon"], b["lat"], b["lon"]):
        off = sheet.miles((a["lat"], a["lon"]), (b["lat"], b["lon"]))
        if off <= SAME_SPOT or off > FAR_APART:
            return off <= SAME_SPOT
    if not a["name"] or a["name"] != b["name"] or any(a[k] and b[k] and a[k] != b[k] for k in ("kind", "dirs")):
        return False
    return a["zip"] == b["zip"] if a["zip"] and b["zip"] else bool(a["city"]) and a["city"] == b["city"]


def people(stop: dict) -> list[str]:
    """Who this card is about: the decision maker at their own door, else everybody on the house's title."""
    return [stop["dm"]] if stop.get("dm") else [" ".join(str(x) for x in pair if x) for pair in stop.get("hide") or []]


def same_door(a: dict, b: dict) -> bool:
    """Are these two cards for one house the same door? The empty house and the decision maker's are not."""
    return bool(a.get("about")) == bool(b.get("about"))


def home(stop: dict) -> str:
    """Where a decision maker's house is, for the note on the record. '' at the foreclosure house itself."""
    return where(stop) if stop.get("about") else ""


def channel() -> str:
    """The door-knock channel's id, or ''. Never one of the team's other channels: in the door-knock channel every
    message is read as news from a door, so a wrong id here would take that channel over."""
    ch = getattr(config, "SLACK_DOORKNOCK_CHANNEL", "") or ""
    return "" if ch in {config.SLACK_CHANNEL, config.SLACK_PIPELINE_CHANNEL, config.SLACK_ISSUES_CHANNEL, config.SLACK_SALES_CHANNEL,
                        config.SLACK_MARKETING_CHANNEL, config.SLACK_OPS_CHANNEL} else ch
