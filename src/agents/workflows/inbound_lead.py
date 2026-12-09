"""inbound_lead: one inbound lead, credited and worked (Nova's workflow).

Queued by the inbound hook (src/inbound/hook.py) for every lead a website form, a Meta lead ad, a Google
lead form, a call tracker or a Zapier hook posts, and by a person in Slack who pastes a lead (the details
carry it: JSON, "key: value" lines, or a plain note with a phone and an address). inbound.intake.handle
does the work; this module reads the delivery and says what happened in the sales channel, so the lead
manager calls within minutes.

Writes to DataSift only when config.task_live(task). On the free production box a webhook lead is
planned, announced and kept in the inbound history, and the lead manager makes the record by hand. The
announcement carries the phone (the lead manager needs it, and on a box that is not live the record does
not exist yet); the speed-to-lead clock's alerts never do.
"""
from __future__ import annotations

import json
import re

from .. import config, store

CRM = None              # the selftest injects a fake; otherwise intake builds the budgeted Open API key client
NAME = "inbound_lead"
PHONE_RX = re.compile(r"(?<!\d)(\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
EMAIL_RX = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")


def payload_from_text(text: str) -> dict:
    """A lead a person pasted: a JSON object, "key: value" lines, or a plain note (its phone and email are
    picked out, the rest kept as the message)."""
    t = str(text or "").strip()
    if not t:
        return {}
    try:
        obj = json.loads(t)
        if isinstance(obj, dict):
            return obj
    except ValueError:
        pass
    out: dict = {}
    for line in re.split(r"[\n;]+", t):
        m = re.match(r"\s*([A-Za-z][A-Za-z _/-]{1,40}?)\s*[:=]\s*(.+?)\s*$", line)
        if m:
            out[re.sub(r"[^a-z0-9]+", "_", m.group(1).lower()).strip("_")] = m.group(2)
    if not out.get("phone"):
        m = PHONE_RX.search(t)
        if m:
            out["phone"] = m.group(0)
    if not out.get("email"):
        m = EMAIL_RX.search(t)
        if m:
            out["email"] = m.group(0)
    out.setdefault("message", t[:500])
    return out


def run(task: dict) -> dict:
    from inbound import intake
    p = store.payload_of(task)
    delivery = p.get("delivery")
    source = str(p.get("source") or "")
    if not isinstance(delivery, dict):
        inputs = p.get("inputs") or {}
        delivery = payload_from_text(p.get("details") or inputs.get("lead") or "")
        source = source or "slack"
    res = intake.handle(delivery, source or "website", live=config.task_live(task), crm=CRM,
                        received=p.get("received") or None)
    res["via"] = p.get("via") or ("slack" if source == "slack" else "")
    return res


def _who(r: dict) -> str:
    return " ".join(x for x in (r.get("first_name"), r.get("last_name")) if x) or "A seller (no name given)"


def _where(r: dict) -> str:
    return ", ".join(x for x in (r.get("street"), r.get("city")) if x)


def render(task: dict, r: dict) -> str:
    from inbound import nap
    status = r.get("status") or ""
    src = (r.get("source_label") or "inbound sender").lower()
    if status == "test":
        return ("A test delivery from the %s arrived and was kept in the inbound log (lead %s). Nothing was written and "
                "nobody needs to call." % (src, r.get("lead_id") or "?"))
    if status == "unfetched":
        return ("A Meta lead ad lead arrived (Meta lead id %s), but its answers could not be read: %s. Open it in "
                "Meta's leads center and call now; it is kept in the inbound log (lead %s)." % (
                    r.get("leadgen_id") or "?", str(r.get("problem") or "no reason given").rstrip("."),
                    r.get("lead_id") or "?"))
    if not r.get("ok"):
        return "An inbound delivery from the %s could not be read: %s." % (src, r.get("problem") or "no fields")
    if status == "empty":
        return ("An inbound delivery from the %s carried no name, phone, email or address. It is kept in the inbound log "
                "(lead %s); there is nobody to call." % (src, r.get("lead_id") or "?"))
    where = _where(r)
    if status == "duplicate":
        return ("%s sent the form again inside 72 hours: the same lead as lead %s (from %s). If nobody has called yet, "
                "call now." % (_who(r), r.get("duplicate_of") or "?", (r.get("duplicate_at") or "")[:16].replace("T", " ")))
    lines = ["New inbound lead: %s%s, credited to %s (%s), from a %s." % (
        _who(r), (" at %s" % where) if where else "", r.get("detail_label") or "Unknown", r.get("evidence") or "no source",
        src)]
    contact = []
    if r.get("phone"):
        contact.append(nap.pretty_phone(r["phone"]))
    if r.get("email"):
        contact.append(r["email"])
    if contact:
        lines.append("Reach them at %s." % " or ".join(contact))
    if r.get("said"):
        lines.append("They said: %s." % "; ".join(r["said"][:3]))
    if r.get("heard_about"):
        lines.append('How they heard about us: "%s".' % r["heard_about"])
    st, ad = r.get("seller_type") or "", r.get("avatar") or ""
    if st and st != "general":
        if ad and st != ad:
            lines.append("Seller type: %s, from what they wrote about a death or an estate (the ad was %s)." % (
                r.get("seller_type_name") or st, r.get("avatar_name") or ad))
        else:
            lines.append("Seller type: %s." % (r.get("seller_type_name") or st))
    who_calls = r.get("lead_manager") or "Lead manager"
    lines.append("%s, call now." % who_calls)
    if r.get("live") and status in ("new lead", "written"):
        try:
            import datasift_links
            link = datasift_links.slack_link(r.get("record_uuid") or "", r.get("street") or "the record")
        except Exception:  # noqa: BLE001
            link = r.get("street") or "the record"
        lines.append("Written to DataSift on %s: %s." % (link, "; ".join(r.get("actions") or ["nothing new"])))
    elif r.get("live") and status in ("failed", "no address", "no name"):
        why = "; ".join((r.get("problems") or []) + (r.get("notes") or [])) or status
        lines.append("Not written to DataSift (%s). Make the record by hand: list Inbound, tags Inbound and %s, New "
                     "Lead." % (why, r.get("tag") or "the channel tag"))
    else:
        match = ""
        if r.get("record_uuid"):
            before = r.get("record_status_before") or ""
            match = " It matches the record already at %s%s." % (r.get("street") or "that address",
                                                                (" (%s)" % before) if before else "")
        lines.append("Nothing was written to DataSift: this box is not live. By hand: put it on the list Inbound with "
                     "the tags Inbound and %s, set New Lead and call.%s" % (r.get("tag") or "the channel tag", match))
    lines.append("Texting: %s." % (r.get("consent_why") or "no consent recorded; call by hand or email"))
    if r.get("missing"):
        lines.append("Missing: %s." % "; ".join(r["missing"]))
    for n in (r.get("notes") or [])[:2]:
        if not (r.get("live") and status in ("failed", "no address", "no name")):
            lines.append("Note: %s." % n.rstrip("."))
    for p in (r.get("problems") or [])[:3]:
        if status not in ("failed",):
            lines.append("Problem: %s." % p.rstrip("."))
    for s in (r.get("setup") or [])[:1]:
        lines.append("To set up: %s." % s.rstrip("."))
    if r.get("missing_fields"):
        lines.append("To set up: these custom fields do not exist in this account yet: %s (create them as text "
                     "fields)." % ", ".join(sorted(set(r["missing_fields"]))))
    return "\n".join(lines)
