"""Google Ads for the inbound team over the REST API: spend and conversions by day, search terms, ads with
their policy status, campaigns that are not serving, keyword ideas, offline click conversions, conversion
adjustments and campaign negatives.

Integration layer: it reads the install's own Google Ads account. Reports are reads. The writes
(upload_conversions, upload_click_conversions, upload_adjustments, add_negatives) are called only by a
release a person confirmed, or by the conversions stage when its owner turned on auto_release
(agents/autopilot/inbound_ads.py); nothing here runs one on its own.

Conversions go through Google's Data Manager API by default (INBOUND_GOOGLE_UPLOAD data_manager, verified
2026-12-07: new offline conversion setups must use it and the developer token path ended 2026-09-09), which
needs the sign-in's datamanager scope and no developer token. INBOUND_GOOGLE_UPLOAD ads_api keeps the old
uploadClickConversions path for an account on Google's allowlist. Reports still need the developer token.

Settings (the sign-in is inbound.googleapi.Google, INBOUND_GOOGLE_* with the adwords scope):
  GOOGLE_ADS_DEVELOPER_TOKEN     the account's developer token (Google Ads, Admin, API Center)
  GOOGLE_ADS_LOGIN_CUSTOMER_ID   the manager account's id when the ads account sits under one (profile
                                 ads.google_login_customer_id wins)
  GOOGLE_ADS_CUSTOMER_ID         the ads account's id when the profile has no ads.google_customer_id
  GOOGLE_ADS_API_VERSION         default v24. Pinned in one place: v22 was retired around 2026-10-30 and a
                                 report pull that still asked for it simply stopped.
  INBOUND_GOOGLE_UPLOAD          data_manager (default) or ads_api: the path conversions take

Lessons built in, each from a real failure in Ty's own ad accounts:
  * Consent on an upload is the person's own, read from the lead (consent_of). It is never written as
    GRANTED by default; unknown is left out, and a person who declined is not uploaded at all.
  * Every upload sends partialFailure true and reads partialFailureError: a 200 means "received", not
    "every row was accepted".
  * Ads DISAPPROVED and a campaign ENABLED but NOT_ELIGIBLE sat unnoticed for weeks, so both are read daily.
  * Every conversion action was set to upload and nothing ever uploaded, so Maximize Conversions bid blind:
    the watch stage calls spend with no conversion a drought.
  * A refund or a deal that fell through is a RETRACTION on the same order id, never a second conversion.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone

from . import googleapi

BASE = "https://googleads.googleapis.com"
DEFAULT_VERSION = "v24"
US = "2840"                 # geoTargetConstants/2840, the United States
ENGLISH = "1000"            # languageConstants/1000
MATCH_TYPES = ("EXACT", "PHRASE", "BROAD")
NOT_SERVING = ("NOT_ELIGIBLE", "MISCONFIGURED")
SERVING_PROBLEM_REASONS = {
    "BUDGET_CONSTRAINED": "limited by its budget",
    "HAS_ADS_DISAPPROVED": "has disapproved ads",
    "HAS_ADS_LIMITED_BY_POLICY": "has ads limited by policy",
    "MOST_ADS_UNDER_REVIEW": "most of its ads are still under review",
    "NO_AD_GROUP_ADS": "has no ads",
    "NO_KEYWORDS": "has no keywords",
    "BIDDING_STRATEGY_MISCONFIGURED": "its bidding is set up wrong",
    "BIDDING_STRATEGY_LIMITED": "its bidding is limited",
    "BIDDING_STRATEGY_CONSTRAINED": "its bidding is held back",
    "SEARCH_VOLUME_LIMITED": "has too few searches to show",
    "BUDGET_MISCONFIGURED": "its budget is set up wrong",
    "MISSING_CALL_EXTENSION": "is missing its call asset",
}

CLIENT = None          # a fake or a configured Ads client; tests set it, the brain builds one per run


class AdsError(RuntimeError):
    """A call Google Ads refused or could not take. The message says why in plain words."""

    def __init__(self, message: str, status: int = 0, lines: list | None = None):
        super().__init__(message)
        self.status = status
        self.lines = list(lines or [])


def _setting(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def version() -> str:
    v = _setting("GOOGLE_ADS_API_VERSION", DEFAULT_VERSION).lower()
    return v if v.startswith("v") else "v" + v


def customer_id(raw) -> str:
    """Digits only: '123-456-7890' and 'customers/1234567890' both become '1234567890'."""
    return re.sub(r"\D", "", str(raw or "").split("/")[-1] if "customers/" in str(raw or "") else str(raw or ""))


def action_name(cid: str, action) -> str:
    """A conversion action as Google wants it, from an id or a full resource name."""
    a = str(action or "").strip()
    if a.startswith("customers/"):
        return a
    digits = re.sub(r"\D", "", a)
    return "customers/%s/conversionActions/%s" % (customer_id(cid), digits) if digits else ""


def micros(v) -> float:
    try:
        return round(float(v or 0) / 1e6, 2)
    except (TypeError, ValueError):
        return 0.0


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def when_text(when: datetime | None) -> str:
    """Google's date time: 'YYYY-MM-DD HH:MM:SS+00:00'."""
    w = (when or datetime.now(timezone.utc))
    if w.tzinfo is None:
        w = w.replace(tzinfo=timezone.utc)
    return w.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S+00:00")


def norm_email(email: str) -> str:
    """Google's normalization (datamanager.norm_email): trimmed, lower case; for gmail.com and googlemail.com
    the dots and the + part before the @ come out. One rule wherever a hash is built."""
    from . import datamanager
    return datamanager.norm_email(email)


def norm_phone(phone: str) -> str:
    """E.164: '+1' and ten digits for a US number."""
    d = re.sub(r"\D", "", phone or "")
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return "+1" + d if len(d) == 10 else ""


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else ""


def hash_email(email: str) -> str:
    return sha256(norm_email(email))


def hash_phone(phone: str) -> str:
    return sha256(norm_phone(phone))


def consent_of(lead: dict) -> str:
    """The person's own answer on ad data use: GRANTED, DENIED or '' (not recorded). Read from what the form
    or the site's consent banner kept, never assumed (tracking.ad_consent, the one rule). A form's consent to
    calls and texts is a different thing and is not read as ad consent."""
    from . import tracking
    return {"granted": "GRANTED", "denied": "DENIED"}.get(tracking.ad_consent(lead or {}), "")


class Ads:
    """One Google Ads account. ready() says whether everything needed is set; missing() names what is not."""

    def __init__(self, customer: str | None = None, *, developer_token: str | None = None,
                 login_customer: str | None = None, google=None, api_version: str | None = None,
                 profile: dict | None = None):
        ads = ((profile or {}).get("ads") or {})
        self.customer = customer_id(customer if customer is not None else
                                    (ads.get("google_customer_id") or _setting("GOOGLE_ADS_CUSTOMER_ID")))
        self.login = customer_id(login_customer if login_customer is not None else
                                 (ads.get("google_login_customer_id") or _setting("GOOGLE_ADS_LOGIN_CUSTOMER_ID")))
        self.developer_token = developer_token if developer_token is not None else _setting("GOOGLE_ADS_DEVELOPER_TOKEN")
        self.google = google or googleapi.Google()
        self.version = api_version or version()
        self.calls = 0

    def ready(self) -> bool:
        return not self.missing()

    def missing(self) -> list[str]:
        out = list(self.google.missing()) if hasattr(self.google, "missing") else []
        if not self.developer_token:
            out.append("GOOGLE_ADS_DEVELOPER_TOKEN")
        if not self.customer:
            out.append("ads.google_customer_id (or GOOGLE_ADS_CUSTOMER_ID)")
        return out

    def _headers(self) -> dict:
        h = {"developer-token": self.developer_token, "Content-Type": "application/json"}
        if self.login:
            h["login-customer-id"] = self.login
        return h

    def url(self, path: str) -> str:
        return "%s/%s/%s" % (BASE, self.version, path.lstrip("/"))

    def call(self, method: str, path: str, body: dict | None = None):
        """One call; the parsed JSON back. A refusal raises AdsError with Google's own reasons in plain lines."""
        if not self.ready():
            raise AdsError("Google Ads is not connected for the inbound team (missing: %s)" % ", ".join(self.missing()))
        self.calls += 1
        try:
            r = self.google.request(method, self.url(path), headers=self._headers(),
                                    **({"json": body} if body is not None else {}))
        except googleapi.GoogleAuthError as exc:
            raise AdsError(str(exc)) from exc
        except Exception as exc:  # noqa: BLE001  (requests' own errors, a timeout)
            raise AdsError("Google Ads could not be reached (%s)" % str(exc)[:160]) from exc
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400:
            lines = explain(data) or ["HTTP %s: %s" % (r.status_code, (getattr(r, "text", "") or "")[:200])]
            raise AdsError("Google Ads refused the call (HTTP %s): %s" % (r.status_code, "; ".join(lines[:3])),
                           r.status_code, lines)
        return data

    def search(self, query: str) -> list[dict]:
        """A GAQL query through searchStream, every batch's results flattened into one list."""
        data = self.call("POST", "customers/%s/googleAds:searchStream" % self.customer, {"query": " ".join(query.split())})
        batches = data if isinstance(data, list) else [data]
        out: list[dict] = []
        for b in batches:
            if isinstance(b, dict):
                out.extend(b.get("results") or [])
        return out


def client(profile: dict | None = None) -> Ads:
    """The configured client: CLIENT when a test or the brain set one, else a new one for this profile."""
    return CLIENT if CLIENT is not None else Ads(profile=profile)


# ---------------------------------------------------------------------- errors in plain words
def _failures(body) -> list[dict]:
    """Every GoogleAdsFailure error inside an error body, a partialFailureError, or a stream's error list."""
    if isinstance(body, list):
        out = []
        for b in body:
            out += _failures(b)
        return out
    if not isinstance(body, dict):
        return []
    if "error" in body and isinstance(body["error"], dict):
        body = body["error"]
    if "partialFailureError" in body and isinstance(body["partialFailureError"], dict):
        body = body["partialFailureError"]
    errs = []
    for d in body.get("details") or []:
        if isinstance(d, dict):
            errs += [e for e in d.get("errors") or [] if isinstance(e, dict)]
    if not errs and body.get("message"):
        errs = [{"message": body.get("message"), "errorCode": {"status": body.get("status", "")}}]
    return errs


def _path(e: dict) -> str:
    parts = []
    for f in ((e.get("location") or {}).get("fieldPathElements") or []):
        name = f.get("fieldName", "")
        parts.append("%s[%s]" % (name, f["index"]) if "index" in f else name)
    return ".".join(p for p in parts if p)


def explain(body) -> list[str]:
    """One line per error, with the field path: 'conversions[2].gclid: the click id has expired (EXPIRED_EVENT)'."""
    out = []
    for e in _failures(body):
        code = e.get("errorCode") or {}
        kind = ", ".join("%s" % v for v in code.values() if v) if isinstance(code, dict) else str(code)
        path = _path(e)
        out.append("%s%s%s" % ((path + ": ") if path else "", e.get("message") or "no message",
                               (" (%s)" % kind) if kind else ""))
    return out


def failed_indexes(body, field: str) -> dict[int, str]:
    """index -> why, for rows of a partial-failure upload that were refused."""
    out: dict[int, str] = {}
    for e in _failures(body):
        for f in ((e.get("location") or {}).get("fieldPathElements") or []):
            if f.get("fieldName") == field and "index" in f:
                out[int(f["index"])] = e.get("message") or "refused"
                break
    return out


# ---------------------------------------------------------------------- reports
def _day_range(start: str, end: str) -> str:
    for d in (start, end):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d)):
            raise AdsError("a report day must read YYYY-MM-DD (got %r)" % d)
    return "segments.date BETWEEN '%s' AND '%s'" % (start, end)


def campaign_report(ads: Ads, start: str, end: str) -> list[dict]:
    """Spend, clicks, impressions and conversions by day and campaign, for every campaign that ran."""
    q = ("SELECT campaign.id, campaign.name, campaign.status, segments.date, metrics.cost_micros, metrics.clicks, "
         "metrics.impressions, metrics.conversions, metrics.conversions_value FROM campaign WHERE %s"
         % _day_range(start, end))
    out = []
    for r in ads.search(q):
        c, s, m = r.get("campaign") or {}, r.get("segments") or {}, r.get("metrics") or {}
        out.append({"day": s.get("date", ""), "campaign_id": str(c.get("id", "")), "campaign": c.get("name", ""),
                    "status": c.get("status", ""), "cost": micros(m.get("costMicros")),
                    "clicks": int(_num(m.get("clicks"))), "impressions": int(_num(m.get("impressions"))),
                    "conversions": round(_num(m.get("conversions")), 2), "value": round(_num(m.get("conversionsValue")), 2)})
    return out


def totals(rows: list[dict]) -> dict:
    t = {"cost": 0.0, "clicks": 0, "impressions": 0, "conversions": 0.0, "value": 0.0}
    for r in rows:
        for k in t:
            t[k] += r.get(k) or 0
    t = {k: round(v, 2) if isinstance(v, float) else v for k, v in t.items()}
    t["cpl"] = round(t["cost"] / t["conversions"], 2) if t["conversions"] else None
    return t


def by_day(rows: list[dict]) -> dict[str, dict]:
    days: dict[str, list] = {}
    for r in rows:
        days.setdefault(r["day"], []).append(r)
    return {d: dict(totals(rs), campaigns=[{"id": r["campaign_id"], "name": r["campaign"], "spend": r["cost"],
                                           "clicks": r["clicks"], "conversions": r["conversions"]} for r in rs])
            for d, rs in sorted(days.items())}


def search_terms(ads: Ads, start: str, end: str) -> list[dict]:
    """What people typed before an ad showed, with what each search term cost."""
    q = ("SELECT search_term_view.search_term, search_term_view.status, campaign.id, campaign.name, ad_group.name, "
         "metrics.cost_micros, metrics.clicks, metrics.impressions, metrics.conversions FROM search_term_view WHERE %s"
         % _day_range(start, end))
    merged: dict[tuple, dict] = {}
    for r in ads.search(q):
        v, c, g, m = r.get("searchTermView") or {}, r.get("campaign") or {}, r.get("adGroup") or {}, r.get("metrics") or {}
        key = (str(c.get("id", "")), (v.get("searchTerm") or "").lower())
        row = merged.setdefault(key, {"term": v.get("searchTerm", ""), "status": v.get("status", ""),
                                      "campaign_id": key[0], "campaign": c.get("name", ""), "ad_group": g.get("name", ""),
                                      "cost": 0.0, "clicks": 0, "impressions": 0, "conversions": 0.0})
        row["cost"] = round(row["cost"] + micros(m.get("costMicros")), 2)
        row["clicks"] += int(_num(m.get("clicks")))
        row["impressions"] += int(_num(m.get("impressions")))
        row["conversions"] = round(row["conversions"] + _num(m.get("conversions")), 2)
    return sorted(merged.values(), key=lambda d: -d["cost"])


def existing_negatives(ads: Ads) -> dict[str, set]:
    """campaign id -> {(text lower, match type)} of the negatives it already carries."""
    q = ("SELECT campaign.id, campaign_criterion.keyword.text, campaign_criterion.keyword.match_type FROM "
         "campaign_criterion WHERE campaign_criterion.negative = TRUE AND campaign_criterion.type = 'KEYWORD'")
    out: dict[str, set] = {}
    for r in ads.search(q):
        c, k = r.get("campaign") or {}, ((r.get("campaignCriterion") or {}).get("keyword") or {})
        out.setdefault(str(c.get("id", "")), set()).add(((k.get("text") or "").lower(), k.get("matchType", "")))
    return out


def positive_keywords(ads: Ads) -> dict[str, list]:
    """campaign id -> the keywords its live ad groups bid on (lower case)."""
    q = ("SELECT campaign.id, ad_group_criterion.keyword.text FROM ad_group_criterion WHERE "
         "ad_group_criterion.type = 'KEYWORD' AND ad_group_criterion.negative = FALSE AND "
         "ad_group_criterion.status != 'REMOVED'")
    out: dict[str, list] = {}
    for r in ads.search(q):
        c, k = r.get("campaign") or {}, ((r.get("adGroupCriterion") or {}).get("keyword") or {})
        out.setdefault(str(c.get("id", "")), []).append((k.get("text") or "").lower())
    return out


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def blocks(negative: str, match_type: str, query: str) -> bool:
    """Would this negative stop this search (or this keyword)? Broad: every word, any order. Phrase: the words
    in order. Exact: the same words."""
    n, q = _words(negative), _words(query)
    if not n:
        return False
    mt = (match_type or "BROAD").upper()
    if mt == "EXACT":
        return n == q
    if mt == "PHRASE":
        return any(q[i:i + len(n)] == n for i in range(len(q) - len(n) + 1))
    return set(n) <= set(q)


def match_for(negative: str, term: str) -> str:
    """The match type a suggested negative is added as: a word or phrase from the negative list is broad (one
    word) or phrase (several); a whole search term with no list word is exact, so it blocks only itself."""
    if (negative or "").strip().lower() == (term or "").strip().lower() and len(_words(term)) > 1:
        return "EXACT"
    return "BROAD" if len(_words(negative)) == 1 else "PHRASE"


def ads_policy(ads: Ads) -> list[dict]:
    """Every ad that is not removed, with its review: approval, review status and the policy topics."""
    q = ("SELECT ad_group_ad.ad.id, ad_group_ad.ad.name, ad_group_ad.status, ad_group_ad.policy_summary.approval_status, "
         "ad_group_ad.policy_summary.review_status, ad_group_ad.policy_summary.policy_topic_entries, ad_group.name, "
         "ad_group.status, campaign.id, campaign.name, campaign.status FROM ad_group_ad WHERE "
         "ad_group_ad.status != 'REMOVED'")
    out = []
    for r in ads.search(q):
        a, g, c = r.get("adGroupAd") or {}, r.get("adGroup") or {}, r.get("campaign") or {}
        ps = a.get("policySummary") or {}
        topics = [t.get("topic", "") for t in ps.get("policyTopicEntries") or [] if isinstance(t, dict) and t.get("topic")]
        out.append({"ad_id": str((a.get("ad") or {}).get("id", "")), "ad": (a.get("ad") or {}).get("name", ""),
                    "status": a.get("status", ""), "approval": ps.get("approvalStatus", ""),
                    "review": ps.get("reviewStatus", ""), "topics": topics, "ad_group": g.get("name", ""),
                    "ad_group_status": g.get("status", ""), "campaign_id": str(c.get("id", "")),
                    "campaign": c.get("name", ""), "campaign_status": c.get("status", "")})
    return out


def disapproved(rows: list[dict], limited: bool = False) -> list[dict]:
    """Ads Google refused (and, with limited, the ones it shows only in part) in campaigns that are on."""
    want = {"DISAPPROVED"} | ({"APPROVED_LIMITED", "AREA_OF_INTEREST_ONLY"} if limited else set())
    return [r for r in rows if r.get("approval") in want and r.get("status") == "ENABLED"
            and r.get("campaign_status") == "ENABLED"]


def campaign_health(ads: Ads) -> list[dict]:
    """Every campaign that is switched on, with Google's own word on whether it serves and why not."""
    q = ("SELECT campaign.id, campaign.name, campaign.status, campaign.serving_status, campaign.primary_status, "
         "campaign.primary_status_reasons, campaign_budget.amount_micros FROM campaign WHERE campaign.status = 'ENABLED'")
    out = []
    for r in ads.search(q):
        c, b = r.get("campaign") or {}, r.get("campaignBudget") or {}
        out.append({"campaign_id": str(c.get("id", "")), "campaign": c.get("name", ""), "status": c.get("status", ""),
                    "serving_status": c.get("servingStatus", ""), "primary_status": c.get("primaryStatus", ""),
                    "reasons": list(c.get("primaryStatusReasons") or []), "daily_budget": micros(b.get("amountMicros"))})
    return out


def serving_problems(rows: list[dict]) -> list[str]:
    """Plain lines for campaigns that are on but not serving, or held back by their budget."""
    out = []
    for r in rows:
        why = [SERVING_PROBLEM_REASONS[x] for x in r.get("reasons") or [] if x in SERVING_PROBLEM_REASONS]
        if r.get("primary_status") in NOT_SERVING or r.get("serving_status") in ("SUSPENDED", "ENDED"):
            out.append("Google campaign %s is switched on but not serving (%s%s)" % (
                r["campaign"], (r.get("primary_status") or r.get("serving_status") or "").lower().replace("_", " "),
                ("; " + ", ".join(why)) if why else ""))
        elif "BUDGET_CONSTRAINED" in (r.get("reasons") or []):
            out.append("Google campaign %s is limited by its budget ($%.0f a day)" % (r["campaign"], r.get("daily_budget") or 0))
    return out


def keyword_ideas(ads: Ads, seeds: list[str], geo_ids=(US,), language_id: str = ENGLISH, limit: int = 300) -> list[dict]:
    """Keyword Planner ideas for seed phrases: monthly searches, competition and the top-of-page bid range.
    Needs a developer token with Basic or Standard access; a test account's token gets nothing back."""
    seeds = [s for s in dict.fromkeys(x.strip().lower() for x in seeds if x and x.strip())][:20]
    if not seeds:
        return []
    body = {"language": "languageConstants/%s" % language_id,
            "geoTargetConstants": ["geoTargetConstants/%s" % re.sub(r"\D", "", str(g)) for g in geo_ids if str(g).strip()],
            "keywordPlanNetwork": "GOOGLE_SEARCH", "includeAdultKeywords": False, "keywordSeed": {"keywords": seeds}}
    out, token, pages = [], "", 0
    while pages < 5 and len(out) < limit:
        data = ads.call("POST", "customers/%s:generateKeywordIdeas" % ads.customer, dict(body, **({"pageToken": token} if token else {})))
        for r in data.get("results") or []:
            m = r.get("keywordIdeaMetrics") or {}
            out.append({"keyword": (r.get("text") or "").lower(), "avg_monthly_searches": int(_num(m.get("avgMonthlySearches"))),
                        "competition": m.get("competition", ""), "competition_index": int(_num(m.get("competitionIndex"))),
                        "low_bid": micros(m.get("lowTopOfPageBidMicros")), "high_bid": micros(m.get("highTopOfPageBidMicros"))})
        token = data.get("nextPageToken") or ""
        pages += 1
        if not token:
            break
    return out[:limit]


def geo_suggest(ads: Ads, names: list[str], country: str = "US") -> list[dict]:
    """Google's location ids for place names ('Knoxville, TN'), for keyword ideas and campaign targeting."""
    data = ads.call("POST", "geoTargetConstants:suggest",
                    {"locale": "en", "countryCode": country, "locationNames": {"names": [n for n in names if n][:25]}})
    out = []
    for r in data.get("geoTargetConstantSuggestions") or []:
        g = r.get("geoTargetConstant") or {}
        out.append({"id": str(g.get("id", "")), "name": g.get("name", ""), "type": g.get("targetType", ""),
                    "canonical": g.get("canonicalName", ""), "searched": r.get("searchTerm", "")})
    return out


def health(ads: Ads) -> dict:
    """A cheap call that proves the sign-in and the developer token work: the accounts this login can reach."""
    try:
        data = ads.call("GET", "customers:listAccessibleCustomers")
    except AdsError as exc:
        return {"ok": False, "why": str(exc), "customers": []}
    names = [customer_id(x) for x in data.get("resourceNames") or []]
    ok = not ads.customer or ads.customer in names or bool(ads.login)
    return {"ok": ok, "customers": names,
            "why": "" if ok else "this sign-in cannot reach account %s (it reaches %s)" % (ads.customer, ", ".join(names) or "none")}


# ---------------------------------------------------------------------- uploads and changes (a release only)
def click_conversion(action: str, when: datetime | None, *, value: float | None = None, currency: str = "USD",
                     order_id: str = "", gclid: str = "", gbraid: str = "", wbraid: str = "", email: str = "",
                     phone: str = "", hashed_email: str = "", hashed_phone: str = "", consent: str = "") -> dict:
    """One ClickConversion. The strongest click id wins (gclid, then gbraid, then wbraid); with none, the
    hashed email and phone (enhanced conversions for leads). consent is the person's own answer: GRANTED or
    DENIED goes in as adUserData, '' is left out so Google applies its own default. Never assumed."""
    c: dict = {"conversionAction": action, "conversionDateTime": when_text(when)}
    if value:
        c["conversionValue"] = round(float(value), 2)
        c["currencyCode"] = currency or "USD"
    if order_id:
        c["orderId"] = str(order_id)[:64]
    if gclid:
        c["gclid"] = gclid
    elif gbraid:
        c["gbraid"] = gbraid
    elif wbraid:
        c["wbraid"] = wbraid
    ids = []
    he = hashed_email or hash_email(email)
    hp = hashed_phone or hash_phone(phone)
    if he:
        ids.append({"hashedEmail": he})
    if hp:
        ids.append({"hashedPhoneNumber": hp})
    if ids:
        # Alone they match the lead (enhanced conversions for leads); beside a click id they lift the match rate.
        c["userIdentifiers"] = ids
    if consent in ("GRANTED", "DENIED"):
        c["consent"] = {"adUserData": consent}
    return c


def _upload(ads: Ads, path: str, field: str, rows: list[dict], validate_only: bool) -> dict:
    if not rows:
        return {"sent": 0, "accepted": 0, "rejected": [], "lines": []}
    body = {field: rows, "partialFailure": True, "validateOnly": bool(validate_only)}
    data = ads.call("POST", path, body)
    bad = failed_indexes(data, field)
    lines = explain(data) if data.get("partialFailureError") else []
    return {"sent": len(rows), "accepted": len(rows) - len(bad), "rejected": [{"index": i, "why": w} for i, w in sorted(bad.items())],
            "lines": lines, "job_id": data.get("jobId")}


def upload_click_conversions(ads: Ads, conversions: list[dict], validate_only: bool = False) -> dict:
    """Offline click conversions, partialFailure true; the refused rows come back with why."""
    return _upload(ads, "customers/%s:uploadClickConversions" % ads.customer, "conversions", conversions, validate_only)


UPLOAD_MODES = ("data_manager", "ads_api")


def upload_mode(setting: str = "") -> str:
    """The path conversions take: the stage's own google_upload setting, else INBOUND_GOOGLE_UPLOAD, else
    data_manager. An unknown word falls back to data_manager (the path every account can use)."""
    for raw in (setting, _setting("INBOUND_GOOGLE_UPLOAD")):
        w = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
        if w in UPLOAD_MODES:
            return w
    return "data_manager"


def upload_missing(ads: "Ads", mode: str = "", dm=None) -> list[str]:
    """What stops a conversion upload on this path. Data Manager needs the ads account id and the sign-in
    (no developer token); the Google Ads API path needs the developer token as well."""
    if upload_mode(mode) == "ads_api":
        return list(ads.missing())
    out = []
    if dm is None:
        from . import datamanager
        try:
            dm = datamanager.client(getattr(ads, "google", None))
        except Exception:  # noqa: BLE001  (a client that cannot be built reads as not connected)
            dm = None
    if dm is not None and hasattr(dm, "missing"):
        out += [m for m in dm.missing() if m not in out]
    elif dm is None:
        out.append("the inbound Google sign-in (INBOUND_GOOGLE_*)")
    if not getattr(ads, "customer", ""):
        out.append("ads.google_customer_id (or GOOGLE_ADS_CUSTOMER_ID)")
    return out


def _when_of(raw) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    try:
        w = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return w if w.tzinfo else w.replace(tzinfo=timezone.utc)


def _consent_word(item: dict) -> str:
    c = str(item.get("consent") or "").strip().lower()
    return c if c in ("granted", "denied") else ""


def upload_conversions(items: list[dict], *, mode: str = "", ads: "Ads | None" = None, dm=None,
                       validate_only: bool = False, profile: dict | None = None) -> dict:
    """Send staged Google conversion items (agents/autopilot/inbound_ads.conversion_item) on the configured
    path. Data Manager: one request per conversion action, the action id as productDestinationId, the ads
    account as the operatingAccount, the manager as the loginAccount, eventSource PHONE for a call lead and
    WEB otherwise, the order id as transactionId, consent only when the person's own answer is known.
    Returns {"mode", "sent", "accepted", "rejected": [{"index", "why"}], "requests": [{"request_id",
    "action", "indexes", "warnings"}], "request_id", "lines", "error", "reason"}. A request Google refused
    whole is reported on each of its items and the other actions still go."""
    items = [it for it in (items or []) if isinstance(it, dict)]
    path = upload_mode(mode)
    out = {"mode": path, "sent": 0, "accepted": 0, "rejected": [], "requests": [], "request_id": "", "lines": [],
           "error": "", "reason": ""}
    if not items:
        return out
    ads = ads or client(profile)
    if path == "ads_api":
        rows, index = [], []
        for i, it in enumerate(items):
            rows.append(click_conversion(
                action_name(it.get("customer_id") or ads.customer, it.get("conversion_action")), _when_of(it.get("when")),
                value=it.get("value"), currency=it.get("currency") or "USD", order_id=it.get("order_id") or "",
                gclid=it.get("gclid") or "", gbraid=it.get("gbraid") or "", wbraid=it.get("wbraid") or "",
                hashed_email=it.get("hashed_email") or "", hashed_phone=it.get("hashed_phone") or "",
                consent=_consent_word(it).upper()))
            index.append(i)
        try:
            res = upload_click_conversions(ads, rows, validate_only=validate_only)
        except AdsError as exc:
            out.update(sent=len(rows), error=str(exc), lines=list(exc.lines),
                       rejected=[{"index": i, "why": str(exc)} for i in index])
            return out
        out.update(sent=res["sent"], accepted=res["accepted"], lines=res.get("lines") or [],
                   rejected=[{"index": index[r["index"]], "why": r["why"]} for r in res.get("rejected") or []
                             if 0 <= r["index"] < len(index)])
        return out

    from . import datamanager
    dmc = dm or datamanager.client(getattr(ads, "google", None))
    groups: dict[tuple, list[int]] = {}
    for i, it in enumerate(items):
        key = (customer_id(it.get("customer_id") or ads.customer),
               re.sub(r"\D", "", str(it.get("conversion_action") or "").rstrip("/").split("/")[-1]),
               customer_id(it.get("login_customer_id") or getattr(ads, "login", "")))
        groups.setdefault(key, []).append(i)
    for (cid, act, login), idx in groups.items():
        try:
            dest = datamanager.destination(cid, act, login)
            events = []
            for i in idx:
                it = items[i]
                events.append(datamanager.event(
                    transaction_id=it.get("order_id") or it.get("key") or "", when=it.get("when"),
                    value=it.get("value"), currency=it.get("currency") or "USD", gclid=it.get("gclid") or "",
                    gbraid=it.get("gbraid") or "", wbraid=it.get("wbraid") or "",
                    hashed_email=it.get("hashed_email") or "", hashed_phone=it.get("hashed_phone") or "",
                    source=it.get("source") or "WEB", consent=_consent_word(it)))
            res = datamanager.ingest(events, [dest], validate_only=validate_only, client=dmc)
        except datamanager.DataManagerError as exc:
            out["sent"] += len(idx)
            out["rejected"] += [{"index": i, "why": str(exc)} for i in idx]
            out["lines"] += list(exc.lines) or [str(exc)]
            out["error"] = str(exc)
            out["reason"] = exc.reason or out["reason"]
            continue
        out["sent"] += len(idx)
        out["accepted"] += len(idx)
        out["requests"].append({"request_id": res.get("request_id") or "", "action": act, "indexes": list(idx),
                                "warnings": res.get("warnings") or []})
        out["lines"] += res.get("warnings") or []
    out["request_id"] = next((r["request_id"] for r in out["requests"] if r["request_id"]), "")
    return out


def retraction(action: str, order_id: str, when: datetime | None = None) -> dict:
    """Take back a conversion sent earlier (a deal that fell through), on the same order id."""
    return {"conversionAction": action, "adjustmentType": "RETRACTION", "adjustmentDateTime": when_text(when),
            "orderId": str(order_id)}


def upload_adjustments(ads: Ads, adjustments: list[dict], validate_only: bool = False) -> dict:
    return _upload(ads, "customers/%s:uploadConversionAdjustments" % ads.customer, "conversionAdjustments",
                   adjustments, validate_only)


def add_negatives(ads: Ads, negatives: list[dict], validate_only: bool = False) -> dict:
    """Campaign negative keywords: each {campaign_id, text, match_type}. Only ever called by a release."""
    ops = []
    for n in negatives:
        mt = str(n.get("match_type") or "PHRASE").upper()
        if mt not in MATCH_TYPES or not str(n.get("text") or "").strip() or not str(n.get("campaign_id") or "").strip():
            continue
        ops.append({"create": {"campaign": "customers/%s/campaigns/%s" % (ads.customer, re.sub(r"\D", "", str(n["campaign_id"]))),
                               "negative": True, "keyword": {"text": str(n["text"]).strip(), "matchType": mt}}})
    if not ops:
        return {"sent": 0, "accepted": 0, "rejected": [], "lines": []}
    data = ads.call("POST", "customers/%s/campaignCriteria:mutate" % ads.customer,
                    {"operations": ops, "partialFailure": True, "validateOnly": bool(validate_only)})
    bad = failed_indexes(data, "operations")
    return {"sent": len(ops), "accepted": len(ops) - len(bad), "rejected": [{"index": i, "why": w} for i, w in sorted(bad.items())],
            "lines": explain(data) if data.get("partialFailureError") else [],
            "results": [r.get("resourceName", "") for r in data.get("results") or [] if isinstance(r, dict)]}


def summary_line(t: dict) -> str:
    cpl = (" at $%.0f a lead" % t["cpl"]) if t.get("cpl") else ""
    return "$%s, %d clicks, %s conversion%s%s" % ("{:,.2f}".format(t.get("cost") or 0), t.get("clicks") or 0,
                                                 ("%g" % (t.get("conversions") or 0)),
                                                 "" if (t.get("conversions") or 0) == 1 else "s", cpl)


def dump(obj) -> str:
    return json.dumps(obj, indent=1, default=str)
