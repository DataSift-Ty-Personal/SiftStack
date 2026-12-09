"""The list as Slack shows it, and the short forms. Plain data in, Block Kit out: no Slack call, no DataSift.

One message holds the whole list. Each house to knock is a few lines and a row of buttons; a finished house
shrinks to one line at the bottom, so the list gets shorter as the day goes. Until the first tap proves
Slack is sending taps (Interactivity is a switch in the app's settings), the buttons are left out and the
links are plain links, because a button Slack cannot deliver shows the person an error.

Slack's limits, kept here: 50 blocks a message, 3,000 characters a text, 75 a button, 2,000 a button's
value, 75 an option's value, 24 a form's title. No phone numbers, no emails, no owner's last name.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from datasift_links import record_url

from . import doors, estate, logbook
from . import settings as st_mod

PREFIX = "door"
MAX_BLOCKS = 50
TEXT = 2900


def esc(text) -> str:
    """Slack reads &, < and > as markup."""
    return str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _cut(text: str, n: int) -> str:
    t = str(text or "")
    return t if len(t) <= n else t[:n - 3].rstrip() + "..."


def _section(text: str, accessory: dict | None = None) -> dict:
    out = {"type": "section", "text": {"type": "mrkdwn", "text": _cut(text, TEXT)}, "expand": True}
    if accessory:
        out["accessory"] = accessory
    return out


def _context(text: str) -> dict:
    return {"type": "context", "elements": [{"type": "mrkdwn", "text": _cut(text, TEXT)}]}


def _button(label: str, action: str, value: str = "", url: str = "", style: str = "") -> dict:
    out = {"type": "button", "text": {"type": "plain_text", "text": _cut(label, 75)}, "action_id": "%s:%s" % (PREFIX, action)}
    if value:
        out["value"] = value[:2000]
    if url:
        out["url"] = url[:3000]
    if style:
        out["style"] = style
    return out


def _option(label: str, value: str) -> dict:
    return {"text": {"type": "plain_text", "text": _cut(label, 75)}, "value": value[:75]}


def block_id(list_id: int, record: str, version: int = 0) -> str:
    """`version` changes when a form was opened from the list: Slack keeps a menu's last choice, and choosing
    the same one again sends nothing, so a form that was cancelled would leave a dead choice behind."""
    return "%s|%d|%s%s" % (PREFIX, int(list_id), record, ("|%d" % version) if version else "")


def parse_block(bid: str) -> tuple[int, str]:
    p = str(bid or "").split("|")
    if len(p) in (3, 4) and p[0] == PREFIX and p[1].isdigit():
        return int(p[1]), p[2]
    return 0, ""


# ---------------------------------------------------------------------- one house
def sale_words(stop: dict, today: date) -> str:
    d = doors.as_day(stop.get("sale"))
    if not d:
        return "No sale date on file"
    left = (d - today).days
    when = "today" if left == 0 else ("tomorrow" if left == 1 else ("%d days" % left if left > 1 else "passed"))
    return "Sale %s (%s)" % (doors.nice(d, weekday=True), when)


def house_lines(stop: dict, today: date, buttons: bool) -> str:
    name = "*%d. %s*%s" % (int(stop.get("n") or 0), esc(stop.get("street") or "this house"),
                           (", " + esc(stop["city"])) if stop.get("city") else "")
    attempts, about = stop.get("attempts"), stop.get("about")
    facts = [sale_words(stop, today) + "."]
    if stop.get("ask") and not about:
        facts.append("Ask for %s." % esc(stop["ask"]))
    facts.append("Next is attempt %d." % (int(attempts or 0) + 1))
    out = [name]
    if about:
        out.append("*Decision maker's house.*%s It's about %s: the owner died or may have, and that house is empty." % (
            (" Ask for %s." % esc(stop.get("who") or stop["ask"])) if stop.get("who") or stop.get("ask") else "", esc(about)))
    out.append(" ".join(facts))
    if stop.get("last"):
        d = doors.as_day(stop.get("last_day"))
        # A knock at the other of the two doors says which.
        other = "" if bool(stop.get("at_home")) == bool(about) else (" at %s" % esc(about.split(",")[0]) if about else " at the decision maker's house")
        out.append("Last knock%s%s: %s%s.%s" % (other, (" " + doors.nice(d)) if d else "", esc(stop["last"]),
                                                 (" (%s)" % esc(stop["last_by"])) if stop.get("last_by") else "",
                                                 (' "%s"' % esc(stop["last_said"])) if stop.get("last_said") else ""))
    b = stop.get("board") or {}
    if b.get("text"):
        d = doors.as_day(b.get("day"))
        out.append("Board%s: %s" % ((", " + doors.nice(d)) if d else "", esc(b["text"])))
    if stop.get("research"):
        out.append("Research: %s" % esc(stop["research"]))
    if not buttons:
        out.append("<%s|Directions>   <%s|Open record>" % (doors.directions(stop), record_url(stop["record"])))
    return "\n".join(out)


def house_blocks(list_id: int, stop: dict, today: date, buttons: bool, version: int = 0) -> list[dict]:
    blocks = [_section(house_lines(stop, today, buttons))]
    if buttons:
        menu = {"type": "static_select", "action_id": "%s:other" % PREFIX,
                "placeholder": {"type": "plain_text", "text": "Other result"},
                "options": [_option(st_mod.RESULTS[c].menu, c) for c in estate.menu(stop)] + [_option("Add a note", "note"),
                                                                                           _option("Skip this house", "skip")]}
        blocks.append({"type": "actions", "block_id": block_id(list_id, stop["record"], version), "elements": [
            _button("Directions", "dir", url=doors.directions(stop)),
            _button("Open record", "rec", url=record_url(stop["record"])),
            _button("No answer, left packet", "quick", value="packet", style="primary"),
            menu]})
    return blocks


def done_line(stop: dict, row: dict | None, tz: str) -> str:
    """One finished house: what was logged, and how its save and its bigger change stand."""
    n, street = int(stop.get("n") or 0), esc(doors.label(stop))
    if not row:
        return "%d. %s" % (n, street)
    at = doors.clock(datetime.fromisoformat(row["at"]), tz)
    who = (" (%s)" % esc(row["who"])) if row.get("who") else ""
    attempt = ("attempt %d, " % int(row["attempt"])) if row.get("attempt") else ""
    base = "%d. *%s*, %s, %s%s%s." % (n, street, at, attempt, esc(row["label"]), who)
    if row["status"] == "practice":
        return base + " Practice, not saved."
    if row["status"] in ("new",):
        return base + " Saving."
    if row["status"] == "waiting":
        return base + " Kept here. DataSift is not answering, so I'll keep trying."
    if row["status"] == "failed":
        return base + " *Not saved:* %s." % esc(str(row.get("error") or "see the issues channel").rstrip("."))
    if row["status"] == "undoing":
        return base + " Taking it back."
    tail = ""
    if row.get("effect_state") == "pending":
        t = datetime.fromisoformat(row["effect_at"]).astimezone(ZoneInfo(tz))
        tail = " %s at %s unless you undo it." % (EFFECT_NEXT.get(row["effect"], "The record changes"), doors.clock(t, tz))
    elif row.get("effect_state") in ("done", "failed") and row.get("effect_said"):
        tail = " " + esc(row["effect_said"])
    if row.get("error"):
        tail += " Check it: %s." % esc(row["error"].rstrip("."))
    return base + " Saved." + tail


EFFECT_NEXT = {"lead": "Becomes a new lead", "not_interested": "Becomes Not Interested", "stop": "All contact stops",
               "died": "Held for research"}


# ---------------------------------------------------------------------- the whole list
def blocks(row: dict, *, buttons: bool, now: datetime, tz: str, knock=None) -> tuple[str, list[dict]]:
    """(the words a notification shows, the blocks). `knock(id)` returns a knock row (the tests pass their own)."""
    knock = knock or logbook.get
    data = row["data"]
    today = now.astimezone(ZoneInfo(tz)).date()
    day = doors.as_day(row["day"]) or today
    stops = sorted(data.get("stops") or [], key=lambda s: int(s.get("n") or 0))
    open_ = [s for s in stops if s.get("state") == "open"]
    done = [s for s in stops if s.get("state") == "done"]
    skipped = [s for s in stops if s.get("state") == "skipped"]
    total = len(open_) + len(done) + len(skipped)
    title = "Door list, %s" % doors.nice(day, weekday=True)
    closed = row.get("status") != "open"
    head = "%d house%s%s. %d done, %d to go%s." % (total, "" if total == 1 else "s",
                                                  (", about %d miles" % data["miles"]) if data.get("miles") else "",
                                                  len(done), len(open_), (", %d skipped" % len(skipped)) if skipped else "")
    top = ["*%s*" % head]
    if closed:
        top.append("Closed. The new list is below.")
    else:
        maps = data.get("maps") or []
        if maps:
            names = ["<%s|%s>" % (u, "Whole route" if len(maps) == 1 else "Route, part %d" % i) for i, (_, u) in enumerate(maps, 1)]
            top.append("In Google Maps: %s%s" % (", ".join(names), (". Starts at %s" % esc(data["start"])) if data.get("start") else ""))
        if data.get("more"):
            top.append("%d more %s due. Type `more` for them." % (data["more"], "house is" if data["more"] == 1 else "houses are"))
    out = [{"type": "header", "text": {"type": "plain_text", "text": _cut(title, 150)}}, _section("\n".join(top))]
    if row.get("mode") == "practice":
        out.append(_context("*Practice list.* Try anything. Nothing is saved to DataSift."))
    if not closed:
        for s in open_:
            out += house_blocks(row["id"], s, today, buttons, int(data.get("v") or 0))
    lines = []
    pending = []
    for s in done:
        k = knock(s.get("knock") or 0)
        line = done_line(s, k, tz)
        if buttons and not closed and k and k.get("effect_state") == "pending" and k.get("status") == "saved":
            pending.append(_section(line, _button("Undo", "undo", value=str(k["id"]))))
        else:
            lines.append(line)
    for s in skipped:
        lines.append("%d. %s, skipped%s." % (int(s.get("n") or 0), esc(doors.label(s)), (": " + esc(s["why"])) if s.get("why") else ""))
    if pending or lines:
        out.append({"type": "divider"})
        out += pending
        for i in range(0, len(lines), 12):
            out.append(_section(("*Done*\n" if i == 0 else "") + "\n".join(lines[i:i + 12])))
    if buttons and not closed and (done or skipped):
        opts = []
        for s in done:
            opts.append(_option("Undo %s" % doors.label(s), "undo|%s" % (s.get("knock") or 0)))
            opts.append(_option("Knocked again: %s" % doors.label(s), "open|%d" % int(s.get("n") or 0)))
            opts.append(_option("Note on %s" % doors.label(s), "note|%d" % int(s.get("n") or 0)))
        for s in skipped:
            opts.append(_option("Put back %s" % doors.label(s), "open|%d" % int(s.get("n") or 0)))
        out.append({"type": "actions", "block_id": block_id(row["id"], "fix", int(data.get("v") or 0)), "elements": [
            {"type": "static_select", "action_id": "%s:fix" % PREFIX, "placeholder": {"type": "plain_text", "text": "Fix a finished house"},
             "options": opts[:100]}]})
    if not closed:
        out.append(_context("You can also type here: `3 no answer left packet`. Type `help` for more."))
    if len(out) > MAX_BLOCKS:
        out = out[:MAX_BLOCKS - 1] + [_context("This list is too long to show in full. Type `list 10` for a shorter one.")]
    return "%s: %s" % (title, head), out


# ---------------------------------------------------------------------- forms
def _input(block: str, label: str, element: dict, optional: bool = True, hint: str = "") -> dict:
    out = {"type": "input", "block_id": block, "optional": optional, "label": {"type": "plain_text", "text": _cut(label, 2000)},
           "element": element}
    if hint:
        out["hint"] = {"type": "plain_text", "text": _cut(hint, 2000)}
    return out


def _note_box(placeholder: str) -> dict:
    return {"type": "plain_text_input", "action_id": "text", "multiline": True, "max_length": 2500,
            "placeholder": {"type": "plain_text", "text": _cut(placeholder, 150)}}


SURE = {
    "stop": ("*This stops every knock, call, text and letter to this owner, on every house they have.* Smarter Contact blocks "
             "them for good, so it can't be fully undone after 2 minutes.", "Stop all contact"),
    "died": ("*All contact waits* while Diggs finds who inherits. Nobody is marked dead on this alone.", "Owner died"),
}
PICKS = ("none", "packet", "talked", "interested", "not_interested", "someone", "vacant", "wrong")


def form(stop: dict, code: str, meta: dict) -> dict:
    """The short form for one house. `code` is a result, or "note"."""
    street = "*%s*%s" % (esc(stop.get("street") or "this house"), (", " + esc(stop["city"])) if stop.get("city") else "")
    if stop.get("about"):
        street += "\nThe decision maker's house. It saves on %s." % esc(stop["about"])
    body: list[dict] = []
    submit = "Save"
    if code == "note":
        title = "Add a note"
        body.append(_section(street + "\nThis adds a note. It does not count as a knock."))
        body.append(_input("note", "Note", _note_box("What should the team know?"), optional=False))
    else:
        title = "Log a knock"
        body.append(_section(street + "\nNext is attempt %d." % (int(stop.get("attempts") or 0) + 1)))
        if code in SURE:
            warn, submit = SURE[code]
            body.append(_section(warn))
        else:
            opts = [_option(st_mod.RESULTS[c].label, c) for c in PICKS]
            body.append(_input("result", "How did it go?", {
                "type": "static_select", "action_id": "pick", "options": opts,
                "initial_option": next(o for o in opts if o["value"] == code)}, optional=False))
        body.append(_input("note", "What happened?", _note_box("What they said, what you saw")))
        if code not in SURE:
            body.append(_input("back", "Go back on", {"type": "datepicker", "action_id": "day"},
                               hint="Leave it empty and the house comes back by itself."))
    return {"type": "modal", "callback_id": "%s:form" % PREFIX, "title": {"type": "plain_text", "text": title[:24]},
            "submit": {"type": "plain_text", "text": submit[:24]}, "close": {"type": "plain_text", "text": "Cancel"},
            "private_metadata": json.dumps(dict(meta, code=code))[:3000], "blocks": body}


def form_values(view: dict) -> dict:
    """{"code", "note", "back", ...the form's own metadata} from a submitted form."""
    try:
        meta = json.loads(view.get("private_metadata") or "{}")
    except ValueError:
        meta = {}
    meta = meta if isinstance(meta, dict) else {}
    vals = ((view.get("state") or {}).get("values")) or {}
    pick = ((vals.get("result") or {}).get("pick") or {}).get("selected_option") or {}
    out = dict(meta)
    out["code"] = pick.get("value") or meta.get("code") or ""
    out["note"] = ((vals.get("note") or {}).get("text") or {}).get("value") or ""
    out["back"] = ((vals.get("back") or {}).get("day") or {}).get("selected_date") or ""
    return out


def ask_blocks(text: str, ask_id: str, choices: list[tuple[str, str]]) -> list[dict]:
    """A short question with buttons: choices are (label, answer word)."""
    return [_section(esc(text)), {"type": "actions", "block_id": "%s|0|%s" % (PREFIX, ask_id),
                                  "elements": [_button(label, "ask-%s" % word, value=word) for label, word in choices]}]


def ask_menu(text: str, ask_id: str, choices: list[tuple[str, str]]) -> list[dict]:
    """A short question with a pick list: choices are (label, value)."""
    return [_section(esc(text)), {"type": "actions", "block_id": "%s|0|%s" % (PREFIX, ask_id), "elements": [
        {"type": "static_select", "action_id": "%s:ask-pick" % PREFIX, "placeholder": {"type": "plain_text", "text": "Pick the house"},
         "options": [_option(label, value) for label, value in choices[:100]]}]}]


def test_blocks() -> list[dict]:
    return [_section("One quick step: tap this button. When I feel the tap, the buttons on the door list turn on."),
            {"type": "actions", "block_id": "%s|0|test" % PREFIX, "elements": [_button("Turn on the buttons", "test", value="on")]}]


HELP = """*Log a knock:* the house number on the list, or its address, then what happened. One house on a line.
`3 no answer left packet`   `100 example talked to wife, call Thursday`
Words I know: no answer, left packet, talked, interested, not interested, someone else, vacant, wrong house, owner died, told us to stop.
*Other things you can type*
`status 3 warm lead` sets that lead status.   `note 3 ...` adds a note without counting a knock.
`show 3` is that house's history.   `undo` or `undo 3` takes the last one back.
`skip 4`   `add 12 Example St`   `list`   `list 8`   `more`   `start 9 Example Rd` (where routes begin)   `name Sam` (the name on your knocks)
Ask me anything else in plain words."""
