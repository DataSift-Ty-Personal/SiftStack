"""The map gap (Scout): the mapgap stage kind and the map_gap workflow. Zero network: a fake SerpApi, a fake
DataForSEO, a fake crawl, a fake speed test and fake AI answers stand in for every outside source; the
businesses, streets, phones and sites are invented; the agents database, runs folder and inbound history live
in the section's own temp folder.

The fakes (World, FakeSerp, FakeDFS) are shared with tests/test_inbound_mapgap.py.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

NOW = datetime(2026, 12, 7, 15, 40, tzinfo=timezone.utc)          # Monday the 7th, 10:40am Eastern
EMPLOYEES = {"analysis", "research", "sales", "ops", "inbound", "ads", "seo", "content"}
KEYWORDS = ["we buy houses", "sell my house fast", "cash home buyers"]

# The businesses on the invented map. "us" is the business the profile describes.
BUSINESSES = {
    "alpha": {"title": "Alpha Home Offers", "place_id": "pid-alpha", "data_cid": "101", "data_id": "0x1:0xa1",
              "website": "https://alpha-home-offers.example", "phone": "(865) 555-0111", "rating": 4.9, "reviews": 150,
              "lat": 35.9900, "lng": -83.9300, "address": "100 Example St, Knoxville, TN 37917",
              "types": ["Property investment company", "Real estate consultant", "Home builder"]},
    "bravo": {"title": "Bravo Cash Buyers", "place_id": "pid-bravo", "data_cid": "102", "data_id": "0x1:0xb2",
              "website": "https://bravo-cash-buyers.example", "phone": "(865) 555-0112", "rating": 4.8, "reviews": 121,
              "lat": 35.9300, "lng": -83.8800, "address": "200 Sample Rd, Knoxville, TN 37919",
              "types": ["Property investment company", "Real estate consultant"]},
    "charlie": {"title": "Charlie Property Partners", "place_id": "pid-charlie", "data_cid": "103", "data_id": "0x1:0xc3",
                "website": "https://charlie-property.example", "phone": "(865) 555-0113", "rating": 4.7, "reviews": 200,
                "lat": 35.7500, "lng": -83.9700, "address": "300 Demo Ave, Maryville, TN 37801",
                "types": ["Property investment company", "Real estate consultant", "Property management company"]},
    "delta": {"title": "Delta Homes", "place_id": "pid-delta", "data_cid": "104", "data_id": "0x1:0xd4",
              "website": "https://delta.example", "phone": "(865) 555-0114", "rating": 4.5, "reviews": 40,
              "lat": 36.0100, "lng": -83.8000, "address": "400 Test Ln, Knoxville, TN 37920",
              "types": ["Property investment company"]},
    "zillow": {"title": "Zillow Home Listings", "place_id": "pid-zillow", "data_cid": "105", "data_id": "0x1:0xe5",
               "website": "https://www.zillow.com/homes/", "phone": "(865) 555-0115", "rating": 4.0, "reviews": 9,
               "lat": 35.9700, "lng": -83.9200, "address": "500 Sample Rd, Knoxville, TN 37902",
               "types": ["Real estate agency"]},
    "us": {"title": "Sample Home Buyers", "place_id": "pid-us", "data_cid": "106", "data_id": "0x1:0xf6",
           "website": "https://sample-home-buyers.example", "phone": "(865) 555-0101", "rating": 4.6, "reviews": 34,
           "lat": 35.9606, "lng": -83.9207, "address": "600 Example St, Knoxville, TN 37917",
           "types": ["Real estate agency"]},
}
ORDER = {"we buy houses": ["alpha", "bravo", "zillow", "charlie", "us", "delta"],
         "sell my house fast": ["bravo", "alpha", "delta", "us", "charlie"],
         "cash home buyers": ["charlie", "alpha", "us", "bravo", "delta"]}
# key -> (reviews read, of them in the last 90 days, with an owner reply, about selling a house)
REVIEWS = {"alpha": (8, 8, 8, 3), "bravo": (8, 6, 7, 2), "charlie": (8, 7, 6, 4), "delta": (5, 2, 1, 1),
           "us": (4, 1, 0, 0), "zillow": (2, 0, 0, 0)}
SPEED = {"alpha-home-offers.example": 62, "bravo-cash-buyers.example": 55, "charlie-property.example": 71,
         "delta.example": 50, "sample-home-buyers.example": 31}
PHOTOS = {"alpha": 40, "bravo": 25, "charlie": 60, "delta": 12, "us": 6, "zillow": 3}
LINKS = {"alpha-home-offers.example": 85, "bravo-cash-buyers.example": 40, "charlie-property.example": 120,
         "delta.example": 9, "sample-home-buyers.example": 12}
BRAND = {"alpha home offers": 90, "bravo cash buyers": 50, "charlie property partners": 70, "sample home buyers": 10}
LISTED = {"alpha": {"facebook.com", "yelp.com", "bbb.org"}, "bravo": {"facebook.com", "yelp.com", "bbb.org"},
          "charlie": {"facebook.com", "yelp.com", "bbb.org"}, "delta": {"facebook.com"}, "us": {"facebook.com"}}
SITES = {
    "alpha-home-offers.example": ("We Buy Houses in Knoxville | Alpha Home Offers", "We buy houses in Knoxville",
                                  ["LocalBusiness"], 1,
                                  [("/sell-inherited-house/", "Sell an Inherited House in Knoxville"),
                                   ("/sell-rental-property/", "Sell a Rental Property With Tenants"),
                                   ("/maryville/", "We Buy Houses in Maryville")],
                                  ["https://www.youtube.com/@alphahomeoffers", "https://www.facebook.com/alphahomeoffers",
                                   "https://www.yelp.com/biz/alpha-home-offers"], "(865) 555-0111"),
    "bravo-cash-buyers.example": ("Sell Your House Fast in Knoxville | Bravo", "Cash home buyers in Knoxville",
                                  ["RealEstateAgent"], 2,
                                  [("/probate/", "Selling a House in Probate"),
                                   ("/divorce/", "Sell Your House During a Divorce"),
                                   ("/areas/maryville/", "Maryville")],
                                  ["https://youtube.com/@bravocash", "https://www.facebook.com/bravocash",
                                   "https://www.bbb.org/us/tn/bravo"], "(865) 555-0112"),
    "charlie-property.example": ("Cash Home Buyers Maryville TN | Charlie", "We buy houses in Maryville",
                                 ["LocalBusiness"], 1,
                                 [("/sell-house-needing-repairs/", "Sell a House That Needs Repairs"),
                                  ("/foreclosure/", "Selling a House Facing Foreclosure"),
                                  ("/knoxville/", "Knoxville")],
                                 ["https://www.youtube.com/@charlieproperty", "https://www.facebook.com/charlieproperty",
                                  "https://www.yelp.com/biz/charlie-property"], "(865) 555-0113"),
    "delta.example": ("Delta Homes", "Delta Homes", [], 0, [], [], "(865) 555-0114"),
    "sample-home-buyers.example": ("Sample Home Buyers", "Welcome", [], 0, [("/about/", "About Us")], [],
                                   "(865) 555-0101"),
}


def profile() -> dict:
    return {"business": {"name": "Sample Home Buyers", "site": "https://sample-home-buyers.example",
                         "phone": "(865) 555-0101", "lat": 35.9606, "lng": -83.9207, "place_id": "pid-us", "cid": "",
                         "address": {"street": "", "city": "Knoxville", "state": "TN", "zip": ""}},
            "service_area": {"state": "TN", "counties": ["Knox"], "cities": ["Knoxville", "Maryville"],
                             "neighborhoods": ["Fountain City"], "center": {"lat": 35.9606, "lng": -83.9207},
                             "radius_miles": 25},
            "keywords": {"core": list(KEYWORDS)}, "competitors": []}


class World:
    """The invented market. Change an attribute between two runs to make something move."""

    def __init__(self, *, us_reviews: int = 34, us_found: bool = True, now: datetime = NOW):
        self.us_reviews = us_reviews
        self.us_found = us_found
        self.now = now

    def biz(self, key: str) -> dict:
        b = dict(BUSINESSES[key])
        if key == "us":
            b["reviews"] = self.us_reviews
        return b

    def key_of(self, place_id: str = "", cid: str = "", data_id: str = "") -> str:
        for k, b in BUSINESSES.items():
            if (place_id and b["place_id"] == place_id) or (cid and b["data_cid"] == cid) or (data_id and b["data_id"] == data_id):
                return k
        return ""

    def rows(self, keyword: str) -> list[dict]:
        order = ORDER.get(keyword) or ORDER["we buy houses"]
        out = []
        for key in order:
            if key == "us" and not self.us_found:
                continue
            b = self.biz(key)
            out.append({"position": len(out) + 1, "title": b["title"], "place_id": b["place_id"], "data_cid": b["data_cid"],
                        "data_id": b["data_id"], "rating": b["rating"], "reviews": b["reviews"], "type": b["types"][0],
                        "types": list(b["types"]), "address": b["address"], "phone": b["phone"], "website": b["website"],
                        "gps_coordinates": {"latitude": b["lat"], "longitude": b["lng"]}})
        return out

    def place(self, key: str) -> dict:
        b = self.biz(key)
        out = {"title": b["title"], "place_id": b["place_id"], "data_id": b["data_id"], "type": list(b["types"]),
               "rating": b["rating"], "reviews": b["reviews"], "website": b["website"], "phone": b["phone"],
               "gps_coordinates": {"latitude": b["lat"], "longitude": b["lng"]}}
        if key == "us":
            out["unclaimed_listing"] = True
        else:
            out["operating_hours"] = {"monday": "9 AM to 6 PM", "tuesday": "9 AM to 6 PM"}
            out["description"] = "We buy houses in Knoxville for cash, as-is."
        return out

    def reviews(self, key: str) -> list[dict]:
        n, recent, replied, topic = REVIEWS.get(key, (0, 0, 0, 0))
        out = []
        for i in range(n):
            when = self.now - timedelta(days=(10 + i) if i < recent else (200 + i))
            text = "They bought my house as-is and the closing was easy." if i < topic else "Very friendly and helpful people."
            r = {"review_id": "%s-%d" % (key, i), "rating": 5, "snippet": text, "iso_date": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                 "user": {"name": "Reviewer %d" % i}}
            if i < replied:
                r["response"] = {"snippet": "Thank you for the kind words."}
            out.append(r)
        return out

    def organic(self) -> list[dict]:
        sites = ["alpha-home-offers.example", "www.zillow.com", "bravo-cash-buyers.example", "another-buyer.example",
                 "charlie-property.example", "news.example", "blog.example", "forum.example", "sample-home-buyers.example"]
        return [{"position": i + 1, "link": "https://%s/page" % s, "title": "Result %d" % (i + 1)} for i, s in enumerate(sites)]

    def site(self, url: str) -> dict:
        from inbound import nap
        dom = nap.domain(url)
        if dom not in SITES:
            return {"site": {"start": "https://" + dom, "issues": ["no pages"]}, "pages": []}
        title, h1, schema, tel, pages, links, phone = SITES[dom]
        home = "https://%s/" % dom
        body = "<html><head><title>%s</title></head><body><h1>%s</h1><p>Call %s</p>%s</body></html>" % (
            title, h1, phone, "".join('<a href="%s">link</a>' % u for u in links))
        rows = [{"url": home, "status": 200, "title": title, "h1": [h1], "tel_links": tel, "schema_types": schema}]
        rows += [{"url": "https://%s%s" % (dom, path), "status": 200, "title": t, "h1": [t], "tel_links": 0, "schema_types": []}
                 for path, t in pages]
        return {"site": {"start": "https://" + dom, "sitemap": 0, "issues": []}, "pages": rows, "html": {home: body},
                "crawled": len(rows)}

    def speed(self, url: str):
        from inbound import nap
        v = SPEED.get(nap.domain(url))
        return (v, "") if v is not None else (None, "PageSpeed Insights gave no score")

    def ask(self, engine: str, prompt: str) -> dict:
        if engine == "google_ai_mode":
            return {"text": "Local options include Alpha Home Offers and Bravo Cash Buyers.",
                    "urls": ["https://www.bbb.org/example"], "usd": 0.01}
        if "who buys" in prompt:
            return {"text": "Charlie Property Partners buys houses as-is around the city.", "urls": [], "usd": 0.004}
        return {"text": "You can list with an agent or sell to a local buyer.", "urls": [], "usd": 0.004}


class FakeSerp:
    """serp.SerpApi's methods over the World. Each paid search asks on_search first, like the real client."""

    def __init__(self, world: World, key: str = "test-serpapi"):
        self.world, self.key = world, key
        self.usd, self.paid, self.cached = 0.01, 0, 0
        self.on_search = None
        self.calls: list[tuple] = []

    def ready(self) -> bool:
        return bool(self.key)

    def _pay(self, engine: str, what: tuple) -> None:
        self.calls.append(what)
        if self.on_search:
            self.on_search(engine, self.usd)
        self.paid += 1

    def search(self, params: dict, *, fresh: bool = False) -> dict:
        self._pay(str(params.get("engine") or "google"), ("search", params.get("engine")))
        return {}

    def maps(self, q, lat, lng, zoom=13, start=0, hl="en", gl="us", fresh=False) -> dict:
        self._pay("google_maps", ("maps", q, round(lat, 4), round(lng, 4)))
        return {"local_results": self.world.rows(q)}

    def place(self, place_id, hl="en", fresh=False) -> dict:
        self._pay("google_maps", ("place", place_id))
        key = self.world.key_of(place_id=place_id)
        return {"place_results": self.world.place(key)} if key else {}

    def reviews(self, data_id="", place_id="", sort_by="newestFirst", next_page_token="", hl="en", fresh=True) -> dict:
        self._pay("google_maps_reviews", ("reviews", data_id or place_id))
        key = self.world.key_of(place_id=place_id, data_id=data_id)
        return {"reviews": self.world.reviews(key)}

    def google(self, q, location="", num=10, gl="us", hl="en", start=0, fresh=False) -> dict:
        self._pay("google", ("google", q))
        return {"organic_results": self.world.organic()}


class FakeDFS:
    """dataforseo.Client's methods over the World, each booking its list price to spent."""

    def __init__(self, world: World, max_usd: float = 0.50):
        from inbound import dataforseo
        self.world, self.max_usd, self.prices = world, max_usd, dict(dataforseo.PRICES)
        self.spent = 0.0
        self.calls: list[dict] = []

    def ready(self) -> bool:
        return True

    def _pay(self, path: str, usd: float) -> None:
        from inbound import dataforseo
        if self.spent + usd > self.max_usd + 1e-9:
            raise dataforseo.Budget("this run's DataForSEO limit of $%.2f is reached" % self.max_usd)
        self.spent += usd
        self.calls.append({"path": path, "usd": usd})

    def maps(self, keyword, lat, lng, *, zoom=13, depth=20, language="en") -> list[dict]:
        self._pay("serp/google/maps/live/advanced", self.prices["serp_maps"])
        out = []
        for r in self.world.rows(keyword):
            key = self.world.key_of(place_id=r["place_id"])
            r = dict(r, source="dataforseo", photos_count=PHOTOS.get(key), claimed=key != "us",
                     hours={"monday": [{"open": "09:00"}]} if key != "us" else None, directory=False)
            r.pop("data_id", None)
            out.append(r)
        return out

    def business_info(self, *, cid="", place_id="", keyword="", lat=None, lng=None, radius_m=20000, location_code=None,
                      language="en") -> dict:
        self._pay("business_data/google/my_business_info/live", self.prices["business_info"])
        key = self.world.key_of(place_id=place_id, cid=cid)
        if not key:
            return {}
        b = self.world.biz(key)
        return {"title": b["title"], "description": "" if key == "us" else "We buy houses in Knoxville for cash.",
                "category": b["types"][0], "additional_categories": b["types"][1:], "cid": b["data_cid"],
                "place_id": b["place_id"], "address": b["address"], "phone": b["phone"], "website": b["website"],
                "photos_count": PHOTOS.get(key), "claimed": key != "us", "rating": b["rating"], "reviews": b["reviews"],
                "hours": {"monday": [{"open": "09:00"}]} if key != "us" else None,
                "review_topics": {"sell house": 3} if key != "us" else {}, "lat": b["lat"], "lng": b["lng"]}

    def backlinks_summary(self, target: str) -> dict:
        self._pay("backlinks/summary/live", self.prices["backlinks_task"] + self.prices["backlinks_row"])
        return {"target": target, "referring_main_domains": LINKS.get(target)}

    def location_code(self, name: str, *, kind: str = "serp"):
        return 9059359 if "knox county" in name.lower() else None

    def search_volume(self, keywords, *, location_code, language="en") -> dict:
        self._pay("keywords_data/google_ads/search_volume/live", self.prices["ads_volume_task"])
        return {k: {"volume": BRAND[k]} for k in keywords if k in BRAND}

    def organic(self, keyword, *, location_code=None, lat=None, lng=None, radius_m=20000, depth=10, paa_clicks=0,
                language="en") -> dict:
        from inbound import nap
        self._pay("serp/google/organic/live/advanced", self.prices["serp_organic"])
        if keyword.startswith("site:"):
            dom = keyword.split()[0][5:]
            hits = []
            for key, b in BUSINESSES.items():
                if b["title"].lower() in keyword.lower() and dom in LISTED.get(key, set()):
                    hits.append({"rank": 1, "url": "https://www.%s/biz/%s" % (dom, key), "domain": "www." + dom,
                                 "title": "%s, Knoxville" % b["title"], "description": ""})
            return {"organic": hits, "paa": [], "related": [], "ai_overview": False}
        return {"organic": [{"rank": r["position"], "url": r["link"], "domain": nap.domain(r["link"]), "title": r["title"],
                             "description": ""} for r in self.world.organic()], "paa": [], "related": [], "ai_overview": False}

    def lighthouse(self, url: str) -> dict:
        from inbound import nap
        self._pay("on_page/lighthouse/live/json", self.prices["lighthouse"])
        return {"url": url, "performance": SPEED.get(nap.domain(url))}


# ---------------------------------------------------------------------- the section
def run(check, tmp: Path) -> None:
    from . import store
    keep = (config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE)
    names = ("INBOUND_PROFILE_JSON", "INBOUND_DATA_DIR", "SERPAPI_KEY", "OPENROUTER_API_KEY", "INBOUND_DAILY_USD",
             "INBOUND_SERPAPI_DAILY", "DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_SPEND_WHEN_DRY",
             "INBOUND_DATAFORSEO_DAILY_USD")
    env_keep = {k: os.environ.get(k) for k in names}
    config.DATA_DIR = Path(tmp) / "mapgap"
    config.DB_PATH = config.DATA_DIR / "agents.db"
    config.RUNS_DIR = config.DATA_DIR / "runs"
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["INBOUND_DATA_DIR"] = str(config.DATA_DIR / "inbound")
    os.environ["INBOUND_PROFILE_JSON"] = json.dumps(profile())
    os.environ["SERPAPI_KEY"] = "test-serpapi"
    os.environ["OPENROUTER_API_KEY"] = "test-openrouter"
    os.environ["INBOUND_DAILY_USD"] = "10"
    os.environ["INBOUND_SERPAPI_DAILY"] = "400"
    for k in ("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD", "INBOUND_SPEND_WHEN_DRY"):
        os.environ.pop(k, None)
    store.init()
    added, saved = _register()
    stand = _stand_ins()
    try:
        _checks(check)
    finally:
        _restore(stand)
        _unregister(added, saved)
        config.DATA_DIR, config.DB_PATH, config.RUNS_DIR, config.MODE = keep
        for k, v in env_keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _register():
    from .autopilot import inbound_mapgap as im
    from .autopilot import policy, registry, sweep
    added = [k for k in im.KINDS if k not in registry.EXTRA]
    saved = (policy.KINDS, dict(policy.SPEND_BY_KIND), policy.NO_PRESETS, set(sweep.REPORT_KINDS))
    for k in added:
        registry.EXTRA[k] = im.KINDS[k]
    if added:
        policy.KINDS = policy.KINDS + tuple(added)
        policy.SPEND_BY_KIND.update({k: im.KINDS[k][2] for k in added})
        policy.NO_PRESETS = policy.NO_PRESETS + tuple(k for k in added if not im.KINDS[k][3])
        sweep.REPORT_KINDS.update(k for k in added if im.KINDS[k][4])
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


def _stand_ins() -> dict:
    from .autopilot import inbound_mapgap as im
    from .autopilot import inbound_seo as seo
    from .workflows import map_gap
    return {"im": {k: getattr(im, k) for k in ("SERP", "DFS", "CRAWL", "SPEED", "ASK", "OWN", "CRAWL_DELAY")},
            "seo": {"PROFILE": seo.PROFILE, "GOOGLE": seo.GOOGLE}, "wf": {"NOW": map_gap.NOW}}


def _restore(stand: dict) -> None:
    from .autopilot import inbound_mapgap as im
    from .autopilot import inbound_seo as seo
    from .workflows import map_gap
    for k, v in stand["im"].items():
        setattr(im, k, v)
    for k, v in stand["seo"].items():
        setattr(seo, k, v)
    map_gap.NOW = stand["wf"]["NOW"]


def asker(world: World, serp: FakeSerp):
    """The AI answers stand-in: Google's AI Mode is a paid SerpApi search, like the real aivis call."""
    def ask(engine: str, prompt: str) -> dict:
        if engine == "google_ai_mode":
            serp._pay("google_ai_mode", ("ai_mode", prompt))
        return world.ask(engine, prompt)
    return ask


def _use(world: World, *, dfs: bool = False):
    from .autopilot import inbound_mapgap as im
    serp = FakeSerp(world)
    im.SERP, im.CRAWL, im.SPEED, im.ASK = serp, world.site, world.speed, asker(world, serp)
    im.DFS = FakeDFS(world) if dfs else False
    im.OWN, im.CRAWL_DELAY = {}, 0
    return serp


def _block(mode: str = "plan", **extra) -> dict:
    b = {"kind": "mapgap", "owner": "seo", "mode": mode, "schedule": ["%s Mon 09:40" % d for d in
                                                                      ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th")],
         "keywords": [], "max_usd": 0.5, "directories": True, "ai_check": True, "nearby": True, "max_searches": 30,
         "daily_usd": 2.0}
    b.update(extra)
    return b


def _pol(block: dict):
    from .autopilot import policy
    pb = {"business": {"tz": "America/New_York", "hours": "09:00-18:00", "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]},
          "caps": {"daily_usd": 25, "record_usd": 1.0}, "people": {"callers": ["Sam"]},
          "stages": {"inbound_map_gap": block}}
    return policy.parse(pb, EMPLOYEES)


def _refused(block: dict) -> bool:
    from .autopilot import policy
    try:
        _pol(block)
    except policy.PolicyError:
        return True
    return False


def _checks(check) -> None:
    from inbound import history, mapgap
    from .autopilot import sweep
    from .workflows import map_gap

    check(not _refused(_block()), "a well-formed inbound_map_gap block loads")
    check(_refused(_block(max_usd="lots")), "a max_usd that is not a number is refused when the playbook loads")
    check(_refused(_block(max_searchs=10)), "a near-miss typo of max_searches is refused with the right name")
    check(_refused(_block(nearby=[{"name": "Fountain City"}])), "a nearby place with no coordinates is refused")
    check(not _refused(_block(nearby=[{"name": "Fountain City", "lat": 36.03, "lng": -83.93}])),
          "a nearby list of named places with coordinates loads")

    world = World()
    serp = _use(world)
    out = sweep.run("inbound_map_gap", crm=object(), now=NOW, pol=_pol(_block()), sources={}, scorer=object())
    check(out.head.startswith("Would compare us with the three businesses above us on Google Maps"),
          "plan mode says what it would compare")
    check(" SerpApi searches" in out.head and "about $" in out.head, "plan mode says the searches and the dollars")
    check(serp.calls == [], "plan mode makes no search at all")
    check(history.snapshots("map_gap") == [], "plan mode keeps no run")
    check(any("never run yet" in ln for ln in out.lines), "plan mode says when the last run was (never, here)")

    config.MODE = "live"
    live = sweep.run("inbound_map_gap", crm=object(), now=NOW, pol=_pol(_block("live")), sources={}, scorer=object())
    text = "\n".join([live.head] + live.lines + live.problems)
    check(live.head.startswith("For 'we buy houses' you are #5 on Google Maps; the three above you are Alpha Home Offers, "
                               "Bravo Cash Buyers and Charlie Property Partners."),
          "live, the head names our place and the three ahead of us most often")
    check(len([p for p in live.problems if p.startswith("Map gap, step")]) == 3,
          "the top three actions go out as the team's work")
    check("never offer anything in return" in text or "Change your main category" in text,
          "an action carries the plan's own words")
    check("Dashboard: " in text, "the dashboard is linked")
    check(any(ln.endswith("Next check Jan 4.") for ln in live.lines) and mapgap.latest().get("next_scheduled") is True,
          "the live run names the day its own schedule runs it next (the first Monday, Jan 4)")
    snaps = history.snapshots("map_gap")
    check(len(snaps) == 1 and snaps[0]["main_keyword"] == "we buy houses", "the month's run is kept for next month")
    rv = mapgap.latest_rivals()
    check([r["name"] for r in rv] == ["Alpha Home Offers", "Bravo Cash Buyers", "Charlie Property Partners"]
          and set(rv[0]) == {"name", "website", "domain", "place_id", "cid", "rank"},
          "latest_rivals hands the other builders the three rivals in the contract shape")
    run1 = mapgap.latest()
    off = {c["id"]: c for c in run1["checks"]}
    check(off["links_to_them"]["verdict"] == "no_data" and "connect DataForSEO" in off["links_to_them"]["note"],
          "with no DataForSEO the off-site checks read no data and say what would measure them")
    check(off["reviews_total"]["verdict"] == "gap" and off["rating"]["verdict"] == "level",
          "121 reviews against our 34 is a gap; 4.6 stars against a lowest of 4.7 is level")
    ids = [c["id"] for c in run1["checks"]]
    check("dir_facebook" in ids and "dir_yelp" in ids and "dir_bbb" in ids,
          "the three directories the rivals link to most are the ones checked")
    check(run1["cost"]["serpapi_searches"] > 0 and run1["cost"]["dataforseo_usd"] == 0,
          "the run counts its SerpApi searches and spends nothing on DataForSEO it does not have")

    world.us_reviews = 125
    later = NOW + timedelta(days=31)
    live2 = sweep.run("inbound_map_gap", crm=object(), now=later, pol=_pol(_block("live")), sources={}, scorer=object())
    check(any(ln.startswith("Done: you have 125 total reviews, their lowest was 121") for ln in live2.lines),
          "a month later the run says which action is done, with both numbers")
    check(len(history.snapshots("map_gap")) == 2, "each month's run is kept")

    config.MODE = "dry"
    map_gap.NOW = later + timedelta(hours=2)
    _use(world)
    res = map_gap.run({"id": 71, "payload": json.dumps({"inputs": {}})})
    check(res.get("ok") and res.get("reused"), "asked again inside 12 hours, the workflow answers from the saved run")
    shown = map_gap.render({"id": 71}, res)
    check(len(shown.splitlines()) <= 12 and "Dashboard: " in shown and "Done when: " in shown,
          "the Slack answer fits in 12 lines with the actions, their done-when and the files")
    check(res.get("files") == ["map_gap.html", "checks.csv", "actions.csv", "map_gap.json"],
          "the dashboard, both CSVs and the run's JSON are written")

    fresh = _use(World())
    blocked = map_gap.run({"id": 72, "payload": json.dumps({"inputs": {"refresh": "yes", "keyword": "cash buyers near me"}})})
    check(not blocked.get("ok") and "does not spend (dry)" in blocked.get("problem", "")
          and "A full run would make" in blocked.get("problem", ""),
          "on a dry box with nothing saved, the workflow says it does not spend and what a full run would cost")
    check(fresh.paid == 0, "and it paid for no search")

    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    _use(World())
    named = map_gap.run({"id": 73, "payload": json.dumps({"inputs": {
        "rivals": "Charlie Property Partners, delta.example, Nonexistent Buyers", "refresh": "yes"}})})
    os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    check(named.get("ok"), "with INBOUND_SPEND_WHEN_DRY=1 the workflow runs on a dry box")
    r3 = mapgap.latest()
    names = [r["name"] for r in r3["rivals"]]
    check(names == ["Charlie Property Partners", "Delta Homes", "Nonexistent Buyers"],
          "named rivals are matched by name and by website; one not on the map keeps its place")
    check(r3.get("next_scheduled") is False and any("Check again around" in ln for ln in named.get("lines") or []),
          "an ask is not on a schedule, so it suggests a month on instead of naming a next check")
    ghost = r3["rivals"][2]
    check(ghost["values"].get("reviews_total") is None and "not found on the map" in ghost["why"].get("reviews_total", ""),
          "a named rival not on the map keeps every map value empty, with the reason")

    _use(World(), dfs=True)
    os.environ["INBOUND_SPEND_WHEN_DRY"] = "1"
    paid = map_gap.run({"id": 74, "payload": json.dumps({"inputs": {"refresh": "yes"}})})
    os.environ.pop("INBOUND_SPEND_WHEN_DRY", None)
    r4 = mapgap.latest()
    c4 = {c["id"]: c for c in r4["checks"]}
    check(paid.get("ok") and c4["links_to_them"]["verdict"] in ("gap", "between", "level", "strength")
          and c4["photos"]["us"] == 6, "with DataForSEO the off-site checks and the photo counts are measured")
    check(0 < r4["cost"]["dataforseo_usd"] <= 0.5, "DataForSEO stays inside the run's $0.50 cap")
