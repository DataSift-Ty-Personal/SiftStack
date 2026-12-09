"""The map gap: the three businesses ranked above us in Google Maps for the money searches, compared with us
on about thirty checks, an action plan that copies only what all three do, a four-tab dashboard and, a month
later, what moved.

Portable: standard library plus the inbound package, so the local-rank-grid skill carries this file. The
top-level imports are nap, geo and rankgrid; everything else is imported where it is used.

The rule, the same for every check:
- yes or no: a gap only when all three have it and we don't. Two of three is "worth a look", shown and never
  counted; one alone is nothing; we have it and none of them do is a strength.
- a number: a gap only when we are below the LOWEST of the three (above the highest when lower is better) by
  more than 5%. Within 5% of that boundary is level; ahead of all three by more than 5% is a strength.
- any rival's value unknown: "partly checked", never counted. Our own value unknown: "no data", with what
  would measure it. Missing data is never 0.
- when our own listing is not in the first 20 places at all, nothing is called a gap or a strength: every
  check shows what all three have, worded as what you need (blueprint mode).
Nobody outside Google knows how Maps ranks, so every finding is a difference, never a cause, and nothing here
promises a position. Anything a rival does that breaks Google's rules goes in a "don't copy" list.

Where the facts come from, best first: DataForSEO when it is set up (map results, the business profile,
backlinks, searches for each name, directory and plain searches, Lighthouse), else SerpApi (map results, the
public listing). Reviews always come through SerpApi (DataForSEO's reviews are queued tasks, never live) or
the Business Profile API for our own listing. Websites come from our own polite crawl (robots obeyed) and
PageSpeed Insights, both free. AI answers come from Google's AI Mode and one web-searching model; the
business's name never goes into a question.
"""
from __future__ import annotations

import csv
import html
import itertools
import json
import math
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

from . import geo, nap, rankgrid

SOURCE = "map_gap"            # the inbound history source each run is saved under
VERSION = 1
DEPTH = 20                    # places read a map search
ZOOM = 13
LEVEL = 0.05                  # within 5% of the boundary is level
NEXT_DAYS = 30                # the next check, a month on
MAX_RIVALS = 3
MAX_NEARBY = 5
PER_BUCKET = 9                # actions ranked 1 to 9 in each bucket; the rest wait under "after these"
PAGES = 12                    # pages crawled on each site
FULL_PAGE = 8                 # reviews on the first page of a SerpApi review read
MODEL_USD = 0.02              # what one model answer is planned at (the AI answers check's own figure)
CACHE_HOURS = 12.0            # a run asked again inside this window is answered from the saved run
INF = float("inf")
DEFAULT_KEYWORDS = ("we buy houses", "sell my house fast", "cash home buyers")
GOOGLE_AI_MODE = "google_ai_mode"         # the same engine name as inbound.aivis
QUESTIONS = ("who buys houses for cash in {city}", "best way to sell my house fast in {city}")
AI_MODE_QUESTIONS = 1         # Google's AI Mode costs a search an answer, so it is asked the first question only

# Directories and portals: never a rival, whatever the map shows.
DIRECTORY_DOMAINS = ("zillow.com", "realtor.com", "redfin.com", "trulia.com", "yelp.com", "facebook.com", "bbb.org",
                     "angi.com", "homeadvisor.com", "thumbtack.com", "nextdoor.com", "yellowpages.com")
# The directories checked for a listing (key, name, domain), in the order a tie is broken.
DIRECTORIES = (("yelp", "Yelp", "yelp.com"), ("bbb", "BBB", "bbb.org"), ("facebook", "Facebook", "facebook.com"),
               ("nextdoor", "Nextdoor", "nextdoor.com"), ("angi", "Angi", "angi.com"),
               ("yellowpages", "Yellow Pages", "yellowpages.com"))

# Mirrors of agents.autopilot.inbound_seo.RISKY and NOT_CATEGORIES (a test keeps them in step; this file cannot
# import the agents package): categories a home buying company is never told to take.
RISKY = {"foreclosure service": "it implies foreclosure rescue services, which state foreclosure-rescue laws regulate "
                                "(Tennessee: Tenn. Code 47-18-5401 et seq.)",
         "real estate agency": "it needs a real estate firm license",
         "real estate agent": "it needs a real estate license"}
NOT_CATEGORIES = ("Real estate investor", "Home buyer", "Property buyer", "We buy houses", "Real estate investing service")
# A mirror of inbound.compliance.NAME_SALES (a test keeps them in step): a sales phrase in a business name.
NAME_SALES = re.compile(r"\b(we buy|cash|sell|selling|fast|offer|offers|houses for cash|home buyers? near)\b", re.I)

SELLER_PHRASE = re.compile(r"\b(we buy (houses|homes|property)|buys? (houses|homes)|buying (houses|homes)|"
                           r"sell (your|my|a) (house|home|property)|cash (offers?|for (your )?(houses?|homes?))|"
                           r"cash home buyers?|home buyers?|house buyers?|as[- ]is)\b", re.I)
SELLER_TOPIC = re.compile(r"\b(sell|sold|selling|sale)\b[^.!?]{0,60}\b(house|home|property|condo|land)\b|"
                          r"\b(house|home|property)\b[^.!?]{0,60}\b(sell|sold|selling|sale)\b|\bcash offer\b|"
                          r"\bclosing\b|\bclosed on\b|\brepairs?\b|\bas[- ]is\b", re.I)
SITUATION_WORDS = re.compile(r"\binherit\w*|\bprobat\w*|(?<!real )\bestates?\b|\bexecutor\b|\bheirs?\b|\bdivorc\w*|"
                             r"\bforeclos\w*|\bbehind on\b|\bback taxes\b|\btax (lien|sale)\b|\brentals?\b|\btenants?\b|"
                             r"\blandlords?\b|\brepairs?\b|\bfixer\b|\bfire damage\w*|\bwater damage\w*|\bmold\b|"
                             r"\bhoard\w*|\bcode violation\w*|\bvacant\b|\brelocat\w*|\bdownsiz\w*|\bjob transfer\b|"
                             r"\bout of state\b", re.I)
LOCATION_PATH = re.compile(r"/(locations?|areas?|service-areas?|areas-we-serve|cities|city|counties|county)/", re.I)
LOCAL_TYPES = {"LocalBusiness", "ProfessionalService", "RealEstateAgent", "HomeAndConstructionBusiness",
               "GeneralContractor", "RoofingContractor", "HousePainter", "Plumber", "Electrician", "HVACBusiness",
               "MovingCompany", "FinancialService", "LegalService", "Attorney", "Notary", "AccountingService",
               "InsuranceAgency", "EmploymentAgency", "AutomotiveBusiness", "Store", "SelfStorage", "LodgingBusiness",
               "FoodEstablishment", "MedicalBusiness", "HealthAndBeautyBusiness", "EntertainmentBusiness",
               "SportsActivityLocation", "TravelAgency", "RecyclingCenter", "ChildCare", "DryCleaningOrLaundry",
               "EmergencyService", "ShoppingCenter", "TouristInformationCenter", "AnimalShelter"}
# Words every home buyer's name is made of: they prove nothing when matching a name typed by a person.
GENERIC_NAME_WORDS = {"we", "buy", "buys", "buyer", "buyers", "home", "homes", "house", "houses", "property", "properties",
                      "cash", "offer", "offers", "sell", "fast", "llc", "inc", "co", "company", "group", "the", "of",
                      "and", "real", "estate", "investment", "investments", "investors", "solutions", "team", "www",
                      "com", "net"}
LEGAL_SUFFIX = re.compile(r"\b(llc|l\.l\.c|inc|co|corp|corporation|ltd|pllc|lp|llp)\b\.?", re.I)

BUCKETS = {"now": "Fix this week", "time": "Takes time", "skip": "Don't copy", "cant": "Can't change"}
BUCKET_ORDER = ("Fix this week", "Takes time", "Don't copy", "Can't change")
VERDICTS = {"gap": "Gap", "strength": "Strength", "worth_look": "Worth a look", "level": "Level", "between": "Between",
            "none": "No pattern", "partly": "Partly checked", "no_data": "No data", "dont_copy": "Don't copy",
            "cant": "Can't change", "need": "What you need", "met": "You meet it"}
GHOST = "not found on the map for these searches"   # the reason every map value of an unmatched named rival carries

# id, group, kind, effort, priority, lower is better, label, how to check by hand, what would measure it
_CHECKS = [
    ("main_category", "Profile", "category", "now", 1, False, "Main category",
     "Open the listing on Google Maps: the category is the line under the name.",
     "needs DataForSEO, the Business Profile API or a SerpApi place lookup"),
    ("extra_categories", "Profile", "number", "now", 2, False, "Extra categories",
     "Google shows only some on the listing; the Business Profile API or DataForSEO reads them all.",
     "needs DataForSEO or the Business Profile API"),
    ("rating", "Profile", "number", "time", 3, False, "Star rating", "The stars beside the name on Google Maps.",
     "needs a map search (SerpApi or DataForSEO)"),
    ("reviews_total", "Profile", "number", "time", 4, False, "Total reviews",
     "The count beside the stars on Google Maps.", "needs a map search (SerpApi or DataForSEO)"),
    ("reviews_90d", "Profile", "number", "time", 3, False, "Reviews in the last 90 days",
     "Sort the reviews by newest and count the ones under three months old.", "needs a SerpApi key (SERPAPI_KEY)"),
    ("reply_share", "Profile", "number", "now", 5, False, "Newest reviews with an owner reply",
     "Sort the reviews by newest and count the ones with a response from the owner.", "needs a SerpApi key (SERPAPI_KEY)"),
    ("reviews_topic", "Profile", "yesno", "time", 2, False, "Reviews talk about selling a house",
     "Read the newest reviews: do sellers mention the sale, the offer, closing or repairs?",
     "needs a SerpApi key (SERPAPI_KEY)"),
    ("photos", "Profile", "number", "now", 4, False, "Photos on the listing",
     "Open Photos on the listing; the All tab shows the count.", "connect DataForSEO"),
    ("description", "Profile", "yesno", "now", 6, False, "Description says what they do or where",
     "Read the From the business text on the listing.", "needs DataForSEO or the Business Profile API"),
    ("hours", "Profile", "yesno", "now", 7, False, "Hours listed", "Hours show under the address on the listing.",
     "needs DataForSEO or a SerpApi place lookup"),
    ("claimed", "Profile", "yesno", "now", 1, False, "Listing claimed by its owner",
     "An unclaimed listing shows Own this business? under its details.", "connect DataForSEO"),
    ("website_linked", "Profile", "yesno", "now", 3, False, "Website on the listing",
     "A Website button shows on the listing.", "needs a map search (SerpApi or DataForSEO)"),
    ("distance_mi", "Profile", "number", "cant", 9, True, "Miles from where the searches were made",
     "Measure from your pin to theirs on Google Maps.", "needs a map search (SerpApi or DataForSEO)"),
    ("name_keywords", "Profile", "yesno", "skip", 9, False, "Name carries a place or a sales phrase",
     "Read the name on the listing.", "needs a map search (SerpApi or DataForSEO)"),
    ("title_phrase_place", "Website", "yesno", "now", 2, False, "Home page title has a seller phrase and a place",
     "Open the home page: the title is the text on the browser tab.", "needs a website that answers"),
    ("local_schema", "Website", "yesno", "now", 3, False, "LocalBusiness structured data on the site",
     "Paste the home page into Google's Rich Results Test.", "needs a website that answers"),
    ("h1_service", "Website", "yesno", "now", 4, False, "Main heading says what they do",
     "The biggest heading on the home page.", "needs a website that answers"),
    ("phone_match", "Website", "yesno", "now", 3, False, "Site shows the listing's phone",
     "Compare the phone on the home page with the one on the listing.", "needs a phone on the listing and a site that answers"),
    ("situation_pages", "Website", "number", "time", 5, False, "Seller situation pages",
     "Count pages for inherited houses, rentals, repairs, moving, divorce or foreclosure.", "needs a website that answers"),
    ("place_pages", "Website", "number", "time", 6, False, "Pages for places they serve",
     "Count pages named for a town, county or neighborhood.", "needs a website that answers"),
    ("click_to_call", "Website", "yesno", "now", 5, False, "Tap-to-call phone link",
     "On a phone, tap the number on the home page.", "needs a website that answers"),
    ("mobile_speed", "Website", "number", "now", 6, False, "Mobile speed score (0 to 100)",
     "Run the home page through PageSpeed Insights, mobile.", "needs PageSpeed Insights or DataForSEO Lighthouse"),
    ("organic_rank", "Website", "number", "time", 7, True, "Place in the plain search results",
     "Search the main keyword and the city in a private window and count the plain results.",
     "needs a SerpApi key or DataForSEO"),
    ("links_to_them", "Off-site", "number", "time", 3, False, "Websites linking to them",
     "A backlink tool's count of linking sites.", "connect DataForSEO"),
    ("brand_searches", "Off-site", "number", "time", 8, False, "Searches for their name a month",
     "Google Ads Keyword Planner, set to the county.", "connect DataForSEO"),
    ("youtube_link", "Social and AI", "yesno", "time", 8, False, "Site links to a YouTube channel",
     "Look for a YouTube link in the site's header or footer.", "needs a website that answers"),
    ("facebook_link", "Social and AI", "yesno", "now", 9, False, "Site links to a Facebook page",
     "Look for a Facebook link in the site's header or footer.", "needs a website that answers"),
    ("ai_named", "Social and AI", "yesno", "time", 4, False, "Named in an AI answer to a seller's question",
     "Ask Google's AI Mode who buys houses for cash in the city.", "needs a SerpApi key or OPENROUTER_API_KEY"),
]
GROUPS = ("Profile", "Website", "Off-site", "Social and AI")


def catalog(dirs: list[str] | tuple = ()) -> list[dict]:
    """Every check a run compares, in display order: the fixed ones plus one per directory chosen (dir_<key>,
    priority 4, 5 and 6 in the order they were chosen)."""
    out = []
    for cid, group, kind, effort, prio, lower, label, how, measure in _CHECKS:
        out.append({"id": cid, "group": group, "kind": kind, "effort": effort, "priority": prio, "lower": lower,
                    "label": label, "how": how, "measure": measure})
        if cid == "brand_searches":
            names = {k: (n, d) for k, n, d in DIRECTORIES}
            for i, key in enumerate(dirs):
                if key not in names:
                    continue
                n, d = names[key]
                out.append({"id": "dir_%s" % key, "group": "Off-site", "kind": "yesno", "effort": "now",
                            "priority": 4 + min(i, 2), "lower": False, "label": "Listed on %s" % n,
                            "how": "Search site:%s and the business name." % d, "measure": "connect DataForSEO",
                            "directory": n})
    return out


# ---------------------------------------------------------------------- small helpers
def _now(now: datetime | None = None) -> datetime:
    return now or datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(v) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00")) if v else None
    except ValueError:
        return None
    if d is not None and d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def slug(text) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:60] or "x"


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def join_list(items: list[str], word: str = "and") -> str:
    items = [str(x) for x in items if str(x or "").strip()]
    if len(items) <= 1:
        return "".join(items)
    return "%s %s %s" % (", ".join(items[:-1]), word, items[-1])


def _plural(n: int, one: str, many: str = "") -> str:
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def short_day(day: str) -> str:
    d = _when(day + "T12:00:00Z") if day and len(day) == 10 else _when(day)
    return "%s %d" % (d.strftime("%b"), d.day) if d else str(day or "")


def _day_text(day) -> str:
    """A date, a datetime or a YYYY-MM-DD string as YYYY-MM-DD; anything else as empty."""
    if not day:
        return ""
    if hasattr(day, "isoformat"):
        return (day.date() if isinstance(day, datetime) else day).isoformat()
    s = str(day).strip()[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return ""


def next_line(run_: dict) -> str:
    """When to look again, in words that stay true: the day the schedule runs it again when one does, else a
    month on as advice, since nothing runs it by itself."""
    day = short_day((run_ or {}).get("next_check") or "")
    if not day:
        return ""
    if (run_ or {}).get("next_scheduled"):
        return "Next check %s." % day
    return "Check again around %s to see what moved." % day


def spot(profile: dict) -> tuple[float, float] | None:
    """Where the searches are made: the business's own pin, else the service area's center."""
    b = (profile or {}).get("business") or {}
    c = ((profile or {}).get("service_area") or {}).get("center") or {}
    lat = b.get("lat") if b.get("lat") is not None else c.get("lat")
    lng = b.get("lng") if b.get("lng") is not None else c.get("lng")
    try:
        return float(lat), float(lng)
    except (TypeError, ValueError):
        return None


def main_city(profile: dict) -> str:
    b = (profile or {}).get("business") or {}
    a = (profile or {}).get("service_area") or {}
    return str(((b.get("address") or {}).get("city")) or next(iter(a.get("cities") or []), "") or "").strip()


def places_of(profile: dict) -> list[str]:
    """The place names a page or a title is checked for: cities, counties (with and without the word County)
    and neighborhoods from the service area, plus the business's own city."""
    a = (profile or {}).get("service_area") or {}
    out = []
    for c in list(a.get("cities") or []) + list(a.get("neighborhoods") or []):
        name = c.get("name") if isinstance(c, dict) else c
        if str(name or "").strip():
            out.append(str(name).strip())
    for c in a.get("counties") or []:
        c = str(c or "").strip()
        if c:
            bare = c[:-7].strip() if c.lower().endswith(" county") else c
            out += [bare, "%s County" % bare]
    city = main_city(profile)
    if city:
        out.append(city)
    return list(dict.fromkeys(x for x in out if len(x) >= 3))


def _names_place(text: str, places: list[str]) -> bool:
    low = " %s " % str(text or "").lower().replace("-", " ").replace("_", " ")
    return any(re.search(r"\b%s\b" % re.escape(p.lower()), low) for p in places if p)


def _city_of(address: str) -> str:
    m = re.search(r",\s*([A-Za-z][A-Za-z .'-]{1,40}),\s*[A-Z]{2}\b", str(address or ""))
    return m.group(1).strip() if m else ""


def is_directory(url_or_domain: str) -> bool:
    d = nap.domain(url_or_domain)
    return bool(d) and any(d == x or d.endswith("." + x) for x in DIRECTORY_DOMAINS)


def _on_domain(url_or_domain: str, dom: str) -> bool:
    d = nap.domain(url_or_domain)
    return bool(d) and (d == dom or d.endswith("." + dom))


def _distinct(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", str(name or "").lower()) if t not in GENERIC_NAME_WORDS and len(t) > 1}


def same_name(a: str, b: str) -> bool:
    """Do two names mean one company? Home buyers are all called some mix of home, house, buyers and cash, so
    those words prove nothing: the names must share a word of their own, or read nearly the same."""
    da, db = _distinct(a), _distinct(b)
    if da and db:
        return bool(da & db)
    return nap.name_similarity(a, b) >= 0.85


def parse_rivals(text) -> list[str]:
    """Up to three names or websites from an ask ("A, B, C"), in order, once each."""
    if isinstance(text, (list, tuple)):
        items = [str(x) for x in text]
    else:
        items = re.split(r"[,;\n]+", str(text or ""))
    out = []
    for x in items:
        x = " ".join(x.split()).strip(" .")
        if x and x.lower() not in {y.lower() for y in out}:
            out.append(x)
    return out[:MAX_RIVALS]


def money_keywords(profile: dict, n: int = 3) -> list[str]:
    """The money searches: the keyword map's top local buying searches when it exists (inbound.fanout), else
    the profile's core keywords, else the three every home buyer is searched by."""
    kws: list[str] = []
    try:
        from . import fanout
    except ImportError:
        fanout = None
    if fanout is not None:
        try:
            kws = [str(k).strip() for k in (fanout.money_keywords(n) or []) if str(k).strip()]
        except Exception:  # noqa: BLE001  (a keyword map still being built never stops the comparison)
            kws = []
    if not kws:
        core = ((profile or {}).get("keywords") or {}).get("core") or []
        kws = [str(k).strip() for k in core if str(k).strip()]
    return list(dict.fromkeys(kws or list(DEFAULT_KEYWORDS)))[:n]


def _offset_mi(origin: tuple[float, float], lat: float, lng: float) -> tuple[float, float]:
    lat0, lng0 = origin
    north = (lat - lat0) * geo.MI_PER_DEG_LAT
    east = (lng - lng0) * geo.MI_PER_DEG_LAT * math.cos(math.radians(lat0))
    return north, east


def _direction(north: float, east: float) -> str:
    if abs(north) < 0.05 and abs(east) < 0.05:
        return "at your pin"
    names = ("north", "north east", "east", "south east", "south", "south west", "west", "north west")
    ang = (math.degrees(math.atan2(east, north)) + 360.0) % 360.0
    return names[int((ang + 22.5) // 45) % 8]


# ---------------------------------------------------------------------- formatting
def fmt(cid: str, v, floor: bool = False) -> str:
    """A value as the dashboard shows it. None is "no data", never 0."""
    if v is None:
        return "no data"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if cid == "main_category" or isinstance(v, str):
        return str(v)
    f = float(v)
    if cid == "organic_rank":
        return "not in top 10" if f > 10 else "#%d" % int(f)
    if cid == "rating":
        s = "%.1f" % f
    elif cid == "reply_share":
        s = "%d%%" % int(round(f))
    elif cid == "distance_mi":
        s = "%.1f mi" % f
    else:
        s = "{:,}".format(int(round(f)))
    return s + ("+" if floor else "")


def _amount(cid: str, v, floor: bool = False) -> str:
    """A value inside a sentence: "8 or more" for a floor."""
    s = fmt(cid, v)
    return ("at least %s" % s) if floor else s


def position_text(rank) -> str:
    return ("#%d" % int(rank)) if rank else "not in the first %d" % DEPTH


# ---------------------------------------------------------------------- the gap rule
def _num_verdict(us: float, rivals: list[float], lower: bool) -> str:
    lo, hi = min(rivals), max(rivals)
    if not lower:
        if us < lo * (1 - LEVEL):
            return "gap"
        if abs(us - lo) <= lo * LEVEL:
            return "level"
        if us > hi * (1 + LEVEL):
            return "strength"
        return "between"
    if us > hi * (1 + LEVEL):
        return "gap"
    if abs(us - hi) <= hi * LEVEL:
        return "level"
    if us < lo * (1 - LEVEL):
        return "strength"
    return "between"


def verdict(kind: str, us, rivals: list, *, lower: bool = False, effort: str = "now", blueprint: bool = False,
            us_floor: bool = False, rival_floors: list[bool] | None = None) -> str:
    """One check's verdict (COMMON_R4 rule 1). kind is yesno or number; a floor is a value known only to be at
    least that much (eight reviews in 90 days when all eight read were that new)."""
    rivals = list(rivals)
    rf = list(rival_floors or [False] * len(rivals))
    if effort == "skip":
        if any(r is True for r in rivals):
            return "dont_copy"
        if len(rivals) < MAX_RIVALS or any(r is None for r in rivals):
            return "partly"
        return "none"
    if effort == "cant":
        return "cant"
    if not blueprint and us is None:
        return "no_data"
    if len(rivals) < MAX_RIVALS or any(r is None for r in rivals):
        return "partly"
    if kind == "yesno":
        n = sum(1 for r in rivals if r)
        if blueprint:
            # Blueprint mode (our listing is not on the map): what all three have is "what you need", or "you
            # have it" when we already do; never a gap or a strength.
            if us is True:
                return "met" if n == len(rivals) else ("level" if n else "none")
            return "need" if n == len(rivals) else ("worth_look" if n == len(rivals) - 1 else "none")
        if us:
            return "strength" if n == 0 else "level"
        return "gap" if n == len(rivals) else ("worth_look" if n == len(rivals) - 1 else "none")
    if blueprint:
        if us is None:
            return "need"
        vals = [float(r) for r in rivals]
        meets = (float(us) <= max(vals) * (1 + LEVEL)) if lower else (float(us) >= min(vals) * (1 - LEVEL))
        return "met" if meets else "need"
    if not us_floor and not any(rf):
        return _num_verdict(float(us), [float(r) for r in rivals], lower)
    pairs = [(float(us), INF if us_floor else float(us))] + [(float(v), INF if f else float(v)) for v, f in zip(rivals, rf)]
    seen = {_num_verdict(c[0], list(c[1:]), lower) for c in itertools.product(*pairs)}
    return seen.pop() if len(seen) == 1 else "partly"


def category_verdict(us, rivals: list, *, blueprint: bool = False) -> tuple[str, str]:
    """(verdict, the category all three or two of three share) for the main category. A shared category that
    carries a legal risk, or one Google does not have, is never suggested: it goes to "don't copy"."""
    if not blueprint and not us:
        return "no_data", ""
    if len(rivals) < MAX_RIVALS or any(not r for r in rivals):
        return "partly", ""
    low = [str(r).strip().lower() for r in rivals]
    mine = str(us or "").strip().lower()
    bad = {x.lower() for x in NOT_CATEGORIES} | set(RISKY)
    if len(set(low)) == 1:
        common = str(rivals[0]).strip()
        if low[0] in bad:
            return "dont_copy", common
        if mine == low[0]:
            return ("met" if blueprint else "level"), common
        return ("need" if blueprint else "gap"), common
    top, n = Counter(low).most_common(1)[0]
    if n == len(rivals) - 1 and top not in bad and mine != top:
        return "worth_look", next(str(r).strip() for r in rivals if str(r).strip().lower() == top)
    if mine and mine in low:
        return "level", ""
    return "none", ""


# ---------------------------------------------------------------------- who is on the map
def categories(row: dict) -> list[str]:
    """A place's Google categories from a map row or a place answer: `type` (a string on a search row, a list on
    a place answer) and `types`, in order, once each."""
    out: list[str] = []
    t = row.get("type")
    for v in ([t] if isinstance(t, str) else list(t or [])) + list(row.get("types") or []):
        v = str(v or "").strip()
        if v and v.lower() not in {x.lower() for x in out}:
            out.append(v)
    return out


def _ident(row: dict) -> dict:
    return {"name": str(row.get("title") or row.get("name") or "").strip(), "place_id": str(row.get("place_id") or ""),
            "cid": str(row.get("data_cid") or row.get("cid") or ""), "phone": str(row.get("phone") or ""),
            "website": str(row.get("website") or ""), "data_id": str(row.get("data_id") or "")}


def _same(a: dict, b: dict) -> bool:
    """One business across searches: by place id, then cid, then name plus phone (the name alone when neither
    row shows a phone)."""
    if a["place_id"] and b["place_id"]:
        return a["place_id"] == b["place_id"]
    if a["cid"] and b["cid"]:
        return a["cid"] == b["cid"]
    na, nb = nap.name_key(a["name"]), nap.name_key(b["name"])
    if not na or na != nb:
        return False
    pa, pb = nap.phone_digits(a["phone"]), nap.phone_digits(b["phone"])
    return (pa == pb) if (pa and pb) else not (pa or pb)


def _richer(a: dict, b: dict) -> dict:
    return b if sum(1 for v in b.values() if v not in (None, "", [], {})) > sum(1 for v in a.values() if v not in (None, "", [], {})) else a


def map_businesses(searches: list[dict], target, depth: int = DEPTH) -> dict:
    """Every business seen across the searches, ourselves apart, directories and portals left out. searches is
    [{keyword, rows, error}]; a search that answered nothing at all (an error) counts neither way."""
    truth = target.as_truth()
    strong = bool(target.place_id or target.cid or nap.phone_digits(target.phone) or nap.domain(target.website))
    ours: dict = {}
    searched: list[str] = []
    errors: dict = {}
    us_row: dict | None = None
    entries: list[dict] = []
    left_out: list[dict] = []
    for s in searches:
        kw = s["keyword"]
        rows = list(s.get("rows") or [])[:depth]
        if s.get("error") and not rows:
            errors[kw] = s["error"]
            ours[kw] = None
            continue
        searched.append(kw)
        rank, _by = rankgrid.find_rank(rows, target)
        ours[kw] = rank
        for i, row in enumerate(rows):
            pos = int(row.get("position") or i + 1)
            m = nap.match(rankgrid.listing(row), truth)
            if m["is_us"] and (m["strength"] == "strong" or not strong):
                if us_row is None:
                    us_row = dict(row)
                continue
            ident = _ident(row)
            if not ident["name"]:
                continue
            if row.get("directory") or is_directory(ident["website"]):
                if ident["name"].lower() not in {x["name"].lower() for x in left_out}:
                    left_out.append({"name": ident["name"], "website": ident["website"],
                                     "why": "a directory or portal, not a business"})
                continue
            e = next((x for x in entries if _same(x["ident"], ident)), None)
            if e is None:
                e = {"ident": ident, "row": dict(row), "ranks": {}}
                entries.append(e)
            else:
                e["row"] = _richer(e["row"], dict(row))
                for k in ("place_id", "cid", "phone", "website", "data_id"):
                    e["ident"][k] = e["ident"][k] or ident[k]
            e["ranks"].setdefault(kw, pos)
    for e in entries:
        ranks = e["ranks"]
        e["ahead"] = sum(1 for kw in searched if ranks.get(kw) and (ours.get(kw) is None or ranks[kw] < ours[kw]))
        e["avg"] = round(sum(ranks.get(kw) or depth + 1 for kw in searched) / len(searched), 2) if searched else None
        e["best"] = min(ranks.values()) if ranks else None
    return {"keywords": [s["keyword"] for s in searches], "searched": searched, "ours": ours, "errors": errors,
            "us_row": us_row, "entries": entries, "left_out": left_out}


def _match_named(text: str, entries: list[dict]) -> dict | None:
    t = (text or "").strip()
    if not t:
        return None
    if "." in t and " " not in t:
        dom = nap.domain(t)
        return next((e for e in entries if dom and nap.domain(e["ident"]["website"]) == dom), None)
    best, score = None, 0.0
    for e in entries:
        nm = e["ident"]["name"]
        if same_name(t, nm):
            s = nap.name_similarity(t, nm)
            if s > score:
                best, score = e, s
    return best


def _placeholder(text: str) -> dict:
    t = (text or "").strip()
    is_site = "." in t and " " not in t
    dom = nap.domain(t) if is_site else ""
    return {"ident": {"name": dom or t, "place_id": "", "cid": "", "phone": "", "website": ("https://%s" % dom) if dom else "",
                      "data_id": ""}, "row": {}, "ranks": {}, "ahead": 0, "avg": None, "best": None, "on_map": False}


def pick_rivals(found: dict, named: list[str] | None = None, n: int = MAX_RIVALS) -> dict:
    """The three to compare with. Normally the businesses ahead of us in the most searches (a tie goes to the
    better average position, a miss counted as 21); when we are in the top three that gives the other top
    places. When we are not in the first 20 for any search: the top three by average position (blueprint mode).
    Named rivals (up to three) take the first places; one not on the map keeps its map values empty."""
    found_us = any(found["ours"].get(k) for k in found["searched"])
    blueprint = bool(found["searched"]) and not found_us
    pool = list(found["entries"])
    if blueprint:
        pool.sort(key=lambda e: (e["avg"] if e["avg"] is not None else 99, e["best"] or 99, e["ident"]["name"].lower()))
    else:
        pool.sort(key=lambda e: (-e["ahead"], e["avg"] if e["avg"] is not None else 99, e["best"] or 99,
                                 e["ident"]["name"].lower()))
    chosen: list[dict] = []
    for text in (named or [])[:n]:
        e = _match_named(text, [x for x in found["entries"] if not any(c["ident"] is x["ident"] for c in chosen)])
        chosen.append(dict(e, chosen_by="named", asked=text, on_map=True) if e else dict(_placeholder(text), chosen_by="named",
                                                                                         asked=text))
    for e in pool:
        if len(chosen) >= n:
            break
        if any(c["ident"] is e["ident"] for c in chosen):
            continue
        chosen.append(dict(e, chosen_by="map", on_map=True))
    return {"rivals": chosen, "blueprint": blueprint, "found_us": found_us, "named": bool(named)}


# ---------------------------------------------------------------------- calling the sources
class _Sources:
    """The run's paid sources, each call guarded: a failure becomes a reason, never a crash. A DataForSEO
    refusal that no retry can help (a bad login, no money, the run's or the team's cap) stops DataForSEO for
    the rest of the run, and the free path takes over where there is one."""

    def __init__(self, serp, dfs, fresh: bool, notes: list[str]):
        ready = getattr(serp, "ready", None)
        self.serp = serp if serp is not None and (ready() if callable(ready) else True) else None
        self.dfs = dfs
        self.dfs_dead = "" if dfs is not None else "connect DataForSEO"
        self.fresh = fresh
        self.notes = notes

    def dfs_on(self) -> bool:
        return self.dfs is not None and not self.dfs_dead

    def dfs_call(self, what: str, fn, *a, **kw):
        if not self.dfs_on():
            return None, self.dfs_dead or "connect DataForSEO"
        try:
            return fn(*a, **kw), ""
        except Exception as exc:  # noqa: BLE001  (Budget, DataForSEOError or the network)
            msg = str(exc)[:160]
            if type(exc).__name__ == "Budget" or getattr(exc, "stop", False):
                self.dfs_dead = "DataForSEO stopped this run (%s)" % msg
                self.notes.append(self.dfs_dead)
            return None, "DataForSEO %s: %s" % (what, msg)

    def serp_call(self, fn, *a, **kw):
        if self.serp is None:
            return None, "needs a SerpApi key (SERPAPI_KEY)"
        try:
            return fn(*a, **kw), ""
        except Exception as exc:  # noqa: BLE001  (SearchBudget, SearchError or the network)
            return None, str(exc)[:160]

    def maps(self, keyword: str, lat: float, lng: float) -> dict:
        why = ""
        if self.dfs_on():
            rows, why = self.dfs_call("maps", self.dfs.maps, keyword, lat, lng, zoom=ZOOM, depth=DEPTH)
            if rows is not None:
                return {"keyword": keyword, "rows": list(rows)[:DEPTH], "source": "DataForSEO"}
        if self.serp is not None:
            ans, why2 = self.serp_call(self.serp.maps, keyword, lat, lng, zoom=ZOOM, fresh=self.fresh)
            if ans is not None:
                return {"keyword": keyword, "rows": rankgrid.local_results(ans)[:DEPTH], "source": "SerpApi"}
            why = why2 or why
        return {"keyword": keyword, "rows": [], "source": "",
                "error": why or "no map source: set SERPAPI_KEY or connect DataForSEO"}


def _set(b: dict, cid: str, value, why: str = "", floor: bool = False) -> None:
    b["values"][cid] = value
    if value is None:
        b["why"][cid] = why or b["why"].get(cid) or "not read"
    else:
        b["why"].pop(cid, None)
    if floor and cid not in b["floors"]:
        b["floors"].append(cid)
    elif not floor and cid in b["floors"]:
        b["floors"].remove(cid)


def _business(role: str, ident: dict, row: dict, ranks: dict, origin: tuple[float, float], chosen_by: str = "",
              asked: str = "") -> dict:
    gps = (row or {}).get("gps_coordinates") or {}
    lat, lng = _num(gps.get("latitude")), _num(gps.get("longitude"))
    b = {"role": role, "name": ident.get("name") or "", "website": ident.get("website") or "",
         "domain": nap.domain(ident.get("website") or ""), "place_id": ident.get("place_id") or "",
         "cid": ident.get("cid") or "", "data_id": ident.get("data_id") or "", "phone": ident.get("phone") or "",
         "address": str((row or {}).get("address") or ""), "lat": lat, "lng": lng, "ranks": dict(ranks or {}),
         "on_map": bool(row), "chosen_by": chosen_by, "asked": asked, "categories": [], "values": {}, "floors": [],
         "why": {}, "sources": {}, "review_topics": {}}
    if row:
        _fill_row(b, row)
    elif role == "rival":
        for cid in ("main_category", "extra_categories", "rating", "reviews_total", "photos", "hours", "claimed",
                    "website_linked", "distance_mi", "name_keywords", "description"):
            _set(b, cid, None, GHOST)
    return b


def _hours_known(v) -> bool:
    if isinstance(v, dict):
        return bool(v)
    if isinstance(v, (list, tuple)):
        return bool(v)
    return bool(str(v or "").strip())


def _fill_categories(b: dict, cats: list[str], source: str) -> None:
    if not cats:
        return
    b["categories"] = list(cats)
    b["sources"]["categories"] = source
    _set(b, "main_category", cats[0])
    _set(b, "extra_categories", len(cats) - 1)


def _describes(text: str, places: list[str]) -> bool:
    t = str(text or "")
    return bool(SELLER_PHRASE.search(t) or re.search(r"\b(buy|buying|sell|selling)\b", t, re.I) or _names_place(t, places))


def _fill_row(b: dict, row: dict) -> None:
    """What a map row shows: categories, rating, reviews, website, photos and claim status where the source
    gives them (DataForSEO's rows do; SerpApi's show photos and hours only on a place lookup)."""
    _fill_categories(b, categories(row), "the map result")
    if _num(row.get("rating")) is not None:
        _set(b, "rating", _num(row.get("rating")))
    if _num(row.get("reviews")) is not None:
        _set(b, "reviews_total", int(_num(row.get("reviews"))))
    _set(b, "website_linked", bool(row.get("website")))
    if _num(row.get("photos_count")) is not None:
        _set(b, "photos", int(_num(row.get("photos_count"))))
    else:
        _set(b, "photos", None, "connect DataForSEO (SerpApi gives no photo count)")
    dfs = row.get("source") == "dataforseo"
    if isinstance(row.get("claimed"), bool):
        _set(b, "claimed", row["claimed"])
    elif "unclaimed_listing" in row:
        _set(b, "claimed", not bool(row.get("unclaimed_listing")))
    else:
        _set(b, "claimed", None, "needs DataForSEO or a SerpApi place lookup")
    hours = row.get("hours") if dfs else (row.get("operating_hours") or row.get("hours"))
    if dfs:
        _set(b, "hours", _hours_known(hours))
    elif _hours_known(hours):
        _set(b, "hours", True)
    else:
        _set(b, "hours", None, "needs a SerpApi place lookup or DataForSEO")
    if str(row.get("description") or "").strip():
        b["description_text"] = str(row.get("description"))
    _set(b, "description", None, "needs DataForSEO or the Business Profile API")


def _no_reviews_yet(b: dict, info: dict, source: str) -> None:
    """A listing that was read and shows neither stars nor a review count has no reviews: 0, never "no data"
    (live 2026-12-08: a listing with no reviews read "not in the map results; add business.place_id" while the
    place id was set and every other fact of the listing had been read)."""
    known = b["values"].get("reviews_total") is not None or b["values"].get("rating") is not None
    if not known and _num(info.get("rating")) is None and _num(info.get("reviews")) is None:
        _set(b, "reviews_total", 0)
        _set(b, "rating", None, "no reviews yet, so no stars (%s read the listing)" % source)


def _fill_dfs_info(b: dict, info: dict, places: list[str]) -> None:
    cats = [c for c in [info.get("category")] + list(info.get("additional_categories") or []) if c]
    _fill_categories(b, list(dict.fromkeys(cats)), "DataForSEO")
    for k, cid in (("rating", "rating"), ("reviews", "reviews_total")):
        v = _num(info.get(k))
        if v is not None:
            _set(b, cid, int(v) if cid == "reviews_total" else v)
    _no_reviews_yet(b, info, "DataForSEO")
    if _num(info.get("photos_count")) is not None:
        _set(b, "photos", int(_num(info["photos_count"])))
    if isinstance(info.get("claimed"), bool):
        _set(b, "claimed", info["claimed"])
    _set(b, "hours", _hours_known(info.get("hours")))
    desc = str(info.get("description") or "")
    b["description_text"] = desc
    _set(b, "description", bool(desc.strip()) and _describes(desc, places))
    if info.get("website"):
        b["website"] = b["website"] or info["website"]
        b["domain"] = b["domain"] or nap.domain(info["website"])
        _set(b, "website_linked", True)
    elif "website" in info:
        _set(b, "website_linked", bool(b["website"]))
    if info.get("phone") and not b["phone"]:
        b["phone"] = info["phone"]
    if b["lat"] is None and _num(info.get("lat")) is not None:
        b["lat"], b["lng"] = _num(info.get("lat")), _num(info.get("lng"))
    b["review_topics"] = dict(info.get("review_topics") or {})
    b["sources"]["profile"] = "DataForSEO"


def _fill_place(b: dict, place: dict, places: list[str]) -> None:
    """A SerpApi place answer (the public listing)."""
    _fill_categories(b, categories(place), "the public listing")
    if _num(place.get("rating")) is not None:
        _set(b, "rating", _num(place.get("rating")))
    if _num(place.get("reviews")) is not None:
        _set(b, "reviews_total", int(_num(place.get("reviews"))))
    _no_reviews_yet(b, place, "a SerpApi place lookup")
    _set(b, "hours", _hours_known(place.get("operating_hours") or place.get("hours")))
    _set(b, "claimed", not bool(place.get("unclaimed_listing")))
    if _num(place.get("photos_count")) is not None:
        _set(b, "photos", int(_num(place.get("photos_count"))))
    desc = str(place.get("description") or "")
    if desc.strip():
        b["description_text"] = desc
        _set(b, "description", _describes(desc, places))
    if place.get("website"):
        b["website"] = b["website"] or place["website"]
        b["domain"] = b["domain"] or nap.domain(place["website"])
        _set(b, "website_linked", True)
    if place.get("phone") and not b["phone"]:
        b["phone"] = place["phone"]
    if not b["data_id"] and place.get("data_id"):
        b["data_id"] = str(place["data_id"])
    gps = place.get("gps_coordinates") or {}
    if b["lat"] is None and _num(gps.get("latitude")) is not None:
        b["lat"], b["lng"] = _num(gps.get("latitude")), _num(gps.get("longitude"))
    b["sources"]["profile"] = "SerpApi place lookup"


def _fill_own(b: dict, own: dict, places: list[str]) -> None:
    """Our own listing from the Business Profile API (the workflow reads it with gbp_audit's readers)."""
    _fill_categories(b, list(own.get("categories") or []), own.get("source") or "the Business Profile API")
    if own.get("description") is not None:
        desc = str(own.get("description") or "")
        b["description_text"] = desc
        _set(b, "description", bool(desc.strip()) and _describes(desc, places))
    if own.get("hours") is not None:
        _set(b, "hours", bool(own.get("hours")))
    _set(b, "claimed", True)
    if own.get("website"):
        b["website"] = own["website"]
        b["domain"] = nap.domain(own["website"])
    _set(b, "website_linked", bool(own.get("website") or b["website"]))
    if own.get("phone"):
        b["phone"] = own["phone"]
    for k, cid in (("rating", "rating"), ("reviews", "reviews_total")):
        v = _num(own.get(k))
        if v is not None:
            _set(b, cid, int(v) if cid == "reviews_total" else v)
    if own.get("place_id") and not b["place_id"]:
        b["place_id"] = str(own["place_id"])
    if _num(own.get("photos")) is not None:
        _set(b, "photos", int(_num(own["photos"])))
    b["sources"]["profile"] = own.get("source") or "the Business Profile API"


def _fill_reviews(b: dict, rows: list[dict] | None, why: str, now: datetime, source: str) -> None:
    from . import reviews as rv
    total = _num(b["values"].get("reviews_total"))
    if rows is None:
        if total == 0:
            _set(b, "reviews_90d", 0)
            _set(b, "reply_share", None, "no reviews yet")
            _set(b, "reviews_topic", False)
            return
        for cid in ("reviews_90d", "reply_share", "reviews_topic"):
            _set(b, cid, None, why or "needs a SerpApi key (SERPAPI_KEY)")
        return
    st = rv.stats(rows, 90, now)
    rated = [r for r in rows if r.get("rating")]
    recent = int(st["recent"])
    floor = bool(rated) and recent == len(rated) and (len(rated) >= FULL_PAGE and (total is None or len(rated) < total))
    _set(b, "reviews_90d", recent, floor=floor)
    _set(b, "reply_share", st["replied_share"] if rated else None, "no reviews yet")
    talk = sum(1 for r in rows if SELLER_TOPIC.search(str(r.get("text") or "")))
    topics = " ".join(str(k) for k in (b.get("review_topics") or {}))
    _set(b, "reviews_topic", talk >= 2 or bool(re.search(r"\b(sell|sold|cash offer|closing|offer)\b", topics, re.I)))
    b["sources"]["reviews"] = "%s (%d newest)" % (source, len(rows))
    b["reviews_read"] = len(rows)


# ---------------------------------------------------------------------- websites
class _Recorder:
    """A session wrapper that keeps the HTML the crawl fetched (the home page's links and phones, the sitemap),
    so nothing is fetched twice."""

    def __init__(self, inner):
        self.inner = inner
        self.headers = inner.headers
        self.seen: dict[str, str] = {}

    def get(self, url, **kw):
        r = self.inner.get(url, **kw)
        try:
            text = r.text if len(r.text or "") < 2_000_000 else (r.text or "")[:2_000_000]
        except Exception:  # noqa: BLE001  (a body that cannot be read is simply not kept)
            text = ""
        self.seen[url] = text
        final = getattr(r, "url", "") or ""
        if final and final not in self.seen:
            self.seen[final] = text
        return r


def crawl_site(site: str, *, max_pages: int = PAGES, delay_s: float = 0.6, session=None) -> dict:
    """siteaudit.crawl (robots obeyed, the host only, a pause between pages) plus the raw HTML it fetched."""
    import requests
    from . import siteaudit
    rec = _Recorder(session or requests.Session())
    audit = siteaudit.crawl(site, max_pages=max_pages, delay_s=delay_s, session=rec)
    audit["html"] = rec.seen
    return audit


def _links_of(html_text: str, base: str) -> list[str]:
    from . import siteaudit
    return [urljoin(base, h) for h in siteaudit.parse(html_text or "").links]


def _phones_of(html_text: str) -> set[str]:
    from . import siteaudit
    p = siteaudit.parse(html_text or "")
    out = {nap.phone_digits(t) for t in p.tel}
    out |= {nap.phone_digits(x) for x in re.findall(r"\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}", p.text)}
    out.discard("")
    return out


def _slug_words(url: str) -> str:
    return re.sub(r"[-_/.]+", " ", urlparse(url).path or "").strip()


def _norm_url(url: str) -> str:
    u = urlparse(url)
    return "%s%s" % ((u.hostname or "").lower().removeprefix("www."), (u.path or "/").rstrip("/") or "/")


def _situation(text: str) -> bool:
    try:
        from . import avatars
    except ImportError:
        avatars = None
    rx = list(getattr(avatars, "ANGLE_RX", {}).values()) if avatars is not None else []
    if rx:
        return any(r.search(text or "") for r in rx) or bool(SITUATION_WORDS.search(text or ""))
    return bool(SITUATION_WORDS.search(text or ""))


def site_facts(audit: dict, places: list[str], listing_phone: str = "", max_pages: int = PAGES) -> dict:
    """The website checks from one crawl: {values, why, floors, dir_links}. A site that did not answer leaves
    every value None with the reason."""
    out = {"values": {}, "why": {}, "floors": [], "dir_links": {}, "home": ""}
    pages = [p for p in (audit or {}).get("pages") or [] if isinstance(p, dict)]
    site_cids = ("title_phrase_place", "local_schema", "h1_service", "phone_match", "situation_pages", "place_pages",
                 "click_to_call", "youtube_link", "facebook_link")
    home = pages[0] if pages else None
    if not home or not home.get("status") or int(home.get("status") or 0) >= 400:
        if not pages:
            reason = "the site could not be crawled (it did not answer, or robots.txt blocks it)"
        else:
            reason = "the site's home page did not answer (HTTP %s)" % (home.get("status") or "none")
        for cid in site_cids:
            out["values"][cid] = None
            out["why"][cid] = reason
        return out
    htmls = (audit or {}).get("html") or {}
    start = ((audit or {}).get("site") or {}).get("start") or ""
    home_html = htmls.get(home.get("url") or "") or htmls.get(home.get("redirected_from") or "") or htmls.get(start + "/") or ""
    out["home"] = home.get("url") or start
    title = str(home.get("title") or "")
    h1 = str((home.get("h1") or [""])[0] or "")
    v = out["values"]
    v["title_phrase_place"] = bool(SELLER_PHRASE.search(title)) and _names_place(title, places)
    v["h1_service"] = bool(SELLER_PHRASE.search(h1))
    v["local_schema"] = any(t in LOCAL_TYPES for p in pages for t in (p.get("schema_types") or []))
    v["click_to_call"] = int(home.get("tel_links") or 0) > 0
    digits = nap.phone_digits(listing_phone)
    if not digits:
        v["phone_match"] = None
        out["why"]["phone_match"] = "the listing shows no phone"
    elif home_html:
        v["phone_match"] = digits in _phones_of(home_html)
    else:
        v["phone_match"] = None
        out["why"]["phone_match"] = "the home page's text was not kept"
    links = _links_of(home_html, out["home"]) if home_html else []
    if home_html:
        v["youtube_link"] = any(_on_domain(u, "youtube.com") and "/embed" not in u or _on_domain(u, "youtu.be") for u in links)
        v["facebook_link"] = any((_on_domain(u, "facebook.com") or _on_domain(u, "fb.com"))
                                 and not re.search(r"sharer|share\.php|/dialog|/plugins", u) for u in links)
        for key, _n, dom in DIRECTORIES:
            out["dir_links"][key] = int(any(_on_domain(u, dom) for u in links))
    else:
        for cid in ("youtube_link", "facebook_link"):
            v[cid] = None
            out["why"][cid] = "the home page's text was not kept"
    home_norm = _norm_url(out["home"])
    situ, place = set(), set()
    for p in pages[1:]:
        url = str(p.get("url") or "")
        if not url or _norm_url(url) == home_norm:
            continue
        text = " ".join([str(p.get("title") or "")] + [str(x) for x in (p.get("h1") or [])])
        words = _slug_words(url)
        is_situ = _situation(text) or _situation(words)
        if is_situ:
            situ.add(_norm_url(url))
        # A place page is one named for a place: under a locations path, or naming a place without being a
        # situation page ("Sell an Inherited House in Knoxville" is a situation page, not a page for Knoxville).
        if LOCATION_PATH.search((urlparse(url).path or "") + "/") or (
                not is_situ and (_names_place(text, places) or _names_place(words, places))):
            place.add(_norm_url(url))
    host = (urlparse(out["home"]).hostname or "").lower().removeprefix("www.")
    # The crawl's own sitemap read (robots.txt's Sitemap lines first, an index followed into its sitemaps), else
    # the old way: a /sitemap.xml the crawl happened to keep.
    found = list(((audit or {}).get("site") or {}).get("sitemap_urls") or [])
    if not found:
        smap = next((t for u, t in htmls.items() if u.rstrip("/").lower().endswith("/sitemap.xml")), "")
        found = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", smap or "")
    urls = [u for u in found
            if (urlparse(u).hostname or "").lower().removeprefix("www.") == host and not u.lower().endswith(".xml")]
    for u in urls:
        n = _norm_url(u)
        if n == home_norm:
            continue
        words = _slug_words(u)
        is_situ = _situation(words)
        if is_situ:
            situ.add(n)
        if LOCATION_PATH.search((urlparse(u).path or "") + "/") or (not is_situ and _names_place(words, places)):
            place.add(n)
    capped = not urls and len(pages) >= max_pages
    v["situation_pages"], v["place_pages"] = len(situ), len(place)
    if capped:
        out["floors"] += ["situation_pages", "place_pages"]
    return out


# ---------------------------------------------------------------------- the run's plan and cost
def _prices() -> dict:
    try:
        from . import dataforseo
        return dict(dataforseo.PRICES)
    except ImportError:
        return {"serp_maps": 0.002, "serp_organic": 0.002, "business_info": 0.0054, "backlinks_task": 0.024,
                "backlinks_row": 0.000036, "ads_volume_task": 0.09, "lighthouse": 0.005}


def plan(profile: dict, *, keywords: list[str], dfs_ready: bool, serp_ready: bool, ai_model: bool = False,
         directories: bool = True, ai_check: bool = True, nearby: int = 0, nearby_points: bool = False,
         own_api: bool = False, usd_per_search: float = 0.01, max_searches: int | None = None) -> dict:
    """What a run would search and what it would cost, without searching: the plan a dry box and a plan-mode
    stage say out loud. nearby_points: the nearby places are the four points around the pin (nothing was set),
    which a run skips when they would pass the search cap."""
    pr = _prices()
    n_kw = len(keywords)
    lookups = MAX_RIVALS + (0 if own_api else 1)
    lines: list[str] = []
    serp_n, dfs = 0, 0.0
    skipped_points = bool(nearby and nearby_points and not dfs_ready and serp_ready
                          and not points_fit(_core_searches(n_kw, dfs_ready, serp_ready, ai_check, own_api), max_searches))
    if skipped_points:
        nearby = 0
    near = (", %d more from nearby places" % nearby) if nearby else ""
    if dfs_ready:
        maps_usd = (n_kw + nearby) * pr["serp_maps"]
        dfs += maps_usd
        lines.append("%s at your pin%s (DataForSEO, $%.3f)" % (_plural(n_kw, "Google Maps search", "Google Maps searches"),
                                                               near, maps_usd))
        dfs += lookups * pr["business_info"]
        lines.append("%s (DataForSEO, $%.3f)" % (_plural(lookups, "business profile lookup"), lookups * pr["business_info"]))
        bl = 4 * (pr["backlinks_task"] + pr["backlinks_row"])
        dfs += bl
        lines.append("4 counts of the websites linking to each business (DataForSEO, $%.3f)" % bl)
        dfs += pr["ads_volume_task"]
        lines.append("1 count of the searches for all four names (DataForSEO, $%.3f)" % pr["ads_volume_task"])
        if directories:
            dfs += 12 * pr["serp_organic"]
            lines.append("12 directory searches, three directories for each business (DataForSEO, $%.3f)" % (12 * pr["serp_organic"]))
        dfs += pr["serp_organic"]
        lines.append("1 plain Google search for the main keyword (DataForSEO, $%.3f)" % pr["serp_organic"])
        dfs += 4 * pr["lighthouse"]
        lines.append("4 mobile speed tests (DataForSEO Lighthouse, $%.3f)" % (4 * pr["lighthouse"]))
    else:
        if serp_ready:
            serp_n += n_kw + nearby + lookups + 1
            lines.append("%s at your pin%s (SerpApi)" % (_plural(n_kw, "Google Maps search", "Google Maps searches"), near))
            lines.append("%s (SerpApi)" % _plural(lookups, "public listing lookup"))
            lines.append("1 plain Google search for the main keyword (SerpApi)")
        lines.append("4 mobile speed tests (PageSpeed Insights, free)")
        lines.append("Off-site checks (links, name searches, directories): no data without DataForSEO")
    if serp_ready:
        reads = MAX_RIVALS + (0 if own_api else 1)
        serp_n += reads
        lines.append("%s, newest first (SerpApi)" % _plural(reads, "review read"))
        if ai_check:
            serp_n += AI_MODE_QUESTIONS
    model = len(QUESTIONS) * MODEL_USD if (ai_check and ai_model) else 0.0
    if ai_check and (ai_model or serp_ready):
        bits = []
        if ai_model:
            bits.append("%d questions to a web-searching model (about $%.2f)" % (len(QUESTIONS), model))
        if serp_ready:
            bits.append("%d to Google's AI Mode (SerpApi)" % AI_MODE_QUESTIONS)
        lines.append("AI answers: %s" % " and ".join(bits))
    lines.append("The four websites, up to %d pages each, through our own polite crawl (free)" % PAGES)
    if skipped_points:
        lines.append("Nearby places: none are set, and four points around your pin would pass the run's cap of %d "
                     "searches (add service_area.places with a name, lat and lng, or connect DataForSEO)" % int(max_searches))
    over = max(0, serp_n - int(max_searches)) if max_searches else 0
    if over:
        lines.append("The run's cap of %d searches stops the last %d; the nearby places wait first" % (int(max_searches), over))
        serp_n = int(max_searches)
    serp_usd = round(serp_n * usd_per_search, 4)
    total = round(serp_usd + dfs + model, 4)
    return {"serpapi_searches": serp_n, "serpapi_usd": serp_usd, "dataforseo_usd": round(dfs, 4),
            "model_usd": round(model, 4), "total_usd": total, "lines": lines, "over_cap": over}


def _core_searches(n_kw: int, dfs_ready: bool, serp_ready: bool, ai_check: bool, own_api: bool) -> int:
    """The SerpApi searches a run makes before the nearby places: review reads and AI Mode always, and the map
    searches, listing lookups and the plain search when DataForSEO is not doing those."""
    if not serp_ready:
        return 0
    n = MAX_RIVALS + (0 if own_api else 1) + (AI_MODE_QUESTIONS if ai_check else 0)
    if not dfs_ready:
        n += n_kw + MAX_RIVALS + (0 if own_api else 1) + 1
    return n


def points_fit(used: int, max_searches: int | None) -> bool:
    """Whether the four points around the pin still fit under the run's search cap after `used` searches."""
    return not max_searches or int(max_searches) - int(used) >= 4


def plan_head(p: dict) -> str:
    return "%s and $%.2f of DataForSEO%s, about $%.2f in all" % (
        _plural(p["serpapi_searches"], "SerpApi search", "SerpApi searches"), p["dataforseo_usd"],
        (", $%.2f of model" % p["model_usd"]) if p["model_usd"] else "", p["total_usd"])


def cost_line(cost: dict) -> str:
    if not cost or not cost.get("total_usd"):
        return "Nothing was paid for this run (saved answers and free sources only)."
    bits = ["%s ($%.2f)" % (_plural(int(cost.get("serpapi_searches") or 0), "SerpApi search", "SerpApi searches"),
                            float(cost.get("serpapi_usd") or 0))]
    if cost.get("dataforseo_usd"):
        bits.append("DataForSEO $%.2f" % float(cost["dataforseo_usd"]))
    if cost.get("model_usd"):
        bits.append("model $%.2f" % float(cost["model_usd"]))
    return "Cost: %s, $%.2f in all." % (", ".join(bits), float(cost["total_usd"]))


# ---------------------------------------------------------------------- nearby places
def nearby_places(profile: dict, setting=True, limit: int = MAX_NEARBY, points: bool = True) -> list[dict]:
    """Up to five places to search the main keyword from: the stage block's list, else the profile's
    service_area.places (or cities written with coordinates), else (points True) four points north, east, south
    and west of the pin, each marked point. Coordinates only from the profile and geo; never a geocoding
    service."""
    if not setting:
        return []
    origin = spot(profile)
    if origin is None:
        return []
    lat0, lng0 = origin
    items = list(setting) if isinstance(setting, (list, tuple)) else []
    if not items:
        area = (profile or {}).get("service_area") or {}
        items = [x for x in (area.get("places") or []) if isinstance(x, dict)]
        items += [x for x in (area.get("cities") or []) if isinstance(x, dict)]
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        la, ln = _num(it.get("lat")), _num(it.get("lng"))
        if la is None or ln is None:
            continue
        north, east = _offset_mi(origin, la, ln)
        out.append({"name": str(it.get("name") or "").strip() or "%.3f, %.3f" % (la, ln), "lat": la, "lng": ln,
                    "north_mi": round(north, 2), "east_mi": round(east, 2)})
        if len(out) >= limit:
            break
    if not out and points:
        radius = _num(((profile or {}).get("service_area") or {}).get("radius_miles")) or 15.0
        r = round(min(5.0, max(2.0, radius / 5.0)), 1)
        for word, n, e in (("north", r, 0.0), ("east", 0.0, r), ("south", -r, 0.0), ("west", 0.0, -r)):
            la, ln = geo.offset(lat0, lng0, n, e)
            out.append({"name": "%g miles %s of your pin" % (r, word), "lat": round(la, 6), "lng": round(ln, 6),
                        "north_mi": n, "east_mi": e, "point": True})
    return out[:limit]


# ---------------------------------------------------------------------- the run
def _default_speed(src: _Sources):
    def speed(url: str) -> tuple[int | None, str]:
        if src.dfs_on():
            res, why = src.dfs_call("lighthouse", src.dfs.lighthouse, url)
            if res and res.get("performance") is not None:
                return int(res["performance"]), ""
        try:
            from . import pagespeed
            res = pagespeed.run(url, "mobile", categories=("performance",))
        except Exception as exc:  # noqa: BLE001  (PageSpeed down is a reason, never a crash)
            return None, "PageSpeed Insights did not answer (%s)" % str(exc)[:80]
        score = (res.get("scores") or {}).get("performance")
        return (int(score), "") if score is not None else (None, res.get("error") or "PageSpeed Insights gave no score")
    return speed


def _default_ask(src: _Sources, location: str):
    def ask(engine: str, prompt: str) -> dict:
        from . import aivis
        if aivis.ASK:
            return aivis.ASK(engine, prompt)
        if engine == GOOGLE_AI_MODE:
            if src.serp is None:
                raise RuntimeError("needs a SerpApi key (SERPAPI_KEY)")
            return aivis.ask_google_ai_mode(prompt, location, serp=src.serp)
        return aivis.ask_openrouter(engine, prompt)
    return ask


def _brand_kw(name: str) -> str:
    s = LEGAL_SUFFIX.sub(" ", str(name or "").lower().replace("&", " and "))
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    words = s.split()[:10]
    return " ".join(words)[:80].strip()


def _county_location(profile: dict) -> str:
    a = (profile or {}).get("service_area") or {}
    addr = (((profile or {}).get("business") or {}).get("address")) or {}
    st = str(a.get("state") or (addr.get("state") if isinstance(addr, dict) else "") or "").strip()
    try:
        from . import aivis
        state = aivis.STATE_NAMES.get(st.upper(), st)
    except ImportError:
        state = st
    counties = [str(c).strip() for c in a.get("counties") or [] if str(c or "").strip()]
    if counties and state:
        c = counties[0]
        bare = c[:-7].strip() if c.lower().endswith(" county") else c
        return "%s County,%s,United States" % (bare, state)
    city = main_city(profile)
    return "%s,%s,United States" % (city, state) if city and state else ""


def run(profile: dict, *, serp=None, dfs=None, keywords: list[str] | None = None, rivals: list[str] | None = None,
        nearby=True, directories: bool = True, ai_check: bool = True, ai_model: str = "", own: dict | None = None,
        crawl=None, speed=None, ask=None, fresh: bool = False, max_pages: int = PAGES, crawl_delay: float = 0.6,
        now: datetime | None = None, prev: dict | None = None, allowed: bool = True,
        max_searches: int | None = None, next_check=None) -> dict:
    """One map gap run. serp is a serp.SerpApi (or None), dfs an inbound.dataforseo.Client (or None: the free
    path), own our listing's facts from the Business Profile API (or None). crawl(site) -> audit, speed(url) ->
    (score, why) and ask(engine, prompt) -> {text, urls, usd} default to the real thing; tests pass fakes.
    max_searches is the run's SerpApi cap (the searcher enforces it); here it only decides whether the four
    points around the pin still fit when no nearby places are set. next_check is the day a schedule runs it
    again (a date or YYYY-MM-DD); without one the run suggests a month on and says nothing runs it by itself.
    Nothing is written to any account; the caller saves the run and writes the files."""
    now = _now(now)
    p = profile or {}
    origin = spot(p)
    if origin is None:
        raise ValueError("the profile needs business lat and lng (or service_area.center) to search the map from")
    lat, lng = origin
    kws = [str(k).strip() for k in (keywords or money_keywords(p, 3)) if str(k).strip()]
    places = places_of(p)
    city = main_city(p)
    notes: list[str] = []
    src = _Sources(serp, dfs, fresh, notes)
    serp0 = int(getattr(serp, "paid", 0) or 0)
    dfs0 = float(getattr(dfs, "spent", 0.0) or 0.0)
    target = rankgrid.Target.from_profile(p)
    if own and own.get("place_id") and not target.place_id:
        target.place_id = str(own["place_id"])

    searches = [src.maps(kw, lat, lng) for kw in kws]
    found = map_businesses(searches, target)
    pick = pick_rivals(found, parse_rivals(rivals) if rivals else None)
    b0 = (p.get("business") or {})
    us_row = found["us_row"] or {}
    us_ident = {"name": str(b0.get("name") or "").strip() or _ident(us_row)["name"],
                "website": str(b0.get("site") or "") or str(us_row.get("website") or ""),
                "place_id": target.place_id or str(us_row.get("place_id") or ""),
                "cid": target.cid or str(us_row.get("data_cid") or ""),
                "phone": str(us_row.get("phone") or "") or str(b0.get("phone") or ""),
                "data_id": str(us_row.get("data_id") or "")}
    us = _business("us", us_ident, us_row, found["ours"], origin)
    if us["lat"] is None:
        us["lat"], us["lng"] = lat, lng
    rv = [_business("rival", e["ident"], e["row"], e["ranks"], origin, e.get("chosen_by", ""), e.get("asked", ""))
          for e in pick["rivals"]]
    allb = [us] + rv

    # The business profile: our own from the API when connected, else DataForSEO, else the public listing.
    for b in allb:
        if b["role"] == "us" and own:
            _fill_own(b, own, places)
            continue
        if not (b["cid"] or b["place_id"]):
            continue
        info = None
        if src.dfs_on():
            info, _why = src.dfs_call("business info", src.dfs.business_info, cid=b["cid"],
                                      place_id="" if b["cid"] else b["place_id"], lat=lat, lng=lng)
            if info:
                _fill_dfs_info(b, info, places)
        if not info and src.serp is not None and b["place_id"]:
            ans, why = src.serp_call(src.serp.place, b["place_id"], fresh=fresh)
            place = (ans or {}).get("place_results") if isinstance(ans, dict) else None
            if isinstance(place, dict) and place:
                _fill_place(b, place, places)
            elif why:
                b["sources"]["profile_error"] = why
    for b in allb:
        if b["role"] == "rival" or b["on_map"] or own:
            continue
        for cid in ("rating", "reviews_total", "photos", "hours", "claimed", "description", "main_category",
                    "extra_categories"):
            if cid not in b["values"]:
                _set(b, cid, None, "your listing was not in the map results; add business.place_id to the profile")

    # Reviews: our own from the API when connected, else one SerpApi read each, newest first.
    for b in allb:
        if b["role"] == "us" and own and own.get("review_rows") is not None:
            _fill_reviews(b, list(own.get("review_rows") or []), "", now, "the Business Profile API")
            continue
        if not b["on_map"] and b["role"] == "rival":
            for cid in ("reviews_90d", "reply_share", "reviews_topic"):
                _set(b, cid, None, GHOST)
            continue
        if not (b["data_id"] or b["place_id"]):
            _fill_reviews(b, None, "no place id to read reviews by", now, "")
            continue
        if src.serp is None:
            _fill_reviews(b, None, "needs a SerpApi key (SERPAPI_KEY)", now, "")
            continue
        ans, why = src.serp_call(src.serp.reviews, data_id=b["data_id"],
                                 place_id="" if b["data_id"] else b["place_id"], fresh=fresh)
        if ans is None:
            _fill_reviews(b, None, why, now, "")
        else:
            from . import reviews as rv_mod
            _fill_reviews(b, rv_mod.from_serpapi(ans), "", now, "SerpApi")

    # Distance from where the searches were made, and the name rule.
    for b in allb:
        if b["lat"] is not None and b["lng"] is not None:
            _set(b, "distance_mi", round(geo.haversine_mi(lat, lng, b["lat"], b["lng"]), 2))
        elif "distance_mi" not in b["values"]:
            _set(b, "distance_mi", None, "no map pin read")
        if b["name"] and (b["on_map"] or b["role"] == "us"):
            _set(b, "name_keywords", bool(NAME_SALES.search(b["name"])) or _names_place(b["name"], places))

    # Websites: our own polite crawl and a mobile speed test, free unless DataForSEO's Lighthouse is on.
    crawl = crawl or (lambda site: crawl_site(site, max_pages=max_pages, delay_s=crawl_delay))
    speed = speed or _default_speed(src)
    dir_votes: Counter = Counter()
    site_yesno = ("title_phrase_place", "local_schema", "h1_service", "phone_match", "click_to_call", "youtube_link",
                  "facebook_link")
    for b in allb:
        if not b["website"]:
            if b["role"] == "rival" and not b["on_map"]:
                # A named rival the map never showed, named without a website: nothing about a site is known.
                for cid in site_yesno + ("situation_pages", "place_pages", "mobile_speed"):
                    _set(b, cid, None, GHOST)
                continue
            # A business on the map with no website has none of a website's features.
            for cid in site_yesno:
                _set(b, cid, False)
            _set(b, "situation_pages", 0)
            _set(b, "place_pages", 0)
            _set(b, "mobile_speed", None, "no website to test")
            continue
        try:
            audit = crawl(b["website"])
        except Exception as exc:  # noqa: BLE001  (one site down never stops the comparison)
            audit = {"site": {"issues": ["crawl: %s" % str(exc)[:80]]}, "pages": []}
        facts = site_facts(audit, places + ([_city_of(b["address"])] if _city_of(b["address"]) else []),
                           b["phone"] if b["role"] == "rival" else (b["phone"] or str(b0.get("phone") or "")), max_pages)
        for cid, val in facts["values"].items():
            _set(b, cid, val, facts["why"].get(cid, ""), floor=cid in facts["floors"])
        b["crawled"] = len((audit or {}).get("pages") or [])
        if b["role"] == "rival":
            dir_votes.update({k: v for k, v in facts["dir_links"].items() if v})
        home = facts["home"] or b["website"]
        try:
            score, why = speed(home)
        except Exception as exc:  # noqa: BLE001
            score, why = None, "the speed test did not answer (%s)" % str(exc)[:80]
        _set(b, "mobile_speed", score, why)

    # Off-site: DataForSEO only.
    order = {k: i for i, (k, _n, _d) in enumerate(DIRECTORIES)}
    dirs = sorted(order, key=lambda k: (-dir_votes.get(k, 0), order[k]))[:3] if directories else []
    for b in allb:
        if src.dfs_on() and b["domain"]:
            res, why = src.dfs_call("backlinks", src.dfs.backlinks_summary, b["domain"])
            val = (res or {}).get("referring_main_domains") if res else None
            _set(b, "links_to_them", int(val) if val is not None else None,
                 why or "DataForSEO has no link data for %s" % b["domain"])
        elif not b["domain"] and (b["on_map"] or b["role"] == "us"):
            _set(b, "links_to_them", 0)
        elif not b["domain"]:
            _set(b, "links_to_them", None, GHOST)
        else:
            _set(b, "links_to_them", None, src.dfs_dead or "connect DataForSEO")
    names = {id(b): _brand_kw(b["name"]) for b in allb if _brand_kw(b["name"])}
    vols, vwhy = None, src.dfs_dead or "connect DataForSEO"
    if src.dfs_on() and names:
        where = _county_location(p)
        code, cwhy = (src.dfs_call("location", src.dfs.location_code, where, kind="ads") if where
                      else (None, "the profile names no county or city"))
        if code:
            vols, vwhy = src.dfs_call("search volume", src.dfs.search_volume, sorted(set(names.values())),
                                      location_code=int(code))
        else:
            vwhy = cwhy or "DataForSEO does not know the place %s" % where
    for b in allb:
        kw = names.get(id(b), "")
        if vols is not None and kw:
            row = vols.get(kw.lower())
            _set(b, "brand_searches", int(row["volume"]) if row and row.get("volume") is not None else None,
                 "Google Ads gives no number for this name (too few searches to report)")
        else:
            _set(b, "brand_searches", None, vwhy if vols is None else "no name to count")
    for key in dirs:
        name, dom = next((n, d) for k, n, d in DIRECTORIES if k == key)
        for b in allb:
            cid = "dir_%s" % key
            if not src.dfs_on():
                _set(b, cid, None, src.dfs_dead or "connect DataForSEO")
                continue
            q = 'site:%s "%s" %s' % (dom, b["name"].replace('"', ""), _city_of(b["address"]) or city)
            res, why = src.dfs_call("directory search", src.dfs.organic, q.strip(), lat=lat, lng=lng)
            if res is None:
                _set(b, cid, None, why)
                continue
            hit = any(_on_domain(r.get("url") or r.get("domain") or "", dom)
                      and (same_name(b["name"], r.get("title") or "") or nap.name_key(b["name"]) in nap.name_key(r.get("title") or ""))
                      for r in res.get("organic") or [])
            _set(b, cid, hit)

    # Organic: one plain search for the main keyword in the first city.
    q = ("%s %s" % (kws[0], city)).strip() if kws else ""
    organic, owhy = None, "needs a SerpApi key or DataForSEO"
    if q and src.dfs_on():
        res, owhy = src.dfs_call("organic", src.dfs.organic, q, lat=lat, lng=lng)
        if res is not None:
            organic = [{"rank": r.get("rank"), "url": r.get("url") or "", "domain": r.get("domain") or nap.domain(r.get("url") or "")}
                       for r in res.get("organic") or []]
    if organic is None and q and src.serp is not None:
        loc = ""
        try:
            from . import aivis
            loc = aivis.location_of(p)
        except ImportError:
            pass
        ans, owhy2 = src.serp_call(src.serp.google, q, location=loc, num=10, fresh=fresh)
        if ans is not None:
            organic = [{"rank": int(r.get("position") or i + 1), "url": r.get("link") or "", "domain": nap.domain(r.get("link") or "")}
                       for i, r in enumerate(ans.get("organic_results") or [])]
        else:
            owhy = owhy2 or owhy
    for b in allb:
        if organic is None:
            _set(b, "organic_rank", None, owhy)
            continue
        if not b["domain"] and b["role"] == "rival" and not b["on_map"]:
            _set(b, "organic_rank", None, GHOST)
            continue
        pos = next((int(r["rank"]) for r in organic if b["domain"] and r["rank"] and int(r["rank"]) <= 10
                    and (r["domain"] == b["domain"] or r["domain"].endswith("." + b["domain"]))), None)
        _set(b, "organic_rank", pos if pos else 11)

    # AI answers: two seller questions, never the business's name.
    answers: list[dict] = []
    model_usd = 0.0
    engines = []
    if ai_check:
        if ai_model:
            engines += [(ai_model, q2) for q2 in QUESTIONS]
        if src.serp is not None:
            engines += [(GOOGLE_AI_MODE, q2) for q2 in QUESTIONS[:AI_MODE_QUESTIONS]]
    location = ""
    if engines:
        try:
            from . import aivis
            location = aivis.location_of(p)
        except ImportError:
            pass
    ask = ask or _default_ask(src, location)
    for engine, tmpl in engines:
        prompt = tmpl.format(city=city or "my city")
        try:
            a = ask(engine, prompt)
        except Exception as exc:  # noqa: BLE001  (one engine down never stops the rest)
            answers.append({"engine": engine, "question": prompt, "error": str(exc)[:160], "named": []})
            continue
        model_usd += float(a.get("usd") or 0) if engine != GOOGLE_AI_MODE else 0.0
        named = []
        for b in allb:
            if _ai_names(a, b):
                named.append(b["name"])
        answers.append({"engine": engine, "question": prompt, "named": named,
                        "domains": sorted({nap.domain(u) for u in a.get("urls") or [] if nap.domain(u)})[:12]})
    good = [x for x in answers if "error" not in x]
    for b in allb:
        if not ai_check:
            _set(b, "ai_named", None, "the AI answers check is off for this run")
        elif not good:
            _set(b, "ai_named", None, (answers[0]["error"] if answers else "needs a SerpApi key or OPENROUTER_API_KEY"))
        else:
            _set(b, "ai_named", any(b["name"] in x["named"] for x in good))

    # Nearby places: the main keyword searched from each, our rank and who holds the top three.
    near = []
    used = int(getattr(serp, "paid", 0) or 0) - serp0
    fit = src.dfs_on() or points_fit(used, max_searches)
    near_list = nearby_places(p, nearby, points=fit)
    nearby_note = ""
    if nearby and not near_list and not fit:
        nearby_note = ("No nearby places were searched: none are set, and four points around your pin would pass the "
                       "run's cap of %d searches (add service_area.places with a name, lat and lng, or connect "
                       "DataForSEO)." % int(max_searches))
    for pl in near_list:
        res = src.maps(kws[0], pl["lat"], pl["lng"]) if kws else {"rows": [], "error": "no keyword"}
        last = next((x for x in (prev or {}).get("nearby") or [] if x.get("name") == pl["name"]), None)
        had = bool(last and last.get("searched"))
        if res.get("error") and not res.get("rows"):
            near.append(dict(pl, rank=None, searched=False, why=res["error"][:120], top=[],
                             last=(last or {}).get("rank") if had else None, had_last=had))
            continue
        rank, _by = rankgrid.find_rank(res["rows"], target)
        near.append(dict(pl, rank=rank, searched=True, top=[str(r.get("title") or "") for r in res["rows"][:3]],
                         last=(last or {}).get("rank") if had else None, had_last=had))

    blueprint = pick["blueprint"]
    checks = evaluate(allb, dirs, blueprint)
    run_ = {
        "version": VERSION, "at": _iso(now), "date": now.date().isoformat(),
        "next_check": _day_text(next_check) or (now.date() + timedelta(days=NEXT_DAYS)).isoformat(),
        "next_scheduled": bool(_day_text(next_check)),
        "business": us["name"], "keywords": kws, "main_keyword": kws[0] if kws else "", "city": city,
        "spot": {"lat": lat, "lng": lng}, "blueprint": blueprint, "named": pick["named"],
        "positions": {kw: found["ours"].get(kw) for kw in kws}, "search_errors": found["errors"],
        "prev_positions": {kw: (prev.get("positions") or {}).get(kw) for kw in kws
                           if prev and kw in (prev.get("positions") or {}) and kw not in (prev.get("search_errors") or {})},
        "prev_date": (prev or {}).get("date") or "",
        "sources": {s["keyword"]: s.get("source") or "" for s in searches},
        "map": [{"keyword": s["keyword"], "rows": [_slim(r) for r in s.get("rows") or []]} for s in searches],
        "us": _public(us), "rivals": [_public(b) for b in rv], "left_out": found["left_out"][:10],
        "directories": [next(n for k, n, _d in DIRECTORIES if k == key) for key in dirs],
        "checks": checks, "nearby": near, "nearby_note": nearby_note, "ai": answers, "notes": notes,
        "allowed": bool(allowed),
    }
    run_["counts"] = counts(checks)
    acts, later = build_actions(run_)
    run_["actions"], run_["later"] = acts, later
    run_["unmeasured"] = unmeasured(run_)
    paid = int(getattr(serp, "paid", 0) or 0) - serp0
    usd_each = float(getattr(serp, "usd", 0.01) or 0.01)
    dfs_usd = round(float(getattr(dfs, "spent", 0.0) or 0.0) - dfs0, 4)
    run_["cost"] = {"serpapi_searches": max(0, paid), "serpapi_usd": round(max(0, paid) * usd_each, 4),
                    "dataforseo_usd": max(0.0, dfs_usd), "model_usd": round(model_usd, 4)}
    run_["cost"]["total_usd"] = round(run_["cost"]["serpapi_usd"] + run_["cost"]["dataforseo_usd"] + run_["cost"]["model_usd"], 4)
    run_["verdict"] = verdict_line(run_)
    run_["moved"] = compare_runs(prev, run_)
    return run_


def _ai_names(answer: dict, b: dict) -> bool:
    """Is the business named in one answer: aivis.mentioned (its site cited, its domain or its name written) or
    aivis.named_competitors, the same tests the AI answers check uses. A subdomain citation counts too."""
    text, urls = str(answer.get("text") or ""), list(answer.get("urls") or [])
    dom = b.get("domain") or ""
    if dom and any(nap.domain(u).endswith("." + dom) for u in urls):
        return True
    from . import aivis
    if aivis.mentioned(text, urls, {"site": b.get("website") or "", "name": b.get("name") or ""})[0]:
        return True
    return bool(aivis.named_competitors(text, [b.get("name") or ""]))


def _slim(row: dict) -> dict:
    return {"position": row.get("position"), "title": row.get("title") or "", "place_id": row.get("place_id") or "",
            "cid": str(row.get("data_cid") or ""), "website": nap.domain(row.get("website") or ""),
            "rating": _num(row.get("rating")), "reviews": _num(row.get("reviews"))}


def _public(b: dict) -> dict:
    keep = ("role", "name", "website", "domain", "place_id", "cid", "phone", "address", "lat", "lng", "ranks", "on_map",
            "chosen_by", "asked", "categories", "values", "floors", "why", "sources")
    out = {k: b.get(k) for k in keep}
    out["ranks"] = dict(b.get("ranks") or {})
    return out


def evaluate(businesses: list[dict], dirs: list[str], blueprint: bool) -> list[dict]:
    """Every check's row: our value, the three rivals' values, the verdict and a short note."""
    us, rv = businesses[0], businesses[1:]
    rows = []
    for meta in catalog(dirs):
        cid = meta["id"]
        uval = us["values"].get(cid)
        rvals = [b["values"].get(cid) for b in rv]
        ufloor = cid in us["floors"]
        rfloors = [cid in b["floors"] for b in rv]
        common = ""
        if meta["kind"] == "category":
            v, common = category_verdict(uval, rvals, blueprint=blueprint)
        else:
            v = verdict(meta["kind"], uval, rvals, lower=meta["lower"], effort=meta["effort"], blueprint=blueprint,
                        us_floor=ufloor, rival_floors=rfloors)
        why_us = us["why"].get(cid, "")
        why_each = [(b["why"].get(cid) or "not read") if b["values"].get(cid) is None else "" for b in rv]
        why_rv = next((w for w in why_each if w and w != GHOST), "") or next((w for w in why_each if w), "")
        row = dict(meta, us=uval, rivals=rvals, us_floor=ufloor, rival_floors=rfloors, verdict=v, common=common,
                   why_us=why_us, why_rivals=why_rv, why_each=why_each, rival_names=[b["name"] for b in rv])
        row["note"] = _note(row)
        rows.append(row)
    return rows


def _note(c: dict) -> str:
    v, cid = c["verdict"], c["id"]
    known = [x for x in c["rivals"] if x is not None]
    if v == "gap":
        if c["kind"] == "number":
            t = max(known) if c["lower"] else min(known)
            return "behind all three (their %s is %s)" % ("worst" if c["lower"] else "lowest", fmt(cid, t))
        return "all three have it, you don't"
    if v == "strength":
        return "you lead all three"
    if v == "worth_look":
        return "two of three have it"
    if v == "level":
        return "level with them"
    if v == "between":
        return "between them (%s to %s)" % (fmt(cid, min(known)), fmt(cid, max(known)))
    if v == "partly":
        return "partly checked: %s" % (c["why_rivals"] or "a rival's value was not read")
    if v == "no_data":
        return "no data: %s" % (c["why_us"] or c["measure"])
    if v == "dont_copy":
        return "don't copy: against Google's rules" if c["effort"] == "skip" else "don't copy: %s" % RISKY.get(
            str(c.get("common") or "").lower(), "Google has no such category")
    if v == "cant":
        return "can't change"
    if v in ("need", "met"):
        if c["kind"] == "number":
            t = max(known) if c["lower"] else min(known)
            want = "%s %s" % (fmt(cid, t), "or better" if c["lower"] else "or more")
            if v == "need":
                return "what you need: %s" % want
            at = c["us"] is not None and ((float(c["us"]) <= float(t)) if c["lower"] else (float(c["us"]) >= float(t)))
            return ("you meet their %s (%s)" if at else "within 5%% of their %s (%s)") % (
                "worst" if c["lower"] else "lowest", want)
        if c["kind"] == "category":
            return ("what you need: %s" if v == "need" else "you use it too: %s") % str(c.get("common") or "")
        return "what you need: all three have it" if v == "need" else "all three have it, and so do you"
    return "no pattern among them"


def counts(checks: list[dict]) -> dict:
    out = Counter(c["verdict"] for c in checks)
    return {k: int(out.get(k, 0)) for k in ("gap", "strength", "worth_look", "level", "between", "none", "partly",
                                            "no_data", "dont_copy", "cant", "need", "met")}


# ---------------------------------------------------------------------- the action plan
NUMBER_TEXT = {
    # check: (lead with {t} and {u}, what to do, done when with {t})
    "extra_categories": ("Their lowest is {t} extra categor{ies}. You have {u}.",
                         "Add the extra categories that are true for the business{cats}. Change one thing at a time, "
                         "then watch the map for 4 weeks.", "{t} or more extra categories"),
    "rating": ("Their lowest rating is {t} stars. Yours is {u}.",
               "Ask every seller you close with for a review: ask every seller, not only happy ones, and never offer "
               "anything in return. Answer every review, good or bad.", "a rating of {t} or higher"),
    "reviews_total": ("Their lowest is {t} review{s}. You have {u}.",
                      "Ask every seller you close with for a review: ask every seller, not only happy ones, and never "
                      "offer anything in return.", "{t} or more reviews"),
    "reviews_90d": ("Their lowest is {t} review{s} in the last 90 days. You have {u}.",
                    "Ask for a review at every closing so new ones keep coming: ask every seller, not only happy ones, "
                    "and never offer anything in return.", "{t} or more reviews in 90 days"),
    "reply_share": ("They answer at least {t} of their newest reviews. You answer {u}.",
                    "Reply to every review, good or bad, in a few plain sentences, and never mention a seller's situation "
                    "or address. Keep the reviews coming too: ask every seller, not only happy ones, and never offer "
                    "anything in return.", "{t} or more of your newest reviews answered"),
    "photos": ("Their lowest is {t} photo{s}. You have {u}.",
               "Add photos of houses you bought after closing, your team and your office; never a seller, a document, a "
               "house number or a street sign.", "{t} or more photos"),
    "situation_pages": ("Their lowest is {t} seller situation page{s}. You have {u}.",
                        "Add a page for each situation you really handle (inherited houses, rentals with tenants, "
                        "repairs, moving), each written for that seller and at least half different from the others.",
                        "{t} or more situation pages"),
    "place_pages": ("Their lowest is {t} page{s} for places they serve. You have {u}.",
                    "Add a page only for a place where you really buy houses, written for that place and at least half "
                    "different from your other place pages; never the same page with the town swapped.",
                    "{t} or more place pages"),
    "mobile_speed": ("Their lowest mobile speed score is {t}. Yours is {u}.",
                     "Make the home page lighter on phones: smaller images, fewer plugins and scripts. Run PageSpeed "
                     "Insights again after each change.", "a mobile score of {t} or more"),
    "organic_rank": ("In the plain results for '{q}', the lowest of the three is {t}. You are {u}.",
                     "Make one page the clear answer for that search: the phrase in its title and main heading, real "
                     "local detail, and links to it from your other pages. Nobody can promise a position.",
                     "{t} or better for '{q}'"),
    "links_to_them": ("Their lowest is {t} website{s} linking to them. You have {u}.",
                      "Earn links from local groups you really work with: a sponsor page, the chamber, a local news "
                      "story, partners who send you sellers. Never buy, swap or automate links.",
                      "{t} or more linking websites"),
    "brand_searches": ("People search their names at least {t} time{s} a month. Yours: {u}.",
                       "A name people remember grows from steady signs, mail, videos and reviews in your own name; this "
                       "one moves slowly.", "{t} or more searches for your name a month"),
}
YESNO_TEXT = {
    # check: (what all three have, what we lack, what to do, done when)
    "reviews_topic": ("have newest reviews where sellers talk about selling their house", "Yours don't yet.",
                      "When you ask for a review, say that a line about how the sale went helps other sellers; never "
                      "write it for them. Ask every seller, not only happy ones, and never offer anything in return.",
                      "2 or more of your newest reviews talk about selling a house"),
    "description": ("have a description that says what they do or where", "Yours doesn't.",
                    "Write about 750 characters on what you do, where and how you work; no links, phone numbers, prices "
                    "or discounts.", "your description names the service and a place you serve"),
    "hours": ("list their hours", "Yours aren't listed.",
              "List the hours a person answers the phone; 24 hours with nobody there can get a listing suspended.",
              "hours show on your listing"),
    "claimed": ("have claimed their listing", "Yours shows as unclaimed.",
                "Claim it in Google Business Profile and finish the verification.",
                "your listing shows as claimed (no Own this business? link)"),
    "website_linked": ("link a website from their listing", "Yours doesn't.", "Add your website to the listing.",
                       "the Website button shows on your listing"),
    "title_phrase_place": ("have a home page title that says what they do and where", "Yours doesn't.",
                           "Rewrite it in about 60 characters, for example '{example}', if it is true.",
                           "your home page title holds a seller phrase and a place"),
    "local_schema": ("carry LocalBusiness structured data", "Yours doesn't.",
                     "Add LocalBusiness markup with the same name, phone and address the page shows; never a rating "
                     "from your own testimonials.", "the Rich Results Test finds LocalBusiness on your site"),
    "h1_service": ("lead the home page with a heading that says what they do", "Yours doesn't.",
                   "Make the main heading say it in plain words, for example 'We buy houses in {city}'.",
                   "your main heading names the service"),
    "phone_match": ("show the same phone on their site as on their listing", "Yours doesn't.",
                    "Put the listing's phone on the site; a tracking number can sit beside it, never instead of it.",
                    "your site shows the phone on your listing"),
    "click_to_call": ("have a phone number you can tap to call", "Yours doesn't.",
                      "Wrap the number on the site in a tel: link.", "tapping your number on a phone starts a call"),
    "youtube_link": ("link to a YouTube channel from their site", "Yours doesn't.",
                     "Start a channel with short videos that answer sellers' questions, and link it from the site.",
                     "your site links to your YouTube channel"),
    "facebook_link": ("link to a Facebook page from their site", "Yours doesn't.",
                      "Link your business page from the site's footer.", "your site links to your Facebook page"),
    "ai_named": ("were named in an AI answer to a seller's question", "You weren't.",
                 "Keep your name, phone and address the same everywhere, and answer sellers' common questions on your "
                 "site in plain words.", "an AI answer to '{q}' names you"),
}
DIRECTORY_TEXT = ("are listed on {dir}", "You aren't.",
                  "Claim or create the free {dir} listing with the same name, phone and address as your Google listing; "
                  "never pay for a badge or for reviews.", "a search shows your {dir} listing")


def _cats_hint(c: dict, run_: dict) -> str:
    ours = {x.lower() for x in (run_["us"].get("categories") or [])}
    bad = {x.lower() for x in NOT_CATEGORIES} | set(RISKY)
    seen: list[str] = []
    for r in run_["rivals"]:
        for x in (r.get("categories") or [])[1:]:
            if x.lower() not in ours and x.lower() not in bad and x.lower() not in {y.lower() for y in seen}:
                seen.append(x)
    return ("; the ones they use that you don't: %s" % ", ".join(seen[:5])) if seen else ""


def _counted_action(c: dict, run_: dict) -> dict:
    cid, bp = c["id"], run_["blueprint"]
    city = run_.get("city") or "your city"
    q = ("%s %s" % (run_.get("main_keyword") or "", run_.get("city") or "")).strip()
    us_s = fmt(cid, c["us"], c["us_floor"]) if c["us"] is not None else "no data yet"
    if c["kind"] == "number":
        known = [v for v in c["rivals"] if v is not None]
        target = max(known) if c["lower"] else min(known)
        floor = any(f for v, f in zip(c["rivals"], c["rival_floors"]) if v == target)
        lead, todo, done = NUMBER_TEXT[cid]
        t_s = fmt(cid, target)
        one = float(target) == 1.0 and not floor
        done = done.format(t=t_s, q=q)
        todo = todo.format(cats=_cats_hint(c, run_))
        if bp:
            text = "What you need: %s. All three top places are there; you have %s. %s" % (done, us_s, todo)
        else:
            text = "%s %s" % (lead.format(t=_amount(cid, target, floor), u=us_s, q=q, s="" if one else "s",
                                          ies="y" if one else "ies"), todo)
        if c["us"] is None or not target:
            size = 1.0
        else:
            size = abs(float(c["us"]) - float(target)) / max(abs(float(target)), 1e-9)
    elif c["kind"] == "category":
        target = c.get("common") or ""
        mine = c["us"] or "not read"
        if bp:
            text = ("What you need: %s as your main category, if it is true for the business. All three top places use "
                    "it. Change one thing at a time, then watch the map for 4 weeks." % target)
        else:
            text = ("Change your main category to %s. All three use it. Yours is '%s'. Only if it is true for the "
                    "business; change one thing, then watch the map for 4 weeks." % (target, mine))
        done, size = "your main category reads %s" % target, 1.0
    else:
        target, size = True, 1.0
        if cid.startswith("dir_"):
            have, lack, todo, done = (x.format(dir=c.get("directory") or cid[4:]) for x in DIRECTORY_TEXT)
        else:
            have, lack, todo, done = YESNO_TEXT[cid]
        example = "We Buy Houses in %s | %s" % (city, run_.get("business") or "Your Company")
        todo = todo.format(example=example, city=city)
        done = done.format(q=QUESTIONS[0].format(city=city))
        if bp:
            text = "What you need: %s. All three top places %s. %s" % (done, have, todo)
        else:
            text = "All three %s. %s %s" % (have, lack, todo)
    return {"check": cid, "label": c["label"], "group": c["group"], "bucket": BUCKETS[c["effort"]], "effort": c["effort"],
            "priority": int(c["priority"]), "size": round(float(size), 4), "text": text, "done_when": done,
            "watch": {"metric": c["label"], "today": us_s}, "target": target, "lower": bool(c["lower"]),
            "kind": c["kind"], "counted": not bp, "rank": None}


def _dont_copy(c: dict, run_: dict) -> dict:
    if c["id"] == "name_keywords":
        who = [n for n, v in zip(c["rival_names"], c["rivals"]) if v]
        text = ("%s carr%s a place or a sales phrase in the name on the listing. Don't copy it: Google wants the real "
                "business name only, and added words can get a listing suspended. If a place is part of your real name "
                "on your signs and papers, it can stay." % (join_list(who), "ies" if len(who) == 1 else "y"))
    else:
        cat = c.get("common") or ""
        text = "All three use %s as their main category. Don't copy it: %s." % (cat, RISKY.get(cat.lower(), "Google has no such category"))
    return {"check": c["id"], "label": c["label"], "group": c["group"], "bucket": "Don't copy", "effort": "skip",
            "priority": int(c["priority"]), "size": 0.0, "text": text, "done_when": "", "watch": None, "target": None,
            "lower": False, "kind": c["kind"], "counted": False, "rank": None}


def _cant_change(c: dict, run_: dict) -> dict:
    bits = ["%s %s" % (n, fmt(c["id"], v)) for n, v in zip(c["rival_names"], c["rivals"]) if v is not None]
    text = ("From your pin, where these searches were made: %s. Where a business sits does not change; the other "
            "checks are where a difference can close." % "; ".join(bits))
    return {"check": c["id"], "label": c["label"], "group": c["group"], "bucket": "Can't change", "effort": "cant",
            "priority": int(c["priority"]), "size": 0.0, "text": text, "done_when": "", "watch": None, "target": None,
            "lower": bool(c["lower"]), "kind": c["kind"], "counted": False, "rank": None}


def build_actions(run_: dict) -> tuple[list[dict], list[dict]]:
    """(the plan, the ones after these). One action per counted gap (blueprint: per "what you need"), the "don't
    copy" list and what cannot change; ranked 1 to 9 in each bucket by the check's priority, then by the size of
    the difference."""
    acts = []
    for c in run_["checks"]:
        v = c["verdict"]
        if v in ("gap", "need"):
            acts.append(_counted_action(c, run_))
        elif v == "dont_copy":
            acts.append(_dont_copy(c, run_))
        elif c["effort"] == "cant" and any(x is not None for x in c["rivals"]):
            acts.append(_cant_change(c, run_))
    out, later = [], []
    for bucket in BUCKET_ORDER:
        items = sorted((a for a in acts if a["bucket"] == bucket), key=lambda a: (a["priority"], -a["size"], a["label"]))
        for i, a in enumerate(items):
            if i < PER_BUCKET:
                a["rank"] = i + 1
                out.append(a)
            else:
                later.append(a)
    return out, later


def top_actions(run_: dict, n: int = 3) -> list[dict]:
    """The first actions to take: counted ones (or what you need), by priority, this week's first, the biggest
    difference first."""
    acts = [a for a in run_.get("actions") or [] if a["bucket"] in ("Fix this week", "Takes time")]
    return sorted(acts, key=lambda a: (a["priority"], BUCKET_ORDER.index(a["bucket"]), -a["size"]))[:n]


def unmeasured(run_: dict) -> list[str]:
    """What could not be measured, grouped by what would measure it. A named rival the map never showed gets one
    line of its own instead of a list of every listing check."""
    ghosts = {r["name"]: 0 for r in run_["rivals"] if not r.get("on_map")}
    groups: dict[str, list[str]] = {}
    for c in run_["checks"]:
        if c["verdict"] == "no_data":
            reasons = [c["why_us"] or c["measure"]]
        elif c["verdict"] == "partly":
            each = c.get("why_each") or [c["why_rivals"]]
            for name, w in zip(c["rival_names"], each):
                if w == GHOST and name in ghosts:
                    ghosts[name] += 1
            reasons = list(dict.fromkeys(w for w in each if w and w != GHOST))
            if not reasons and not any(w == GHOST for w in each):
                reasons = [c["why_rivals"] or c["measure"]]
        else:
            continue
        label = c["label"][0].lower() + c["label"][1:]
        for reason in reasons:
            groups.setdefault(reason, []).append(label)
    out = ["%s was %s, so %s could not compare it" % (name, GHOST, _plural(n, "check"))
           for name, n in ghosts.items() if n]
    for reason, labels in groups.items():
        text = ", ".join(labels)
        out.append("%s: %s" % (text[0].upper() + text[1:], reason))
    return out


NUMBER_WORDS = {1: "one", 2: "two", 3: "three"}


def verdict_line(run_: dict) -> str:
    """The one line a person reads first. Differences, never causes."""
    c = run_["counts"]
    names = join_list([r["name"] for r in run_["rivals"]])
    kws = run_["keywords"]
    n_rv = len(run_["rivals"])
    if not n_rv:
        return ("No other business showed on Google Maps for %s at your pin, so there is nobody to compare with "
                "this run." % join_list(["'%s'" % k for k in kws], "or"))
    ghosts = [r["name"] for r in run_["rivals"] if not r.get("on_map")]
    tail = (" %s %s %s." % (join_list(ghosts), "was" if len(ghosts) == 1 else "were", GHOST)) if ghosts else ""
    if n_rv < MAX_RIVALS:
        tail += (" Only %s showed on the map, so no check could compare three." % _plural(n_rv, "other business",
                                                                                         "other businesses"))
    if run_["blueprint"]:
        line = ("You are not in the first %d places on Google Maps for %s at your pin." % (
            DEPTH, join_list(["'%s'" % k for k in kws], "or")))
        if c["need"] or c["met"]:
            line += " The %s top places (%s) share %s you don't have yet%s." % (
                NUMBER_WORDS.get(n_rv, str(n_rv)), names, _plural(c["need"], "thing"),
                (" (you already have %d more)" % c["met"]) if c["met"] else "")
        else:
            line += " The top places are %s; no check shows something all of them share." % names
        return line + tail
    main = run_["main_keyword"]
    pos = run_["positions"].get(main)
    others = [run_["positions"].get(k) for k in kws]
    word = NUMBER_WORDS.get(n_rv, str(n_rv))
    if run_["named"]:
        who = "the %s you named are %s" % (word, names)
    elif others and all(r and r <= 3 for r in others):
        who = "the other top places are %s" % names
    else:
        who = "the %s above you are %s" % (word, names)
    if main in (run_.get("search_errors") or {}):
        head = "The map search for '%s' did not answer this run; %s." % (main, who)
    else:
        head = "For '%s' you are %s on Google Maps; %s." % (main, position_text(pos), who)
    fix = sum(1 for x in run_["checks"] if x["verdict"] == "gap" and x["effort"] == "now")
    if c["gap"]:
        body = "All three have %s you don't%s" % (_plural(c["gap"], "thing"), (" (%d to fix this week)" % fix) if fix else "")
    else:
        body = "No check shows all three ahead of you"
    if c["strength"]:
        body += "; you lead all three on %s" % _plural(c["strength"], "check")
    return "%s %s.%s" % (head, body, tail)


# ---------------------------------------------------------------------- what moved
def _bkey(r: dict) -> str:
    return str(r.get("place_id") or r.get("cid") or r.get("domain") or nap.name_key(r.get("name") or ""))


def _met(a: dict, value) -> bool:
    if value is None:
        return False
    if a["kind"] == "category":
        return str(value).strip().lower() == str(a.get("target") or "").strip().lower()
    if a["kind"] == "yesno":
        return bool(value)
    t = _num(a.get("target"))
    v = _num(value)
    if t is None or v is None:
        return False
    return v <= t if a.get("lower") else v >= t


def compare_runs(prev: dict | None, cur: dict) -> list[str]:
    """What moved since the last run, in plain words: rivals that joined or left the top three, our position per
    keyword, each check whose verdict or our value changed, and each action now done."""
    if not prev:
        day = short_day(cur.get("next_check") or "")
        if not day:
            return ["First map gap run."]
        if cur.get("next_scheduled"):
            return ["First map gap run; the next check, on %s, shows what moved." % day]
        return ["First map gap run; check again around %s to see what moved." % day]
    out: list[str] = []
    pk = {_bkey(r): r for r in prev.get("rivals") or []}
    ck = {_bkey(r): r for r in cur.get("rivals") or []}
    joined = [r["name"] for k, r in ck.items() if k not in pk]
    left = [r["name"] for k, r in pk.items() if k not in ck]
    if joined:
        out.append("New in the top three: %s." % join_list(joined))
    if left:
        out.append("No longer in the top three: %s." % join_list(left))
    for kw in cur.get("keywords") or []:
        if kw not in (prev.get("positions") or {}) or kw in (prev.get("search_errors") or {}) or kw in (cur.get("search_errors") or {}):
            continue
        a, b = prev["positions"].get(kw), cur["positions"].get(kw)
        if a != b:
            out.append("'%s': %s to %s." % (kw, position_text(a), position_text(b)))
    done_ids = set()
    pc = {c["id"]: c for c in cur.get("checks") or []}
    for a in prev.get("actions") or []:
        if not a.get("counted") and a.get("bucket") not in ("Fix this week", "Takes time"):
            continue
        c = pc.get(a["check"])
        if c is None or not _met(a, c.get("us")):
            continue
        done_ids.add(a["check"])
        if a["kind"] == "number":
            out.append("Done: you have %s %s, their %s was %s." % (
                fmt(a["check"], c["us"]), c["label"].lower(), "worst" if a.get("lower") else "lowest",
                fmt(a["check"], a.get("target"))))
        elif a["kind"] == "category":
            out.append("Done: your main category is %s, as all three use." % c["us"])
        else:
            out.append("Done: %s (all three had it)." % c["label"].lower())
    old = {c["id"]: c for c in prev.get("checks") or []}
    for c in cur.get("checks") or []:
        o = old.get(c["id"])
        if o is None or c["id"] in done_ids or c["effort"] == "cant":
            continue
        was = VERDICTS.get(o.get("verdict"), o.get("verdict") or "").lower()
        now_v = VERDICTS.get(c["verdict"], c["verdict"]).lower()
        if o.get("us") != c.get("us"):
            out.append("%s: yours went from %s to %s%s." % (
                c["label"], fmt(c["id"], o.get("us"), o.get("us_floor", False)), fmt(c["id"], c.get("us"), c.get("us_floor", False)),
                (" (%s, now %s)" % (was, now_v)) if was != now_v else ""))
        elif was != now_v:
            out.append("%s: %s, now %s." % (c["label"], was, now_v))
    return out or ["Nothing moved since %s." % short_day(prev.get("date") or "")]


# ---------------------------------------------------------------------- saving and the contract for other builders
def run_key(run_: dict) -> str:
    return ("%s %s" % (run_.get("date") or "", slug("|".join(run_.get("keywords") or []))))[:120]


def save(run_: dict) -> str:
    """The run in the inbound history (source "map_gap"), one per day and keyword set. Returns its key. The
    skill carries no history: it keeps each run as files (write_files) and reads the last one back with
    previous_from_dir."""
    try:
        from . import history
    except ImportError as exc:
        raise RuntimeError("the inbound history is not installed here; write_files keeps the run instead") from exc
    key = run_key(run_)
    history.snapshot(SOURCE, key, run_)
    return key


def _history_runs() -> list[dict]:
    try:
        from . import history
    except ImportError:
        return []
    try:
        return list(history.snapshots(SOURCE))
    except Exception:  # noqa: BLE001  (a history that cannot be read is no saved run)
        return []


def latest(keyword: str = "") -> dict | None:
    """The newest saved run, for that keyword or any; None before the first run."""
    rows = _history_runs()
    if keyword:
        low = keyword.strip().lower()
        rows = [r for r in rows if low in [str(k).lower() for k in r.get("keywords") or []]]
    if not rows:
        return None
    return max(rows, key=lambda r: (str(r.get("at") or ""), str(r.get("day") or "")))


def latest_rivals(keyword: str = "") -> list[dict]:
    """The rivals of the newest saved run (COMMON_R4 contract 1): [{name, website, domain, place_id, cid, rank}],
    rank on the map at the business's spot for that keyword (the run's main keyword when none is given). []
    before the first run."""
    r = latest(keyword)
    return latest_rivals_of(r, keyword) if r else []


def latest_rivals_of(r: dict, keyword: str = "") -> list[dict]:
    """One run's rivals in the contract shape (latest_rivals reads the newest saved run through this)."""
    kw = keyword.strip().lower() if keyword else str(r.get("main_keyword") or "").lower()
    out = []
    for x in r.get("rivals") or []:
        ranks = {str(k).lower(): v for k, v in (x.get("ranks") or {}).items()}
        rank = ranks.get(kw)
        if rank is None and ranks:
            rank = min((v for v in ranks.values() if v), default=None)
        out.append({"name": x.get("name") or "", "website": x.get("website") or "", "domain": x.get("domain") or "",
                    "place_id": x.get("place_id") or "", "cid": str(x.get("cid") or ""), "rank": rank})
    return out


def reusable(prev: dict | None, keywords: list[str], rivals: list[str] | None, now: datetime | None = None,
             hours: float = CACHE_HOURS, allowed: bool = True) -> bool:
    """May a saved run answer this ask without searching again? Same keywords and named rivals, inside the
    cache window, and not a run that was not allowed to spend when this one is."""
    if not prev:
        return False
    at = _when(prev.get("at"))
    if at is None or (_now(now) - at).total_seconds() > hours * 3600:
        return False
    same_kw = [k.lower() for k in prev.get("keywords") or []] == [k.lower() for k in keywords]
    asked = [str(x.get("asked") or "").lower() for x in prev.get("rivals") or [] if x.get("chosen_by") == "named"]
    same_rv = asked == [r.lower() for r in (rivals or [])]
    return same_kw and same_rv and (bool(prev.get("allowed")) or not allowed)


def previous_from_dir(folder: str | Path, before: str = "") -> dict | None:
    """The newest map_gap.json under folder/<date>/ (the skill keeps its runs this way), older than `before`."""
    root = Path(folder)
    best = None
    for f in sorted(root.glob("*/map_gap.json")):
        if before and f.parent.name >= before:
            continue
        try:
            best = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return best


# ---------------------------------------------------------------------- files
def checks_rows(run_: dict) -> tuple[list[str], list[list]]:
    names = [r["name"] or "rival %d" % (i + 1) for i, r in enumerate(run_["rivals"])]
    head = ["group", "check_id", "check", "kind", "effort", "priority", "you (%s)" % (run_.get("business") or "us")] + names + [
        "verdict", "note", "how_to_check_by_hand"]
    rows = []
    for c in run_["checks"]:
        vals = [fmt(c["id"], v, f) for v, f in zip(c["rivals"], c["rival_floors"])]
        vals += [""] * (len(names) - len(vals))
        rows.append([c["group"], c["id"], c["label"], c["kind"], c["effort"], c["priority"],
                     fmt(c["id"], c["us"], c["us_floor"])] + vals + [VERDICTS.get(c["verdict"], c["verdict"]), c["note"], c["how"]])
    return head, rows


def actions_rows(run_: dict) -> tuple[list[str], list[list]]:
    head = ["bucket", "rank", "check_id", "action", "done_when", "watch", "today"]
    rows = []
    for a in list(run_.get("actions") or []) + list(run_.get("later") or []):
        w = a.get("watch") or {}
        rows.append([a["bucket"], a["rank"] if a.get("rank") else "after these", a["check"], a["text"], a["done_when"],
                     w.get("metric", ""), w.get("today", "")])
    return head, rows


def _write_csv(path: Path, head: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(head)
        w.writerows(rows)


def write_files(run_: dict, folder: str | Path, grid: dict | None = None) -> list[str]:
    """map_gap.html (the dashboard), checks.csv, actions.csv and map_gap.json, written into folder."""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    (d / "map_gap.html").write_text(dashboard_html(run_, grid), encoding="utf-8")
    _write_csv(d / "checks.csv", *checks_rows(run_))
    _write_csv(d / "actions.csv", *actions_rows(run_))
    (d / "map_gap.json").write_text(json.dumps(run_, indent=1, default=str), encoding="utf-8")
    return ["map_gap.html", "checks.csv", "actions.csv", "map_gap.json"]


# ---------------------------------------------------------------------- the dashboard
CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:#F5F7FA;color:#0A1130;font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{max-width:1120px;margin:0 auto;padding:16px}
h1{font-size:20px;line-height:1.3;margin:0 0 4px}
h2{font-size:17px;margin:0 0 10px}
h3{font-size:15px;margin:0 0 8px}
p{margin:0 0 8px}
a{color:#2456D6}
.sub{color:#4A5468;font-size:13px}
.tabs{position:relative}
.tabs>input{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.bar{display:flex;flex-wrap:wrap;gap:6px;margin:16px 0 0;border-bottom:1px solid #D9DEE7}
.bar label{display:block;padding:8px 14px;border:1px solid #D9DEE7;border-bottom:0;border-radius:6px 6px 0 0;background:#FFFFFF;color:#4A5468;cursor:pointer;font-weight:600;font-size:14px}
.bar label:hover{color:#0A1130}
.bar label:active{background:#EEF1F6}
.panel{display:none;padding-top:16px}
#t1:checked~.bar label[for=t1],#t2:checked~.bar label[for=t2],#t3:checked~.bar label[for=t3],#t4:checked~.bar label[for=t4]{color:#0A1130;border-color:#316AFF;box-shadow:inset 0 -2px 0 #316AFF}
#t1:focus-visible~.bar label[for=t1],#t2:focus-visible~.bar label[for=t2],#t3:focus-visible~.bar label[for=t3],#t4:focus-visible~.bar label[for=t4]{outline:2px solid #316AFF;outline-offset:2px}
#t1:checked~.panels #p1,#t2:checked~.panels #p2,#t3:checked~.panels #p3,#t4:checked~.panels #p4{display:block}
.card{background:#FFFFFF;border:1px solid #D9DEE7;border-radius:8px;padding:16px;margin:0 0 12px;box-shadow:0 1px 2px rgba(10,17,48,.04)}
.verdict{font-size:17px;font-weight:600;line-height:1.4;margin:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin:0 0 12px}
.tile{background:#FFFFFF;border:1px solid #D9DEE7;border-radius:8px;padding:12px}
.tile b{display:block;font-size:26px;line-height:1.2}
.tile span{color:#4A5468;font-size:13px}
.tile.gap{border-left:4px solid #B42318}
.tile.strength{border-left:4px solid #1B9E5A}
.tile.look{border-left:4px solid #C9A227}
.caveat{background:#FFF8E6;border-color:#E9D49A}
table{width:100%;border-collapse:collapse;table-layout:fixed}
th,td{text-align:left;padding:8px;border-bottom:1px solid #E4E7EC;vertical-align:top;overflow-wrap:anywhere;word-break:break-word}
th{font-size:13px;color:#4A5468;font-weight:600}
tr.group td{background:#F5F7FA;font-weight:600;color:#0A1130;border-bottom:1px solid #D9DEE7}
.how{display:block;color:#4A5468;font-size:12px;margin-top:2px}
.badge{display:inline-block;padding:1px 6px;border-radius:4px;border:1px solid #D9DEE7;font-size:12px;font-weight:600;background:#F5F7FA;color:#4A5468;white-space:nowrap}
.v-gap{color:#B42318;background:#FDECEA;border-color:#F3C2BD}
.v-need{color:#B42318;background:#FDECEA;border-color:#F3C2BD}
.v-strength,.v-met{color:#12703F;background:#E8F5EE;border-color:#B9DFC9}
.v-worth_look{color:#7A5600;background:#FFF7E0;border-color:#E9D49A}
.v-partly,.v-no_data{color:#7A5600;background:#FFF8E6;border-color:#E9D49A}
.v-dont_copy{color:#0A1130;background:#EEF1F6}
.nodata{color:#6B7385}
ol.acts{list-style:none;margin:0;padding:0}
ol.acts li{display:flex;gap:10px;padding:10px 0;border-top:1px solid #E4E7EC}
ol.acts li:first-child{border-top:0}
.rank{flex:0 0 26px;height:26px;border-radius:6px;background:#0A1130;color:#FFFFFF;font-weight:700;font-size:13px;display:flex;align-items:center;justify-content:center}
.act{flex:1 1 auto;min-width:0}
.done{display:block;font-size:13px;margin-top:4px}
.watch{display:block;font-size:13px;color:#4A5468}
ul.plain{margin:0;padding-left:18px}
ul.plain li{margin:2px 0}
.mapbox{display:grid;grid-template-columns:minmax(0,420px) minmax(0,1fr);gap:16px;align-items:start}
svg{max-width:100%;height:auto;display:block}
figure{margin:12px 0 0}
figcaption{color:#4A5468;font-size:13px;margin-top:6px}
.legend li{margin:4px 0}
.key{display:inline-block;min-width:22px;padding:0 4px;border-radius:4px;text-align:center;font-weight:700;font-size:12px;color:#FFFFFF;margin-right:6px}
footer{color:#4A5468;font-size:12px;margin:16px 0 8px}
.ptitle{display:none}
@media (max-width:760px){
.mapbox{grid-template-columns:minmax(0,1fr)}
table.cmp thead{display:none}
table.cmp,table.cmp tbody,table.cmp tr,table.cmp td{display:block;width:100%}
table.cmp tr{background:#FFFFFF;border:1px solid #D9DEE7;border-radius:8px;margin:0 0 10px;padding:8px 10px}
table.cmp tr.group{background:transparent;border:0;padding:6px 0 0;margin:6px 0 4px}
table.cmp tr.group td{background:transparent;border:0;padding:0;font-size:15px}
table.cmp td{border:0;padding:3px 0;display:flex;gap:10px;align-items:baseline}
table.cmp td[data-label]::before{content:attr(data-label);flex:0 0 38%;max-width:38%;color:#4A5468;font-size:12px}
table.cmp td.chk{display:block;padding:0 0 6px;font-weight:600}
table.cmp td.chk::before{content:none}
table.cmp td.chk .how{font-weight:400}
table.cmp .cellv{flex:1 1 auto;min-width:0}
}
@media print{
body{background:#FFFFFF}
.bar{display:none}
.ptitle{display:block}
.panel{display:block !important;padding-top:0}
.panel+.panel{break-before:page}
.card,.tile{box-shadow:none}
}
"""


def _e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def _cell(cid: str, v, floor: bool = False) -> str:
    s = fmt(cid, v, floor)
    return '<span class="nodata">no data</span>' if v is None else _e(s)


def _site_link(b: dict) -> str:
    if b.get("website"):
        url = b["website"] if "://" in b["website"] else "https://" + b["website"]
        if urlparse(url).scheme in ("http", "https"):
            return '<a href="%s" rel="noopener noreferrer">%s</a>' % (_e(url), _e(b.get("domain") or url))
    return ""


def _overview(run_: dict) -> str:
    c = run_["counts"]
    parts = ['<div class="card"><p class="verdict">%s</p><p class="sub">Searches made from your pin on %s. %s</p>'
             '</div>' % (_e(run_["verdict"]), _e(short_day(run_["date"])), _e(next_line(run_)))]
    if run_["blueprint"]:
        tiles = [("gap", c["need"], "What you need"), ("strength", c.get("met", 0), "You meet it"),
                 ("look", c["worth_look"], "Worth a look"), ("", c["partly"] + c["no_data"], "Partly checked or no data")]
    else:
        tiles = [("gap", c["gap"], "Gaps"), ("strength", c["strength"], "Strengths"), ("look", c["worth_look"], "Worth a look"),
                 ("", c["partly"] + c["no_data"], "Partly checked or no data")]
    parts.append('<div class="tiles">%s</div>' % "".join(
        '<div class="tile %s"><b>%d</b><span>%s</span></div>' % (cls, n, _e(label)) for cls, n, label in tiles))
    prev_pos = run_.get("prev_positions") or {}
    rows = "".join("<tr><td>%s</td><td>%s</td><td>%s</td></tr>" % (
        _e(kw), _e(position_text(run_["positions"].get(kw))) if kw not in run_.get("search_errors", {}) else "not searched",
        _e(position_text(prev_pos[kw])) if kw in prev_pos else "first run") for kw in run_["keywords"])
    parts.append('<div class="card"><h2>Your place on the map</h2><table><thead><tr><th>Search</th><th>Now</th>'
                 '<th>Last run</th></tr></thead><tbody>%s</tbody></table></div>' % rows)
    top = top_actions(run_)
    if top:
        items = "".join('<li><span class="rank">%d</span><span class="act">%s<span class="done">Done when: %s</span>'
                        '</span></li>' % (i + 1, _e(a["text"]), _e(a["done_when"])) for i, a in enumerate(top))
        title = "What you need first" if run_["blueprint"] else "The first three things to do"
        parts.append('<div class="card"><h2>%s</h2><ol class="acts">%s</ol></div>' % (title, items))
    else:
        parts.append('<div class="card"><h2>The first three things to do</h2><p>No difference all three share was '
                     'found this run.</p></div>')
    parts.append('<div class="card"><h2>What moved since the last run</h2><ul class="plain">%s</ul></div>' % "".join(
        "<li>%s</li>" % _e(x) for x in run_.get("moved") or []))
    if run_.get("unmeasured") or run_.get("notes"):
        parts.append('<div class="card caveat"><h2>What could not be measured</h2><ul class="plain">%s</ul></div>' % "".join(
            "<li>%s</li>" % _e(x) for x in list(run_.get("notes") or []) + list(run_.get("unmeasured") or [])))
    parts.append('<div class="card"><p class="sub">%s</p></div>' % _e(cost_line(run_.get("cost") or {})))
    return "".join(parts)


def _compare(run_: dict) -> str:
    names = [r["name"] or "Rival %d" % (i + 1) for i, r in enumerate(run_["rivals"])]
    head = "<tr><th style=\"width:26%%\">Check</th><th>You</th>%s<th style=\"width:18%%\">Verdict</th></tr>" % "".join(
        "<th>%s</th>" % _e(n) for n in names)
    body = []
    for g in GROUPS:
        rows = [c for c in run_["checks"] if c["group"] == g]
        if not rows:
            continue
        body.append('<tr class="group"><td colspan="%d">%s</td></tr>' % (len(names) + 3, _e(g)))
        for c in rows:
            cells = ['<td class="chk" data-label="Check">%s<span class="how">How to check by hand: %s</span></td>' % (
                         _e(c["label"]), _e(c["how"])),
                     '<td data-label="You"><span class="cellv">%s</span></td>' % _cell(c["id"], c["us"], c["us_floor"])]
            for n, v, f in zip(names, c["rivals"], c["rival_floors"]):
                cells.append('<td data-label="%s"><span class="cellv">%s</span></td>' % (_e(n), _cell(c["id"], v, f)))
            badge = VERDICTS.get(c["verdict"], c["verdict"])
            why = str(c["note"] or "")
            if why.lower().startswith(badge.lower() + ": "):
                why = why[len(badge) + 2:]
            elif why.lower() == badge.lower():
                why = ""
            cells.append('<td data-label="Verdict"><div class="cellv"><span class="badge v-%s">%s</span>%s</div></td>' % (
                _e(c["verdict"]), _e(badge), ('<span class="how">%s</span>' % _e(why)) if why else ""))
            body.append("<tr>%s</tr>" % "".join(cells))
    sites = " ".join(_site_link(r) for r in run_["rivals"] if _site_link(r))
    note = ('<p class="sub">Copy only what all three do. Two of three is worth a look, never a must. A difference is '
            'not a cause: nobody outside Google knows how Maps ranks.</p>')
    return ('<div class="card"><h2>You and the three %s</h2>%s<table class="cmp"><thead>%s</thead><tbody>%s</tbody>'
            '</table>%s</div>' % ("top places" if run_["blueprint"] else ("you named" if run_["named"] else "above you"),
                                 note, head, "".join(body), ('<p class="sub">Their sites: %s</p>' % sites) if sites else ""))


def _plan_tab(run_: dict) -> str:
    parts = []
    for bucket in BUCKET_ORDER:
        acts = [a for a in run_.get("actions") or [] if a["bucket"] == bucket]
        intro = {"Fix this week": "Quick changes all three have made and you have not.",
                 "Takes time": "Differences that close over weeks, not days.",
                 "Don't copy": "Things a rival does that break Google's rules or would not be true for you. Never counted.",
                 "Can't change": "Shown so the picture is whole. Never counted."}[bucket]
        if not acts:
            parts.append('<div class="card"><h2>%s</h2><p class="sub">%s</p><p>Nothing here this run.</p></div>' % (
                _e(bucket), _e(intro)))
            continue
        items = []
        for a in acts:
            extra = ""
            if a.get("done_when"):
                extra += '<span class="done">Done when: %s</span>' % _e(a["done_when"])
            if a.get("watch"):
                extra += '<span class="watch">Watch: %s, today %s</span>' % (_e(a["watch"]["metric"]), _e(a["watch"]["today"]))
            items.append('<li><span class="rank">%d</span><span class="act">%s%s</span></li>' % (a["rank"], _e(a["text"]), extra))
        parts.append('<div class="card"><h2>%s</h2><p class="sub">%s</p><ol class="acts">%s</ol></div>' % (
            _e(bucket), _e(intro), "".join(items)))
    later = run_.get("later") or []
    if later:
        parts.append('<div class="card"><h2>After these</h2><ul class="plain">%s</ul></div>' % "".join(
            "<li>%s</li>" % _e(a["text"]) for a in later))
    return "".join(parts)


def _map_points(run_: dict) -> tuple[list[tuple], float]:
    """(the markers as (kind, label, miles north, miles east, color), the farthest one in miles, at least 5)."""
    origin = (run_["spot"]["lat"], run_["spot"]["lng"])
    pts = []
    for i, r in enumerate(run_["rivals"], 1):
        if r.get("lat") is not None and r.get("lng") is not None:
            n, e = _offset_mi(origin, r["lat"], r["lng"])
            pts.append(("rival", str(i), n, e, "#316AFF"))
    for pl in run_.get("nearby") or []:
        label = str(pl["rank"]) if pl.get("rank") else ("20+" if pl.get("searched") else "?")
        color = rankgrid.color(pl.get("rank")) if pl.get("searched") else "#C4CAD4"
        pts.append(("place", label, float(pl.get("north_mi") or 0), float(pl.get("east_mi") or 0), color))
    return pts, max([5.0] + [math.hypot(n, e) for _k, _l, n, e, _c in pts])


def outer_ring(far: float) -> int:
    """A round distance for a dashed outer ring when something sits past 6 miles (15 for a rival 14.8 away)."""
    if far <= 6:
        return 0
    return next((d for d in (10, 15, 20, 25, 30, 40, 50, 75, 100) if d >= far), int(math.ceil(far / 50.0) * 50))


def ring_caption(far: float) -> str:
    outer = outer_ring(far)
    return "rings at 1, 3 and 5 miles from your pin%s" % ((", dashed at %d miles" % outer) if outer else "")


def ink(bg: str) -> str:
    """White or navy text, whichever reads better on the color (WCAG contrast)."""
    def lum(hexcolor: str) -> float:
        h = hexcolor.lstrip("#")
        vals = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
        lin = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in vals]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    try:
        b = lum(bg)
    except (ValueError, IndexError):
        return "#0A1130"
    white = 1.05 / (b + 0.05)
    navy = (b + 0.05) / (lum("#0A1130") + 0.05)
    return "#FFFFFF" if white >= navy else "#0A1130"


def map_svg(run_: dict) -> str:
    """An SVG of the area: our pin at the center, the rivals at their real offsets in miles, rings at 1, 3 and 5
    miles (and a dashed round-number ring when a rival sits far out), and the nearby places colored by our rank
    there. North is up. The rings carry no labels inside the picture (they would sit under the markers); the
    caption under it says what they are."""
    pts, far = _map_points(run_)
    s = 180.0 / (far * 1.1)
    outer = outer_ring(far)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 420" width="420" height="420" role="img" '
           'aria-label="Map of you and the three rivals; %s" font-family="system-ui, -apple-system, Segoe UI, '
           'sans-serif">' % _e(ring_caption(far)),
           '<rect x="0.5" y="0.5" width="419" height="419" rx="8" fill="#FFFFFF" stroke="#D9DEE7"/>',
           '<text x="210" y="20" text-anchor="middle" font-size="12" fill="#4A5468">N</text>']
    for mi in (1, 3, 5):
        out.append('<circle cx="210" cy="210" r="%.1f" fill="none" stroke="#C4CAD4" stroke-width="1"/>' % (mi * s))
    if outer:
        out.append('<circle cx="210" cy="210" r="%.1f" fill="none" stroke="#C4CAD4" stroke-width="1" '
                   'stroke-dasharray="4 4"/>' % (outer * s))
    for kind, label, n, e, color in pts:
        x, y = 210.0 + e * s, 210.0 - n * s
        if kind == "place":
            out.append('<rect x="%.1f" y="%.1f" width="24" height="18" rx="4" fill="%s"/>' % (x - 12, y - 9, color))
            out.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="11" font-weight="700" fill="%s">%s</text>'
                       % (x, y + 4, ink(color), _e(label)))
        else:
            out.append('<circle cx="%.1f" cy="%.1f" r="11" fill="%s"/>' % (x, y, color))
            out.append('<text x="%.1f" y="%.1f" text-anchor="middle" font-size="12" font-weight="700" fill="#FFFFFF">%s</text>'
                       % (x, y + 4, _e(label)))
    out.append('<circle cx="210" cy="210" r="13" fill="#0A1130"/>')
    out.append('<text x="210" y="214" text-anchor="middle" font-size="10" font-weight="700" fill="#FFFFFF">You</text>')
    out.append("</svg>")
    return "".join(out)


def _map_tab(run_: dict, grid: dict | None) -> str:
    origin = (run_["spot"]["lat"], run_["spot"]["lng"])
    main = run_.get("main_keyword") or ""
    legend = ['<li><span class="key" style="background:#0A1130">You</span>your pin, where every search was made</li>']
    for i, r in enumerate(run_["rivals"], 1):
        if r.get("lat") is not None and r.get("lng") is not None:
            n, e = _offset_mi(origin, r["lat"], r["lng"])
            where = "%.1f miles %s" % (math.hypot(n, e), _direction(n, e))
        else:
            where = "not on the map for these searches"
        rank = (r.get("ranks") or {}).get(main)
        legend.append('<li><span class="key" style="background:#316AFF">%d</span>%s: %s; %s for \'%s\'</li>' % (
            i, _e(r["name"]), _e(where), _e(position_text(rank)), _e(main)))
    near = []
    for pl in run_.get("nearby") or []:
        if not pl.get("searched"):
            now_s = "not searched (%s)" % (pl.get("why") or "no answer")
        else:
            now_s = position_text(pl.get("rank"))
        last = position_text(pl.get("last")) if pl.get("had_last") else "first run"
        top = ("; top three: %s" % join_list(pl.get("top") or [])) if pl.get("top") else ""
        near.append("<li>%s: you are %s for '%s' (last run: %s)%s</li>" % (_e(pl["name"]), _e(now_s), _e(main), _e(last), _e(top)))
    if near:
        near_html = '<h3 style="margin-top:12px">Searched from nearby places</h3><ul class="plain">%s</ul>' % "".join(near)
    elif run_.get("nearby_note"):
        near_html = '<p class="sub" style="margin-top:12px">%s</p>' % _e(run_["nearby_note"])
    else:
        near_html = ""
    _pts, far = _map_points(run_)
    caption = '<p class="sub" style="margin-top:6px">North is up; %s.</p>' % _e(ring_caption(far))
    parts = ['<div class="card"><h2>Where they are</h2><div class="mapbox"><div>%s%s</div><div><ul class="plain legend">%s'
             '</ul>%s</div></div></div>' % (map_svg(run_), caption, "".join(legend), near_html)]
    if grid and grid.get("cells"):
        parts.append('<div class="card"><h2>Last rank grid</h2><figure>%s<figcaption>%s, scanned %s: green is the map '
                     'pack, amber page one, red below it, gray not shown.</figcaption></figure></div>' % (
                         rankgrid.heatmap_svg(grid), _e("'%s'" % (grid.get("keyword") or main)), _e(str(grid.get("at") or "")[:10])))
    else:
        parts.append('<div class="card"><p class="sub">No rank grid has been scanned for \'%s\' yet; the weekly rank grid '
                     'adds one here.</p></div>' % _e(main))
    return "".join(parts)


def dashboard_html(run_: dict, grid: dict | None = None) -> str:
    """The whole dashboard as one self-contained page: four tabs that work without JavaScript, no outside
    script, stylesheet, font or map tile."""
    title = "Map gap for %s" % (run_.get("business") or "your business")
    return "".join([
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>%s</title><style>%s</style></head><body><div class=\"wrap\">" % (_e(title), CSS),
        "<h1>%s</h1><p class=\"sub\">%s</p>" % (_e(title), _e("Searches: %s." % join_list(["'%s'" % k for k in run_["keywords"]]))),
        '<div class="tabs"><input type="radio" name="tab" id="t1" checked><input type="radio" name="tab" id="t2">',
        '<input type="radio" name="tab" id="t3"><input type="radio" name="tab" id="t4">',
        '<div class="bar"><label for="t1">Overview</label><label for="t2">Compare</label>',
        '<label for="t3">Action plan</label><label for="t4">Map</label></div><div class="panels">',
        '<section class="panel" id="p1"><h2 class="ptitle">Overview</h2>%s</section>' % _overview(run_),
        '<section class="panel" id="p2"><h2 class="ptitle">Compare</h2>%s</section>' % _compare(run_),
        '<section class="panel" id="p3"><h2 class="ptitle">Action plan</h2>%s</section>' % _plan_tab(run_),
        '<section class="panel" id="p4"><h2 class="ptitle">Map</h2>%s</section>' % _map_tab(run_, grid),
        "</div></div>",
        "<footer>Differences, not causes: nobody outside Google knows how Maps ranks, and nothing here promises a "
        "position. Anything a rival does against Google's rules is listed under Don't copy and never counted. "
        "%s</footer>" % _e(next_line(run_)),
        "</div></body></html>"])
