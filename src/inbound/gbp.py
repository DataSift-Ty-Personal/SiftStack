"""Google Business Profile for the inbound team: the business's own profile through Google's official
Business Profile APIs, on the inbound Google sign-in (googleapi.Google, scope business.manage).

Routes, all documented by Google:
  Account Management v1    GET  mybusinessaccountmanagement.googleapis.com/v1/accounts
  Business Information v1  GET  mybusinessbusinessinformation.googleapis.com/v1/{account}/locations?readMask=...
                           GET  mybusinessbusinessinformation.googleapis.com/v1/{location}?readMask=...
  Google My Business v4    GET  mybusiness.googleapis.com/v4/{account}/{location}/reviews
                           GET  mybusiness.googleapis.com/v4/{review}
                           PUT  mybusiness.googleapis.com/v4/{review}/reply              {"comment": ...}
                           GET  mybusiness.googleapis.com/v4/{account}/{location}/localPosts
                           POST mybusiness.googleapis.com/v4/{account}/{location}/localPosts
  Performance v1           GET  businessprofileperformance.googleapis.com/v1/{location}:fetchMultiDailyMetricsTimeSeries
                           GET  businessprofileperformance.googleapis.com/v1/{location}/searchkeywords/impressions/monthly

A location is named two ways: the v1 and Performance routes take "locations/123", the v4 routes take
"accounts/456/locations/123". The profile carries business.gbp_location and business.gbp_account; ids()
reads either spelling.

The two writes (reply, create_post) are called only by the release functions in
agents/autopilot/inbound_seo.py, after a named person released the batch on a box allowed to act.
Everything else reads. Google's API policy forbids automated replies without the owner's prior,
specific consent, which is exactly what a release is.

Access is the bottleneck. Google keeps a new Cloud project at 0 requests a minute until it approves
"Basic API Access" (a profile verified for 60 days or more and a matching website; apply at
support.google.com/business/contact/api_default). Until then the routes answer 403, or 429 with a quota
of 0, and every function here says so in plain words. The Q&A API ended 2025-11-03: nothing here reads
it. Google's API policy keeps review content for at most 30 days: this module stores nothing.

Every function returns a dict: {"ok": True, ...the data} or {"ok": False, "reason": plain words,
"status": the HTTP status, 0 when Google was never reached}. Nothing raises for an ordinary miss. The
client is injectable (CLIENT, or the google= argument): tests stand in a fake.
"""
from __future__ import annotations

from datetime import date

import requests

from . import googleapi

ACCOUNTS_URL = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
INFO = "https://mybusinessbusinessinformation.googleapis.com/v1/"
V4 = "https://mybusiness.googleapis.com/v4/"
PERF = "https://businessprofileperformance.googleapis.com/v1/"
APPLY = "support.google.com/business/contact/api_default"
CONNECT = "deploy/inbound_google_connect.py"

# The fields a profile audit reads. Business Information refuses a get or a list without a readMask.
READ_MASK = ",".join(("name", "title", "phoneNumbers", "categories", "storefrontAddress", "websiteUri",
                      "regularHours", "specialHours", "serviceArea", "profile", "openInfo", "metadata",
                      "serviceItems", "labels", "latlng"))
# Daily metrics every profile has. BUSINESS_CONVERSATIONS was removed on 2026-01-31; MESSAGING_CLICKS is
# newer (2026-10-14) and left out by default so an older answer never refuses the whole read.
DAILY_METRICS = ("BUSINESS_IMPRESSIONS_DESKTOP_MAPS", "BUSINESS_IMPRESSIONS_DESKTOP_SEARCH",
                 "BUSINESS_IMPRESSIONS_MOBILE_MAPS", "BUSINESS_IMPRESSIONS_MOBILE_SEARCH",
                 "CALL_CLICKS", "WEBSITE_CLICKS", "BUSINESS_DIRECTION_REQUESTS")
VIEW_METRICS = DAILY_METRICS[:4]
TOPICS = ("STANDARD", "EVENT", "OFFER", "ALERT")
ACTIONS = ("LEARN_MORE", "CALL", "BOOK", "ORDER", "SHOP", "SIGN_UP")
POST_MAX = 1500
REPLY_MAX_BYTES = 4096
# Two tries: the first 401 refreshes the token, and a 429 waits once instead of three times (a project
# Google has not approved answers 429 to everything, and three waits a call add up across a run).
TRIES = 2

CLIENT = None       # a googleapi.Google (or a test's fake); None means a fresh one from the environment


def client():
    return CLIENT if CLIENT is not None else googleapi.Google()


# ---------------------------------------------------------------------- names
def ids(profile: dict | None) -> tuple[str, str]:
    """(account, location) from the profile: ("accounts/456", "locations/123"). A location written as
    "accounts/456/locations/123" gives both; a bare number gets its prefix."""
    b = (profile or {}).get("business") or {}
    loc = str(b.get("gbp_location") or "").strip().strip("/")
    acct = str(b.get("gbp_account") or "").strip().strip("/")
    if loc.startswith("accounts/") and "/locations/" in loc:
        a, _, rest = loc.partition("/locations/")
        acct = acct or a
        loc = "locations/" + rest
    elif loc.isdigit():
        loc = "locations/" + loc
    if acct.isdigit():
        acct = "accounts/" + acct
    return acct, loc


def v4_path(account: str, location: str) -> str:
    """The v4 parent, "accounts/456/locations/123", or "" when either half is missing."""
    if not (account and location):
        return ""
    return "%s/%s" % (account.strip("/"), location.strip("/"))


def missing(profile: dict | None, google=None, need_account: bool = True) -> list[str]:
    """What stops the Business Profile API for this profile, as setting names."""
    g = google if google is not None else client()
    out: list[str] = []
    try:
        if not g.ready():
            out += list(g.missing()) if hasattr(g, "missing") else ["the inbound Google sign-in"]
    except Exception:  # noqa: BLE001  (a client that cannot even say whether it is ready is not ready)
        out.append("the inbound Google sign-in")
    acct, loc = ids(profile)
    if not loc:
        out.append("business.gbp_location")
    if need_account and not acct:
        out.append("business.gbp_account")
    return out


def ready(profile: dict | None, google=None, need_account: bool = True) -> tuple[bool, str]:
    """(may the API be called for this profile, why not in words)."""
    m = missing(profile, google, need_account)
    if m:
        return False, "the Business Profile API is not connected (missing %s; %s runs the Google sign-in)" % (
            ", ".join(m), CONNECT)
    return True, ""


def review_link(profile: dict | None) -> str:
    """The link a seller taps to leave a review: business.review_link, else Google's write-a-review link
    built from the place id (widely used, not documented by Google; the profile's own Get more reviews
    link is better when the owner copies it in)."""
    b = (profile or {}).get("business") or {}
    if b.get("review_link"):
        return str(b["review_link"]).strip()
    pid = str(b.get("place_id") or "").strip()
    return "https://search.google.com/local/writereview?placeid=%s" % pid if pid else ""


# ---------------------------------------------------------------------- answers
def _message(body) -> tuple[str, str]:
    """(message, status word) from a Google error body, whatever its shape."""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or ""), str(err.get("status") or "")
        if isinstance(err, str):
            return err, ""
        return str(body.get("message") or ""), ""
    return str(body or "")[:300], ""


def reason_for(status: int, body=None) -> str:
    """A failed call in plain words, with what fixes it."""
    msg, word = _message(body)
    low = ("%s %s" % (msg, word)).lower()
    if status == 403:
        if "has not been used" in low or "is disabled" in low or "service_disabled" in low:
            return ("the Business Profile APIs are not turned on in the Google Cloud project (enable Account "
                    "Management, Business Information, Business Profile Performance and Google My Business)")
        if "scope" in low:
            return "the Google sign-in lacks the business.manage scope (run %s again)" % CONNECT
        return ("Business Profile API access is not approved for this Google Cloud project yet (apply for Basic "
                "API Access at %s), or the signed-in Google account does not manage this profile" % APPLY)
    if status == 429:
        if "quota" in low:
            return ("the Google Cloud project's Business Profile quota is used up or still 0, and a quota of 0 means "
                    "Basic API Access is not approved yet (apply at %s)" % APPLY)
        return "Google's Business Profile rate limit was reached; the next run tries again"
    if status == 401:
        return "Google refused the sign-in (run %s again)" % CONNECT
    if status == 404:
        return ("Google has no such account, location, review or post (check business.gbp_account and "
                "business.gbp_location in the profile)")
    if status == 400:
        return "Google refused the request (%s)" % (msg[:160] or "bad request")
    return "Google answered HTTP %s (%s)" % (status, msg[:160] or "no detail")


def _call(method: str, url: str, google=None, **kw) -> dict:
    g = google if google is not None else client()
    try:
        r = g.request(method, url, retries=TRIES, **kw)
    except googleapi.GoogleAuthError as exc:
        return {"ok": False, "reason": str(exc), "status": 0}
    except requests.RequestException as exc:
        return {"ok": False, "reason": "Google could not be reached (%s)" % str(exc)[:120], "status": 0}
    text = getattr(r, "text", "") or ""
    try:
        body = r.json() if text.strip() else {}
    except ValueError:
        body = text
    if 200 <= int(r.status_code) < 300:
        return {"ok": True, "data": body if isinstance(body, dict) else {}, "status": int(r.status_code)}
    return {"ok": False, "reason": reason_for(int(r.status_code), body), "status": int(r.status_code)}


def _need(**named) -> dict | None:
    gap = [k for k, v in named.items() if not v]
    if gap:
        return {"ok": False, "status": 0,
                "reason": "the call needs %s (business.gbp_account and business.gbp_location in the profile)" % ", ".join(gap)}
    return None


def _pages(url: str, key: str, google, params: dict, max_pages: int) -> dict:
    rows: list = []
    token, last = "", {}
    for _ in range(max(1, int(max_pages))):
        p = dict(params)
        if token:
            p["pageToken"] = token
        res = _call("GET", url, google, params=p)
        if not res["ok"]:
            if rows:            # a later page failed: what was read stands, and says it is short
                return {"ok": True, key: rows, "last": last, "more": True, "note": res["reason"]}
            return res
        last = res["data"]
        rows += last.get(key) or []
        token = last.get("nextPageToken") or ""
        if not token:
            break
    return {"ok": True, key: rows, "last": last, "more": bool(token)}


# ---------------------------------------------------------------------- reads
def accounts(google=None, max_pages: int = 5) -> dict:
    """{"ok", "accounts": [{"name": "accounts/456", "accountName", "type", "role", ...}]}"""
    res = _pages(ACCOUNTS_URL, "accounts", google, {"pageSize": 20}, max_pages)
    return res if not res["ok"] else {"ok": True, "accounts": res["accounts"], "more": res["more"]}


def locations(account: str, google=None, read_mask: str = READ_MASK, max_pages: int = 5) -> dict:
    """{"ok", "locations": [...]} for one account."""
    gap = _need(account=account)
    if gap:
        return gap
    res = _pages(INFO + account.strip("/") + "/locations", "locations", google,
                 {"readMask": read_mask, "pageSize": 100}, max_pages)
    return res if not res["ok"] else {"ok": True, "locations": res["locations"], "more": res["more"]}


def location(name: str, google=None, read_mask: str = READ_MASK) -> dict:
    """{"ok", "location": {...}} for "locations/123"."""
    gap = _need(location=name)
    if gap:
        return gap
    res = _call("GET", INFO + name.strip("/"), google, params={"readMask": read_mask})
    return res if not res["ok"] else {"ok": True, "location": res["data"]}


def reviews(account: str, location: str, google=None, page_size: int = 50, max_pages: int = 4,
            order_by: str = "updateTime desc") -> dict:
    """{"ok", "reviews": [v4 review rows], "average", "total", "more"}, newest first."""
    parent = v4_path(account, location)
    if not parent:
        return _need(account=account, location=location) or {"ok": False, "status": 0, "reason": "no location"}
    res = _pages(V4 + parent + "/reviews", "reviews", google,
                 {"pageSize": min(50, max(1, int(page_size))), "orderBy": order_by}, max_pages)
    if not res["ok"]:
        return res
    last = res.get("last") or {}
    out = {"ok": True, "reviews": res["reviews"], "average": last.get("averageRating"),
           "total": last.get("totalReviewCount"), "more": res["more"]}
    if res.get("note"):
        out["note"] = res["note"]
    return out


def review(name: str, google=None) -> dict:
    """{"ok", "review": {...}} for "accounts/456/locations/123/reviews/abc"."""
    gap = _need(review=name)
    if gap:
        return gap
    res = _call("GET", V4 + name.strip("/"), google)
    return res if not res["ok"] else {"ok": True, "review": res["data"]}


def local_posts(account: str, location: str, google=None, max_pages: int = 2) -> dict:
    """{"ok", "posts": [...]} newest first as Google returns them."""
    parent = v4_path(account, location)
    if not parent:
        return _need(account=account, location=location) or {"ok": False, "status": 0, "reason": "no location"}
    res = _pages(V4 + parent + "/localPosts", "localPosts", google, {"pageSize": 100}, max_pages)
    return res if not res["ok"] else {"ok": True, "posts": res["localPosts"], "more": res["more"]}


def performance(location: str, start: date, end: date, metrics=DAILY_METRICS, google=None) -> dict:
    """{"ok", "series": {metric: [(day, n)]}, "totals": {metric: n}, "views": n} from start to end."""
    gap = _need(location=location)
    if gap:
        return gap
    # Spelled as Google's own reference sample spells them (repeated dailyMetrics, dailyRange.start_date.*).
    params = [("dailyMetrics", m) for m in metrics] + [
        ("dailyRange.start_date.year", start.year), ("dailyRange.start_date.month", start.month),
        ("dailyRange.start_date.day", start.day), ("dailyRange.end_date.year", end.year),
        ("dailyRange.end_date.month", end.month), ("dailyRange.end_date.day", end.day)]
    res = _call("GET", PERF + location.strip("/") + ":fetchMultiDailyMetricsTimeSeries", google, params=params)
    if not res["ok"]:
        return res
    series, totals = parse_performance(res["data"])
    return {"ok": True, "series": series, "totals": totals, "views": sum(totals.get(m, 0) for m in VIEW_METRICS),
            "start": start.isoformat(), "end": end.isoformat()}


def parse_performance(data: dict) -> tuple[dict, dict]:
    """(series, totals) from a fetchMultiDailyMetricsTimeSeries answer. A day with no value is 0."""
    series: dict[str, list] = {}
    for block in (data or {}).get("multiDailyMetricTimeSeries") or []:
        for ts in block.get("dailyMetricTimeSeries") or []:
            metric = str(ts.get("dailyMetric") or "")
            if not metric:
                continue
            rows = series.setdefault(metric, [])
            for dv in ((ts.get("timeSeries") or {}).get("datedValues") or []):
                d = dv.get("date") or {}
                try:
                    day = date(int(d["year"]), int(d["month"]), int(d["day"])).isoformat()
                except (KeyError, TypeError, ValueError):
                    continue
                try:
                    n = int(dv.get("value") or 0)
                except (TypeError, ValueError):
                    n = 0
                rows.append((day, n))
    totals = {m: sum(n for _, n in rows) for m, rows in series.items()}
    return series, totals


def _month(v) -> tuple[int, int]:
    if isinstance(v, date):
        return v.year, v.month
    y, m = v
    return int(y), int(m)


def search_keywords(location: str, start, end, google=None, max_pages: int = 5) -> dict:
    """{"ok", "keywords": [{"keyword", "value", "threshold"}]} for whole months start..end (a date or a
    (year, month) pair each). A keyword too rare for Google to count carries a threshold ("fewer than N")
    instead of a value."""
    gap = _need(location=location)
    if gap:
        return gap
    (sy, sm), (ey, em) = _month(start), _month(end)
    res = _pages(PERF + location.strip("/") + "/searchkeywords/impressions/monthly", "searchKeywordsCounts", google,
                 {"monthlyRange.start_month.year": sy, "monthlyRange.start_month.month": sm,
                  "monthlyRange.end_month.year": ey, "monthlyRange.end_month.month": em, "pageSize": 100}, max_pages)
    if not res["ok"]:
        return res
    return {"ok": True, "keywords": parse_keywords({"searchKeywordsCounts": res["searchKeywordsCounts"]}),
            "more": res["more"]}


def parse_keywords(data: dict) -> list[dict]:
    out = []
    for row in (data or {}).get("searchKeywordsCounts") or []:
        kw = str(row.get("searchKeyword") or "").strip()
        if not kw:
            continue
        iv = row.get("insightsValue") or {}
        value = threshold = None
        try:
            if iv.get("value") is not None:
                value = int(iv["value"])
            elif iv.get("threshold") is not None:
                threshold = int(iv["threshold"])
        except (TypeError, ValueError):
            pass
        out.append({"keyword": kw, "value": value, "threshold": threshold})
    out.sort(key=lambda r: (-(r["value"] if r["value"] is not None else -1), r["keyword"]))
    return out


# ---------------------------------------------------------------------- writes (release functions only)
def reply(review_name: str, comment: str, google=None) -> dict:
    """Post or replace the owner's reply to one review. {"ok", "reply", "state"}: Google screens owner
    replies (usually minutes, sometimes much longer), so the state starts PENDING where Google reports it."""
    gap = _need(review=review_name)
    if gap:
        return gap
    text = (comment or "").strip()
    if not text:
        return {"ok": False, "status": 0, "reason": "the reply is empty"}
    if len(text.encode("utf-8")) > REPLY_MAX_BYTES:
        return {"ok": False, "status": 0, "reason": "the reply is over Google's 4,096 byte limit"}
    res = _call("PUT", V4 + review_name.strip("/") + "/reply", google, json={"comment": text})
    if not res["ok"]:
        return res
    d = res["data"]
    return {"ok": True, "reply": d, "state": str(d.get("reviewReplyState") or "")}


def post_body(summary: str, *, action_type: str = "LEARN_MORE", url: str = "", topic_type: str = "STANDARD",
              language: str = "en-US") -> tuple[dict, list[str]]:
    """(the localPosts body, what is wrong with it). An update (STANDARD) or an alert only: an event or an
    offer needs a schedule this module does not build, so it is refused rather than half made."""
    problems: list[str] = []
    s = (summary or "").strip()
    if not s:
        problems.append("the post has no text")
    if len(s) > POST_MAX:
        problems.append("the post is over Google's 1,500 character limit")
    topic = str(topic_type or "STANDARD").upper()
    if topic not in TOPICS:
        problems.append("%r is not a post type (%s)" % (topic_type, ", ".join(TOPICS)))
    elif topic in ("EVENT", "OFFER"):
        problems.append("an %s post needs dates this module does not set; make it by hand" % topic.lower())
    body: dict = {"languageCode": language, "summary": s, "topicType": topic}
    act = str(action_type or "").upper()
    if act:
        if act not in ACTIONS:
            problems.append("%r is not a button (%s)" % (action_type, ", ".join(ACTIONS)))
        elif act == "CALL":
            body["callToAction"] = {"actionType": "CALL"}
        else:
            if not str(url or "").startswith(("http://", "https://")):
                problems.append("a %s button needs a full web address" % act.lower().replace("_", " "))
            body["callToAction"] = {"actionType": act, "url": url}
    return body, problems


def create_post(account: str, location: str, body: dict, google=None) -> dict:
    """Publish one post built by post_body. {"ok", "post", "name", "state", "url"}."""
    parent = v4_path(account, location)
    if not parent:
        return _need(account=account, location=location) or {"ok": False, "status": 0, "reason": "no location"}
    res = _call("POST", V4 + parent + "/localPosts", google, json=body)
    if not res["ok"]:
        return res
    d = res["data"]
    return {"ok": True, "post": d, "name": str(d.get("name") or ""), "state": str(d.get("state") or ""),
            "url": str(d.get("searchUrl") or "")}


# ---------------------------------------------------------------------- the audit's facts
def _all_day(period: dict) -> bool:
    """Google writes open all day as an empty (or midnight) open time and a close time of hour 24."""
    o, c = period.get("openTime") or {}, period.get("closeTime") or {}
    try:
        return int(c.get("hours") or 0) == 24 and not int(o.get("hours") or 0) and not int(o.get("minutes") or 0)
    except (TypeError, ValueError):
        return False


def describe_location(loc: dict) -> dict:
    """The facts a profile audit reads, from one Business Information location, in plain keys."""
    loc = loc or {}
    cats = loc.get("categories") or {}
    primary = (cats.get("primaryCategory") or {}).get("displayName") or ""
    more = [str(c.get("displayName") or "") for c in cats.get("additionalCategories") or [] if c.get("displayName")]
    hours = (loc.get("regularHours") or {}).get("periods") or []
    days = sorted({str(p.get("openDay") or "") for p in hours if p.get("openDay")})
    all_day = any(_all_day(p) for p in hours)
    area = loc.get("serviceArea") or {}
    places = ((area.get("places") or {}).get("placeInfos")) or []
    meta = loc.get("metadata") or {}
    items = loc.get("serviceItems") or []
    custom = []
    for it in items:
        label = ((it.get("freeFormServiceItem") or {}).get("label") or {})
        if label.get("displayName"):
            custom.append({"name": str(label.get("displayName") or ""), "description": str(label.get("description") or "")})
    addr = loc.get("storefrontAddress") or {}
    return {"name": loc.get("name", ""), "title": loc.get("title", ""), "primary_category": primary,
            "categories": ([primary] if primary else []) + more,
            "phone": ((loc.get("phoneNumbers") or {}).get("primaryPhone") or ""),
            "website": loc.get("websiteUri", ""), "description": ((loc.get("profile") or {}).get("description") or ""),
            "hours_days": days, "hours_periods": len(hours), "all_day": bool(all_day),
            "business_type": str(area.get("businessType") or ""), "service_areas": len(places),
            "shows_address": bool(addr.get("addressLines")), "services": len(items), "custom_services": custom,
            "open_status": str((loc.get("openInfo") or {}).get("status") or ""),
            "place_id": str(meta.get("placeId") or ""), "maps_uri": str(meta.get("mapsUri") or ""),
            "new_review_uri": str(meta.get("newReviewUri") or ""),
            "google_updated": bool(meta.get("hasGoogleUpdated")), "pending_edits": bool(meta.get("hasPendingEdits")),
            "duplicate": bool(meta.get("duplicateLocation")), "can_post": meta.get("canOperateLocalPost")}
