"""Where inbound leads come from and what each channel costs per lead, appointment, contract and deal.

Portable: standard library only, no SiftStack imports (the community skills carry this file).

A lead's channel is decided by the strongest evidence it carries, in this order: a click id (gclid,
gbraid or wbraid is Google Ads; fbclid with a paid medium is Meta; msclkid is Microsoft), a tracking
phone number the install mapped to a channel, UTM tags, the referrer, and last what the person said
("I saw your sign"). The first piece of evidence wins and is kept on the lead, so every attribution
can be traced back.

The rollup never judges a channel on a thin sample: cost per contract with one contract behind it is
noise, so a recommendation needs MIN_LEADS leads or MIN_CONTRACTS contracts first, and says so.

A qualified lead is one the lead manager marked qualified (the word, or Hot, Warm or Cold Lead) or one past
that stage (an appointment, an offer, a contract, a closing). The rollup counts it beside the stages, with a
cost per qualified lead and the qualified rate.

The cohort read (cohorts, cohort_line) judges a channel the way money does: a month's spend divided by the
contracts and deals that month's leads went on to reach, shown for a month once its last day is
COHORT_DAYS (120) old, so every lead in it has had time to sign.
"""
from __future__ import annotations

import calendar
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

CHANNELS = {
    "google_ads": "Google Ads", "microsoft_ads": "Microsoft Ads", "meta": "Facebook and Instagram ads",
    "youtube": "YouTube ads", "gbp": "Google Business Profile", "seo": "Organic search",
    "ai_search": "AI answers (ChatGPT, Perplexity, Gemini)", "social": "Social (organic)",
    "direct_mail": "Direct mail", "cold_call": "Cold calling", "sms": "Texting", "cold_email": "Cold email",
    "referral": "Referral", "signs": "Bandit signs", "d4d": "Driving for dollars", "ppl": "Pay per lead",
    "website": "Website (direct)", "other": "Other", "unknown": "Unknown",
}
STAGES = ("lead", "appointment", "offer", "contract", "closed")
MIN_LEADS = 20
MIN_CONTRACTS = 2
COHORT_DAYS = 120
QUALIFIED_STATUSES = ("hot lead", "warm lead", "cold lead")     # a lead manager's temperature means qualified
_NOT_QUALIFIED = re.compile(r"\b(not|un|dis)[\s_-]*qualified\b")

# "video" is not paid: a YouTube description link is tagged utm_medium=video (inbound/ytmeta.utm), and
# analytics reads that medium as organic video. A paid YouTube click carries a Google click id or cpc.
PAID_MEDIUM = re.compile(r"^(cpc|ppc|paid|paidsocial|paid_social|paid-social|cpm|ads?|display|paid_?video)$", re.I)
SOURCE_MAP = [
    (re.compile(r"^(google|adwords|gads)$", re.I), "google_ads", "seo"),
    (re.compile(r"^(bing|microsoft|msn)$", re.I), "microsoft_ads", "seo"),
    (re.compile(r"^(facebook|fb|instagram|ig|meta)$", re.I), "meta", "social"),
    (re.compile(r"^(youtube|yt)$", re.I), "youtube", "social"),
    (re.compile(r"^(gbp|gmb|google_business|googlebusiness|business\.google)$", re.I), "gbp", "gbp"),
    (re.compile(r"^(chatgpt|chatgpt\.com|openai|perplexity|gemini|copilot|claude)$", re.I), "ai_search", "ai_search"),
    (re.compile(r"^(mail|postcard|letter|directmail|direct_mail)$", re.I), "direct_mail", "direct_mail"),
    (re.compile(r"^(sms|text|smartercontact)$", re.I), "sms", "sms"),
    (re.compile(r"^(email|instantly|newsletter)$", re.I), "cold_email", "cold_email"),
    (re.compile(r"^(nextdoor)$", re.I), "social", "social"),
]
REFERRER_MAP = [
    (re.compile(r"(^|\.)google\.[a-z.]+$"), "seo"), (re.compile(r"(^|\.)bing\.com$"), "seo"),
    (re.compile(r"(^|\.)duckduckgo\.com$"), "seo"), (re.compile(r"(^|\.)yahoo\.com$"), "seo"),
    (re.compile(r"(^|\.)(facebook|instagram|fb)\.com$"), "social"), (re.compile(r"(^|\.)nextdoor\.com$"), "social"),
    (re.compile(r"(^|\.)youtube\.com$"), "social"),
    (re.compile(r"(^|\.)(chatgpt\.com|chat\.openai\.com|perplexity\.ai|gemini\.google\.com|copilot\.microsoft\.com)$"), "ai_search"),
]
SAID_MAP = [
    (re.compile(r"\b(letter|postcard|mail(er)?|card in the mail)\b", re.I), "direct_mail"),
    (re.compile(r"\b(sign|bandit)\b", re.I), "signs"),
    (re.compile(r"\b(facebook|instagram|fb|ig)\b", re.I), "meta"),
    (re.compile(r"\b(google|searched|search(ed)? online)\b", re.I), "seo"),
    (re.compile(r"\b(youtube|video)\b", re.I), "youtube"),
    (re.compile(r"\b(referr?(ed|al)|friend|neighbor|family member)\b", re.I), "referral"),
    (re.compile(r"\b(text(ed)?|sms)\b", re.I), "sms"),
    (re.compile(r"\b(called me|cold call|phone call)\b", re.I), "cold_call"),
]


def _q(lead: dict) -> dict:
    """UTM and click ids from the lead's own fields, else from its landing page URL."""
    q = {k: str(v) for k, v in lead.items() if isinstance(v, (str, int)) and str(k).lower().startswith(("utm_", "gclid", "gbraid", "wbraid", "fbclid", "msclkid"))}
    url = lead.get("landing_url") or lead.get("page_url") or ""
    if url:
        for k, v in parse_qs(urlparse(url).query).items():
            q.setdefault(k.lower(), v[0])
    return {k.lower(): v for k, v in q.items()}


def channel_of(lead: dict, numbers: dict[str, str] | None = None) -> tuple[str, str]:
    """(channel, evidence). numbers maps a tracking phone's ten digits to a channel."""
    q = _q(lead)
    if q.get("gclid") or q.get("gbraid") or q.get("wbraid"):
        return "google_ads", "click id from Google Ads"
    if q.get("msclkid"):
        return "microsoft_ads", "click id from Microsoft Ads"
    medium = q.get("utm_medium", "")
    source = q.get("utm_source", "")
    if q.get("fbclid") and (PAID_MEDIUM.match(medium) or not medium):
        return ("meta", "Facebook click id with a paid medium") if medium else ("social", "Facebook click id, no paid medium")
    dialed = re.sub(r"\D", "", str(lead.get("tracking_number") or lead.get("called_number") or ""))[-10:]
    if numbers and dialed and dialed in numbers:
        return numbers[dialed], "called the tracking number for %s" % numbers[dialed]
    if lead.get("source_form") in ("meta_lead_ad", "facebook_lead_ad"):
        return "meta", "Meta lead form"
    if source:
        for rx, paid, organic in SOURCE_MAP:
            if rx.match(source):
                camp = q.get("utm_campaign", "").lower()
                # The playbook's convention is utm_campaign=gbp-profile with medium organic (so GA4 still
                # files it as Organic Search); any campaign naming the profile counts.
                if ("gbp" in camp or "gmb" in camp or "google_business" in camp or "business_profile" in camp
                        or "gbp" in medium.lower()):
                    return "gbp", "UTM campaign marks the Google Business Profile link"
                return (paid if PAID_MEDIUM.match(medium) else organic), "UTM source %s, medium %s" % (source, medium or "none")
        return "other", "UTM source %s" % source
    ref = urlparse(str(lead.get("referrer") or "")).hostname or ""
    for rx, ch in REFERRER_MAP:
        if ref and rx.search(ref.lower()):
            return ch, "referred by %s" % ref
    said = str(lead.get("heard_about") or lead.get("how_did_you_hear") or "")
    for rx, ch in SAID_MAP:
        if said and rx.search(said):
            return ch, "said: %s" % said[:60]
    if lead.get("landing_url") or lead.get("page_url"):
        return "website", "website form with no source"
    return "unknown", "no source on the lead"


def _stage_rank(stage: str) -> int:
    s = (stage or "lead").lower()
    for i, name in enumerate(STAGES):
        if name in s:
            return i
    if any(w in s for w in ("walk", "appoint", "booked")):
        return 1
    if any(w in s for w in ("under contract", "signed", "assigned")):
        return 3
    if any(w in s for w in ("sold", "closed", "funded", "paid")):
        return 4
    return 0


def is_qualified(stage: str) -> bool:
    """Whether a lead's stage means the lead manager qualified it: the word qualified, a temperature (Hot,
    Warm or Cold Lead), or any stage past it. "Not qualified", "unqualified" and "disqualified" are not."""
    s = str(stage or "").strip().lower()
    if not s or _NOT_QUALIFIED.search(s):
        return False
    return _stage_rank(s) >= 1 or "qualified" in s or s in QUALIFIED_STATUSES


def _blank() -> dict:
    return {"leads": 0, "qualified": 0, "appointment": 0, "offer": 0, "contract": 0, "closed": 0,
            "revenue": 0.0, "spend": 0.0}


def _count(r: dict, lead: dict) -> None:
    stage = str(lead.get("stage") or "")
    rank = _stage_rank(stage)
    r["leads"] += 1
    if is_qualified(stage):
        r["qualified"] += 1
    for i, name in enumerate(STAGES[1:], start=1):
        if rank >= i:
            r[name] += 1
    if rank >= 4:
        r["revenue"] += float(lead.get("fee") or lead.get("revenue") or 0)


def rollup(leads: list[dict], spend: dict[str, float] | None = None,
           numbers: dict[str, str] | None = None) -> dict:
    """Leads (each with stage and optional fee) and spend by channel, rolled up by channel.
    Returns {'channels': {ch: row}, 'total': row}; a row carries counts (qualified among them), spend,
    revenue and the cost per stage (None where the count is zero)."""
    rows: dict[str, dict] = defaultdict(_blank)
    for lead in leads:
        ch = lead.get("channel") or channel_of(lead, numbers)[0]
        _count(rows[ch], lead)
    for ch, usd in (spend or {}).items():
        rows[ch]["spend"] += float(usd or 0)
    total = _blank()
    for r in rows.values():
        for k in total:
            total[k] += r[k]
        _costs(r)
    _costs(total)
    return {"channels": dict(rows), "total": total}


def _costs(r: dict) -> None:
    def per(n):
        return round(r["spend"] / n, 2) if n and r["spend"] else None
    r["cpl"] = per(r["leads"])
    r["cost_per_qualified"] = per(r.get("qualified") or 0)
    r["cost_per_appointment"] = per(r["appointment"])
    r["cost_per_contract"] = per(r["contract"])
    r["cost_per_deal"] = per(r["closed"])
    r["roas"] = round(r["revenue"] / r["spend"], 2) if r["spend"] else None
    r["lead_to_contract"] = round(100.0 * r["contract"] / r["leads"], 1) if r["leads"] else None
    r["qualified_rate"] = round(100.0 * (r.get("qualified") or 0) / r["leads"], 1) if r["leads"] else None
    r["lead_to_appointment"] = round(100.0 * r["appointment"] / r["leads"], 1) if r["leads"] else None


def _n(count: int, word: str) -> str:
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def recommend(roll: dict, target_cost_per_contract: float | None = None) -> list[str]:
    """Plain advice per paid channel, judged only where the sample can carry it."""
    out = []
    for ch, r in sorted(roll["channels"].items(), key=lambda kv: -kv[1]["spend"]):
        if not r["spend"]:
            continue
        name = CHANNELS.get(ch, ch)
        if r["leads"] < MIN_LEADS and r["contract"] < MIN_CONTRACTS:
            out.append("%s: $%s spent, %s, %s; too few to judge yet (need %d leads or %d contracts)"
                       % (name, "{:,.0f}".format(r["spend"]), _n(r["leads"], "lead"), _n(r["contract"], "contract"),
                          MIN_LEADS, MIN_CONTRACTS))
            continue
        cpc = r["cost_per_contract"]
        if target_cost_per_contract and cpc:
            if cpc <= target_cost_per_contract * 0.8:
                out.append("%s: $%s a contract against a $%s target; room to add budget"
                           % (name, "{:,.0f}".format(cpc), "{:,.0f}".format(target_cost_per_contract)))
            elif cpc >= target_cost_per_contract * 1.3:
                out.append("%s: $%s a contract against a $%s target; cut or fix before adding a dollar"
                           % (name, "{:,.0f}".format(cpc), "{:,.0f}".format(target_cost_per_contract)))
            else:
                out.append("%s: $%s a contract, near the $%s target; hold" % (name, "{:,.0f}".format(cpc),
                                                                           "{:,.0f}".format(target_cost_per_contract)))
        elif not r["contract"]:
            out.append("%s: %s and no contract for $%s; check lead quality and follow-up before spending more"
                       % (name, _n(r["leads"], "lead"), "{:,.0f}".format(r["spend"])))
        else:
            out.append("%s: $%s a contract (no target set)" % (name, "{:,.0f}".format(cpc or 0)))
    return out


# ---------------------------------------------------------------------- the cohort read
def month_of(when) -> str:
    """'YYYY-MM' from an ISO date or timestamp, a date or a datetime; '' when it cannot be read."""
    if isinstance(when, datetime):
        return when.strftime("%Y-%m")
    if isinstance(when, date):
        return when.strftime("%Y-%m")
    m = re.match(r"^\s*(\d{4})-(\d{2})", str(when or ""))
    return "%s-%s" % (m.group(1), m.group(2)) if m and 1 <= int(m.group(2)) <= 12 else ""


def month_end(month: str) -> date:
    """The last day of a 'YYYY-MM' month."""
    y, m = (int(x) for x in month.split("-"))
    return date(y, m, calendar.monthrange(y, m)[1])


def month_name(month: str) -> str:
    """'2026-07' as 'July 2026'."""
    y, m = (int(x) for x in month.split("-"))
    return "%s %d" % (calendar.month_name[m], y)


def _day(today) -> date:
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    return datetime.strptime(str(today)[:10], "%Y-%m-%d").date()


def cohorts(leads: list[dict], spend: dict | None, today, *, channel: str = "",
            min_age_days: int = COHORT_DAYS) -> list[dict]:
    """One row per lead month, oldest first: the month's spend divided by the contracts and deals that
    month's leads went on to reach. A month is ready once its last day is min_age_days old (every lead in it
    has had that long); before then its cost per contract and per deal are None, since its leads have not had
    time to sign.

    leads: each with "received_at" (or "month" or "date") and "stage", and optionally "channel" and "fee".
    spend: {month: dollars} for every channel together, or {month: {channel: dollars}}.
    channel: "" for every channel; a channel key keeps that channel's leads and spend (spend must then be
    split by channel; a month whose spend is one number counts no spend for a single channel)."""
    day = _day(today)
    rows: dict[str, dict] = {}
    for lead in leads or []:
        if channel and str(lead.get("channel") or "") != channel:
            continue
        m = month_of(lead.get("month") or lead.get("received_at") or lead.get("date"))
        if m:
            _count(rows.setdefault(m, _blank()), lead)
    for m, v in (spend or {}).items():
        m = month_of(m)
        if not m:
            continue
        if isinstance(v, dict):
            usd = float(v.get(channel) or 0) if channel else sum(float(x or 0) for x in v.values())
        else:
            usd = 0.0 if channel else float(v or 0)
        if usd:
            rows.setdefault(m, _blank())["spend"] += usd
    out = []
    for m in sorted(rows):
        r = rows[m]
        age = (day - month_end(m)).days
        ready = age >= min_age_days
        out.append({"month": m, "name": month_name(m), "age_days": age, "ready": ready, "leads": r["leads"],
                    "qualified": r["qualified"], "appointment": r["appointment"], "offer": r["offer"],
                    "contract": r["contract"],
                    "closed": r["closed"], "revenue": round(r["revenue"], 2), "spend": round(r["spend"], 2),
                    "cost_per_lead": round(r["spend"] / r["leads"], 2) if r["leads"] and r["spend"] else None,
                    "cost_per_contract": round(r["spend"] / r["contract"], 2) if ready and r["contract"] and r["spend"] else None,
                    "cost_per_deal": round(r["spend"] / r["closed"], 2) if ready and r["closed"] and r["spend"] else None,
                    "ready_on": (month_end(m) + timedelta(days=min_age_days)).isoformat()})
    return out


def newest_ready(rows: list[dict]) -> dict | None:
    """The most recent month that has aged long enough to read and holds a lead or a dollar."""
    ready = [r for r in rows or [] if r.get("ready") and (r.get("leads") or r.get("spend"))]
    return ready[-1] if ready else None


def _usd(v) -> str:
    return "$" + "{:,.0f}".format(float(v or 0))


def _reached(row: dict) -> str:
    leads = _n(int(row.get("leads") or 0), "lead")
    contracts, closed = int(row.get("contract") or 0), int(row.get("closed") or 0)
    if not contracts:
        return "%s, no contract" % leads
    if not closed:
        return "%s, %s, no closed deal yet" % (leads, _n(contracts, "contract"))
    return "%s, %s and %s" % (leads, _n(contracts, "contract"), _n(closed, "deal"))


def cohort_line(row: dict, min_age_days: int = COHORT_DAYS, normal: dict | None = None) -> str:
    """One month in words: what it spent, how far its leads went, and what each contract and deal cost.
    normal: optional {"contract": text, "deal": text}, put in brackets after each cost ("(normal $3,500 or
    less)"); the caller supplies the words, so this module stays free of any benchmark."""
    if not row:
        return ""
    if not row.get("ready"):
        return "%s leads: not read until %s (its leads are still in play)" % (row["name"], row.get("ready_on", "later"))
    head = "%s leads, read at %d days" % (row["name"], min_age_days)
    if not row.get("spend"):
        return "%s: %s, and no ad spend recorded for the month" % (head, _reached(row))
    if not row.get("contract"):
        n = int(row.get("leads") or 0)
        if not n:
            return "%s: %s spent, and no lead came of it" % (head, _usd(row["spend"]))
        return "%s: %s spent on %s, and no contract came of %s" % (
            head, _usd(row["spend"]), _n(n, "lead"), "it" if n == 1 else "them")
    said = normal or {}
    costs = []
    for key, word in (("cost_per_contract", "contract"), ("cost_per_deal", "deal")):
        if row.get(key):
            costs.append("%s a %s%s" % (_usd(row[key]), word, (" (normal %s)" % said[word]) if said.get(word) else ""))
    if not costs:
        return "%s: %s spent, %s" % (head, _usd(row["spend"]), _reached(row))
    return "%s: %s spent, %s: %s" % (head, _usd(row["spend"]), _reached(row), ", ".join(costs))


def close_rates(rows_or_leads: list[dict], min_reached: int = 10) -> dict:
    """Of the leads that reached each stage, the share that closed: {stage: rate 0..1, or None when fewer than
    min_reached leads reached it}. Pass ready cohort rows (counts) or leads (stages). The stages are each
    lead's stage today, so a lead qualified and later lost is not counted as qualified: these read high, and
    want a person's look before they replace the default close rates."""
    tot = _blank()
    for x in rows_or_leads or []:
        if "leads" in x and "closed" in x:
            for k in ("qualified", "appointment", "offer", "contract", "closed"):
                tot[k] += int(x.get(k) or 0)
        else:
            _count(tot, x)
    out = {}
    for stage in ("qualified", "appointment", "offer", "contract"):
        n = tot[stage]
        out[stage] = round(tot["closed"] / float(n), 3) if n >= min_reached else None
    return out
