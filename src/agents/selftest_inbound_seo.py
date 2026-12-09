"""Scout's local SEO wiring (the inbound team): the Business Profile client (inbound/gbp.py), the seven stage
kinds and the three releases (autopilot/inbound_seo.py) and the eight workflows, driven end to end through
fakes. Zero network: SerpApi, Google, the website, the model and DataSift are stand-ins.

Its own database, run folder, inbound history and environment, set before anything touches them and put
back after, so a run on its own never writes the real agents.db. Every business, person, street and number
here is invented; the phones sit on the 555 and the never-assigned 000 exchanges.
"""
from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from . import config

NOW = datetime(2026, 12, 4, 15, 40, tzinfo=timezone.utc)      # Friday 10:40am Eastern
CENTER = (35.9606, -83.9207)
DAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")
ENV = ("INBOUND_DATA_DIR", "AGENTS_DATA_DIR", "INBOUND_PROFILE_JSON", "INBOUND_PROFILE", "INBOUND_GSC_SITE",
       "INBOUND_DRAFTS", "INBOUND_SERPAPI_DAILY", "INBOUND_DAILY_USD", "SERPAPI_USD", "PAGESPEED_API_KEY")
STAGES = {"rankgrid": "inbound_rank_grid", "reviewwatch": "inbound_review_watch", "reviewasks": "inbound_review_asks",
          "gbpposts": "inbound_gbp_posts", "sitehealth": "inbound_site_health", "citations": "inbound_citations",
          "gscreport": "inbound_search_console"}


# ---------------------------------------------------------------------- fakes
class Resp:
    def __init__(self, status=200, body=None, text=None, ctype="application/json", url=""):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")
        self.headers = {"content-type": ctype}
        self.url = url
        self.history = []

    def json(self):
        return self._body if self._body is not None else json.loads(self.text or "null")


def _row(pos, name, pid, typ, types, rating, reviews, site, phone=""):
    return {"position": pos, "title": name, "place_id": pid, "type": typ, "types": types, "rating": rating,
            "reviews": reviews, "website": site, "phone": phone}


LEADERS = [("Sample Home Buyers", "pid-a", "Property investment company", ["Property investment company", "Real estate consultant"],
            4.9, 57, "https://samplehomes.example.org"),
           ("Demo House Offers", "pid-b", "Real estate consultant", ["Real estate consultant"], 4.7, 33,
            "https://demooffers.example.org"),
           ("Invented Cash Homes", "pid-c", "Property investment company", ["Property investment company"], 4.5, 12,
            "https://inventedcash.example.org"),
           ("Placeholder Realty", "pid-d", "Real estate agency", ["Real estate agency"], 4.2, 140,
            "https://placeholderrealty.example.org"),
           ("Nowhere Property Group", "pid-e", "Property management company", ["Property management company"], 4.0, 8, "")]
US = ("Example Home Buyers", "pid-us", "Real estate consultant", ["Real estate consultant"], 4.6, 31, "https://www.example.com",
      "(865) 555-0100")


class FakeSerp:
    usd = 0.01

    def __init__(self):
        self.on_search = None
        self.paid = 0
        self.cached = 0
        self.calls = []

    def ready(self):
        return True

    def _pay(self, engine, what):
        if self.on_search:
            self.on_search(engine, self.usd)          # may raise SearchBudget: nothing is paid
        self.paid += 1
        self.calls.append(what)

    def maps(self, q, lat, lng, zoom=13, start=0, **kw):
        from inbound import geo
        self._pay("google_maps", ("maps", q))
        d = geo.haversine_mi(lat, lng, CENTER[0], CENTER[1])
        rank = 2 if d < 1.2 else (6 if d < 2.5 else None)
        rows = [_row(0, *x) for x in LEADERS]
        if rank:
            rows.insert(rank - 1, _row(0, *US))
        for i, r in enumerate(rows, 1):
            r["position"] = i
        return {"local_results": rows}

    def place(self, place_id, **kw):
        self._pay("google_maps", ("place", place_id))
        return {"place_results": {"title": US[0], "place_id": "pid-us", "type": ["Real estate consultant"], "rating": 4.6,
                                  "reviews": 31, "phone": US[7], "website": US[6], "address": "Knoxville, TN",
                                  "operating_hours": {"monday": "9 AM to 6 PM", "tuesday": "9 AM to 6 PM"}}}

    def reviews(self, data_id="", place_id="", sort_by="newestFirst", next_page_token="", **kw):
        self._pay("google_maps_reviews", ("reviews", place_id))
        return {"place_info": {"title": US[0], "rating": 4.6, "reviews": 31},
                "reviews": [{"review_id": "r1", "rating": 5, "snippet": "They were fair and on time.",
                             "iso_date": "2026-12-02T15:00:00Z", "user": {"name": "Robin Sample"}},
                            {"review_id": "r2", "rating": 1, "snippet": "Nobody called me back.",
                             "iso_date": "2026-12-03T16:00:00Z", "user": {"name": "Casey Demo"}},
                            {"review_id": "r3", "rating": 4, "snippet": "Good.", "iso_date": "2026-11-25T10:00:00Z",
                             "user": {"name": "Jo Example"}, "response": {"snippet": "Thank you, Jo."}}]}

    def google(self, q, location="", num=10, **kw):
        self._pay("google", ("google", q))
        if "yelp.com" in q:
            return {"organic_results": [{"title": "Example Home Buyers - Yelp", "link": "https://www.yelp.com/biz/example-home-buyers",
                                         "snippet": "Call (865) 555-0100 for a cash offer."}]}
        if "facebook.com" in q:
            return {"organic_results": [{"title": "Example Home Buyers | Facebook", "link": "https://www.facebook.com/examplehomes",
                                         "snippet": "Reach us at (865) 555-0199."}]}
        if q.startswith('"865-555-0100"'):
            return {"organic_results": [{"title": "Old Name House Co - Directory", "link": "https://dir.example.net/old-name",
                                         "snippet": "(865) 555-0100"}]}
        return {"organic_results": []}


LOCATION = {"name": "locations/123", "title": "Example Home Buyers Knoxville Cash Offers",
            "phoneNumbers": {"primaryPhone": "(865) 555-0100"},
            "categories": {"primaryCategory": {"displayName": "Foreclosure service"},
                           "additionalCategories": [{"displayName": "Real estate consultant"}]},
            "storefrontAddress": {"addressLines": ["100 Example St"], "locality": "Knoxville"},
            "websiteUri": "https://www.example.com/",
            "regularHours": {"periods": [{"openDay": d, "openTime": {}, "closeDay": d, "closeTime": {"hours": 24}} for d in DAYS]},
            "serviceArea": {"businessType": "CUSTOMER_AND_BUSINESS_LOCATION", "places": {"placeInfos": [{"placeName": "Knoxville"}]}},
            "profile": {"description": "We buy houses in Knox County. Call 865-555-0100 for an offer."},
            "metadata": {"placeId": "pid-us", "hasGoogleUpdated": True}, "serviceItems": [], "openInfo": {"status": "OPEN"}}
GBP_REVIEWS = {"averageRating": 4.4, "totalReviewCount": 12, "reviews": [
    {"name": "accounts/456/locations/123/reviews/g1", "reviewId": "g1", "reviewer": {"displayName": "Pat Sample"},
     "starRating": "FIVE", "comment": "Quick and fair, they did what they said.", "createTime": "2026-12-03T14:00:00Z"},
    {"name": "accounts/456/locations/123/reviews/g2", "reviewId": "g2", "reviewer": {"displayName": "Lee Demo"},
     "starRating": "TWO", "comment": "Slow to call me back.", "createTime": "2026-12-03T18:00:00Z"},
    {"name": "accounts/456/locations/123/reviews/g3", "reviewId": "g3", "reviewer": {"displayName": "Jo Example"},
     "starRating": "FOUR", "comment": "Good.", "createTime": "2026-11-20T12:00:00Z", "reviewReply": {"comment": "Thank you, Jo."}}]}
PERF = {"multiDailyMetricTimeSeries": [{"dailyMetricTimeSeries": [
    {"dailyMetric": "CALL_CLICKS", "timeSeries": {"datedValues": [{"date": {"year": 2026, "month": 11, "day": 20}, "value": "3"},
                                                                  {"date": {"year": 2026, "month": 11, "day": 21}}]}},
    {"dailyMetric": "WEBSITE_CLICKS", "timeSeries": {"datedValues": [{"date": {"year": 2026, "month": 11, "day": 20}, "value": "7"}]}},
    {"dailyMetric": "BUSINESS_IMPRESSIONS_MOBILE_MAPS", "timeSeries": {"datedValues": [{"date": {"year": 2026, "month": 11, "day": 20}, "value": "120"}]}},
    {"dailyMetric": "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH", "timeSeries": {"datedValues": [{"date": {"year": 2026, "month": 11, "day": 22}, "value": "30"}]}}]}]}
KEYWORDS = {"searchKeywordsCounts": [{"searchKeyword": "cash home buyers", "insightsValue": {"threshold": "15"}},
                                     {"searchKeyword": "we buy houses", "insightsValue": {"value": "41"}}]}
GSC_NOW = [{"keys": ["we buy houses knoxville"], "clicks": 12, "impressions": 400, "ctr": 0.03, "position": 9.4},
           {"keys": ["sell my house fast maryville"], "clicks": 3, "impressions": 150, "ctr": 0.02, "position": 14.2},
           {"keys": ["cash for houses near me"], "clicks": 5, "impressions": 90, "ctr": 0.055, "position": 6.1}]
GSC_BEFORE = [{"keys": ["we buy houses knoxville"], "clicks": 7, "impressions": 300, "ctr": 0.023, "position": 11.0},
              {"keys": ["sell my house fast maryville"], "clicks": 6, "impressions": 120, "ctr": 0.05, "position": 12.0}]
GSC_PAGES = [{"keys": ["we buy houses knoxville", "https://www.example.com/"], "clicks": 8, "impressions": 300, "position": 9.0},
             {"keys": ["we buy houses knoxville", "https://www.example.com/sell"], "clicks": 4, "impressions": 100, "position": 10.6}]


class FakeGoogle:
    def __init__(self, ready=True, deny=False):
        self._ready, self.deny = ready, deny
        self.calls = []
        self._query_calls = 0

    def ready(self):
        return self._ready

    def missing(self):
        return [] if self._ready else ["INBOUND_GOOGLE_CLIENT_ID", "INBOUND_GOOGLE_CLIENT_SECRET", "INBOUND_GOOGLE_REFRESH_TOKEN"]

    def request(self, method, url, *, params=None, json=None, retries=3, **kw):
        from inbound import gbp
        self.calls.append((method, url, params, json))
        if self.deny:
            return Resp(403, {"error": {"code": 403, "message": "The caller does not have permission", "status": "PERMISSION_DENIED"}})
        if "searchconsole" in url:
            dims = (json or {}).get("dimensions") or []
            if dims == ["query", "page"]:
                return Resp(200, {"rows": GSC_PAGES})
            self._query_calls += 1
            return Resp(200, {"rows": GSC_NOW if self._query_calls % 2 == 1 else GSC_BEFORE})
        if url == gbp.ACCOUNTS_URL:
            return Resp(200, {"accounts": [{"name": "accounts/456", "accountName": "Example Home Buyers"}]})
        if url == gbp.INFO + "locations/123":
            return Resp(200, LOCATION)
        if url.endswith(":fetchMultiDailyMetricsTimeSeries"):
            return Resp(200, PERF)
        if "searchkeywords" in url:
            return Resp(200, KEYWORDS)
        if url.endswith("/reviews") and method == "GET":
            return Resp(200, GBP_REVIEWS)
        if url.endswith("/reply") and method == "PUT":
            return Resp(200, {"comment": (json or {}).get("comment"), "reviewReplyState": "PENDING"})
        if "/reviews/" in url and method == "GET":
            return Resp(200, {"name": url.split("/v4/")[-1], "reviewId": url.rsplit("/", 1)[-1]})
        if url.endswith("/localPosts") and method == "GET":
            return Resp(200, {"localPosts": [{"name": "accounts/456/locations/123/localPosts/p0", "createTime": "2026-11-14T15:00:00Z"}]})
        if url.endswith("/localPosts") and method == "POST":
            return Resp(200, {"name": "accounts/456/locations/123/localPosts/p1", "state": "LIVE",
                              "searchUrl": "https://local.google.com/place?id=example"})
        return Resp(404, {"error": {"code": 404, "message": "Requested entity was not found.", "status": "NOT_FOUND"}})


class RaisingGoogle:
    """A sign-in Google refuses: the token call itself fails."""

    def ready(self):
        return True

    def missing(self):
        return []

    def request(self, *a, **kw):
        from inbound import googleapi
        raise googleapi.GoogleAuthError("Google refused the sign-in (HTTP 400): invalid_grant")


def page(title, desc, h1, links=(), img_no_alt=False, jsonld=None):
    parts = ["<html lang='en'><head><title>%s</title><meta name='viewport' content='width=device-width'>" % title]
    if desc:
        parts.append("<meta name='description' content='%s'>" % desc)
    if jsonld:
        parts.append("<script type='application/ld+json'>%s</script>" % json.dumps(jsonld))
    parts.append("</head><body>")
    if h1:
        parts.append("<h1>%s</h1>" % h1)
    parts.append("<p>We buy houses as they are across Knox and Blount counties. Call (865) 555-0100.</p>")
    parts.append("<a href='tel:8655550100'>Call us</a>")
    parts += ["<a href='%s'>more</a>" % x for x in links]
    if img_no_alt:
        parts.append("<img src='/front.jpg'>")
    parts.append("</body></html>")
    return "".join(parts)


HOME_LD = {"@context": "https://schema.org", "@type": "LocalBusiness", "name": "Example Home Buyers",
           "telephone": "+1-865-555-0100", "url": "https://www.example.com/", "aggregateRating": {"ratingValue": 5}}
SITE_V1 = {"/": page("Example Home Buyers | We buy houses in Knoxville", "A local company that buys houses as-is in Knox and Blount counties.",
                     "We buy houses in Knox County", ["/sell", "/about"], jsonld=HOME_LD),
           "/sell": page("Sell your house as-is in Knoxville, Tennessee", "", "Sell as-is", ["/"]),
           "/about": page("About Example Home Buyers in Knoxville", "Who we are and how we work.", "About us", ["/"], img_no_alt=True)}
SITE_V2 = dict(SITE_V1, **{"/": page("Example Home Buyers | We buy houses in Knoxville",
                                     "A local company that buys houses as-is in Knox and Blount counties.",
                                     "We buy houses in Knox County", ["/sell", "/about", "/faq"], jsonld=HOME_LD),
                           "/about": page("About Example Home Buyers in Knoxville", "Who we are and how we work.", "About us", ["/"]),
                           "/faq": page("Questions about selling to Example Home Buyers", "Answers to common questions.", "", ["/"])})


def ps_body(perf):
    return {"lighthouseResult": {"categories": {"performance": {"score": perf / 100.0}, "seo": {"score": 0.92},
                                                "accessibility": {"score": 0.88}},
                                 "audits": {"largest-contentful-paint": {"displayValue": "3.1 s"}}},
            "loadingExperience": {"metrics": {"LARGEST_CONTENTFUL_PAINT_MS": {"percentile": 3100}}}}


class FakeHTTP:
    def __init__(self, pages, perf=62):
        self.headers = {}
        self.pages, self.perf = pages, perf
        self.calls = []

    def get(self, url, timeout=None, allow_redirects=True, params=None, **kw):
        self.calls.append(url)
        if url.startswith("https://www.googleapis.com/pagespeedonline"):
            return Resp(200, ps_body(self.perf))
        path = urlparse(url).path or "/"
        if path == "/robots.txt":
            return Resp(200, text="User-agent: *\nAllow: /\n", ctype="text/plain", url=url)
        if path == "/sitemap.xml":
            locs = "".join("<url><loc>https://www.example.com%s</loc></url>" % p for p in self.pages)
            return Resp(200, text="<urlset>%s</urlset>" % locs, ctype="application/xml", url=url)
        if path in self.pages:
            return Resp(200, text=self.pages[path], ctype="text/html; charset=utf-8", url=url)
        return Resp(404, text="<html><body>Not found</body></html>", ctype="text/html", url=url)


def _owner(uuid, first, last, phones=(), emails=()):
    return {"uuid": uuid, "first_name": first, "last_name": last, "phones": list(phones), "emails": list(emails)}


def _phone(n, status="UNKNOWN", tier="Dial First", kind="MOBILE"):
    return {"number": n, "status": status, "type": kind, "tags": [{"title": tier}] if tier else []}


def records():
    def rec(u, owner, tags=(), status="closed", city="Knoxville", n=1):
        return {"uuid": u, "status": status, "tags": [{"title": t} for t in tags], "lists": [], "owner": owner,
                "address": {"street": "%d Example St" % (100 + n), "city": city}}
    return {
        "rec-a": rec("rec-a", _owner("own-a", "PAT", "SAMPLE", [_phone("8650000101", status="CORRECT", tier="")]), ["Text Consent"], n=1),
        "rec-b": rec("rec-b", _owner("own-b", "Lee", "Demo", [_phone("8650000102")], [{"email": "lee.demo@example.com"}]), n=2),
        "rec-c": rec("rec-c", _owner("own-c", "Jo", "Example", [_phone("8650000103")]), ["Text Consent", "Do Not Market"], n=3),
        "rec-d": rec("rec-d", _owner("own-d", "Sam", "Nowhere", [_phone("8650000104")], [{"email": "inbox4471@example.com"}]), n=4),
        "rec-e": rec("rec-e", _owner("own-e", "Kim", "Placeholder", [_phone("8650000105")]), ["Text Consent"], n=5),
        "rec-f": rec("rec-f", _owner("own-f", "Ash", "Fake", [_phone("8650000106")]), ["Text Consent"], status="under_contract", n=6),
        "rec-g": rec("rec-g", _owner("own-a", "PAT", "SAMPLE", [_phone("8650000101", status="CORRECT", tier="")]), ["Text Consent"], n=7),
        "rec-s": rec("rec-s", _owner("own-s", "Dee", "Invented"), ["Story Consent"], city="MARYVILLE", n=8),
    }


class FakeCRM:
    def __init__(self, recs, fields=None):
        self.recs, self.fields = recs, fields or {}
        self.reads = []

    def record(self, u):
        self.reads.append(u)
        return copy.deepcopy(self.recs.get(u) or {})

    def custom_fields(self, u):
        return dict(self.fields.get(u) or {})

    def users(self):
        return []

    def owner_records(self, owner, cap=25):
        return []


ASKED: list = []


def fake_ask(system, user):
    """The model: a compliant post or reply, and token counts."""
    ASKED.append((system, user))
    if "Business Profile update" in system:
        return ("When you sell to us, you choose the closing date and we buy the house as it is. "
                "We walk through it with you and explain our number line by line. Tap Learn more for the details."), 600, 80
    first = ""
    for ln in user.splitlines():
        if ln.startswith("Reviewer first name:"):
            first = ln.split(":", 1)[1].strip()
    if "Stars: 1" in user or "Stars: 2" in user:
        return ("%s, we are sorry this fell short. Please call our office so we can talk it through and make it right."
                % (first or "Thank you")), 500, 40
    return "Thank you, %s. It was a pleasure working with you, and we appreciate you sharing this." % (first or "friend"), 500, 30


def profile():
    from inbound import profile as prof
    p = prof.load(example_ok=True)
    b = p["business"]
    b.pop("example", None)
    b.update(place_id="pid-us", gbp_location="locations/123", gbp_account="accounts/456",
             review_link="https://g.page/r/CExampleCode/review", gsc_site="sc-domain:example.com")
    return p


def _task(i, workflow, inputs=None, details=""):
    return {"id": i, "workflow": workflow, "source": "agent:seo",
            "payload": json.dumps({"inputs": inputs or {}, "details": details, "requested_by": "Scout"})}


# ---------------------------------------------------------------------- registration until the lines are merged
def _register():
    """Put this module's stage kinds in the engine's tables for the run (and take them out after). Once the
    orchestrator has merged the registry lines this changes nothing."""
    from .autopilot import inbound_seo as seo
    from .autopilot import policy, registry, sweep
    added = [k for k in seo.KINDS if k not in registry.EXTRA]
    saved = (policy.KINDS, dict(policy.SPEND_BY_KIND), policy.NO_PRESETS, set(sweep.REPORT_KINDS))
    for k in added:
        registry.EXTRA[k] = seo.KINDS[k]
    if added:
        policy.KINDS = policy.KINDS + tuple(added)
        policy.SPEND_BY_KIND.update({k: seo.KINDS[k][2] for k in added})
        policy.NO_PRESETS = policy.NO_PRESETS + tuple(k for k in added if not seo.KINDS[k][3])
        sweep.REPORT_KINDS.update(k for k in added if seo.KINDS[k][4])
    return added, saved


def _unregister(added, saved):
    from .autopilot import policy, registry, sweep
    for k in added:
        registry.EXTRA.pop(k, None)
    policy.KINDS, spend, policy.NO_PRESETS, report = saved
    policy.SPEND_BY_KIND.clear()
    policy.SPEND_BY_KIND.update(spend)
    sweep.REPORT_KINDS.clear()
    sweep.REPORT_KINDS.update(report)


def playbook(mode="plan", **blocks):
    from .autopilot import policy
    from .selftest_autopilot import EMPLOYEES
    stages = {}
    for kind, sid in STAGES.items():
        block = {"kind": kind, "owner": "seo", "mode": mode, "schedule": ["Mon 05:30"]}
        block.update(blocks.get(kind) or {})
        stages[sid] = block
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": []}, "stages": stages}
    return policy.parse(pb, EMPLOYEES)


# ---------------------------------------------------------------------- the run
def run(check, tmp: Path) -> None:
    from . import store
    from .autopilot import inbound_seo as seo
    from .workflows import gbp_audit
    from inbound import drafts, gbp
    root = Path(tmp) / "inbound_seo"
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE, config.PUBLIC_URL, config.WEBHOOK_SECRET)
    env = {k: os.environ.get(k) for k in ENV}
    hooks = (seo.SERP, seo.GOOGLE, seo.HTTP, seo.PROFILE, seo.CRAWL_DELAY, gbp.CLIENT, drafts.ASK, gbp_audit.NOW)
    config.DATA_DIR, config.DB_PATH, config.RUNS_DIR = root, root / "agents.db", root / "runs"
    config.PUBLIC_URL, config.WEBHOOK_SECRET, config.MODE = "https://agents.example.test", "test-secret", "dry"
    for k in ENV:
        os.environ.pop(k, None)
    os.environ["INBOUND_DATA_DIR"] = str(root / "inbound")
    os.environ["AGENTS_DATA_DIR"] = str(root)
    os.environ["INBOUND_DRAFTS"] = "on"
    root.mkdir(parents=True, exist_ok=True)
    store.init()
    seo.CRAWL_DELAY = 0
    drafts.ASK = fake_ask
    gbp_audit.NOW = NOW
    added, saved = _register()
    try:
        _gbp_checks(check)
        _block_checks(check)
        _stage_checks(check)
        _workflow_checks(check)
    finally:
        _unregister(added, saved)
        (seo.SERP, seo.GOOGLE, seo.HTTP, seo.PROFILE, seo.CRAWL_DELAY, gbp.CLIENT, drafts.ASK, gbp_audit.NOW) = hooks
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE, config.PUBLIC_URL, config.WEBHOOK_SECRET = keep
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _no_dash(text) -> bool:
    t = json.dumps(text, default=str, ensure_ascii=False) if not isinstance(text, str) else text
    return chr(0x2014) not in t and chr(0x2013) not in t


# ---------------------------------------------------------------------- the Business Profile client
def _gbp_checks(check) -> None:
    from datetime import date
    from inbound import gbp
    check(gbp.ids({"business": {"gbp_location": "accounts/9/locations/8"}}) == ("accounts/9", "locations/8"),
          "gbp: a location written with its account gives both names")
    check(gbp.ids({"business": {"gbp_location": "8", "gbp_account": "9"}}) == ("accounts/9", "locations/8"),
          "gbp: bare numbers get their prefixes")
    check(gbp.v4_path("accounts/9", "locations/8") == "accounts/9/locations/8" and gbp.v4_path("", "locations/8") == "",
          "gbp: the v4 parent needs both halves")
    check("Basic API Access" in gbp.reason_for(403, {"error": {"message": "The caller does not have permission"}}),
          "gbp: a 403 says Business Profile API access is not approved for the Cloud project")
    check("turned on" in gbp.reason_for(403, {"error": {"message": "My Business API has not been used in project 1 before or it is disabled"}}),
          "gbp: a 403 for a disabled API says to turn it on")
    check("quota" in gbp.reason_for(429, {"error": {"message": "Quota exceeded for quota metric 'Requests'"}}),
          "gbp: a 429 quota answer says the quota is 0 until approval")
    check("gbp_location" in gbp.reason_for(404, {}), "gbp: a 404 points at the account and location settings")
    g = FakeGoogle()
    r = gbp.reviews("accounts/456", "locations/123", google=g)
    check(r["ok"] and len(r["reviews"]) == 3 and r["average"] == 4.4 and r["total"] == 12,
          "gbp: reviews read the rows, the average and the total")
    check(g.calls[-1][2].get("orderBy") == "updateTime desc", "gbp: reviews are read newest first")
    loc = gbp.location("locations/123", google=g)
    check(loc["ok"] and "readMask" in (g.calls[-1][2] or {}), "gbp: a location read always sends a readMask")
    acc = gbp.accounts(google=g)
    check(acc["ok"] and acc["accounts"][0]["name"] == "accounts/456", "gbp: accounts are listed")
    check(not gbp.reply("accounts/456/locations/123/reviews/g1", "  ", google=g)["ok"], "gbp: an empty reply is refused")
    check(not gbp.reply("accounts/456/locations/123/reviews/g1", "x" * 5000, google=g)["ok"],
          "gbp: a reply over 4,096 bytes is refused before Google sees it")
    rep = gbp.reply("accounts/456/locations/123/reviews/g1", "Thank you, Pat.", google=g)
    check(rep["ok"] and rep["state"] == "PENDING" and g.calls[-1][0] == "PUT" and g.calls[-1][1].endswith("/reviews/g1/reply")
          and g.calls[-1][3] == {"comment": "Thank you, Pat."}, "gbp: a reply is a PUT to .../reply with the comment, and comes back pending")
    body, probs = gbp.post_body("Hello there.", action_type="LEARN_MORE", url="")
    check(probs and "web address" in probs[0], "gbp: a Learn more button needs a page")
    body, probs = gbp.post_body("Hello there.", action_type="CALL")
    check(not probs and body["callToAction"] == {"actionType": "CALL"} and body["topicType"] == "STANDARD",
          "gbp: a Call button needs no page; the post is an update (STANDARD)")
    check(gbp.post_body("Hi.", topic_type="EVENT")[1] and gbp.post_body("x" * 1600, action_type="CALL")[1],
          "gbp: an event and an over-long post are refused, not half made")
    perf = gbp.performance("locations/123", date(2026, 11, 4), date(2026, 12, 1), google=g)
    check(perf["ok"] and perf["totals"]["CALL_CLICKS"] == 3 and perf["views"] == 150,
          "gbp: performance totals each metric, a day with no value counts 0, views add the four impression series")
    check(("dailyMetrics", "CALL_CLICKS") in g.calls[-1][2], "gbp: each daily metric is its own repeated parameter")
    kws = gbp.search_keywords("locations/123", (2026, 11), (2026, 11), google=g)
    check(kws["ok"] and kws["keywords"][0] == {"keyword": "we buy houses", "value": 41, "threshold": None}
          and kws["keywords"][1]["threshold"] == 15, "gbp: search keywords keep a count or the fewer-than threshold, counted first")
    made = gbp.create_post("accounts/456", "locations/123", gbp.post_body("A tip.", action_type="CALL")[0], google=g)
    check(made["ok"] and made["state"] == "LIVE" and g.calls[-1][0] == "POST", "gbp: a post is a POST to localPosts")
    denied = gbp.reviews("accounts/456", "locations/123", google=FakeGoogle(deny=True))
    check(not denied["ok"] and denied["status"] == 403 and "not approved" in denied["reason"],
          "gbp: a denied call returns its reason instead of raising")
    refused = gbp.location("locations/123", google=RaisingGoogle())
    check(not refused["ok"] and refused["status"] == 0 and "invalid_grant" in refused["reason"],
          "gbp: a refused sign-in returns its reason instead of raising")
    d = gbp.describe_location(LOCATION)
    check(d["all_day"] and d["shows_address"] and d["categories"] == ["Foreclosure service", "Real estate consultant"]
          and d["google_updated"] and d["services"] == 0, "gbp: describe_location reads hours, address, categories and flags")
    ok, why = gbp.ready(profile(), FakeGoogle(ready=False))
    check(not ok and "INBOUND_GOOGLE_REFRESH_TOKEN" in why, "gbp: not connected says which settings are missing")
    check(gbp.review_link({"business": {"place_id": "pid-us"}}).endswith("placeid=pid-us")
          and gbp.review_link(profile()) == "https://g.page/r/CExampleCode/review",
          "gbp: the review link is the profile's own, else built from the place id")


# ---------------------------------------------------------------------- the playbook checker
def _block_checks(check) -> None:
    from .autopilot import inbound_seo as seo
    from .autopilot.policy import Stage

    def st(kind, **params):
        return Stage(id="s", kind=kind, owner="seo", mode="plan", summary="", schedule=[], presets=[], params=params)

    check(any("max_searches" in x for x in seo.block_problems(st("rankgrid", max_serches=10))),
          "block: a near-miss typo names the setting it meant")
    check(any("odd" in x for x in seo.block_problems(st("rankgrid", size=6))), "block: an even grid has no center point")
    check(any("reminder_by_days" in x for x in seo.block_problems(st("reviewasks", reminder_after_days=5, reminder_by_days=3))),
          "block: the reminder window cannot close before it opens")
    check(any("topics" in x for x in seo.block_problems(st("gbpposts", topics=["as_is", "nope"]))),
          "block: an unknown post topic is refused")
    check(any("max_searches" in x for x in seo.block_problems(st("citations", max_searches=0))),
          "block: a search cap of 0 is refused")
    check(seo.block_problems(st("sitehealth", daily_usd=2, max_pages=40)) == [] and
          seo.block_problems(st("reviewwatch", source="gbp", backlog=False)) == [],
          "block: good settings and the engine's own keys pass")


# ---------------------------------------------------------------------- the stages and the releases
def _stage_checks(check) -> None:
    from . import channels
    from .autopilot import activity, inbound_seo as seo, ledger, sweep
    from inbound import compliance, drafts, gbp, history

    def go(kind, pol, crm=None, now=NOW):
        return sweep.run(STAGES[kind], crm=crm or FakeCRM(records()), now=now, pol=pol, sources={}, scorer=object())

    seo.PROFILE = profile()
    seo.SERP = FakeSerp()
    seo.GOOGLE = FakeGoogle()
    seo.HTTP = FakeHTTP(SITE_V1)
    plan = playbook("plan", rankgrid={"keywords": ["we buy houses", "sell my house fast"], "size": 5, "max_searches": 60},
                    reviewasks={"sync": False}, gbpposts={"sync": False}, sitehealth={"max_pages": 10})
    live = playbook("live", rankgrid={"keywords": ["we buy houses"], "size": 5, "max_searches": 60},
                    reviewasks={"sync": False}, gbpposts={"sync": False}, sitehealth={"max_pages": 10})

    # --- rank grid
    out = go("rankgrid", plan)
    check(out.head.startswith("Would scan 2 keywords on a 5x5 grid") and "50 searches" in out.head and seo.SERP.paid == 0,
          "rank grid, plan: says the keywords, the points and the cost, and searches nothing")
    tight = playbook("plan", rankgrid={"size": 7, "max_searches": 30})
    out = go("rankgrid", tight)
    check(out.problems and "49 searches" in out.problems[0], "rank grid: a cap too small for one keyword says so")
    config.MODE = "live"
    try:
        out = go("rankgrid", live)
        files = Path(out.run_dir) / "files"
        check(out.live and seo.SERP.paid == 25 and out.acted == 1 and (files / "grid_we-buy-houses.png").is_file(),
              "rank grid, live: one search a point, the heatmap saved in the run's folder")
        check(any("in the map pack at" in x and "first scan" in x for x in out.lines) and any("Sample Home Buyers leads" in x for x in out.lines),
              "rank grid, live: the metrics, the leading competitor and the change since last time")
        check(len(history.grid_trend("we buy houses")) == 1 and ledger.spent(stage=STAGES["rankgrid"]) > 0,
              "rank grid, live: the scan is kept in the inbound history and its cost in the ledger")
        out2 = go("rankgrid", live, now=NOW + timedelta(days=7))
        check(len(history.grid_trend("we buy houses")) == 2 and any("no change worth noting" in x for x in out2.lines),
              "rank grid, live: the next week's scan is set beside the last one")

        # --- review watch through the Business Profile API
        config.MODE = "dry"
        ASKED.clear()
        out = go("reviewwatch", plan)
        check(out.head.startswith("2 reviews still wait") and not out.batch and not ASKED
              and not ledger.batches(stage=STAGES["reviewwatch"]),
              "review watch, plan: lists what waits, drafts from the template only, stages nothing")
        config.MODE = "live"
        out = go("reviewwatch", live)
        b = ledger.batch(out.batch) if out.batch else {}
        check(out.batch and b["kind"] == "review_reply" and b["stage"] == STAGES["reviewwatch"] and len(b["items"]) == 2,
              "review watch, live: a reply drafted for each new unanswered review, staged as one batch")
        check(len(ASKED) == 2 and all(it["source"] == "model" for it in b["items"])
              and all(not compliance.blocking(compliance.check(it["reply"], "review_reply")) for it in b["items"])
              and not any("Demo" in it["reply"] or "Sample" in it["reply"] for it in b["items"]),
              "review watch, live: the model drafts, every reply passes the rules and greets by first name only")
        low = [p for p in out.problems if "2 star review from Lee" in p]
        check(low and "batch %d" % out.batch in low[0] and channels.classify(low[0], "reviewwatch") == "finding",
              "review watch: a 1 to 3 star review is a finding the team acts on today, pointing at its batch")
        again = go("reviewwatch", live)
        check(not again.batch and not again.problems, "review watch: the next run drafts nothing twice and raises nothing new")
        later = go("reviewwatch", live, now=datetime(2026, 12, 9, 14, 10, tzinfo=timezone.utc))
        check(any("still has no reply after 4 business days" in p for p in later.problems),
              "review watch: a low review still unanswered after two business days is raised again")
        dry = seo.release(out.batch, commit=False)
        check(dry["dry"] and dry["sent"] == 2 and dry["by_api"] == 2, "review reply release, dry: both would post through the API")
        g = seo.GOOGLE
        n_put = sum(1 for c in g.calls if c[0] == "PUT")
        rel = seo.release(out.batch, commit=True, now=NOW)
        check(rel["sent"] == 2 and rel["results"]["posted on Google"] == 2 and sum(1 for c in g.calls if c[0] == "PUT") == n_put + 2
              and ledger.batch(out.batch)["status"] == "sent", "review reply release: posted through the API, the batch marked sent")
        check(history.kv_get("seo:reply_done:g2") and "screens" in rel["next"], "review reply release: each reply remembered, and it says Google screens them")
        try:
            seo.release(out.batch, commit=True)
            check(False, "review reply release: a released batch cannot be released twice")
        except SystemExit:
            check(True, "review reply release: a released batch cannot be released twice")

        # --- review asks
        config.MODE = "dry"
        recs = records()
        crm = FakeCRM(recs)
        activity._store([
            {"id": "ra%d" % i, "timestamp": ts, "event_type": "property.status.updated", "resource": u,
             "payload": {"property": {"status": ["under_contract", "closed"]}}}
            for i, (u, ts) in enumerate((("rec-a", "2026-12-03 20:00:00"), ("rec-b", "2026-12-02 19:00:00"),
                                         ("rec-c", "2026-12-03 18:00:00"), ("rec-d", "2026-12-01 21:00:00"),
                                         ("rec-e", "2026-11-04 17:00:00"), ("rec-f", "2026-12-02 15:00:00"),
                                         ("rec-g", "2026-12-03 21:00:00"), ("rec-s", "2026-11-28 16:00:00")), 1)])
        out = go("reviewasks", plan, crm=crm)
        tally = " | ".join("%s %d" % kv for kv in out.tally.items())
        check(out.head.startswith("Would stage 2 review asks") and not out.batch,
              "review asks, plan: the sellers it would ask, staging nothing")
        check("tagged Do Not Market" in tally and "no texting permission" in tally and "no longer reads closed" in tally
              and "one closing, one ask" in tally, "review asks: held by the gate, no permission or email, a reverted closing, the same seller twice")
        check(any("by text" in x and x.startswith("Pat") for x in out.lines) and any("by email" in x and x.startswith("Lee") for x in out.lines),
              "review asks: a text only with the seller's texting permission, else an email that carries their name")
        config.MODE = "live"
        out = go("reviewasks", live, crm=crm)
        b = ledger.batch(out.batch)
        texts = {it["record_uuid"]: it for it in b["items"]}
        check(out.batch and b["kind"] == "review_request" and set(texts) == {"rec-a", "rec-b"},
              "review asks, live: one batch, one ask per seller")
        a, e = texts["rec-a"], texts["rec-b"]
        check(a["medium"] == "sms" and a["to"] == "8650000101" and "https://g.page/r/CExampleCode/review" in a["text"]
              and a["text"].startswith(("Hi Pat", "Pat")) and a["text"].endswith("Reply stop to opt out."),
              "review asks: the text greets by first name, carries the review link and an opt-out line")
        check(e["medium"] == "email" and e["to"] == "lee.demo@example.com" and e["subject"] == "Thank you from Example Home Buyers",
              "review asks: the email goes to the address with the seller's name, with a plain subject")
        check(all(not compliance.blocking(compliance.check(it["text"], "review_request", extra={"medium": it["medium"]}))
                  and "star" not in it["text"].lower() for it in b["items"]),
              "review asks: every ask passes the review request rules (no stars, no incentive, the link in it)")
        dry = seo.release(out.batch, commit=False, crm=crm, pol=live, now=NOW)
        check(dry["dry"] and dry["sent"] == 2, "review ask release, dry: both still pass every check")
        rel = seo.release(out.batch, commit=True, crm=crm, pol=live, now=NOW)
        check(rel["sent"] == 2 and rel["results"] == {"to send by text": 1, "to send by email": 1} and Path(rel["file"]).is_file()
              and "nothing was sent by the team" in rel["next"], "review ask release: handed to a person to send, with the file")
        check(json.loads(history.kv_get("seo:ask:own-a"))["first"] and json.loads(history.kv_get("seo:ask:own-b"))["first"],
              "review ask release: each seller marked asked")
        quiet = go("reviewasks", live, crm=crm)
        check(not quiet.batch and quiet.head.startswith("No seller to ask today") and not quiet.acted,
              "review asks: nobody is asked twice the same week, and a quiet run says so plainly")
        remind = go("reviewasks", live, crm=crm, now=NOW + timedelta(days=6))
        rb = ledger.batch(remind.batch) if remind.batch else {"items": []}
        check(remind.batch and {it["step"] for it in rb["items"]} == {"reminder"} and len(rb["items"]) == 2,
              "review asks: one reminder 5 to 7 days after the first ask")
        seo.release(remind.batch, commit=True, crm=crm, pol=live, now=NOW + timedelta(days=6))
        never = go("reviewasks", live, crm=crm, now=NOW + timedelta(days=8))
        check(not never.batch, "review asks: after the reminder, never again")
        crm.recs["rec-a"]["tags"].append({"title": "Do Not Market"})
        recs2 = FakeCRM(crm.recs)
        bid = ledger.batch_create(STAGES["reviewasks"], "review_request", [dict(a, seller_key="own-z", step="first")], 0.0)
        held = seo.release(bid, commit=False, crm=recs2, pol=live, now=NOW)
        check(held["sent"] == 0 and any("Do Not Market" in k for k in held["would_hold"]),
              "review ask release: a seller tagged Do Not Market after staging is held at release")

        # --- Business Profile posts
        config.MODE = "dry"
        crm = FakeCRM(records())
        out = go("gbpposts", plan, crm=crm)
        check(out.head.startswith("Would draft 1 Business Profile post") and "A house we just bought" in out.lines[0]
              and "Maryville" in out.lines[0] and not out.batch, "posts, plan: the week's post (a thank-you the seller agreed to), nothing staged")
        config.MODE = "live"
        ASKED.clear()
        out = go("gbpposts", live, crm=crm)
        b = ledger.batch(out.batch)
        it = b["items"][0]
        check(out.batch and b["kind"] == "gbp_post" and it["topic"] == "story" and it["record_uuid"] == "rec-s"
              and "utm_source=gbp" in it["url"] and "utm_medium=organic" in it["url"] and "utm_campaign=gbp_post" in it["url"],
              "posts, live: staged with a button whose page carries the gbp tracking tags")
        check(not compliance.blocking(compliance.check(it["summary"], "gbp_post", extra={"has_cta_button": True}))
              and ASKED and it["action_type"] == "LEARN_MORE", "posts: the model's draft passes the post rules")
        blocked = go("gbpposts", live, crm=crm)
        check(blocked.problems and "still waits for a person to release" in blocked.problems[0] and not blocked.batch,
              "posts: no new post while last week's waits for release")
        n_post = sum(1 for c in seo.GOOGLE.calls if c[0] == "POST" and c[1].endswith("/localPosts"))
        rel = seo.release(out.batch, commit=True, crm=crm, pol=live, now=NOW)
        check(rel["results"] == {"published": 1, "to post by hand": 0}
              and sum(1 for c in seo.GOOGLE.calls if c[0] == "POST" and c[1].endswith("/localPosts")) == n_post + 1
              and history.kv_get("seo:story_used:rec-s"), "post release: published through the API, the purchase marked told")
        body = [c[3] for c in seo.GOOGLE.calls if c[0] == "POST" and c[1].endswith("/localPosts")][-1]
        check(body["topicType"] == "STANDARD" and body["callToAction"]["actionType"] == "LEARN_MORE" and body["summary"] == it["summary"],
              "post release: the body is an update with the button and the drafted text")
        nxt = go("gbpposts", live, crm=crm, now=NOW + timedelta(days=7))
        nb = ledger.batch(nxt.batch)
        check(nxt.batch and nb["items"][0]["topic"] in seo.POST_TOPICS, "posts: the next week's post is a tip, the told purchase never again")
        seo.GOOGLE = FakeGoogle(ready=False)
        rel = seo.release(nxt.batch, commit=True, crm=crm, pol=live, now=NOW + timedelta(days=7))
        check(rel["results"] == {"published": 0, "to post by hand": 1} and Path(rel["file"]).is_file(),
              "post release: without the API the post is handed over to post by hand")

        # --- review watch through SerpApi, after the review desk staged its own drafts
        from .workflows import review_desk
        desk = review_desk.run(_task(901, "review_desk"))
        db = ledger.batch(desk["batch"])
        check(desk["ok"] and db["stage"] == STAGES["reviewwatch"] and db["kind"] == "review_reply" and len(db["items"]) == 2
              and desk["via"] == "serpapi", "review desk: drafts staged under the review watch's stage, never the workflow's name")
        out = go("reviewwatch", live)
        low = [p for p in out.problems if "1 star review from Casey" in p]
        check(not out.batch and low and "batch %d" % desk["batch"] in low[0],
              "review watch: a review the desk already drafted is not drafted again, and its finding points at the desk's batch")
        rel = seo.release(desk["batch"], commit=True, now=NOW)
        check(rel["results"] == {"posted on Google": 0, "to paste by hand": 2} and "paste" in rel["next"],
              "review reply release: a review read from the public listing is handed over to paste by hand")
        seo.GOOGLE = FakeGoogle()

        # --- site health
        config.MODE = "dry"
        out = go("sitehealth", plan)
        check(out.head.startswith("Site check: 3 pages of example.com crawled, mobile speed 62 of 100, the first check"),
              "site health: plan mode crawls (free, read only) and keeps the week's snapshot")
        check(any("aggregateRating" in x for x in out.lines), "site health: the home page's self-serving review stars are a fix")
        seo.HTTP = FakeHTTP(SITE_V2, perf=45)
        out = go("sitehealth", plan, now=NOW + timedelta(days=7))
        check("1 new problem and 1 fixed since Dec 4" in out.head and "New: no H1" in out.lines
              and "Fixed: 1 of 1 images have no alt text" in out.lines,
              "site health: next week says what is new and what was fixed, in real words")
        check(any("mobile speed dropped from 62 to 45" in p for p in out.problems) and
              all(channels.classify(p, "sitehealth") != "breakage" for p in out.problems),
              "site health: a speed drop and new problems are findings, not breakage")
        seo.HTTP = FakeHTTP(SITE_V1)

        # --- listings
        out = go("citations", plan)
        check(out.head.startswith("Would check 14 directories") and "15 searches" in out.head,
              "listings, plan: the searches and the cost, nothing searched")
        config.MODE = "live"
        paid = seo.SERP.paid
        out = go("citations", live)
        check(seo.SERP.paid - paid == 15 and "consistent on 1 directory, different on 1" in out.head,
              "listings, live: a search a directory plus the phone, the consistent and the different counted")
        check(out.problems and "check them by hand" in out.problems[0] and channels.classify(out.problems[0], "citations") == "finding",
              "listings: a listing with a different phone is a person's to fix")

        # --- Search Console
        config.MODE = "dry"
        seo.GOOGLE = FakeGoogle(ready=False)
        out = go("gscreport", plan)
        check(out.problems and "has not been set up" in out.problems[0] and channels.classify(out.problems[0], "gscreport") == "setup",
              "search console: not connected is one setup line")
        seo.GOOGLE = FakeGoogle()
        out = go("gscreport", plan)
        check(out.head.startswith("Search Console, the last 28 days: 20 clicks and 640 impressions")
              and any("One push from page one" in x and "sell my house fast maryville" in x for x in out.lines)
              and any("Pages splitting one search" in x for x in out.lines), "search console: the week, the near misses and the split pages")

        # --- the profile gap
        seo.PROFILE = {}
        out = go("reviewwatch", plan)
        check(out.problems and channels.classify(out.problems[0], "reviewwatch") == "setup",
              "no profile is a setting to make, not breakage")
        seo.PROFILE = profile()
        every = [ledger.batch(x["id"]) for x in ledger.batches()]
        check(all(_no_dash(b["items"]) for b in every), "no em or en dash in anything staged")
    finally:
        config.MODE = "dry"


# ---------------------------------------------------------------------- the workflows
def _workflow_checks(check) -> None:
    from .autopilot import inbound_seo as seo, ledger
    from .workflows import (citation_audit, gbp_audit, gsc_report, local_competitors, rank_grid, review_desk,
                            schema_markup, seo_audit)
    from inbound import history
    seo.PROFILE = profile()
    seo.SERP = FakeSerp()
    seo.GOOGLE = FakeGoogle()
    seo.HTTP = FakeHTTP(SITE_V1)
    rendered = []

    def show(mod, task, result):
        text = mod.render(task, result)
        rendered.append(text)
        return text

    t = _task(801, "rank_grid", {"keyword": "cash home buyers"})
    r = rank_grid.run(t)
    text = show(rank_grid, t, r)
    check(r["ok"] and r["searches"] == 49 and "grid_cash-home-buyers.png" in r["files"]
          and "https://agents.example.test/files/801/" in text and len(history.grid_trend("cash home buyers")) == 1,
          "rank_grid: 49 searches, the heatmap linked, the scan kept")
    t = _task(802, "rank_grid", {})
    check(not rank_grid.run(t)["ok"] and "needs a keyword" in show(rank_grid, t, rank_grid.run(t)),
          "rank_grid: no keyword says what to ask")
    seo.PROFILE = {}
    r = rank_grid.run(_task(803, "rank_grid", {"keyword": "we buy houses"}))
    check(not r["ok"] and "has not been set up" in r["problem"], "rank_grid: no profile says what to set up")
    seo.PROFILE = profile()

    t = _task(810, "local_competitors")
    r = local_competitors.run(t)
    text = show(local_competitors, t, r)
    check(r["ok"] and r["leaders"][0]["name"] == "Sample Home Buyers" and "[us]" in text and "map_pack.csv" in r["files"],
          "local_competitors: the leaders, where we rank, the file")
    check(any("Property investment company" in x for x in r["lines"]) and "Real estate investor category" not in text.replace("no Real estate investor", ""),
          "local_competitors: the leaders' real categories, never a made-up one")
    from inbound import history as inbound_history
    snap = (inbound_history.snapshots("local_competitors") or [{}])[-1]
    check([x.get("name") for x in snap.get("leaders") or []][:1] == [r["leaders"][0]["name"]],
          "local_competitors: the leaders are kept in the inbound history, where the link builder looks for them")

    t = _task(820, "seo_audit")
    r = seo_audit.run(t)
    text = show(seo_audit, t, r)
    check(r["ok"] and r["crawled"] == 3 and any("no meta description" in f for f in r["fixes"]) and "site_fixes.txt" in text,
          "seo_audit: the site crawled, the fixes in order, the files linked")
    t = _task(821, "seo_audit", details="audit https://www.example.com please")
    r = seo_audit.run(t)
    check(r["ok"] and r["own_site"], "seo_audit: a web address in the ask is audited, ours judged against the profile")
    r = seo_audit.run(_task(822, "seo_audit", details="look at https://competitor.example.org/ for me"))
    check(r["ok"] and not r["own_site"] and not any("not the business phone" in f for f in r["fixes"]),
          "seo_audit: someone else's site is never judged against our phone")

    t = _task(830, "gbp_audit")
    r = gbp_audit.run(t)
    text = show(gbp_audit, t, r)
    areas = {c["area"] for c in r["checks"]}
    check(r["ok"] and r["source"] == "the Business Profile API" and {"name", "category", "hours", "address", "description",
                                                                       "services", "posts", "website"} <= areas,
          "gbp_audit: read from the API, every area checked")
    risky = [c for c in r["checks"] if c["area"] == "category" and "Foreclosure service" in c["finding"]]
    check(risky and risky[0]["owner_decision"] and r["categories"]["suggest"] == "Property investment company"
          and not any(x.lower() in json.dumps(r["checks"]).lower() for x in ("real estate investor category", "home buyer category")),
          "gbp_audit: a risky category is the owner's decision, the suggestion is a real category the leaders use")
    check(any(c["area"] == "name" and c["owner_decision"] for c in r["checks"]) and "profile views" in text and "'we buy houses' (41)" in text,
          "gbp_audit: a name with a place or sales phrase is the owner's decision; views and search terms reported")
    seo.GOOGLE = FakeGoogle(ready=False)
    r = gbp_audit.run(_task(831, "gbp_audit"))
    check(r["ok"] and r["source"] == "the public listing", "gbp_audit: without the API, the public listing")
    seo.GOOGLE = FakeGoogle(deny=True)
    r = gbp_audit.run(_task(832, "gbp_audit"))
    check(r["ok"] and r["source"] == "the public listing" and any("not approved" in x for x in r["lines"]),
          "gbp_audit: an unapproved API falls back to the public listing and says why")
    seo.GOOGLE = FakeGoogle()

    t = _task(840, "review_desk")
    r = review_desk.run(t)
    text = show(review_desk, t, r)
    check(r["ok"] and r["batch"] == 0 and "already have a draft staged" in text,
          "review_desk: reviews already drafted are not drafted again")

    t = _task(850, "citation_audit")
    r = citation_audit.run(t)
    text = show(citation_audit, t, r)
    check(r["ok"] and r["counts"]["inconsistent"] == 1 and r["stray"] == 1 and "listings.csv" in text,
          "citation_audit: the different listing and the stray phone found")

    t = _task(860, "schema_markup")
    r = schema_markup.run(t)
    text = show(schema_markup, t, r)
    snippet = (Path(r["run_dir"]) / "files" / "schema_snippet.html").read_text(encoding="utf-8")
    nodes = json.loads((Path(r["run_dir"]) / "files" / "schema.json").read_text(encoding="utf-8"))
    check(r["ok"] and snippet.count("application/ld+json") == 3 and nodes[0]["@type"] == "LocalBusiness"
          and "streetAddress" not in json.dumps(nodes[0]) and any("aggregateRating" in x for x in r["site_problems"]),
          "schema_markup: three blocks to paste, no street for a service area business, the site's own stars flagged")

    t = _task(870, "gsc_report", {"days": "90 days"})
    r = gsc_report.run(t)
    text = show(gsc_report, t, r)
    check(r["ok"] and r["days"] == 90 and "20 clicks" in r["head"] and "search_queries.csv" in text,
          "gsc_report: the period asked for, the totals, the file")
    seo.GOOGLE = FakeGoogle(ready=False)
    r = gsc_report.run(_task(871, "gsc_report", {"days": "28"}))
    check(not r["ok"] and "INBOUND_GOOGLE_REFRESH_TOKEN" in r["problem"], "gsc_report: not connected says what is missing")
    seo.GOOGLE = FakeGoogle()
    check(all(_no_dash(x) for x in rendered), "no em or en dash in anything the workflows say")
    check(all(b["stage"] in STAGES.values() for b in (ledger.batch(x["id"]) for x in ledger.batches())),
          "every batch carries a real playbook stage id")
