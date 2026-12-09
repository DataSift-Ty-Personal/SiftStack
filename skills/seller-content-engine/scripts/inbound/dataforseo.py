"""DataForSEO for the inbound team: an optional paid data source that sharpens Scout's free checks.

Portable: the standard library only, no SiftStack imports (the community skills carry this file). Without
DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD every caller keeps to its free path (SerpApi, the site crawl, PageSpeed,
Search Console) and says what it could not measure; a number it could not read is "no data", never 0.

Auth is HTTP Basic with the API login and the API password (DataForSEO dashboard, API Access; it is not the
dashboard password). Live endpoints only, one task a call, plus the free account and location reads. Never the
`.ai` response suffix: it drops `cost` and every false boolean (an unclaimed listing would read as unknown).

Money: every response carries its own `cost`. The client adds it up (`Client.spent`), asks the caller's
`on_call(path, est_usd)` before each call (it raises Budget to refuse; inbound.spendcap.dataforseo_hooks is the
team's), and reports the real charge to `on_cost(path, usd)`. `max_usd` caps one run on its own.

Contract and prices verified 2026-12-07 against docs.dataforseo.com and dataforseo.com/pricing (the July 1,
2026 price update; the Backlinks API needs no subscription since then). Gotchas the helpers carry:
- HTTP is 200 even when a task fails: the top-level and every task's status_code are checked.
- Maps takes "latitude,longitude,zoom"; organic and business info take "latitude,longitude,radius" (metres).
- Maps `search_places` is sent false: DataForSEO says the default "might interfere with some local-intent
  queries", and every seller search is one.
- Google Ads volume is per task (up to 1,000 keywords) and capped at 12 live calls a minute an account; it takes
  a city or county location_code (coordinates fall back to the whole country).
- Labs (ideas, difficulty) is country level only.
- domain_intersection returns only domains linking to EVERY target; "links two of three rivals have" needs one
  call per pair.
- A keyword's "+" is decoded to a space by DataForSEO: it is sent as %2B.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://api.dataforseo.com/v3/"
US = 2840

# Confirmed location codes (DataForSEO's location lists, read 2026-12-07). Anything else: Client.location_code().
KNOWN_LOCATIONS = {
    "knoxville,tennessee,united states": 1026036,
    "maryville,tennessee,united states": 1026062,
    "knox county,tennessee,united states": 9059359,
    "blount county,tennessee,united states": 9059318,
    "united states": US,
}

# What a call should cost, to ask the cap BEFORE it is made. The response's own `cost` is what gets booked.
PRICES = {
    "serp_maps": 0.002, "serp_organic": 0.002, "serp_autocomplete": 0.002, "paa_click": 0.00015,
    "business_info": 0.0054, "backlinks_task": 0.024, "backlinks_row": 0.000036,
    "ads_volume_task": 0.09, "labs_task": 0.012, "labs_item": 0.00012, "lighthouse": 0.005,
}

# Task status codes: stop for good, retry after a pause, or read as "nothing found".
STOP = {40100, 40104, 40200, 40201, 40203, 40204, 40210}
RETRY = {40101, 40202, 40209, 50000, 50301, 50303}   # 40101: "Internal SE Server Error", seen live 2026-12-08
ADS_MAX_WORDS, ADS_MAX_CHARS = 10, 80   # Google's search volume tool refuses a longer keyword, and with it the batch
_ADS_BAD = re.compile(r"[^a-z0-9\s'&.\-]")
EMPTY = {40102}


class DataForSEOError(Exception):
    def __init__(self, code: int, message: str, path: str = ""):
        super().__init__("DataForSEO %s on %s: %s" % (code, path or "?", message))
        self.code, self.message, self.path = int(code or 0), str(message or ""), path

    @property
    def stop(self) -> bool:
        """True when no retry can help today: bad login, no money, the account's own daily cap."""
        return self.code in STOP


class Budget(Exception):
    """A cap refused the call before it was made (the run's max_usd or the team's day cap)."""


def credentials() -> tuple[str, str]:
    return (os.environ.get("DATAFORSEO_LOGIN") or "").strip(), (os.environ.get("DATAFORSEO_PASSWORD") or "").strip()


def ready() -> bool:
    login, password = credentials()
    return bool(login and password)


def _urllib_http(method: str, url: str, headers: dict, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return int(r.status), r.read()
    except urllib.error.HTTPError as e:
        return int(e.code), e.read() or b""


def _num(v) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _int(v) -> int | None:
    f = _num(v)
    return None if f is None else int(f)


def _kw(keyword: str) -> str:
    return str(keyword or "").replace("+", "%2B").strip()


_CRUMB = re.compile(r"(https?://[^\s›>]+)")


def site_of(it: dict) -> tuple[str, str, bool]:
    """(url, domain, exact) for one organic or People Also Ask item. Google now serves its own redirect links
    (https://google.com/goto?url=...) and DataForSEO then reports google.com as every result's domain (live
    2026-12-08: 9 of 9 results). The breadcrumb ("https://www.example.com > blog") or the site name carries the
    real site; exact is False when only the site, not the page's own address, could be read. Never fetch a page
    whose exact is False: the address is the site's home, not the result."""
    url = str(it.get("url") or "")
    dom = str(it.get("domain") or "").lower()
    if dom.removeprefix("www.") != "google.com" and "google.com/goto" not in url:
        return url, dom, True
    crumb = str(it.get("breadcrumb") or "").strip()
    m = _CRUMB.match(crumb)
    if m:
        base = m.group(1).rstrip("/")
        host = urllib.parse.urlparse(base).netloc.lower()
        if host and host.removeprefix("www.") != "google.com":
            return base + "/", host, False
    name = str(it.get("website_name") or "").strip()
    if name.lower().startswith("youtube"):
        return "https://www.youtube.com/", "www.youtube.com", False
    if re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", name.lower()):
        return "https://%s/" % name.lower(), name.lower(), False
    return "", "", False


def ads_keyword(text: str) -> str:
    """The keyword as Google's search volume tool takes it, or '' when it cannot be asked: lowercase, a symbol it
    refuses made a space, at most 10 words and 80 characters. One longer search fails the whole batch (40501,
    "Keyword text has too many words"), which on 2026-12-08 left 979 of 988 searches without a number."""
    k = " ".join(_ADS_BAD.sub(" ", str(text or "").lower()).split())
    if not k or len(k) > ADS_MAX_CHARS or len(k.split()) > ADS_MAX_WORDS:
        return ""
    return k


class Client:
    """One run's DataForSEO client. http(method, url, headers, body, timeout) -> (status, bytes) for tests."""

    def __init__(self, login: str | None = None, password: str | None = None, *, max_usd: float | None = None,
                 on_call=None, on_cost=None, http=None, timeout: float = 120.0, retries: int = 2, sleep=time.sleep):
        env_login, env_password = credentials()
        self.login = env_login if login is None else login
        self.password = env_password if password is None else password
        self.max_usd = max_usd
        self.on_call, self.on_cost = on_call, on_cost
        self.http = http or _urllib_http
        self.timeout, self.retries, self.sleep = timeout, retries, sleep
        self.spent = 0.0
        self.calls: list[dict] = []          # {path, usd} per call, for the run's ledger and its tests
        self._ads_last = 0.0
        self.volume_skipped: list[str] = []

    def ready(self) -> bool:
        return bool(self.login and self.password)

    # ---- transport --------------------------------------------------------------------------------
    def _headers(self) -> dict:
        token = base64.b64encode(("%s:%s" % (self.login, self.password)).encode("utf-8")).decode("ascii")
        return {"Authorization": "Basic " + token, "Content-Type": "application/json",
                "User-Agent": "SiftStack inbound (DataForSEO client)"}

    def _check(self, path: str, est: float) -> None:
        if not self.ready():
            raise Budget("DataForSEO is not set up (DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD)")
        if self.max_usd is not None and self.spent + est > self.max_usd + 1e-9:
            raise Budget("this run's DataForSEO limit of $%.2f is reached ($%.4f spent)" % (self.max_usd, self.spent))
        if self.on_call:
            self.on_call(path, est)

    def request(self, path: str, task: dict | None = None, *, method: str = "POST", est: float = 0.0) -> dict:
        """One live task. Returns the task object (status, cost, result[]). Raises DataForSEOError or Budget."""
        if est:
            self._check(path, est)
        elif not self.ready():
            raise Budget("DataForSEO is not set up (DATAFORSEO_LOGIN and DATAFORSEO_PASSWORD)")
        url = BASE + path.lstrip("/")
        body = json.dumps([task]).encode("utf-8") if method == "POST" else None
        last: DataForSEOError | None = None
        for attempt in range(self.retries + 1):
            try:
                status, raw = self.http(method, url, self._headers(), body, self.timeout)
            except OSError as exc:   # a dropped connection or a timeout (URLError, ConnectionResetError, ...)
                # Seen live 2026-12-08: WinError 10054 ended two paid sweeps at once. Retried like a server error; a
                # call whose answer never arrived may still be billed, and its cost is not booked here.
                last = DataForSEOError(0, "the connection dropped (%s)" % (getattr(exc, "reason", None) or exc), path)
                if attempt < self.retries:
                    self.sleep(5 * (attempt + 1))
                    continue
                raise last
            try:
                j = json.loads(raw.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                j = {}
            code = _int(j.get("status_code")) or (40100 if status == 401 else 40200 if status == 402 else status)
            if status != 200 or code not in (20000, 20100):
                last = DataForSEOError(code, j.get("status_message") or "HTTP %s" % status, path)
                if code in RETRY and attempt < self.retries:
                    self.sleep(5 * (attempt + 1))
                    continue
                raise last
            usd = float(_num(j.get("cost")) or 0.0)
            self.spent += usd
            self.calls.append({"path": path, "usd": usd})
            if self.on_cost and usd:
                self.on_cost(path, usd)
            tasks = j.get("tasks") or []
            t = tasks[0] if tasks else {}
            tcode = _int(t.get("status_code")) or 20000
            if tcode in EMPTY:
                return dict(t, result=[])
            if tcode not in (20000, 20100):
                last = DataForSEOError(tcode, t.get("status_message") or "", path)
                if tcode in RETRY and attempt < self.retries:
                    self.sleep(5 * (attempt + 1))
                    continue
                raise last
            return t
        raise last or DataForSEOError(0, "no answer", path)

    @staticmethod
    def _result(task: dict) -> dict:
        r = task.get("result") or []
        return (r[0] or {}) if r else {}

    @classmethod
    def _items(cls, task: dict) -> list:
        return list(cls._result(task).get("items") or [])

    # ---- account and places (free) ----------------------------------------------------------------------
    def account(self) -> dict:
        """Balance and total deposited (free; DataForSEO allows 6 reads a minute)."""
        t = self.request("appendix/user_data", method="GET")
        res = self._result(t)
        money = res.get("money") or {}
        return {"balance": _num(money.get("balance")), "total": _num(money.get("total")),
                "timezone": res.get("timezone") or ""}

    def location_code(self, name: str, *, kind: str = "serp") -> int | None:
        """A location_code for 'Knoxville,Tennessee,United States' (city, county or state; free read). kind
        'ads' reads the Google Ads list (no ZIP codes or neighborhoods)."""
        key = ",".join(p.strip() for p in str(name or "").lower().split(","))
        if key in KNOWN_LOCATIONS:
            return KNOWN_LOCATIONS[key]
        path = "keywords_data/google_ads/locations/us" if kind == "ads" else "serp/google/locations/us"
        t = self.request(path, method="GET")
        for row in t.get("result") or []:
            if ",".join(p.strip() for p in str(row.get("location_name") or "").lower().split(",")) == key:
                return _int(row.get("location_code"))
        return None

    # ---- SERP: maps, organic, autocomplete --------------------------------------------------------------
    def maps(self, keyword: str, lat: float, lng: float, *, zoom: int = 13, depth: int = 20,
             language: str = "en") -> list[dict]:
        """The map results a searcher standing at (lat, lng) sees, in SerpApi's local_results shape (position,
        title, place_id, data_cid, rating, reviews, type, types, address, phone, website, gps_coordinates) plus
        photos_count, claimed, hours, domain and source 'dataforseo'."""
        t = self.request("serp/google/maps/live/advanced", {
            "keyword": _kw(keyword), "location_coordinate": "%.7f,%.7f,%dz" % (lat, lng, max(3, min(21, int(zoom)))),
            "language_code": language, "depth": max(1, min(100, int(depth))), "search_places": False},
            est=PRICES["serp_maps"])
        out = []
        for it in self._items(t):
            if it.get("type") not in (None, "maps_search"):
                continue
            rating = it.get("rating") or {}
            cats = [c for c in [it.get("category")] + list(it.get("additional_categories") or []) if c]
            out.append({
                "position": _int(it.get("rank_group")) or len(out) + 1, "title": it.get("title") or "",
                "place_id": it.get("place_id") or "", "data_cid": str(it.get("cid") or ""),
                "rating": _num(rating.get("value")), "reviews": _int(rating.get("votes_count")),
                "type": it.get("category") or "", "types": cats, "address": it.get("address") or "",
                "phone": it.get("phone") or "", "website": it.get("url") or "", "domain": it.get("domain") or "",
                "gps_coordinates": {"latitude": _num(it.get("latitude")), "longitude": _num(it.get("longitude"))},
                "photos_count": _int(it.get("total_photos")), "claimed": it.get("is_claimed"),
                "hours": (it.get("work_hours") or {}).get("timetable"),
                "directory": bool(it.get("is_directory_item")), "source": "dataforseo"})
        return out

    def organic(self, keyword: str, *, location_code: int | None = None, lat: float | None = None,
                lng: float | None = None, radius_m: int = 20000, depth: int = 10, paa_clicks: int = 0,
                language: str = "en") -> dict:
        """Organic results: {organic: [{rank, url, domain, title, description, url_exact}], paa: [{question, url,
        domain, answer, url_exact}], related: [str], ai_overview: bool}. url_exact False means Google hid the page's
        address behind its own redirect and url is the site's home (site_of): read the domain, never fetch the url.
        paa_clicks (0 to 4) opens more questions ($0.00015 each)."""
        task = {"keyword": _kw(keyword), "language_code": language, "depth": max(10, min(100, int(depth)))}
        if lat is not None and lng is not None:
            task["location_coordinate"] = "%.7f,%.7f,%d" % (lat, lng, max(200, min(199999, int(radius_m))))
        else:
            task["location_code"] = int(location_code or US)
        if paa_clicks:
            task["people_also_ask_click_depth"] = max(1, min(4, int(paa_clicks)))
        est = PRICES["serp_organic"] * max(1, (task["depth"] + 9) // 10) + PRICES["paa_click"] * 4 * int(paa_clicks)
        t = self.request("serp/google/organic/live/advanced", task, est=est)
        out: dict = {"organic": [], "paa": [], "related": [], "ai_overview": False}
        for it in self._items(t):
            kind = it.get("type")
            if kind == "organic":
                url, dom, exact = site_of(it)
                out["organic"].append({"rank": _int(it.get("rank_group")), "url": url, "domain": dom,
                                       "title": it.get("title") or "", "description": it.get("description") or "",
                                       "url_exact": exact})
            elif kind == "people_also_ask":
                for q in it.get("items") or []:
                    ex = (q.get("expanded_element") or [{}])[0] or {}
                    url, dom, exact = site_of(ex)
                    out["paa"].append({"question": q.get("title") or "", "url": url, "domain": dom,
                                       "answer": ex.get("description") or "", "url_exact": exact})
            elif kind in ("related_searches", "people_also_search"):
                out["related"] += [s for s in (it.get("items") or []) if isinstance(s, str)]
            elif kind == "ai_overview":
                out["ai_overview"] = True
        return out

    def autocomplete(self, keyword: str, *, location_code: int | None = None, language: str = "en") -> list[str]:
        t = self.request("serp/google/autocomplete/live/advanced", {
            "keyword": _kw(keyword), "location_code": int(location_code or US), "language_code": language,
            "client": "gws-wiz"}, est=PRICES["serp_autocomplete"])
        return [str(it.get("suggestion")) for it in self._items(t) if it.get("suggestion")]

    # ---- Business Profile -------------------------------------------------------------------------------
    def business_info(self, *, cid: str = "", place_id: str = "", keyword: str = "", lat: float | None = None,
                      lng: float | None = None, radius_m: int = 20000, location_code: int | None = None,
                      language: str = "en") -> dict:
        """One Google Business Profile, by cid or place_id (a name can match the wrong business): categories,
        attributes, hours, photos, rating and its 1 to 5 spread, description, review topics. {} when not found."""
        key = ("cid:%s" % cid) if cid else ("place_id:%s" % place_id) if place_id else _kw(keyword)
        if not key:
            return {}
        task = {"keyword": key, "language_code": language}
        if lat is not None and lng is not None:
            task["location_coordinate"] = "%.7f,%.7f,%d" % (lat, lng, max(200, min(199999, int(radius_m))))
        else:
            task["location_code"] = int(location_code or US)
        t = self.request("business_data/google/my_business_info/live", task, est=PRICES["business_info"])
        items = self._items(t)
        if not items:
            return {}
        it = items[0]
        rating = it.get("rating") or {}
        attrs = it.get("attributes") or {}
        hours = ((it.get("work_time") or {}).get("work_hours") or {})
        return {
            "title": it.get("title") or "", "description": it.get("description") or "",
            "category": it.get("category") or "", "additional_categories": list(it.get("additional_categories") or []),
            "category_ids": list(it.get("category_ids") or []), "cid": str(it.get("cid") or ""),
            "place_id": it.get("place_id") or "", "address": it.get("address") or "", "phone": it.get("phone") or "",
            "website": it.get("url") or "", "domain": it.get("domain") or "", "photos_count": _int(it.get("total_photos")),
            "claimed": it.get("is_claimed"), "rating": _num(rating.get("value")), "reviews": _int(rating.get("votes_count")),
            "rating_distribution": dict(it.get("rating_distribution") or {}),
            "attributes": list(attrs.get("available_attributes") or []) if isinstance(attrs, dict) else [],
            "hours": hours.get("timetable"), "status": hours.get("current_status") or "",
            "review_topics": dict(it.get("place_topics") or {}), "lat": _num(it.get("latitude")),
            "lng": _num(it.get("longitude")), "source": "dataforseo"}

    # ---- Backlinks ---------------------------------------------------------------------------------------
    @staticmethod
    def _target(t: str) -> str:
        t = str(t or "").strip().lower()
        for p in ("https://", "http://"):
            if t.startswith(p):
                t = t[len(p):]
        t = t.split("/")[0]
        return t[4:] if t.startswith("www.") else t

    def backlinks_summary(self, target: str) -> dict:
        """How many sites link to a domain: {target, rank (0 to 100), backlinks, referring_domains,
        referring_main_domains (unique sites), nofollow_main_domains, spam_score, first_seen}."""
        tgt = self._target(target)
        t = self.request("backlinks/summary/live", {"target": tgt, "include_subdomains": True,
                                                     "rank_scale": "one_hundred", "internal_list_limit": 1},
                         est=PRICES["backlinks_task"] + PRICES["backlinks_row"])
        r = self._result(t)
        if not r:
            return {"target": tgt}
        return {"target": tgt, "rank": _int(r.get("rank")), "backlinks": _int(r.get("backlinks")),
                "referring_domains": _int(r.get("referring_domains")),
                "referring_main_domains": _int(r.get("referring_main_domains")),
                "nofollow_main_domains": _int(r.get("referring_main_domains_nofollow")),
                "spam_score": _int(r.get("backlinks_spam_score")), "first_seen": r.get("first_seen") or ""}

    def referring_domains(self, target: str, *, limit: int = 100) -> list[dict]:
        """The sites linking to a domain, strongest first: {domain, rank, backlinks, spam_score, first_seen,
        nofollow_share}."""
        lim = max(1, min(1000, int(limit)))
        t = self.request("backlinks/referring_domains/live", {
            "target": self._target(target), "limit": lim, "order_by": ["rank,desc"], "rank_scale": "one_hundred",
            "include_subdomains": True}, est=PRICES["backlinks_task"] + PRICES["backlinks_row"] * lim)
        out = []
        for it in self._items(t):
            refs = _int(it.get("referring_pages")) or 0
            nof = _int(it.get("referring_pages_nofollow")) or 0
            out.append({"domain": it.get("domain") or "", "rank": _int(it.get("rank")),
                        "backlinks": _int(it.get("backlinks")), "spam_score": _int(it.get("backlinks_spam_score")),
                        "first_seen": it.get("first_seen") or "",
                        "nofollow_share": round(nof / refs, 2) if refs else None})
        return out

    def domain_intersection(self, targets: list[str], *, exclude: list[str] = (), limit: int = 100) -> list[dict]:
        """Sites that link to EVERY target and to none of `exclude` (up to 20 targets, 10 excluded):
        {domain, rank, spam_score, backlinks: {target: count}}. For "two of three rivals", call it per pair."""
        tg = [self._target(x) for x in targets if x][:20]
        if len(tg) < 2:
            return []
        lim = max(1, min(1000, int(limit)))
        t = self.request("backlinks/domain_intersection/live", {
            "targets": {str(i + 1): d for i, d in enumerate(tg)},
            "exclude_targets": [self._target(x) for x in exclude if x][:10], "limit": lim,
            "rank_scale": "one_hundred", "include_subdomains": True},
            est=PRICES["backlinks_task"] + PRICES["backlinks_row"] * lim)
        out = []
        for it in self._items(t):
            per = it.get("domain_intersection") or {}
            first = next(iter(per.values()), {}) if isinstance(per, dict) else {}
            vals = [v for v in per.values() if isinstance(v, dict)] if isinstance(per, dict) else []
            # the share of that site's linking pages marked nofollow, across the targets; None when the answer
            # carries no page counts (the field names follow the docs and still need one live answer to confirm)
            pages = sum(_int(v.get("referring_pages")) or 0 for v in vals)
            nofollow = sum(_int(v.get("referring_pages_nofollow")) or 0 for v in vals)
            out.append({"domain": first.get("target") or it.get("domain") or "", "rank": _int(first.get("rank")),
                        "spam_score": _int(first.get("backlinks_spam_score")),
                        "backlinks": {tg[int(k) - 1]: _int(v.get("backlinks")) for k, v in per.items()
                                      if str(k).isdigit() and int(k) <= len(tg) and isinstance(v, dict)},
                        "nofollow_share": round(nofollow / pages, 3) if pages else None})
        return out

    def bulk_ranks(self, targets: list[str]) -> dict:
        """{domain: rank 0 to 100} for up to 1,000 domains in one task."""
        tg = [self._target(x) for x in targets if x][:1000]
        if not tg:
            return {}
        t = self.request("backlinks/bulk_ranks/live", {"targets": tg, "rank_scale": "one_hundred"},
                         est=PRICES["backlinks_task"] + PRICES["backlinks_row"] * len(tg))
        return {str(it.get("target") or ""): _int(it.get("rank")) for it in self._items(t)}

    def bulk_spam_scores(self, targets: list[str]) -> dict:
        """{domain: spam score 0 to 100} for up to 1,000 domains in one task."""
        tg = [self._target(x) for x in targets if x][:1000]
        if not tg:
            return {}
        t = self.request("backlinks/bulk_spam_score/live", {"targets": tg},
                         est=PRICES["backlinks_task"] + PRICES["backlinks_row"] * len(tg))
        return {str(it.get("target") or ""): _int(it.get("spam_score")) for it in self._items(t)}

    # ---- Keywords -----------------------------------------------------------------------------------------
    def search_volume(self, keywords: list[str], *, location_code: int, language: str = "en") -> dict:
        """Monthly Google searches in a city or county (location_code from location_code(); coordinates would
        fall back to the country): {keyword: {volume, cpc, competition, competition_index, monthly}}. A keyword
        Google gives no number for is left out, so a caller shows "no data", never 0. A keyword Google's tool cannot
        take (over 10 words or 80 characters: ads_keyword) is never sent, so it cannot fail the batch; those are
        listed in self.volume_skipped. Calls are spaced 5 s apart (DataForSEO allows 12 live Google Ads calls a
        minute an account)."""
        sent: dict[str, list[str]] = {}
        self.volume_skipped = []
        for k in dict.fromkeys(str(k).strip().lower() for k in keywords if str(k).strip()):
            a = ads_keyword(k)
            if a:
                sent.setdefault(a, []).append(k)
            else:
                self.volume_skipped.append(k)
        words = list(sent)
        out: dict = {}
        for i in range(0, len(words), 1000):
            wait = 5.0 - (time.monotonic() - self._ads_last)
            if self._ads_last and wait > 0:
                self.sleep(wait)
            t = self.request("keywords_data/google_ads/search_volume/live", {
                "keywords": words[i:i + 1000], "location_code": int(location_code), "language_code": language},
                est=PRICES["ads_volume_task"])
            self._ads_last = time.monotonic()
            for row in t.get("result") or []:
                if row.get("search_volume") is None:
                    continue
                said = str(row.get("keyword") or "").lower()
                data = {
                    "volume": _int(row.get("search_volume")), "cpc": _num(row.get("cpc")),
                    "competition": row.get("competition") or "", "competition_index": _int(row.get("competition_index")),
                    "monthly": [{"year": m.get("year"), "month": m.get("month"), "volume": m.get("search_volume")}
                                for m in (row.get("monthly_searches") or [])]}
                for orig in sent.get(ads_keyword(said)) or [said]:
                    out[orig] = data
        return out

    @staticmethod
    def _labs_row(it: dict) -> dict:
        info = it.get("keyword_info") or {}
        props = it.get("keyword_properties") or {}
        intent = it.get("search_intent_info") or {}
        return {"keyword": str(it.get("keyword") or "").lower(), "volume": _int(info.get("search_volume")),
                "cpc": _num(info.get("cpc")), "competition": _num(info.get("competition")),
                "difficulty": _int(props.get("keyword_difficulty")), "intent": intent.get("main_intent") or "",
                "scope": "country"}

    def keyword_ideas(self, seeds: list[str], *, location_code: int = US, language: str = "en",
                      limit: int = 200) -> list[dict]:
        """Searches related to the seeds with national volume, difficulty (0 to 100) and main intent (Labs is
        country level only): [{keyword, volume, cpc, competition, difficulty, intent, scope}]."""
        sd = [str(s).strip() for s in seeds if str(s).strip()][:200]
        if not sd:
            return []
        lim = max(1, min(1000, int(limit)))
        t = self.request("dataforseo_labs/google/keyword_ideas/live", {
            "keywords": sd, "location_code": int(location_code), "language_code": language, "limit": lim},
            est=PRICES["labs_task"] + PRICES["labs_item"] * lim)
        return [self._labs_row(it) for it in self._items(t) if it.get("keyword")]

    def related_keywords(self, seed: str, *, location_code: int = US, language: str = "en", depth: int = 2,
                         limit: int = 100) -> list[dict]:
        """The "searches related to" tree from one seed (depth 2 is about 72 searches), national numbers."""
        lim = max(1, min(1000, int(limit)))
        t = self.request("dataforseo_labs/google/related_keywords/live", {
            "keyword": str(seed or "").strip(), "location_code": int(location_code), "language_code": language,
            "depth": max(0, min(4, int(depth))), "limit": lim},
            est=PRICES["labs_task"] + PRICES["labs_item"] * lim)
        out = []
        for it in self._items(t):
            data = it.get("keyword_data") or it
            if data.get("keyword"):
                out.append(self._labs_row(data))
        return out

    def keyword_difficulty(self, keywords: list[str], *, location_code: int = US, language: str = "en") -> dict:
        """{keyword: difficulty 0 to 100} (national; a logarithmic scale for the top 10)."""
        words = list(dict.fromkeys(str(k).strip().lower() for k in keywords if str(k).strip()))[:1000]
        if not words:
            return {}
        t = self.request("dataforseo_labs/google/bulk_keyword_difficulty/live", {
            "keywords": words, "location_code": int(location_code), "language_code": language},
            est=PRICES["labs_task"] + PRICES["labs_item"] * len(words))
        return {str(it.get("keyword") or "").lower(): _int(it.get("keyword_difficulty")) for it in self._items(t)
                if it.get("keyword_difficulty") is not None}

    def search_intent(self, keywords: list[str], *, language: str = "en") -> dict:
        """{keyword: {label: informational|navigational|commercial|transactional, probability}}."""
        words = list(dict.fromkeys(str(k).strip().lower() for k in keywords if str(k).strip()))[:1000]
        if not words:
            return {}
        t = self.request("dataforseo_labs/google/search_intent/live", {"keywords": words, "language_code": language},
                         est=PRICES["labs_task"] + PRICES["labs_item"] * len(words))
        out = {}
        for it in self._items(t):
            ki = it.get("keyword_intent") or {}
            if it.get("keyword") and ki.get("label"):
                out[str(it["keyword"]).lower()] = {"label": ki.get("label"), "probability": _num(ki.get("probability"))}
        return out

    # ---- On-Page --------------------------------------------------------------------------------------------
    def lighthouse(self, url: str) -> dict:
        """Lighthouse category scores 0 to 100 for one page (PageSpeed Insights is the free path)."""
        t = self.request("on_page/lighthouse/live/json", {"url": url, "for_mobile": True}, est=PRICES["lighthouse"])
        cats = (self._result(t).get("categories") or {})
        def score(name):
            s = _num((cats.get(name) or {}).get("score"))
            return None if s is None else int(round(s * 100))
        return {"url": url, "performance": score("performance"), "accessibility": score("accessibility"),
                "best_practices": score("best-practices"), "seo": score("seo")}


def client(**kw) -> Client | None:
    """A client when DataForSEO is set up, else None (callers take their free path)."""
    c = Client(**kw)
    return c if c.ready() else None
