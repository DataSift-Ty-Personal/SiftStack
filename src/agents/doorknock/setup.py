"""Setting door knocking up on an account, and proving it on one test record.

    python src/agents/cli.py doorknock setup              what is there and what is missing (reads only)
    python src/agents/cli.py doorknock setup --commit     make the Door Knock fields, read back
    python src/agents/cli.py doorknock proof --record <uuid> [--commit]
                                                          one knock on a test record: saved, read back, undone
    python src/agents/cli.py doorknock preview            today's houses, as the list would show them
    python src/agents/cli.py doorknock status             the saved, waiting and failed knocks on this machine

Runs on the account's own Open API key. Nothing is written without --commit.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from .. import config, slack_app, store
from ..autopilot.crm import rows_of
from . import doors, logbook, screen
from . import settings as st_mod

CHANNEL_WORDS = ("door", "knock")


# ---------------------------------------------------------------------- the fields
def field_state(c) -> dict:
    groups = rows_of(c.call("/api/internal/custom-fields/group/?limit=999"))
    gid = next((g.get("id") for g in groups if str(g.get("label") or g.get("title") or "").strip().lower() == st_mod.GROUP.lower()), None)
    fields = {str(f.get("label") or "").strip().lower(): f for f in rows_of(c.call("/api/internal/custom-fields/?limit=999"))}
    out = {"group": gid, "fields": []}
    for label, kind in st_mod.FIELDS:
        f = fields.get(label.lower())
        out["fields"].append({"label": label, "kind": kind, "uuid": (f or {}).get("uuid") or "", "type": (f or {}).get("field_type") or ""})
    return out


def make_fields(c, commit: bool = False, say=print) -> bool:
    """Create what is missing: the group, then each field. True when all four exist with the right type."""
    st = field_state(c)
    if st["group"] is None and any(not f["uuid"] for f in st["fields"]):
        say("field group %-24s %s" % (st_mod.GROUP, "made" if commit else "to make"))
        if commit:
            made = c.call("/api/internal/custom-fields/group/", "POST", {"label": st_mod.GROUP, "entity_type": "property"}) or {}
            st["group"] = made.get("id") or field_state(c)["group"]
            if st["group"] is None:
                say("the group did not read back, so no field was made")
                return False
    elif st["group"] is not None:
        say("field group %-24s there" % st_mod.GROUP)
    for f in st["fields"]:
        if f["uuid"]:
            say("field       %-24s there (%s)%s" % (f["label"], f["type"], "" if f["type"] == f["kind"] else ", expected %s" % f["kind"]))
            continue
        say("field       %-24s %s (%s)" % (f["label"], "made" if commit else "to make", f["kind"]))
        if commit:
            c.call("/api/internal/custom-fields/", "POST", {"label": f["label"], "field_type": f["kind"], "entity_type": "property",
                                                             "group_id": st["group"]})
    if not commit:
        return all(f["uuid"] for f in st["fields"])
    back = field_state(c)
    good = all(f["uuid"] and f["type"] == f["kind"] for f in back["fields"])
    say("read back: %s" % ("all four fields are there" if good else ", ".join(
        "%s %s" % (f["label"], f["type"] or "missing") for f in back["fields"] if not f["uuid"] or f["type"] != f["kind"])))
    return good


# ---------------------------------------------------------------------- Slack
def channels_here() -> list[dict]:
    """The channels the app is in whose name says door or knock."""
    return [c for c in slack_app.my_channels() if any(w in (c["name"] or "").lower() for w in CHANNEL_WORDS)]


def slack_steps(say=print) -> None:
    if not config.SLACK_BOT_TOKEN:
        say("slack       no bot token on this machine, so Slack was not checked")
        return
    found = channels_here()
    if doors.channel():
        say("slack       the door-knock channel is set on this machine")
    for c in found:
        say("slack       the app is in #%s (%s): AGENTS_SLACK_DOORKNOCK_CHANNEL=%s" % (c["name"], "private" if c["private"] else "public", c["id"]))
    if not found:
        say("slack       make a channel such as #door-knocking and type /invite @<the app> in it, then run this again")
    scopes = slack_app.scopes() or set()
    say("slack       real names: %s" % ("on" if "users:read" in scopes else "off (add users:read under OAuth & Permissions and reinstall; "
                                        "without it each person is asked their name once)"))
    app = store.kv_get("slack:app_id") if config.DB_PATH.exists() else ""
    say("slack       buttons: switch on Interactivity at https://api.slack.com/apps%s" % (("/%s/interactive-messages" % app) if app else ""))


def setup(commit: bool = False, say=print, c=None) -> int:
    c = c if c is not None else logbook.crm()
    ok = make_fields(c, commit, say)
    tag = st_mod.settings(logbook.stage())["tag"]
    say("tag         %-24s %s" % (tag, "there" if c.tag_uuid(tag) else "missing (the ftm_auction stage needs it, and so does the list)"))
    st = logbook.stage()
    say("stage       %-24s %s" % (st_mod.STAGE, "not in the playbook" if st is None else "mode %s%s" % (
        st.mode, " (practice: nothing is saved)" if st.mode == "plan" else "")))
    try:
        slack_steps(say)
    except Exception as exc:  # noqa: BLE001  (the fields are the part that matters here)
        say("slack       could not be checked (%s)" % str(exc)[:100])
    if not commit:
        say("Nothing was written. Add --commit to make what is missing.")
    return 0 if ok or not commit else 2


# ---------------------------------------------------------------------- the proof
def proof(record: str, commit: bool = False, say=print, c=None, allow_any: bool = False) -> int:
    """One knock on one test record, saved, read back, undone, read back. Refuses a record that looks like a
    real lead or that already carries a knock, so it can only ever run on a test record."""
    c = c if c is not None else logbook.crm()
    rec = c.record(record)
    if not (rec or {}).get("uuid"):
        say("no record %s" % record)
        return 2
    ids = doors.field_ids(c)
    if not all(ids.values()):
        say("the Door Knock fields are not all there yet: run setup --commit first")
        return 2
    before = c.field_values(record)
    start = doors.record_state(before, ids)
    from ..autopilot import lanes
    status = lanes.status_of(rec)
    if not allow_any and (status or start["attempts"]):
        say("refused: this record has %s, so it is not a test record" % ("status %s" % status if status else "a knock on it"))
        return 2
    say("record      %s, status %s, attempts %s" % (doors.where({"street": (rec.get("address") or {}).get("street")}), status or "none",
                                                   "blank" if start["attempts"] is None else start["attempts"]))
    if not commit:
        say("dry: would log one knock here, read it back, take it back, and read that back. Add --commit.")
        return 0
    keep_db, config.DB_PATH = config.DB_PATH, Path(tempfile.mkdtemp(prefix="door_proof_")) / "agents.db"
    store.init()
    logbook.FORCE_LIVE = True
    ok = True

    def check(name: str, good: bool, saw="") -> None:
        nonlocal ok
        ok = ok and good
        say("%s  %s%s" % ("PASS" if good else "FAIL", name, (" (%s)" % saw) if saw != "" else ""))
    try:
        row, _ = logbook.add(key="proof:%s" % record, record_uuid=record, street=(rec.get("address") or {}).get("street") or "", result="packet",
                             note="test of the door-knock log, taken back at once", who="Proof", how="typed")
        logbook.save(row, c=c)
        check("the knock saved", row["status"] == "saved", row.get("error") or row["status"])
        mid = doors.record_state(c.field_values(record), ids)
        check("Door Knock Attempts read back", mid["attempts"] == (start["attempts"] or 0) + 1, mid["attempts"])
        check("Door Knock Status read back", mid["status"] == "No answer, left packet", mid["status"])
        check("Last Door Knock read back", mid["last"] is not None and mid["last"].isoformat() == row["day"], mid["last"])
        check("Next Door Knock read back", mid["next"] is not None, mid["next"])
        note = logbook.steps(row)["plan"]["note"]
        check("the note is on the board", bool(logbook.find_note(c, record, note)), note)
        nid = logbook.steps(row).get("note")
        row, said = logbook.undo(row, "proof", c=c)
        check("the knock was taken back", row["status"] == "undone", said)
        end = c.field_values(record)
        same = all(logbook._same_value(end.get(fu), before.get(fu)) for fu in ids.values())
        check("all four fields are what they were (blank again)", same, {k: end.get(v) for k, v in ids.items()})
        check("the note is gone from the board", not any(m.get("uuid") == nid for m in c.board(record)))
    finally:
        logbook.FORCE_LIVE = False
        config.DB_PATH = keep_db
    say("proof %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 2


# ---------------------------------------------------------------------- looking
def preview(say=print, c=None, start: str = "") -> int:
    """Today's houses as the list would show them. Reads only; no Slack."""
    pol = logbook.policy()
    st = logbook.stage(pol)
    if st is None:
        say("the playbook has no %s stage" % st_mod.STAGE)
        return 2
    c = c if c is not None else logbook.crm()
    got = doors.pick(c, pol, st, logbook.now())
    order, miles, maps = doors.put_in_order(got["stops"], doors.start_point(start))
    row = {"id": 0, "day": doors.today_of(pol, logbook.now()).isoformat(), "status": "open", "mode": logbook.mode(pol),
           "data": {"stops": order, "miles": miles, "maps": maps, "start": start, "more": got["more"]}}
    text, blocks = screen.blocks(row, buttons=False, now=logbook.now(), tz=pol.tz)
    say(text)
    for b in blocks[1:]:
        say((b.get("text") or {}).get("text") or " ".join(e.get("text", "") for e in b.get("elements") or [] if isinstance(e.get("text"), str)))
        say("")
    say("waiting: %s" % ("; ".join("%s (%s)" % (w["street"], w["why"]) for w in got["waiting"]) or "none"))
    say("left off: %s" % ("; ".join("%s (%s)" % (w["street"], w["why"]) for w in got["left_off"]) or "none"))
    return 0


def status(say=print) -> int:
    store.init()
    for k, v in logbook.counts().items():
        say("%-12s %s" % (k, v))
    for r in logbook._rows("SELECT * FROM door_knocks ORDER BY id DESC LIMIT 15"):
        say("%4d %s %-9s %-26s attempt %s %s%s" % (r["id"], r["at"][:16].replace("T", " "), r["status"], r["street"], r["attempt"], r["label"],
                                                   (" | " + r["error"]) if r["error"] else ""))
    return 0
