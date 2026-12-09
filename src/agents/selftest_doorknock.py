"""Door knocking in Slack, saved on the DataSift record (src/agents/doorknock).

Zero network: a fake Slack and a fake DataSift that can fail at any write, land a write and then time out,
or be changed by a person in between. Every name and street here is invented.
"""
from __future__ import annotations

import copy
import json
import re
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config

ET = ZoneInfo("America/New_York")
NOW = datetime(2026, 12, 3, 14, 14, tzinfo=ET)         # a Thursday, 2:14pm
CH = "CDOOR"
PHONE = re.compile(r"\d{3}[\s.\-)]*\d{3}[\s.\-]*\d{4}")


class Boom(Exception):
    def __init__(self, code=0, said="boom"):
        self.code, self.body = code, said
        super().__init__(said)


class FakeResp:
    headers: dict = {}

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


class FakeSlack:
    def __init__(self):
        self.calls, self.fail, self.n = [], {}, 0

    def post(self, url, json=None, timeout=None, headers=None):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, copy.deepcopy(json or {})))
        if method in self.fail:
            return FakeResp({"ok": False, "error": self.fail[method]})
        self.n += 1
        return FakeResp({"ok": True, "ts": "1900.%04d" % self.n})

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append((url.rsplit("/", 1)[-1], dict(params or {})))
        return FakeResp({"ok": False, "error": "missing_scope"})

    def sent(self, method="chat.postMessage"):
        return [p for m, p in self.calls if m == method]

    def last_text(self):
        return (self.sent() or [{"text": ""}])[-1]["text"]


def rec(u, street, first="Maria", last="Alpha", company="", status="", tags=("Auction Soon",), lists=("Foreclosure",), value=250000,
        equity=40.0, lat=35.9, lon=-83.9, phones=True, owner="", city="Knoxville"):
    return {"uuid": u, "status": status or None, "tags": [{"title": t} for t in tags], "lists": [{"title": t} for t in lists],
            "estimate_value": value, "equity_percent": equity, "mls": "Off Market", "assigned_to": None,
            "address": {"street": street, "city": city, "state": "TN", "postal_code": "37917", "latitude": lat, "longitude": lon},
            "owner": {"uuid": owner or "o-%s" % u, "first_name": first, "last_name": last, "company": company,
                      "phones": [{"number": "8650005501", "status": "UNKNOWN", "tags": []}] if phones else []}}


class FakeCRM:
    """DataSift's side: records, the four fields, the board. `fail` maps a method to a list of outcomes for its
    next calls: an exception to raise before the write, ("after", exc) to land the write and then raise."""

    FIELDS = {"Door Knock Attempts": "f-n", "Door Knock Status": "f-s", "Last Door Knock": "f-l", "Next Door Knock": "f-x"}

    def __init__(self, records):
        self.r = {x["uuid"]: copy.deepcopy(x) for x in records}
        self.v = {u: {"f-other": "kept"} for u in self.r}
        self.notes = {u: [] for u in self.r}
        self.fail, self.calls, self.tag_titles = {}, [], {"Auction Soon"}
        self.fields = dict(self.FIELDS)
        self.n = 0

    def _go(self, name, do):
        out = (self.fail.get(name) or [None])
        step = out.pop(0) if self.fail.get(name) else None
        self.calls.append(name)
        if isinstance(step, tuple):
            do()
            raise step[1]
        if isinstance(step, Exception):
            raise step
        return do()

    def writes(self):
        return [c for c in self.calls if c not in ("record", "field_values", "board", "rows", "owner_records", "search")]

    def tag_uuid(self, t):
        return "t-" + t if t in self.tag_titles else ""

    def custom_field_uuid(self, label):
        return self.fields.get(label, "")

    def rows(self, must, cap=2000):
        self.calls.append("rows")
        return [copy.deepcopy(x) for x in self.r.values() if any(t["title"] == "Auction Soon" for t in x["tags"])]

    def search(self, must, limit=25, offset=0):
        self.calls.append("search")
        q = str(must.get("search") or "").replace("address_prefix:", "").strip().lower()
        hits = [copy.deepcopy(x) for x in self.r.values() if q and x["address"]["street"].lower().startswith(q)]
        return len(hits), hits

    def record(self, u):
        return self._go("record", lambda: copy.deepcopy(self.r.get(u) or {}))

    def field_values(self, u):
        return self._go("field_values", lambda: dict(self.v.get(u, {})))

    def set_field_values(self, u, values):
        def do():
            for k, val in values.items():
                self.v[u][k] = val if val != "" else None
        return self._go("set_field_values", do)

    def set_custom_field(self, u, k, val):
        def do():
            self.v[u][k] = val or None
        return self._go("set_custom_field", do)

    def board(self, u, limit=50):
        return self._go("board", lambda: copy.deepcopy(self.notes.get(u, [])))

    def note_once(self, u, text):
        def do():
            self.n += 1
            self.notes[u].append({"uuid": "n-%d" % self.n, "message": text, "created": "2026-12-03T19:%02d:00Z" % self.n,
                                  "author": {"first_name": "Key"}})
            return "n-%d" % self.n
        return self._go("note_once", do)

    def delete_note(self, u, nid):
        def do():
            had = len(self.notes[u])
            self.notes[u] = [m for m in self.notes[u] if m["uuid"] != nid]
            return len(self.notes[u]) < had
        return self._go("delete_note", do)

    def set_status(self, u, s):
        def do():
            self.r[u]["status"] = s
        return self._go("set_status", do)

    def add_tags(self, u, add, rec_=None):
        def do():
            for t in add:
                if t not in [x["title"] for x in self.r[u]["tags"]]:
                    self.r[u]["tags"].append({"title": t})
        return self._go("add_tags", do)

    def remove_tags(self, u, drop):
        def do():
            self.r[u]["tags"] = [x for x in self.r[u]["tags"] if x["title"] not in drop]
        return self._go("remove_tags", do)

    def add_lists(self, u, add):
        def do():
            self.r[u]["lists"] += [{"title": t} for t in add]
        return self._go("add_lists", do)

    def remove_lists(self, u, drop):
        def do():
            self.r[u]["lists"] = [x for x in self.r[u]["lists"] if x["title"] not in drop]
        return self._go("remove_lists", do)

    def owner_records(self, owner, cap=50):
        self.calls.append("owner_records")
        return [copy.deepcopy(x) for x in self.r.values() if x["owner"]["uuid"] == owner]

    def users(self):
        return [{"uuid": "u-avery", "first_name": "Avery", "is_active": True}]

    def assign(self, u, who):
        def do():
            self.r[u]["assigned_to"] = who
        return self._go("assign", do)

    # what the tests read
    def tags(self, u):
        return {t["title"] for t in self.r[u]["tags"]}

    def lists_of(self, u):
        return {t["title"] for t in self.r[u]["lists"]}

    def attempts(self, u):
        return self.v[u].get("f-n")


HOUSES = [
    rec("h1", "100 Example St", "Maria", lat=35.901, lon=-83.901),
    rec("h2", "200 Example Ave", "Robin", lat=35.960, lon=-83.960),
    rec("h3", "300 Example Rd", "Casey", lat=35.903, lon=-83.903),
    rec("h4", "3 Example Way", "Jordan", lat=35.990, lon=-83.990),
]
SALES = {"h1": "2026-12-10", "h2": "2026-12-20", "h3": "2026-12-28", "h4": "2026-12-30"}


class World:
    """One fresh database, one fake Slack, one fake DataSift, one clock."""

    def __init__(self, tmp: Path, name: str, records=HOUSES, sales=None, mode="live", box="free"):
        from . import slack_app, store
        from .autopilot import ledger, policy
        from .doorknock import logbook
        config.DATA_DIR = Path(tmp) / ("door-" + name)
        config.DB_PATH = config.DATA_DIR / "agents.db"
        store.init()
        self.clock = [NOW]
        self.slack, self.crm = FakeSlack(), FakeCRM(records)
        slack_app._http = self.slack
        slack_app._SCOPES.update(at=0.0, set=None)
        config.SLACK_BOT_TOKEN, config.SLACK_DOORKNOCK_CHANNEL, config.MODE = "xoxb-test", CH, box
        self.alerts = []
        logbook.NOW = lambda: self.clock[0].astimezone(timezone.utc)
        logbook.CRM_FACTORY = lambda: self.crm
        logbook.ALERT = lambda t: self.alerts.append(t)
        self.set_mode(mode)
        for u, d in (sales or SALES).items():
            ledger.set_fact(u, "auction_dates", d if isinstance(d, dict) else {"Foreclosure Date": d})
        self.seq = 0

    def set_mode(self, mode):
        from .autopilot import policy
        from .doorknock import logbook
        logbook.POLICY = policy.parse({
            "business": {"timezone": "America/New_York", "hours": "08:00-18:00", "days": "Mon-Fri"}, "caps": {"daily_usd": 25},
            "people": {"callers": [{"name": "Avery", "uuid": "u-avery"}]},
            "stages": {"door_knocks": {"kind": "doorknocks", "owner": "sales", "mode": mode, "schedule": ["08:15 Mon-Fri"],
                                       "lead_to": "Avery", "read_fields": False}}},
            {"analysis", "research", "sales", "ops"})

    def wait(self, **kw):
        self.clock[0] = self.clock[0] + timedelta(**kw)

    def run(self):
        from .doorknock import worker
        for _ in range(12):
            if not worker.step():
                break

    def build(self, **kw):
        from .doorknock import build, chat
        build.run(dict({"source": "asked", "thread": "", "ts": "1"}, **kw))
        return chat.lists.newest_open(CH)

    def buttons(self):
        from . import store
        store.kv_set("door:buttons", "on")

    def say(self, text, user="U1", thread="", ts=""):
        from .doorknock import chat
        self.seq += 1
        ts = ts or "2000.%04d" % self.seq
        chat.keep("events_api", {"event": {"type": "message", "channel": CH, "ts": ts, "thread_ts": thread, "user": user, "text": text}})
        self.run()
        return ts

    def tap(self, lst, record, what="quick", value="packet", user="U1", at="", run=True, name="sam"):
        from .doorknock import chat
        self.seq += 1
        payload = {"type": "block_actions", "trigger_id": "trig-%d" % self.seq, "user": {"id": user, "name": name}, "channel": {"id": CH},
                   "message": {"ts": lst["ts"] if lst else ""},
                   "actions": [{"action_id": "door:%s" % what, "block_id": "door|%d|%s" % ((lst or {}).get("id") or 0, record),
                                "action_ts": at or "3000.%04d" % self.seq,
                                **({"selected_option": {"value": value}} if what in ("other", "fix") else {"value": value})}]}
        taken = chat.keep("interactive", payload)
        chat.after(payload)
        if run:
            self.run()
        return taken

    def form(self, lst, record, code, note="", back="", user="U1", pick="", vid=""):
        from .doorknock import chat
        self.seq += 1
        vals = {"note": {"text": {"type": "plain_text_input", "value": note or None}}}
        if pick:
            vals["result"] = {"pick": {"selected_option": {"value": pick}}}
        if back:
            vals["back"] = {"day": {"selected_date": back}}
        chat.keep("interactive", {"type": "view_submission", "user": {"id": user, "name": "sam"}, "view": {
            "id": vid or "V%d" % self.seq, "callback_id": "door:form", "state": {"values": vals},
            "private_metadata": json.dumps({"l": lst["id"], "r": record, "c": CH, "t": lst["ts"], "code": code})}})
        self.run()

    def knocks(self, u=""):
        from .doorknock import logbook
        return logbook._rows("SELECT * FROM door_knocks WHERE (?='' OR record_uuid=?) ORDER BY id", (u, u))

    def drawn(self):
        """The list as it last went to Slack: (text of every block, blocks)."""
        p = [p for m, p in self.slack.calls if m in ("chat.postMessage", "chat.update") and p.get("blocks")
             and (p["blocks"][0].get("type") == "header")]
        blocks = p[-1]["blocks"] if p else []
        return json.dumps(blocks), blocks


def run(check, tmp: Path) -> None:
    from . import slack_app, slack_socket
    from .doorknock import build, chat, logbook, reader
    names = ("DATA_DIR", "DB_PATH", "SLACK_BOT_TOKEN", "SLACK_DOORKNOCK_CHANNEL", "MODE", "LIVE_STAGES", "USE_LLM", "SLACK_CHANNEL")
    keep = {k: getattr(config, k) for k in names}
    saved = (slack_app._http, logbook.NOW, logbook.POLICY, logbook.CRM_FACTORY, logbook.ALERT, reader.ASK, build.BREATHE,
             slack_socket.KEEP, slack_socket.AFTER, dict(slack_app._SCOPES))
    config.LIVE_STAGES, config.USE_LLM, config.SLACK_CHANNEL = frozenset(), False, "CTEAM"
    reader.ASK = None
    import os
    os.environ["AGENTS_DOORKNOCK_GEOCODER"] = "off"
    try:
        _picking(check, tmp)
        _listing(check, tmp)
        _saving(check, tmp)
        _crashes(check, tmp)
        _repeats(check, tmp)
        _effects(check, tmp)
        _undoing(check, tmp)
        _practice(check, tmp)
        _typing(check, tmp)
        _reading(check, tmp)
        _which_house(check, tmp)
        _answers_kept(check, tmp)
        _posts_fail(check, tmp)
        _refusals(check, tmp)
        _undo_exact(check, tmp)
        _chatter(check, tmp)
        _second_pass(check, tmp)
        _owner_died(check, tmp)
        _forms(check, tmp)
        _arrivals(check, tmp)
        _stage(check, tmp)
        _edges(check, tmp)
    finally:
        os.environ.pop("AGENTS_DOORKNOCK_GEOCODER", None)
        (slack_app._http, logbook.NOW, logbook.POLICY, logbook.CRM_FACTORY, logbook.ALERT, reader.ASK, build.BREATHE,
         slack_socket.KEEP, slack_socket.AFTER) = saved[:9]
        slack_app._SCOPES.update(saved[9])
        for k, v in keep.items():
            setattr(config, k, v)


# ---------------------------------------------------------------------- which houses
def _picking(check, tmp):
    from .doorknock import doors, logbook
    print("  which houses")
    recs = [
        rec("a", "100 Example St", lat=35.901, lon=-83.901), rec("b", "110 Example St", value=900000), rec("c", "120 Example St", equity=12.0),
        rec("d", "130 Example St", equity=None, lat=35.95, lon=-83.95), rec("e", "140 Example St", company="Example Holdings LLC", first="", last=""),
        rec("f", "150 Example St", tags=("Auction Soon", "Do Not Market")), rec("g", "160 Example St", status="new_lead"),
        rec("h", "170 Example St"), rec("i", "180 Example St"), rec("j", "190 Example St", lists=("Tax Sale",)), rec("k", "195 Example St"),
        rec("m", "197 Example St"), rec("n", "199 Example St", lat=None, lon=None)]
    sales = {x["uuid"]: "2026-12-12" for x in recs}
    sales.update(h="2026-12-03", i="2027-03-01", k={"tax_auction_date": "2026-12-12", "Tax Auction Date": "2026-12-12"})
    w = World(tmp, "pick", recs, sales)
    w.crm.v["m"].update({"f-n": "2", "f-s": "No answer", "f-x": "2026-12-05"})
    got = doors.pick(w.crm, logbook.policy(), logbook.stage(), logbook.now())
    on = {s["street"] for s in got["stops"]}
    check(on == {"100 Example St", "130 Example St", "199 Example St"},
          "a foreclosure sale 1 to 45 days out, inside the buy box, an unknown equity kept: %r" % sorted(on))
    why = {x["street"]: x["why"] for x in got["left_off"]}
    check(why.get("110 Example St, Knoxville") == "over $700,000" and why.get("120 Example St, Knoxville") == "under 20% equity"
          and "company" in why.get("140 Example St, Knoxville", "") and "Do Not Market" in why.get("150 Example St, Knoxville", "")
          and "already a lead" in why.get("160 Example St, Knoxville", "") and "Foreclosure list" in why.get("190 Example St, Knoxville", ""),
          "each house left off says why: %r" % why)
    check("170 Example St" not in on and "180 Example St" not in on and "195 Example St" not in on,
          "a sale today, a sale too far out, and a tax sale's date are never knocked as foreclosures")
    check(got["waiting"] == [{"street": "197 Example St", "why": "comes back Dec 5"}], "a house waits until its Next Door Knock date")
    w.wait(days=2)
    check("197 Example St" in {s["street"] for s in doors.pick(w.crm, logbook.policy(), logbook.stage(), logbook.now())["stops"]},
          "and is due again on that date")
    order, miles, maps = doors.put_in_order(got["stops"], {"label": "x", "lat": 35.9, "lon": -83.9, "how": "given"})
    check([s["n"] for s in order] == [1, 2, 3] and order[0]["street"] == "100 Example St" and order[-1]["street"] == "199 Example St"
          and miles > 0 and len(maps) == 1 and all("days_left" not in s for s in order),
          "driving order from the start, numbered, a house with no map position last")
    s = order[0]
    url = doors.directions(s)
    check(url.startswith("https://www.google.com/maps/dir/?api=1&travelmode=driving&dir_action=navigate&destination=")
          and "100%20Example%20St" in url and "TN%2037917" in url, "directions open turn-by-turn to the address: %r" % url)
    blob = json.dumps([{k: v for k, v in x.items() if k != "hide"} for x in got["stops"]])
    check(not PHONE.search(blob) and "Alpha" not in blob and got["stops"][0]["hide"] == [["Maria", "Alpha"]],
          "nothing the list shows holds a phone number or a last name; the names to hide are kept beside it")
    far = [{"record": str(i), "street": "%d Example St" % i, "lat": 35.9 + (i % 2) * 0.05, "lon": -83.9 + i * 0.01, "left": 9} for i in range(8)]
    straight, _, _ = doors.put_in_order(far, {"label": "", "lat": 35.9, "lon": -83.9, "how": "given"})
    nearest, _ = doors.sheet.route({"lat": 35.9, "lon": -83.9}, far)
    check(doors._path((35.9, -83.9), straight) <= doors._path((35.9, -83.9), nearest) + 1e-9, "untangling never makes the drive longer")
    board = [{"message": "Foreclosure | Auction: 12/12/2026", "created": "2026-12-02T10:00:00Z", "author": {"first_name": "Key"}},
             {"message": "Spoke to the sister, call her at 865-000-5502 after 5", "created": "2026-12-01T10:00:00Z", "author": {"first_name": "Sam"}},
             {"message": "[Deep prospecting v5] 2026-11-13\nLiving owner, not an heir case: call Maria directly.", "created": "2026-11-13T10:00:00Z",
              "pinned": True}, {"message": "Door knock attempt 2, Wed Dec 2 5:10 PM, Lee: No answer.", "created": "2026-12-02T22:10:00Z"}]
    b = doors.board_words(board, logbook.st_mod.settings(None)["board_skip"])
    check(b["last"]["text"].startswith("Spoke to the sister") and not PHONE.search(b["last"]["text"]) and b["last"]["by"] == "Sam"
          and b["research"].startswith("Living owner") and b["by"] == "Lee",
          "the last status is the newest real note, its phone number taken out; the machine's own lines are passed over: %r" % b)
    skip = logbook.st_mod.settings(None)["board_skip"]
    old = {"message": "Door knock attempt 1, Mon Nov 30 4:02 PM, Dana: Talked to owner. Note: old words.", "created": "2026-11-30T21:02:00Z"}
    new = {"message": "Door knock attempt 2, Wed Dec 2 5:10 PM, Lee: Talked to owner. Note: wife said call Thursday, 865-000-5502. Go back Thu Dec 10.",
           "created": "2026-12-02T22:10:00Z"}
    b = doors.board_words([old, new], skip)
    check(b["by"] == "Lee" and b["said"].startswith("wife said call Thursday") and "Go back" not in b["said"] and not PHONE.search(b["said"]),
          "the last knock's own words are read off the board, without the go-back day and without a phone number: %r" % b)
    b = doors.board_words([old, {"message": "Door knock attempt 2, Wed Dec 2 5:10 PM: No answer.", "created": "2026-12-02T22:10:00Z"}], skip)
    check(b["by"] == "" and b["said"] == "", "a newest knock with no name and no words never borrows an older one's: %r" % b)


# ---------------------------------------------------------------------- the list in Slack
def _listing(check, tmp):
    from . import slack_app, store
    from .doorknock import build, chat, lists, screen
    print("  the list in slack")
    w = World(tmp, "list")
    w.crm.v["h1"].update({"f-n": "1", "f-s": "No answer, left packet", "f-l": "2026-11-30"})
    w.crm.notes["h1"] = [{"message": "Door knock attempt 1, Mon Nov 30 4:02 PM, Dana: No answer, left packet. Note: dog in the yard.",
                          "created": "2026-11-30T21:02:00Z"}]
    w.build()
    text, blocks = w.drawn()
    check(blocks[0]["text"]["text"] == "Door list, Thu Dec 3" and "4 houses" in text and "Next is attempt 2" in text
          and "Last knock Nov 30: No answer, left packet (Dana)." in text and "dog in the yard" in text,
          "the list shows each house's attempts, last status and what was said")
    check("door:quick" not in text and "|Directions>" in text and "/records/properties/h1|Open record>" in text,
          "before a tap has ever arrived the result buttons are left out and the links are plain links")
    check(any("Turn on the buttons" in json.dumps(p) for p in w.slack.sent()), "one test button is offered, so the buttons can prove themselves")
    w.tap(None, "test", what="test", value="on")
    text, blocks = w.drawn()
    check(chat.buttons_on() and "door:quick" in text and "door:other" in text, "the first tap turns the buttons on and the list is drawn again")
    acts = [b for b in blocks if b["type"] == "actions" and "h1" in b["block_id"]][0]["elements"]
    check([e.get("text", {}).get("text") or e["placeholder"]["text"] for e in acts] ==
          ["Directions", "Open record", "No answer, left packet", "Other result"]
          and acts[1]["url"] == "https://app.reisift.io/records/properties/h1", "each house has its four buttons")
    check(not PHONE.search(text) and "Alpha" not in text and chr(0x2014) not in text, "no phone number, last name or long dash is on the list")

    print("  slack's limits")
    many = [rec("m%02d" % i, "%d Example Boulevard North West" % (100 + i), lat=35.9 + i / 100, lon=-83.9) for i in range(20)]
    for m in many:
        m["owner"]["uuid"] = "o-" + m["uuid"]
    w2 = World(tmp, "limits", many, {m["uuid"]: "2026-12-20" for m in many})
    w2.buttons()
    for m in many:
        w2.crm.notes[m["uuid"]] = [{"message": "x" * 900, "created": "2026-12-01T10:00:00Z", "author": {"first_name": "Sam"}}]
    lst = w2.build(limit=20)
    _, blocks = w2.drawn()
    check(len(lists.stops(lst)) == 20 and len(blocks) <= 50, "twenty houses fit in one Slack message (%d blocks)" % len(blocks))
    for m in many[:15]:
        w2.tap(lst, m["uuid"])
    _, blocks = w2.drawn()
    bad = []
    for b in blocks:
        if b["type"] == "section" and len(b["text"]["text"]) > 3000:
            bad.append("section")
        for e in b.get("elements") or []:
            if len((e.get("text") or {}).get("text", "") if isinstance(e.get("text"), dict) else "") > 75 or len(e.get("url") or "") > 3000:
                bad.append("button")
            for o in e.get("options") or []:
                if len(o["text"]["text"]) > 75 or len(o["value"]) > 75:
                    bad.append("option")
            if len(e.get("options") or []) > 100:
                bad.append("options")
        if len(b.get("block_id") or "") > 255 or (b["type"] == "actions" and len(b["elements"]) > 25):
            bad.append("block")
    ids = [b.get("block_id") for b in blocks if b.get("block_id")]
    check(not bad and len(ids) == len(set(ids)) and len(blocks) <= 50, "every block stays inside Slack's limits: %r" % bad)

    print("  one list at a time")
    w = World(tmp, "again")
    w.buttons()
    w.build()
    n = len(w.slack.sent())
    first = chat.lists.newest_open(CH)
    w.say("list")
    second = chat.lists.newest_open(CH)
    check(second["id"] != first["id"] and lists.get(first["id"])["status"] == "closed" and len(w.slack.sent()) > n,
          "asking again posts a new list and closes the old one")
    old = [p for m, p in w.slack.calls if m == "chat.update" and p["ts"] == first["ts"]][-1]
    check("door:quick" not in json.dumps(old["blocks"]) and "The new list is below" in json.dumps(old["blocks"]),
          "the closed list loses its buttons, so nobody taps a stale one")
    w.slack.fail["chat.update"] = "message_not_found"
    posts = len(w.slack.sent())
    lists.put(second, dirty=1)
    w.tap(second, "h2")
    check(len(w.slack.sent()) > posts and chat.lists.newest_open(CH)["ts"] != second["ts"], "a list whose message was deleted is posted again")
    w.slack.fail.clear()

    w = World(tmp, "stale")
    w.buttons()
    first = w.build()
    second = w.build()
    w.tap(first, "h1")
    check(lists.stop_of(chat.lists.newest_open(CH), "h1")["state"] == "done" and w.crm.attempts("h1") == "1" and second["id"] != first["id"],
          "a tap on a list that was just closed lands on the open one")

    print("  nothing due")
    w3 = World(tmp, "nothing", [rec("z", "9 Example Ln")], {"z": "2026-12-20"})
    w3.crm.v["z"].update({"f-n": "1", "f-s": "Vacant"})
    w3.build()
    check("No house is due to knock today." in w3.slack.last_text() and "last result was vacant" in w3.slack.last_text()
          and not chat.lists.newest_open(CH), "with nothing due there is no list, and it says why: %r" % w3.slack.last_text())
    n = len(w3.slack.sent())
    build.run({"source": "stage"})
    check(len(w3.slack.sent()) == n + 1 and w3.slack.sent()[-1]["text"].startswith("No house is due") and not w3.slack.sent()[-1].get("thread_ts"),
          "a morning with nothing due says so in the channel: silence would look like a list that broke")
    w3.say("add 9 Example Ln")
    lst = chat.lists.newest_open(CH)
    check(lst and [s["street"] for s in lists.stops(lst)] == ["9 Example Ln"] and "Added 9 Example Ln as house 1." in w3.slack.last_text(),
          "a person can add a house back by hand")
    w3.say("add 999 Nowhere Example Rd")
    check("I did not add" in w3.slack.last_text(), "an address that is not in DataSift is not added")
    check(slack_app.clean_blocks([{"type": "section", "text": {"type": "mrkdwn", "text": "a" + chr(0x2014) + "b"}}])[0]["text"]["text"] == "a, b",
          "a long dash never reaches Slack inside a block")
    check(screen.parse_block("door|12|h1|3") == (12, "h1") and screen.parse_block("door|x|h1") == (0, "") and screen.parse_block("other") == (0, ""),
          "a block id is read back, and a strange one is refused")
    store.kv_set("door:start", "")
    check(build.nothing_due({"waiting": [], "left_off": [], "more": 0}, True) == "No more houses are due.", "more says when there are no more")


# ---------------------------------------------------------------------- saving
def _saving(check, tmp):
    from .autopilot import ledger
    from .doorknock import logbook
    print("  a knock saved")
    w = World(tmp, "save")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1")
    v, notes = w.crm.v["h1"], w.crm.notes["h1"]
    check(v["f-n"] == "1" and v["f-s"] == "No answer, left packet" and v["f-l"] == "2026-12-03" and v["f-x"] == "2026-12-04"
          and v["f-other"] == "kept", "one tap saves the attempt, the status, the date and when to go back (a day, inside the last week): %r" % v)
    check([m["message"] for m in notes] == ["Door knock attempt 1, Thu Dec 3 2:14 PM, Sam: No answer, left packet."],
          "and one note on the message board: %r" % [m["message"] for m in notes])
    text, _ = w.drawn()
    check("*100 Example St*, 2:14pm, attempt 1, No answer, left packet (Sam). Saved." in text and "3 to go" in text,
          "the list shows it done and gets shorter")
    k = w.knocks("h1")[0]
    ch = ledger.changes(run_id=k["run_id"])
    check(k["status"] == "saved" and {c["what"] for c in ch} == {"custom_field", "door_note"} and len(ch) == 5,
          "every replaced value is in the change history, so the run can be put back")
    from .autopilot import undo
    check({s["do"] for s in undo.plan(k["run_id"])} == {"custom_field", "door_note"}, "and the general undo command knows each step")
    w.say("200 example not home, dog in the yard & a blue truck")
    check(w.crm.v["h2"]["f-s"] == "No answer" and w.crm.v["h2"]["f-x"] == "2026-12-05"
          and w.crm.notes["h2"][0]["message"].endswith("No answer. Note: not home, dog in the yard & a blue truck."),
          "a typed knock saves the person's own words: %r" % w.crm.notes["h2"][0]["message"])
    check("Saved: 200 Example Ave, attempt 1: No answer." in w.slack.last_text(), "and the reply names the street: %r" % w.slack.last_text())
    check(any(m == "reactions.add" and p["name"] == "white_check_mark" for m, p in w.slack.calls), "a saved message gets a check mark")

    print("  a record that is gone")
    w = World(tmp, "gone")
    w.buttons()
    lst = w.build()
    w.crm.fail["record"] = [Boom(404, "Not Found")]
    w.tap(lst, "h1")
    check(w.knocks("h1")[0]["status"] == "failed" and "not in DataSift any more" in w.drawn()[0] and not w.crm.writes(),
          "a record deleted in DataSift is said at once, not tried for two days")
    print("  the record's own number is the truth")
    w.crm.v["h3"]["f-n"] = "5"
    w.say("300 example no answer")
    check(w.crm.attempts("h3") == "6", "a person set 5 in DataSift, so the next knock is 6")
    w.wait(minutes=30)
    w.crm.v["h3"]["f-n"] = None
    w.say("add 300 Example Rd")
    w.say("300 example no answer")
    check(w.crm.attempts("h3") == "1", "a person cleared it, so the count starts again at 1: %r" % w.crm.attempts("h3"))

    print("  a record with no knock fields yet")
    w = World(tmp, "nofields")
    w.buttons()
    lst = w.build()
    w.crm.fields = {}
    w.tap(lst, "h1")
    w.wait(minutes=30)
    w.say("add 100 Example St")
    w.say("100 example no answer")
    check([m["message"].split(",")[0] for m in w.crm.notes["h1"]] == ["Door knock attempt 1", "Door knock attempt 2"],
          "without the fields the note still carries the attempt number, counted here")
    check(logbook.counts()["saved"] == 2, "and both are saved")


def _crashes(check, tmp):
    from .doorknock import logbook, worker
    print("  a save that is cut off")
    down = Boom(503, "down")
    for name in ("record", "field_values", "set_field_values", "note_once", "board"):
        for how in ("before", "after"):
            w = World(tmp, "crash-%s-%s" % (name, how))
            w.buttons()
            lst = w.build()
            w.crm.fail[name] = [down if how == "before" else ("after", down)]
            w.tap(lst, "h1")
            for _ in range(8):
                w.wait(minutes=61)
                w.run()
            ok = w.crm.attempts("h1") == "1" and len(w.crm.notes["h1"]) == 1 and [k["status"] for k in w.knocks("h1")] == ["saved"]
            check(ok, "DataSift fails %s %s: one attempt, one note (%r, %d note)" % (how, name, w.crm.attempts("h1"), len(w.crm.notes["h1"])))
    w = World(tmp, "crash-restart")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", run=False)
    row = worker.take()
    check(row and worker.take() is None, "a tap being worked on is not taken twice")
    check(worker.start_over() == 1, "a restart puts it back in the queue")
    w.run()
    check(w.crm.attempts("h1") == "1" and len(w.knocks("h1")) == 1, "and it saves once")
    k = w.knocks("h1")[0]
    logbook.update(k, status="new")                     # the process died before it could mark the row saved
    w.run()
    check(w.crm.attempts("h1") == "1" and len(w.crm.notes["h1"]) == 1, "a save repeated after it finished changes nothing")

    print("  DataSift down for a while")
    w = World(tmp, "down")
    w.buttons()
    lst = w.build()
    w.crm.fail["record"] = [down] * 4
    w.tap(lst, "h1")
    text, _ = w.drawn()
    check("Kept here. DataSift is not answering" in text and w.knocks("h1")[0]["status"] == "waiting", "the list says the knock is kept")
    w.wait(minutes=20)
    w.say("100 example talked to the owner")
    check("already has" in w.slack.last_text() or len(w.knocks("h1")) == 2, "a second knock on the same house can still be logged")
    for _ in range(6):
        w.wait(minutes=61)
        w.run()
    rows = w.knocks("h1")
    check([k["status"] for k in rows] == ["saved"] * len(rows) and [k["attempt"] for k in rows] == list(range(1, len(rows) + 1)),
          "and everything saves later, the attempts numbered in the order they happened: %r" % [(k["attempt"], k["status"]) for k in rows])
    w = World(tmp, "refused")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"] = [Boom(400, "bad date")]
    w.crm.fail["set_custom_field"] = [None, None, None, Boom(400, "bad date")]
    w.tap(lst, "h1")
    check(w.crm.attempts("h1") == "1" and w.knocks("h1")[0]["status"] == "saved", "one value DataSift refuses never costs the attempt number")
    w = World(tmp, "gone")
    w.buttons()
    lst = w.build()
    w.crm.r.pop("h1")
    w.tap(lst, "h1")
    check(w.knocks("h1")[0]["status"] == "failed" and any("not in DataSift any more" in json.dumps(p) for m, p in w.slack.calls),
          "a record that is gone is said, not retried forever")


def _repeats(check, tmp):
    from .doorknock import chat, lists
    print("  nothing counts twice")
    w = World(tmp, "twice")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", at="3000.1", run=False)
    w.tap(lst, "h1", at="3000.1", run=False)           # the same tap delivered twice
    w.run()
    check(w.crm.attempts("h1") == "1" and len(w.knocks("h1")) == 1, "one tap delivered twice is one knock")
    w.tap(lst, "h1", at="3000.2")                       # a double tap: a new action id
    check(w.crm.attempts("h1") == "1" and "Replace it, or count this as another knock?" in json.dumps(w.slack.calls[-3:]),
          "a double tap asks instead of counting")
    ask = [p for m, p in w.slack.calls if m == "chat.postMessage" and "Replace it" in json.dumps(p)][-1]
    aid = [b for b in ask["blocks"] if b["type"] == "actions"][0]["block_id"].split("|")[2]
    w.tap(None, aid, what="ask-count", value="count")
    check(w.crm.attempts("h1") == "2" and len(w.crm.notes["h1"]) == 2, "count both makes attempt 2")
    w.tap(None, aid, what="ask-count", value="count")
    check(w.crm.attempts("h1") == "2" and any("expired" in json.dumps(p) for m, p in w.slack.calls if m == "chat.postEphemeral"),
          "and the same answer tapped again does nothing")
    w.tap(lst, "h2", user="U1", name="sam")
    w.say("200 example talked to the owner", user="U2")
    check(w.crm.attempts("h2") == "1" and "200 Example Ave already has attempt 1 at 2:14pm (No answer, left packet, Sam)" in json.dumps(w.slack.calls),
          "two people on one house: one attempt and one question")
    w.say("replace", user="U2")
    check(w.crm.v["h2"]["f-n"] == "1" and w.crm.v["h2"]["f-s"] == "Talked to owner" and len(w.crm.notes["h2"]) == 1,
          "replace takes the first one back and saves the second in its place: %r" % w.crm.v["h2"])
    w.wait(minutes=11)
    w.say("add 200 Example Ave")
    w.say("200 example no answer")
    check(w.crm.attempts("h2") == "2", "after ten minutes a new knock is simply attempt 2")
    w.tap(chat.lists.newest_open(CH), "fix", what="fix", value="open|%d" % lists.stop_of(chat.lists.newest_open(CH), "h2")["n"])
    check(lists.stop_of(chat.lists.newest_open(CH), "h2")["state"] == "open", "Knocked again puts the house back on the list")
    w.tap(chat.lists.newest_open(CH), "h2")
    check(w.crm.attempts("h2") == "3", "and the next tap counts without a question")


def _effects(check, tmp):
    from .doorknock import logbook
    print("  the results that change the record")
    w = World(tmp, "lead")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "interested", note="wants an offer, cell 865-000-5503", pick="interested")
    check(w.crm.r["h1"]["status"] is None and w.knocks("h1")[0]["effect_state"] == "pending" and not w.alerts,
          "interested waits two minutes before the record changes")
    text, _ = w.drawn()
    check("Becomes a new lead at 2:16pm unless you undo it." in text and '"door:undo"' in text, "the list says when, with an Undo button")
    w.wait(seconds=121)
    w.run()
    check(w.crm.r["h1"]["status"] == "new_lead" and len(w.alerts) == 1, "then it is New Lead and the sales channel is told once")
    a = w.alerts[0]
    check("100 Example St" in a and "Sam knocked at 2:14pm, attempt 1." in a and "Avery: yours." in a and "Sale Thu Dec 10." in a
          and not PHONE.search(a), "the alert says who, when and whose it is, with no phone number: %r" % a)
    check("865-000-5503" in w.crm.notes["h1"][0]["message"], "the number the owner gave is on the record, word for word")
    w.wait(seconds=91)
    w.run()
    check(w.crm.r["h1"]["assigned_to"] == "u-avery", "nobody held the lead after a minute and a half, so it goes to the lead manager")
    w2 = World(tmp, "lead-seq")
    w2.buttons()
    lst = w2.build()
    w2.form(lst, "h1", "interested", pick="interested")
    w2.wait(seconds=121)
    w2.run()
    w2.crm.r["h1"]["assigned_to"] = "u-sequence"
    w2.wait(seconds=91)
    w2.run()
    check(w2.crm.r["h1"]["assigned_to"] == "u-sequence", "when the account's own sequence assigned it, that stands")

    print("  a real lead is never moved backward")
    for status, says in (("Warm Lead", "already Warm Lead"), ("under_contract", "already Under Contract"), ("new_lead", "already New Lead")):
        w = World(tmp, "guard-%s" % status.replace(" ", ""))
        w.buttons()
        lst = w.build()
        w.crm.r["h1"]["status"] = status
        w.form(lst, "h1", "not_interested", pick="not_interested")
        w.wait(seconds=121)
        w.run()
        text, _ = w.drawn()
        check(w.crm.r["h1"]["status"] == status and w.crm.attempts("h1") == "1" and "status stayed" in text,
              "Not interested on a %s: the knock saves and the status stays" % status)
    w = World(tmp, "guard-odd")
    w.buttons()
    lst = w.build()
    w.crm.r["h1"]["status"] = "Auction Date Passed"
    w.form(lst, "h1", "interested", pick="interested")
    w.wait(seconds=121)
    w.run()
    check(w.crm.r["h1"]["status"] == "Auction Date Passed" and "Check it in DataSift" in w.drawn()[0] and len(w.alerts) == 1,
          "a status nobody expected is left alone and said, and the lead is still passed on")
    w = World(tmp, "ni")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "not_interested", pick="not_interested")
    w.wait(seconds=121)
    w.run()
    check(w.crm.r["h1"]["status"] == "not_interested", "not interested sets Not Interested")

    print("  told us to stop, and a death")
    two = HOUSES + [rec("h5", "500 Example Dr", tags=("Do Not Market",), owner="o-h1")]
    w = World(tmp, "stop", two)
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "stop", note="do not come back")
    check("Do Not Market" not in w.crm.tags("h1"), "a stop waits its two minutes too")
    w.wait(seconds=121)
    w.run()
    check("Do Not Market" in w.crm.tags("h1") and "DNC" in w.crm.lists_of("h1") and "DNC" in w.crm.lists_of("h5"),
          "then every house that owner has is tagged and on the DNC list")
    k = [x for x in w.knocks("h1") if x["result"] == "stop"][0]
    row, said = logbook.undo(k, "Sam")
    check(row["status"] == "undone" and "Do Not Market" not in w.crm.tags("h1") and "Do Not Market" in w.crm.tags("h5")
          and "DNC" not in w.crm.lists_of("h1") and "may already block" in said,
          "undo takes off only what it put on: a tag that was already there stays, and it says what cannot be undone")
    w = World(tmp, "died")
    w.buttons()
    lst = w.build()
    w.form(lst, "h2", "died", note="sister said he passed in May")
    w.wait(seconds=121)
    w.run()
    check("Verify Deceased" in w.crm.tags("h2") and w.crm.r["h2"]["status"] is None, "a death holds the record for research and marks nobody dead")
    w = World(tmp, "effect-down")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "interested", pick="interested")
    w.crm.fail["set_status"] = [("after", Boom(504, "late"))]
    w.wait(seconds=121)
    w.run()
    w.wait(minutes=5)
    w.run()
    check(w.crm.r["h1"]["status"] == "new_lead" and len(w.alerts) == 1 and "Status is now New Lead" in w.knocks("h1")[0]["effect_said"],
          "a status that landed and timed out is not called somebody else's, and the alert goes once")
    w = World(tmp, "alert-down")
    w.buttons()
    lst = w.build()
    tries = []
    logbook.ALERT = lambda t: (tries.append(t), len(tries) > 1)[1]
    w.form(lst, "h1", "interested", pick="interested")
    w.wait(seconds=121)
    w.run()
    w.wait(seconds=5)
    w.run()
    check(len(tries) == 1, "an alert Slack did not take is not sent every second")
    w.wait(seconds=60)
    w.run()
    check(len(tries) == 2 and json.loads(w.knocks("h1")[0]["steps"])["alert"] == "sent", "it is sent again a minute later")


def _undoing(check, tmp):
    from .doorknock import chat, lists
    print("  undo")
    w = World(tmp, "undo")
    w.buttons()
    lst = w.build()
    w.crm.v["h1"].update({"f-n": "3", "f-s": "No answer", "f-l": "2026-12-01", "f-x": "2026-12-03"})
    w.tap(lst, "h1")
    check(w.crm.attempts("h1") == "4", "attempt 4")
    w.say("undo")
    check(w.crm.v["h1"] == {"f-other": "kept", "f-n": "3", "f-s": "No answer", "f-l": "2026-12-01", "f-x": "2026-12-03"} and not w.crm.notes["h1"],
          "undo puts every field back and takes the note off the board: %r" % w.crm.v["h1"])
    s = lists.stop_of(chat.lists.newest_open(CH), "h1")
    check(s["attempts"] == 3 and s["last"] == "No answer" and s["last_day"] == "2026-12-01" and not s["knock"],
          "and the list shows what the record reads now: %r" % {k: s.get(k) for k in ("attempts", "last", "last_day", "knock")})
    check(lists.stop_of(chat.lists.newest_open(CH), "h1")["state"] == "open" and "Door Knock fields are back to what they were" in w.slack.last_text(),
          "and the house is open again")
    w.say("undo")
    check("nothing to take back" in w.slack.last_text(), "there is nothing left to take back")
    w.tap(lst, "h2")
    w.say("undo 200 example", user="U9")
    check(w.crm.attempts("h2") is None, "undo with a house number takes back that house, whoever logged it")
    w.form(lst, "h3", "interested", pick="interested")
    w.say("undo 300 example")
    check(w.crm.attempts("h3") is None and w.knocks("h3")[0]["effect_state"] == "cancelled", "undo before the two minutes: the record never changes")
    w.wait(minutes=5)
    w.run()
    check(w.crm.r["h3"]["status"] is None and not w.alerts, "and nothing happens later")
    w.form(lst, "h3", "interested", pick="interested")
    w.wait(seconds=121)
    w.run()
    w.say("undo 300 example")
    check(w.crm.r["h3"]["status"] is None and w.crm.attempts("h3") is None and len(w.alerts) == 2 and w.alerts[1].startswith("Taken back"),
          "undo after it: the status goes back and the sales channel is told")
    check("Tasks its sequence made are still there" in w.slack.last_text(), "and it says what it cannot take back")
    w.form(lst, "h3", "not_interested", pick="not_interested")
    w.wait(seconds=121)
    w.run()
    w.crm.r["h3"]["status"] = "Warm Lead"
    w.say("undo 300 example")
    check(w.crm.r["h3"]["status"] == "Warm Lead" and "changed since, so I left it" in w.slack.last_text(), "a status a person changed since is left alone")
    w.tap(lst, "h2")
    w.crm.v["h2"]["f-n"] = "9"
    w.say("undo 200 example")
    check(w.crm.v["h2"]["f-n"] == "9" and not w.crm.notes["h2"] and "changed in DataSift since" in w.slack.last_text(),
          "an attempt number a person changed since is left alone, and the note still comes off")
    w.wait(minutes=20)
    w.tap(lst, "h1")
    w.wait(minutes=20)
    w.say("add 100 Example St")
    w.say("100 example no answer")
    from .doorknock import logbook
    old = [k for k in w.knocks("h1") if k["status"] == "saved"][0]
    check(logbook.undo(old)[1].startswith("There is a newer one"), "only the newest knock on a house can be taken back")
    w.crm.fail["field_values"] = [Boom(503, "down")]
    w.say("undo 100 example")
    check("I'll keep trying to take it back" in w.slack.last_text() and w.knocks("h1")[-1]["status"] == "undoing", "DataSift down: it keeps trying")
    w.wait(minutes=2)
    w.run()
    check(w.knocks("h1")[-1]["status"] == "undone", "and it is taken back when DataSift answers")
    check("it is taken back now" in w.slack.last_text() and lists.stop_of(chat.lists.newest_open(CH), "h1")["state"] == "open",
          "the person is told, and the house is open again instead of reading Saved: %r" % w.slack.last_text())

    print("  a new knock while an undo is waiting")
    w = World(tmp, "undo-wait")
    w.buttons()
    lst = w.build()
    w.say("100 example no answer")
    w.crm.fail["field_values"] = [Boom(503, "down")]
    w.say("undo 100 example")
    check(w.knocks("h1")[0]["status"] == "undoing", "DataSift is down, so the undo waits")
    w.say("100 example talked to owner")
    check([k["status"] for k in w.knocks("h1")] == ["undoing", "new"], "a new knock on that house waits behind it")
    w.wait(minutes=3)
    w.run()
    check([k["status"] for k in w.knocks("h1")] == ["undone", "saved"] and w.crm.attempts("h1") == "1" and w.crm.v["h1"]["f-s"] == "Talked to owner"
          and len(w.crm.notes["h1"]) == 1, "then both finish in order: one attempt, one note: %r" % [k["status"] for k in w.knocks("h1")])
    s = lists.stop_of(chat.lists.newest_open(CH), "h1")
    check(s["state"] == "done" and s["knock"] == w.knocks("h1")[1]["id"], "and the house stays finished, on the new knock")

    print("  an undo DataSift never takes")
    w = World(tmp, "undo-never")
    w.buttons()
    w.build()
    w.say("100 example no answer")
    w.crm.fail["field_values"] = [Boom(503, "down")] * 200
    w.say("undo 100 example")
    for _ in range(60):
        w.wait(hours=1, minutes=1)
        w.run()
    k = w.knocks("h1")[0]
    check(k["status"] == "saved" and "could not be taken back" in k["error"] and "could not be taken back" in w.drawn()[0],
          "after two days it stops, and the list says it is still on the record: %r %r" % (k["status"], k["error"]))


def _practice(check, tmp):
    from . import store
    from .doorknock import build, chat, lists, logbook
    print("  practice mode")
    w = World(tmp, "practice", mode="plan")
    w.buttons()
    lst = w.build()
    text, _ = w.drawn()
    check(lst["mode"] == "practice" and "Practice list" in text, "a practice list says so")
    w.tap(lst, "h1")
    w.say("yes", thread=w.say("200 example told us to stop"))
    w.form(lst, "h3", "interested", pick="interested")
    w.say("note 4 gate code is on the sign")
    w.say("status 100 example hot lead")
    w.wait(minutes=10)
    w.run()
    check(not w.crm.writes() and not w.alerts, "nothing at all is written to DataSift, and nobody is told about a practice lead: %r" % w.crm.writes())
    text, _ = w.drawn()
    check(text.count("Practice, not saved.") == 3 and "attempt 1" in text, "everything else works, attempt numbers included")
    w.say("undo")
    check("ractice knock taken back" in w.slack.last_text() or "nothing" in w.slack.last_text().lower(), "undo works too: %r" % w.slack.last_text())
    w.set_mode("live")
    w.tap(lst, "h4")
    check(not w.crm.writes() and "That was a practice list" in json.dumps(w.slack.calls[-2:]), "after going live an old practice list's tap is refused")
    w.say("4 no answer", thread=lst["ts"])
    check(not w.crm.writes() and "That was a practice list" in w.slack.last_text(), "and so is a typed one")
    w.wait(minutes=70)
    w.run()
    check(not w.crm.writes(), "and a practice knock is never saved later")
    live = w.build()
    posted = json.dumps([p for p in w.slack.sent() if (p.get("blocks") or [{}])[0].get("type") == "header"][-1])
    check(live["mode"] == "live" and "Practice list" not in posted, "a new list is a live one")
    w.tap(live, "h1")
    check(w.crm.attempts("h1") == "1", "and it saves")
    w.set_mode("plan")
    w.tap(live, "h2")
    check(w.crm.attempts("h2") is None and "Practice mode is on now" in json.dumps(w.slack.calls[-2:]), "back in practice, the live list's taps are refused")
    for box, want in (("free", True), ("live", True), ("dry", False), ("demo", False)):
        config.MODE = box
        w.set_mode("live")
        check(logbook.live() is want, "stage live on a %s box: %s" % (box, "saves" if want else "practice"))
    config.MODE = "free"
    w.set_mode("off")
    check(logbook.off() and build.run({"source": "stage"})["why"] == "off", "off in the playbook means no list")
    store.kv_set("door:hello", "")
    w.set_mode("plan")
    build.hello()
    check("practice mode" in w.slack.sent()[-1]["text"] or any("practice mode" in p["text"] for p in w.slack.sent()[-2:]),
          "the first words in the channel say it is practice")
    check(chat.channel() == CH and lists.open_lists(CH) is not None, "the channel is the one set")


# ---------------------------------------------------------------------- typed messages
def _typing(check, tmp):
    from .doorknock import chat, lists
    print("  typed messages")
    w2 = World(tmp, "typing-list")
    w2.say("list")
    check(w2.slack.sent()[0]["text"] == "Making the list. It takes a minute or two." and lists.newest_open(CH),
          "asking for a list is answered at once, then the list comes")
    w = World(tmp, "typing")
    lst = w.build()
    n = {s["record"]: s["n"] for s in lists.stops(lst)}
    w.say("stop %d no answer" % n["h2"])
    check(w.crm.attempts("h2") == "1", "a house by its number on the list")
    w.say("3 no answer")
    check(w.crm.attempts("h4") is None and "Which house?" in w.slack.last_text() and "3 Example Way" in w.slack.last_text(),
          "house 3 on the list and 3 Example Way: it asks: %r" % w.slack.last_text())
    other = next(s for s in lists.stops(lst) if s["n"] == 3)
    w.say("3 example")
    check(w.crm.attempts("h4") == "1" and "3 Example Way" in w.slack.last_text(), "and the answer finishes the one that was asked about")
    check(other["record"] == "h4" or w.crm.attempts(other["record"]) in (None, "1"), "nothing lands on the other house")
    w.say("4521 Maple no answer")
    check("is not on the list, so I saved nothing" in w.slack.last_text(), "a street that is not on the list is never a list number: %r" % w.slack.last_text())
    before = len(w.knocks())
    w.say("edit 3: no answer")
    check(len(w.knocks()) == before and "Which house?" in w.slack.last_text(), "edit 3 is another channel's command: here it only asks which house")
    for text in ("confirm 3", "release batch 3", "good morning", "anyone want lunch", "running late"):
        sent = len(w.slack.sent())
        w.say(text)
        check(len(w.knocks()) == before and len(w.slack.sent()) == sent,
              "%r is chatter here: no release, no hello, nothing saved, no reply" % text)
    w.say("100 example no answer\nleft the packet on the porch")
    check(w.crm.v["h1"]["f-s"] == "No answer, left packet" and "left the packet on the porch" in w.crm.notes["h1"][0]["message"],
          "two lines are one message: %r" % w.crm.notes["h1"][0]["message"])
    w.say("Roma, 300 example vacant")
    check(w.crm.v["h3"]["f-s"] == "Vacant" and w.crm.v["h3"]["f-x"] in ("", None), "a result said to Roma is a result, and a vacant house has no next date")
    w.say("show 100 example")
    check("100 Example St" in w.slack.last_text() and "Attempt 1, Dec 3: No answer, left packet" in w.slack.last_text()
          and "Next is attempt 2" in w.slack.last_text(), "show gives one house's story, read now")
    w.say("status 100 example warm lead")
    check(w.crm.r["h1"]["status"] == "Warm Lead" and "100 Example St is now Warm Lead in DataSift." in w.slack.last_text()
          and any("status set to Warm Lead (was none)" in m["message"] for m in w.crm.notes["h1"]), "an exact status is set, with a note")
    w.crm.r["h2"]["status"] = "under_contract"
    w.say("status 200 example warm lead")
    check(w.crm.r["h2"]["status"] == "under_contract" and "its status is changed in DataSift" in w.slack.last_text(), "never on a record in a deal")
    w.say("status 100 example sold")
    check(w.crm.r["h1"]["status"] == "Warm Lead" and "I can set these" in w.slack.last_text(), "a status that is not a lead status is not set")
    w.say("note 100 example owner works nights\ntry after 6")
    check(any("Door note" in m["message"] and "owner works nights" in m["message"] for m in w.crm.notes["h1"]) and w.crm.attempts("h1") == "1",
          "a note is saved and does not count as a knock")
    w.say("skip 200 example gate locked")
    check(lists.stop_of(chat.lists.newest_open(CH), "h2")["state"] == "skipped" and "No knock was counted" in w.slack.last_text(), "skip counts nothing")
    w.say("name Dana", user="U7")
    w.say("add 200 Example Ave", user="U7")
    w.wait(minutes=30)
    w.say("200 example talked to the owner, come back Saturday", user="U7")
    check(w.crm.notes["h2"][-1]["message"].startswith("Door knock attempt 2, Thu Dec 3 2:44 PM, Dana: Talked to owner.")
          and w.crm.v["h2"]["f-x"] == "2026-12-05" and w.crm.notes["h2"][-1]["message"].endswith("Go back Sat Dec 5."),
          "a name given once is on the knock, and a day to go back is kept: %r" % w.crm.notes["h2"][-1]["message"])
    w.say("help")
    check("Log a knock" in w.slack.last_text(), "help lists the words")
    w.say("", user="U1")
    from .doorknock import chat as ch
    ch.keep("events_api", {"event": {"type": "message", "subtype": "file_share", "channel": CH, "ts": "2100.1", "user": "U1", "text": "",
                                     "files": [{"id": "F1"}]}})
    w.run()
    check("can't save photos" in w.slack.last_text(), "a photo with no words says it cannot be saved yet")

    print("  a message that was edited")
    ts = w.say("stop %d wrong house" % n["h4"])
    w.wait(minutes=11)
    ts = w.say("add 3 Example Way")
    ts = w.say("3 example way no answer")
    ch.keep("events_api", {"event": {"type": "message", "subtype": "message_changed", "channel": CH, "ts": "2200.1",
                                     "message": {"ts": ts, "user": "U1", "text": "3 example way vacant", "edited": {"ts": "2200.1"}},
                                     "previous_message": {"ts": ts, "text": "3 example way no answer"}}})
    w.run()
    check("I don't re-read a message that was changed" in w.slack.last_text(), "an edited result is not silently different from what was saved")

    print("  heavier words are asked about first")
    w = World(tmp, "sure")
    w.build()
    w.say("100 example told us to stop")
    check(w.crm.attempts("h1") is None and "Reply `yes` or `no`" in w.slack.last_text() and "for good" in w.slack.last_text(),
          "told us to stop asks first, and says what it does")
    t = w.say("100 example told us to stop")
    w.say("no", thread=t)
    check(w.crm.attempts("h1") is None, "no saves nothing")
    t = w.say("100 example told us to stop")
    w.say("ok", thread="5555.1")
    check(w.crm.attempts("h1") is None, "an ok in somebody else's thread never stops an owner for good")
    w.say("yes")
    check(w.crm.attempts("h1") is None and "in this thread" in w.slack.last_text(), "and neither does a yes at the top of the channel: it says where to answer")
    w.say("Yes", thread=t)
    check(w.crm.attempts("h1") == "1" and w.knocks("h1")[-1]["effect"] == "stop", "yes saves it")
    w.say("300 example told us to stop")
    w.say("4 example way is next, heading over")
    w.say("yes")
    check(w.crm.attempts("h3") is None, "a yes typed after going on to something else confirms nothing")
    w.say("200 example interested")
    check(w.crm.attempts("h2") == "1" and "Becomes a new lead at 2:16pm. Type `undo` to stop it." in w.slack.last_text(),
          "a plain interested is taken at its word, with two minutes to undo")
    w.wait(seconds=125)
    w.run()
    check(any("200 Example Ave: Status is now New Lead." in p["text"] for p in w.slack.sent()), "and whoever typed it is told when it changes")
    said = len(w.slack.sent())
    w.wait(minutes=31)
    w.run()
    late = [p for p in w.slack.sent()[said:] if "NOT saved" in p["text"]]
    check(len(late) == 1 and late[0]["text"].startswith("*300 Example Rd: `Told us to stop` was typed and nobody said yes") and not late[0].get("thread_ts"),
          "a stop nobody said yes to is said once, out in the channel; one answered another way says nothing: %r" % [p["text"] for p in late])


def _reading(check, tmp):
    from . import store
    from .doorknock import reader
    print("  one small model read")
    w = World(tmp, "read")
    w.build()
    answers = []

    def ask(system, user):
        answers.append(user)
        return json.dumps(ask.reply), 100, 20
    reader.ASK = ask
    n = {s["record"]: s["n"] for s in __import__("agents.doorknock.lists", fromlist=["stops"]).stops(
        __import__("agents.doorknock.lists", fromlist=["newest_open"]).newest_open(CH))}
    ask.reply = {"kind": "result", "house": n["h1"], "result": "talked", "back": "2026-12-09", "words": "wife was real friendly"}
    w.say("100 example the wife was real friendly, says wednesday is better")
    check(w.crm.v["h1"]["f-s"] == "Talked to owner" and w.crm.v["h1"]["f-x"] == "2026-12-09", "a message the rules cannot read is read once")
    ask.reply = {"kind": "result", "house": n["h2"], "result": "interested", "back": "", "words": "said sell it today"}
    w.say("200 example the man came out to the truck")
    check(w.crm.attempts("h2") is None and "not sure what happened" in w.slack.last_text(), "words the message does not hold are thrown away: %r" % w.slack.last_text())
    ask.reply = {"kind": "result", "house": n["h2"], "result": "interested", "back": "", "words": "would take an offer"}
    w.say("200 example he might, would take an offer he said")
    check(w.crm.attempts("h2") is None and "becomes a new lead" in w.slack.last_text(), "a bigger change a model read is asked about first")
    w.say("yes", thread=[p for p in w.slack.sent()][-1]["thread_ts"])
    check(w.crm.attempts("h2") == "1", "and saved on a yes")
    ask.reply = {"kind": "result", "house": n["h2"], "result": "none", "back": "", "words": "no luck"}
    w.say("100 maple court no luck there")
    check("is not on the list" in w.slack.last_text(), "the model never moves a message to another house: %r" % w.slack.last_text())
    ask.reply = {"kind": "question", "house": 0, "result": "", "back": "", "words": ""}
    w.say("who do we ask for at 300 example?")
    t = [t for t in store.recent(5) if t["agent"] == "sales"]
    check(t and t[0]["workflow"] == "ask" and w.knocks("h3") == [], "a question is a turn by Roma, and nothing is saved")
    full = store.task(t[0]["id"])
    check(store.payload_of(full).get("door") is True, "and the turn knows it is in the door-knock channel")
    store.wait_for_operator(t[0]["id"], "Which house do you mean?", "sess-1")
    thread = full["slack_thread"]
    w.say("the one on the corner", thread=thread)
    check([x["workflow"] for x in store.recent(3)][0] == "resume", "a reply to Roma's question goes to Roma")
    store.wait_for_operator(t[0]["id"], "And then?", "sess-1")
    w.say("300 example left packet, no answer", thread=thread)
    check(w.crm.attempts("h3") == "1", "but a knock typed in that thread is still a knock")
    w.say("undo 300 example")
    store.mark(t[0]["id"], "done")
    ask.reply = {"kind": "chatter", "house": 0, "result": "", "back": "", "words": ""}
    sent = len(w.slack.sent())
    w.say("traffic is awful today")
    check(len(w.slack.sent()) == sent, "chatter gets no reply")
    ask.reply = {"kind": "note", "house": n["h3"], "result": "", "back": "", "words": "big dog"}
    w.say("300 example big dog loose in the yard")
    check(any("big dog loose" in m["message"] for m in w.crm.notes["h3"]) and w.crm.attempts("h3") is None, "a fact about a house is a note, not a knock")
    asked = len(answers)
    w.say("300 example no answer")
    check(len(answers) == asked and w.crm.attempts("h3") == "1", "a plain result never needs the model")
    reader.ASK = lambda s, u: (_ for _ in ()).throw(RuntimeError("down"))
    w.say("100 example hmm odd one this")
    check("not sure what happened at 100 Example St, so I saved nothing" in w.slack.last_text(), "a model that is down is a question to the person")
    check(reader._quoted("Wife was REAL friendly!", "the wife was real friendly") and not reader._quoted("", "x") and not reader._quoted("sold", "told"),
          "the quote check")
    reader.ASK = lambda s, u: ('{"kind": "result", "house": "99", "result": "packet", "back": "2030-01-01", "words": "left it"}', 1, 1)
    got = reader.read("left it", [{"n": 1, "street": "1 Example St"}], NOW.date())
    check(got == {"kind": "result", "house": 0, "result": "packet", "back": None}, "a house not on the list and a date years off are dropped")
    reader.ASK = None


def _forms(check, tmp):
    from .doorknock import screen
    print("  the short form")
    w = World(tmp, "forms")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", what="other", value="talked")
    views = w.slack.sent("views.open")
    check(len(views) == 1 and not w.knocks(), "a result that needs words opens a form and saves nothing yet")
    v = views[0]["view"]
    check(v["callback_id"] == "door:form" and len(v["title"]["text"]) <= 24 and len(v["submit"]["text"]) <= 24
          and len(v["private_metadata"]) <= 3000 and json.loads(v["private_metadata"])["r"] == "h1", "the form knows its house and fits Slack")
    pick = next(b for b in v["blocks"] if b.get("block_id") == "result")["element"]
    check(pick["initial_option"]["value"] == "talked" and "stop" not in [o["value"] for o in pick["options"]], "it starts on what was chosen")
    w.form(lst, "h1", "talked", note="she is behind 4 months", back="2026-12-06", pick="interested")
    check(w.crm.v["h1"]["f-s"] == "Interested" and w.crm.v["h1"]["f-x"] == "2026-12-06"
          and "Note: she is behind 4 months. Go back Sun Dec 6." in w.crm.notes["h1"][0]["message"], "what the form says is what is saved")
    w.form(lst, "h2", "talked", pick="talked", vid="SAME")
    w.form(lst, "h2", "talked", pick="talked", vid="SAME")
    check(w.crm.attempts("h2") == "1", "a form sent twice is one knock")
    w.tap(lst, "h3", what="other", value="stop")
    v = w.slack.sent("views.open")[-1]["view"]
    check(v["submit"]["text"] == "Stop all contact" and "can't be fully undone" in json.dumps(v), "told us to stop says plainly what it does")
    w.slack.fail["views.open"] = "expired_trigger_id"
    w.tap(lst, "h3", what="other", value="talked")
    check("The form did not open" in json.dumps(w.slack.sent("chat.postEphemeral")[-1]), "a form that did not open says to type it instead")
    w.slack.fail.clear()
    version = json.dumps(w.drawn()[1])
    check("door|%d|h3|" % lst["id"] in version, "the menu is drawn fresh after a form, so the same choice can be made again")
    w.tap(lst, "h3", what="other", value="none")
    check(w.crm.v["h3"]["f-s"] == "No answer" and not w.slack.sent("views.open")[-1:][0]["view"]["private_metadata"].count('"h9"'),
          "no answer saves from the menu with no form")
    w.tap(lst, "h4", what="other", value="skip")
    check("skipped" in w.drawn()[0], "skip is on the menu too")
    w.form(lst, "h4", "note", note="do not block the drive")
    check(any("do not block the drive" in m["message"] for m in w.crm.notes["h4"]) and w.crm.attempts("h4") is None, "a note from the form is only a note")
    check("Note saved on 3 Example Way" in json.dumps(w.slack.sent("chat.postEphemeral")[-1]), "and the person is told it saved")
    from .doorknock import chat, lists
    check((lists.stop_of(chat.lists.newest_open(CH), "h4").get("board") or {}).get("text") == "do not block the drive",
          "and it is the newest word on that house on the list")
    w.say("undo 3 example")
    check(not w.crm.notes["h4"] and not lists.stop_of(chat.lists.newest_open(CH), "h4").get("board"), "taken back, it is gone from both")
    check(screen.form_values({"private_metadata": "not json", "state": {}})["code"] == "" and screen.form_values({"private_metadata": "null"})["code"] == "",
          "a form that cannot be read is nothing")


# ---------------------------------------------------------------------- arriving from Slack
def _arrivals(check, tmp):
    from . import intake, slack_socket, store
    from .doorknock import chat, logbook
    print("  written down before slack is told")
    w = World(tmp, "arrive")
    w.buttons()
    lst = w.build()
    acks, seen = [], []
    slack_socket.KEEP, slack_socket.AFTER = chat.keep, None
    frame = json.dumps({"envelope_id": "e1", "type": "interactive", "payload": {
        "type": "block_actions", "user": {"id": "U1", "name": "sam"}, "channel": {"id": CH}, "message": {"ts": lst["ts"]},
        "actions": [{"action_id": "door:quick", "block_id": "door|%d|h1" % lst["id"], "value": "packet", "action_ts": "9.1"}]}})
    order = []
    real = chat.put_in
    chat.put_in = lambda *a, **k: (order.append("kept"), real(*a, **k))[1]
    try:
        what = slack_socket.handle_frame(frame, lambda t: order.append("ack"), seen.append)
    finally:
        chat.put_in = real
    check(what == "interactive" and order == ["kept", "ack"] and not seen, "a tap is written down, then Slack is told")
    slack_socket.handle_frame(frame, acks.append, seen.append)
    w.run()
    check(len(w.knocks("h1")) == 1, "the same tap sent again is the same knock")

    def broken(kind, payload):
        raise RuntimeError("disk full")
    slack_socket.KEEP = broken
    acks.clear()
    check(slack_socket.handle_frame(frame, acks.append, seen.append) == "bad" and not acks, "if it cannot be written down, Slack is not told it arrived")
    slack_socket.KEEP = chat.keep
    msg = {"envelope_id": "e2", "type": "events_api", "payload": {"event_id": "Ev1", "event": {
        "type": "message", "channel": CH, "ts": "5050.1", "user": "U1", "text": "200 example no answer"}}}
    handled = []
    check(slack_socket.handle_frame(json.dumps(msg), acks.append, lambda p, r: handled.append(p)) == "event" and not handled,
          "a message in the channel goes to the door thread, not the general intake")
    mention = copy.deepcopy(msg)
    mention["payload"]["event"]["type"] = "app_mention"
    slack_socket.handle_frame(json.dumps(mention), acks.append, lambda p, r: handled.append(p))
    w.run()
    check(len(w.knocks("h2")) == 1 and not handled, "a mention arrives twice and is one message")
    other = copy.deepcopy(msg)
    other["payload"]["event"].update(channel="CTEAM", ts="5051.1")
    slack_socket.handle_frame(json.dumps(other), acks.append, lambda p, r: handled.append(p))
    check(len(handled) == 1, "a message in any other channel goes where it always did")
    check(intake.handle_body({"event_id": "Ev9", "event": {"type": "message", "channel": CH, "ts": "5052.1", "user": "U1", "text": "300 example no answer"}},
                             True, lambda: None) == {"ok": True, "door": True}, "over the request URL a retry is taken too: the first may have died unwritten")
    w.run()
    check(len(w.knocks("h3")) == 1 and store.kv_get(intake.HEARD_KEY), "and it counts as Slack being heard")
    bot = copy.deepcopy(msg)
    bot["payload"]["event"].update(ts="5053.1", bot_id="B1", text="300 example vacant")
    slack_socket.handle_frame(json.dumps(bot), acks.append, lambda p, r: handled.append(p))
    w.run()
    check(len(w.knocks("h3")) == 1 and len(handled) == 1, "the app's own posts are never read as a person's")
    foreign = json.loads(frame)
    foreign["payload"]["channel"]["id"] = "CELSE"
    check(chat.keep("interactive", foreign["payload"]) is False, "a tap from another channel is not ours")
    link = json.loads(frame)
    link["payload"]["actions"][0].update(action_id="door:dir", action_ts="9.9")
    n = len(logbook._rows("SELECT id FROM door_inbox"))
    check(chat.keep("interactive", link["payload"]) is True and len(logbook._rows("SELECT id FROM door_inbox")) == n, "opening a link needs nothing kept")
    config.SLACK_DOORKNOCK_CHANNEL = ""
    check(chat.keep("events_api", msg["payload"]) is False and chat.keep("interactive", json.loads(frame)["payload"]) is False,
          "with no channel set, door knocking is off")
    slack_socket.KEEP = slack_socket.AFTER = None
    check(slack_socket.handle_frame(frame, acks.append, seen.append) == "interactive", "and a button is acknowledged and nothing happens")


def _stage(check, tmp):
    from .autopilot import doorknocks, policy, registry, stages
    from .doorknock import chat, lists, logbook
    print("  the morning stage")
    w = World(tmp, "stage")

    def ctx(task_id):
        pol = logbook.policy()
        st = pol.stage("door_knocks")
        return stages.Ctx(policy=pol, stage=st, crm=w.crm, run_id="r", now=logbook.now(), live=False, task_id=task_id,
                          out=stages.Summary(stage=st.id, kind=st.kind, owner=st.owner, mode=st.mode, live=False))
    c = ctx(0)
    doorknocks.run_doorknocks(c)
    w.run()
    check(not w.slack.sent() and c.out.found == 4 and "4 houses to knock" in c.out.head and not w.crm.writes(),
          "a command-line plan reads the houses and posts nothing: %r" % c.out.head)
    c = ctx(77)
    doorknocks.run_doorknocks(c)
    doorknocks.run_doorknocks(ctx(78))
    w.run()
    check(len(lists.open_lists(CH)) == 1 and chat.lists.newest_open(CH)["source"] == "stage", "the real run posts one list a day, however often it runs")
    w.buttons()
    lst = chat.lists.newest_open(CH)
    w.crm.fail["record"] = [Boom(503, "down")] * 3
    w.tap(lst, "h1")
    w.crm.fail.clear()
    check(w.knocks("h1")[0]["status"] == "waiting", "a save is waiting")
    w.clock[0] = NOW + timedelta(days=1)
    doorknocks.run_doorknocks(ctx(79))
    w.run()
    check(chat.lists.newest_open(CH)["day"] == "2026-12-04", "a save that was waiting never stops the next morning's list")
    config.SLACK_DOORKNOCK_CHANNEL = ""
    c = ctx(80)
    doorknocks.run_doorknocks(c)
    config.SLACK_DOORKNOCK_CHANNEL = CH
    check(any("none is set yet" in p for p in c.out.problems), "no channel set is a setting to make, not a crash")
    config.SLACK_DOORKNOCK_CHANNEL = "CTEAM"
    c = ctx(81)
    doorknocks.run_doorknocks(c)
    taken = chat.keep("events_api", {"event": {"type": "message", "channel": "CTEAM", "ts": "77.1", "user": "U1", "text": "3 no answer"}})
    config.SLACK_DOORKNOCK_CHANNEL = CH
    check(taken is False and any("another of the team's channels" in p for p in c.out.problems),
          "the team channel set by mistake is never taken over, and the mistake is said")
    w.crm.fields = {}
    c = ctx(0)
    doorknocks.run_doorknocks(c)
    check(any("does not exist yet" in p for p in c.out.problems), "missing fields are a setting to make")
    from . import channels
    check(channels.department("doorknocks") == "sales", "it reports to sales")
    check(registry.EXTRA["doorknocks"][2] == "free", "its spend class is free")
    pol = policy.load()
    st = pol.stage("door_knocks")
    check(st.owner == "sales" and st.get("lead_to") and not doorknocks.block_problems(st), "the playbook carries it")
    from .autopilot import auctiontasks
    w = World(tmp, "handover")
    hot = types.SimpleNamespace(id="hot_auction_tasks", kind="auctiontasks", owner="analysis", mode="live", spend="free",
                                get=lambda k, d=None: {"priority_package": False, "door_knock_days": 7}.get(k, d))

    def old_lines():
        c = stages.Ctx(policy=logbook.policy(), stage=hot, crm=w.crm, run_id="r", now=logbook.now(), live=False, task_id=1,
                       out=stages.Summary(stage=hot.id, kind=hot.kind, owner=hot.owner, mode="plan", live=False))
        sale = logbook.now().date() + timedelta(days=3)
        auctiontasks._last_weeks(c, [(sale, 3, w.crm.record("h1"), w.crm.record("h1"))], 14)
        return [x for x in c.out.lines if "Door knock" in x]
    with_channel = old_lines()
    config.SLACK_DOORKNOCK_CHANNEL = ""
    without = old_lines()
    config.SLACK_DOORKNOCK_CHANNEL = CH
    check(not with_channel and len(without) == 1 and "100 Example St" in without[0],
          "the old door-knock line stays until the channel is set, then steps aside: %r %r" % (with_channel, without))
    raw = (config.TEAM_DIR / "autopilot.yaml").read_text(encoding="utf-8")
    block = raw[raw.index("  door_knocks:"):]
    check(re.search(r'^    mode: "(plan|live|off)"', block, re.M) is not None, "its mode is in quotes, so the public copy can be set to plan")


def _edges(check, tmp):
    from . import store, team
    from .doorknock import chat, context, doors, lists, setup, worker
    print("  one datasift client a thread")
    import threading
    from .autopilot import crm as crm_mod
    from .doorknock import logbook as lb
    real_cls, real_factory = crm_mod.CRM, lb.CRM_FACTORY
    crm_mod.CRM, lb.CRM_FACTORY = (lambda priority=False: object()), None
    got = []
    try:
        mine, again = lb.crm(), lb.crm()
        th = threading.Thread(target=lambda: got.append(lb.crm()))
        th.start()
        th.join()
    finally:
        crm_mod.CRM, lb.CRM_FACTORY = real_cls, real_factory
        lb._CLIENT = threading.local()
    check(mine is again and got and got[0] is not mine, "a question to Roma never shares the door thread's client")
    print("  roma in the channel, health and setup")
    w = World(tmp, "edges")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1")
    ctx = types.SimpleNamespace(task={"slack_channel": CH, "slack_thread": "1", "thread_id": "t", "id": 1}, roster=None, employee=None)
    names = [t.name for t in context.door_tools(ctx)]
    check(names == ["door_list", "door_house"] and all(t.read_only for t in context.door_tools(ctx)), "Roma gets two tools there, and both only read")
    ctx.task["slack_channel"] = "CTEAM"
    check(context.door_tools(ctx) == [], "and none anywhere else")
    facts = context.list_facts(chat.lists.open_lists(CH))
    check(facts["houses"][0]["attempts_so_far"] in (0, 1) and not PHONE.search(json.dumps(facts)) and "Alpha" not in json.dumps(facts),
          "what she sees has no phone number and no last name")
    check(any("cannot log" in x for x in context.prompt_lines()), "she is told she cannot save a knock and must not say she did")
    from . import brain
    w.crm.r["h1"]["address"]["street"] = "100 Example St"
    h = brain._door_health()
    check(h["on"] is True and "thread_alive" in h and "Example" not in json.dumps(h) and set(h) <= {
        "on", "mode", "buttons", "thread_alive", "saved", "waiting", "failed", "practice", "inbox_failed"}, "the public page holds counts only: %r" % h)
    import importlib.util
    hb = Path(__file__).resolve().parents[2] / "deploy" / "agents_heartbeat.py"
    if hb.is_file():                                     # the box's image carries no deploy folder
        spec = importlib.util.spec_from_file_location("agents_heartbeat_door", hb)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        page = {"ok": True, "worker_alive": True, "clock_alive": True, "autopilot": {}, "door_knocking": {"on": True, "thread_alive": False}}
        check(mod.verdict(page)[0] == "red" and "door-knock thread" in mod.verdict(page)[1], "the outside watchdog goes red when the door thread is dead")
        page["door_knocking"] = {"on": False}
        check(mod.verdict(page)[0] == "ok", "and says nothing where door knocking is off")
    man = team.slack_manifest("")
    check(man["settings"]["interactivity"] == {"is_enabled": True} and "users:read" in man["oauth_config"]["scopes"]["bot"]
          and team.slack_manifest("https://b.example")["settings"]["interactivity"]["request_url"] == "https://b.example/slack/interactive",
          "a new Slack app comes with buttons on")

    print("  a thing that cannot be handled")
    real = chat._message
    chat._message = lambda *a: (_ for _ in ()).throw(ValueError("bug"))
    try:
        w.say("200 example no answer")
        for _ in range(6):
            w.wait(minutes=5)
            w.run()
    finally:
        chat._message = real
    check("after five tries, so nothing was saved" in json.dumps(w.slack.calls) and any(p.get("channel") != CH for p in w.slack.sent()),
          "after five tries it is said in the channel and once outside it")
    w.say("200 example no answer")
    check(w.crm.attempts("h2") == "1", "and the thread goes on working")
    w.slack.fail["chat.update"] = "internal_error"
    w.say("300 example no answer")
    check(w.crm.attempts("h3") == "1", "Slack down never stops a save")
    asked = len(w.slack.sent("chat.update"))
    w.run()
    check(len(w.slack.sent("chat.update")) == asked, "an edit Slack refused is not sent again every second")
    w.slack.fail.clear()
    w.wait(seconds=11)
    w.run()
    check("300 Example Rd*, 2:" in w.drawn()[0] or "*300 Example Rd*" in w.drawn()[0], "and the list catches up after")

    print("  taps are taken while a list is being made")
    w = World(tmp, "breathe")
    w.buttons()
    lst = w.build()
    from .doorknock import build
    build.BREATHE = worker.breathe
    w.tap(lst, "h1", run=False)
    seen = []
    real_read = doors.read_house
    doors.read_house = lambda *a, **k: (seen.append(w.crm.attempts("h1")), real_read(*a, **k))[1]
    try:
        chat.put_in("build:x", "build", {"source": "asked", "thread": "", "ts": "1"})
        chat.put_in("build:y", "build", {"source": "asked", "thread": "", "ts": "1"})
        with store._LOCK, store._db() as c:
            c.execute("UPDATE door_inbox SET id=id+100 WHERE kind='tap'")
        w.run()
    finally:
        doors.read_house = real_read
        build.BREATHE = None
    check("1" in seen, "a tap that lands while houses are being read is saved before the list is finished")
    check(len(lists.open_lists(CH)) == 1, "and two asks for a list never leave two open")

    print("  setup")
    made = []

    class SetupCRM(FakeCRM):
        def __init__(self):
            super().__init__(HOUSES)
            self.groups, self.f, self.fields = [], [], {}

        def call(self, path, method="GET", body=None, **kw):
            if path.startswith("/api/internal/custom-fields/group/"):
                if method == "POST":
                    self.groups.append({"id": 7, "label": body["label"]})
                    made.append("group")
                    return self.groups[-1]
                return self.groups
            if method == "POST":
                self.f.append({"uuid": "u-%d" % len(self.f), "label": body["label"], "field_type": body["field_type"], "group": body["group_id"]})
                made.append(body["label"])
                return self.f[-1]
            return self.f
    s = SetupCRM()
    said = []
    check(setup.make_fields(s, False, said.append) is False and not made, "setup without commit makes nothing")
    check(setup.make_fields(s, True, said.append) is True and made == ["group", "Door Knock Attempts", "Door Knock Status", "Last Door Knock", "Next Door Knock"]
          and all(f["group"] == 7 for f in s.f), "with commit it makes the group and the four fields, and reads them back")
    made.clear()
    check(setup.make_fields(s, True, said.append) is True and not made, "and a second run makes nothing")
    p = FakeCRM([rec("test", "1 Example Test Ln")])
    out = []
    check(setup.proof("test", False, out.append, c=p) == 0 and not p.writes(), "the proof is dry without commit")
    check(setup.proof("test", True, out.append, c=p) == 0 and p.attempts("test") in (None, "") and not p.notes["test"] and "proof passed" in out[-1],
          "the proof logs one knock, reads it back, takes it back and reads that back: %r" % [x for x in out if x.startswith("FAIL")])
    p2 = FakeCRM([rec("real", "1 Example St", status="Warm Lead")])
    check(setup.proof("real", True, out.append, c=p2) == 2 and not p2.writes(), "and it refuses a record that is not a test record")


# ---------------------------------------------------------------------- what an independent review broke (2026-12-03)
def _model(reply):
    from .doorknock import reader
    reader.ASK = (lambda s, u: (json.dumps(reply), 1, 1)) if reply else None


def _status(w):
    return {u: w.crm.v[u].get("f-s") for u in w.crm.r if w.crm.v[u].get("f-s")}


def _which_house(check, tmp):
    from .doorknock import chat, lists
    print("  which house: never a guess")
    w = World(tmp, "rv-which")
    lst = w.build()
    n = {s["record"]: s["n"] for s in lists.stops(lst)}
    _model({"kind": "result", "house": 2, "result": "packet", "back": "", "words": "left packet nobody home"})
    w.say("left packet nobody home at the brick one")
    check(not w.knocks() and "Which house?" in w.slack.last_text(), "the model never picks the house: it asks: %r" % w.slack.last_text())
    _model(None)
    w.say("%d vacant" % n["h4"])
    check(_status(w) == {"h4": "Vacant"}, "the next house's news is its own, never the answer to the last question: %r" % _status(w))
    w.say("house %d" % n["h2"])
    check(_status(w) == {"h4": "Vacant", "h2": "No answer, left packet"}, "a bare house number is the answer: %r" % _status(w))
    w = World(tmp, "rv-which2")
    lst = w.build()
    w.say("3 no answer")
    w.wait(minutes=6)
    w.say("house 3")
    check(not w.knocks() and "Next is attempt 1" in w.slack.last_text(), "long after the question, a bare number at the top of the channel only shows the house")
    w.say("house 3", thread=[p for p in w.slack.sent() if "Which house?" in p["text"]][-1]["thread_ts"])
    check(len(w.knocks()) == 1, "and in the question's own thread it still answers")
    for text, reply in (("2 cars at 100 example, nobody came out", {"h1": "No answer"}), ("2:15 no answer at 100 example", {"h1": "No answer"}),
                        ("2 trucks parked at 3 example way, no answer", {"h4": "No answer"})):
        w = World(tmp, "rv-n%d" % len(text))
        w.build()
        _model({"kind": "result", "house": 2, "result": "none", "back": "", "words": "no answer"})
        w.say(text)
        check(_status(w) == reply, "%r is the house it names: %r" % (text, _status(w)))
    for text in ("2 kids answered the door, mom is at work", "nobody home, white truck", "1 and 4 no answer", "1 no answer 4 left packet"):
        w = World(tmp, "rv-o%d" % len(text))
        w.build()
        w.say(text)
        check(not w.knocks(), "%r is saved nowhere" % text)
    w = World(tmp, "rv-lines")
    lst = w.build()
    n = {s["n"]: s["record"] for s in lists.stops(lst)}
    w.say("1 no answer\n2 left packet, no answer")
    check(_status(w) == {n[1]: "No answer", n[2]: "No answer, left packet"}, "a line for each house is a knock on each: %r" % _status(w))
    w.say("house 3 vacant?")
    check(n[3] not in _status(w), "a question about a house is not a result")

    print("  one number, one house")
    w = World(tmp, "rv-nums")
    w.buttons()
    first = w.build(limit=2)
    second = w.build(more=True)
    nums = sorted(s["n"] for r in (first, second) for s in lists.stops(r))
    check(nums == [1, 2, 3, 4] and len(lists.open_lists(CH)) == 2, "more goes on from the last number: %r" % nums)
    w.say("1 no answer")
    check(w.crm.attempts(lists.stops(first)[0]["record"]) == "1", "so 1 is still the first list's house")
    w.say("add %s" % lists.stops(first)[1]["street"])
    check(sum(1 for r in lists.open_lists(CH) for s in lists.stops(r) if s["record"] == lists.stops(first)[1]["record"]) == 1,
          "a house is never on two open lists")
    a = {s["n"]: s["record"] for s in lists.stops(first)}
    third = w.build(start="35.99,-83.99")
    check(min(s["n"] for s in lists.stops(third)) == 5, "a new list the same day goes on too")
    w.say("2 vacant")
    check(w.crm.v[a[2]].get("f-s") == "Vacant", "and a number from the list somebody is still looking at is still that house")
    w = World(tmp, "rv-morning")
    w.buttons()
    old = w.build()
    two = next(s["record"] for s in lists.stops(old) if s["n"] == 2)
    w.clock[0] = NOW + timedelta(days=1)
    chat.keep("events_api", {"event": {"type": "message", "channel": CH, "ts": "1900.0050", "user": "U1", "text": "house 2 vacant"}})
    chat.put_in("build:stage:2026-12-04", "build", {"source": "stage"})
    row = chat.logbook._rows("SELECT * FROM door_inbox WHERE kind='build' AND status='new'")[0]
    w.slack.n = 60                                       # the new list goes up after the message was typed
    chat.handle(row)
    chat.logbook._rows("UPDATE door_inbox SET status='done' WHERE id=? RETURNING id", (row["id"],))
    w.run()
    check(w.crm.v[two].get("f-s") == "Vacant" and min(s["n"] for s in lists.stops(lists.newest_open(CH))) == 1,
          "typed just before the morning list went up: read against the list that was up then: %r" % _status(w))

    print("  picking the house from a menu")
    w = World(tmp, "rv-menu")
    w.buttons()
    lst = w.build()
    _model({"kind": "result", "house": 0, "result": "none", "back": "", "words": "nobody home"})
    w.say("nobody home")
    _model(None)
    menu = [b for p in w.slack.sent() for b in p.get("blocks") or [] if b["type"] == "actions" and b["elements"][0].get("action_id") == "door:ask-pick"][-1]
    check([o["value"] for o in menu["elements"][0]["options"]] == [s["record"] for s in lists.stops(lst)], "with buttons on, the houses are a pick list")
    w.tap(None, menu["block_id"].split("|")[2], what="other", value="x", run=False)
    chat.keep("interactive", {"type": "block_actions", "trigger_id": "t", "user": {"id": "U1", "name": "sam"}, "channel": {"id": CH}, "message": {},
                              "actions": [{"action_id": "door:ask-pick", "block_id": menu["block_id"], "action_ts": "7.7", "selected_option": {"value": "h3"}}]})
    w.run()
    check(_status(w) == {"h3": "No answer"}, "and the one picked is the one saved: %r" % _status(w))


def _answers_kept(check, tmp):
    from .doorknock import chat, lists, logbook, worker
    print("  an answer is never used up before the knock is written")
    w = World(tmp, "rv-yes")
    w.build()
    t = w.say("100 example told us to stop")
    real, seen = logbook.add, []

    def once(**kw):
        seen.append(1)
        if len(seen) == 1:
            raise RuntimeError("database is locked")
        return real(**kw)
    logbook.add = once
    try:
        w.say("yes", thread=t)
        for _ in range(3):
            w.wait(minutes=2)
            w.run()
    finally:
        logbook.add = real
    check([k["label"] for k in w.knocks("h1")] == ["Told us to stop"], "a yes whose first try failed is tried again, and the stop is saved")
    w = World(tmp, "rv-replace-down")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h2", user="U1", name="sam")
    w.say("200 example talked to the owner, call Monday", user="U2")
    w.crm.fail["field_values"] = [Boom(503, "down")]
    w.say("replace", user="U2")
    for _ in range(6):
        w.wait(minutes=30)
        w.run()
    check([(k["label"], k["status"]) for k in w.knocks("h2")] == [("No answer, left packet", "undone"), ("Talked to owner", "saved")]
          and w.crm.attempts("h2") == "1" and len(w.crm.notes["h2"]) == 1, "replace while DataSift is down: both halves happen, in order")
    w = World(tmp, "rv-replace-late")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h2", user="U1", name="sam")
    w.wait(minutes=6)
    w.say("200 example talked to the owner", user="U2")
    w.wait(minutes=6)
    w.say("replace", user="U2")
    check(w.crm.attempts("h2") == "1" and w.crm.v["h2"]["f-s"] == "Talked to owner" and len(w.crm.notes["h2"]) == 1,
          "replace answered twelve minutes on still replaces the knock it was asked about")
    w = World(tmp, "rv-replace-three")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h2", user="U1", name="sam")
    w.say("200 example vacant", user="U2")
    w.say("200 example talked to the owner", user="U3")
    w.say("count", user="U3")
    w.say("replace", user="U2")
    check([(k["who_id"], k["status"]) for k in w.knocks("h2")] == [("U1", "saved"), ("U3", "saved")] and "replaced nothing" in w.slack.last_text(),
          "replace never takes back somebody else's later knock: %r" % w.slack.last_text())

    print("  a restart anywhere")
    w = World(tmp, "rv-undo-twice")
    w.build()
    w.say("100 example no answer")
    w.wait(minutes=1)
    w.say("300 example no answer")
    chat.keep("events_api", {"event": {"type": "message", "channel": CH, "ts": "4000.1", "user": "U1", "text": "undo"}})
    row = worker.take()
    chat.handle(row)                                     # done, and the box dies before it can say so
    worker.start_over()
    w.run()
    check([(k["street"], k["status"]) for k in w.knocks()] == [("100 Example St", "saved"), ("300 Example Rd", "undone")],
          "an undo handled twice takes back one knock, never the one before it too")
    w = World(tmp, "rv-half")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", run=False)
    real, cut = lists.change, []

    def dies(*a, **k):
        if not cut:
            cut.append(1)
            raise RuntimeError("killed")
        return real(*a, **k)
    lists.change = dies
    try:
        w.run()
    finally:
        lists.change = real
    w.wait(minutes=1)
    w.run()
    check(w.crm.attempts("h1") == "1" and lists.stop_of(lists.newest_open(CH), "h1")["state"] == "done", "a knock written down before the list was: the list catches up")
    w = World(tmp, "rv-midnight")
    w.buttons()
    lst = w.build()
    w.clock[0] = NOW.replace(hour=23, minute=58)
    w.tap(lst, "h1", run=False)
    w.wait(minutes=6)
    w.run()
    check(w.crm.v["h1"]["f-l"] == "2026-12-03" and "Thu Dec 3 11:58 PM" in w.crm.notes["h1"][0]["message"], "tapped at 11:58pm and read after midnight, it is that day's knock")


def _posts_fail(check, tmp):
    from .doorknock import build, chat, lists, worker
    print("  Slack drops a post")
    w = World(tmp, "rv-post")
    w.buttons()
    day = w.build()
    real, state = w.slack.post, {"left": 1}

    def flaky(url, json=None, timeout=None, headers=None):
        if url.endswith("chat.postMessage") and ((json or {}).get("blocks") or [{}])[0].get("type") == "header" and state["left"]:
            state["left"] -= 1
            raise OSError("connection reset")
        return real(url, json=json, timeout=timeout, headers=headers)
    w.slack.post = flaky
    w.wait(days=1)
    chat.put_in("build:stage:2026-12-04", "build", {"source": "stage"})
    w.run()
    check(lists.newest_open(CH)["id"] == day["id"], "the old list stays up until the new one is")
    w.wait(minutes=2)
    w.run()
    now_ = lists.newest_open(CH)
    check(now_["day"] == "2026-12-04" and len(lists.open_lists(CH)) == 1 and lists.get(day["id"])["status"] == "closed",
          "one dropped post never costs the team the morning list")
    state["left"] = 99
    w.say("list")
    for _ in range(8):
        w.wait(minutes=5)
        w.run()
    check(lists.newest_open(CH)["id"] == now_["id"] and "after five tries" in json.dumps(w.slack.calls), "Slack down for good: the list they had stays open, and it is said")
    w = World(tmp, "rv-add")
    w.buttons()
    w.slack.fail["chat.postMessage"] = "internal_error"
    w.say("add 200 Example Ave")
    w.slack.fail.clear()
    check(lists.newest_open(CH) is None, "a list nobody can see is never an open list")
    w.say("add 200 Example Ave")
    check(lists.newest_open(CH) and [s["n"] for s in lists.stops(lists.newest_open(CH))] == [1], "and the next try is house 1")
    build.run({"source": "stage"})
    build.run({"source": "stage"})
    check(len(lists.open_lists(CH)) == 1, "the morning list closes the one a person started")
    w = World(tmp, "rv-ghost-list", HOUSES + [rec("g1", "450 Example Dr")], dict(SALES, g1="2026-12-12"))
    real_rec = w.crm.record
    w.crm.record = lambda u: (_ for _ in ()).throw(Boom(404, "Not Found")) if u == "g1" else real_rec(u)
    w.build()
    check(len(lists.stops(lists.newest_open(CH))) == 4, "one record DataSift will not open never costs the morning its list")

    print("  the thread outlives a busy database at boot")
    import threading
    from . import store
    w = World(tmp, "rv-boot")
    real_init, tries = store.init, []

    def busy():
        tries.append(1)
        if len(tries) == 1:
            raise RuntimeError("database is locked")
        return real_init()
    store.init, keep_wait, worker.START_AGAIN_S = busy, worker.START_AGAIN_S, 0.01
    ev = threading.Event()
    t = threading.Thread(target=worker.loop, args=(ev, 0.01), daemon=True)
    try:
        t.start()
        for _ in range(200):
            if worker.STATE["passes"] and len(tries) > 1:
                break
            ev.wait(0.02)
        alive = t.is_alive()
    finally:
        ev.set()
        t.join(3)
        store.init, worker.START_AGAIN_S = real_init, keep_wait
        worker.build.BREATHE = None
    check(alive and len(tries) == 2, "it starts again by itself")


def _refusals(check, tmp):
    from .doorknock import logbook, worker
    print("  a refusal never blocks the house")
    w = World(tmp, "rv-status400")
    w.build()
    w.crm.fail["set_status"] = [Boom(400, "not a valid choice")] * 500
    w.say("status 100 example ghosting lead")
    check("DataSift would not set Ghosting Lead" in w.slack.last_text(), "a status DataSift does not know is said at once: %r" % w.slack.last_text())
    t = w.say("100 example told us to stop")
    w.say("yes", thread=t)
    w.wait(minutes=3)
    w.run()
    check("Do Not Market" in w.crm.tags("h1"), "and the stop behind it is done")
    w = World(tmp, "rv-note400")
    w.buttons()
    lst = w.build()
    w.crm.fail["note_once"] = [Boom(400, "refused")] * 500
    w.form(lst, "h1", "interested", note="wants an offer", pick="interested")
    w.wait(minutes=3)
    w.run()
    check(w.crm.attempts("h1") == "1" and w.crm.r["h1"]["status"] == "new_lead" and len(w.alerts) == 1 and "would not take the note" in w.drawn()[0],
          "a refused note never costs the lead: saved, New Lead, sales told, and the note said")
    w = World(tmp, "rv-fields400")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"], w.crm.fail["set_custom_field"] = [Boom(400, "x")], [Boom(400, "x")] * 4
    w.tap(lst, "h1")
    check("DataSift would not take the Door Knock fields" in w.drawn()[0], "four refused fields never read as plain Saved")
    w = World(tmp, "rv-403")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"], w.crm.fail["note_once"] = [Boom(403, "no")] * 2, [Boom(403, "no")] * 2
    w.tap(lst, "h1")
    check(w.knocks("h1")[0]["status"] == "waiting", "not allowed to write anything is the account, not the house: it waits")
    for _ in range(4):
        w.wait(minutes=16)
        w.run()
    check(w.knocks("h1")[0]["status"] == "saved" and w.crm.attempts("h1") == "1" and len(w.crm.notes["h1"]) == 1, "and saves once when it is allowed again")
    many = HOUSES + [rec("g1", "450 Example Dr", owner="o-h1"), rec("h5", "500 Example Dr", owner="o-h1"), rec("h6", "600 Example Dr", owner="o-h1")]
    w = World(tmp, "rv-ghost", many, dict(SALES, g1="2027-06-01", h5="2027-06-01", h6="2027-06-01"))
    w.buttons()
    lst = w.build()
    real = w.crm.record
    w.form(lst, "h1", "stop", note="do not come back")
    w.crm.record = lambda u: (_ for _ in ()).throw(Boom(404, "Not Found")) if u == "g1" else real(u)
    w.wait(minutes=3)
    w.run()
    check(all("Do Not Market" in w.crm.tags(u) and "DNC" in w.crm.lists_of(u) for u in ("h1", "h5", "h6")) and "could not be opened" in w.knocks("h1")[0]["effect_said"],
          "one house DataSift will not open never keeps the owner's others from being stopped: %r" % w.knocks("h1")[0]["effect_said"])
    w = World(tmp, "rv-stopfail", many, dict(SALES, g1="2027-06-01", h5="2027-06-01", h6="2027-06-01"))
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "stop", note="do not come back")
    w.crm.fail["add_tags"] = [None, Boom(400, "refused"), None, None, Boom(400, "refused"), Boom(400, "refused")]
    w.wait(minutes=3)
    n = len(w.slack.sent())
    for _ in range(4):
        w.run()
        w.wait(minutes=16)
    said = [p["text"] for p in w.slack.sent()[n:]]
    check(w.knocks("h1")[0]["effect_state"] == "failed" and any("would not take Do Not Market on 1 of this owner's 4 houses" in t for t in said)
          and sum("Do Not Market" in w.crm.tags(u) for u in ("h1", "g1", "h5", "h6")) == 3, "a stop that could not finish is said in the channel: %r" % said)
    w = World(tmp, "rv-alert")
    w.buttons()
    lst = w.build()
    w.crm.fail["record"] = [Boom(503, "down")] * 100
    w.form(lst, "h1", "interested", note="wants an offer today", pick="interested")
    w.wait(minutes=4)
    w.run()
    check(len(w.alerts) == 1 and "not in DataSift yet" in w.alerts[0], "sales hears about an interested owner even while DataSift is down")
    w.crm.fail.clear()
    for _ in range(3):
        w.wait(minutes=20)
        w.run()
    check(w.crm.r["h1"]["status"] == "new_lead" and len(w.alerts) == 1, "and once, when it saves later")

    print("  a late try never overwrites a person")
    w = World(tmp, "rv-late")
    w.build()
    w.crm.fail["set_status"] = [Boom(503, "down")]
    w.say("status 100 example cold lead")
    w.crm.r["h1"]["status"] = "Hot Lead"
    w.wait(minutes=2)
    w.run()
    check(w.crm.r["h1"]["status"] == "Hot Lead" and "changed to Hot Lead since" in w.knocks("h1")[0]["error"], "a status set by hand while one waited is left")
    w = World(tmp, "rv-late2")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"] = [Boom(503, "down")]
    w.tap(lst, "h1")
    w.crm.v["h1"]["f-n"] = "4"
    w.wait(minutes=2)
    w.run()
    check(w.crm.attempts("h1") == "5" and "attempt 5" in w.crm.notes["h1"][0]["message"], "a number fixed by hand while a knock waited: this one is counted after it")
    w.say("undo 100 example")
    check(w.crm.attempts("h1") == "4", "and an undo goes back to the person's number")


def _undo_exact(check, tmp):
    from .doorknock import logbook, worker
    print("  undo puts back exactly what was there")
    H = [rec("h1", "100 Example St", status="Exhausted"), rec("h2", "200 Example Ave", lat=35.96)]
    w = World(tmp, "rv-raw", H, {"h1": "2026-12-10", "h2": "2026-12-20"})
    w.buttons()
    lst = w.build()
    real, sent = w.crm.set_status, []

    def strict(u, v):
        sent.append(v)
        if v not in ("new_lead", "Exhausted", None):
            raise Boom(400, "not a valid choice")
        return real(u, v)
    w.crm.set_status = strict
    w.form(lst, "h1", "interested", pick="interested")
    w.wait(seconds=121)
    w.run()
    w.say("undo 100 example")
    check(sent == ["new_lead", "Exhausted"] and w.crm.r["h1"]["status"] == "Exhausted", "a status goes back spelled as DataSift stores it: %r" % sent)
    w = World(tmp, "rv-landed")
    w.build()
    w.crm.fail["set_status"] = [("after", Boom(504, "late"))]
    w.say("status 100 example warm lead")
    w.say("undo 100 example")
    check(w.crm.r["h1"]["status"] is None, "a status that landed and timed out is taken back too")
    w = World(tmp, "rv-landed2")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "interested", pick="interested")
    w.crm.fail["set_status"] = [("after", Boom(504, "late"))]
    w.wait(seconds=121)
    w.run()
    w.say("undo 100 example")
    check(w.crm.r["h1"]["status"] is None and w.knocks("h1")[0]["status"] == "undone", "and so is a New Lead that did")
    w = World(tmp, "rv-persontag")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "stop", note="do not come back")
    w.crm.fail["add_tags"] = [Boom(503, "down")]
    w.wait(seconds=121)
    w.run()
    w.crm.r["h1"]["tags"].append({"title": "Do Not Market"})
    w.wait(minutes=2)
    w.run()
    w.say("undo 100 example")
    check("Do Not Market" in w.crm.tags("h1") and "DNC" not in w.crm.lists_of("h1") and "not one I added" in w.slack.last_text(),
          "a tag a person added by hand stays, and only ours comes off: %r" % w.slack.last_text())

    print("  practice never writes, and never loses a live knock")
    w = World(tmp, "rv-assign")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "interested", pick="interested")
    w.wait(seconds=121)
    w.run()
    w.set_mode("plan")
    w.crm.calls.clear()
    w.wait(seconds=200)
    w.run()
    check(not w.crm.writes() and w.crm.r["h1"]["assigned_to"] is None, "the assignee check writes nothing in practice")
    w = World(tmp, "rv-pnote", mode="plan")
    w.build()
    _model({"kind": "note", "house": 0, "result": "", "back": "", "words": ""})
    w.seq += 1
    from .doorknock import chat
    chat.keep("events_api", {"event": {"type": "message", "channel": CH, "ts": "2000.5", "user": "U1", "text": "300 example big dog loose in the yard"}})
    w.set_mode("live")
    w.run()
    _model(None)
    check(not w.crm.notes["h3"] and "practice list" in w.slack.last_text(), "a practice note handled just after going live is not saved")
    w = World(tmp, "rv-spin")
    w.buttons()
    lst = w.build()
    w.say("100 example no answer")
    w.crm.fail["field_values"] = [Boom(503, "down")]
    w.say("undo 100 example")
    w.set_mode("plan")
    w.wait(minutes=5)
    did = [worker.step() for _ in range(20)]
    check(sum(1 for d in did if d) <= 2, "a waiting undo in practice mode rests instead of spinning: %r" % did)
    w.set_mode("live")
    w.wait(minutes=20)
    w.run()
    check(w.knocks("h1")[0]["status"] == "undone", "and finishes when the stage is live again")
    w = World(tmp, "rv-kept")
    w.buttons()
    lst = w.build()
    w.crm.fail["record"] = [Boom(503, "down")]
    w.tap(lst, "h1")
    w.set_mode("plan")
    for _ in range(100):
        w.wait(minutes=20)
        w.run()
    w.set_mode("live")
    w.wait(minutes=20)
    w.run()
    check(w.knocks("h1")[0]["status"] == "saved" and w.crm.attempts("h1") == "1", "a live knock waits out practice mode, however long, and saves")


def _chatter(check, tmp):
    from . import store
    from .doorknock import doors
    print("  chatter")
    chat_reply = {"kind": "chatter", "house": 0, "result": "", "back": "", "words": ""}
    w = World(tmp, "rv-chat")
    w.build()
    w.say("name Dana")
    for text in ("I'm freezing", "I'm next door", "10 min away", "2 more then lunch", "start with the west side", "add me to that thread",
                 "skip lunch?", "show off", "start without me", "1 and 4 are on the same street", "they were at church all day"):
        _model(chat_reply)
        n = len(w.slack.sent())
        w.say(text)
        check(len(w.slack.sent()) == n and not w.knocks() and store.kv_get("door:name:U1") == "Dana", "%r: no reply, nothing saved, no name changed" % text)
    _model(None)
    w = World(tmp, "rv-name")
    w.build()
    t = w.say("100 example no answer", user="U5")
    check("What name should I put on your knocks?" in w.slack.last_text(), "the first knock asks for a name")
    w.say("I'm dana", thread=t, user="U5")
    check(store.kv_get("door:name:U5") == "Dana" and "Got it, Dana" in w.slack.last_text(), "and a name is read only as the answer to that")

    print("  nothing private on the list")
    w = World(tmp, "rv-priv")
    w.crm.notes["h1"] = [{"message": "Spoke to Mrs Alpha's sister, call 865 - 555 - 0123 or 555-0199, or a@example.test", "created": "2026-12-01T10:00:00Z",
                          "author": {"first_name": "Sam"}},
                         {"message": "[Deep prospecting v5] 2026-11-13\nLiving owner Maria Alpha, not an heir case. Daughter Dana Beta helps.", "created": "2026-11-13T10:00:00Z"}]
    w.build()
    t, _ = w.drawn()
    check("Alpha" not in t and "0123" not in t and "0199" not in t and "example.test" not in t and "Dana Beta" in t,
          "no phone number, no email, no owner's last name; a relative to ask for is kept")
    check(doors.people_of({"owner": {"first_name": "A", "last_name": "B"}, "secondary_owners": [{"first_name": "C", "last_name": "D"}, "x"]}) ==
          [("A", "B"), ("C", "D")], "everybody on the title is covered")


def _second_pass(check, tmp):
    """What the same reviewer broke in the rewrite."""
    from . import store
    from .autopilot import crm as crm_mod
    from .doorknock import asks, chat, lists, logbook
    print("  a stop or a lead never waits behind a question")
    w = World(tmp, "r2-stop")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1")
    w.wait(minutes=1)
    w.form(lst, "h1", "stop", note="he came out and said never come back")
    w.wait(minutes=3)
    w.run()
    check([(k["label"], k["attempt"], k["status"]) for k in w.knocks("h1")] == [("No answer, left packet", 1, "saved"), ("Told us to stop", 1, "saved")]
          and "Do Not Market" in w.crm.tags("h1") and w.crm.attempts("h1") == "1" and len(w.crm.notes["h1"]) == 2,
          "the packet, then the owner came out: the stop is made, and it is still one attempt: %r" % [(k["label"], k["attempt"]) for k in w.knocks("h1")])
    w = World(tmp, "r2-lead")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1")
    w.wait(minutes=1)
    w.form(lst, "h1", "interested", note="wants an offer", pick="interested", user="U2")
    w.wait(minutes=3)
    w.run()
    check(len(w.alerts) == 1 and w.crm.r["h1"]["status"] == "new_lead" and w.crm.attempts("h1") == "2", "somebody else's lead minutes later is a knock of its own, and sales is told")
    w.say("undo 100 example", user="U2")
    check(w.crm.attempts("h1") == "1" and w.crm.v["h1"]["f-s"] == "No answer, left packet", "and undoing it goes back to the one before")
    w = World(tmp, "r2-yes")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", user="U1")
    t = w.say("100 example told us to stop")
    w.say("yes", thread=t)
    w.wait(minutes=3)
    w.run()
    check("Do Not Market" in w.crm.tags("h1"), "a typed stop that was answered yes is never held up either")
    w = World(tmp, "r2-window")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h1", run=False)
    w.wait(minutes=1)
    w.tap(lst, "h1", run=False, what="other", value="none")
    w.wait(minutes=12)
    w.run()
    check(w.crm.attempts("h1") == "1" and any("already has" in p["text"] for p in w.slack.sent()), "two taps a minute apart are asked about even when they are read late")

    print("  one odd answer never loses a stop")
    for name, outs in (("403 on the first read", [Boom(403, "x")]), ("403 on the check afterwards", [None, Boom(403, "x")]),
                       ("a web page", [crm_mod.OddAnswer("odd")] * 9), ("a payment notice", [Boom(402, "x")] * 9)):
        w = World(tmp, "r2-odd%d" % len(name))
        w.buttons()
        lst = w.build()
        w.crm.fail["field_values"] = list(outs)
        w.form(lst, "h1", "stop", note="never come back")
        for _ in range(16):
            w.wait(minutes=61)
            w.run()
        check("Do Not Market" in w.crm.tags("h1") and w.crm.attempts("h1") == "1" and len(w.crm.notes["h1"]) == 1, "%s: the stop is still made, and counted once" % name)
    w = World(tmp, "r2-refused-check")
    w.buttons()
    lst = w.build()
    w.crm.fail["field_values"] = [None] + [Boom(403, "x")] * 50
    w.form(lst, "h1", "stop", note="never come back")
    for _ in range(6):
        w.wait(minutes=20)
        w.run()
    check("Do Not Market" in w.crm.tags("h1"), "a check DataSift keeps refusing is let go, so the stop does not wait on it")
    w = World(tmp, "r2-empty")
    w.buttons()
    lst = w.build()
    real, left = w.crm.record, [2]

    def empty(u):
        if left[0]:
            left[0] -= 1
            return {}
        return real(u)
    w.crm.record = empty
    w.tap(lst, "h1")
    for _ in range(4):
        w.wait(minutes=20)
        w.run()
    check(w.knocks("h1")[0]["status"] == "saved", "an empty answer is asked again, never read as a record that is gone")
    for bad in ("", "<html>busy</html>", {"detail": "x"}):
        try:
            crm_mod.listed(bad, "the custom fields")
            odd = False
        except crm_mod.OddAnswer:
            odd = True
        check(odd, "%r is an odd answer, not a record with nothing on it" % (bad,))
    check(crm_mod.listed([], "x") == [] and crm_mod.listed({"results": [1]}, "x") == [1], "and a real empty list is still empty")
    many = HOUSES + [rec("h5", "500 Example Dr", owner="o-h1")]
    w = World(tmp, "r2-own404", many, dict(SALES, h5="2027-06-01"))
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "stop", note="never come back")
    real = w.crm.record
    hits = []

    def odd_record(u):
        if u == "h1":
            raise Boom(404, "Not Found")
        if u == "h5" and not hits:
            hits.append(1)
            raise Boom(503, "down")
        return real(u)
    w.crm.record = odd_record
    for _ in range(6):
        w.wait(minutes=16)
        w.run()
    check(w.knocks("h1")[0]["effect_state"] == "failed" and "so add it there" in w.knocks("h1")[0]["effect_said"] and "Do Not Market" in w.crm.tags("h5"),
          "the stop's own house never counts as done when it was not: %r" % w.knocks("h1")[0]["effect_said"])

    print("  answers mean what the question offered")
    w = World(tmp, "r2-nums")
    lst = w.build()
    n = {s["record"]: s["n"] for s in lists.stops(lst)}
    w.say("nobody home")
    check("Which house?" in w.slack.last_text(), "a plain result with no house asks, model or no model: %r" % w.slack.last_text())
    w.clock[0] = NOW + timedelta(days=1)
    w.wait(minutes=-1439)
    w.build(start="35.99,-83.99")
    w.say("house %d" % n["h3"])
    check(_status(w) == {"h3": "No answer"}, "a number answers by the list the question was asked from, not the one that went up since: %r" % _status(w))
    w = World(tmp, "r2-two-asks", [rec("d1", "2400 N Example St"), rec("d2", "300 Sample Rd", lat=35.95), rec("d3", "400 Demo Rd", lat=35.97)],
              {"d1": "2026-12-20", "d2": "2026-12-21", "d3": "2026-12-22"})
    lst = w.build()
    n = {s["record"]: s["n"] for s in lists.stops(lst)}
    w.say("nobody home")
    w.say("2400 S Example vacant")
    w.say("house %d" % n["d2"])
    check(_status(w) == {"d2": "No answer"}, "a bare house answers the question that offered it: %r" % _status(w))
    w.say("nobody home")
    w.say("2400 S Example vacant")
    said = len(w.slack.sent())
    w.say("house %d" % n["d1"])
    check("more than one thing" in w.slack.sent()[said]["text"] and "d1" not in _status(w), "offered by two, it asks which: %r" % w.slack.sent()[said]["text"])
    w = World(tmp, "r2-menu")
    w.buttons()
    lst = w.build()
    w.say("nobody home")
    a = asks._rows("SELECT * FROM door_asks")[0]
    w.crm.r["h4"]["tags"] = []
    w.wait(days=1)
    w.build()
    w.clock[0] = NOW + timedelta(minutes=10)
    chat.keep("interactive", {"type": "block_actions", "trigger_id": "t", "user": {"id": "U1", "name": "sam"}, "channel": {"id": CH}, "message": {},
                              "actions": [{"action_id": "door:ask-pick", "block_id": "door|0|%s" % a["id"], "action_ts": "7.7", "selected_option": {"value": "h4"}}]})
    w.run()
    check(_status(w) == {"h4": "No answer"}, "a house picked from the menu is saved even when it is not on the new list: %r" % _status(w))
    w = World(tmp, "r2-repost")
    w.buttons()
    lst = w.build()
    w.slack.fail["chat.update"] = "message_not_found"
    lists.put(lists.get(lst["id"]), dirty=1)
    w.tap(lst, "h2")
    w.slack.fail.clear()
    again = lists.newest_open(CH)
    check(again["ts"] != lst["ts"] and again["data"]["old_ts"] == [lst["ts"]], "a list somebody deleted is posted again, and remembers when it first went up")
    chat.keep("events_api", {"event": {"type": "message", "channel": CH, "ts": "%.4f" % (float(lst["ts"]) + 0.00005), "user": "U1", "text": "house 1 vacant"}})
    w.run()
    check(len(w.knocks()) == 2, "a message typed before the repost is still read against it")

    print("  nothing is dropped without a word")
    for text in ("undo last one", "undo please", "oops undo", "undo that one", "take that back"):
        w = World(tmp, "r2-undo%d" % len(text))
        w.build()
        w.say("100 example interested")
        _model({"kind": "chatter", "house": 0, "result": "", "back": "", "words": ""})
        w.say(text)
        _model(None)
        w.wait(minutes=4)
        w.run()
        check(w.crm.r["h1"]["status"] is None and w.knocks("h1")[0]["status"] == "undone" and not w.alerts, "%r takes it back" % text)
    w = World(tmp, "r2-undo-odd")
    w.build()
    w.say("100 example no answer")
    w.say("undo the green one")
    check("Nothing is undone yet" in w.slack.last_text() and w.knocks("h1")[0]["status"] == "saved", "an undo it cannot place asks, and is never silent")
    for text in ("nobody home, left packet", "3 truck in driveway no answer", "talked to owner, call Friday"):
        w = World(tmp, "r2-silent%d" % len(text))
        w.build()
        said = len(w.slack.sent())
        w.say(text)
        check(len(w.slack.sent()) > said and not w.knocks(), "%r with the model down: asked about, never dropped: %r" % (text, w.slack.last_text()))
    w = World(tmp, "r2-vague")
    w.build()
    w.say("he said no thanks at the corner house")
    check("I can't read that one right now" in w.slack.last_text() and not w.knocks(), "and one the rules cannot place is said: %r" % w.slack.last_text())
    w = World(tmp, "r2-settled")
    w.build()
    w.say("nobody home")
    w.say("100 example no answer")
    said = len(w.slack.sent())
    w.wait(minutes=31)
    w.run()
    check(any("never heard which house" in p["text"] for p in w.slack.sent()[said:]), "a knock on another house never settles a question about which house")

    print("  retries never count twice or overwrite a person")
    w = World(tmp, "r2-next")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"] = [("after", Boom(504, "late"))]
    w.tap(lst, "h1")
    w.crm.v["h1"]["f-x"] = "2026-12-25"
    w.wait(minutes=2)
    w.run()
    check(w.crm.attempts("h1") == "1" and w.crm.v["h1"]["f-x"] == "2026-12-25" and "attempt 1" in w.crm.notes["h1"][0]["message"],
          "a write that landed is one attempt, whatever a person changed after it: %r" % w.crm.v["h1"])
    w = World(tmp, "r2-date")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"] = [Boom(503, "down")]
    w.tap(lst, "h1")
    w.crm.v["h1"]["f-x"] = "2026-12-25"
    w.wait(minutes=2)
    w.run()
    check(w.crm.v["h1"]["f-x"] == "2026-12-25" and w.crm.attempts("h1") == "1" and w.crm.v["h1"]["f-s"] == "No answer, left packet",
          "a date a person set while a knock waited is theirs; the rest is saved: %r" % w.crm.v["h1"])
    w = World(tmp, "r2-stale")
    w.buttons()
    lst = w.build()
    real, seen = w.crm.field_values, []

    def stale(u):
        seen.append(1)
        v = real(u)
        return dict(v, **{"f-s": None}) if len(seen) == 2 else v
    w.crm.field_values = stale
    w.tap(lst, "h1")
    w.crm.v["h1"]["f-s"] = "Talked to owner"
    w.wait(minutes=2)
    w.run()
    check(w.crm.v["h1"]["f-s"] == "Talked to owner" and w.knocks("h1")[0]["status"] == "saved", "a status a person fixed while a check read stale is not written over")
    w = World(tmp, "r2-blocked")
    w.buttons()
    lst = w.build()
    w.crm.fail["set_field_values"], w.crm.fail["note_once"] = [Boom(403, "x")] * 2, [Boom(403, "x")] * 2
    w.tap(lst, "h1")
    w.crm.v["h1"]["f-n"] = "4"
    for _ in range(4):
        w.wait(minutes=20)
        w.run()
    check(w.crm.attempts("h1") == "5" and len(w.crm.notes["h1"]) == 1, "and neither is a number they set while nothing could be written: %r" % w.crm.attempts("h1"))

    print("  the sales post is called off, and a last name stays hidden")
    w = World(tmp, "r2-calloff")
    w.buttons()
    lst = w.build()
    w.crm.fail["record"] = [Boom(503, "down")] * 50
    w.form(lst, "h1", "interested", note="Mrs Alpha wants an offer", pick="interested")
    w.wait(minutes=4)
    w.run()
    check(len(w.alerts) == 1 and "Alpha" not in w.alerts[0], "sales was told, with no last name: %r" % w.alerts)
    w.say("undo 100 example")
    check(len(w.alerts) == 2 and w.alerts[1].startswith("Taken back"), "an undo before it ever reached DataSift still tells them")
    w = World(tmp, "r2-notename")
    w.buttons()
    lst = w.build()
    w.form(lst, "h1", "talked", note="Maria Alpha says call her brother", pick="talked")
    w.tap(lists.newest_open(CH), "fix", what="fix", value="open|%d" % lists.stop_of(lists.newest_open(CH), "h1")["n"])
    t, _ = w.drawn()
    check("Maria says call her brother" in t and "Alpha" not in t, "nor is it on the list when the house is opened again")
    w = World(tmp, "r2-deleted")
    w.build()
    w.say("100 example no answer")
    w.crm.record = lambda u: (_ for _ in ()).throw(Boom(404, "Not Found"))
    w.crm.field_values = lambda u: (_ for _ in ()).throw(Boom(404, "Not Found"))
    w.say("undo 100 example")
    check("not in DataSift any more" in w.slack.last_text() and w.knocks("h1")[0]["status"] == "undone", "undo on a deleted record says so, and does not keep trying")

    print("  two houses and no result")
    w = World(tmp, "r2-twotalk")
    w.build()
    w.say("skip 1 2")
    check("One house at a time" in w.slack.last_text() and all(x["state"] == "open" for x in lists.stops(lists.newest_open(CH))), "a command for two houses does neither, and says so")
    n = len(w.slack.sent())
    w.say("1 and 4 are on the same road, take those first")
    check(len(w.slack.sent()) == n and not w.knocks(), "talk about two houses gets no reply")
    for text in ("are 1 and 4 both vacant?", "which is closer, 1 or 4?", "are 1 and 4 done?"):
        w.say(text)
        check([p.get("name") for p in w.slack.sent("reactions.add")][-1:] == ["eyes"] and len(w.slack.sent()) == n and not w.knocks(),
              "a question about two houses is Roma's to answer, not turned away as two knocks: %r" % text)

    print("  loose words are not answers")
    w = World(tmp, "r2-loose")
    w.buttons()
    lst = w.build()
    w.tap(lst, "h2", user="U1")
    w.say("200 example talked to the owner", user="U2")
    for text in ("both", "again", "new one"):
        w.say(text, user="U2")
    check(w.crm.attempts("h2") == "1", "both, again and new said at the top of the channel answer nothing")
    w.say("count both", user="U2")
    check(w.crm.attempts("h2") == "2", "count both does")
    w = World(tmp, "r2-name")
    w.build()
    t = w.say("100 example no answer", user="U5")
    for text in ("vacant", "oops", "replace"):
        w.say(text, thread=t, user="U5")
    check(store.kv_get("door:name:U5") == "", "vacant, oops and replace are nobody's name: %r" % store.kv_get("door:name:U5"))


# ---------------------------------------------------------------------- a house whose owner died
NOTE_HEAD = "[Deep prospecting v5] 2026-11-13\n"
MADE_FIELDS = {"Decedent Name": "f-dec"}
SPOTS = {"45 Example Ct": (35.93, -83.93), "46 Example Ct": (35.94, -83.94), "9 Example Far": (36.9, -82.2), "100 Example St": (35.97, -83.99)}


def _dead(u="d1", street="100 Example St", vacant=True, first="Pat", last="Alpha", tags=("Auction Soon", "deceased"), lists_=("Foreclosure",), **kw):
    """A foreclosure house whose owner died, standing empty. Research names Kim, who lives elsewhere (_heir)."""
    r = rec(u, street, first, last, tags=tags, lists=lists_, **kw)
    r["address"]["vacant"] = vacant
    return r


def _heir(name="Kim Beta", first="Kim", rel="daughter", street="45 Example Ct", city="Maryville", st="TN", z="37801"):
    return {"must_sign": [{"who": name, "status": "Living, named in the obituary"}], "call_order": [], "verified": [name],
            "people": [{"name": name, "living": "Living", "relationship": rel, "ss_key": "k",
                        "trace_address": {"street": street, "city": city, "state": st, "zip": z}}], "index": {}, "owner_status": "Deceased"}


def _note(text, when="2026-11-13T10:00:00Z"):
    return [{"message": NOTE_HEAD + text, "created": when}]


class _Estate:
    """One world with a Decedent Name field, a map, and research on every house whose id starts with d."""

    def __init__(self, tmp, name, records, notes=None, values=None, research=None, sales=None, mode="live", spots=SPOTS):
        from .autopilot import heirlane
        from .doorknock import doors
        self.w = w = World(tmp, "estate-" + name, records, sales or {r["uuid"]: "2026-12-12" for r in records}, mode=mode)
        w.crm.fields.update(MADE_FIELDS)
        for u, v in (values or {}).items():
            w.crm.v[u].update(v)
        for u, ms in (notes or {}).items():
            w.crm.notes[u] = list(ms)
        found = {r["uuid"]: _heir() for r in records if r["uuid"].startswith("d")} if research is None else research
        doors.sheet.GEOCODE = lambda a: next((p for s, p in spots.items() if a.startswith(s)), None)
        heirlane.load_research = (lambda u, workflow="deep_prospect": found.get(u))
        w.buttons()

    def pick(self):
        from .doorknock import doors, logbook
        return doors.pick(self.w.crm, logbook.policy(), logbook.stage(), logbook.now())

    def on(self):
        from .doorknock import doors
        return [doors.label(s) for s in self.pick()["stops"]]

    def why(self):
        return {x["street"].split(",")[0]: x["why"] for x in self.pick()["left_off"]}


DOOR = "45 Example Ct (for 100 Example St)"


def _owner_died(check, tmp):
    import os
    from .autopilot import heirlane
    from .doorknock import doors
    real, geo = heirlane.load_research, doors.sheet.GEOCODE
    os.environ["AGENTS_DOORKNOCK_GEOCODER"] = "census"
    try:
        _who_is_dead(check, tmp)
        _whose_house(check, tmp)
        _at_their_door(check, tmp)
        _two_doors(check, tmp)
    finally:
        heirlane.load_research, doors.sheet.GEOCODE = real, geo
        os.environ["AGENTS_DOORKNOCK_GEOCODER"] = "off"


def _who_is_dead(check, tmp):
    from .autopilot import policy
    from .doorknock import estate, logbook
    print("  a house whose owner died is not knocked")
    plain = rec("h1", "100 Example St")

    def off(name, r, **kw):
        e = _Estate(tmp, "dead-" + name, [copy.deepcopy(r)], **kw)
        return e.on(), e.why().get("100 Example St", "")
    for name, r, kw in (
            ("flag", dict(plain, owner=dict(plain["owner"], deceased=True)), {}),
            ("tag", rec("h1", "100 Example St", tags=("Auction Soon", "deceased")), {}),
            ("verify", rec("h1", "100 Example St", tags=("Auction Soon", "Verify Deceased")), {}),
            ("reported", rec("h1", "100 Example St", tags=("Auction Soon", "Death Reported")), {}),
            ("obit", rec("h1", "100 Example St", lists=("Foreclosure", "Obituary")), {}),
            ("otag", rec("h1", "100 Example St", tags=("Auction Soon", "Obituary 30+ Days")), {}),
            ("probate", rec("h1", "100 Example St", lists=("Foreclosure", "Probate")), {}),
            ("ptag", rec("h1", "100 Example St", tags=("Auction Soon", "probate")), {}),
            ("preprob", rec("h1", "100 Example St", lists=("Foreclosure", "Pre-Probate/Deceased")), {}),
            ("heirs", rec("h1", "100 Example St", lists=("Foreclosure", "Estate and Heirs")), {}),
            ("decedent", plain, {"values": {"h1": {"f-dec": "Maria Alpha"}}}),
            ("county", plain, {"values": {"h1": {"f-dec": "ALPHA, MARIA J"}}}),
            ("estateof", plain, {"values": {"h1": {"f-dec": "Estate of Maria Alpha (deceased)"}}}),
            ("twodec", plain, {"values": {"h1": {"f-dec": "Lee Gamma and Maria Alpha"}}}), ("died", rec("h1", "100 Example St", tags=("Auction Soon", "Owner Died")), {}),
            ("passed", rec("h1", "100 Example St", tags=("Auction Soon", "Passed Away")), {}), ("decd", rec("h1", "100 Example St", tags=("Auction Soon", "Decd")), {}),
            ("onp", rec("h1", "100 Example St", tags=("Auction Soon", "Obituary, No Probate")), {})):
        on, why = off(name, r, **kw)
        check(on == [] and why == estate.NOT_EMPTY, "%s: the owner died or may have, so the house is left off and says why: %r" % (name, (on, why)))
    for i, text in enumerate((
            "Work the family.\n\nOwner status: Deceased. An obituary names him.",
            "Not a confirmed heir case. The owner (born 1932) may or may not be alive. Two vendors flag her deceased, but there is no obituary.\n\n"
            "Owner status: Unknown. Nothing was opened in this run.",
            "Call the house.\n\nOwner status: Unknown. One data company flagged the owner as deceased in 2012.",
            "The owner may or may not be living. Verify first.",
            "Call the house.\n\nOwner status: Unknown. No obituary was found, but two vendors flag the owner deceased.",
            "Call the house.\n\nOwner status: Unknown. SmartSkip's deceased flag is advisory only.",
            "Call the house.\n\nOwner status: Unknown. The owner may have died in 2012.",
            "Call the house.\n\nOwner status: Unknown. Two data companies list the owner as deceased.",
            "Call the house.\n\nOwner status: Unknown. The 'deceased 1932 - 2012' label comes from a people-search site.",
            "Call the house.\n\nOwner status: Unknown. His daughter texted that the owner died in May.",
            "Call the house.\n\nOwner status: Unknown. A neighbor says the owner died last year.",
            "Call the house.\n\nOwner status: Unknown. Two vendors list the owner and his wife as deceased.",
            "Call the house.\n\nOwner status: Unknown. An obituary matching the owner's name and age was found.",
            "Call the house.\n\nOwner status: Unknown. A 2021 obituary for a man of the owner's name and age could not be ruled out.",
            "Call the house.\n\nOwner status: Unknown. SmartSkip flags the owner deceased, no obituary found.",
            "Call the house.\n\nOwner status: Mixed: Pat deceased, Kim living (likely). Pat died in 1999.")):
        on, why = off("note%d" % i, plain, notes={"h1": _note(text)})
        check(on == [] and why == estate.NOT_EMPTY, "the research note says it: %r" % text[-90:])
    for i, text in enumerate((
            "Contact the owner first.\n\nOwner status: Unknown. A negative SmartSkip death flag does not prove he is living.",
            "Verify title.\n\nOwner status: Unknown. An absent obituary and a false skip trace deceased flag do not prove current living status.",
            "Call the owner.\n\nOwner status: Unknown. No vendor flags her deceased. No death is confirmed.",
            "Call the owner.\n\nOwner status: Unknown. Neither source flags him as dead.",
            "Call the owner.\n\nOwner status: Unknown. The skip trace did not flag the owner as deceased.",
            "Living owner. A vendor flags his brother deceased.\n\nOwner status: Living. Two vendors flag his late wife as deceased.",
            "Living owner.\n\nOwner status: Living. One old record lists the owner as deceased, and a 2026 court record shows her signing.",
            "Not an heir case. The only recent death on this block is a neighbor.\n\nOwner status: Living. Both owners are alive.",
            "Owner death is not confirmed. Verify title.\n\nOwner status: Unknown. No matching death was established.",
            "Call the owner.\n\nOwner status: Unknown. The skip trace flags her late husband as deceased.",
            "Call the owner.\n\nOwner status: Unknown. Two phone numbers are flagged dead.",
            "Call the owner.\n\nOwner status: Unknown. SmartSkip flag deceased: FALSE.",
            "Call the owner.\n\nOwner status: Unknown. Her brother may or may not be alive.",
            "Call the owner.\n\nOwner status: Unknown. No obituary matching the owner was found.",
            "Call the owner.\n\nOwner status: Unknown. The owner is not deceased per any source.",
            "Call the owner.\n\nOwner status: Unknown. The same-name obituary is for a different man.",
            "Call the owner, not heirs. The obituary is for her brother.\n\nOwner status: Unknown. Katherine's obituary named Mark among survivors in 2024.",
            "Contact the owner.\n\nOwner status: Unknown. A negative obituary search, a non-deceased skip trace flag and an age do not prove he is alive.")):
        e = _Estate(tmp, "alive%d" % i, [copy.deepcopy(plain)], notes={"h1": _note(text)})
        check(e.on() == ["100 Example St"], "nobody says the owner died, so the house stays on: %r %r" % (text[-80:], e.why()))
    e = _Estate(tmp, "newest", [copy.deepcopy(plain)], notes={"h1": _note("x\n\nOwner status: Deceased. y") + _note("x\n\nOwner status: Living. y", "2026-11-20T10:00:00Z")})
    check(e.on() == ["100 Example St"], "the newest research note is the one that counts")
    e = _Estate(tmp, "typed", [copy.deepcopy(plain)], notes={"h1": [{"message": "Owner status: Deceased, says the neighbor", "created": "2026-12-01T10:00:00Z"}]})
    check(e.on() == ["100 Example St"], "words a person typed are not a research note")
    for dec in ("Lee Gamma", "Mario Alpha", "R. Alpha", "Lee Alpha", "Alpha, Lee"):
        e = _Estate(tmp, "otherdec" + re.sub(r"\W", "", dec), [copy.deepcopy(plain)], values={"h1": {"f-dec": dec}})
        check(e.on() == ["100 Example St"], "a Decedent Name that is somebody else, a husband too, says nothing about this owner (%s)" % dec)
    e = _Estate(tmp, "donna", [rec("h1", "100 Example St", "Donna", "Alpha")], values={"h1": {"f-dec": "Don Alpha"}})
    check(e.on() == ["100 Example St"], "Don Alpha is Donna Alpha's husband")
    for t in ("Not Deceased", "Probate Cleared", "living", "Life Estate", "Inherited"):
        check(_Estate(tmp, "tag" + re.sub(r"\W", "", t), [rec("h1", "100 Example St", tags=("Auction Soon", t))]).on() == ["100 Example St"], "the tag %s is no sign" % t)

    print("  the Owner Deceased field counts the day it is set")

    def fields(e, down=()):
        logbook.POLICY = policy.parse({
            "business": {"timezone": "America/New_York", "hours": "08:00-18:00", "days": "Mon-Fri"}, "caps": {"daily_usd": 25},
            "people": {"callers": [{"name": "Avery", "uuid": "u-avery"}]}, "gate": {"read_fields": True},
            "stages": {"door_knocks": {"kind": "doorknocks", "owner": "sales", "mode": "live", "schedule": ["08:15 Mon-Fri"], "lead_to": "Avery"}}},
            {"analysis", "research", "sales", "ops"})
        left = list(down)

        def custom_fields(u):
            if left:
                raise left.pop(0)
            return {"Owner Deceased": e.w.crm.v[u]["f-od"]} if e.w.crm.v[u].get("f-od") else {}
        e.w.crm.custom_fields = custom_fields
    e = _Estate(tmp, "fresh", [copy.deepcopy(plain)])
    fields(e)
    before = e.on()
    e.w.crm.v["h1"]["f-od"] = "yes"
    check(before == ["100 Example St"] and e.on() == [], "blank when it was last read, yes now")
    e = _Estate(tmp, "badread", [copy.deepcopy(plain), rec("h2", "200 Example Ave")])
    e.w.crm.v["h1"]["f-od"] = "yes"
    fields(e, [Boom(503, "down")])
    try:
        e.on()
        check(False, "a read that failed was taken for a blank")
    except Boom:
        check(True, "a read that failed is the whole list's to try again")
    check(e.on() == ["200 Example Ave"], "and then it reads yes, never a week of no")
    e = _Estate(tmp, "refused", [copy.deepcopy(plain), rec("h2", "200 Example Ave")])
    fields(e, [Boom(403, "no")])
    check(e.on() == ["200 Example Ave"], "one record DataSift will not open costs only itself")
    from .autopilot import stages
    ctx = stages.Ctx(policy=logbook.POLICY, stage=logbook.stage(), crm=e.w.crm, run_id="x", now=logbook.now(), live=False,
                     out=stages.Summary(stage="x", kind="x", owner="x", mode="plan", live=False))
    fields(e, [Boom(503, "down")])
    e.w.crm.v["h2"]["f-od"] = "yes"
    from .autopilot import ledger
    ledger.drop_fact("h2", "custom_fields")
    first, second = ctx.verdict(e.w.crm.r["h2"], "task").ok, ctx.verdict(e.w.crm.r["h2"], "task").ok
    check(first and not second and ctx.out.problems, "for every stage, one failed read is said and tried again, not kept as a blank")

    print("  and every other rule still holds it first")
    for name, r, want in (("dnm", _dead(tags=("Auction Soon", "deceased", "Do Not Market")), "Do Not Market"), ("lead", _dead(status="new_lead"), "already a lead"),
                          ("llc", _dead(company="Example Holdings LLC", first="", last=""), "company"), ("value", _dead(value=900000), "over $700,000"),
                          ("dnc", _dead(lists_=("Foreclosure", "DNC")), "opted out"), ("sold", _dead(tags=("Auction Soon", "deceased", "recently sold")), "sold"),
                          ("lit", _dead(tags=("Auction Soon", "deceased", "Litigator")), "litigator")):
        on, why = off(name, r)
        check(on == [] and want in why, "%s is still the reason: %r" % (name, why))
    e = _Estate(tmp, "listed", [dict(_dead(), mls="Pending")])
    check(e.on() == [] and "MLS" in e.why()["100 Example St"], "so is a listing")
    e = _Estate(tmp, "research", [rec("h1", "100 Example St", status="Deep Prospecting")])
    check(e.on() == [] and "held out for research" in e.why()["100 Example St"], "a living owner's house in research is still held: %r" % e.why())
    for tag in ("Curative", "Tax Sale Redemption"):
        e = _Estate(tmp, "hold-" + tag[:3], [_dead(tags=("Auction Soon", "deceased", tag))])
        logbook.POLICY.gate.research_tags = ["Tax Sale Redemption", "Curative"]
        check(e.on() == [], "a %s house is still held from a visit" % tag)


def _whose_house(check, tmp):
    from .autopilot import heirlane, ledger
    from .doorknock import estate, logbook
    print("  the one exception: the decision maker's own house, while that house is empty")
    e = _Estate(tmp, "go", [_dead()])
    s = (e.pick()["stops"] or [{}])[0]
    check(s.get("street") == "45 Example Ct" and s.get("about") == "100 Example St, Knoxville" and s.get("record") == "d1" and s.get("who") == "Kim (daughter)"
          and s.get("city") == "Maryville" and s.get("zip") == "37801", "the stop is the decision maker's house, on the foreclosure's record: %r" % s)
    check(_Estate(tmp, "status", [_dead(status="Deep Prospecting")]).on() == [DOOR], "even while the record reads Deep Prospecting")
    check(_Estate(tmp, "lived", [_dead(vacant=False)]).why() == {"100 Example St": estate.NOT_EMPTY}, "nobody goes while somebody may live there")
    r = _dead()
    del r["address"]["vacant"]
    check(_Estate(tmp, "novac", [r]).on() == [], "a house nobody has called empty is not empty")
    for tag in ("Verify Deceased", "Death Reported"):
        check(_Estate(tmp, "open" + tag[:3], [_dead(tags=("Auction Soon", "deceased", tag))]).why() == {"100 Example St": estate.UNSETTLED}, "nor while %s is open" % tag)
    r = dict(_dead(tags=("Auction Soon",)))
    check(_Estate(tmp, "maybe", [r], notes={"d1": _note("x\n\nOwner status: Unknown. Two vendors flag her deceased.")}).why() == {"100 Example St": estate.UNSETTLED},
          "nor on a death nobody has settled")
    check(_Estate(tmp, "settled", [r], notes={"d1": _note("x\n\nOwner status: Deceased. An obituary names her.")}).on() == [DOOR], "a settled one is enough by itself")
    for i, (kw, text) in enumerate(((dict(lists_=("Foreclosure", "Obituary"), tags=("Auction Soon",)), "Owner status: Living. The obituary on file is her mother's."),
                                    (dict(lists_=("Foreclosure", "Pre-Probate/Deceased"), tags=("Auction Soon",)), "Owner status: Living. Confirmed on a call."),
                                    (dict(lists_=("Foreclosure", "Obituary"), tags=("Auction Soon",)), "Owner status: Unknown. Two vendors flag her deceased."))):
        check(_Estate(tmp, "living%d" % i, [_dead(**kw)], notes={"d1": _note("Call.\n\n" + text)}).why() == {"100 Example St": estate.UNSETTLED},
              "a list that speaks of a death never outweighs research that did not settle one: %r" % text)
    for st in ("Living", "Unknown", ""):
        check(_Estate(tmp, "st" + st, [_dead()], research={"d1": dict(_heir(), owner_status=st)}).why() == {"100 Example St": estate.UNSETTLED}, "nor when the research on this box reads %r" % st)

    print("  nowhere to go")
    for name, kw, want in (("box", {"street": "PO Box 45"}, estate.NO_HOME), ("boxn", {"street": "45 P.O. Box 9"}, estate.NO_HOME), ("pmb", {"street": "9 Example Rd PMB 45"}, estate.NO_HOME),
                           ("co", {"street": "45 Example Ct C/O Lee Gamma"}, estate.NO_HOME), ("blank", {"street": ""}, estate.NO_HOME), ("nonum", {"street": "Example Ct"}, estate.NO_HOME),
                           ("nozip", {"z": ""}, estate.NO_HOME), ("nocity", {"city": ""}, estate.NO_HOME), ("state", {"st": "GA"}, estate.NO_HOME),
                           ("far", {"street": "9 Example Far"}, estate.TOO_FAR), ("lost", {"street": "77 Nowhere Ln"}, estate.TOO_FAR)):
        e = _Estate(tmp, "home-" + name, [_dead()], research={"d1": _heir(**kw)})
        check(e.why() == {"100 Example St": want}, "%s is nowhere to go: %r" % (name, e.why()))
    for house, other in (("100 Mt Example Rd", "100 Mount Example Rd"), ("100 1st Example St", "100 First Example St"), ("100 Example Heights", "100 Example Hts"),
                         ("100 Highway 33", "100 State Route 33"), ("100 Example St", "100 Example Street")):
        e = _Estate(tmp, "same" + re.sub(r"\W", "", other), [_dead(street=house)], research={"d1": _heir(street=other, city="Knoxville", z="37917")},
                    spots={other: (35.9, -83.9), house: (35.9, -83.9)})
        check(e.on() == [], "%s is the empty house again, spelled %s: %r" % (other, house, e.on()))
    check(_Estate(tmp, "twin", [_dead()], research={"d1": _heir(street="100 Example St")}).on() == ["100 Example St (for 100 Example St)"], "the same number and street in another town is another house")

    print("  only somebody research verified, and never whoever died")
    for name, res in (("unverified", dict(_heir(), verified=[])), ("nolist", {k: v for k, v in _heir().items() if k != "verified"}),
                      ("none", {"must_sign": [], "people": [], "index": {}, "verified": [], "owner_status": "Deceased"}),
                      ("label", dict(_heir(), must_sign=[{"who": "Kim Beta", "status": "UNVERIFIED: possible signer"}])),
                      ("deadkin", dict(_heir(), people=[dict(_heir()["people"][0], living="Deceased")])),
                      ("role", dict(_heir(), must_sign=[{"who": "the executor of the estate", "status": "Living"}]))):
        check(_Estate(tmp, "r-" + name, [_dead()], research={"d1": res}).why() == {"100 Example St": estate.NO_HOME}, "%s: nobody verified, nobody visited" % name)
    check(_Estate(tmp, "r-no", [_dead()], research={}).why() == {"100 Example St": estate.NO_HOME}, "nor with no research on this box")
    for first, name in (("Pat", "Pat Alpha"), ("Pat", "Patricia Alpha"), ("Pat", "PAT J ALPHA"), ("Bill", "William Alpha")):
        e = _Estate(tmp, "owner" + re.sub(r"\W", "", name), [_dead(first=first)], research={"d1": _heir(name=name, first=first)})
        check(e.on() == [], "research that once called the owner living never sends anybody to ask for them (%s): %r" % (name, e.on()))
    for dec in ("Kim Beta", "KIM R BETA", "Kym Beta", "Beta, Kim", "Estate of Kim Beta", "Kim Beta (deceased)", "Pat Alpha and Kim Beta", "K. Beta", "Kimberly Ann Beta",
                "Kim Betta", "Pat Alpha; Kim Beta", "Beta Kim", "Beta", "Kim Ann Beta", "Ann Kim Beta"):
        check(_Estate(tmp, "dec" + re.sub(r"\W", "", dec), [_dead()], values={"d1": {"f-dec": dec}}).on() == [], "the person who died is never who to ask for (%s)" % dec)
    for dec in ("Pat Alpha", "Pat Beta", "Alpha, Pat"):
        check(_Estate(tmp, "kin" + re.sub(r"\W", "", dec), [_dead()], values={"d1": {"f-dec": dec}}).on() == [DOOR], "a daughter with the same last name is not the one who died (%s)" % dec)
    r = _dead(first="Kim", last="Beta")
    check(_Estate(tmp, "noswap", [copy.deepcopy(r)]).on() == [], "the owner of record is never the decision maker by name alone")
    e = _Estate(tmp, "swap", [copy.deepcopy(r)], values={"d1": {"f-dec": "Pat Alpha"}})
    ledger.set_fact("d1", "ownerswap_done", {"to": "Kim Beta"})
    check(e.on() == [DOOR], "only when this box put them there as the decision maker")
    e = _Estate(tmp, "swapdead", [copy.deepcopy(r)], values={"d1": {"f-dec": "Beta, Kim"}})
    ledger.set_fact("d1", "ownerswap_done", {"to": "Kim Beta"})
    check(e.on() == [], "and not when the record says they are who died")
    for i, (text, want) in enumerate((
            ("Kim Beta, the executor, died in March.", []), ("Pat died. Kim Beta is deceased per the obituary.", []), ("Pat died. Kim Beta died in March and no probate was opened.", []),
            ("Pat died. Kim, the daughter, died in March.", []), ("Pat died. Kim Beta passed in March.", []), ("Pat died. Kim Beta's obituary ran in March.", []),
            ("Pat died. Kim Beta was the daughter. She died in March.", []), ("Pat died. The late Kim Beta was the daughter.", []), ("Pat died. Kim R. Beta has since died.", []),
            ("Pat died. Kim Beta, the daughter, decides. Pat Alpha died in 2025.", [DOOR]), ("Pat died. Kim Beta is not deceased.", [DOOR]),
            ("Pat Alpha died in 2025 and his daughter Kim Beta decides.", [DOOR]), ("Pat Alpha died in 2025, leaving a daughter, Kim Beta.", [DOOR]),
            ("Owner is deceased; daughter Kim Beta signs.", [DOOR]), ("Kim Beta is the executor for Pat Alpha, who died in 2025.", [DOOR]),
            ("Kim Beta, daughter of Pat Alpha, who died in 2025, decides.", [DOOR]))):
        e = _Estate(tmp, "bury%d" % i, [_dead()], notes={"d1": _note(text + "\n\nOwner status: Deceased. An obituary names him.")})
        check(e.on() == want, "what the newest research note says of the decision maker counts: %r %r" % (text, e.on() or e.why()))
    for day, want in (("2026-11-13T10:00:00Z", [DOOR]), ("2026-11-14T10:00:00Z", [DOOR]), ("2026-11-20T10:00:00Z", [])):
        e = _Estate(tmp, "stale" + day[8:10], [_dead()], research={"d1": dict(_heir(), finished="2026-11-13T09:00:00+00:00")}, notes={"d1": _note("x\n\nOwner status: Deceased. y", day)})
        check(e.on() == want, "research older than the newest research note names nobody (note of %s): %r" % (day[:10], e.on()))
    r = _dead()
    r["owner"]["address"] = {"street": "45 Example Court", "city": "Maryville", "state": "TN", "postal_code": "37801", "vacant": True}
    check(_Estate(tmp, "bothempty", [copy.deepcopy(r)]).on() == [], "the dead owner's own house, empty too, is nowhere to go")
    r["owner"]["address"]["vacant"] = False
    check(_Estate(tmp, "widow", [copy.deepcopy(r)]).on() == [DOOR], "lived in, by somebody research verified there, it is their house")
    two = _heir("Lee Gamma", "Lee", "son", "9 Example Far")
    both = dict(two, must_sign=two["must_sign"] + _heir()["must_sign"], verified=["Lee Gamma", "Kim Beta"], people=two["people"] + _heir()["people"])
    check(_Estate(tmp, "second", [_dead()], research={"d1": both}).on() == [DOOR], "a first signer too far away: the next one who is near")
    e = _Estate(tmp, "broken", [_dead(), rec("h2", "200 Example Ave")])
    heirlane.load_research = lambda u, workflow="deep_prospect": (_ for _ in ()).throw(KeyError("torn file"))
    check(e.on() == ["200 Example Ave"], "a research file that will not read never costs the day's list: %r" % e.on())
    from .doorknock import doors
    e = _Estate(tmp, "nomap", [_dead(), rec("h2", "200 Example Ave")])
    doors.sheet.GEOCODE = lambda a: (_ for _ in ()).throw(OSError("the map is down"))
    check(e.on() == ["200 Example Ave"], "nor does a map that is down")

    print("  a hold on their own house is a hold on their door")
    for name, kw, more in (("Do Not Market", dict(tags=("Do Not Market",)), {}), ("DNC list", dict(lists=("DNC",)), {}), ("litigator", dict(tags=("Litigator",)), {}),
                           ("a lead", dict(status="Hot Lead"), {}), ("listed", {}, {"mls": "Listed"}), ("Curative", dict(tags=("Curative",)), {}),
                           ("Tax Sale Redemption", dict(tags=("Tax Sale Redemption",)), {}), ("its owner is dead", dict(tags=("deceased",)), {}),
                           ("not interested", dict(status="not_interested"), {})):
        h = dict(rec("x9", "45 Example Ct", "Kim", "Beta", city="Maryville", owner="o-kim", **dict({"tags": (), "lists": ()}, **kw)), **more)
        h["address"]["postal_code"] = "37801"
        e = _Estate(tmp, "own-" + re.sub(r"\W", "", name), [_dead(), h], sales={"d1": "2026-12-12"})
        logbook.POLICY.gate.research_tags = ["Tax Sale Redemption", "Curative"]
        check(e.on() == [] and e.why()["100 Example St"].startswith("the owner died, and the decision maker's own house is held"), "%s: %r" % (name, (e.on(), e.why())))
    north = dict(SPOTS, **{"45 N Testwood Rd": (35.92, -83.92), "45 North Testwood Rd": (35.92, -83.92), "45 Mount Sample Rd": (35.92, -83.92), "45 Example": (35.93, -83.93)})
    for theirs, ours in (("45 N Testwood Rd", "45 North Testwood Rd"), ("45 North Testwood Rd", "45 N Testwood Rd"), ("45 Mt Sample Rd", "45 Mount Sample Rd"), ("45 Example Ct", "45 Example")):
        h = rec("x9", theirs, "Kim", "Beta", city="Maryville", owner="o-kim", tags=("Do Not Market",), lists=())
        h["address"]["postal_code"] = "37801"
        e = _Estate(tmp, "spelled" + re.sub(r"\W", "", theirs), [_dead(), h], research={"d1": _heir(street=ours)}, spots=north, sales={"d1": "2026-12-12"})
        check(e.on() == [] and "is held" in e.why()["100 Example St"], "their held house is found however its street is spelled (%s, %s): %r" % (theirs, ours, e.on()))
    many = [rec("y%03d" % i, "45 N%03d Sample St" % i, tags=(), lists=()) for i in range(130)]
    h = rec("x9", "45 N Testwood Rd", "Kim", "Beta", city="Maryville", owner="o-kim", tags=("Do Not Market",), lists=())
    h["address"]["postal_code"] = "37801"
    e = _Estate(tmp, "manyrows", [_dead()] + many + [h], research={"d1": _heir(street="45 N Testwood Rd")}, spots=north, sales={"d1": "2026-12-12"})
    real = e.w.crm.search
    e.w.crm.search = lambda must, limit=25, offset=0: (lambda got: (got[0], got[1][offset:offset + limit]))(real(must))
    check(e.on() == [], "and when it is far down DataSift's answer")
    for st in ("45-Testwood", "45", "45 Testwood-", "45.Example"):
        e = _Estate(tmp, "odd" + re.sub(r"\W", "", st), [_dead(), rec("h2", "200 Example Ave")], research={"d1": _heir(street=st)}, spots={st: (35.93, -83.93)})
        check(e.on() == ["200 Example Ave"] or e.on()[-1:] == ["200 Example Ave"], "an odd address in the research never costs the list (%s): %r" % (st, e.on()))
    from .doorknock import doors as doors_mod
    e = _Estate(tmp, "ourbug", [_dead(), rec("h2", "200 Example Ave")])
    real_visit, estate.visit = estate.visit, lambda *a: {}["bug"]
    try:
        check(e.on() == ["200 Example Ave"] and "would not open it" in e.why()["100 Example St"], "nor does a mistake of ours on one house: %r" % e.on())
    finally:
        estate.visit = real_visit
    e = _Estate(tmp, "outage", [_dead(), rec("h2", "200 Example Ave")])
    e.w.crm.search = lambda *a, **k: (_ for _ in ()).throw(Boom(500, "server error"))
    try:
        e.on()
        check(False, "DataSift down while the decision maker's house is looked up was taken for an answer")
    except Boom:
        check(doors_mod is not None, "DataSift down is the whole list's to try again")
    h = rec("x9", "45 Example Ct", "Kim", "Beta", city="Maryville", owner="o-kim", tags=(), lists=())
    h["address"]["postal_code"] = "37801"
    e = _Estate(tmp, "own-fine", [_dead(), h], sales={"d1": "2026-12-12"})
    check(e.on() == [DOOR] and e.pick()["stops"][0]["own"] == ["x9"], "with nothing against it, they may be visited")
    bad = dict(copy.deepcopy(h), uuid="x8", tags=[{"title": "Do Not Market"}])
    e = _Estate(tmp, "own-two", [_dead(), h, bad], sales={"d1": "2026-12-12"})
    check(e.on() == [], "of two records for that address, one held is enough")
    for name, city, z in (("zip", "Elsewhere", "37801"), ("town", "Maryville", "37999")):
        e = _Estate(tmp, "own-" + name, [_dead(), dict(copy.deepcopy(bad), address=dict(bad["address"], city=city, postal_code=z))], sales={"d1": "2026-12-12"})
        check(e.on() == [], "its %s alone ties the record to their house" % name)
    e = _Estate(tmp, "own-other", [_dead(), dict(copy.deepcopy(bad), address=dict(bad["address"], city="Elsewhere", postal_code="37999"))], sales={"d1": "2026-12-12"})
    check(e.on() == [DOOR], "the same street in another town with another zip is somebody else's")

    print("  what the team saw beats the vacant mark")

    def knock(label, n, where="", when="2026-12-0%dT19:00:00Z", said=""):
        return {"message": "Door knock attempt %d, Tue Dec %d 2:00 PM, Sam: %s.%s%s" % (n, n, label, (" At the decision maker's house, %s." % where) if where else "", said),
                "created": when % n, "author": {"first_name": "Key"}}
    r = _dead(vacant=False)
    check(_Estate(tmp, "saw1", [copy.deepcopy(r)], notes={"d1": [knock("Vacant", 1)]}, values={"d1": {"f-s": "Vacant", "f-n": "1"}}).on() == [DOOR],
          "a Vacant knock at the house is what sends them to the decision maker")
    check(_Estate(tmp, "saw2", [copy.deepcopy(r)], notes={"d1": [knock("Vacant", 1), knock("Someone else answered", 2)]}).on() == [], "until somebody answers there")
    check(_Estate(tmp, "saw3", [_dead()], notes={"d1": [knock("Talked to owner", 1)]}).on() == [], "somebody at the door beats DataSift's vacant mark")
    check(_Estate(tmp, "saw4", [copy.deepcopy(r)], notes={"d1": [knock("Vacant", 1), knock("No answer", 2)]}).on() == [DOOR], "no answer says neither way")
    check(_Estate(tmp, "saw5", [copy.deepcopy(r)], notes={"d1": [knock("Vacant", 1), knock("Someone else answered", 2, "45 Example Ct, Maryville")]},
                  values={"d1": {"f-s": "Decision maker's house: Someone else answered", "f-x": "2026-12-03"}}).on() == [DOOR],
          "who answers at the decision maker's says nothing about the empty house")
    check(_Estate(tmp, "saw6", [copy.deepcopy(r)], notes={"d1": [knock("Vacant", 1, said=" Note: neighbor was At the decision maker's house, he said")]}).on() == [DOOR],
          "a person's own words never move a knock to the other door")

    print("  when it comes back")
    e = _Estate(tmp, "back1", [_dead()], values={"d1": {"f-n": "2", "f-s": "Decision maker's house: No answer", "f-x": "2026-12-05"}})
    check(e.pick()["waiting"] == [{"street": "45 Example Ct", "why": "comes back Dec 5"}], "a visit waits its days like any knock: %r" % e.pick()["waiting"])
    e = _Estate(tmp, "back2", [_dead()], values={"d1": {"f-n": "2", "f-s": "Decision maker's house: Wrong house", "f-x": None}})
    check("wrong house" in (e.pick()["waiting"] or [{"why": ""}])[0]["why"], "one that ended at the decision maker's stays off: %r" % e.pick()["waiting"])
    e = _Estate(tmp, "back3", [_dead()], values={"d1": {"f-n": "1", "f-s": "No answer", "f-x": "2026-12-09"}})
    check(e.on() == [DOOR], "a date set at the empty house never holds up the decision maker's")
    e = _Estate(tmp, "back4", [rec("h1", "100 Example St")], values={"h1": {"f-n": "1", "f-s": "Decision maker's house: Vacant", "f-x": None}})
    check(e.on() == ["100 Example St"], "nor does the other way about")


def _at_their_door(check, tmp):
    from .doorknock import build, chat, context, doors, lists, logbook, screen
    print("  a visit, from the list to the record")
    e = _Estate(tmp, "door", [_dead(), rec("h2", "200 Example Ave", lat=35.96, lon=-83.96)])
    w = e.w
    lst = w.build()
    text, blocks = w.drawn()
    check("*Decision maker's house.* Ask for Kim (daughter). It's about 100 Example St, Knoxville: the owner died or may have, and that house is empty." in text
          and "45 Example Ct" in text and text.count("Ask for Kim") == 1, "the list says whose door it is and which house it is about: %s" % text[:600])
    stop = lists.stop_of(lst, "d1")
    menus = {b["block_id"].split("|")[2]: [o["value"] for el in b["elements"] if el["type"] == "static_select" for o in el["options"]]
             for b in blocks if b["type"] == "actions" and b["block_id"].startswith("door|") and "|fix" not in b["block_id"]}
    check("died" not in menus["d1"] and "died" in menus["h2"] and "vacant" in menus["d1"], "nobody logs the owner's death at the decision maker's door")
    check("45%20Example%20Ct" in doors.directions(stop) and "records/properties/d1" in text, "Directions goes to the door, Open record to the foreclosure")
    mine = next(x for x in context.list_facts([lst])["houses"] if x["street"] == "45 Example Ct")
    check(mine["decision_maker_visit_about"] == "100 Example St, Knoxville" and "Beta" not in json.dumps(mine), "Roma is told the same, with no last name")
    w.tap(lst, "d1")
    k = w.knocks("d1")[0]
    note = w.crm.notes["d1"][0]["message"]
    check(k["status"] == "saved" and w.crm.v["d1"]["f-n"] == "1" and w.crm.v["d1"]["f-s"] == "Decision maker's house: No answer, left packet"
          and "Sam: No answer, left packet. At the decision maker's house, 45 Example Ct, Maryville." in note,
          "the record says it was the decision maker's house: %r %r" % (w.crm.v["d1"]["f-s"], note))
    st = doors.record_state(w.crm.v["d1"], doors.field_ids(w.crm))
    check(st["status"] == "No answer, left packet" and st["at_home"] is True and st["attempts"] == 1, "and reads back as that: %r" % st)
    b = doors.board_words(w.crm.notes["d1"], [])
    check(b["by"] == "Sam" and b["seen"] == "" and b["said"] == "", "the note reads back too, and says nothing about the empty house: %r" % b)
    check(DOOR in w.drawn()[0], "the finished line says both houses")
    w.tap(lists.newest_open(CH), "fix", what="fix", value="open|%d" % stop["n"])
    check("Last knock Dec 3: No answer, left packet (Sam)." in w.drawn()[0], "opened again, its last knock was at this door")
    w.say("undo 45 example")
    check(w.crm.v["d1"]["f-n"] is None and w.crm.v["d1"]["f-s"] is None and not w.crm.notes["d1"] and
          lists.stop_of(lists.newest_open(CH), "d1")["street"] == "45 Example Ct", "undo puts it all back, and the stop is still the decision maker's house")
    w.say("45 example talked to her, call Friday")
    check(w.knocks("d1")[-1]["status"] == "saved" and DOOR in w.slack.last_text() and w.crm.v["d1"]["f-s"] == "Decision maker's house: Talked to owner",
          "typed by the decision maker's address, it saves there: %r" % w.slack.last_text())

    print("  a note says which door, and names stay out of slack")
    w = _Estate(tmp, "notedoor", [_dead()]).w
    w.build()
    w.say("note house 1 big dog in the yard")
    check("Door note at the decision maker's house, 45 Example Ct, Maryville, Thu Dec 3" in w.crm.notes["d1"][0]["message"], "a note says which door: %r" % w.crm.notes["d1"][0]["message"])
    w.form(lists.newest_open(CH), "d1", "note", note="Kim Beta says Pat Alpha's probate opens Monday")
    check("Beta" in w.crm.notes["d1"][1]["message"] and "Beta" not in w.drawn()[0] and "Alpha" not in w.drawn()[0],
          "it keeps every word in DataSift, and no last name in Slack: %s" % w.drawn()[0][:700])
    for name, kw in (("research", {"notes": {"d1": _note("Pat died. Kim Beta, the daughter, decides.\n\nOwner status: Deceased. x")}}),
                     ("board", {"notes": {"d1": [{"uuid": "n", "message": "Spoke with Kim Beta, she wants to sell", "created": "2026-12-02T10:00:00Z", "author": {"first_name": "Avery"}}]}}),
                     ("knock", {"notes": {"d1": [{"uuid": "n", "message": "Door knock attempt 1, Tue Dec 1 2:00 PM, Sam: Vacant. Note: neighbor says Kim Beta has the keys.",
                                                  "created": "2026-12-01T19:00:00Z"}]}, "values": {"d1": {"f-n": "1", "f-s": "Vacant", "f-l": "2026-12-01"}}}),
                     ("rel", {"research": {"d1": _heir(rel="Daughter of Pat Alpha")}}), ("decedent", {"research": {"d1": _heir(rel="Daughter of Lee Gamma")}, "values": {"d1": {"f-dec": "Gamma, Lee J"}}}),
                     ("decd", {"research": {"d1": _heir(rel="Daughter of Lee Gamma")}, "values": {"d1": {"f-dec": "Lee Gamma, Deceased"}}})):
        w = _Estate(tmp, "name-" + name, [_dead()], **kw).w
        lst = w.build()
        w.say("show house 1")
        seen = json.dumps(w.slack.sent() + w.slack.sent("chat.update")) + json.dumps(context.list_facts([lst]))
        check("Kim" in seen and "Beta" not in seen and "Alpha" not in seen and "Gamma" not in seen, "%s: no last name in anything Slack or Roma is shown" % name)
    w = _Estate(tmp, "doorheir", [_dead()]).w
    lst = w.build()
    w.form(lst, "d1", "talked", note="Kim Beta said Mr Alpha died in May", pick="talked")
    w.tap(lists.newest_open(CH), "fix", what="fix", value="open|%d" % lists.stop_of(lst, "d1")["n"])
    check("Kim said the owner died in May" in w.drawn()[0] and "Beta" not in w.drawn()[0], "nor in a note shown on the card: %s" % w.drawn()[0][:700])
    w = World(tmp, "estate-skipname")
    w.buttons()
    w.build()
    w.say("skip house 1 Maria Alpha asked us to wait")
    check("Alpha" not in json.dumps(w.slack.sent() + w.slack.sent("chat.update")) and "Maria asked us to wait" in w.drawn()[0], "nor in why a house was skipped")
    w.say("nobody home, number on the door is 865-000-5501")
    w.wait(minutes=31)
    w.run()
    check("never heard which house" in w.slack.last_text() and not PHONE.search(w.slack.last_text()), "nor a phone in a question nobody answered: %r" % w.slack.last_text())

    print("  named by the empty house, it asks")
    w = _Estate(tmp, "ask", [_dead(), rec("h2", "200 Example Ave")]).w
    w.build()
    t = w.say("100 example no answer, left packet")
    check(not w.knocks() and "Did you mean %s?" % DOOR in w.slack.sent()[-1]["text"], "the empty house is not the stop, so it asks: %r" % w.slack.sent()[-1]["text"])
    w.say("yes", thread=t)
    check(w.crm.v["d1"]["f-s"] == "Decision maker's house: No answer, left packet", "a yes saves it at the decision maker's")
    w = _Estate(tmp, "ask2", [_dead(), rec("h2", "200 Example Ave")]).w
    w.build()
    t = w.say("100 example vacant")
    w.say("no", thread=t)
    check(not w.knocks() and w.crm.writes() == [], "a no saves nothing")
    w.say("status 100 example warm lead")
    check(not w.knocks() and w.crm.writes() == [], "and a status is never set by a house that is not on the list")
    t = w.say("100 example owner died")
    check("Did you mean 45 Example Ct" in w.slack.sent()[-1]["text"], "the owner's death told about the empty house asks too")
    w.say("yes", thread=t)
    check(not w.knocks() and "already says the owner died" in w.slack.last_text() and w.crm.writes() == [], "and is still not logged twice: %r" % w.slack.last_text())
    for text in ("100 example told us to stop", "100 example interested", "100 example not interested"):
        w.say(text)
        check("Did you mean 45 Example Ct" in w.slack.sent()[-1]["text"] and not w.knocks(), "so is any bigger result: %s" % text)
    w.say("100 example")
    check("the stop is the decision maker's house: %d is 45 Example Ct" % lists.stop_of(lists.newest_open(CH), "d1")["n"] in w.slack.last_text() and not w.knocks(),
          "the empty house's address is told where the stop is, and is never a yes to that question: %r" % w.slack.last_text())
    w.say("note 100 example dog in yard")
    check(not w.knocks() and w.crm.writes() == [], "a note is not put on a house nobody named")
    w.say("200 example no answer, left packet at 100 example")
    check(not w.knocks() and "one house at a time" in w.slack.last_text(), "the empty house beside another is two houses: %r" % w.slack.last_text())
    w = _Estate(tmp, "town", [_dead()], research={"d1": _heir(street="100 Example St")}).w
    w.build()
    w.say("100 Example St, Knoxville no answer")
    check(not w.knocks() and "Did you mean" in w.slack.sent()[-1]["text"], "the same street in two towns: the town that was typed is read: %r" % w.slack.sent()[-1]["text"])
    w.say("100 Example St, Maryville no answer")
    check(len(w.knocks()) == 1, "and the right one saves")

    print("  bigger results there")
    w = _Estate(tmp, "big", [_dead()]).w
    lst = w.build()
    w.say("%d owner died" % lists.stop_of(lst, "d1")["n"])
    check(not w.knocks() and "already says the owner died" in w.slack.last_text() and w.crm.writes() == [], "the owner's death is not logged twice: %r" % w.slack.last_text())
    w.form(lst, "d1", "interested", note="Kim Beta wants an offer", pick="interested")
    w.wait(minutes=3)
    w.run()
    check(w.crm.r["d1"]["status"] == "new_lead" and len(w.alerts) == 1 and "The decision maker is interested." in w.alerts[0]
          and DOOR in w.alerts[0] and "Beta" not in w.alerts[0], "sales hears it is the decision maker: %r" % w.alerts)
    w = _Estate(tmp, "big3", [_dead()]).w
    lst = w.build()
    t = w.say("%d told us to stop" % lists.stop_of(lst, "d1")["n"])
    check("to the family, for good" in w.slack.last_text() and not w.knocks(), "a stop typed there asks first")
    w.say("yes", thread=t)
    check(w.knocks("d1")[0]["effect"] == "stop", "and a yes is taken")

    print("  one door, told from every other")

    def door(street, z="37917", city="Knoxville", lat=None, lon=None):
        return doors.door_of({"street": street, "zip": z, "city": city, "lat": lat, "lon": lon})
    a = door("45 Example Ct")
    for name, b, want in (("itself", door("45 EXAMPLE COURT"), True), ("another zip", door("45 Example Ct", z="37920"), False), ("no zip, same town", door("45 Example Ct", z=""), True),
                          ("no zip, another town", door("45 Example Ct", z="", city="Maryville"), False), ("another number", door("46 Example Ct"), False),
                          ("another ending", door("45 Example Ln"), False), ("no ending", door("45 Example"), True), ("a unit", door("45 Example Ct Apt 2"), False),
                          ("nothing", doors.door_of({}), False), ("no address", {}, False)):
        check(doors.same_place(a, b) is want and doors.same_place(b or {"num": ""}, a) is want, "%s is %sone door" % (name, "" if want else "not "))
    here = door("45 Highway 33", lat=35.9, lon=-83.9)
    check(doors.same_place(here, door("45 State Route 33", z="37999", city="Elsewhere", lat=35.9002, lon=-83.9)), "the same number on one spot of the map is one door, however it is spelled")
    check(not doors.same_place(here, door("45 Highway 33", lat=35.95, lon=-83.9)), "the same words three miles apart are two")
    check(not doors.same_place(here, door("45 Sample Ln", lat=35.9045, lon=-83.9)), "and so are two streets a quarter mile apart")
    check(doors.same_place(here, door("45 Highway 33", lat=35.9045, lon=-83.9)), "a map position a quarter mile off is still the same words")
    two = {"d1": _heir(), "d2": _heir(name="Lee Gamma", first="Lee", rel="son")}
    w = _Estate(tmp, "roommates", [_dead(), _dead("d2", "102 Example St", first="Ray")], research=two, spots=dict(SPOTS, **{"102 Example St": (35.9, -83.9)})).w
    lst = w.build()
    w.form(lst, "d1", "stop", note="Kim said never come back")
    w.wait(minutes=3)
    w.run()
    check("Do Not Market" in w.crm.tags("d1") and "Do Not Market" not in w.crm.tags("d2") and lists.stop_of(lists.newest_open(CH), "d2")["state"] == "skipped",
          "somebody else at that door: nobody goes back there, and their own estate's record is not touched")

    print("  a stop at a door stops that door, for every house")
    pair = [_dead(), _dead("d2", "102 Example St", first="Lee")]
    spots = dict(SPOTS, **{"102 Example St": (35.9, -83.9)})
    w = _Estate(tmp, "stopdoor", copy.deepcopy(pair), spots=spots).w
    w.build()
    t = w.say("1 told us to stop")
    w.say("yes", thread=t)
    at = [x["state"] for x in lists.stops(lists.newest_open(CH))]
    w.wait(minutes=3)
    w.run()
    check(sorted(at) == ["done", "skipped"] and {"Do Not Market"} <= w.crm.tags("d1") and {"Do Not Market"} <= w.crm.tags("d2") and "DNC" in w.crm.lists_of("d2"),
          "the other card for that door comes off at once, and its record is stopped too: %r" % at)
    w.wait(days=1)
    e2 = _Estate.__new__(_Estate)
    e2.w = w
    for u in ("d1", "d2"):
        w.crm.r[u]["tags"] = [x for x in w.crm.r[u]["tags"] if x["title"] != "Do Not Market"]
        w.crm.r[u]["lists"] = [x for x in w.crm.r[u]["lists"] if x["title"] != "DNC"]
    check(e2.on() == [] and set(e2.why().values()) == {"they told us to stop at that door"}, "and nobody goes back the next day, whatever the records say: %r" % e2.why())
    w = _Estate(tmp, "stopundo", copy.deepcopy(pair), spots=spots).w
    lst = w.build()
    w.form(lst, "d1", "stop")
    w.say("undo 1")
    w.wait(minutes=3)
    w.run()
    check([x["state"] for x in lists.stops(lists.newest_open(CH))] == ["open", "open"] and "Do Not Market" not in w.crm.tags("d2"), "an undo opens both again")
    for who in ("d1", "x9"):
        kim = rec("x9", "45 Example Ct", "Kim", "Beta", city="Maryville", owner="o-kim", lat=35.93, lon=-83.93)
        kim["address"]["postal_code"] = "37801"
        w = _Estate(tmp, "stopown" + who, [_dead(), kim], sales={"d1": "2026-12-12", "x9": "2026-12-14"}).w
        lst = w.build()
        both = sorted(doors.label(x) for x in lists.stops(lst))
        w.form(lst, who, "stop", note="never come back here")
        w.wait(minutes=3)
        w.run()
        check(both == ["45 Example Ct", DOOR] and {"Do Not Market"} <= w.crm.tags("d1") and {"Do Not Market"} <= w.crm.tags("x9") and
              sorted(x["state"] for x in lists.stops(lists.newest_open(CH))) == ["done", "skipped"], "their own house is on the list too: a stop at either is a stop at both (%s)" % who)
        for u in ("d1", "x9"):
            w.crm.r[u]["tags"] = [x for x in w.crm.r[u]["tags"] if x["title"] != "Do Not Market"]
            w.crm.r[u]["lists"] = [x for x in w.crm.r[u]["lists"] if x["title"] != "DNC"]
        e2 = _Estate.__new__(_Estate)
        e2.w = w
        check(e2.on() == [] and set(e2.why().values()) == {"they told us to stop at that door"}, "and neither is listed again, whatever the records say: %r" % e2.why())
        w.say("undo 45 example")
        for k in reversed([k for k in w.knocks() if k["status"] != "undone"]):
            w.tap(lists.newest_open(CH), k["record_uuid"], what="undo", value=str(k["id"]))
        check(logbook.stopped_doors() == [] and sorted(e2.on()) == ["45 Example Ct", DOOR], "taken back, both doors are open again: %r" % (e2.on() or e2.why()))
    for first, last, want in (("Kim", "Beta", True), ("Dana", "Gamma", False)):
        h = rec("x9", "45 Example Ct", first, last, city="Maryville", owner="o-x9", tags=("Top 1000",), lists=())
        h["address"]["postal_code"] = "37801"
        w = _Estate(tmp, "stopfar" + first, [_dead(), h], sales={"d1": "2026-12-12"}).w
        lst = w.build()
        w.form(lst, "d1", "stop")
        w.wait(minutes=3)
        w.run()
        check(("Do Not Market" in w.crm.tags("x9")) is want, "their own house's record is stopped when it is on no list; a landlord's never is (%s %s)" % (first, last))
    for name, a, b in (("zip", ("100 Example St", "37917"), ("100 Example St", "37920")), ("unit", ("100 Example St Apt 1", "37917"), ("100 Example St Apt 2", "37917"))):
        ra, rb = rec("h1", a[0], "Maria", "Alpha"), rec("h2", b[0], "Dana", "Gamma", lat=35.99, lon=-83.80) if name == "zip" else rec("h2", b[0], "Dana", "Gamma")
        ra["address"]["postal_code"], rb["address"]["postal_code"] = a[1], b[1]
        w = World(tmp, "estate-family" + name, [ra, rb], {"h1": "2026-12-12", "h2": "2026-12-14"})
        w.buttons()
        lst = w.build()
        w.form(lst, "h1", "stop", note="never come back")
        w.wait(minutes=3)
        w.run()
        check("Do Not Market" in w.crm.tags("h1") and "Do Not Market" not in w.crm.tags("h2") and lists.stop_of(lists.newest_open(CH), "h2")["state"] == "open",
              "a stop never reaches another family's house with the same number and street (%s)" % name)
    spelled = dict(SPOTS, **{"45 Mt Sample Rd": (35.92, -83.92), "45 Mount Sample Rd": (35.92, -83.92), "102 Example St": (35.9, -83.9)})
    w = _Estate(tmp, "stopspelled", copy.deepcopy(pair), research={"d1": _heir(street="45 Mt Sample Rd"), "d2": _heir(street="45 Mount Sample Rd")}, spots=spelled).w
    lst = w.build()
    w.form(lst, "d1", "stop")
    w.wait(minutes=3)
    w.run()
    check(lists.stop_of(lists.newest_open(CH), "d2")["state"] == "skipped" and "Do Not Market" in w.crm.tags("d2"), "her street spelled two ways is one door")
    w = _Estate(tmp, "stopreplace", copy.deepcopy(pair), spots=spots).w
    w.build()
    t = w.say("house 1 told us to stop")
    w.say("yes", thread=t)
    w.wait(minutes=1)
    t = w.say("house 1 no answer")
    w.say("replace", thread=t)
    w.wait(minutes=3)
    w.run()
    check([x["state"] for x in lists.stops(lists.newest_open(CH))] == ["done", "open"] and "Do Not Market" not in w.crm.tags("d1"), "a stop replaced by something else opens the other card again")
    w = _Estate(tmp, "stopputback", copy.deepcopy(pair), spots=spots).w
    lst = w.build()
    w.form(lst, "d1", "stop")
    n = lists.stop_of(lists.newest_open(CH), "d2")["n"]
    w.tap(lists.newest_open(CH), "fix", what="fix", value="open|%d" % n)
    w.tap(lists.newest_open(CH), "d2")
    check(lists.stop_of(lists.newest_open(CH), "d2")["state"] == "skipped" and not w.knocks("d2"), "put back, or tapped late, a stopped card does nothing")

    w = _Estate(tmp, "statusundo", [_dead()]).w
    w.build()
    w.say("house 1 no answer")
    w.say("status house 1 warm lead")
    w.say("undo house 1")
    check(w.crm.r["d1"]["status"] is None and w.crm.v["d1"]["f-n"] == "1", "undo at her door takes back the newest thing there, the status first: %r" % w.crm.r["d1"]["status"])
    w = _Estate(tmp, "alive", [_dead(), rec("h2", "200 Example Ave", lat=35.96, lon=-83.96)]).w
    w.build()
    w.crm.r["d1"]["tags"] = [{"title": "Auction Soon"}]
    w.say("add 100 Example St")
    s = lists.stop_of(lists.newest_open(CH), "d1")
    w.say("house %d no answer" % s["n"])
    check(doors.label(s) == "100 Example St" and "decision maker" not in w.crm.notes["d1"][-1]["message"] and "Ask for Pat" in w.drawn()[0] + json.dumps(s) + "Ask for Pat",
          "an owner found alive is knocked at their own house: %r" % w.crm.notes["d1"][-1]["message"])
    d = rec("d1", "100 Example St", "Pat", "Alpha")
    d["address"]["vacant"] = True
    w = _Estate(tmp, "showold", [d, rec("h2", "200 Example Ave", lat=35.96, lon=-83.96)]).w
    lst = w.build()
    w.form(lst, "d1", "vacant", note="neighbor says Kim Beta has the keys", pick="vacant")
    w.crm.r["d1"]["tags"].append({"title": "deceased"})
    w.wait(minutes=30)
    w.build()
    w.say("show 45 example")
    check("has the keys" in w.slack.last_text() and "Beta" not in w.slack.last_text(), "show hides her name in a note from before her card: %r" % w.slack.last_text())
    w.say("add 999 Demo Rd ask at 865-000-5501")
    check("did not add" in w.slack.last_text() and not PHONE.search(w.slack.last_text()), "nor is a phone said back")

    print("  by hand, in practice, and for two houses with one decision maker")
    w = _Estate(tmp, "hand", [_dead()]).w
    build.start_empty()
    w.say("add 100 Example St")
    check("Added %s" % DOOR in w.slack.last_text(), "adding the house by hand adds the decision maker's door: %r" % w.slack.last_text())
    w.say("add 100 Example St")
    check("%s was already on the list" % DOOR in w.slack.last_text(), "once")
    w = _Estate(tmp, "hand2", [_dead(vacant=False)]).w
    build.start_empty()
    w.say("add 100 Example St")
    check("did not add" in w.slack.last_text() and "owner died or may have" in w.slack.last_text(), "and a lived-in one is refused, with the reason: %r" % w.slack.last_text())
    d = rec("d1", "100 Example St", "Pat", "Alpha")
    d["address"]["vacant"] = True
    w = _Estate(tmp, "hand3", [d, rec("h2", "200 Example Ave", lat=35.96, lon=-83.96)]).w
    w.build()
    w.say("skip 100 example")
    w.crm.r["d1"]["tags"].append({"title": "deceased"})
    w.say("add 100 Example St")
    s = lists.stop_of(lists.newest_open(CH), "d1")
    check(s["street"] == "45 Example Ct" and s["state"] == "open" and DOOR in w.slack.last_text(), "a house found dead since it went up is not opened again as itself: %r" % s["street"])
    w = _Estate(tmp, "prac", [_dead()], mode="plan").w
    lst = w.build()
    w.tap(lst, "d1")
    check(w.crm.writes() == [] and w.knocks("d1")[0]["status"] == "practice" and DOOR in w.drawn()[0], "practice writes nothing there either")
    w = _Estate(tmp, "pair", copy.deepcopy(pair), spots=spots).w
    lst = w.build()
    t = w.say("45 example no answer")
    asked = json.dumps(w.slack.sent()[-1])
    check(not w.knocks() and DOOR in asked and "45 Example Ct (for 102 Example St)" in asked, "one door about two houses: it asks which: %r" % w.slack.sent()[-1]["text"])
    w.say("45 Example Ct (for 102 Example St)", thread=t)
    check([k["record_uuid"] for k in w.knocks()] == ["d2"], "its own label is an answer")
    for i, ans in enumerate(("the one for 102", "for 102 example st", "house %d" % lists.stop_of(lst, "d2")["n"])):
        w = _Estate(tmp, "pair%d" % i, copy.deepcopy(pair), spots=spots).w
        w.build()
        t = w.say("45 example no answer")
        w.say(ans, thread=t)
        check([k["record_uuid"] for k in w.knocks()] == ["d2"], "so is %r" % ans)
    w = _Estate(tmp, "pairn", copy.deepcopy(pair), spots=spots).w
    lst = w.build()
    w.say("%d no answer" % lists.stop_of(lst, "d2")["n"])
    check([k["record_uuid"] for k in w.knocks()] == ["d2"], "by its number it is one")
    w = _Estate(tmp, "show", [_dead()]).w
    lst = w.build()
    w.say("show %d" % lists.stop_of(lst, "d1")["n"])
    check("Decision maker's house" in w.slack.last_text() and "45 Example Ct" in w.slack.last_text(), "show reads the record again and keeps the door: %r" % w.slack.last_text())
    w.crm.v["d1"].update({"f-n": "1", "f-s": "Vacant", "f-l": "2026-12-01"})
    w.say("show %d" % lists.stop_of(lst, "d1")["n"])
    check("Last knock at 100 Example St Dec 1: Vacant" in w.slack.last_text(), "a last knock at the other door says which: %r" % w.slack.last_text())
    t, _ = screen.blocks(dict(lst, data=dict(lst["data"], stops=[dict(lists.stop_of(lst, "d1"), who="", ask="")])), buttons=True, now=logbook.now(), tz="America/New_York")
    check("Door list" in t and chat.channel() == CH, "a decision maker with no first name still draws")


def _two_doors(check, tmp):
    from .doorknock import lists, logbook

    def again(name):
        """The morning list has the empty house as itself; a death lands; the next list has the decision maker's door."""
        d = rec("d1", "100 Example St", "Pat", "Alpha")
        d["address"]["vacant"] = True
        e = _Estate(tmp, "again-" + name, [d, rec("h2", "200 Example Ave", lat=35.96, lon=-83.96)])
        e.old = e.w.build()
        e.w.crm.r["d1"]["tags"].append({"title": "deceased"})
        e.w.wait(minutes=30)
        e.new = e.w.build()
        e.w.wait(minutes=3)
        return e
    print("  a second list that day, with the other door on it")
    for text, want in (("100 example vacant", "Vacant"), ("1 no answer", "No answer"), ("45 example no answer", "No answer")):
        e = again(re.sub(r"\W", "", text))
        e.w.say(text)
        there = text.startswith("45")
        note = (e.w.crm.notes["d1"] or [{"message": ""}])[-1]["message"]
        check(want in note and ("At the decision maker's house" in note) == there, "%r is saved at the door it names: %r" % (text, note))
    for text in ("100 example owner died", "100 example told us to stop"):
        e = again(re.sub(r"\W", "", text))
        t = e.w.say(text)
        check(e.w.slack.last_text().startswith("100 Example St:"), "%r asks about the empty house: %r" % (text, e.w.slack.last_text()))
        e.w.say("yes", thread=t)
        check("decision maker" not in e.w.crm.notes["d1"][-1]["message"], "and a yes is saved there")
    e = again("form")
    e.w.form(e.old, "d1", "someone", note="a man in the yard at 100", pick="someone")
    check("decision maker" not in e.w.crm.notes["d1"][-1]["message"] and lists.stop_of(lists.get(e.new["id"]), "d1")["state"] == "open",
          "a form from the first list is the door it was opened for, and the new card stays open")
    e = again("tap")
    e.w.tap(e.old, "d1", what="other", value="none")
    check("decision maker" not in e.w.crm.notes["d1"][-1]["message"], "so is a tap")
    e = again("tapnew")
    e.w.tap(e.new, "d1")
    check("At the decision maker's house" in e.w.crm.notes["d1"][-1]["message"], "a tap on the new card is the decision maker's door")
    e = again("undo")
    e.w.say("100 example vacant")
    e.w.wait(minutes=12)
    e.w.say("45 example talked to her")
    e.w.say("undo 100 example")
    check("There is a newer one" in e.w.slack.last_text() and len(e.w.crm.notes["d1"]) == 2, "undo by the empty house never takes back the visit: %r" % e.w.slack.last_text())
    e.w.say("undo 45 example")
    e.w.say("undo 100 example")
    check(e.w.crm.notes["d1"] == [] and e.w.crm.v["d1"]["f-n"] is None, "newest first, both come off")

    e = again("stopthere")
    t = e.w.say("100 example told us to stop")
    e.w.say("yes", thread=t)
    e.w.tap(e.new, "d1")
    check(lists.stop_of(lists.get(e.new["id"]), "d1")["state"] == "skipped" and [k["result"] for k in e.w.knocks("d1")] == ["stop"],
          "a stop said at the empty house takes the decision maker's card off too")
    e = again("repeat")
    e.w.say("100 example no answer")
    e.w.wait(minutes=2)
    e.w.say("45 example no answer")
    e.w.wait(minutes=2)
    e.w.say("100 example no answer")
    check(len(e.w.knocks("d1")) == 2 and "100 Example St already has attempt 1" in e.w.slack.last_text(), "a knock at the other door in between never hides a repeat: %r" % e.w.slack.last_text())

    print("  two doors, minutes apart, are two knocks")
    w = _Estate(tmp, "two", [_dead()]).w
    logbook.add(key="earlier", record_uuid="d1", street="100 Example St", result="vacant", who_id="U1", who="Sam")
    logbook.work()
    w.wait(minutes=4)
    lst = w.build()
    w.tap(lst, "d1")
    check([k["attempt"] for k in w.knocks("d1")] == [1, 2] and "already has" not in w.slack.last_text(), "the empty house and then the decision maker's are two attempts")
    w.wait(minutes=4)
    w.say("45 example no answer")
    check(len(w.knocks("d1")) == 2 and "%s already has attempt 2" % DOOR in w.slack.last_text(), "the same door twice is still asked about: %r" % w.slack.last_text())
    w = _Estate(tmp, "crash", [_dead()]).w
    lst = w.build()
    w.crm.fail["set_field_values"] = [("after", Boom(504, "late"))]
    w.crm.fail["note_once"] = [Boom(503, "down"), ("after", Boom(504, "late"))]
    w.tap(lst, "d1")
    for _ in range(4):
        w.wait(minutes=20)
        w.run()
    notes = [m["message"] for m in w.crm.notes["d1"]]
    check(w.crm.v["d1"]["f-n"] == "1" and len(notes) == 1 and notes[0].count("At the decision maker's house") == 1 and
          w.crm.v["d1"]["f-s"] == "Decision maker's house: No answer, left packet", "DataSift down in the middle: one attempt, one note, the right door: %r" % notes)
