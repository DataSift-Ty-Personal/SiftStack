"""One shape for every inbound lead, whatever sent it: a website form, a Meta lead ad, a Google Ads lead
form, a call-tracking webhook (CallRail and the like), or a Zapier or Make hook.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

normalize(payload, source) returns a lead dict with the person (first, last, phone, email), the house
(street, city, state, zip), what they said (situation, timeline, condition, message), the consent they
gave (the words, when, from which page), and the attribution evidence (click ids, UTM tags, landing
page, referrer, tracking number). Nothing is guessed: a field the payload does not carry stays empty.

Consent matters downstream. A marketing text or an autodialed call to a number needs the person's prior
express written consent; a form that carried no consent words gives a lead that may be called by a
person dialing by hand and emailed, never auto-texted. can_text() decides it from the evidence.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

PERSON_KEYS = {
    "first_name": ("first_name", "firstname", "first", "fname", "given_name", "FIRST_NAME"),
    "last_name": ("last_name", "lastname", "last", "lname", "family_name", "surname", "LAST_NAME"),
    "full_name": ("full_name", "fullname", "name", "your_name", "customer_name", "caller_name", "FULL_NAME"),
    "phone": ("phone", "phone_number", "phonenumber", "mobile", "cell", "telephone", "tel", "customer_phone_number",
              "caller_number", "from", "PHONE_NUMBER"),
    "email": ("email", "email_address", "e-mail", "customer_email", "EMAIL"),
    "street": ("street", "street_address", "address", "property_address", "address1", "address_line_1", "STREET_ADDRESS"),
    "city": ("city", "property_city", "CITY"),
    "state": ("state", "province", "region", "property_state", "STATE", "REGION"),
    "zip": ("zip", "zip_code", "zipcode", "postal_code", "post_code", "postcode", "property_zip", "POSTAL_CODE"),
}
SAID_KEYS = {
    "situation": ("situation", "reason", "reason_for_selling", "why_sell", "why_are_you_selling", "motivation"),
    "timeline": ("timeline", "timeframe", "when", "how_soon", "when_do_you_want_to_sell", "how_soon_do_you_need_to_sell"),
    "condition": ("condition", "property_condition", "repairs", "what_condition_is_the_house_in"),
    "asking": ("asking", "asking_price", "price", "how_much_do_you_want"),
    "occupancy": ("occupancy", "occupied", "who_lives_there", "is_the_house_occupied"),
    "message": ("message", "comments", "notes", "details", "anything_else", "additional_info"),
    "heard_about": ("heard_about", "how_did_you_hear", "how_did_you_hear_about_us", "referral_source"),
}
ATTR_KEYS = ("gclid", "gbraid", "wbraid", "fbclid", "msclkid", "fbc", "fbp", "utm_source", "utm_medium",
             "utm_campaign", "utm_term", "utm_content", "landing_url", "landing_page_url", "page_url", "referrer",
             "tracking_number", "tracking_phone_number",
             "called_number", "campaign_id", "adset_id", "ad_id", "form_id", "lead_id")
CONSENT_WORDS = re.compile(r"\b(consent|agree|authori[sz]e|permission|tcpa|opt[- ]?in)\b", re.I)


def _flat(payload: dict) -> dict:
    """Lower-case keys, one level deep; Meta field_data and Google user_column_data unrolled."""
    out: dict = {}
    for k, v in (payload or {}).items():
        if isinstance(v, dict) and k not in ("consent",):
            for k2, v2 in v.items():
                out.setdefault(str(k2).lower(), v2)
        else:
            out[str(k).lower()] = v
    for row in payload.get("field_data") or []:          # Meta lead ads
        vals = row.get("values") or []
        out[str(row.get("name", "")).lower()] = vals[0] if vals else ""
    for row in payload.get("user_column_data") or []:    # Google Ads lead form webhook
        out[str(row.get("column_id", "")).lower()] = row.get("string_value", "")
    return out


def _pick(flat: dict, keys) -> str:
    for k in keys:
        v = flat.get(k.lower())
        if v not in (None, "", []):
            return str(v[0] if isinstance(v, list) else v).strip()
    return ""


def phone10(value: str) -> str:
    d = re.sub(r"\D", "", value or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d if len(d) == 10 else ""


def split_name(full: str) -> tuple[str, str]:
    toks = [t for t in re.split(r"\s+", (full or "").strip()) if t]
    if not toks:
        return "", ""
    if len(toks) == 1:
        return toks[0].title(), ""
    return toks[0].title(), " ".join(toks[1:]).title()


ONE_LINE = re.compile(r"^\s*(?P<street>\d[^,]*?)\s*,\s*(?P<city>[^,]+?)\s*(?:,\s*(?P<state>[A-Za-z]{2}))?"
                      r"\s*(?P<zip>\d{5})?(?:-\d{4})?\s*$")


def split_address(line: str) -> dict:
    """A one-line address ("123 Example St, Knoxville, TN 37917") as street, city, state and zip; {} when
    it does not read as one. A Meta form asks the address as one short answer, so the intake splits it."""
    m = ONE_LINE.match(str(line or ""))
    if not m:
        return {}
    city, state = (m.group("city") or "").strip(), (m.group("state") or "").upper()
    tail = re.match(r"^(?P<city>.+?)\s+(?P<st>[A-Za-z]{2})$", city)
    if tail and not state:
        city, state = tail.group("city"), tail.group("st").upper()
    return {"street": m.group("street").strip(), "city": city, "state": state, "zip": m.group("zip") or ""}


def normalize(payload: dict, source: str = "website") -> dict:
    """The standard lead from any payload. source names the sender: website, meta_lead_ad,
    google_lead_form, call_tracking, zapier, or anything the install uses."""
    flat = _flat(payload or {})
    lead = {k: _pick(flat, keys) for k, keys in PERSON_KEYS.items()}
    if not (lead["first_name"] or lead["last_name"]) and lead["full_name"]:
        lead["first_name"], lead["last_name"] = split_name(lead["full_name"])
    if lead["street"] and "," in lead["street"] and not (lead["city"] or lead["zip"]):
        parts = split_address(lead["street"])
        for k in ("street", "city", "state", "zip"):
            lead[k] = parts.get(k) or lead[k]
    lead["phone"] = phone10(lead["phone"])
    lead["email"] = lead["email"].lower()
    lead["state"] = lead["state"].upper()[:2] if len(lead["state"]) <= 3 else lead["state"]
    for k, keys in SAID_KEYS.items():
        lead[k] = _pick(flat, keys)
    attr = {k: str(flat.get(k)) for k in ATTR_KEYS if flat.get(k) not in (None, "")}
    if source in ("google_lead_form",) and flat.get("gcl_id"):
        attr["gclid"] = str(flat["gcl_id"])
    lead["attribution"] = attr
    consent = payload.get("consent") if isinstance(payload.get("consent"), dict) else {}
    text = str(consent.get("text") or flat.get("consent_text") or flat.get("tcpa_text") or "")
    given = consent.get("given")
    if given is None:
        raw = flat.get("consent") or flat.get("tcpa") or flat.get("tcpa_consent") or flat.get("sms_consent")
        given = str(raw).strip().lower() in ("1", "true", "yes", "on", "checked", "agree", "i agree") if raw not in (None, "") else None
    lead["consent"] = {"given": given, "text": text[:1000],
                       "at": str(consent.get("at") or flat.get("consent_at") or ""),
                       "page": str(consent.get("page") or attr.get("landing_url") or attr.get("page_url") or ""),
                       "ip": str(consent.get("ip") or flat.get("ip") or flat.get("ip_address") or "")}
    lead["source_form"] = source
    lead["received_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lead["external_id"] = str(flat.get("leadgen_id") or flat.get("lead_id") or flat.get("id") or flat.get("call_id") or "")
    lead["raw_keys"] = sorted(flat)[:60]
    return lead


def problems(lead: dict) -> list[str]:
    """What stops this lead being worked, in plain words (empty when it can be called)."""
    out = []
    if not lead.get("phone") and not lead.get("email"):
        out.append("no phone and no email: nobody can reach this person")
    if not lead.get("street"):
        out.append("no property address: the record is matched on the person only")
    if not (lead.get("first_name") or lead.get("last_name")):
        out.append("no name")
    return out


def can_text(lead: dict) -> tuple[bool, str]:
    """May this lead get a marketing text or an autodialed call? Only with consent the form recorded:
    the box ticked (or the consent words shown) and the words themselves kept."""
    c = lead.get("consent") or {}
    if c.get("given") is True and CONSENT_WORDS.search(c.get("text") or ""):
        return True, "consent given with the words kept"
    if c.get("given") is True:
        return False, "the form says consent was given but did not send the consent words; keep them before texting"
    if lead.get("source_form") == "call_tracking":
        return False, "the person called in; call back by hand, text only after they agree"
    return False, "no consent recorded; call by hand or email"


def key(lead: dict) -> str:
    """A dedupe key: the phone, else the email, else the street and zip."""
    if lead.get("phone"):
        return "p:" + lead["phone"]
    if lead.get("email"):
        return "e:" + lead["email"]
    return "a:%s|%s" % (re.sub(r"\W+", " ", (lead.get("street") or "").lower()).strip(), lead.get("zip", ""))
