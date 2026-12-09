"""Link outreach email: the copy for each kind, the rules every email passes, the CAN-SPAM footer, the one
follow-up, the Instantly campaign body, and the link ledger.

Portable: the standard library plus `from . import compliance, nap, textrules` (the community skill
local-seo-engine carries this file). It sends nothing. In the brain, Scout stages a batch that a named person
releases on a live box (agents/autopilot/inbound_links.py); the community skill only prints drafts.

The rules come from Google's spam policies and the CAN-SPAM Act:
  * Offer one real, live page that helps the other site's readers, and leave the link to its editor. Never
    money, a product, a service or a swap for a link, never "dofollow", never a chosen anchor text, never a
    guest post for a link (developers.google.com/search/docs/essentials/spam-policies, "Link spam").
  * Say plainly who is writing, from which business, with a real person's full name, the site and the phone;
    a valid postal address; and a way to opt out by reply, honored for good ("The law makes no exception for
    business-to-business email", ftc.gov CAN-SPAM guide). No postal address: nothing stages.
  * The first line is about THEIR page (its title or a fact printed on it), never praise; a number in it must
    appear on the fetched page.
  * Round 4: a page AI answers cite is written to with the copy for its route (ROUTE_COPY: an addition to a
    guide, a place on a list, a local view for a story, or a contributor article), each naming the seller
    question the page answers; a contributor pitch offers one useful article idea from the business's own work
    and never asks for a link. Both stay under SHORT_MAX_WORDS (120) and get one follow-up after 7 days.

The ledger (links_ledger.json in the cold email state folder, else <INBOUND_DATA_DIR>/links) is the team's own
record of every prospect written to, keyed by address, so a site is never written to twice in 90 days and a
reply to a link campaign is never read as a homeowner's.
"""
from __future__ import annotations

import html as _html
import importlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import compliance, nap, textrules

STATUSES = ("found", "needs_asset", "drafted", "staged", "sent", "replied", "interested", "won", "lost", "declined",
            "paid_asked", "unsubscribed", "bounced")
# A status never goes back down on its own (a prospect read again is not "found" again after it was written to);
# the weekly link check moves won and lost both ways.
ORDER = {"found": 0, "needs_asset": 0, "drafted": 1, "staged": 2, "sent": 3, "bounced": 3, "replied": 4,
         "interested": 5, "paid_asked": 5, "won": 6, "lost": 6, "declined": 7, "unsubscribed": 8}
EMAILED = frozenset(("sent", "replied", "interested", "won", "lost", "declined", "paid_asked", "unsubscribed", "bounced"))
CLOSED = frozenset(("declined", "unsubscribed"))          # never written to again, the person or the site
REPLIED = frozenset(("replied", "interested", "won", "lost", "paid_asked"))
QUIET_DAYS = 90
OPT_OUT = "If you'd rather not hear from me, reply no and I won't write again."
MAX_WORDS = 130
SHORT_MAX_WORDS = 120        # a page AI answers cite and a contributor pitch stay under this (round 4)
SUBJECT_MAX = 60
LEDGER_FILE = "links_ledger.json"
CAMPAIGN_PREFIX = "Links | "
DAILY_PER_INBOX = 10
FOLLOWUP_DAYS = 7            # 5 business days on a Monday to Friday schedule
VARIABLES = ("first_name", "site_name", "page_title", "page_url", "asset_title", "asset_url", "first_line")
EXTRA_VARIABLES = ("finding", "question", "idea")     # carried only by the kinds whose copy names them
EMAIL_KINDS = ("data_story", "resource_page", "ai_citation", "partner", "list_inclusion", "unlinked_mention",
               "contributor", "podcast")
# A page AI answers cite is written to with the copy for its route (links.ROUTES); each copy is its own campaign.
ROUTE_COPY = {"get_listed": "ai_citation_list", "pitch_addition": "ai_citation", "be_quoted": "ai_citation_news",
              "contribute": "contributor"}
SHORT_KINDS = ("ai_citation", "ai_citation_list", "ai_citation_news", "contributor")
CHECK = ("stop_on_reply", "link_tracking", "open_tracking", "text_only", "prioritize_new_leads", "daily_limit",
         "email_gap")

# Each kind: an honest subject, the line that names the asset, the one ask, and the follow-up's one line.
# {{name}} is filled per lead by Instantly from the lead's custom variables; {business} and {area} are filled
# here from the profile when the campaign is built.
COPY = {
    "data_story": {
        "subject": "A local housing number for a story",
        "asset": "From the public record: {{finding}} The details are here: {{asset_url}}",
        "ask": "Would a local number like this be useful for a story?",
        "followup": "Following up in case the numbers help a story: {{asset_url}}"},
    "resource_page": {
        "subject": "A guide for your resources page",
        "asset": "We wrote a plain guide that may fit there, {{asset_title}}: {{asset_url}}",
        "ask": "Would it be a good fit for your page?",
        "followup": "Following up in case the guide fits your page: {{asset_url}}"},
    "partner": {
        "subject": "A guide for your clients",
        "asset": "We wrote a plain guide your clients may find useful, {{asset_title}}: {{asset_url}}",
        "ask": "Would it help to have on hand for clients with a house to sell?",
        "followup": "Following up in case the guide helps your clients: {{asset_url}}"},
    "list_inclusion": {
        "subject": "A local home buyer for your list",
        "asset": "We are {business}, a local company that buys houses in {area}: {{asset_url}}",
        "ask": "Would you consider us for the list?",
        "followup": "Following up in case you update the list: {{asset_url}}"},
    "unlinked_mention": {
        "subject": "Thanks for the mention",
        "asset": "If it helps your readers find us, our site is {{asset_url}}",
        "ask": "Would you be open to adding the link?",
        "followup": "Following up in case the link helps your readers: {{asset_url}}"},
    "podcast": {
        "subject": "A guest idea for your show",
        "asset": "This shows how I explain selling a house as-is, {{asset_title}}: {{asset_url}}",
        "ask": "Would a local home buyer's view fit an upcoming episode?",
        "followup": "Following up in case a guest spot fits your show: {{asset_url}}"},
    # A page AI answers cite: each email names the seller question the page answers ({{question}}).
    "ai_citation": {
        "subject": "A guide for your page on selling a house",
        "asset": 'Your page answers a question sellers here ask, "{{question}}". We wrote a plain guide on it, '
                 "{{asset_title}}: {{asset_url}}",
        "ask": "Would it be a useful addition to your page?",
        "followup": "Following up in case the guide fits your page: {{asset_url}}"},
    "ai_citation_list": {
        "subject": "A local home buyer for your list",
        "asset": 'Your list comes up when sellers here ask "{{question}}". We are {business}, a local company that '
                 "buys houses in {area}: {{asset_url}}",
        "ask": "Would you consider us for the list?",
        "followup": "Following up in case you update the list: {{asset_url}}"},
    "ai_citation_news": {
        "subject": "A local home buyer for future stories",
        "asset": 'Your story comes up when sellers here ask "{{question}}". I buy houses in {area}, and this plain '
                 "guide shows how I explain it, {{asset_title}}: {{asset_url}}",
        "ask": "If you cover this again, would a local buyer's view be useful?",
        "followup": "Following up in case a local buyer's view helps a future story: {{asset_url}}"},
    # A contributor article: one useful idea from the business's own work ({{idea}}), never a link asked for.
    "contributor": {
        "subject": "An article idea for your readers",
        "asset": "I buy houses in {area} and could write a short piece for your readers on {{idea}} A sample of my "
                 "writing: {{asset_url}}",
        "ask": "Would a piece like that be useful?",
        "followup": "Following up in case the article idea fits your site: {{asset_url}}"},
}

# Instantly's schedule takes a fixed list of time zones, and America/New_York is not on it (read off its API
# reference, 2026-12-07). Each US zone mapped to the listed zone that keeps the same clock all year.
TZ_MAP = {
    "America/New_York": "America/Detroit", "America/Detroit": "America/Detroit", "US/Eastern": "America/Detroit",
    "America/Indiana/Indianapolis": "America/Detroit", "America/Kentucky/Louisville": "America/Detroit",
    "America/Chicago": "America/Chicago", "US/Central": "America/Chicago", "America/Indiana/Knox": "America/Chicago",
    "America/Denver": "America/Boise", "America/Boise": "America/Boise", "US/Mountain": "America/Boise",
    "America/Phoenix": "America/Creston", "US/Arizona": "America/Creston",
    "America/Anchorage": "America/Anchorage", "US/Alaska": "America/Anchorage",
    "Pacific/Honolulu": "Etc/GMT+10", "US/Hawaii": "Etc/GMT+10",
}

URL_RX = re.compile(r"(https?://[^\s<>\"]+)|(www\.[^\s<>\"]+)", re.I)
NUMBER_RX = re.compile(r"\d[\d,]*(?:\.\d+)?")
WORD_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9'.@/:%-]*")
PRAISE_RX = re.compile(r"\b(great|amazing|awesome|fantastic|wonderful|excellent|impressive|love|loved|loving|big fan|"
                       r"fan of|incredible|insightful|brilliant|stellar|terrific|outstanding|valuable|helpful|"
                       r"beautiful|inspiring|top notch|well written)\b", re.I)
OFFER_RX = re.compile(r"(\$\s?\d)|\b(we(?:'ll| will| would)? pay|pay you|paying you|payment for|compensat\w*|"
                      r"gift cards?|in exchange|in return for|exchange links|link exchange|swap links|trade links|"
                      r"link back to|reciprocal link|refer(?:ral)?s? (?:to you|your way)|"
                      r"send (?:you )?(?:clients|referrals|leads|business)|free (?:gift|service|valuation|consult\w*))\b",
                      re.I)
DOFOLLOW_RX = re.compile(r"\b(do-?follow|followed link|no-?follow)\b", re.I)
ANCHOR_RX = re.compile(r"\b(anchor text|anchor of|link (?:the|these) words|with the (?:words|text)|use the keyword|"
                       r"keyword[- ]rich)\b", re.I)
GUEST_RX = re.compile(r"\b(guest post|guest article|guest blog|write (?:an?|a guest) (?:article|post|blog)|"
                      r"contribute (?:an )?(?:article|post)|article for your (?:site|blog))\b", re.I)
# A contributor pitch offers an article and never asks for a link of any kind.
LINK_ASK_RX = re.compile(r"\b(links? (?:to|back to) (?:us|our|my)|include (?:a|our|my) link|backlinks?|author bio link|"
                         r"in exchange for a link|a link in (?:the|my|our) bio|link to our site)\b", re.I)
THREAD_RX = re.compile(r"^\s*(re|fwd?|fw)\s*:", re.I)
SEPARATORS = re.compile(r"\s+(?:\||::|·|-|%s|%s)\s+" % (chr(0x2013), chr(0x2014)))
STOP = {"the", "a", "an", "of", "and", "in", "on", "for", "to", "at", "by", "with", "your", "our", "is", "it", "this"}


class LedgerError(RuntimeError):
    pass


# ---------------------------------------------------------------------- where things are
def inbound_data_dir() -> Path:
    """The inbound team's data folder, the same rule as inbound/history.py (a test pins the two together)."""
    base = os.environ.get("INBOUND_DATA_DIR") or ""
    if base:
        return Path(base)
    return Path(os.environ.get("AGENTS_DATA_DIR") or Path(__file__).resolve().parents[2] / "output" / "agents") / "inbound"


def cold_state_dir() -> Path | None:
    """The cold email program's state folder (cold_email/coldstate.py), or None where that program is not here
    (a community skill folder)."""
    mod = sys.modules.get("coldstate")
    if mod is None or not hasattr(mod, "state_dir"):
        try:
            mod = importlib.import_module("cold_email.coldstate")
        except Exception:  # noqa: BLE001  (no cold email program here: the inbound data folder holds the ledger)
            return None
    try:
        return Path(mod.state_dir())
    except Exception:  # noqa: BLE001
        return None


def ledger_path(folder=None) -> Path:
    """<cold email state folder>/links_ledger.json, else <INBOUND_DATA_DIR>/links/links_ledger.json."""
    if folder:
        return Path(folder) / LEDGER_FILE
    d = cold_state_dir()
    return (d / LEDGER_FILE) if d is not None else (inbound_data_dir() / "links" / LEDGER_FILE)


# ---------------------------------------------------------------------- the ledger
def empty_ledger() -> dict:
    return {"campaigns": {}, "prospects": {}}


def read_ledger(path=None) -> dict:
    """The ledger, or an empty one when there is none yet. One that cannot be read raises LedgerError: read as
    empty, a site written to last week would be written to again."""
    p = Path(path) if path else ledger_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return empty_ledger()
    except (OSError, ValueError) as exc:
        raise LedgerError("the link ledger (%s) could not be read: %s" % (p.name, str(exc)[:120]))
    if not isinstance(d, dict):
        raise LedgerError("the link ledger (%s) is not a mapping" % p.name)
    d.setdefault("campaigns", {})
    d.setdefault("prospects", {})
    if not isinstance(d["campaigns"], dict) or not isinstance(d["prospects"], dict):
        raise LedgerError("the link ledger (%s) has the wrong shape" % p.name)
    return d


def write_ledger(data: dict, path=None) -> Path:
    """Whole or not at all: a temp file and a replace, so the reply watcher never reads half a ledger."""
    p = Path(path) if path else ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp-%d" % os.getpid())
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, p)
    return p


def now_iso(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def note(ledger: dict, email: str, *, status: str = "", force: bool = False, now: datetime | None = None,
         **fields) -> dict:
    """Write one prospect's row (by address, lowercase). A status lower than the row's own is not taken unless
    force (the link check moving won and lost); every other field given is written."""
    key = (email or "").strip().lower()
    row = ledger.setdefault("prospects", {}).setdefault(key, {
        "prospect_id": "", "domain": "", "url": "", "kind": "", "asset_url": "", "campaign_id": "", "status": "found",
        "sent": "", "replied": "", "won_url": ""})
    if status:
        if status not in ORDER:
            raise ValueError("unknown link status %r" % status)
        if force or ORDER[status] >= ORDER.get(row.get("status") or "found", 0):
            row["status"] = status
    for k, v in fields.items():
        if v is not None:
            row[k] = v
    row["updated"] = now_iso(now)
    return row


def _day(value) -> date | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if value else None
    except ValueError:
        return None


def email_block(ledger: dict, email: str) -> str:
    """Why an address may not be written to now, or ''."""
    row = (ledger.get("prospects") or {}).get((email or "").strip().lower()) or {}
    st = row.get("status") or ""
    if st == "unsubscribed":
        return "asked not to be written to"
    if st == "declined":
        return "said no before"
    if st == "bounced":
        return "the address does not work"
    if st == "staged":
        return "already staged in a batch"
    if st in EMAILED:
        return "already written to%s" % ((" on %s" % row["sent"][:10]) if row.get("sent") else "")
    return ""


def domain_block(ledger: dict, domain: str, now: datetime | None = None, quiet_days: int = QUIET_DAYS) -> str:
    """Why a site may not be written to now, or '': one that said no or opted out never again, and any site
    never twice in 90 days unless it replied."""
    d = (domain or "").lower()
    if not d:
        return ""
    today = (now or datetime.now(timezone.utc)).date()
    for email, row in (ledger.get("prospects") or {}).items():
        if (row.get("domain") or "").lower() != d:
            continue
        st = row.get("status") or ""
        if st in CLOSED:
            return "%s there %s" % (email, "asked not to be written to" if st == "unsubscribed" else "said no before")
        if st == "staged":
            return "already staged in a batch (%s)" % email
        sent = _day(row.get("sent"))
        if sent and (today - sent).days < quiet_days and st not in REPLIED:
            return "written to on %s with no reply yet (a site waits %d days)" % (sent.isoformat(), quiet_days)
    return ""


def campaign_name(market: str, kind: str) -> str:
    return "%s%s | %s" % (CAMPAIGN_PREFIX, market, kind)


def kind_of_campaign(name: str) -> str:
    parts = [x.strip() for x in str(name or "").split("|")]
    return parts[2] if len(parts) == 3 and parts[0] == CAMPAIGN_PREFIX.strip(" |") and parts[2] in COPY else ""


# ---------------------------------------------------------------------- the business and its settings
def _links(profile: dict) -> dict:
    v = (profile or {}).get("links") or {}
    return v if isinstance(v, dict) else {}


def market_name(profile: dict) -> str:
    """The market in a campaign's name: links.market, else the home city, else the first city or county."""
    p = profile or {}
    own = str(_links(p).get("market") or "").strip()
    if own:
        return own
    b, area = p.get("business") or {}, p.get("service_area") or {}
    for v in [((b.get("address") or {}).get("city"))] + list(area.get("cities") or []):
        if str(v or "").strip():
            return str(v).strip()
    for c in area.get("counties") or []:
        if str(c or "").strip():
            c = str(c).strip()
            return c if c.lower().endswith(" county") else "%s County" % c
    return "Local"


def area_phrase(profile: dict) -> str:
    area = (profile or {}).get("service_area") or {}
    bare = []
    for c in area.get("counties") or []:
        c = str(c or "").strip()
        if c:
            bare.append(c[:-7].strip() if c.lower().endswith(" county") else c)
    if len(bare) == 1:
        return "%s County" % bare[0]
    if bare:
        return "%s and %s counties" % (", ".join(bare[:-1]), bare[-1])
    cities = [str(c).strip() for c in area.get("cities") or [] if str(c or "").strip()]
    return cities[0] if cities else "the area"


def sender_name(profile: dict) -> str:
    """The real person who signs: links.sender_name, else INBOUND_LINK_SENDER, else the cold email inboxes'
    COLD_EMAIL_SENDER_FIRST and COLD_EMAIL_SENDER_LAST."""
    own = str(_links(profile).get("sender_name") or "").strip() or os.environ.get("INBOUND_LINK_SENDER", "").strip()
    if not own:
        first = os.environ.get("COLD_EMAIL_SENDER_FIRST", "").strip()
        last = os.environ.get("COLD_EMAIL_SENDER_LAST", "").strip()
        own = ("%s %s" % (first, last)).strip() if first and last else ""
    return " ".join(own.split())


def postal_address(profile: dict) -> str:
    """business.postal_address, else COLD_EMAIL_ADDRESS (the cold email footer's own setting, parts split by |)."""
    own = str(((profile or {}).get("business") or {}).get("postal_address") or "").strip()
    if not own:
        own = ", ".join(x.strip() for x in os.environ.get("COLD_EMAIL_ADDRESS", "").split("|") if x.strip())
    return textrules.clean(" ".join(own.split()))


def inboxes(profile: dict) -> list[str]:
    """The inboxes link outreach sends from: links.sending_accounts, else INBOUND_LINK_ACCOUNTS (comma list)."""
    raw = _links(profile).get("sending_accounts")
    vals = list(raw) if isinstance(raw, (list, tuple)) else []
    if not vals:
        vals = [x for x in os.environ.get("INBOUND_LINK_ACCOUNTS", "").split(",")]
    out = []
    for v in vals:
        v = str(v or "").strip().lower()
        if re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}", v) and v not in out:
            out.append(v)
    return out


def daily_per_inbox(profile: dict) -> int:
    try:
        n = int(_links(profile).get("daily_per_inbox") or DAILY_PER_INBOX)
    except (TypeError, ValueError):
        n = DAILY_PER_INBOX
    return max(1, min(30, n))


def share_inboxes(profile: dict) -> bool:
    return _links(profile).get("share_inboxes") is True


def instantly_tz(tz: str, profile: dict | None = None) -> str:
    """The business's time zone as one on Instantly's list, '' when none keeps the same clock."""
    own = str(_links(profile or {}).get("instantly_timezone") or "").strip()
    if own:
        return own
    return TZ_MAP.get(str(tz or "").strip(), "")


def site_display(profile: dict) -> str:
    return nap.domain(str(((profile or {}).get("business") or {}).get("site") or ""))


def ready(profile: dict, tz: str = "America/New_York") -> list[str]:
    """What is missing before a link email may be staged, as sentences a person can act on. Empty: ready."""
    b = (profile or {}).get("business") or {}
    out = []
    if not str(b.get("name") or "").strip():
        out.append("the business name has not been set up in the inbound profile (business.name)")
    if not str(b.get("site") or "").strip():
        out.append("the business site has not been set up in the inbound profile (business.site)")
    if not nap.phone_digits(str(b.get("phone") or "")):
        out.append("the business phone has not been set up in the inbound profile (business.phone)")
    if len(sender_name(profile).split()) < 2:
        out.append("the sender's full name has not been set up (links.sender_name in the inbound profile, or "
                   "INBOUND_LINK_SENDER): every link email is signed by a real person")
    if not postal_address(profile):
        out.append("the postal address has not been set up (business.postal_address in the inbound profile, or "
                   "COLD_EMAIL_ADDRESS): CAN-SPAM requires a valid postal address in every commercial email, "
                   "business to business included, so nothing stages")
    if not inboxes(profile):
        out.append("the link sending inboxes have not been set up (links.sending_accounts in the inbound profile, "
                   "or INBOUND_LINK_ACCOUNTS): name inboxes kept apart from the homeowner cold email campaign")
    if not instantly_tz(tz, profile):
        out.append("the business's time zone (%s) has not been set up for Instantly, which takes a fixed list "
                   "(links.instantly_timezone in the inbound profile)" % tz)
    return out


# ---------------------------------------------------------------------- the words
def clean_title(title: str) -> str:
    """A page title as a first line can quote it: the site's name after a separator cut off, no dashes, and an
    all-capitals title written normally."""
    t = " ".join(str(title or "").split())
    if not t:
        return ""
    parts = [x.strip() for x in SEPARATORS.split(t) if x.strip()]
    if len(parts) > 1:
        t = parts[0] if len(parts[0].split()) >= 2 else max(parts, key=lambda x: len(x.split()))
    t = textrules.clean(t).strip(" ,.:;")
    if t.isupper():
        t = t.title()
    return t[:120]


def site_name(p: dict) -> str:
    """What a site calls itself in its title after a separator ("Knox Public Library"), else its domain."""
    t = " ".join(str(p.get("page_title") or p.get("title") or "").split())
    parts = [x.strip() for x in SEPARATORS.split(t) if x.strip()] if t else []
    if len(parts) > 1 and 1 <= len(parts[-1].split()) <= 6:
        return textrules.clean(parts[-1]).strip(" ,.:;")
    return nap.domain(p.get("url") or "") or "your site"


def first_name(contact: dict | None) -> str:
    name = " ".join(str((contact or {}).get("name") or "").split())
    return name.split(" ")[0] if name else ""


def first_line_template(p: dict, profile: dict) -> str:
    """The plain first line, about their page by its title (or its main heading); '' when the page gives nothing
    to name."""
    names = [clean_title(x) for x in (p.get("page_title"), p.get("title"), p.get("h1")) if x]
    title = next((t for t in names if len(t.split()) >= 2), "")    # one word ("Resources") names nothing
    if not title:
        return ""
    area = (profile or {}).get("service_area") or {}
    home = ((((profile or {}).get("business") or {}).get("address") or {}).get("city")) or ""
    city = next((str(c).strip() for c in [home] + list(area.get("cities") or []) if str(c or "").strip()),
                "") or area_phrase(profile)
    kind = copy_kind(p)
    site = site_name(p)
    if kind == "ai_citation":
        return 'I came across your page "%s" while looking at what homeowners in %s read about selling a house.' % (
            title, city)
    if kind == "ai_citation_list":
        return 'I saw your list "%s" on %s.' % (title, site)
    if kind == "ai_citation_news":
        return 'I read "%s" on %s while looking at what homeowners in %s read about selling a house.' % (
            title, site, city)
    if kind == "contributor":
        return 'I came across the "%s" page on %s while looking for local writing on homes and families in %s.' % (
            title, site, city)
    if kind == "data_story":
        return 'I read "%s" on %s while looking into housing news in %s.' % (title, site, city)
    if kind == "resource_page":
        return 'I came across your page "%s" while looking at local help for families in %s.' % (title, city)
    if kind == "partner":
        label = {"estate_attorney": "estate and probate attorneys", "probate_attorney": "estate and probate attorneys",
                 "estate_sale": "estate sale companies", "senior_move": "senior move managers",
                 "title": "title companies", "property_manager": "property managers"}.get(p.get("partner", ""),
                                                                                      "local businesses")
        return 'I came across "%s" while looking at %s in %s.' % (title, label, city)
    if kind == "list_inclusion":
        return 'I saw your list "%s" on %s.' % (title, site)
    if kind == "unlinked_mention":
        name = str(((profile or {}).get("business") or {}).get("name") or "us").strip()
        return 'Thank you for mentioning %s in "%s".' % (name, title)
    if kind == "podcast":
        return 'I came across "%s" while looking for local real estate shows in %s.' % (title, city)
    return ""


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(s or "").lower()).split())


def numbers_missing(line: str, page_text: str) -> list[str]:
    """Each number in the line that the page does not print (commas ignored)."""
    page = re.sub(r"(?<=\d),(?=\d)", "", page_text or "")
    out = []
    for m in NUMBER_RX.finditer(line or ""):
        n = m.group(0).rstrip(".,").replace(",", "")
        if n and not re.search(r"(?<![\d.])%s(?![\d])" % re.escape(n), page):
            out.append(m.group(0).rstrip(".,"))
    return out


def first_line_problems(line: str, page_title: str, page_text: str) -> list[str]:
    """Is the first line about THEIR page (its title, or five words in a row printed on it), not praise, with
    no number the page does not show?"""
    t = " ".join(str(line or "").split())
    if not t:
        return ["there is no first line"]
    out = []
    if len(t) > 260:
        out.append("the first line runs long (keep it to one sentence)")
    nt, ntitle, ntext = _norm(t), _norm(clean_title(page_title)), _norm(page_text)
    about = bool(ntitle) and len(ntitle.split()) >= 2 and ntitle in nt
    for q in (_norm(x) for x in re.findall(r'"([^"]+)"', t)):
        # a quoted stretch that is their title (two words or more) or printed on their page (three or more)
        if (len(q.split()) >= 2 and ntitle and q in ntitle) or (len(q.split()) >= 3 and ntext and q in ntext):
            about = True
    if not about and ntext:
        words = nt.split()
        for i in range(0, max(0, len(words) - 4)):
            run = words[i:i + 5]
            if sum(1 for w in run if w not in STOP) >= 3 and " ".join(run) in ntext:
                about = True
                break
    if not about:
        out.append("the first line is not about their page (name its title or a fact printed on it)")
    rest = _norm(unquoted(t))                # their quoted words ("Helpful links") are not our praise
    rest = rest.replace(ntitle, " ") if ntitle else rest
    if PRAISE_RX.search(rest):
        out.append("the first line is praise, not a fact about their page (%s)" % PRAISE_RX.search(rest).group(0))
    missing = numbers_missing(t, "%s %s" % (page_title or "", page_text or ""))    # their title prints numbers too
    if missing:
        out.append("the first line has a number the page does not show (%s)" % ", ".join(missing[:3]))
    if "?" in unquoted(t):                  # a title that ends in "?" is their words, not our question
        out.append("the first line asks a question (the one ask comes later)")
    if URL_RX.search(t):
        out.append("the first line carries a link")
    for rx in (OFFER_RX, DOFOLLOW_RX, ANCHOR_RX, GUEST_RX):
        m = rx.search(unquoted(t))
        if m:
            out.append("the first line makes an offer or a link request (%s)" % m.group(0))
            break
    # A title the line quotes is their words, not ours: the tell and shout checks read only what we wrote.
    out += ["the first line: %s" % x for x in textrules.common_problems(unquoted(t))]
    return out


def unquoted(text: str) -> str:
    """The text with every quoted stretch taken out (a page title quoted in a line is the other site's words)."""
    return re.sub(r'"[^"]*"', " ", text or "")


def choose_first_line(model_line: str, template_line: str, page_title: str, page_text: str) -> tuple[str, str, list[str]]:
    """(line, 'model' | 'template' | 'none', the problems that stopped the others). The model's line is used
    only when it passes every check; the template's otherwise."""
    said: list[str] = []
    if model_line:
        m = textrules.clean(model_line.strip().strip('"'))
        bad = first_line_problems(m, page_title, page_text)
        if not bad:
            return m, "model", []
        said += ["the model's line: %s" % x for x in bad[:2]]
    if template_line:
        bad = first_line_problems(template_line, page_title, page_text)
        if not bad:
            return template_line, "template", said
        said += ["the template's line: %s" % x for x in bad[:2]]
    return "", "none", said or ["the page gives nothing to name in a first line"]


def signature_lines(profile: dict) -> list[str]:
    b = (profile or {}).get("business") or {}
    return [sender_name(profile), "%s, %s, %s" % (str(b.get("name") or "").strip(), site_display(profile),
                                                  nap.pretty_phone(str(b.get("phone") or ""))),
            postal_address(profile)]


def step_text(kind: str, profile: dict, step: int = 1) -> str:
    """One step's template as plain text, the profile filled in, Instantly's {{variables}} left for each lead."""
    c = COPY[kind]
    fill = {"business": str(((profile or {}).get("business") or {}).get("name") or "").strip(),
            "area": area_phrase(profile)}

    def f(s: str) -> str:
        return re.sub(r"(?<!\{)\{(business|area)\}(?!\})", lambda m: fill[m.group(1)], s)
    lines = ["Hi {{first_name}},", ""]
    if step == 1:
        lines += ["{{first_line}}", "", f(c["asset"]), "", c["ask"], ""]
    else:
        lines += [f(c["followup"]), ""]
    lines += [OPT_OUT, ""] + [x for x in signature_lines(profile) if x]
    return "\n".join(lines)


def render(template: str, values: dict) -> str:
    """A template with each {{name}} filled from values (a missing value becomes '')."""
    return re.sub(r"\{\{(\w+)\}\}", lambda m: str(values.get(m.group(1), "")), template or "")


def finding_line(asset: dict) -> str:
    finding = textrules.clean(str((asset or {}).get("finding") or "")).rstrip(".")
    source = textrules.clean(str((asset or {}).get("source") or "")).rstrip(".")
    return "%s (source: %s)." % (finding, source) if finding and source else ""


def copy_kind(p: dict) -> str:
    """The copy (and so the Instantly campaign) a prospect's email uses: its kind, or for a page AI answers cite,
    the copy for its route (ROUTE_COPY; contribute uses the contributor copy)."""
    kind = str((p or {}).get("kind") or "")
    if kind == "ai_citation":
        return ROUTE_COPY.get(str((p or {}).get("route") or ""), "ai_citation")
    return kind


def question_words(text: str) -> str:
    """A seller question as an email quotes it: plain words, no question mark (the email's one ask comes later),
    the first letter small."""
    q = textrules.clean(" ".join(str(text or "").split())).replace("?", "").strip(" ,.;:")
    return (q[:1].lower() + q[1:])[:160] if q else ""


def variables(p: dict, asset: dict, first_line: str, contact: dict | None) -> dict:
    """The custom variables one lead carries into Instantly."""
    out = {"first_name": first_name(contact) or "there", "site_name": site_name(p),
           "page_title": clean_title(p.get("page_title") or p.get("title") or p.get("h1") or ""),
           "page_url": p.get("final_url") or p.get("url") or "",
           "asset_title": textrules.clean(str(asset.get("title") or "")).replace("?", "").strip(),
           "asset_url": str(asset.get("url") or "").strip(), "first_line": first_line}
    kind = copy_kind(p)
    if kind == "data_story":
        out["finding"] = finding_line(asset)
    if kind.startswith("ai_citation"):
        out["question"] = question_words(p.get("question") or "")
    if kind == "contributor":
        idea = textrules.clean(" ".join(str(p.get("idea") or "").split())).replace("?", "").strip()
        out["idea"] = idea if not idea or idea.endswith((".", "!")) else idea + "."
    return out


def email(p: dict, asset: dict, first_line: str, profile: dict, contact: dict | None = None) -> dict:
    """One rendered email (step 1 and its follow-up) with everything problems() checks."""
    kind = copy_kind(p)
    vals = variables(p, asset or {}, first_line, contact)
    b = (profile or {}).get("business") or {}
    return {"kind": kind, "to": (contact or {}).get("email", ""), "subject": COPY[kind]["subject"],
            "body": render(step_text(kind, profile, 1), vals), "followup": render(step_text(kind, profile, 2), vals),
            "first_line": first_line, "finding": vals.get("finding", ""), "asset_url": vals["asset_url"],
            "page_title": vals["page_title"], "page_text": p.get("text") or "", "sender": sender_name(profile),
            "business": str(b.get("name") or "").strip(), "site": site_display(profile),
            "phone": nap.phone_digits(str(b.get("phone") or "")), "address": postal_address(profile),
            "variables": vals}


def _main(text: str) -> str:
    """The email above the opt-out line: what the rules about the pitch read."""
    return (text or "").split(OPT_OUT)[0]


def words(text: str) -> int:
    return len(WORD_RX.findall(text or ""))


def problems(e: dict) -> list[str]:
    """Everything wrong with one link email, as sentences. Empty: it may be staged."""
    out: list[str] = []
    body, follow = e.get("body") or "", e.get("followup") or ""
    main = _main(body)
    ours = main.replace(e.get("first_line") or "\0", " ").replace(e.get("finding") or "\0", " ")
    kind = str(e.get("kind") or "")
    limit = SHORT_MAX_WORDS if kind in SHORT_KINDS else MAX_WORDS
    n = words(body)
    if n >= limit:
        out.append("the email runs %d words (keep it under %d)" % (n, limit))
    vals = e.get("variables") or {}
    if kind.startswith("ai_citation") and not vals.get("question"):
        out.append("it does not say which seller question the page answers")
    if kind == "contributor":
        if not vals.get("idea"):
            out.append("it offers no article idea")
        m = LINK_ASK_RX.search(unquoted(main))
        if m:
            out.append("it asks for a link (%s); a contributor pitch never does" % m.group(0))
    q = unquoted(main).count("?")
    if q != 1:
        out.append("it makes %d asks (one question, one ask)" % q)
    urls = [m.group(0).rstrip(".,;:)") for m in URL_RX.finditer(main)]
    asset = (e.get("asset_url") or "").strip()
    if not asset.startswith(("http://", "https://")):
        out.append("it names no live asset by its full URL")
    elif len(urls) != 1 or urls[0].rstrip("/") != asset.rstrip("/"):
        out.append("it should name exactly one link, the asset's (%d found)" % len(urls))
    out += first_line_problems(e.get("first_line") or "", e.get("page_title") or "", e.get("page_text") or "")
    # The offer rules read everything above the opt-out, the first line included (a model writes it), with only
    # the quoted stretches taken out: a page titled "Guest post guidelines" is their words, not our offer.
    pitch = unquoted(main)
    for rx, why in ((OFFER_RX, "it offers something for a link"), (DOFOLLOW_RX, "it asks for a followed link"),
                    (ANCHOR_RX, "it chooses the anchor text"), (GUEST_RX, "it offers a guest post")):
        m = rx.search(pitch)
        if m:
            out.append("%s (%s)" % (why, m.group(0)))
    # What we wrote (the template, the asset line, the signature) is held to the tell and shout rules; the first
    # line's own check above read the line without the title it quotes.
    written = ours + "\n" + unquoted(e.get("first_line") or "")
    out += textrules.common_problems(written + "\n" + (e.get("subject") or ""))
    for f in compliance.blocking(compliance.check(written, "link_outreach")):
        if f.rule not in ("G-DASH", "G-AIWORDS", "G-SHOUT", "G-EMOJI"):      # said above already
            out.append("it breaks the copy rules (%s)" % f.message)
    if textrules.has_dash(body):
        out.append("it uses an em or en dash somewhere (use a comma, colon, period or parentheses)")
    sender = e.get("sender") or ""
    if len(sender.split()) < 2 or sender not in body:
        out.append("it is not signed with a real person's full name")
    if not e.get("business") or e["business"] not in body:
        out.append("it does not carry the business name")
    if not e.get("site") or e["site"] not in body:
        out.append("it does not carry the business site")
    digits = re.sub(r"\D", "", body)
    if not e.get("phone") or e["phone"] not in digits:
        out.append("it does not carry the business phone")
    if not e.get("address") or e["address"] not in body:
        out.append("it carries no postal address (CAN-SPAM)")
    if OPT_OUT not in body:
        out.append("the opt-out line is missing")
    subj = e.get("subject") or ""
    if not subj.strip():
        out.append("there is no subject")
    if len(subj) >= SUBJECT_MAX:
        out.append("the subject runs %d characters (keep it under %d)" % (len(subj), SUBJECT_MAX))
    if THREAD_RX.search(subj):
        out.append("the subject pretends an earlier thread (Re: or Fwd:)")
    if follow:
        fmain = _main(follow)
        if asset and asset not in fmain:
            out.append("the follow-up does not name the asset again")
        if fmain.count("?") > 1:
            out.append("the follow-up asks more than one thing")
        if OPT_OUT not in follow or (e.get("address") and e["address"] not in follow) or (sender and sender not in follow):
            out.append("the follow-up lacks the opt-out line, the postal address or the signature")
        for rx, why in ((OFFER_RX, "the follow-up offers something for a link"), (DOFOLLOW_RX, "the follow-up asks for a followed link")):
            if rx.search(fmain.replace(asset or "\0", " ")):
                out.append(why)
        out += ["the follow-up: %s" % x for x in textrules.common_problems(follow)]
    seen, keep = set(), []
    for x in out:
        if x not in seen:
            seen.add(x)
            keep.append(x)
    return keep


# ---------------------------------------------------------------------- Instantly
def html_of(text: str) -> str:
    """What Instantly is sent: one <div> per line (bare text between <br> tags is stripped on save, so a body is
    trusted only after a read-back finds the words)."""
    return "".join("<div>%s</div>" % _html.escape(l, quote=False) if l else "<div><br /></div>"
                   for l in (text or "").split("\n"))


def campaign_body(kind: str, market: str, *, profile: dict, inbox_list: list[str], tz: str = "America/Detroit",
                  per_inbox: int | None = None) -> dict:
    """The campaign for one kind and market, in the shape src/cold_email/campaign.py proved: Monday to Friday 9 to
    5 in the business's zone, text only, no open or link tracking, stop on reply, step 1 and one follow-up 5
    business days later, never a third."""
    subject = COPY[kind]["subject"]
    per = per_inbox or daily_per_inbox(profile)
    return {
        "name": campaign_name(market, kind),
        "campaign_schedule": {"schedules": [{
            "name": "Weekdays 9 to 5", "timing": {"from": "09:00", "to": "17:00"},
            "days": {"0": False, "1": True, "2": True, "3": True, "4": True, "5": True, "6": False},
            "timezone": tz}]},
        "sequences": [{"steps": [
            {"type": "email", "delay": FOLLOWUP_DAYS, "delay_unit": "days",
             "variants": [{"subject": subject, "body": html_of(step_text(kind, profile, 1))}]},
            {"type": "email", "delay": 0, "delay_unit": "days",
             "variants": [{"subject": subject, "body": html_of(step_text(kind, profile, 2))}]}]}],
        "email_list": sorted(inbox_list),
        "daily_limit": per * max(1, len(inbox_list)),
        "stop_on_reply": True,
        "stop_on_auto_reply": False,
        "link_tracking": False,
        "open_tracking": False,
        "text_only": True,
        "prioritize_new_leads": True,
        "email_gap": 10,
        "insert_unsubscribe_header": False,
    }


def copy_problems(got: dict, body: dict) -> list[str]:
    """The campaign as Instantly stored it, against what was sent: both steps, every fixed line, each lead's
    variables, the opt-out, the address and the signature, and the settings. Instantly strips what it does not
    like without an error, so a campaign is activated only when this is empty."""
    out = []
    want = ((body.get("sequences") or [{}])[0].get("steps") or [])
    have = ((got.get("sequences") or [{}])[0].get("steps") or [])
    if len(have) != len(want):
        out.append("%d steps stored, %d sent" % (len(have), len(want)))
    for i, (w, h) in enumerate(zip(want, have), 1):
        wv = (w.get("variants") or [{}])[0]
        hv = (h.get("variants") or [{}])[0] if h.get("variants") else {}
        stored = _plain(hv.get("body") or "")
        for chunk in re.findall(r"<div>(.*?)</div>", wv.get("body") or ""):
            line = _plain(chunk)
            if line and line not in stored:
                out.append("step %d lost the line %r" % (i, line[:60]))
        if (hv.get("subject") or "") != (wv.get("subject") or ""):
            out.append("step %d subject did not stick" % i)
    for k in CHECK:
        if got.get(k) != body.get(k) and not (body.get(k) is False and got.get(k) is None):
            out.append("the setting %s did not stick (%r, sent %r)" % (k, got.get(k), body.get(k)))
    return out


def _plain(fragment: str) -> str:
    """HTML as the words it shows, spaces made single: what a read-back compares (Instantly may add attributes
    or encode an apostrophe, and still hold the words)."""
    t = re.sub(r"<br\s*/?>", "\n", fragment or "", flags=re.I)
    t = _html.unescape(re.sub(r"<[^>]+>", " ", t))
    return " ".join(t.split())


def lead_payload(item: dict) -> dict:
    """One lead for Instantly's /leads/add: the address, the first name, and the custom variables."""
    vals = dict(item.get("variables") or {})
    custom = {k: str(vals.get(k) or "") for k in VARIABLES}
    for k in EXTRA_VARIABLES:
        if vals.get(k):
            custom[k] = str(vals[k])
    return {"email": item["email"], "first_name": custom["first_name"], "custom_variables": custom}


def due_for_check(row: dict, now: datetime | None = None, sent_days: int = 14, window_days: int = 180) -> bool:
    """Does the weekly link check look at this row? interested, replied or won always; sent once it is more than
    sent_days old, until window_days have passed with no reply; lost for window_days after it was lost (a link
    that comes back is noticed)."""
    st = row.get("status") or ""
    today = (now or datetime.now(timezone.utc)).date()
    if st in ("interested", "replied", "won"):
        return True
    if st == "lost":
        lost = _day(row.get("lost_at") or row.get("updated"))
        return bool(lost) and (today - lost).days <= window_days
    if st != "sent":
        return False
    sent = _day(row.get("sent"))
    if not sent:
        return False
    return sent_days < (today - sent).days <= window_days


def stale(ledger: dict, now: datetime | None = None, days: int = 30) -> list[str]:
    """Addresses staged more than `days` ago and never sent (a batch nobody released)."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    out = []
    for email, row in (ledger.get("prospects") or {}).items():
        when = row.get("staged_at") or row.get("updated")
        try:
            t = datetime.fromisoformat(str(when).replace("Z", "+00:00")) if when else None
        except ValueError:
            t = None
        if row.get("status") == "staged" and t is not None and t < cutoff:
            out.append(email)
    return out
